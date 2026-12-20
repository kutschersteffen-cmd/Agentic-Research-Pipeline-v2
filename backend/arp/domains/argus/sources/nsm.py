"""FCA National Storage Mechanism (UK): the search service behind data.fca.org.uk, by LEI.

Issuer.code is the LEI. Checked live on 2026-12-20 (Unilever); the index name and body come from the data.fca.org.uk app.
Fixture in tests/fixtures/argus_sources/."""

from __future__ import annotations

from datetime import date

import httpx

from .base import ANNUAL_REPORT, Filing, Issuer

SEARCH = "https://api.data.fca.org.uk/search"
FILES = "https://data.fca.org.uk/artefacts/"
FILE_FORMATS = ("PDF", "Tagged")


def query(lei: str, year: int) -> dict:
    """The body data.fca.org.uk sends: criteria values are plain strings."""
    return {
        "from": 0,
        "size": 200,
        "sort": "submitted_date",
        "sortorder": "desc",
        "criteriaObj": {
            "criteria": [{"name": "lei", "value": lei}],
            "dateCriteria": [
                {"name": "submitted_date", "value": {"from": f"{year + 1}-01-01T00:00:00Z", "to": f"{year + 1}-12-31T23:59:59Z"}}
            ],
        },
    }


def parse(payload: dict, issuer: str) -> list[Filing]:
    """Annual financial reports as files: the PDF and the ESEF package. The RNS text notice only points to them."""
    out = []
    for hit in (payload.get("hits") or {}).get("hits", []):
        s = hit.get("_source", {})
        if s.get("type") != "Annual Financial Report" or s.get("document_format") not in FILE_FORMATS:
            continue
        published = date.fromisoformat(s["submitted_date"][:10]) if s.get("submitted_date") else None
        extra = {"format": "esef"} if s["download_link"].endswith(".zip") else {}
        out.append(
            Filing(
                "nsm", issuer, s.get("headline") or s["type"], ANNUAL_REPORT, FILES + s["download_link"], published, "en", extra
            )
        )
    return out


class Nsm:
    name = "nsm"
    countries = ("GB",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.post(
            SEARCH,
            params={"index": "nsm-search"},
            json=query(issuer.code, year),
            headers={"Origin": "https://data.fca.org.uk", "Referer": "https://data.fca.org.uk/"},
        )
        r.raise_for_status()
        return parse(r.json(), issuer.name)
