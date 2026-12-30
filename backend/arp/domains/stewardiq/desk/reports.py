"""The reports of the desk (spec `engagement-desk`, slice 8), one document each. A draft is read together with the record of
today; from the moment it is sent for reading a report says what was frozen then."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.stewardiq.case_studies.content import Inputs
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.desk import report_document as document
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.engagements import today
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_cases import Source, case_sources, cases_of, names_drawn, names_told, needs_names_check
from arp.domains.stewardiq.desk.report_charts import (
    MAX_CHARTS,
    KeptPictures,
    ReportChart,
    ReportPicture,
    changed_charts,
    pictures_of,
    shows_holdings,
)
from arp.domains.stewardiq.desk.report_document import (
    TITLES,
    Frozen,
    NotePoint,
    OpenPoint,
    ReportCase,
    State,
    StoredReport,
    Text,
)
from arp.domains.stewardiq.desk.report_documents import our_words
from arp.domains.stewardiq.desk.report_key_votes import MAX_KEY_VOTES, KeyVote, KeyVoteLine, changed_key_votes, key_vote_lines
from arp.domains.stewardiq.desk.report_record import ReportFigures, ReportRecord, held_in, named_engagements, report_record
from arp.domains.stewardiq.desk.report_sections import BEFORE_PARTS, SECTIONS, Kind
from arp.domains.stewardiq.desk.report_slides import Audience, ReportSlide, SlideRecord, slides_of
from arp.domains.stewardiq.desk.report_words import report_words
from arp.domains.stewardiq.desk.uk_code import (
    PARTS,
    CodeView,
    Drafting,
    PartRhythm,
    Signature,
    StoredCode,
    known,
    requirements,
    started_from,
    view,
    with_rhythms,
)
from arp.domains.stewardiq.desk.uk_code_notes import Note, findings, noted
from arp.domains.stewardiq.desk.uk_code_record import ai_use, code_texts, known_numbers, votes_of
from arp.domains.stewardiq.voice.report import VoiceReport, voice_report
from arp.domains.stewardiq.war_room import _rows
from arp.job_runtime.jobs import job_alive

NAMESPACE = "engagement_reports"
AUDIENCES: dict[Kind, str] = {"uk_code": "Financial Reporting Council", "icswg": "Investment consultants", "annual": "Public"}
NO_HOLDINGS = "You may not see holdings."
WRITING = "ARP is writing this draft."
STOP_FIRST = f"{WRITING} Stop it first."
CHECK_STEPS = ["Look for contradictions"]
DRAFT_STEPS = ["Read the last report", "Write the texts that change every year", *CHECK_STEPS]


class DraftStopped(Exception):
    """The job may not write any more: a person stopped it, or another one took its place."""


class NewReport(BaseModel):
    kind: Kind
    year: int = Field(ge=2000, le=2100)
    portfolio_ids: list[str] = []
    title: Text | None = None
    due: date | None = None

    @model_validator(mode="after")
    def _portfolios_fit(self) -> NewReport:
        if (self.kind in document.FOR_PORTFOLIOS) != bool(self.portfolio_ids):
            raise ValueError("A report for a client needs portfolios, the others have none.")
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
    rhythms: list[PartRhythm] | None = None
    eligible_items: int | None = Field(None, ge=1)
    checked: list[str] | None = None  # parts whose text ARP wrote or found, and the caller checked
    charts: list[ReportChart] | None = Field(None, max_length=MAX_CHARTS)  # all of them
    key_votes: list[KeyVote] | None = Field(None, max_length=MAX_KEY_VOTES)  # all of them

    def changes_code(self) -> bool:
        lists = self.charts is not None or self.key_votes is not None
        return lists or bool(self.rhythms) or bool(self.checked) or "eligible_items" in self.model_fields_set


class SentReport(BaseModel):
    version: int  # the one the caller saw
    pictures: list[ReportPicture] = Field([], max_length=MAX_CHARTS)  # one per chart, as the reader will see it


class DecidedNotes(BaseModel):
    """Notes by their id: `use` takes the suggestion, `keep` keeps the wording."""

    version: int
    use: list[str] = []
    keep: list[str] = []


class ReportSignatureIn(Signature):
    version: int  # the one the caller saw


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
    signed: bool | None  # null where a report is not signed at all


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
    open_points: list[NotePoint | OpenPoint]
    sections: list[DeskReportSection]
    figures: ReportFigures
    case_studies: list[ReportCase]
    voice: VoiceReport | None  # of the kind `voice` only
    code: CodeView | None  # of the kind `uk_code` only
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
        unnamed = self._not_to_be_named(*drafts.values())
        lines = [self._line(key, r, sources, unnamed) for key, r in seen.items()]
        return sorted(lines, key=lambda line: (-line.year, line.due or "9999", line.title.lower(), line.id))

    def _line(self, report_id: str, r: StoredReport, sources: dict[str, Source], unnamed: list[Inputs]) -> ReportLine:
        points = []
        if r.state == "draft":
            # A section that follows the record is never open, so only the notes of the UK Code need the record itself.
            record = self._record(r) if r.code else None
            texts = record.texts if record else {s.key: "filled" for s in SECTIONS[r.kind] if s.follows_record}
            points = document.open_points(r, texts, cases_of(r, sources), names_told(r, sources, unnamed), self._notes(r, record), self._key_votes(r))
        return ReportLine(
            id=report_id, open_points=len(points), signed=r.code and r.code.signature is not None,
            **r.model_dump(include=ReportLine.model_fields.keys() - {"id", "open_points", "signed"}))

    def get(self, report_id: str) -> DeskReport:
        return self._shown(report_id, self._stored(report_id))

    def create(self, new: NewReport, by: str) -> DeskReport:
        if new.portfolio_ids and not self.sees_holdings:
            raise DeskError(403, NO_HOLDINGS)
        is_code = new.kind == "uk_code"
        due = new.due or (date(new.year + 1, 4, 30) if is_code else None)
        report = StoredReport(
            kind=new.kind, year=new.year, title=new.title or f"{TITLES[new.kind]} {new.year}", due=due and due.isoformat(), portfolio_ids=new.portfolio_ids,
            code=self._code_from_last(new.year) if is_code else None,
            audience=AUDIENCES.get(new.kind) or self._portfolio_names(new.portfolio_ids), authors=[by])
        return self._add(report)

    def _code_from_last(self, year: int) -> StoredCode:
        stored = [StoredReport.model_validate(doc) for _, doc in self._repo.list_items(kind="uk_code", state="approved")]
        earlier = max((r for r in stored if r.year < year), key=lambda r: (r.year, r.approved_at), default=None)
        return started_from(earlier and (earlier.title, earlier.frozen.texts, earlier.code, document.by_arp(earlier)))

    def change(self, report_id: str, body: ChangedReport, by: str) -> DeskReport:
        more: dict = {"due": body.due and body.due.isoformat()} if "due" in body.model_fields_set else {}
        if body.case_studies is not None:
            if self._stored(report_id).kind == "voice":
                raise DeskError(422, "This report has no case studies.")
            more["case_studies"] = list(dict.fromkeys(c.engagement_id for c in body.case_studies))
            if len(case_sources(self.dsn, {*more["case_studies"]})) < len(more["case_studies"]):
                raise DeskError(422, "One of these engagements is not known.")
        texts = {s.key: s.text for s in body.sections}
        if body.changes_code():
            code = self._changed_code(self._stored(report_id), body)
            more["code"] = code  # of the version the caller saw, or `change` refuses it
        return self._update(report_id, lambda r: document.change(self._idle(r), body.version, by, texts, **more))

    def _changed_code(self, r: StoredReport, body: ChangedReport) -> StoredCode | None:
        if r.kind != "uk_code":
            raise DeskError(422, "Only the UK Stewardship Code report has these fields.")
        if r.code is None:
            return None  # sent before the UK Code had parts: the change itself is refused
        code = with_rhythms(r.code, body.rhythms or [])
        if body.charts is not None:
            code = code.model_copy(update={"charts": changed_charts(code.charts, body.charts, self.sees_holdings)})
        if body.key_votes is not None:
            code = code.model_copy(update={"key_votes": changed_key_votes(self.dsn, r.year, body.key_votes)})
        if body.checked:
            known(body.checked)
            code = code.confirmed(body.checked, set(r.texts))
        if "eligible_items" not in body.model_fields_set:
            return code
        voted = votes_of(self.dsn, r.year).voted
        if body.eligible_items is not None and body.eligible_items < voted:
            raise DeskError(422, f"We voted on {voted:,} items, so this cannot be less.")
        return code.model_copy(update={"eligible_items": body.eligible_items})

    def _key_votes(self, r: StoredReport) -> list[KeyVoteLine]:
        return key_vote_lines(self.dsn, r.year, r.code.key_votes) if r.code else []

    def pictures(self, report_id: str) -> list[ReportPicture]:
        """Of a report that was sent; without those of the holdings for a person who may not see them."""
        r = self._stored(report_id)
        if not r.frozen or not r.frozen.pictures:
            return []
        hidden = set() if self.sees_holdings else {c.id for c in r.frozen.code.charts if shows_holdings(c)}
        return [p for p in KeptPictures(self.dsn).get(r.frozen.pictures) if p.chart_id not in hidden]

    def for_file(self, report_id: str, drawn: list[ReportPicture]) -> tuple[DeskReport, dict[str, ReportPicture]]:
        """The report with the picture of each chart: the kept ones once it was sent, `drawn` while it is a draft."""
        shown = self.get(report_id)
        charts = self._charts_to_show(shown)
        sent = drawn if shown.state == "draft" else self.pictures(report_id)
        return shown, {p.chart_id: p for p in pictures_of(charts, sent)}

    def slides(self, report_id: str, audience: Audience) -> tuple[DeskReport, list[ReportSlide]]:
        r = self._stored(report_id)
        if r.kind != "uk_code" or (r.frozen and r.frozen.code is None):
            raise DeskError(422, "Only the UK Stewardship Code report has slides.")
        if r.frozen and r.frozen.for_slides is None:
            raise DeskError(422, "This report was sent before there were slides. A new version has them.")
        shown = self._shown(report_id, r)
        return shown, slides_of(shown, r.frozen.for_slides if r.frozen else self._for_slides(r), audience)

    def for_slides(self, report_id: str, audience: Audience, drawn: list[ReportPicture]) -> tuple[DeskReport, list[ReportSlide], dict[str, ReportPicture]]:
        """The slides with the pictures of the charts on them: the kept ones once the report was sent, `drawn` while it is a draft."""
        shown, slides = self.slides(report_id, audience)
        on_slides = {i for s in slides for i in s.charts}
        sent = drawn if shown.state == "draft" else self.pictures(report_id)
        pictures = pictures_of([c for c in shown.code.charts if c.id in on_slides], sent)
        r = self._stored(report_id)
        if audience == "clients":
            self._refuse_withdrawn(r)
        if audience == "clients" and r.state == "draft":  # a report is sent only without such names
            who = r, case_sources(self.dsn, {*r.case_studies}), self._not_to_be_named(r)
            if names := [*names_told(*who), *names_drawn(*who, pictures)]:
                raise DeskError(422, names[0].said)
        return shown, slides, {p.chart_id: p for p in pictures}

    def _for_slides(self, r: StoredReport) -> SlideRecord:
        return SlideRecord(votes=votes_of(self.dsn, r.year), not_succeeded=self._record(r).texts["not_succeeded"])

    def _charts_to_show(self, shown: DeskReport) -> list[ReportChart]:
        charts = shown.code.charts if shown.code else []
        if not self.sees_holdings and any(map(shows_holdings, charts)):
            raise DeskError(403, NO_HOLDINGS)
        return charts

    def send_for_reading(self, report_id: str, version: int, drawn: list[ReportPicture]) -> DeskReport:
        """Freezes what the reader sees."""
        shown = self.get(report_id)
        charts = self._charts_to_show(shown)
        for_slides = self._for_slides(self._stored(report_id)) if shown.code else None
        frozen = Frozen(for_slides=for_slides, texts={s.key: s.text for s in shown.sections}, figures=shown.figures.model_dump(), case_studies=shown.case_studies, voice=shown.voice, code=shown.code)

        def send(r: StoredReport) -> StoredReport:
            sent = document.send_for_reading(self._idle(r), version, shown.open_points, frozen)
            if charts:  # kept last, when nothing speaks against the sending any more
                pictures = pictures_of(charts, drawn)
                if names := names_drawn(r, case_sources(self.dsn, {*r.case_studies}), self._not_to_be_named(r), pictures):
                    raise DeskError(422, names[0].said)
                frozen.pictures = KeptPictures(self.dsn).keep(pictures)
            return sent

        return self._update(report_id, send)

    def approve(self, report_id: str, version: int, by: str, role: str, approves_own: bool) -> DeskReport:
        with transaction(self.dsn) as session:
            alone = approves_own or not desk_settings(session).second_reader_reports
        self._refuse_withdrawn(self._stored(report_id))
        return self._update(report_id, lambda r: document.approve(r, version, by, role, alone))

    def _refuse_withdrawn(self, r: StoredReport) -> None:
        """A company may take back its yes to a name or a release while the report is being read."""
        if r.state != "in_review":
            return
        sources = case_sources(self.dsn, {*r.case_studies})
        now, sent = ([(c.released, c.content) for c in cases] for cases in (cases_of(r, sources), r.frozen.case_studies))
        unnamed_since = r.frozen.voice and r.frozen.voice.named_engagements() - named_engagements(self.dsn)
        unnamed = self._not_to_be_named(r)
        drawn = r.frozen.pictures and names_drawn(r, sources, unnamed, KeptPictures(self.dsn).get(r.frozen.pictures))
        if unnamed_since or now != sent or names_told(r, sources, unnamed) or drawn:
            raise DeskError(409, "What may be shown of a case study changed since this report was sent. Send it back.")

    def _not_to_be_named(self, *reports: StoredReport) -> list[Inputs]:
        return CaseStudies(self.dsn).not_to_be_named() if any(map(needs_names_check, reports)) else []

    def send_back(self, report_id: str, reason: str) -> DeskReport:
        frozen = self._stored(report_id).frozen
        shown = self._update(report_id, lambda r: document.send_back(r, reason))
        if frozen and frozen.pictures:
            KeptPictures(self.dsn).drop(frozen.pictures)
        return shown

    def sign(self, report_id: str, body: ReportSignatureIn, role: str) -> DeskReport:
        if role != "approver":
            raise DeskError(403, "Only an approver records the signature.")
        if body.approved_on > today():
            raise DeskError(422, "The day of approval cannot be in the future.")
        signature = Signature(**body.model_dump(exclude={"version"}))
        return self._update(report_id, lambda r: document.sign(r, body.version, signature))

    def new_version(self, report_id: str, by: str) -> DeskReport:
        return self._add(document.copied(self._stored(report_id), by))

    def delete(self, report_id: str) -> None:
        self._stored(report_id)
        if not self._repo.delete_if(report_id, lambda doc: self._idle(StoredReport.model_validate(doc)).state == "draft"):
            raise DeskError(409, "Only a draft can be deleted.")

    def draft(self, report_id: str, version: int, by: str, start: Callable[[], str], only_check: bool = False) -> DeskReport:
        """`start` queues the job and names its run. The job's first step waits for the lock this holds."""
        return self._update(report_id, lambda r: document.begin_draft(self._idle(r, WRITING), version, by, start, only_check))

    def decide(self, report_id: str, body: DecidedNotes, by: str) -> DeskReport:
        """What the caller decided on the notes of the version they saw."""
        r = self._stored(report_id)
        if r.code is None:
            raise DeskError(422, "Only the UK Stewardship Code report has notes.")
        record = self._record(r)
        notes, texts = {n.id: n for n in self._notes(r, record)}, document.texts_of(r, record.texts)
        return self._update(report_id, lambda r: document.decide(self._idle(r), body.version, by, texts, notes, body.use, body.keep))

    def stop(self, report_id: str, cancel: Callable[[str], object]) -> DeskReport:
        """What is written stays; `write` refuses what the job still brings."""
        job = self._stored(report_id).job
        if job is None:
            return self.get(report_id)
        shown = self._update(report_id, lambda r: r if r.job is None or r.job.run_id != job.run_id else document.at_step(r, None))
        cancel(job.run_id)
        return shown

    def write(self, report_id: str, run_id: str, step: Callable[[StoredReport], StoredReport]) -> StoredReport:
        """One step of the job of `run_id`."""
        def apply(stored: dict | None) -> dict:
            report = stored and StoredReport.model_validate(stored)
            if not report or report.job is None or report.job.run_id != run_id:
                raise DraftStopped
            return step(report).model_dump(mode="json")

        return StoredReport.model_validate(self._repo.update(report_id, apply))

    def _idle(self, r: StoredReport, refusal: str = STOP_FIRST) -> StoredReport:
        if self._writing(r):
            raise DeskError(409, refusal)
        return r.model_copy(update={"job": None})

    def _writing(self, r: StoredReport) -> bool:
        return r.job is not None and job_alive(self.dsn, r.job.run_id)

    def _add(self, report: StoredReport) -> DeskReport:
        report_id = uuid4().hex
        self._repo.put(report_id, report.model_dump(mode="json"))
        return self._shown(report_id, report)

    def _update(self, report_id: str, apply) -> DeskReport:
        self._stored(report_id)  # 404 and the right to see it
        doc = self._repo.update(report_id, lambda stored: apply(StoredReport.model_validate(stored)).model_dump(mode="json"))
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
            texts, figures, cases, voice, points = r.frozen.texts, r.frozen.figures, r.frozen.case_studies, r.frozen.voice, []
            code = r.frozen.code and r.frozen.code.model_copy(update={"signature": r.code.signature})
        else:
            record = self._record(r)
            sources = case_sources(self.dsn, {*r.case_studies})
            cases = cases_of(r, sources)
            texts, figures = document.texts_of(r, record.texts), record.figures
            notes, key_votes = self._notes(r, record), self._key_votes(r)
            points = document.open_points(r, record.texts, cases, names_told(r, sources, self._not_to_be_named(r)), notes, key_votes)
            voice = self._voice(r) if r.kind == "voice" else None
            code = self._code(r, texts, notes, points, key_votes) if r.code else None
        shown = {"open_points": points, "sections": _sections(r, texts, code), "figures": figures, "case_studies": cases, "voice": voice, "code": code}
        return DeskReport(id=report_id, **shown, **r.model_dump(include=DeskReport.model_fields.keys() - {"id", *shown}))

    def _notes(self, r: StoredReport, record: ReportRecord | None) -> list[Note]:
        """On every text that is not the record's own."""
        if r.code is None or r.state != "draft":
            return []
        own, ours, said = report_words(self.dsn).words, our_words(self.dsn), known_numbers(record.texts, record.figures)
        texts, notes = document.told_by_people(r), []
        for key in (k for k in PARTS if k in texts):
            found = findings(texts[key], own, ours, said | r.code.numbers_of(key), r.code.conflicts.get(key, []))
            notes += noted(key, texts[key], found, r.code.kept_words)
        return notes

    def _code(self, r: StoredReport, texts: dict[str, str], notes: list[Note], points: list[OpenPoint], key_votes: list[KeyVoteLine]) -> CodeView:
        shown = view(r.code, texts, document.unchecked_parts(r))
        writing = self._writing(r)
        checking = r.job is not None and (r.job.only_check or r.job.at == DRAFT_STEPS.index(CHECK_STEPS[0]))
        failed = r.job is not None and not writing
        return shown.model_copy(update={
            "drafting": Drafting(steps=CHECK_STEPS if r.job.only_check else DRAFT_STEPS, at=r.job.at) if writing else None,
            "draft_failed": failed and not checking, "check_failed": failed and checking,
            "notes": notes, "key_votes": key_votes, "requirements": requirements({p.section for p in points})})

    def record_texts(self, r: StoredReport) -> dict[str, str | None]:
        return self._record(r).texts

    def _record(self, r: StoredReport) -> ReportRecord:
        record = report_record(self.dsn, r.year, r.portfolio_ids, only_allowed_names=r.kind in document.PUBLIC)
        if r.code is None:
            return record
        texts = code_texts(r.year, votes_of(self.dsn, r.year), record.figures, r.code.eligible_items)
        texts["ai_use"] = ai_use(len(document.by_arp(r)), all_checked=not document.unchecked_parts(r))
        return record._replace(texts=record.texts | texts)

    def _voice(self, r: StoredReport) -> VoiceReport:
        return voice_report(self.dsn, r.year, held_in(self.dsn, r.year, r.portfolio_ids), named_engagements(self.dsn))

    def _portfolio_names(self, ids: list[str]) -> str:
        with transaction(self.dsn) as session:
            names = {r["portfolio_id"]: r["name"] for r in _rows(session, "SELECT portfolio_id, name FROM portfolios WHERE portfolio_id IN :ids", ids=ids)}
        if unknown := [i for i in ids if i not in names]:
            raise DeskError(422, f"There is no portfolio {unknown[0]}.")
        return ", ".join(names[i] for i in dict.fromkeys(ids))


def _sections(r: StoredReport, texts: dict[str, str], code: CodeView | None) -> list[DeskReportSection]:
    if r.kind == "uk_code" and code is None:
        titles = {key: (title, key == "principle_3") for key, title in BEFORE_PARTS.items()}
    else:
        titles = {s.key: (s.title, s.follows_record) for s in SECTIONS[r.kind]}
    return [
        DeskReportSection(key=key, title=title, text=texts[key], from_record=follows and bool(texts[key]) and key not in r.texts)
        for key, (title, follows) in titles.items()]
