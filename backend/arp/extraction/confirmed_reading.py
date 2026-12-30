"""Reads one field until code can confirm the answer (`evidence_reading` "checked"): the quote must stand in the evidence, hold the
value, and keep the field's rules. An answer that fails goes back to the model with the reason and more evidence, twice at most."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass

from pydantic import ValidationError

from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.number_checks import NUMBER_TYPES, prints
from arp.grounding import ground_citations
from arp.platform.llm.base import LLMUsage
from arp.retrieval.evidence import contains_phrase
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)

READINGS = 3  # the first and at most two more
Read = Callable[[FieldDefinition, list[DocumentChunk]], Awaitable[tuple[ExtractionDraft, LLMUsage]]]


@dataclass(frozen=True)
class Confirmed:
    draft: ExtractionDraft
    evidence: list[DocumentChunk]  # all the model was shown
    usages: list[LLMUsage]
    doubts: list[str]  # why code could not confirm the last answer; empty when it did


async def read_until_confirmed(field: FieldDefinition, first: list[DocumentChunk], rest: list[DocumentChunk],
                               documents_by_id: dict[str, SourceDocument], fuzzy_threshold: float, read: Read) -> Confirmed:
    """A first answer that does not fit the field type raises its ValidationError; a later one leaves the answer before it standing."""
    evidence = first
    draft, usage = await read(field, evidence)
    usages = [usage]
    for reading in range(1, READINGS + 1):
        doubts = list(dict.fromkeys(_doubts(field, draft, evidence, documents_by_id, fuzzy_threshold)))
        nothing_found = not draft.values
        # "not disclosed" is confirmed once the model has read the second package too
        if reading == READINGS or not (doubts or (nothing_found and reading == 1 and rest)):
            break
        if reading == 1:
            evidence = [*first, *rest]
        try:
            draft, usage = await read(_asked_again(field, draft, doubts), evidence)
        except ValidationError:
            logger.warning("another reading of %s did not fit the field type", field.field_id)
            break
        usages.append(usage)
    return Confirmed(draft, evidence, usages, doubts)


def _doubts(field: FieldDefinition, draft: ExtractionDraft, evidence: list[DocumentChunk], documents_by_id: dict[str, SourceDocument],
            fuzzy_threshold: float) -> Iterable[str]:
    passages = {c.chunk_id: c for c in evidence}
    for pv in draft.values:
        if pv.value is None:
            continue
        quotes = [c.quote for c in ground_citations(pv.citations, documents_by_id, fuzzy_threshold, passages=passages) if c.grounded]
        if not quotes:
            yield f"No quote given for {pv.value} stands word for word in the evidence."
            continue
        if field.data_type in NUMBER_TYPES:
            yield from _number_doubts(field, pv, quotes)
        if any(contains_phrase(q, field.exclusion_keywords) for q in quotes):
            yield f"The quote for {pv.value} contains a word this field rules out: {'; '.join(field.exclusion_keywords)}."


def _number_doubts(field: FieldDefinition, pv: PeriodValue, quotes: list[str]) -> Iterable[str]:
    if not any(prints(q, abs(float(pv.value))) for q in quotes):
        yield f"The quote does not contain the number {pv.value}."
    limits = field.check_config
    low, high = limits.min_value, limits.max_value
    if field.data_type == FieldDataType.PERCENTAGE and ((low is not None and pv.value < low) or (high is not None and pv.value > high)):
        yield f"{pv.value} is outside the range this field allows."


def _asked_again(field: FieldDefinition, draft: ExtractionDraft, doubts: list[str]) -> FieldDefinition:
    answer = ", ".join(f"{pv.value}{f' {pv.unit_text}' if pv.unit_text else ''}" for pv in draft.values) or "not disclosed"
    why = "\n".join(f"- {d}" for d in doubts) or "- More evidence of the report is given now."
    text = (f"{field.extraction_instructions}\n\nThis is another reading. The answer before was: {answer}\nWhy you are asked again:\n{why}\n"
            "Read the evidence again and answer with what it says; keep the answer if it is right. Never change a value only to pass a "
            "check, and return no value when the evidence does not state it.")
    return field.model_copy(update={"extraction_instructions": text})
