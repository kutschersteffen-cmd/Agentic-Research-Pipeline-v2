"""R&D Lab target state, slice 1 (spec rd-lab-target-state): the row, the Ask ARP panels and the shared page head."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

RD_LAB_SUGGESTIONS = ["Which companies have the highest theme exposure?", "Which emerging themes have new evidence?"]
PANEL_PAGES = [  # the Ask tab asks about the workspace on these pages (spec context-panel: the per-page Ask ARP panels are gone)
    ("/#/taxonomy/library", "Ask about Theme Lab", RD_LAB_SUGGESTIONS),
    ("/#/valueChain", "Ask about Theme Lab", RD_LAB_SUGGESTIONS),
    ("/#/designStrategy", "Ask about Theme Lab", RD_LAB_SUGGESTIONS),
]
HEAD_PAGES = ["/#/emergingThemes", "/#/taxonomy/library", "/#/designStrategy", "/#/valueChain"]
SIDEBAR = "Theme Lab"  # the workspace row became the sidebar (spec app-layout-linear), and the sidebar the list pane (spec research-workbench)


def test_row_and_more(page):  # noqa: F811  AC-1, AC-2: Proposal D Theme Lab Left Panel screens, in order
    _open(page, "/#/rdLab")
    got = page.get_by_role("complementary", name=SIDEBAR).get_by_role("button").all_inner_texts()
    screens = ["Themes & Radar", "Theme Builder", "Research", "Glasbox Batch", "Review & Overrides", "Portfolios & Export"]
    assert [t for t in got if t in screens] == screens
    assert not {"Themes", "Build a thematic universe"} & set(got)


def test_current_screen_marks(page):  # noqa: F811  AC-4, AC-5, AC-6
    _open(page, "/#/rdLab")
    nav = page.get_by_role("complementary", name=SIDEBAR)
    assert nav.locator("button[aria-current=page]").all_inner_texts() == ["Themes & Radar"]
    assert page.locator("main h1").first.inner_text() == "Themes & Radar"
    _open(page, "/#/themes")
    expect(page.locator("main h1").first).to_have_text("Theme dossiers")  # a hash-only goto does not reload: wait for the new page
    assert page.get_by_role("complementary", name=SIDEBAR).locator("a[aria-current=page]").all_inner_texts() == []  # unlisted, but the Theme Lab Left Panel stays
    assert page.get_by_role("complementary", name=SIDEBAR).get_by_role("link", name="Themes & Radar").count() == 1
    for path in ("/#/themes", "/#/emergingThemes"):
        _open(page, path)
        assert page.get_by_role("navigation", name="Themes", exact=True).count() == 0


def _open_panel(page):  # noqa: F811
    page.keyboard.press("Control+Alt+b")  # the context panel (spec context-panel) replaced the pinned Ask ARP panels; the test fixture starts it closed
    panel = page.get_by_role("complementary", name="Context")
    panel.wait_for()
    return panel


@pytest.mark.parametrize("path,label,suggestions", PANEL_PAGES)
def test_ask_panel(page, path, label, suggestions):  # noqa: F811  AC-9 to AC-12 (now the Ask tab of the context panel, context-panel AC-9)
    _open(page, path)
    assert page.locator("main aside").count() == 0
    panel = _open_panel(page)
    assert panel.get_by_label("Question").get_attribute("placeholder") == label
    expect(panel.locator("li button")).to_have_text(suggestions)  # the suggestions appear once /api/me has answered
    assert panel.get_by_label("Question").bounding_box()["y"] + 38 <= 900  # the question box is on the first screen


def test_taxonomy_panel_on_every_sub_tab(page):  # noqa: F811  AC-82
    _open(page, "/#/taxonomy/library")
    for name in ["Library", "Compare & merge", "Universe builder", "ETF holdings overlap"]:
        page.get_by_role("button", name=name).click()
        panel = _open_panel(page)
        assert panel.count() == 1 and panel.get_by_label("Question").count() == 1, name
        page.keyboard.press("Control+Alt+b")  # with the list pane the page is narrower: the panel lying over it would cover the next button
        expect(panel).to_have_count(0)


@pytest.mark.parametrize("path", ["/#/taxonomy/authority/new", "/#/valueChain/portfolio"])
def test_no_panel_on_sub_views(page, path):  # noqa: F811  AC-13
    _open(page, path)
    assert page.locator("main aside").count() == 0  # no panel inside the page: the Ask tab lives in the context panel


def test_overview_and_argus_keep_their_panels(page):  # noqa: F811  AC-8, AC-16
    _open(page, "/#/rdLab")  # app-a1b-layout slice 2: the head's button opens the Ask tab, which stays open across pages
    assert page.get_by_role("complementary", name="Context").count() == 0
    page.get_by_role("button", name="Ask about Theme Lab").click()
    panel = page.get_by_role("complementary", name="Context")
    assert panel.count() == 1
    assert page.get_by_label("Question").bounding_box()["y"] + 38 <= 900
    _open(page, "/#/argus")
    expect(panel.get_by_label("Question")).to_have_attribute("placeholder", "Ask about Argus View")  # an empty chat follows the page
    expect(panel.locator("li button")).to_have_text(["Which extraction runs failed or need review?", "Which flagged values lack source citations?"], timeout=20_000)  # once /api/me has answered


@pytest.mark.parametrize("path", ["/#/rdLab", "/#/taxonomy/library", "/#/valueChain", "/#/designStrategy", "/#/emergingThemes"])
def test_phone_fits(page, path):  # noqa: F811  AC-15, AC-67
    _open(page, path, 390, 900)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    if path != "/#/rdLab":
        box = page.locator("[data-workspace-drawing=rdLab]").bounding_box()
        h1 = page.locator("main h1").first.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and h1["x"] >= 0 and h1["x"] + h1["width"] <= 390


@pytest.mark.parametrize("path", HEAD_PAGES + ["/#/emergingThemes/r1"])
def test_head_has_the_drawing_left_of_the_title(page, path):  # noqa: F811  AC-65
    _open(page, path)
    drawings = page.locator("[data-workspace-drawing=rdLab]")
    assert drawings.count() == 1
    box, h1 = drawings.bounding_box(), page.locator("main h1").first.bounding_box()
    assert box["height"] >= 20 and box["x"] + box["width"] <= h1["x"], (box, h1)  # sits inside the 44 px page bar
    assert abs(box["y"] - h1["y"]) < 40  # level with the title, not above it


@pytest.mark.parametrize("width", [390, 761, 1100, 1440])
def test_title_wraps_between_words(page, width):  # noqa: F811
    for path in HEAD_PAGES:
        page.goto("about:blank")  # a hash-only goto keeps the old page
        _open(page, path, width, 900)
        split = page.locator("main h1").first.evaluate(
            """e => { const r = document.createRange(); const t = e.firstChild; const out = [];
              for (const m of t.data.matchAll(/\\S+/g)) { r.setStart(t, m.index); r.setEnd(t, m.index + m[0].length);
                out.push([m[0], new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size]); }
              return out.filter(([, n]) => n > 1); }""")
        assert split == [], (path, width, split)
