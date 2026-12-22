"""The release check of the standard reports (spec fast-rfp-and-reports, slice 4, AC-81 to AC-90)."""

from __future__ import annotations

import io
from dataclasses import replace
from datetime import date

import pytest
from openpyxl import load_workbook

from arp.reporting.standard import deck, docx, xlsx
from arp.reporting.standard.content import (
    Chart,
    Label,
    Num,
    ReportContent,
    Section,
    Series,
    Table,
    prepare,
    said,
    with_closing,
)
from arp.reporting.standard.release_check import check

RENDER = {"pptx": deck.render_pptx, "docx": docx.render, "pdf": deck.render_pdf, "xlsx": xlsx.render}
ALL = list(RENDER)


def _num(value: float, key: str = "n", fmt: str = "dec1", parts: tuple = ()) -> Num:
    return Num(value, fmt, key, parts=parts)  # type: ignore[arg-type]


def _content(rows: list[list[float]], chart: bool = False, sentence: str = "Things happened") -> ReportContent:
    table_rows = tuple((Label(f"Row {chr(65 + i)}"), *(_num(v, f"r{i}c{j}") for j, v in enumerate(vals))) for i, vals in enumerate(rows))
    columns = ("Name", *(f"Col {j + 1}" for j in range(len(rows[0]))))
    cht = Chart("bar", "Name", tuple(f"Row {chr(65 + i)}" for i in range(len(rows))), (Series("Value", tuple(_num(r[0], f"r{i}c0") for i, r in enumerate(rows))),)) if chart else None
    return with_closing(ReportContent("Test report", "A test", date(2026, 12, 22), (Section("Numbers", (said(sentence, "."),), Table(columns, table_rows), cht),)))


def _check(fmt: str, written: ReportContent, expected: ReportContent):
    return check(RENDER[fmt](prepare(written, fmt)), fmt, prepare(expected, fmt))


@pytest.mark.parametrize("fmt", ALL)
def test_an_unchanged_report_has_no_miss(fmt):
    content = _content([[38.2, 1.0], [-3.2, 7.5], [0.0, 12.0]])
    assert _check(fmt, content, content) == []


@pytest.mark.parametrize("fmt", ALL)
def test_a_changed_table_cell_is_one_miss(fmt):  # AC-81, AC-82
    misses = _check(fmt, _content([[32.8, 1.0], [5.5, 2.0]]), _content([[38.2, 1.0], [5.5, 2.0]]))
    assert len(misses) == 1 and misses[0].reason == "different"
    if fmt != "pdf":  # the PDF names the row, not the cell
        assert (misses[0].expected, misses[0].text) == ("38.2", "32.8")
    else:
        assert "38.2" in misses[0].expected and "32.8" in misses[0].text


@pytest.mark.parametrize("fmt", ["pptx", "docx", "xlsx"])
def test_a_changed_sentence_is_one_miss(fmt):  # AC-82
    misses = _check(fmt, _content([[1.0]], sentence="Things changed"), _content([[1.0]], sentence="Things happened"))
    assert [(m.reason, m.expected, m.text) for m in misses] == [("different", "Things happened.", "Things changed.")]


def test_a_changed_pdf_sentence_is_one_miss():  # AC-82
    misses = _check("pdf", _content([[1.0]], sentence="Things changed"), _content([[1.0]], sentence="Things happened"))
    assert [(m.reason, m.expected) for m in misses] == [("missing", "Things happened.")]


def test_a_changed_chart_value_is_one_miss():  # AC-82
    misses = _check("pptx", _content([[9.0], [2.0]], chart=True), _content([[8.0], [2.0]], chart=True))
    assert {m.reason for m in misses} == {"different"}
    assert any(m.expected == "8.0" and m.text == "9.0" and "Row A" in m.where for m in misses)


@pytest.mark.parametrize("fmt", ALL)
def test_two_swapped_cells_are_two_misses(fmt):  # AC-83
    misses = _check(fmt, _content([[2.0, 5.0], [1.0, 6.0]]), _content([[1.0, 5.0], [2.0, 6.0]]))
    assert len(misses) == 2 and {m.reason for m in misses} == {"different"}


@pytest.mark.parametrize("fmt", ALL)
def test_a_lost_sign_is_one_miss(fmt):  # AC-84
    assert len(_check(fmt, _content([[3.2]]), _content([[-3.2]]))) == 1


def test_a_word_table_without_its_last_row_misses_its_cells():  # AC-85
    full = _content([[1.0, 2.0]] * 5)
    short = replace(_content([[1.0, 2.0]] * 4), closing=full.closing)  # the same last line, so only the row is missing
    misses = check(docx.render(short), "docx", full)
    assert [m.reason for m in misses] == ["missing"] * 3
    assert all("row 6" in m.where for m in misses)


@pytest.mark.parametrize("fmt", ["pptx", "pdf"])
def test_a_report_with_a_bar_chart_has_no_miss(fmt):  # AC-86
    content = _content([[3.0], [7.0], [5.0]], chart=True)
    assert _check(fmt, content, content) == []


def _with_total(total: float, *parts: float) -> ReportContent:
    sums = _num(total, "total", parts=tuple(_num(p, f"p{i}") for i, p in enumerate(parts)))
    rows = ((Label("Parts"), *sums.parts), (Label("Total"), sums))
    return ReportContent("Sums", "A test", date(2026, 12, 22), (Section("Totals", table=Table(("Name",) + tuple(f"C{i}" for i in range(len(rows[0]) - 1)), rows)),))


def test_a_total_that_is_not_the_sum_is_a_miss():  # AC-87, AC-89
    for content in (_with_total(100, 60, 30), _with_total(31, 10, 10, 10)):
        misses = check(xlsx.render(content), "xlsx", content)
        assert [m.reason for m in misses] == ["total"]


def test_a_total_of_unrounded_parts_is_no_miss():  # AC-88
    third = 100 / 3
    content = _with_total(100.0, third, third, third)
    assert check(xlsx.render(content), "xlsx", content) == []


def test_a_slot_whose_text_does_not_fit_is_cut_off_in_the_pdf():  # AC-90
    sentences = tuple(said("word " * 120, ".") for _ in range(5))
    content = with_closing(ReportContent("Long", "A test", date(2026, 12, 22), (Section("Text", sentences),)))
    misses = check(deck.render_pdf(content), "pdf", content)
    assert [m.reason for m in misses] == ["cut off"]


def test_a_number_outside_the_pieces_is_not_in_data():
    content = _content([[1.0]])
    book = load_workbook(io.BytesIO(xlsx.render(content)))
    book.active["H40"] = "Revenue 4711"
    out = io.BytesIO()
    book.save(out)
    misses = check(out.getvalue(), "xlsx", content)
    assert [(m.reason, m.text) for m in misses] == [("not in data", "4711")]


def test_every_file_ends_with_the_closing_line():
    content = _content([[38.2, 1.0], [5.5, 2.0]])
    n = 4  # the four numbers of the table
    line = f"Data as of 2026-12-22. {n} figures checked against the data."
    ws = load_workbook(io.BytesIO(xlsx.render(content))).worksheets[0]
    assert ws.cell(ws.max_row, 1).value == line
    from docx import Document

    assert [p.text for p in Document(io.BytesIO(docx.render(content))).paragraphs if p.text][-1] == line


# --- the review of PR 888: wrong figures that got through, a correct PDF that was refused ---


def test_a_next_row_name_inside_a_rows_text_is_no_miss():
    columns = ("Company", "Item")
    rows = tuple((Label(name), Label(f"ELECTION OF {name}'S BOARD")) for name in ("HEICO", "MONCLER"))
    content = with_closing(ReportContent("Votes", "A test", date(2026, 12, 22), (Section("Votes", table=Table(columns, (rows[0], (Label("OF"), Label("x")), rows[1]))),)))
    assert check(deck.render_pdf(prepare(content, "pdf")), "pdf", prepare(content, "pdf")) == []


def test_a_pdf_chart_value_that_is_part_of_a_longer_number_is_a_miss():
    written, expected = _content([[18.0], [2.0]], chart=True), _content([[8.0], [2.0]], chart=True)
    assert any(m.expected == "8.0" for m in _check("pdf", written, expected))
    signless = _check("pdf", _content([[3.2]], chart=True), _content([[-3.2]], chart=True))
    assert signless


def test_a_pdf_table_cell_that_only_starts_like_the_data_is_a_miss():
    assert len(_check("pdf", _content([[41.0]]), _content([[4.0]]))) == 1


def test_a_changed_excel_unit_or_percent_sign_is_a_miss():
    def sheet(unit: str, fmt: str) -> ReportContent:
        num = Num(5.0, fmt, "n", unit=unit)  # type: ignore[arg-type]
        return ReportContent("Units", "A test", date(2026, 12, 22), (Section("Units", table=Table(("Name", "Value"), ((Label("A"), num),))),))

    cases = [(sheet("USD million", "amount"), sheet("EUR million", "amount")), (sheet("", "pct1"), sheet("", "dec1"))]
    for expected, written in cases:
        assert [m.reason for m in check(xlsx.render(written), "xlsx", expected)] == ["different"]


def test_a_text_box_with_a_number_that_is_not_in_the_data_is_a_miss():
    from pptx import Presentation
    from pptx.util import Inches

    content = _content([[1.0]])
    deck_file = Presentation(io.BytesIO(deck.render_pptx(prepare(content, "pptx"))))
    box = deck_file.slides[1].shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
    box.text_frame.text = "down 2 EUR billion"
    out = io.BytesIO()
    deck_file.save(out)
    assert [m.reason for m in check(out.getvalue(), "pptx", prepare(content, "pptx"))] == ["not in data"]


# --- text the files cannot hold as it is: Arabic in the PDF text layer, control characters ---


def _names(text: str) -> ReportContent:
    section = Section("Names", (said(text),), Table(("Name", "Item"), ((Label(text), Label("ELECTION OF " + text)),)))
    return with_closing(ReportContent("Names", "A test", date(2026, 12, 22), (section,)))


@pytest.mark.parametrize("fmt", ALL)
@pytest.mark.parametrize("text", ["شركة الاتحاد للطيران", "ABC شركة الاتحاد DEF", "Alpha\x07Beta\u200bGamma\u202eDelta"])
def test_arabic_and_control_characters_are_no_miss(fmt, text):
    content = _names(text)
    assert _check(fmt, content, content) == []


def test_a_wrong_arabic_name_in_the_pdf_is_still_a_miss():
    assert _check("pdf", _names("شركة الاتحاد للطيران"), _names("شركة الاتحاد للنفط"))


@pytest.mark.parametrize("fmt", ["pptx", "pdf"])
@pytest.mark.parametrize("text", ["Line one\rline two", "Alpha\x85Beta\x7fGamma", "Alpha\ufffeBeta"])
def test_a_carriage_return_and_the_last_control_characters_are_no_miss(fmt, text):
    content = _names(text)
    assert _check(fmt, content, content) == []


@pytest.mark.parametrize("fmt", ["pptx", "pdf"])
def test_a_chart_label_with_a_non_character_does_not_stop_the_render(fmt):
    content = _content([[3.0], [7.0]], chart=True)
    labelled = replace(content, sections=(replace(content.sections[0], chart=replace(content.sections[0].chart, categories=("Row\ufffeA", "Row B"))),))
    assert _check(fmt, labelled, labelled) == []
