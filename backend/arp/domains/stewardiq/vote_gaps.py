"""Finding missing facts (spec voting-rules-engine, slice 4): for a meeting, fetch the other filings its missing facts may be
in (the 10-K and the DEF 14A, filed on or before the meeting), read only those fields, store the grounded facts, log what each
key gave and evaluate the meeting again. The 8-K with item 5.07 is not fetched yet: a key that lists it is never `not_found`."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import date

import httpx
from sqlalchemy import select

from arp.config import Settings
from arp.db.postgres_models import VoteItemModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_facts, vote_lab, vote_season, vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.ingestion.edgar import EdgarDocumentSource
from arp.schemas.common import CompanyRef, DocType
from arp.stewardship import voting, voting_gaps, voting_rules
from arp.stewardship.config_store import PolicyStore

logger = logging.getLogger(__name__)

POLICY = "voting_guidelines"
FORMS = {"DEF 14A": DocType.PROXY_DEF14A, "10-K": DocType.ANNUAL_REPORT_10K}  # the filings a search reads
NO_RULES = "The active guidelines have no rules"
NO_EDGAR = "EDGAR could not be reached"
NO_MODEL = "The model could not be reached"


@dataclass
class _Filing:
    """What a search got of one form: the stored document, or why there is none."""

    document_id: str | None = None
    title: str | None = None
    filed_at: date | None = None
    exists: bool = False  # False: no such filing before the meeting (counts as read)
    error: str | None = None  # the fetch or the read of it failed
    read: dict = field(default_factory=dict)


def _active(dsn: str) -> tuple[dict, int]:
    policies = PolicyStore(dsn)
    version = policies.active_version(POLICY)
    return policies.content(POLICY, version), version


def check_request(dsn: str, meeting_id: str) -> None:
    """Refuse a search the meeting cannot have: NotFound, or VoteRefused 409 (no rules, frozen) and 422 (no CIK)."""
    with transaction(dsn) as s:
        vote_store._meeting(s, meeting_id)
        frozen = vote_store.latest_freeze(s, meeting_id)
        frozen_row = vote_store._row(frozen) if frozen else None
    if "rules" not in _active(dsn)[0]:
        raise VoteRefused(409, NO_RULES)
    vote_season.require_unfrozen(frozen_row)
    target = vote_lab._target(dsn, meeting_id)
    if not target.cik:
        raise VoteRefused(422, f"No CIK for {target.name}")


def wanted(dsn: str, meeting_id: str) -> list[tuple[str, str | None]]:
    """(fact key, director) of every missing or undisclosed fact of the meeting under the active guidelines that a filing can
    hold; the order of the items."""
    content, _ = _active(dsn)
    asked: dict[tuple[str, str | None], None] = {}
    with transaction(dsn) as s:
        meeting = vote_store._meeting(s, meeting_id)
        facts, context = vote_store._facts(s, meeting_id), vote_store.meeting_context(s, meeting)
        for item in s.scalars(
            select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id).order_by(VoteItemModel.item_id)
        ):
            for key, director in voting_rules.missing_facts(content, vote_store.item_text(item), facts, context):
                if set(voting.CATALOGUE[key]["sources"]) & {"DEF 14A", "10-K", "8-K"}:
                    asked[(key, director)] = None
    return list(asked)


def _forms(key: str) -> list[str]:
    return [f for f in voting.CATALOGUE[key]["sources"] if f in ("DEF 14A", "10-K", "8-K")]


async def _fetch(dsn: str, source: EdgarDocumentSource, target: vote_lab._Target, form: str) -> _Filing:
    ref = CompanyRef(company_id=target.company_uuid, name=target.name, cik=target.cik)
    day = target.meeting_date
    try:
        fetched = await source.fetch(ref, [FORMS[form]], filed_by=day.isoformat() if day else None)
    except (httpx.HTTPError, ValueError):
        return _Filing(error=NO_EDGAR)
    found = next((d for d in fetched if day is None or (vote_lab.filed(d) or day) <= day), None)  # none of them after the meeting
    if found is None:
        return _Filing()
    document_id = await asyncio.to_thread(vote_lab._keep, dsn, found, target.stw_company_id, form)
    return _Filing(document_id, found.title, vote_lab.filed(found), exists=True)


async def _read(
    dsn: str, settings: Settings, meeting_id: str, name: str, form: str, filing: _Filing, asked: list, actor: str
) -> None:
    """Read the asked fields of one filing and keep the facts; a failure is `filing.error`."""
    fields = vote_facts.field_ids([p for p in asked if form in _forms(p[0])], form)
    if not fields:
        return
    document = await asyncio.to_thread(_text, dsn, filing.document_id)
    try:
        filing.read = await vote_facts.read_document(document["text"], document["title"], name, settings, form, fields)
    except Exception as exc:  # noqa: BLE001 - a missing key, a gateway error or a bad answer all end the same way
        logger.warning("Reading %s failed: %s: %s", filing.document_id, type(exc).__name__, exc)
        filing.error = NO_MODEL
        return

    def save() -> None:
        with transaction(dsn) as s:
            vote_facts.store_facts(s, meeting_id, filing.document_id, filing.read, actor)

    await asyncio.to_thread(save)


def _text(dsn: str, document_id: str | None) -> dict:
    with transaction(dsn) as s:
        return vote_store.get_document(s, document_id)


def _result(key: str, director: str | None, filings: dict[str, _Filing], got: set[tuple[str, str]]) -> dict:
    """What a search gave for one key: `found`, `not_found` (every source read, none holds it), else `error`."""
    forms = _forms(key)
    used = [filings[f] for f in forms if f in filings]
    titles = [f.title for f in used if f.title]
    if (key, (director or "").casefold()) in got:
        status = "found"
    elif len(used) == len(forms) and not any(f.error for f in used):
        status = "not_found"
    else:
        status = "error"
    return {"fact_key": key, "director": director, "status": status, "documents": titles}


def _got(dsn: str, meeting_id: str) -> set[tuple[str, str]]:
    with transaction(dsn) as s:
        return {(f["fact_key"], (f["director_name"] or "").casefold()) for f in vote_store._facts(s, meeting_id) if f["grounded"]}


async def run_job(dsn: str, settings: Settings, source: EdgarDocumentSource, meeting_id: str, actor: str, role: str) -> None:
    """The search of `meeting_id`: its log ends `done` (also when nothing was found) or `failed` with the reason."""
    voting_gaps.start(dsn, meeting_id)
    target = await asyncio.to_thread(vote_lab._target, dsn, meeting_id)
    asked = await asyncio.to_thread(wanted, dsn, meeting_id)
    if not asked:
        voting_gaps.finish(dsn, meeting_id)
        return
    forms = [f for f in FORMS if any(f in _forms(k) for k, _ in asked)]
    filings = {form: await _fetch(dsn, source, target, form) for form in forms}
    if not any(f.exists for f in filings.values()):
        error = next(
            (f.error for f in filings.values() if f.error),
            f"No filing of {target.name} before {target.meeting_date or 'the meeting'}",
        )
        voting_gaps.fail(dsn, meeting_id, error)
        return
    for form, filing in filings.items():
        if filing.exists:
            await _read(dsn, settings, meeting_id, target.name, form, filing, asked, actor)
    read = [f for f in filings.values() if f.exists]
    if all(f.error == NO_MODEL for f in read):
        voting_gaps.fail(dsn, meeting_id, NO_MODEL)
        return
    got = await asyncio.to_thread(_got, dsn, meeting_id)
    results = {voting_gaps.slot(k, d): _result(k, d, filings, got) for k, d in asked}
    documents = [{"form": form, "document_id": f.document_id, "title": f.title, "filed_at": f.filed_at.isoformat() if f.filed_at else None}
                 for form, f in filings.items() if f.exists]  # fmt: skip
    voting_gaps.record(dsn, meeting_id, results, documents)
    await asyncio.to_thread(_evaluate, dsn, meeting_id, actor, role)
    voting_gaps.finish(dsn, meeting_id)


def _evaluate(dsn: str, meeting_id: str, actor: str, role: str) -> None:
    """Evaluate the meeting under the active guidelines as the user who started the search; a freeze in the meantime stops it."""
    content, version = _active(dsn)
    try:
        with transaction(dsn) as s:
            vote_store.evaluate_meeting(s, meeting_id, content, version, actor, role)
    except VoteRefused as exc:
        logger.warning("Meeting %s not evaluated after the search: %s", meeting_id, exc.message)
