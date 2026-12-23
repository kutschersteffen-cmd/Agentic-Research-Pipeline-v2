"""The Data Hub's overview (spec `data-hub`, decision 9): the state in use, the new one, the one that waits, the four steps, how
current each feed is, and what is open."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db.session import transaction
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.feeds import FeedFacts, coming_up, feed_rows
from arp.domains.data_hub.states.held import Snapshot, values_by_owner
from arp.domains.data_hub.states.loads import history, load_view
from arp.domains.data_hub.states.picture import Picture, read_picture
from arp.domains.data_hub.states.points import Points, accepted_view, companies_without_esg, counted, split_points
from arp.domains.data_hub.states.store import (
    SENT,
    START,
    LoadHead,
    State,
    accepted_between,
    get_state,
    load_heads,
    newest_day,
    read_states,
    state_date,
    state_name,
    state_with,
)


def read_overview(settings: Settings, today: date) -> views.HubOverview:
    with transaction(settings.postgres_dsn) as session:
        every_state, heads = read_states(session), load_heads(session)
        states = {state.status: state for state in every_state if state.status != "earlier"}
        new, waiting = states.get("collecting"), next((states[s] for s in SENT if s in states), None)
        picture = read_picture(session, new)
        points = split_points(picture, new.accepted if new else accepted_between(session))
        loads = history(session, every_state, heads)
        before = counts_of(picture.in_use, picture, after=False)
        newest = max((s.as_of for s in picture.in_use if s.kind == "portfolio"), default=None)
        now = counts_of(picture.after, picture, after=True, accepted=len(points.accepted))
        return views.HubOverview(
            in_use=state_view(states["in_use"], heads, states["in_use"].newest_day, before) if "in_use" in states else start_view(picture, before, loads),
            new=state_view(new, heads, newest, now) if new else None, waiting=state_view(waiting, heads, newest) if waiting else None,
            steps=steps_of(picture, points, waiting is not None, "in_use" in states),
            feeds=feed_rows(FeedFacts.read(session, settings, picture, before, loads), today),
            points=[p.view for p in points.open], accepted=[accepted_view(p, a) for p, a in points.accepted], coming_up=coming_up(picture, loads, today))


def read_companies_without_esg(dsn: str) -> list[views.CompanyWithoutEsg]:
    with transaction(dsn) as session:
        return companies_without_esg(read_picture(session, state_with(session, "collecting")))


def read_released_states(dsn: str) -> views.HubStates:
    """The one in use first, then the earlier ones, the newest first."""
    with transaction(dsn) as session:
        released = [s for s in read_states(session) if s.status in ("in_use", "earlier")]
        heads = load_heads(session)
        released.sort(key=lambda s: (s.status == "in_use", s.released_at or ""), reverse=True)
        return views.HubStates(states=[state_view(s, heads, s.newest_day) for s in released])


def read_state(dsn: str, state_id: str) -> views.HubState:
    with transaction(dsn) as session:
        return view_of(session, get_state(session, state_id))


def view_of(session: Session, state: State) -> views.HubState:
    heads = load_heads(session)
    if state.status != "collecting":
        return state_view(state, heads, newest_day(session, state))
    picture = read_picture(session, state)
    accepted = split_points(picture, state.accepted).accepted
    return state_view(state, heads, newest_day(session, state), counts_of(picture.after, picture, after=True, accepted=len(accepted)))


def state_view(state: State, heads: list[LoadHead], newest: str | None, counts: views.StateCounts | None = None) -> views.HubState:
    """`newest`: the newest day of the portfolios in use, see `state_date`. `counts`: computed now; without it those of the day it was sent or released."""
    loads = [head for head in heads if head.state_id == state.state_id and head.ended is None]
    as_of = state_date(loads, newest)
    prepared_by, released_by = state.sent_by or state.created_by, state.released_by
    return views.HubState(
        state_id=state.state_id, name=state_name(as_of, state.released_at), as_of=as_of, status=state.status, prepared_by=prepared_by.name,
        released_by=released_by.name if released_by else None, counts=counts or state.counts or _NO_COUNTS, loads=[load_view(h, state.status) for h in loads],
        **state.model_dump(include={"sent_at", "sent_note", "effective_on", "released_at", "returned", "going_back", "error"}))


_NO_COUNTS = views.StateCounts(portfolios=0, positions=0, companies=0, esg_companies=0, accepted=0)


def start_view(picture: Picture, counts: views.StateCounts, loads: list[views.HubLoad]) -> views.HubState | None:
    """The data stored before the first release; None when there is none."""
    has_data = picture.in_use or picture.finder_in_use.master or any(picture.esg_in_use.values())
    if not has_data:
        return None
    dates = [s.as_of for s in picture.in_use if s.kind == "portfolio"] or [s.as_of for s in picture.in_use]
    return views.HubState(
        state_id=START, name="Data loaded before the first release", as_of=max(dates, default=None), status="in_use", prepared_by=None, sent_at=None,
        sent_note=None, effective_on=None, released_by=None, released_at=None, returned=None, going_back=None, error=None, counts=counts,
        loads=[load for load in loads if load.state_id is None and load.status == "in_use"])


def counts_of(snapshots: list[Snapshot], picture: Picture, *, after: bool, accepted: int = 0) -> views.StateCounts:
    portfolios = [s for s in snapshots if s.kind == "portfolio"]
    owners = values_by_owner(portfolios, picture.securities_after if after else picture.securities_in_use)
    esg = picture.esg_after if after else picture.esg_in_use
    return views.StateCounts(portfolios=len(portfolios), positions=sum(len(s.lines) for s in portfolios), companies=len(owners),
                             esg_companies=sum(bool(esg.get(owner.key)) for owner in owners), accepted=accepted)  # fmt: skip


# --- the four steps ---


def steps_of(picture: Picture, points: Points, waits: bool, released: bool) -> views.HubSteps:
    open_kinds = [p.view.kind for p in points.open]
    to_match = sum(s.unmatched for s in (picture.securities_loaded if picture.state else picture.securities_in_use))
    texts = {
        "load": _loaded_text(picture),
        "match": f"{to_match:,} to match" if to_match else "All matched",
        "check": f"{len(points.undecided)} to decide" if points.undecided else "Nothing to decide",
    }
    done = {
        "load": bool(picture.loads) and "missing_holdings" not in open_kinds,
        "match": "unmatched" not in open_kinds,
        "check": not points.undecided,
        "release": False,
    }
    steps, now_given = {}, picture.state is None  # without a new state every step is `later`
    for name, is_done in done.items():
        status = "later" if now_given else "done" if is_done else "now"
        now_given = now_given or not is_done
        steps[name] = views.HubStep(status=status, text=texts.get(name, ""))
    if picture.state is None:
        text = "Waits for release" if waits else "In use" if released else "After that"
    else:
        text = "Now" if steps["release"].status == "now" else "After that"
    steps["release"].text = text
    return views.HubSteps(**steps)


def _loaded_text(picture: Picture) -> str:
    if picture.state is None:
        return "No new data"
    loaded, all_of_them = ({s.holder_id for s in snapshots if s.kind == "portfolio"} for snapshots in (picture.loaded, picture.after))
    return f"{len(loaded)} of {counted(len(all_of_them), 'portfolio', 'portfolios')}" if loaded else counted(len(picture.loads), "file", "files")


