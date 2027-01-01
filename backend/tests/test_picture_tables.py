"""Spec `picture-tables`: the PDF reader `docling_pictures`. The models are stand-ins; no graphics card is needed."""

from __future__ import annotations

import pymupdf
import pytest
from fastapi.testclient import TestClient

from arp.config import Settings
from arp.domains.data_hub.publishing import reground
from arp.ingestion import local_files, picture_tables
from arp.schemas.common import TableCell, TableSpan

READER = Settings(pdf_parser="docling_pictures")
CELLS = "<fcel>Use$^{9}$<fcel>t $CO_{2}$<lcel><nl><ucel><fcel>2024<fcel>2025<nl><fcel>Wind<fcel>475,129<fcel>645,514<nl>"
TABLE = "| Use | t CO2 | t CO2 |\n|---|---|---|\n| Use | 2024 | 2025 |\n| Wind | 475,129 | 645,514 |"


@pytest.fixture
def card(monkeypatch):
    monkeypatch.setattr(picture_tables, "_unusable", False)
    monkeypatch.setattr(picture_tables, "torch_device", lambda: "cuda")
    monkeypatch.setattr(picture_tables, "find_tables", lambda image: [(0, 0, *image.size)])
    monkeypatch.setattr(picture_tables, "read_table", lambda image: CELLS)


def report(path, pictures=(2,), over=""):
    """Three pages of text; those in `pictures` also show one, with `over` printed on it."""
    dots = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40))
    dots.clear_with(200)
    with pymupdf.open() as doc:
        for n in (1, 2, 3):
            page = doc.new_page()
            page.insert_text((72, 72), f"Page {n} text")
            if n in pictures:
                page.insert_image(pymupdf.Rect(72, 200, 500, 500), pixmap=dots, keep_proportion=False)
                page.insert_text((80, 300), over)
        doc.save(str(path))
    return path


def docling_reading(monkeypatch):
    """Docling's reading of the three pages, with a table that starts on page 2 and ends on page 3."""
    pages = ["Page 1 text", "Page 2 text\n\n| A | 11 |", "| B | 22 |\n\nPage 3 text"]
    text = "\n\n".join(pages)
    breaks = [0, text.index("Page 2"), text.index("| B")]
    cells = [TableCell(row_label=row, char_start=text.index(value), char_end=text.index(value) + 2) for row, value in (("A", "11"), ("B", "22"))]
    table = TableSpan(table_id="table_0", char_start=text.index("| A"), char_end=text.index("| B") + 10, cells=cells)
    monkeypatch.setattr(local_files, "_extract_pdf_text_local", lambda path, settings=None: (text, breaks, [table]))
    return text, breaks, [table]


def test_a_picture_table_is_added_to_its_page_and_every_position_still_fits(tmp_path, monkeypatch, card):  # AC-1
    docling_reading(monkeypatch)
    text, breaks, spans, facts = local_files.parse_file_with_report(report(tmp_path / "r.pdf"), READER)
    pages = [text[a:b] for a, b in zip(breaks, [*breaks[1:], len(text)], strict=True)]
    assert pages[0] == "Page 1 text\n\n" and pages[1] == f"Page 2 text\n\n| A | 11 |\n\n{TABLE}\n\n" and pages[2].startswith("| B | 22 |")
    kept, added = spans
    assert [text[c.char_start:c.char_end] for c in kept.cells] == ["11", "22"] and text[kept.char_start:kept.char_end].endswith("| B | 22 |")
    assert text[added.char_start:added.char_end].strip() == TABLE
    assert any(text[c.char_start:c.char_end] == "645,514" and c.row_label == "Wind" for c in added.cells)
    assert facts["parser_version"].endswith(f"|pictures={picture_tables.VERSION}")


@pytest.mark.parametrize("pictures, over", [((), ""), ((2,), "Solar 1 Wind 2 Total 3")])
def test_a_page_without_a_picture_or_with_text_on_it_stays_as_docling_read_it(tmp_path, monkeypatch, card, pictures, over):  # AC-2
    read = docling_reading(monkeypatch)
    assert local_files.parse_file_to_text_with_pages(report(tmp_path / "r.pdf", pictures, over), READER) == read


def test_a_reading_without_page_starts_stays_as_it_is(tmp_path, monkeypatch, card):  # AC-2
    monkeypatch.setattr(local_files, "_extract_pdf_text_local", lambda path, settings=None: ("text", [], []))
    assert local_files.parse_file_to_text_with_pages(report(tmp_path / "r.pdf", ()), READER) == ("text", [], [])


def test_without_a_graphics_card_the_reading_and_its_key_are_doclings(tmp_path, monkeypatch, card):  # AC-3
    monkeypatch.setattr(picture_tables, "torch_device", lambda: "cpu")
    read = docling_reading(monkeypatch)
    assert local_files.parse_file_to_text_with_pages(report(tmp_path / "r.pdf"), READER) == read
    assert local_files.parser_version(READER) == local_files.parser_version(Settings())


def test_models_that_do_not_load_leave_doclings_reading_under_doclings_key(tmp_path, monkeypatch, card):  # AC-3
    def missing(image):
        raise OSError("no model files")

    monkeypatch.setattr(picture_tables, "find_tables", missing)
    read = docling_reading(monkeypatch)
    assert local_files.parse_file_to_text_with_pages(report(tmp_path / "r.pdf"), READER) == read
    assert local_files.parser_version(READER) == local_files.parser_version(Settings())


def test_the_default_reader_never_looks_for_pictures(tmp_path, monkeypatch, card):  # AC-4
    monkeypatch.setattr(picture_tables, "read_pictures", lambda path: pytest.fail("read"))
    read = docling_reading(monkeypatch)
    assert Settings().pdf_parser == "docling"
    assert local_files.parse_file_to_text_with_pages(report(tmp_path / "r.pdf"), Settings()) == read


def test_a_stored_reading_with_pictures_is_read_again_with_pictures(card):
    old = local_files.parser_version(READER)
    assert reground._current_version(old, Settings(), "app")[1].pdf_parser == "docling_pictures"


def test_a_page_stored_sideways_is_read_the_way_it_is_shown(tmp_path, monkeypatch, card):  # AC-1
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_image(pymupdf.Rect(0, 0, 300, 800), pixmap=pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4)), keep_proportion=False)
        page.set_rotation(90)
        doc.save(str(tmp_path / "r.pdf"))
    with pymupdf.open(tmp_path / "r.pdf") as doc:
        assert [tuple(map(round, box)) for box in picture_tables._pictures(doc[0])] == [(0, 0, 800, 300)]


def test_side_by_side_tables_that_fill_a_picture_are_read_as_one():  # AC-6: page 21 of the ABN AMRO report
    parts = [(150, 1108, 855, 1431), (150, 1453, 854, 1780), (880, 1117, 1344, 1436)]
    picture, other = (150, 1108, 1344, 1900), (150, 100, 900, 400)
    assert picture_tables._whole_table([*parts, other], picture) == [other, picture]
    stacked = parts[:2]
    assert picture_tables._whole_table(stacked, picture) == stacked


@pytest.mark.parametrize("written, cell", [
    ("kg $CO_{2}$", "kg CO2"), ("kWh/$m^{2}$", "kWh/m2"), ("kg $CO_{2}/m^{2}$", "kg CO2/m2"), ("Signed amount$^{10}$", "Signed amount"),
    ("-37\\%", "-37%"), ("$ 2.0 billion", "$ 2.0 billion"), ("US$5 to US$7", "US$5 to US$7")])
def test_a_cell_loses_the_latex_but_not_its_text(written, cell):
    assert picture_tables._plain(written) == cell


@pytest.mark.parametrize("device", ["cuda", "cpu"])
def test_the_settings_say_whether_a_graphics_card_is_there(monkeypatch, card, device):  # AC-5
    from arp.api.main import app

    monkeypatch.setattr(picture_tables, "torch_device", lambda: device)
    assert TestClient(app).get("/api/argus/profiles/picture-tables").json() == {"available": device == "cuda"}
