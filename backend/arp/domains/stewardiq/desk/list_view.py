"""The engagement list of a year as the Companies page shows it (spec `engagement-desk`, slice 1): the entries joined with
the registry, the record of each company and, for users who may see them, the holdings."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.core.gics import sector_name
from arp.core.regions import country_name, region_of
from arp.db.session import transaction
from arp.domains.data_hub.public import HeldCompany, HeldOn, held_companies
from arp.domains.stewardiq.desk.lists import EngagementList, EngagementLists, Entry, HistoryItem, this_year
from arp.domains.stewardiq.desk.record import NO_RECORD, CompanyRecord, contacts_in, records_of, result_in, stage_of, state_in
from arp.domains.stewardiq.war_room import _rows


class ListedCompany(BaseModel):
    company_uuid: str
    name: str
    isin: str | None
    lei: str | None
    country: str
    sector: str
    region: str
    themes: list[str]
    individual_theme: str | None
    lead: str | None
    why: str
    state: Literal["engaged", "written", "none"]
    engaged_on: str | None
    engaged_kind: str | None
    contacts: dict[str, int]  # the year and the two before
    stage: str | None
    result: Literal["reached", "partly", "not_reached", "still_open", "information", "no_goal"] | None
    not_engaged_reason: str | None
    held_eur: float | None
    portfolios: int | None
    financed_t: float | None
    simulated: bool


class EngagementListOut(BaseModel):
    year: int
    version: int
    holdings_as_of: str | None
    held_companies: int | None  # how many we hold at all; null like every other sign of the holdings
    companies: list[ListedCompany]
    history: list[HistoryItem]


class ListYear(BaseModel):
    year: int
    companies: int
    engaged: int


def held_today(dsn: str) -> HeldOn:
    today = datetime.now(UTC).date().isoformat()
    return held_companies(dsn, [today])[today]


def registry_rows(session: Session, companies: list[str]) -> dict[str, dict]:
    """Name, country, sector, ISIN and LEI of registry companies, by id."""
    if not companies:
        return {}
    return {r["id"]: r for r in _rows(session, """
        SELECT c.id, c.name, c.country, c.sector, MIN(i.value) FILTER (WHERE i.scheme = 'ISIN') AS isin,
               MIN(i.value) FILTER (WHERE i.scheme = 'LEI') AS lei
        FROM companies c LEFT JOIN company_identifiers i ON i.company_id = c.id AND i.valid_to IS NULL
        WHERE c.id IN :companies GROUP BY c.id""", companies=companies)}


def years(dsn: str) -> list[ListYear]:
    lists = EngagementLists(dsn).all()
    with transaction(dsn) as session:
        records = records_of(session, sorted({e.company_uuid for lst in lists.values() for e in lst.entries}))
    return [
        ListYear(year=year, companies=len(lst.entries), engaged=sum(
            1 for e in lst.entries if state_in(records.get(e.company_uuid, NO_RECORD).contacts, year).state == "engaged"))
        for year, lst in sorted(lists.items())]


def list_view(dsn: str, year: int, lst: EngagementList, held: HeldOn | None, all_held: bool = False) -> EngagementListOut:
    """`held` is None for a user who may not see holdings. `all_held` shows every held company instead of the listed ones."""
    entries = lst.entries
    if all_held:
        entries = [lst.entry(uuid) or Entry(company_uuid=uuid, themes=[]) for uuid in (held.companies if held else {})]
    ids = [e.company_uuid for e in entries]
    with transaction(dsn) as session:
        registry, records = registry_rows(session, ids), records_of(session, ids)
    companies = [
        _company(year, entry, registry[entry.company_uuid], records.get(entry.company_uuid, NO_RECORD),
                 held.companies.get(entry.company_uuid, HeldCompany()) if held else None)
        for entry in entries if entry.company_uuid in registry]
    return EngagementListOut(
        year=year, version=lst.version, holdings_as_of=held.as_of if held else None,
        held_companies=len(held.companies) if held else None,
        companies=sorted(companies, key=lambda c: (-(c.held_eur or 0), c.name.lower(), c.company_uuid)), history=lst.history[::-1])


def _company(year: int, entry: Entry, registry: dict, record: CompanyRecord, held: HeldCompany | None) -> ListedCompany:
    state = state_in(record.contacts, year)
    return ListedCompany(
        **entry.model_dump(), name=registry["name"], isin=registry["isin"], lei=registry["lei"],
        country=country_name(registry["country"]), sector=sector_name(registry["sector"]), region=region_of(registry["country"]),
        **state._asdict(), contacts={str(y): contacts_in(record.contacts, y) for y in (year, year - 1, year - 2)},
        stage=stage_of(record.engagements), result=result_in(record, year) if year < this_year() else None,
        held_eur=held.held_eur if held else None, portfolios=held.portfolios if held else None,
        financed_t=held.financed_t if held else None,
        simulated=any(row.simulated for row in (*record.engagements, *record.contacts)) or bool(held and held.simulated))
