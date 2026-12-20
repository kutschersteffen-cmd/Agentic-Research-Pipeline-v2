"""SGXNet (Singapore): company announcements in the 'Annual Reports and Related Documents' category.

Format assumed from the public sgx.com announcements page; not checked live: api.sgx.com answers the cloud
container with 403 (2026-12-20). Retest from the corporate environment."""

from __future__ import annotations

from datetime import date

import httpx

from .base import ANNUAL_REPORT, Filing, Issuer, kind_from_title

FEED = "https://api.sgx.com/announcements/v1.1/company"


def parse(payload: dict, issuer: str) -> list[Filing]:
    out = []
    for a in payload.get("data") or []:
        d = a.get("submission_date") or ""
        published = date(int(d[:4]), int(d[4:6]), int(d[6:8])) if len(d) >= 8 else None
        title = a.get("title", "")
        kind = kind_from_title(title)
        if kind == "other" and "annual report" in a.get("category_name", "").lower():
            kind = ANNUAL_REPORT
        out.append(Filing("sgx", issuer, title, kind, a["url"], published, "en"))
    return out


class SgxNet:
    name = "sgx"
    countries = ("SG",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.get(
            FEED,
            params={
                "periodstart": f"{year}0101_000000",
                "periodend": f"{year + 1}1231_235959",
                "cat": "ANNC",
                "sub": "ANNC13",
                "value": issuer.code,
                "exactsearch": "true",
                "pagestart": 0,
                "pagesize": 50,
            },
            headers={"Origin": "https://www.sgx.com", "Referer": "https://www.sgx.com/"},
        )
        r.raise_for_status()
        return parse(r.json(), issuer.name)
