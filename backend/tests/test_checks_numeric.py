import pytest

from arp.checks.numeric import candidates, check_caption_scale, check_number_in_span, check_row_label, names_another, parse_number
from arp.checks.runner import CheckContext
from arp.grounding import ground_citations
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument, TableRef
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDataType, FieldDefinition


def _spec(name="Scope 1 emissions", **kw):
    return FieldDefinition(
        field_id="f1", name=name, description="d", data_type=FieldDataType.NUMBER, extraction_instructions="i", **kw
    )


def _run(check, spec, text, quote, *, value, raw, method="exact", span=None, scale=None, name=None):
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="t", full_text=text)
    start = text.index(quote)
    cit = Citation(
        doc_id="d1", doc_type=DocType.SUSTAINABILITY_REPORT, quote=quote, grounded=True, span_text=span or quote,
        char_start=start, char_end=start + len(quote), match_method=method,
    )
    field = ExtractedField(
        field_id="f1", field_name="f1", value=value, raw_value_text=raw, confidence=0.9,
        value_state="found", citations=[cit], scale_applied=scale, object_name=name,
    )
    ctx = CheckContext(
        company=CompanyRef(company_id="c1", name="A"), issuer_key="k",
        schema=DataPointSchema(name="s", fields=[spec]), documents_by_id={"d1": doc}, record_fields=[field],
    )
    (r,) = check(spec, field, ctx)
    return r


def test_fuzzy_quote_with_changed_digit_fails():
    q = "Scope 1 emissions of 4,270 tCO2e"
    r = _run(check_number_in_span, _spec(), q, q, value=4210.0, raw="4,210", method="fuzzy")
    assert (r.check_id, r.outcome, r.severity) == ("numeric.in_span", "fail", "block")


def test_exact_number_in_span_passes():
    q = "Scope 1 emissions of 4,210 tCO2e"
    r = _run(check_number_in_span, _spec(), q, q, value=4210.0, raw="4,210")
    assert r.outcome == "pass"


@pytest.mark.parametrize(
    "q,value,raw",
    [
        ("Scope 1 4,210 tCO2e", 4210.0, "4,210"),
        ("FY 2023 4.210,5 t", 4210.5, "4.210,5"),
        ("Scope 1 4\u00a0210,5", 4210.5, "4 210,5"),
        ("4,210 1,100", 4210.0, "4,210"),
        ("Scope 1 emissions 2023 4,210", 4210.0, "4,210"),
    ],
)
def test_in_span_value_adjacent_to_digit_tokens(q, value, raw):
    assert _run(check_number_in_span, _spec(), q, q, value=value, raw=raw).outcome == "pass"


@pytest.mark.parametrize("q,joined", [  # spec pdf-raised-digits, AC-16
    ("emissions fell in 2023 89 by", 202389.0),
    ("a target of 592 18 GW", 59218.0),
    ("World total 7 3,700,000 t", 73700000.0),
    ("Scope 1 4,210 tCO2e", 14210.0),
    ("a penalty of EUR 100  114 per tonne", 100114.0),
])
def test_a_number_joined_over_a_space_is_not_in_the_span(q, joined):
    assert _run(check_number_in_span, _spec(), q, q, value=joined, raw=f"{joined:.0f}").outcome == "fail"


@pytest.mark.parametrize("q,value", [  # AC-17
    ("sold 3 700 000 t", 3700000.0), ("sold 3\u00a0700\u00a0000,5 t", 3700000.5), ("sold 3\u202f700 t", 3700.0),
    ("a loss of (3 700 000)", 3700000.0), ("in 2023 3 700 000 t", 3700000.0), ("sold 27 563 529 14 t", 27563529.0),
])
def test_thousands_set_apart_by_spaces_are_one_number(q, value):
    assert _run(check_number_in_span, _spec(), q, q, value=value, raw=str(value)).outcome == "pass"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("1,234.5", 1234.5), ("4.210,5", 4210.5), ("4 210,5", 4210.5), ("(1,234)", -1234.0),
        ("−1,234", -1234.0), ("1'234", 1234.0), ("1,5", 1.5), ("12.5%", 12.5), ("1.234.567", 1234567.0),
    ],
)
def test_parse_number_formats(text, expected):
    assert parse_number(text) == expected


_CAP = "Emissions (in thousands of tonnes)\nScope 1  1,234  1,100\n"


def test_caption_in_thousands_without_scale_warns():
    r = _run(check_caption_scale, _spec(), _CAP, "Scope 1  1,234", value=1234.0, raw="1,234")
    assert (r.check_id, r.outcome, r.severity) == ("numeric.caption_scale", "fail", "warn")


def test_caption_scale_applied_passes():
    r = _run(check_caption_scale, _spec(), _CAP, "Scope 1  1,234", value=1234000.0, raw="1,234", scale=1000.0)
    assert r.outcome == "pass"


def test_german_caption_scale_is_found():
    cap = "Umsatz (in Mio. EUR)\nKonzern  21.460,2  21.156,4\n"
    r = _run(check_caption_scale, _spec(), cap, "Konzern  21.460,2", value=21460.2, raw="21.460,2")
    assert (r.check_id, r.outcome) == ("numeric.caption_scale", "fail")


def test_row_label_mismatch_warns():
    spec = _spec(seed_keywords=["scope 1"])
    t = "Water withdrawal  1,234  1,100\n"
    r = _run(check_row_label, spec, t, "1,234", value=1234.0, raw="1,234")
    assert (r.check_id, r.outcome) == ("numeric.row_label", "fail")
    t = "Scope 1 emissions  1,234  1,100\n"
    assert _run(check_row_label, spec, t, "1,234", value=1234.0, raw="1,234").outcome == "pass"
    t = "Water use rose to 1,234 last year.\n"
    assert _run(check_row_label, spec, t, "1,234", value=1234.0, raw="1,234").outcome == "not_applicable"


# Spec 2026-10-31-extraction-quick-wins, AC-15 to AC-16
_PROSE = "Water withdrawal fell from 1,234 to 1,100 as planned.\n"


@pytest.mark.parametrize("dt,value", [(FieldDataType.BOOLEAN, True), (FieldDataType.ENUM, "eu_taxonomy"),
                                      (FieldDataType.STRING, "text"), (FieldDataType.DATE, "2025-12-31")])
def test_ac15_row_label_not_applicable_for_non_numeric(dt, value):
    spec = _spec(seed_keywords=["scope 1"]).model_copy(update={"data_type": dt, "allowed_values": ["eu_taxonomy"]})
    r = _run(check_row_label, spec, _PROSE, "fell from 1,234 to 1,100", value=value, raw="x")
    assert r.outcome == "not_applicable"


def test_ac16_row_label_still_fails_on_currency():
    spec = _spec(seed_keywords=["scope 1"]).model_copy(update={"data_type": FieldDataType.CURRENCY_AMOUNT})
    r = _run(check_row_label, spec, "Water withdrawal  1,234  1,100\n", "1,234", value=1234.0, raw="1,234")
    assert r.outcome == "fail"


def _checked(document, quote, value):
    """The number check on a quote grounded in the document, as an extraction runs it."""
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="t", full_text=document)
    [cit] = ground_citations([Citation(doc_id="d1", doc_type=doc.doc_type, quote=quote)], {"d1": doc})
    assert cit.grounded and document[cit.char_start:cit.char_end] == cit.span_text
    field = ExtractedField(
        field_id="f1", field_name="f1", value=value, raw_value_text=str(value), confidence=0.9, value_state="found", citations=[cit],
    )
    ctx = CheckContext(
        company=CompanyRef(company_id="c1", name="A"), issuer_key="k",
        schema=DataPointSchema(name="s", fields=[_spec()]), documents_by_id={"d1": doc}, record_fields=[field],
    )
    return check_number_in_span(_spec(), field, ctx)[0].outcome


COMMAS = "Sales were 4,210 in 2024 and 5,310 in 2025.\n"
SPACES = "Sales were 4 210 in 2024 and 5 310 in 2025.\n"


@pytest.mark.parametrize("document,quote,part,whole", [  # spec pdf-raised-digits, AC-21
    ("Storage will reach 592 GW", "Storage will reach 59", 59, 592),
    (COMMAS + "Output was 3,700,000 t", "Output was 3,700", 3700, 3700000),
    (COMMAS + "Output was 13,700 t of steel in all", "3,700 t of steel in all", 3700, 13700),
    (SPACES + "Output was 3 700 000 t", "Output was 3 700", 3700, 3700000),
    ("Output was 3\u00a0700\u00a0000 t", "Output was 3", 3, 3700000),
    ("The share rose to 12.75 percent", "The share rose to 12", 12, 12.75),
])
def test_a_quote_that_stops_inside_a_number_states_the_whole_number(document, quote, part, whole):
    assert _checked(document, quote, part) == "fail"
    assert _checked(document, quote, whole) == "pass"


@pytest.mark.parametrize("report,quote,value,outcome", [
    (COMMAS, "a penalty of EUR 100 114 per tonne", 100, "pass"),  # AC-22: a mark, since this report writes 4,210
    (COMMAS, "a penalty of EUR 100 114 per tonne", 100114, "fail"),
    (COMMAS, "World total 7 950 000 t", 7950000, "fail"),
    (SPACES, "World total 950 000 t", 950000, "pass"),  # AC-23
    (SPACES, "World total 950 000 t", 950, "fail"),
])
def test_the_report_decides_whether_a_space_sets_thousands_apart(report, quote, value, outcome):
    assert _checked(report + quote, quote, value) == outcome


def test_a_quote_that_ends_at_a_number_is_not_widened():
    text = COMMAS + "A loss of (3,700) in 2025. 12 plants closed"
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.OTHER, title="t", full_text=text)
    for quote in ("A loss of (3,700) in 2025", "loss of (3,700", "in 2025. 12 plants"):
        [cit] = ground_citations([Citation(doc_id="d1", doc_type=DocType.OTHER, quote=quote)], {"d1": doc})
        assert cit.span_text == quote


@pytest.mark.parametrize("text,numbers", [("100 114", []), ("3 700 000", []), ("4,210", [4210.0]), ("2023 89", [2023.0, 89.0])])
def test_without_the_report_an_unclear_number_counts_as_none(text, numbers):  # AC-24
    assert candidates(text, None) == numbers


DECIMAL_COMMA = "Ships below 5 000 GT. Fewer than 200 000 permanent residents. Emission factors 3,114 and 2,750 and 1,913, shares 13,5 and 0,0405, 6,0 and 2,2.\n"


@pytest.mark.parametrize("quote,value,outcome", [  # AC-25: "3,114" is a decimal in a report that also writes "13,5"
    ("Fewer than 200 000 permanent residents", 200000, "pass"), ("Fewer than 200 000 permanent residents", 200, "fail"),
    ("Ships below 5 000 GT", 5000, "pass"), ("Ships below 5 000 GT", 5, "fail"),
])
def test_three_place_decimals_are_not_thousands(quote, value, outcome):
    assert _checked(DECIMAL_COMMA, quote, value) == outcome


@pytest.mark.parametrize("text,numbers", [
    ("12 345,678 t", [12345.678]), ("3\u00a0700\u00a0000,500 t", [3700000.5]), ("CO2 500 t", [2.0, 500.0]),
])
def test_thousands_with_decimals_and_labels(text, numbers):  # AC-26
    assert candidates(text) == numbers


def _labelled(name: str, line: str, keywords=()) -> str:
    spec = _spec(seed_keywords=list(keywords)).model_copy(update={"name": name})
    return _run(check_row_label, spec, f"{line}\n", "1,234", value=1234.0, raw="1,234").outcome


@pytest.mark.parametrize(("name", "line", "keywords"), [
    ("Allocated amount", "Unallocated amount  1,234  1,100", ["allocated"]), ("Allocated amount", "Not yet allocated  1,234  1,100", ["allocated"]),
    ("Unallocated amount", "Allocated amount  1,234  1,100", ()), ("Eligible assets", "Ineligible loans  1,234  1,100", ["eligible"]),
    ("Financing", "Refinancing  1,234  1,100", ()), ("Generation", "Non-renewable sources  1,234  1,100", ["renewable"]),
    ("Installed capacity", "Production  1,234 MWh  1,100 MWh", ["MW"]), ("Avoided emissions per year", "Fiscal year  1,234  1,100", ())])
def test_the_opposite_word_or_a_common_one_is_no_label_of_the_field(name, line, keywords):
    assert _labelled(name, line, keywords) == "fail"


@pytest.mark.parametrize(("name", "line", "keywords"), [
    ("Allocated amount", "Allocated  1,234  1,100", ()), ("Allocated amount", "Unallocated 100, allocated  1,234", ["allocated"]),
    ("Installed capacity", "Wind  1,234 MW  1,100 MW", ["MW"]), ("Revenue", "Konzernumsatz  1,234  1,100", ["umsatz"]), ("Total amount", "Amount  1,234  1,100", ())])
def test_the_word_itself_still_labels_the_row(name, line, keywords):
    assert _labelled(name, line, keywords) == "pass"


_PAY_TABLE = "| Year | Salary | Total compensation of the chair |\n| --- | --- | --- |\n| 2024 | 1,234 | 5,678 |\n| 2025 | 2,345 | 6,789 |\n| Board | 3,456 | 7,890 |\n|  | 4,567 | 8,901 |\n"


@pytest.mark.parametrize(("quote", "value", "person", "outcome"), [
    ("| 6,789 |", 6789.0, "Chair", "pass"), ("| 6,789 |", 6789.0, None, "fail"), ("| 2,345 |", 2345.0, "Chair", "fail"), ("| 6,789 |", 6789.0, "Deputy", "fail")])
def test_the_heading_names_the_value_of_a_year_only_for_the_object_it_names(quote, value, person, outcome):
    spec = _spec(name="Total compensation")
    assert _run(check_row_label, spec, f"Pay of the board\n\n{_PAY_TABLE}", quote, value=value, raw=quote, name=person).outcome == outcome


def test_a_heading_with_only_one_word_of_the_field_does_not_name_it():
    spec = _spec(name="Approved compensation")
    assert _run(check_row_label, spec, _PAY_TABLE, "| 6,789 |", value=6789.0, raw="6,789", name="Chair").outcome == "fail"


_TWO_PEOPLE = "| Name | Year | Base salary |\n| --- | --- | --- |\n| A. Smith | 2025 | 1,234 |\n| B. Jones | 2025 | 2,345 |\n|  | 2024 | 3,456 |\n"


@pytest.mark.parametrize(("person", "outcome"), [(None, "fail"), ("A. Smith", "fail"), ("B. Jones", "pass")])
def test_a_row_without_a_name_goes_on_under_the_one_above_it(person, outcome):
    spec = _spec(name="Base salary")
    assert _run(check_row_label, spec, _TWO_PEOPLE, "| 3,456 |", value=3456.0, raw="3,456", name=person).outcome == outcome


@pytest.mark.parametrize(("text", "outcome"), [
    ("The plan runs from 2030 to 2050.\n", "not_applicable"), ("| Plan | Base year | Target year |\n| --- | --- | --- |\n| Gas | 2030 | 2050 |\n", "fail"),
    ("| Target year | 2030 | 2050 |\n", "pass")])
def test_a_year_is_checked_against_its_table_and_not_against_a_sentence(text, outcome):
    assert _run(check_row_label, _spec(name="Target year", unit="year"), text, "2050", value=2050.0, raw="2050").outcome == outcome


@pytest.mark.parametrize(("quote", "value", "outcome"), [
    ("a three-year performance period", 3.0, "pass"), ("a three-year performance period", 4.0, "fail"),
    ("one of our directors", 1.0, "fail")])
def test_a_number_written_as_a_word_stands_in_the_quote(quote, value, outcome):
    assert _run(check_number_in_span, _spec(), quote, quote, value=value, raw=quote).outcome == outcome


@pytest.mark.parametrize(("caption", "outcome"), [
    ("Bonds with a total volume of 2.75 bn", "not_applicable"), ("Bonds, bn", "fail"), ("Output in '000 tonnes", "fail")])
def test_the_scale_word_of_a_number_in_the_caption_is_no_scale_of_the_table(caption, outcome):
    text = "Bond A  500  750\n"
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="t", full_text=text)
    cit = Citation(doc_id="d1", doc_type=doc.doc_type, quote="500", grounded=True, span_text="500", char_start=8, char_end=11,
                   table_ref=TableRef(table_id="t1", caption=caption))
    field = ExtractedField(field_id="f1", field_name="f1", value=500.0, raw_value_text="500", confidence=0.9, value_state="found", citations=[cit])
    ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=DataPointSchema(name="s", fields=[_spec()]),
                       documents_by_id={"d1": doc}, record_fields=[field])
    assert check_caption_scale(_spec(), field, ctx)[0].outcome == outcome


def test_a_year_is_only_mistaken_for_another_year():
    cut = _spec(name="Planned reduction", unit="%", seed_keywords=["reduction"])
    target, base = (_spec(name=n, unit="year").model_copy(update={"field_id": n}) for n in ("Target year", "Base year"))
    target.seed_keywords, base.seed_keywords = ["target year"], ["base year"]
    assert names_another(target, "a reduction of 90 % by 2050", [cut]) is None
    assert names_another(target, "base year 2019", [base]) == "Base year"


def test_a_cell_that_says_what_its_number_is_needs_no_label_beside_it():
    text = "Chief executive | five times (5x) base salary |\n"
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.PROXY_DEF14A, title="t", full_text=text)
    cit = Citation(doc_id="d1", doc_type=doc.doc_type, quote="five times (5x) base salary", grounded=True, span_text="five times (5x) base salary",
                   char_start=18, char_end=45, table_ref=TableRef(table_id="t1", row_label="Chief executive", col_label="Requirement"))
    field = ExtractedField(field_id="f1", field_name="f1", value=5.0, raw_value_text="5x", confidence=0.9, value_state="found", citations=[cit])
    for name, outcome in (("Shares required, multiple of salary", "pass"), ("Bonus", "fail")):
        ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=DataPointSchema(name="s", fields=[_spec(name=name)]),
                           documents_by_id={"d1": doc}, record_fields=[field])
        assert check_row_label(_spec(name=name), field, ctx)[0].outcome == outcome


def test_the_name_of_an_object_in_the_quote_does_not_make_up_for_a_row_of_another_name():
    text = "Of which transitional | Making of devices | 84 |\n"
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="t", full_text=text)
    quote = "Making of devices | 84"
    cit = Citation(doc_id="d1", doc_type=doc.doc_type, quote=quote, grounded=True, span_text=quote, char_start=24, char_end=46,
                   table_ref=TableRef(table_id="t1", row_label="Of which transitional", col_label="%"))
    field = ExtractedField(field_id="f1", field_name="f1", value=84.0, raw_value_text="84", confidence=0.9, value_state="found", citations=[cit],
                           object_name="Making of devices (revenue)")
    ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=DataPointSchema(name="s", fields=[_spec(name="Share")]),
                       documents_by_id={"d1": doc}, record_fields=[field])
    assert check_row_label(_spec(name="Share"), field, ctx)[0].outcome == "fail"


_PAY = (
    "| Year | Compensation table total for Jane Roe | Compensation actually paid to Jane Roe | Average compensation actually paid to the others "
    "| Total shareholder return |\n|---|---|---|---|---|\n| 2024 | 9,100 | 8,200 | 2,800 | 120 |\n"
)

_OF_ONE = ("| | Jane Roe: total compensation | Jane Roe: shares |\n|---|---|---|\n| 2024 | 9,100 | 10 |\n| thereof variable pay | 6,000 | 20 |\n"
           "| Peer group median | 7,500 | 30 |\n")


@pytest.mark.parametrize("name, keywords, text, value, outcome", [
    ("Compensation actually paid", ["compensation actually paid"], _PAY, "8,200", "pass"),
    ("Compensation actually paid", ["compensation actually paid"], _PAY, "2,800", "fail"),
    ("Total pay", ["total"], _PAY, "120", "fail"),
    ("Base salary", ["salary"], "| Year | Jane Roe: salary | John Doe: salary |\n|---|---|---|\n| 2024 | 900 | 600 |\n", "600", "fail"),
    ("Base salary", ["salary"], "| Year | Name | Salary |\n|---|---|---|\n| 2024 | John Doe | 600 |\n| 2024 | Jane Roe | 900 |\n", "600", "fail"),
    ("Total compensation", [], _OF_ONE, "6,000", "fail"),
    ("Total compensation", [], _OF_ONE, "7,500", "fail"),
    ("Total compensation", [], _OF_ONE, "9,100", "pass"),
])
def test_a_heading_counts_only_for_the_person_it_or_the_row_names(name, keywords, text, value, outcome):
    spec = _spec(name=name, seed_keywords=keywords)
    quote = f"| {value} |"
    assert _run(check_row_label, spec, text, quote, value=float(value.replace(",", "")), raw=value, name="Jane Roe").outcome == outcome
