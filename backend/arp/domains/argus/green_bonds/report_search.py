"""Looks on the web for reports on green bonds that ARP does not have yet. Only the name of an issuer leaves ARP, never what a
portfolio holds. A find is a hint for a person: nothing is loaded, and no figure comes from it by itself."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.core.web_search import SearchResult, WebSearchClient
from arp.db.green_bond_models import BondList, ImpactDocument, ImpactFigure, ImpactPool, ImpactPoolBond, ImpactReportFind
from arp.db.models import Company
from arp.db.postgres_models import HoldingModel, Job
from arp.db.session import transaction
from arp.domains.argus.projects.sources import bond_issuers
from arp.domains.argus.projects.store import NotFound
from arp.platform.interval_scheduler import ConfigStore, IntervalScheduler

logger = logging.getLogger(__name__)

JOB = "green_bond_report_search"
SEARCH_RESULTS = 5
PAUSE_S = 3.0  # between two questions to the search engine
FAILURES_IN_A_ROW = 3  # then the engine refuses us, and going on would only make it worse
NEW_REPORT_AFTER_MONTHS = 11  # issuers report once a year
ABOUT_GREEN_BONDS = re.compile(r"green[ _-]*(bond|financ|fund)|sustainab\w*[ _-]*(bond|financ)|allocation|obligations? vertes?|bonos? verdes?", re.I)
REPORTS = re.compile(r"report|bericht|rapport|informe|allocation|impact", re.I)
LEGAL_FORM = re.compile(r"\b(ag|se|sa|s\.a\.|plc|nv|n\.v\.|bv|b\.v\.|inc\.?|corp\.?|ltd\.?|asa|a/s|oyj|spa|s\.p\.a\.|gmbh|llc|saca|kgaa)(?=\W|$)", re.I)
Decision = Literal["useful", "dismissed"]


class IssuerToSearch(BaseModel):
    company_id: uuid.UUID
    name: str


class SearchOutcome(BaseModel):
    searched: int = 0
    found: int = Field(default=0, description="Finds ARP did not have yet.")
    stopped: bool = Field(default=False, description="The search engine refused several questions in a row, so the rest waits for the next search.")


class Find(BaseModel):
    find_id: int
    issuer: str
    title: str
    url: str
    state: Literal["new", "useful", "dismissed"]
    found_at: datetime
    decided_by: str | None


class LastSearch(BaseModel):
    """The newest search a person asked for."""

    state: Literal["queued", "running", "done", "failed", "cancelled"]
    asked_at: datetime


class Finds(BaseModel):
    finds: list[Find]
    last_search: LastSearch | None = None


def issuers_to_search(session: Session, today: datetime) -> list[IssuerToSearch]:
    """The issuers of the newest list of each portfolio with a bond that no report covers, or whose newest report is almost a year old."""
    newest = select(BondList.portfolio_id, BondList.as_of_date).distinct(BondList.portfolio_id).order_by(BondList.portfolio_id, BondList.as_of_date.desc()).subquery()
    held = set(session.scalars(select(HoldingModel.security_id).join(
        newest, (newest.c.portfolio_id == HoldingModel.portfolio_id) & (newest.c.as_of_date == HoldingModel.as_of_date)).where(HoldingModel.kind == "portfolio")))
    issuers = bond_issuers(session, list(held))
    covered = set(session.scalars(select(ImpactPoolBond.security_id).join(ImpactPool, ImpactPool.pool_id == ImpactPoolBond.pool_id).where(
        ImpactPoolBond.relation == "covers", ImpactPool.report_state == "read", ImpactPoolBond.security_id.in_(held))))
    recent = _months_before(today, NEW_REPORT_AFTER_MONTHS)
    fresh = set(session.scalars(select(ImpactPool.company_id).join(ImpactFigure, ImpactFigure.pool_id == ImpactPool.pool_id).join(
        ImpactDocument, ImpactDocument.document == ImpactFigure.document).where(ImpactDocument.kind.in_(("report", "annual_report")), ImpactDocument.dated >= recent)))
    wanted = {issuers[s] for s in held if s in issuers and (s not in covered or issuers[s] not in fresh)}
    rows = session.execute(select(Company.id, Company.name).where(Company.id.in_(wanted)).order_by(Company.name))
    return [IssuerToSearch(company_id=company_id, name=name) for company_id, name in rows]


def _months_before(today: datetime, months: int) -> str:
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    return f"{year}-{month + 1:02}"


def question(name: str, year: int) -> str:
    short = re.sub(r"\s+", " ", LEGAL_FORM.sub("", name.replace('"', ""))).strip(" ,.")
    return f'"{short or name}" green bond allocation impact report {year}'


def fits(result: SearchResult) -> bool:
    """A PDF or page whose title or address speaks of a report on green bonds."""
    text = f"{result.title} {result.url}"
    return result.url.startswith(("https://", "http://")) and bool(ABOUT_GREEN_BONDS.search(text) and REPORTS.search(text))


async def search_reports(client: WebSearchClient, *, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> SearchOutcome:
    today = datetime.now(UTC)
    with transaction() as session:
        issuers = issuers_to_search(session, today)
    outcome, failures = SearchOutcome(), 0
    for issuer in issuers:
        if outcome.searched or failures:
            await sleep(PAUSE_S)
        try:
            results = await client.search(question(issuer.name, today.year), max_results=SEARCH_RESULTS)
        except Exception as error:  # noqa: BLE001 - a refusal for one issuer must not end the search for the others
            logger.info("The report search failed for one issuer: %s", error)
            failures += 1
            if failures == FAILURES_IN_A_ROW:
                outcome.stopped = True
                break
            continue
        failures = 0
        outcome.searched += 1
        with transaction() as session:
            outcome.found += _store(session, issuer.company_id, [r for r in results if fits(r)])
    return outcome


def _store(session: Session, company_id: uuid.UUID, results: list[SearchResult]) -> int:
    known = {_address(u) for u in session.scalars(select(ImpactFigure.document_url).join(ImpactPool, ImpactPool.pool_id == ImpactFigure.pool_id).where(
        ImpactPool.company_id == company_id, ImpactFigure.document_url.is_not(None)).distinct())}
    new = {_address(r.url): r.title for r in results if _address(r.url) not in known}
    return sum(session.scalar(insert(ImpactReportFind).values(company_id=company_id, url=url, title=title or url).on_conflict_do_nothing(
        constraint="uq_impact_report_finds_company_url").returning(ImpactReportFind.find_id)) is not None for url, title in new.items())


def _address(url: str) -> str:
    return url.split("#")[0]


def finds(session: Session) -> Finds:
    rows = session.execute(select(ImpactReportFind, Company.name).join(Company, Company.id == ImpactReportFind.company_id).order_by(
        (ImpactReportFind.state == "new").desc(), Company.name, ImpactReportFind.find_id))
    job = session.scalar(select(Job).where(Job.kind == JOB).order_by(Job.id.desc()).limit(1))
    return Finds(last_search=LastSearch(state=job.status, asked_at=job.created_at) if job else None, finds=[Find(find_id=f.find_id, issuer=name, title=f.title, url=f.url, state=f.state, found_at=f.found_at, decided_by=f.decided_by) for f, name in rows])


def decide(session: Session, find_id: int, decision: Decision, by: str) -> None:
    row = session.get(ImpactReportFind, find_id)
    if row is None:
        raise NotFound("ARP has no such find.")
    row.state, row.decided_by, row.decided_at = decision, by, datetime.now(UTC)


class SearchSchedule(BaseModel):
    enabled: bool = False
    interval_hours: int = Field(default=7 * 24, ge=24)


class ReportSearchScheduler(IntervalScheduler):
    """Searches once a week, in the worker. Off until a person turns it on."""

    config_cls = SearchSchedule
    job_id = "green-bond-report-search-schedule"

    def __init__(self, state_dir: Path, client: WebSearchClient, *, config_store: ConfigStore, poll_seconds: float = 60) -> None:
        super().__init__(state_dir, config_store, poll_seconds)
        self._client = client

    def _default_config(self) -> SearchSchedule:
        return SearchSchedule()

    async def _run(self, config: SearchSchedule) -> None:
        await search_reports(self._client)
