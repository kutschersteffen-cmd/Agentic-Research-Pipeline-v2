"""The steps of a data state (spec `data-hub`, decisions 22 to 25): send, take back, send back, release and going back. Each runs
under the one lock; a step that no longer fits the state it finds is refused."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from arp.core.auth import Principal, needs_second_person
from arp.core.errors import ClientInputError
from arp.db.change_journal import InTheWay, undo
from arp.db.session import transaction
from arp.db.source_loads import LoadRecord, record_load
from arp.domains.data_hub.checks.run import start_check
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.apply import ReleaseStore, write_state
from arp.domains.data_hub.states.compare import figures_of, store_figures
from arp.domains.data_hub.states.overview import counts_of, view_of
from arp.domains.data_hub.states.picture import Picture, read_picture
from arp.domains.data_hub.states.points import Points, split_points
from arp.domains.data_hub.states.store import (
    SENT,
    START,
    Invalid,
    LoadHead,
    Person,
    Refused,
    State,
    changing,
    collect_again,
    day,
    get_state,
    heads_of,
    lock,
    name_of,
    newest_day,
    read_states,
    save_accepted_between,
    save_state,
    start_writing,
    state_date,
    state_with,
)
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue, has_active_job
from arp.schemas.common import now_iso

logger = logging.getLogger(__name__)

JOB = "data_state_release"
CHANGED_MEANWHILE = "The state has changed. Load the page again."
STOPPED = "The release was interrupted. Nothing was changed. Try again."
# What a release adds here stays when it is taken back: the history, and companies something may refer to by now.
KEPT = ("portfolio_events", "holdings_revisions", "companies", "company_identifiers", "legacy_companies")
_RECORD_OF_FEED = {"holdings": "holdings", "index": "holdings", "esg": "esg", "security_master": "security_master"}


class SecondPersonNeeded(ClientInputError):
    status_code = 403


# --- send, take back, send back ---


def send(dsn: str, state_id: str, wanted: views.SendState, by: Principal, today: date) -> views.HubState:
    if wanted.effective_on and _day(wanted.effective_on) <= today:
        raise Invalid("Choose a date after today.")
    with changing(dsn) as session:
        state = _in(session, state_id, "collecting")
        _refuse_while_sent(session)
        in_use = state_with(session, "in_use")
        if in_use and in_use.going_back:
            raise Refused(f"Going back to {_name_before(session, in_use)} is waiting for a decision.")
        picture, points = _releasable(session, state)
        state.status, state.sent_by, state.sent_at, state.sent_note = "waiting", Person.of(by), now_iso(), (wanted.note or "").strip() or None
        state.effective_on, state.returned, state.error = wanted.effective_on, None, None
        state.counts = counts_of(picture.after, picture, after=True, accepted=len(points.accepted))
        save_accepted_between(session, [a for a in state.accepted if a.valid == "standing"])  # they hold for the next state too
        return _saved(session, state)


def take_back(dsn: str, state_id: str) -> views.HubState:
    with changing(dsn) as session:
        state = _in(session, state_id, "waiting", "scheduled", "failed")
        collect_again(session, state)
        return view_of(session, state)


def send_back(dsn: str, state_id: str, reason: str, by: Principal) -> views.HubState:
    note = _note(reason, by)
    with changing(dsn) as session:
        state = _in(session, state_id, "waiting", "failed")
        state.returned = note
        collect_again(session, state)
        return view_of(session, state)


# --- release ---


def release(dsn: str, state_id: str, by: Principal, today: date) -> views.HubState:
    """`applying`, and the worker writes the data; `scheduled` when it was sent for a later day."""
    with changing(dsn) as session:
        state = _in(session, state_id, "waiting")
        _refuse_own(state.sent_by, by)
        _releasable(session, state)
        state.released_by = Person.of(by)
        later = state.effective_on is not None and _day(state.effective_on) > today
        if later:
            state.status = "scheduled"
        else:
            _start_applying(state)
        view = _saved(session, state)
    if not later:
        enqueue(dsn, JOB, {"state_id": state_id})
    return view


def retry(dsn: str, state_id: str, by: Principal) -> views.HubState:
    with changing(dsn) as session:
        state = _in(session, state_id, "failed")
        _refuse_own(state.sent_by, by)
        state.released_by = Person.of(by)
        _start_applying(state)
        view = _saved(session, state)
    enqueue(dsn, JOB, {"state_id": state_id})
    return view


def _start_applying(state: State) -> None:
    state.status, state.applying_since, state.error = "applying", now_iso(), None


def start_due(dsn: str, today: date) -> list[str]:
    """The scheduled states whose day has come start applying; the worker asks every few minutes."""
    with changing(dsn) as session:
        due = [s for s in read_states(session) if s.status == "scheduled" and s.effective_on and _day(s.effective_on) <= today]
        for state in due:
            _start_applying(state)
            save_state(session, state)
    for state in due:
        enqueue(dsn, JOB, {"state_id": state.state_id})
    return [state.state_id for state in due]


def apply_release(dsn: str, state_id: str, today: date) -> None:
    """The worker's job. Everything is written in one transaction, so readers see the old data until it is done; the lock is only
    taken at its end, so that loading into the next state goes on meanwhile."""
    try:
        with transaction(dsn) as session:
            state = get_state(session, state_id)
            if state.status != "applying" or state.released_by is None:
                return  # taken back or failed before the job started
            start_writing(session)
            picture, points = _releasable(session, state)
            figures, counts = figures_of(picture, points), counts_of(picture.after, picture, after=True, accepted=len(points.accepted))
            change_id = write_state(session, picture, _principal(state.released_by), today)
            lock(session)
            if get_state(session, state_id).step != state.step:
                raise Refused(CHANGED_MEANWHILE)
            store_figures(session, state, figures)
            state.counts, state.change_id = counts, str(change_id)
            _put_in_use(session, state)
    except Exception as exc:
        fail_release(dsn, state_id, str(exc) if isinstance(exc, ClientInputError) else f"The data could not be written ({type(exc).__name__}). Nothing was changed.")
        if not isinstance(exc, ClientInputError):
            raise
    else:
        _check_the_new_data(dsn)


def _check_the_new_data(dsn: str) -> None:
    """The state is in use: ARP checks the rules again (spec data-checks). A check that cannot be queued does not undo a release."""
    try:
        start_check(dsn)
    except Exception:  # noqa: BLE001
        logger.exception("could not queue a data check after a release")


def _put_in_use(session: Session, state: State) -> None:
    if before := state_with(session, "in_use"):
        before.status, before.refused, before.refused_to = "earlier", None, None
        save_state(session, before)
    state.before = before.state_id if before else START
    state.newest_day = newest_day(session)
    state.status, state.released_at, state.applying_since = "in_use", now_iso(), None
    save_state(session, state)


def fail_release(dsn: str, state_id: str, reason: str) -> None:
    with changing(dsn) as session:
        state = get_state(session, state_id)
        if state.status == "applying":
            state.status, state.error, state.applying_since = "failed", reason, None
            save_state(session, state)


def fail_interrupted(dsn: str) -> int:
    """States that are applying although no job works on them any more (the worker's sweep)."""
    cutoff = datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES)
    with transaction(dsn) as session:
        applying = [s for s in read_states(session) if s.status == "applying" and datetime.fromisoformat(s.applying_since or now_iso()) < cutoff]
    lost = [state for state in applying if not has_active_job(dsn, JOB, "state_id", state.state_id)]
    for state in lost:
        fail_release(dsn, state.state_id, STOPPED)
    return len(lost)


# --- going back ---


def ask_to_go_back(dsn: str, state_id: str, reason: str, by: Principal) -> views.HubState:
    note = _note(reason, by)
    with changing(dsn) as session:
        state = None if state_id == START else get_state(session, state_id)
        if state is None or state.status != "in_use" or state.change_id is None:
            raise Refused("There is no earlier state.")
        _refuse_while_sent(session)
        if state.going_back:
            raise Refused("Going back is already asked for.")
        state.going_back, state.going_back_by, state.error, state.refused, state.refused_to = note, Person.of(by), None, None, None
        return _saved(session, state)


def approve_going_back(dsn: str, state_id: str, by: Principal) -> views.HubState:
    """The data of the state before is in use again; this one collects again, with its loads."""
    with changing(dsn) as session:
        state = _asked_to_go_back(session, state_id)
        _refuse_own(state.going_back_by, by)
        start_writing(session)
        try:
            undo(session, state.change_id, by, keep_inserted=KEPT)  # type: ignore[arg-type]
            in_the_way = None
        except InTheWay as exc:  # undo wrote nothing; the reason stays on the state, for whoever clears the way
            in_the_way = exc
            state.error = "; ".join(blocker.title for blocker in exc.blocked_by)
            save_state(session, state)
        else:
            _put_back_in_use(session, state)
        view = view_of(session, state)
    if in_the_way:
        raise in_the_way
    return view


def _put_back_in_use(session: Session, state: State) -> None:
    for load in heads_of(session, state.state_id):
        _record_taken_back(session, load)
    if state.before and state.before != START:
        before = get_state(session, state.before)
        before.status = "in_use"
        save_state(session, before)
    collect_again(session, state)


def _record_taken_back(session: Session, load: LoadHead) -> None:
    """So that today's check for an unchanged file does not skip the values when they are released again."""
    if kind := _RECORD_OF_FEED.get(load.feed):
        store = ReleaseStore(session.connection())  # type: ignore[arg-type]
        store.load_id = load.load_id
        month = now_iso() if load.feed == "security_master" else load.as_of or ""
        record_load(store, LoadRecord(kind=kind, source_id="file" if load.feed == "security_master" else load.source_id, month=month[:7],  # type: ignore[arg-type]
                                      status="taken_back", content_hash="", detail=f"{load.row_count} rows"))


def refuse_going_back(dsn: str, state_id: str, reason: str, by: Principal) -> views.HubState:
    note = _note(reason, by)
    with changing(dsn) as session:
        state = _asked_to_go_back(session, state_id)
        state.refused, state.refused_to = note, state.going_back_by
        return _stays_in_use(session, state)


def withdraw_going_back(dsn: str, state_id: str) -> views.HubState:
    with changing(dsn) as session:
        return _stays_in_use(session, _asked_to_go_back(session, state_id))


def _asked_to_go_back(session: Session, state_id: str) -> State:
    state = _in(session, state_id, "in_use")
    if state.going_back is None:
        raise Refused(CHANGED_MEANWHILE)
    return state


def _stays_in_use(session: Session, state: State) -> views.HubState:
    state.going_back, state.going_back_by, state.error = None, None, None
    return _saved(session, state)


# --- what every step asks ---


def _in(session: Session, state_id: str, *statuses: str) -> State:
    state = get_state(session, state_id)
    if state.status not in statuses:
        raise Refused(CHANGED_MEANWHILE)
    return state


def _saved(session: Session, state: State) -> views.HubState:
    save_state(session, state)
    return view_of(session, state)


def _releasable(session: Session, state: State) -> tuple[Picture, Points]:
    picture = read_picture(session, state)
    if not picture.loads:
        raise Refused("There is nothing to release.")
    points = split_points(picture, state.accepted)
    if points.stopping:
        raise Refused(f"{len(points.stopping)} points stop the release.")
    return picture, points


def _refuse_while_sent(session: Session) -> None:
    if sent := state_with(session, *SENT):
        raise Refused(f"{name_of(session, sent)} waits for release. Take it back first.")


def _refuse_own(author: Person | None, by: Principal) -> None:
    if author and needs_second_person(by.user_id, [author.user_id], by.approves_own):
        raise SecondPersonNeeded("A second person has to release this.")


def _name_before(session: Session, state: State) -> str:
    if state.before in (None, START):
        return "the data loaded before the first release"
    before = get_state(session, state.before)  # type: ignore[arg-type]
    as_of = state_date(heads_of(session, before.state_id), before.newest_day)
    return day(as_of) if as_of else "the state before"


def _note(reason: str, by: Principal) -> views.ReturnNote:
    if not reason.strip():
        raise Invalid("Give a reason.")
    return views.ReturnNote(by=by.name, at=now_iso(), reason=reason.strip())


def _principal(person: Person) -> Principal:
    return Principal(user_id=person.user_id, name=person.name, role=person.role)  # type: ignore[arg-type]


def _day(iso: str) -> date:
    try:
        return date.fromisoformat(iso)
    except ValueError:
        raise Invalid("The date must be YYYY-MM-DD.") from None
