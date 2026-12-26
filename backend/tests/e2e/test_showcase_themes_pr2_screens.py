"""Showcase fixes, R&D Lab screens (spec showcase-themes-fixes, PR 2), with the API stubbed by Playwright routing."""

import re

import pytest

from arp.config import Settings
from tests.e2e.test_showcase_themes_screens import URL, pytestmark  # noqa: F401 - pytestmark marks this module


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_default_timeout(10_000)
        yield page
        browser.close()

class Counter:
    def __init__(self, page, pattern, answer):
        self.count, self.answer = 0, answer
        page.route(pattern, self.handle)

    def handle(self, route):
        self.count += 1
        route.fulfill(json=self.answer(self.count))


def test_schedule_refuses_zero_and_says_saved(page):  # AC-58, AC-59
    schedule = {"enabled": False, "interval_hours": 168, "universe_path": None, "last_run_id": None, "next_run_at": None,
                "calendar_dates": [], "calendar_rule": None, "last_calendar_fire": None}
    puts = []

    def handle(route):
        if route.request.method == "PUT":
            puts.append(route.request.post_data_json)
            return route.fulfill(json=route.request.post_data_json)
        route.fulfill(json=schedule)

    page.route("**/api/emerging-themes/schedule", handle)
    page.goto(f"{URL}/#/emergingThemes")
    page.get_by_text("Automatic schedule", exact=True).click()  # the schedule is a closed fold under the table
    interval = page.get_by_label("Interval (hours)")
    interval.fill("0")
    page.get_by_role("button", name="Save schedule").click()
    page.get_by_text("Enter an interval of at least 1 hour.").wait_for()
    assert puts == []
    interval.fill("24")
    page.get_by_role("button", name="Save schedule").click()
    page.get_by_text("Schedule saved.").wait_for()
    assert puts[0]["interval_hours"] == 24


def _plan(status, calls):
    return {"id": "p1", "brief": "b", "script": "s", "status": status, "approved_by": "a", "approved_at": None, "error": None,
            "version": 1, "previous_scripts": [], "calls": calls,
            "dry_run": [{"seq": c["seq"], "kind": c["kind"], "params": {}, "depends_on": None} for c in calls]}


def test_plan_step_waiting_links_to_review(page):  # AC-62, AC-64, AC-128
    calls = [{"seq": 1, "kind": "extraction", "params": {}, "status": "awaiting_review", "run_id": "r_1", "result_ref": None},
             {"seq": 2, "kind": "report_render", "params": {}, "status": "awaiting_review", "run_id": None, "result_ref": "report:7"},
             {"seq": 3, "kind": "xbrl_facts", "params": {}, "status": "awaiting_review", "run_id": "x", "result_ref": None}]
    plan = _plan("awaiting_review", calls)
    page.route("**/api/plans", lambda r: r.fulfill(json=[plan]))
    page.route("**/api/plans/p1", lambda r: r.fulfill(json=plan))
    page.goto(f"{URL}/#/plans/p1")
    links = page.locator("main").get_by_role("link", name="Review it", exact=True)
    links.first.wait_for()
    assert [links.nth(i).get_attribute("href") for i in range(links.count())] == ["#/review/extraction/r_1", "#/agent?mode=presentation&id=7"]


def test_plans_list_follows_the_open_plan(page):  # AC-90
    calls = [{"seq": 1, "kind": "extraction", "params": {}, "status": "running", "run_id": "r", "result_ref": None}]
    detail = Counter(page, "**/api/plans/p1", lambda n: _plan("running" if n < 2 else "failed", calls))
    page.route("**/api/plans", lambda r: r.fulfill(json=[_plan("running" if detail.count < 2 else "failed", calls)]))
    page.goto(f"{URL}/#/plans/p1")
    row = page.get_by_role("complementary", name="Agent ARP").locator("a", has_text=re.compile(r"^b\b")).last
    row.get_by_role("img", name="Working").wait_for()
    row.get_by_role("img", name="Problem").wait_for(timeout=8_000)
