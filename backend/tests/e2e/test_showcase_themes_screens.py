"""Showcase fixes, R&D Lab screens (spec showcase-themes-fixes, PR 1), with the API stubbed by Playwright routing."""

import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]
LONG = "x" * 600  # 600 characters without a line break


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def test_long_candidate_detail_wraps(page):  # theme-radar-screen AC-49 (was showcase-themes-fixes AC-44, the detail cell)
    candidate = {"theme_id": "e1", "theme_name": "Heat pumps", "description": "d", "first_detected_date": "2026-11-11",
                 "signal_velocity": 1.0, "breadth": 0.1, "persistence": 0, "novelty": 1.0, "corroborating_sources": [],
                 "candidate_sectors_companies": [], "rationale": LONG, "economic_rationale": "e", "confidence_score": 1.0,
                 "action_score": 0.0, "xbrl_corroboration": [], "materiality": 0.0, "contradiction": 0.0,
                 "contradiction_evidence": [], "company_exposure": [], "context_brief": None, "status": "candidate",
                 "cluster_id": "k", "run_id": "et1", "created_at": "2026-11-11T09:00:00Z"}
    history = [{"period": "2026-W45", "mention_count": 6, "share": 0.06, "burst": 3.9}]
    radar = {"periods": ["2026-W45"], "companies": [], "themes": [{
        "radar_id": "r2", "label": "Heat pumps", "flag": "rising", "burst": 3.9, "share": 0.06, "baseline_share": 0.04,
        "first_period": "2026-W45", "last_period": "2026-W45", "status": "candidate", "candidate": {"run_id": "et1", "theme_id": "e1"},
        "source_mix": {"news": 6}, "company_count": 5, "labels": [], "history": history}]}
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=radar))
    page.route("**/api/emerging-themes/runs/et1/candidates", lambda r: r.fulfill(json={"candidates": [candidate]}))
    page.goto(f"{URL}/#/emergingThemes")
    page.locator("tr[data-radar-id=r2]").click()
    panel = page.get_by_role("complementary", name="Context")
    panel.get_by_text("Rationale:").wait_for()
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")
