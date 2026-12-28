"""The key figures ARP works out with one fixed formula each (spec key-figures)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from arp.agent import answer_check
from arp.agent.company_answer import sentence
from arp.agent.known_questions import route
from arp.core.auth import Principal
from arp.platform.semantic import registry
from arp.platform.semantic.company_query import QueryCompaniesRequest, query_companies
from arp.platform.semantic.key_figures import AVERAGE, BY_ID, KEY_FIGURES, STORED, formula_lines, inputs
from arp.platform.semantic.metrics import AggregationPolicy, MetricDef
from arp.platform.semantic.ports import CompanyInfo, StoredFact
from arp.platform.semantic.query_engine import QueryFactsRequest, query_facts

WHO = Principal(user_id="a", name="a", role="analyst", roles=["holdings_reader"])
A, B = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
NOW, BEFORE = 2025, 2024
# Nucor, USD million; every figure of the year, then the balances a year earlier
ALPHA = {"revenue": 1000, "gross_profit": 400, "operating_income": 150, "depreciation": 50, "net_income": 90, "income_tax": 30, "income_before_tax": 120,
         "interest_expense": 30, "rnd": 60, "capex": 70, "free_cash_flow": 45, "dividends": 27, "equity": 500, "total_assets": 1100,
         "current_assets": 300, "current_liabilities": 200, "total_debt": 250, "net_debt": 100}  # fmt: skip
OPENING = {"equity": 400, "total_assets": 900, "total_debt": 350}
WANT = {"gross_margin": 40, "ebitda": 200, "ebitda_margin": 20, "ebit_margin": 15, "net_margin": 9, "fcf_margin": 4.5, "rnd_ratio": 6, "capex_ratio": 7,
        "tax_rate": 25, "roe": 20, "roa": 9, "roic": 15, "debt_to_equity": 50, "equity_ratio": 500 / 11, "leverage": 0.5, "interest_cover": 5,
        "current_ratio": 1.5, "cash_conversion": 50, "payout_ratio": 30, "asset_turnover": 1}  # fmt: skip


def _facts(company, values, year=NOW, *, source="sec", unit="USD million", tier="auto_accepted"):
    return [StoredFact(company_uuid=company, field_id=f"prov:{source}:{key}", period_end=f"{year}-12-31", basis="", tier=tier, value=v, canonical_value=v,
                       canonical_unit=unit, source=source) for key, v in values.items()]  # fmt: skip


class Fakes:
    def __init__(self, stored):
        self.stored = stored

    def list_metrics(self):
        return [MetricDef(field_id=f"prov:{s}:{k}", name=n, unit="USD million", aggregation_policy=AggregationPolicy.NON_ADDITIVE, source_kind="provider")
                for s in ("sec", "vendor") for k, n in STORED.items()]  # fmt: skip

    def overlays(self):
        return []

    def companies(self):
        return [CompanyInfo(A, "Nucor", "United States", "Industrials"), CompanyInfo(B, "Beta", "Germany", "Industrials")]

    def describe(self, ids):
        return {c.company_uuid: c for c in self.companies() if c.company_uuid in ids}

    def restricted(self, *_a, **_kw):
        return []

    def facts(self, company_uuids, field_ids, **_kw):
        return [f for f in self.stored if f.field_id in field_ids and (company_uuids is None or f.company_uuid in company_uuids)]


@pytest.fixture
def store(monkeypatch):
    def use(*facts):
        fakes = Fakes([f for some in facts for f in some])
        monkeypatch.setattr(registry, "_adapters", {p: fakes for p in ("MetricSource", "EntityResolver", "FactSource", "HoldingsSource")})
    return use


def _ask(metric, *, companies=(A,), **more):
    out = query_companies(QueryCompaniesRequest(columns=[{"metric": metric}], company_ids=list(companies) or None, **more), WHO)
    return {r["company"]: next(v for k, v in r.items() if k.startswith(BY_ID[metric].name if metric in BY_ID else metric)) for r in out.rows}, out


def test_there_is_one_expected_value_per_key_figure():
    assert list(WANT) == [k.id for k in KEY_FIGURES]


@pytest.mark.parametrize("figure", WANT)
def test_each_key_figure_follows_its_formula(store, figure):
    store(_facts(A, ALPHA), _facts(A, OPENING, BEFORE))
    values, out = _ask(figure)
    assert values["Nucor"] == pytest.approx(WANT[figure], abs=0.005)
    assert out.columns[0].unit == (BY_ID[figure].unit or "USD million")
    assert out.formulas == formula_lines(BY_ID[figure])


def test_the_names_in_a_formula_are_stored_or_other_key_figures():
    assert all(n in STORED or n in BY_ID for k in KEY_FIGURES for n in inputs(k)) and not {*STORED, AVERAGE} & {*BY_ID}
    assert formula_lines(BY_ID["ebitda_margin"]) == ["EBITDA margin = EBITDA / Revenue", "EBITDA = Operating income + Depreciation and amortization"]


def test_no_two_key_figures_share_a_name():
    names = [n.lower() for k in KEY_FIGURES for n in (k.name, *k.synonyms)] + [n.lower() for n in STORED.values()]
    assert len(names) == len(set(names))


def test_an_answer_shows_what_went_in(store):
    store(_facts(A, ALPHA), _facts(A, OPENING, BEFORE))
    _, out = _ask("roe")
    assert [(i.figure, i.value, i.unit, i.period_end) for i in out.inputs] == [
        ("Net income", 90, "USD million", "2025-12-31"), ("Equity", 500, "USD million", "2025-12-31"), ("Equity 2024", 400, "USD million", "2024-12-31")]


def test_inputs_of_an_earlier_year_carry_the_year(store):  # interest is not stored for 2025, so its cover is that of 2024
    store(_facts(A, {k: v for k, v in ALPHA.items() if k != "interest_expense"}), _facts(A, ALPHA | {"operating_income": 90}, BEFORE))
    out = query_companies(QueryCompaniesRequest(columns=[{"metric": "ebit_margin"}, {"metric": "interest_cover"}], company_ids=[A]), WHO)
    assert [(i.figure, i.value) for i in out.inputs] == [
        ("Operating income", 150), ("Revenue", 1000), ("Operating income 2024", 90), ("Interest expense 2024", 30)]


def test_growth_and_ratios_show_every_input(store):
    store(_facts(A, ALPHA), _facts(A, ALPHA | {"net_income": 50}, BEFORE))
    def inputs(**column):
        return [(i.figure, i.value) for i in query_companies(QueryCompaniesRequest(columns=[column], company_ids=[A]), WHO).inputs]
    assert inputs(metric="net_margin", growth_years=1) == [("Net income", 90), ("Revenue", 1000), ("Net income 2024", 50), ("Revenue 2024", 1000)]
    assert inputs(metric="ebitda", divided_by="Interest expense") == [
        ("Operating income", 150), ("Depreciation and amortization", 50), ("Interest expense", 30)]
    assert inputs(metric="Net income", divided_by="Revenue") == []  # no key figure


def test_a_figure_from_another_source_only_is_not_called_missing(store):
    store(_facts(A, {k: v for k, v in ALPHA.items() if k != "net_debt"}), _facts(A, {"net_debt": 100}, source="vendor"))
    why = _ask("leverage")[1].why_no_value["Nucor"]
    assert (why.reason, why.figure) == ("other_source", "Net debt")


@pytest.mark.parametrize(("before", "reason"), [({"net_income": -50}, "not_positive"), ({}, "missing")])
def test_a_growth_without_a_start_says_so(store, before, reason):
    store(_facts(A, ALPHA), _facts(A, ALPHA | before if before else {"total_assets": 900}, BEFORE), _facts(A, {"total_assets": 900}, 2023))
    assert _ask("net_margin")[0]["Nucor"] == 9
    out = query_companies(QueryCompaniesRequest(columns=[{"metric": "net_margin", "growth_years": 1}], company_ids=[A]), WHO)
    assert out.rows == [] and (out.why_no_value["Nucor"].reason, out.why_no_value["Nucor"].figure) == (reason, "Net margin 2024")


@pytest.mark.parametrize(("figure", "change", "why"), [
    ("ebitda", {"depreciation": None}, ("missing", "Depreciation and amortization")),
    ("payout_ratio", {"net_income": -5}, ("not_positive", "Net income")),
    ("roe", {"equity": -390}, ("not_positive", "Equity")),
    ("debt_to_equity", {"equity": 1}, ("too_small", "Equity")),
    ("roic", {"income_tax": 90}, ("out_of_range", "Effective tax rate")),
])
def test_no_value_where_it_would_mislead(store, figure, change, why):
    store(_facts(A, {k: v for k, v in (ALPHA | change).items() if v is not None}), _facts(A, OPENING, BEFORE))
    values, out = _ask(figure)
    assert values == {} or values == {"Nucor": None}
    assert (out.why_no_value["Nucor"].reason, out.why_no_value["Nucor"].figure) == why


def test_inputs_never_mix_sources_or_currencies(store):
    store(_facts(A, {"net_income": 90}), _facts(A, {"revenue": 1000}, source="vendor"))
    assert _ask("net_margin")[1].companies_with_value == 0
    store(_facts(A, {"net_income": 90, "total_assets": 1100}), _facts(A, {"revenue": 1000}, unit="EUR million"))
    assert _ask("net_margin")[1].why_no_value["Nucor"].reason == "different_units"


def test_last_years_return_does_not_stand_in_for_a_year_without_a_meaning(store):  # AbbVie: its equity is used up
    store(_facts(A, ALPHA | {"equity": -390}), _facts(A, ALPHA, BEFORE), _facts(A, OPENING, 2023))
    assert _ask("roe")[1].companies_with_value == 0
    assert _ask("roe", fiscal_year=BEFORE)[0]["Nucor"] == 20


def test_a_ranking_covers_every_company(store):
    store(_facts(A, ALPHA), _facts(B, ALPHA | {"net_income": 200}))
    values, out = _ask("net_margin", companies=())
    assert (list(values.items()), out.companies_in_scope) == ([("Beta", 20), ("Nucor", 9)], 2)


def test_a_bound_and_a_growth_count_in_percent(store):
    store(_facts(A, ALPHA), _facts(A, {"net_income": 50, "revenue": 1000}, BEFORE), _facts(B, ALPHA | {"net_income": 200}))
    bound = query_companies(QueryCompaniesRequest(columns=[{"metric": "net_margin", "min": 10}], company_ids=[A, B]), WHO)
    assert [r["company"] for r in bound.rows] == ["Beta"]
    [row] = query_companies(QueryCompaniesRequest(columns=[{"metric": "net_margin", "growth_years": 1}], company_ids=[A]), WHO).rows
    assert row["Net margin growth, 1 year, %"] == 80


def test_a_value_is_as_trusted_as_its_least_trusted_input(store):
    store(_facts(A, {"net_income": 90}), _facts(A, {"revenue": 1000}, tier="pending_review"))
    assert _ask("net_margin", trust_floor="include_unreviewed")[0]["Nucor"] == 9
    assert _ask("net_margin", trust_floor="accepted")[1].companies_with_value == 0


def test_a_segment_is_no_input(store):
    [segment] = _facts(A, {"revenue": 400})
    store(_facts(A, {"net_income": 90, "revenue": 1000}), [replace(segment, basis="segment:Steel")])
    assert _ask("net_margin")[0]["Nucor"] == 9


def test_inputs_are_listed_for_a_few_companies_only(store, monkeypatch):
    ids = [f"00000000-0000-0000-0000-00000000000{i}" for i in range(1, 7)]
    monkeypatch.setattr(Fakes, "companies", lambda self: [CompanyInfo(c, f"Company {c[-1]}", "Germany", "Industrials") for c in ids])
    store(*(_facts(c, ALPHA) for c in ids))
    assert (len(_ask("net_margin", companies=ids)[1].rows), _ask("net_margin", companies=ids)[1].inputs) == (6, [])
    assert len({i.company for i in _ask("net_margin", companies=ids[:5])[1].inputs}) == 5


@pytest.mark.parametrize(("word", "figure"), [(w, k.id) for k in KEY_FIGURES for w in (k.name, *k.synonyms)])
def test_every_listed_word_asks_for_its_key_figure(store, monkeypatch, word, figure):
    store(_facts(A, ALPHA))
    monkeypatch.setattr("arp.agent.known_questions.company_id", lambda name: {"nucor": A}[name.lower()])
    read = route(f"{word} of Nucor", [])
    assert read.args["columns"] == [{"metric": BY_ID[figure].name}]


def test_a_series_holds_every_year(store):
    store(_facts(A, ALPHA), _facts(A, ALPHA | {"net_income": 50}, BEFORE))
    rows = query_facts(QueryFactsRequest(field_ids=["net_margin"], company_ids=[A]), WHO).rows
    assert {r.period_end: r.value for r in rows} == {"2025-12-31": 9, "2024-12-31": 5}


@pytest.mark.parametrize(("question", "want"), [
    ("What is the ROIC of Nucor?",
     "Nucor: Return on invested capital 15%, fiscal year to 2025-12-31.\n\nFormula: Return on invested capital = Operating income × (1 - Effective tax rate) / "
     "average(Equity + Total debt); Effective tax rate = Income tax / Income before tax. With, in USD million: Income tax 30; Income before tax 120; "
     "Operating income 150; Equity 500; Total debt 250; Equity 2024 400; Total debt 2024 350."),
    ("Wie hoch ist die Eigenkapitalquote von Nucor?",
     "Nucor: Equity ratio 45,45 %, Geschäftsjahr bis 31.12.2025.\n\nFormel: Equity ratio = Equity / Total assets. "
     "Eingesetzt, in Mio. USD: Equity 500; Total assets 1.100."),
])
def test_a_question_is_answered_with_the_formula_and_without_a_model(store, monkeypatch, question, want):
    store(_facts(A, ALPHA), _facts(A, OPENING, BEFORE))
    monkeypatch.setattr("arp.agent.known_questions.company_id", lambda name: {"nucor": A}[name.lower()])
    read = route(question, [])
    out = query_companies(QueryCompaniesRequest(**read.args), WHO).model_dump(mode="json")
    said = sentence(question, read.args, out)
    assert said == want
    assert answer_check.unsupported(said, [out], question) == []


def test_a_missing_input_is_named(store):
    store(_facts(A, {k: v for k, v in ALPHA.items() if k != "interest_expense"}))
    out = _ask("interest_cover")[1].model_dump(mode="json")
    assert sentence("Interest cover of Nucor", {"company_ids": [A]}, out).startswith("No value for Nucor (Interest expense is not stored).")


def test_a_worked_out_amount_grows_as_in_the_currency_of_the_report(store):
    """EBITDA of 200 million euros in both years, while the euro rose from 1.00 to 1.20 dollars."""
    parts = {"operating_income": 150, "depreciation": 50}
    store(*([replace(f, fx_rate=rate, reported_currency="EUR") for f in _facts(A, {k: v * rate for k, v in parts.items()}, year)] for year, rate in ((NOW, 1.2), (BEFORE, 1.0))))
    out = query_companies(QueryCompaniesRequest(columns=[{"metric": "EBITDA"}, {"metric": "EBITDA", "growth_years": 1}], company_ids=[A]), WHO)
    assert (out.rows[0]["EBITDA, USD million"], out.rows[0]["EBITDA growth, 1 year, %"]) == (pytest.approx(240), pytest.approx(0))
    assert [(v.value, v.unit) for v in out.as_reported] == [(200, "EUR million")]
    store([replace(f, fx_rate=rate, reported_currency="EUR") for f, rate in zip(_facts(A, parts), (1.2, 1.1), strict=True)])
    assert _ask("ebitda")[1].as_reported == []  # parts converted at two rates have no value in euros to state
