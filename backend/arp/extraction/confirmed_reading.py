"""Reads one field, or many in one call, until code can confirm the answer (`evidence_reading` "checked"): the quote must stand in the evidence and hold the
value, and nothing around the number on its page may speak against it. An answer that fails goes back to the model with the reason and more evidence, twice at most."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import TypeVar

from pydantic import ValidationError

from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.number_checks import NUMBER_TYPES, asks_for_the_company, prints
from arp.extraction.surroundings import UNNAMED, surrounding_doubts
from arp.grounding import ground_citations
from arp.normalise.period import resolve_period
from arp.platform.llm.base import LLMUsage
from arp.retrieval.evidence import contains_phrase
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)

T = TypeVar("T")
READINGS = 3  # the first and at most two more
NO_QUOTE, NOT_PRINTED = "No quote given for", "The quote does not contain the number"  # these doubts weigh more than any other
_DENIES = re.compile(r"\b(?:no|not(?! only)|none|never|neither|nor|without|cannot|exclud\w+|kein\w*|nicht|ohne)\b", re.IGNORECASE)
AGAIN_CHARS = 400_000  # of evidence in one further call for many fields, about 100,000 tokens
Read = Callable[[FieldDefinition, list[DocumentChunk]], Awaitable[tuple[ExtractionDraft, LLMUsage]]]
ReadGroup = Callable[[list[tuple[FieldDefinition, list[DocumentChunk]]]], Awaitable[tuple[dict[str, ExtractionDraft], LLMUsage]]]


@dataclass(frozen=True)
class Confirmed:
    draft: ExtractionDraft
    evidence: list[DocumentChunk]  # all the model was shown
    usages: list[LLMUsage]
    doubts: list[str]  # why code could not confirm the last answer; empty when it did
    second: LLMUsage | None = None  # the call of the second model, when it read the field too
    from_second: bool = False  # the draft is the second model's


@dataclass(frozen=True)
class Question:
    field: FieldDefinition
    first: list[DocumentChunk]  # what the first reading gets
    rest: list[DocumentChunk]  # what a second one gets on top

    @property
    def size(self) -> int:
        return sum(len(c.text) for c in (*self.first, *self.rest))


async def read_until_confirmed(field: FieldDefinition, first: list[DocumentChunk], rest: list[DocumentChunk],
                               documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float, read: Read, *,
                               ask_again: bool = True) -> Confirmed:
    """A first answer that does not fit the field type raises its ValidationError; a later one leaves the answer before it standing.
    Without `ask_again` the first answer stands, with its doubts."""
    reading = _Reading(Question(field, first, rest))
    reading.take(*await read(field, first))
    while await reading.is_open(documents_by_id, fuzzy_threshold) and ask_again:
        try:
            reading.take(*await read(*reading.next_question()))
        except ValidationError:
            logger.warning("another reading of %s did not fit the field type", field.field_id)
            break
    return reading.done()


async def read_group_until_confirmed(questions: list[Question], documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float,
                                     read: ReadGroup, *, ask_again: bool = True) -> dict[str, Confirmed]:
    """The same for many fields at once: one call asks them all, code confirms each answer on its own, and the next call asks only for
    those still open. A field without an answer in the first call is missing in the result; one that a later call leaves out, or
    whose call fails, keeps the answer before it with its doubts. A first call that fails raises. Without `ask_again` the first answers
    stand, unless the first call found no value at all: then the model skipped the evidence."""
    drafts, usage = await read([(q.field, q.first) for q in questions])
    readings = [_Reading(q) for q in questions if q.field.field_id in drafts]
    for r in readings:
        r.take(drafts[r.field_id], usage)
    still = readings
    while still := [r for r, is_open in zip(still, await asyncio.gather(
            *(r.is_open(documents_by_id, fuzzy_threshold) for r in still)), strict=True) if is_open]:
        if not ask_again and any(r.found_a_value for r in readings):
            break
        answered = []
        for asked in calls_of(still, lambda r: r.question.size):
            try:
                drafts, usage = await read([r.next_question() for r in asked])
            except Exception as exc:  # noqa: BLE001 -- the answers so far stand
                logger.warning("another reading of %d fields failed: %s", len(asked), exc)
                continue
            for r in asked:
                if r.field_id in drafts:
                    r.take(drafts[r.field_id], usage)
                    answered.append(r)
        still = answered
    return {r.field_id: r.done() for r in readings}


def calls_of(fields: list[T], size_of: Callable[[T], int]) -> list[list[T]]:
    """The open fields, as many to a call as their evidence allows: a second package can hold every number of the report."""
    calls: list[list[T]] = [[]]
    size = 0
    for field in fields:
        size += size_of(field)
        if size > AGAIN_CHARS and calls[-1]:
            calls.append([])
            size = size_of(field)
        calls[-1].append(field)
    return calls


class _Reading:
    """Where the reading of one field stands."""

    def __init__(self, question: Question) -> None:
        self.question, self._evidence = question, question.first
        self.field_id = question.field.field_id
        self._draft = ExtractionDraft(confidence=0.0)
        self._usages: list[LLMUsage] = []
        self._doubts: list[str] = []
        self._withdrawn = False
        self._before = (self._draft, self._doubts)

    @property
    def found_a_value(self) -> bool:
        return has_value(self._draft)

    def take(self, draft: ExtractionDraft, usage: LLMUsage) -> None:
        """A doubted value that the next reading no longer gives stays with its doubts, for a person: it can be right."""
        self._usages.append(usage)
        self._before = (self._draft, self._doubts)
        self._withdrawn = has_value(self._draft) and not has_value(draft)
        if not self._withdrawn:
            self._draft = draft

    async def is_open(self, documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float) -> bool:
        """Whether the model has to read again, once code has looked at the last answer. Another number that is no better founded than the
        one before it does not replace it: asked again for a right number, a model also gives a wrong one."""
        found = await asyncio.to_thread(
            lambda: list(doubts_about(self.question.field, self._draft, self._evidence, documents_by_id, fuzzy_threshold)))
        if len(self._usages) == 1:  # asked once only: a "no" can also rest on two figures, or on silence
            found.extend(_unfounded_no(self.question.field, self._draft))
        if self._withdrawn:
            found.append("The model gave no value when it was asked again.")
        self._doubts = list(dict.fromkeys(found))
        draft, doubts = self._before
        changed = self.question.field.data_type in NUMBER_TYPES and has_value(draft) and _latest(draft) != _latest(self._draft)
        if changed and _weight(self._doubts) >= _weight(doubts):
            self._draft, self._doubts = draft, [*doubts, f"Asked again, the model answered {_latest(self._draft)}, which is no better founded."]
            return False
        # "not disclosed" is confirmed once the model has read the second package too
        unread = not self._draft.values and len(self._usages) == 1 and self.question.rest
        return not self._withdrawn and len(self._usages) < READINGS and bool(unread or any(not d.startswith(UNNAMED) for d in self._doubts))

    def next_question(self) -> tuple[FieldDefinition, list[DocumentChunk]]:
        self._evidence = [*self.question.first, *self.question.rest]
        return _asked_again(self.question.field, self._draft, self._doubts), self._evidence

    def done(self) -> Confirmed:
        return Confirmed(self._draft, self._evidence, self._usages, self._doubts)


def _latest(draft: ExtractionDraft) -> str | float | bool | None:
    return next((pv.value for pv in draft.values if pv.value is not None), None)


def _weight(doubts: list[str]) -> tuple[int, int]:
    """How much speaks against an answer. That its row has other words than the field does not count."""
    return sum(d.startswith((NO_QUOTE, NOT_PRINTED)) for d in doubts), sum(not d.startswith(UNNAMED) for d in doubts)


def has_value(draft: ExtractionDraft) -> bool:
    return _latest(draft) is not None


def doubts_about(field: FieldDefinition, draft: ExtractionDraft, evidence: list[DocumentChunk], documents_by_id: dict[str, SourceDocument],
            fuzzy_threshold: float) -> Iterable[str]:
    passages = {c.chunk_id: c for c in evidence}
    for pv in draft.values:
        if pv.value is None:
            continue
        cited = [c for c in ground_citations(pv.citations, documents_by_id, fuzzy_threshold, passages=passages) if c.grounded]
        quotes = [c.quote for c in cited]
        if not quotes:
            yield f"{NO_QUOTE} {pv.value} stands word for word in the evidence."
            continue
        if field.data_type in NUMBER_TYPES:
            if not any(prints(q, abs(float(pv.value))) for q in quotes):
                yield f"{NOT_PRINTED} {pv.value}."
            if pv.covers == "part" and asks_for_the_company(field):
                yield f"By the answer itself {pv.value} covers a part of the company; the field asks for the whole company."
            yield from surrounding_doubts(field, float(pv.value), _year_names(pv), cited, documents_by_id, row=pv.row_text)
        if any(contains_phrase(q, field.exclusion_keywords) for q in quotes):
            yield f"The quote for {pv.value} contains a word this field rules out: {'; '.join(field.exclusion_keywords)}."


def _unfounded_no(field: FieldDefinition, draft: ExtractionDraft) -> Iterable[str]:
    if field.data_type == FieldDataType.BOOLEAN:
        for pv in draft.values:
            if pv.value is False and pv.citations and not any(_DENIES.search(c.quote) for c in pv.citations):
                yield "The answer is no, but no quote for it denies anything. If the quote shows that it is so, the answer is yes."


def _year_names(pv: PeriodValue) -> frozenset[int]:
    """What a report can call the year of the value: a year to March 2026 is its 2026 or its 2025."""
    try:
        end = date.fromisoformat(pv.planned_period_end or "")
    except ValueError:  # none, or in the model's own spelling
        end = resolve_period(pv.planned_period_end or pv.period_text, fiscal_year_end=None).end
    if end is None:
        return frozenset()
    return frozenset({end.year, end.year - 1} if end.month <= 6 else {end.year})


def _asked_again(field: FieldDefinition, draft: ExtractionDraft, doubts: list[str]) -> FieldDefinition:
    answer = ", ".join(f"{pv.value}{f' {pv.unit_text}' if pv.unit_text else ''}" for pv in draft.values) or "not disclosed"
    why = "\n".join(f"- {d}" for d in doubts) or "- More evidence of the report is given now."
    text = (f"{field.extraction_instructions}\n\nThis is another reading. The answer before was: {answer}\nWhy you are asked again:\n{why}\n"
            "Read the evidence again and answer with what it says; keep the answer if it is right. Never change a value only to pass a "
            "check, and return no value when the evidence does not state it.")
    return field.model_copy(update={"extraction_instructions": text})
