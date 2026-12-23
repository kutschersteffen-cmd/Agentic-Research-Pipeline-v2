"""Facts about objects against hand-checked cases (spec page-reading-fact-vocabulary, slice 5)."""

from __future__ import annotations

import logging
from pathlib import Path

from arp.config import Settings
from arp.extraction.pipeline import _extract_company
from arp.golden_set.tagged import company_folders, currencies
from arp.ingestion.registry import DocumentSourceRegistry
from arp.normalise.value import NUMERIC, printed_amount, typed_value
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDataType, FieldDefinition, PeriodValue
from arp.schemas.golden_set import FactCase, FactCaseResult, FactCompany, FactReport
from arp.schemas.review import ReasonCode
from arp.storage.identifier_map import IdentifierMapStore

logger = logging.getLogger(__name__)

_TOLERANCE = 0.005  # relative


def case_problems(cases: list[FactCase], schema: DataPointSchema) -> list[str]:
    """What no run could find: a field the schema does not have, or a distinction the field does not make."""
    fields = {f.field_id: f for f in schema.fields}
    problems = []
    for case in cases:
        name = f"{case.company.company_id} {case.field_id}"
        if case.field_id not in fields:
            problems.append(f"{name}: not a field of {schema.schema_id}")
            continue
        allowed = fields[case.field_id].distinguish
        problems += [f"{name}: {key}={answer} is no answer of the field" for key, answer in case.distinguish.items()
                     if answer not in allowed.get(key, [])]
    return problems


async def run_facts(
    cases: list[FactCase], *, schema: DataPointSchema, documents_dir: Path, llm: LLMClient, verifier_llm: LLMClient | None,
    settings: Settings,
) -> FactReport:
    """Extracts the schema once per company of the cases and looks for every case among the rows."""
    source = company_folders(documents_dir, settings)
    registry, identifier_map = DocumentSourceRegistry([source]), IdentifierMapStore(settings.postgres_dsn)
    fields = {f.field_id: f for f in schema.fields}
    companies: list[FactCompany] = []
    results: list[FactCaseResult] = []
    rows: list[ExtractedField] = []
    for company in {c.company.company_id: c.company for c in cases}.values():
        found: list[ExtractedField] = []
        try:
            documents = await source.fetch(company)
            if not documents:
                raise FileNotFoundError(f"no documents in {documents_dir / company.company_id}")
            read = await _extract_company(company, schema, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=settings,
                                          documents=documents, identifier_map=identifier_map)
            found = [r for r in read.record.fields if r.value is not None]
            companies.append(FactCompany(company_id=company.company_id, cost_usd=read.cost_usd, rows=len(found)))
        except Exception as exc:  # noqa: BLE001 - one company's failure must not lose the others, which are paid for
            logger.exception("Reading %s failed", company.company_id)
            companies.append(FactCompany(company_id=company.company_id, error=f"{type(exc).__name__}: {exc}"[:300]))
        rows += found
        results += [_result(c, fields[c.field_id], found) for c in cases if c.company.company_id == company.company_id]
    return FactReport(
        schema_id=schema.schema_id, extractor_model=settings.llm_model, verifier_model=settings.llm_verifier_model,
        found=sum(r.found for r in results), total=len(results), rows=len(rows),
        grounded=_share(rows, lambda r: r.grounded),
        confirmed=_share(rows, lambda r: ReasonCode.UNVERIFIED_LIST_ITEM not in r.review_reasons),
        companies=companies, cases=results)


def _share(rows: list[ExtractedField], has) -> float | None:
    return sum(map(has, rows)) / len(rows) if rows else None


def _result(case: FactCase, field: FieldDefinition, rows: list[ExtractedField]) -> FactCaseResult:
    same_year = [r for r in rows if r.field_id == case.field_id and case.year in (None, int((r.period_end or "0")[:4]))]
    answers = {f"{k}={v}" for k, v in case.distinguish.items()}
    found = any(answers <= set(r.qualifiers) and _same_value(case, field, r) for r in same_year)
    return FactCaseResult(
        company_id=case.company.company_id, field_id=case.field_id, year=case.year, distinguish=case.distinguish,
        expected=f"{case.value} {case.unit or ''}".strip(), found=found,
        read=[] if found else [f"{r.value} {r.unit or ''} ({r.object_name}; {', '.join(r.qualifiers)})" for r in same_year])


def _same_value(case: FactCase, field: FieldDefinition, row: ExtractedField) -> bool:
    if field.data_type not in NUMERIC or isinstance(row.value, (str, bool)):
        return str(row.value).strip().casefold() == str(case.value).strip().casefold()
    if field.data_type == FieldDataType.CURRENCY_AMOUNT:
        return _same_money(case, row)
    wanted = typed_value(field, PeriodValue(value=case.value, unit_text=case.unit), fiscal_year_end=None)
    return _close(row.canonical_value, wanted.canonical_value)


def _same_money(case: FactCase, row: ExtractedField) -> bool:
    """Compared as printed, since a "$" alone has no canonical value: it stands for each dollar currency."""
    wanted, read = printed_amount(case.value, case.unit, None), printed_amount(row.value, row.unit, row.raw_value_text)
    if wanted is None or read is None:
        return False
    return _close(read[0], wanted[0]) and bool(currencies(case.unit) & (currencies(row.unit) or currencies(row.raw_value_text)))


def _close(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= _TOLERANCE * abs(b)
