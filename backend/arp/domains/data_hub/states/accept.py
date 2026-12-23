"""Accepting an open point with a reason, and taking that back (spec `data-hub`, decision 18)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.picture import read_picture
from arp.domains.data_hub.states.points import CAN_STAND, CANNOT_BE_ACCEPTED, Point, split_points
from arp.domains.data_hub.states.store import (
    Acceptance,
    Invalid,
    Person,
    Refused,
    State,
    accepted_between,
    changing,
    merge_accepted,
    save_accepted_between,
    save_state,
    state_with,
)
from arp.schemas.common import now_iso


def accept_points(dsn: str, request: views.AcceptPoints, by: Person) -> None:
    """All of the points or none."""
    if not request.reason.strip():
        raise Invalid("Give a reason.")
    with changing(dsn) as session:
        state = state_with(session, "collecting")
        accepted = _accepted(session, state)
        picture = read_picture(session, state)
        there = {p.view.point_id: p for p in split_points(picture, []).open}
        esg_loads = [load.load_id for load in picture.loads if load.feed == "esg"]
        new = []
        for point_id in request.point_ids:
            if (point := there.get(point_id)) is None:
                raise Refused("This point is no longer open.")
            _refuse_unless_acceptable(point, request)
            new.append(Acceptance(point_id=point_id, reason=request.reason.strip(), by=by.name, at=now_iso(), valid=request.valid,
                                  limit_pct=request.limit_pct if request.valid == "standing" else None, facts_key=point.facts_key, esg_loads=esg_loads))
        _save(session, state, merge_accepted(accepted, new))


def _refuse_unless_acceptable(point: Point, request: views.AcceptPoints) -> None:
    kind = point.view.kind
    if kind in CANNOT_BE_ACCEPTED:
        raise Refused("This point has to be solved.")
    if request.valid == "state":
        return
    if kind not in CAN_STAND:
        raise Invalid("This point can only be accepted for this state.")
    if kind == "sum_off" and request.limit_pct is None:
        raise Invalid("Give the difference up to which it stays accepted.")
    if kind == "sum_off" and point.off_by > (request.limit_pct or 0):
        raise Invalid(f"The difference is {point.off_by:g} points already.")


def reopen_point(dsn: str, point_id: str) -> None:
    with changing(dsn) as session:
        state = state_with(session, "collecting")
        accepted = _accepted(session, state)
        kept = [a for a in accepted if a.point_id != point_id]
        if len(kept) == len(accepted):
            raise Refused("This point is not accepted.")
        _save(session, state, kept)


def _accepted(session: Session, state: State | None) -> list[Acceptance]:
    return state.accepted if state else accepted_between(session)


def _save(session: Session, state: State | None, accepted: list[Acceptance]) -> None:
    if state is None:
        save_accepted_between(session, accepted)
        return
    state.accepted = accepted
    save_state(session, state)
