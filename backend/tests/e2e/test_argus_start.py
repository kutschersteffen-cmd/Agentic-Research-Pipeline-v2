"""Argus View (#/argus) against the running app; the second test stubs the run list."""

import os

import pytest

from arp.config import Settings
from tests.e2e import PANEL_CLOSED

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(PANEL_CLOSED)
        page.set_default_timeout(10_000)
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def test_argus_view_has_one_start_control_and_the_runs_table(page):  # spec research-workbench, slice 5 (AC-36)
    page.goto(URL + "/#/argus")
    page.get_by_role("heading", level=1, name="Overview").wait_for()
    start = page.locator("main#main").get_by_role("link", name="Start extraction")
    assert start.count() == 1 and start.get_attribute("href") == "#/argus/new"
    assert page.get_by_role("region", name="Runs").get_by_role("table").count() == 1
    assert page.get_by_role("complementary", name="Argus View").get_by_role("link", name="Research Desk").get_attribute("href") == "#/argus/desk"
    assert page.locator("main .orb").count() == 0 and page.locator("main").get_by_label("Ask about Argus").count() == 0  # asking lives in the context panel
    assert page.console_errors == []


def _row(run_id, status, review_count=0, done=0):
    return {"run_id": run_id, "batch_id": None, "batch_index": None, "status": status, "created_at": "2026-10-01T10:00:00Z",
            "params": {"schema_name": f"Schema {run_id}"}, "company_count": 4, "completed_count": done, "failed_count": 0, "review_count": review_count,
            "run_type": "extraction"}


def test_runs_table_lists_the_running_run_first_and_shows_it_in_the_panel(page):
    rows = [_row("r-done", "completed", done=4), _row("r-rev", "review", review_count=3, done=4), _row("r-run", "running", done=2)]
    page.route("**/api/runs*", lambda route: route.fulfill(json={"runs": rows}) if route.request.method == "GET" else route.continue_())
    page.goto(URL + "/#/argus")
    box = page.get_by_role("region", name="Runs")
    box.get_by_text("Schema r-done").wait_for()  # a run is named by its schema, the id is its tooltip
    assert box.locator("tbody tr td:first-child").first.inner_text() == "Schema r-run"  # running first
    running = box.locator("tr", has_text="r-run")
    assert running.get_by_role("progressbar").get_attribute("aria-valuenow") == "50" and "2/4" in running.inner_text()
    assert box.get_by_role("link", name="Open run Schema r-run").get_attribute("href") == "#/argus/run/r-run"
    panel = page.locator("aside.ctx-panel")  # closed until a pick (Steffen 2026-12-15, PR 725)
    assert panel.count() == 0
    box.locator("tr", has_text="r-done").click()
    page.wait_for_function("() => location.hash === '#/argus?run=r-done'")
    panel.get_by_role("tab", name="Run").wait_for()
    assert panel.locator("ol.dot-stepper").count() == 1  # the picked run is the one shown
    assert box.locator("tr[aria-selected=true]").inner_text().startswith("Schema r-done")
    assert [e for e in page.console_errors if "Failed to load resource" not in e] == []  # the stubbed runs have no detail to fetch
