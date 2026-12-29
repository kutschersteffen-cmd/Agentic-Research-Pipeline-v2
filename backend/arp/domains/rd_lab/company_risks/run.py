"""The background work: collecting the risks, comparing the years of a sector, and proposing theses for one risk."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

import httpx
from sqlalchemy import select

from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db.postgres_models import CompanyThemeExposureModel
from arp.db.session import transaction
from arp.domains.data_hub import public as data_hub
from arp.domains.rd_lab.company_risks import build, tariffs, theses
from arp.domains.rd_lab.company_risks.categories import BY_KEY, LOSSES
from arp.domains.rd_lab.company_risks.contents import RiskRun, RiskScope, RisksWork, RiskTheses, RiskYears
from arp.domains.rd_lab.company_risks.mapping import Mapping
from arp.domains.rd_lab.company_risks.statements import statements
from arp.domains.rd_lab.company_risks.store import CompanyRiskStore
from arp.ingestion.edgar import SecFiling
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue, has_active_job, settings_patch
from arp.platform.llm.base import LLMClient

JOB = "company_risks"  # its param `task` says which work: `run`, `years_run` or `theses:<risk>`
INTERRUPTED = "The work was interrupted. Start it again."
_THESES = "theses:"
_A_YEAR = timedelta(days=300)  # two annual reports lie at least this far apart


class NothingToRead(ClientInputError):
    status_code = 422


class Choices(NamedTuple):
    """How many companies with a stored report each sector and each theme has."""

    sectors: dict[str, int]
    themes: dict[str, int]


class Tools(NamedTuple):
    model: Callable[[], LLMClient]  # built only for theses: collecting needs none
    model_name: str
    report_text: Callable[[SecFiling], Awaitable[str]]  # the risk section of an older report; raises httpx.HTTPError


# Starting, in the request


def start_collection(dsn: str, scope: RiskScope, by: str, settings: Settings) -> RisksWork:
    if not _in_scope(dsn, scope, _reports(dsn, texts=False)):
        raise NothingToRead("None of these companies has an annual report from the SEC in the Data Hub.")
    CompanyRiskStore(dsn).begin("run", by, scope)
    _enqueue(dsn, "run", settings, scope=scope.model_dump())
    return CompanyRiskStore(dsn).state()


def start_years(dsn: str, sector: str, by: str, settings: Settings) -> RisksWork:
    if not any(r.sector == sector for r in _reports(dsn, texts=False)):
        raise NothingToRead(f"No company in {sector} has an annual report in the Data Hub.")
    CompanyRiskStore(dsn).begin("years_run", by)
    _enqueue(dsn, "years_run", settings, sector=sector)
    return CompanyRiskStore(dsn).state()


def start_theses(dsn: str, risk: str, by: str, settings: Settings) -> RiskTheses:
    store = CompanyRiskStore(dsn)
    if not store.risk(risk).mentions:
        raise NothingToRead("No company names this risk.")
    store.begin_theses(risk, by)
    _enqueue(dsn, f"{_THESES}{risk}", settings)
    return store.theses(risk)


def _enqueue(dsn: str, task: str, settings: Settings, **params: object) -> None:
    try:
        enqueue(dsn, JOB, {"task": task, "settings": settings_patch(settings), **params})
    except Exception as exc:
        gave_up(dsn, task, f"Could not start: {exc}")
        raise


def choices(dsn: str) -> Choices:
    reports = _reports(dsn, texts=False)
    sectors: dict[str, int] = {}
    for report in reports:
        sectors[report.sector] = sectors.get(report.sector, 0) + 1
    themes: dict[str, set[str]] = {}
    known = {r.company_id for r in reports}
    with transaction(dsn) as session:
        for theme, company in session.execute(select(_EXPOSURE.taxonomy_id, _EXPOSURE.company_id).where(_EXPOSURE.verdict == "include")):
            themes.setdefault(theme, set()).add(str(company))
    return Choices(sectors, {theme: len(companies & known) for theme, companies in themes.items()})


# The body of the job, in the worker


async def run(dsn: str, params: dict, tools: Tools) -> None:
    """Whatever stops the work is written where the person looks; an unexpected error also fails the job."""
    task = params["task"]
    try:
        if task == "run":
            await asyncio.to_thread(_collect, dsn, RiskScope.model_validate(params["scope"]))
        elif task == "years_run":
            await _compare_years(dsn, params["sector"], tools)
        else:
            await _propose(dsn, task.removeprefix(_THESES), tools)
    except (ClientInputError, httpx.HTTPError) as exc:
        gave_up(dsn, task, str(exc) or type(exc).__name__)
    except Exception as exc:
        gave_up(dsn, task, f"{type(exc).__name__}: {exc}"[:500])
        raise


def _collect(dsn: str, scope: RiskScope) -> None:
    store = CompanyRiskStore(dsn)
    store.reached("run", "read")
    reports = _reports(dsn)
    said = build.read(reports)
    if not said.texts:
        raise NothingToRead("No risk section could be read.")
    store.reached("run", "sort")
    mapped = Mapping(said.texts).apply(said.texts)
    store.reached("run", "compare")
    found = build.collect(reports, said, mapped, _in_scope(dsn, scope, reports), with_losses=store.decisions().losses == "added",
                          on_tariffs=data_hub.sections_saying(dsn, tariffs.WORD))
    store.finish(scope, found)


async def _compare_years(dsn: str, sector: str, tools: Tools) -> None:
    store = CompanyRiskStore(dsn)
    store.reached("years_run", "fetch")
    reports = _reports(dsn)
    newest = [r for r in reports if r.sector == sector]
    older: dict[tuple[str, int], data_hub.ReportSection] = {}
    for done, report in enumerate(newest, start=1):
        kept = data_hub.sec_library.filings(dsn, report.sec_number)
        for back, filing in enumerate(older_reports(kept.filings if kept else [], report.url), start=1):
            older[report.company_id, back] = report._replace(url=filing.url, text=await _older_text(tools, filing))
        store.reached("years_run", f"{done} of {len(newest)}")
    store.reached("years_run", "compare")
    store.finish_years(await asyncio.to_thread(_years, reports, sector, newest, older))


async def _older_text(tools: Tools, filing: SecFiling) -> str:
    """Empty when the SEC no longer has the file: then only this company cannot be compared. Any other refusal stops the work."""
    try:
        return await tools.report_text(filing)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != httpx.codes.NOT_FOUND:
            raise
        return ""


def _years(reports: list[data_hub.ReportSection], sector: str, newest: list[data_hub.ReportSection], older: dict[tuple[str, int], data_hub.ReportSection]) -> RiskYears:
    return build.over_the_years(sector, Mapping(build.read(reports).texts), newest, older)


def older_reports(filings: list[SecFiling], newest_url: str) -> list[SecFiling]:
    """The annual reports one and two years before the newest one; `filings` stand newest first."""
    annual = [f for f in filings if f.form in data_hub.sec_library.REPORTS]
    newest = next((f for f in annual if f.url == newest_url), None)
    if newest is None:
        return []
    found, last = [], date.fromisoformat(newest.filed_at)
    for filing in annual:
        if last - (filed := date.fromisoformat(filing.filed_at)) >= _A_YEAR:
            found.append(filing)
            last = filed
    return found[:2]


async def _propose(dsn: str, risk: str, tools: Tools) -> None:
    store = CompanyRiskStore(dsn)
    category = BY_KEY.get(risk, LOSSES)
    said = theses.choose(await asyncio.to_thread(_said_about, dsn, store, risk))
    draft, _ = await tools.model().complete_structured(
        system=theses.PROPOSE, prompt=theses.prompt(category.name, category.about, said), output_model=theses.ThesesDraft)
    store.finish_theses(risk, *theses.checked(draft, said), tools.model_name)


def _said_about(dsn: str, store: CompanyRiskStore, risk: str) -> list[theses.Said]:
    """The full statements behind the headings of the collection, read again from the reports."""
    companies = store.overview().companies
    headings = {companies[m.company].company_id: m.heading for m in store.risk(risk).mentions}
    return [theses.Said(r.company_id, r.name, r.url, s.heading, s.body)
            for r in _reports(dsn) if r.company_id in headings for s in statements(r.text) if s.heading == headings[r.company_id]]


_EXPOSURE = CompanyThemeExposureModel


def _reports(dsn: str, *, texts: bool = True) -> list[data_hub.ReportSection]:
    """Companies of unknown sector are left out: they could not be compared."""
    return [r for r in data_hub.report_sections(dsn, "risk_factors" if texts else None) if r.sector]


def _in_scope(dsn: str, scope: RiskScope, reports: list[data_hub.ReportSection]) -> set[str]:
    if scope.kind == "theme":
        return {r.company_id for r in reports} & theme_companies(dsn, scope.value)
    return {r.company_id for r in reports if scope.kind == "all" or r.sector == scope.value}


def theme_companies(dsn: str, theme: str) -> set[str]:
    """The companies that belong to a theme."""
    with transaction(dsn) as session:
        return {str(c) for c in session.scalars(
            select(_EXPOSURE.company_id).where(_EXPOSURE.taxonomy_id == theme, _EXPOSURE.verdict == "include"))}


# When the job is lost


def gave_up(dsn: str, task: str, error: str = INTERRUPTED) -> None:
    store = CompanyRiskStore(dsn)
    if task.startswith(_THESES):
        store.fail_theses(task.removeprefix(_THESES), error)
    else:
        store.fail(task, error)  # type: ignore[arg-type]


def sweep(dsn: str) -> int:
    """Work that says `running` with no job behind it."""
    store = CompanyRiskStore(dsn)
    state = store.state()
    runs: dict[str, RiskRun | None] = {"run": state.run, "years_run": state.years_run}
    runs |= {f"{_THESES}{key}": kept.run for key, kept in store.all_theses().items()}
    cutoff, ended = datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES), 0
    for task, found in runs.items():
        if found and found.state == "running" and found.started_at < cutoff and not has_active_job(dsn, JOB, "task", task):
            gave_up(dsn, task)
            ended += 1
    return ended
