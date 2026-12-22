"""Engagement case studies, slice 2, without a database (spec engagement-case-studies): the page of a case study as PowerPoint,
Word and PDF, its release check, and the letters of a collection."""

from __future__ import annotations

import io
from dataclasses import replace
from datetime import date

import pytest

from arp.domains.stewardiq.case_studies import files
from arp.reporting.standard import one_page_docx, one_page_pdf, one_page_pptx
from arp.reporting.standard.content import Label, Num, ReportContent, Section, Table, said, with_closing
from arp.reporting.standard.one_page import MIN_SIZE, sheet_of
from arp.reporting.standard.one_page_check import check, pages_of
from arp.reporting.standard.release_check import _totals

DAY = date(2026, 5, 10)
RENDER = {"pptx": one_page_pptx.render, "docx": one_page_docx.render, "pdf": one_page_pdf.render}


def words(n: int) -> str:
    return " ".join(f"word{i % 97}" for i in range(n))[:n]


def case_content(*, figure: bool = True, **over) -> dict:
    """A case study at every limit: theme 80, reason, goal and result 600, next step 300, 8 timeline entries and a figure."""
    side = {"year": 2024, "value": 100.0, "unit": "tCO2e", "source": "A source " + "x" * 70}
    content = {
        "header": {"company": "Alpha Steel AG", "sector": "Steel", "theme": "t" * 80, "pillars": [], "period": "2025-02-03 to 2026-05-04", "status": "Closed"},
        "reason": words(600), "goal": words(600), "result": words(600), "next_step": words(300),
        "timeline": [{"date": f"2025-0{i + 1}-01", "text": "Escalation: written escalation to board"} for i in range(8)],
        "timeline_more": "and 30 further entries",
        "figure": {"field_id": "scope1", "basis": "", "from": side, "to": {**side, "year": 2026, "value": 80.0}, "change": "-20.0 %"} if figure else None,
    }  # fmt: skip
    return {**content, **over}


def page(content: dict | None = None, **over) -> ReportContent:
    return files.report_content(content or case_content(), ref="iss_1", as_of=DAY, draft=False, **over)


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
def test_a_case_study_at_every_limit_is_one_page_that_passes_the_check_ac70(fmt):
    content = page()
    sheets = [sheet_of(content)]
    data = RENDER[fmt](sheets, "Case study")
    assert check(data, fmt, sheets, [content]) == []
    assert len(pages_of(data, fmt)[0]) == 1


def test_no_text_is_smaller_than_nine_points_ac70():
    sheets = [sheet_of(page())]
    from pptx import Presentation

    sizes = {
        r.font.size.pt
        for s in Presentation(io.BytesIO(one_page_pptx.render(sheets, "t"))).slides
        for sh in s.shapes
        if sh.has_text_frame
        for p in sh.text_frame.paragraphs
        for r in p.runs
    }
    from docx import Document

    doc = Document(io.BytesIO(one_page_docx.render(sheets, "t")))
    cells = [p for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs]
    sizes |= {r.font.size.pt for p in [*doc.paragraphs, *cells] for r in p.runs}
    import pymupdf

    with pymupdf.open(stream=one_page_pdf.render(sheets, "t"), filetype="pdf") as pdf:
        sizes |= {
            round(s["size"], 1) for b in pdf[0].get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"]
        }
    assert min(sizes) >= MIN_SIZE


def test_a_text_that_does_not_fit_is_cut_off_in_every_format():
    content = page(case_content(reason=words(6000)))
    sheets = [sheet_of(content)]
    for fmt in ("pptx", "docx", "pdf"):
        misses = check(RENDER[fmt](sheets, "t"), fmt, sheets, [content])
        assert "cut off" in {m.reason for m in misses}, fmt


def test_a_change_that_does_not_follow_from_its_two_values_is_one_miss_ac72():
    a, b = Num(100.0, "amount", "before", "t"), Num(80.0, "amount", "after", "t")
    wrong = Num(-25.0, "pct1", "change", of=(a, b))
    content = ReportContent("T", "S", DAY, (Section("Change", (said("Change: ", wrong),)),))
    assert [(m.reason, m.expected, m.text) for m in _totals(content)] == [("total", "-20.0 %", "-25.0 %")]
    assert _totals(replace(content, sections=(Section("Change", (said("Change: ", replace(wrong, value=-20.0)),)),))) == []


def test_the_last_line_names_checked_figures_only_when_there_are_some_ac73():
    assert sheet_of(page(case_content(figure=False))).closing == "Data as of 2026-05-10."
    assert sheet_of(page()).closing == "Data as of 2026-05-10. 3 figures checked against the data."
    data = one_page_pptx.render([sheet_of(page(case_content(figure=False)))], "t")
    assert pages_of(data, "pptx")[0][0].splitlines()[-1] == "Data as of 2026-05-10."


def test_a_change_of_a_value_that_was_zero_is_not_a_number():
    figure = case_content()["figure"]
    zero = {**figure, "from": {**figure["from"], "value": 0.0}}
    sheet = sheet_of(page(case_content(figure=False) | {"figure": zero}))
    assert sheet.change == "Change: n/a" and sheet.closing.endswith("2 figures checked against the data.")


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
def test_a_figure_in_the_file_that_is_not_in_the_data_is_a_miss(fmt):
    content = page()
    sheets = [sheet_of(content)]
    data = RENDER[fmt](sheets, "t")
    other = page(
        case_content(figure=True)
        | {"figure": {**case_content()["figure"], "to": {**case_content()["figure"]["to"], "value": 81.0}}}
    )
    misses = check(data, fmt, [sheet_of(other)], [other])
    assert {m.reason for m in misses} >= {"missing", "not in data"}


def test_a_draft_says_so_and_a_gap_says_it_is_not_in_the_record():
    content = files.report_content(case_content(reason=""), ref="iss_1", as_of=DAY, draft=True)
    sheet = sheet_of(content)
    assert sheet.subtitle.startswith("Draft, not released")
    assert dict(sheet.left)["Reason"] == ("Not in the record",)


def test_the_letters_of_anonymous_companies():
    assert [files._letters(n) for n in (0, 1, 25, 26, 27, 51, 52)] == ["A", "B", "Z", "AA", "AB", "AZ", "BA"]


def test_a_sheet_lists_every_text_in_reading_order():
    pieces = sheet_of(page(case_content(figure=False))).pieces()
    assert pieces[0] == "Alpha Steel AG" and pieces[-1] == "Data as of 2026-05-10."
    assert Label and Table and with_closing  # the content model is that of fast-rfp-and-reports
