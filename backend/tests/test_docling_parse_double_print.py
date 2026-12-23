"""Some PDFs make bold by drawing each letter twice, filled and then outlined at a hair's difference in size. It must be
read once: docling-parse 7.28.0 and later read "2025" as "200225" there (Deere's cash flow table), so the pin in
pyproject.toml stays below them until this passes."""

import pytest


def test_letters_filled_and_outlined_are_read_once(tmp_path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    pdf_parser = pytest.importorskip("docling_parse.pdf_parser")
    path, text, x = tmp_path / "bold.pdf", "Total Assets 2025 2024", 72.0
    c = canvas.Canvas(str(path))
    window = c.beginPath()
    window.rect(0, 0, 600, 800)
    for letter in text:
        c.setFont("Helvetica", 12)
        c.drawString(x, 700, letter)
        c.saveState()  # the outline has its own clip, as in the report: 7.29 reads it once without
        c.clipPath(window, stroke=0)
        outline = c.beginText(x, 700)
        outline.setFont("Helvetica", 12.0002)
        outline.setTextRenderMode(1)
        outline.textOut(letter)
        c.drawText(outline)
        c.restoreState()
        x += c.stringWidth(letter, "Helvetica", 12)
    c.save()
    page = pdf_parser.DoclingPdfParser(loglevel="fatal").load(str(path)).get_page(1)
    assert [cell.text for cell in page.textline_cells] == [text]
