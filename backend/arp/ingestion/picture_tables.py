"""Tables that stand in a PDF only as a picture (`pdf_parser` "docling_pictures"): no text reader sees their numbers.
Code finds the pages that hold a picture without text of its own, a layout model finds the tables on them, and
PaddleOCR-VL reads each one. Every other page stays as Docling read it. Charts are left out: the model guesses values
from their axes. Needs a graphics card."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from arp.models.device import ModelDeviceError, torch_device
from arp.models.picture_tables import find_tables, read_table

logger = logging.getLogger(__name__)

VERSION = "paddleocr-vl-1.8/1"  # the models and this file's rules; a change reads the documents again
PICTURE_SHARE = 0.08  # of the page's area; the smallest picture table measured takes 12 %
MAX_WORDS = 3  # of the page's own text inside a picture: a stray label
DPI = 200
Box = tuple[int, ...]  # left, top, right, bottom in pixels
_CELL = re.compile(r"<(fcel|ecel|lcel|ucel|xcel|nl)>")
_SUBSCRIPT = re.compile(r"(?:_|(?<=m)\^)\{?(\d)\}?")  # CO_{2}, m^{2}
_FOOTNOTE = re.compile(r"\$?\^\{?\(?[\d,*]+\)?\}?\$?")  # "Signed amount$^{10}$"
_FORMULA = re.compile(r"\$([^$\s]*(?:CO2|m2|m3)[^$\s]*)\$")

_unusable = False  # set once the models failed to load or ran out of memory in this process: not tried again


def available() -> bool:
    """Whether pictures are read here: a graphics card torch can use, and models that load."""
    try:
        return not _unusable and torch_device() == "cuda"
    except ModelDeviceError:
        return False


def read_pictures(path: Path) -> dict[int, str]:
    """The tables in the PDF's pictures as Markdown, by 1-indexed page; empty where they cannot be read.
    Blocking."""
    global _unusable
    if not available():
        logger.warning("No graphics card: tables that are only a picture stay unread in %s", path.name)
        return {}
    import pymupdf

    try:
        with pymupdf.open(path) as pdf:
            return {page.number + 1: text for page in pdf if (pictures := _pictures(page)) and (text := _read_page(page, pictures))}
    except (pymupdf.FileDataError, pymupdf.mupdf.FzErrorBase):
        logger.warning("the pictures of %s are not read: the file is broken", path.name, exc_info=True)
        return {}
    except Exception:  # noqa: BLE001 -- no model files or no memory on the card: Docling's reading stands
        _unusable = True
        logger.warning("PaddleOCR-VL is not usable; tables that are only a picture stay unread", exc_info=True)
        return {}


def _pictures(page) -> list[tuple[float, ...]]:
    """The boxes of the page's pictures that carry no text of their own, in points; none when they are only small ones."""
    words, shown = _words(page), page.rect
    on_page = ((max(x0, 0), max(y0, 0), min(x1, shown.width), min(y1, shown.height))
               for x0, y0, x1, y1 in (_as_shown(page, i["bbox"]) for i in page.get_image_info()))
    boxes = [b for b in on_page if b[0] < b[2] and b[1] < b[3] and _words_in(b, words) <= MAX_WORDS]
    return boxes if sum(map(_area, boxes)) >= PICTURE_SHARE * shown.width * shown.height else []


def _words(page) -> list[tuple[float, ...]]:
    return [_as_shown(page, word[:4]) for word in page.get_text("words")]


def _as_shown(page, box) -> tuple[float, ...]:
    """Where the box is once the page is turned the way a reader sees it, which is how it is drawn."""
    import pymupdf

    return tuple(pymupdf.Rect(box) * page.rotation_matrix)


def _area(box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _words_in(box, words) -> int:
    return sum(_inside((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, box) for w in words)


def _inside(x: float, y: float, box) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _read_page(page, pictures: list[tuple[float, ...]]) -> str:
    from PIL import Image

    pixels = page.get_pixmap(dpi=DPI)
    image = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
    scale = DPI / 72
    words = [[v * scale for v in w] for w in _words(page)]
    tables = [box for box in find_tables(image) if _words_in(box, words) <= MAX_WORDS]
    for picture in pictures:
        tables = _whole_table(tables, tuple(int(v * scale) for v in picture))
    read = [as_markdown(read_table(image.crop(box))) for box in sorted(tables, key=lambda box: box[1])]
    return "\n\n".join(t for t in read if t)


def _whole_table(tables: list[Box], picture: Box) -> list[Box]:
    """A picture filled by tables that stand side by side is read as one table: the parts on the right have no row labels,
    and the layout model misses some of them."""
    parts = [t for t in tables if _inside((t[0] + t[2]) / 2, (t[1] + t[3]) / 2, picture)]
    beside = any(a[2] <= b[0] and min(a[3], b[3]) > max(a[1], b[1]) for a in parts for b in parts)
    if not beside or sum(map(_area, parts)) < 0.5 * _area(picture):
        return tables
    return [t for t in tables if t not in parts] + [picture]


def as_markdown(cells: str) -> str:
    """The model's cell marks as a Markdown table. A cell that spans columns or rows is repeated in each, as Docling does."""
    rows: list[list[str]] = [[]]
    for mark, text in zip(*[iter(_CELL.split(cells)[1:])] * 2, strict=True):
        above, row = rows[-2] if len(rows) > 1 else [], rows[-1]
        if mark == "nl":
            rows.append([])
        elif mark == "lcel" and row:
            row.append(row[-1])
        elif mark in ("ucel", "xcel") and len(row) < len(above):
            row.append(above[len(row)])
        else:
            row.append(_plain(text))
    rows = [r for r in rows if any(r)]
    if len(rows) < 2:
        return ""
    width = max(map(len, rows))
    lines = ["| " + " | ".join(r + [""] * (width - len(r))) + " |" for r in rows]
    return "\n".join([lines[0], "|" + "---|" * width, *lines[1:]])


def _plain(text: str) -> str:
    """A cell without the LaTeX the model writes: "$CO_{2}$" is CO2, "$m^{2}$" is m2, a footnote mark goes."""
    text = _SUBSCRIPT.sub(r"\1", text.replace("|", "/").replace("\\%", "%"))
    return " ".join(_FORMULA.sub(r"\1", _FOOTNOTE.sub("", text)).split())
