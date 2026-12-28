"""The targeted second look: a rule says what does not fit and what it suspects; this searches the report for the sentence that
settles the question, near the figure first and in the whole report last. Without a model.

The open_point alone proves nothing, and neither does a sentence alone: a question is settled when a sentence near the figure says what
the rule suspects. Every place is searched for all answers, not only the suspected one, and a place that says something else, or two
things, ends the search. That case goes to a person, who sees what was suspected, where the search looked and what it found."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from arp.checks.numeric import candidates
from arp.core.pdf_text import pymupdf_blocks
from arp.extraction.page_layout import PageLayout, read_layout
from arp.extraction.page_rules import answers_said

ANYWHERE = "whole report"
MAX_SENTENCE = 600  # characters: more is a table or a whole column that ran together
METHOD = re.compile(r"methodolog|calculation (?:approach|method|basis)|how we (?:calculate|measure)|basis of (?:preparation|calculation)|assumptions|methodik|"
                    r"berechnungs|m[ée]thode de calcul|m[ée]thodologi|metodolog|criteri di calcolo", re.IGNORECASE)
_NAMES = {"span": "the period", "share": "the part of the project"}
_SCALES = (1, 1e-3, 1e-6, 1e3, 1e-9)
_END = re.compile(r"(?<=[.!?:;])\s+(?=[A-ZÄÖÜÉ0-9“\"(*])|\s*[•●▪]\s*")


@dataclass(frozen=True)
class OpenPoint:
    """What a rule believes is wrong with a figure's reading."""

    question: str  # a key of DISTINGUISH, e.g. "span"
    suspected: str  # the answer that would make the figures fit, e.g. "total"
    why: str


@dataclass(frozen=True)
class Evidence:
    answer: str
    quote: str
    page: int
    place: str


@dataclass(frozen=True)
class Round:
    place: str
    pages: list[int]
    found: list[Evidence]


@dataclass
class SecondLook:
    open_point: OpenPoint
    rounds: list[Round] = field(default_factory=list)

    @property
    def settled(self) -> Evidence | None:
        """The sentence that says what was suspected. One from anywhere in the report is only a hint: it can be about other figures."""
        last = self.rounds[-1] if self.rounds else None
        agreed = last is not None and last.place != ANYWHERE and {e.answer for e in last.found} == {self.open_point.suspected}
        return last.found[0] if agreed else None

    def summary(self) -> str:
        """One sentence for the person or the log."""
        if self.settled:
            return f"Page {self.settled.page} says so ({self.settled.place}): “{self.settled.quote}”"
        searched = f"Searched for {_NAMES.get(self.open_point.question, self.open_point.question)}: {', '.join(r.place for r in self.rounds)}"
        if hint := next((e for r in self.rounds for e in r.found), None):
            return f"{searched}. Page {hint.page} says {hint.answer.replace('_', ' ')}: “{hint.quote}”"
        return f"{searched}. No sentence says which"


class Report:
    """The sentences of one PDF, page by page."""

    def __init__(self, path: str):
        import pymupdf

        self.path = path
        with pymupdf.open(path) as pdf:
            self.pages = [[s for block in pymupdf_blocks(page) for s in _sentences(block)] for page in pdf]

    def layout(self, page: int) -> PageLayout | None:
        return read_layout(self.path, page)


def _sentences(block: str) -> list[str]:
    text = re.sub(r"-\n(?=[a-zäöü])", "", block)
    return [s for part in _END.split(" ".join(text.split())) if part and len(s := part.strip()) <= MAX_SENTENCE and re.search(r"[^\W\d]{3}", s)]


def printed_as(report: Report, page: int, value: float) -> float:
    """The number the page prints for a value that was converted: 80,000 t can stand there as 80."""
    layout = report.layout(page)
    return next((value * scale for scale in _SCALES if layout and layout.places_of(value * scale)), value)


def second_look(report: Report, page: int, value: float, open_point: OpenPoint, about: Callable[[str], bool]) -> SecondLook:
    """Searches place after place until one settles the question. `about`: what a sentence away from the figure must speak of."""
    look = SecondLook(open_point)
    for place, sentences in _places(report, page, value, about):
        found = [Evidence(answer, text, at, place) for at, text in sentences for answer in answers_said(open_point.question, text)]
        look.rounds.append(Round(place, sorted({at for at, _ in sentences}), found))
        if found:
            break  # a place further away cannot say better what the figure means
    return look


def said_at_the_figure(report: Report, page: int, value: float, question: str) -> Evidence | None:
    """What the footnote, the column heading or the sentence of the number itself says, when it says one thing. It needs no doubt."""
    here = report.pages[page - 1] if 1 <= page <= len(report.pages) else []
    for place, sentences in _at_the_figure(report.layout(page), here, page, value):
        found = [Evidence(answer, text, page, place) for _, text in sentences for answer in answers_said(question, text)]
        if found:
            return found[0] if len({e.answer for e in found}) == 1 else None
    return None


def _at_the_figure(layout: PageLayout | None, here: list[str], page: int, value: float) -> Iterator[tuple[str, list[tuple[int, str]]]]:
    yield "footnote at the figure", [(page, n.text) for n in layout.notes_of(value)] if layout else []
    yield "sentence with the figure", [(page, s) for s in here if any(math.isclose(abs(value), n, rel_tol=1e-9) for n in candidates(s))]
    yield "heading of the column", [(page, text) for text in (layout.headings_of(value) if layout else [])]


def _places(report: Report, page: int, value: float, about: Callable[[str], bool]) -> Iterator[tuple[str, list[tuple[int, str]]]]:
    layout = report.layout(page)
    here = report.pages[page - 1] if 1 <= page <= len(report.pages) else []
    yield from _at_the_figure(layout, here, page, value)
    yield "same page", [(page, s) for s in here if about(s)]
    method = {n for n, sentences in enumerate(report.pages, 1) if n != page and any(METHOD.search(s) for s in sentences)}
    yield "method pages", [(n, s) for n in sorted(method) for s in report.pages[n - 1] if about(s)]
    yield ANYWHERE, [(n, s) for n, sentences in enumerate(report.pages, 1) if n != page and n not in method for s in sentences if about(s)]
