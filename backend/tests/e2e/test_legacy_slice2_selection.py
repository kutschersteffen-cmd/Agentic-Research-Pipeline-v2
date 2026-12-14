"""Selection Workbench candidates keep their grid layout under `.scr-page` (spec legacy-screens-linear, slice 2 review)."""

import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

LONG = "Very Long Company Name Holdings Incorporated of the Northern Industrial Region"


def candidate(i):
    return {"company_uuid": f"c{i}", "name": f"{LONG} {i}", "sector": None, "country": None, "exposure_eur": 1.0e6,
            "active_programmes": ["engagement", "voting"], "open_review": None}


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def test_candidate_rows_grow_with_their_text(page):
    rows = [candidate(i) for i in range(3)]
    page.route("**/api/stewardship/lifecycle/candidates*", lambda r: r.fulfill(json={"count": 3, "candidates": rows}))
    page.goto(f"{URL}/#/selection")
    page.locator("button.sw-candidate").first.wait_for()
    boxes = page.eval_on_selector_all(
        "button.sw-candidate",
        "els => els.map(e => ({display: getComputedStyle(e).display, h: e.getBoundingClientRect().height, over: e.scrollHeight > e.clientHeight}))",
    )
    assert len(boxes) == 3
    assert all(b["display"] == "grid" and b["h"] > 32 and not b["over"] for b in boxes), boxes
