"""The currency of an amount whose unit text names none: the sign beside the number, and which dollar the report uses."""

import pytest

from arp.normalise.currency import printed_currency, report_currency
from arp.normalise.value import typed_value
from arp.schemas.common import Citation, DocType, DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition, PeriodValue
from arp.schemas.review import ReasonCode

COVER_10K = "UNITED STATES SECURITIES AND EXCHANGE COMMISSION\nFORM 10-K\nAnnual report\n"
CANADIAN = "All dollar amounts are expressed in Canadian dollars unless noted.\n"
REVENUE = FieldDefinition(
    field_id="kf_revenue", name="Revenue", description="d", data_type=FieldDataType.CURRENCY_AMOUNT, extraction_instructions="i")


def _typed(text: str, *, raw="39,968", unit="In millions", quote="Net sales $ 39,968 $ 42,964", field=REVENUE):
    doc = SourceDocument(doc_id="d1", company_id="c", doc_type=DocType.OTHER, title="t", full_text=text)
    pv = PeriodValue(value=39968.0, raw_value_text=raw, unit_text=unit, citations=[Citation(doc_id="d1", doc_type=DocType.OTHER, quote=quote)])
    return typed_value(field, pv, fiscal_year_end=None, decimal=".", currency=printed_currency(pv, {"d1": doc}))


@pytest.mark.parametrize(("text", "currency"), [
    (COVER_10K, "USD"),
    (COVER_10K + "The notes are payable in U.S. dollars.", "USD"),
    (COVER_10K + "A court awarded $1.62 billion Canadian dollars.", None),  # a 10-K that names another dollar must say which it uses
    (COVER_10K + "A court awarded $1.62 billion Canadian dollars. Cash flows in currencies other than the U.S. dollar are hedged.", "USD"),
    ("currencies other than its reporting currency, the U.S. dollar, change", "USD"),
    ("(US$ in millions)", "USD"),
    ("Millions of\nAustralian dollars", "AUD"),
    (COVER_10K + CANADIAN, "CAD"),  # a Canadian company that files a 10-K
    (COVER_10K + "All dollar amounts in this report are in Canadian dollars.", "CAD"),
    (COVER_10K + "References to $ are to Canadian dollars.", "CAD"),
    (COVER_10K + "(Cdn$ in millions)", "CAD"),
    (COVER_10K + "(in C$ millions)", "CAD"),
    (COVER_10K + "(C$ million)", "CAD"),
    (COVER_10K + "All figures are in Australian dollars.", "AUD"),
    (CANADIAN + "Foreign operations are translated into U.S. dollars.", "CAD"),
    ("The statements are presented in euros. For convenience they are translated into U.S. dollars.", "EUR"),
    (CANADIAN + "Senior notes (US$ in millions)", None),
    (COVER_10K + "The Canadian dollar is our reporting currency.", "CAD"),
    (COVER_10K + "The Canadian dollar is our currency. Notes (US$ in millions)", None),  # one table's header against another dollar
    (COVER_10K + "Prices are stated in U.S. dollars per barrel. ($Cdn in millions)", None),
    (COVER_10K + "All dollars are Canadian.", None),
    ("Statements are presented in Indian Rupees. $ denotes US$.", "INR"),  # which dollar "$" is, not the report's currency
    (CANADIAN + "$ means U.S. dollars.", None),
    ("Our bonds are denominated in U.S. dollars.", None),  # says nothing about the report's own amounts
    ("x" * 6000 + "see our Form 10-K", None),
    ("", None),
])
def test_report_currency(text, currency):
    assert report_currency(text) == currency


@pytest.mark.parametrize("unit", ["In millions", "$ in millions", "Dollars in millions", "$ million"])
def test_a_dollar_beside_the_number_becomes_the_reports_dollar(unit):
    tv = _typed(COVER_10K, unit=unit)
    assert (tv.canonical_value, tv.canonical_unit, tv.unit, tv.reasons) == (39_968_000_000, "USD", unit, [])
    assert _typed(CANADIAN, unit=unit).canonical_unit == "CAD"


def test_an_unsettled_dollar_stays_open_and_goes_to_review():
    tv = _typed("Annual report")
    assert (tv.canonical_value, tv.canonical_unit) == (None, None)
    assert tv.reasons == [ReasonCode.CHECK_FAILED] and "ambiguous unit '$'" in tv.notes[0]


def test_another_dollar_named_in_the_quote_is_not_overruled():
    quote = "an additional amount of $1.62 billion Canadian dollars"
    assert _typed(COVER_10K, raw="1.62", unit="$ billion", quote=quote).canonical_unit is None


def test_other_signs_and_no_sign():
    assert _typed(COVER_10K, quote="Net sales € 39,968").canonical_unit == "EUR"
    assert _typed(COVER_10K, quote="Net sales HK$ 39,968").canonical_unit == "HKD"
    assert _typed(COVER_10K, quote="Net sales R$ 39,968").canonical_unit is None  # a sign the table does not know
    tv = _typed(COVER_10K, quote="Net sales 39,968 $ 42,964")  # the sign belongs to the other number
    assert (tv.canonical_value, tv.canonical_unit, tv.reasons) == (39_968_000_000, None, [])


def test_a_stated_currency_and_other_kinds_of_field_keep_their_unit():
    assert _typed(COVER_10K, unit="EUR million").canonical_unit == "EUR"
    count = REVENUE.model_copy(update={"data_type": FieldDataType.NUMBER})
    assert _typed(COVER_10K, field=count).canonical_unit is None


@pytest.mark.parametrize("passage_id", ["p1", None])  # a model may leave the passage out: the quote finds it
def test_a_row_without_a_sign_takes_the_only_one_of_its_passage(passage_id):
    quote = "Capital expenditures (14,024)"
    cited = Citation(doc_id="d1", doc_type=DocType.OTHER, quote=quote, passage_id=passage_id)
    pv = PeriodValue(value=14024.0, raw_value_text="(14,024)", unit_text="in millions", citations=[cited])

    def currency(text, report=COVER_10K):
        doc = SourceDocument(doc_id="d1", company_id="c", doc_type=DocType.OTHER, title="t", full_text=report)
        chunk = DocumentChunk(chunk_id="p1", doc_id="d1", company_id="c", doc_type=DocType.OTHER, text=text, char_start=0, char_end=len(text))
        return printed_currency(pv, {"d1": doc}, {"p1": chunk})

    euro = "The statements are presented in euros."
    assert currency(f"(in millions)\nNet income $ 4,968\n{quote}\n") == "USD"
    assert currency(f"Net income $ 4,968\n{quote}", CANADIAN) == "CAD"
    assert currency(f"Net income $ 4,968\n{quote}", "Annual report") == "$"  # which dollar? goes to review
    assert currency(f"Umsatz € 5, 7 EUR\n{quote}", euro) == "EUR"
    assert currency(f"We issued a € 500 bond\n{quote}") is None  # the sign of another amount
    assert currency(f"Hedges in GBP\n{quote}") is None
    assert currency(f"We issued a $ 500 bond\n{quote}", euro) is None
    assert currency(f"Net income $ 4,968 (€ 4,100)\n{quote}") is None
    assert currency(f"(in millions)\n{quote}") is None


def test_a_dollar_named_in_the_unit_wins():
    assert _typed(CANADIAN, unit="U.S. dollars in millions").canonical_unit == "USD"


def test_crore_in_a_report_in_rupees_is_in_rupees_though_the_pdf_lost_the_sign():
    report = "The Financial Statements are presented in Indian Rupees."
    assert _typed(report, unit="(I in crore)", quote="Revenue 39,968").canonical_unit == "INR"
    assert _typed(report + " Exports (US$ million).", unit="(I in crore)", quote="Revenue 39,968").canonical_unit == "INR"
    assert _typed("", unit="(I in crore)", quote="Revenue 39,968").canonical_unit is None


@pytest.mark.parametrize(("text", "currency"), [
    ("SCHEDULE 14A\nProxy Statement\n", "USD"), ("SCHEDULE 14A\nAmounts were converted from euro.\n", "USD"),
    ("SCHEDULE 14A\nHis salary is paid in Canadian dollars.\n", None), ("Notice of the annual meeting\n", None)])
def test_a_dollar_in_a_proxy_statement_is_the_us_dollar(text, currency):
    assert _typed(text, unit="$", quote="Base salary 39,968").canonical_unit == currency or currency is None and _typed(text, unit="$", quote="Base salary 39,968").canonical_value is None


def test_a_dollar_of_a_document_that_is_not_there_stays_open():
    cited = [Citation(doc_id="gone", doc_type=DocType.OTHER, quote="Base salary 39,968")]
    assert printed_currency(PeriodValue(value=39968.0, raw_value_text="39,968", unit_text="$", citations=cited), {}) == "$"


@pytest.mark.parametrize(("text", "currency"), [("Notice of the annual meeting\n", "USD"), ("His salary is paid in Canadian dollars.\n", "$")])
def test_a_proxy_statement_without_its_cover_counts_by_the_kind_it_is_filed_as(text, currency):
    doc = SourceDocument(doc_id="d1", company_id="c", doc_type=DocType.PROXY_DEF14A, title="t", full_text=text)
    cited = [Citation(doc_id="d1", doc_type=doc.doc_type, quote="Base salary $ 39,968")]
    assert printed_currency(PeriodValue(value=39968.0, raw_value_text="39,968", unit_text="$", citations=cited), {"d1": doc}) == currency


def test_a_plain_number_printed_in_dollars_takes_the_dollar_of_the_report():
    goal = REVENUE.model_copy(update={"field_id": "goal", "name": "Target of the metric", "data_type": FieldDataType.NUMBER})
    typed = _typed("SCHEDULE 14A\nProxy Statement\n", raw="$39,968", unit="$ million", quote="Target $39,968", field=goal)
    assert (typed.reasons, typed.canonical_unit) == ([], "USD")


def test_a_printed_unit_that_is_the_one_of_the_field_needs_no_conversion():
    shares = REVENUE.model_copy(update={"data_type": FieldDataType.NUMBER, "unit": "shares", "name": "New shares"})
    typed = _typed("", unit="Shares", quote="39,968 shares", field=shares)
    assert (typed.reasons, typed.canonical_value, typed.canonical_unit) == ([], 39968.0, "shares")
    assert _typed("", unit="options", quote="39,968 options", field=shares).reasons
