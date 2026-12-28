"""The words of a PDF page as they stand in its picture, for a scan or a table pasted as an image: such a page has no text to
look a number up in. PaddleOCR's models through RapidOCR (Apache-2.0), on the CPU; package and models come with docling."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from pymupdf import Page
    from rapidocr import RapidOCR

DPI = 200
MISSING_EXTRA = 'reading the picture of a page needs the parsing extra: pip install -e ".[parsing]"'


class PrintedWord(NamedTuple):
    """In points of the page as it is shown, from its top left corner."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str


def words_in_picture(page: Page) -> list[PrintedWord]:
    """Every word printed on the page, also those inside its images. Blocking, several seconds."""
    import numpy as np

    picture = page.get_pixmap(dpi=DPI, alpha=False)
    pixels = np.frombuffer(picture.samples, np.uint8).reshape(picture.height, picture.width, picture.n)
    found = _reader()(pixels[:, :, ::-1], use_cls=False, return_word_box=True)
    if found.boxes is None:
        return []
    return [_in_points(corners, text) for line in found.word_results for text, _score, corners in line]


@functools.cache
def _reader() -> RapidOCR:
    try:
        from rapidocr import RapidOCR
    except ImportError as error:
        raise RuntimeError(MISSING_EXTRA) from error
    return RapidOCR()


def _in_points(corners: list[list[float]], text: str) -> PrintedWord:
    across, down = ([float(c[axis]) * 72 / DPI for c in corners] for axis in (0, 1))
    return PrintedWord(min(across), min(down), max(across), max(down), text)
