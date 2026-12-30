"""What ARP has of each company of the index: its reports and its values (spec theme-lab-three-pages, "What ARP has")."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import String, cast, func, select

from arp.db.companies import registry_ids
from arp.db.models import CompanyFact, Document
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.companies import _online
from arp.schemas.common import CompanyRef, DocType
from arp.storage.document_store import files_on_disk


class ReportDay(BaseModel):
    day: date | None  # `published_at`; a report may have none
    kind: str


class Coverage(BaseModel):
    company_id: str
    reports: int  # stored documents that are not proxy statements
    newest_report: ReportDay | None
    oldest_report: ReportDay | None
    values: int  # current values that were not rejected
    newest_value: date | None  # by the end of the period
    oldest_value: date | None
    fetchable: bool  # no report is stored, but a run looks for one by itself or finds an uploaded file


def _ends(rows: list[tuple[date | None, str]]) -> tuple[ReportDay | None, ReportDay | None]:
    """The newest and the oldest report; one without a day comes last in both."""
    dated = sorted((r for r in rows if r[0] is not None), key=lambda r: r[0])
    ordered = dated or rows
    if not ordered:
        return None, None
    return ReportDay(day=ordered[-1][0], kind=ordered[-1][1]), ReportDay(day=ordered[0][0], kind=ordered[0][1])


def coverage(companies: list[CompanyRef], documents_dir: Path, esef: bool) -> list[Coverage]:
    """One entry for each company, whatever the filters say. A fixed number of queries, whatever the number of companies."""
    with transaction() as session:
        ids = registry_ids(session, [c.company_id for c in companies])
        wanted = set(ids.values())
        reports: dict = defaultdict(list)
        for company, day, kind in session.execute(
                select(Document.company_id, Document.published_at, Document.doc_type).where(
                    Document.company_id.in_(wanted), Document.doc_type != str(DocType.PROXY_DEF14A))):
            reports[company].append((day, kind))
        values = {company: (count, oldest, newest) for company, count, oldest, newest in session.execute(
            select(CompanyFact.company_id, func.count(), func.min(CompanyFact.period_end), func.max(CompanyFact.period_end))
            .where(CompanyFact.company_id.in_(wanted), CompanyFact.valid_to.is_(None), cast(CompanyFact.status, String) != "rejected")
            .group_by(CompanyFact.company_id))}
    out = []
    for ref in companies:
        registry = ids.get(ref.company_id)
        stored = reports.get(registry, [])
        newest, oldest = _ends(stored)
        count, first, last = values.get(registry, (0, None, None))
        out.append(Coverage(
            company_id=ref.company_id, reports=len(stored), newest_report=newest, oldest_report=oldest, values=count, newest_value=last,
            oldest_value=first, fetchable=not stored and bool(files_on_disk(documents_dir, ref.company_id) or _online(ref, esef))))
    return out
