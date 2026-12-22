"""UI polish 2, PR A (docs/superpowers/specs/2026-11-16-ui-polish-2-linear-design.md) against the running app."""

import os

import pytest

from arp.config import Settings
from tests.e2e import PANEL_CLOSED
from tests.e2e.test_app_smoke import _long_badge

URL = os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")  # the stack's API (e2e_stack.sh)
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, color_scheme="dark")
        page.add_init_script(PANEL_CLOSED)
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def _open(page, path, width=1440, height=900, scheme="dark"):
    page.emulate_media(color_scheme=scheme)
    page.set_viewport_size({"width": width, "height": height})
    page.goto(URL + path)
    page.wait_for_load_state("networkidle")


def _probe(page, token, prop="color"):
    """The computed colour of `var(token)`, resolved by the browser the same way the page resolves it."""
    return page.evaluate(
        """([t, p]) => { const s = document.createElement('span'); s.style[p] = `var(${t})`; document.body.append(s);
        const c = getComputedStyle(s)[p]; s.remove(); return c; }""",
        [token, prop],
    )


def _style(locator, prop):
    return locator.evaluate(f"e => getComputedStyle(e).{prop}")


INTRO = ".page > h1 + p"


def _rgb(page, colour):
    """[r, g, b, a] in 0..1 for any CSS colour string, via a canvas (handles rgb() and color(srgb ...))."""
    return page.evaluate(
        """(c) => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = '#000'; x.fillStyle = c;
        x.fillRect(0, 0, 1, 1); const d = x.getImageData(0, 0, 1, 1).data; return [d[0]/255, d[1]/255, d[2]/255, d[3]/255]; }""",
        colour,
    )


def _contrast(page, fg, bg):
    def lum(c):
        f = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in _rgb(page, c)[:3]]
        return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]

    a, b = sorted([lum(fg), lum(bg)])
    return (b + 0.05) / (a + 0.05)


def test_ac2b_card_purpose(page):
    _open(page, "/#/home")
    page.locator(".ws-link-purpose").first.wait_for()
    assert _style(page.locator(".ws-link-purpose").first, "color") == _probe(page, "--arp-ink2")  # linear-a-brand slice 3: the workspace link's purpose


def test_ac4c_kbd_normal(page):
    _open(page, "/#/stewardiq")
    page.keyboard.press("Control+k")
    assert _style(page.locator(".palette-keys kbd").first, "letterSpacing") == "normal"


def test_ac5_heading_weights(page):
    _open(page, "/#/home")
    # research-workbench slice 2: the page title is Geist 14.5 px in the 44 px page bar, weight 600; the workspace name on a link is 16 px, weight 500.
    h1 = page.locator(".home h1")
    assert _style(h1, "fontSize") == "14.5px" and _style(h1, "fontWeight") == "600"
    name = page.locator(".ws-link-name").first
    name.wait_for()
    assert float(_style(name, "fontSize")[:-2]) >= 16
    assert _style(name, "fontWeight") == "500"


def test_ac6_dark_hairline(page):
    _open(page, "/#/argus")
    # The context panel (spec context-panel) replaced the Argus Overview's chat card: its edge is the same Marine hairline.
    panel = page.get_by_role("complementary", name="Context")
    try:
        panel.wait_for(timeout=3000)  # Argus View opens it with the page when a run is listed
    except Exception:
        page.keyboard.press("Control+Alt+b")
        panel.wait_for()
    assert _style(page.locator(".ctx-panel"), "borderLeftColor") == "rgb(34, 42, 56)"  # Marine line #222A38 (--arp-line)
    page.keyboard.press("Control+k")
    field = page.locator(".palette-input")
    field.wait_for()
    field.evaluate("e => e.blur()")  # it opens focused; the rule is about the resting edge
    c = _style(field, "borderTopColor")
    assert c == _probe(page, "--field-border") and _rgb(page, c)[3] == 1


def test_ac7b_button_duration(page):
    _open(page, "/#/stewardiq")
    assert "0.1s" in _style(page.locator(".wb-rail button").first, "transitionDuration")


# AC-9 (translucent top bar) is retired: the sidebar is a solid --arp-rail surface (spec app-layout-linear).


def test_ac9b_phone_rail_opaque(page):
    _open(page, "/#/stewardiq", 390, 844)
    bar = page.locator(".wb-rail")
    assert _style(bar, "backdropFilter") == "none"
    assert _rgb(page, _style(bar, "backgroundColor"))[3] == 1


@pytest.mark.parametrize("scheme", ["dark"])  # the light case went with the light theme (expressive-ui-orb)
def test_ac9c_badge_solid(page, scheme):
    page.route("**/api/review/items/summary", _long_badge)
    _open(page, "/#/stewardiq", scheme=scheme)
    badge = page.locator("nav.wb-rail .wb-count").first
    bg = _style(badge, "backgroundColor")  # the count is a small solid chip on the rail
    assert _rgb(page, bg)[3] == 1
    assert _contrast(page, _style(badge, "color"), bg) >= 4.5


def test_small_card_title_keeps_600(page):
    # Final review: `.card h2` went to 500, but 16px card titles keep 600.
    fid = page.request.post(f"{API}/api/argus/flows").json()["flow_id"]
    _open(page, f"/#/argus/{fid}/3")
    h2 = page.locator(".argus-schema-pick h2").first
    h2.wait_for()
    assert float(_style(h2, "fontSize")[:-2]) < 20 and _style(h2, "fontWeight") == "600"
