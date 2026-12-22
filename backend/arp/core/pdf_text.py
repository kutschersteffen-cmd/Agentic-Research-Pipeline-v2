"""The text of a PDF page as pypdf reads it, with raised digits kept apart from the number next to them.

pypdf writes a footnote mark or exponent straight against its number: 2030 with mark 18 reads "203018", and mark 7 in
front of 3,700,000 reads "73,700,000". Such a number passes every quote check, so it must not get into the text.
`page_text` adds two spaces there and changes nothing else. Every caller that keeps pypdf text reads it through here.
"""
from __future__ import annotations

import math
from collections.abc import Iterator
from typing import TYPE_CHECKING, NamedTuple

from pypdf.generic import ContentStream, NameObject

if TYPE_CHECKING:
    from pypdf import PageObject

PAGE_TEXT_VERSION = 1  # part of the parser version: bump when `page_text` changes what it returns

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
            if last and parts[-1][-1].isdigit() and text[0].isdigit() and (_raised(first, last) or _raised(last, first)):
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


def _raised(mark: _Glyphs, number: _Glyphs) -> bool:
    rise = (mark.x - number.x) * number.up[0] + (mark.y - number.y) * number.up[1]
    low, high = _MARK_RISE
    return mark.size <= _MARK_SIZE * number.size and low * number.size < rise < high * number.size
