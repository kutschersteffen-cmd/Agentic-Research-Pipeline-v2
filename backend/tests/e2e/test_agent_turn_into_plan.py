"""Focus around "Turn into a research plan" (spec agent-panel-code-mode, slice 12; UI review on PR #665), against the running
app with the exploration and plan routes answered by the test."""

import json

import pytest

from tests.e2e.test_ui_polish_1 import URL, _open, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

E = "11111111-1111-4111-8111-111111111111"
EXPLORATION = {
    "id": E, "question": "Which issuers lack a 2025 report?", "code": "return 1", "status": "done",
    "result": [{"issuer": f"Issuer {i}", "report_2025": False} for i in range(30)], "error": None, "tool_calls": [],
    "model": "stand-in", "cost_usd": 0.0, "created_at": "2026-11-22T10:00:00Z", "accepted_by": "alice",
    "accepted_at": "2026-11-22T10:01:00Z", "label": "accepted",
    "narrative": None, "narrative_unverified": [],
}
SCRIPT = json.dumps({"steps": [{"id": f"u{i}", "kind": "universe_build", "args": {"taxonomy_id": "t", "source": f"s{i}.csv"}}
                               for i in range(30)]}, indent=2)
PLAN = {
    "id": "plan_e2e_turn", "brief": "Fetch the missing reports", "script": SCRIPT,
    "dry_run": [{"seq": i + 1, "id": f"u{i}", "kind": "universe_build", "params": {"source": f"s{i}.csv", "taxonomy_id": "t"}, "depends_on": None}
                for i in range(30)],
    "status": "draft", "approved_by": None, "approved_at": None, "error": None, "version": 1, "previous_scripts": [],
    "created_at": "2026-11-22T10:02:00Z", "source_ask_id": None, "source_ask": None, "source_exploration_id": E,
    "source_exploration": {"question": EXPLORATION["question"]}, "budget_usd": None, "planner_cost_usd": 0.0,
    "calls": [], "spent_usd": 0.0,
}


def _focused_id(pg) -> str:
    return pg.evaluate("document.activeElement && (document.activeElement.id || document.activeElement.tagName)")


def _routes(pg, plan_reply):
    pg.route(f"**/api/agent/explorations/{E}", lambda r: r.fulfill(json=EXPLORATION))
    pg.route(f"**/api/agent/explorations/{E}/plan", plan_reply)
    pg.route(f"**/api/plans/{PLAN['id']}", lambda r: r.fulfill(json=PLAN))


def _open_box(pg):
    """The chat box takes the calculation's question, set to Research plan, for the person to read and send."""
    _open(pg, f"/#/agent/exploration/{E}")
    pg.get_by_role("button", name="Turn into a research plan").click()


def test_turn_into_a_plan_fills_the_chat_box_and_focuses_it(page):  # noqa: F811
    posts = []
    _routes(page, lambda r: (posts.append(r.request.post_data_json), r.fulfill(json=PLAN)))
    _open_box(page)
    assert _focused_id(page) == "agent-brief"
    assert page.locator("#agent-brief").input_value() == EXPLORATION["question"]
    assert page.get_by_role("button", name="Research plan", exact=True).get_attribute("aria-pressed") == "true"
    assert posts == []  # nothing is sent before the person sends it


def test_refused_draft_says_why_and_gives_the_brief_back(page):  # noqa: F811
    _routes(page, lambda r: r.fulfill(status=422, json={"detail": "line 1: bad"}))
    _open_box(page)
    page.get_by_role("button", name="Draft plan").click()
    page.get_by_role("alert").get_by_text("line 1: bad").wait_for()
    assert page.locator("#agent-brief").input_value() == EXPLORATION["question"]
    assert _focused_id(page) == "agent-brief"


def _in_view(pg, locator):
    box, scroller = locator.bounding_box(), pg.locator(".ag-conv").bounding_box()
    return box["y"] >= scroller["y"] - 1 and box["y"] + box["height"] <= scroller["y"] + scroller["height"]


def test_drafted_plan_opens_at_its_brief(page):  # noqa: F811
    _routes(page, lambda r: r.fulfill(json=PLAN))
    _open_box(page)
    page.get_by_role("button", name="Draft plan").click()
    page.wait_for_url(f"**/#/agent/{PLAN['id']}")
    brief = page.locator(".ag-conv").get_by_text(PLAN["brief"]).first
    brief.wait_for()
    page.wait_for_timeout(500)  # let the conversation settle: it must not follow the long plan down
    assert _in_view(page, brief)
    assert _focused_id(page) == "agent-brief"  # the same chat box, still in its place


def test_reloads_of_a_running_drafted_plan_leave_focus_and_scroll_alone(page):  # noqa: F811  (code review on #665)
    running = {**PLAN, "status": "running"}  # a running plan is read again every 3 s
    _routes(page, lambda r: r.fulfill(json=PLAN))
    reads = []

    def plan(route):
        reads.append(1)
        route.fulfill(json=running)

    page.route(f"**/api/plans/{PLAN['id']}", plan)
    _open_box(page)
    page.get_by_role("button", name="Draft plan").click()
    page.wait_for_url(f"**/#/agent/{PLAN['id']}")
    page.locator(".ag-conv").get_by_text(PLAN["brief"]).first.wait_for()
    page.wait_for_timeout(500)
    page.locator("#agent-brief").focus()  # the reader moves on: chat box focused, conversation scrolled to its end
    page.evaluate("const s = document.querySelector('.ag-conv'); s.scrollTop = s.scrollHeight")
    top = page.evaluate("document.querySelector('.ag-conv').scrollTop")
    assert top > 0
    before = len(reads)
    page.wait_for_timeout(3_500)
    assert len(reads) > before  # it was read again
    assert _focused_id(page) == "agent-brief"
    assert page.evaluate("document.querySelector('.ag-conv').scrollTop") == top
