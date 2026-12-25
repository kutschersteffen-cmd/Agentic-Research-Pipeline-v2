"""Tables of green bond reports: units as their headers print them, pages that are only a picture, rows copied from an image,
and two readings that name one bond differently."""

from __future__ import annotations

import asyncio

import pytest

from arp.extraction import object_reading, page_evidence
from arp.extraction.extractor_agent import PeriodValue
from arp.extraction.object_reading import FactDraft, ObjectDraft, ObjectQuestion
from arp.extraction.page_evidence import with_picture_pages
from arp.normalise.currency import report_currency
from arp.normalise.units import convert
from arp.normalise.value import typed_value
from arp.presets.registry import PRESETS
from arp.schemas.datapoints import CheckConfig, FieldDefinition
from arp.schemas.object_types import ObjectType
from tests.test_object_types import _document, _page, _run, _script
from tests.test_object_types import _schema as _emissions_schema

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
