"""What stands around a cited number on its page: the year of its column, its unit, its row, the whole or a part."""

import pytest

from arp.extraction import surroundings
from arp.extraction.confirmed_reading import _year_names
from arp.extraction.extractor_agent import PeriodValue
from arp.extraction.printed_numbers import PrintedNumber
from arp.extraction.surroundings import surrounding_doubts
from arp.schemas.common import Citation, DocType, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition

SCOPE1 = FieldDefinition(field_id="scope1", name="Scope 1 emissions", description="Gross, of the group.", data_type=FieldDataType.NUMBER,
                         unit="tCO2e", extraction_instructions="Group total.", seed_keywords=["Scope 1"])
CITED = Citation(doc_id="d", doc_type=DocType.SUSTAINABILITY_REPORT, quote="Scope 1 emissions 1,200 1,350", grounded=True, page=7)


def cell(text="1,200", *, left="Scope 1 emissions", column="2025", year=2025, right="", above="", page=7, place=0):
    return PrintedNumber(value=float(text.strip("%").replace(",", "")), text=text, page=page, near=left, left=left, above=above, below="", right=right,
                         column=column, headings=(), year=year, place=place)


@pytest.fixture
def doubts(monkeypatch, tmp_path):
    pdf = tmp_path / "r.pdf"
    pdf.touch()
    doc = SourceDocument(doc_id="d", company_id="c", doc_type=DocType.SUSTAINABILITY_REPORT, title="t", full_text="", local_path=str(pdf))

    def of(*cells, value=1200, years=(2025,), field=SCOPE1, quote=CITED.quote, row=None):
        monkeypatch.setattr(surroundings, "read_printed_numbers", lambda _: cells)
        return surrounding_doubts(field, value, frozenset(years), [CITED.model_copy(update={"quote": quote})], {"d": doc}, row=row)

    return of


def test_a_number_in_its_row_and_year_raises_no_doubt(doubts):
    assert doubts(cell(), cell("1,350", column="2024", year=2024, place=1)) == []


@pytest.mark.parametrize(("printed", "why"), [
    (cell(column="2024", year=2024), "column of 2024"),
    (cell("1,200%", right=""), "is a percentage"),
    (cell(right="MWh"), "another unit"),
    (cell(left="Scope 1 emissions, of which Germany"), "may be a part"),
    (cell(column="Target 2030"), "may be a target"),
])
def test_what_speaks_against_the_answer_is_named(doubts, printed, why):
    assert why in " ".join(doubts(printed))


def test_a_field_that_does_not_ask_for_the_whole_company_may_be_a_part(doubts):
    of_one_business = SCOPE1.model_copy(update={"name": "Scope 1 emissions of the electrolyser business", "description": "Of this business."})
    assert doubts(cell(left="Scope 1 emissions, of which Germany"), field=of_one_business) == []


def test_a_row_that_names_something_else(doubts):
    assert "name what is asked for" in doubts(cell(left="Energy use"), quote="Energy use 1,200")[0]


def test_avoided_emissions_are_no_target_of_a_field_that_asks_for_them(doubts):
    avoided = cell(left="Scope 1 emissions, avoided by our products")
    assert "may be a target" in " ".join(doubts(avoided))
    asked = SCOPE1.model_copy(update={"name": "Avoided emissions", "value_kind": "actual"})
    assert doubts(avoided, field=asked) == []


def test_the_row_the_model_names_decides_between_two_places(doubts):
    places = cell(left="Scope 1 emissions before offsets", column="2024", year=2024), cell(left="Scope 1 emissions net", above="x")
    assert doubts(*places, quote="emissions 1,200") == []  # either row can be meant, one speaks for the answer
    assert "column of 2024" in " ".join(doubts(*places, quote="emissions 1,200", row="Scope 1 emissions before offsets"))


def test_a_note_with_the_same_digits_is_not_the_number(doubts):
    note = cell("13", left="Scope 1 emissions (see note")
    assert "column of 2024" in " ".join(doubts(note, cell("1.3", column="2024", year=2024), value=1.3, quote="Scope 1 emissions 1.3"))


def _table(total="899.5"):
    """Two activities and their total, each with a code before the amount and a share behind it."""
    lines = [("Cement CCM", "890.7"), ("Recovery of waste CE", "8.8"), ("Turnover of sustainable activities", total)]
    return [c for i, (name, amount) in enumerate(lines) for c in (
        cell("3.7", left=name, above=f"line {i}"), cell(amount, left=f"{name} #", above=f"line {i}", place=1),
        cell("4.2%", left=f"{name} # #", above=f"line {i}", place=2))]


def test_a_doubted_row_of_a_table_is_told_its_total(doubts):  # AC-62
    found = doubts(*_table(), value=8.8, quote="Recovery of waste CE 8.8")
    assert "name what is asked for" in found[0]
    assert found[-1] == '8.8 is one of the rows that add up to 899.5; the row of that total reads "line 2 Turnover of sustainable activities #".'


def test_rows_that_do_not_add_up_name_no_total(doubts):  # AC-63
    assert not any("add up" in d for d in doubts(*_table("950.0"), value=8.8, quote="Recovery of waste CE 8.8"))


def test_a_row_of_a_total_alone_is_no_doubt(doubts):  # AC-63: Scope 1 is a row of Scope 1 and 2 too
    rows = [cell(a, left=n, above=n) for n, a in (("Scope 1 emissions", "1,200"), ("Scope 2 emissions", "300"), ("Scope 1 and 2 emissions", "1,500"))]
    assert doubts(*rows) == []


def test_a_row_with_a_column_for_both_names_of_the_year_means_the_later_one(doubts):
    row = cell("1,350", column="FY 2025-26", year=2026), cell(column="FY 2024-25", year=2025, place=1)
    assert "column of 2025" in doubts(*row, years=(2025, 2026))[0]
    assert doubts(*row, value=1350, years=(2025, 2026)) == []


def test_above_a_sentence_stands_no_column(doubts):
    assert doubts(cell(right="tonnes in the year", column="targets for 2024", year=2024, left="We reduced a lot of things and our Scope 1 emissions were, "
                       "after all the work of the many teams in the plants,")) == []


def test_one_place_without_a_doubt_is_enough_and_a_number_not_on_the_page_raises_none(doubts):
    assert doubts(cell(column="2024", year=2024), cell()) == []
    assert doubts(cell(page=8, column="2024", year=2024)) == []


def test_a_year_to_march_has_two_names():
    assert _year_names(PeriodValue(planned_period_end="2026-03-31")) == {2025, 2026}
    assert _year_names(PeriodValue(period_text="2025")) == {2025}
    assert _year_names(PeriodValue()) == frozenset()
    assert _year_names(PeriodValue(planned_period_end="FY2025")) == {2025}  # not a date: the model's own spelling
    assert _year_names(PeriodValue(planned_period_end="soon")) == frozenset()


def test_what_the_schema_says_about_the_value_decides_what_speaks_against_it(doubts):  # spec argus-checked-reading, AC-24 to AC-29, AC-43
    def of(n, name="Scope 1 emissions", description="d", **keys):
        return " ".join(doubts(n, field=SCOPE1.model_copy(update={"name": name, "description": description, **keys})))

    segment = cell(left="Scope 1 emissions, of which Segment A")
    assert "may be a part" in of(segment, whose="company") and "may be a part" not in of(segment)
    assert of(segment, description="total", whose="part", part="Segment A") == ""
    assert of(segment, description="total", whose="either") == ""
    total = cell(left="Total Scope 1 emissions, group")
    assert "may be the whole and not the part" in of(total, whose="part", part="Segment A")
    ahead = cell(column="Target 2030", year=None)
    assert of(ahead, value_kind="target") == ""
    assert "may be a target" in of(ahead, name="Scope 1 target", value_kind="actual")
    assert of(cell(right="MWh"), unit_as_printed=True) == ""
