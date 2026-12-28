"""Common questions answered without a model (spec agent-layer-parity): which ones count, and the sentence ARP writes."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from arp.agent import answer_check, known_questions
from arp.agent.company_answer import sentence
from arp.agent.read_args import ReadArgError
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import AggregationPolicy, MetricDef

COMPANIES = {"apple": "A", "microsoft": "M", "bmw": "B", "johnson & johnson": "J", "siemens ag": "S", "procter & gamble": "P",
             "exxon": "X", "meta": "MP", "banks": "BK", "low": "L", "german": "G"}
REGISTERED = {"A": "Apple Inc.", "M": "Microsoft Corp.", "B": "BMW", "MP": "Meta Platforms Inc.", "BK": "FIRST BANKS OF OHIO", "J": "Johnson & Johnson", "P": "Procter & Gamble Co", "X": "EXXONMOBIL HOLDINGS CORP", "L": "LOWES COMPANIES INC", "G": "GERMAN AMERICAN BANCORP"}
PORTFOLIOS = [("portfolio_dax", "DAX"), ("portfolio_sp500", "SP500 (United States)")]


@pytest.fixture(autouse=True)
def stored(monkeypatch):
    def company(name):
        if name.lower() == "siemens":
            raise ReadArgError("Which one?", typed=name, choices=["SIEMENS N AG", "SIEMENS ENERGY N AG"])
        if name not in COMPANIES:
            raise ReadArgError(f'Which company do you mean by "{name}"?')
        return COMPANIES[name]

    provider = [MetricDef(field_id=f"prov:sec:{n}", name=n, unit="USD million", aggregation_policy=AggregationPolicy.NON_ADDITIVE,
                          source_kind="provider") for n in ("Revenue", "Net income", "R&D")]
    monkeypatch.setattr(known_questions, "company_id", company)
    monkeypatch.setattr(registry, "_adapters", {
        "MetricSource": SimpleNamespace(list_metrics=lambda: provider, overlays=list),
        "EntityResolver": SimpleNamespace(describe=lambda ids: {i: SimpleNamespace(name=REGISTERED[i]) for i in ids})})


def args(question):
    found = known_questions.route(question, PORTFOLIOS)
    return found and (found.capability, {k: v for k, v in found.args.items() if k != "limit"})


def revenue(*ids, **more):
    return "query_companies", {"columns": [{"metric": "Revenue"}], **({"company_ids": list(ids)} if ids else {}), **more}


@pytest.mark.parametrize(("question", "want"), [
    ("What is Apple's revenue?", revenue("A")),
    ("What was Apple's revenue in FY2024?", revenue("A", fiscal_year=2024)),
    ("Wie hoch ist der Umsatz von Siemens AG im Jahr 2025?", revenue("S", fiscal_year=2025)),
    ("Compare the revenue of Apple, Microsoft and BMW", revenue("A", "M", "B")),
    ("Vergleiche den Umsatz von BMW und Apple", revenue("B", "A")),
    ("Please compare the revenue of BMW and Apple, thanks!", revenue("B", "A")),
    ("Umsatz von BMW und Apple bitte", revenue("B", "A")),
    ("Which DAX companies have the highest revenue?", revenue(portfolio_ids=["portfolio_dax"])),
    ("Top 5 S&P 500 companies by revenue", revenue(portfolio_ids=["portfolio_sp500"])),
    ("Die 5 größten Unternehmen im DAX nach Umsatz", revenue(portfolio_ids=["portfolio_dax"])),
    ("What is Exxon's revenue?", revenue("X")), ("What is LOW's revenue?", revenue("L")),
    ("Johnson & Johnson's R&D", ("query_companies", {"columns": [{"metric": "R&D"}], "company_ids": ["J"]})),
    ("Top 10 DAX holdings", ("aggregate_holdings", {"portfolio_ids": ["portfolio_dax"], "metric_id": "portfolio_weight_pct",
                                                    "group_by": "company_id", "top_n": 10})),
    ("Sektoraufteilung des DAX", ("aggregate_holdings", {"portfolio_ids": ["portfolio_dax"], "metric_id": "portfolio_weight_pct",
                                                         "group_by": "sector"})),
])
def test_a_common_question_becomes_its_read(question, want):
    assert args(question) == want


@pytest.mark.parametrize("question", [
    "What is its revenue?", "total revenue",  # no company is named
    "German revenue", "What is the low revenue?", "Low revenue",  # a word, not GERMAN AMERICAN BANCORP or the ticker of LOWES
    "Why did Apple's revenue fall?", "What was Apple's revenue in Q3 2025?", "Apple's revenue growth",  # more than the figure
    "What is the revenue of the largest DAX company?", "Compare Apple and its peers by revenue",
    "Which DAX companies have the lowest revenue?", "Which banks in the DAX have the highest revenue?",
    "Top 500 companies by revenue", "Which FTSE companies have the highest revenue?",
])
def test_anything_else_goes_to_the_model(question):
    assert args(question) is None


def votes(*companies, **more):
    return "query_votes", {"companies": list(companies), **more}


@pytest.mark.parametrize(("question", "want"), [
    ("Wie wir  abgestimmt haben bei Apple, meta und Microsoft bzgl governance issues", votes("Apple", "meta", "Microsoft", category="governance")),
    ("Wie haben wir bei Procter & Gamble 2025 zu Governance abgestimmt?",
     votes("Procter & Gamble", category="governance", date_from="2025-01-01", date_to="2025-12-31")),
    ("Wie oft haben wir bei Microsoft gegen das Management gestimmt?", votes("Microsoft")),
    ("How did we vote at Apple and Microsoft on say on pay?", votes("Apple", "Microsoft", category="SAY-ON-PAY")),
    ("How did we vote on corporate governance at Apple in 2025?", votes("Apple", category="governance", date_from="2025-01-01", date_to="2025-12-31")),
    ("Unsere Stimmen bei Apple zur Wahl der Direktoren", votes("Apple", category="DIRECTOR ELECTIONS")),
    ("Wie haben wir bei Apple und Meta zur Unabhängigkeit der Boards abgestimmt?", votes("Apple", "Meta", reason="independence")),
    ("Erstelle eine Executive Summary unserer Stimmen bei Apple zur Unabhängigkeit der Boards", votes("Apple", reason="independence")),
    ("Write an executive summary of our votes at Apple on board independence", votes("Apple", reason="independence")),
    ("How did we vote at Apple on board independence?", votes("Apple", reason="independence")),
    ("How did we vote at Siemens?", votes("Siemens")),  # the read covers every Siemens company and names each
])
def test_a_question_about_our_votes_becomes_its_read(question, want):
    assert args(question) == want


@pytest.mark.parametrize("question", [
    "Write an executive summary of our votes at Apple",  # without a reason the model writes it
    "How did we vote at Apple on climate?", "Why did we vote against Apple's directors?", "How will we vote at Apple?",
    "How did we vote?", "How did we vote in 2025?", "How did we vote at German companies?", "How did we vote at banks?",
    "How did we vote at Apple and its peers?", "How did we vote for Apple's directors?", "How did others vote at Apple?",
])
def test_a_vote_question_with_more_in_it_goes_to_the_model(question):
    assert args(question) is None


def test_a_name_of_several_companies_is_asked_back_as_it_was_typed():
    assert args("What is Siemens' revenue?") == revenue("Siemens")


def table(rows, *, scope, missing=()):
    return {"columns": [{"key": "Revenue, USD million", "unit": "USD million"}], "companies_in_scope": scope,
            "companies_matching": scope - len(missing), "companies_with_value": scope - len(missing), "companies_without_value": list(missing),
            "rows": [{"company": c, "Revenue, USD million": v, "period_end": p} for c, v, p in rows]}


@pytest.mark.parametrize(("question", "result", "want"), [
    ("What is Apple's revenue?", table([("Apple Inc.", 478834.2, "2026-09-26")], scope=1),
     "Apple Inc.: Revenue 478,834 USD million, fiscal year to 2026-09-26."),
    ("Umsatz von Siemens AG", table([("Siemens AG", 85116.4, "2024-12-31")], scope=1),
     "Siemens AG: Revenue 85.116 Mio. USD, Geschäftsjahr bis 31.12.2024."),
    ("Compare the revenue of Apple and BMW", table([("Apple Inc.", 478834, "2026-09-26"), ("BMW", 153770, "2024-12-31")], scope=2),
     "Revenue: Apple Inc. (478,834 USD million) and BMW (153,770 USD million). The fiscal years differ."),
    ("Top 1 DAX companies by revenue", table([("BMW", 153770, "2024-12-31")], scope=3, missing=["RWE"]),
     "The highest Revenue: BMW (153,770 USD million). 2 of 3 companies have a value and were compared. No current value is stored for RWE."),
    ("RWE revenue", table([], scope=1, missing=["RWE"]), "No value is stored for RWE."),
])
def test_the_sentence_holds_only_what_the_table_shows(question, result, want):
    said = sentence(question, {} if question.startswith("Top") else {"company_ids": ["c"]}, result)
    assert said == want
    assert answer_check.unsupported(said, [result], question) == []


def test_the_sentence_says_how_many_meet_a_condition_and_what_cannot_be_compared():
    above = {**table([("BMW", 153770, "2024-12-31")], scope=40), "companies_matching": 1, "companies_with_value": 38}
    assert sentence("Which companies are above 100 billion?", {}, above) == (
        "The highest Revenue: BMW (153,770 USD million). 38 of 40 companies have a value and were compared. 1 of them meets the condition.")
    assert sentence("q", {}, {**above, "rows": [], "companies_matching": 0}) == "38 of 40 companies have a value and were compared. 0 of them meet the condition."
    asked = {"columns": [{"metric": "revenue", "above": 100e9, "currency": "EUR"}]}
    assert sentence("Which companies are above 100 billion?", asked, above) == (
        "**1 company** with Revenue above 100 billion USD. 38 of 40 companies have a value and were compared. The highest Revenue: BMW (153,770 USD million)."
        " The values are stored in USD; the limit in EUR was not converted.")
    assert sentence("Wie viele Unternehmen haben mehr als 100 Mrd. Umsatz?", {"columns": [{"metric": "revenue", "above": 100e9}]},
                    {**above, "rows": [], "companies_matching": 0}) == (
        "**0 Unternehmen** erfüllen: Revenue über 100 Mrd. USD. 38 von 40 Unternehmen haben einen Wert und wurden verglichen.")
    retailer = {**table([("HOME DEPOT", 7951, "2024-01-28")], scope=1), "also_that_year": [{"company": "HOME DEPOT", "value": 649, "unit": "USD million", "period_end": "2025-02-02"}]}
    assert sentence("Home Depot revenue 2024", {"company_ids": ["h"], "fiscal_year": 2024}, retailer) == (
        "HOME DEPOT: Revenue 7,951 USD million, fiscal year to 2024-01-28. Some companies call 2024 the year that ends early in 2025: HOME DEPOT 649 USD million (2025-02-02).")
    yen = {**table([("BMW", 153770, "2024-12-31")], scope=2), "companies_with_value": 1, "other_units": {"Toyota": "JPY million"}}
    assert sentence("Compare BMW and Toyota", {"company_ids": ["a", "b"]}, yen) == (
        "Revenue: BMW (153,770 USD million). Not compared, because the value is stored in another unit: Toyota (JPY million).")


def test_portfolios_that_differ_only_in_brackets_go_to_the_model():
    both = [("p1", "DAX (public ETF holdings)"), ("p2", "DAX (internal)"), ("p3", "MSCI World")]
    assert known_questions.route("Top 10 DAX holdings", both) is None
    assert known_questions.route("Top 10 MSCI World holdings", both).args["portfolio_ids"] == ["p3"]


def test_a_table_of_groups_says_how_many_companies_it_covers():
    groups = [{"key": "Industrials", "companies": 38, "median": 5, "total": 190}]
    found = {**table([("BMW", 5, "2024-12-31")], scope=40), "groups": groups, "grouped_by": "sector", "companies_matching": 38, "companies_with_value": 38}
    assert sentence("Revenue by sector", {}, found) == "38 of 40 companies have a value and were compared."
