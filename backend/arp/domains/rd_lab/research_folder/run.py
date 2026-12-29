"""The agent as a background job of the worker: starting it, its tools, and what a folder says when the job is lost."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from arp.agent import sandbox
from arp.config import Settings
from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.core.valuation.request import CompanyFigures
from arp.domains.data_hub import public as data_hub
from arp.domains.rd_lab.research_folder.agent import CodeFailed, Stopped, Tools, work
from arp.domains.rd_lab.research_folder.contents import FilingExtract
from arp.domains.rd_lab.research_folder.filing import passages
from arp.domains.rd_lab.research_folder.folder import ResearchFolder
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.domains.rd_lab.research_folder.studies import StudySearchFailed, search_studies
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.xbrl import XbrlFactSource
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue, has_active_job, settings_patch
from arp.platform.llm.base import LLMClient

JOB = "research_folder"
INTERRUPTED = "The run was interrupted. Start it again; finished steps stay."


def start(dsn: str, folder_id: str, by: str, settings: Settings) -> ResearchFolder:
    store = ResearchFolderStore(dsn)
    store.begin_run(folder_id, by)
    try:
        enqueue(dsn, JOB, {"folder_id": folder_id, "settings": settings_patch(settings)})
    except Exception as exc:
        store.end_run(folder_id, "failed", f"Could not start: {exc}")
        raise
    return store.get(folder_id)


async def run(dsn: str, folder_id: str, tools: Tools) -> None:
    """The body of the job. Whatever stops it is written on the folder; an unexpected error also fails the job."""
    store = ResearchFolderStore(dsn)
    try:
        store.end_run(folder_id, "stopped", await work(store, folder_id, tools))
    except (Stopped, StudySearchFailed, ClientInputError) as exc:
        store.end_run(folder_id, "failed", str(exc))
    except Exception as exc:
        store.end_run(folder_id, "failed", f"{type(exc).__name__}: {exc}"[:500])
        raise


def tools_for(dsn: str, settings: Settings, model: LLMClient, checker: LLMClient, facts: XbrlFactSource, filings: EdgarDocumentSource) -> Tools:
    async def figures(company: str) -> tuple[CompanyFigures, list[str]]:
        found = await data_hub.newest_filing_figures(dsn, facts, company, date.today())
        assert found.figures is not None  # newest_filing_figures raises when there are none
        notes = [f"Figures from the 10-K for the year to {found.period_end}, as reported to the SEC."]
        notes += [f"Not stated in the filing: {', '.join(found.missing)}."] if found.missing else []
        return found.figures, [*notes, *found.notes]

    async def filing(company: str, words: list[str]) -> FilingExtract | None:
        try:
            report = await data_hub.newest_annual_report(dsn, filings, company)
        except data_hub.NoFigures:  # a person gave the figures of a company that files nothing at the SEC
            return None
        found = passages(report.text, words) if report else ""
        return FilingExtract(title=report.title[:200], url=report.url, text=found) if report and found else None

    async def run_code(code: str) -> Any:
        # The check needs no data of ARP, so its code gets no capability at all.
        answer = await sandbox.execute(code, Principal(user_id=JOB, name="Research check", role="viewer"), settings, allowed_capabilities=[])
        if answer["status"] != "done":
            raise CodeFailed(str(answer["error"] or answer["status"]))
        return answer["result"]

    return Tools(model=model, model_name=settings.llm_model, checker=checker, checker_name=settings.llm_verifier_model,
                 search=lambda searches: search_studies(settings, searches), figures=figures, filing=filing, run_code=run_code)


def gave_up(dsn: str, folder_id: str) -> None:
    ResearchFolderStore(dsn).end_run(folder_id, "failed", INTERRUPTED)


def sweep(dsn: str) -> int:
    """Folders that say `running` with no job behind them."""
    store, cutoff, ended = ResearchFolderStore(dsn), datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES), 0
    for folder in store.all():
        run_now = folder.run
        if run_now and run_now.state == "running" and run_now.started_at < cutoff and not has_active_job(dsn, JOB, "folder_id", folder.folder_id):
            gave_up(dsn, folder.folder_id)
            ended += 1
    return ended
