"""Loading the filings of a meeting (spec proxy-desk-rules-builder, slice 3): the job `vote_filings` stores the DEF 14A and the 10-K, reads
the figures, lists the filings after the proxy statement, reads the facts with the model and evaluates the meeting. Its log, kept in
`vote_filings` per meeting, has one status per step; a step that failed does not stop the next ones, and a later load runs only the
steps that are not `done`."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta

import httpx
from sqlalchemy import select

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import VoteDocumentModel, VoteGovernanceFactModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_facts, vote_figures, vote_gaps, vote_lab, vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.xbrl import XbrlFactSource
from arp.ingestion.xbrl_models import fiscal_year_of

logger = logging.getLogger(__name__)

LOG, LATER = "vote_filings", "vote_later_filings"
STEPS = ("documents", "figures", "later_filings", "facts", "evaluate")
ACTIVE = ("queued", "running")
NO_MODEL = "The model could not be reached"
PROXY_LEAD_DAYS = 120  # a proxy statement is filed about this long before its meeting
LATER_FORMS = ("DEFA14A", "PX14A6G", "8-K")


class AlreadyRunning(Exception):
    """A load of this meeting is queued or running."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def log_of(dsn: str, meeting_id: str) -> dict | None:
    return JsonDocumentRepo(dsn, LOG).get(meeting_id)


def logs(dsn: str) -> list[dict]:
    return [doc for _, doc in JsonDocumentRepo(dsn, LOG).list_items()]


def empty(meeting_id: str) -> dict:
    return {"meeting_id": meeting_id, "status": "queued", "steps": {s: {"status": "pending", "message": None, "at": None} for s in STEPS}, "documents": [], "quarter": None,
            "started_by": None, "queued_at": None, "finished_at": None, "error": None, "history": []}  # fmt: skip


# --- Which meeting, and whether it is loaded ---------------------------------------------------------------------


async def find_meeting(dsn: str, source: EdgarDocumentSource, ticker: str) -> str | None:
    """The newest stored meeting with items of the company with this ticker: our own copy (`vds`) when two sources hold it, else the filed one."""
    cik = await source.resolve_cik(ticker)

    def look() -> str | None:
        with transaction(dsn) as s:
            by = [(IdScheme.TICKER, ticker.upper()), *([(IdScheme.CIK, cik.lstrip("0"))] if cik else [])]
            ids = [i for scheme, value in by for i in s.scalars(select(CompanyIdentifier.company_id).where(CompanyIdentifier.scheme == str(scheme), CompanyIdentifier.value.in_([value, value.zfill(10)])))]
            if not ids or not (companies := [c for c in ids if s.get(Company, c)]):
                return None
            has_items = select(VoteItemModel.meeting_id).distinct()
            q = select(VoteMeetingModel).where(VoteMeetingModel.company_uuid.in_(companies), VoteMeetingModel.meeting_id.in_(has_items))
            meetings = list(s.scalars(q.order_by(VoteMeetingModel.meeting_date.desc().nulls_last(), VoteMeetingModel.meeting_id)))
            if not meetings:
                return None
            day = meetings[0].meeting_date
            same = [m for m in meetings if m.meeting_date == day]
            return next((m for m in same if m.source == "vds"), same[0]).meeting_id

    return await asyncio.to_thread(look)


def is_loaded(dsn: str, meeting_id: str) -> bool:
    """Every step of its log is `done`; without a log, facts read from a filing (or the demo's) count."""
    doc = log_of(dsn, meeting_id)
    if doc is not None:
        return all(doc["steps"][s]["status"] == "done" for s in STEPS)
    with transaction(dsn) as s:
        return s.scalar(select(VoteGovernanceFactModel.fact_id).where(VoteGovernanceFactModel.meeting_id == meeting_id, VoteGovernanceFactModel.source.in_(("extraction", "demo"))).limit(1)) is not None


def queue(dsn: str, meeting_id: str, actor: str) -> None:
    """A `queued` load of the meeting that keeps the steps that are `done`; AlreadyRunning when one is going."""

    def update(doc: dict | None) -> dict:
        if doc is not None and doc["status"] in ACTIVE:
            raise AlreadyRunning
        old = doc or empty(meeting_id)
        return {**old, "status": "queued", "started_by": actor, "queued_at": _now(), "finished_at": None, "error": None,
                "history": [*old["history"], {"action": "loading started", "by": actor, "at": _now()}]}  # fmt: skip

    JsonDocumentRepo(dsn, LOG).update(meeting_id, update)


def _patch(dsn: str, meeting_id: str, change) -> None:
    JsonDocumentRepo(dsn, LOG).update(meeting_id, lambda doc: change(doc or empty(meeting_id)))


def _step(dsn: str, meeting_id: str, name: str, status: str, message: str | None = None, **more) -> None:
    _patch(dsn, meeting_id, lambda d: {**d, **more, "steps": {**d["steps"], name: {"status": status, "message": message, "at": _now()}}})


def fail(dsn: str, meeting_id: str, error: str) -> None:
    _patch(dsn, meeting_id, lambda d: {**d, "status": "failed", "error": error, "finished_at": _now()} if d["status"] in ACTIVE else d)


# --- The job -----------------------------------------------------------------------------------------------------


async def run_job(dsn: str, settings: Settings, source: EdgarDocumentSource, xbrl: XbrlFactSource, meeting_id: str, actor: str, role: str) -> None:
    """Run the steps that are not `done`; step 5 also when an earlier one ran. The load is `failed` only when no DEF 14A was stored."""
    _patch(dsn, meeting_id, lambda d: {**d, "status": "running"})
    done = {name: s["status"] == "done" for name, s in (log_of(dsn, meeting_id) or empty(meeting_id))["steps"].items()}
    ran = False
    target = await asyncio.to_thread(vote_lab._target, dsn, meeting_id)
    for name, step in (("documents", _documents), ("figures", _figures), ("later_filings", _later), ("facts", _facts)):
        if done[name]:
            continue
        ran = True
        try:
            message = await step(dsn, settings, source, xbrl, target, meeting_id, actor)
            _step(dsn, meeting_id, name, "done", message)
        except Exception as exc:  # noqa: BLE001 - a step that fails is logged and the next ones still run
            logger.warning("Loading %s: step %s failed: %s: %s", meeting_id, name, type(exc).__name__, exc)
            _step(dsn, meeting_id, name, "failed", _message(exc))
    if ran or not done["evaluate"]:
        try:
            await asyncio.to_thread(vote_gaps._evaluate, dsn, meeting_id, actor, role)
            _step(dsn, meeting_id, "evaluate", "done")
        except Exception as exc:  # noqa: BLE001
            _step(dsn, meeting_id, "evaluate", "failed", _message(exc))
    stored = any(d["form"] == "DEF 14A" for d in (log_of(dsn, meeting_id) or {}).get("documents", []))
    _patch(dsn, meeting_id, lambda d: {**d, "status": "done" if stored else "failed", "error": None if stored else d["steps"]["documents"]["message"], "finished_at": _now()})


def _message(exc: Exception) -> str:
    if isinstance(exc, VoteRefused):
        return exc.message
    return vote_gaps.edgar_error(exc) if isinstance(exc, httpx.HTTPError) else f"{type(exc).__name__}: {exc}"


def _stored_documents(dsn: str, meeting_id: str) -> dict[str, dict]:
    return {d["form"]: d for d in (log_of(dsn, meeting_id) or {}).get("documents", [])}


async def _documents(dsn, settings, source, xbrl, target, meeting_id, actor) -> str | None:  # noqa: ANN001
    """Store the DEF 14A and the 10-K of the meeting and list the newest 10-Q filed on or before the meeting day."""
    filings = {form: await vote_gaps._fetch(dsn, source, target, form) for form in ("DEF 14A", "10-K")}
    documents = [{"form": f, "document_id": x.document_id, "title": x.title, "filed_at": x.filed_at.isoformat() if x.filed_at else None} for f, x in filings.items() if x.exists]
    quarter, listed = None, not target.cik
    if target.cik:
        try:
            day = target.meeting_date.isoformat() if target.meeting_date else "9999-12-31"
            quarter, listed = next((q for q in await source.list_filings(target.cik, ("10-Q",)) if q["filed_at"] <= day), None), True
        except httpx.HTTPError:
            pass

    def merge(d: dict) -> dict:
        """What this run found replaces the stored form; a form or a quarter it could not get stays as it was stored."""
        found = {x["form"] for x in documents}
        kept = [x for x in d["documents"] if x["form"] not in found]
        return {**d, "documents": [*documents, *kept], "quarter": quarter if listed else d["quarter"]}

    _patch(dsn, meeting_id, merge)
    missing = [x.error for x in filings.values() if not x.exists]
    if missing:
        raise VoteRefused(502 if vote_gaps.NO_EDGAR in missing else 404, "; ".join(dict.fromkeys(m for m in missing if m)))
    return None


async def _figures(dsn, settings, source, xbrl, target, meeting_id, actor) -> str | None:  # noqa: ANN001
    docs = _stored_documents(dsn, meeting_id)
    if "DEF 14A" not in docs:
        raise VoteRefused(404, "No DEF 14A is stored")
    url = await asyncio.to_thread(_url, dsn, docs["DEF 14A"]["document_id"])
    series = vote_figures.series_of(await source.fetch_html(url)) if url else []
    quarter = (log_of(dsn, meeting_id) or {}).get("quarter")
    facts_json = await xbrl.fetch_company_facts(target.cik) if target.cik else None
    period = _period_year(docs.get("10-K")) or (series[-1]["year"] if series else None)
    figures = {**vote_figures.financials(facts_json, period, quarter["report_date"] if quarter else None), "series": series,
               "documents": {"series": docs["DEF 14A"]["document_id"], "financials": "SEC company facts"}}  # fmt: skip
    await asyncio.to_thread(_store_figures, dsn, meeting_id, figures, series, docs["DEF 14A"]["document_id"], actor)
    return None


def _url(dsn: str, document_id: str) -> str | None:
    with transaction(dsn) as s:
        doc = s.get(VoteDocumentModel, document_id)
        return doc.source_url if doc else None


def _store_figures(dsn: str, meeting_id: str, figures: dict, series: list[dict], document_id: str, actor: str) -> None:
    vote_figures.store(dsn, meeting_id, figures, actor)
    with transaction(dsn) as s:
        vote_figures.store_facts(s, meeting_id, series, document_id)


def _period_year(document: dict | None) -> int | None:
    """The fiscal year a 10-K covers, from the period named in its title; the year before its filing when there is none."""
    if not document:
        return None
    title = document.get("title") or ""
    if "(period " in title:
        return fiscal_year_of(title.split("(period ")[1][:10])
    return int(document["filed_at"][:4]) - 1 if document.get("filed_at") else None


async def _later(dsn, settings, source, xbrl, target, meeting_id, actor) -> str | None:  # noqa: ANN001
    await fetch_later(dsn, source, meeting_id, actor)
    return None


async def _facts(dsn, settings, source, xbrl, target, meeting_id, actor) -> str | None:  # noqa: ANN001
    docs = _stored_documents(dsn, meeting_id)
    if "DEF 14A" not in docs:
        raise VoteRefused(404, "No DEF 14A is stored")
    try:
        await vote_facts.read_and_store(dsn, settings, meeting_id, docs["DEF 14A"]["document_id"], actor)
    except Exception as exc:  # noqa: BLE001 - a missing key, a gateway error or a bad answer all end the same way
        logger.warning("Reading the facts of %s failed: %s: %s", meeting_id, type(exc).__name__, exc)
        raise VoteRefused(502, NO_MODEL) from None
    return None


# --- Filings after the proxy statement ---------------------------------------------------------------------------


def later_of(dsn: str, meeting_id: str) -> list[dict]:
    doc = JsonDocumentRepo(dsn, LATER).get(meeting_id)
    return doc["filings"] if doc else []


async def fetch_later(dsn: str, source: EdgarDocumentSource, meeting_id: str, actor: str) -> list[dict]:
    """The DEFA14A, PX14A6G and 8-K (item 5.02) filings filed after the proxy statement and not after the meeting day, fetched anew; checks are kept.
    502 `EDGAR could not be reached` leaves the stored list as it is."""
    target = await asyncio.to_thread(vote_lab._target, dsn, meeting_id)
    if not target.cik:
        raise VoteRefused(422, f"No CIK for {target.name}")
    proxy = (_stored_documents(dsn, meeting_id).get("DEF 14A") or {}).get("filed_at") or await asyncio.to_thread(_proxy_date, dsn, meeting_id)
    try:
        rows = await source.list_filings(target.cik, LATER_FORMS)
    except (httpx.HTTPError, ValueError) as exc:
        raise VoteRefused(502, vote_gaps.edgar_error(exc)) from None
    day = target.meeting_date.isoformat() if target.meeting_date else "9999-12-31"
    if not proxy and target.meeting_date:  # no proxy date known: only the months before the meeting
        proxy = (target.meeting_date - timedelta(days=PROXY_LEAD_DAYS)).isoformat()
    keep = [r for r in rows if (not proxy or r["filed_at"] > proxy) and r["filed_at"] <= day and (r["form"] != "8-K" or "5.02" in r["items"].split(","))]
    at = _now()

    def update(doc: dict | None) -> dict:
        checks = {f["accession"]: f for f in (doc or {}).get("filings", [])}
        filings = [{"accession": r["accession"], "form": r["form"], "filed_at": r["filed_at"], "items": r["items"], "url": r["url"],
                    **{k: (checks.get(r["accession"]) or {}).get(k) for k in ("checked", "checked_by", "checked_at")}} for r in keep]  # fmt: skip
        filings = [{**f, "checked": bool(f["checked"])} for f in filings]
        return {"filings": filings, "history": [*(doc or {}).get("history", []), {"action": "fetched", "by": actor, "at": at, "count": len(filings)}]}

    return JsonDocumentRepo(dsn, LATER).update(meeting_id, update)["filings"]


def _proxy_date(dsn: str, meeting_id: str) -> str | None:
    """The filing date of the proxy statement the meeting's facts were read from, when the log has none."""
    with transaction(dsn) as s:
        named = select(VoteGovernanceFactModel.document_id).where(VoteGovernanceFactModel.meeting_id == meeting_id)
        found = s.scalar(select(VoteDocumentModel.filed_at).where(VoteDocumentModel.document_id.in_(named), VoteDocumentModel.form == "DEF 14A").order_by(VoteDocumentModel.filed_at.desc().nulls_last()).limit(1))
        return found.isoformat() if isinstance(found, date) else None


def check_later(dsn: str, meeting_id: str, accession: str, checked: bool, actor: str) -> list[dict]:
    """Mark a later filing as read, or take it back; who and when stay."""
    at, hit = _now(), []

    def update(doc: dict | None) -> dict:
        filings = []
        for f in (doc or {}).get("filings", []):
            if f["accession"] == accession:
                hit.append(True)
                f = {**f, "checked": checked, "checked_by": actor if checked else None, "checked_at": at if checked else None}
            filings.append(f)
        return {"filings": filings, "history": [*(doc or {}).get("history", []), *([{"action": "checked" if checked else "unchecked", "accession": accession, "by": actor, "at": at}] if hit else [])]}

    out = JsonDocumentRepo(dsn, LATER).update(meeting_id, update)
    if not hit:
        raise vote_store.NotFound(f"Unknown filing {accession}")
    return out["filings"]
