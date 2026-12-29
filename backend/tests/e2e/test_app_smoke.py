"""Browser flow tests against the running app (backend/scripts/e2e_stack.sh up).

Opt-in like the live Superset suite: they skip unless ARP_E2E_URL points at the frontend. The
holdout acceptance tests and the evaluator agent drive the same stack the same way.
"""

import os

import pytest
from playwright.sync_api import expect

from arp.config import Settings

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
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def test_opening_arp_lands_on_the_landing_page(page):
    # Night Desk release 5: no page in the address shows the landing page, not the app.
    page.goto(URL)
    page.wait_for_load_state("networkidle")

    assert page.get_by_role("heading", name="Company research and stewardship at scale.").is_visible()
    assert page.locator("nav.wb-rail").count() == 0
    page.locator("a.landing-open").click()  # the landing's main way in (spec linear-a-brand)
    # The app sets the tab title in an effect after it mounts, so wait for it rather than for the network.
    page.wait_for_function("document.title === 'Start · ARP'", timeout=10_000)
    # Every app page has the rail (spec research-workbench).
    assert page.locator("nav.wb-rail").count() == 1
    assert page.console_errors == []


def from_more(page, role, name):
    """Follows an entry of More, the rail's list of everything that is not a workspace."""
    page.get_by_role("button", name="More").click()
    page.get_by_role("group", name="More").get_by_role(role, name=name).click()


def test_start_page_signs_in_and_loads_without_errors(page):
    page.goto(URL + "/#/home")
    page.wait_for_load_state("networkidle")

    assert page.title() == "Start · ARP"
    from_more(page, "button", "Account")
    assert page.get_by_text("Signed in as dev (approver)").is_visible()  # /api/me answered; the account popover is on the rail
    assert page.console_errors == []


# The user menu (and its focus return) is gone: the account block is a popover of the rail (spec research-workbench).


def test_start_top_bar_never_pushes_a_narrow_phone_sideways(page):
    # Spec 2026-11-15-start-page-simplified, AC-16a, at 360px: a Review Queue badge must not widen the page.
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(URL + "/#/home")
    page.wait_for_load_state("networkidle")
    assert page.evaluate("() => document.documentElement.scrollWidth") <= 360


def test_navigating_to_the_inbox_loads_it_from_the_api(page):
    page.goto(URL + "/#/home")
    page.wait_for_load_state("networkidle")

    with page.expect_response(lambda r: "/api/inbox" in r.url) as resp:
        from_more(page, "link", "Inbox")
    assert resp.value.ok

    page.wait_for_load_state("networkidle")
    # The rail's own request can answer first; wait for the lazy page itself.
    expect(page.get_by_role("heading", name="Inbox", level=1)).to_be_visible()
    assert page.title() == "Inbox · ARP"
    assert page.console_errors == []


# App-wide top bar (spec 2026-11-15-app-wide-top-bar): the phone drawer is gone, so
# test_phone_drawer_takes_focus_on_a_screen_without_a_sidebar_link is retired.

ROUTES = ["/#/home", "/#/inbox", "/#/stewardiq", "/#/argus", "/#/history", "/#/library"]


def _open(page, path, width=1440, height=900):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(URL + path)
    page.wait_for_load_state("networkidle")


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_every_route_has_one_navigation(page, width, height):
    # AC-1, AC-4: one rail on every screen, at the left on a wide screen and a 56 px bar at the bottom on a phone; no top bar.
    for path in ROUTES:
        _open(page, path, width, height)
        assert page.get_by_role("navigation", name="Main").count() == 1, path
        assert page.get_by_role("banner").count() == 0, path
        assert page.locator(".app-topbar, .start-topbar, .app-sidebar, .app-phonebar").count() == 0, path
        box = page.locator("nav.wb-rail").bounding_box()
        if width > 760:
            assert abs(box["width"] - 52) <= 1 and box["x"] == 0, path
        else:
            assert box["y"] >= height - 57 and abs(box["height"] - 56) <= 1, path
            assert page.evaluate("() => document.documentElement.scrollWidth") == width, path


def test_list_pane_on_argus(page):
    # AC-3: the Argus screens are links of the list pane; the old workspace row and the sidebar are gone.
    # (#/argus itself lists the runs; the links show on the screens that keep the pane, e.g. Research Desk.)
    _open(page, "/#/argus/desk")
    assert page.locator(".ws-row").count() == 0
    pane = page.get_by_role("complementary", name="Argus View")
    assert abs(pane.bounding_box()["width"] - 228) <= 1
    assert pane.get_by_role("heading", level=2).count() == 0  # the rail beside it names the workspace
    links = pane.get_by_role("link")
    got = {links.nth(i).inner_text().split("\n")[0].strip(): links.nth(i).get_attribute("href") for i in range(links.count())}
    assert [got[k] for k in ("Overview", "Run history", "Research Desk", "ESG")] == [
        "#/argus", "#/argus/runs", "#/argus/desk", "#/argus/projects/esg"]
    assert pane.get_by_role("link", name="New extraction").get_attribute("href") == "#/argus/new"
    assert pane.get_by_role("link", name="New project").get_attribute("href") == "#/argus/projects/new"
    assert next(href for name, href in got.items() if name.startswith("Open reviews")) == "#/argus/review"  # its count may follow the name
    # the extraction's pages are in its own group, each page named once
    study = pane.get_by_role("group", name="Extraction", exact=True)
    assert study.locator("li").evaluate_all("els => els.map(e => e.innerText.split('\\n')[0].trim())") == [
        "Overview", "Companies", "Extraction Profile", "Check", "Progress", "Review", "Results", "Inspector"]
    assert "Walkthrough" not in got
    assert pane.get_by_role("link", name="Research Desk", exact=True).get_attribute("aria-current") == "page"
    assert page.get_by_role("link", name="Argus View", exact=True).first.get_attribute("aria-current") == "page"


def test_no_row_on_review_detail(page):
    _open(page, "/#/review/extraction/x")
    assert page.locator(".ws-row").count() == 0


@pytest.mark.parametrize("width", [800, 1024])
def test_top_bar_fits_tablet_widths(page, width):
    for path in ["/#/stewardiq", "/#/history"]:
        _open(page, path, width, 900)
        assert page.evaluate("() => document.documentElement.scrollWidth") <= width, path


def test_phone_rail_is_one_row_at_360(page):
    # AC-4, with a long Inbox count (100 rows): the rail stays a 56 px row at the bottom, tap targets are 44 px, nothing scrolls sideways.
    page.route("**/api/inbox", _long_badge)
    _open(page, "/#/stewardiq", 360, 800)
    assert page.locator("nav.wb-rail").bounding_box()["height"] == 56
    assert page.get_by_role("link", name="Agent ARP").bounding_box()["height"] >= 44
    assert page.get_by_role("link", name="Inbox").inner_text() == "100"
    assert page.evaluate("() => document.documentElement.scrollWidth") == 360


@pytest.mark.parametrize("path", ["/#/stewardiq", "/#/argus"])
def test_overview_has_no_crumb_or_screens(page, path):
    # AC-14: the workspace row replaces the breadcrumb and the Screens chips.
    _open(page, path)
    assert page.locator(".hub-crumb").count() == 0
    assert page.locator("nav.hub-screens").count() == 0
    assert page.get_by_text("Start ›").count() == 0



def _long_badge(route):  # 100 tasks for the person
    route.fulfill(json={"you": [{"id": f"t{i}"} for i in range(100)], "waiting": []})


@pytest.mark.parametrize("width", [761, 800, 900])
def test_rail_never_overlaps_the_page(page, width):
    # Review fix of the top bar, now for the 52 px rail: it, the list pane and the page never share pixels, nothing scrolls sideways.
    page.route("**/api/inbox", _long_badge)
    _open(page, "/#/stewardiq", width, 700)
    rail, pane, main = page.locator("nav.wb-rail").bounding_box(), page.locator("aside.wb-list").bounding_box(), page.locator("main").bounding_box()
    assert rail["width"] == 52 and rail["x"] + rail["width"] <= pane["x"] + 1 and pane["x"] + pane["width"] <= main["x"] + 1
    assert page.evaluate("() => document.documentElement.scrollWidth") <= width
