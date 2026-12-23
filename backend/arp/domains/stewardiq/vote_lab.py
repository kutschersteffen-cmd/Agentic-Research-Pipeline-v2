"""The SEC lab (spec stewardiq-stewardos, slice 2): fetch the newest DEF 14A filed on or before a meeting for the
meeting's company, keep it as a vote document and read its governance facts."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import date
from typing import NamedTuple

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from arp.config import Settings
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import StwCompanyModel, VoteDocumentModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_facts, vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.ingestion.edgar import EdgarDocumentSource
from arp.schemas.common import CompanyRef, DocType, SourceDocument


class _Target(NamedTuple):
    name: str
    company_uuid: str | None
    cik: str | None
    meeting_date: date | None
    stw_company_id: str | None


def _target(dsn: str, meeting_id: str) -> _Target:
    """Whose proxy statement to fetch for a meeting: the registry company's name and CIK."""
    with transaction(dsn) as s:
        meeting = vote_store._meeting(s, meeting_id)
        registry = s.get(Company, meeting.company_uuid) if meeting.company_uuid else None
        stw = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
        cik = None
        if registry:
            cik = s.scalar(select(CompanyIdentifier.value).where(
                CompanyIdentifier.company_id == registry.id, CompanyIdentifier.scheme == str(IdScheme.CIK),
                CompanyIdentifier.valid_to.is_(None)).limit(1))  # fmt: skip
        name = (registry.name if registry else stw.name if stw else meeting.issuer_name) or "the company"
        day = meeting.meeting_date.date() if meeting.meeting_date else None
        return _Target(name, str(registry.id) if registry else None, cik, day, meeting.company_id)


def filed(doc: SourceDocument) -> date | None:
    return date.fromisoformat(doc.published_at[:10]) if doc.published_at else None


def _keep(dsn: str, doc: SourceDocument, stw_company_id: str | None, form: str = "DEF 14A") -> str:
    """Store the filing as a vote document; one with the same text is reused."""
    digest = hashlib.sha256(doc.full_text.encode()).hexdigest()
    with transaction(dsn) as s:
        existing = s.scalar(select(VoteDocumentModel.document_id).where(VoteDocumentModel.sha256 == digest).limit(1))
        if existing:
            return existing
        s.execute(insert(VoteDocumentModel).values(  # two clicks at once insert the same id once
            document_id=f"vdoc_{digest[:12]}", company_id=stw_company_id, title=doc.title, form=form,
            filed_at=filed(doc), source_url=doc.source_url, sha256=digest, text=doc.full_text,
        ).on_conflict_do_nothing())  # fmt: skip
        return f"vdoc_{digest[:12]}"


async def run(dsn: str, settings: Settings, source: EdgarDocumentSource, meeting_id: str, created_by: str) -> dict:
    """The lab for one meeting; refusals are `VoteRefused` with the HTTP status the route answers."""
    target = await asyncio.to_thread(_target, dsn, meeting_id)
    if not target.cik:
        raise VoteRefused(422, f"No CIK for {target.name}")
    day = target.meeting_date
    try:
        ref = CompanyRef(company_id=target.company_uuid, name=target.name, cik=target.cik)
        fetched = await source.fetch(ref, [DocType.PROXY_DEF14A], filed_by=day.isoformat() if day else None)
    except (httpx.HTTPError, ValueError):
        raise VoteRefused(502, "EDGAR could not be reached") from None
    if not fetched:  # the source already left out every filing after the meeting
        raise VoteRefused(404, f"No DEF 14A on EDGAR for {target.name} before {day or 'the meeting'}")
    found = fetched[0]
    document_id = await asyncio.to_thread(_keep, dsn, found, target.stw_company_id)
    counts = await vote_facts.read_and_store(dsn, settings, meeting_id, document_id, created_by)
    return {"document_id": document_id, "title": found.title, "filed_at": filed(found), **counts}
