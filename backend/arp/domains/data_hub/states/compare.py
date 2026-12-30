"""A data state against the one before it (spec `data-hub`, decision 21): computed over a `Picture` until the release, which stores
the figures; afterwards read from there."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.held import HeldSecurity, Snapshot
from arp.domains.data_hub.states.overview import counts_of
from arp.domains.data_hub.states.picture import Picture, read_picture
from arp.domains.data_hub.states.points import Points, accepted_view, split_points
from arp.domains.data_hub.states.store import State, Unknown, documents, get_state

FIGURES = "data_hub_figures"
CHANGED = 0.1  # percent points from which a position counts as changed
MOST_LARGEST = 10


class Figures(BaseModel):
    comparison: views.StateComparison
    positions: list[views.ChangedPosition]
    portfolios: list[views.StatePortfolio]


def read_figures(dsn: str, state_id: str) -> Figures:
    with transaction(dsn) as session:
        state = get_state(session, state_id)
        if state.status not in ("in_use", "earlier"):
            picture = read_picture(session, state)
            return figures_of(picture, split_points(picture, state.accepted))
        if (stored := documents(session, FIGURES).get(state_id)) is None:
            raise Unknown("This state has no stored figures.")
        return Figures.model_validate(stored)


def store_figures(session: Session, state: State, figures: Figures) -> None:
    documents(session, FIGURES).put(state.state_id, figures.model_dump(mode="json"))


def figures_of(picture: Picture, points: Points) -> Figures:
    before, now = _portfolios(picture.in_use), _portfolios(picture.after)
    names = _company_names(picture)
    positions = [p for holder_id, snapshot in now.items() for p in _changed_positions(before.get(holder_id), snapshot, names)]
    old, new = counts_of(picture.in_use, picture, after=False), counts_of(picture.after, picture, after=True)
    comparison = views.StateComparison(
        positions=views.BeforeNow(before=old.positions, now=new.positions), companies=views.BeforeNow(before=old.companies, now=new.companies),
        esg_companies=views.BeforeNow(before=old.esg_companies, now=new.esg_companies),
        accepted=[accepted_view(p, a) for p, a in points.accepted], undecided=[p.view for p in points.undecided],
        portfolios=[_portfolio_change(before.get(holder_id), snapshot) for holder_id, snapshot in now.items()],
        position_counts=views.PositionCounts(**{kind: sum(p.kind == kind for p in positions) for kind in ("new", "sold", "changed")}),
        checks=_checks(points))  # fmt: skip
    return Figures(comparison=comparison, positions=positions, portfolios=[_preview(before.get(holder_id), s, names) for holder_id, s in now.items()])


def _portfolios(snapshots: list[Snapshot]) -> dict[str, Snapshot]:
    return {s.holder_id: s for s in sorted(snapshots, key=lambda s: s.name) if s.kind == "portfolio"}


def _company_names(picture: Picture) -> dict[str, str]:
    """By security id and ISIN; a security without a company goes by its own name."""
    def name(security: HeldSecurity) -> str:
        return (picture.registry.name_of(security.owner) if security.owner else "") or security.name

    securities = (*picture.securities_in_use, *picture.securities_after)
    return {key: name(s) for s in securities for key in (s.security_id, s.isin) if key}


def _portfolio_change(before: Snapshot | None, now: Snapshot) -> views.PortfolioChange:
    old, new = before.value_eur if before else None, now.value_eur
    return views.PortfolioChange(id=now.holder_id, name=now.name, as_of_before=before.as_of if before else None, as_of=now.as_of,
                                 value_before=old, value=new, change_pct=round(100 * (new - old) / old, 2) if old else None)  # fmt: skip


def _changed_positions(before: Snapshot | None, now: Snapshot, names: dict[str, str]) -> Iterator[views.ChangedPosition]:
    if before is now:
        return
    old, new = before.weights_by_key() if before else {}, now.weights_by_key()
    for key in sorted({*old, *new}, key=lambda k: (-abs(new.get(k, 0) - old.get(k, 0)), names[k])):
        was, is_now = old.get(key), new.get(key)
        kind = "new" if was is None else "sold" if is_now is None else "changed"
        if kind == "changed" and round(abs((is_now or 0) - (was or 0)), 6) <= CHANGED:
            continue
        yield views.ChangedPosition(company=names[key], portfolio=now.name, before_pct=was, now_pct=is_now, kind=kind)  # type: ignore[arg-type]


def _by_company(snapshot: Snapshot, names: dict[str, str]) -> list[views.LargestHolding]:
    """Every company of the snapshot, the largest first."""
    values: dict[str, float] = defaultdict(float)
    weights: dict[str, float] = defaultdict(float)
    by_security = snapshot.weights()
    for line in snapshot.lines:
        values[names[line.security_id]] += line.value_eur
        weights[names[line.security_id]] += by_security[line.security_id]
    return [views.LargestHolding(company=c, weight_pct=weights[c], value_eur=values[c])
            for c in sorted(values, key=lambda company: (-values[company], -weights[company], company))]  # fmt: skip


def _preview(before: Snapshot | None, now: Snapshot, names: dict[str, str]) -> views.StatePortfolio:
    largest, replaced = _by_company(now, names)[:MOST_LARGEST], None
    if before and before is not now:
        held = _by_company(before, names)
        shown = {h.company for h in (*largest, *held[:MOST_LARGEST])}
        replaced = views.PortfolioFigures(as_of=before.as_of, value_eur=before.value_eur, positions=len(before.lines),
                                          largest=[h for h in held if h.company in shown])  # fmt: skip
    return views.StatePortfolio(portfolio_id=now.holder_id, name=now.name, as_of=now.as_of, value_eur=now.value_eur, positions=len(now.lines),
                                largest=largest, before=replaced)  # fmt: skip


_CHECKS: dict[views.PointKind, str] = {
    "missing_holdings": "Every portfolio has holdings for the new date", "unmatched": "Every security has a company",
    "sum_off": "Weights add up to 100 %", "listed_twice": "No company is listed twice", "no_esg": "Every company has ESG data",
    "esg_jump": "Every large change of an ESG value was looked at",
}  # fmt: skip


def _checks(points: Points) -> list[views.ReleaseCheck]:
    found: dict[str, list[str]] = defaultdict(list)
    for point in points.open:
        found[point.view.kind].append(point.view.title)
    for point, acceptance in points.accepted:
        found[point.view.kind].append(f"{point.view.title}, accepted: {acceptance.reason}")
    return [views.ReleaseCheck(text=text, ok=kind not in found, detail="; ".join(found[kind])) for kind, text in _CHECKS.items()]


# --- the positions as a list ---


class PositionFilter(BaseModel):
    portfolio: str | None = None  # id or name
    kind: views.PositionChange | None = None
    q: str = ""


def changed_positions(dsn: str, state_id: str, wanted: PositionFilter) -> list[views.ChangedPosition]:
    figures = read_figures(dsn, state_id)
    names = {p.portfolio_id: p.name for p in figures.portfolios}
    portfolio, q = names.get(wanted.portfolio or "", wanted.portfolio), wanted.q.strip().casefold()
    return [p for p in figures.positions
            if (not portfolio or p.portfolio == portfolio) and (not wanted.kind or p.kind == wanted.kind) and q in p.company.casefold()]  # fmt: skip


def preview(dsn: str, state_id: str, portfolio_id: str) -> views.StatePortfolio:
    found = next((p for p in read_figures(dsn, state_id).portfolios if p.portfolio_id == portfolio_id), None)
    if found is None:
        raise Unknown(f"Unknown portfolio '{portfolio_id}'")
    return found
