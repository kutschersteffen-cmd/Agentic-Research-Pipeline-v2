"""What is held: the snapshots in use, the same with the loads of a state put over them, and the company of every security in
them. The open points, the comparison and the Security Master's list `To match` all start from here."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.domains.data_hub.states.companies import CompanyFinder, Owner, read_finder
from arp.domains.data_hub.states.store import Load, loads_of, state_with
from arp.portfolio.monitoring.evaluator import is_cash
from arp.schemas.issuer import IdentifierMap

HolderKind = Literal["portfolio", "index"]
KIND_OF_FEED: dict[str, HolderKind] = {"holdings": "portfolio", "index": "index"}


@dataclass
class Line:
    """One security a portfolio or an index holds."""

    security_id: str
    isin: str | None
    lei: str | None
    name: str
    asset_class: str | None  # None: the file does not say and ARP does not know the security
    value_eur: float
    weight_pct: float | None

    @property
    def key(self) -> str:
        """The same in every snapshot, also where ARP has a security under an id of its own."""
        return self.isin or self.security_id


@dataclass
class Snapshot:
    kind: HolderKind
    holder_id: str
    name: str
    as_of: str
    lines: list[Line]
    load_id: str | None = None  # None: in use

    @property
    def value_eur(self) -> float:
        return sum(line.value_eur for line in self.lines)

    def weights(self) -> dict[str, float]:
        """Percent per security: the weight the file gives, else the share of the value."""
        total = self.value_eur
        return {line.security_id: line.weight_pct if line.weight_pct is not None else (100 * line.value_eur / total if total else 0.0)
                for line in self.lines}

    def weights_by_key(self) -> dict[str, float]:
        by_id, found = self.weights(), defaultdict(float)
        for line in self.lines:
            found[line.key] += by_id[line.security_id]
        return dict(found)


@dataclass
class HeldIn:
    holder_id: str
    name: str
    kind: HolderKind
    value_eur: float | None  # an index has weights only


@dataclass
class HeldSecurity:
    security_id: str
    isin: str | None
    name: str
    asset_class: str
    country: str | None
    owner: Owner | None
    set_aside: bool
    held_in: list[HeldIn] = field(default_factory=list)

    @property
    def company_id(self) -> UUID | None:
        return self.owner.company_id if self.owner else None

    @property
    def unmatched(self) -> bool:
        """Needs a person: no company, and nobody set it aside. An issuer the registry does not know yet is a company."""
        return self.owner is None and not self.set_aside


_IN_USE = text("""
WITH latest AS (SELECT kind, portfolio_id, MAX(as_of_date) AS as_of_date FROM holdings GROUP BY kind, portfolio_id)
SELECT h.kind, h.portfolio_id, COALESCE(p.name, d.payload->>'name', h.portfolio_id), h.as_of_date, h.security_id, s.isin,
       CASE WHEN h.issuer_scheme = 'LEI' THEN h.issuer_key END, s.name, s.asset_class, COALESCE(h.market_value_eur, 0), h.weight_pct
FROM latest JOIN holdings h USING (kind, portfolio_id, as_of_date)
JOIN securities s ON s.security_id = h.security_id
LEFT JOIN portfolios p ON p.portfolio_id = h.portfolio_id AND h.kind = 'portfolio'
LEFT JOIN app_documents d ON d.namespace = 'holders' AND d.doc_key = h.kind || ':' || h.portfolio_id AND d.payload->>'name' <> ''
ORDER BY h.kind, h.portfolio_id, h.id""")


def snapshots_in_use(session: Session) -> list[Snapshot]:
    """The newest snapshot of every portfolio and index."""
    found: dict[tuple[str, str], Snapshot] = {}
    for kind, holder_id, name, as_of, *line in session.execute(_IN_USE):
        snapshot = found.setdefault((kind, holder_id), Snapshot(kind, holder_id, name, as_of, []))
        snapshot.lines.append(Line(*line))
    return list(found.values())


def snapshot_of(load: Load) -> Snapshot:
    lines = [Line(r["security_id"], r["isin"], r.get("lei"), r.get("name") or r["security_id"], r.get("asset_class"), r.get("value_eur") or 0.0, r.get("weight"))
             for r in load.rows]
    return Snapshot(KIND_OF_FEED[load.feed], load.source_id, load.name, load.as_of or "", lines, load.load_id)


def loaded_snapshots(loads: list[Load]) -> list[Snapshot]:
    return [snapshot_of(load) for load in loads if load.feed in KIND_OF_FEED]


def with_loads(in_use: list[Snapshot], loads: list[Load]) -> list[Snapshot]:
    """The newest snapshot of every portfolio and index once `loads` are released. A load for an older day changes only history."""
    newest = {(s.kind, s.holder_id): s for s in in_use}
    for loaded in loaded_snapshots(loads):
        known = newest.get((loaded.kind, loaded.holder_id))
        if known is None or loaded.as_of >= known.as_of:
            newest[loaded.kind, loaded.holder_id] = loaded
    return list(newest.values())


def master_of(loads: list[Load]) -> list[IdentifierMap] | None:
    """The identifiers of the Security Master file among `loads`; None without one."""
    file = next((load for load in loads if load.feed == "security_master"), None)
    return None if file is None else [IdentifierMap(issuer_key=row["issuer_id"], **i) for row in file.rows for i in row["identifiers"]]


def finder_for(session: Session, snapshots: list[Snapshot], loads: list[Load]) -> CompanyFinder:
    return read_finder(session, (line.security_id for s in snapshots for line in s.lines), master_of(loads))


def securities_in(snapshots: list[Snapshot], finder: CompanyFinder) -> list[HeldSecurity]:
    """Every security of the snapshots once, the largest value first."""
    found: dict[str, HeldSecurity] = {}
    for snapshot in snapshots:
        for line in snapshot.lines:
            if line.security_id not in found:
                found[line.security_id] = _security(line, snapshot.as_of, finder)
            value = line.value_eur if snapshot.kind == "portfolio" else None
            found[line.security_id].held_in.append(HeldIn(snapshot.holder_id, snapshot.name, snapshot.kind, value))
    return sorted(found.values(), key=lambda s: (-sum(h.value_eur or 0 for h in s.held_in), s.name))


def _security(line: Line, on: str, finder: CompanyFinder) -> HeldSecurity:
    today = finder.today.get(line.security_id)
    asset_class = (today.asset_class if today else line.asset_class) or "other"
    held = HeldSecurity(line.security_id, line.isin, today.name if today else line.name, asset_class, None, None, set_aside=True)
    if is_cash(held):  # type: ignore[arg-type]  # reads three fields both have
        held.asset_class = "cash"
        return held
    held.owner, held.set_aside = finder.of(line, on), line.security_id in finder.matches.set_aside
    held.country = finder.registry.countries.get(held.company_id) if held.company_id else None
    return held


def held_securities(session: Session) -> list[HeldSecurity]:
    """The securities the point `unmatched` counts over: those the new state's files hold, without a new state those in use."""
    new = state_with(session, "collecting")
    loads = loads_of(session, new.state_id) if new else []
    snapshots = loaded_snapshots(loads) if new else snapshots_in_use(session)
    return securities_in(snapshots, finder_for(session, snapshots, loads))


def values_by_owner(snapshots: list[Snapshot], securities: list[HeldSecurity]) -> dict[Owner, float]:
    """The value held of each company, over the portfolios."""
    owners = {s.security_id: s.owner for s in securities}
    values: dict[Owner, float] = defaultdict(float)
    for snapshot in snapshots:
        for line in snapshot.lines if snapshot.kind == "portfolio" else ():
            if owner := owners.get(line.security_id):
                values[owner] += line.value_eur
    return values
