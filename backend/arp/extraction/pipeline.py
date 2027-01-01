from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import httpx

from arp.checks.climate_math import ghg_values_by_year
from arp.checks.cross_source import Reference
from arp.checks.field_rules import SchemaRule
from arp.checks.prior_period import open_restatement_candidates
from arp.checks.runner import CheckContext, check_record
from arp.config import Settings
from arp.db.fields import SchemaRegistry, SchemaVersionConflict, UnreleasedFieldError
from arp.db.runs import RunStore
from arp.extraction.aggregator import no_evidence_field
from arp.extraction.checked_group import bundles, extract_checked_group
from arp.extraction.computed import add_computed_rows, latest_past
from arp.extraction.corrections import apply_corrections
from arp.extraction.critical_review import review_values
from arp.extraction.derived import evaluate_derived
from arp.extraction.evidence_gate import gate_run
from arp.extraction.extractor_agent import extract_group
from arp.extraction.field_graph import (
    MAX_END_DRIFT_DAYS,
    CheckedField,
    days_apart,
    extract_one_field,
    merge_evidence,
    reading_evidence,
)
from arp.extraction.model_roles import effective_models
from arp.extraction.object_extraction import ObjectRun, extract_object_type
from arp.extraction.page_evidence import PageChunk, with_images
from arp.extraction.plan_extraction import extract_plan, plan_evidence
from arp.extraction.pre_steps import prepare_company
from arp.extraction.project_review import apply_project_review_rows
from arp.extraction.routing import route
from arp.extraction.rule_questions import answer_questions
from arp.extraction.run_outputs import write_documents, write_outputs
from arp.extraction.run_rules import RunRules
from arp.extraction.second_reading import read_again, rules_to_keep, with_rules
from arp.extraction.segment_extraction import extract_segments
from arp.extraction.steps import StepSettings
from arp.ingestion.esef import esef_fact_sources
from arp.ingestion.registry import DocumentSourceRegistry
from arp.ingestion.xbrl import ChainedFactSource, FactSource, XbrlFactSource
from arp.ingestion.xbrl_models import fiscal_year_of
from arp.job_runtime import run_trace, trace
from arp.job_runtime.batch_runner import run_company_batch
from arp.job_runtime.history import RunHistory
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.step_tally import record_call_cost
from arp.llm.factory import build_llm_client
from arp.normalise.units import convert
from arp.planning.applicability import plan_fields
from arp.planning.doc_routing import input_hash, route_documents
from arp.planning.entity_check import confirm_entity
from arp.planning.periods import plan_periods, union_planned
from arp.platform.cost_tracker import combine_usage, estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import CompanyRef, DocType, DocumentChunk, MatchStatus, SourceDocument
from arp.schemas.datapoints import (
    CheckResult,
    DataPointSchema,
    ExtractedField,
    ExtractionRecord,
    FieldDefinition,
    FieldQuality,
    FieldStatus,
    is_failing,
)
from arp.schemas.issuer import issuer_key
from arp.schemas.object_types import ObjectType
from arp.schemas.review import field_item_key, period_key
from arp.schemas.segment_fields import canonical_id as segment_field
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.xbrl_store import XbrlStore
from arp.transition_data.benchmarks import load_benchmarks, sector_for_isic
from arp.transition_data.presets import plan_actions as plan_preset
from arp.transition_data.presets.plan import SCHEMA_ID as TRANSITION_PLAN_SCHEMA_ID

logger = logging.getLogger(__name__)


_GHG_TABLE_KEYS = {f"tp_h_scope{n}_emissions": f"scope{n}_mt" for n in (1, 2, 3)}


def _ghg_table_values(kept: list[SourceDocument]) -> dict[str, dict[int, float]]:
    """Scope 1/2/3 per year from the kept documents' GHG tables, in MtCO2e; the first document with a value wins."""
    out: dict[str, dict[int, float]] = {}
    for d in kept:
        for key, years in ghg_values_by_year(d.full_text, d.table_spans).items():
            for year, value in years.items():
                out.setdefault(key, {}).setdefault(year, value)
    return out


def build_references(
    fields: list[ExtractedField],
    *,
    facts: FactSource | None,
    history: RunHistory | None,
    published: dict[str, tuple[float, str | None]],
    company_id: str,
    issuer_key: str,
    specs: dict[str, FieldDefinition],
    table_values: dict[str, dict[int, float]] | None = None,
) -> dict[str, list[Reference]]:
    """E39: other-source values per item key. A tagged field is checked against the text value an
    earlier run extracted; an extracted one against the filer's tagged fact (SEC or ESEF) for the same period."""
    out: dict[str, list[Reference]] = {}
    for f in fields:
        if f.period_end is None:
            continue
        key = field_item_key(issuer_key, f.field_id, period_key(f))
        refs = out.setdefault(key, [])
        spec = specs.get(f.field_id)
        if f.method == "tagged":
            prior = [r for r in (history.last_rows(company_id, f.field_id) if history else [])
                     if r.get("period_end") == f.period_end and r.get("method") != "tagged"
                     and r.get("canonical_value") is not None]
            if prior:
                refs.append(Reference(source="text", value=prior[-1]["canonical_value"], unit=prior[-1].get("canonical_unit")))
        elif spec and spec.xbrl_tags and facts:
            fact = facts.fact_for_tags(spec.xbrl_tags, fiscal_year=fiscal_year_of(f.period_end))
            if fact and fact.period_end and days_apart(fact.period_end, f.period_end) <= MAX_END_DRIFT_DAYS:
                # In the field's own unit; a conversion that fails (FX, unknown unit) means no reference.
                c = convert(fact.value, fact.unit, spec.unit) if spec.unit else None
                if c is None:
                    refs.append(Reference(source="tagged", value=fact.value, unit=fact.unit))
                elif c.value is not None and not c.ambiguous:
                    refs.append(Reference(source="tagged", value=c.value, unit=spec.unit))
        scope_key = _GHG_TABLE_KEYS.get(f.field_id)
        if scope_key and table_values:
            mt = table_values.get(scope_key, {}).get(int(f.period_end[:4]))
            if mt is not None:
                refs.append(Reference(source="table", value=mt * 1_000_000, unit="tCO2e"))
        if key in published:
            refs.append(Reference(source="published", value=published[key][0], unit=published[key][1]))
    return {k: v for k, v in out.items() if v}


def _published_values(settings: Settings, issuer_key_: str) -> dict[str, tuple[float, str | None]]:
    try:
        from arp.publish.facts import PublishStore
        from arp.publish.reader import facts_as_of
        from arp.schemas.common import now_iso

        facts = facts_as_of(PublishStore(settings.postgres_dsn), now_iso(), issuer_key=issuer_key_)
    except Exception as exc:  # a Postgres failure never fails the extraction
        logger.warning("Published values unavailable for %s: %s", issuer_key_, exc)
        return {}
    return {x.item_key: (x.canonical_value, x.canonical_unit) for x in facts if x.canonical_value is not None}


def _reading_settings(settings: Settings) -> dict:
    """What a person can change about finding the passages, only where it differs from the app's default: values stored
    before these settings counted keep their hash."""
    names = ["pdf_parser", "evidence_max_chunks", "evidence_profile", "rerank_enabled"]
    if settings.rerank_enabled or settings.evidence_profile == "rerank":
        names += ["rerank_model", "evidence_rerank_top"]
    return {n: getattr(settings, n) for n in names if getattr(settings, n) != Settings.model_fields[n].default}


def input_settings(settings: Settings) -> dict:
    """The settings that go into a field's input hash."""
    return {
        **_reading_settings(settings),
        "llm_model": settings.llm_model,
        "llm_verifier_model": settings.llm_verifier_model,
        # only when they differ from the verifier's model, which they follow by default: a resume restates them
        **({"adjudicator_model": settings.adjudicator_model} if settings.adjudicator_model not in (None, settings.llm_verifier_model) else {}),
        **({"vision_model": settings.vision_model}
           if settings.vision_fallback_enabled and settings.vision_model not in (None, settings.llm_verifier_model) else {}),
        "grounding_fuzzy_threshold": settings.grounding_fuzzy_threshold,
        "confidence_review_threshold": settings.confidence_review_threshold,
        "hybrid_retrieval_enabled": settings.hybrid_retrieval_enabled,
        "retrieval_backend": "bm25",
        "xbrl_facts_enabled": settings.xbrl_facts_enabled,
        **({"extraction_group_size": settings.extraction_group_size} if settings.extraction_group_size > 1 else {}),
        # only when on, so turning it on doesn't change every existing hash
        **({"vision_fallback_enabled": True} if settings.vision_fallback_enabled else {}),
        **({"section_chunking_enabled": True} if settings.section_chunking_enabled else {}),
        **({"context_headers_enabled": True} if settings.context_headers_enabled else {}),
        **({"tree_context_enabled": True} if settings.context_headers_enabled and settings.tree_context_enabled else {}),
        **({"small_to_big_enabled": True} if settings.small_to_big_enabled else {}),
        **({"evidence_gate_model": settings.evidence_gate_model} if settings.evidence_gate_enabled else {}),
        # two former settings at their last default, in their old order: without them every stored value would be read again
        **({"evidence_reading": "checked", "checked_read_together": "all", "checked_fields_per_call": settings.checked_fields_per_call,
            "checked_ask_again": False} if settings.evidence_reading == "checked" else {}),
        **({"checked_fill_rows": True} if settings.evidence_reading == "checked" and settings.checked_fill_rows else {}),
        **({"second_model": settings.second_model} if settings.second_model is not None else {}),
        **({"evidence_reading": "pages", "evidence_max_pages": settings.evidence_max_pages} if settings.evidence_reading == "pages" else {}),
    }


class ExtractionRecordResult:
    def __init__(self, record: ExtractionRecord, usage: LLMUsage, cost_usd: float) -> None:
        self.record = record
        self.usage = usage
        self.cost_usd = cost_usd


def _moved_from(row: dict) -> str | None:
    """The field R4 moved this stored row from, or None."""
    return next((c.get("original") for c in row.get("corrections", [])
                 if c.get("rule") == "planned_move" and c.get("attribute") == "field_id"), None)


def _explain_what_stands(traces: dict | None, read_twice: dict, fields: list[ExtractedField]) -> None:
    """The walkthrough explains the second reading of a field where that one was kept."""
    for f in fields if traces is not None else []:
        if f.second_reading and f.second_reading.used and f.field_id in read_twice:
            traces["fields"][f.field_id] = read_twice[f.field_id]


def _record_skipped(traces: dict | None, field_id: str, reason: str, not_found_reason: str | None = None) -> None:
    if traces is not None:
        traces.setdefault("fields", {})[field_id] = trace.field_entry(
            field_id, skipped=reason, not_found_reason=not_found_reason
        )


def _reuse_rows(rows: list[dict], history: RunHistory, company_id: str) -> list[ExtractedField]:
    run = history.last_run_id(company_id)
    return [ExtractedField.model_validate(r).model_copy(
        update={"reused_from_run": run, "checks": [], "route_reasons": [], "route": None}) for r in rows]


async def _load_company_documents(
    company: CompanyRef,
    registry: DocumentSourceRegistry,
    documents: list[SourceDocument] | None,
    history: RunHistory | None,
    identifier_map: IdentifierMapStore | None,
) -> tuple[list[SourceDocument], list[dict], dict[str, SourceDocument], bool]:
    if documents is None:
        documents = await registry.fetch_all(company)
    documents = [confirm_entity(d, company, identifier_map) for d in documents]
    released = history.released_documents() if history else set()
    for d in documents:
        if (company.company_id, d.content_key) in released:  # a human released it from a held list
            d.match_status = MatchStatus.CONFIRMED
    documents_by_id = {d.doc_id: d for d in documents}  # all docs, held ones included
    kept = [d for d in documents if d.match_status != MatchStatus.MISMATCH]
    held = [
        {
            "doc_id": d.doc_id, "title": d.title, "covered_entity": d.covered_entity, "match_status": d.match_status.value,
            "content_key": d.content_key, "parser_version": d.parser_version, "doc_type": d.doc_type.value,
        }
        for d in documents
        if d.match_status == MatchStatus.MISMATCH
    ]
    return kept, held, documents_by_id, bool(documents) and not kept


def _plan_company_fields(
    schema: DataPointSchema, company: CompanyRef, *, all_held: bool, traces: dict | None,
) -> tuple[list[FieldDefinition], list[ExtractedField]]:
    to_extract, fields = plan_fields(schema, company)
    for f in fields:  # an all-held company's entries below replace these
        _record_skipped(traces, f.field_id, "not_applicable")
    to_extract = [f for f in to_extract if not f.derived_rule and not f.computed_from]  # derived and computed fields never reach the LLM graph
    if all_held:  # nothing left to extract from: every field is a held no-evidence row
        fields = [no_evidence_field(f)[0].model_copy(update={"not_found_reason": None if f.derived_rule or f.computed_from else "held"})
                  for f in schema.fields]
        to_extract = []
        for f in schema.fields:  # no facts are fetched for an all-held company, so none is tagged
            _record_skipped(
                traces, f.field_id, "derived" if f.derived_rule or f.computed_from else "documents_held",
                None if f.derived_rule or f.computed_from else "held",
            )
    return to_extract, fields


async def _load_fact_source(
    company: CompanyRef,
    to_extract: list[FieldDefinition],
    kept: list[SourceDocument],
    xbrl_source: XbrlFactSource | None,
    settings: Settings,
) -> FactSource | None:
    if not (settings.xbrl_facts_enabled and any(f.xbrl_tags for f in to_extract)):
        return None
    sec: list[FactSource] = []
    if xbrl_source is not None:
        try:
            cik = await xbrl_source.resolve_cik(company.cik, company.ticker)
            if cik and (sec_facts := await xbrl_source.fact_source(cik)):
                sec.append(sec_facts)
        except httpx.HTTPError as exc:  # no facts: the tagged fields are extracted as before
            logger.warning("XBRL facts unavailable for %s: %s", company.company_id, exc)
    esef = await asyncio.to_thread(esef_fact_sources, kept)
    sources = esef + sec if not company.cik else sec + esef  # ESEF first for a non-US filer
    return ChainedFactSource(sources) if sources else None


async def _gather_all(*awaitables):
    """Awaits every one, then raises the first failure: a failing field never cancels its siblings, so the ones that
    finished have stored their checkpoints before the company fails."""
    results = await asyncio.gather(*awaitables, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result
    return results


def _shared_evidence(rankings: list[list[DocumentChunk]], settings: Settings, source: dict[str, int]) -> list[DocumentChunk]:
    """The group's evidence: twice what one field gets, counted apart for pages and passages."""
    pages = [[c for c in r if isinstance(c, PageChunk)] for r in rankings]
    passages = [[c for c in r if not isinstance(c, PageChunk)] for r in rankings]
    return [*merge_evidence(pages, settings.evidence_max_pages * 2, source),
            *merge_evidence(passages, settings.evidence_max_chunks * 2, source)]


async def _extract_field_group(
    items: list[tuple[FieldDefinition, str | None, list[ExtractedField]]],
    *,
    company: CompanyRef,
    kept: list[SourceDocument],
    llm: LLMClient,
    settings: Settings,
    planned_periods: list[str],
    limit: asyncio.Semaphore,
    traces: dict | None,
    extract_field,
) -> list[LLMUsage]:
    """One extract call for the group over its fields' merged evidence; each field is then verified,
    adjudicated and grounded on its own. A field the group call left out, or a failed group call,
    falls back to the field's own extract call. A field with excluded keywords always gets its own call: the merged
    evidence may hold a passage it must not read."""
    own = [i for i in items if i[0].exclusion_keywords]
    items = [i for i in items if not i[0].exclusion_keywords]
    explains = [None if traces is None else {} for _ in items]  # recorded only for the walkthrough trace
    evidence = await asyncio.gather(*(asyncio.to_thread(reading_evidence, f, kept, settings, None, ex)
                                      for (f, _, _), ex in zip(items, explains, strict=True)))
    source: dict[str, int] = {}
    shared = await asyncio.to_thread(with_images, _shared_evidence(evidence, settings, source), kept)
    shared_explain = None
    if traces is not None:  # each passage keeps the scores of the field ranking it was taken from; no near-misses
        first = next((ex for ex in explains if ex and "method" in ex), None)
        shared_explain = {**(first or {}), "near_miss_chunks": [],
                          "scores": {cid: explains[i].get("scores", {}).get(cid, {}) for cid, i in source.items()}}
    drafts, usage = {}, None
    asked = [f for (f, _, _), e in zip(items, evidence, strict=True) if e]
    if len(asked) > 1:
        try:
            async with limit, run_trace.field_scope([f.field_id for f in asked], sent=shared):
                drafts, usage = await extract_group(company.name, asked, shared, llm, planned_periods)
        except Exception as exc:  # noqa: BLE001 -- any failure: extract each field on its own, as without grouping
            logger.warning("Group extraction failed for %s, extracting fields one by one: %s", company.company_id, exc)
    if usage:  # a call outside the per-field graph: step 4's running cost would miss it
        record_call_cost(estimate_cost_usd(usage.model or settings.llm_model, usage))
    calls = [extract_field(f, h, slot, (drafts[f.field_id], shared, usage), shared_explain) if f.field_id in drafts
             else extract_field(f, h, slot) for f, h, slot in items]
    calls += [extract_field(f, h, slot) for f, h, slot in own]
    return [*([usage] if usage else []), *(u for us in await _gather_all(*calls) for u in us)]


async def _extract_transition_plans(
    defs: list[FieldDefinition],
    plan_slots: dict[str, list[ExtractedField]],
    *,
    company: CompanyRef,
    schema: DataPointSchema,
    kept: list[SourceDocument],
    llm: LLMClient,
    settings: Settings,
    limit: asyncio.Semaphore,
    traces: dict | None,
) -> list[LLMUsage]:
    """P6: the plan's list fields, one call per transition plan document; no reuse or history. Plans run
    newest first (P1's order) and a later assumption with the same (field, period_end, basis) is dropped:
    it would share the newer one's item key."""
    sector = sector_for_isic(load_benchmarks(), company.isic_code)
    out, seen = [], set()
    # shortcut: fetched_at stands in for first_seen_at (SourceDocument has no upload time); add it if ties matter
    plans = sorted((d for d in kept if d.doc_type == DocType.TRANSITION_PLAN),
                   key=lambda d: (d.published_at or "", d.fetched_at), reverse=True)
    for d in plans:
        if not (chunks := await asyncio.to_thread(plan_evidence, defs, d, settings)):
            continue
        drafts = []
        async with limit, run_trace.field_scope([f.field_id for f in defs], sent=chunks):
            rows, usage = await extract_plan(
                company, sector, d, chunks, llm, fields=defs, fuzzy_threshold=settings.grounding_fuzzy_threshold,
                schema_version=f"{schema.schema_id}:v{schema.version}", on_draft=drafts.append,
            )
        out.append(usage)
        record_call_cost(estimate_cost_usd(usage.model or settings.llm_model, usage))
        if traces is not None:
            traces.setdefault("plans", {})[d.doc_id] = {
                "passages": [trace.passage(c) for c in chunks], "extractor": trace.call(usage, drafts[0]),
            }
        for r in rows:
            if r.field_id in plan_preset.ASSUMPTION_FIELDS:
                if (key := (r.field_id, r.period_end, r.basis)) in seen:
                    continue
                seen.add(key)
            plan_slots[r.field_id].append(r)
    return out


async def _extract_segment_rows(
    defs: dict[str, FieldDefinition],
    slots: dict[str, list[ExtractedField]],
    *,
    company: CompanyRef,
    schema: DataPointSchema,
    kept: list[SourceDocument],
    llm: LLMClient,
    settings: Settings,
    limit: asyncio.Semaphore,
) -> list[LLMUsage]:
    """Revenue by segment and critical activity: tagged rows from the XBRL store or one model call, then one
    classification call (`arp/extraction/segment_extraction.py`); no reuse or history."""
    async with limit:
        rows, usages = await extract_segments(
            company, defs, kept, llm, settings, schema_version=f"{schema.schema_id}:v{schema.version}",
            store=XbrlStore(settings.xbrl_dir))
    for usage in usages:
        record_call_cost(estimate_cost_usd(usage.model or settings.llm_model, usage))
    for r in rows:
        slots[r.field_id].append(r)
    return usages


async def _extract_objects(
    run: ObjectRun,
    object_type: ObjectType,
    items: list[tuple[FieldDefinition, str | None, list[ExtractedField]]],
    traces: dict | None,
) -> list[LLMUsage]:
    """All fields of one object type from its shared readings; no reuse, but each field is checkpointed for a resume."""
    result = await extract_object_type(run, object_type, [f for f, _, _ in items])
    for usage in result.usages:
        record_call_cost(estimate_cost_usd(usage.model or run.settings.llm_model, usage))
    if traces is not None:
        traces.setdefault("fields", {}).update(result.traces)
    for field, h, slot in items:
        slot[:] = [r.model_copy(update={"input_hash": h}) for r in result.rows[field.field_id]]  # over a restored checkpoint
        await run_trace.checkpoint_field(field.field_id, [r.model_dump(mode="json") for r in slot])
    return result.usages


async def _restore_checkpoints(
    company_key: str, todo: list[tuple[FieldDefinition, str | None, list[ExtractedField]]]
) -> list[tuple[FieldDefinition, str | None, list[ExtractedField]]]:
    """A resumed company: the fields an earlier attempt finished are filled from their stored result and not run
    again, unless the field's input changed since (a replaced file). Returns the fields still to run."""
    saved = await run_trace.stored_checkpoints(company_key)
    to_run = []
    for item in todo:
        field, input_hash, slot = item
        rows = [ExtractedField.model_validate(r) for r in saved[field.field_id]] if field.field_id in saved else None
        if rows is not None and all(r.input_hash == input_hash for r in rows):
            slot.extend(rows)
        else:
            to_run.append(item)
    return to_run


def _schedule_field_slots(
    to_extract: list[FieldDefinition],
    *,
    schema_id: str,
    company_id: str,
    kept: list[SourceDocument],
    planned_periods: list[str],
    run_settings: dict,
    history: RunHistory | None,
    reuse: bool,
    to_keep: dict[str, list[SchemaRule]],
) -> tuple[
    list[list[ExtractedField]],
    dict[str, list[ExtractedField]],
    list[tuple[FieldDefinition, str | None, list[ExtractedField]]],
    list[tuple[list[ExtractedField], list[dict]]],
    dict[str, str | None],
]:
    # One slot per field, filled in place, so the record keeps the schema's field order.
    slots: list[list[ExtractedField]] = []
    plan_slots: dict[str, list[ExtractedField]] = {}
    todo: list[tuple[FieldDefinition, str | None, list[ExtractedField]]] = []
    moved: list[tuple[list[ExtractedField], list[dict]]] = []  # a re-asked field's slot, and its prior rows R4 moved there
    input_hashes: dict[str, str | None] = {}

    for field in to_extract:
        if (schema_id == plan_preset.SCHEMA_ID and field.field_id not in plan_preset.OPERATES_FIELDS) or segment_field(field):
            slots.append(plan_slots.setdefault(field.field_id, []))  # list fields: their rows come from one call per company or document
            continue
        # the question also names rules other fields hold, which this field's version does not cover
        rules = {"rules": [r.sentence for r in to_keep[field.field_id]]} if field.field_id in to_keep else {}
        h = input_hashes[field.field_id] = input_hash(field, route_documents(field, kept), planned_periods, {**run_settings, **rules})
        prior = history.last_rows(company_id, field.field_id) if reuse and h and not field.object_type else []
        if prior and history.last_rejected(company_id, field.field_id):
            prior = []  # a human rejected the last answer: ask again rather than reuse it
        # shortcut: rows with failing non-rule checks re-extract; strip check-derived notes instead if that costs too many calls
        if prior and all(
            r.get("input_hash") == h and (r.get("provenance") or {}).get("field_version") == field.version
            # a row R4 moved here came from another field's answer: re-asking this field cannot fix its checks
            and (_moved_from(r)
                 or not any(  # a rule failure is a reviewer prompt, not a reason to re-ask the model
                     is_failing(res) and not res.check_id.startswith("rule.")
                     for res in map(CheckResult.model_validate, r.get("checks", []))
                 ))
            for r in prior
        ):
            slots.append(_reuse_rows(prior, history, company_id))
            continue
        slots.append([])
        todo.append((field, h, slots[-1]))
        if carry := [r for r in prior if _moved_from(r)]:
            moved.append((slots[-1], carry))
    return slots, plan_slots, todo, moved, input_hashes


def _route_and_derive(
    schema: DataPointSchema,
    fields: list[ExtractedField],
    *,
    qualities: dict[tuple[str, int], FieldQuality] | None,
    all_held: bool,
    trial: bool,
    traces: dict | None,
) -> list[ExtractedField]:
    specs = {f.field_id: f for f in schema.fields}

    def _route(f: ExtractedField) -> ExtractedField:
        spec = specs[f.field_id]
        quality = (qualities or {}).get((spec.field_id, spec.version)) or FieldQuality(field_id=spec.field_id, version=spec.version)
        r = route(f, quality, spec, held="entity_mismatch" if all_held else None, trial=trial)
        return f.model_copy(update={"route": r.kind, "route_reasons": r.reasons})

    routed = [_route(f) for f in fields]
    # Derived rows come last, from the routed inputs: an input that failed a check or is not auto-accepted
    # holds the derived row back. A rule skipped by applicability or an all-held run already has its row.
    # First row per field_id: latest period.
    by_id: dict[str, ExtractedField] = {}
    for f in routed:
        by_id.setdefault(f.field_id, f)
    for d in schema.fields:
        if d.derived_rule and d.field_id not in by_id:
            by_id[d.field_id] = row = _route(evaluate_derived(d, by_id))
            routed.append(row)
            _record_skipped(traces, d.field_id, "derived")
    return routed


def _role_client(role: str, model: str | None, settings: Settings, fallback: LLMClient | None) -> LLMClient | None:
    """A recorded client on `model` for a role that names its own; else `fallback` (the verifier's, already recorded)."""
    if not model:
        return fallback
    client = build_llm_client(settings, model=model, verifier=True,
                              cache_refresh=settings.llm_cache_refresh or settings.llm_verifier_cache_refresh)
    return run_trace.recording(client, role, model)


async def _extract_company(
    company: CompanyRef,
    schema: DataPointSchema,
    *,
    registry: DocumentSourceRegistry,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    settings: Settings,
    documents: list[SourceDocument] | None = None,
    history: RunHistory | None = None,
    identifier_map: IdentifierMapStore | None = None,
    qualities: dict[tuple[str, int], FieldQuality] | None = None,
    trial: bool = False,
    xbrl_source: XbrlFactSource | None = None,
    field_limit: asyncio.Semaphore | None = None,
    corrections: bool = False,
    traces: dict | None = None,
    project_review: dict | None = None,
    run_id: str = "",
) -> ExtractionRecordResult:
    """`documents`, when supplied, skips the registry fetch -- for callers
    (like the revenue-exposure resolver) that already fetched a company's
    documents once and are running several ad hoc single-field schemas
    against the same company, so a fresh fetch per field isn't repeated.

    `verifier_llm` defaults to `llm` only for callers that don't supply a
    separate model (see `extract_one_field`).

    `qualities` maps (field_id, version) to its first-audit record; a missing
    entry is unaudited, so that field's values route to review.

    `trial` routes every non-held row to review.

    `corrections` applies the auto-corrections (R1-R4) before the record checks.

    `xbrl_source` (with settings.xbrl_facts_enabled): the company's XBRL facts
    are fetched once and fields with `xbrl_tags` take their tagged values first. Facts in an
    ESEF filing among the documents count too: ahead of SEC's for a non-US filer.

    Fields are extracted concurrently. `field_limit` caps field graphs in flight; a run shares
    one across its companies so the cap is run-wide. Defaults to max_concurrent_llm_calls per call.

    `project_review` (a project run's `{"sample_pct", "always_review_fields"}`) sends some auto-accepted values to review
    after routing; `run_id` seeds its sample.

    `traces`, when supplied, is filled with the company's walkthrough trace: `fields` (an entry per field processed
    this run; reused fields add none) and `plans` (per plan document). Built from values already held: no extra call."""
    async with run_trace.company_stage("read"):
        kept, held, documents_by_id, all_held = await _load_company_documents(
            company, registry, documents, history, identifier_map
        )
    usages: list[LLMUsage] = []
    to_extract, fields = _plan_company_fields(schema, company, all_held=all_held, traces=traces)
    to_keep = rules_to_keep(schema)
    to_extract = [with_rules(f, to_keep[f.field_id]) if f.field_id in to_keep else f for f in to_extract]
    key, scheme = issuer_key(company, identifier_map)
    recorded = history.recorded_periods(key) if history else set()
    for d in kept:
        d.period_plan = plan_periods(d, fiscal_year_end=company.fiscal_year_end, recorded=recorded)
    planned_periods = union_planned(kept)
    run_settings = input_settings(settings)
    # A cache refresh asks for fresh answers: never reuse then.
    reuse = history is not None and not (settings.llm_cache_refresh or settings.llm_verifier_cache_refresh)

    facts = await _load_fact_source(company, to_extract, kept, xbrl_source, settings)
    adjudicator_llm = _role_client("adjudicator", settings.adjudicator_model, settings, verifier_llm)
    vision_llm = _role_client("vision", settings.vision_model, settings, verifier_llm)
    limit = field_limit or asyncio.Semaphore(settings.max_concurrent_llm_calls)

    async def _read(field: FieldDefinition, h: str | None, **options) -> tuple[list[ExtractedField], list[LLMUsage]]:
        async with limit:
            extracted, _needs_review, field_usages = await extract_one_field(
                company.name,
                field,
                documents=kept,
                documents_by_id=documents_by_id,
                llm=llm,
                verifier_llm=verifier_llm,
                adjudicator_llm=adjudicator_llm,
                vision_llm=vision_llm,
                settings=settings,
                fuzzy_threshold=settings.grounding_fuzzy_threshold,
                confidence_review_threshold=settings.confidence_review_threshold,
                schema_version=f"{schema.schema_id}:v{schema.version}",
                fiscal_year_end=company.fiscal_year_end,
                planned_periods=planned_periods,
                **options,
            )
        return [f.model_copy(update={"input_hash": h}) for f in extracted], field_usages

    async def _extract(field: FieldDefinition, h: str | None, slot: list[ExtractedField], grouped=None, grouped_explain=None,
                       checked: CheckedField | None = None) -> list[LLMUsage]:
        rows, field_usages = await _read(
            field, h, facts=facts, grouped=grouped, grouped_explain=grouped_explain, checked=checked,
            trace_sink=None if traces is None else traces.setdefault("fields", {}))
        slot.extend(rows)
        await run_trace.checkpoint_field(field.field_id, [r.model_dump(mode="json") for r in rows])
        return field_usages

    slots, plan_slots, todo, moved, input_hashes = _schedule_field_slots(
        to_extract,
        schema_id=schema.schema_id,
        company_id=company.company_id,
        kept=kept,
        planned_periods=planned_periods,
        run_settings=run_settings,
        history=history,
        reuse=reuse,
        to_keep=to_keep,
    )
    to_run = await _restore_checkpoints(company.company_id, todo)
    unread_types = {f.object_type for f, _, _ in to_run}  # one field without a checkpoint: the whole type is read again
    to_run = [i for i in to_run if not i[0].object_type]
    checked = settings.evidence_reading == "checked"
    size = settings.extraction_group_size or 1
    # code confirms every checked answer on its own, so a high-risk field may share the call
    grouping = [not (f.xbrl_tags and facts) if checked else size > 1 and not f.high_risk and not f.xbrl_tags for f, _, _ in to_run]
    groupable = [t for t, g in zip(to_run, grouping, strict=True) if g]
    pending = [_extract(*t) for t, g in zip(to_run, grouping, strict=True) if not g]
    extract_together = extract_checked_group if checked else _extract_field_group
    pending += [
        extract_together(
            together,
            company=company, kept=kept, llm=llm, settings=settings,
            planned_periods=planned_periods, limit=limit, traces=traces, extract_field=_extract,
        )
        for together in (
            bundles(groupable, settings) if checked else [groupable[i:i + size] for i in range(0, len(groupable), size)])
    ]  # schema order
    if plan_slots:
        plan_defs = [f for f in to_extract if f.field_id in plan_slots and not segment_field(f)]
        segment_defs = {segment_field(f): f for f in to_extract if f.field_id in plan_slots and segment_field(f)}
        if plan_defs:
            pending.append(
                _extract_transition_plans(
                    plan_defs, plan_slots,
                    company=company, schema=schema, kept=kept, llm=llm, settings=settings, limit=limit, traces=traces,
                )
            )
        if segment_defs:
            pending.append(_extract_segment_rows(segment_defs, plan_slots, company=company, schema=schema, kept=kept, llm=llm,
                                                 settings=settings, limit=limit))
    objects = ObjectRun(
        company=company, documents=kept, planned_periods=planned_periods, schema_version=f"{schema.schema_id}:v{schema.version}",
        settings=settings, llm=llm, verifier_llm=verifier_llm, limit=limit)
    pending += [_extract_objects(objects, t, [i for i in todo if i[0].object_type == t.type_id], traces)
                for t in schema.object_types if t.type_id in unread_types]
    for field_usages in await _gather_all(*pending):
        usages.extend(field_usages)
    combine_started = run_trace.now()
    asked = {f.field_id for f, _, _ in todo}
    for slot, rows in moved:  # re-asking this field never yields a moved row; R4 redoes a move only if its source is re-asked
        covered = {r.period_end for r in slot}
        slot.extend(_reuse_rows([r for r in rows if _moved_from(r) not in asked and r.get("period_end") not in covered], history, company.company_id))
    fields.extend(f for slot in slots for f in slot)

    def _corrected(rows: list[ExtractedField]) -> list[ExtractedField]:
        if not corrections:
            return rows
        return apply_corrections(schema, rows, documents_by_id=documents_by_id, fiscal_year_end=company.fiscal_year_end, input_hashes=input_hashes)

    read_twice: dict = {}  # the walkthrough entries of the second readings

    async def _second_reading(field: FieldDefinition) -> list[ExtractedField]:
        rows, field_usages = await _read(field, input_hashes[field.field_id], trace_sink=None if traces is None else read_twice)
        usages.extend(field_usages)
        return [r for r in _corrected(rows) if r.field_id == field.field_id]

    fields = _corrected(fields)  # reused rows already carry theirs; the rules leave a corrected row unchanged
    fields = await read_again(
        CheckContext(company=company, issuer_key=key, schema=schema, documents_by_id=documents_by_id, record_fields=fields),
        {f.field_id: f for f, _, _ in todo if not f.object_type and route_documents(f, kept)}, _second_reading)
    _explain_what_stands(traces, read_twice, fields)

    # In a thread: a sync Postgres read here would stall every other company's LLM calls.
    published = await asyncio.to_thread(_published_values, settings, key)
    check_ctx = CheckContext(
        company=company,
        issuer_key=key,
        schema=schema,
        documents_by_id=documents_by_id,
        record_fields=fields,
        history=history,
        references=build_references(
            fields, facts=facts, history=history, published=published,
            company_id=company.company_id, issuer_key=key, specs={f.field_id: f for f in schema.fields},
            table_values=_ghg_table_values(kept) if any(f.field_id in _GHG_TABLE_KEYS for f in schema.fields) else None,
        ),
    )
    usages.extend(await answer_questions(check_ctx, kept, llm, settings, limit))
    fields = await check_record(schema, fields, check_ctx)
    if settings.critical_review:
        fields, review_usages = await review_values(schema, fields, kept, verifier_llm or llm, settings, limit)
        usages.extend(review_usages)

    fields = _route_and_derive(schema, fields, qualities=qualities, all_held=all_held, trial=trial, traces=traces)
    fields = apply_project_review_rows(fields, project_review, run_id=run_id, company_id=company.company_id)
    # Computed rows come last: from the routed rows, then through the project's always-review and sample rules.
    before = {f.field_id for f in fields}
    fields = await add_computed_rows(
        schema, fields, check_ctx, trial=trial, project_review=project_review, run_id=run_id, company_id=company.company_id,
        report_period=latest_past(d.period_plan.current for d in kept if d.period_plan),
    )
    for f in fields:
        if f.field_id not in before:
            _record_skipped(traces, f.field_id, "derived")
    await run_trace.company_stage_done("combine", combine_started)

    confidences = [f.confidence for f in fields if f.value is not None]
    overall_confidence = sum(confidences) / len(confidences) if confidences else 0.0

    record = ExtractionRecord(
        company_id=company.company_id,
        ticker=company.ticker,
        name=company.name,
        schema_id=schema.schema_id,
        run_id="",  # filled in by caller once run_id is known
        issuer_key=key,
        issuer_scheme=scheme,
        fields=fields,
        overall_confidence=overall_confidence,
        needs_review=any(f.route == "review" for f in fields),
        held_documents=held,
        documents=[
            {
                "doc_id": d.doc_id, "doc_type": d.doc_type.value, "title": d.title, "company_id": d.company_id,
                "content_key": d.content_key, "parser_version": d.parser_version,
                "source_filename": Path(d.local_path).name if d.local_path else None,
            }
            for d in kept
        ],
    )
    # Cost is estimated per-call against the model that actually produced
    # each usage (extractor and verifier can now differ), then summed --
    # not against a single settings.llm_model, which would misprice every
    # verifier call once llm_verifier_model diverges from llm_model.
    cost = sum(estimate_cost_usd(u.model or settings.llm_model, u) for u in usages)
    return ExtractionRecordResult(record, combine_usage(*usages) if usages else LLMUsage(), cost)


def create_extraction_run(
    schema: DataPointSchema, companies: list[CompanyRef], settings: Settings, run_store: RunStore, *, trial: bool = False,
    extra_params: dict | None = None, already_registered: bool = False, run_rules: RunRules | None = None,
) -> str:
    """Registers the schema, then refuses to start unless it is released
    (every field `released`) or the run is a `trial`. The registered copy
    is the run's `schema` input (a snapshot, with `run_rules` in place of the fields' own rules); its `step_settings` input is what it runs with."""
    registered = schema if already_registered else SchemaRegistry(settings.postgres_dsn).save(schema)
    if not trial:
        bad = [f.field_id for f in registered.fields if f.status != FieldStatus.RELEASED]
        if not registered.release_flag or bad:
            raise UnreleasedFieldError(
                f"Schema {registered.schema_id} v{registered.version} is not released"
                + (f"; fields not released: {', '.join(bad)}" if bad else "")
                + ". Release it, or start a trial run."
            )
    job_manager = JobManager(run_store)
    manifest = job_manager.create_run(
        "extraction",
        {
            "schema_id": registered.schema_id,
            "schema_name": registered.name,
            "schema_version": f"{registered.schema_id}:v{registered.version}",
            "trial": trial,
            **({"batch": True} if settings.llm_batch else {}),
            **(extra_params or {}),
            **(run_rules.manifest_params() if run_rules else {}),
        },
        len(companies),
        model=settings.llm_model,
        verifier_model=settings.llm_verifier_model,
        companies=companies,
        models=effective_models(settings),
    )
    used = run_rules.apply(registered) if run_rules else registered
    run_store.put_input(manifest.run_id, "schema", used.model_dump(mode="json"))
    # What the run executes with, whoever created it: a resume keeps these settings (arp.orchestration.resume).
    run_store.put_input(manifest.run_id, "step_settings", StepSettings.effective(settings).model_dump(mode="json"))
    if already_registered and SchemaRegistry(settings.postgres_dsn).changed_since(registered):
        # A draft is replaced until a run uses it, and this one was between reading it and the run's row; now it no longer can be.
        message = f"{registered.name} was changed while the run was starting. Start it again."
        job_manager.finish_run(manifest.run_id, error=message)
        raise SchemaVersionConflict(message)
    return manifest.run_id


def review_items(company: CompanyRef, result: ExtractionRecordResult) -> list[tuple[str, dict]]:
    rec = result.record
    return [
        (
            field_item_key(rec.issuer_key, f.field_id, period_key(f)),
            {
                "item_key": field_item_key(rec.issuer_key, f.field_id, period_key(f)),
                "issuer_key": rec.issuer_key,
                "issuer_scheme": rec.issuer_scheme,
                "company_id": rec.company_id,
                "name": rec.name,
                "schema_id": rec.schema_id,
                "run_id": rec.run_id,
                "field_id": f.field_id,
                "period_end": f.period_end,
                "field": f.model_dump(mode="json"),
                "reason_codes": [str(r) for r in f.review_reasons],
                "route_reasons": f.route_reasons,
            },
        )
        for f in rec.fields
        if f.route == "review" or (f.route is None and f.review_reasons)  # route None: legacy row
    ]


def load_run_schema(run_store: RunStore, run_id: str) -> DataPointSchema | None:
    body = run_store.get_input(run_id, "schema")
    return DataPointSchema.model_validate(body) if body is not None else None


async def execute_extraction_run(
    run_id: str,
    schema: DataPointSchema,
    companies: list[CompanyRef],
    *,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    registry: DocumentSourceRegistry,
    settings: Settings,
    run_store: RunStore,
    xbrl_source: XbrlFactSource | None = None,
) -> str:
    """Orchestrates schema-driven extraction (extractor -> independent
    verifier -> programmatic grounding check -> aggregation) across the
    whole company universe, checkpointed and resumable for 4000+ company
    batches, against an already-created run (see create_extraction_run).
    """
    schema = load_run_schema(run_store, run_id) or schema  # the registered snapshot

    history = RunHistory.load(run_store, exclude_run_id=run_id)
    registry_store = SchemaRegistry(settings.postgres_dsn)
    qualities = {(f.field_id, f.version): registry_store.quality(f.field_id, f.version) for f in schema.fields}
    identifier_map = IdentifierMapStore(settings.postgres_dsn)
    manifest = run_store.load_manifest(run_id)
    trial = bool(manifest and manifest.params.get("trial"))
    project_review = manifest.params.get("project_review") if manifest else None
    field_limit = asyncio.Semaphore(settings.max_concurrent_llm_calls)
    verifier_llm = run_trace.recording(verifier_llm or llm, "verifier", settings.llm_verifier_model)
    llm = run_trace.recording(llm, "extractor", settings.llm_model)

    async def _worker(company: CompanyRef) -> ExtractionRecordResult:
        traces: dict = {}
        company = await prepare_company(
            company, settings=settings, llm=llm, registry=registry, parent_run=(schema.schema_id, run_id)
        )
        result = await _extract_company(
            company, schema, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=settings,
            history=history, identifier_map=identifier_map, qualities=qualities, trial=trial, xbrl_source=xbrl_source,
            field_limit=field_limit, project_review=project_review, run_id=run_id,
            corrections=schema.schema_id not in {TRANSITION_PLAN_SCHEMA_ID, plan_preset.SCHEMA_ID} and not any(map(segment_field, schema.fields)),
            traces=traces,
        )
        trace.write_trace(run_store, run_id, company.company_id, traces)
        result.record.run_id = run_id
        open_restatement_candidates(run_store, run_id, result.record, history)
        return result

    def _write_outputs() -> None:
        """The run's `excel` and `csv` files and the documents it read; none for a run that was stopped."""
        current = run_store.load_manifest(run_id)
        if current is None or current.cancel_requested:
            return
        write_outputs(run_store, run_id, current.params.get("outputs", ["database"]))
        write_documents(run_store, run_id, settings)

    # the evidence gate, when on: one per run, so its breaker spans the run
    with run_trace.attempt(run_store, run_id), gate_run(settings, run_id):
        await run_company_batch(
            run_id,
            companies,
            run_store=run_store,
            worker=_worker,
            result_to_json=lambda r: r.record.model_dump(mode="json"),
            review_items=review_items,
            cost_usd=lambda r: r.cost_usd,
            concurrency=settings.max_concurrent_llm_calls,
            before_finish=_write_outputs,
        )
    return run_id


async def run_extraction(
    schema: DataPointSchema,
    companies: list[CompanyRef],
    *,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    registry: DocumentSourceRegistry,
    settings: Settings,
    run_store: RunStore,
    trial: bool = False,
    xbrl_source: XbrlFactSource | None = None,
) -> str:
    """Convenience wrapper (create + execute in one call) for synchronous
    callers such as the CLI, where blocking until completion is expected."""
    run_id = create_extraction_run(schema, companies, settings, run_store, trial=trial)
    return await execute_extraction_run(
        run_id, schema, companies, llm=llm, verifier_llm=verifier_llm, registry=registry, settings=settings, run_store=run_store,
        xbrl_source=xbrl_source,
    )


def _register_refresh_hooks() -> None:
    from arp.platform.hooks import register_extraction_runner

    def _create(*args, **kwargs):
        return create_extraction_run(*args, **kwargs)

    async def _execute(*args, **kwargs):
        return await execute_extraction_run(*args, **kwargs)

    register_extraction_runner(_create, _execute)


_register_refresh_hooks()
