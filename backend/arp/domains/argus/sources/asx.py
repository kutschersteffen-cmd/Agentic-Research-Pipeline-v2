"""ASX (Australia): the announcements feed behind asx.com.au, filtered to annual and sustainability reports.

Format assumed from the public ASX company announcements page; not yet checked against a live response."""

from __future__ import annotations

from datetime import date

import httpx

from .base import ANNUAL_REPORT, Filing, Issuer, kind_from_title

FEED = "https://asx.api.markitdigital.com/asx-research/1.0/companies/{code}/announcements"
PDF = "https://www.asx.com.au/asx/v2/statistics/displayAnnouncement.do?display=pdf&idsId={key}"


def parse(payload: dict, issuer: str, year: int) -> list[Filing]:
    out = []
    for a in (payload.get("data") or {}).get("items", []):
        published = date.fromisoformat(a["date"][:10]) if a.get("date") else None
        if published and published.year not in (year, year + 1):
            continue
        title = a.get("headline", "")
        types = " ".join(a.get("announcementTypes") or a.get("announcementType") or []).lower()
        kind = ANNUAL_REPORT if "annual report" in types else kind_from_title(title)
        key = a.get("documentKey", "").split("-")[1] if "-" in a.get("documentKey", "") else a.get("documentKey", "")
        out.append(
            Filing("asx", issuer, title, kind, PDF.format(key=key), published, "en", {"documentKey": a.get("documentKey")})
        )
    return [f for f in out if f.kind != "other"]


class Asx:
    name = "asx"
    countries = ("AU",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.get(FEED.format(code=issuer.code.upper()), params={"count": 100})
        r.raise_for_status()
        return parse(r.json(), issuer.name, year)
