"""Engagement case studies, slice 2, without a database (spec engagement-case-studies): the page of a case study as PowerPoint,
Word and PDF, its release check, and the letters of a collection."""

from __future__ import annotations

import io
from dataclasses import replace
from datetime import date

import pytest

from arp.domains.stewardiq.case_studies import files
from arp.reporting.standard import one_page_docx, one_page_pdf, one_page_pptx
from arp.reporting.standard.content import Num, ReportContent, Section, said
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
    assert sheet.change == "n/a" and sheet.closing.endswith("2 figures checked against the data.")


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
    assert "different" in {m.reason for m in misses}


def test_a_draft_says_so_and_a_gap_says_it_is_not_in_the_record():
    content = files.report_content(case_content(reason=""), ref="iss_1", as_of=DAY, draft=True)
    sheet = sheet_of(content)
    assert sheet.subtitle.startswith("Draft, not released")
    assert dict(sheet.left)["Reason"] == ("Not in the record",)


def test_the_letters_of_anonymous_companies():
    assert [files._letters(n) for n in (0, 1, 25, 26, 27, 51, 52)] == ["A", "B", "Z", "AA", "AB", "AZ", "BA"]


def _figure_page(**side) -> ReportContent:
    figure = case_content()["figure"]
    return page(case_content() | {"figure": {**figure, "to": {**figure["to"], **side}}})


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
@pytest.mark.parametrize(
    "fault",
    [{"value": -80.0}, {"value": 80.0, "unit": "tCO2e per year"}, {"value": 8.0}],
    ids=["minus sign", "longer unit", "figure shortened"],
)
def test_a_file_whose_figure_differs_from_the_data_in_any_way_is_a_miss(fmt, fault):
    good = page()
    data = RENDER[fmt]([sheet_of(_figure_page(**fault))], "t")
    assert check(data, fmt, [sheet_of(good)], [good])


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
def test_a_file_with_the_texts_of_two_slots_swapped_or_a_wrong_date_is_a_miss(fmt):
    good = case_content(goal="Goal text.", result="Result text.")
    swapped = case_content(goal="Result text.", result="Goal text.")
    assert check(RENDER[fmt]([sheet_of(page(swapped))], "t"), fmt, [sheet_of(page(good))], [page(good)])
    dated = good | {"timeline": [{**good["timeline"][0], "date": "2025-09-09"}, *good["timeline"][1:]]}
    assert check(RENDER[fmt]([sheet_of(page(dated))], "t"), fmt, [sheet_of(page(good))], [page(good)])


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
def test_six_long_goal_paragraphs_a_vertical_tab_and_a_long_title_still_fit_and_pass(fmt):
    goal = "\n".join(f"Paragraph {i}: " + words(83) for i in range(6))
    content = case_content(goal=goal, reason="Line one\x0bline two\r\nline three")
    content["header"] = {**content["header"], "company": "A very long company name " * 8}
    shown = page(content)
    sheets = [sheet_of(shown)]
    data = RENDER[fmt](sheets, "t")
    assert check(data, fmt, sheets, [shown]) == [] and len(pages_of(data, fmt)[0]) == 1
    assert all("\x0b" not in text for text in pages_of(data, fmt)[0])


class _Service:
    def __init__(self, n: int):
        self.n = n


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
@pytest.mark.parametrize("n", [1, 21, 50])
def test_a_collection_of_up_to_fifty_full_case_studies_is_cover_contents_and_one_page_each(fmt, n, monkeypatch):
    from types import SimpleNamespace

    opened = [
        (
            SimpleNamespace(company_key=f"c{i}", record=SimpleNamespace(company_id=f"c{i}")),
            {},
            False,
            page(case_content(figure=i % 2 == 0)),
        )
        for i in range(n)
    ]
    monkeypatch.setattr(files, "_open", lambda *a, **k: opened)
    data, name = files.collection_file(_Service(n), [(f"iss_{i}", False) for i in range(n)], fmt, today=DAY)
    contents_pages = -(-n // 24)
    assert name == f"case-studies.{fmt}" and len(pages_of(data, fmt)[0]) == 1 + contents_pages + n


def _opened(inp, shown, anonymous=True):
    return [(inp, {}, anonymous, shown)]


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
@pytest.mark.parametrize(
    "reason", ["Bravura has no target.", "The target of Bravura", "Bravura\nhas\nBravura"], ids=["start", "end", "lines"]
)
def test_a_name_at_the_start_or_end_of_a_paragraph_gives_no_anonymous_file_ac68(fmt, reason, monkeypatch):
    from tests.case_study_helpers import inputs_x

    inp = inputs_x(names=("Bravura AG",))
    shown = page(case_content(reason=reason))
    monkeypatch.setattr(files, "_open", lambda *a, **k: _opened(inp, shown))
    with pytest.raises(files.FileRefused) as refused:
        files.case_file(None, "alpha", "iss_1", fmt, anonymous=True, draft=False, today=DAY)
    assert refused.value.status == 409 and "iss_1 still names the company" in refused.value.detail


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
@pytest.mark.parametrize(
    "name", ["Microsoft Corporation", "National Grid plc", "Fifth Third Bancorp", "SCREEN Holdings", "Next plc"]
)
def test_the_words_of_the_library_and_of_the_page_do_not_refuse_an_anonymous_file_ac68(fmt, name, monkeypatch):
    from tests.case_study_helpers import inputs_x

    inp = inputs_x(names=(name,))
    shown = page(case_content(reason="No clear target for scope 1. The follow-up was a written escalation."))
    monkeypatch.setattr(files, "_open", lambda *a, **k: _opened(inp, shown))
    data, _ = files.case_file(None, "alpha", "iss_1", fmt, anonymous=True, draft=False, today=DAY)
    assert data


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
def test_a_vertical_tab_in_the_theme_is_cleaned_in_the_file(fmt, monkeypatch):
    from tests.case_study_helpers import inputs_x

    content = case_content()
    content["header"] = {**content["header"], "theme": "Net\x0bzero", "status": "Closed"}
    monkeypatch.setattr(files, "_open", lambda *a, **k: _opened(inputs_x(), page(content), anonymous=False))
    data, _ = files.case_file(None, "alpha", "iss_1", fmt, anonymous=False, draft=False, today=DAY)
    assert (
        "Net zero" in "".join(pages_of(data, fmt)[0][0].split("\n")).replace("\n", " ") or "Net zero" in pages_of(data, fmt)[0][0]
    )


def test_an_alt_text_with_the_name_gives_no_anonymous_pptx_ac69(monkeypatch):
    from pptx import Presentation

    from tests.case_study_helpers import inputs_x

    real = one_page_pptx.render

    def leaking(sheets, title, author="ARP"):
        prs = Presentation(io.BytesIO(real(sheets, title, author)))
        prs.slides[0].shapes[0]._element.xpath(".//p:cNvPr")[0].set("descr", "Alpha Steel AG")
        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()

    monkeypatch.setattr(one_page_pptx, "render", leaking)
    anonymous_page = page(case_content() | {"header": {**case_content()["header"], "company": "Steel company"}})  # the title names nobody
    monkeypatch.setattr(files, "_open", lambda *a, **k: _opened(inputs_x(), anonymous_page))
    with pytest.raises(files.FileRefused) as refused:
        files.case_file(None, "alpha", "iss_1", "pptx", anonymous=True, draft=False, today=DAY)
    assert refused.value.status == 409 and "still names the company" in refused.value.detail


def test_one_register_company_under_two_ids_is_one_letter_and_the_cover_counts_right(monkeypatch):
    from types import SimpleNamespace

    def item(i, key):
        return SimpleNamespace(company_key=key, record=SimpleNamespace(company_id=f"c{i}"), names=(), identifiers=())

    shown = page(case_content())
    opened = [(item(0, "reg-1"), {}, True, shown), (item(1, "reg-1"), {}, True, shown), (item(2, "reg-2"), {}, True, shown)]
    monkeypatch.setattr(files, "_open", lambda *a, **k: opened)
    monkeypatch.setattr(files, "_check", lambda *a, **k: None)
    data, _ = files.collection_file(None, [("a", True), ("b", True), ("c", True)], "docx", today=DAY)
    pages = pages_of(data, "docx")[0]
    cover = pages[0]
    assert "3 case studies" in cover and "1 theme" in cover and "1 themes" not in cover
    assert pages[-3].count("Company A") >= 1 and pages[-2].count("Company A") >= 1 and "Company B" in pages[-1]


def test_a_released_file_is_dated_with_the_release_day_not_today():
    from types import SimpleNamespace

    from arp.domains.stewardiq.case_studies import document
    from tests.case_study_helpers import inputs_x

    doc = document.new_doc()
    doc["released"][document.slot_of(False)] = {"content": case_content(), "at": "2026-05-10T09:00:00+00:00"}
    service = SimpleNamespace(sources=lambda ids: {"iss_1": (doc, inputs_x())})
    ((_, _, _, content),) = files._open(service, [("iss_1", False)], draft=False, today=date(2026, 7, 1))
    assert content.as_of == date(2026, 5, 10)


def test_a_figure_source_that_is_left_out_of_the_file_is_a_miss():
    good = page()
    without = page(
        case_content() | {"figure": {**case_content()["figure"], "from": {**case_content()["figure"]["from"], "source": ""}}}
    )
    data = RENDER["docx"]([sheet_of(without)], "t")
    assert check(data, "docx", [sheet_of(good)], [good])
