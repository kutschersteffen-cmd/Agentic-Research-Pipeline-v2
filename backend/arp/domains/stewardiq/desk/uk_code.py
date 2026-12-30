"""The report under the UK Stewardship Code as one document (spec `uk-stewardship-report`): which part is written every year
and which is kept until something changes, the texts of the last report beside it, and the signature at the end. Pure
functions; `reports.py` loads and stores."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_sections import SECTIONS, UK_CODE, Rhythm
from arp.rfp.compare import compare

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
PARTS = {p.key: p for p in SECTIONS["uk_code"]}


class LastText(BaseModel):
    text: str
    source: str  # the title of the report it stood in
    page: int | None = None


class Signature(BaseModel):
    body: Name  # the governing body that approved the report
    approved_on: date
    name: Name
    role: Literal["Chair", "Chief Executive", "Chief Investment Officer"]


class StoredCode(BaseModel):
    rhythms: dict[str, Rhythm] = {}  # what a person chose instead of the proposal
    last_texts: dict[str, LastText] = {}
    eligible_items: int | None = None  # the items we could have voted on: no source knows them, a person enters them
    signature: Signature | None = None

    def rhythm(self, key: str) -> Rhythm:
        return self.rhythms.get(key, PARTS[key].rhythm)

    def kept_text(self, key: str) -> str | None:
        """What stood in the last report, for a part that only changes when something changed. A part that follows the record
        never keeps it: last year's figures are not this year's."""
        last = self.last_texts.get(key)
        return last.text if last and not PARTS[key].follows_record and self.rhythm(key) == "on_change" else None


class PartRhythm(BaseModel):
    key: str
    rhythm: Rhythm


class CodeGroup(BaseModel):
    key: str
    title: str
    short: str
    parts: list[str]


class Segment(BaseModel):
    text: str
    change: Literal["kept", "added", "removed"]


class CodePart(BaseModel):
    key: str
    title: str
    question: str
    rhythm: Rhythm
    follows_record: bool  # written from the record of the year, so it has no rhythm to choose
    kept: bool  # its text is the last one, unchanged
    last: LastText | None
    segments: list[Segment]  # the last text and this one, word by word; empty without both
    same_pct: int | None


class CodeView(BaseModel):
    """What the page shows of a report under the UK Code beside its texts."""

    sections: list[CodeGroup]
    parts: list[CodePart]
    eligible_items: int | None
    signature: Signature | None


def started_from(earlier: tuple[str, dict[str, str], StoredCode | None] | None) -> StoredCode:
    """The code of a new report; `earlier` is the title, the texts and the code of the last approved one."""
    if earlier is None:
        return StoredCode()
    title, texts, code = earlier
    last = {k: LastText(text=t, source=title) for k, t in texts.items() if t and k in PARTS}
    return StoredCode(last_texts=last, rhythms=code.rhythms if code else {})


def with_rhythms(code: StoredCode, chosen: list[PartRhythm]) -> StoredCode:
    if unknown := {c.key for c in chosen} - PARTS.keys():
        raise DeskError(422, f"This report has no section {min(unknown)}.")
    if bound := [c.key for c in chosen if PARTS[c.key].follows_record]:
        raise DeskError(422, f"{PARTS[bound[0]].title} follows the record, so it is written every year.")
    return code.model_copy(update={"rhythms": {**code.rhythms, **{c.key: c.rhythm for c in chosen}}})


def view(code: StoredCode, texts: dict[str, str]) -> CodeView:
    groups = [CodeGroup(key=s.key, title=s.title, short=s.short, parts=[p.key for p in s.parts]) for s in UK_CODE]
    return CodeView(sections=groups, parts=[_part(code, key, texts[key]) for key in PARTS], eligible_items=code.eligible_items, signature=code.signature)


def _part(code: StoredCode, key: str, text: str) -> CodePart:
    last = code.last_texts.get(key)
    segments, same = compare(last.text, text) if last and text else ([], None)
    return CodePart(
        key=key, title=PARTS[key].title, question=PARTS[key].question, rhythm=code.rhythm(key), follows_record=PARTS[key].follows_record,
        kept=bool(last) and text == last.text,
        last=last, segments=segments, same_pct=same)
