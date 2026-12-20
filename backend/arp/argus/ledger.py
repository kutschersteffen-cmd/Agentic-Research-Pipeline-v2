"""The company ledger: one company's approved values by year across all Argus runs. Computed on every read, never stored."""

from __future__ import annotations

import math
from typing import NamedTuple

from pydantic import BaseModel

from arp.argus.rows import run_label
from arp.checks.numeric import parse_number
from arp.job_runtime.review_queue import effective_decisions
from arp.review.context import field_documents, field_evidence
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.review import LIST_ITEM_BASES, results_field_key
from arp.storage.run_store import RunStore

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


Scalar = int | float | str | bool | None


class LedgerRow(BaseModel):
    field: str
    field_id: str
    values: dict[str, Scalar]
    change: str | None
    last_run: str


class LedgerRun(BaseModel):
    run_id: str
    label: str
    date: str


class Ledger(BaseModel):
    company_id: str
    name: str
    ticker: str | None = None
    lei: str | None = None
    isin: str | None = None
    cik: str | None = None
    country: str | None = None
    sector: str | None = None
    rows: list[LedgerRow]
    runs: list[LedgerRun]


class LedgerSource(BaseModel):
    """The value one ledger cell shows and where it was read: the cell in the row's unit, the value as reported, its citations."""

    run_id: str
    field_id: str
    period_end: str | None
    value: Scalar
    unit: str | None
    reported_value: Scalar
    reported_unit: str | None
    evidence: list[dict]


class LedgerCompany(BaseModel):
    company_id: str
    name: str
    ticker: str | None = None


def short_date(iso: str) -> str:
    """`2026-11-29T…` -> `29 Nov`."""
    return f"{int(iso[8:10])} {_MONTHS[int(iso[5:7]) - 1]}"


class _Cell(NamedTuple):
    value: object
    created: str  # the run's created_at
    unit: str | None  # as reported
    canonical: float | None  # the value in the canonical unit; None for a corrected value (it belonged to the replaced one)
    canonical_unit: str | None
    run_id: str
    record: dict  # the results row the value is in
    accepted: dict  # the accepted field (a correction merged over it)


class ReviewState(NamedTuple):
    """What `accepted_field` needs of a run: its final decisions by item key, the queued item keys, the decided item keys."""

    decided: dict[str, dict]
    queued: set[str]
    decided_keys: set[str]


def review_state(run_store: RunStore, run_id: str) -> ReviewState:
    return ReviewState(
        effective_decisions(run_store, run_id),
        {r["item_key"] for r in run_store.read_review_queue(run_id) if r.get("item_key")},
        {d["item_key"] for d in run_store.read_decisions(run_id)},
    )


def accepted_field(record: dict, f: dict, decided: dict[str, dict], queued: set[str], decided_keys: set[str]) -> dict | None:
    """The field as a person accepted it (an edit or correction merged over it), or None while nobody has accepted it."""
    key = results_field_key(record, f)
    if f.get("route") not in ("review", "hold") and key not in queued and key not in decided_keys:
        return f  # never needed review
    d = decided.get(key)
    if not d or d.get("decision") not in ("approve", "edit", "correct"):
        return None
    if d["decision"] == "approve":
        return f
    edit = d.get("corrected_value") or d.get("edited_value") or {}
    merged = {**f, **{k: v for k, v in edit.items() if k in ("value", "unit", "period_end")}}
    if "value" in edit:  # the old conversion belonged to the replaced value
        merged["canonical_value"] = merged["canonical_unit"] = None
        if isinstance(edit["value"], str) and (f.get("value") is None or _is_number(f["value"])) and (n := parse_number(edit["value"])) is not None:
            merged["value"] = int(n) if n.is_integer() else n  # the review form sends numbers as text
    return merged


def _run_values(run_store: RunStore, run_id: str, company_id: str):
    """`(record, accepted field, year)` of every accepted value of the company in one run."""
    review = review_state(run_store, run_id)
    for record in run_store.read_results(run_id):
        if str(record.get("company_id", "")).lower() != company_id.lower():
            continue
        for f in record.get("fields", []):
            a = accepted_field(record, f, *review)
            if a is None or a.get("value") is None or not a.get("period_end"):
                continue
            if str(a.get("basis") or "").startswith(LIST_ITEM_BASES):  # a region, target or action item is no total
                continue
            yield record, a, str(a["period_end"])[:4]


def _change(last, before) -> str | None:
    """The last year against the year before, a whole percent with sign; null when either is no number or the base is 0."""
    if not (_is_number(last) and _is_number(before)) or before == 0:
        return None
    pct = (last - before) / abs(before) * 100
    return f"{int(math.copysign(math.floor(abs(pct) + 0.5), pct)):+d} %"


def _ref_cell(by_year: dict[str, _Cell], last_year: str) -> _Cell:
    """The cell a row's unit is taken from: its value in the newest year of the whole ledger, else its own newest."""
    return by_year.get(last_year) or by_year[max(by_year)]


def _in_one_unit(by_year: dict[str, _Cell], ref: _Cell) -> tuple[dict[str, object], bool]:
    """The year values in the unit of `ref` (the newest value), converted through the canonical value when a year
    was reported in another unit (EUR billion against EUR million); `False` when one cannot be converted, then
    that value stays as reported and no change is computed."""
    shown: dict[str, object] = {}
    comparable = True
    for year, c in by_year.items():
        shown[year], _, ok = _shown(c, ref)
        comparable = comparable and ok
    return shown, comparable


def _shown(c: _Cell, ref: _Cell) -> tuple[object, str | None, bool]:
    """`(value, unit, converted)` of a cell in the unit of `ref`; as reported when it cannot be converted."""
    if c.unit == ref.unit:
        return c.value, c.unit, True
    if (c.canonical is not None and c.canonical_unit and c.canonical_unit == ref.canonical_unit and ref.canonical
            and _is_number(ref.value) and _is_number(c.canonical)):
        return float(f"{c.canonical * ref.value / ref.canonical:.10g}"), ref.unit, True
    return c.value, c.unit, False


def _is_number(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def company_known(run_store: RunStore, company_id: str) -> CompanyRef | None:
    """The company as the newest non-trial extraction run holding it names it (a run with only results rows
    gives its name alone), else None."""
    found: CompanyRef | None = None
    for m in run_store.extraction_runs():  # newest first
        for c in run_store.load_companies(m.run_id) or []:
            if c.company_id.lower() == company_id.lower():
                return c
        if found is None:
            for record in run_store.read_results(m.run_id):
                if str(record.get("company_id", "")).lower() == company_id.lower():
                    found = CompanyRef(company_id=record["company_id"], name=record.get("name") or company_id)
                    break
    return found


def _cells(run_store: RunStore, company_id: str) -> tuple[dict[str, dict[str, _Cell]], dict[str, str], list[RunManifest]]:
    """The cell of every field and year (field_id -> year -> cell), the field names and the runs that hold a value, newest run last wins."""
    cells: dict[str, dict[str, _Cell]] = {}
    names: dict[str, str] = {}
    contributing: list[RunManifest] = []
    for m in reversed(run_store.extraction_runs()):  # oldest first, so a newer run's value replaces an older one
        latest: dict[tuple[str, str], tuple[str, _Cell]] = {}  # (field, year) -> the run's row with the greatest period_end
        for record, a, year in _run_values(run_store, m.run_id, company_id):
            field_id, end = a["field_id"], str(a["period_end"])
            if (field_id, year) not in latest or end >= latest[(field_id, year)][0]:
                latest[(field_id, year)] = (end, _Cell(a["value"], m.created_at, a.get("unit"), a.get("canonical_value"),
                                                       a.get("canonical_unit"), m.run_id, record, a))
            names[field_id] = a.get("field_name") or field_id
        for (field_id, year), (_, cell) in latest.items():
            cells.setdefault(field_id, {})[year] = cell
        if latest:
            contributing.append(m)
    return cells, names, contributing


def ledger_source(run_store: RunStore, company_id: str, field_id: str, year: str, content_store) -> LedgerSource | None:
    """What the ledger cell of `field_id` in `year` shows and the citations of the value behind it, None when the cell is empty."""
    cells, _, _ = _cells(run_store, company_id)
    by_year = cells.get(field_id, {})
    cell = by_year.get(year)
    if cell is None:
        return None
    last_year = max(y for c in cells.values() for y in c)
    value, unit, _ = _shown(cell, _ref_cell(by_year, last_year))
    a = cell.accepted
    return LedgerSource(
        run_id=cell.run_id, field_id=field_id, period_end=a.get("period_end"), value=value, unit=unit,
        reported_value=cell.value, reported_unit=cell.unit,
        evidence=field_evidence(a, field_documents(cell.record, a), content_store),
    )


def build_ledger(run_store: RunStore, company_id: str) -> Ledger | None:
    company = company_known(run_store, company_id)
    if company is None:
        return None
    cells, names, contributing = _cells(run_store, company_id)
    years = sorted({y for by_year in cells.values() for y in by_year})
    rows = []
    for field_id, by_year in cells.items():
        last_year = years[-1]
        shown, comparable = _in_one_unit(by_year, _ref_cell(by_year, last_year))
        before = shown.get(str(int(last_year) - 1))
        rows.append(LedgerRow(
            field=names[field_id], field_id=field_id, values={y: shown.get(y) for y in years},
            change=_change(shown[last_year], before) if comparable and last_year in shown and before is not None else None,
            last_run=short_date(max(c.created for c in by_year.values())),
        ))
    rows.sort(key=lambda r: r.field.lower())
    return Ledger(
        company_id=company_id, name=company.name, ticker=company.ticker, lei=company.lei, isin=company.isin,
        cik=company.cik, country=company.country, sector=company.sector, rows=rows,
        runs=[LedgerRun(run_id=m.run_id, label=run_label(m), date=short_date(m.created_at)) for m in reversed(contributing)],
    )


def search_companies(run_store: RunStore, q: str, limit: int = 20) -> list[LedgerCompany]:
    """Companies of the non-trial extraction runs whose name, id, ticker, LEI or ISIN contains `q`."""
    needle = q.strip().lower()
    found: dict[str, LedgerCompany] = {}
    for m in run_store.extraction_runs():
        for c in run_store.load_companies(m.run_id) or []:
            hay = " ".join(filter(None, (c.name, c.company_id, c.ticker, c.lei, c.isin))).lower()
            if needle in hay:
                found.setdefault(c.company_id.lower(), LedgerCompany(company_id=c.company_id, name=c.name, ticker=c.ticker))
    return sorted(found.values(), key=lambda c: c.name.lower())[:limit]

