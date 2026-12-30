"""The fixed checks on printed numbers: contradictions take a number out, a missing feature only moves it back."""

from arp.extraction.checked_evidence import checked_evidence
from arp.extraction.number_checks import check, clear, rank, wanted
from arp.extraction.printed_numbers import PrintedNumber, read_number, read_year
from arp.schemas.common import DocType, DocumentChunk
from arp.schemas.datapoints import FieldDataType, FieldDefinition

SCOPE1 = FieldDefinition(field_id="scope1", name="Scope 1 emissions", description="Gross Scope 1 emissions.",
                         data_type=FieldDataType.NUMBER, unit="tCO2e", extraction_instructions="Group total.", seed_keywords=["Scope 1", "direct emissions"], exclusion_keywords=["biogenic"])


def number(text: str, row: str, *, column: str = "", year: int | None = None, place: int = 0) -> PrintedNumber:
    return PrintedNumber(value=read_number(text), text=text, page=1, near=row, left=row, above="", below="", right="", column=column,
                         headings=(), year=year, place=place)


def against(n: PrintedNumber) -> tuple[str, ...]:
    return check(n, wanted(SCOPE1), 2025).against


def test_a_split_year_is_its_later_one():
    assert read_year("2025/26") == 2026


def test_a_contradiction_takes_the_number_out():
    assert "year" in against(number("1,200", "Scope 1 tCO2e", year=2024))
    assert "excluded keyword" in against(number("1,200", "Scope 1 biogenic tCO2e"))
    assert "label" in against(number("1,200", "Water withdrawal"))
    assert "part of the label" in against(number("1", "Scope"))


def test_a_missing_year_only_moves_it_back():
    dated, undated = number("1,200", "Scope 1 tCO2e", year=2025), number("1,300", "Scope 1 tCO2e")
    assert against(undated) == ()
    assert [f.places[0].number for f in rank([undated, dated], wanted(SCOPE1), 2025)] == [dated, undated]


def test_two_close_values_are_not_settled_by_code():
    found = rank([number("1,200", "Scope 1 tCO2e", year=2025), number("1,300", "Scope 1 tCO2e", year=2025)], wanted(SCOPE1), 2025)
    assert clear(found) is None


def test_a_field_without_rows_reads_short_passages():
    text = "x" * 4000
    passages = [DocumentChunk(doc_id="d", company_id="c", doc_type=DocType.SUSTAINABILITY_REPORT, text=text, char_start=100, char_end=4100)]
    [cut] = checked_evidence(SCOPE1, passages, [], 2025)
    assert (cut.char_start, cut.char_end, len(cut.text)) == (1350, 2850, 1500)
