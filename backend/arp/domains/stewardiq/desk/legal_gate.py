"""Which letters Legal has to read first (spec `engagement-desk`, decision 8). The gate only asks for a recorded check; whether
letters to US companies are allowed at all is for Legal and Compliance to say."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from sqlalchemy.orm import Session

from arp.core.regions import country_name
from arp.db.session import transaction
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS
from arp.domains.stewardiq.war_room import _rows

LegalNeed = Literal["needed", "not_needed", "not_linked"]  # `not_linked`: nobody knows which company it is, so a person is asked


def need_check(session: Session, companies: Iterable[str]) -> set[str]:
    """The registry companies whose letters need a check: seat in the United States, any US ISIN, or neither seat nor ISIN."""
    wanted = list(companies)
    rows = _rows(session, """
        SELECT c.id, c.country, COUNT(i.value) AS isins, COALESCE(bool_or(upper(i.value) LIKE 'US%'), false) AS us_isin
        FROM companies c LEFT JOIN company_identifiers i ON i.company_id = c.id AND i.scheme = 'ISIN'
        WHERE c.id IN :companies GROUP BY c.id""", companies=wanted) if wanted else []
    return {r["id"] for r in rows
            if r["us_isin"] or country_name(r["country"]) == "United States" or not ((r["country"] or "").strip() or r["isins"])}


def needs_of(session: Session, engagements: Iterable[str]) -> dict[str, LegalNeed]:
    """The same per engagement; one that does not exist is left out."""
    wanted = sorted(set(engagements))
    rows = _rows(session, f"{ENGAGEMENTS} WHERE e.engagement_id IN :ids", ids=wanted) if wanted else []
    needed = need_check(session, {r["company_uuid"] for r in rows if r["company_uuid"]})
    return {r["engagement_id"]: "not_linked" if r["company_uuid"] is None else "needed" if r["company_uuid"] in needed else "not_needed"
            for r in rows}


def is_needed(dsn: str, engagement_id: str) -> bool:
    """An engagement without a registry company is not held back; its page asks a person instead."""
    with transaction(dsn) as session:
        return needs_of(session, [engagement_id]).get(engagement_id) == "needed"
