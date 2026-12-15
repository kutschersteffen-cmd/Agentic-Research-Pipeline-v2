"""Workspace pages (app-layout-linear slice 4: R&D Lab, StewardIQ, Transition Intel, Data Hub) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

WORKSPACES = {"transitionIntel": "Design Studio", "dataHub": "Data Hub"}  # Theme Lab is a list page since research-workbench slice 6
FAILED = {"run_id": "r_failed", "run_type": "theme", "status": "failed", "review_count": 0, "company_count": 0,
          "completed_count": 0, "failed_count": 0, "params": {}, "created_at": "2026-11-30T08:00:00Z", "updated_at": "2026-11-30T08:00:00Z"}


# Design Studio and Data Hub have their own overview (research-workbench slice 9): what they hold, one table per kind.
INVENTORY = {"transitionIntel": ["Schemas", "Frameworks", "Rules", "Rating models", "Taxonomies"], "dataHub": ["Security master", "Feeds", "Data issues", "Exports"]}
BAND_PAGES = [ws for ws in WORKSPACES if ws not in INVENTORY]


@pytest.mark.parametrize("ws", BAND_PAGES)
def test_head_pills_and_bands(page, ws):  # noqa: F811  AC-46, AC-48, AC-50
    _open(page, f"/#/{ws}", 1440, 900)
    assert page.locator("h1").count() == 1 and page.locator("h1").inner_text().startswith(WORKSPACES[ws])
    pills = page.get_by_role("group", name=f"{page.locator('h1').inner_text()} at a glance").get_by_role("button")
    assert [p.get_attribute("aria-pressed") for p in pills.all()] == ["true", "false", "false", "false"]
    assert page.locator(".wsp-band").count() >= 1
    assert page.locator(".hub-step").count() == 0
    for href in page.locator("a.wsp-step").evaluate_all("els => els.map((e) => e.getAttribute('href'))"):
        assert href.startswith("#/"), href


@pytest.mark.parametrize("ws", INVENTORY)
def test_inventory_overview(page, ws):  # noqa: F811  research-workbench slice 9
    _open(page, f"/#/{ws}", 1440, 900)
    assert page.locator("h1").count() == 1 and page.locator("h1").inner_text().startswith(WORKSPACES[ws])
    kinds = page.locator("main#main .sub-nav button")
    assert kinds.all_inner_texts() == INVENTORY[ws]
    assert page.locator(".wsp-band, .wsp-step").count() == 0
    for name in INVENTORY[ws]:  # every kind answers with a table or a line saying it is empty
        page.get_by_role("button", name=name, exact=True).click()
        page.locator("main#main table, main#main p.muted:not([role=status]):not(.wbo-note)").first.wait_for()
        assert page.locator("main#main [role=alert]").count() == 0, name


def test_pressing_a_pill_changes_the_box(page):  # noqa: F811  AC-48
    _open(page, "/#/dataHub", 1440, 900)
    box = page.locator("section.wsp-box")
    assert box.get_by_role("heading").inner_text().startswith("Needs you")
    page.get_by_role("button", name="Runs this month").click()
    assert box.get_by_role("heading").inner_text().startswith("Runs this month")


def test_ask_opens_the_panel_and_escape_closes_it_below_1280(page):  # noqa: F811  AC-47, AC-51; the context panel replaced the drawer (context-panel AC-4, AC-8)
    _open(page, "/#/rdLab", 1100, 900)  # below 1280 px the panel lies over the page and Esc closes it
    assert page.get_by_role("complementary", name="Context").count() == 0
    page.get_by_role("button", name="Ask about Theme Lab").click()
    panel = page.get_by_role("complementary", name="Context")
    panel.wait_for()
    field = panel.get_by_role("textbox").bounding_box()
    assert field["y"] + field["height"] <= 900, field
    page.keyboard.press("Escape")
    assert page.get_by_role("complementary", name="Context").count() == 0


def test_a_failed_run_can_be_resumed_from_activity(page):  # noqa: F811  AC-52
    page.route("**/api/runs", lambda route: route.fulfill(json={"runs": [FAILED]}))
    page.route("**/api/runs/r_failed", lambda route: route.fulfill(json=FAILED))
    posted = []
    page.route("**/api/runs/r_failed/resume", lambda route: (posted.append(route.request.method), route.fulfill(json={})))
    _open(page, "/#/rdLab/match/r_failed")  # the Match companies page of a failed run offers Resume (research-workbench slice 6)
    page.get_by_role("button", name="Resume").click()
    page.wait_for_function("true")
    assert posted == ["POST"]


@pytest.mark.parametrize("ws", WORKSPACES)
def test_fits_a_phone(page, ws):  # noqa: F811  AC-86
    _open(page, f"/#/{ws}", 390, 844)
    page.locator("aside.wb-list h2 a").click()  # on a phone the list pane is the page until a link is followed; its title is the way to the overview
    page.locator("main#main .wsp-band, main#main .sub-nav").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
