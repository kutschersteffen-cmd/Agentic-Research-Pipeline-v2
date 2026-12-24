"""A shareholder meeting on the desk (spec `engagement-desk`, slice 5): the text of a file, the questions in a text, and
storing the meeting as one contact per theme."""

from __future__ import annotations

import io
import re
import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

from arp.db.postgres_models import StwEngagementModel
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.contact_log import ContactIn, DatedText, OptionalText, PointIn, Text, store_contact
from arp.domains.stewardiq.desk.engagement_actions import Desk, LockedCompany
from arp.domains.stewardiq.desk.engagements import open_on_theme, today
from arp.domains.stewardiq.desk.lists import Change, DeskError, EngagementLists, entry_of, this_year
from arp.domains.stewardiq.desk.themes import ThemeId

MAX_FILE_BYTES = 20_000_000
UNREADABLE = "This file has no readable text. Paste the text instead."
_MARK = re.compile(r"^\s*(?:\(?\d{1,3}[.)]|\d{1,3}\s*[-–:]|[-–•*·▪])\s+")
_NUMBER_AFTER_QUESTION = re.compile(r"\?\s+(?=\(?\d{1,3}[.)]\s)")
_SENTENCE_END = re.compile(r"(?<=[?!])\s+|(\S+)(?<=\.)\s+(?=[^\Wa-z\d_]|[\"“„¿(])")
_NOT_THE_END = re.compile(r"\W*(?:\d{1,2}|[^\W\d_]|(?:\w\.)+\w|mr|mrs|ms|dr|prof|st|nr|no|art|abs|sec|fig|vs|inc|ltd|corp|co|approx|ca|bzw)\.", re.IGNORECASE)


class QuestionIn(PointIn):
    theme_id: ThemeId


class AddThemes(BaseModel):
    """Themes the company was not on the list for."""

    themes: Annotated[list[ThemeId], Field(min_length=1)]
    reason: Text


class MeetingIn(BaseModel):
    company_uuid: uuid.UUID
    date: date
    title: Text = "Shareholder meeting"
    summary: Text
    with_whom: OptionalText = None
    statement: str | None = None
    questions: list[QuestionIn] = []
    themes: Annotated[list[ThemeId], Field(min_length=1)]
    add_to_list: AddThemes | None = None
    next_step: DatedText | None = None
    steps_done: list[ThemeId] = []  # themes of the meeting whose step planned before is done

    @model_validator(mode="after")
    def _themes_fit(self) -> MeetingIn:
        self.themes = list(dict.fromkeys(self.themes))
        if not {q.theme_id for q in self.questions} <= set(self.themes):
            raise ValueError("A question has a theme that is not among the themes of the meeting.")
        if self.add_to_list and not set(self.add_to_list.themes) <= set(self.themes):
            raise ValueError("Only a theme of the meeting can be added to the list.")
        if self.add_to_list and self.date.year != this_year():
            raise ValueError("Only a meeting of this year can add a theme to this year's list.")
        if self.date > today():
            raise ValueError("The date of a contact cannot be in the future.")
        return self


class StoredTheme(BaseModel):
    theme_id: ThemeId
    contact_id: str
    engagement_id: str


def file_text(data: bytes, file_name: str) -> str:
    """The text of a Word, PDF or text file."""
    try:
        text = _READERS[file_name.rsplit(".", 1)[-1].lower()](data)
    except Exception:  # noqa: BLE001 - a damaged file fails anywhere inside its reader
        text = ""
    if not text.strip():
        raise DeskError(422, UNREADABLE)
    return text


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    from arp.core.pdf_text import page_text

    return "\n".join(page_text(page) for page in PdfReader(io.BytesIO(data)).pages)


def _docx_text(data: bytes) -> str:
    from docx import Document

    from arp.core.zip_guard import check_zip

    def words(paragraph) -> str:
        numbered = paragraph._p.pPr is not None and paragraph._p.pPr.numPr is not None
        return ("- " if numbered and paragraph.text.strip() else "") + paragraph.text  # Word keeps the number apart from the text

    check_zip(data)
    document = Document(io.BytesIO(data))
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    return "\n".join([*(words(p) for p in document.paragraphs), *cells])


_READERS = {"pdf": _pdf_text, "docx": _docx_text, "txt": lambda data: data.decode("utf-8-sig", errors="strict")}


def split_questions(text: str) -> list[str]:
    """Each numbered line or bullet with the lines that go on from it; elsewhere each sentence that ends in `?`."""
    found: list[str] = []
    loose: list[str] = []
    inside = False  # the last question goes on until an empty line
    for line in _NUMBER_AFTER_QUESTION.sub("?\n", text).splitlines():
        if mark := _MARK.match(line):
            found += _asked(loose)
            loose = []
            found.append(line[mark.end():].strip())
            inside = True
        elif inside and line.strip():
            found[-1] = f"{found[-1]} {line.strip()}"
        else:
            inside = False
            loose.append(line)
    return [q for q in found + _asked(loose) if q]


def _asked(lines: list[str]) -> list[str]:
    paragraphs = re.split(r"\n\s*\n", "\n".join(lines))
    return [" ".join(s.split()) for p in paragraphs for s in _sentences(p) if s.endswith("?")]


def _sentences(text: str) -> list[str]:
    """A full stop ends one only before a capital, and not after an abbreviation or a day (`31. Dezember`): a question that
    keeps too much is easier to correct than one that lost its beginning."""
    ends = [m.end() for m in _SENTENCE_END.finditer(text) if not (m[1] and _NOT_THE_END.fullmatch(m[1]))]
    return [text[a:b].strip() for a, b in zip([0, *ends], [*ends, len(text)], strict=True)]


def save_meeting(desk: Desk, body: MeetingIn) -> list[StoredTheme]:
    """One contact per theme on its open engagement, or on a new one; all of them, and the change of the list, or nothing."""
    with desk.company(body.company_uuid) as company:
        entry = entry_of(company.session, this_year(), str(body.company_uuid))
        lead = (entry and entry.lead) or desk.by
        shared_id = str(uuid.uuid4()) if len(body.themes) > 1 else None
        stored = [_store(desk, company, body, theme_id, lead, shared_id) for theme_id in body.themes]
        if body.add_to_list:
            change = Change(by=desk.by, reason=body.add_to_list.reason)
            EngagementLists(desk.store.dsn).add_themes(company.session, this_year(), str(body.company_uuid), body.add_to_list.themes, change)
    for contact in stored:
        CaseStudies(desk.store.dsn, desk.store).after_change(contact.engagement_id, body.title)
    return stored


def _store(desk: Desk, company: LockedCompany, body: MeetingIn, theme_id: ThemeId, lead: str, shared_id: str | None) -> StoredTheme:
    engagement_id = open_on_theme(company.session, str(company.company_uuid), theme_id)
    if engagement_id is None:
        engagement = desk.start_on(company, theme_id, lead)
        engagement.log("started", "Started with a shareholder meeting")
        engagement_id = engagement.row.engagement_id
    points = [PointIn(question=q.question, answer=q.answer) for q in body.questions if q.theme_id == theme_id]
    contact = ContactIn(
        engagement_id=engagement_id, kind="shareholder_meeting", date=body.date, title=body.title, summary=body.summary, with_whom=body.with_whom,
        points=points, answered=any(p.answer for p in points), sent_text=body.statement, shared_id=shared_id,
        next_step=body.next_step if theme_id == body.themes[0] else None,  # one step, so it waits once
        next_step_done=theme_id in body.steps_done)
    company_id = company.session.get(StwEngagementModel, engagement_id).company_id
    return StoredTheme(theme_id=theme_id, engagement_id=engagement_id, contact_id=store_contact(desk.store, company_id, contact, desk.by))
