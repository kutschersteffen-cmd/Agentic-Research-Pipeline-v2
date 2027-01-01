"""One collection of evidence for a company (job `involvement_collect`): read, search, sort, then write everything at once.
A failed step raises before the write, so the evidence of an earlier collection stays as it was."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from html import unescape
from uuid import UUID

from sqlalchemy import text

from arp import models as local_models
from arp.checks.schema_answers import Row, check_answers
from arp.config import Settings
from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.argus.involvement import items, merge, reading
from arp.domains.argus.involvement.documents import CompanyDocuments, company_documents, searched_documents
from arp.domains.argus.involvement.facts import Published, published
from arp.domains.argus.involvement.model import Block, Evidence, Finding, Fit, Item, RevenueAmount, SearchRecord, TextSource
from arp.domains.argus.involvement.rules import Activity, newest_rules
from arp.domains.argus.involvement.search import search
from arp.extraction.field_graph import document_evidence, merge_evidence
from arp.grounding import ground_citations
from arp.job_runtime.jobs import enqueue, has_active_job, settings_patch, still_mine
from arp.normalise.value import typed_value
from arp.platform.llm.base import LLMClient
from arp.presets.segment_revenue import build_segment_revenue_schema
from arp.retrieval.index import read_document
from arp.retrieval.sections import Section, sections_of
from arp.schemas.common import Citation, DocumentChunk, SourceDocument
from arp.schemas.datapoints import DataPointSchema, PeriodValue
from arp.schemas.segment_fields import EXTERNAL
from arp.storage.document_store import DocumentContentStore

logger = logging.getLogger(__name__)

JOB = "involvement_collect"
NAMESPACE = "involvement_evidence"
KEPT = "involvement_evidence_kept"  # the collections a newer one replaced: <company>:<year>:<version>
_HYPOTHESIS = "The company earns revenue from {}."
_NOTES_QUERY = "What each reportable segment does and sells, its revenue, and other revenue"
_NOTES_WORDS = ["reportable segments", "segment information", "segment reporting", "revenue by segment", "segment description", "other revenue"]
_SEGMENT_WORDS = ["products", "customers", "manufactures"]
_SEGMENT_PASSAGES = 4
_NOTE_HEADING = re.compile(
    r"^\W*[\d.]*\W*(reported|reportable|operating|business) segments?\b|\bsegment(al)? (reporting|information)\b"
    r"|\b(notes?|information) (on|to|by|about) (the )?((operating|business) )?segments?\b|segmentbericht", re.I)
_NOTE_SECTIONS = 8
_SECTION_CHARS = 3500  # about a page
_SORTS_AT_ONCE = 4


class CannotCollect(ValueError):
    """A collection cannot start as things are; the message says why."""


@dataclass(frozen=True)
class Tools:
    settings: Settings
    llm: LLMClient
    store: DocumentContentStore
    schema: DataPointSchema  # `sch_involvement_activities`: the meaning and the rules of the answers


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


def _canonical(value: float | None, unit: str | None) -> RevenueAmount | None:
    """An amount as the model read it, in the unit the published segment revenue has."""
    if value is None:
        return None
    field = next(f for f in build_segment_revenue_schema().fields if f.field_id == EXTERNAL)
    typed = typed_value(field, PeriodValue(value=value, unit_text=unit), fiscal_year_end=None)
    return None if typed.canonical_value is None else RevenueAmount(value=float(typed.canonical_value), unit=typed.canonical_unit)


def _quoted(quote: str, report: SourceDocument | None, chunks: list[DocumentChunk], year: int) -> tuple[str | None, TextSource]:
    """The quote when a passage the model saw holds it word for word, with the page it stands on."""
    if report is None:
        return None, TextSource()
    cited = Citation(doc_id=report.doc_id, doc_type=report.doc_type, quote=quote)
    (found,) = ground_citations([cited], {report.doc_id: report}, 1.0, passages={c.chunk_id: c for c in chunks})
    return (quote, TextSource(doc_id=report.doc_id, doc_year=year, page=found.page)) if found.grounded else (None, TextSource())


def build_blocks(facts: Published, draft: reading.SegmentsDraft, report: SourceDocument | None, chunks: list[DocumentChunk]) -> list[Block]:
    names = [s.name for s in facts.segments]
    quotes = {line.number: line.quote for line in draft.segments if reading.describes(line.quote, names)}
    blocks = []
    for n, segment in enumerate(facts.segments, 1):
        found, source = _quoted(quotes.get(n, ""), report, chunks, facts.year)
        blocks.append(Block(id=f"segment-{n}", kind="segment", segment=segment.name, text=found, source=source, nace=segment.nace, amount=segment.amount))
    by_number = dict(enumerate(facts.segments, 1))
    for n, other in enumerate(draft.others, 1):
        found, source = _quoted(other.quote, report, chunks, facts.year)
        within = by_number.get(other.segment_number)
        blocks.append(Block(id=f"other-{n}", kind="other", segment=within and within.name, text=found, source=source,
                            nace=within.nace if within else [], amount=_canonical(other.value, other.unit)))
    every = sorted({code for s in facts.segments for code in s.nace})
    return [*blocks, Block(id="profile", kind="profile", text=facts.profile, source=facts.profile_source, nace=every)]


def _name(heading: str) -> str:
    """The letters and digits of a heading or a segment name, without its number: a line break in a PDF table leaves spaces and
    control characters in a name, and older readings hold "&amp;"."""
    return re.sub(r"^[\W\d_]+|[\W_]+", "", unescape(heading)).lower()


def _headed_sections(report: SourceDocument, segments: list[str]) -> list[DocumentChunk]:
    """The text under the headings that announce the segment note, then under those that are a segment's name. The searches
    rank by words, and tables full of them push out the note's own text."""
    def with_text(section: Section) -> bool:
        body = report.full_text[section.char_start:section.char_end].strip("# \n")
        return section.kind == "text" and len(body) > len(section.heading)

    sections = [s for s in sections_of(report) if with_text(s)]
    found = [s for s in sections if _NOTE_HEADING.search(s.heading)][:_NOTE_SECTIONS]
    for name in map(_name, segments):
        found += [s for s in sections if _name(s.heading) == name and s not in found][:_SEGMENT_PASSAGES]
    out = []
    for s in found:
        end = min(s.char_end, s.char_start + _SECTION_CHARS)
        out.append(DocumentChunk(chunk_id=f"section_{s.ordinal}", doc_id=report.doc_id, company_id=report.company_id, doc_type=report.doc_type,
                                 section=s.heading, page=s.page_start, text=report.full_text[s.char_start:end], char_start=s.char_start, char_end=end))
    return out


def _segment_passages(company_id: UUID, facts: Published, tools: Tools) -> tuple[SourceDocument | None, list[DocumentChunk]]:
    """The year's annual report and its passages on the segments: the sections their headings name, and what the search finds for
    all segments and for each by name: one query for all finds mostly tables. The report is read as the search reads it; another
    reading would become the current one and could hide the report from every search. Only a report no search finds yet is
    indexed here."""
    documents = company_documents(company_id)
    if (row := documents.report(facts.year)) is None:
        return None, []
    report = read_document(row, tools.store, documents.indexed.get(row.doc_id))
    if report is None:
        return None, []

    def passages(query: str, words: list[str], count: int) -> list[DocumentChunk]:
        by_words = tools.settings.model_copy(update={"evidence_profile": "fulltext", "evidence_max_chunks": count})
        return document_evidence([report], query, words, by_words)

    found = [passages(_NOTES_QUERY, _NOTES_WORDS, tools.settings.evidence_max_chunks),
             *(passages(query, [s.name, *words], _SEGMENT_PASSAGES) for s in facts.segments for query, words in (
                 (s.name, []),  # the segment's own chapter; the second one finds the sentence in the notes
                 (f"The {s.name} segment comprises, develops, manufactures, produces and sells", _SEGMENT_WORDS)))]
    return report, [*_headed_sections(report, [s.name for s in facts.segments]), *merge_evidence(found, sum(map(len, found)))]


async def _blocks(company_id: UUID, name: str, facts: Published, tools: Tools) -> tuple[list[Block], list[Finding]]:
    """The segment and revenue notes come from the year's annual report; without it only the profile has a text."""
    report, chunks = await asyncio.to_thread(_segment_passages, company_id, facts, tools)
    if not chunks:
        return build_blocks(facts, reading.SegmentsDraft(), None, []), []
    draft, findings = await reading.read_segments(name, [s.name for s in facts.segments], chunks, tools.llm, tools.schema)
    return build_blocks(facts, draft, report, chunks), findings


# --- fit and search -------------------------------------------------------------------------------------------------


def with_entailment(fits: list[Fit], blocks: list[Block], activities: list[Activity]) -> list[Fit]:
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


async def _sorted(name: str, activity: Activity, record: SearchRecord, tools: Tools, gate: asyncio.Semaphore) -> SearchRecord:
    if not record.passages:
        return record
    async with gate:
        try:
            return record.model_copy(update={"passages": await reading.sort_passages(name, activity, record.passages, tools.llm, tools.schema)})
        except Exception:  # the passages stay open, which a verdict never reads as "not involved"
            logger.exception("The passages about %s of %s were not sorted.", activity.id, name)
            return record


async def _searches(name: str, documents: CompanyDocuments, year: int, activities: list[Activity], tools: Tools) -> list[SearchRecord]:
    gate = asyncio.Semaphore(_SORTS_AT_ONCE)
    records = [await asyncio.to_thread(search, a, documents, year) for a in activities]
    return list(await asyncio.gather(*(_sorted(name, a, r, tools, gate) for a, r in zip(activities, records, strict=True))))


# --- the collection -------------------------------------------------------------------------------------------------


def share_findings(schema: DataPointSchema, found: list[Item], activities: list[Activity]) -> list[Finding]:
    """The computed shares of the items against the rules of the schema; nothing is asked and no item changes."""
    fields = {f.field_id for f in schema.fields}
    rows = [Row(f"{i.id}", {f"inv_{i.activity}_share_pct": share}) for i in found for share in (i.share_low_pct, i.share_high_pct) if share is not None]
    out = [Finding(row=x.row, field_id=x.field_id, rule=x.rule, level=x.level, sentence=x.sentence) for x in check_answers(schema, rows)]
    return out + [Finding(row=a.id, field_id=f"inv_{a.id}", rule="no_schema_field", level=3, sentence=f"{a.name} has no field in the schema") for a in activities if f"inv_{a.id}" not in fields]


def _join(old: dict | None, new: Evidence, facts: Published, activities: list[Activity], schema: DataPointSchema) -> dict:
    before = Evidence.model_validate(old) if old else None
    if before:
        new.fits, new.dropped_corrections = merge.keep_corrections(new.fits, new.blocks, before)
    new.items = merge.keep_items(items.all_items(new, facts.revenue, activities), before.items if before else [])
    new.findings = [*new.findings, *share_findings(schema, new.items, activities)]
    return new.model_dump(mode="json")


def _replace(dsn: str, key: str, joined: Callable[[dict | None], dict]) -> None:
    """Stores the new collection, and keeps the one it replaces whole in the same transaction."""
    with transaction(dsn) as s:
        def replaced(old: dict | None) -> dict:
            if old is not None:
                version = s.get_one(m.AppDocument, (NAMESPACE, key)).version
                JsonDocumentRepo(dsn, KEPT).update(f"{key}:{version}", lambda _: old, s)
            return joined(old)

        JsonDocumentRepo(dsn, NAMESPACE).update(key, replaced, s)


async def collect(company_id: UUID, tools: Tools) -> None:
    facts = await asyncio.to_thread(published, company_id)
    if facts is None:  # taken back between the request and the job
        raise CannotCollect("Extract revenue by segment first.")
    with transaction(tools.settings.postgres_dsn) as s:
        name = s.get_one(m.Company, company_id).name
    activities = newest_rules(tools.settings.postgres_dsn).activities
    blocks, findings = await _blocks(company_id, name, facts, tools)
    fits = await reading.read_fits(name, blocks, activities, tools.llm, tools.schema)
    fits = await asyncio.to_thread(with_entailment, fits, blocks, activities)
    documents = await asyncio.to_thread(company_documents, company_id)
    searches = await _searches(name, documents, facts.year, activities, tools)
    evidence = Evidence(
        company_id=str(company_id), year=facts.year, collected_at=datetime.now(UTC).isoformat(), group_revenue=facts.group,
        consolidation=facts.consolidation, blocks=blocks, fits=fits, searches=searches,
        documents=await asyncio.to_thread(searched_documents, documents, tools.store), items=[],
        activity_hashes={a.id: a.content_hash for a in activities}, findings=findings)
    if still_mine():
        _replace(tools.settings.postgres_dsn, f"{company_id}:{facts.year}", lambda old: _join(old, evidence, facts, activities, tools.schema))
