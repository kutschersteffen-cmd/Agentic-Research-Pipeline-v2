"""One collection of evidence for a company (job `involvement_collect`): read, search, sort, then write everything at once.
A failed step raises before the write, so the evidence of an earlier collection stays as it was."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text

from arp import models as local_models
from arp.config import Settings
from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.argus.involvement import items, merge, reading
from arp.domains.argus.involvement.documents import company_documents
from arp.domains.argus.involvement.facts import Published, published
from arp.domains.argus.involvement.model import Amount, Block, Evidence, Fit, SearchRecord, Source
from arp.domains.argus.involvement.rules import Activity, standard_rules
from arp.domains.argus.involvement.search import search
from arp.extraction.field_graph import document_evidence, merge_evidence
from arp.job_runtime.jobs import enqueue, has_active_job, settings_patch, still_mine
from arp.normalise.value import typed_value
from arp.platform.llm.base import LLMClient
from arp.presets.segment_revenue import build_segment_revenue_schema
from arp.retrieval.index import read_document
from arp.schemas.common import DocumentChunk
from arp.schemas.datapoints import PeriodValue
from arp.schemas.segment_fields import EXTERNAL
from arp.storage.document_store import DocumentContentStore

logger = logging.getLogger(__name__)

JOB = "involvement_collect"
NAMESPACE = "involvement_evidence"
_HYPOTHESIS = "The company earns revenue from {}."
_NOTES_QUERY = "What each reportable segment does and sells, its revenue, and other revenue"
_NOTES_WORDS = ["reportable segments", "segment information", "segment reporting", "revenue by segment", "segment description", "other revenue"]
_SEGMENT_WORDS = ["products", "customers", "manufactures"]
_SEGMENT_PASSAGES = 4
_SORTS_AT_ONCE = 4


class CannotCollect(ValueError):
    """A collection cannot start as things are; the message says why."""


@dataclass(frozen=True)
class Tools:
    settings: Settings
    llm: LLMClient
    store: DocumentContentStore


# --- starting -------------------------------------------------------------------------------------------------------


@contextmanager
def may_start(company_id: UUID, dsn: str) -> Iterator[None]:
    """Held while a collection is checked and queued, so that two requests at once never start two."""
    with transaction(dsn) as s:
        s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"{JOB}:{company_id}"})
        if has_active_job(dsn, JOB, "company_id", str(company_id)):
            raise CannotCollect("Evidence is already being collected.")
        if published(company_id) is None:
            raise CannotCollect("Extract revenue by segment first.")
        yield


def start(company_id: UUID, settings: Settings) -> None:
    enqueue(settings.postgres_dsn, JOB, {"company_id": str(company_id), "settings": settings_patch(settings)})


# --- the blocks -----------------------------------------------------------------------------------------------------


def _canonical(value: float | None, unit: str | None) -> Amount | None:
    """An amount as the model read it, in the unit the published segment revenue has."""
    if value is None:
        return None
    field = next(f for f in build_segment_revenue_schema().fields if f.field_id == EXTERNAL)
    typed = typed_value(field, PeriodValue(value=value, unit_text=unit), fiscal_year_end=None)
    return None if typed.canonical_value is None else Amount(value=float(typed.canonical_value), unit=typed.canonical_unit)


def _quoted(quote: str, chunks: list[DocumentChunk], year: int) -> tuple[str | None, Source]:
    chunk = next((c for c in chunks if reading.grounded(quote, c.text)), None)
    return (None, Source()) if chunk is None else (quote, Source(doc_id=chunk.doc_id, doc_year=year, page=chunk.page))


def build_blocks(facts: Published, draft: reading.SegmentsDraft, chunks: list[DocumentChunk]) -> list[Block]:
    quotes = {line.number: line.quote for line in draft.segments}
    blocks = []
    for n, segment in enumerate(facts.segments, 1):
        found, source = _quoted(quotes.get(n, ""), chunks, facts.year)
        blocks.append(Block(id=f"segment-{n}", kind="segment", segment=segment.name, text=found, source=source, nace=segment.nace, amount=segment.amount))
    by_number = dict(enumerate(facts.segments, 1))
    for n, other in enumerate(draft.others, 1):
        found, source = _quoted(other.quote, chunks, facts.year)
        within = by_number.get(other.segment_number)
        blocks.append(Block(id=f"other-{n}", kind="other", segment=within and within.name, text=found, source=source,
                            nace=within.nace if within else [], amount=_canonical(other.value, other.unit)))
    every = sorted({code for s in facts.segments for code in s.nace})
    return [*blocks, Block(id="profile", kind="profile", text=facts.profile, source=facts.profile_source, nace=every)]


def _segment_passages(company_id: UUID, facts: Published, tools: Tools) -> list[DocumentChunk]:
    """The passages of the year's annual report on its segments, and on each segment by name: one query for all finds mostly
    tables. The report is read as the search reads it; another reading would become the current one and could hide the report
    from every search. Only a report no search finds yet is indexed here."""
    documents = company_documents(company_id)
    if (row := documents.report(facts.year)) is None:
        return []
    report = read_document(row, tools.store, documents.indexed.get(row.doc_id))
    if report is None:
        return []

    def passages(query: str, words: list[str], count: int) -> list[DocumentChunk]:
        by_words = tools.settings.model_copy(update={"evidence_profile": "fulltext", "evidence_max_chunks": count})
        return document_evidence([report], query, words, by_words)

    found = [passages(_NOTES_QUERY, _NOTES_WORDS, tools.settings.evidence_max_chunks),
             *(passages(query, [s.name, *words], _SEGMENT_PASSAGES) for s in facts.segments for query, words in (
                 (s.name, []),  # the segment's own chapter; the second one finds the sentence in the notes
                 (f"The {s.name} segment comprises, develops, manufactures, produces and sells", _SEGMENT_WORDS)))]
    return merge_evidence(found, sum(map(len, found)))


async def _blocks(company_id: UUID, name: str, facts: Published, tools: Tools) -> list[Block]:
    """The segment and revenue notes come from the year's annual report; without it only the profile has a text."""
    chunks = await asyncio.to_thread(_segment_passages, company_id, facts, tools)
    if not chunks:
        return build_blocks(facts, reading.SegmentsDraft(), [])
    return build_blocks(facts, await reading.read_segments(name, [s.name for s in facts.segments], chunks, tools.llm), chunks)


# --- fit and search -------------------------------------------------------------------------------------------------


def _with_entailment(fits: list[Fit], blocks: list[Block], activities: list[Activity]) -> list[Fit]:
    """The fits with the local model's entailment score; left empty without the `models` extra."""
    texts = {b.id: b.text for b in blocks if b.text}
    names = {a.id: a.name.lower() for a in activities}
    try:
        scores, _ = local_models.classify(list(texts.values()), list(names.values()), _HYPOTHESIS)
    except ImportError:
        logger.warning("No entailment scores: the `models` extra is not installed.")
        return fits
    by_block = dict(zip(texts, scores, strict=True))
    return [f.model_copy(update={"entailment": by_block[f.block][names[f.activity]]}) if f.block in by_block else f for f in fits]


async def _sorted(name: str, activity: Activity, record: SearchRecord, llm: LLMClient, gate: asyncio.Semaphore) -> SearchRecord:
    if not record.passages:
        return record
    async with gate:
        try:
            return record.model_copy(update={"passages": await reading.sort_passages(name, activity, record.passages, llm)})
        except Exception:  # the passages stay open, which a verdict never reads as "not involved"
            logger.exception("The passages about %s of %s were not sorted.", activity.id, name)
            return record


async def _searches(company_id: UUID, name: str, year: int, activities: list[Activity], llm: LLMClient) -> list[SearchRecord]:
    documents = await asyncio.to_thread(company_documents, company_id)
    gate = asyncio.Semaphore(_SORTS_AT_ONCE)
    records = [await asyncio.to_thread(search, company_id, a, documents, year) for a in activities]
    return list(await asyncio.gather(*(_sorted(name, a, r, llm, gate) for a, r in zip(activities, records, strict=True))))


# --- the collection -------------------------------------------------------------------------------------------------


def _join(old: dict | None, new: Evidence, facts: Published, activities: list[Activity]) -> dict:
    before = Evidence.model_validate(old) if old else None
    if before:
        new.fits, new.dropped_corrections = merge.keep_corrections(new.fits, new.blocks, before)
    found = [*items.fit_items(new.fits, new.blocks, new.year), *items.passage_items(new.searches, new.year),
             *items.published_items(facts.revenue, activities, facts.group, new.year)]
    new.items = merge.keep_items(found, before.items if before else [])
    return new.model_dump(mode="json")


async def collect(company_id: UUID, tools: Tools) -> None:
    facts = await asyncio.to_thread(published, company_id)
    if facts is None:  # taken back between the request and the job
        raise CannotCollect("Extract revenue by segment first.")
    with transaction(tools.settings.postgres_dsn) as s:
        name = s.get_one(m.Company, company_id).name
    activities = standard_rules().activities
    blocks = await _blocks(company_id, name, facts, tools)
    fits = await reading.read_fits(name, blocks, activities, tools.llm)
    fits = await asyncio.to_thread(_with_entailment, fits, blocks, activities)
    searches = await _searches(company_id, name, facts.year, activities, tools.llm)
    evidence = Evidence(
        company_id=str(company_id), year=facts.year, collected_at=datetime.now(UTC).isoformat(), group_revenue=facts.group,
        consolidation=facts.consolidation, blocks=blocks, fits=fits, searches=searches, items=[],
        activity_hashes={a.id: a.content_hash for a in activities})
    if still_mine():
        JsonDocumentRepo(tools.settings.postgres_dsn, NAMESPACE).update(
            f"{company_id}:{facts.year}", lambda old: _join(old, evidence, facts, activities))
