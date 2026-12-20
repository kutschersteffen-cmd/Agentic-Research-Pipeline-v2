"""ASX (Australia): the yearly announcements list on asx.com.au, read as HTML.

Checked live on 2026-12-20 (BHP). The JSON feed behind the company page (asx.api.markitdigital.com) returns only the
latest five announcements, so it can't find a report. Links open an ASX terms page that names the PDF;
`resolve_pdf` follows it. Fixture in tests/fixtures/argus_sources/."""

from __future__ import annotations

import re
from datetime import datetime

import httpx
from bs4 import BeautifulSoup

from .base import OTHER, Filing, Issuer, kind_from_title

SITE = "https://www.asx.com.au"
LIST = SITE + "/asx/v2/statistics/announcements.do"


def parse(html: str, issuer: str, year: int) -> list[Filing]:
    """Keep reports whose title names `year`, or names no year at all."""
    out = []
    for row in BeautifulSoup(html, "lxml").select("tr"):
        link = row.find("a", href=re.compile("displayAnnouncement"))
        cells = row.find_all("td")
        if not link or not cells:
            continue
        title = link.find(string=True, recursive=False) or link.get_text(" ", strip=True)
        title = " ".join(title.split())
        kind = kind_from_title(title)
        years = set(re.findall(r"\b20\d\d\b", title))
        if kind == OTHER or (years and str(year) not in years):
            continue
        day = re.search(r"\d{2}/\d{2}/\d{4}", cells[0].get_text())
        published = datetime.strptime(day.group(0), "%d/%m/%Y").date() if day else None
        out.append(Filing("asx", issuer, title, kind, SITE + link["href"], published, "en"))
    return out


async def resolve_pdf(client: httpx.AsyncClient, url: str) -> str | None:
    r = await client.get(url)
    m = re.search(r"https://announcements\.asx\.com\.au/asxpdf/[^\"'\s]+\.pdf", r.text)
    return m.group(0) if m else None


class Asx:
    name = "asx"
    countries = ("AU",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        out: list[Filing] = []
        for y in (year, year + 1):  # June year-ends publish in the same year, December year-ends the next
            r = await client.get(LIST, params={"by": "asxCode", "asxCode": issuer.code.upper(), "timeframe": "Y", "year": y})
            r.raise_for_status()
            out += parse(r.text, issuer.name, year)
        return out
