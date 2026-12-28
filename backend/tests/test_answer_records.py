"""The voting record of each company in the files of an answer about votes (`arp/agent/answer_records.py`)."""
from __future__ import annotations

import base64
import io

import pytest
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pydantic import ValidationError

from arp.agent.answer_files import render_turn_pptx, render_turn_xlsx
from arp.agent.answer_records import CompanyRecord, RecordSheet, as_html
from arp.agent.export_docx import render_turn_docx


def _png(width: int = 200, height: int = 100, kind: str = "PNG") -> str:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, kind)
    return base64.b64encode(out.getvalue()).decode()


COLUMNS = ["Date", "No.", "Item", "Our vote", "Guideline", "Published reason"]
WIDE = {"title": "Votes against, linked", "subtitle": "Every item", "columns": COLUMNS, "png": _png(), "wide": True,
        "rows": [["5 Jun 2026", "1a", "Elect Director A Ant", "Against", "Board independence", "A long reason <b>"]]}
SMALL = {"title": "By year", "columns": ["Year", "Against"], "rows": [["2026", "57.5%"]], "png": _png()}
TURN = {"question": "How did we vote at Acme?", "route": "read", "narrative": "**1 of 2 votes**", "result": {},
        "records": [{"company": "Acme Inc.", "lead": "We voted against 1 of 2 items.", "sheets": [WIDE, SMALL, {**SMALL, "title": "By category"}]}]}


def test_word_has_the_charts_and_the_short_table_and_excel_the_published_reason():
    doc = Document(io.BytesIO(render_turn_docx(TURN)))
    assert "Acme Inc." in [p.text for p in doc.paragraphs]
    assert len(doc.element.body.findall(".//{*}drawing")) >= 3
    [table] = [t for t in doc.tables if t.cell(0, 0).text == "Date"]
    assert [c.text for c in table.rows[0].cells] == COLUMNS[:5]

    book = load_workbook(io.BytesIO(render_turn_xlsx(TURN)))
    assert book.sheetnames[1:] == ["Proxy Desk", "Acme, Votes against, linked", "Acme, By year", "Acme, By category"]
    assert book.worksheets[2]["F2"].value == "A long reason <b>" and len(book.worksheets[2]._images) == 1
    assert (book.worksheets[3]["B2"].value, book.worksheets[3]["B2"].number_format) == (0.575, "0.0%")


def test_powerpoint_has_the_wide_chart_on_its_own_slide_and_the_others_together():
    slides = Presentation(io.BytesIO(render_turn_pptx(TURN))).slides
    titles = [s.shapes.title.text_frame.text for s in slides]
    assert titles[-2:] == ["Acme Inc.: Votes against, linked", "Acme Inc."]
    assert [sum(shape.shape_type == 13 for shape in s.shapes) for s in list(slides)[-2:]] == [1, 2]


def test_the_page_for_the_pdf_escapes_what_it_shows():
    page = as_html({"records": [{"company": "A <script>", "sheets": [SMALL]}]}, lambda cells, escape: "")
    assert "<script>" not in page and "A &lt;script&gt;" in page


@pytest.mark.parametrize("png", ["no base64!", base64.b64encode(b"<svg/>").decode(), _png(kind="JPEG"), _png(width=6001, height=1)])
def test_only_a_png_of_a_usual_size_is_taken(png):
    with pytest.raises(ValidationError):
        RecordSheet(title="x", columns=["a"], rows=[], png=png)


def test_a_row_needs_one_value_per_column():
    with pytest.raises(ValidationError):
        CompanyRecord(company="Acme", sheets=[{"title": "x", "columns": ["a", "b"], "rows": [["1"]]}])


def test_the_words_below_a_chart_stand_on_its_slide():
    chart = {"heading": "Reasons", "kind": "bar", "columns": ["Reason", "Votes", "Only"], "rows": [["A", 2, 1], ["B", 1, 0]], "plotted": [1, 2]}
    turn = {"question": "Votes?", "route": "read", "narrative": "Lead.\n\n## Reasons\n\n| Reason | Votes |\n| --- | --- |\n| A | 2 |\n\nAll 3 votes are counted.",
            "result": {"report": {"language": "en", "charts": [chart]}}}
    slides = {s.shapes.title.text_frame.text: [x.text_frame.text for x in s.shapes if x.has_text_frame] for s in Presentation(io.BytesIO(render_turn_pptx(turn))).slides}
    assert "All 3 votes are counted." in slides["Reasons"]
    assert not any("All 3 votes" in t for t in slides["Key figures"])
