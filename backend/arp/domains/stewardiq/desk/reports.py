"""The reports of the desk (spec `engagement-desk`, slice 8), one document each. A draft is read together with the record of
today; an approved report only from what was frozen."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.stewardiq.desk import report_document as document
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_cases import case_sources, cases_of
from arp.domains.stewardiq.desk.report_document import (
    SECTIONS,
    TITLES,
    Frozen,
    Kind,
    OpenPoint,
    ReportCase,
    State,
    StoredReport,
    Text,
)
from arp.domains.stewardiq.desk.report_record import ReportFigures, report_record
from arp.domains.stewardiq.war_room import _rows

NAMESPACE = "engagement_reports"
AUDIENCES: dict[Kind, str] = {"uk_code": "Financial Reporting Council", "icswg": "Investment consultants", "annual": "Public"}
NO_HOLDINGS = "You may not see holdings."


class NewReport(BaseModel):
    kind: Kind
    year: int = Field(ge=2000, le=2100)
    portfolio_ids: list[str] = []
    title: Text | None = None
    due: date | None = None

    @model_validator(mode="after")
    def _portfolios_fit(self) -> NewReport:
        if (self.kind == "client") != bool(self.portfolio_ids):
            raise ValueError("A client report needs portfolios, the others have none.")
        return self


class SectionText(BaseModel):
    key: str
    text: Text


class PickedCase(BaseModel):
    engagement_id: str


class ChangedReport(BaseModel):
    """What is left out stays as it is."""

    version: int
    sections: list[SectionText] = []
    case_studies: list[PickedCase] | None = None
    due: date | None = None


class ReportLine(BaseModel):
    id: str
    kind: Kind
    year: int
    title: str
    audience: str
    due: str | None
    state: State
    open_points: int
    authors: list[str]


class DeskReportSection(BaseModel):
    key: str
    title: str
    text: str
    from_record: bool  # nobody wrote it: it follows the record until the report is approved


class DeskReport(BaseModel):
    id: str
    version: int
    kind: Kind
    year: int
    title: str
    audience: str
    due: str | None
    state: State
    open_points: list[OpenPoint]
    sections: list[DeskReportSection]
    figures: ReportFigures
    case_studies: list[ReportCase]
    authors: list[str]
    sent_back: str | None
    approved_by: str | None
    approved_at: str | None


class Reports:
    """`sees_holdings`: a client report shows which companies are held, so nobody else gets to see one."""

    def __init__(self, dsn: str, sees_holdings: bool) -> None:
        self.dsn, self.sees_holdings = dsn, sees_holdings
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def all(self) -> list[ReportLine]:
        stored = {key: StoredReport.model_validate(doc) for key, doc in self._repo.list_items()}
        seen = {key: r for key, r in stored.items() if self.sees_holdings or not r.portfolio_ids}
        drafts = {key: r for key, r in seen.items() if r.state == "draft"}
        sources = case_sources(self.dsn, {i for r in drafts.values() for i in r.case_studies})
        lines = [self._line(key, r, cases_of(r, sources) if key in drafts else []) for key, r in seen.items()]
        return sorted(lines, key=lambda line: (-line.year, line.due or "9999", line.title.lower(), line.id))

    def _line(self, report_id: str, r: StoredReport, cases: list[ReportCase]) -> ReportLine:
        # A section that follows the record is never open, so the record itself is not needed here.
        filled = {s.key: "filled" for s in SECTIONS[r.kind] if s.follows_record}
        points = document.open_points(r, filled, cases) if r.state == "draft" else []
        return ReportLine(id=report_id, open_points=len(points), **r.model_dump(include=ReportLine.model_fields.keys() - {"id", "open_points"}))

    def get(self, report_id: str) -> DeskReport:
        return self._shown(report_id, self._stored(report_id))

    def create(self, new: NewReport, by: str) -> DeskReport:
        if new.portfolio_ids and not self.sees_holdings:
            raise DeskError(403, NO_HOLDINGS)
        report = StoredReport(
            kind=new.kind, year=new.year, title=new.title or f"{TITLES[new.kind]} {new.year}", due=new.due and new.due.isoformat(), portfolio_ids=new.portfolio_ids,
            audience=AUDIENCES.get(new.kind) or self._portfolio_names(new.portfolio_ids), authors=[by])
        return self._add(report)

    def change(self, report_id: str, body: ChangedReport, by: str) -> DeskReport:
        more: dict = {"due": body.due and body.due.isoformat()} if "due" in body.model_fields_set else {}
        if body.case_studies is not None:
            more["case_studies"] = list(dict.fromkeys(c.engagement_id for c in body.case_studies))
            if len(case_sources(self.dsn, {*more["case_studies"]})) < len(more["case_studies"]):
                raise DeskError(422, "One of these engagements is not known.")
        return self._update(report_id, lambda r: document.change(r, body.version, by, {s.key: s.text for s in body.sections}, **more))

    def send_for_reading(self, report_id: str, version: int) -> DeskReport:
        points = self.get(report_id).open_points
        return self._update(report_id, lambda r: document.send_for_reading(r, version, points))

    def approve(self, report_id: str, version: int, by: str, role: str, approves_own: bool) -> DeskReport:
        """Freezes what the reader sees."""
        shown = self.get(report_id)
        frozen = Frozen(texts={s.key: s.text for s in shown.sections}, figures=shown.figures.model_dump(), case_studies=shown.case_studies)
        with transaction(self.dsn) as session:
            alone = approves_own or not desk_settings(session).second_reader_reports
        return self._update(report_id, lambda r: document.approve(r, version, shown.open_points, frozen, by, role, alone))

    def send_back(self, report_id: str, reason: str) -> DeskReport:
        return self._update(report_id, lambda r: document.send_back(r, reason))

    def new_version(self, report_id: str, by: str) -> DeskReport:
        return self._add(document.copied(self._stored(report_id), by))

    def _add(self, report: StoredReport) -> DeskReport:
        report_id = uuid4().hex
        self._repo.put(report_id, report.model_dump())
        return self._shown(report_id, report)

    def _update(self, report_id: str, apply) -> DeskReport:
        self._stored(report_id)  # 404 and the right to see it
        doc = self._repo.update(report_id, lambda stored: apply(StoredReport.model_validate(stored)).model_dump())
        return self._shown(report_id, StoredReport.model_validate(doc))

    def _stored(self, report_id: str) -> StoredReport:
        doc = self._repo.get(report_id)
        if doc is None:
            raise DeskError(404, "Report not found.")
        report = StoredReport.model_validate(doc)
        if report.portfolio_ids and not self.sees_holdings:
            raise DeskError(403, NO_HOLDINGS)
        return report

    def _shown(self, report_id: str, r: StoredReport) -> DeskReport:
        if r.frozen:
            texts, figures, cases, points = r.frozen.texts, r.frozen.figures, r.frozen.case_studies, []
        else:
            record = report_record(self.dsn, r.year, r.portfolio_ids, only_allowed_names=r.kind == "annual")
            cases = cases_of(r, case_sources(self.dsn, {*r.case_studies}))
            texts, figures = document.texts_of(r, record.texts), record.figures
            points = document.open_points(r, record.texts, cases)
        sections = [
            DeskReportSection(key=s.key, title=s.title, text=texts[s.key], from_record=bool(texts[s.key]) and s.key not in r.texts)
            for s in SECTIONS[r.kind]]
        return DeskReport(id=report_id, open_points=points, sections=sections, figures=figures, case_studies=cases, **r.model_dump(
            include=DeskReport.model_fields.keys() - {"id", "open_points", "sections", "figures", "case_studies"}))

    def _portfolio_names(self, ids: list[str]) -> str:
        with transaction(self.dsn) as session:
            names = {r["portfolio_id"]: r["name"] for r in _rows(session, "SELECT portfolio_id, name FROM portfolios WHERE portfolio_id IN :ids", ids=ids)}
        if unknown := [i for i in ids if i not in names]:
            raise DeskError(422, f"There is no portfolio {unknown[0]}.")
        return ", ".join(names[i] for i in dict.fromkeys(ids))
