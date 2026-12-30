"""Loads of the new data state (spec `data-hub`, decisions 11, 12 and 19): a checked file goes in, comes out again, or replaces an
earlier one of its slot; and the history of every load, also of those from before the Data Hub kept states."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.core.errors import ClientInputError
from arp.core.months import month_end
from arp.db.session import transaction
from arp.domains.data_hub.states import master_files, views
from arp.domains.data_hub.states.columns import REMEMBERED, headers_key
from arp.domains.data_hub.states.feeds import SIMULATED, source_name
from arp.domains.data_hub.states.files import Checked, Upload, check_upload, slot_taken
from arp.domains.data_hub.states.held import KIND_OF_FEED, finder_for, securities_in, snapshot_of, snapshots_in_use
from arp.domains.data_hub.states.store import (
    SENT,
    Invalid,
    Load,
    LoadHead,
    Person,
    Refused,
    State,
    changing,
    collecting_state,
    day,
    documents,
    drop_if_empty,
    get_load,
    get_state,
    heads_of,
    load_heads,
    loads_of,
    new_id,
    newest_day,
    put_load,
    read_states,
    save_load,
    save_rows,
    save_state,
    state_date,
    state_with,
)
from arp.domains.data_hub.states.tables import table_csv
from arp.portfolio.climate.esg_intake import FIELD_IDS
from arp.schemas.common import now_iso
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

_STATUS_IN = {"collecting": "new", "in_use": "in_use", "earlier": "earlier", **dict.fromkeys(SENT, "waiting")}
_CSV_FIRST = ("security_id", "issuer_id", "company_id", "company", "isin", "lei", "name", "asset_class", "weight", "quantity", "price", "market_value", "currency")
_FEED_OF_RECORD = {"holdings": "holdings", "esg": "esg", "security_master": "security_master", "news": "news"}


class FileRejected(ClientInputError):
    """The file has errors: nothing of it is stored but the note that it was refused."""

    status_code = 422

    def __init__(self, errors: list[views.LoadError]) -> None:
        rows = {e.row for e in errors if e.row is not None}
        super().__init__(f"The file was not loaded: {len(rows)} rows have errors." if rows else f"The file was not loaded: {errors[0].message}.")
        self.errors = errors


@dataclass
class LoadOptions:
    replace: bool = False
    remember: bool = False
    keep_held: bool = True


# --- into the new state ---


def check_file(dsn: str, upload: Upload, today: date) -> views.LoadCheck:
    with transaction(dsn) as session:
        checked = _check(session, upload, today)
    return views.LoadCheck(
        needs_columns=checked.needs_columns, columns=checked.columns, errors=checked.errors, parts=[load.part for load in checked.loads if load.part],
        master=checked.master, jumps=[jump for load in checked.loads for jump in load.jumps], left_out=0)


def _check(session: Session, upload: Upload, today: date) -> Checked:
    state = state_with(session, "collecting")
    return check_upload(session, upload, loads_of(session, state.state_id) if state else [], today)


def load_file(dsn: str, upload: Upload, options: LoadOptions, by: Person, today: date) -> list[views.HubLoad]:
    """The file's loads, stored into the new state. A file with errors is refused as a whole and noted in the history."""
    upload.columns = upload.columns or {}  # a load asks nothing: a missing column is an error
    try:
        with changing(dsn) as session:
            checked = _check(session, upload, today)
            if checked.errors:
                raise FileRejected(checked.errors)
            if options.remember:
                headers = {c.header: c.field for c in checked.columns}
                documents(session, REMEMBERED).put(headers_key(upload.feed, list(headers)), headers)
            if options.keep_held and upload.feed == "security_master":
                _keep_held_issuers(session, checked.loads[0], today)
            return store_loads(session, checked.loads, by, replace=options.replace)
    except FileRejected as exc:
        note_rejected(dsn, upload, by, str(exc))
        raise


def _keep_held_issuers(session: Session, load: Load, today: date) -> None:
    load.rows = master_files.keep_held(session, load.rows, snapshots_in_use(session), today)
    load.row_count = len(load.rows)


def store_loads(session: Session, loads: list[Load], by: Person, *, replace: bool) -> list[views.HubLoad]:
    """Into the new state, all of them or none."""
    state = collecting_state(session, by)
    taken = {load.slot for load in heads_of(session, state.state_id)}
    for load in loads:
        if load.slot in taken and not replace:
            raise Refused(slot_taken(load))
    at = now_iso()
    for load in loads:
        load.loaded_by, load.loaded_at = by.name, at
        put_load(session, state, load)
        save_rows(session, load)
    return [load_view(load, state.status) for load in loads]


def note_rejected(dsn: str, upload: Upload, by: Person, detail: str) -> None:
    """A refused file or a failed pull, for the history and the feed's status."""
    as_of = upload.as_of if upload.feed != "esg" else month_end(upload.as_of or "")
    load = Load(load_id=new_id(), state_id=None, feed=upload.feed, source_id=upload.source_id or "-", name=upload.source_id or "", as_of=as_of, slot="-",
                file_name=upload.file_name or None, row_count=0, loaded_by=by.name, loaded_at=now_iso(), ended="rejected", detail=detail)  # fmt: skip
    with transaction(dsn) as session:
        save_load(session, load)


def undo_load(dsn: str, load_id: str) -> views.HubLoad:
    with changing(dsn) as session:
        load, state = _load_of_collecting_state(session, load_id)
        load.ended = "undone"
        save_load(session, load)
        drop_if_empty(session, state)
        return load_view(load, None)


def decide_jump(dsn: str, load_id: str, decision: views.JumpDecision) -> views.HubLoadDetail:
    with changing(dsn) as session:
        load, state = _load_of_collecting_state(session, load_id)
        jump = next((j for j in load.jumps if (j.company_id, j.field_id) == (decision.company_id, decision.field_id)), None)
        if jump is None:
            raise Invalid("This load has no such jump.")
        jump.keep = decision.keep
        save_load(session, load)
        save_state(session, state)
        return _detail(session, load, state)


def _load_of_collecting_state(session: Session, load_id: str) -> tuple[Load, State]:
    load = get_load(session, load_id)
    if load.ended or load.state_id is None:
        raise Refused(f"This load is {load.ended or 'no longer in the new state'} already.")
    state = get_state(session, load.state_id)
    if state.status == "collecting":
        return load, state
    as_of = state_date(heads_of(session, state.state_id), newest_day(session, state))
    name = f"The state of {day(as_of)}" if as_of else "The state"
    if state.status in SENT:
        raise Refused(f"{name} is already sent. Take it back first.")
    raise Refused(f"{name} is in use. Go back on the page Release." if state.status == "in_use" else f"{name} was in use earlier.")


# --- reading ---


def load_view(load: LoadHead, state_status: str | None) -> views.HubLoad:
    status = load.ended or _STATUS_IN[state_status or "earlier"]
    return views.HubLoad(
        load_id=load.load_id, state_id=load.state_id, feed=load.feed, source_id=load.source_id, name=load.name, as_of=load.as_of, file_name=load.file_name,
        rows=load.row_count, status=status, loaded_by=load.loaded_by, loaded_at=load.loaded_at, detail=load.detail)  # type: ignore[arg-type]


def read_load(dsn: str, load_id: str) -> views.HubLoadDetail:
    with transaction(dsn) as session:
        load = get_load(session, load_id)
        return _detail(session, load, get_state(session, load.state_id) if load.state_id and not load.ended else None)


def _detail(session: Session, load: Load, state: State | None) -> views.HubLoadDetail:
    if load.part and load.feed in KIND_OF_FEED and state and state.status == "collecting":  # a match since then counts
        snapshot = snapshot_of(load)
        finder = finder_for(session, [snapshot], loads_of(session, state.state_id))
        load.part.unmatched = sum(s.unmatched for s in securities_in([snapshot], finder))
    view = load_view(load, state.status if state else None)
    return views.HubLoadDetail(**view.model_dump(), parts=[load.part] if load.part else [], jumps=load.jumps)


def load_csv(dsn: str, load_id: str) -> str:
    with transaction(dsn) as session:
        rows = [_flat(row) for row in get_load(session, load_id).rows]
    return table_csv(rows, sorted({column for row in rows for column in row}, key=lambda c: (_CSV_FIRST.index(c) if c in _CSV_FIRST else len(_CSV_FIRST), c)))


def _flat(row: dict) -> dict:
    """An issuer of a Security Master file in one line: `identifiers` as `ISIN DE000… | LEI …`, each sector code as a column."""
    if "identifiers" not in row:
        return row
    return {"issuer_id": row["issuer_id"], "name": row["name"], "identifiers": " | ".join(f"{i['scheme']} {i['value']}" for i in row["identifiers"]), **row["sectors"]}


def list_loads(dsn: str, feed: views.FeedName | None, limit: int, before: str | None) -> list[views.HubLoad]:
    """Newest first: the loads of the Data Hub, and those recorded before it."""
    with transaction(dsn) as session:
        found = history(session, read_states(session), load_heads(session))
    kept = [load for load in found if (feed is None or load.feed == feed) and (before is None or load.loaded_at < before)]
    return kept[:limit]


def history(session: Session, states: list[State], heads: list[LoadHead]) -> list[views.HubLoad]:
    status_of = {state.state_id: state.status for state in states}
    ours = [load_view(head, status_of.get(head.state_id or "")) for head in heads]
    replaced = {(load.feed, load.source_id) for load in ours if load.status == "in_use"}
    return sorted([*ours, *_recorded_before(session, replaced)], key=lambda load: load.loaded_at, reverse=True)


_ANY_ESG_VALUE = text("SELECT EXISTS (SELECT 1 FROM portfolio_observations WHERE field_id = ANY(:fields) AND source <> :simulated)")
_HELD = text("SELECT kind, portfolio_id, as_of_date, COUNT(*) FROM holdings GROUP BY 1, 2, 3 ORDER BY 3 DESC")


def _recorded_before(session: Session, replaced: set[tuple[str, str]]) -> list[views.HubLoad]:
    """The `load_recorded` events of the old uploads and imports. Those a release wrote belong to its loads."""
    store = PostgresPortfolioStore(session.connection())  # type: ignore[arg-type]  # a connection works as the DSN
    holders = {h.holder_id: h for h in store.list_holders()}
    names = {p.portfolio_id: p.name for p in store.list_portfolios()}
    held: dict[tuple[str, str], list[tuple[str, int]]] = {}  # newest date first
    for kind, holder_id, as_of, count in session.execute(_HELD):
        held.setdefault(("index" if kind == "index" else "holdings", holder_id), []).append((as_of, count))
    events = [e for e in store.list_governance_events() if e.get("event_type") == "load_recorded" and not e.get("load_id")]
    esg_there = any(e["kind"] == "esg" for e in events) and bool(session.scalar(_ANY_ESG_VALUE, {"fields": FIELD_IDS, "simulated": SIMULATED}))
    newer, found = set(replaced), []
    for number, event in reversed(list(enumerate(events))):
        source_id, holder = event["source_id"], holders.get(event["source_id"])
        is_index = event["kind"] == "holdings" and source_id not in names and holder is not None and holder.kind == "index"
        feed = "index" if is_index else _FEED_OF_RECORD[event["kind"]]
        good = event["status"] == "ok"
        as_of, rows, there = _date_and_rows(event, held.get((feed, source_id), []))
        if feed == "esg" and rows == 0:  # an old record without its rows: the values ARP holds say whether it brought any
            there = esg_there and source_id != SIMULATED
        in_use = good and there and (feed, source_id) not in newer
        if in_use:
            newer.add((feed, source_id))
        found.append(views.HubLoad(
            load_id=f"record-{number}", state_id=None, feed=feed, source_id=source_id, name=names.get(source_id) or (holder.name if holder else "") or source_name(feed, source_id),
            as_of=as_of if feed != "security_master" else None, file_name=None, rows=rows if good else 0,
            status="rejected" if not good else "in_use" if in_use else "earlier",
            loaded_by=None, loaded_at=event["at"], detail="" if good else event.get("detail") or ""))  # type: ignore[arg-type]
    return found


def _date_and_rows(event: dict[str, Any], held: list[tuple[str, int]]) -> tuple[str, int, bool]:
    """The date and rows of a recorded load, and whether its data can be the one in use. An event knows its month, and not always
    its rows; for holdings, the positions ARP holds for that month know both. Only the newest are in use."""
    if event["kind"] == "holdings" and (of_month := [h for h in held if h[0].startswith(event["month"])]):
        return *of_month[0], of_month[0] == held[0]
    counted = re.match(r"(\d+) (rows|identifiers|new stories)", event.get("detail") or "")
    rows = int(counted[1]) if counted else 0
    return month_end(event["month"]), rows, rows > 0 and event["kind"] != "holdings"
