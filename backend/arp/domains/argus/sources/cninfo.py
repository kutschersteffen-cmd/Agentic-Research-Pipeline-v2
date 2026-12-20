"""CNINFO (mainland China, SSE and SZSE): org id lookup, the annual report category, and a title search for ESG reports.

Checked live on 2026-12-20 (Kweichow Moutai 600519). CNINFO has no category for ESG/CSR reports (unknown category
names are ignored and return everything), so those come from title keywords. Fixtures in tests/fixtures/argus_sources/."""

from __future__ import annotations

import re
from datetime import UTC, datetime

import httpx

from .base import ANNUAL_REPORT, SUSTAINABILITY_REPORT, Filing, Issuer, kind_from_title

BASE = "http://www.cninfo.com.cn"
FILES = "http://static.cninfo.com.cn/"
ANNUAL_CATEGORY = "category_ndbg_szsh"
ESG_KEYWORDS = ("ESG", "社会责任", "可持续发展")
SKIP = ("摘要",)  # summaries; the English version is kept with language "en"


def org_id_from(rows: list[dict], code: str) -> str | None:
    return next((r["orgId"] for r in rows if r.get("code") == code), None)


def parse(payload: dict, issuer: str) -> list[Filing]:
    out = []
    for a in payload.get("announcements") or []:
        title = re.sub(r"<[^>]+>", "", a.get("announcementTitle", ""))
        if any(s in title for s in SKIP):
            continue
        kind = kind_from_title(title)
        if kind not in (ANNUAL_REPORT, SUSTAINABILITY_REPORT):
            continue
        ts = a.get("announcementTime")
        published = datetime.fromtimestamp(ts / 1000, tz=UTC).date() if ts else None
        lang = "en" if "英文" in title else "zh"
        out.append(Filing("cninfo", issuer, title, kind, FILES + a["adjunctUrl"], published, lang))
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
        base = {
            "stock": f"{issuer.code},{org}",
            "tabName": "fulltext",
            "pageSize": 30,
            "pageNum": 1,
            "column": "sse" if issuer.code.startswith("6") else "szse",
            "seDate": f"{year + 1}-01-01~{year + 1}-12-31",
            "isHLtitle": "true",
        }
        queries = [{"category": ANNUAL_CATEGORY}] + [{"searchkey": k} for k in ESG_KEYWORDS]
        seen: dict[str, Filing] = {}
        for q in queries:
            r = await client.post(f"{BASE}/new/hisAnnouncement/query", data=base | q)
            r.raise_for_status()
            for f in parse(r.json(), issuer.name):
                seen.setdefault(f.url, f)
        return list(seen.values())
