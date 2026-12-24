"""The companies whose meetings count: those of this year's engagement list and those with an open engagement."""

from __future__ import annotations

from typing import NamedTuple

from sqlalchemy.orm import Session

from arp.domains.stewardiq.desk.engagements import OpenEngagement, open_engagements
from arp.domains.stewardiq.desk.list_view import registry_rows
from arp.domains.stewardiq.desk.lists import EngagementLists, Entry, this_year


class OurCompanies(NamedTuple):
    rows: dict[str, dict]  # name, ISIN and more of the registry, by id
    listed: list[Entry]
    engagements: list[OpenEngagement]

    @property
    def names(self) -> dict[str, str]:
        return {uuid: row["name"] for uuid, row in self.rows.items()}


def our_companies(session: Session, dsn: str, also: set[str] = frozenset()) -> OurCompanies:
    """`also` are further companies whose names are needed."""
    listed, engagements = EngagementLists(dsn).get(this_year()).entries, open_engagements(session)
    ids = {e.company_uuid for e in engagements if e.company_uuid} | {e.company_uuid for e in listed} | also
    return OurCompanies(registry_rows(session, sorted(ids)), listed, engagements)
