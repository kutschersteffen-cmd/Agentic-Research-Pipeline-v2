"""The fixed checks on printed numbers: a contradiction puts a number last, a missing feature only moves it back."""

from dataclasses import replace

import pytest

from arp.extraction import number_checks
from arp.extraction.number_checks import check, clear, prints, rank, wanted
from arp.extraction.printed_numbers import PrintedNumber, read_number, read_year
from arp.presets.registry import PRESETS
from arp.schemas.datapoints import CheckConfig, FieldDataType, FieldDefinition

SCOPE1 = FieldDefinition(field_id="scope1", name="Scope 1 emissions", description="Gross Scope 1 emissions.",
                         data_type=FieldDataType.NUMBER, unit="tCO2e", extraction_instructions="Group total.", seed_keywords=["Scope 1", "direct emissions"], exclusion_keywords=["biogenic"])


def number(text: str, row: str, *, column: str = "", year: int | None = None, place: int = 0) -> PrintedNumber:
    return PrintedNumber(value=read_number(text), text=text, page=1, near=row, left=row, above="", below="", right="", column=column,
                         headings=(), year=year, place=place)


def against(n: PrintedNumber) -> tuple[str, ...]:
    return check(n, wanted(SCOPE1), 2025).against


def test_a_split_year_is_its_later_one():
    assert read_year("2025/26") == 2026


def test_what_contradicts_the_field():
    assert "year" in against(number("1,200", "Scope 1 tCO2e", year=2024))
    assert "excluded keyword" in against(number("1,200", "Scope 1 biogenic tCO2e"))
    assert "label" in against(number("1,200", "Water withdrawal"))
    assert "part of the label" in against(number("1", "Scope"))


def test_an_amount_near_2000_with_a_thousands_mark_is_no_year():
    assert "a year" in against(number("2000", "Scope 1 tCO2e"))
    for text in ("2,000", "2.000", "2 000"):
        assert "a year" not in against(replace(number(text, "Scope 1 tCO2e"), value=2000))


def test_a_missing_year_only_moves_it_back():
    dated, undated = number("1,200", "Scope 1 tCO2e", year=2025), number("1,300", "Scope 1 tCO2e")
    assert against(undated) == ()
    assert [f.places[0].number for f in rank([undated, dated], wanted(SCOPE1), 2025)] == [dated, undated]


def test_a_contradicted_number_stays_behind_all_the_others():
    old, weak = number("1,100", "Total Scope 1 tCO2e", year=2024), number("1,300", "Scope 1")
    assert [f.places[0].number for f in rank([old, weak], wanted(SCOPE1), 2025)] == [weak, old]


def test_two_close_values_are_not_settled_by_code():
    found = rank([number("1,200", "Scope 1 tCO2e", year=2025), number("1,300", "Scope 1 tCO2e", year=2025)], wanted(SCOPE1), 2025)
    assert clear(found) is None


def test_a_limit_in_the_fields_unit_does_not_rule_out_a_number_at_another_scale():
    capped = SCOPE1.model_copy(update={"check_config": CheckConfig(max_value=5000)})  # the field counts in kt, the report prints t
    assert check(number("1,200,000", "Scope 1 tCO2e", year=2025), wanted(capped), 2025).against == ()


def test_a_quote_prints_a_number_in_any_notation():
    quote = "Scope 1: 1,200 t, revenue $10.6bn, up 7%, 1.234,5 GJ and 12 345 MWh"
    assert all(prints(quote, n) for n in (1200, 10.6, 7, 1234.5, 12345, 1.2))
    assert not any(prints(quote, n) for n in (999, 1300, 45.6))


@pytest.mark.parametrize(("quote", "value", "printed"), [
    ("cut by 70 %", 70, True), ("cut by 70%", 0.7, True), ("12,50 % in 2025", 12.5, True), ("in 2025 70% of it", 70, True),
    ("in 2025 70% of it", 2025, True), ("cut by 70%", 70_000, False), ("a stake of 10%", 1, False), ("70", 70_000, True)])
def test_a_percentage_is_no_number_of_another_scale(quote, value, printed):
    assert prints(quote, value) is printed


def test_a_change_may_exceed_100_percent_and_loses_no_points_for_being_one():
    from dataclasses import replace

    field = FieldDefinition(field_id="g", name="Revenue change", description="d", data_type=FieldDataType.PERCENTAGE, extraction_instructions="i",
                            seed_keywords=["revenue"])
    n = PrintedNumber(value=140.0, text="140%", page=1, near="revenue change", left="revenue change", above="", below="", right="", column="", headings=(),
                      year=None, place=0)
    change, share = wanted(field), wanted(field.model_copy(update={"name": "Revenue share"}))
    assert "size" not in check(n, change, 2025).against and "size" in check(n, share, 2025).against
    assert check(n, change, 2025).points > check(n, replace(change, change=False), 2025).points


def test_the_schema_says_whose_value_counts_before_the_words_do():  # spec argus-checked-reading, AC-43, AC-44
    part, whole = number("120", "Scope 1 emissions Segment Alpha", year=2025), number("1,200", "Total Scope 1 emissions group", year=2025)

    def first(**keys):
        return rank([part, whole], wanted(SCOPE1.model_copy(update=keys)), 2025)[0].places[0].number

    assert first() == first(whose="company") == whole
    assert first(whose="part", part="Segment Alpha", part_words=["Alpha"]) == part
    either = wanted(SCOPE1.model_copy(update={"whose": "either"}))
    assert check(part, either, 2025).points == check(number("120", "Scope 1 emissions", year=2025), either, 2025).points


def test_the_schema_says_which_value_a_number_is():
    named_target = SCOPE1.model_copy(update={"name": "Scope 1 target"})
    assert wanted(named_target).ahead and not wanted(named_target.model_copy(update={"value_kind": "actual"})).ahead
    assert all(wanted(SCOPE1.model_copy(update={"value_kind": k})).ahead for k in ("target", "base_year", "either"))
    assert wanted(SCOPE1.model_copy(update={"value_kind": "change"})).change
    assert wanted(SCOPE1).dimensions and not wanted(SCOPE1.model_copy(update={"unit_as_printed": True})).dimensions


def test_a_german_or_french_row_names_a_shipped_field_too():
    rows = "Direkte Treibhausgasemissionen", "Émissions directes de GES"
    shipped = next(f for make in PRESETS.values() for f in make().fields if f.name.lower() == "scope 1 emissions")
    copied = shipped.model_copy(update={"field_id": "my_project__scope1", "source_field_id": shipped.field_id})
    own = shipped.model_copy(update={"field_id": "fld_1"})  # a user's field may mean something else by the same name
    assert all(wanted(f).label.search(row) for f in (shipped, copied) for row in rows)
    assert not any(wanted(own).label.search(row) for row in rows)
    assert not wanted(shipped).label.search("Wasserentnahme")


def test_the_word_list_holds_shipped_number_fields():
    shipped = {f.field_id for make in PRESETS.values() for f in make().fields if f.data_type in number_checks.NUMBER_TYPES}
    listed = number_checks._field_words()
    assert listed.keys() <= shipped
    assert all(words and all(len(w) > 3 for w in words) for words in listed.values())
