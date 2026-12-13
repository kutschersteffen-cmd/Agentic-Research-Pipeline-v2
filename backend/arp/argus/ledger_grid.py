"""The ledger grid (spec desk-uploads-ledger, slice 4): one year of extracted values for many companies, each cell with a
status. Reads every extraction run per call (shortcut: cache by run count if runs pile up). Owns which run's value wins a cell and what its status is; the one-company ledger (`ledger.py`) keeps its own rule.
Computed on every read, never stored."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from datetime import UTC, datetime
from typing import Literal, NamedTuple

from pydantic import BaseModel

from arp.argus.ledger import accepted_field
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.review_queue import FINAL_STATES, ItemState, item_states
from arp.schemas.common import RunManifest
from arp.schemas.review import LIST_ITEM_BASES, results_field_key
from arp.storage.run_store import RunStore

MAX_GRID_COMPANIES = 200
Status = Literal["approved", "needs_you", "calculated", "not_disclosed"]
CSV_HEADER = ["company", "company_id", "field", "field_id", "year", "value", "unit", "status", "run_id", "item_key"]


class GridCompany(BaseModel):
    company_id: str
    name: str


class GridField(BaseModel):
    field_id: str
    name: str


class GridCell(BaseModel):
    company_id: str
    field_id: str
    year: int
    value: int | float | str | bool | None
    unit: str | None
    status: Status
    run_id: str
    item_key: str


class LedgerGrid(BaseModel):
    year: int | None
    years: list[int]
    companies: list[GridCompany]
    companies_total: int
    fields: list[GridField]
    cells: list[GridCell]


class _Candidate(NamedTuple):
    run_id: str
    created_at: str
    company_id: str
    record: dict
    field: dict
    year: int
    item_key: str
    state: ItemState | None  # the item's decision rows folded; None when nobody decided it
    queued: bool  # an open review item of its run


def _instant(iso: str) -> datetime:
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)  # an unreadable time (a test stub) is the oldest
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _year_of(f: dict, m: RunManifest, flow_years: dict[str, int]) -> int:
    """The year of a field: its `period_end`, else the reporting year of the flow that started the run (or its batch),
    else the year before the run was created."""
    end = str(f.get("period_end") or "")
    if end[:4].isdigit():
        return int(end[:4])
    flow_year = flow_years.get(m.run_id) or flow_years.get(str(m.params.get("batch_id")))
    if flow_year:
        return flow_year
    return _instant(m.created_at).year - 1


def _run_candidates(run_store: RunStore, m: RunManifest, flow_years: dict[str, int],
                    fields: set[str], companies: set[str]) -> list[_Candidate]:
    """The candidates of one run: per company, field and year the field with the latest `period_end`, then the first."""
    states = item_states(run_store, m.run_id)
    queued = {r["item_key"] for r in run_store.read_review_queue(m.run_id) if r.get("item_key")}
    best: dict[tuple[str, str, int], tuple[str, _Candidate]] = {}
    for record in run_store.read_results(m.run_id):
        company_id = str(record.get("company_id") or "")
        if not company_id or (companies and company_id.lower() not in companies):
            continue
        for f in record.get("fields", []):
            if (fields and str(f.get("field_id", "")).lower() not in fields) or str(f.get("basis") or "").startswith(LIST_ITEM_BASES):
                continue
            year = _year_of(f, m, flow_years)
            key = results_field_key(record, f)
            slot = (company_id.lower(), f["field_id"], year)
            end = str(f.get("period_end") or "")
            if slot not in best or end > best[slot][0]:
                best[slot] = (end, _Candidate(m.run_id, m.created_at, company_id, record, f, year, key, states.get(key), key in queued))
    return [c for _, c in best.values()]


def _dropped(c: _Candidate) -> bool:
    """A value a person rejected for any reason but "not disclosed" no longer stands, so an older approved one may show."""
    s = c.state
    return bool(s and s.state in FINAL_STATES and s.effective.get("decision") == "reject"
                and s.effective.get("reason_code") != "not_disclosed")


def _time(c: _Candidate) -> datetime:
    """When the candidate last changed: its newest decision row, else its run's creation."""
    return _instant(c.state.rows[-1].get("decided_at", "") if c.state else c.created_at)


def _scalar(v):
    return v if v is None or isinstance(v, int | float | str | bool) else json.dumps(v)


def _decided_cell(c: _Candidate) -> tuple[Status, object, str | None]:
    """Status, value and unit of a candidate with decision rows."""
    s, f = c.state, c.field
    if s.state not in FINAL_STATES:
        return "needs_you", f.get("value"), f.get("unit")
    if s.effective.get("decision") == "reject":  # only "not disclosed" got past `_dropped`
        return "not_disclosed", None, f.get("unit")
    accepted = accepted_field(c.record, f, {c.item_key: s.effective}, set(), {c.item_key})
    if accepted is None:  # a final hold or escalation
        return "needs_you", f.get("value"), f.get("unit")
    if accepted.get("value") is None:  # approving a field with no value confirms it was not found
        return "not_disclosed", None, accepted.get("unit")
    return "approved", accepted.get("value"), accepted.get("unit")


def _undecided_cell(c: _Candidate) -> tuple[Status, object, str | None]:
    f = c.field
    if f.get("route") in ("review", "hold") or c.queued:
        return "needs_you", f.get("value"), f.get("unit")
    if f.get("value_state") in ("found", "zero"):
        return "approved", f.get("value"), f.get("unit")
    return "not_disclosed", None, f.get("unit")


def _derived_fields(run_store: RunStore, run_id: str, cache: dict[str, set[str]]) -> set[str]:
    if run_id not in cache:
        schema = load_run_schema(run_store, run_id)
        cache[run_id] = {f.field_id for f in schema.fields if f.derived_rule} if schema else set()
    return cache[run_id]


def _cell(run_store: RunStore, c: _Candidate, company_id: str, derived: dict[str, set[str]]) -> GridCell:
    status, value, unit = _decided_cell(c) if c.state else _undecided_cell(c)
    if status == "approved" and c.field["field_id"] in _derived_fields(run_store, c.run_id, derived):
        status = "calculated"
    return GridCell(company_id=company_id, field_id=c.field["field_id"], year=c.year, value=_scalar(value),
                    unit=unit, status=status, run_id=c.run_id, item_key=c.item_key)


def _csv_list(raw: str | None) -> set[str]:
    return {p.strip().lower() for p in (raw or "").split(",") if p.strip()}


def build_grid(run_store: RunStore, flow_years: dict[str, int], *, year: int | None = None, fields: str | None = None,
               companies: str | None = None, limit: int | None = MAX_GRID_COMPANIES) -> LedgerGrid:
    """The winning cell of every company and field, for `year` (the year with the most cells when None, the newer on a tie).
    `flow_years` maps a run or batch id to the reporting year of the flow that started it. `limit` caps the companies."""
    want_fields, want_companies = _csv_list(fields), _csv_list(companies)
    winners: dict[tuple[str, str, int], _Candidate] = {}
    names: dict[str, str] = {}  # company key -> name and id spelling, field id -> name: the newest run holding them
    spelling: dict[str, str] = {}
    field_names: dict[str, str] = {}
    for m in run_store.extraction_runs():  # newest first, so a time tie goes to the newer run
        for c in _run_candidates(run_store, m, flow_years, want_fields, want_companies):
            names.setdefault(c.company_id.lower(), c.record.get("name") or c.company_id)
            spelling.setdefault(c.company_id.lower(), c.company_id)
            field_names.setdefault(c.field["field_id"], c.field.get("field_name") or c.field["field_id"])
            slot = (c.company_id.lower(), c.field["field_id"], c.year)
            if not _dropped(c) and (slot not in winners or _time(c) > _time(winners[slot])):
                winners[slot] = c
    years = sorted({y for _, _, y in winners}, reverse=True)
    if year is None and years:
        per_year = Counter(y for _, _, y in winners)
        year = max(years, key=lambda y: (per_year[y], y))
    in_year = [c for (_, _, y), c in winners.items() if y == year]
    by_name = sorted({c.company_id.lower() for c in in_year}, key=lambda k: names[k].lower())
    keep = set(by_name[:limit])
    derived: dict[str, set[str]] = {}
    cells = [_cell(run_store, c, spelling[c.company_id.lower()], derived) for c in in_year if c.company_id.lower() in keep]
    cell_fields = sorted({c.field_id for c in cells}, key=lambda i: field_names[i].lower())
    return LedgerGrid(
        year=year, years=years, companies_total=len(by_name),
        companies=[GridCompany(company_id=spelling[k], name=names[k]) for k in by_name[:limit]],
        fields=[GridField(field_id=i, name=field_names[i]) for i in cell_fields], cells=cells,
    )


def grid_csv(grid: LedgerGrid) -> str:
    """The grid as CSV, one line per cell sorted by company name, then field name."""
    company = {c.company_id.lower(): c.name for c in grid.companies}
    field = {f.field_id: f.name for f in grid.fields}
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_HEADER)
    for c in sorted(grid.cells, key=lambda c: (company[c.company_id.lower()].lower(), field[c.field_id].lower())):
        w.writerow([company[c.company_id.lower()], c.company_id, field[c.field_id], c.field_id, c.year,
                    "" if c.value is None else c.value, c.unit or "", c.status, c.run_id, c.item_key])
    return out.getvalue()
