"""Reads one field, or many in one call, and says what code finds against each answer (`evidence_reading` "checked"): the quote must stand in
the evidence and hold the value, and nothing around the number on its page may speak against it. An answer with a doubt goes to a person."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import date

from arp.checks.numeric import spelled_out
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.number_checks import NUMBER_TYPES, asks_for_the_company, prints
from arp.extraction.surroundings import surrounding_doubts
from arp.grounding import ground_citations
from arp.normalise.period import resolve_period
from arp.platform.llm.base import LLMUsage
from arp.retrieval.evidence import contains_phrase
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)

_DENIES = re.compile(r"\b(?:no|not(?! only)|none|never|neither|nor|without|cannot|exclud\w+|kein\w*|nicht|ohne)\b", re.IGNORECASE)
AGAIN_CHARS = 400_000  # of evidence in one repeated call for many fields, about 100,000 tokens
Value = float | str | bool | None
Read = Callable[[FieldDefinition, list[DocumentChunk]], Awaitable[tuple[ExtractionDraft, LLMUsage]]]
ReadGroup = Callable[[list[tuple[FieldDefinition, list[DocumentChunk]]]], Awaitable[tuple[dict[str, ExtractionDraft], LLMUsage]]]


@dataclass(frozen=True)
class Confirmed:
    draft: ExtractionDraft
    evidence: list[DocumentChunk]  # all the model was shown
    usages: list[LLMUsage]
    doubts_of: list[tuple[Value, list[str]]]  # why code could not confirm a value of the answer; only the values with a doubt

    @property
    def doubts(self) -> list[str]:
        return list(dict.fromkeys(d for _, doubts in self.doubts_of for d in doubts))


@dataclass(frozen=True)
class Question:
    field: FieldDefinition
    first: list[DocumentChunk]  # what the model reads
    rest: list[DocumentChunk]  # what it gets on top when a shared call found nothing

    @property
    def size(self) -> int:
        return sum(len(c.text) for c in (*self.first, *self.rest))


async def read_one(question: Question, documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float, read: Read) -> Confirmed:
    """An answer that does not fit the field type raises its ValidationError."""
    draft, usage = await read(question.field, question.first)
    return await _confirmed(question.field, draft, question.first, [usage], documents_by_id, fuzzy_threshold)


async def read_group(questions: list[Question], documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float,
                     read: ReadGroup) -> dict[str, Confirmed]:
    """One call asks for many fields. A field it leaves out is missing in the result. A call that found no value at all skipped the
    evidence: it is repeated once, with all evidence. A first call that fails raises; a repeated one leaves the answers as they were."""
    drafts, usage = await read([(q.field, q.first) for q in questions])
    answered = {q.field.field_id: (q.field, drafts[q.field.field_id], q.first, [usage]) for q in questions if q.field.field_id in drafts}
    if not any(pv.value is not None for d in drafts.values() for pv in d.values):
        for asked in _calls_of([q for q in questions if q.rest and q.field.field_id in drafts]):
            try:
                drafts, again = await read([(q.field, [*q.first, *q.rest]) for q in asked])
            except Exception as exc:  # noqa: BLE001 -- the answers so far stand
                logger.warning("reading %d fields once more failed: %s", len(asked), exc)
                continue
            answered |= {q.field.field_id: (q.field, drafts[q.field.field_id], [*q.first, *q.rest], [usage, again])
                         for q in asked if q.field.field_id in drafts}
    sent = {c.chunk_id: c for q in questions for c in q.first}
    shown = {k: (field, draft, _with_cited(evidence, draft, sent), usages) for k, (field, draft, evidence, usages) in answered.items()}
    return dict(zip(shown, await asyncio.gather(*(_confirmed(*a, documents_by_id, fuzzy_threshold) for a in shown.values())), strict=True))


def _with_cited(evidence: list[DocumentChunk], draft: ExtractionDraft, sent: dict[str, DocumentChunk]) -> list[DocumentChunk]:
    """The evidence of a field and what its answer cites from that of another: the call showed the model all of it."""
    have = {c.chunk_id for c in evidence}
    cited = dict.fromkeys(c.passage_id for pv in draft.values for c in pv.citations if c.passage_id in sent and c.passage_id not in have)
    return [*evidence, *(sent[i] for i in cited)]


def _calls_of(questions: list[Question]) -> list[list[Question]]:
    """As many to a call as their evidence allows: a second package can hold every number of the report."""
    calls: list[list[Question]] = []
    size = 0
    for q in questions:
        size += q.size
        if size > AGAIN_CHARS or not calls:
            calls.append([])
            size = q.size
        calls[-1].append(q)
    return calls


async def _confirmed(field: FieldDefinition, draft: ExtractionDraft, evidence: list[DocumentChunk], usages: list[LLMUsage],
                     documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float) -> Confirmed:
    def doubts(alone: ExtractionDraft) -> list[str]:
        return list(dict.fromkeys([*doubts_about(field, alone, evidence, documents_by_id, fuzzy_threshold), *_unfounded_no(field, alone)]))

    each = [draft.model_copy(update={"values": [pv]}) for pv in draft.values]  # a doubt about 2023 says nothing about 2025
    found = await asyncio.to_thread(lambda: [(one.values[0].value, doubts(one)) for one in each])
    return Confirmed(draft, evidence, usages, [(value, texts) for value, texts in found if texts])


def doubts_about(field: FieldDefinition, draft: ExtractionDraft, evidence: list[DocumentChunk], documents_by_id: dict[str, SourceDocument],
            fuzzy_threshold: float) -> Iterable[str]:
    passages = {c.chunk_id: c for c in evidence}
    for pv in draft.values:
        if pv.value is None:
            continue
        cited = [c for c in ground_citations(pv.citations, documents_by_id, fuzzy_threshold, passages=passages) if c.grounded]
        quotes = [c.quote for c in cited]
        if not quotes:
            yield f"No quote given for {pv.value} stands word for word in the evidence."
            continue
        if field.data_type in NUMBER_TYPES:
            if not any(prints(q, abs(float(pv.value))) or abs(float(pv.value)) in spelled_out(q) for q in quotes):
                yield f"The quote does not contain the number {pv.value}."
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
