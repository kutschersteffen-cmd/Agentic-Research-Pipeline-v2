"""The figures a valuation starts from, out of a company's stored figures (spec valuation-foundation), on an invented company."""

from __future__ import annotations

import pytest

from arp.core.auth import Principal
from arp.core.valuation.company_value import value_company
from arp.core.valuation.request import ValueCompanyRequest
from arp.platform.semantic import registry
from arp.platform.semantic.ports import StoredFact
from arp.platform.semantic.query_engine import SemanticQueryError, UnresolvedEntityReference
from arp.platform.semantic.valuation_figures import ValuationFiguresRequest, valuation_figures
from tests.test_key_figures import NAMES, A, Fakes, _facts

WHO = Principal(user_id="a", name="a", role="analyst")
YEAR = {
    "revenue": 1000, "operating_income": 100, "depreciation": 50, "capex": 55, "income_tax": 20, "income_before_tax": 80, "interest_expense": 20,
    "current_assets": 400, "current_liabilities": 250, "total_debt": 340, "short_term_debt": 40, "net_debt": 240, "shares": 30,
}  # fmt: skip


@pytest.fixture
def ask(monkeypatch):
    def use(*facts: list[StoredFact], **req):
        fakes = Fakes([f for some in facts for f in some])
        monkeypatch.setattr(registry, "_adapters", {p: fakes for p in ("MetricSource", "EntityResolver", "FactSource", "HoldingsSource")})
        return valuation_figures(ValuationFiguresRequest(company_id=A, **req), WHO)
    return use


def without(*keys, **changes):
    return {k: v for k, v in (YEAR | changes).items() if k not in keys}
