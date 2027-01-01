import pytest

from arp.extraction.extractor_agent import PeriodValue
from arp.normalise import fx
from arp.normalise.value import base_unit, hides_scale, typed_value
from arp.schemas.datapoints import FieldDataType, FieldDefinition, ValueState
from arp.schemas.review import ReasonCode


def _field(data_type=FieldDataType.NUMBER, unit=None):
    return FieldDefinition(name="f", description="f", data_type=data_type, unit=unit, extraction_instructions="f")


def test_tonnes_in_thousands_converts_and_keeps_text():
    pv = PeriodValue(value=1234.0, raw_value_text="1,234", unit_text="thousand tonnes CO2e", period_text="FY2023")
    tv = typed_value(_field(unit="tCO2e"), pv, fiscal_year_end="12-31", decimal="point")
    assert tv.canonical_value == 1_234_000.0
    assert tv.canonical_unit == "tCO2e"
    assert tv.scale_applied == 1000.0
    assert tv.unit == "thousand tonnes CO2e"
    assert tv.value == 1234.0
    assert tv.reasons == []
    assert (tv.period_start, tv.period_end) == ("2023-01-01", "2023-12-31")
    assert tv.reported_precision == 0


def test_scale_stated_twice_differs_is_check_failed():
    pv = PeriodValue(value=1.2, raw_value_text="$1.2bn", unit_text="USD millions", period_text="FY2023")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT, unit="USD millions"), pv, fiscal_year_end="12-31")
    assert tv.canonical_value is None
    assert tv.reasons == [ReasonCode.CHECK_FAILED]
    assert "scale stated twice and differs" in tv.notes


def test_scale_stated_twice_and_agreeing_is_applied_once():
    pv = PeriodValue(value=1.2, raw_value_text="$1.2bn", unit_text="USD billions", period_text="FY2023")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT, unit="USD millions"), pv, fiscal_year_end="12-31")
    assert tv.canonical_value == 1200.0
    assert tv.reasons == []


def test_ambiguous_scale_is_check_failed():
    pv = PeriodValue(value=1.2, raw_value_text="1.2", unit_text="m USD", period_text="FY2023")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT, unit="USD millions"), pv, fiscal_year_end="12-31")
    assert tv.canonical_value is None
    assert tv.reasons == [ReasonCode.CHECK_FAILED]
    assert tv.notes


@pytest.mark.parametrize(("unit_text", "raw", "canonical"), [
    ("(In millions)", "$ 391,035", 391_035e6),
    ("(Dollars in millions)", "391,035", 391_035e6),
    ("in millions, except per share data", "$ 391,035", 391_035e6),
    ("In thousands of euros unless otherwise stated", "391,035", 391_035e3),
    ("Unless otherwise stated, in thousands of euros", "391,035", 391_035e3),
    ("U.S. dollars in millions", "391,035", 391_035e6),
    ("€bn, except per share data", "391,035", 391_035e9),
    ("€bn", "391,035", 391_035e9),
    ("TEUR", "391,035", 391_035e3),
    ("T€", "391,035", 391_035e3),
    ("kEUR", "391,035", 391_035e3),
    ("MEUR", "391,035", 391_035e6),
])
def test_scale_in_a_table_header_is_applied(unit_text, raw, canonical):
    pv = PeriodValue(value=391_035.0, raw_value_text=raw, unit_text=unit_text, period_text="FY2025")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT), pv, fiscal_year_end="12-31", decimal="point")
    assert (tv.canonical_value, tv.reasons) == (canonical, [])


@pytest.mark.parametrize("unit_text", ["$M", "US$m", "€m", "EURm"])
def test_a_glued_m_is_as_ambiguous_as_one_on_its_own(unit_text):
    pv = PeriodValue(value=391_035.0, raw_value_text="391,035", unit_text=unit_text, period_text="FY2025")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT), pv, fiscal_year_end="12-31", decimal="point")
    assert (tv.canonical_value, tv.reasons) == (None, [ReasonCode.CHECK_FAILED])


@pytest.mark.parametrize(("name", "data_type", "unit", "value", "unit_text"), [
    ("Diluted earnings per share", FieldDataType.CURRENCY_AMOUNT, "USD", 6.11, "in millions, except per share data"),
    ("Ergebnis je Aktie", FieldDataType.CURRENCY_AMOUNT, "EUR", 6.11, "in millions, except per share data"),
    ("Number of employees", FieldDataType.NUMBER, "1", 164_000.0, "in millions, except employee data"),
    ("Number of stores", FieldDataType.NUMBER, "1", 2_300.0, "Dollars in millions, except store count"),
    ("Net leverage ratio", FieldDataType.NUMBER, None, 2.1, "in millions, except ratios"),
    ("Average realized price per barrel", FieldDataType.CURRENCY_AMOUNT, None, 71.2, "in millions, except per barrel data"),
    ("Average revenue per user", FieldDataType.CURRENCY_AMOUNT, None, 48.1, "(in millions, except ARPU)"),
    ("Number of employees", FieldDataType.NUMBER, "1", 164_000.0, "(Dollars in millions)"),
    ("Number of employees", FieldDataType.NUMBER, None, 164_000.0, "(U.S. dollars in millions)"),
    ("Net leverage ratio", FieldDataType.NUMBER, None, 2.1, "(Dollars in millions)"),
    ("Operating margin", FieldDataType.PERCENTAGE, None, 12.5, "in millions, except percentages"),
])
def test_a_figure_the_scale_of_the_header_may_not_apply_to_goes_to_review(name, data_type, unit, value, unit_text):
    field = _field(data_type).model_copy(update={"name": name, "unit": unit})
    tv = typed_value(field, PeriodValue(value=value, raw_value_text=f"{value:g}", unit_text=unit_text, period_text="FY2025"), fiscal_year_end="12-31")
    assert (tv.canonical_value, tv.reasons) == (None, [ReasonCode.CHECK_FAILED])


@pytest.mark.parametrize("unit", ["1", None])
@pytest.mark.parametrize(("value", "unit_text"), [(0.4, "incidents (per million)"), (800.0, "Precipitation (mm)"), (3.2, "FTE/€bn")])
def test_a_scale_word_in_an_unknown_unit_is_not_applied(value, unit_text, unit):
    field = _field().model_copy(update={"unit": unit})
    tv = typed_value(field, PeriodValue(value=value, raw_value_text=f"{value:g}", unit_text=unit_text, period_text="FY2025"), fiscal_year_end="12-31")
    assert tv.canonical_value in (value, None)


@pytest.mark.parametrize("unit_text", ["distance (m)", "MW", "Mt", "$/MWh", "m²"])
def test_a_unit_without_a_scale_word_keeps_its_value(unit_text):
    pv = PeriodValue(value=5.0, raw_value_text="5", unit_text=unit_text, period_text="FY2025")
    assert typed_value(_field(), pv, fiscal_year_end="12-31").scale_applied in (1.0, None)


def test_currency_converted_with_rate_stored(monkeypatch):
    monkeypatch.setattr(fx, "_units_per_eur", lambda: {("USD", 2023): 1.1})
    pv = PeriodValue(value=100.0, raw_value_text="100", unit_text="EUR millions", period_text="FY2023")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT, unit="USD millions"), pv, fiscal_year_end="12-31")
    assert tv.canonical_value == pytest.approx(110.0)
    assert tv.canonical_unit == "USD millions"
    assert tv.fx_rate == 1.1
    assert tv.fx_rate_ref == "fx_v2:EUR->USD:2023"
    assert tv.value == 100.0 and tv.unit == "EUR millions"
    assert tv.reasons == []


def test_missing_fx_rate_flags_check_failed(monkeypatch):
    monkeypatch.setattr(fx, "_units_per_eur", lambda: {})
    pv = PeriodValue(value=100.0, raw_value_text="100", unit_text="EUR millions", period_text="FY2023")
    tv = typed_value(_field(FieldDataType.CURRENCY_AMOUNT, unit="USD millions"), pv, fiscal_year_end="12-31")
    assert tv.canonical_value is None
    assert tv.fx_rate is None
    assert tv.reasons == [ReasonCode.CHECK_FAILED]
    assert "no FX rate EUR 2023 in fx_v2" in tv.notes


def _converted(amount: float, currency: str, period: str):
    pv = PeriodValue(value=amount, raw_value_text=f"{amount:g}", unit_text=currency, period_text=period)
    return typed_value(_field(FieldDataType.CURRENCY_AMOUNT, unit="USD"), pv, fiscal_year_end="12-31")


def test_euro_and_pound_are_converted_with_the_ecb_average():  # AC-27, AC-28
    eur, gbp = _converted(100.0, "EUR", "FY2024"), _converted(100.0, "GBP", "FY2024")
    assert eur.fx_rate == pytest.approx(1.0824, abs=0.0001)
    assert eur.fx_rate_ref == "fx_v2:EUR->USD:2024"
    per_eur = fx._units_per_eur()
    assert gbp.canonical_value == pytest.approx(100 * per_eur["USD", 2024] / per_eur["GBP", 2024], abs=0.01)


def test_a_year_missing_in_the_table_names_the_currency_and_the_table():
    tv = _converted(100.0, "EUR", "FY2018")
    assert tv.canonical_value is None and "no FX rate EUR 2018 in fx_v2" in tv.notes


def test_no_field_unit_scales_into_base_unit():
    pv = PeriodValue(value=2.0, raw_value_text="2 million", unit_text="tonnes", period_text="FY2023")
    tv = typed_value(_field(), pv, fiscal_year_end="12-31")
    assert (tv.canonical_value, tv.canonical_unit, tv.scale_applied) == (2_000_000.0, "t", 1_000_000.0)  # factor-1 unit renamed, not converted


def test_zero_states():
    found_zero = typed_value(_field(), PeriodValue(value=0.0, unit_text="t"), fiscal_year_end=None)
    assert found_zero.value_state == ValueState.ZERO
    stated_zero = typed_value(_field(), PeriodValue(value=None, state="zero"), fiscal_year_end=None)
    assert stated_zero.value_state == ValueState.ZERO and stated_zero.value == 0.0


def test_assumed_fiscal_year_end_qualifier_and_basis():
    pv = PeriodValue(value="yes", period_text="FY2024", basis_text="market-based", raw_value_text="restated")
    tv = typed_value(_field(FieldDataType.STRING), pv, fiscal_year_end=None)
    assert tv.canonical_value is None
    assert tv.basis == "market_based"
    assert tv.qualifiers == ["restated", "fiscal_year_end_assumed"]


def test_unit_read_from_raw_text_when_unit_text_missing():
    pct = typed_value(_field(FieldDataType.PERCENTAGE, unit="%"), PeriodValue(value=12.5, raw_value_text="12.5%"),
                      fiscal_year_end="12-31")
    assert (pct.canonical_value, pct.canonical_unit, pct.reasons) == (12.5, "%", [])
    t = typed_value(_field(unit="t"), PeriodValue(value=1234.0, raw_value_text="1,234 thousand tonnes"),
                    fiscal_year_end="12-31", decimal="point")
    assert (t.canonical_value, t.canonical_unit, t.scale_applied, t.reasons) == (1_234_000.0, "t", 1000.0, [])


@pytest.mark.parametrize(("unit_text", "raw", "want"), [("1,000 tCO2e", "2,507", 2_507_000.0), ("1 000 tCO2e", "2,507", 2_507_000.0),
                                                       ("1000 tCO2e", "2,507", 2_507_000.0), ("(1,000 tCO2e)", "2,507", 2_507_000.0),
                                                       ("in 1,000 tCO2e", "2,507", 2_507_000.0)])
def test_a_heading_that_counts_in_1000_is_a_scale(unit_text, raw, want):
    tv = typed_value(_field(unit="tCO2e"), PeriodValue(value=2507.0, raw_value_text=raw, unit_text=unit_text),
                     fiscal_year_end="12-31", decimal="point")
    assert (tv.canonical_value, tv.scale_applied, tv.reasons) == (want, 1000.0, [])


def test_the_value_1000_beside_its_unit_is_no_scale():
    for raw in ("1,000 tCO2e", "1000 tCO2e"):
        tv = typed_value(_field(unit="tCO2e"), PeriodValue(value=1000.0, raw_value_text=raw, unit_text="1,000 tCO2e"),
                         fiscal_year_end="12-31", decimal="point")
        assert tv.canonical_value is None and tv.reasons == [ReasonCode.CHECK_FAILED]


def test_no_unit_anywhere_is_check_failed():
    tv = typed_value(_field(unit="tCO2e"), PeriodValue(value=1234.0, raw_value_text="1,234"), fiscal_year_end="12-31",
                     decimal="point")
    assert tv.canonical_value is None
    assert tv.reasons == [ReasonCode.CHECK_FAILED]
    assert tv.notes and "no unit" in tv.notes[0]


def test_scale_word_needs_a_boundary():
    tv = typed_value(_field(), PeriodValue(value=1234.0, raw_value_text="1,234 m3", unit_text="m3"), fiscal_year_end=None, decimal="point")
    assert tv.reasons == [] and tv.scale_applied == 1.0


def test_numeric_string_is_parsed():
    pv = PeriodValue(value="1,234", raw_value_text="1,234 tonnes", unit_text="tonnes", period_text="FY2023")
    tv = typed_value(_field(), pv, fiscal_year_end="12-31")
    assert tv.value == 1234.0
    assert tv.canonical_value == 1234.0
    assert tv.reasons == ["number_locale_ambiguous"]  # "1,234" with no known locale (E48)
    assert typed_value(_field(), PeriodValue(value="0", raw_value_text="0"), fiscal_year_end=None).value_state == ValueState.ZERO


def test_unparseable_numeric_string_is_check_failed():
    tv = typed_value(_field(), PeriodValue(value="about a third", raw_value_text="about a third"), fiscal_year_end=None)
    assert tv.value == "about a third"
    assert tv.reasons == [ReasonCode.CHECK_FAILED]
    assert tv.canonical_value is None


@pytest.mark.parametrize("unit, base", [
    ("€ million", ("EUR", 1e6)), ("EUR million", ("EUR", 1e6)), ("EUR bn", ("EUR", 1e9)), ("percent", ("%", 1.0)),
    ("million metric tons CO2e", ("tCO2e", 1e6)), ("in €", ("EUR", 1.0)),
    ("$ millions", None),  # another dollar is possible
    ("in € millions, except per share data", None), ("kWh/m2 per month", None), ("kg CO2e/MWh", None), ("employees", None),
    ("in millions", None), ("points of a score", None), ("", None),
])
def test_units_that_mean_the_same_have_one_base(unit, base):
    known = base_unit(unit)
    assert known == (base and (base[0], pytest.approx(base[1])))


@pytest.mark.parametrize("unit, raw, hidden", [
    ("€", "€1.2 billion", True), ("tonnes", "2 million", True), ("€", "€5 m", True),  # "m" can be million or thousand
    ("€ billion", "€1.2 billion", False), ("EUR", "EUR 1,234", False), ("million USD/MW", "1.2 million USD/MW", False),
    ("%", "12% of €5 billion", False), ("EUR", None, False), (None, "1.2 billion", False),
    ("USD/MW", "1.2 million USD/MW", True),
    ("EUR", "1.2 EUR billion", True), ("€", "€bn 1.2", True), ("€ million", "€1.2 billion", True), ("HKD", "HKD 1.2 billion", True),
    ("€ million", "€1,200 million (2023: €1.1 billion)", False), ("Mt", "1.2 million tonnes", False), ("GWh", "12.5 thousand GWh", True),
    ("m3", "1.2 million m3", True), ("m3", "1.2 million m³", True), ("m2", "12.3 million m2", True), ("million m3", "1.2 million m3", False),
    ("m³", "1,234 m3", False), ("cubic metres", "1,234 m3", False), ("ML", "1,234 ML (1,234,000 m3)", False),
    ("SEK", "SEKm 1,234", True), ("DKK", "DKKbn 1.2", True), ("SEK million", "SEKm 1,234", False),
    ("SEK", "MSEK 1,234", True), ("EUR", "EUR 1.2 billion1", True), ("€", "€1.2 billion²", True), ("tCO2e", "1.2 million1 tCO2e", True), ("m2", "1,234 km2", False), ("m³", "1,234m³", False), ("m3", "1,234m3", False), ("m²", "1,234 m²1", False),
    ("NOK", "NOK 1,234", False),
    ("TEUR", "TEUR 1,234", False), ("tCO2e", "12,345 tCO2e", False), ("€ million", "€11,115 million", False), ("Mio. €", "11.115 Mio. €", False),
    ("in € millions", "1,234", False), ("points", "by 2030, 5 million tonnes", False), ("year", "by 2030, 5 million tonnes", False),
])
def test_a_scale_only_the_raw_text_states_is_hidden(unit, raw, hidden):
    assert hides_scale(unit, raw) is hidden
