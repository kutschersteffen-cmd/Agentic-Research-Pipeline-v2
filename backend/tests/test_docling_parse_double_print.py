"""Text printed twice with a tiny shift (how some PDFs make bold) must be read once. docling-parse 7.28.0 to 7.29.1
read "2025" as "22002255" there, in Deere's annual report among others, so the pin stays below until this passes."""

import pytest


@pytest.mark.parametrize("shift", [0.1, 0.3])
def test_letters_printed_twice_are_read_once(tmp_path, shift):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    pdf_parser = pytest.importorskip("docling_parse.pdf_parser")
    path, text, x = tmp_path / "bold.pdf", "Total Assets 2025 2024", 72.0
    c = canvas.Canvas(str(path))
    for letter in text:
        c.drawString(x, 700, letter)
        c.drawString(x + shift, 700, letter)
        x += c.stringWidth(letter, "Helvetica", 12)
    c.save()
    page = pdf_parser.DoclingPdfParser(loglevel="fatal").load(str(path)).get_page(1)
    assert [cell.text for cell in page.textline_cells] == [text]
