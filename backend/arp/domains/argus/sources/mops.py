"""MOPS / TWSE document server (Taiwan): the annual report list per company and ROC year.

Format assumed from doc.twse.com.tw (t57sb01, report type F = annual report to shareholders); not yet checked live:
the document server answers the cloud container with "FOR SECURITY REASONS, THIS PAGE CAN NOT BE ACCESSED" (IP rule, 2026-12-20);
retest from the corporate environment."""

from __future__ import annotations

import re

import httpx

from .base import ANNUAL_REPORT, Filing, Issuer

LIST = "https://doc.twse.com.tw/server-java/t57sb01"
# e.g. 2024_2330_20250606F04.pdf: fiscal year, company, filing date, report type F + variant.
NAME = re.compile(r"(\d{4})_(\w+)_(\d{8})F(\d{2})\.pdf", re.I)
ENGLISH_VARIANTS = {"04"}  # assumption: F04 is the English annual report


def roc_year(year: int) -> int:
    return year - 1911


def parse(html: str, issuer: str) -> list[Filing]:
    out, seen = [], set()
    for m in NAME.finditer(html):
        name = m.group(0)
        if name in seen:
            continue
        seen.add(name)
        lang = "en" if m.group(4) in ENGLISH_VARIANTS else "zh"
        url = f"{LIST}?step=9&kind=F&co_id={m.group(2)}&filename={name}"
        out.append(Filing("mops", issuer, f"Annual report {m.group(1)} ({name})", ANNUAL_REPORT, url, None, lang))
    return out


class Mops:
    name = "mops"
    countries = ("TW",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        r = await client.get(
            LIST, params={"step": "1", "colorchg": "1", "co_id": issuer.code, "year": str(roc_year(year)), "mtype": "F"}
        )
        r.raise_for_status()
        return parse(r.text, issuer.name)
