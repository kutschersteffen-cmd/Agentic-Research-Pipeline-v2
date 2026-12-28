"""`query_companies`: rankings, thresholds, margins and growth over every company in scope (spec agent-layer-parity)."""
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from arp.core.auth import Principal
from arp.platform.semantic import registry, working
from arp.platform.semantic.company_query import QueryCompaniesRequest, query_companies
from arp.platform.semantic.metrics import AggregationPolicy, MetricDef
from arp.platform.semantic.ports import CompanyInfo, HoldingRow, StoredFact
from arp.platform.semantic.query_engine import SemanticAccessError, SemanticQueryError, UnknownMetricError

WHO = Principal(user_id="a", name="a", role="analyst", roles=["holdings_reader"])
YEAR = datetime.now(UTC).year - 1
A, B, C, D = (f"00000000-0000-0000-0000-00000000000{i}" for i in "1234")
NAMES = {A: ("Alpha", "United States", "Information Technology"), B: ("Beta", "Germany", "Industrials"),
         C: ("Gamma", "United States", "Industrials"), D: ("Delta", "Japan", None)}


def metric(field_id: str, name: str) -> MetricDef:
    return MetricDef(field_id=field_id, name=name, unit="USD million", aggregation_policy=AggregationPolicy.NON_ADDITIVE, source_kind="provider")


def fact(cid: str, field: str, value: float, year: int = YEAR, *, basis="", unit="USD million", ends="12-31", tier="auto_accepted"):
    return StoredFact(company_uuid=cid, field_id=field, period_end=f"{year}-{ends}", basis=basis, tier=tier, value=value,
                      canonical_value=value, canonical_unit=unit, source=field.split(":")[1])


class Fakes:
    def __init__(self, facts):
        self.stored = facts

    def list_metrics(self):
        return [metric("prov:a_sec:revenue", "Revenue"), metric("prov:b_other:revenue", "Revenue"), metric("prov:a_sec:net_income", "Net income"),
                metric("prov:b_other:net_income", "Net income")]

    def overlays(self):
        return []

    def companies(self):
        return [CompanyInfo(cid, *facts) for cid, facts in NAMES.items()]

    def facts(self, company_uuids, field_ids, **_kw):
        return [f for f in self.stored if f.field_id in field_ids and (company_uuids is None or f.company_uuid in company_uuids)]

    def holdings(self, _portfolios, _as_of):
        return [HoldingRow("p1", cid, "2026-06-30", mv, cid, {"sector": NAMES[cid][2], "country": NAMES[cid][1]}) for cid, mv in ((A, 75.0), (B, 25.0))]

    def search(self, _query, _kind, _limit):
        return []


@pytest.fixture
def ask(monkeypatch):
    def run(facts, who=WHO, **request):
        fakes = Fakes(facts)
        monkeypatch.setattr(registry, "_adapters", {p: fakes for p in ("MetricSource", "EntityResolver", "FactSource", "HoldingsSource")})
        return query_companies(QueryCompaniesRequest(**request), who)
    return run


REVENUE = [fact(A, "prov:a_sec:revenue", 100), fact(B, "prov:a_sec:revenue", 300), fact(C, "prov:a_sec:revenue", 200)]


def names(out):
    return [r["company"] for r in out.rows]


def test_every_company_is_compared_before_the_cut(ask):
    out = ask(REVENUE, columns=[{"metric": "sales"}], limit=1)  # a synonym
    assert names(out) == ["Beta"]
    assert (out.companies_in_scope, out.companies_matching, out.companies_without_value) == (4, 3, ["Delta"])
    assert out.columns[0].total == 600 and out.columns[0].median == 200
    assert out.notes == ["3 of 4 companies have a value for Revenue; the others are not compared"]


def test_segments_forecasts_and_second_sources_never_enter_a_ranking(ask):
    out = ask([*REVENUE, fact(A, "prov:b_other:revenue", 999), fact(C, "prov:a_sec:revenue", 5000, basis="geography:USA"),
               fact(C, "prov:a_sec:revenue", 9000, YEAR + 2), fact(D, "prov:b_other:revenue", 50)], columns=[{"metric": "Revenue"}])
    assert [(r["company"], r["Revenue, USD million"]) for r in out.rows] == [("Beta", 300), ("Gamma", 200), ("Alpha", 100), ("Delta", 50)]


def test_old_values_and_other_units_are_left_out_and_said(ask):
    out = ask([*REVENUE[:2], fact(C, "prov:a_sec:revenue", 900, YEAR - 5), fact(D, "prov:a_sec:revenue", 800, unit="JPY million")],
              columns=[{"metric": "Revenue"}])
    assert names(out) == ["Beta", "Alpha"]
    assert "1 companies left out of Revenue: their value is not in USD million" in out.notes
    assert any(n.startswith("1 companies left out: their newest value is older than") for n in out.notes)


def test_a_company_the_person_named_shows_an_old_value_with_its_date(ask):
    old = fact(D, "prov:a_sec:revenue", 7, YEAR - 5)
    ranked = ask([*REVENUE, old], columns=[{"metric": "Revenue"}])
    assert "Delta" not in names(ranked) and ranked.companies_without_value == ["Delta"]
    named = ask([*REVENUE, old], columns=[{"metric": "Revenue"}], company_ids=[D])
    assert [(r["Revenue, USD million"], r["period_end"]) for r in named.rows] == [(7, f"{YEAR - 5}-12-31")]
    fresher = fact(D, "prov:b_other:revenue", 9)
    assert ask([*REVENUE, old, fresher], columns=[{"metric": "Revenue"}], company_ids=[D]).rows[0]["Revenue, USD million"] == 9


def test_a_margin_uses_one_period_and_a_threshold_uses_another_column(ask):
    facts = [*REVENUE, fact(A, "prov:a_sec:net_income", 20), fact(B, "prov:a_sec:net_income", 30), fact(C, "prov:a_sec:net_income", 90, YEAR - 1)]
    out = ask(facts, columns=[{"metric": "net profit", "divided_by": "revenue"}, {"metric": "revenue", "above": 100e6}])
    assert [(r["company"], r["Net income / Revenue, %"]) for r in out.rows] == [("Beta", 10.0)]  # Alpha is not above 100 million, Gamma has no common year
    assert out.columns[0].unit == "%" and out.columns[0].total is None


def test_growth_needs_a_positive_start(ask):
    facts = [*REVENUE, fact(A, "prov:a_sec:revenue", 50, YEAR - 2), fact(B, "prov:a_sec:revenue", -5, YEAR - 2)]
    out = ask(facts, columns=[{"metric": "Revenue", "growth_years": 2}])
    assert [(r["company"], r["Revenue growth, 2 years, %"]) for r in out.rows] == [("Alpha", 100.0)]


def test_growth_is_that_of_the_currency_the_company_reports_in(ask):
    facts = [replace(fact(B, "prov:a_sec:revenue", value, year), fx_rate=rate, reported_currency="EUR") for value, year, rate in ((120, YEAR, 1.2), (100, YEAR - 1, 1.0))]
    columns = [{"metric": "Revenue", "growth_years": 1}, {"metric": "Revenue"}]
    out = ask(facts, columns=columns, company_ids=[B])
    assert (out.rows[0]["Revenue growth, 1 year, %"], out.rows[0]["Revenue, USD million"]) == (0.0, 120.0)
    assert [(v.company, v.column, v.value, v.unit) for v in out.as_reported] == [("Beta", "Revenue, USD million", 100.0, "EUR million")]
    assert ask([replace(facts[0], fx_rate=None), facts[1]], columns=columns).rows[0]["Revenue growth, 1 year, %"] == pytest.approx(20)  # it changed to dollars


def test_the_working_of_a_growth_holds_the_values_it_compared(ask):
    facts = [replace(fact(B, "prov:a_sec:revenue", value, year), fx_rate=rate, reported_currency="EUR") for value, year, rate in ((132, YEAR, 1.2), (100, YEAR - 1, 1.0))]
    with working.recorded() as notes:
        shown = ask(facts, columns=[{"metric": "Revenue", "growth_years": 1}]).rows[0]["Revenue growth, 1 year, %"]
    assert shown == pytest.approx(10)
    (note,) = notes
    row = note.rows[0]
    assert [v for v in row if v in (110.0, 100.0, "EUR million")] == [110.0, "EUR million", 100.0, "EUR million"]  # not 132 of today's dollars


def test_a_fiscal_year_is_the_year_the_period_ends_in(ask):
    out = ask([*REVENUE, fact(A, "prov:a_sec:revenue", 40, YEAR - 1), fact(B, "prov:a_sec:revenue", 30, YEAR, ends="01-01")],
              columns=[{"metric": "Revenue"}], fiscal_year=YEAR - 1)
    assert [(r["company"], r["Revenue, USD million"]) for r in out.rows] == [("Alpha", 40), ("Beta", 30)]


def test_a_portfolio_limits_the_companies_and_gives_their_weight(ask):
    out = ask(REVENUE, columns=[{"metric": "Revenue"}], portfolio_ids=["p1"], group_by="country")
    assert [(r["company"], r["weight_pct"]) for r in out.rows] == [("Beta", 25.0), ("Alpha", 75.0)]
    assert [(g.key, g.companies, g.total) for g in out.groups] == [("Germany", 1, 300), ("United States", 1, 100)]
    with pytest.raises(SemanticAccessError):
        ask(REVENUE, Principal(user_id="b", name="b", role="analyst"), columns=[{"metric": "Revenue"}], portfolio_ids=["p1"])


def test_an_unknown_sector_country_or_metric_is_refused(ask):
    assert names(ask(REVENUE, columns=[{"metric": "Revenue"}], countries=["US"], order="asc")) == ["Alpha", "Gamma"]
    with pytest.raises(SemanticQueryError, match='no company has the sector "Aerospace"'):
        ask(REVENUE, columns=[{"metric": "Revenue"}], sectors=["Aerospace"])
    with pytest.raises(UnknownMetricError):
        ask(REVENUE, columns=[{"metric": "Magic number"}])


def test_values_below_the_trust_floor_do_not_count(ask):
    held = fact(D, "prov:a_sec:revenue", 10_000, tier="pending_review")
    assert "Delta" not in names(ask([*REVENUE, held], columns=[{"metric": "Revenue"}]))
    assert names(ask([*REVENUE, held], columns=[{"metric": "Revenue"}], trust_floor="include_unreviewed"))[0] == "Delta"


def test_the_newest_value_must_not_be_too_old_only_when_no_year_is_named(ask):
    old = (datetime.now(UTC) - timedelta(days=365 * 6)).year
    out = ask([fact(A, "prov:a_sec:revenue", 7, old)], columns=[{"metric": "Revenue"}], fiscal_year=old)
    assert names(out) == ["Alpha"]


def test_every_named_company_has_a_row_unless_a_limit_is_set(ask):
    many = QueryCompaniesRequest(columns=[{"metric": "Revenue"}], company_ids=[A] * 12)
    assert (many.limit, QueryCompaniesRequest(columns=[{"metric": "Revenue"}], company_ids=[A] * 12, limit=3).limit) == (12, 3)
    assert QueryCompaniesRequest(columns=[{"metric": "Revenue"}]).limit == 10


def test_an_empty_list_is_no_filter(ask):
    assert names(ask(REVENUE, columns=[{"metric": "Revenue"}], sectors=[], countries=[], company_ids=[])) == names(ask(REVENUE, columns=[{"metric": "Revenue"}]))


def test_a_value_in_another_unit_is_named_as_such(ask):
    out = ask([*REVENUE, fact(D, "prov:a_sec:revenue", 800, unit="JPY million")], columns=[{"metric": "Revenue"}])
    assert (out.other_units, out.companies_without_value, "Delta" in names(out)) == ({"Delta": "JPY million"}, [], False)


def test_a_threshold_does_not_change_how_many_have_a_value(ask):
    out = ask(REVENUE, columns=[{"metric": "Revenue", "above": 250e6}])
    assert (out.companies_with_value, out.companies_matching) == (3, 1)


def test_a_bound_counts_in_ones_whatever_unit_the_metric_is_stored_in(ask):
    assert ask(REVENUE, columns=[{"metric": "Revenue", "min": 200_000_000, "max": 300_000_000}]).companies_matching == 2
    assert ask(REVENUE, columns=[{"metric": "Revenue", "above": 0}]).companies_matching == 3
    with pytest.raises(SemanticQueryError, match="give the bound in ones"):  # 250 meant as millions would match every company
        ask(REVENUE, columns=[{"metric": "Revenue", "above": 250}])
    margin = [{"metric": "net profit", "divided_by": "revenue", "above": 5}]  # a percentage has no scale
    assert ask([*REVENUE, fact(B, "prov:a_sec:net_income", 30)], columns=margin).companies_matching == 1


def test_a_bound_in_another_currency_is_said_to_be_unconverted(ask):
    out = ask(REVENUE, columns=[{"metric": "Revenue", "above": 250e6, "currency": "eur"}])
    assert any("limit is in EUR" in n and "stored in USD" in n for n in out.notes)
    assert not any("limit is in" in n for n in ask(REVENUE, columns=[{"metric": "Revenue", "above": 250e6, "currency": "USD"}]).notes)


def test_a_company_with_one_old_and_one_current_source_is_not_called_old(ask):
    out = ask([*REVENUE, fact(D, "prov:a_sec:revenue", 7, YEAR - 5), fact(D, "prov:b_other:revenue", 9)], columns=[{"metric": "Revenue"}])
    assert "Delta" in names(out) and not any("older than" in n for n in out.notes)


def test_a_ratio_takes_both_figures_from_one_source_and_one_currency(ask):
    margin = [{"metric": "net profit", "divided_by": "revenue"}]
    profit = fact(A, "prov:b_other:net_income", 20)
    both = ask([fact(A, "prov:a_sec:revenue", 200), fact(A, "prov:b_other:revenue", 100), profit], columns=margin)
    assert (both.rows[0]["Net income / Revenue, %"], len(both.rows)) == (20, 1)
    assert ask([fact(A, "prov:a_sec:revenue", 200, unit="EUR million"), profit], columns=margin).rows == []


def test_a_year_that_ends_early_in_the_next_one_is_shown_beside_the_asked_year(ask):
    facts = [fact(A, "prov:a_sec:revenue", 90, YEAR - 1, ends="01-28"), fact(A, "prov:a_sec:revenue", 95, YEAR, ends="02-02"), fact(B, "prov:a_sec:revenue", 70),
             fact(B, "prov:a_sec:revenue", 80, YEAR)]
    out = ask(facts, columns=[{"metric": "Revenue"}], company_ids=[A, B], fiscal_year=YEAR - 1)
    assert [(o.company, o.value, o.period_end) for o in out.also_that_year] == [("Alpha", 95, f"{YEAR}-02-02")]  # B's year ends in December
    assert ask(facts, columns=[{"metric": "Revenue"}], company_ids=[A]).also_that_year == []


def test_the_newest_year_wins_over_the_preferred_source_and_one_year_keeps_that_source(ask):
    facts = [fact(A, "prov:a_sec:revenue", 90, YEAR - 1), fact(A, "prov:b_other:revenue", 60, YEAR),
             fact(B, "prov:a_sec:revenue", 70), fact(B, "prov:b_other:revenue", 71)]
    rows = ask(facts, columns=[{"metric": "Revenue"}], company_ids=[A, B]).rows
    assert {r["company"]: r[next(k for k in r if k.startswith("Revenue"))] for r in rows} == {"Alpha": 60, "Beta": 70}
