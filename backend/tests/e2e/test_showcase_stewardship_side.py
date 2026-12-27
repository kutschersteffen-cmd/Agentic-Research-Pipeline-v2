"""showcase-stewardship-fixes PR B, the "unit (browser)" rows: the running app with the named API routes stubbed."""

import os

import pytest

from arp.config import Settings

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

ANA = {"user_id": "u_ana", "name": "Ana", "role": "approver"}


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(10_000)
        page.route("**/api/me", lambda r: r.fulfill(json=ANA))
        page.add_init_script("localStorage.setItem('arp.reviewer', 'Ana')")  # the voting reviewer is typed per device
        yield page
        browser.close()


# --- Review Queue: four-eyes (AC-144) ---


def test_outreach_draft_by_the_signed_in_author_says_a_second_person_is_needed(page):  # AC-144; the draft is decided in the Review Queue since new-screens slice 9
    item = {"kind": "outreach_draft", "ref": "dr1", "title": "Dear board", "company": "Acme", "category_label": None, "authors": ["u_ana"],
            "staged_by": "u_ana", "staged_at": "2026-11-12T00:00:00+00:00", "mandate_id": None, "engagement_id": None}
    page.route("**/api/stewardship/review-queue", lambda r: r.fulfill(json={"items": [item], "ballots": 0, "to_decide": 0}))
    page.goto(f"{URL}/#/stewardship/review")
    page.get_by_text("Needs an approver other than u_ana").first.wait_for()
    buttons = page.get_by_role("button", name="Approve")
    assert buttons.count() == 0 or all(buttons.nth(i).is_disabled() for i in range(buttons.count()))


# --- RFP four-eyes (AC-145) ---


def test_rfp_answer_edited_last_by_the_approver_says_a_second_person_is_needed(page):  # AC-145
    question = {"id": 7, "location": "Q1", "answer_location": "B2", "question": "Do you vote?", "answer": "Yes",
                "status": "draft", "flags": [], "assignee": None, "last_editor": "u_ana", "sources": []}
    project = {"id": 1, "investor": "Nordic Pension Fund", "due_date": None, "filename": "rfp_in.xlsx", "run_status": "done",
               "not_located": 0, "question_count": 1, "approved_count": 0, "questions": [question]}
    page.route("**/api/rfp/projects/1", lambda r: r.fulfill(json=project))
    page.goto(f"{URL}/#/agent?mode=rfp&project=1")
    page.get_by_role("button", name="Do you vote?").click()  # its answer stands below the questions
    page.get_by_text("A second person is needed: you edited this answer last, and another approver must approve it.").wait_for()
    assert page.get_by_role("button", name="Approve", exact=True).count() == 0
