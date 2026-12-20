"""What every source returns, and the one request helper they share."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

import httpx

from arp.net_safety import ssrf_guard_request_hook

# Document kinds from the document catalogue (Dokumentkatalog je Argus-Projekt).
ANNUAL_REPORT = "annual_report"
SUSTAINABILITY_REPORT = "sustainability_report"
TRANSITION_PLAN = "transition_plan"
GREEN_BOND_FRAMEWORK = "green_bond_framework"
SECOND_PARTY_OPINION = "second_party_opinion"
ALLOCATION_REPORT = "allocation_report"
IMPACT_REPORT = "impact_report"
INVESTOR_PRESENTATION = "investor_presentation"
OTHER = "other"

USER_AGENT = "ARP-Argus-Engine/0.1 (document retrieval prototype)"


@dataclass(frozen=True)
class Issuer:
    """An issuer as a source needs it: `code` is the register's own key (stock code, symbol, LEI, profile id)."""

    name: str
    code: str
    country: str
    website: str | None = None


@dataclass(frozen=True)
class Filing:
    source: str
    issuer: str
    title: str
    kind: str
    url: str
    published: date | None = None
    language: str | None = None
    extra: dict = field(default_factory=dict, compare=False)


class Source(Protocol):
    """`year` is the fiscal year the report covers, named by the calendar year it ends in (India 2024-25 is 2025).
    Most reports for year N are published in N+1; June year-ends (Australia) publish in N. Each source knows its window."""

    name: str
    countries: tuple[str, ...]

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]: ...


def new_client(timeout: float = 30.0) -> httpx.AsyncClient:
    """One client per batch: fixed user agent, redirects followed, every hop through the SSRF guard."""
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.8"},
        timeout=timeout,
        follow_redirects=True,
        event_hooks={"request": [ssrf_guard_request_hook]},
    )


def kind_from_title(title: str) -> str:
    """Catalogue kind from a filing title, English and the register languages we read (Chinese)."""
    t = title.lower()
    if any(w in t for w in ("allocation report", "allocation and impact")):
        return ALLOCATION_REPORT
    if "impact report" in t:
        return IMPACT_REPORT
    if any(w in t for w in ("green bond framework", "green finance framework", "sustainable finance framework")):
        return GREEN_BOND_FRAMEWORK
    if "second party opinion" in t or "second-party opinion" in t:
        return SECOND_PARTY_OPINION
    if "transition plan" in t or "climate transition" in t:
        return TRANSITION_PLAN
    if any(
        w in t
        for w in (
            "sustainability",
            "esg",
            "environmental, social",
            "responsibility report",
            "brsr",
            "社会责任",
            "可持续发展",
            "环境、社会及管治",
        )
    ):
        return SUSTAINABILITY_REPORT
    if any(
        w in t
        for w in (
            "annual report",
            "annual financial report",
            "annual information form",
            "integrated report",
            "年度报告",
            "年報",
            "年报",
        )
    ):
        return ANNUAL_REPORT
    return OTHER
