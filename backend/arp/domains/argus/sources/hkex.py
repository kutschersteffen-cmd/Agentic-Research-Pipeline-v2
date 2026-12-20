"""HKEXnews (Hong Kong): stock id lookup, then the title search per headline category.

Checked live on 2026-12-20 (HSBC 00005, CK Hutchison 00001); fixtures in tests/fixtures/argus_sources/."""

from __future__ import annotations

import json
import re
from datetime import datetime

import httpx

from .base import ANNUAL_REPORT, SUSTAINABILITY_REPORT, Filing, Issuer

BASE = "https://www1.hkexnews.hk"
# Headline categories under t1code 40000 (financial statements/ESG): 40100 annual report, 40400 ESG report.
CATEGORIES = {"40100": ANNUAL_REPORT, "40400": SUSTAINABILITY_REPORT}


def stock_id_from(text: str, code: str) -> str | None:
    """prefix.do answers JSONP: callback({"stockInfo":[{"stockId":5,"code":"00005",...}]});"""
    body = re.search(r"\((.*)\)\s*;?\s*$", text.strip(), re.S)
    data = json.loads(body.group(1) if body else text)
    for s in data.get("stockInfo", []):
        if s.get("code") == code.zfill(5):
            return str(s["stockId"])
    return None


def parse(payload: dict, issuer: str, kind: str) -> list[Filing]:
    """`kind` is the category asked for: every row's LONG_TEXT names the parent category, so it can't decide."""
    out = []
    for r in json.loads(payload.get("result") or "[]"):
        title = re.sub(r"<[^>]+>", " ", r.get("TITLE", "")).strip()
        published = datetime.strptime(r["DATE_TIME"], "%d/%m/%Y %H:%M").date() if r.get("DATE_TIME") else None
        out.append(Filing("hkex", issuer, title, kind, BASE + r["FILE_LINK"], published, "en"))
    return out


def merge(filings: list[Filing]) -> list[Filing]:
    """One file filed under both categories (HSBC puts its ESG report inside the annual report) is one filing."""
    by_url: dict[str, Filing] = {}
    for f in filings:
        if f.url in by_url:
            by_url[f.url].extra.setdefault("also", []).append(f.kind)
        else:
            by_url[f.url] = f
    return list(by_url.values())


class HkexNews:
    name = "hkex"
    countries = ("HK",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.get(
            f"{BASE}/search/prefix.do",
            params={"callback": "callback", "lang": "EN", "type": "A", "name": issuer.code.zfill(5), "market": "SEHK"},
        )
        r.raise_for_status()
        stock_id = stock_id_from(r.text, issuer.code)
        if not stock_id:
            return []
        out: list[Filing] = []
        for t2, kind in CATEGORIES.items():
            r = await client.get(
                f"{BASE}/search/titleSearchServlet.do",
                params={
                    "sortDir": "0",
                    "sortByOptions": "DateTime",
                    "category": "0",
                    "market": "SEHK",
                    "stockId": stock_id,
                    "documentType": "-1",
                    "fromDate": f"{year + 1}0101",
                    "toDate": f"{year + 1}1231",
                    "title": "",
                    "searchType": "1",
                    "t1code": "40000",
                    "t2Gcode": "-2",
                    "t2code": t2,
                    "rowRange": "100",
                    "lang": "E",
                },
            )
            r.raise_for_status()
            out += parse(r.json(), issuer.name, kind)
        return merge(out)
