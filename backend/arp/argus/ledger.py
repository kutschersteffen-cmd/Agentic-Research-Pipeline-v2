"""The company ledger: one company's approved values by year across all Argus runs. Computed on every read, never stored."""

from __future__ import annotations

import math

from pydantic import BaseModel

from arp.argus.rows import run_label
from arp.job_runtime.review_queue import effective_decisions
from arp.schemas.common import RunManifest
from arp.schemas.review import results_field_key
from arp.storage.run_store import RunStore

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_GAP = object()


class LedgerRow(BaseModel):
    field: str
    values: dict[str, int | float | str | bool | None]
    change: str | None
    last_run: str


class LedgerRun(BaseModel):
    run_id: str
    label: str
    date: str


class Ledger(BaseModel):
    company_id: str
    name: str
    rows: list[LedgerRow]
    runs: list[LedgerRun]


class LedgerCompany(BaseModel):
    company_id: str
    name: str
    ticker: str | None = None


def short_date(iso: str) -> str:
    """`2026-11-29T…` -> `29 Nov`."""
    return f"{int(iso[8:10])} {_MONTHS[int(iso[5:7]) - 1]}"


def _approved_value(record: dict, f: dict, decided: dict[str, dict], queued: set[str], decided_keys: set[str]):
    """The accepted value of a field, or `_GAP` while no person has accepted it (or it never had a value)."""
    key = results_field_key(record, f)
    if f.get("route") in ("review", "hold") or key in queued or key in decided_keys:
        d = decided.get(key)
        if not d or d.get("decision") not in ("approve", "edit", "correct"):
            return _GAP
        if d["decision"] == "approve":
            return f.get("value", _GAP)
        return (d.get("corrected_value") or d.get("edited_value") or {}).get("value", _GAP)
    return f.get("value", _GAP)


def _run_values(run_store: RunStore, run_id: str, company_id: str):
    """`(field_id, field_name, year, value)` of every accepted value of the company in one run."""
    decided = effective_decisions(run_store, run_id)
    queued = {r["item_key"] for r in run_store.read_review_queue(run_id) if r.get("item_key")}
    decided_keys = {d["item_key"] for d in run_store.read_decisions(run_id)}
    for record in run_store.read_results(run_id):
        if str(record.get("company_id", "")).lower() != company_id.lower():
            continue
        for f in record.get("fields", []):
            value = _approved_value(record, f, decided, queued, decided_keys)
            if value is _GAP or value is None or not f.get("period_end"):
                continue
            yield f["field_id"], f.get("field_name") or f["field_id"], str(f["period_end"])[:4], value


def _change(last, before) -> str | None:
    """The last year against the year before, a whole percent with sign; null when either is no number or the base is 0."""
    nums = [v for v in (last, before) if isinstance(v, int | float) and not isinstance(v, bool)]
    if len(nums) != 2 or before == 0:
        return None
    pct = (last - before) / abs(before) * 100
    return f"{int(math.copysign(math.floor(abs(pct) + 0.5), pct)):+d} %"


def company_known(run_store: RunStore, company_id: str) -> str | None:
    """The company's name when any non-trial extraction run holds it, else None."""
    for m in run_store.extraction_runs():
        for c in run_store.load_companies(m.run_id) or []:
            if c.company_id.lower() == company_id.lower():
                return c.name
        for record in run_store.read_results(m.run_id):
            if str(record.get("company_id", "")).lower() == company_id.lower():
                return record.get("name") or company_id
    return None


def build_ledger(run_store: RunStore, company_id: str) -> Ledger | None:
    name = company_known(run_store, company_id)
    if name is None:
        return None
    runs: list[RunManifest] = run_store.extraction_runs()  # newest first
    cells: dict[str, dict[str, tuple[object, str]]] = {}  # field_id -> year -> (value, run created_at)
    names: dict[str, str] = {}
    contributing: list[RunManifest] = []
    for m in reversed(runs):  # oldest first, so a newer run's value replaces an older one
        found = False
        for field_id, field_name, year, value in _run_values(run_store, m.run_id, company_id):
            cells.setdefault(field_id, {})[year] = (value, m.created_at)
            names[field_id] = field_name
            found = True
        if found:
            contributing.append(m)
    years = sorted({y for by_year in cells.values() for y in by_year})
    rows = []
    for field_id, by_year in cells.items():
        last_year = years[-1]
        before = by_year.get(str(int(last_year) - 1))
        rows.append(LedgerRow(
            field=names[field_id], values={y: (by_year[y][0] if y in by_year else None) for y in years},
            change=_change(by_year[last_year][0], before[0]) if last_year in by_year and before else None,
            last_run=short_date(max(created for _, created in by_year.values())),
        ))
    rows.sort(key=lambda r: r.field.lower())
    return Ledger(
        company_id=company_id, name=name, rows=rows,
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

