"""The ledger grid (spec desk-uploads-ledger, slice 4): one year of extracted values for many companies, each cell with a
status. Owns which run's value wins a cell and what its status is.
Computed on every read, never stored; only the scan of a run is kept, until one of its rows changes."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Literal, NamedTuple
from weakref import WeakKeyDictionary

from pydantic import BaseModel, Field

from arp.argus.ledger import accepted_field
from arp.core.review_state import same_value
from arp.db.runs import RunStore
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.review_queue import FINAL_STATES, ItemState, item_states
from arp.normalise.value import hides_scale
from arp.schemas.common import RunManifest
from arp.schemas.object_types import BASIS_PREFIX
from arp.schemas.review import LIST_ITEM_BASES, results_field_key

MAX_GRID_COMPANIES = 200
SEGMENT_BASIS = "segment:"
Status = Literal["approved", "needs_you", "calculated", "not_disclosed", "unreviewed"]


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
    hidden_scale: bool = Field(exclude=True)  # the report states a scale the unit lacks; for the matrix of a project only
    basis: str | None = Field(default=None, exclude=True)  # what the value is based on (`location-based`, `segment:Offshore`); for calculations only
    object_name: str | None = Field(default=None, exclude=True)  # a row of an object (`basis` `object:…`): the object's name as printed
    dated: bool = Field(default=True, exclude=True)  # the row names its period; without one `year` is a guess. For the gaps of a project only
    applies: bool = Field(default=True, exclude=True)  # False: the report says the item does not apply to the company; for the gaps too


class LedgerGrid(BaseModel):
    year: int | None
    years: list[int]
    companies: list[GridCompany]
    companies_total: int
    fields: list[GridField]
    cells: list[GridCell]


class _Candidate(NamedTuple):
    run_id: str
    company_id: str
    record: dict  # company_id, name and issuer_key only
    field: dict  # the keys `_cell`, `accepted_field` and `_Standing` read only
    year: int
    item_key: str
    state: ItemState | None  # the item's decision rows folded; None when nobody decided it
    queued: bool  # an open review item of its run
    time: datetime  # when it last changed: its newest decision row, else its run's creation
    dropped: bool  # a person rejected it for any reason but "not disclosed", so an older approved value may show
    derived: bool  # the schema computes the field from others


_FIELD_KEYS = ("field_id", "field_name", "value", "unit", "route", "value_state", "period_end", "basis", "canonical_value", "canonical_unit",
               "computed_used", "raw_value_text", "object_name")
_RECORD_KEYS = ("company_id", "name", "issuer_key")
_scans: WeakKeyDictionary[RunStore, dict[str, tuple[tuple, list[_Candidate]]]] = WeakKeyDictionary()  # store -> run id -> (cache key, candidates)
_segment_scans: WeakKeyDictionary[RunStore, dict[str, tuple[tuple, list[_Candidate]]]] = WeakKeyDictionary()  # the same for the rows for segments
_object_scans: WeakKeyDictionary[RunStore, dict[str, tuple[tuple, list[_Candidate]]]] = WeakKeyDictionary()  # and for the rows of objects
Kind = Literal["single", "segment", "object"]
_SCANS: dict[Kind, WeakKeyDictionary] = {"single": _scans, "segment": _segment_scans, "object": _object_scans}


def _instant(iso: str) -> datetime:
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)  # an unreadable time (a test stub) is the oldest
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _year_of(f: dict, flow_year: int | None, created_at: str) -> int:
    """The year of a field: its `period_end`, else the reporting year of the flow that started the run (or its batch),
    else the year before the run was created."""
    end = str(f.get("period_end") or "")
    if end[:4].isdigit():
        return int(end[:4])
    return flow_year or _instant(created_at).year - 1


def _is_dropped(state: ItemState | None) -> bool:
    return bool(state and state.state in FINAL_STATES and state.effective.get("decision") == "reject"
                and state.effective.get("reason_code") != "not_disclosed")


def _is_kind(basis: str, kind: Kind) -> bool:
    if kind == "segment":
        return basis.startswith(SEGMENT_BASIS)
    if kind == "object":
        return basis.startswith(BASIS_PREFIX)
    return not basis.startswith(LIST_ITEM_BASES)


def _run_candidates(run_store: RunStore, m: RunManifest, flow_year: int | None) -> list[_Candidate]:
    """The candidates of one run: per company, field and year the field with the latest `period_end`, then the first."""
    return _candidates(run_store, m, flow_year, "single")


def _run_segments(run_store: RunStore, m: RunManifest, flow_year: int | None) -> list[_Candidate]:
    """The rows of one run for a segment, each with its own key."""
    return _candidates(run_store, m, flow_year, "segment")


def _run_objects(run_store: RunStore, m: RunManifest, flow_year: int | None) -> list[_Candidate]:
    """The rows of one run of an object, each with its own key."""
    return _candidates(run_store, m, flow_year, "object")


def _candidates(run_store: RunStore, m: RunManifest, flow_year: int | None, kind: Kind) -> list[_Candidate]:
    """The candidates of one run: per company, field and year the field with the latest `period_end`, then the first; the rows for segments
    and of objects each with its own key."""
    states = item_states(run_store, m.run_id)
    queued = {r["item_key"] for r in run_store.read_review_queue(m.run_id) if r.get("item_key")}
    schema = load_run_schema(run_store, m.run_id)
    derived = {f.field_id for f in schema.fields if f.derived_rule or f.computed_from} if schema else set()
    best: dict[tuple, tuple[str, _Candidate]] = {}
    for full in run_store.read_results(m.run_id):
        company_id = str(full.get("company_id") or "")
        if not company_id:
            continue
        record = {k: full[k] for k in _RECORD_KEYS if k in full}
        for full_f in full.get("fields", []):
            basis = str(full_f.get("basis") or "")
            if not _is_kind(basis, kind):
                continue
            f = {k: full_f[k] for k in _FIELD_KEYS if k in full_f}
            year = _year_of(f, flow_year, m.created_at)
            key = results_field_key(record, f)
            state = states.get(key)
            slot = (company_id.lower(), f["field_id"], year, *((key,) if kind != "single" else ()))
            end = str(f.get("period_end") or "")
            if slot not in best or end > best[slot][0]:
                when = _instant(state.rows[-1].get("decided_at", "") if state else m.created_at)
                best[slot] = (end, _Candidate(m.run_id, company_id, record, f, year, key, state, key in queued, when,
                                              _is_dropped(state), f["field_id"] in derived))
    return [c for _, c in best.values()]


def _scan(run_store: RunStore, runs: list[RunManifest], flow_years: dict[str, int], kind: Kind = "single") -> list[list[_Candidate]]:
    """The candidates of every run, newest run first; a run is read again only when its rows or its year changed.
    Requests run in threads, so a call never changes the dict it reads: it builds a new one and swaps it in.
    `kind`: the rows for segments or of objects instead of the single values."""
    kept_scans = _SCANS[kind]
    kept = kept_scans.get(run_store, {})
    stamps = run_store.content_stamps([m.run_id for m in runs])
    fresh: dict[str, tuple[tuple, list[_Candidate]]] = {}
    for m in runs:
        flow_year = flow_years.get(m.run_id) or flow_years.get(str(m.params.get("batch_id")))
        key = (stamps[m.run_id], flow_year, m.created_at)
        old = kept.get(m.run_id)
        fresh[m.run_id] = old if old and old[0] == key else (key, {"single": _run_candidates, "segment": _run_segments, "object": _run_objects}[kind](run_store, m, flow_year))
    kept_scans[run_store] = fresh  # a run that is gone drops out here
    return [fresh[m.run_id][1] for m in runs]


def _scalar(v):
    return v if v is None or isinstance(v, int | float | str | bool) else json.dumps(v)


def _decided_cell(c: _Candidate) -> tuple[Status, object, str | None]:
    """Status, value and unit of a candidate with decision rows."""
    s, f = c.state, c.field
    if s.state not in FINAL_STATES:
        return "needs_you", f.get("value"), f.get("unit")
    if s.effective.get("decision") == "reject":  # only "not disclosed" got past `_is_dropped`
        return "not_disclosed", None, f.get("unit")
    accepted = accepted_field(c.record, f, {c.item_key: s.effective}, set(), {c.item_key})
    if accepted is None:  # a final hold or escalation
        return "needs_you", f.get("value"), f.get("unit")
    if accepted.get("value") is None:  # approving a field with no value confirms it was not found
        return "not_disclosed", None, accepted.get("unit")
    return "approved", accepted.get("value"), accepted.get("unit")


def _undecided_cell(c: _Candidate) -> tuple[Status, object, str | None]:
    """Nobody decided it: a pipeline answer that was auto-accepted is only `unreviewed`, never `approved` (a found
    value) or `not_disclosed` (a miss); both words are for a person's decision."""
    f = c.field
    if f.get("route") in ("review", "hold") or c.queued:
        return "needs_you", f.get("value"), f.get("unit")
    found = f.get("value_state") in ("found", "zero")
    return "unreviewed", f.get("value") if found else None, f.get("unit")


def _cell(c: _Candidate, company_id: str) -> GridCell:
    status, value, unit = _decided_cell(c) if c.state else _undecided_cell(c)
    if c.derived and (status == "approved" or (status == "unreviewed" and value is not None)):
        status = "calculated"
    return GridCell(company_id=company_id, field_id=c.field["field_id"], year=c.year, value=_scalar(value),
                    unit=unit, status=status, run_id=c.run_id, item_key=c.item_key, basis=c.field.get("basis") or None,
                    object_name=c.field.get("object_name") or None,
                    dated=str(c.field.get("period_end") or "")[:4].isdigit(), applies=c.field.get("value_state") != "not_applicable",
                    # a correction is in the unit the value had, so only a new unit settles the scale
                    hidden_scale=unit == c.field.get("unit") and hides_scale(unit, c.field.get("raw_value_text")))


def busiest_year(years: Iterable[int]) -> int | None:
    """The year with the most cells, the newer on a tie; `years` has one entry per cell."""
    per_year = Counter(years)
    return max(per_year, key=lambda y: (per_year[y], y), default=None)


def _is_settled(c: _Candidate) -> bool:
    """A person decided it for good: a value or "not disclosed"."""
    return c.state is not None and _decided_cell(c)[0] != "needs_you"


_Slot = tuple[str, str, int]  # company in lower case, field, year
SETTLED = ("approved", "calculated", "not_disclosed")


def _is_corrected(c: _Candidate) -> bool:
    """A person wrote the value, so it no longer is what the run computed."""
    return c.state is not None and c.state.state in FINAL_STATES and c.state.effective.get("decision") in ("edit", "correct")


class _Standing:
    """The cell each slot shows once computed values are held to their inputs: one counts as `calculated` only while every
    input shown is settled and is what the value was made from, or while a person corrected it after its inputs were
    decided. The best ranked one that fits is shown, also instead of a newer open one; when none does, the winner is."""

    def __init__(self, ranked: dict[_Slot, list[_Candidate]], inputs: dict[str, list[str]], values: dict[tuple[str, _Slot], dict]) -> None:
        self.ranked, self.inputs = ranked, inputs  # a slot's candidates, the winner first; computed field -> its inputs
        self.values = values  # (run id, slot) -> the field the run stored there
        self.shown: dict[_Slot, tuple[_Candidate, GridCell]] = {}

    def cell(self, slot: _Slot) -> GridCell:
        return self._shown(slot)[1]

    def _shown(self, slot: _Slot) -> tuple[_Candidate, GridCell]:
        if slot not in self.shown:
            self.shown[slot] = self._pick(slot)
        return self.shown[slot]

    def _pick(self, slot: _Slot) -> tuple[_Candidate, GridCell]:
        first = self.ranked[slot][0]
        winner = _cell(first, first.company_id)
        if not first.derived or winner.status == "not_disclosed":
            return first, winner
        for c in self.ranked[slot]:
            cell = _cell(c, c.company_id)
            if cell.status == "calculated" and self._fits(c, slot):
                return c, cell
        return first, winner.model_copy(update={"status": "unreviewed"}) if winner.status == "calculated" else winner

    def _fits(self, c: _Candidate, slot: _Slot) -> bool:
        return all(self._input_fits(c, at, used) for at, used in self._used(c, slot).items())

    def _input_fits(self, c: _Candidate, at: _Slot, used: dict) -> bool:
        if at not in self.ranked:  # nothing is shown for the input: right for a value that was made without it
            return used.get("value") is None
        shown_c, shown = self._shown(at)
        settled = shown.status in SETTLED
        if _is_corrected(c):
            return settled and shown_c.time <= c.time
        if shown.value is None and used.get("value") is None:  # approving a "No" also settles what it did not find
            return settled or _is_settled(c)
        return settled and shown.unit == used.get("unit") and same_value(shown.value, _scalar(used.get("value")))

    def _used(self, c: _Candidate, slot: _Slot) -> dict[_Slot, dict]:
        """What each input was when the value was made: the row's own note, and for an input it does not name (a "No" names
        only what was found, a yes/no rule nothing) what its run read."""
        company, field, year = slot
        noted = c.field.get("computed_used") or []
        used = {(company, u["field_id"], int(end[:4]) if (end := str(u.get("period_end") or ""))[:4].isdigit() else year): u for u in noted}
        named = {u["field_id"] for u in noted}
        return used | {(at := (company, i, year)): self.values.get((c.run_id, at), {}) for i in self.inputs.get(field, []) if i not in named}


def _keeping_decided(c: _Candidate) -> tuple[bool, datetime]:
    """Ranks a slot's candidates: what a person decided comes before anything later that nobody has decided."""
    return _is_settled(c), c.time


def companies_with_value(run_store: RunStore, flow_years: dict[str, int], *, fields: set[str], companies: set[str]) -> set[str]:
    """The companies (lower-case keys) for which `cells_keeping_decided` has a value or a confirmed "not disclosed", in any year.
    Stops at a company's first one, so it is much quicker than building every cell."""
    slots: dict[str, dict[tuple[str, int], list[_Candidate]]] = defaultdict(lambda: defaultdict(list))
    for candidates in _scan(run_store, run_store.extraction_runs(), flow_years):
        for c in candidates:
            company = c.company_id.lower()
            if company in companies and c.field["field_id"] in fields and not c.dropped:
                slots[company][c.field["field_id"], c.year].append(c)

    def holds(ranked: list[_Candidate]) -> bool:
        winner = max(ranked, key=_keeping_decided)
        cell = _cell(winner, winner.company_id)
        return cell.value is not None or cell.status == "not_disclosed"
    return {company for company, own in slots.items() if any(holds(ranked) for ranked in own.values())}


def _ranked(run_store: RunStore, flow_years: dict[str, int], fields: set[str], companies: set[str]) -> tuple[dict[_Slot, list[_Candidate]], dict]:
    """Every slot's candidates the person did not reject, the one a project shows first (what a person decided comes before anything later
    nobody has decided), and what each run stored in each slot."""
    ranked: dict[_Slot, list[_Candidate]] = defaultdict(list)
    values: dict[tuple[str, _Slot], dict] = {}
    for candidates in _scan(run_store, run_store.extraction_runs(), flow_years):  # newest run first, so a time tie goes to it
        for c in candidates:
            if c.field["field_id"] not in fields or c.company_id.lower() not in companies:
                continue
            slot = (c.company_id.lower(), c.field["field_id"], c.year)
            values[c.run_id, slot] = c.field
            if not c.dropped:
                ranked[slot].append(c)
    for rows in ranked.values():
        rows.sort(key=_keeping_decided, reverse=True)
    return ranked, values


def cells_keeping_decided(
    run_store: RunStore, flow_years: dict[str, int], *, fields: set[str], companies: set[str], inputs: dict[str, list[str]] | None = None,
) -> list[GridCell]:
    """The winning cell of every company, field and year, where a value a person decided is never replaced by a later one
    nobody has decided (an Argus project's rule; the ledger's newest value wins). `companies`: keys in lower case.
    `inputs`: computed field -> the fields it is made from; with it a computed value must fit them (`_Standing`)."""
    ranked, values = _ranked(run_store, flow_years, fields, companies)
    if inputs is None:
        return [_cell(rows[0], rows[0].company_id) for rows in ranked.values()]
    standing = _Standing(dict(ranked), inputs, values)
    return [standing.cell(slot) for slot in ranked]


def stored_values(run_store: RunStore, flow_years: dict[str, int], *, fields: set[str], companies: set[str]) -> dict[_Slot, list[GridCell]]:
    """Every value a company has stored for a field and year, in any run, that a person did not reject: the one a project shows first.
    These are the values a case can pick. `companies`: keys in lower case."""
    return {slot: [_cell(c, c.company_id) for c in rows] for slot, rows in _ranked(run_store, flow_years, fields, companies)[0].items()}


def segment_cells(run_store: RunStore, flow_years: dict[str, int], *, fields: set[str], companies: set[str]) -> list[GridCell]:
    """Every row for a segment (`basis` `segment:…`) a person did not reject, newest run first; a company's rows of one field, year and
    run come together. `companies`: keys in lower case. Values are not held to decisions: a row is settled or open as its own status says."""
    out = []
    for candidates in _scan(run_store, run_store.extraction_runs(), flow_years, "segment"):
        out += [_cell(c, c.company_id) for c in candidates if c.field["field_id"] in fields and c.company_id.lower() in companies and not c.dropped]
    return out


def object_cells(run_store: RunStore, flow_years: dict[str, int], *, fields: set[str], companies: set[str]) -> list[GridCell]:
    """Every row of an object (`basis` `object:…`) a person did not reject, newest run first, each with its own key and the object's name as
    printed. `companies`: keys in lower case. Like the rows for segments, a row is settled or open as its own status says."""
    out = []
    for candidates in _scan(run_store, run_store.extraction_runs(), flow_years, "object"):
        out += [_cell(c, c.company_id) for c in candidates if c.field["field_id"] in fields and c.company_id.lower() in companies and not c.dropped]
    return out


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
    for candidates in _scan(run_store, run_store.extraction_runs(), flow_years):  # newest run first, so a time tie goes to it
        for c in candidates:
            if (want_companies and c.company_id.lower() not in want_companies) or (want_fields and c.field["field_id"].lower() not in want_fields):
                continue
            names.setdefault(c.company_id.lower(), c.record.get("name") or c.company_id)
            spelling.setdefault(c.company_id.lower(), c.company_id)
            field_names.setdefault(c.field["field_id"], c.field.get("field_name") or c.field["field_id"])
            slot = (c.company_id.lower(), c.field["field_id"], c.year)
            if not c.dropped and (slot not in winners or c.time > winners[slot].time):
                winners[slot] = c
    years = sorted({y for _, _, y in winners}, reverse=True)
    if year is None:
        year = busiest_year(y for _, _, y in winners)
    in_year = [c for (_, _, y), c in winners.items() if y == year]
    by_name = sorted({c.company_id.lower() for c in in_year}, key=lambda k: names[k].lower())
    keep = set(by_name[:limit])
    cells = [_cell(c, spelling[c.company_id.lower()]) for c in in_year if c.company_id.lower() in keep]
    cell_fields = sorted({c.field_id for c in cells}, key=lambda i: field_names[i].lower())
    return LedgerGrid(
        year=year, years=years, companies_total=len(by_name),
        companies=[GridCompany(company_id=spelling[k], name=names[k]) for k in by_name[:limit]],
        fields=[GridField(field_id=i, name=field_names[i]) for i in cell_fields], cells=cells,
    )
