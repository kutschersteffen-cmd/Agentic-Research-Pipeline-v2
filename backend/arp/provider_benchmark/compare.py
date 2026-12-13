"""Pairing a provider value with ARP's value, and what the pair says (spec provider-benchmark, decisions 7-9, 12).
Everything here takes its data as arguments; `reads.py` fetches it."""

from __future__ import annotations

import csv
import io
import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from arp.db.models import ValueState
from arp.provider_benchmark.mapping import MappingRow
from arp.provider_benchmark.store import ErrorClass, Stage

PAIRING_DAYS = 92
NOT_CLASSIFIABLE = {"equal", "both_empty"}  # only a difference can carry a class
NUMBER_TYPES = {"number", "currency_amount", "percentage"}
_TRUE, _FALSE = {"yes", "true", "1", "y"}, {"no", "false", "0", "n"}
_HAS_VALUE = {ValueState.FOUND, ValueState.ZERO}
_Z = 1.96


@dataclass(frozen=True)
class ArpObs:
    """One observation of an Argus run, with the citation and review item the screen links to."""

    obs_id: int
    created_at: datetime
    value: object
    canonical_value: float | None
    unit: str | None
    value_state: ValueState
    period_end: date | None
    page: int | None = None
    quote: str | None = None
    doc_id: str | None = None
    item_key: str | None = None


def pair(candidates: list[ArpObs], period_end: date, reporting_year: int | None) -> ArpObs | None:
    """The run's observation for a provider period: the nearest period end within 92 days (later one on a tie, then
    the newest); else the newest one without a period end when the run's reporting year is the period's year."""
    near = [o for o in candidates if o.period_end and abs((o.period_end - period_end).days) <= PAIRING_DAYS]
    if near:
        return min(near, key=lambda o: (abs((o.period_end - period_end).days), -o.period_end.toordinal(), -o.created_at.timestamp(), -o.obs_id))
    undated = [o for o in candidates if o.period_end is None]
    if undated and reporting_year == period_end.year:
        return max(undated, key=lambda o: (o.created_at, o.obs_id))
    return None


def no_result_reason(record: dict | None, field_id: str) -> str | None:
    """Why ARP has no result for a company's field, from the run's result record of that company (decision 7):
    no record (failed or not run), no document read, every document held, or the field's evidence held."""
    if record is None:
        return "no_result_row"
    if not record.get("documents"):
        return "documents_held" if record.get("held_documents") else "no_documents"
    held = any(f.get("field_id") == field_id and f.get("not_found_reason") == "held" for f in record.get("fields", []))
    return "field_held" if held else None


def settle(arp: ArpObs | None, record: dict | None, field_id: str) -> tuple[ArpObs | None, str | None]:
    """The observation that counts, and the reason when none does: a `not_found` ARP did not read a document for is
    no observation at all."""
    reason = no_result_reason(record, field_id)
    if arp is None or (arp.value_state == ValueState.NOT_FOUND and reason):
        return None, reason
    return arp, None


def _word(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip().casefold()
    return True if text in _TRUE else False if text in _FALSE else None


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def agrees(provider: object, arp: ArpObs, data_type: str, tolerance_pct: float, scale: float) -> bool:
    if data_type in NUMBER_TYPES:
        if not _is_number(provider) or arp.canonical_value is None:
            return False
        wanted = provider * scale
        if wanted == 0:
            return abs(arp.canonical_value) <= 1e-9
        return abs(arp.canonical_value - wanted) <= tolerance_pct / 100 * abs(wanted)
    if data_type == "boolean":
        theirs, ours = _word(provider), _word(arp.value)
        return theirs is not None and theirs == ours
    return " ".join(str(provider).split()).casefold() == " ".join(str(arp.value).split()).casefold()


def outcome(provider: object, arp: ArpObs | None, data_type: str, tolerance_pct: float, scale: float) -> str:
    """`provider` is None for a blank cell; `arp` None when the run has no paired observation."""
    arp_has = arp is not None and arp.value_state in _HAS_VALUE
    if provider is not None and arp_has:
        return "equal" if agrees(provider, arp, data_type, tolerance_pct, scale) else "different"
    if provider is not None:
        return "no_result" if arp is None else "provider_only"
    return "arp_only" if arp_has else "both_empty"


class ArpCell(BaseModel):
    value: Any = None
    unit: str | None = None
    value_state: str
    period_end: str | None = None
    page: int | None = None
    quote: str | None = None
    doc_id: str | None = None
    item_key: str | None = None


class ComparisonRow(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    company_id: str
    company_name: str
    provider_code: str
    field_id: str
    outcome: str
    provider_value: Any = None
    provider_unit: str | None = None
    arp: ArpCell | None = None
    arp_reason: str | None = None  # why a `no_result` row has no ARP value: no_documents, documents_held, field_held, no_result_row
    error_class: ErrorClass | None = Field(default=None, alias="class")
    stage: Stage | None = None


class OutcomeCounts(BaseModel):
    equal: int = 0
    different: int = 0
    arp_only: int = 0
    provider_only: int = 0
    no_result: int = 0
    both_empty: int = 0


class ClassCounts(BaseModel):
    arp_wrong: int = 0
    provider_wrong: int = 0
    definition: int = 0
    period_scope: int = 0


class FieldResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    provider_code: str
    field_id: str
    field_name: str
    counts: OutcomeCounts
    agreement: float | None
    agreement_low: float | None
    agreement_high: float | None
    coverage: float | None
    passed: bool | None = Field(alias="pass")
    classes: ClassCounts


def wilson(equal: int, total: int) -> tuple[float, float]:
    """The 95 % Wilson interval of `equal` out of `total` (one value per issuer, so the trials are issuers)."""
    p = equal / total
    centre = (p + _Z**2 / (2 * total)) / (1 + _Z**2 / total)
    half = _Z * math.sqrt(p * (1 - p) / total + _Z**2 / (4 * total**2)) / (1 + _Z**2 / total)
    return max(0.0, centre - half), min(1.0, centre + half)


def field_result(m: MappingRow, rows: list[ComparisonRow], pass_agreement: float, pass_coverage: float) -> FieldResult:
    """The roll-up of the rows of one mapped metric."""
    rows = [r for r in rows if r.provider_code == m.provider_code]
    counts = Counter(r.outcome for r in rows)
    judged = counts["equal"] + counts["different"]
    agreement = counts["equal"] / judged if judged else None
    low, high = wilson(counts["equal"], judged) if judged else (None, None)
    provider_values = judged + counts["provider_only"] + counts["no_result"]
    coverage = judged / provider_values if provider_values else None
    passed = None if agreement is None or coverage is None else agreement >= pass_agreement and coverage >= pass_coverage
    marks = Counter(r.error_class for r in rows if r.error_class)

    def rounded(x: float | None) -> float | None:
        return None if x is None else round(x, 4)

    return FieldResult(
        provider_code=m.provider_code, field_id=m.field_id, field_name=m.field_name or m.field_id, counts=OutcomeCounts(**counts),
        agreement=rounded(agreement), agreement_low=rounded(low), agreement_high=rounded(high), coverage=rounded(coverage),
        passed=passed, classes=ClassCounts(**marks),
    )


CSV_HEADER = [
    "company_id", "company", "provider_code", "field_id", "period_end", "outcome", "provider_value", "provider_unit",
    "arp_value", "arp_unit", "arp_period_end", "arp_page", "arp_quote", "class", "stage",
]


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def comparison_csv(rows: list[ComparisonRow], period_end: str) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    for r in rows:
        a = r.arp
        writer.writerow([_cell(x) for x in (
            r.company_id, r.company_name, r.provider_code, r.field_id, period_end, r.outcome, r.provider_value,
            r.provider_unit, a and a.value, a and a.unit, a and a.period_end, a and a.page, a and a.quote, r.error_class, r.stage,
        )])
    return out.getvalue()
