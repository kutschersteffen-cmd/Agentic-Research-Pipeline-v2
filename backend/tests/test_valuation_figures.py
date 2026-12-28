"""The figures a valuation starts from, out of a company's stored figures (spec valuation-foundation), on an invented company."""

from __future__ import annotations

from dataclasses import replace

import pytest

from arp.agent.skills import load_skills
from arp.core.auth import Principal
from arp.core.valuation.company_value import value_company
from arp.core.valuation.request import ValueCompanyRequest
from arp.platform.semantic import registry
from arp.platform.semantic.key_figures import STORED
from arp.platform.semantic.metrics import AggregationPolicy, MetricDef
from arp.platform.semantic.ports import CompanyInfo, StoredFact
from arp.platform.semantic.query_engine import SemanticQueryError, UnresolvedEntityReference
from arp.platform.semantic.valuation_figures import ValuationFiguresRequest, valuation_figures
from arp.runtime.container import wire

A = "00000000-0000-0000-0000-000000000001"
WHO = Principal(user_id="a", name="a", role="analyst")
YEAR = {
    "revenue": 1000, "operating_income": 100, "depreciation": 50, "capex": 55, "income_tax": 20, "income_before_tax": 80, "interest_expense": 20,
    "current_assets": 400, "current_liabilities": 250, "total_debt": 340, "short_term_debt": 40, "net_debt": 240, "shares": 30,
}  # fmt: skip


FIELDS = {k: STORED.get(k) or {"short_term_debt": "Short-term debt", "shares": "Diluted shares"}[k] for k in YEAR}


class Fakes:
    def __init__(self, stored):
        self.stored = stored

    def list_metrics(self):
        return [MetricDef(field_id=f"prov:{s}:{k}", name=n, unit="USD million", aggregation_policy=AggregationPolicy.NON_ADDITIVE, source_kind="provider")
                for s in ("sec", "vendor") for k, n in FIELDS.items()]  # fmt: skip

    def overlays(self):
        return []

    def describe(self, ids):
        return {i: CompanyInfo(i, "Nucor", "United States", "Industrials") for i in ids if i == A}

    def facts(self, company_uuids, field_ids, **_kw):
        return [f for f in self.stored if f.field_id in field_ids and f.company_uuid in company_uuids]


def _facts(values, year=2025, source="sec", unit="USD million"):
    return [StoredFact(company_uuid=A, field_id=f"prov:{source}:{k}", period_end=f"{year}-12-31", basis="", tier="auto_accepted", value=v, canonical_value=v,
                       canonical_unit="million" if k == "shares" else unit, source=source) for k, v in values.items()]  # fmt: skip


@pytest.fixture
def ask(monkeypatch):
    def use(*facts, **req):
        fakes = Fakes([f for some in facts for f in some])
        monkeypatch.setattr(registry, "_adapters", {p: fakes for p in ("MetricSource", "EntityResolver", "FactSource")})
        return valuation_figures(ValuationFiguresRequest(company_id=A, **req), WHO)
    return use


def _without(*keys, **changes):
    return {k: v for k, v in (YEAR | changes).items() if k not in keys}


def test_the_figures_match_the_calculation_by_hand_and_can_be_valued(ask):
    found = ask(_facts(YEAR))
    assert (found.company, found.period_end, found.missing, found.notes) == ("Nucor", "2025-12-31", [], [])
    assert found.figures == {
        "unit": "USD million", "revenue": 1000, "other_cost": 850, "depreciation": 50, "capex": 55, "tax_rate_pct": 25, "net_debt": 240, "shares": 30,
        "working_capital": (400 - 100) - (250 - 40),  # 100 of cash and short-term investments: debt 340 less net debt 240
    }  # fmt: skip
    # free cash flow 1000 - 850 - 25 tax - 55 = 70 in the forecast
    assert value_company(ValueCompanyRequest(figures=found.figures, revenue_growth_pct=[0], wacc_pct=8)).before.years[0].free_cash_flow == pytest.approx(70)


@pytest.mark.parametrize(("stored", "missing"), [
    (_without("capex"), ["capex: Capex is not stored"]),
    (_without("short_term_debt"), ["working_capital: Short-term debt is not stored"]),
    (_without("shares"), ["shares: Diluted shares is not stored"]),
    (_without(income_before_tax=-10), ["tax_rate_pct: the company made a loss before tax"]),
    (_without(income_tax=60), ["tax_rate_pct: 75% of income before tax is a one-off, no rate to forecast with"]),
    (_without(capex=-55), ["capex: Capex is stored as a negative amount"]),
    (_without(operating_income=990), ["other_cost: Operating income and depreciation are more than revenue"]),
])  # fmt: skip
def test_an_unsafe_input_is_named_and_left_out(ask, stored, missing):
    found = ask(_facts(stored))
    assert found.missing == missing
    assert missing[0].partition(":")[0] not in found.figures and found.figures["revenue"] == 1000


def test_a_stand_in_for_operating_income_is_noted(ask):
    found = ask(_facts(_without("operating_income")))
    assert found.figures["other_cost"] == 1000 - (80 + 20) - 50
    assert "which contains other income" in found.notes[0]


def test_one_year_from_one_source(ask):
    old = _facts(_without(revenue=900), 2024)
    assert ask(_facts(YEAR), old).figures["revenue"] == 1000
    assert ask(_facts(YEAR), old, fiscal_year=2024).figures["revenue"] == 900
    found = ask(_facts(_without("capex")), _facts({"capex": 55, "revenue": 1000}, source="vendor"))
    assert "capex" not in found.figures and found.figures["other_cost"] == 850


def test_figures_of_another_year_end_do_not_mix(ask):
    later = [replace(f, period_end="2025-06-30") if f.field_id.endswith("capex") else f for f in _facts(YEAR)]
    assert ask(later).missing == ["capex: Capex is not stored"]


def test_working_capital_out_of_proportion_is_noted(ask):  # Sempra: a business that is being sold sits in its current assets
    assert ask(_facts(_without(current_assets=900))).notes == ["Working capital is 59% of revenue; check what it holds before you let it grow with revenue"]


def test_amounts_in_two_units_give_nothing_to_value(ask):
    found = ask(_facts(_without("capex")), _facts({"capex": 55}, unit="EUR million"))
    assert "revenue" not in found.figures and "revenue: the figures are stored in different units" in found.missing


def test_a_company_without_revenue_or_unknown(ask):
    assert ask(_facts(_without("revenue"))).missing == ["revenue: not stored"]
    with pytest.raises(UnresolvedEntityReference):
        valuation_figures(ValuationFiguresRequest(company_id="Nucor"), WHO)
    with pytest.raises(SemanticQueryError, match="unknown company"):
        valuation_figures(ValuationFiguresRequest(company_id="00000000-0000-0000-0000-000000000009"), WHO)


def test_a_figure_below_the_trust_floor_counts_as_not_stored(ask):
    low = [replace(f, tier="pending_review") if f.field_id.endswith("capex") else f for f in _facts(YEAR)]
    assert ask(low).missing == ["capex: Capex is not stored"]


def test_no_debt_tags_and_no_revenue_worth_a_forecast(ask):
    assert ask(_facts(_without("total_debt", "short_term_debt", "net_debt"))).missing == [
        "working_capital: Total debt is not stored", "net_debt: Net debt is not stored"]
    assert "revenue: Revenue is zero or less" in ask(_facts(_without(revenue=0))).missing


def test_the_two_valuation_methods_may_read_and_calculate():
    wire()
    skills = {s.id: s for s in load_skills()}
    assert all({"valuation_figures", "value_company"} <= set(skills[n].capabilities) for n in ("company-valuation", "cash-flow-effects"))
