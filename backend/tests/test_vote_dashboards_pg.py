# ruff: noqa: F811  (the fixture of test_vote_funds_pg is imported, then used by name)
"""Voting dashboards, slice D (spec voting-dashboards): dashboard storage and the exports of a dashboard or a widget."""

from __future__ import annotations

import base64
import io
from datetime import datetime

import pytest
from docx import Document
from docx.shared import Inches
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader

from arp.domains.stewardiq.vote_dashboard_files import ExportBody, _column_widths, _slide_pictures, to_docx, to_pdf_html, to_pptx
from arp.reporting.browser import BrowserUnavailable
from tests.test_vote_funds_pg import BASE, client  # noqa: F401  (fixture)

URL = f"{BASE}/dashboards"
WIDGET = {"title": "Items by year", "group_by": "year", "measure": "items", "chart": "bar", "filters": {"source": ["vds"]}}


def _png() -> str:
    out = io.BytesIO()
    Image.new("RGB", (40, 20), "#4F7CAC").save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def _widget(title: str, png: str | None = None) -> dict:
    return {"title": title, "subtitle": "All funds", "columns": ["Year", "Items"], "rows": [["2024", 1], ["2025", 5.5]], "png": png or _png()}


def _body(*titles: str) -> dict:
    return {"title": "Votes 2025", "scope_text": "All funds", "widgets": [_widget(t) for t in titles]}


def _export(client, fmt, body):
    return client.post(f"{URL}/export/{fmt}", json=body)


def test_dashboard_is_stored_listed_read_and_deleted(client):  # AC-32, AC-33
    assert client.get(URL).json() == []
    other = {**WIDGET, "title": "Second"}
    third = {**WIDGET, "title": "Third", "chart": "table"}
    res = client.put(f"{URL}/d1", json={"title": "T1", "widgets": [WIDGET, other, third]})
    assert res.status_code == 200 and res.json()["id"] == "d1"
    assert client.get(URL).json() == [{"id": "d1", "title": "T1", "page": "overview", "widgets": 3}]
    client.put(f"{URL}/d1", json={"title": "T1", "widgets": [WIDGET, third]})
    assert [w["title"] for w in client.get(f"{URL}/d1").json()["widgets"]] == ["Items by year", "Third"]
    assert client.delete(f"{URL}/d1").status_code == 204
    assert client.get(f"{URL}/d1").status_code == 404
    assert client.delete(f"{URL}/d1").status_code == 404


@pytest.mark.parametrize(
    "patch", [{"measure": "bogus"}, {"chart": "pie"}, {"group_by": "planet"}, {"filters": {"fund": ["1:1"], "bogus": 1}}, {"title": " "}]
)
def test_a_bad_widget_is_refused_and_nothing_is_stored(client, patch):  # AC-34
    assert client.put(f"{URL}/d2", json={"title": "T", "widgets": [{**WIDGET, **patch}]}).status_code == 422
    assert client.get(URL).json() == []


def test_a_bad_dashboard_id_is_refused(client):
    assert client.put(f"{URL}/a b", json={"title": "T", "widgets": []}).status_code in (404, 422)
    assert client.put(f"{URL}/{'x' * 65}", json={"title": "T", "widgets": []}).status_code == 422


def test_xlsx_has_a_sheet_per_widget_with_its_table_and_picture(client):  # AC-35
    res = _export(client, "xlsx", _body("A", "B", "C"))
    assert res.status_code == 200 and 'filename="votes-2025.xlsx"' in res.headers["content-disposition"]
    book = load_workbook(io.BytesIO(res.content))
    assert book.sheetnames == ["A", "B", "C"]
    for sheet in book:
        assert [[c.value for c in r] for r in sheet.iter_rows(max_col=2)] == [["Year", "Items"], ["2024", 1], ["2025", 5.5]]
        assert len(sheet._images) == 1


def test_the_sheet_of_a_report_is_made_for_reading(client):  # AC-85
    body = {**_body("Votes against"), "layout": "report", "color": "#2A6FBB"}
    long = "The chair is not independent. " * 6
    body["widgets"][0] |= {
        "columns": ["Date", "Item", "Votes", "Share against", "Gap, points"],
        "rows": [["24 Apr 2026", long, 1234, "29.7%", "+3.2"], ["31 Feb 2026", "=1+1", None, "–", "−0.4"]],
    }
    res = _export(client, "xlsx", body)
    assert res.status_code == 200
    sheet = load_workbook(io.BytesIO(res.content))["Votes against"]
    assert [sheet["A1"].value, sheet["A2"].value, [c.value for c in sheet[3][:5]]] == ["Votes against", "All funds", body["widgets"][0]["columns"]]
    assert sheet["A3"].fill.fgColor.rgb == "002A6FBB" and sheet.freeze_panes == "A4"
    first, second = ([c.value for c in sheet[row][:5]] for row in (4, 5))
    assert first == [datetime(2026, 4, 24), long, 1234, 0.297, 3.2] and second == ["31 Feb 2026", "'=1+1", None, "–", -0.4]
    assert [sheet.cell(4, j).number_format for j in (1, 3, 4)] == ["d mmm yyyy", "#,##0", "0.0%"]
    assert sheet.column_dimensions["B"].width == 63 and sheet.column_dimensions["A"].width < 20  # a long text wraps at 60 characters
    (picture,) = sheet._images
    assert (picture.anchor._from.col, picture.anchor._from.row) == (6, 2)  # to the right of the table, beside the header


def test_a_report_takes_a_colour_only(client):
    assert _export(client, "xlsx", {**_body("A"), "layout": "report", "color": "red"}).status_code == 422
    assert _export(client, "xlsx", {**_body("A"), "layout": "poster"}).status_code == 422


def test_a_sheet_takes_5000_rows_of_24_columns(client):  # AC-119
    body = _body("A")
    body["widgets"][0] |= {"columns": [f"C{i}" for i in range(24)], "rows": [["x"] * 24] * 5000}
    assert _export(client, "xlsx", body).status_code == 200
    assert _export(client, "pptx", body).status_code == 422
    body["widgets"][0]["rows"].append(["x"] * 24)
    assert _export(client, "xlsx", body).status_code == 422


def test_only_columns_of_numbers_are_right_aligned():
    body = ExportBody.model_validate({"title": "T", "widgets": [{"title": "A", "columns": ["Year", "Item", "Share"], "rows": [["2025", "Elect", "4.0%"], ["2026", None, None]]}]})
    assert '<th>Year</th><th>Item</th><th class="n">Share</th>' in to_pdf_html(body)


def test_sheet_names_are_cut_unique_and_safe(client):  # AC-40
    same = "x" * 40
    body = _body(same + "1", same + "2", "a[b]:c*d?e/f\\g")
    assert load_workbook(io.BytesIO(_export(client, "xlsx", body).content)).sheetnames == ["x" * 31, "x" * 27 + " (2)", "a_b__c_d_e_f_g"]


def test_pptx_has_a_title_slide_then_a_picture_and_table_per_widget(client):  # AC-36
    deck = Presentation(io.BytesIO(_export(client, "pptx", _body("A", "B", "C")).content))
    slides = list(deck.slides)
    assert len(slides) == 4
    assert "Votes 2025" in " ".join(s.text_frame.text for s in slides[0].shapes if s.has_text_frame)
    for slide in slides[1:]:
        assert sum(s.shape_type == 13 for s in slide.shapes) == 1 and sum(s.has_table for s in slide.shapes) == 1


def test_docx_headings_pictures_and_tables(client):  # AC-37
    doc = Document(io.BytesIO(_export(client, "docx", _body("A", "B", "C")).content))
    assert [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")] == ["Votes 2025", "A", "B", "C"]
    assert len(doc.inline_shapes) == 3 and len(doc.tables) == 3


def test_pdf_text_holds_the_titles_in_order(client):  # AC-38
    res = _export(client, "pdf", _body("Alpha view", "Beta view", "Gamma view"))
    if res.status_code == 503:
        pytest.skip("Chromium is not available")
    assert res.status_code == 200 and res.headers["content-type"] == "application/pdf"
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(res.content)).pages)
    assert text.index("Alpha view") < text.index("Beta view") < text.index("Gamma view")


def test_one_widget_has_no_title_page_slide_or_heading(client):  # AC-39
    body = _body("Only")
    assert load_workbook(io.BytesIO(_export(client, "xlsx", body).content)).sheetnames == ["Only"]
    assert len(Presentation(io.BytesIO(_export(client, "pptx", body).content)).slides) == 1
    doc = Document(io.BytesIO(_export(client, "docx", body).content))
    assert [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")] == ["Only"] and len(doc.tables) == 1
    res = _export(client, "pdf", body)
    if res.status_code != 503:
        text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(res.content)).pages)
        assert "Only" in text and "Votes 2025" not in text


def test_pdf_without_chromium_says_so(client, monkeypatch):
    from arp.reporting import browser

    def unavailable(html):
        raise BrowserUnavailable("no chromium")

    monkeypatch.setattr(browser, "print_a4_pdf", unavailable)
    assert _export(client, "pdf", _body("A")).status_code == 503


def test_export_limits_and_formats(client):  # AC-41, AC-42
    assert _export(client, "rtf", _body("A")).status_code == 422
    assert _export(client, "xlsx", _body(*[f"W{i}" for i in range(31)])).status_code == 422
    too_many_rows = _body("A")
    too_many_rows["widgets"][0]["rows"] = [["x", 1]] * 1001
    assert _export(client, "docx", too_many_rows).status_code == 422
    too_many_rows["widgets"][0]["rows"] = [["x", 1]] * 5001  # a sheet takes 5,000 (spec portfolios-workspace)
    assert _export(client, "xlsx", too_many_rows).status_code == 422
    huge = _body("A")
    huge["widgets"][0]["subtitle"] = "x"
    res = client.post(f"{URL}/export/xlsx", content=b" " * (25 * 1024 * 1024 + 1), headers={"content-type": "application/json"})
    assert res.status_code == 413


def test_a_picture_that_is_not_a_png_is_refused(client):
    body = _body("A")
    body["widgets"][0]["png"] = base64.b64encode(b"not a picture").decode()
    assert _export(client, "xlsx", body).status_code == 422


def test_a_title_starting_with_equals_stays_text(client):
    body = _body("A")
    body["widgets"][0]["rows"] = [["=HYPERLINK(1)", 1]]
    sheet = load_workbook(io.BytesIO(_export(client, "xlsx", body).content))["A"]
    assert sheet["A2"].value == "'=HYPERLINK(1)" and sheet["A2"].data_type == "s"


# --- review of PR 871 -------------------------------------------------------------------------------------------------

def _wide_widget(title: str = "Stacked share", png: str | None = None) -> dict:
    """Year by category: nine columns and long names, as a second group gives."""
    cats = ["DIRECTOR ELECTIONS", "SECTION 14A SAY-ON-PAY VOTES", "SHAREHOLDER RIGHTS AND DEFENSES", "COMPENSATION"]
    return {
        "title": title, "subtitle": "Stacked share · Items", "png": png,
        "columns": ["Year", "Category", "Meetings", "Items", "Voted", "Against management", "Against %"],
        "rows": [[str(2020 + i % 6), cats[i % 4], 100 + i, 5000 + i, 4900 + i, 300 + i, 6.12] for i in range(48)],
    }


def test_pptx_table_stays_on_the_slide_whatever_the_columns(client):  # review of PR 871
    deck = Presentation(io.BytesIO(_export(client, "pptx", {"title": "T", "widgets": [_wide_widget(png=_png())]}).content))
    slide = list(deck.slides)[0]
    frame = next(s for s in slide.shapes if s.has_table)
    table = frame.table
    assert frame.left + sum(c.width for c in table.columns) <= deck.slide_width
    assert frame.top + sum(r.height for r in table.rows) <= deck.slide_height
    assert all(len(cell.text_frame.text) <= 30 for row in table.rows for cell in row.cells)  # cut to what the column holds
    assert "Showing the first" in " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)


def test_pptx_does_not_squash_a_tall_chart(client):  # review of PR 871
    out = io.BytesIO()
    Image.new("RGB", (1520, 2000), "#4F7CAC").save(out, "PNG")
    body = {"title": "T", "widgets": [_wide_widget(png=base64.b64encode(out.getvalue()).decode())]}
    slide = list(Presentation(io.BytesIO(_export(client, "pptx", body).content)).slides)[0]
    picture = next(s for s in slide.shapes if s.shape_type == 13)
    assert abs(picture.width / picture.height - 1520 / 2000) < 0.01


def test_docx_columns_get_widths_of_their_own_in_the_grid(client):  # review of PR 871
    doc = Document(io.BytesIO(_export(client, "docx", {"title": "T", "widgets": [_wide_widget()]}).content))
    widths = [c.width for c in doc.tables[0].columns]
    assert len(set(widths)) > 1 and widths[1] > widths[2]  # category names get more room than counts


def test_every_text_path_is_escaped_and_cleaned(client):  # review of PR 871
    body = _body("A\x0bB")
    body["title"], body["scope_text"] = "Votes\x0b2025", "All\x0cfunds"
    body["widgets"][0]["columns"] = ["=1+1", "@x\x0b"]
    body["widgets"][0]["subtitle"] = "sub\x0btitle"
    for fmt in ("xlsx", "docx", "pptx"):
        assert _export(client, fmt, body).status_code == 200, fmt
    sheet = load_workbook(io.BytesIO(_export(client, "xlsx", body).content))["AB"]
    assert [c.value for c in sheet[1]] == ["'=1+1", "'@x"] and sheet["A1"].data_type == "s"


def test_a_title_with_a_control_character_is_saved_clean_and_an_empty_one_is_refused(client):  # review of PR 871
    res = client.put(f"{URL}/d9", json={"title": "a\x0bb", "widgets": [{**WIDGET, "title": "w\x0b1"}]})
    assert res.status_code == 200 and res.json()["title"] == "ab" and res.json()["widgets"][0]["title"] == "w1"
    assert client.put(f"{URL}/d9", json={"title": "\x0b", "widgets": []}).status_code == 422


def test_a_dashboard_document_has_a_size_cap(client):  # review of PR 871
    widget = {**WIDGET, "filters": {"company": [f"C{i}" for i in range(51)]}}
    assert client.put(f"{URL}/d8", json={"title": "T", "widgets": [widget]}).status_code == 422
    assert client.put(f"{URL}/d8", json={"title": "T", "widgets": [{**WIDGET, "filters": {"q": "x" * 201}}]}).status_code == 422


def test_crafted_bodies_are_refused_not_a_server_error(client):  # review of PR 871
    longer = _body("A")
    longer["widgets"][0]["rows"] = [["2025", 1, "extra"]]
    for fmt in ("xlsx", "pptx", "docx"):
        assert _export(client, fmt, longer).status_code == 422, fmt
    for size in ((20000, 10000), (7000, 10)):  # a decompression bomb, and a picture beyond the side cap
        out = io.BytesIO()
        Image.new("1", size).save(out, "PNG")
        body = _body("A")
        body["widgets"][0]["png"] = base64.b64encode(out.getvalue()).decode()
        for fmt in ("xlsx", "pptx", "docx"):
            assert _export(client, fmt, body).status_code == 422, (size, fmt)


def test_sheet_names_differ_whatever_the_case_and_avoid_the_reserved_one(client):  # review of PR 871
    names = load_workbook(io.BytesIO(_export(client, "xlsx", _body("a" * 31, "A" * 31, "History", "'quoted'")).content)).sheetnames
    assert len({n.casefold() for n in names}) == 4 and "History" not in names and not any(n.startswith("'") or n.endswith("'") for n in names)


# --- review of slice K ------------------------------------------------------------------------------------------------

def _linked_votes(rows: int = 40) -> dict:
    """The table of `Votes against, linked across meetings`: a date, then four long texts."""
    reason = "Against - 1.1.9. The nominee holds more seats than we accept, which leaves too little time for the work of the board. " * 3
    return {
        "title": "Votes against, linked across meetings", "subtitle": "Every item we voted against, with its reason", "png": _png(),
        "columns": ["Date", "Item no.", "Item", "Our vote", "Guideline", "Published reason", "Our guideline expects"],
        "rows": [["30 Apr 2026", "4.2", "Elect Ann Lee to the supervisory board", "Against", "Overboarding", reason, "Enough time for the work of the board"]] * rows,
    }


def test_pptx_gives_a_wide_table_the_next_slide_and_cuts_no_short_column():
    slides = list(Presentation(io.BytesIO(to_pptx(ExportBody(title="T", widgets=[_linked_votes()]), title_slide=False))).slides)
    assert [[s.has_table for s in slide.shapes if s.has_table or s.shape_type == 13] for slide in slides] == [[False], [True]]
    table = next(s for s in slides[1].shapes if s.has_table)
    first = [cell.text_frame.text for cell in table.table.rows[1].cells]
    assert first[:5] == ["30 Apr 2026", "4.2", "Elect Ann Lee to the supervisory board", "Against", "Overboarding"]
    assert first[5].startswith("Against - 1.1.9. The nominee") and first[5].endswith("…")
    assert table.top + sum(r.height for r in table.table.rows) <= Inches(6.9)
    assert f"Showing the first {len(table.table.rows) - 1} of 40 rows." in " ".join(s.text_frame.text for s in slides[1].shapes if s.has_text_frame)


def test_pptx_cuts_a_tall_chart_between_its_rows_so_that_it_stays_readable():
    chart = Image.new("RGB", (1600, 2000), "white")
    for y in range(0, 2000, 80):
        chart.paste("#E6E8EB", (0, y, 1600, y + 60))  # boxes, 20 pixels apart
        chart.paste("white", (2, y + 2, 1598, y + 58))
    out = io.BytesIO()
    chart.save(out, "PNG")
    widget = {**_linked_votes(), "png": base64.b64encode(out.getvalue()).decode()}
    slides = list(Presentation(io.BytesIO(to_pptx(ExportBody(title="T", widgets=[widget]), title_slide=False))).slides)
    parts = [Image.open(io.BytesIO(s.image.blob)) for slide in slides for s in slide.shapes if s.shape_type == 13]
    assert len(slides) == 3 and sum(p.height for p in parts) == 2000
    assert 60 <= parts[0].height % 80 < 80  # between two boxes, not inside one
    assert len(_slide_pictures(b"", (1600, 1300))) == 1  # only a little too tall: made smaller


def test_short_columns_get_what_they_need_and_long_ones_share_the_rest():
    assert _column_widths([1, 9, 2, 5], 11) == [1, 4, 2, 4]
    assert _column_widths([1, 3], 8) == [2, 6]  # room to spare is shared out


def test_docx_repeats_the_header_keeps_rows_whole_and_headings_with_their_chart():
    doc = Document(io.BytesIO(to_docx(ExportBody(title="T", widgets=[_linked_votes(3)]))))
    table = doc.tables[0]
    assert [len(row._tr.xpath("./w:trPr/w:tblHeader")) for row in table.rows] == [1, 0, 0, 0]
    assert all(row._tr.xpath("./w:trPr/w:cantSplit") for row in table.rows)
    assert table.columns[0].width >= Inches(0.9)  # `30 Apr 2026` on one line
    assert [p.paragraph_format.keep_with_next for p in doc.paragraphs[2:4]] == [True, True]  # heading, subtitle; the picture follows
