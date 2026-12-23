"""The open points of a data state (spec `data-hub`, decisions 17 to 20): what stops its release, what a person should decide,
and what was accepted with a reason. Computed on every read over a `Picture`; only the acceptances are stored."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.companies import Owner
from arp.domains.data_hub.states.held import HeldSecurity, Snapshot, values_by_owner
from arp.domains.data_hub.states.picture import Picture
from arp.domains.data_hub.states.store import Acceptance, day

SUM_TOLERANCE = 0.1  # percent points a portfolio may differ from 100 without a question
MOST_FACTS = 20
CANNOT_BE_ACCEPTED = ("unmatched", "listed_twice", "esg_jump")
CAN_STAND = ("sum_off", "no_esg")


@dataclass
class Point:
    view: views.HubPoint
    facts_key: str  # changes when what the point says changes, also beyond the facts shown
    off_by: float = 0.0  # `sum_off`: percent points


@dataclass
class Points:
    open: list[Point] = field(default_factory=list)
    accepted: list[tuple[Point, Acceptance]] = field(default_factory=list)

    @property
    def stopping(self) -> list[Point]:
        return [p for p in self.open if p.view.effect == "stops"]

    @property
    def undecided(self) -> list[Point]:
        return [p for p in self.open if p.view.effect == "decide"]


def counted(number: int, one: str, many: str) -> str:
    return f"{number:,} {one if number == 1 else many}"


def split_points(picture: Picture, accepted: list[Acceptance]) -> Points:
    """The points of the state, those accepted apart. An acceptance ends when its point says something else now."""
    by_id, points = {a.point_id: a for a in accepted}, Points()
    esg_loads = [load.load_id for load in picture.loads if load.feed == "esg"]
    for point in _all_points(picture):
        acceptance = by_id.get(point.view.point_id)
        if acceptance and _still_accepted(point, acceptance, esg_loads):
            points.accepted.append((point, acceptance))
        else:
            points.open.append(point)
    return points


def _still_accepted(point: Point, acceptance: Acceptance, esg_loads: list[str]) -> bool:
    if acceptance.valid == "state":
        return acceptance.facts_key == point.facts_key
    if point.view.kind == "sum_off":
        return point.off_by <= (acceptance.limit_pct or 0)
    return set(esg_loads) <= set(acceptance.esg_loads)


def accepted_view(point: Point, acceptance: Acceptance) -> views.AcceptedPoint:
    shown = acceptance.model_dump(include={"reason", "by", "at", "valid", "limit_pct"})
    return views.AcceptedPoint(**point.view.model_dump(), **shown)


def _all_points(picture: Picture) -> Iterator[Point]:
    for kind in (_missing_holdings, _unmatched, _sum_off, _listed_twice, _no_esg, _esg_jumps):
        yield from kind(picture)


def _missing_holdings(picture: Picture) -> Iterator[Point]:
    loaded = [s for s in picture.loaded if s.kind == "portfolio"]
    if not loaded:
        return
    newest, there = max(s.as_of for s in loaded), {s.holder_id for s in loaded}
    for snapshot in picture.in_use:
        if snapshot.kind == "index" or snapshot.holder_id in there or snapshot.as_of >= newest:
            continue
        yield _point(
            "missing_holdings", snapshot.holder_id, f"{snapshot.name} has no holdings for {day(newest)}", "holdings", effect="stops",
            detail=f"In use: {day(snapshot.as_of)}. Without a file it keeps those.",
            facts=[("Holdings in use", day(snapshot.as_of)), ("Positions", f"{len(snapshot.lines):,}")], key=[newest])


def _unmatched(picture: Picture) -> Iterator[Point]:
    snapshots, securities = (picture.loaded, picture.securities_loaded) if picture.state else (picture.in_use, picture.securities_in_use)
    without = [s for s in securities if s.unmatched]
    if without:
        yield _point(
            "unmatched", "-", f"{counted(len(without), 'security has', 'securities have')} no company", "security_master", effect="stops",
            detail="Their values count, but no company page and no ESG figure shows them.",
            facts=[(s.name, _held_in(s)) for s in without], key=[s.security_id for s in without],
            weight_pct=_share(sum(h.value_eur or 0 for s in without for h in s.held_in), snapshots))


def _held_in(security: HeldSecurity) -> str:
    return ", ".join(h.name for h in security.held_in)


def _sum_off(picture: Picture) -> Iterator[Point]:
    worst: dict[tuple[str, str], tuple[float, Snapshot]] = {}
    for snapshot in picture.loaded:
        total = sum(line.weight_pct or 0 for line in snapshot.lines)
        off_by, holder = round(abs(total - 100), 4), (snapshot.kind, snapshot.holder_id)
        if off_by > SUM_TOLERANCE and off_by > worst.get(holder, (0.0,))[0]:
            worst[holder] = (off_by, snapshot)
    for off_by, snapshot in worst.values():
        total = sum(line.weight_pct or 0 for line in snapshot.lines)
        source = snapshot.holder_id if snapshot.kind == "portfolio" else f"index:{snapshot.holder_id}"
        point = _point(
            "sum_off", source, f"{snapshot.name} adds up to {total:.4g} %", "holdings" if snapshot.kind == "portfolio" else "index",
            detail="The weights of the file should add up to 100 %.", facts=[("Date", day(snapshot.as_of)), ("Difference", f"{total - 100:+.2f} points")],
            key=[f"{total:.4f}"])
        point.off_by = off_by
        yield point


def _listed_twice(picture: Picture) -> Iterator[Point]:
    names = picture.registry.names
    if groups := picture.twins:
        yield _point(
            "listed_twice", "-", f"{counted(len(groups), 'company name is', 'company names are')} listed twice", "security_master",
            detail="Either one company entered twice, or two companies of one name.",
            facts=[(names[ids[0]], f"{len(ids)} entries") for ids in groups], key=[str(i) for ids in groups for i in ids])


def companies_without_esg(picture: Picture) -> list[views.CompanyWithoutEsg]:
    """The companies of the point `no_esg`, the largest weight first."""
    owners = {s.security_id: s.owner for s in picture.securities_after}
    weights: dict[Owner, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for snapshot in picture.after:
        for security_id, weight in snapshot.weights().items() if snapshot.kind == "portfolio" else ():
            owner = owners[security_id]
            if owner and not picture.esg_after.get(owner.key):
                weights[owner][snapshot.name] += weight
    rows = [views.CompanyWithoutEsg(company_id=str(owner.company_id) if owner.company_id else None, name=picture.registry.name_of(owner), portfolios=sorted(held),
                                    weight_pct=round(max(held.values()), 4), simulated=owner.key in picture.esg_after) for owner, held in weights.items()]
    return sorted(rows, key=lambda row: (-row.weight_pct, row.name))


def _no_esg(picture: Picture) -> Iterator[Point]:
    values = values_by_owner(picture.after, picture.securities_after)
    without = sorted((owner for owner in values if not picture.esg_after.get(owner.key)), key=lambda owner: -values[owner])
    if not without:
        return
    simulated = sum(owner.key in picture.esg_after for owner in without)
    detail = f"{counted(simulated, 'of them has', 'of them have')} only simulated values" if simulated else "Neither in use nor in the new state."
    yield _point(
        "no_esg", "-", f"{counted(len(without), 'company has', 'companies have')} no ESG data", "esg", detail=detail,
        facts=[(picture.registry.name_of(owner), f"€{values[owner]:,.0f}") for owner in without], key=[owner.key for owner in without],
        weight_pct=_share(sum(values[owner] for owner in without), picture.after))


def _esg_jumps(picture: Picture) -> Iterator[Point]:
    for load in picture.loads:
        if undecided := [jump for jump in load.jumps if jump.keep is None]:
            yield _point(
                "esg_jump", load.load_id, f"{counted(len(undecided), 'ESG value', 'ESG values')} changed a lot", "esg",
                detail="At least five times, or at most a fifth of, the value in use.",
                facts=[(f"{j.name}, {j.field}", f"{j.before:g} before, {j.now:g} now") for j in undecided],
                key=[f"{j.company_id}:{j.field_id}" for j in undecided])


def _share(value: float, snapshots: list[Snapshot]) -> float | None:
    total = sum(s.value_eur for s in snapshots if s.kind == "portfolio")
    return round(100 * value / total, 2) if total else None


def _point(
    kind: views.PointKind, source: str, title: str, feed: views.FeedName, *, detail: str, facts: list[tuple[str, str]], key: Iterable[str],
    effect: str = "decide", weight_pct: float | None = None,
) -> Point:
    shown = [views.PointFact(label=label, value=value) for label, value in facts[:MOST_FACTS]]
    view = views.HubPoint(point_id=f"{kind}:{source}", kind=kind, title=title, detail=detail, feed=feed, effect=effect, weight_pct=weight_pct, facts=shown)  # type: ignore[arg-type]
    return Point(view, hashlib.sha256("\n".join(sorted(key)).encode()).hexdigest()[:16])
