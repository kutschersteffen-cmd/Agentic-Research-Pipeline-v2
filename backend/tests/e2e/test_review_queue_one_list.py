"""Data rule 2, review lists (AC-53, AC-54), after research-workbench slice 2: a found document sits in the Inbox, a conflict and a
value in the run's Argus Review, and the keyboard steps through the Inbox (Tape Reader is its J / K keys).

The runs are seeded straight into the stack's store (no model call), so this runs on CI's key-less stack."""

import os
from uuid import uuid4

import pytest

from arp.config import Settings
from arp.db.runs import RunStore
from arp.schemas.common import JobStatus, RunManifest

URL = os.environ.get("ARP_E2E_URL")
DSN = os.environ.get("ARP_POSTGRES_DSN", "postgresql+psycopg://arp:arp@localhost:5432/arp_test")  # e2e_stack.sh's default
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(15_000)
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def _field(value):
    return {"field_id": "capex", "field_name": "Green capex", "value": value, "citations": [], "confidence": 0.5,
            "grounded": True, "conflicting_sources": False, "value_state": "found", "route": "review",
            "period_end": "2025-12-31"}


@pytest.fixture
def three_kinds():
    """One open item of each kind, each in its own run; returns {kind label: run id}."""
    store = RunStore(DSN, Settings().runs_dir)
    tag = uuid4().hex[:8]
    runs = {"Conflict": f"extraction_e2eq{tag}", "Value": f"extraction_e2ev{tag}", "Found document": f"discovery_e2e{tag}"}
    for label, run_id in runs.items():
        run_type = "discovery" if label == "Found document" else "extraction"
        store.save_manifest(RunManifest(run_id=run_id, run_type=run_type, status=JobStatus.COMPLETED, company_count=1,
                                        completed_count=1, params={"schema_name": "Green capex", "schema_version": "sch_g:v1"}))
    issuer = f"q{tag}"
    key = f"{issuer}:capex:2025-12-31"
    base = {"item_key": key, "company_id": f"acme{tag}", "issuer_key": issuer, "field_id": "capex", "period_end": "2025-12-31"}
    store.append_review_item(runs["Conflict"], {**base, "field": _field(14), "kind": "conflict", "new_value": 14,
                                                "accepted": {"value": 12, "fact_id": 1, "status": "approved"}})
    store.append_review_item(runs["Value"], {**base, "field": _field(11)})
    sha = uuid4().hex
    store.append_review_item(runs["Found document"], {
        "item_key": f"discovered:acme{tag}:{sha}", "company_id": f"acme{tag}", "name": "Acme", "url": f"https://example.com/{tag}.pdf",
        "doc_type": "annual", "local_path": None, "sha256": sha, "company_match": "absent", "page_count": 3,
        "reporting_year": 2025, "reason_codes": ["company_not_found"]})
    return runs


# What the Field column of each seeded Argus Review item reads.
FIELD = {"Conflict": "Data-point extraction · Conflict", "Value": "Green capex"}


def _rows(page, label):
    return page.locator("tr.rv-row", has_text=FIELD[label])


def test_the_inbox_lists_a_found_document_and_argus_review_a_conflict_and_a_value(page, three_kinds):  # AC-53
    page.goto(f"{URL}/#/review/discovery/{three_kinds['Found document']}")  # a discovery run has no Argus Review: its items are in the Inbox
    page.wait_for_url("**/#/inbox")
    page.locator("table.inbox-table tbody tr", has_text="Reports ARP found").first.wait_for()
    for label in ("Conflict", "Value"):
        page.goto(f"{URL}/#/review/extraction/{three_kinds[label]}")
        page.wait_for_url(f"**/#/argus/review/{three_kinds[label]}")
        _rows(page, label).first.wait_for()
        assert page.locator("tr.rv-row").count() == 1, label
    assert page.console_errors == []


def test_tape_reader_is_the_inbox_and_j_k_step_through_its_rows(page, three_kinds):  # AC-54
    page.goto(f"{URL}/#/tape")
    page.wait_for_url("**/#/inbox")
    rows = page.locator("table.inbox-table tbody tr")
    rows.first.wait_for()
    assert rows.filter(has_text="Reports ARP found").count() >= 1
    assert page.locator("tr[aria-selected=true]").count() == 0  # nothing is chosen on open
    for _ in range(rows.count()):
        page.keyboard.press("j")
        page.locator("tr[aria-selected=true]").wait_for()  # the row follows the address a moment later
        assert page.locator("tr[aria-selected=true]").count() == 1
    page.keyboard.press("k")  # K steps back: still on a row
    page.locator("tr[aria-selected=true]").wait_for()
    assert page.locator("tr[aria-selected=true]").count() == 1
    assert page.console_errors == []
