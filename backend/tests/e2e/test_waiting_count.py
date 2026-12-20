"""One Inbox count (spec research-workbench, slice 2; before it docs/superpowers/specs/2026-11-15-waiting-count-design.md) against the running app."""

import pytest

from tests.e2e.test_app_smoke import _long_badge
from tests.e2e.test_ui_polish_1 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

BADGE = 'nav.wb-rail a[href="#/inbox"] .wb-count'  # the link's name is "Inbox 100": it carries its count


def test_badge_reads_the_inbox_rows_not_runs(page):  # noqa: F811
    def runs(route):
        resp = route.fetch()
        body = resp.json()
        for r in body.get("runs", []):
            r["review_count"] = 999
        route.fulfill(response=resp, json=body)

    page.route("**/api/runs", runs)
    page.route("**/api/review/items/summary", _long_badge)  # 100 sector-code items, each one Inbox row
    page.route("**/api/waiting", lambda r: r.fulfill(json={"review": 7, "decisions": 15, "ballots": 3, "total": 25}))
    _open(page, "/#/stewardiq")
    assert page.locator(BADGE).inner_text() == "100"


def test_failure_hides_the_badge(page):  # noqa: F811
    page.route("**/api/review/items/summary", lambda r: r.fulfill(status=500, json={"detail": "boom"}))
    with page.expect_response("**/api/review/items/summary"):
        _open(page, "/#/inbox")
    page.wait_for_timeout(300)  # let the rejected promise settle before checking nothing rendered
    assert page.locator(BADGE).count() == 0
