"""The stored document of a report and the steps on it (spec `engagement-desk`, slice 8): draft, being read, approved. Pure
functions; `reports.py` loads what they need and stores what they return."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Annotated, Literal, NamedTuple

from pydantic import BaseModel, StringConstraints, model_validator

from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.desk.report_key_votes import KeyVoteLine
from arp.domains.stewardiq.desk.report_sections import SECTIONS, Kind
from arp.domains.stewardiq.desk.report_slides import SlideRecord
from arp.domains.stewardiq.desk.uk_code import PARTS, CodeView, Drafted, LastText, Signature, StoredCode, TextSource
from arp.domains.stewardiq.desk.uk_code_notes import KINDS, Finding, Kept, Note, before, places, replaced
from arp.domains.stewardiq.rbac import ApprovalRefused, check_approval
from arp.domains.stewardiq.voice.report import VoiceReport
from arp.schemas.common import now_iso

State = Literal["draft", "in_review", "approved"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)]

PUBLIC: tuple[Kind, ...] = ("annual", "uk_code")  # anyone can read them, so they name no company without its yes
FOR_PORTFOLIOS: tuple[Kind, ...] = ("client", "voice")
KEY_VOTES = "key_votes"  # the part that may name every company: the votes are public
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
    code: CodeView | None = None  # null in a report sent before the UK Code had parts
    pictures: str | None = None  # of its charts, by their key in `KeptPictures`
    for_slides: SlideRecord | None = None  # null in a report sent before there were slides


class Job(BaseModel):
    """ARP writes this draft. It stays when the job ends without a result: a dead job is told from a running one by its run."""

    run_id: str
    at: int = 0  # the step it is on
    only_check: bool = False  # it looks for contradictions and writes no text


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
    code: StoredCode | None = None  # of the kind `uk_code` only
    job: Job | None = None  # of a draft of the kind `uk_code` only

    @model_validator(mode="after")
    def _with_code(self) -> StoredReport:
        if self.kind == "uk_code" and self.code is None and self.frozen is None:
            self.code = StoredCode()
        return self


class OpenPoint(BaseModel):
    section: str
    question: str
    proposal: str | None = None


class NotePoint(OpenPoint):
    """A note a person has to decide on."""

    note: str  # its id in `code.notes`


def told_by_people(report: StoredReport) -> dict[str, str]:
    """What a person wrote for this report, or kept from the last one."""
    kept = {k: t for k in report.code.last_texts if (t := report.code.kept_text(k))} if report.code else {}
    return {**kept, **report.texts}


def texts_of(report: StoredReport, record: dict[str, str | None]) -> dict[str, str]:
    """The text of every section, empty where nothing is written and nothing may be filled in."""
    told = told_by_people(report)
    return {s.key: report.texts.get(s.key) or (s.follows_record and record.get(s.key)) or told.get(s.key, "") for s in SECTIONS[report.kind]}


def unchecked_parts(report: StoredReport) -> list[str]:
    """The parts whose text ARP wrote or found in a document, and nobody checked yet."""
    return [k for k in PARTS if report.code.unchecked(k, k in report.texts)] if report.code else []


class ToldName(NamedTuple):
    """A company a text or the title of a chart names but may not."""

    section: str  # where the point stands
    name: str
    where: str = "A text"

    @property
    def said(self) -> str:
        return f"{self.where} names {self.name}, but its case study is shown without its name."


def by_arp(report: StoredReport) -> set[str]:
    """The parts whose text began as a draft by ARP."""
    return report.code.by_arp(report.texts) if report.code else set()


def open_points(report: StoredReport, record: dict[str, str | None], cases: list[ReportCase], names: list[ToldName], notes: Iterable[Note] = (),
                key_votes: list[KeyVoteLine] | None = None) -> list[OpenPoint]:
    texts = texts_of(report, record)
    asked_of = {k: _to_check(report, k) for k in unchecked_parts(report)}
    points = [OpenPoint(section=s.key, question=asked_of.get(s.key, s.question), proposal=None if s.key in asked_of else record.get(s.key))
              for s in SECTIONS[report.kind] if s.key in asked_of or not (texts[s.key] or (s.key == KEY_VOTES and key_votes))]
    points += [OpenPoint(section=KEY_VOTES, question="How did this vote end?") for v in key_votes or () if v.result is None]
    if report.code and len(key_votes or ()) < len(report.code.key_votes):
        points.append(OpenPoint(section=KEY_VOTES, question=f"A key vote is not in our records of {report.year} any more. Take it out."))
    asked = CASES_ASKED.get(report.kind, 0)
    about_cases = [f"{asked} case studies are needed, {len(cases)} picked."] if len(cases) < asked else []
    about_cases += [f"The case study of {c.company} is not released." for c in cases if not c.released]
    points += [OpenPoint(section="case_studies", question=q) for q in about_cases]
    points += [OpenPoint(section=n.section, question=n.said) for n in names]
    return points + [NotePoint(section=n.part, question=f"“{n.hit}”: {n.why}", proposal=n.fix, note=n.id) for n in notes]


def _to_check(report: StoredReport, key: str) -> str:
    drafted = report.code.drafted.get(key) if key in report.texts else None
    if drafted and not drafted.from_last:
        return "ARP wrote this text. Check it."
    return f"This text comes from {drafted.sources[0].title if drafted else report.code.last_texts[key].source}. Check it."


def change(report: StoredReport, version: int, by: str, texts: dict[str, str], **more) -> StoredReport:
    """An empty text takes the section back to the record, or leaves it open."""
    _expect(report, version, "draft")
    if unknown := set(texts) - {s.key for s in SECTIONS[report.kind]}:
        raise DeskError(422, f"This report has no section {min(unknown)}.")
    written = {k: t for k, t in {**report.texts, **texts}.items() if t}
    if code := more.get("code", report.code):
        more["code"] = code.written(texts, report.texts)
    return _next(report, texts=written, authors=_with_author(report, by), sent_back=None, **more)


def decide(report: StoredReport, version: int, by: str, texts: dict[str, str], notes: dict[str, Note], use: list[str], keep: list[str]) -> StoredReport:
    """Writes the suggestions of the notes `use` into `texts`, the texts as they are shown, and keeps the wordings of `keep`.
    Neither says that somebody checked the text."""
    _expect(report, version, "draft")
    if {*use, *keep} - notes.keys():
        raise DeskError(409, STALE)
    written, drafted = dict(report.texts), dict(report.code.drafted)
    kept_before = [(k.part, k.hit) for k in report.code.kept_words]
    for note in sorted((notes[i] for i in use), key=lambda n: KINDS.index(n.kind)):
        if note.fix is None:
            raise DeskError(422, "This note has no suggestion.")
        if note.part not in written and note.part in unchecked_parts(report):
            last = report.code.last_texts[note.part]
            place = f"page {last.page}" if last.page else None
            drafted[note.part] = Drafted(sources=[TextSource(kind="document", title=last.source, place=place, quote=last.text)], from_last=True)
        elif note.part in report.code.by_arp(report.texts):  # kept from the last report, which a person checked
            drafted.setdefault(note.part, Drafted(sources=[], checked=True))
        leave = [*before(note, (n for n in notes.values() if n.part == note.part)), *(hit for part, hit in kept_before if part == note.part and places(hit, note.hit))]
        written[note.part] = replaced(written.get(note.part) or texts[note.part], note.hit, note.fix, leave)
    kept = [*report.code.kept_words, *(Kept(part=n.part, hit=n.hit, by=by, at=now_iso()) for n in (notes[i] for i in keep))]
    return _next(report, texts=written, authors=_with_author(report, by), sent_back=None, code=report.code.model_copy(update={"drafted": drafted, "kept_words": kept}))


def begin_draft(report: StoredReport, version: int, by: str, start: Callable[[], str], only_check: bool = False) -> StoredReport:
    """`start` queues the job and names its run; it is asked last, when nothing speaks against the draft."""
    if report.kind != "uk_code":
        raise DeskError(422, "Only the UK Stewardship Code report is drafted by ARP.")
    _expect(report, version, "draft")
    return _next(report, authors=_with_author(report, by), job=Job(run_id=start(), only_check=only_check))


def to_draft(report: StoredReport) -> list[str]:
    """The parts ARP may write: nobody wrote or checked them, and nothing stands there from the record or the last report."""
    code = report.code
    return [s.key for s in SECTIONS[report.kind] if not s.by_person and not s.follows_record
            and (s.key not in report.texts or code.unchecked(s.key, True)) and code.kept_text(s.key) is None]


def with_draft(report: StoredReport, key: str, text: str, sources: list[TextSource]) -> StoredReport:
    if key not in to_draft(report):
        return report
    drafted = {**report.code.drafted, key: Drafted(sources=sources)}
    return _next(report, texts={**report.texts, key: text}, code=report.code.model_copy(update={"drafted": drafted}))


def to_look_up(report: StoredReport, document: str) -> list[str]:
    """The parts whose last text ARP reads in this document: those without one, and those it found in another document and nobody
    checked."""
    return [k for k in PARTS if k not in report.code.last_texts or report.code.found.get(k, document) != document]


def with_last_text(report: StoredReport, key: str, last: LastText | None, document: str) -> StoredReport:
    """`None`: this document says nothing here, so what another one said goes too."""
    code = report.code
    if key not in to_look_up(report, document):
        return report
    last_texts, found = ({k: v for k, v in held.items() if k != key} for held in (code.last_texts, code.found))
    if last:
        last_texts[key], found[key] = last, document
    return _next(report, code=code.model_copy(update={"last_texts": last_texts, "found": found}))


def with_conflicts(report: StoredReport, key: str, found: list[Finding]) -> StoredReport:
    """What the last check found for this part, in place of what the one before did."""
    return _next(report, code=report.code.model_copy(update={"conflicts": {**report.code.conflicts, key: found}}))


def at_step(report: StoredReport, at: int | None) -> StoredReport:
    """`None`: the job is over."""
    return _next(report, job=None if at is None else report.job.model_copy(update={"at": at}))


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


def sign(report: StoredReport, version: int, signature: Signature) -> StoredReport:
    """The only step an approved report still takes."""
    if report.kind != "uk_code":
        raise DeskError(422, "Only the UK Stewardship Code report is signed.")
    if version != report.version:
        raise DeskError(409, STALE)
    if report.state != "approved":
        raise DeskError(409, "Only an approved report is signed.")
    if report.code is None:
        raise DeskError(422, "This report was approved before reports were signed.")
    if report.code.signature:
        raise DeskError(409, "This report is signed.")
    return _next(report, code=report.code.model_copy(update={"signature": signature}))


def copied(report: StoredReport, by: str) -> StoredReport:
    """A draft with the texts people wrote; their authors stay authors."""
    if report.state != "approved":
        raise DeskError(409, "Only an approved report gets a new version.")
    keep = report.model_dump(include={"kind", "year", "title", "audience", "portfolio_ids", "due", "texts", "case_studies"})
    code = report.code and report.code.model_copy(update={"signature": None})
    return StoredReport(**keep, code=code, authors=_with_author(report, by))


def _with_author(report: StoredReport, by: str) -> list[str]:
    return [*report.authors, *({by} - {*report.authors})]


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
