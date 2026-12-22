"""Raised digits in PDF text: a footnote mark must never become part of the number beside it (spec pdf-raised-digits)."""
from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import pymupdf
import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from arp.core.pdf_text import page_text, pymupdf_page_text
from arp.discovery.doc_check import check_document
from arp.ingestion.local_files import _pypdf_pages
from arp.research.taxonomy_sources.fetch import extract_pdf_pages
from arp.schemas.common import CompanyRef
from arp.themes.research import _pdf_document
from arp.transition_barrier.facts import FactRefused, UploadMeta, check_fact, pdf_pages
from arp.transition_data.rule_book import FactDef

TESTS = Path(__file__).parent
REPORTS = TESTS / "golden" / "transition_barrier" / "documents"
MARK_AFTER = [("reach 592", 12, 0), ("18", 8, 4), (" GW", 12, 0)]
MARK_BEFORE = [("reach ", 12, 0), ("7", 8, 4), ("3,700 GW", 12, 0)]


def pdf_line(pieces, *, turned=0, raise_with="position") -> bytes:
    """One page with one line of (text, font size, raised by) pieces, directly behind each other."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.translate(300, 400)
    c.rotate(turned)
    line = c.beginText(0, 0)
    for text, size, raised in pieces:
        line.setFont("Helvetica", size)
        if raise_with == "Ts":
            line.setRise(raised)
        else:
            line.setTextOrigin(line.getX(), raised)
        line.textOut(text)
    c.drawText(line)
    c.save()
    return buf.getvalue()


def text_of(pdf: bytes) -> str:
    return page_text(PdfReader(io.BytesIO(pdf)).pages[0])


def pymupdf_text_of(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf) as doc:
        return pymupdf_page_text(doc[0])


@pytest.mark.parametrize("raise_with", ["position", "Ts"])
@pytest.mark.parametrize("turned", [0, 90, 180, 270])
def test_a_raised_digit_is_kept_apart_from_the_number(turned, raise_with):
    assert text_of(pdf_line(MARK_AFTER, turned=turned, raise_with=raise_with)) == "reach 592  18 GW"
    assert text_of(pdf_line(MARK_BEFORE, turned=turned, raise_with=raise_with)) == "reach 7  3,700 GW"
    assert pymupdf_text_of(pdf_line(MARK_AFTER, turned=turned, raise_with=raise_with)) == "reach 592  18 GW\n"
    assert pymupdf_text_of(pdf_line(MARK_BEFORE, turned=turned, raise_with=raise_with)) == "reach 7  3,700 GW\n"


@pytest.mark.parametrize("pieces", [
    [("592", 12, 0), ("18", 12, 0)],  # one number, drawn in two pieces
    [("592", 12, 0), ("18", 8, 0)],  # smaller, on the same baseline
    [("592", 12, 0), ("18", 12, 4)],  # raised, not smaller
    [("592", 12, 0), ("18", 8, -3)],  # lowered: an index, not a mark
])
def test_digits_that_are_not_raised_stay_one_number(pieces):
    assert text_of(pdf_line(pieces)) == "59218"
    assert pymupdf_text_of(pdf_line(pieces)) == "59218\n"


@pytest.mark.parametrize("report,expected", [  # AC-8: marks that pypdf joined to the number in real reports
    ("eu-com-2024-538-carbon-market-report", ["EUR 100  114", "August 2024  13", "2023  89"]),
    ("us-eia-lcoe-aeo2022", ["costs for 2024  2"]),  # Adobe output: the mark is only made smaller by the text matrix
    ("us-doe-saf-grand-challenge-roadmap-2022", ["Volume 2  31"]),
])
def test_real_reports_keep_their_marks_apart(report, expected):
    text = "\n".join(page_text(page) for page in PdfReader(REPORTS / f"{report}.pdf").pages)
    assert [e for e in expected if e not in text] == []


@pytest.mark.parametrize("path", sorted(TESTS.rglob("*.pdf")), ids=lambda p: p.stem[:30])
def test_all_other_text_stays_as_pypdf_gives_it(path):  # AC-9
    plain, ours = PdfReader(path), PdfReader(path)
    for before, page in zip(plain.pages, ours.pages, strict=True):
        assert _without_gaps(page_text(page), before.extract_text()) == before.extract_text()


def _without_gaps(text: str, original: str) -> str:
    """`text` without each pair of spaces that stands between two digits and is not in `original`."""
    out, i = [], 0
    while i < len(text):
        between_digits = text[i:i + 2] == "  " and text[i - 1:i].isdigit() and text[i + 2:i + 3].isdigit()
        if between_digits and original[len(out):len(out) + 2] != "  ":
            i += 2
        out.append(text[i])
        i += 1
    return "".join(out)


def test_pymupdf_text_changes_only_where_a_mark_stood_against_a_number():  # AC-18
    joined = 0
    for path in sorted(TESTS.rglob("*.pdf")):
        with pymupdf.open(path) as doc:
            for page in doc:
                before, text = page.get_text("text"), pymupdf_page_text(page)
                assert _without_gaps(text, before) == before
                joined += (len(text) - len(before)) // 2
    assert joined == 22  # the marks after a number that the glyph positions of these files show


def test_a_page_without_content_has_no_text():
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    assert page_text(writer.pages[0]) == ""


def test_every_reader_of_pypdf_text_keeps_the_mark_apart(tmp_path):  # AC-14
    pdf = pdf_line(MARK_AFTER)
    path = tmp_path / "r.pdf"
    path.write_bytes(pdf)
    texts = [_pypdf_pages(path)[0], pdf_pages(pdf)[0], extract_pdf_pages(pdf)[0], _pdf_document("s", pdf).full_text]
    assert texts == ["reach 592  18 GW"] * 4


def test_the_reporting_year_is_found_next_to_a_footnote_mark(tmp_path):  # AC-15
    path = tmp_path / "r.pdf"
    path.write_bytes(pdf_line([("Annual Report 2024", 12, 0), ("2", 8, 4)]))
    assert check_document(path, CompanyRef(company_id="c", name="Co")).reporting_year == 2024


def test_a_mark_typed_with_one_space_is_still_not_part_of_the_number():  # AC-19
    pdf = pdf_line([("The penalty for each missing allowance is EUR 100", 12, 0), ("114", 8, 4), (" per tonne", 12, 0)])
    fact = FactDef(id="penalty", label="Penalty", type="number", unit="EUR")
    typed = {"unit": "EUR", "quote": "The penalty for each missing allowance is EUR 100 114 per tonne", "page": 1,
             "upload": UploadMeta("T", "P", date(2026, 1, 1), "primary"), "pdf": pdf}
    assert check_fact(fact, value="100", **typed).machine_checked
    with pytest.raises(FactRefused, match="Number not in quote"):
        check_fact(fact, value="100114", **typed)
