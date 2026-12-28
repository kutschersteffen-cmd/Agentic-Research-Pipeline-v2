"""Two dated lists of one portfolio side by side: which bonds are new, gone or held in another size, and what that does to
avoided CO2. Both results use today's figures, so a difference comes from the holdings and the exchange rates alone."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.model import BondResult, BondState, ImpactResult

Change = Literal["new", "gone", "changed", "same"]


class BondChange(BaseModel):
    security_id: str
    isin: str | None
    name: str
    issuer: str | None
    currency: str
    change: Change
    nominal_before: float | None
    nominal_after: float | None
    avoided_before: float | None = Field(description="Null when the bond has no figure that counts.")
    avoided_after: float | None
    state: BondState


class ChangeGroup(BaseModel):
    change: Change
    bonds: int
    avoided: float = Field(description="What these bonds add to avoided CO2; negative when they take away.")


class ListComparison(BaseModel):
    portfolio_id: str
    portfolio: str
    before_date: str
    after_date: str
    per_million_before: float
    per_million_after: float
    avoided_before: float
    avoided_after: float
    read_before: float = Field(description="Part of the volume whose issuers' reports somebody has looked for; the rest may hide figures.")
    read_after: float
    groups: list[ChangeGroup]
    to_read: int = Field(description="New bonds whose issuer's report nobody has read yet.")
    bonds: list[BondChange]


def _avoided(bond: BondResult | None) -> float | None:
    found = bond.measures.get("ghg_avoided") if bond else None
    return found.amount if found else None


def _read(result: ImpactResult) -> float:
    return sum(b.share_of_volume for b in result.bonds if b.state != "not_read")


def _kind(before: BondResult | None, after: BondResult | None) -> Change:
    if before is None:
        return "new"
    if after is None:
        return "gone"
    return "same" if before.nominal == after.nominal else "changed"


def _bond_change(before: BondResult | None, after: BondResult | None) -> BondChange:
    bond = after or before
    assert bond is not None
    return BondChange(
        security_id=bond.security_id, isin=bond.isin, name=bond.name, issuer=bond.issuer, currency=bond.currency, state=bond.state,
        change=_kind(before, after), nominal_before=before.nominal if before else None, nominal_after=after.nominal if after else None,
        avoided_before=_avoided(before), avoided_after=_avoided(after))


def _group(change: Change, bonds: list[BondChange]) -> ChangeGroup:
    of_kind = [b for b in bonds if b.change == change]
    return ChangeGroup(change=change, bonds=len(of_kind), avoided=sum((b.avoided_after or 0) - (b.avoided_before or 0) for b in of_kind))


def compare(before: ImpactResult, after: ImpactResult) -> ListComparison:
    old, new = ({b.security_id: b for b in r.bonds} for r in (before, after))
    changes = [_bond_change(old.get(i), new.get(i)) for i in dict.fromkeys([*new, *old])]
    totals = before.totals["ghg_avoided"], after.totals["ghg_avoided"]
    return ListComparison(
        portfolio_id=after.portfolio_id, portfolio=after.portfolio, before_date=before.as_of_date, after_date=after.as_of_date,
        per_million_before=totals[0].per_million, per_million_after=totals[1].per_million,
        avoided_before=totals[0].amount, avoided_after=totals[1].amount, read_before=_read(before), read_after=_read(after),
        groups=[_group(c, changes) for c in ("new", "gone", "changed", "same")],
        to_read=sum(c.change == "new" and c.state == "not_read" for c in changes), bonds=changes)
