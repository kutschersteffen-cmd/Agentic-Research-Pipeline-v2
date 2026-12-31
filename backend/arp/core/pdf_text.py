"""The text of a PDF page as pypdf or PyMuPDF reads it, with raised digits kept apart from the number next to them.

Both write a footnote mark or exponent straight against its number: 2030 with mark 18 reads "203018", and mark 7 in
front of 3,700,000 reads "73,700,000". Such a number passes every quote check, so it must not get into the text.
`page_text` (pypdf) and `pymupdf_page_text` add two spaces there and change nothing else. Every caller that keeps the
plain text of a page reads it through here.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, NamedTuple

from pypdf.generic import ContentStream, NameObject

if TYPE_CHECKING:
    import pymupdf
    from pypdf import PageObject

PAGE_TEXT_VERSION = 1  # part of the parser version: bump when either function changes what it returns

_SHOW_TEXT = (b"Tj", b"TJ", b"'", b'"')
_MARK_SIZE = 0.8  # a mark is set at most this large, as a share of the number's size
_MARK_RISE = (0.1, 0.7)  # and its baseline is this far above the number's, in the same unit
_GAP = "  "  # two spaces: `arp.checks.numeric` still reads "100 114" as one number, but not "100  114"


class _Glyphs(NamedTuple):
    """Where and how large one piece of text is drawn, in page units."""

    size: float
    x: float
    y: float
    up: tuple[float, float]  # unit vector: which way is up for this text (a table can be printed sideways)

    def at(self, font_size: float) -> _Glyphs:
        return self._replace(size=self.size * abs(font_size))


def page_text(page: PageObject) -> str:
    """`page.extract_text()`, with a gap between a number and a digit raised beside it."""
    if page.get_contents() is None:
        return page.extract_text() or ""
    # "bytes" is how `extract_text` reads the stream itself; the default turns some fonts into other letters.
    content = ContentStream(page["/Contents"], page.pdf, "bytes")
    content.operations = list(_with_restated_font(content.operations))

    parts: list[str] = []
    drawn: list[_Glyphs] = []  # the pieces shown since the last `on_text`, for a font size of 1
    last: _Glyphs | None = None
    rise = 0.0
    saved: list[float] = []  # the rise belongs to the graphics state: `Q` brings back the one of its `q`

    def on_operator(operator: bytes, operands: list, cm: list[float], tm: list[float]) -> None:
        nonlocal rise
        if operator == b"Ts" and operands and isinstance(operands[0], (int, float)):  # else a damaged file
            rise = float(operands[0])
        elif operator == b"q":
            saved.append(rise)
        elif operator == b"Q" and saved:
            rise = saved.pop()
        elif operator in _SHOW_TEXT:
            drawn.append(_glyphs(cm, tm, rise))

    def on_text(text: str, _cm: object, _tm: object, _font: object, font_size: float) -> None:
        nonlocal last
        if text and drawn:
            first = drawn[0].at(font_size)
            if last and _mark_beside_number(parts[-1], last, text, first):
                parts.append(_GAP)
            last = drawn[-1].at(font_size)
        if text:
            parts.append(text)
        drawn.clear()

    original = page.raw_get("/Contents")
    page[NameObject("/Contents")] = content  # only while reading: the reader keeps its pages, so it would stay in memory
    try:
        page.extract_text(visitor_operand_after=on_operator, visitor_text=on_text)
    finally:
        page[NameObject("/Contents")] = original
    return "".join(parts)


def pymupdf_page_text(page: pymupdf.Page) -> str:
    """`page.get_text("text")`, with a gap between a number and a digit raised beside it."""
    return "".join(pymupdf_blocks(page))


def pymupdf_blocks(page: pymupdf.Page) -> list[str]:
    """The same text, one entry for each block of the page."""
    import pymupdf  # the [parsing] extra; the caller has it, as it has the page

    blocks: list[str] = []
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        parts: list[str] = []
        for line in block["lines"]:
            up = line["dir"][1], -line["dir"][0]  # y grows downwards here
            last: _Glyphs | None = None
            for span in line["spans"]:
                glyphs = _Glyphs(span["size"], *span["origin"], up)
                if last and _mark_beside_number(parts[-1], last, span["text"], glyphs):
                    parts.append(_GAP)
                parts.append(span["text"])
                last = glyphs
            parts.append("\n")
        blocks.append("".join(parts))
    return blocks


CODED_DIGIT = re.compile("[\uf030-\uf039]")
DIGIT_OF_CODE = {0xF030 + n: str(n) for n in range(10)}
_PICTURE_FONT = re.compile("dings|symbol|icon|awesome|bullet", re.I)  # there the same codes are little pictures


def digits_are_coded(page: pymupdf.Page) -> bool:
    """Whether the page holds digits that its font files under private codes: the page shows "9.364", its text says "9." and three
    unreadable signs. `text.translate(DIGIT_OF_CODE)` reads them, at the same length."""
    if not CODED_DIGIT.search(page.get_text()):
        return False
    spans = [s for b in page.get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"] if CODED_DIGIT.search(s["text"])]
    return not any(_PICTURE_FONT.search(s["font"]) for s in spans)


def _with_restated_font(operations: list) -> Iterator[tuple]:
    """Repeats the current font after each text matrix with another scale. It draws the same page, but pypdf hands over
    its text at every font operator, so a mark that is only scaled down by the matrix (Adobe software does this) arrives
    on its own. Not after every matrix: pypdf puts the pieces of a right-to-left line in order before it hands them over."""
    font, saved, scale = None, [], [1, 0, 0, 1]
    for operands, operator in operations:
        yield operands, operator
        if operator == b"Tf":
            font = operands
        elif operator == b"q":
            saved.append(font)
        elif operator == b"Q" and saved:
            font = saved.pop()
        elif operator == b"Tm" and operands[:4] != scale:
            scale = operands[:4]
            if font:
                yield font, b"Tf"


def _glyphs(cm: list[float], tm: list[float], rise: float) -> _Glyphs:
    up_x, up_y = tm[2] * cm[0] + tm[3] * cm[2], tm[2] * cm[1] + tm[3] * cm[3]
    scale = math.hypot(up_x, up_y) or 1.0
    return _Glyphs(size=scale, x=tm[4] * cm[0] + tm[5] * cm[2] + cm[4] + rise * up_x,
                   y=tm[4] * cm[1] + tm[5] * cm[3] + cm[5] + rise * up_y, up=(up_x / scale, up_y / scale))


def _mark_beside_number(left: str, left_glyphs: _Glyphs, right: str, right_glyphs: _Glyphs) -> bool:
    return left[-1:].isdigit() and right[:1].isdigit() and (
        _raised(right_glyphs, left_glyphs) or _raised(left_glyphs, right_glyphs))


def _raised(mark: _Glyphs, number: _Glyphs) -> bool:
    rise = (mark.x - number.x) * number.up[0] + (mark.y - number.y) * number.up[1]
    low, high = _MARK_RISE
    return mark.size <= _MARK_SIZE * number.size and low * number.size < rise < high * number.size
