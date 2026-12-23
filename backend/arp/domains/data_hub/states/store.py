"""The stored states and loads of the Data Hub (spec `data-hub`, decisions 6 to 8). A state is one document, a load is one
document with its checked rows. A step on a state runs inside `changing`, which lets one through at a time."""

from __future__ import annotations

import calendar
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import Connection, func, select, text
from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.db.change_journal import RELEASE
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import DataChange
from arp.db.postgres_models import HoldingModel
from arp.db.session import transaction
from arp.domains.data_hub.states import views
from arp.schemas.common import now_iso

STATES, LOADS, ROWS, BETWEEN = "data_hub_states", "data_hub_loads", "data_hub_load_rows", "data_hub_accepted"
START = "start"  # the data stored before the first release, no document
SENT = ("waiting", "scheduled", "applying", "failed")  # one of these at most, next to one collecting and one in use


BEING_WRITTEN = "A release is being written. Try again in a few minutes."
LOAD_IT_IN_THE_HUB = "Data counts only after a release now. Load the file in the Data Hub under Feeds, then send it for release."


class Refused(ClientInputError):
    """The step does not fit the state it meets."""

    status_code = 409


class Unknown(ClientInputError):
    status_code = 404


class Invalid(ClientInputError):
    status_code = 422


class Person(BaseModel):
    user_id: str
    name: str
    role: str

    @classmethod
    def of(cls, user: Principal) -> Person:
        return cls(user_id=user.user_id, name=user.name, role=user.role)


ARP = Person(user_id="system", name="ARP", role="system")  # a scheduled pull


class Acceptance(BaseModel):
    point_id: str
    reason: str
    by: str
    at: str
    valid: Literal["state", "standing"]
    limit_pct: float | None = None
    facts_key: str  # what was accepted; other facts open the point again
    esg_loads: list[str] = []  # the ESG loads there were: a new one ends a standing acceptance of `no_esg`


class DatasetHead(BaseModel):
    """The version an Argus project handed over, for a load of the feed `dataset`."""

    project_id: str
    project: str
    addon_id: str | None
    year: int
    version: int
    approved: int
    not_disclosed: int
    open: int


class LoadHead(BaseModel):
    """A load without its rows. Its rows by feed: one position, one issuer (`issuer_id, name, identifiers, sectors`), one
    company with its values, or one value of a dataset."""

    load_id: str
    state_id: str | None
    feed: views.FeedName
    source_id: str
    name: str
    as_of: str | None
    slot: str
    file_name: str | None
    file_ref: str | None = None
    row_count: int
    loaded_by: str | None
    loaded_at: str
    ended: Literal["undone", "replaced", "rejected"] | None = None
    detail: str = ""
    part: views.LoadPart | None = None
    jumps: list[views.EsgJump] = []
    dataset: DatasetHead | None = None


class Load(LoadHead):
    rows: list[dict[str, Any]] = []

    def kept_rows(self) -> list[dict[str, Any]]:
        """Of a load of ESG values: without those a person left out."""
        left_out = {(jump.company_id, jump.field_id) for jump in self.jumps if jump.keep is False}
        return [{field: value for field, value in row.items() if (row["company_id"], field) not in left_out} for row in self.rows]


class State(BaseModel):
    state_id: str
    created_at: str
    status: views.StateStatus = "collecting"
    created_by: Person
    sent_by: Person | None = None
    sent_at: str | None = None
    sent_note: str | None = None
    effective_on: str | None = None
    released_by: Person | None = None
    released_at: str | None = None
    returned: views.ReturnNote | None = None
    going_back: views.ReturnNote | None = None
    going_back_by: Person | None = None
    error: str | None = None
    accepted: list[Acceptance] = []
    applying_since: str | None = None
    refused: views.ReturnNote | None = None  # going back was asked for and refused; goes with the next request
    refused_to: Person | None = None
    before: str | None = None  # the state in use when this one was released
    change_id: str | None = None  # the release in the change journal
    newest_day: str | None = None  # once released: the newest day of the holdings people saw from then on, also of portfolios it did not bring
    counts: views.StateCounts | None = None  # as released; the other figures of the release are a document of their own
    step: int = 0  # goes up with every step, so that a decision on an older look at the state is refused


# --- reading ---


def documents(session: Session, namespace: str) -> JsonDocumentRepo:
    session.flush()
    connection: Connection = session.connection()
    return JsonDocumentRepo(connection, namespace)


@contextmanager
def changing(dsn: str) -> Iterator[Session]:
    with transaction(dsn) as session:
        lock(session)
        yield session


def lock(session: Session) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('data_hub_states'))"))


def start_writing(session: Session) -> None:
    """Held until the transaction ends. A release reads whose each security is and writes that minutes later: nobody may decide
    otherwise in between, or the release would overwrite it. Waits for the decisions being saved right now."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('data_hub_companies'))"))


def refuse_while_writing(session: Session) -> None:
    """Before a match, a merge or the undo of one. Refused instead of kept waiting, because a large release takes minutes."""
    if not session.scalar(text("SELECT pg_try_advisory_xact_lock_shared(hashtext('data_hub_companies'))")):
        raise Refused(BEING_WRITTEN)


def read_states(session: Session) -> list[State]:
    return [State.model_validate(doc) for _, doc in documents(session, STATES).list_items()]


def get_state(session: Session, state_id: str) -> State:
    if (doc := documents(session, STATES).get(state_id)) is None:
        raise Unknown("Unknown data state.")
    return State.model_validate(doc)


def state_with(session: Session, *statuses: str) -> State | None:
    """The one state in one of these statuses; there is never a second one."""
    return next((state for state in read_states(session) if state.status in statuses), None)


def loads_of(session: Session, state_id: str) -> list[Load]:
    """The loads a state holds, with their rows, in the order they came."""
    heads = heads_of(session, state_id)
    rows = documents(session, ROWS).get_many([head.load_id for head in heads])
    return [Load(**dict(head), **rows[head.load_id]) for head in heads]


def heads_of(session: Session, state_id: str) -> list[LoadHead]:
    heads = [LoadHead.model_validate(doc) for _, doc in documents(session, LOADS).list_items(state_id=state_id)]
    return sorted((head for head in heads if head.ended is None), key=lambda head: (head.loaded_at, head.name))


def load_heads(session: Session) -> list[LoadHead]:
    """Every load there ever was, without rows, newest first."""
    heads = [LoadHead.model_validate(doc) for _, doc in documents(session, LOADS).list_items()]
    return sorted(heads, key=lambda load: load.loaded_at, reverse=True)


def get_load(session: Session, load_id: str) -> Load:
    if (doc := documents(session, LOADS).get(load_id)) is None:
        raise Unknown("Unknown load.")
    return Load(**doc, **(documents(session, ROWS).get(load_id) or {}))


# --- writing ---


def save_state(session: Session, state: State) -> None:
    state.step += 1
    documents(session, STATES).put(state.state_id, state.model_dump(mode="json"))


def save_load(session: Session, load: LoadHead) -> None:
    documents(session, LOADS).put(load.load_id, load.model_dump(mode="json", exclude={"rows"}))


def save_rows(session: Session, load: Load) -> None:
    """Once, when the load comes in. A document of their own, because every list of loads reads the heads of all of them."""
    documents(session, ROWS).put(load.load_id, load.model_dump(mode="json", include={"rows"}))


def new_id() -> str:
    return uuid4().hex[:12]


def collecting_state(session: Session, by: Person) -> State:
    """The state that collects loads, a new one if there is none. It starts with the points accepted since the last one was sent."""
    if state := state_with(session, "collecting"):
        return state
    state = State(state_id=new_id(), created_at=now_iso(), created_by=by, accepted=accepted_between(session))
    save_accepted_between(session, [])
    save_state(session, state)
    return state


def put_load(session: Session, state: State, load: LoadHead) -> None:
    """Into its slot; what was there is `replaced`."""
    for other in heads_of(session, state.state_id):
        if other.slot == load.slot:
            other.ended = "replaced"
            save_load(session, other)
    load.state_id = state.state_id
    save_load(session, load)


def drop_if_empty(session: Session, state: State) -> None:
    """A collecting state without a load is no state. Its accepted points wait for the next one."""
    if heads_of(session, state.state_id):
        return
    save_accepted_between(session, state.accepted)
    documents(session, STATES).delete(state.state_id)


def collect_again(session: Session, state: State) -> None:
    """`state` was sent or released and collects again. The state that collected meanwhile goes into it: its loads win."""
    newer = state_with(session, "collecting")
    state.status, state.effective_on, state.released_by, state.released_at, state.error = "collecting", None, None, None, None
    state.before, state.change_id, state.counts, state.going_back, state.going_back_by, state.newest_day = None, None, None, None, None, None
    newer_accepted = newer.accepted if newer else accepted_between(session)
    state.accepted = merge_accepted(state.accepted, newer_accepted)
    save_accepted_between(session, [])
    save_state(session, state)
    if newer is None:
        return
    for load in heads_of(session, newer.state_id):
        put_load(session, state, load)
    documents(session, STATES).delete(newer.state_id)


# --- accepted points while no state collects ---


def accepted_between(session: Session) -> list[Acceptance]:
    doc = documents(session, BETWEEN).get("all") or {"accepted": []}
    return [Acceptance.model_validate(a) for a in doc["accepted"]]


def save_accepted_between(session: Session, accepted: list[Acceptance]) -> None:
    documents(session, BETWEEN).put("all", {"accepted": [a.model_dump(mode="json") for a in accepted]})


def merge_accepted(old: list[Acceptance], new: list[Acceptance]) -> list[Acceptance]:
    return list({a.point_id: a for a in [*old, *new]}.values())


# --- the old ways in ---


def refuse_after_release(dsn: str) -> None:
    """The uploads and commands from before the Data Hub kept states end with the first release (decision 15)."""
    if ever_released(dsn):
        raise Refused(LOAD_IT_IN_THE_HUB)


def ever_released(dsn: str) -> bool:
    """Also after going back from the first release: what somebody took back must not come in again past the release."""
    with transaction(dsn) as session:
        return session.scalar(select(DataChange.change_id).where(DataChange.kind == RELEASE).limit(1)) is not None


# --- names and dates ---


def day(iso: str) -> str:
    """`2026-11-30` as `30 Nov 2026`."""
    value = date.fromisoformat(iso[:10])
    return f"{value.day} {value:%b %Y}"


def month_end(month: str) -> str:
    year, number = map(int, month[:7].split("-"))
    return f"{month[:7]}-{calendar.monthrange(year, number)[1]:02d}"


def newest_day(session: Session, state: State | None = None) -> str | None:
    """The newest day of the portfolios in use; for a released `state` as it was then."""
    if state and state.status in ("in_use", "earlier"):
        return state.newest_day
    newest = session.scalar(select(func.max(HoldingModel.as_of_date)).where(HoldingModel.kind == "portfolio"))
    return str(newest) if newest else None


def state_date(loads: list[Load] | list[LoadHead], newest: str | None) -> str | None:
    """The newest date of the holdings, else of the index weights, else of the ESG values; never older than `newest`, the day
    people see anyway."""
    for feed in ("holdings", "index", "esg"):
        if dates := [load.as_of for load in loads if load.feed == feed and load.as_of]:
            return max([*dates, newest or ""])
    return None


def state_name(as_of: str | None, released_at: str | None = None) -> str:
    """By its date; a state without one, only an Argus dataset or issuers, by the day of its release."""
    named_after = as_of or released_at
    return f"State of {day(named_after)}" if named_after else "New state"


def name_of(session: Session, state: State) -> str:
    return state_name(state_date(heads_of(session, state.state_id), newest_day(session, state)), state.released_at)


def name_in_text(name: str) -> str:
    """After `the`: `state of 30 Nov 2026`."""
    return name[0].lower() + name[1:]
