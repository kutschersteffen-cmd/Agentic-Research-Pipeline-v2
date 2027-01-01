"""Workspace pages (app-layout-linear slice 4: R&D Lab, StewardIQ, Transition Intel, Data Hub) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

WORKSPACES = {"transitionIntel": "Schema Workbench", "dataHub": "Overview"}  # Theme Lab is a list page since research-workbench slice 6
# Design Studio has no start page since new-screens slice 6: its address opens the Schema Workbench, whose switch has Schemas, Crate, Taxonomies and Template.
# Data Hub opens on its state (data-hub slice 5).
INVENTORY = {"transitionIntel": ["Schemas", "Crate", "Taxonomies", "Template"]}
BAND_PAGES = [ws for ws in WORKSPACES if ws not in INVENTORY and ws != "dataHub"]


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
    kinds = page.locator("main#main nav.seg a")
    assert kinds.all_inner_texts() == INVENTORY[ws]
    assert page.locator(".wsp-band, .wsp-step").count() == 0
    for name in INVENTORY[ws]:  # every list answers with a table, a card or a line saying it is empty
        page.get_by_role("link", name=name, exact=True).click()
        page.locator("main#main table, main#main .crate-card, main#main p.muted:not([role=status])").first.wait_for()
        assert page.locator("main#main [role=alert]").count() == 0, name


# removed with research-workbench slice 6 and 9: no screen renders the workspace page's cards any more



def test_ask_opens_the_panel_and_escape_closes_it_below_1280(page):  # noqa: F811  AC-47, AC-51; the context panel replaced the drawer (context-panel AC-4, AC-8)
    _open(page, "/#/rdLab", 1100, 900)  # below 1280 px the panel lies over the page and Esc closes it
    assert page.get_by_role("complementary", name="Context").count() == 0
    page.keyboard.press("Control+Alt+b")  # the header holds only the title since 2026-12-22
    panel = page.get_by_role("complementary", name="Context")
    panel.wait_for()
    field = panel.get_by_role("textbox").bounding_box()
    assert field["y"] + field["height"] <= 900, field
    page.keyboard.press("Escape")
    assert page.get_by_role("complementary", name="Context").count() == 0


@pytest.mark.parametrize("ws", WORKSPACES)
def test_fits_a_phone(page, ws):  # noqa: F811  AC-86
    _open(page, f"/#/{ws}", 390, 844)
    # on a phone the list pane is the page until a link is followed; its title, or the link Overview, is the way to the overview
    page.locator("aside.wb-list").locator("h2 a, a[href='#/dataHub']").first.click()
    page.locator("main#main .wsp-band, main#main .sub-nav, main#main h2, main#main h1").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
