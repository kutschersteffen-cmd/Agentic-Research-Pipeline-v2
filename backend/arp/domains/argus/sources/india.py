"""India: BSE annual report list by scrip code, NSE annual reports and BRSR by symbol.

Issuer.code is "<bse scrip code>|<nse symbol>"; either part may be empty. NSE wants a session cookie from its home
page first. Formats assumed from the public BSE and NSE company pages; not yet checked against live responses."""

from __future__ import annotations

import httpx

from .base import ANNUAL_REPORT, Filing, Issuer

BSE = "https://api.bseindia.com/BseIndiaAPI/api/AnnualReport_New/w"
NSE = "https://www.nseindia.com"


def fiscal_year_matches(label: str, year: int) -> bool:
    """Indian fiscal years run April to March: '2024-2025' is fiscal year 2025 in our terms."""
    return str(year) in label.split("-")[-1]


def parse_bse(payload: dict, issuer: str, year: int) -> list[Filing]:
    return [
        Filing("bse", issuer, f"Annual Report {r.get('Year', '')}", ANNUAL_REPORT, r["PDFDownload"], None, "en")
        for r in payload.get("Table", [])
        if r.get("PDFDownload") and fiscal_year_matches(r.get("Year", ""), year)
    ]


def parse_nse(payload: dict, issuer: str, year: int) -> list[Filing]:
    return [
        Filing("nse", issuer, f"Annual Report {r.get('fromYr')}-{r.get('toYr')}", ANNUAL_REPORT, r["fileName"], None, "en")
        for r in payload.get("data", [])
        if r.get("fileName") and str(r.get("toYr")) == str(year)
    ]


class IndiaExchanges:
    name = "bse_nse"
    countries = ("IN",)

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        scrip, _, symbol = issuer.code.partition("|")
        out: list[Filing] = []
        if scrip:
            r = await client.get(BSE, params={"scripcode": scrip}, headers={"Referer": "https://www.bseindia.com/"})
            r.raise_for_status()
            out += parse_bse(r.json(), issuer.name, year)
        if symbol and not out:
            await client.get(NSE + "/", headers={"Accept": "text/html"})  # sets the session cookie
            r = await client.get(
                f"{NSE}/api/annual-reports", params={"index": "equities", "symbol": symbol}, headers={"Referer": NSE + "/"}
            )
            r.raise_for_status()
            out += parse_nse(r.json(), issuer.name, year)
        return out
