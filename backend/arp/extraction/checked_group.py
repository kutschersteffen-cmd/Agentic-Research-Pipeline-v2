"""Many fields in one call when the model reads what code checked (`evidence_reading` "checked", `checked_read_together`): each field
brings its own evidence, code confirms each answer, and the next call asks only for those still open."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from functools import partial

from arp.config import Settings
from arp.extraction.confirmed_reading import Confirmed, Question, read_group_until_confirmed
from arp.extraction.extractor_agent import ExtractionDraft
from arp.extraction.field_graph import find_checked
from arp.extraction.second_opinion import with_second_model
from arp.extraction.shared_reading import extract_questions
from arp.job_runtime import run_trace
from arp.job_runtime.step_tally import record_call_cost
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import CompanyRef, DocumentChunk, SourceDocument
from arp.schemas.datapoints import ExtractedField, FieldDefinition

logger = logging.getLogger(__name__)
Item = tuple[FieldDefinition, str | None, list[ExtractedField]]  # the field, its input hash, the slot its rows go into


def bundles(items: list[Item], settings: Settings) -> list[list[Item]]:
    """The fields that share a call, as the settings say; a bundle larger than a call takes is split. Schema order."""
    if settings.checked_read_together == "single":
        return [[item] for item in items]
    of_group: dict[str | None, list[Item]] = {}
    for item in items:
        of_group.setdefault(item[0].group if settings.checked_read_together == "groups" else None, []).append(item)
    size = settings.checked_fields_per_call
    return [members[i:i + size] for members in of_group.values() for i in range(0, len(members), size)]


async def extract_checked_group(
    items: list[Item], *, company: CompanyRef, kept: list[SourceDocument], llm: LLMClient, verifier_llm: LLMClient, settings: Settings,
    planned_periods: list[str], limit: asyncio.Semaphore, traces: dict | None, extract_field: Callable[..., Awaitable[list[LLMUsage]]],
) -> list[LLMUsage]:
    """Every field then runs its own graph with the answer found here. A field the first call left out, or a first call that
    failed, is asked for on its own there."""
    explained = traces is not None or run_trace.tracing()
    checked = await asyncio.gather(*(asyncio.to_thread(find_checked, f, kept, settings, planned_periods, explained) for f, _, _ in items))
    questions = [Question(f, c.found.first, c.found.rest) for (f, _, _), c in zip(items, checked, strict=True) if c.found.first]
    documents_by_id = {d.doc_id: d for d in kept}
    usages: list[LLMUsage] = []

    async def ask(asked: list[tuple[FieldDefinition, list[DocumentChunk]]], reader: LLMClient = llm) -> tuple[dict[str, ExtractionDraft], LLMUsage]:
        sent = list({c.chunk_id: c for _, chunks in asked for c in chunks}.values())
        async with limit, run_trace.field_scope([f.field_id for f, _ in asked], sent=sent):
            drafts, usage = await extract_questions(company.name, asked, reader, planned_periods)
        usages.append(usage)
        record_call_cost(estimate_cost_usd(usage.model or settings.llm_model, usage))
        return drafts, usage

    read: dict[str, Confirmed] = {}
    if len(questions) > 1:
        try:
            read = await read_group_until_confirmed(
                questions, documents_by_id, settings.grounding_fuzzy_threshold, ask, ask_again=settings.checked_ask_again)
        except Exception as exc:  # noqa: BLE001 -- any failure: every field gets its own call, as without a group
            logger.warning("Reading %d fields together failed for %s, reading them one by one: %s", len(questions), company.company_id, exc)
    if read and settings.second_model_reads_open:
        read = await with_second_model(questions, read, documents_by_id, settings.grounding_fuzzy_threshold, partial(ask, reader=verifier_llm))
    calls = [extract_field(f, h, slot, checked=replace(c, read=read.get(f.field_id))) for (f, h, slot), c in zip(items, checked, strict=True)]
    return [*usages, *(u for of_field in await asyncio.gather(*calls) for u in of_field)]
