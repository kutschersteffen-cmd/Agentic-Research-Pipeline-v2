"""Workspace overview layout (expressive-ui-orb slice 3, review of #674) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

WORKSPACES = ["stewardiq", "transitionIntel", "rdLab", "dataHub"]
T = "2026-11-22T10:00:00Z"
R1 = {"run_id": "r1", "run_type": "emerging_themes", "status": "running", "review_count": 0, "company_count": 480,
      "completed_count": 212, "failed_count": 0, "params": {}, "created_at": T, "updated_at": T}

# Each word of the title, as the lines it was laid out on: a word split over two lines shows up as two entries.
WORD_LINES = """e => { const r = document.createRange(); const t = e.firstChild; const out = [];
  for (const m of t.data.matchAll(/\\S+/g)) { r.setStart(t, m.index); r.setEnd(t, m.index + m[0].length);
    out.push([m[0], new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size]); }
  return out; }"""


@pytest.mark.parametrize("width", [390, 761, 900, 1081, 1100, 1170, 1280, 1421, 1440, 1600])
def test_title_wraps_between_words(page, width):  # noqa: F811
    for ws in WORKSPACES:
        _open(page, f"/#/{ws}", width, 900)
        h1 = page.locator(".page > h1")
        split = [w for w, lines in h1.evaluate(WORD_LINES) if lines > 1]
        assert split == [], (ws, width, split)


@pytest.mark.parametrize("width", [1100, 1280, 1440])
def test_step_text_stays_in_its_card(page, width):  # noqa: F811
    page.route("**/api/runs*", lambda route: route.fulfill(json={"runs": [R1]}))
    _open(page, "/#/rdLab", width, 900)
    sec = page.locator("section.hub-process", has=page.get_by_role("heading", name="Build a thematic universe"))
    sec.locator("button.hub-step").first.wait_for()
    over = sec.evaluate("""s => [...s.querySelectorAll('button.hub-step')].flatMap((b) => {
        const box = b.getBoundingClientRect();
        return [...b.querySelectorAll('span')].filter((x) => x.getBoundingClientRect().right > box.right + 0.5).map((x) => x.textContent); })""")
    assert over == [], (width, over)


def test_no_empty_ask_column_for_a_viewer(page):  # noqa: F811
    def me(route):
        resp = route.fetch()
        route.fulfill(response=resp, json={**resp.json(), "role": "viewer"})

    page.route("**/api/me", me)
    _open(page, "/#/rdLab")
    assert page.get_by_role("complementary", name="Ask ARP").count() == 0
    page_box = page.locator(".page.hub-ws").bounding_box()
    panel = page.locator("section.hub-process").first.bounding_box()
    assert panel["width"] >= page_box["width"] - 1, (panel, page_box)  # the process panels take the whole width


def test_ask_panel_starts_beside_the_first_panel_not_beside_the_title(page):  # noqa: F811
    _open(page, "/#/rdLab", 1440, 900)
    ask = page.get_by_role("complementary", name="Ask ARP").bounding_box()
    h1 = page.locator(".page > h1").bounding_box()
    body = page.locator(".hub-ws-body").bounding_box()
    assert ask["y"] >= h1["y"] + h1["height"] - 0.5, (ask, h1)
    assert abs(ask["y"] - body["y"]) <= 1, (ask, body)


def test_ask_box_is_on_the_first_screen_in_every_workspace(page):  # noqa: F811
    for ws in ("stewardiq", "argus", "rdLab", "transitionIntel"):
        _open(page, f"/#/{ws}", 1440, 900)
        field = page.get_by_role("complementary", name="Ask ARP").get_by_role("textbox").bounding_box()
        assert field is not None and field["y"] + field["height"] <= 900, (ws, field)


def test_argus_start_drawing_is_left_of_the_title(page):  # noqa: F811
    _open(page, "/#/argus", 1440, 900)
    icon = page.locator(".argus-head-icon").bounding_box()
    h1 = page.locator(".argus-head h1").bounding_box()
    assert icon["x"] + icon["width"] <= h1["x"] + 1, (icon, h1)


def test_argus_start_title_stays_beside_the_drawing_on_a_phone(page):  # noqa: F811
    _open(page, "/#/argus", 390, 844)
    icon = page.locator(".argus-head-icon").bounding_box()
    h1 = page.locator(".argus-head h1").bounding_box()
    assert h1["x"] - (icon["x"] + icon["width"]) <= 40, (icon, h1)  # not pushed to the right edge
    buttons = [b.bounding_box() for b in page.locator(".argus-head-actions > *").all()]
    assert len({round(b["height"]) for b in buttons}) == 1, buttons  # both buttons one height


# --- Page heads (owner, 2026-11-30): the drawing is as tall as the title's capitals, its top on theirs ---

ART = """() => { const s = document.querySelector('.hub-ws-fig svg, .argus-head-icon svg');
  const r = [...s.querySelectorAll('path')].filter((p) => !/ws-(accent|lit)/.test(p.getAttribute('class') || '')).map((p) => p.getBoundingClientRect()); // the lit part pops out of place while a workspace waits or runs
  const l = Math.min(...r.map((x) => x.left)), t = Math.min(...r.map((x) => x.top));
  return { x: l, y: t, w: Math.max(...r.map((x) => x.right)) - l, h: Math.max(...r.map((x) => x.bottom)) - t }; }"""
CAP = "e => { const fs = parseFloat(getComputedStyle(e).fontSize); return { cap: fs * 0.72, top: fs * 0.1 }; }"


@pytest.mark.parametrize("ws", WORKSPACES)
def test_workspace_drawing_matches_the_titles_capitals(page, ws):  # noqa: F811
    _open(page, f"/#/{ws}", 1440, 900)
    h1 = page.locator(".page > h1")
    box, cap = h1.bounding_box(), h1.evaluate(CAP)
    art = page.evaluate(ART)
    assert abs(art["h"] - cap["cap"]) <= 3, (ws, art, cap)  # visible height = the capitals' height
    assert abs(art["y"] - (box["y"] + cap["top"])) <= 3, (ws, art, box, cap)  # its top on the capitals' top
    col = page.locator(".page.hub-ws").bounding_box()
    assert abs(box["x"] - (col["x"] + 96 + 24)) <= 1, (ws, box, col)  # one fixed 96px column: every title starts at the same x
    assert col["x"] - 1 <= art["x"] and art["x"] + art["w"] <= col["x"] + 96 + 1, (ws, art, col)  # the drawing stays in its column


def test_argus_start_head_is_aligned(page):  # noqa: F811
    _open(page, "/#/argus", 1440, 900)
    h1 = page.locator(".argus-head h1")
    box, cap = h1.bounding_box(), h1.evaluate(CAP)
    art = page.evaluate(ART)
    icon = page.locator(".argus-head-icon").bounding_box()
    page_box = page.locator(".argus-start").bounding_box()
    assert abs(art["h"] - cap["cap"]) <= 3 and abs(art["y"] - (box["y"] + cap["top"])) <= 3, (art, box, cap)
    assert abs(icon["x"] - page_box["x"] - 32) <= 1 or abs(icon["x"] - page_box["x"]) <= 1, (icon, page_box)  # on the content edge
    assert abs(box["x"] - (icon["x"] + icon["width"] + 24)) <= 1, (icon, box)  # 24px of air before the title
    for sub in page.locator(".argus-head + .help-text, .argus-head + .help-text + .help-text").all():
        assert abs(sub.bounding_box()["x"] - box["x"]) <= 1, (sub.bounding_box(), box)  # subtitle and "How it works" under the title
    a, b = [x.bounding_box() for x in page.locator(".argus-head-actions > *").all()]
    assert a["height"] == b["height"] == 40, (a, b)
    assert abs((a["y"] + a["height"] / 2) - (b["y"] + b["height"] / 2)) <= 1, (a, b)  # one line
    assert abs(b["x"] - (a["x"] + a["width"]) - 12) <= 1, (a, b)  # 12px apart


def test_argus_start_ask_panel_starts_at_the_step_boxes_and_fits_the_screen(page):  # noqa: F811
    _open(page, "/#/argus", 1440, 900)
    ask = page.get_by_role("complementary", name="Ask ARP").bounding_box()
    tiles = page.locator(".argus-tile").first.bounding_box()
    assert abs(ask["y"] - tiles["y"]) <= 1, (ask, tiles)
    field = page.get_by_role("complementary", name="Ask ARP").get_by_role("textbox").bounding_box()
    assert field["y"] + field["height"] <= 900, field


def test_argus_start_runs_table_takes_the_whole_column(page):  # noqa: F811
    _open(page, "/#/argus", 1440, 900)
    table = page.locator(".argus-start table[aria-label='Runs']").bounding_box()
    section = page.locator(".argus-tiles").bounding_box()
    assert abs(table["width"] - section["width"]) <= 1, (table, section)


def test_argus_start_head_stacks_the_buttons_on_a_phone(page):  # noqa: F811
    _open(page, "/#/argus", 390, 844)
    head = page.locator(".argus-head").bounding_box()
    a, b = [x.bounding_box() for x in page.locator(".argus-head-actions > *").all()]
    assert abs(a["width"] - head["width"]) <= 1 and abs(b["width"] - head["width"]) <= 1, (a, b, head)  # full width
    assert b["y"] >= a["y"] + a["height"] - 1, (a, b)  # one under the other


def test_argus_start_phone_drawing_keeps_the_capitals_height_and_the_sentence_is_whole(page):  # noqa: F811
    _open(page, "/#/argus", 390, 844)
    h1 = page.locator(".argus-head h1")
    cap = h1.evaluate(CAP)
    art = page.evaluate(ART)
    assert abs(art["h"] - cap["cap"]) <= 3, (art, cap)
    sentence = page.locator(".argus-tiles-help")
    assert sentence.evaluate("e => e.scrollWidth <= e.clientWidth + 1"), "the sentence above the step boxes is cut off"
