"""The sheet of a one-page file (spec engagement-case-studies, slice 2): what a case study page, a cover and a contents page say,
in the order the three writers (`one_page_pptx`, `one_page_docx`, `one_page_pdf`) draw it and the release check reads it back.

A case study is a `ReportContent` of `fast-rfp-and-reports` (texts as `Quoted`, every figure a `Num`); `sheet_of` turns it into
plain text per slot. The writers draw only what a sheet holds, so the check compares a file with the same sheets."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from arp.reporting.standard.content import ReportContent, cell_text, sentence_text, table_of

LEFT = ("Reason", "Goal", "Next step")
FIGURE_HEADING = "Before and after"
CHAR_WIDTH = 0.55  # of the font size: wider than the real text, so an estimate that fits is safe
LINE_HEIGHT = 1.25
BODY, SMALL, MIN_SIZE = 10.0, 9.0, 9.0  # point sizes of the text; nothing is smaller than MIN_SIZE


@dataclass(frozen=True)
class Sheet:
    kind: str  # "case", "cover" or "contents"
    title: str
    subtitle: str = ""
    left: tuple[tuple[str, tuple[str, ...]], ...] = ()  # heading and paragraphs: reason, goal, next step
    timeline: tuple[tuple[str, str], ...] = ()  # date and entry
    result: tuple[str, ...] = ()
    figure: tuple[tuple[str, str, str], ...] = ()  # year, value and source, before and after
    change: str = ""
    lines: tuple[str, ...] = ()  # cover and contents
    closing: str = ""

    def pieces(self) -> list[str]:
        """Every text of the sheet, in reading order."""
        out = [self.title, self.subtitle]
        for heading, paragraphs in self.left:
            out += [heading, *paragraphs]
        out += [*(t for row in self.timeline for t in row if t), *self.result]
        out += [t for row in self.figure for t in row] + [self.change, *self.lines, self.closing]
        return [t for t in out if t]


def sheet_of(content: ReportContent) -> Sheet:
    """A case study page from its content: the sections by their heading."""
    by = {s.heading: s for s in content.sections}

    def paragraphs(heading: str) -> tuple[str, ...]:
        return tuple(sentence_text(s) for s in by[heading].sentences)

    timeline = by["Timeline"]
    rows = tuple((cell_text(r[0]), cell_text(r[1])) for r in timeline.table.rows) if timeline.table else ()
    rows += tuple(("", sentence_text(s)) for s in timeline.sentences)
    figure = by[FIGURE_HEADING]
    table = table_of(figure)
    return Sheet(
        "case", content.title, content.subtitle, tuple((h, paragraphs(h)) for h in LEFT), rows, paragraphs("Result"),
        tuple((cell_text(r[0]), cell_text(r[1]), cell_text(r[2])) for r in table.rows) if table else (),
        " ".join(sentence_text(s) for s in figure.sentences), closing=sentence_text(content.closing),
    )  # fmt: skip


# ---- does a text fit its slot --------------------------------------------------------------------------------------------


def lines_of(text: str, width: float, size: float) -> int:
    return max(1, ceil(len(text) * CHAR_WIDTH * size / width))


def height_of(paragraphs: list[str] | tuple[str, ...], width: float, size: float, gap: float = 3) -> float:
    """The height in points that `paragraphs` take in a box `width` points wide, at most."""
    return sum(lines_of(p, width, size) for p in paragraphs) * size * LINE_HEIGHT + gap * max(len(paragraphs) - 1, 0)


def timeline_paragraphs(sheet: Sheet) -> list[str]:
    return [f"{d}  {t}".strip() for d, t in sheet.timeline]


def slot_paragraphs(sheet: Sheet) -> dict[str, list[str]]:
    """The paragraphs of each slot with its heading, by the slot's name."""
    out = {h.lower().replace(" ", "_"): [h, *p] for h, p in sheet.left}
    out["timeline"] = ["Timeline", *timeline_paragraphs(sheet)]
    out["result"] = ["Result", *sheet.result]
    return out
