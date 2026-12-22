"""Compares what the model reads with the value the filer itself tagged in XBRL, so no answer is written by hand."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from arp.config import Settings
from arp.core.stats import wilson
from arp.extraction.field_graph import MAX_END_DRIFT_DAYS, days_apart, fact_for_period
from arp.extraction.pipeline import _extract_company, _load_company_documents, _load_fact_source
from arp.ingestion.esef import ESEF_SUFFIXES
from arp.ingestion.local_files import LocalFileDocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.ingestion.xbrl import XbrlFactSource
from arp.ingestion.xbrl_models import XbrlFact
from arp.normalise.units import lookup_unit
from arp.normalise.value import printed_amount
from arp.planning.periods import plan_periods, union_planned
from arp.platform.llm.base import LLMClient
from arp.platform.storage.indexing_config import IndexingConfig
from arp.retrieval.content_store_factory import content_store_for
from arp.schemas.common import CompanyRef, SourceDocument
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDefinition
from arp.schemas.golden_set import TaggedCompany, TaggedField, TaggedReport
from arp.storage.identifier_map import IdentifierMapStore

DEFAULT_SCHEMA = Path(__file__).parent / "data" / "key_financials.json"
_TOLERANCE = 0.005  # relative
_DOLLARS = {"USD", "CAD", "AUD"}  # a printed "$" can be any of these
# A cash flow statement prints capital expenditure as an outflow, its tag is a positive payment.
_UNSIGNED_TAGS = {
    "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
    "us-gaap:PaymentsToAcquireProductiveAssets",
    "ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
}


async def run_tagged(
    companies: list[CompanyRef],
    *,
    schema: DataPointSchema,
    documents_dir: Path,
    llm: LLMClient,
    verifier_llm: LLMClient | None,
    settings: Settings,
) -> TaggedReport:
    """Extracts every company with tagged values switched off and scores each field that has a tagged value."""
    from arp.retrieval.registry_factory import _xbrl_source  # the same construction the CLI and API use

    source = LocalFileDocumentSource(
        documents_dir,
        content_store=content_store_for(settings),
        max_concurrent_parses=settings.max_concurrent_parses,
        indexing_config=IndexingConfig.from_settings(settings),
    )
    registry = DocumentSourceRegistry([source])
    identifier_map = IdentifierMapStore(settings.postgres_dsn)
    xbrl_source = _xbrl_source(settings)
    reading = settings.model_copy(update={"xbrl_facts_enabled": False})
    outcomes: list[TaggedCompany] = []
    scored: list[TaggedField] = []
    for company in companies:
        kept, *_ = await _load_company_documents(company, registry, await source.fetch(company), None, identifier_map)
        to_read = [d for d in kept if not _is_esef(d)]
        if not to_read:
            outcomes.append(TaggedCompany(company_id=company.company_id, skipped="no documents"))
            continue
        facts = await _tagged_facts(company, schema, kept, to_read, xbrl_source, settings)
        if not facts:
            outcomes.append(TaggedCompany(company_id=company.company_id, skipped="no tagged facts"))
            continue
        result = await _extract_company(
            company, schema, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=reading,
            documents=to_read, identifier_map=identifier_map,
        )
        outcomes.append(TaggedCompany(company_id=company.company_id, cost_usd=result.cost_usd))
        scored += [score(company.company_id, field, fact, result.record.fields) for field, fact in facts]
    return _report(schema, settings, outcomes, scored)


def _is_esef(document: SourceDocument) -> bool:
    return bool(document.local_path) and Path(document.local_path).suffix.lower() in ESEF_SUFFIXES


async def _tagged_facts(
    company: CompanyRef, schema: DataPointSchema, kept: list[SourceDocument], to_read: list[SourceDocument],
    xbrl_source: XbrlFactSource, settings: Settings,
) -> list[tuple[FieldDefinition, XbrlFact]]:
    """The fields that have a tagged value for the latest period the documents cover, with that value."""
    for d in to_read:
        d.period_plan = plan_periods(d, fiscal_year_end=company.fiscal_year_end, recorded=set())
    planned = union_planned(to_read)
    with_facts = settings.model_copy(update={"xbrl_facts_enabled": True})
    source = await _load_fact_source(company, schema.fields, kept, xbrl_source, with_facts)
    if not planned or source is None:
        return []
    return [(f, fact) for f in schema.fields if (fact := fact_for_period(source, f.xbrl_tags, planned[0]))]


def score(company_id: str, field: FieldDefinition, fact: XbrlFact, rows: list[ExtractedField]) -> TaggedField:
    base = {
        "company_id": company_id, "field_id": field.field_id, "period_end": fact.period_end,
        "expected": fact.value, "expected_unit": fact.unit,
    }
    row = next((r for r in rows if r.field_id == field.field_id and r.value is not None and r.period_end
                and days_apart(r.period_end, fact.period_end) <= MAX_END_DRIFT_DAYS), None)
    if row is None:
        return TaggedField(**base, outcome="missed")
    is_number = isinstance(row.value, (int, float)) and not isinstance(row.value, bool)
    amount = printed_amount(row.value, row.unit, row.raw_value_text) if is_number else None
    actual, unit = amount or (row.value, row.unit)
    right = bool(amount) and _same_currency(unit, fact.unit) and _same_number(actual, fact.value, field)
    return TaggedField(
        **base, outcome="right" if right else "wrong", actual=actual, actual_unit=unit,
        page=next((c.page for c in row.citations if c.page), None),
    )


def _same_number(actual: float, expected: float, field: FieldDefinition) -> bool:
    if _UNSIGNED_TAGS & set(field.xbrl_tags):
        actual, expected = abs(actual), abs(expected)
    return abs(actual - expected) <= _TOLERANCE * abs(expected)


def _same_currency(printed: str | None, tagged: str) -> bool:
    info = lookup_unit(printed) if printed else None
    if info is None:
        return False
    return tagged in _DOLLARS if info.ambiguous and info.canonical in _DOLLARS else info.canonical == tagged


def _report(schema: DataPointSchema, settings: Settings, companies: list[TaggedCompany], fields: list[TaggedField]) -> TaggedReport:
    count = Counter(f.outcome for f in fields)
    read = count["right"] + count["wrong"]
    return TaggedReport(
        schema_id=schema.schema_id, extractor_model=settings.llm_model, verifier_model=settings.llm_verifier_model,
        right=count["right"], wrong=count["wrong"], missed=count["missed"],
        precision=count["right"] / read if read else None,
        coverage=read / len(fields) if fields else None,
        error_upper_bound=wilson(count["wrong"], read)[1] if read else None,
        companies=companies, fields=fields,
    )


def worse_than(baseline: TaggedReport, report: TaggedReport) -> list[TaggedField]:
    """The fields right in the baseline and not now, when fewer of the fields scored in both are right than before."""
    before = {(f.company_id, f.field_id): f.outcome for f in baseline.fields}
    both = [f for f in report.fields if (f.company_id, f.field_id) in before]
    was_right = [f for f in both if before[f.company_id, f.field_id] == "right"]
    if sum(f.outcome == "right" for f in both) >= len(was_right):
        return []
    return [f for f in was_right if f.outcome != "right"]
