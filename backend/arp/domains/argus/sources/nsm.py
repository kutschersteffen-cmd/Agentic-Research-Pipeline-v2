"""FCA National Storage Mechanism (UK): the search service behind data.fca.org.uk, by LEI.

Issuer.code is the LEI. Format assumed from the public NSM search page; not yet checked against a live response."""

from __future__ import annotations

from datetime import date

import httpx

from .base import ANNUAL_REPORT, Filing, Issuer, kind_from_title

SEARCH = "https://api.data.fca.org.uk/search"
FILES = "https://data.fca.org.uk/artefacts/"


def query(lei: str, year: int) -> dict:
    return {
        "from": 0,
        "size": 50,
        "sort": "submitted_date",
        "sortorder": "desc",
        "criteriaObj": {
            "criteria": [{"name": "lei", "value": ["", lei, ""]}, {"name": "latest_flag", "value": "Y"}],
            "dateCriteria": [
                {"name": "submitted_date", "value": {"from": f"{year}-01-01T00:00:00Z", "to": f"{year + 1}-12-31T23:59:59Z"}}
            ],
        },
    }


def parse(payload: dict, issuer: str) -> list[Filing]:
    out = []
    for hit in (payload.get("hits") or {}).get("hits", []):
        s = hit.get("_source", {})
        title = s.get("title") or s.get("type") or ""
        kind = ANNUAL_REPORT if "annual financial report" in (s.get("type") or "").lower() else kind_from_title(title)
        published = date.fromisoformat(s["submitted_date"][:10]) if s.get("submitted_date") else None
        out.append(Filing("nsm", issuer, title, kind, FILES + s["download_link"], published, "en"))
    return [f for f in out if f.kind != "other"]


class Nsm:
    name = "nsm"
    countries = ("GB",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.post(
            SEARCH,
            params={"index": "fca-nsm-searchdata"},
            json=query(issuer.code, year),
            headers={"Origin": "https://data.fca.org.uk", "Referer": "https://data.fca.org.uk/"},
        )
        r.raise_for_status()
        return parse(r.json(), issuer.name)
