"""The words of a page that is only a picture (arp/extraction/page_ocr.py). The page is drawn here; no report is used."""

from __future__ import annotations

import sys

import pytest

from arp.extraction import page_ocr
from arp.extraction.page_layout import PageLayout, Word

pymupdf = pytest.importorskip("pymupdf")

ROWS = [("Category", "Allocated", "Avoided"), ("Wind", "1,250", "48,300"), ("Solar", "870", "9,415")]
COLUMNS = (60, 260, 400)


def _table_page(rotation: int = 0) -> pymupdf.Page:
    page = pymupdf.open().new_page(width=595, height=842)
    for i, row in enumerate(ROWS):
        for x, text in zip(COLUMNS, row, strict=True):
            page.insert_text((x, 120 + 30 * i), text, fontsize=12)
    page.set_rotation(rotation)
    return page


def _as_scan(page: pymupdf.Page) -> pymupdf.Page:
    scan = pymupdf.open().new_page(width=page.rect.width, height=page.rect.height)
    scan.insert_image(scan.rect, pixmap=page.get_pixmap(dpi=200))
    return scan


def test_a_table_without_text_is_read_from_its_picture():
    pytest.importorskip("rapidocr")
    scan = _as_scan(_table_page())
    assert scan.get_text().strip() == ""

    words = page_ocr.words_in_picture(scan)

    table = PageLayout([Word(*w) for w in words], height=scan.rect.height).table()
    assert table[1:] == [["Wind", "1,250", "48,300"], ["Solar", "870", "9,415"]]


@pytest.mark.parametrize("rotation", [0, 90])
def test_a_word_is_found_where_it_stands_on_the_page_as_shown(rotation):
    pytest.importorskip("rapidocr")
    page = pymupdf.open().new_page(width=595, height=842)
    page.set_rotation(rotation)
    for y, text in ((300, "48,300"), (400, "Solar parks")):
        page.insert_text(pymupdf.Point(200, y) * page.derotation_matrix, text, fontsize=14, rotate=rotation)

    word = page_ocr.words_in_picture(page)[0]

    assert word.text == "48,300"
    assert (word.x0, word.y1) == pytest.approx((200, 300), abs=6)


def test_an_empty_page_has_no_words():
    pytest.importorskip("rapidocr")
    assert page_ocr.words_in_picture(pymupdf.open().new_page()) == []


def test_without_the_package_the_error_names_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "rapidocr", None)
    page_ocr._reader.cache_clear()
    with pytest.raises(RuntimeError, match=r"\.\[parsing\]"):
        page_ocr.words_in_picture(pymupdf.open().new_page())
