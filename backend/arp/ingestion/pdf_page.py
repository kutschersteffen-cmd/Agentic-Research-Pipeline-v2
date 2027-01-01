"""One PDF page as a PNG, and where a piece of text sits on it.

Boxes come from the PDF's own text layer at view time (pdfium search), not from the parse: the stored
text is Docling markdown, whose offsets don't map back onto the page, and this way every stored
document gets boxes without a re-parse."""

from __future__ import annotations

import hashlib
import io
import re
import threading
from functools import lru_cache

try:
    from docling.utils.locks import pypdfium2_lock
except ImportError:  # optional extra: arp[parsing]
    pypdfium2_lock = threading.Lock()

FULL_SCALE = 2.0  # 144 dpi: table digits stay legible, the image stays under the model's size limit
THUMB_SCALE = 0.25  # 18 dpi: a strip thumbnail, a few KB
_MAX_BOXES = 50  # lines
_MIN_FOUND = 12  # letters and digits a text needs before its page is looked for
_MARKDOWN = re.compile(r"[|*#]+")
_NUMBER = re.compile(r"\d+(?:[.,'\u00a0 ]\d{3})*(?:[.,]\d+)?")  # "1 234,5" is one number, "1 1,234" two
_YEAR = re.compile(r"(19|20)\d\d")


def render_page(pdf_path: str | bytes, page: int, scale: float = FULL_SCALE) -> bytes | None:
    """1-indexed `page` as PNG bytes (`scale` 1.0 = 72 dpi); None when the page doesn't exist."""
    import pypdfium2  # docling's own PDF backend, so always installed

    with pypdfium2_lock:  # pdfium is not thread-safe; docling's own lock also guards its parses
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            if not 1 <= page <= len(pdf):
                return None
            buf = io.BytesIO()
            pdf[page - 1].render(scale=scale).to_pil().save(buf, format="PNG")
            return buf.getvalue()
        finally:
            pdf.close()


def _needles(text: str) -> list[str]:
    """The whole text first; failing that, its numbers (a markdown table cell rarely matches the
    PDF's text run as a whole, its figures do). Short numbers and years would match everywhere."""
    whole = " ".join(_MARKDOWN.sub(" ", text).split())
    numbers = [n.strip() for n in _NUMBER.findall(whole)]
    return [whole, *dict.fromkeys(n for n in numbers if sum(c.isdigit() for c in n) >= 3 and not _YEAR.fullmatch(n))]


def find_boxes(pdf_path: str | bytes, page: int, text: str) -> list[dict]:
    """Boxes around `text` on the 1-indexed page, one per line, as fractions of the page (top-left origin):
    [{"l", "t", "r", "b"}]. The whole text if it matches, else by its letters and digits alone, else every match of its
    numbers. Empty when the page doesn't exist or nothing matches."""
    import pypdfium2

    with pypdfium2_lock:  # pdfium is not thread-safe; docling's own lock also guards its parses
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            if not 1 <= page <= len(pdf):
                return []
            p = pdf[page - 1]
            rotation = p.get_rotation()
            w, h = p.get_size()  # as displayed, so swapped on a quarter-turned page
            if rotation in (90, 270):
                w, h = h, w
            tp = p.get_textpage()
            whole, *numbers = _needles(text)
            hits = (_search(tp, whole) or _solid_search(tp, whole)) if whole else []
            if not hits:
                hits = [hit for n in numbers for hit in _search(tp, n)]
            found = [b for hit in hits for b in _line_boxes(tp, hit, w, h)]
            return [_rotated(b, rotation) for b in found[:_MAX_BOXES]]
        finally:
            pdf.close()


def _solid(text: str) -> str:
    """Letters and digits only, in lower case: a line break, a hyphen or a curly quote in the PDF does not hide the text."""
    return "".join(c for c in text.casefold() if c.isalnum())


class _Pages:
    """The text of every page of one PDF, read once; equal bytes are the same PDF."""

    def __init__(self, data: bytes) -> None:
        self.data, self.key = data, hashlib.sha256(data).digest()

    def __hash__(self) -> int:
        return hash(self.key)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Pages) and self.key == other.key


@lru_cache(maxsize=4)  # the next citation is often of the same report
def _page_texts(pdf: _Pages) -> tuple[str, ...]:
    import pypdfium2

    with pypdfium2_lock:  # pdfium is not thread-safe; docling's own lock also guards its parses
        doc = pypdfium2.PdfDocument(pdf.data)
        try:
            return tuple(_solid(doc[i].get_textpage().get_text_range()) for i in range(len(doc)))
        finally:
            doc.close()


def page_count(data: bytes) -> int:
    import pypdfium2

    with pypdfium2_lock:
        doc = pypdfium2.PdfDocument(data)
        try:
            return len(doc)
        finally:
            doc.close()


def find_page(data: bytes, text: str, cited: int | None = None) -> int | None:
    """The 1-indexed page `text` stands on: the cited page when it is there, else the first that has it; a text that runs over
    a page break counts for the page it starts on. None when no page has it. Too short a text would match by chance, so it
    counts on the cited page only."""
    wanted = _solid(_MARKDOWN.sub(" ", text))
    if not wanted:
        return None
    pages = _page_texts(_Pages(data))
    if cited is not None and 1 <= cited <= len(pages) and wanted in pages[cited - 1]:
        return cited
    if len(wanted) < _MIN_FOUND:
        return None
    for i, page in enumerate(pages):
        if wanted in page:
            return i + 1
    for i in range(len(pages) - 1):
        if wanted in pages[i][-len(wanted):] + pages[i + 1][:len(wanted)]:
            return i + 1
    return None


def _rotated(b: dict, rotation: int) -> dict:
    """A box on the unrotated page turned clockwise by the page's /Rotate, as the rendered image shows it."""
    if rotation == 90:
        return {"l": 1 - b["b"], "t": b["l"], "r": 1 - b["t"], "b": b["r"]}
    if rotation == 180:
        return {"l": 1 - b["r"], "t": 1 - b["b"], "r": 1 - b["l"], "b": 1 - b["t"]}
    if rotation == 270:
        return {"l": b["t"], "t": 1 - b["r"], "r": b["b"], "b": 1 - b["l"]}
    return b


def _search(tp, needle: str) -> list[tuple[int, int]]:
    """Every place `needle` stands on the page as printed: its first character and how many it has."""
    searcher = tp.search(needle)
    return list(iter(searcher.get_next, None))


def _solid_search(tp, needle: str) -> list[tuple[int, int]]:
    """`_search` by letters and digits alone, as `find_page` looks for the page. Too short a text would match by chance."""
    from pypdfium2.raw import FPDFText_GetUnicode

    wanted = _solid(needle)
    if len(wanted) < _MIN_FOUND:
        return []
    # A character can be several letters ("\ufb01" is "fi"), so each letter remembers the character it came from.
    letters = [(letter, i) for i in range(tp.count_chars()) for letter in _solid(chr(FPDFText_GetUnicode(tp, i)))]
    page = "".join(letter for letter, _ in letters)
    hits = []
    at = page.find(wanted)
    while at >= 0:
        first, last = letters[at][1], letters[at + len(wanted) - 1][1]
        hits.append((first, last - first + 1))
        at = page.find(wanted, at + len(wanted))
    return hits


def _line_boxes(tp, hit: tuple[int, int], w: float, h: float) -> list[dict]:
    """One box per line, in fractions of the unrotated page: pdfium reports text rects before the page's /Rotate, and a PDF
    that stores its text letter by letter gives one rect per letter."""
    lines: list[dict] = []
    for k in range(tp.count_rects(*hit)):
        left, bottom, right, top = tp.get_rect(k)
        box = {"l": left / w, "t": 1 - top / h, "r": right / w, "b": 1 - bottom / h}
        line = lines[-1] if lines else None
        # A comma hangs below its line and lines can touch, so the height alone does not tell: the line goes on to the right.
        if line and box["t"] < line["b"] and line["t"] < box["b"] and (box["l"] + box["r"]) / 2 > line["r"]:
            lines[-1] = {"l": min(line["l"], box["l"]), "t": min(line["t"], box["t"]), "r": max(line["r"], box["r"]), "b": max(line["b"], box["b"])}
        else:
            lines.append(box)
    return lines
