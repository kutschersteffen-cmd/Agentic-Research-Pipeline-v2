"""What has to be in order around a bond before its figures can be relied on: a proof that it is green, documents with kind and date,
a person who confirmed which report belongs to it, and no sign of an excluded activity. No check changes a figure or the total."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.exclusions import Exclusions, State, exclusions
from arp.domains.argus.green_bonds.model import Pool, Relation
from arp.domains.argus.green_bonds.package import DocumentEntry

Key = Literal["exclusions", "conduct", "label", "documents", "assignment"]


class Link(BaseModel):
    """A report and how it belongs to the bond."""

    relation: Relation
    pool: Pool
    confirmed_by: str | None = None


class BondCheck(BaseModel):
    key: Key
    state: State
    note: str


class ChecksOfBond(BaseModel):
    security_id: str
    name: str
    share_of_volume: float = Field(description="Part of the portfolio.")
    checks: list[BondCheck]


class ChecksOfList(BaseModel):
    bonds: list[ChecksOfBond]


def european(links: list[Link]) -> bool:
    return any(f.field == "criterion" and f.category == "eu_factsheet" and f.value_text == "met" for link in _covering(links) for f in link.pool.figures)


def excluded(links: list[Link], issue_year: int | None, year: int) -> Exclusions:
    return exclusions([(link.relation, link.pool) for link in links], european(links), issue_year, year)


def checks(links: list[Link], documents: dict[str, DocumentEntry], issue_year: int | None, year: int) -> list[BondCheck]:
    found = excluded(links, issue_year, year)
    return [
        BondCheck(key="exclusions", state=found.state, note=found.note), BondCheck(key="conduct", state=found.conduct, note=found.conduct_note),
        _label(links), _documents(links, documents), _assignment(links)]


def _covering(links: list[Link]) -> list[Link]:
    return [link for link in links if link.relation == "covers" and link.pool.report_state == "read"]


def _label(links: list[Link]) -> BondCheck:
    """The issuer itself calls the bond green where its own report on green bonds covers it."""
    if european(links):
        return BondCheck(key="label", state="fine", note="European Green Bond")
    proof = next((f for link in _covering(links) for f in link.pool.figures), None)
    if proof is None:
        return BondCheck(key="label", state="open", note="Only the list says so; ARP has no document of the issuer that covers the bond")
    return BondCheck(key="label", state="fine", note=f"The issuer reports on it as a green bond: {proof.document}")


def _documents(links: list[Link], documents: dict[str, DocumentEntry]) -> BondCheck:
    used = {f.document for link in links for f in link.pool.figures}
    if not used:
        return BondCheck(key="documents", state="open", note="No document yet")
    missing = sorted(used - set(documents))
    if missing:
        return BondCheck(key="documents", state="person", note=f"Kind and date are missing: {', '.join(missing)}")
    return BondCheck(key="documents", state="fine", note=", ".join(f"{d} ({documents[d].dated})" for d in sorted(used)))


def _assignment(links: list[Link]) -> BondCheck:
    if not links:
        return BondCheck(key="assignment", state="open", note="No report yet")
    waiting = [link.pool.name for link in links if not link.confirmed_by]
    if waiting:
        return BondCheck(key="assignment", state="person", note=f"Nobody has confirmed that it belongs to the bond: {', '.join(waiting)}")
    return BondCheck(key="assignment", state="fine", note=f"Confirmed by {', '.join(sorted({link.confirmed_by or '' for link in links}))}")
