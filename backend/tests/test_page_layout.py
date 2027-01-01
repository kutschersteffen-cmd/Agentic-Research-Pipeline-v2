"""Tables and footnotes read from the places of the words on a page, and the fixed rules they give (no model)."""

from __future__ import annotations

import pytest

from arp.extraction import object_reading
from arp.extraction.object_reading import FactDraft, ObjectDraft
from arp.extraction.page_layout import Note, read_layout
from arp.extraction.page_rules import contradictions, names_field, notes_as_texts, row_prints
from arp.schemas.datapoints import FieldDefinition
from arp.schemas.review import ReasonCode
from tests.test_object_types import _document, _page, _run, _schema, _script
from tests.test_report_tables import USE

pytestmark = pytest.mark.usefixtures("reads_passages")

LABEL, FIRST, SECOND = 60, 300, 420


@pytest.fixture
def report(tmp_path):
    """Builds a one-page PDF of (x, y, text[, size]) and returns its path."""
    pymupdf = pytest.importorskip("pymupdf")

    def build(*texts) -> str:
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            for x, y, text, *size in texts:
                page.insert_text((x, y), text, fontsize=size[0] if size else 10)
            pdf.save(tmp_path / "report.pdf")
        return str(tmp_path / "report.pdf")

    return build


def _table(*notes) -> list[tuple]:
    return [(LABEL, 100, "Category"), (FIRST, 100, "Allocated EUR m"), (SECOND, 100, "Avoided tCO2e"),
            (LABEL, 120, "Wind power"), (FIRST, 120, "1,250"), (SECOND, 120, "48,000"),
            (LABEL, 140, "Solar"), (FIRST, 140, "310"), (SECOND, 140, "9,500"),
            (LABEL, 160, "Solar in Spain"), (FIRST, 160, "90"), (SECOND, 160, "2,700"), *notes]


def test_a_table_without_lines_is_read_from_the_places_of_its_words(report):
    rows = read_layout(report(*_table()), 1).table()
    assert ["Wind power", "1,250", "48,000"] in rows and ["Solar in Spain", "90", "2,700"] in rows


def test_an_empty_cell_does_not_move_the_number_beside_it(report):
    texts = [t for t in _table() if t[2] != "310"]
    assert ["Solar", "", "9,500"] in read_layout(report(*texts), 1).table()


@pytest.mark.parametrize("page", [0, 2])
def test_a_page_that_is_not_there_has_no_layout(report, page):
    assert read_layout(report(*_table()), page) is None and read_layout("missing.pdf", 1) is None


MARK_AT_HEADING = (490, 96, "1", 6)
NOTE = (LABEL, 700, "1 Cumulative savings over the lifetime of the assets.", 7)


def test_a_footnote_marked_at_the_heading_belongs_to_the_numbers_below_it(report):
    layout = read_layout(report(*_table(MARK_AT_HEADING, NOTE)), 1)
    assert [n.sign for n in layout.notes_of(48000)] == ["1"] and layout.notes_of(1250) == []


def test_a_footnote_marked_in_the_row_belongs_to_the_row(report):
    layout = read_layout(report(*_table((LABEL + 55, 117, "1", 6), NOTE)), 1)
    assert layout.notes_of(48000) and layout.notes_of(1250) and not layout.notes_of(310)


def test_the_two_of_co2_and_m2_is_no_footnote(report):
    texts = [(LABEL, 100, "Area m"), (LABEL + 36, 97, "2", 6), (FIRST, 100, "500"), (LABEL, 120, "Other"), (FIRST, 120, "600"),
             (LABEL, 700, "2 A note that nobody marked on this page.", 7)]
    assert read_layout(report(*texts), 1).notes_of(500) == []


@pytest.mark.parametrize(("text", "answers", "stops"), [
    ("Cumulative savings over the lifetime of the assets.", {"span": "year"}, True),
    ("Cumulative savings over the lifetime of the assets.", {"span": "total"}, False),
    ("Average annual savings over the lifetime of the assets.", {"span": "total"}, True),
    ("The figures are not pro-rated.", {"share": "financed"}, True),
    ("Impact is shown pro rata.", {"share": "whole_project"}, True),
    ("Impact is shown pro rata.", {"share": "financed"}, False),
    ("Based on expected annual generation.", {"timing": "measured"}, True),
    ("Based on expected annual generation.", {"timing": "modelled"}, False),
    ("Based on expected annual generation.", {"timing": "mixed"}, False),
    ("Source: national grid factors.", {"span": "year", "share": "financed", "timing": "measured"}, False)])
def test_a_footnote_that_says_something_else_stops_the_value(text, answers, stops):
    assert bool(contradictions(notes_as_texts([Note("1", text)]), answers)) == stops


def test_only_a_row_of_exactly_this_name_prints_the_value(report):
    layout = read_layout(report(*_table()), 1)
    assert row_prints(layout, "Solar", 310) and row_prints(layout, "SOLAR", 9500) and not row_prints(layout, "Solar", 90)


def test_the_parsers_table_is_a_second_reading_of_the_rows(report):
    parsed = "Results\n\n| Category | Region | tCO2e |\n|---|---|---|\n| Clean transport and storage | | 2,838 |\n| 1 | Water | 77 |\nHeat | 55 |"
    layout = read_layout(report(*_table()), 1, parsed)
    assert row_prints(layout, "Clean transport and storage", 2838) and row_prints(layout, "Water", 77)
    assert row_prints(layout, "Solar", 310)  # the rows found by place stay
    assert not row_prints(layout, "Water", 2838) and not row_prints(layout, "Heat", 55)  # another row, and no table


AMOUNT = FieldDefinition(field_id="amount", name="amount", description="d", data_type="currency_amount", unit="EUR", extraction_instructions="i",
                         object_type="use", distinguish={"level": ["portfolio"], "span": ["year", "total"]})


async def _rows(fake_llm, path: str, first: float, second: float, *more: FieldDefinition) -> list:
    def solar(value: float) -> ObjectDraft:
        answers = object_reading.Answers(level="portfolio", span="year")
        return ObjectDraft(name="Solar", facts=[FactDraft(
            field_id="amount", value=value, unit="EUR million", year=2025, page=1, quote=f"Solar {value:g} EUR million", answers=answers)])

    document = _document([_page("Allocated amount by use", "Solar 310 EUR million", "Solar 90 EUR million", "Solar 9500 EUR million")], local_path=path)
    llm = fake_llm(_script([solar(first)], [solar(second)]))
    return [r for r in await _run(llm, _schema(AMOUNT, *more, types=(USE,)), document) if r.value is not None]


async def test_the_table_settles_a_conflict_and_the_other_reading_stays_visible(fake_llm, pg, report):
    [row] = await _rows(fake_llm, report(*_table()), 310, 90)
    assert row.review_reasons == [] and [a.value for a in row.alternatives] == [90] and "The table on the page" in row.verifier_notes


async def test_two_rows_of_one_name_settle_nothing(fake_llm, pg, report):
    [row] = await _rows(fake_llm, report(*_table((LABEL, 200, "Solar"), (FIRST, 200, "90"), (SECOND, 200, "1,100"))), 310, 90)
    assert ReasonCode.CONFLICT in row.review_reasons


async def test_a_wrong_first_reading_is_never_settled(fake_llm, pg, report):
    [row] = await _rows(fake_llm, report(*_table()), 90, 310)
    assert ReasonCode.CONFLICT in row.review_reasons


async def test_a_footnote_against_the_reading_waits_for_a_person_although_both_readings_agree(fake_llm, pg, report):
    [row] = await _rows(fake_llm, report(*_table((LABEL + 26, 137, "1", 6), NOTE)), 310, 310)
    assert row.review_reasons == [ReasonCode.CHECK_FAILED] and "Footnote 1: Cumulative savings" in row.verifier_notes


# A raised mark at a number is not a digit of it


def _printed(report, *texts) -> list[str]:
    return [cell for row in read_layout(report(*texts), 1).table() for cell in row]


@pytest.mark.parametrize(("mark", "after"), [("1", ""), ("12", ""), ("(1)", ""), ("1,2", ""), ("1", ".")])
def test_a_raised_mark_behind_a_number_is_cut_off(report, mark, after):
    pymupdf = pytest.importorskip("pymupdf")
    number = SECOND + pymupdf.get_text_length("4,200,000", fontsize=10)
    end = [(number + pymupdf.get_text_length(mark, fontsize=6), 180, after)] if after else []
    texts = [*_table(), (LABEL, 180, "Hydro"), (FIRST, 180, "70"), (SECOND, 180, "4,200,000"), (number, 176, mark, 6), *end]
    layout = read_layout(report(*texts), 1)
    assert ["Hydro", "70", f"4,200,000{after}"] in layout.table()
    assert layout.places_of(4_200_000) and not layout.places_of(42_000_001)


def test_a_raised_mark_in_front_of_a_number_is_cut_off(report):
    texts = [*_table(), (LABEL, 180, "Hydro"), (FIRST, 180, "70"), (SECOND, 176, "7", 6), (SECOND + 3.4, 180, "3,700,000")]
    assert "3,700,000" in _printed(report, *texts)


@pytest.mark.parametrize("text", ["1,200 m²", "95 CO2", "120,001"])
def test_real_digits_and_units_stay(report, text):
    assert any(text in cell for cell in _printed(report, *_table(), (LABEL, 180, "Hydro"), (FIRST, 180, "70"), (SECOND, 180, text)))


def test_a_square_metre_with_a_small_raised_two_stays_a_unit(report):
    texts = [*_table(), (LABEL, 180, "Hydro"), (FIRST, 180, "70"), (SECOND, 180, "95 m"), (SECOND + 22.3, 176, "2", 6)]
    assert read_layout(report(*texts), 1).signs == []


# Tables that are torn: over two pages, or a name over several lines


@pytest.fixture
def two_pages(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")

    def build(first: list[tuple], second: list[tuple]) -> str:
        with pymupdf.open() as pdf:
            for texts in (first, second):
                page = pdf.new_page()
                for x, y, text in texts:
                    page.insert_text((x, y), text, fontsize=10)
            pdf.save(tmp_path / "two.pdf")
        return str(tmp_path / "two.pdf")

    return build


FIRST_PAGE = [(LABEL, 480, "Category"), (FIRST, 480, "Allocated EUR m"), (SECOND, 480, "Lifetime tCO2e"),
              *((x, y, text) for y in range(500, 780, 20) for x, text in ((LABEL, "Wind power"), (FIRST, f"{y}"), (SECOND, f"{y},000")))]
NEXT_ROWS = [(LABEL, 110, "Solar"), (FIRST, 110, "310"), (SECOND, 110, "499,500"), (LABEL, 130, "Hydro"), (FIRST, 130, "90"), (SECOND, 130, "482,700")]


def test_a_table_that_goes_on_keeps_the_heading_of_the_page_before(two_pages):
    layout = read_layout(two_pages(FIRST_PAGE, [(LABEL, 40, "Annual report"), *NEXT_ROWS]), 2)
    assert layout.headings_of(482_700) == ["Lifetime tCO2e"] and layout.headings_of(90) == ["Allocated EUR m"]


@pytest.mark.parametrize("second", [
    [(LABEL, 90, "Category"), (FIRST, 90, "Allocated EUR m"), (SECOND, 90, "Annual tCO2e"), *NEXT_ROWS],  # its own heading
    [(LABEL, 90, "Table 7 shows the savings of one year for every category and region of the portfolio."), *NEXT_ROWS],  # another table
    [(x + 40 * (x > LABEL), y, text) for x, y, text in NEXT_ROWS],  # other columns
])
def test_another_table_does_not_take_over_the_heading(two_pages, second):
    assert "Lifetime tCO2e" not in read_layout(two_pages(FIRST_PAGE, second), 2).headings_of(482_700)


def test_a_table_that_ended_on_the_page_before_gives_no_heading(two_pages):
    ended = [(x, y - 400, text) for x, y, text in FIRST_PAGE]
    assert read_layout(two_pages(ended, NEXT_ROWS), 2).headings_of(482_700) == []


@pytest.mark.parametrize("at", [180, 192, 204])
def test_a_name_broken_into_lines_is_read_as_one(report, at):
    name = [(LABEL, 180, "Energy-efficient"), (LABEL, 192, "residential buildings"), (LABEL, 204, "in the Netherlands")]
    layout = read_layout(report(*_table(), *name, (FIRST, at, "70"), (SECOND, at, "1,234")), 1)
    assert row_prints(layout, "Energy-efficient residential buildings in the Netherlands", 1234)
    assert not row_prints(layout, "Energy-efficient commercial buildings", 1234) and not row_prints(layout, "Solar in Spain", 1234)


# The label beside a number, for the check that the number is the field's


@pytest.mark.parametrize("at", [140, 137, 143])  # a label stands in the middle of a cell of several lines
def test_the_label_beside_a_number_is_read_also_from_another_height(report, at):
    layout = read_layout(report((LABEL, at, "Total allocation amount:"), (FIRST, 140, "310 EUR m, out of that 60% refinancing")), 1)
    assert layout.labels_of(310) == ["Total allocation amount:"]
    assert layout.labels_of(60) == [""]  # the label is the 310's


@pytest.mark.parametrize(("label", "named"), [
    ("Total allocation amount:", True), ("Allocated amount", True), ("Unallocated amount:", False), ("Net proceeds:", False), ("Amount", False), ("", False),
    ("The amount of the bond was allocated to projects in Spain", False)])
def test_a_label_names_a_field_only_with_every_word_and_never_in_a_sentence(label, named):
    assert names_field(label, "Allocated amount") is named


@pytest.mark.parametrize(("label", "reasons"), [("Total allocation amount:", []), ("Unallocated amount:", [ReasonCode.CHECK_FAILED])])
async def test_a_value_without_its_label_in_the_quote_is_checked_against_the_label_on_the_page(fake_llm, pg, report, label, reasons):
    quote = "310 EUR million, out of that 60% refinancing"
    field = AMOUNT.model_copy(update={"name": "Allocated amount"})
    bond = ObjectDraft(name="Bond A", facts=[FactDraft(field_id="amount", value=310, unit="EUR million", year=2025, page=1, quote=quote,
                                                      answers=object_reading.Answers(level="portfolio", span="year"))])
    path = report((LABEL, 143, label), (FIRST, 140, quote))
    rows = await _run(fake_llm(_script([bond], [bond])), _schema(field, types=(USE,)), _document([_page("Allocated amount by use", quote)], local_path=path))
    [row] = [r for r in rows if r.value is not None]
    assert row.review_reasons == reasons


def test_a_number_printed_beside_two_labels_has_both(report):
    layout = read_layout(report((LABEL, 100, "Allocated amount"), (FIRST, 100, "310"), (LABEL, 200, "Net proceeds"), (FIRST, 200, "310")), 1)
    assert [names_field(label, "Allocated amount") for label in layout.labels_of(310)] == [True, False]


def test_a_number_in_a_table_has_a_heading_and_one_in_a_sentence_has_none(report):
    layout = read_layout(report(*_table((LABEL, 300, "We spent 310 on Solar"))), 1)
    assert layout.table_headings_of(9500) == ["Avoided tCO2e"]
    assert layout.table_headings_of(310) == []  # also printed in a sentence: which of the two is meant is open


async def test_a_value_under_the_heading_of_another_metric_waits_for_a_person(fake_llm, pg, report):
    saved = FieldDefinition(field_id="saved", name="Avoided emissions", description="d", data_type="number", unit="t", extraction_instructions="i",
                            object_type="use", seed_keywords=["avoided"])
    path = report(*_table())
    (right,), (wrong,) = [await _rows(fake_llm, path, v, v, saved) for v in (310, 9500)]
    assert right.review_reasons == [] and [c.kind for c in right.special_cases] == ["whole_pool"]
    assert [(c.kind, c.needs_person) for c in wrong.special_cases if c.kind != "whole_pool"] == [("other_metric", True)]
    assert wrong.review_reasons == [ReasonCode.CHECK_FAILED] and "Special case, the heading or row names another metric" in wrong.verifier_notes
