"""One unit in the spellings reports use, and the lookalikes that must never pass for it."""

from __future__ import annotations

import pytest

from arp.extraction.extractor_agent import PeriodValue
from arp.normalise.units import convert, names_money
from arp.normalise.value import typed_value
from arp.schemas.common import Citation, DocType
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
    ("tCO2eq/000", "tCO2e", 2000), ("tCO₂e/'000", "tCO2e", 2000), ("EUR mill.", "EUR", 2e6), ("SEK mill", "SEK", 2e6), ("sqm", "m2", 2), ("square metres", "m2", 2), ("million sqm", "m2", 2e6), ("000 sqm", "m2", 2000), ("m²", "m2", 2), ("000 m³", "m3", 2000), ("cbm", "m3", 2),
    ("kilolitres", "m3", 2), ("in kilolitres", "m3", 2), ("Kl", "m3", 2), ("KL", "m3", 2), ("million kilolitres", "m3", 2e6)])
def test_scales_and_other_units_in_the_spellings_of_reports(printed, unit, value):
    assert _yearly(unit, printed) == pytest.approx(value)


@pytest.mark.parametrize(("printed", "unit"), [
    ("tons of CO2", "tCO2e"), ("short tons of CO2", "tCO2e"), ("CO2", "tCO2e"), ("mt CO2", "tCO2e"), ("m tCO2", "tCO2e"),
    ("MW", "MWh"), ("MWh", "MW"), ("MWp", "MW"), ("m3", "m2"), ("m2", "m3"), ("m sqm", "m2"), ("kgCO2/m2", "tCO2e"), ("gCO2/kWh", "tCO2e")])
def test_a_lookalike_waits_for_a_person(printed, unit):
    assert _yearly(unit, printed) is None


def test_a_ton_of_material_is_no_ton_of_co2():
    assert convert(1, "t", "tCO2e").value is None


def _amount(printed: str) -> tuple[float | None, str | None]:
    field = FieldDefinition(field_id="x", name="x", description="d", data_type="currency_amount", unit=None, extraction_instructions="i")
    typed = typed_value(field, PeriodValue(value=2, raw_value_text="2", unit_text=printed, period_text="2025"), fiscal_year_end=None)
    return typed.canonical_value, typed.canonical_unit


@pytest.mark.parametrize(("printed", "value", "currency"), [
    ("mn PLN", 2e6, "PLN"), ("PLN mln", 2e6, "PLN"), ("mln zł", 2e6, "PLN"), ("TPLN", 2000, "PLN"), ("CZK bn", 2e9, "CZK"), ("Kč", 2, "CZK"), ("HUF million", 2e6, "HUF"),
    ("MSEK", 2e6, "SEK"), ("kSEK", 2000, "SEK"), ("mEUR", 2e6, "EUR"), ("EUR mld.", 2e9, "EUR"), ("US$ million", 2e6, "USD"), ("HK$ million", 2e6, "HKD"),
    ("S$", 2, "SGD"), ("NZ$", 2, "NZD"), ("RMB million", 2e6, "CNY")])
def test_an_amount_in_the_spellings_of_reports(printed, value, currency):
    assert _amount(printed) == (value, currency)


def test_an_amount_in_zloty_is_converted_with_the_rate_of_its_year():
    field = FieldDefinition(field_id="x", name="x", description="d", data_type="currency_amount", unit="EUR", extraction_instructions="i")
    typed = typed_value(field, PeriodValue(value=430.57957, raw_value_text="430.57957", unit_text="PLN", period_text="2024"), fiscal_year_end=None)
    assert (typed.canonical_value, typed.fx_rate_ref) == (pytest.approx(100), "fx_v2:PLN->EUR:2024")


@pytest.mark.parametrize(("printed", "unit", "value"), [
    ("Mm3", "m3", 2e6), ("Mm³/year", "m3", 2e6), ("hm3", "m3", 2e6), ("Nm3", "Nm3", 2), ("million passenger-km", "pkm", 2e6), ("tonne-km", "tkm", 2)])
def test_volumes_and_transport_in_the_spellings_of_reports(printed, unit, value):
    assert _yearly(unit, printed) == value


@pytest.mark.parametrize(("printed", "unit"), [("mm3", "m3"), ("Nm3", "m3"), ("tons", "t")])  # a cubic millimetre, gas at 0 °C, maybe short tons
def test_a_volume_or_ton_that_can_mean_something_else_waits_for_a_person(printed, unit):
    assert _yearly(unit, printed) is None


def test_a_dollar_sign_with_its_country_makes_no_letter_a_currency():
    assert names_money("US$ 5 million") and names_money("PLN 5 million")
    assert not names_money("SHARE of KM")


@pytest.mark.parametrize(("printed", "value", "currency"), [
    ("₹ crore", 2e7, "INR"), ("₹ in crore", 2e7, "INR"), ("INR crores", 2e7, "INR"), ("₹ lakh", 2e5, "INR"), ("Millionen Euro", 2e6, "EUR"),
    ("millions d’euros", 2e6, "EUR"), ("milliards d'euros", 2e9, "EUR"), ("in millions of €, earnings per share in €", 2e6, "EUR")])
def test_an_amount_in_crore_and_in_spelled_out_currencies(printed, value, currency):
    assert _amount(printed) == (value, currency)


def _money(printed: str, currency: str | None, name: str = "Revenue", unit: str | None = "INR"):
    field = FieldDefinition(field_id="x", name=name, description="d", data_type="currency_amount", unit=unit, extraction_instructions="i")
    return typed_value(field, PeriodValue(value=2, raw_value_text="2", unit_text=printed, period_text="2025"), fiscal_year_end=None, currency=currency)


@pytest.mark.parametrize("printed", ["(I in crore)", "H crore", "` in crore", "crore", "Rs. crore"])
def test_a_rupee_sign_lost_in_the_pdf_is_the_currency_of_the_report(printed):
    assert _money(printed, "INR").canonical_value == 2e7
    assert _money(printed, None).canonical_value is None  # no currency known: a person decides


def test_an_amount_in_rupees_is_converted_with_the_rate_of_its_year():
    assert _money("₹ crore", None, unit="EUR").fx_rate_ref == "fx_v2:INR->EUR:2025"


def test_the_scale_of_a_statement_is_not_the_scale_of_its_earnings_per_share():
    heading = "in millions of €, earnings per share in €"
    assert _money(heading, None, name="Earnings per share", unit="EUR").canonical_value is None
    assert _money("€ per share", None, unit=None).canonical_value == 2


@pytest.mark.parametrize(("printed", "value"), [("11,75,919", 1175919), ("1,00,50,930", 10050930), ("1'234", 1234), ("1’234’567", 1234567), ("(1,234)", -1234), ("−5.3", -5.3)])
def test_a_number_returned_as_text_in_the_spellings_of_reports(printed, value):
    field = FieldDefinition(field_id="x", name="x", description="d", data_type="number", unit=None, extraction_instructions="i")
    typed = typed_value(field, PeriodValue(value=printed, raw_value_text=printed, period_text="2025"), fiscal_year_end=None, decimal="point")
    assert (typed.value, typed.reasons) == (value, [])


@pytest.mark.parametrize("printed", ["7.0b", "1'23", "1,2,3", "12 apples"])
def test_a_text_that_is_no_clear_number_waits_for_a_person(printed):
    field = FieldDefinition(field_id="x", name="x", description="d", data_type="number", unit=None, extraction_instructions="i")
    assert typed_value(field, PeriodValue(value=printed, raw_value_text=printed, period_text="2025"), fiscal_year_end=None).reasons


@pytest.mark.parametrize(("printed", "unit", "value"), [
    ("tonnes", "tCO2e", 2), ("tonnes/a", "tCO2e", 2), ("million tonnes", "tCO2e", 2e6), ("kg/tonne", "tCO2e/t", 0.002), ("t CO2e", "tCO2e", 2),
    ("tons", "tCO2e", None), ("tonnes m", "tCO2e", None), ("MWh", "tCO2e", None)])  # a ton can be a short ton
def test_a_mass_is_the_gas_where_the_field_says_so(printed, unit, value):
    field = FieldDefinition(field_id="x", name="x", description="d", data_type="number", unit=unit, extraction_instructions="i",
                            check_config=CheckConfig(unit_texts={"per year": "", "mass": "CO2e"}))
    read = PeriodValue(value=2, raw_value_text="2", unit_text=printed, period_text="2025")
    assert typed_value(field, read, fiscal_year_end=None).canonical_value == (None if value is None else pytest.approx(value))
    assert _yearly("tCO2e", "tonnes") is None
    assert _yearly("USD", "USD/000") is None
    other_gas = read.model_copy(update={"citations": [Citation(doc_id="d", doc_type=DocType.OTHER, quote="Methane emissions 2")]})
    plain_mass = value is not None and "CO2" not in printed
    assert typed_value(field, other_gas, fiscal_year_end=None).canonical_value == (None if plain_mass or value is None else pytest.approx(value))
