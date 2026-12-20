"""The real app with two changes the budget check must catch (test_budgets.py): mandate names read one company at a time,
and a route nobody gave a budget. Passed to `perf_budget.py check --app tests.perf.mutated_app:app`."""

from __future__ import annotations

from arp.api.main import app
from arp.domains.stewardiq import overlay
from arp.stewardship.worklist import fund_holdings


def _names_one_by_one(store) -> tuple[dict, dict[str, str]]:
    return fund_holdings(store), {c.company_id: store.get_company(c.company_id).name for c in store.list_companies()}


overlay._funds_and_names = _names_one_by_one


@app.get("/api/perf-probe")
def perf_probe() -> dict:
    return {}


app.openapi_schema = None  # the schema was built once already; the new route must show in it
