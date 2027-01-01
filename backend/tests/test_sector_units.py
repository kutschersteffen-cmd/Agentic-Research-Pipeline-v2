"""Spec sector-schemas, slice 1: units, per-unit conversion, counts (AC-1..6, 77..80, 93..96)."""

import hashlib
import json
from pathlib import Path

import pytest

from arp.normalise.units import convert
from arp.normalise.value import typed_value
from arp.presets.registry import BUILDERS
from arp.schemas.datapoints import FieldDataType, FieldDefinition, PeriodValue

_TABLE = Path(__file__).parent.parent / "arp" / "normalise" / "tables" / "units_v1.csv"


@pytest.mark.parametrize("value, src, dst, want", [
    (2, "GW", "MW", 2000), (3, "TWh", "MWh", 3_000_000), (1.5, "ML", "m3", 1500), (2, "km2", "m2", 2_000_000),
    (500, "kboe/d", "boe/d", 500_000), (100, "million tkm", "tkm", 100_000_000), (4, "ships", "1", 4),
])
def test_ac1_new_dimensions_convert(value, src, dst, want):
    got = convert(value, src, dst)
    assert got.value == pytest.approx(want) and got.reason is None


def test_ac2_per_unit_with_words_after_the_denominator():
    assert convert(620, "kg CO2/t of cementitious material", "tCO2e/t").value == pytest.approx(0.62, abs=1e-9)


def test_ac3_per_word_form():
    assert convert(95, "g CO2 per km", "tCO2e/km").value == pytest.approx(0.000095, abs=1e-12)


def test_ac4_per_unit_dimension_mismatch():
    got = convert(5, "MWh/t", "tCO2e/t")
    assert (got.value, got.reason) == (None, "dimension_mismatch")


def test_ac5_mboe_is_ambiguous():
    got = convert(5, "mboe", "boe")
    assert (got.value, got.ambiguous) == (5000, True)


def test_ac6_old_rows_are_unchanged():
    old = "".join(_TABLE.read_text(encoding="utf8").splitlines(keepends=True)[:51])
    assert hashlib.sha256(old.encode()).hexdigest() == "1620e2907e754dfd096e9fb6b4c2728eec0493aac425e389d5e8cdab8a99f788"


@pytest.mark.parametrize("src, dst, want", [("5 mt CO2", "tCO2e", 5_000_000), ("5 ml", "m3", 5000)])
def test_ac77_case_guarded_spellings_are_ambiguous(src, dst, want):
    value, unit = src.split(" ", 1)
    got = convert(float(value), unit, dst)
    assert got.ambiguous is True and got.value == pytest.approx(want)


def test_the_table_spellings_are_not_ambiguous():
    assert convert(5, "Mt CO2", "tCO2e").ambiguous is False
    assert convert(5, "ML", "m3").ambiguous is False


def test_ac80_needs_fx_and_unknown_per_unit():
    assert convert(10, "EUR/t", "USD/t").reason == "needs_fx"
    assert convert(10, "EUR/t", "USD/t").value is None
    assert convert(10, "foo/t", "USD/t").reason == "unknown_unit"


@pytest.mark.parametrize("value, src, dst, want", [(5, "m²", "m2", 5), (5, "kt CO₂e", "tCO2e", 5000), (5, "bbl/d", "boe/d", 5)])
def test_ac96_sub_and_superscripts(value, src, dst, want):
    assert convert(value, src, dst).value == pytest.approx(want)


def _typed(unit, raw, *, unit_text=None, value=None):
    field = FieldDefinition(field_id="x", name="x", description="d", data_type=FieldDataType.NUMBER, unit=unit, extraction_instructions="e")
    number = float(raw.split()[0].replace(",", "")) if value is None else value
    return typed_value(field, PeriodValue(value=number, raw_value_text=raw, unit_text=unit_text, period_text="2025"), fiscal_year_end=None)


@pytest.mark.parametrize("raw", ["42", "42 tailings facilities"])
def test_ac78_a_count_without_a_known_unit_is_taken_as_is(raw):
    t = _typed("1", raw)
    assert (t.canonical_value, t.reasons) == (42, [])


def test_ac78_a_count_with_a_scale_word():
    assert _typed("1", "12 million people").canonical_value == 12_000_000


def test_ac79_a_count_with_another_dimension_fails_its_check():
    t = _typed("1", "42 MW")
    assert t.canonical_value is None and [str(r) for r in t.reasons] == ["check_failed"]


@pytest.mark.parametrize("unit_text", ["million m3", None])
def test_ac93_scale_word_before_a_cubic_unit(unit_text):
    assert _typed("m3", "1.5 million m3", unit_text=unit_text).canonical_value == pytest.approx(1_500_000)


def test_ac94_subscript_and_trailing_words_in_the_raw_text():
    assert _typed("tCO2e/t", "620 kg CO₂/t of cementitious material").canonical_value == pytest.approx(0.62)


def test_ac95_a_per_unit_in_another_currency_gets_no_rate():
    t = _typed("USD/t", "10 EUR/t")
    assert t.canonical_value is None and [str(r) for r in t.reasons] == ["check_failed"] and t.fx_rate is None


@pytest.mark.parametrize("raw, unit_text, want", [
    ("USD 1.2 million per MW", None, 1_200_000), ("1.2 million USD/MW", None, 1_200_000), ("1.2 million USD/MW", "million USD/MW", 1_200_000),
    ("1.2 million USD/MW", "USD/MW", 1_200_000),
])
def test_review_a_scale_word_in_a_per_unit_is_applied_once(raw, unit_text, want):
    assert _typed("USD/MW", raw, unit_text=unit_text, value=1.2).canonical_value == pytest.approx(want)


def test_review_a_scale_word_only_in_the_denominator_keeps_the_one_of_the_raw_text():
    assert _typed("tCO2e/USD", "1.2 thousand", unit_text="tCO2e/million USD", value=1.2).canonical_value == pytest.approx(0.0012)
    assert _typed("tCO2e/USD", "1.2 thousand tCO2e per million USD", value=1.2).canonical_value == pytest.approx(0.0012)


def test_review_a_scale_word_before_a_per_unit_without_a_currency():
    assert _typed("tCO2e/GWh", "1.5 thousand tCO2e/GWh", value=1.5).canonical_value == pytest.approx(1500)


@pytest.mark.parametrize("raw, unit, value", [
    ("1 500 tCO2e", "tCO2e", 1500), ("Scope 1 1,234 tCO2e", "tCO2e", 1234), ("Energy use at our facilities 1,200 MWh", "MWh", 1200),
])
def test_review_a_number_or_count_word_before_the_value_is_not_its_unit(raw, unit, value):
    t = _typed(unit, raw, value=value)
    assert t.canonical_value == pytest.approx(value) and "check_failed" not in [str(r) for r in t.reasons]


_HASHES = {
    "sch_green_lowcarbon": "1d00e9b408fcc5bc", "sch_eu_taxonomy": "48993fe2ed40c13e", "transition_plan_indicators": "13f8e2366a74159f",
    "sch_transition_capex": "b7830ae22f66d557", "sch_transition_plan_actions": "7c34b223174f3ed5",
    "sch_transition_delivery_kpis": "aca4740cbbdff64e",
}


@pytest.mark.parametrize("preset_id", _HASHES)
def test_ac25_the_existing_presets_keep_their_content(preset_id):
    """The content of every field as dumped on fc1dde81 (sch_transition_capex: plus the search queries of two fields;
    sch_green_lowcarbon as of spec nine-fact-schemas, sch_eu_taxonomy without its `eut_reporting_year`):
    new keys stay out of a definition while unset."""
    fields = BUILDERS[preset_id]().fields  # the builders; PRESETS adds the template keys (spec schema-per-extraction)
    per_field = {
        f.field_id: hashlib.sha256(json.dumps(f.model_dump(mode="json", exclude={"status", "version", "effective_from"}), sort_keys=True).encode()).hexdigest()[:16]
        for f in fields
    }
    assert hashlib.sha256(json.dumps(per_field, sort_keys=True).encode()).hexdigest()[:16] == _HASHES[preset_id]


@pytest.mark.parametrize("value, src, dst, want", [
    (300, "gCO2/kWh", "tCO2e/MWh", 0.3), (95, "gCO2/km", "tCO2e/km", 0.000095), (5000, "litres", "m3", 5), (3, "hectares", "m2", 30000),
])
def test_unit_spellings_of_the_sector_reports(value, src, dst, want):
    got = convert(value, src, dst)
    assert got.value == pytest.approx(want) and got.reason is None


@pytest.mark.parametrize("value, src, dst, want", [
    (2, "megalitres", "m3", 2000), (5, "cubic metres", "m3", 5), (5, "thousand cubic metres", "m3", 5000), (5, "million cubic meters", "m3", 5_000_000),
    (5, "metric tons", "t", 5), (5, "metric tonnes", "t", 5), (2, "acres", "m2", 8093.712), (5, "kilometres", "km", 5),
])
def test_unit_spellings_of_the_nature_reports(value, src, dst, want):
    got = convert(value, src, dst)
    assert got.value == pytest.approx(want) and got.reason is None
