"""A second model reads the fields the first one left without a value code could confirm (`second_model` "open"). It gets the same
evidence and not the first answer, so that it reads on its own; code confirms its answer like any other."""

from __future__ import annotations

import asyncio
import logging

from arp.extraction.confirmed_reading import Confirmed, Question, ReadGroup, calls_of, doubts_about, has_value
from arp.extraction.extractor_agent import ExtractionDraft
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import SourceDocument

logger = logging.getLogger(__name__)


async def with_second_model(questions: list[Question], read: dict[str, Confirmed], documents_by_id: dict[str, SourceDocument],
                            fuzzy_threshold: float, ask: ReadGroup) -> dict[str, Confirmed]:
    """The readings, the open ones settled with what the second model says. Where its call fails or leaves a field out, they stay."""
    still_open = [q for q in questions if (r := read.get(q.field.field_id)) and (r.doubts or not has_value(r.draft))]
    settled = dict(read)
    for asked in calls_of(still_open, lambda q: q.size) if still_open else []:
        try:
            drafts, usage = await ask([(q.field, [*q.first, *q.rest]) for q in asked])
        except Exception as exc:  # noqa: BLE001 -- the answers so far stand
            logger.warning("the second model could not read %d open fields: %s", len(asked), exc)
            continue
        for q in asked:
            field_id = q.field.field_id
            if field_id in drafts:
                doubts = await asyncio.to_thread(
                    lambda q=q, d=drafts[field_id]: list(doubts_about(q.field, d, [*q.first, *q.rest], documents_by_id, fuzzy_threshold)))
                settled[field_id] = _settled(read[field_id], drafts[field_id], doubts, [*q.first, *q.rest], usage)
    return settled


def _settled(first: Confirmed, draft: ExtractionDraft, doubts: list[str], evidence: list, usage: LLMUsage) -> Confirmed:
    """Its answer counts when it confirms the first one, and is shown to a person when the first model had none; else the first one
    stays, with what the second one read."""
    mine, others = _values(first.draft), _values(draft)
    usages = [*first.usages, usage]
    if not mine and others:  # one model says there is none, one gives a value: a person decides
        doubts = [*doubts, "Only the second model found this value."]
    if not mine or (not doubts and mine <= others):
        return Confirmed(draft, evidence, usages, doubts, second=usage, from_second=True)
    said = f"The second model read {', '.join(sorted(others))}." if others else "The second model found no value."
    return Confirmed(first.draft, first.evidence, usages, [*first.doubts, said], second=usage)


def _values(draft: ExtractionDraft) -> set[str]:
    """The values as they compare: 7 and 7.0 are one, a text in any case is one."""
    return {f"{pv.value:.12g}" if isinstance(pv.value, float) else str(pv.value).strip().casefold() for pv in draft.values if pv.value is not None}
