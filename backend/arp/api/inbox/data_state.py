"""A data state that waits for its release, or for going back, as an Inbox task (spec data-hub, decision 26). It is decided by the
functions the page Release uses."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from arp.api.inbox import records
from arp.api.inbox.model import (
    ALONE,
    Button,
    Context,
    DecisionIn,
    DecisionOut,
    OpenTask,
    Part,
    PartFact,
    Place,
    Section,
    TaskDetail,
    for_viewer,
    not_found,
    place_for,
    seal,
    single,
    used_elsewhere,
)
from arp.db.session import transaction
from arp.domains.data_hub.states import compare, steps, views
from arp.domains.data_hub.states.store import (
    START,
    LoadHead,
    Person,
    State,
    day,
    get_state,
    heads_of,
    name_in_text,
    name_of,
    read_states,
)
from arp.platform.semantic.query_engine import HOLDINGS_GRANT

PAGE = "#/release"
WORKSPACE = "Data Hub"
SEND_BACK = Button(verb="send_back", label="Send back", reason=True)


def _task_id(state: State) -> str:
    return f"data_state:{state.state_id}"


def _states(ctx: Context) -> list[State]:
    """The holdings are in it, so it is only there for people who may see them."""
    if HOLDINGS_GRANT not in ctx.principal.roles:
        return []
    with transaction(ctx.dsn) as session:
        return read_states(session)


def _open(ctx: Context) -> list[tuple[State, str]]:
    """The states that need a decision, with the title of the task."""
    waiting = [s for s in _states(ctx) if s.status == "waiting" or s.going_back]
    if not waiting:
        return []
    with transaction(ctx.dsn) as session:
        return [(state, _title(session, state)) for state in waiting]


def _name(session: Session, state: State) -> str:
    return name_in_text(name_of(session, state))


def _title(session: Session, state: State) -> str:
    if not state.going_back:
        name = _name(session, state)
        return "Release the new data state" if name == "new state" else f"Release the data {name}"
    if state.before in (None, START):
        return "Go back to the data loaded before the first release"
    return f"Go back to the {_name(session, get_state(session, state.before))}"


def _author(state: State) -> Person:
    return (state.going_back_by if state.going_back else state.sent_by) or state.created_by


def _place(ctx: Context, state: State) -> Place:
    return place_for(ctx.principal, authors=[_author(state).user_id])


def _task(ctx: Context, state: State, title: str) -> OpenTask:
    name, at = _author(state).name, state.going_back.at if state.going_back else state.sent_at
    why = f"{name} asked for it, a second person decides" if state.going_back else f"{name} sent it, a second person releases it"
    return OpenTask(id=_task_id(state), title=title, why=ALONE if ctx.principal.approves_own else why, workspace=WORKSPACE, href=PAGE,
                    since=datetime.fromisoformat(at) if at else None, places=[_place(ctx, state)])  # fmt: skip


def tasks(ctx: Context) -> list[OpenTask]:
    return [_task(ctx, state, title) for state, title in _open(ctx)]


def _find(ctx: Context, task: str) -> tuple[State, str]:
    found = next(((state, title) for state, title in _open(ctx) if _task_id(state) == task), None)
    if found is None:
        raise not_found()
    return found


def detail(ctx: Context, task: str) -> TaskDetail:
    state, title = _find(ctx, task)
    return single(_task(ctx, state, title), title)


# --- the part ---


def part(ctx: Context, task: str, key: str) -> Part:
    state, title = _find(ctx, task)
    body = _going_back(state, title) if state.going_back else _release(ctx, state, title)
    return seal(for_viewer(body, _place(ctx, state)), state.step, workspace=WORKSPACE, state=state)


def _going_back(state: State, title: str) -> Part:
    assert state.going_back is not None
    lines = ["The data in use before counts again.", "The files of this state go back into the new state, so it can be corrected and released again."]
    return Part(title=title, href=PAGE, buttons=[Button(verb="approve", label="Go back"), SEND_BACK],
                facts=[PartFact(label="Asked by", value=_author(state).name)] + ([PartFact(label="In the way", value=state.error)] if state.error else []),
                sections=[Section(title="Reason", lines=[state.going_back.reason]), Section(title="What happens", lines=lines)])  # fmt: skip


def _release(ctx: Context, state: State, title: str) -> Part:
    compared = compare.read_figures(ctx.dsn, state.state_id).comparison
    facts = [("Prepared by", _author(state).name), ("Counts from", day(state.effective_on) if state.effective_on else ""), ("Note", state.sent_note or "")]
    with transaction(ctx.dsn) as session:
        loads = heads_of(session, state.state_id)
    sections = [
        ("What it brings", [_load_line(load) for load in loads]),
        ("Checks", [_check_line(check) for check in compared.checks]),
        ("Value per portfolio", [_portfolio_line(portfolio) for portfolio in compared.portfolios]),
        ("Accepted", [f"{point.title}: {point.reason} ({point.by})" for point in compared.accepted]),
        ("Still undecided", [point.title for point in compared.undecided]),
    ]
    return Part(title=title, href=PAGE, facts=[PartFact(label=label, value=value) for label, value in facts if value],
                sections=[Section(title=name, lines=lines) for name, lines in sections if lines], buttons=[Button(verb="approve", label="Release"), SEND_BACK])  # fmt: skip


def _load_line(load: LoadHead) -> str:
    version = f"version {load.dataset.version}" if load.dataset else ""
    return ", ".join(filter(None, [load.name, day(load.as_of) if load.as_of else "", version, load.file_name]))


def _check_line(check: views.ReleaseCheck) -> str:
    return check.text if check.ok else check.detail  # what is missing, and why it was accepted


def _portfolio_line(portfolio: views.PortfolioChange) -> str:
    change = f", {portfolio.change_pct:+.1f} %" if portfolio.change_pct is not None else ""
    return f"{portfolio.name}: €\u00a0{portfolio.value:,.0f}{change}"


# --- decisions ---


def decide(ctx: Context, req: DecisionIn, shown: Part) -> DecisionOut:
    state, me = shown._seen["state"], ctx.principal
    if req.verb != "approve":
        refuse = steps.refuse_going_back if state.going_back else steps.send_back
        refuse(ctx.dsn, state.state_id, req.reason, me)
        return DecisionOut(label="Sent back", reopen=False)
    if state.going_back:
        steps.approve_going_back(ctx.dsn, state.state_id, me)
        return DecisionOut(label="Went back", reopen=False)
    steps.release(ctx.dsn, state.state_id, me, datetime.now(UTC).date())
    return DecisionOut(label="Released", reopen=False)


def reopen(ctx: Context, logged: records.Logged) -> None:
    del ctx, logged
    raise used_elsewhere(WORKSPACE)


# --- sent back ---


def still_returned(ctx: Context, read: set[str]) -> list[records.Returned]:
    """What an approver gave back to the viewer, here or on the page Release, until it is sent or asked for again; without the
    ones in `read`."""
    me = ctx.principal.user_id
    states = _states(ctx)
    given_back = [(state, note, "", state.sent_by) for state in states if (note := state.returned)]
    given_back += [(state, note, "Go back from the ", state.refused_to) for state in states if (note := state.refused)]
    mine = [(state, note, what) for state, note, what, to in given_back
            if to and to.user_id == me and records.record_key(_task_id(state), note.at) not in read]  # fmt: skip
    if not mine:
        return []
    with transaction(ctx.dsn) as session:
        return [_record(state, note, f"{what}{_name(session, state)}", me) for state, note, what in mine]


def _record(state: State, note: views.ReturnNote, title: str, to: str) -> records.Returned:
    # the time is in the key: a state sent back again is a new task, also for somebody who read the first one
    return records.Returned(task=_task_id(state), key=note.at, title=title[0].upper() + title[1:], workspace=WORKSPACE, href=PAGE, reason=note.reason, by=note.by,
                            to=[to], at=datetime.fromisoformat(note.at), content="", left_queue=True)  # fmt: skip
