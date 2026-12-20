"""HKEXnews (Hong Kong): stock id lookup, then the title search for one year.

Formats assumed from the public HKEXnews title search page; not yet checked against a live response."""

from __future__ import annotations

import json
import re
from datetime import date, datetime

import httpx

from .base import ANNUAL_REPORT, SUSTAINABILITY_REPORT, Filing, Issuer, kind_from_title

BASE = "https://www1.hkexnews.hk"
# Headline categories: 40100 annual report, 40400 ESG report (both under t1code 40000, financial statements/ESG).
CATEGORIES = {"40100": ANNUAL_REPORT, "40400": SUSTAINABILITY_REPORT}


def stock_id_from(text: str, code: str) -> str | None:
    """prefix.do answers JSONP: callback({"stockInfo":[{"stockId":7609,"code":"00005",...}]});"""
    body = re.search(r"\((.*)\)\s*;?\s*$", text.strip(), re.S)
    data = json.loads(body.group(1) if body else text)
    for s in data.get("stockInfo", []):
        if s.get("code") == code.zfill(5):
            return str(s["stockId"])
    return None


def parse(payload: dict, issuer: str, kind: str | None = None) -> list[Filing]:
    """`kind` is the headline category asked for; LONG_TEXT names the parent category for every row, so it can't decide."""
    rows = json.loads(payload.get("result") or "[]")
    out = []
    for r in rows:
        title = re.sub(r"<[^>]+>", " ", r.get("TITLE", "")).strip()
        published = datetime.strptime(r["DATE_TIME"], "%d/%m/%Y %H:%M").date() if r.get("DATE_TIME") else None
        out.append(Filing("hkex", issuer, title, kind or kind_from_title(title), BASE + r["FILE_LINK"], published, "en"))
    return out


class HkexNews:
    name = "hkex"
    countries = ("HK", "CN")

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
                    "fromDate": f"{year}0101",
                    "toDate": f"{year}1231",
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
        return [f for f in out if f.published is None or f.published <= date(year, 12, 31)]
