"""Research Desk (spec 2026-12-22-research-desk-company-table, slice 2) against the running app, with every `/api/desk/**`
request answered by Playwright routing: a suggestion becomes one row per company, a row opens its passage in the right
panel and its report in the page, a name two companies share is asked back, and the ask box never moves."""

import json
import os

import pytest

from arp.config import Settings
from tests.e2e import PANEL_CLOSED

URL = os.environ.get("ARP_E2E_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

T0 = "2026-12-22T10:00:00Z"
QUOTE = "RWE will end coal-fired generation in 2030."
SOURCE = {"n": 1, "kind": "report", "company_id": "RWE", "company_name": "RWE AG", "doc_type": "annual_report", "filename": "rwe.pdf",
          "text": f"Before. {QUOTE} After.", "page": 25, "scores": {}, "used": True}


def row(company_id, name, **over):
    return {"company_id": company_id, "company_name": name, "upload_id": None, "status": "answered", "error": None,
            "answer": f"{name} stops in 2030.", "to_check": False, "source": 1, "page": 25, "sentences": [1], **over}


ROWS = [row("RWE", "RWE AG"), row("BASF", "BASF SE", status="not_found", answer=None, source=None, page=None, sentences=[]),
        row("SIE", "Siemens AG", status="no_report", answer=None, source=None, page=None, sentences=[])]
SENTENCE = {"n": 1, "text": "RWE AG stops in 2030, two years early.", "status": "found", "calculation": None,
            "citations": [{"source": 1, "quote": QUOTE, "grounded": True, "page": 25}]}


def turn(**over):
    return {"id": 1, "chat_id": 7, "question": "Coal exit?", "mode": "quick", "status": "done", "error": None, "created_at": T0,
            "finished_at": T0, "stages": [], "sources": [SOURCE],
            "answer": {"sentences": [SENTENCE], "calculations": [], "check": {"found": 1, "calculated": 0, "to_check": 0},
                       "companies": ROWS}, **over}


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(PANEL_CLOSED)
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def fulfil(page, pattern, body, status=200):
    page.route(pattern, lambda route: route.fulfill(status=status, content_type="application/json", body=json.dumps(body)))


def serve_chat(page, t):
    fulfil(page, "**/api/desk/chats/7", {
        "id": 7, "title": "Coal exit?", "created_at": T0, "scope": [{"kind": "company", "ref": r["company_id"], "label": r["company_name"]} for r in ROWS],
        "turns": [{"id": 1, "question": t["question"], "mode": "quick", "status": t["status"], "created_at": T0}]})
    fulfil(page, "**/api/desk/turns/1", t)


def ask_box(page):
    return page.get_by_label("Question", exact=True).bounding_box()


def test_a_question_becomes_one_row_per_company(page):  # AC-12
    sent = []

    def answer(route):
        sent.append((route.request.method, route.request.url.split("/api/desk/")[1], route.request.post_data_json))
        path = sent[-1][1]
        body = ({"turn_id": 1} if path.endswith("/turns") else {"scope": []} if path.endswith("/scope")
                else {"id": 7, "title": "New chat", "created_at": T0})
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route("**/api/desk/chats", answer)
    page.route("**/api/desk/chats/7/*", answer)
    fulfil(page, "**/api/desk/question-scope", {"named": True, "companies": [{"company_id": r["company_id"], "name": r["company_name"]} for r in ROWS],
                                                "ambiguous": [], "total": 3})
    serve_chat(page, turn())
    page.goto(f"{URL}/#/argus/desk")
    page.get_by_role("heading", name="Research Desk", exact=True).wait_for()
    before = ask_box(page)
    page.get_by_role("button", name="By which year do RWE").click()
    page.get_by_role("button", name="Ask", exact=True).click()
    page.wait_for_url("**/#/argus/desk/7")
    page.get_by_text("1 of 3 with an answer").wait_for()
    assert ask_box(page) == before
    assert [s[:2] for s in sent] == [("POST", "chats"), ("PUT", "chats/7/scope"), ("POST", "chats/7/turns")]
    assert sent[1][2] == {"items": [{"kind": "company", "ref": r["company_id"]} for r in ROWS]}
    table = page.get_by_role("table", name="Answers")
    assert table.locator("tbody tr").count() == 3
    assert table.get_by_text("p. 25", exact=True).is_visible() and table.get_by_text("Not found in its reports").is_visible()
    assert table.get_by_role("button", name="Upload a report").is_visible()


def test_a_row_opens_its_passage_and_its_report(page):  # AC-13
    serve_chat(page, turn())
    page.goto(f"{URL}/#/argus/desk/7")
    page.get_by_role("button", name="RWE AG", exact=True).click()
    panel = page.locator("aside.ctx-panel")
    panel.get_by_text(SENTENCE["text"]).wait_for()
    assert panel.get_by_text("rwe.pdf, page 25").is_visible()
    assert panel.locator("mark").text_content() == QUOTE
    panel.get_by_role("button", name="Open the report").click()
    assert page.get_by_label("Page viewer").get_by_text("p. 25").is_visible()
    page.get_by_role("button", name="Back to the answer").click()
    assert page.get_by_role("table", name="Answers").is_visible()


def test_a_shared_name_is_asked_back_and_new_question_clears_it(page):  # AC-14
    two = [{"company_id": "A", "name": "Siemens AG"}, {"company_id": "B", "name": "Siemens Ltd"}]
    fulfil(page, "**/api/desk/question-scope", {"named": True, "companies": [], "ambiguous": [{"term": "Siemens", "companies": two}], "total": 0})
    page.goto(f"{URL}/#/argus/desk")
    page.get_by_label("Question", exact=True).fill("Siemens coal exit?")
    page.get_by_role("button", name="Ask", exact=True).click()
    page.get_by_text("“Siemens” can mean two companies. Which one?").wait_for()
    assert page.get_by_role("button", name="Siemens Ltd").is_visible()
    page.get_by_role("link", name="New question").click()
    assert page.get_by_text("Which one?").count() == 0


def test_failed_question_and_missing_question(page):  # AC-15
    serve_chat(page, turn(status="failed", answer=None, error="429 RESOURCE_EXHAUSTED"))
    page.goto(f"{URL}/#/argus/desk/7")
    page.get_by_text("The language model has reached its spending limit. Your question is kept, ask again later.").wait_for()
    assert page.get_by_label("Question", exact=True).input_value() == "Coal exit?"
    fulfil(page, "**/api/desk/chats/9", {"detail": "Chat not found"}, status=404)
    page.goto(f"{URL}/#/argus/desk/9")
    page.get_by_text("This question was not found.").wait_for()
