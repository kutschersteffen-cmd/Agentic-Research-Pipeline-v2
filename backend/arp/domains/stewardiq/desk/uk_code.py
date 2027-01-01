"""The report under the UK Stewardship Code as one document (spec `uk-stewardship-report`): which part is written every year
and which is kept until something changes, the texts of the last report beside it, and the signature at the end. Pure
functions; `reports.py` loads and stores."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_charts import ReportChart, first_charts
from arp.domains.stewardiq.desk.report_key_votes import KeyVote, KeyVoteLine
from arp.domains.stewardiq.desk.report_sections import SECTIONS, UK_CODE, UK_CODE_ASKS, Rhythm
from arp.domains.stewardiq.desk.uk_code_notes import Finding, Kept, Note, numbers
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


class TextSource(BaseModel):
    """What a text ARP drafted rests on, as it stood on the day of the draft."""

    kind: Literal["entry", "document", "figure", "case_study"]
    title: str
    place: str | None = None  # the page, or the day of a figure or an approved answer
    quote: str | None = None
    value: str | None = None  # of a figure


class Drafted(BaseModel):
    """A text that began as a draft by ARP, also after a person edited it."""

    sources: list[TextSource]
    checked: bool = False
    from_last: bool = False  # it is the text ARP found in the last report, with a suggestion used


class StoredCode(BaseModel):
    rhythms: dict[str, Rhythm] = {}  # what a person chose instead of the proposal
    last_texts: dict[str, LastText] = {}
    eligible_items: int | None = None  # the items we could have voted on: no source knows them, a person enters them
    signature: Signature | None = None
    drafted: dict[str, Drafted] = {}
    found: dict[str, str] = {}  # last texts ARP found in a document and nobody checked yet, with the mark of that document
    last_drafted: list[str] = []  # last texts that began as a draft by ARP in the report they stood in
    conflicts: dict[str, list[Finding]] = {}  # by part, as the last check found them
    kept_words: list[Kept] = []
    charts: list[ReportChart] = []
    key_votes: list[KeyVote] = []

    def rhythm(self, key: str) -> Rhythm:
        return self.rhythms.get(key, PARTS[key].rhythm)

    def kept_text(self, key: str) -> str | None:
        """What stood in the last report, for a part that only changes when something changed. A part that follows the record
        never keeps it: last year's figures are not this year's."""
        last = self.last_texts.get(key)
        return last.text if last and not PARTS[key].follows_record and self.rhythm(key) == "on_change" else None

    def unchecked(self, key: str, stored: bool) -> bool:
        """`stored`: the report has a text of its own here; else its text is the last one."""
        return (key in self.drafted and not self.drafted[key].checked) if stored else key in self.found and self.kept_text(key) is not None

    def numbers_of(self, key: str) -> set[str]:
        """The numbers that stand in the sources of this part and in the last report."""
        sources = self.drafted[key].sources if key in self.drafted else []
        return numbers("\n".join([*(f"{s.quote}\n{s.value}" for s in sources), *(t.text for t in self.last_texts.values())]))

    def by_arp(self, stored: Collection[str]) -> set[str]:
        """The parts whose text began as a draft by ARP, for this report or for the one it is kept from."""
        return {*(k for k, d in self.drafted.items() if not d.from_last), *(k for k in self.last_drafted if k not in stored and self.kept_text(k))}

    def written(self, texts: dict[str, str], stored: Collection[str]) -> StoredCode:
        """A person wrote these texts, which settles them; an empty one is no draft by ARP any more, and one that takes over or
        edits what ARP drafted for the last report still is."""
        begun = self.by_arp(stored) | {k for k in self.last_drafted if texts.get(k) == self.last_texts[k].text}
        kept = {k: d.model_copy(update={"checked": True}) if k in texts else d for k, d in self.drafted.items() if texts.get(k, "-")}
        taken = {k: Drafted(sources=[], checked=True) for k, text in texts.items() if text and k in begun and k not in kept}
        return self.model_copy(update={"drafted": kept | taken})

    def confirmed(self, keys: list[str], stored: set[str]) -> StoredCode:
        """A person checked the texts of these parts as they are."""
        marked = {k: d.model_copy(update={"checked": True}) if k in stored & {*keys} else d for k, d in self.drafted.items()}
        return self.model_copy(update={"drafted": marked, "found": {k: d for k, d in self.found.items() if k in stored or k not in keys}})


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
    unchecked: bool = False  # ARP wrote or found it and nobody checked it
    last: LastText | None
    segments: list[Segment]  # the last text and this one, word by word; empty without both
    same_pct: int | None
    sources: list[TextSource] = []
    own_words_pct: int | None = None  # the words of the text that stand in its quotes or in the last text; null without sources


class Drafting(BaseModel):
    steps: list[str]
    at: int  # the step ARP is on


class Requirement(BaseModel):
    """What the Financial Reporting Council expects, and whether the parts that answer it have no open point."""

    text: str
    parts: list[str]
    met: bool


class CodeView(BaseModel):
    """What the page shows of a report under the UK Code beside its texts."""

    sections: list[CodeGroup]
    parts: list[CodePart]
    eligible_items: int | None
    signature: Signature | None
    drafting: Drafting | None = None  # while ARP writes
    draft_failed: bool = False  # the last draft ended without a text
    check_failed: bool = False  # the last search for contradictions ended without an answer
    notes: list[Note] = []  # of a draft only
    requirements: list[Requirement] = []
    charts: list[ReportChart] = []
    key_votes: list[KeyVoteLine] = []


def started_from(earlier: tuple[str, dict[str, str], StoredCode | None, set[str]] | None) -> StoredCode:
    """The code of a new report; `earlier` is the title, the texts and the code of the last approved one, and its parts by ARP."""
    if earlier is None:
        return StoredCode(charts=first_charts())
    title, texts, code, by_arp = earlier
    last = {k: LastText(text=t, source=title) for k, t in texts.items() if t and k in PARTS}
    return StoredCode(last_texts=last, rhythms=code.rhythms if code else {}, charts=(code and code.charts) or first_charts(), last_drafted=sorted(by_arp & last.keys()))


def with_rhythms(code: StoredCode, chosen: list[PartRhythm]) -> StoredCode:
    known(c.key for c in chosen)
    if bound := [c.key for c in chosen if PARTS[c.key].follows_record]:
        raise DeskError(422, f"{PARTS[bound[0]].title} follows the record, so it is written every year.")
    return code.model_copy(update={"rhythms": {**code.rhythms, **{c.key: c.rhythm for c in chosen}}})


def known(keys: Iterable[str]) -> None:
    if unknown := {*keys} - PARTS.keys():
        raise DeskError(422, f"This report has no section {min(unknown)}.")


def view(code: StoredCode, texts: dict[str, str], unchecked: list[str]) -> CodeView:
    groups = [CodeGroup(key=s.key, title=s.title, short=s.short, parts=[p.key for p in s.parts]) for s in UK_CODE]
    parts = [_part(code, key, texts[key], key in unchecked) for key in PARTS]
    return CodeView(sections=groups, parts=parts, eligible_items=code.eligible_items, signature=code.signature, charts=code.charts)


def _part(code: StoredCode, key: str, text: str, unchecked: bool) -> CodePart:
    last = code.last_texts.get(key)
    segments, same = compare(last.text, text) if last and text else ([], None)
    sources = code.drafted[key].sources if key in code.drafted else []
    return CodePart(
        key=key, title=PARTS[key].title, question=PARTS[key].question, rhythm=code.rhythm(key), follows_record=PARTS[key].follows_record,
        kept=bool(last) and text == last.text, unchecked=unchecked, last=last, segments=segments, same_pct=same, sources=sources,
        own_words_pct=own_words_pct(text, [s.quote for s in sources if s.quote] + ([last.text] if last else [])) if sources else None)


def requirements(open_parts: set[str]) -> list[Requirement]:
    return [Requirement(text=text, parts=list(parts), met=not open_parts & {*parts}) for text, parts in UK_CODE_ASKS]


def own_words_pct(text: str, own: list[str]) -> int:
    """The share of the words of `text` that stand in `own`, our own wording, in the same order."""
    runs, _ = compare(" ".join(own), text)
    kept, words = sum(len(r["text"].split()) for r in runs if r["change"] == "kept"), len(text.split())
    return (200 * kept + words) // (2 * words)
