"""Where a group's list of subsidiaries comes from: GLEIF (entities with an LEI) and the annual report a company files with the SEC."""

from __future__ import annotations

import logging
from datetime import date
from typing import NamedTuple

import httpx
from bs4 import BeautifulSoup

from arp.discovery.gleif import GLEIF_API
from arp.domains.data_hub.company_graph.subsidiary_exhibit import read_subsidiary_list
from arp.ingestion.edgar import EdgarDocumentSource, SecFiling

logger = logging.getLogger(__name__)

EXHIBIT = {"10-K": "EX-21", "20-F": "EX-8"}  # a 40-F has no such exhibit
_PAGE = 200  # GLEIF's largest page
_MAX_PAGES = 50
_SEC = "https://www.sec.gov"


class Subsidiary(NamedTuple):
    name: str
    country: str
    lei: str | None = None


class SubsidiaryList(NamedTuple):
    source: str
    source_doc: str
    on: date  # what the list describes: the end of the fiscal year, or the day GLEIF was asked
    entities: list[Subsidiary]


class NoList(Exception):
    """The source has no list for this company, or one that could not be read; the message says which."""


async def from_gleif(client: httpx.AsyncClient, lei: str, today: date) -> SubsidiaryList:
    """Every entity whose ultimate or direct accounting parent is `lei`. Few private subsidiaries have an LEI, so it is never complete."""
    record = f"{GLEIF_API}/lei-records/{lei}"
    found: dict[str, Subsidiary] = {}
    for children in ("ultimate-children", "direct-children"):
        for page in range(1, _MAX_PAGES + 1):
            answer = await client.get(f"{record}/{children}", params={"page[size]": str(_PAGE), "page[number]": str(page)})
            if answer.status_code == 404:  # no children, or an unknown LEI
                break
            answer.raise_for_status()
            body = answer.json()
            for r in body["data"]:
                entity = r["attributes"]["entity"]
                if entity.get("status") != "INACTIVE":
                    found[r["id"]] = Subsidiary(entity["legalName"]["name"], (entity.get("legalAddress") or {}).get("country") or "", r["id"])
            if page >= body["meta"]["pagination"]["lastPage"]:
                break
    if not found:
        raise NoList("GLEIF lists no subsidiaries")
    return SubsidiaryList("gleif", record, today, list(found.values()))


def _index_page(filing: SecFiling) -> str:
    return f"{filing.url.rpartition('/')[0]}/{filing.accession}-index.htm"


def _exhibit_links(index_page: bytes, exhibit: str) -> list[str]:
    """The documents of the filing whose type is `exhibit` or a part of it (`EX-21.1`)."""
    links = []
    for row in BeautifulSoup(index_page, "lxml").find_all("tr"):
        cells = row.find_all("td")
        if len(cells) > 3 and (link := cells[2].find("a")) and _is_exhibit(cells[3].get_text(strip=True), exhibit):
            links.append(_SEC + link["href"])
    return links


def _is_exhibit(kind: str, exhibit: str) -> bool:
    return kind == exhibit or kind.startswith(exhibit + ".")


async def from_annual_report(edgar: EdgarDocumentSource, cik: str) -> SubsidiaryList:
    """The subsidiaries listed in the newest 10-K or 20-F. SEC lets a company leave out subsidiaries that are small in total."""
    filings = (await edgar.search_filings(cik, tuple(EXHIBIT), limit=1)).filings
    if not filings:
        raise NoList("no 10-K or 20-F")
    filing = filings[0]
    page = await edgar.sec.get(_index_page(filing))
    page.raise_for_status()
    links = _exhibit_links(page.content, EXHIBIT[filing.form])
    if not links:
        raise NoList(f"no {EXHIBIT[filing.form]} in the {filing.form} filed {filing.filed_at}")
    entities: list[Subsidiary] = []
    for link in links:
        exhibit = await edgar.sec.get(link)
        exhibit.raise_for_status()
        entities += [Subsidiary(name, place) for name, place in read_subsidiary_list(exhibit.content)]
    if not entities:
        raise NoList(f"the list could not be read: {links[0]}")
    return SubsidiaryList("sec_filing", links[0], date.fromisoformat(filing.report_date or filing.filed_at), entities)
