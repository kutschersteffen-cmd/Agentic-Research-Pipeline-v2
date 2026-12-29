"""What people sign: that a report belongs to a bond, and that a saved result may leave ARP. And the checks around each bond, read
from the database as it is today."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.core.auth import needs_second_person
from arp.db.green_bond_models import BondTerms, ImpactCalculation, ImpactDocument, ImpactPoolBond
from arp.domains.argus.green_bonds.behind_report import parts, shown_one_by_one, sums_to_confirm
from arp.domains.argus.green_bonds.bond_checks import BondCheck, ChecksOfBond, ChecksOfList, Link, checks, excluded
from arp.domains.argus.green_bonds.exclusions import Exclusions
from arp.domains.argus.green_bonds.model import CalculationInput, ImpactResult, Pool
from arp.domains.argus.green_bonds.package import DocumentEntry
from arp.domains.argus.green_bonds.reading import calculation_input
from arp.domains.argus.green_bonds.taxonomy import TaxonomyProfile, taxonomy
from arp.domains.argus.green_bonds.workbook import BondSheets
from arp.domains.argus.projects.store import Conflict, Invalid, NotFound

LEAST_CONFIRMED = 0.95  # of the avoided tonnes; the figures behind the rest are many and small


class ReleaseState(BaseModel):
    missing: list[str] = Field(description="What still has to be done before the result can be released.")


def links_of(session: Session, pools: dict[str, Pool], security_ids: list[str]) -> dict[str, list[Link]]:
    links: dict[str, list[Link]] = defaultdict(list)
    for row in session.scalars(select(ImpactPoolBond).where(ImpactPoolBond.security_id.in_(security_ids)).order_by(ImpactPoolBond.pool_id)):
        if row.pool_id in pools:
            links[row.security_id].append(Link(relation=row.relation, pool=pools[row.pool_id], confirmed_by=row.confirmed_by))
    return links


def documents_of(session: Session, pools: dict[str, Pool]) -> dict[str, DocumentEntry]:
    names = {f.document for pool in pools.values() for f in pool.figures}
    rows = session.scalars(select(ImpactDocument).where(ImpactDocument.document.in_(names)))
    return {r.document: DocumentEntry.model_validate(r, from_attributes=True, extra="ignore") for r in rows}


def checks_of_bond(session: Session, security_id: str, pools: dict[str, Pool], year: int) -> tuple[list[BondCheck], Exclusions]:
    links, issued = links_of(session, pools, [security_id]).get(security_id, []), _issue_years(session, [security_id]).get(security_id)
    return checks(links, documents_of(session, pools), issued, year), excluded(links, issued, year)


def checks_of_list(session: Session, data: CalculationInput) -> ChecksOfList:
    ids, year = [p.security_id for p in data.positions], int(data.as_of_date[:4])
    links, documents, issued = links_of(session, data.pools, ids), documents_of(session, data.pools), _issue_years(session, ids)
    return ChecksOfList(bonds=[
        ChecksOfBond(security_id=p.security_id, name=p.name, share_of_volume=p.market_value_eur / data.volume_eur,
                     checks=checks(links.get(p.security_id, []), documents, issued.get(p.security_id), year)) for p in data.positions])


def taxonomy_of_list(data: CalculationInput) -> dict[str, TaxonomyProfile]:
    """Bond -> its uses against the taxonomy, where a report covers the bond and splits the proceeds."""
    found = {p.security_id: next((t for link in p.pools if link.relation == "covers" and (t := taxonomy(data.pools[link.pool_id]))), None) for p in data.positions}
    return {security_id: profile for security_id, profile in found.items() if profile}


def sheets_of(session: Session, data: CalculationInput) -> BondSheets:
    return BondSheets(checks={b.security_id: b.checks for b in checks_of_list(session, data).bonds}, taxonomy=taxonomy_of_list(data))


def _issue_years(session: Session, security_ids: list[str]) -> dict[str, int | None]:
    return dict(session.execute(select(BondTerms.security_id, BondTerms.issue_year).where(BondTerms.security_id.in_(security_ids))).all())


def confirm_assignment(session: Session, security_id: str, pool_id: str, by: str) -> None:
    link = session.get(ImpactPoolBond, (pool_id, security_id))
    if link is None:
        raise NotFound("ARP does not connect this report with the bond.")
    link.confirmed_by, link.confirmed_at = by, datetime.now(UTC)


def _unconfirmed(result: ImpactResult) -> list[str]:
    total = result.totals["ghg_avoided"]
    if total.confirmed >= LEAST_CONFIRMED * total.amount:
        return []
    return [f"A person has confirmed {_share(total.confirmed, total.amount)} of the avoided CO₂ in this result; {100 * LEAST_CONFIRMED:.0f} % are needed"]


def _uncompared(data: CalculationInput) -> list[str]:
    behind = parts(data)
    shown = [f for _, _, f in shown_one_by_one(data, behind)]
    unseen, missing = sum(not f.confirmed_by for f in shown), []
    if unseen:
        missing.append(f"Nobody has compared {unseen} of {len(shown)} figures and quotes from the reports of the largest positions with their page")
    if sums := sums_to_confirm(data, behind, LEAST_CONFIRMED):
        missing.append(f"Less than {100 * LEAST_CONFIRMED:.0f} % is confirmed of: {', '.join(sums)}")
    return missing


def _outdated(session: Session, row: ImpactCalculation, data: CalculationInput) -> bool:
    """Whether ARP would calculate from something else today. Who confirmed a figure or looked at it again is no such change."""
    def content(d: CalculationInput) -> dict:
        return d.model_dump(exclude={"report_dates": True, "pools": {"__all__": {"figures": {"__all__": {"confirmed_by", "second_look"}}}}})

    return content(calculation_input(session, row.portfolio_id, row.as_of_date, data.rules)) != content(data)


def missing_in_saved(result: ImpactResult, data: CalculationInput) -> list[str]:
    """What is open in the saved result itself. It never changes, so a draft that names it stays the same file."""
    return [*_unconfirmed(result), *_uncompared(data)]


def missing_for_release(session: Session, row: ImpactCalculation) -> list[str]:
    """Everything that keeps a saved result inside ARP. The confirmed figures are those of the saved result: whoever confirms more
    saves again. Documents and assignments are looked up as they are today."""
    result = ImpactResult.model_validate({**row.result, "derived": []})  # the lines beside the total may have an older shape
    data = CalculationInput.model_validate(row.inputs)
    missing = ["The list, the reports or their figures have changed since this result was saved. Save it again"] if _outdated(session, row, data) else []
    missing += _unconfirmed(result)
    counted = {b.security_id: b.pool_id for b in result.bonds if b.pool_id}
    pools = {i: data.pools[i] for i in counted.values()}
    links = links_of(session, pools, list(counted))
    waiting = sum(any(link.pool.pool_id == pool_id and not link.confirmed_by for link in links.get(bond, [])) for bond, pool_id in counted.items())
    if waiting:
        missing.append(f"For {waiting} of {len(counted)} counted bonds nobody has confirmed that the report belongs to the bond")
    missing += _uncompared(data)
    documents = {f.document for pool in pools.values() for f in pool.figures} - set(documents_of(session, pools))
    if documents:
        missing.append(f"Kind and date are missing for {len(documents)} {'document' if len(documents) == 1 else 'documents'}")
    return missing


def _share(part: float, whole: float) -> str:
    """Rounded down, so that 94.9 % never reads as the 95 % that are needed."""
    return f"{int(100 * part / whole) if whole else 0} %"


def release(session: Session, calculation_id: uuid.UUID, by: str, approves_own: bool) -> None:
    row = session.get(ImpactCalculation, calculation_id, with_for_update=True)
    if row is None:
        raise NotFound("ARP has no such calculation.")
    if row.released_by:
        raise Conflict(f"{row.released_by} has already released this result.")
    if needs_second_person(by, [row.saved_by], approves_own):
        raise Conflict("Somebody else has to release a result you saved yourself.")
    if missing := missing_for_release(session, row):
        raise Invalid(". ".join(missing) + ".")
    row.released_by, row.released_at = by, datetime.now(UTC)
