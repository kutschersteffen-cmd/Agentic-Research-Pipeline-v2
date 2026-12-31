"""The numbers of a PDF page with their row, column, year and heading, read from a page drawn here."""

from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest

from arp.extraction.printed_numbers import _BETWEEN_WORDS, read_number, read_printed_numbers, read_year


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


def values(tmp_path, *cells) -> dict[str, tuple[float, int | None]]:
    return {n.text: (n.value, n.year) for n in read_printed_numbers(pdf(tmp_path / "report.pdf", *cells))}


def test_a_german_report_has_decimal_commas(tmp_path):
    found = values(tmp_path, (300, 100, "2025"), (380, 100, "2024"),
                   (50, 115, "Umsatz (Mio. €)"), (300, 115, "1.234,5"), (380, 115, "1.100,0"),
                   (50, 130, "Beschäftigte"), (300, 130, "4.321"), (380, 130, "4.100"),
                   (50, 145, "Quote"), (300, 145, "12,5"), (380, 145, "11,75%"),
                   (50, 160, "Stand"), (300, 160, "23.06.2021"))
    assert found == {"1.234,5": (1234.5, 2025), "1.100,0": (1100, 2024), "4.321": (4321, 2025), "4.100": (4100, 2024),
                     "12,5": (12.5, 2025), "11,75%": (11.75, 2024)}


def test_a_space_between_thousands_makes_one_number(tmp_path):
    found = values(tmp_path, (300, 100, "31/12/2025"), (380, 100, "31/12/2024"),
                   (50, 115, "Chiffre d'affaires"), (300, 115, "71 234"), (380, 115, "69 012,5"),
                   (50, 130, "Résultat net"), (300, 130, "(1 234 567)"), (380, 130, "890"))
    assert found == {"71 234": (71234, 2025), "69 012,5": (69012.5, 2024), "(1 234 567)": (1234567, 2025), "890": (890, 2024)}


def test_a_narrow_space_or_a_bullet_does_not_hide_a_number():  # PDFs join them to one word
    assert [_BETWEEN_WORDS.split(w) for w in ("€1,631\u202fmillion", "12\u00a0%", "71\u202f944", "\uf0b7€5,750m")] == [
        ["€1,631", "million"], ["12\u00a0%"], ["71\u202f944"], ["", "€5,750m"]]


def test_the_number_of_a_scope_is_not_joined_with_the_value(tmp_path):
    found = values(tmp_path, (50, 100, "Scope 1 345"), (50, 115, "Total 12 345"), (50, 130, "Autres 67 890"))
    assert found.keys() == {"1", "345", "12 345", "67 890"}


def test_the_number_of_a_figure_or_a_goal_is_not_joined_with_a_share(tmp_path):
    found = values(tmp_path, (50, 100, "Goal 7 100%"), (50, 115, "Figure 3 120 sites"), (50, 130, "Part 4 100%"), (50, 145, "Total 12 345"))
    assert found.keys() == {"7", "100%", "3", "120", "4", "12 345"}


def test_an_english_report_stays_as_printed(tmp_path):
    found = values(tmp_path, (50, 100, "Revenue 1,234.5"), (50, 115, "Margin 12.5%"), (50, 130, "Staff 4,321"), (50, 145, "Sites 3 456"))
    assert {t: v for t, (v, _) in found.items()} == {"1,234.5": 1234.5, "12.5%": 12.5, "4,321": 4321, "3": 3, "456": 456}


def test_a_german_table_in_an_english_report_is_read_by_its_own_page(tmp_path):
    path = tmp_path / "two.pdf"
    with pymupdf.open() as doc:
        for lines in (("Revenue 1,234", "Staff 4,321", "Assets 9,876"), ("Quote 12,5", "Anteil 7,3")):
            page = doc.new_page()
            for i, line in enumerate(lines):
                page.insert_text((50, 80 + 15 * i), line, fontsize=9)
        doc.save(path)
    assert [n.value for n in read_printed_numbers(str(path))] == [1234, 4321, 9876, 12.5, 7.3]


@pytest.mark.parametrize(("text", "value"), [("1.234,5", 1234.5), ("1.234", 1234), ("17.9", 17.9), ("€0.851)", 0.851), ("23.06.2021", None)])
def test_a_number_with_a_decimal_comma(text, value):
    assert read_number(text, decimal_comma=True) == value
