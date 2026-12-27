"""The watch as a background job, and the daily look for new filings, which reads nothing and costs nothing."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import httpx

from arp.config import Settings
from arp.domains.data_hub import public as data_hub
from arp.domains.rd_lab.research_folder import rules
from arp.domains.rd_lab.research_folder.contents import Question
from arp.domains.rd_lab.research_folder.folder import ResearchFolder, add_reading, note_filings, watch_phase
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.domains.rd_lab.research_folder.watch import Watch, WatchReport
from arp.domains.rd_lab.research_folder.watch_agent import Find, WatchTools, read_report
from arp.ingestion.edgar import EdgarDocumentSource
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue, has_active_job, settings_patch
from arp.platform.llm.base import LLMClient

logger = logging.getLogger(__name__)
JOB = "research_watch"
INTERRUPTED = "The reading was interrupted. Start it again; reports read before stay."


def start(dsn: str, folder_id: str, by: str, settings: Settings) -> ResearchFolder:
    """Looks for new reports and reads them. The first start also begins the watch."""
    store = ResearchFolderStore(dsn)
    store.start_watch(folder_id, by)
    try:
        enqueue(dsn, JOB, {"folder_id": folder_id, "settings": settings_patch(settings)})
    except Exception as exc:
        store.end_watch_run(folder_id, "failed", f"Could not start: {exc}")
        raise
    return store.get(folder_id)


async def run(dsn: str, folder_id: str, tools: WatchTools) -> None:
    """The body of the job. Each report is stored as soon as it is read."""
    store = ResearchFolderStore(dsn)
    try:
        watch = await _look(store, folder_id, tools.find)
        folder = store.get(folder_id)
        words = rules.read(folder, "question", Question).filing_words
        for report in watch.unread:
            read = await read_report(report, watch.items, words, tools)
            store.edit_watch(folder_id, lambda w, read=read: add_reading(w, read))
        store.end_watch_run(folder_id, "stopped", f"{len(watch.unread) or 'No'} new report{'' if len(watch.unread) == 1 else 's'} read.")
    except httpx.HTTPError as exc:
        store.end_watch_run(folder_id, "failed", f"The SEC did not give a report: {exc}"[:500])
    except Exception as exc:
        store.end_watch_run(folder_id, "failed", f"{type(exc).__name__}: {exc}"[:500])
        raise


async def _look(store: ResearchFolderStore, folder_id: str, find: Find) -> Watch:
    watch = store.get(folder_id).watch
    assert watch is not None  # the callers look only into watched folders
    found: list[WatchReport] = []
    without = []
    for company in dict.fromkeys(i.company for i in watch.items):
        try:
            found += await find(company, watch.since)
        except data_hub.NoFigures as exc:
            without.append(str(exc))
    found.sort(key=lambda r: (r.filed_at, r.accession))
    changed = store.edit_watch(folder_id, lambda w: note_filings(w, found, without)).watch
    assert changed is not None
    return changed


async def look_for_reports(dsn: str, filings: EdgarDocumentSource) -> None:
    """The daily look over every folder whose watch goes on."""
    store, find = ResearchFolderStore(dsn), _finder(dsn, filings)
    for folder in store.all():
        if watch_phase(folder) in ("holds", "unread", "decide", "failed"):
            try:
                await _look(store, folder.folder_id, find)
            except httpx.HTTPError as exc:
                logger.warning("no filing list for %s: %s", folder.folder_id, exc)


def _finder(dsn: str, filings: EdgarDocumentSource) -> Find:
    async def find(company: str, since: datetime) -> list[WatchReport]:
        return [WatchReport(accession=f.accession, company=company, form=f.form, period_end=f.report_date, filed_at=f.filed_at, url=f.url)
                for f in await data_hub.reports_since(dsn, filings, company, since.date())]

    return find


def tools_for(dsn: str, settings: Settings, model: LLMClient, filings: EdgarDocumentSource) -> WatchTools:
    return WatchTools(model=model, model_name=settings.llm_model, find=_finder(dsn, filings), text=lambda url: data_hub.report_text(filings, url))


def gave_up(dsn: str, folder_id: str) -> None:
    ResearchFolderStore(dsn).end_watch_run(folder_id, "failed", INTERRUPTED)


def sweep(dsn: str) -> int:
    """Readings that say `running` with no job behind them."""
    store, cutoff, ended = ResearchFolderStore(dsn), datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES), 0
    for folder in store.all():
        if watch_phase(folder) != "running" or folder.watch is None or folder.watch.run is None:
            continue
        if folder.watch.run.started_at < cutoff and not has_active_job(dsn, JOB, "folder_id", folder.folder_id):
            gave_up(dsn, folder.folder_id)
            ended += 1
    return ended
