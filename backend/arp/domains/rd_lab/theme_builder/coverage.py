"""What ARP has of each company of the index: its reports and its values (spec theme-lab-three-pages, "What ARP has")."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from pydantic import BaseModel, model_serializer
from sqlalchemy import String, cast, func, select

from arp.db.companies import registry_ids
from arp.db.models import CompanyFact, Document
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.companies import _online
from arp.schemas.common import CompanyRef, DocType
from arp.storage.document_store import files_on_disk


class ReportDay(BaseModel):
    day: date | None  # `published_at`, else the end of the period in the title; a report may have neither
    kind: str
    year: int | None = None  # the fiscal year of the title ("FY2025") when `day` is empty

    @model_serializer(mode="wrap")
    def _without_empty_year(self, write):
        """`year` is only sent when it is there, so a report with a day keeps the two fields it always had."""
        data = write(self)
        if data.get("year") is None:
            data.pop("year", None)
        return data



class Coverage(BaseModel):
    company_id: str
    reports: int  # stored documents that are not proxy statements
    newest_report: ReportDay | None
    oldest_report: ReportDay | None
    values: int  # current values that were not rejected
    newest_value: date | None  # by the end of the period
    oldest_value: date | None
    fetchable: bool  # no report is stored, but a run looks for one by itself or finds an uploaded file


# The title of a stored report names its period: "Dow Inc 10-K (period 2025-12-31)" or "Oracle Corp. 10-K FY2025".
_TITLE_PERIOD = re.compile(r"\((?:period )?(\d{4}-\d{2}-\d{2})\)\s*$")
_TITLE_YEAR = re.compile(r"\bFY\s?(\d{4})\b")


def _when(published: date | None, title: str) -> tuple[date | None, int | None]:
    """The day of a report: when it was published, else the end of the period its title holds, else only the fiscal year of its title."""
    if published:
        return published, None
    if (period := _TITLE_PERIOD.search(title.rstrip())):
        try:
            return date.fromisoformat(period.group(1)), None
        except ValueError:
            pass
    year = _TITLE_YEAR.search(title)
    return None, int(year.group(1)) if year else None


def _ends(rows: list[tuple[date | None, int | None, str]]) -> tuple[ReportDay | None, ReportDay | None]:
    """The newest and the oldest report, by day, else by the end of its fiscal year; one with neither comes last in both."""
    def when(row: tuple[date | None, int | None, str]) -> date | None:
        return row[0] or (date(row[1], 12, 31) if row[1] else None)
    dated = sorted((r for r in rows if when(r)), key=when)
    ordered = dated or rows
    if not ordered:
        return None, None
    return tuple(ReportDay(day=r[0], year=r[1], kind=r[2]) for r in (ordered[-1], ordered[0]))  # type: ignore[return-value]


def coverage(companies: list[CompanyRef], documents_dir: Path, esef: bool) -> list[Coverage]:
    """One entry for each company, whatever the filters say. A fixed number of queries, whatever the number of companies."""
    with transaction() as session:
        ids = registry_ids(session, [c.company_id for c in companies])
        wanted = set(ids.values())
        reports: dict = defaultdict(list)
        for company, published, title, kind in session.execute(
                select(Document.company_id, Document.published_at, Document.title, Document.doc_type).where(
                    Document.company_id.in_(wanted), Document.doc_type != str(DocType.PROXY_DEF14A))):
            reports[company].append((*_when(published, title), kind))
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
