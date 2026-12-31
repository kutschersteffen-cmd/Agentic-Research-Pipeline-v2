"""The fixed checks on printed numbers: a contradiction puts a number last, a missing feature only moves it back."""

from arp.extraction.number_checks import check, clear, prints, rank, wanted
from arp.extraction.printed_numbers import PrintedNumber, read_number, read_year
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


def test_a_change_may_exceed_100_percent_and_loses_no_points_for_being_one():
    from dataclasses import replace

    field = FieldDefinition(field_id="g", name="Revenue change", description="d", data_type=FieldDataType.PERCENTAGE, extraction_instructions="i",
                            seed_keywords=["revenue"])
    n = PrintedNumber(value=140.0, text="140%", page=1, near="revenue change", left="revenue change", above="", below="", right="", column="", headings=(),
                      year=None, place=0)
    change, share = wanted(field), wanted(field.model_copy(update={"name": "Revenue share"}))
    assert "size" not in check(n, change, 2025).against and "size" in check(n, share, 2025).against
    assert check(n, change, 2025).points > check(n, replace(change, change=False), 2025).points
