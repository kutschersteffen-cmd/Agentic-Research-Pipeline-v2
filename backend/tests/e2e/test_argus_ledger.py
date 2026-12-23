"""Company ledger values on the company page (spec research-workbench, slice 3; the old Argus ledger page is retired) in the running app, the network answered by the test."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

HEAD = {
    "id": "rwe", "name": "RWE", "ticker": "RWEG", "sector": "Utilities", "country": "DE", "parent": None, "latest_filing": None,
    "identifiers": [], "revenue": None, "capex": None, "rnd": None, "capex_pct": None, "rnd_pct": None,
}
LONG_LABEL = "Does the company report an absolute greenhouse gas emission reduction target for the company, its subsidiaries and " * 2


def _series(label):
    return [{"fact_id": i, "field_id": "capex", "label": label, "fy": 2023 + i, "value": 8000 + i * 1000, "unit": "EUR million", "marks": []} for i in range(3)]


def _serve(page):  # noqa: F811
    content = {"years": [2023, 2024, 2025], "cagr_pct": None, "series": {"capex": _series("Total capex"), "long": _series(LONG_LABEL)}}
    page.route("**/api/companies/rwe/ledger*", lambda route: route.fulfill(json={"head": HEAD, "tab": "trends", "content": content}))


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("tab", ["overview", "data"])
def test_company_values_show_and_do_not_overflow(page, width, tab):  # noqa: F811
    _serve(page)
    _open(page, f"/#/companies/rwe/{tab}", width, 900)
    page.get_by_role("heading", name="RWE", exact=True).wait_for()
    if tab == "overview":
        page.get_by_role("table", name="Financials").wait_for()
    else:
        page.get_by_role("searchbox", name="Search the ledger").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (tab, width)
