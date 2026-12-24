"""The issuers of the Stewardship pane with what needs a person (spec `company-360`, slice 4): the companies of this year's
engagement list and those with an open topic. Reads only."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq import company_360_votes as votes
from arp.domains.stewardiq.desk.engagements import today, topics_of
from arp.domains.stewardiq.desk.escalation import STAGES, top_stage
from arp.domains.stewardiq.desk.our_companies import our_companies
from arp.domains.stewardiq.tracker.meetings import Judged


def issuer_needs(session: Session, dsn: str, held: HeldOn | None, tracker: dict[str, list[Judged]]) -> dict:
    """`held` is None for a user who may not see holdings: `financed_t` is then null. In the order of the pane: most needs, then the
    highest financed emissions, then the name."""
    day = today().isoformat()
    issuers = []
    for company, row in our_companies(session, dsn).rows.items():
        topics = topics_of(session, company)
        facts = [votes.facts_of(t) for t in topics]
        overdue = sum(_overdue(f, day) for f in facts)
        gaps = sum(v["link"] == "gap" for v in votes.vote_lines(votes.own_votes(session, uuid.UUID(company), day), facts)) if topics else 0
        missing = sum(j.state == "missing" for j in tracker.get(company, []))
        financed = held.companies[company].financed_t if held and company in held.companies else None
        issuers.append({
            "company_uuid": company, "name": row["name"], "overdue": overdue, "gaps": gaps, "missing": missing, "needs": overdue + gaps + missing,
            "stage": STAGES.index(top_stage(*(t.shown.escalation_stage for t in topics))) + 1, "engaged": bool(topics), "financed_t": financed})
    return {"issuers": sorted(issuers, key=lambda i: (-i["needs"], -(i["financed_t"] or 0), i["name"].lower()))}


def _overdue(facts: votes.Facts, day: str) -> int:
    """Decision 5: open promises past their date, and active objectives past their target date unless delivered."""
    promises = sum(1 for p in facts.promises if p["due"] and p["due"] < day and not p["kept"])
    return promises + (0 if facts.delivered else sum(1 for d in facts.targets if d < day))
