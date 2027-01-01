"""Tables of green bond reports: units as their headers print them, pages that are only a picture, rows copied from an image,
and two readings that name one bond differently."""

from __future__ import annotations

import asyncio

import pytest

from arp.extraction import object_reading, page_evidence
from arp.extraction.extractor_agent import PeriodValue
from arp.extraction.object_reading import FactDraft, ObjectDraft, ObjectQuestion
from arp.extraction.page_evidence import MAX_WORDED_PAGES, with_picture_pages, with_wide_reading, with_worded_pages, worded_pages
from arp.extraction.table_sums import misread_rows, printed_numbers
from arp.normalise.currency import report_currency
from arp.normalise.units import convert
from arp.normalise.value import typed_value
from arp.presets.registry import PRESETS
from arp.schemas.datapoints import CheckConfig, FieldDefinition
from arp.schemas.object_types import ObjectType
from tests.test_object_types import _document, _page, _run, _script
from tests.test_object_types import _schema as _emissions_schema

pytestmark = pytest.mark.usefixtures("reads_passages")

ISIN = "XS2100000001"


def _money(unit="EUR", **check) -> FieldDefinition:
    return FieldDefinition(field_id="amount", name="amount", description="d", data_type="currency_amount", unit=unit, extraction_instructions="i",
                           object_type="use", distinguish={"level": ["bond", "portfolio"]}, check_config=CheckConfig(**check))


def _canonical(field: FieldDefinition, value: float, unit: str) -> float | None:
    return typed_value(field, PeriodValue(value=value, raw_value_text=str(value), unit_text=unit, period_text="2025"), fiscal_year_end=None).canonical_value


@pytest.mark.parametrize(("unit", "canonical"), [
    ("€000", 5000), ("EUR '000", 5000), ("EUR 000", 5000), ("EURm", 5e6), ("€m", 5e6), ("m", None)])
def test_an_amount_reads_the_scale_its_field_explains(unit, canonical):
    assert _canonical(_money(unit_texts={"m": "million"}), 5, unit) == canonical


def test_a_scale_word_nobody_explained_stays_ambiguous():
    assert _canonical(_money(), 5, "€m") is None


@pytest.mark.parametrize("unit", ["t CO2 eq/year", "tCO2-eq p.a.", "tonnes CO2 equivalents per annum", "t CO2e"])
def test_a_yearly_field_reads_yearly_tonnes(unit):
    field = FieldDefinition(field_id="co2", name="co2", description="d", data_type="number", unit="tCO2e", extraction_instructions="i",
                            check_config=CheckConfig(unit_texts={"per year": ""}))
    assert _canonical(field, 7, unit) == 7


def test_co2_alone_is_not_co2_equivalent():
    assert convert(1, "t CO2", "tCO2e") != convert(1, "Mt CO2 eq", "tCO2e") and convert(1, "kt CO2 eq.", "tCO2e").value == 1000


def test_a_report_can_say_which_dollar_it_means():
    assert report_currency('In this report "$" refers to United States dollars (USD).') == "USD"


def test_the_green_bond_vocabulary_asks_for_33_values_in_six_groups():
    schema = PRESETS["sch_facts_green_bonds"]()
    assert [t.type_id for t in schema.object_types] == ["issue", "use", "region", "impact", "sdg", "framework"]
    assert all(f.object_type and not f.required for f in schema.fields)


# --- readings ---


USE = ObjectType(type_id="use", name="Use of proceeds", description="A category or bond.", search_queries=["allocated amount"], max_pages=3)
ROW = f"Bond 2.5% 2030 {ISIN} allocated 1,250 EUR million"
TABLE = _document([_page("Contents"), _page("Allocated amount by bond", ROW)])


def _use(name: str, value=1250, quote=ROW, unit="EUR million", level="bond") -> ObjectDraft:
    fact = FactDraft(field_id="amount", value=value, unit=unit, year=2025, page=2, quote=quote, answers=object_reading.Answers(level=level))
    return ObjectDraft(name=name, facts=[fact])


async def _amounts(fake_llm, first: ObjectDraft, second: ObjectDraft) -> list:
    llm = fake_llm(_script([first], [second]))
    return [r for r in await _run(llm, _emissions_schema(_money(), types=(USE,)), TABLE) if r.value is not None]


async def test_two_readings_that_name_a_bond_by_isin_and_by_coupon_are_one_row(fake_llm, pg):
    [row] = await _amounts(fake_llm, _use(ISIN), _use("2.5% 2030"))
    assert row.canonical_value == 1.25e9 and row.verifier_notes.startswith("Both readings agree")


async def test_a_distinction_only_one_reading_makes_is_one_row_for_a_person(fake_llm, pg):
    [row] = await _amounts(fake_llm, _use("Bond 2030"), _use("Bond 2030", level=None))
    assert row.review_reasons and "only one says what it stands for" in row.verifier_notes


async def test_an_amount_without_a_currency_is_never_a_number_of_euros(fake_llm, pg):
    [row] = await _amounts(fake_llm, _use("Bond 2030", unit=None), _use("Bond 2030", unit=None))
    assert row.canonical_value is None and row.review_reasons


async def test_a_row_copied_from_the_image_is_found_by_its_words(fake_llm, pg):
    other_order = f"{ISIN} 1,250 Bond 2.5% 2030 allocated EUR million"
    [row] = await _amounts(fake_llm, _use("Bond 2030", quote=other_order), _use("Bond 2030", quote=other_order))
    assert row.grounded and row.citations[0].page == 2 and row.citations[0].span_text == "1,250"


async def test_a_number_its_table_does_not_add_up_with_waits_for_a_person(fake_llm, pg):
    table = _document([_page("Contents"), _page("Allocated amount by use, EUR million", "Wind 20321\nSun 843\nHeat 113\nTotal 2,988")])
    uses = [_use(name, value, f"{name} {printed}") for name, value, printed in (("Wind", 20321, "20321"), ("Sun", 843, "843"), ("Heat", 113, "113"))]
    llm = fake_llm(_script(uses, uses))
    rows = [r for r in await _run(llm, _emissions_schema(_money(), types=(USE,)), table) if r.value is not None]
    assert [(r.object_name, "adds up to its printed total only with 2,032" in r.verifier_notes and bool(r.review_reasons)) for r in rows] == [("Wind", True), ("Sun", False), ("Heat", False)]


async def test_a_category_copied_from_the_image_is_found_by_its_words(fake_llm, pg):
    category = FieldDefinition(field_id="category", name="category", description="d", data_type="string", extraction_instructions="i", object_type="use",
                               allowed_values=["wind", "sun"])
    row = f"{ISIN} Bond 2.5% 2030 allocated EUR million"
    use = ObjectDraft(name="Bond 2030", facts=[FactDraft(field_id="category", value="wind", page=2, quote=row)])
    [read] = [r for r in await _run(fake_llm(_script([use], [use])), _emissions_schema(category, types=(USE,)), TABLE) if r.value]
    assert read.grounded and not read.review_reasons


async def test_a_short_quote_counts_when_its_value_stands_on_the_page_once(fake_llm, pg):
    [row] = await _amounts(fake_llm, _use("Bond 2030", quote="1,250"), _use("Bond 2030", quote="1,250"))
    assert row.grounded and row.citations[0].span_text == "1,250"


async def test_a_total_beside_its_own_parts_is_no_conflict(fake_llm, pg):
    table = _document([_page("Contents"), _page("Allocated amount by country, EUR million", "Alphaland total 1,250\nAlphaland wind 1,000\nAlphaland sun 250")])

    def read(*lines):
        return ObjectDraft(name="Alphaland", facts=[_use("", value, f"Alphaland {name}").facts[0] for name, value in lines])

    total, wind, sun = ("total 1,250", 1250), ("wind 1,000", 1000), ("sun 250", 250)
    for others, codes in (((wind, sun), []), ((wind,), ["conflict"])):
        llm = fake_llm(_script([read(total, *others)], [read(total, *others)]))
        [row] = [r for r in await _run(llm, _emissions_schema(_money(), types=(USE,)), table) if r.value is not None]
        assert row.value == 1250 and [r.value for r in row.review_reasons] == codes and len(row.alternatives) >= len(others)


async def test_a_value_that_is_not_on_the_page_is_not_grounded_by_words(fake_llm, pg):
    made_up = f"{ISIN} 1,999 Bond 2.5% 2030 allocated EUR million"
    [row] = await _amounts(fake_llm, _use("Bond 2030", 1999, made_up), _use("Bond 2030", 1999, made_up))
    assert not row.grounded


# --- pages ---


def test_picture_pages_next_to_a_page_found_are_read_too(tmp_path, monkeypatch):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    doc = _document(["Cover " * 100, "text " * 100, "Chart", "text " * 100, "Note"], local_path=str(pdf))
    monkeypatch.setattr(page_evidence, "_is_picture", lambda page: page == "drawn")

    class Pdf(list):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    monkeypatch.setattr("pymupdf.open", lambda path: Pdf(["-", "-", "drawn", "-", "plain"]))
    found = [page_evidence._page(doc, 2)]
    assert [c.page for c in with_picture_pages(found, [doc])] == [2, 3]
    assert with_picture_pages([], [doc]) == []  # nothing found: no page tells where to look


def test_wide_reading_adds_the_pages_beside_a_page_found_and_those_with_figures():
    doc = _document([f"page {n}" for n in range(1, 8)] + ["Wind 2,032 MW, sun 843 MW", "Year 2025"])
    found = [page_evidence._page(doc, n) for n in (1, 2, 5)]
    assert [c.page for c in with_wide_reading(found, [doc])] == [1, 2, 5, 3, 4, 6, 8]
    assert with_wide_reading([], [doc]) == []


@pytest.mark.parametrize(("text", "read"), [
    ("Avoided emissions 12 ktCO2e in 2024 and 14 in 2025", True),  # the unit inside a longer one
    ("AVOIDED 12 tco2 34 56", True),
    ("Vermiedene Emissionen 12 14 tCO2 16", True),  # the beginning of a word
    ("Avoided emissions 12 tCO2", False),  # one number
    ("Avoided 12 14 16 tonnes", False),  # another unit
    ("Unavoided 12 14 16 tCO2", False),  # not the beginning
    ("Power of 12 14 16 MW avoided", True),
    ("The 12 14 16 MWs avoided", False),  # two letters stand alone
])
def test_a_page_with_a_unit_a_word_and_numbers_is_read(text, read):
    assert worded_pages(["Contents", text], ["tCO2", "MW"], ["avoid", "vermied"]) == ([2] if read else [])


def test_worded_pages_join_what_the_search_found_once():
    doc = _document(["Contents", "Avoided 12 14 16 tCO2", "text", "Avoided 1 2 3 tCO2"])
    found = [page_evidence._page(doc, n) for n in (3, 2)]
    assert [c.page for c in with_worded_pages(found, [doc], ["tCO2"], ["avoid"])] == [3, 2, 4]


def test_a_long_report_keeps_the_pages_with_the_most_figures_in_order():
    texts = ["Avoided 12 14 16 tCO2"] * 30 + ["Avoided 1,200 1,400 1,600 tCO2"] * MAX_WORDED_PAGES
    assert worded_pages(texts, ["tCO2"], ["avoid"]) == list(range(31, 31 + MAX_WORDED_PAGES))


# --- a table against its printed total ---

PRINTED = printed_numbers("Wind 2,032\nSun 843\nHeat 113\nTotal 2,988")


@pytest.mark.parametrize(("rows", "found"), [
    ([2032, 843, 113], {}),
    ([2.032, 843, 113], {0: 2032}),  # the comma read as a decimal point
    ([2032, 8431, 113], {1: 843}),  # with the mark of a footnote
    ([2032, 843, 500], {}),  # nothing makes it fit: the total may cover rows that were not read
    ([2.032, 843], {}),
])
def test_a_misread_number_is_the_one_that_makes_the_table_add_up(rows, found):
    assert misread_rows(rows, PRINTED) == found


def test_a_reading_that_takes_too_long_is_split(monkeypatch):
    monkeypatch.setattr(object_reading, "READING_SECONDS", 0.05)
    sizes = []

    class Slow:
        async def complete_structured(self, *, prompt, output_model, **_):
            sizes.append(prompt.count("Contents") + prompt.count(ROW))
            if sizes[-1] > 1:
                await asyncio.sleep(5)
            return output_model(objects=[]), object()

    question = ObjectQuestion("Acme", USE, [_money()], [])
    read = asyncio.run(object_reading.read_objects(question, [page_evidence._page(TABLE, 1), page_evidence._page(TABLE, 2)], Slow()))
    assert sizes == [2, 1, 1] and read.answered and read.failed == 0
