"""Extracts one object type for one company (spec page-reading-fact-vocabulary, slice 4): finds the pages, has two models
read them on their own, and returns the rows of every field of the type."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace

from sqlalchemy import select

from arp.config import Settings
from arp.db.companies import company_for_ref
from arp.db.models import CompanyFact
from arp.db.session import transaction
from arp.extraction.object_reading import (
    ObjectQuestion,
    ObjectReading,
    ObjectSecondReading,
    Reading,
    object_evidence,
    read_again_if_empty,
    read_objects,
)
from arp.extraction.object_rows import RowContext, compared, not_found_row, rows_of
from arp.extraction.read_again import ROUNDS, ReadAgain, SecondReadAgain, ask, open_points, with_replies
from arp.extraction.read_unread import ReadUnread, SecondReadUnread, ask_unread, explained, unread_figures, with_figures
from arp.job_runtime import run_trace, trace
from arp.platform.llm.base import LLMClient, LLMUsage, joined_call_ids
from arp.schemas.common import CompanyRef, DocumentChunk, ProvenanceInfo, SourceDocument
from arp.schemas.datapoints import ExtractedField, FieldDefinition
from arp.schemas.object_types import BASIS_PREFIX, ObjectType


@dataclass(frozen=True)
class ObjectRun:
    """What the object types of one company share."""

    company: CompanyRef
    documents: list[SourceDocument]
    planned_periods: list[str]
    schema_version: str
    settings: Settings
    llm: LLMClient
    verifier_llm: LLMClient | None
    limit: asyncio.Semaphore  # caps the run's model work in flight

    @property
    def second_reader(self) -> LLMClient | None:
        """None where the second model is turned off, and when both roles run on one model: its second reading would confirm its own mistakes."""
        return self.verifier_llm if self.settings.has_second_model and self.settings.llm_verifier_model != self.settings.llm_model else None

    @property
    def reader(self) -> LLMClient:
        """The first reader. Without a second one it is the verifier model: the extractor model skips whole tables of a list."""
        return self.llm if self.settings.has_second_model else self.verifier_llm or self.llm


@dataclass(frozen=True)
class ObjectResult:
    rows: dict[str, list[ExtractedField]]  # field_id -> at least one row
    usages: list[LLMUsage]
    traces: dict[str, dict]  # field_id -> its walkthrough entry


async def extract_object_type(run: ObjectRun, object_type: ObjectType, fields: list[FieldDefinition]) -> ObjectResult:
    async with run.limit:
        evidence = await asyncio.to_thread(object_evidence, object_type, run.documents, run.settings)
    if not evidence:
        return _nothing_found(fields)
    known = await asyncio.to_thread(known_objects, run.company, object_type, run.settings)
    question = ObjectQuestion(run.company.name, object_type, fields, known)
    async with run_trace.field_scope([f.field_id for f in fields], sent=evidence):
        async with run.limit:
            first = await read_objects(question, evidence, run.reader)
            if run.settings.evidence_reading == "checked":
                first = await read_again_if_empty(question, evidence, run.reader, first)
        second = Reading([], [])
        if first.answered and run.second_reader:
            async with run.limit:
                second = await read_objects(question, evidence, run.second_reader, ObjectSecondReading)

    context = RowContext(
        object_type=object_type, fields={f.field_id: f for f in fields}, known=known, evidence=evidence,
        documents_by_id={d.doc_id: d for d in run.documents}, fuzzy_threshold=run.settings.grounding_fuzzy_threshold,
        fiscal_year_end=run.company.fiscal_year_end, latest_period=max(run.planned_periods, default=None),
        one_reader=not run.settings.has_second_model)
    asked: dict[str, set] = {"extractor": set(), "verifier": set()}
    first, second = await _until_nothing_new(run, question, first, second, context, asked)
    first, second, unread = await _with_unread(run, question, first, second, context)
    if unread:
        first, second = await _until_nothing_new(run, question, first, second, context, asked)
    provenance = _provenance(run, first, second)
    found = await asyncio.to_thread(rows_of, first.objects, second.objects, context, provenance)
    rows = {f.field_id: [r for r in found if r.field_id == f.field_id]
            or [not_found_row(f, "extraction_failed" if first.failed else "passages_silent")
                .model_copy(update={"provenance": ProvenanceInfo(call_ids=provenance(f).call_ids)})] for f in fields}
    return ObjectResult(rows, [*first.usages, *second.usages], _traces(rows, evidence, first, second, unread))


async def _until_nothing_new(
    run: ObjectRun, question: ObjectQuestion, first: Reading, second: Reading, context: RowContext, asked: dict[str, set],
) -> tuple[Reading, Reading]:
    """Asks each reader what is still open after comparing the two readings; no point is asked of a reader twice."""
    if not (first.answered and second.answered):
        return first, second
    for _ in range(ROUNDS):
        rows = await asyncio.to_thread(compared, first.objects, second.objects, context)
        points = await asyncio.to_thread(open_points, rows, context)
        new = {reader: [p for p in points[reader] if p not in asked[reader]] for reader in points}
        if not any(new.values()):
            break
        async with run.limit:
            (mine, cost), (others, others_cost) = await asyncio.gather(
                ask(question, new["extractor"], context.evidence, run.llm, ReadAgain),
                ask(question, new["verifier"], context.evidence, run.second_reader, SecondReadAgain))
        for reader in asked:
            asked[reader].update(new[reader])
        first = replace(first, objects=with_replies(first.objects, mine), usages=[*first.usages, *cost])
        second = replace(second, objects=with_replies(second.objects, others), usages=[*second.usages, *others_cost])
    return first, second


async def _with_unread(
    run: ObjectRun, question: ObjectQuestion, first: Reading, second: Reading, context: RowContext,
) -> tuple[Reading, Reading, list[dict]]:
    """The readings with what both readers say about the figures neither has, and those figures with their answers. One reader is not asked again."""
    if not first.answered:
        return first, second, []
    rows = await asyncio.to_thread(compared, first.objects, second.objects, context)
    figures = await asyncio.to_thread(unread_figures, rows, context)
    if not figures or context.one_reader:
        return first, second, explained(figures)
    async with run.limit:
        mine, cost = await ask_unread(question, figures, context.evidence, run.llm, ReadUnread)
        others, others_cost = (await ask_unread(question, figures, context.evidence, run.second_reader, SecondReadUnread)
                               if second.answered and run.second_reader else ([], []))
    return (replace(first, objects=with_figures(first.objects, mine), usages=[*first.usages, *cost]),
            replace(second, objects=with_figures(second.objects, others), usages=[*second.usages, *others_cost]),
            explained(figures, mine, others))


def _nothing_found(fields: list[FieldDefinition]) -> ObjectResult:
    return ObjectResult({f.field_id: [not_found_row(f, "no_passage")] for f in fields}, [], {
        f.field_id: trace.field_entry(f.field_id, skipped="no_evidence", not_found_reason="no_passage") for f in fields})


def known_objects(company: CompanyRef, object_type: ObjectType, settings: Settings) -> list[str]:
    """The slugs of this object type among the company's current facts. Blocking."""
    prefix = f"{BASIS_PREFIX}{object_type.type_id}:"
    with transaction(settings.postgres_dsn) as session:
        company_id = company_for_ref(session, company)
        if company_id is None:
            return []
        bases = session.scalars(select(CompanyFact.basis).where(
            CompanyFact.company_id == company_id, CompanyFact.valid_to.is_(None), CompanyFact.basis.startswith(prefix, autoescape=True)))
        return sorted({basis.removeprefix(prefix).split(":")[0] for basis in bases})


def _provenance(run: ObjectRun, first: Reading, second: Reading):
    extractor = first.usages[0] if first.usages else LLMUsage()
    verifier = second.usages[0] if second.usages else LLMUsage()
    return lambda field: ProvenanceInfo(
        provider=extractor.provider, extractor_model=extractor.model or None, extractor_prompt_version=extractor.prompt_version or None,
        verifier_model=verifier.model or None, verifier_prompt_version=verifier.prompt_version or None,
        schema_version=run.schema_version, field_version=field.version,
        call_ids=joined_call_ids(*first.usages, *second.usages))


def _traces(rows: dict[str, list[ExtractedField]], evidence: list[DocumentChunk], first: Reading, second: Reading, unread: list[dict]) -> dict[str, dict]:
    """Every field shows the type's shared evidence and readings, and the figures nobody read that have its unit; of a reading in halves, the usage is the first half's."""
    passages = [trace.passage(c) for c in evidence]
    extractor = trace.call(first.usages[0], ObjectReading(objects=first.objects)) if first.usages else None
    verifier = (trace.verifier_call(second.usages[0], ObjectSecondReading(objects=second.objects), blind=True, verdict=None)
                if second.usages else None)
    return {field_id: {**trace.field_entry(field_id, passages=passages, extractor=extractor, verifier=verifier,
                                           not_found_reason=field_rows[0].not_found_reason),
                       **({"unread": own} if (own := [u for u in unread if field_id in u["features"]]) else {})} for field_id, field_rows in rows.items()}
