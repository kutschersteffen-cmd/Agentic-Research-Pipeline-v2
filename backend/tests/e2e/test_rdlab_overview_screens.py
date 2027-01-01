"""R&D Lab Overview cards (spec theme-radar-screen, slice 3) against the running app, the radar API stubbed by Playwright routing."""

import os

import pytest

from arp.config import Settings
from tests.e2e.test_theme_radar_screens import RADAR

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
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda e: pytest.fail(f"page error: {e}"))
        yield page
        browser.close()


def test_theme_lab_lists_the_radar_themes_and_starts_a_theme_from_one(page):  # AC-81, AC-82, AC-83; a signal starts a theme (Theme Lab in five steps)
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=RADAR))
    page.goto(f"{URL}/#/rdLab")
    table = page.get_by_role("table", name="Emerging radar signals")
    page.wait_for_function("document.querySelectorAll(\"table[aria-label='Emerging radar signals'] tbody tr\").length === 5")
    assert table.locator("tbody tr").first.inner_text().split("\t")[0] == "Sodium-ion batteries"  # accelerating first
    assert page.get_by_role("link", name="New theme", exact=True).count() == 1  # the rows' own are named after their signal
    table.get_by_role("link", name="New theme from Sodium-ion batteries").click()
    page.wait_for_function("location.hash.startsWith('#/rdLab/machine?signal=')")
    page.get_by_text("Which graph do we start from?").wait_for()
    assert page.locator(".tb-name").inner_text() == "Sodium-ion batteries"


def test_overview_radar_failure_leaves_the_rest(page):  # AC-84
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(status=500, json={"detail": "boom"}))
    page.goto(f"{URL}/#/rdLab")
    page.get_by_role("alert").filter(has_text="The radar could not be loaded: boom").wait_for()
    assert page.get_by_role("heading", name="Overview", level=1).count() == 1
    assert page.get_by_role("heading", name="Your themes", level=2).count() == 1


def test_other_workspaces_do_not_load_the_radar(page):  # AC-86
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/api/emerging-themes/radar" in r.url else None)
    page.goto(f"{URL}/#/stewardiq")
    page.wait_for_load_state("networkidle")
    assert asked == []


@pytest.mark.parametrize("width", [1440, 390])
def test_overview_fits_the_width(page, width):  # AC-88
    page.set_viewport_size({"width": width, "height": 900})
    page.route("**/api/emerging-themes/radar", lambda r: r.fulfill(json=RADAR))
    page.goto(f"{URL}/#/rdLab")
    if width < 760:  # the phone starts on Theme Lab's own list; its first entry is this page
        page.locator(".wb-list").get_by_role("link", name="Overview", exact=True).click()
    page.get_by_role("table", name="Emerging radar signals").wait_for()
    assert page.evaluate("document.scrollingElement.scrollWidth") <= width


def test_a_refused_back_in_the_theme_graph_keeps_the_page_behind(page):  # Back asks "Discard your changes?"; "Keep editing" must not lose the page it would have gone to
    page.goto(f"{URL}/#/rdLab")  # the links after it are the app's own, so the browser's history has an entry for each page
    page.get_by_role("link", name="New theme", exact=True).click()
    page.get_by_role("link", name="Build a new graph").click()
    page.get_by_label("What is this theme about?").fill("Sodium-ion cells for storage")
    for _ in range(2):  # the second Back would skip the page behind if the first had replaced it
        page.go_back()
        page.get_by_role("alertdialog").wait_for()
        page.get_by_role("button", name="Keep editing").click()
        page.get_by_role("alertdialog").wait_for(state="hidden")
        assert page.url.endswith("#/rdLab/machine/new")
    page.go_back()
    page.get_by_role("button", name="Discard").click()
    page.wait_for_function("location.hash === '#/rdLab/machine'")


def test_a_refused_replaced_address_keeps_the_page_and_its_text(page):  # location.replace arrives as a pop that stays on its place: the page must not reload
    page.goto(f"{URL}/#/rdLab")
    page.get_by_role("link", name="New theme", exact=True).click()
    page.get_by_role("link", name="Build a new graph").click()
    page.get_by_label("What is this theme about?").fill("Sodium-ion cells for storage")
    page.evaluate("location.replace('#/rdLab')")
    page.get_by_role("alertdialog").wait_for()
    page.get_by_role("button", name="Keep editing").click()
    assert page.url.endswith("#/rdLab/machine/new")
    assert page.get_by_label("What is this theme about?").input_value() == "Sodium-ion cells for storage"
