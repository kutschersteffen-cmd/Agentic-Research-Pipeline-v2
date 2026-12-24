"""The stored document of a report and the steps on it (spec `engagement-desk`, slice 8): draft, being read, approved. Pure
functions; `reports.py` loads what they need and stores what they return."""

from __future__ import annotations

from typing import Annotated, Literal, NamedTuple

from pydantic import BaseModel, StringConstraints

from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.rbac import ApprovalRefused, check_approval
from arp.domains.stewardiq.voice.report import VoiceReport
from arp.schemas.common import now_iso

Kind = Literal["client", "uk_code", "icswg", "annual", "voice"]
State = Literal["draft", "in_review", "approved"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)]


class SectionKind(NamedTuple):
    key: str
    title: str
    question: str  # asked while the section has no text
    follows_record: bool = False  # filled from the record until a person writes something else


_SUMMARY = SectionKind("summary", "What we did", "What did we do in the year?", True)
_FOCUS = SectionKind("focus", "What we focused on", "What did we focus on?", True)
_NOT_SUCCEEDED = SectionKind("not_succeeded", "Where we did not succeed", "Which goals did we miss, and why?")
_NEXT = SectionKind("next", "What comes next", "Which steps and promises are open?")
SECTIONS: dict[Kind, tuple[SectionKind, ...]] = {
    "client": (_SUMMARY, _FOCUS, _NOT_SUCCEEDED, _NEXT),
    "annual": (_SUMMARY, _FOCUS, _NOT_SUCCEEDED, _NEXT),
    "icswg": (),
    "voice": (),
    "uk_code": (
        SectionKind("principle_1", "Principle 1: Stewardship and investment", "How do stewardship and investment work together?"),
        SectionKind("principle_2", "Principle 2: Market-wide and systemic risks", "How do we identify and respond to these risks?"),
        SectionKind("principle_3", "Principle 3: Engagement", "How did we engage?", True),
        SectionKind("principle_4", "Principle 4: Rights and responsibilities", "How did we use our votes and other rights?"),
        SectionKind("principle_5", "Principle 5: External managers", "How do we choose and oversee external managers?"),
        SectionKind("principle_6", "Principle 6: Service providers", "How do we oversee our service providers?"),
    ),
}
PUBLIC: tuple[Kind, ...] = ("annual", "uk_code")  # anyone can read them, so they name no company without its yes
FOR_PORTFOLIOS: tuple[Kind, ...] = ("client", "voice")
CASES_ASKED: dict[Kind, int] = {"icswg": 3}
TITLES: dict[Kind, str] = {
    "client": "Client report", "uk_code": "UK Stewardship Code", "icswg": "ICSWG questionnaire", "annual": "Annual stewardship report",
    "voice": "VOICE influence report",
}


class ReportCase(BaseModel):
    """A case study as the report shows it, in the version its `naming` allows."""

    engagement_id: str
    company_id: str  # for the address of its page
    version: int
    company: str  # as it may be shown
    released: bool
    content: dict


class Frozen(BaseModel):
    """What a report says from the moment it is sent for reading: the approver approves what the reader read."""

    texts: dict[str, str]
    figures: dict
    case_studies: list[ReportCase]
    voice: VoiceReport | None = None


class StoredReport(BaseModel):
    version: int = 1
    kind: Kind
    year: int
    title: str
    audience: str
    portfolio_ids: list[str] = []
    due: str | None = None
    state: State = "draft"
    texts: dict[str, str] = {}  # what a person wrote; a section without one follows the record or is open
    case_studies: list[str] = []  # engagement ids
    authors: list[str]
    sent_back: str | None = None  # why it came back from reading
    approved_by: str | None = None
    approved_at: str | None = None
    frozen: Frozen | None = None


class OpenPoint(BaseModel):
    section: str
    question: str
    proposal: str | None = None


def texts_of(report: StoredReport, record: dict[str, str | None]) -> dict[str, str]:
    """The text of every section, empty where nothing is written and nothing may be filled in."""
    return {s.key: report.texts.get(s.key) or (s.follows_record and record.get(s.key)) or "" for s in SECTIONS[report.kind]}


def open_points(report: StoredReport, record: dict[str, str | None], cases: list[ReportCase], names: list[str]) -> list[OpenPoint]:
    """`names` are the companies its texts name but may not."""
    texts = texts_of(report, record)
    missing = [OpenPoint(section=s.key, question=s.question, proposal=record.get(s.key)) for s in SECTIONS[report.kind] if not texts[s.key]]
    asked = CASES_ASKED.get(report.kind, 0)
    about_cases = [f"{asked} case studies are needed, {len(cases)} picked."] if len(cases) < asked else []
    about_cases += [f"The case study of {c.company} is not released." for c in cases if not c.released]
    about_cases += [f"A text names {name}, but its case study is shown without its name." for name in names]
    return missing + [OpenPoint(section="case_studies", question=q) for q in about_cases]


def change(report: StoredReport, version: int, by: str, texts: dict[str, str], **more) -> StoredReport:
    """An empty text takes the section back to the record, or leaves it open."""
    _expect(report, version, "draft")
    if unknown := set(texts) - {s.key for s in SECTIONS[report.kind]}:
        raise DeskError(422, f"This report has no section {min(unknown)}.")
    written = {k: t for k, t in {**report.texts, **texts}.items() if t}
    return _next(report, texts=written, authors=[*report.authors, *({by} - {*report.authors})], sent_back=None, **more)


def send_for_reading(report: StoredReport, version: int, points: list[OpenPoint], frozen: Frozen) -> StoredReport:
    _expect(report, version, "draft")
    if points:
        raise DeskError(409, "1 point is open." if len(points) == 1 else f"{len(points)} points are open.")
    return _next(report, state="in_review", sent_back=None, frozen=frozen)


def approve(report: StoredReport, version: int, by: str, role: str, approves_own: bool) -> StoredReport:
    try:
        check_approval(authors=report.authors, approver_id=by, approver_role=role, action="Approving a report", approves_own=approves_own)
    except ApprovalRefused as e:
        raise DeskError(403, str(e)) from None
    _expect(report, version, "in_review")
    return _next(report, state="approved", approved_by=by, approved_at=now_iso())


def send_back(report: StoredReport, reason: str) -> StoredReport:
    _expect(report, report.version, "in_review")
    return _next(report, state="draft", sent_back=reason, frozen=None)


def copied(report: StoredReport, by: str) -> StoredReport:
    """A draft with the texts people wrote; their authors stay authors."""
    if report.state != "approved":
        raise DeskError(409, "Only an approved report gets a new version.")
    keep = report.model_dump(include={"kind", "year", "title", "audience", "portfolio_ids", "due", "texts", "case_studies"})
    return StoredReport(**keep, authors=[*report.authors, *({by} - {*report.authors})])


def _next(report: StoredReport, **changes) -> StoredReport:
    return report.model_copy(update={**changes, "version": report.version + 1})


_WRONG_STATE: dict[State, str] = {
    "draft": "This report is not being read.", "in_review": "This report is being read. Send it back to change it.",
    "approved": "This report is approved. Make a new version to change it.",
}


def _expect(report: StoredReport, version: int, state: State) -> None:
    if version != report.version:
        raise DeskError(409, STALE)
    if report.state != state:
        raise DeskError(409, _WRONG_STATE[report.state])
