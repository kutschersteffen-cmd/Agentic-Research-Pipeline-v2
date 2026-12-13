"""Pairing and outcomes of a provider benchmark (spec provider-benchmark, decisions 7-9 and 12), without a database."""

from datetime import UTC, date, datetime

import pytest

from arp.db.models import ValueState
from arp.provider_benchmark.compare import ArpObs, ComparisonRow, comparison_csv, field_result, outcome, pair, wilson
from arp.provider_benchmark.files import BenchmarkError, parse_file
from arp.provider_benchmark.mapping import MappingRow, suggest_field

P = date(2024, 12, 31)
MAPPED = MappingRow(provider_code="X", provider_name="X", data_type="number", field_id="f", field_name="F")


def obs(value, *, state="found", canonical="same", period=P, n=1, created=1):
    canon = value if canonical == "same" else canonical
    return ArpObs(n, datetime(2026, 1, created, tzinfo=UTC), value, canon, "t", ValueState(state), period)


@pytest.mark.parametrize(("provider", "arp", "data_type", "tol", "scale", "expected"), [
    (1200, obs(1205), "number", 1, 1, "equal"),  # AC-25
    (1000.5, obs(1100), "number", 1, 1, "different"),
    (0, obs(0, state="zero"), "number", 1, 1, "equal"),  # AC-26
    (0, obs(0.001), "number", 1, 1, "different"),
    (45, obs(0.452), "number", 1, 0.01, "equal"),  # AC-27
    (1203, obs("1203", canonical=None), "number", 1, 1, "different"),  # AC-27b
    (10, obs("ten", canonical=None), "number", 1, 1, "different"),  # AC-28c
    ("n/q", obs(10), "number", 1, 1, "different"),
    ("Yes", obs(True), "boolean", 0, 1, "equal"),  # AC-28a
    ("n", obs(True), "boolean", 0, 1, "different"),
    ("maybe", obs(True), "boolean", 0, 1, "different"),
    (" Net  Zero 2050 ", obs("net zero 2050"), "string", 0, 1, "equal"),  # AC-28b
    ("1", obs("yes"), "string", 0, 1, "different"),
    (50, obs(None, state="not_found"), "number", 1, 1, "provider_only"),  # decision 12a
    (50, obs(None, state="not_applicable"), "number", 1, 1, "provider_only"),
    (50, None, "number", 1, 1, "no_result"),
    (None, obs(7), "number", 1, 1, "arp_only"),
    (None, None, "number", 1, 1, "both_empty"),
    (None, obs(None, state="not_found"), "number", 1, 1, "both_empty"),
])
def test_outcome(provider, arp, data_type, tol, scale, expected):
    assert outcome(provider, arp, data_type, tol, scale) == expected


def test_pairing_window_ties_and_undated():  # AC-29
    days = {"C1": [date(2024, 9, 30), date(2023, 12, 31)], "C2": [date(2025, 1, 31), date(2024, 10, 31)], "C4": [date(2024, 6, 30)],
            "C5": [date(2024, 11, 30), date(2025, 1, 31)]}
    pick = {k: pair([obs(i, period=d, n=i) for i, d in enumerate(v, 1)], P, 2024) for k, v in days.items()}
    assert pick["C1"].period_end == date(2024, 9, 30)  # 92 days, inclusive
    assert pick["C2"].period_end == date(2025, 1, 31)  # 31 days against 61
    assert pick["C4"] is None  # 184 days
    assert pick["C5"].period_end == date(2025, 1, 31)  # tie at 31 days: the later period end
    undated = [obs(50, period=None)]
    assert pair(undated, P, 2024).value == 50 and pair(undated, P, 2023) is None


def test_wilson_interval_and_pass():  # AC-25
    low, high = wilson(1, 2)
    assert (round(low, 4), round(high, 4)) == (0.0945, 0.9055)
    row = ComparisonRow(company_id="c", company_name="A", provider_code="X", field_id="f", outcome="equal")
    none = field_result(MAPPED, [], 0.99, 0.98)
    assert (none.agreement, none.coverage, none.passed) == (None, None, None)
    only = field_result(MAPPED, [row.model_copy(update={"outcome": "provider_only"})], 0.99, 0.98)
    assert (only.agreement, only.coverage, only.passed) == (None, 0.0, None)


def test_csv_header_and_number_format():  # AC-34
    arp = {"value": 1100.0, "unit": "t", "value_state": "found", "period_end": "2024-12-31", "page": 14, "quote": "Scope 1: 1,100 t"}
    row = ComparisonRow(company_id="c1", company_name="Beta Inc", provider_code="SCOPE1", field_id="f", outcome="different",
                        provider_value=1000.5, provider_unit="t", arp=arp)
    head, line = comparison_csv([row], "2024-12-31").split("\n")[:2]
    assert head == "company_id,company,provider_code,field_id,period_end,outcome,provider_value,provider_unit,arp_value,arp_unit,arp_period_end,arp_page,arp_quote,class,stage"
    assert line == 'c1,Beta Inc,SCOPE1,f,2024-12-31,different,1000.5,t,1100,t,2024-12-31,14,"Scope 1: 1,100 t",,'


def test_suggestions():  # AC-16b
    fields = [("a", "Scope 1 east"), ("b", "Scope 1 west"), ("c", "Climate policy")]
    assert suggest_field("SCOPE_1", "Scope 1", fields) == ("a", "Scope 1 east")
    assert suggest_field("CRX", "Climate exposure score rating", fields) is None


def test_file_parsing_edges():
    parsed = parse_file(b"isin,metric_code,value,period_end\nUS1,A,1.5,2024-12-31\nUS1,B,x,2024-12-31\nUS2,A,,2024-12-31\n", "f.csv", None)
    assert [(x.code, x.data_type) for x in parsed.metrics] == [("A", "number"), ("B", "string")]
    assert (parsed.data_rows, parsed.blank_values, len(parsed.issuers)) == (3, 1, 2)
    with pytest.raises(BenchmarkError) as err:
        parse_file(b"isin,period_end,value\nUS1,2024,1\n", "f.csv", None)
    assert err.value.detail == "Row 2: 2024 is not a date (use YYYY-MM-DD)."
    year = parse_file(b"isin,fiscal_year,Scope\nUS1,2024,5\n", "f.csv", None)
    assert year.rows[0].period_end == date(2024, 12, 31)


def test_error_row_numbers_count_blank_lines():
    with pytest.raises(BenchmarkError) as err:
        parse_file(b"isin,period_end,value\nUS1,2024-12-31,1\n\nUS1,31.12.2024,1\n", "f.csv", None)
    assert err.value.detail == "Row 4: 31.12.2024 is not a date (use YYYY-MM-DD)."


def test_interval_never_leaves_zero_to_one():
    low, high = wilson(0, 5)
    assert (str(round(low, 4)), high < 1) == ("0.0", True)
    assert wilson(5, 5)[1] == 1.0
