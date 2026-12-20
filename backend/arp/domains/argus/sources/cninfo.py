"""CNINFO (mainland China, SSE and SZSE): org id lookup, then the announcement search by category.

Formats assumed from the public cninfo.com.cn search; not yet checked against a live response."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from .base import Filing, Issuer, kind_from_title

BASE = "http://www.cninfo.com.cn"
FILES = "http://static.cninfo.com.cn/"
CATEGORIES = ("category_ndbg_szsh", "category_shzrbg_szsh")  # annual report; CSR / ESG report
SKIP = ("摘要", "英文")  # summaries and the English excerpt; we keep the full report


def org_id_from(rows: list[dict], code: str) -> str | None:
    return next((r["orgId"] for r in rows if r.get("code") == code), None)


def parse(payload: dict, issuer: str) -> list[Filing]:
    out = []
    for a in payload.get("announcements") or []:
        title = a.get("announcementTitle", "")
        if any(s in title for s in SKIP):
            continue
        ts = a.get("announcementTime")
        published = datetime.fromtimestamp(ts / 1000, tz=UTC).date() if ts else None
        out.append(Filing("cninfo", issuer, title, kind_from_title(title), FILES + a["adjunctUrl"], published, "zh"))
    return out


class Cninfo:
    name = "cninfo"
    countries = ("CN",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.post(f"{BASE}/new/information/topSearch/query", data={"keyWord": issuer.code, "maxNum": 5})
        r.raise_for_status()
        org = org_id_from(r.json(), issuer.code)
        if not org:
            return []
        column = "sse" if issuer.code.startswith("6") else "szse"
        out: list[Filing] = []
        for cat in CATEGORIES:  # reports for fiscal year N appear in year N+1
            r = await client.post(
                f"{BASE}/new/hisAnnouncement/query",
                data={
                    "stock": f"{issuer.code},{org}",
                    "tabName": "fulltext",
                    "pageSize": 30,
                    "pageNum": 1,
                    "column": column,
                    "category": cat,
                    "seDate": f"{year + 1}-01-01~{year + 1}-12-31",
                    "isHLtitle": "true",
                },
            )
            r.raise_for_status()
            out += parse(r.json(), issuer.name)
        return out
