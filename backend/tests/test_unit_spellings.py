"""One unit in the spellings reports use, and the lookalikes that must never pass for it."""

from __future__ import annotations

import pytest

from arp.extraction.extractor_agent import PeriodValue
from arp.normalise.units import convert
from arp.normalise.value import typed_value
from arp.schemas.datapoints import CheckConfig, FieldDefinition


def _yearly(unit: str, printed: str) -> float | None:
    field = FieldDefinition(field_id="x", name="x", description="d", data_type="number", unit=unit, extraction_instructions="i",
                            check_config=CheckConfig(unit_texts={"per year": ""}))
    value = PeriodValue(value=2, raw_value_text="2", unit_text=printed, period_text="2025")
    return typed_value(field, value, fiscal_year_end=None).canonical_value


@pytest.mark.parametrize("printed", [
    "tCO2e", "t CO₂e", "t CO 2 e", "tCO2-eq", "tonnes of CO2 equivalent", "Tonnen CO2", "tonnes de CO2e", "t-CO2", "metric ton of CO2", "(tCO2e)", "tCO2 tons",
    "tCO2e/an", "tCO2e/y", "tCO2/yr.", "tonnes CO2 per year.", "tonnes de CO2e par an", "t CO2 p.a.", "t CO2e pro Jahr"])
def test_a_tonne_of_co2_in_every_spelling(printed):
    assert _yearly("tCO2e", printed) == 2


@pytest.mark.parametrize(("printed", "unit", "value"), [
    ("ktonne CO2e", "tCO2e", 2000), ("kilotonnes of CO2e", "tCO2e", 2000), ("Mt CO2", "tCO2e", 2e6), ("kgCO2/year", "tCO2e", 0.002),
    ("kWh/an", "MWh", 0.002), ("GWh p.a.", "MWh", 2000), ("MW", "MW", 2), ("MWe", "MW", 2), ("TW", "MW", 2e6),
    ("sqm", "m2", 2), ("square metres", "m2", 2), ("million sqm", "m2", 2e6), ("000 sqm", "m2", 2000), ("m²", "m2", 2), ("000 m³", "m3", 2000), ("cbm", "m3", 2)])
def test_scales_and_other_units_in_the_spellings_of_reports(printed, unit, value):
    assert _yearly(unit, printed) == pytest.approx(value)


@pytest.mark.parametrize(("printed", "unit"), [
    ("tons of CO2", "tCO2e"), ("short tons of CO2", "tCO2e"), ("CO2", "tCO2e"), ("mt CO2", "tCO2e"), ("m tCO2", "tCO2e"),
    ("MW", "MWh"), ("MWh", "MW"), ("MWp", "MW"), ("m3", "m2"), ("m2", "m3"), ("m sqm", "m2"), ("kgCO2/m2", "tCO2e"), ("gCO2/kWh", "tCO2e")])
def test_a_lookalike_waits_for_a_person(printed, unit):
    assert _yearly(unit, printed) is None


def test_a_ton_of_material_is_no_ton_of_co2():
    assert convert(1, "t", "tCO2e").value is None
