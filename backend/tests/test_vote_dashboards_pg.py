# ruff: noqa: F811  (the fixture of test_vote_funds_pg is imported, then used by name)
"""Voting dashboards, slice D (spec voting-dashboards): dashboard storage and the exports of a dashboard or a widget."""

from __future__ import annotations

import base64
import io

import pytest
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader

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
    assert client.get(URL).json() == [{"id": "d1", "title": "T1", "widgets": 3}]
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
