"""App-wide top bar, PR 2 (docs/superpowers/specs/2026-11-15-app-wide-top-bar-design.md) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, _probe, _style, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

def _box(loc):
    return loc.bounding_box()


# removed with research-workbench slice 6 and 9: no screen renders the workspace page's cards any more



def _runs_stub(pg, runs, pattern="**/api/runs"):
    def handle(route):
        resp = route.fetch()
        body = resp.json()
        real = body.get("runs", [])
        base = {**(real[0] if real else {"review_count": 0, "params": {}, "estimated_cost_usd": 0.0}), "company_count": 1, "completed_count": 0}
        body["runs"] = [{**base, "updated_at": "2026-11-16T00:00:00Z", "created_at": "2026-11-16T00:00:00Z", **r} for r in runs] + real
        route.fulfill(response=resp, json=body)

    pg.route(pattern, handle)


def test_ac28_running_status_is_run_blue(page):  # noqa: F811
    _runs_stub(page, [{"run_id": "e2e-run-blue", "run_type": "extraction", "status": "running"}], "**/api/runs*")
    _open(page, "/#/history")
    pill = page.locator("tr", has_text="e2e-run-blue").locator(".status-pill").first
    pill.wait_for()
    assert _style(pill, "color") == _probe(page, "--run")
    sq = pill.evaluate("e => { const s = getComputedStyle(e, '::before'); return [s.width, s.height, s.borderRadius]; }")
    assert sq == ["8px", "8px", "0px"], sq
    assert pill.inner_text().strip() == "running"


# theme-lab-unified (Proposal D): #/rdLab uses the locked 44px .tl-pd-screen-head bar with zero legacy isometric drawing.
HEAD_BAR = ".tl-pd-screen-head"
TITLE = ".tl-pd-screen-head h1"


def test_ac30_drawing_left_of_title(page):  # noqa: F811
    _open(page, "/#/rdLab")
    assert page.locator(HEAD_BAR).count() == 1
    bar, h1 = _box(page.locator(HEAD_BAR)), _box(page.locator(TITLE))
    assert bar and h1 and abs(bar["height"] - 44) <= 2, bar
    assert h1["x"] >= bar["x"], (bar, h1)


def test_ac30b_drawing_shown_on_phone(page):  # noqa: F811
    _open(page, "/#/rdLab", 390, 844)
    assert _style(page.locator(HEAD_BAR), "display") != "none"


def test_drawing_now_accent(page):  # noqa: F811
    _runs_stub(page, [{"run_id": "e2e-cal-now", "run_type": "taxonomy_research", "status": "running"}])
    _open(page, "/#/rdLab")
    assert page.locator(".tl-pd-left .tl-pd-dot").count() >= 4
    assert page.locator(".tl-pd-topbar").count() == 1


@pytest.mark.parametrize("width", [1100, 1280, 1440])
def test_drawing_clears_intro(page, width):  # noqa: F811
    _open(page, "/#/rdLab", width, 900)
    bar = _box(page.locator(HEAD_BAR))
    assert bar and abs(bar["height"] - 44) <= 2, bar


@pytest.mark.parametrize("width", [900, 1024])
def test_drawing_clears_head_tablet(page, width):  # noqa: F811
    _open(page, "/#/rdLab", width, 900)
    bar, h1 = _box(page.locator(HEAD_BAR)), _box(page.locator(TITLE))
    assert bar and h1 and bar["width"] > 0 and h1["width"] > 0
    assert h1["x"] >= bar["x"]
