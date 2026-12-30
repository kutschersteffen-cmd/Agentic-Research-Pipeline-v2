"""The numbers of a PDF page with their row, column, year and heading, read from a page drawn here."""

from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest

from arp.extraction.printed_numbers import read_number, read_printed_numbers, read_year


def pdf(path, *cells) -> str:
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x, y, text in cells:
            page.insert_text((x, y), text, fontsize=9)
        doc.save(path)
    return str(path)


@pytest.fixture
def table(tmp_path):
    return {n.text: n for n in read_printed_numbers(pdf(
        tmp_path / "table.pdf",
        (50, 80, "Greenhouse gas emissions"), (300, 100, "2025"), (380, 100, "2024"),
        (50, 115, "Scope 1 emissions (tCO2e)"), (300, 115, "1,200"), (380, 115, "1,350"),
        (50, 130, "Share of renewable energy"), (300, 130, "45.5%"), (380, 130, "41%")))}


def test_a_table_gives_each_number_its_row_year_and_place(table):
    now, before = table["1,200"], table["1,350"]
    assert (now.value, now.year, now.place, now.page) == (1200, 2025, 0, 1)
    assert (before.value, before.year, before.place) == (1350, 2024, 1)
    assert now.near == "Scope 1 emissions (tCO2e)"
    assert before.left == "Scope 1 emissions (tCO2e) #"
    assert "Greenhouse gas emissions" in now.headings


def test_a_percentage_says_so(table):
    assert table["45.5%"].percent and not table["1,200"].percent


def test_the_years_of_the_header_are_no_values(table):
    assert not {"2025", "2024"} & table.keys()


def test_a_page_of_two_columns_of_text_is_read_column_by_column(tmp_path):
    lines = [(x, 60 + 14 * i, f"{side} line of running text here") for i in range(20) for x, side in ((50, "Left"), (320, "Right"))]
    found = {n.text: n for n in read_printed_numbers(pdf(tmp_path / "text.pdf", *lines, (50, 345, "Our staff grew to 4,711 people"),
                                                          (320, 345, "Water use was 815 thousand litres")))}
    assert found["815"].left == "Water use was"
    assert found["4,711"].left == "Our staff grew to"


def test_fields_that_ask_at_once_read_the_report_once(tmp_path, monkeypatch):
    path, opened = pdf(tmp_path / "once.pdf", (50, 80, "Spills 7")), []
    real = pymupdf.open
    monkeypatch.setattr(pymupdf, "open", lambda *a: opened.append(a) or real(*a))
    with ThreadPoolExecutor(8) as pool:
        assert len({id(r) for r in pool.map(read_printed_numbers, [path] * 8)}) == 1
    assert len(opened) == 1


@pytest.mark.parametrize(("text", "value"), [("(1,234.5)", 1234.5), ("€12.3bn", 12.3), ("1 234", 1234), ("12,34,567", 1234567), ("Scope", None)])
def test_spellings_of_numbers(text, value):
    assert read_number(text) == value


@pytest.mark.parametrize(("text", "year"), [("2025", 2025), ("FY25", 2025), ("2025/26", 2026), ("FY2024-25", 2025), ("1,200", None)])
def test_spellings_of_years(text, year):
    assert read_year(text) == year
