"""Step 4, Companies: which companies a run checks, whether a filing is there, and how far the run is."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on

from arp.db.companies import normalise_identifier
from arp.db.company_universe import ANNUAL_DOC_TYPES
from arp.db.models import CompanyIdentifier, Document, IdScheme
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, NotRead, without_report
from arp.domains.rd_lab.theme_builder.store import CompanyScope
from arp.domains.rd_lab.universe_companies import country_region
from arp.schemas.common import CompanyRef, DocType, JobStatus, RunManifest
from arp.storage.document_store import files_on_disk

Action = Literal["read", "has_result", "missing"]
RowStatus = Literal["done", "unclear", "belongs", "left_out", "no_report", "failed", "waiting", "stopped"]


class Filing(BaseModel):
    title: str
    added_at: datetime | None = None


class CompanyRow(BaseModel):
    company_id: str
    name: str
    region: str | None
    sector: str | None
    filing: str | None  # what is there or where the run gets it; None: nothing
    action: Action
    new_filing: bool = False  # it came in after the company was rated


class ThemeCompanies(BaseModel):
    scope: CompanyScope
    total: int  # in the chosen index or portfolio
    regions: list[str]
    sectors: list[str]
    rows: list[CompanyRow]


class RunRow(BaseModel):
    company_id: str
    name: str
    status: RowStatus
    rating: str | None = None
    confidence: float | None = None
    not_read: NotRead | None = None
    error: str | None = None


class RunView(BaseModel):
    run_id: str
    state: Literal["running", "stopping", "stopped", "failed", "finished"]
    error: str | None
    rows: list[RunRow]
    earlier: list[RunRow]  # companies of earlier runs that need or had a decision; empty while a run goes
    has_results: bool  # this run or an earlier one rated a company
    company_reading: bool  # the run also read revenue share, risks and opportunities; false for a run from before that


_MODEL_REFUSAL = re.compile(r"[45]\d\d [\w ]+\. \{")


def latest_filings(company_ids: list[str]) -> dict[str, Filing]:
    """The newest stored report of each company that has one, by the company id its files are kept under: its annual report
    before any other document. `added_at` is when its last report came in. Proxy statements say nothing about a theme."""
    wanted = {normalise_identifier(IdScheme.UNIVERSE, c): c for c in company_ids}
    value, seen = CompanyIdentifier.value, Document.first_seen_at
    with transaction() as session:
        rows = session.execute(
            select(value, Document.title, func.max(seen).over(partition_by=value))
            .join(Document, Document.company_id == CompanyIdentifier.company_id)
            .where(CompanyIdentifier.scheme == str(IdScheme.UNIVERSE), CompanyIdentifier.valid_to.is_(None),
                   value.in_(list(wanted)), Document.doc_type != str(DocType.PROXY_DEF14A))
            .ext(distinct_on(value)).order_by(value, Document.doc_type.in_(ANNUAL_DOC_TYPES).desc(), Document.published_at.desc().nulls_last(), seen.desc()))
        return {wanted[key]: Filing(title=title, added_at=added) for key, title, added in rows}


def _registry_ids(company_ids: list[str]) -> dict[str, UUID]:
    """The registry company behind each company id: a portfolio can name a company by its ISIN, a run by its ticker."""
    wanted = {normalise_identifier(IdScheme.UNIVERSE, c): c for c in company_ids}
    with transaction() as session:
        rows = session.execute(select(CompanyIdentifier.value, CompanyIdentifier.company_id).where(
            CompanyIdentifier.scheme == str(IdScheme.UNIVERSE), CompanyIdentifier.valid_to.is_(None), CompanyIdentifier.value.in_(list(wanted))))
        return {wanted[value]: company for value, company in rows}


def _on_disk(documents_dir: Path, company_id: str) -> Filing | None:
    count = files_on_disk(documents_dir, company_id)
    return Filing(title=f"{count} uploaded document{'' if count == 1 else 's'}") if count else None


def _newer_upload(documents_dir: Path, company_id: str, stored: Filing) -> Filing | None:
    """A report uploaded after the stored one came in. A run stores it when it reads it, so until then only the file is there."""
    if stored.added_at is None or not files_on_disk(documents_dir, company_id):
        return None
    newest = max((f for f in (documents_dir / company_id).rglob("*") if f.is_file()), key=lambda f: f.stat().st_mtime)
    return Filing(title=newest.name) if newest.name != stored.title and newest.stat().st_mtime > stored.added_at.timestamp() else None


def _online(ref: CompanyRef, esef: bool) -> Filing | None:
    """A company the run finds a filing for by itself: the SEC by CIK, the European filing index by LEI."""
    if ref.cik:
        return Filing(title="Annual report from the SEC")
    return Filing(title="Annual report from the European filing index") if esef and ref.lei else None


def _is_new(filing: Filing, rating: CompanyRating) -> bool:
    return filing.added_at is not None and filing.added_at.isoformat()[:19] > rating.rated_at[:19]


def new_filing_count(ratings: list[CompanyRating]) -> int:
    filings = latest_filings([r.company_id for r in ratings])
    return sum(_is_new(filings[r.company_id], r) for r in ratings if r.company_id in filings)


def _passes(ref: CompanyRef, scope: CompanyScope) -> bool:
    return (not scope.regions or country_region(ref.country) in scope.regions) and (not scope.sectors or ref.sector in scope.sectors)


def company_list(
    refs: list[CompanyRef], scope: CompanyScope, ratings: list[CompanyRating], *, documents_dir: Path, esef: bool,
) -> ThemeCompanies:
    rated = {r.company_id: r for r in ratings}
    chosen = [c for c in refs if _passes(c, scope)]
    stored = latest_filings([c.company_id for c in chosen])
    registry = _registry_ids([c.company_id for c in chosen] + list(rated))
    rated_as_other = {registry[i]: r for i, r in rated.items() if i in registry}
    rows = []
    for ref in chosen:
        filing = stored.get(ref.company_id) or _on_disk(documents_dir, ref.company_id) or _online(ref, esef)
        rating = rated.get(ref.company_id) or rated_as_other.get(registry.get(ref.company_id))
        new = bool(filing and rating and _is_new(filing, rating))
        action: Action = "has_result" if rating and not new else "read" if filing else "missing"
        if action == "read" and ref.company_id in stored:
            filing = _newer_upload(documents_dir, ref.company_id, stored[ref.company_id]) or filing
        rows.append(CompanyRow(company_id=ref.company_id, name=ref.name, region=country_region(ref.country), sector=ref.sector,
                               filing=filing.title if filing else None, action=action, new_filing=new))
    return ThemeCompanies(
        scope=scope, total=len(refs), regions=sorted({r for c in refs if (r := country_region(c.country))}),
        sectors=sorted({c.sector for c in refs if c.sector}), rows=rows)


def _run_state(run: RunManifest) -> str:
    if run.status in (JobStatus.RUNNING, JobStatus.PENDING):
        return "stopping" if run.cancel_requested else "running"
    if run.status == JobStatus.CANCELLED:
        return "stopped"
    return "failed" if run.status == JobStatus.FAILED else "finished"


def _plain_error(error: str | None) -> str:
    """A refusal of the model service comes as "500 Internal Server Error. {'message': ...}"."""
    if not error:
        return "The filing could not be read."
    return "The model service did not answer. Try it again later." if _MODEL_REFUSAL.match(error) else error


def _rated_row(rating: CompanyRating) -> RunRow:
    status: RowStatus = {None: "done", "open": "unclear"}.get(rating.decision, rating.decision)
    return RunRow(company_id=rating.company_id, name=rating.name, status=status, rating=rating.rating, confidence=rating.confidence,
                  not_read=rating.not_read)


def run_view(run_store: RunStore, run: RunManifest, ratings: list[CompanyRating]) -> RunView:
    """The companies of a run in its order, each with what is known about it now."""
    state = _run_state(run)
    ended = state not in ("running", "stopping")
    rated = {r.company_id: r for r in ratings if r.run_id == run.run_id}
    errors = {e.get("key"): _plain_error(e.get("error")) for e in run_store.read_errors(run.run_id)}
    without = {matches[0]["company_id"] for r in run_store.read_results(run.run_id) if without_report(matches := r.get("company_matches") or [])}
    rows = []
    # A run from before its companies were stored is told by its results.
    companies = run_store.load_companies(run.run_id) or [CompanyRef(company_id=r.company_id, name=r.name) for r in rated.values()]
    for ref in companies:
        rating = rated.get(ref.company_id)
        if rating is not None:
            rows.append(_rated_row(rating))
        elif ref.company_id in errors:
            rows.append(RunRow(company_id=ref.company_id, name=ref.name, status="failed", error=errors[ref.company_id]))
        elif ref.company_id in without:
            rows.append(RunRow(company_id=ref.company_id, name=ref.name, status="no_report"))
        else:
            rows.append(RunRow(company_id=ref.company_id, name=ref.name, status="stopped" if ended else "waiting"))
    earlier = [_rated_row(r) for r in ratings if ended and r.run_id != run.run_id and r.decision is not None]
    return RunView(run_id=run.run_id, state=state, error=run.error, rows=rows, earlier=earlier, has_results=bool(ratings),
                   company_reading=bool(run.params.get("company_reading")))
