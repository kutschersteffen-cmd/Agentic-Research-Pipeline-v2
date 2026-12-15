"""Argus step 2 Documents (#/argus/<flow_id>/2) against the running app."""

import os
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from arp.config import Settings
from tests.e2e import PANEL_CLOSED
from tests.pdf_fixtures import FILLER, make_pdf

URL = os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")  # the stack's API (e2e_stack.sh)
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

# Name-only companies with a per-run tag: their folders are new, so files other tests left behind never show.
TAG = uuid4().hex[:6]
APPLE, MSFT, SAP = f"Applewood {TAG}", f"Microsail {TAG}", f"Sapling {TAG}"
CSV = f"name\n{APPLE}\n{MSFT}\n{SAP}\n"


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.add_init_script(PANEL_CLOSED)
        page.set_default_timeout(15_000)
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def test_step_2_checks_an_upload_and_keeps_it_across_a_reload(page, tmp_path):
    flow_id = page.request.post(f"{API}/api/argus/flows").json()["flow_id"]
    page.goto(f"{URL}/#/argus/{flow_id}/1")
    csv = tmp_path / "u.csv"
    csv.write_text(CSV)
    page.get_by_label("Upload a list").set_input_files(str(csv))
    page.get_by_role("table", name="Companies").get_by_text(SAP).wait_for()
    # the documents sit under the companies on step 1 (spec research-workbench, slice 5): no step of their own
    page.locator("#argus-reporting-year").fill("2025")
    page.locator("#argus-reporting-year").blur()
    page.get_by_label(APPLE, exact=True).wait_for()  # a company without a usable file offers its upload
    good = make_pdf(tmp_path / "apple-2025.pdf", [f"{APPLE} Annual Report 2025", FILLER], n_pages=2)
    bad = make_pdf(tmp_path / "apple-other.pdf", [f"{MSFT} Annual Report 2025", FILLER], n_pages=2)
    files = page.get_by_role("list", name="Documents by company")
    # the file that fails its check first: Applewood still has no usable file, so its upload stays; the good one then replaces the need
    for path in (bad, good):
        page.get_by_label(APPLE, exact=True).set_input_files(str(path))
        files.get_by_text(path.name).wait_for()
    assert f"✓ {APPLE}, 2025" in files.locator("li.docs-file", has_text="apple-2025.pdf").inner_text()
    other = files.locator("li.docs-file", has_text="apple-other.pdf")
    assert "Company not found in document" in other.inner_text() and other.locator(".await-text").count() == 1
    page.get_by_role("button", name="Keep all that pass").click()
    page.get_by_text("Continue with 1 file for 1 company").wait_for()  # the strip says what moves on; the head button is enabled
    expect(page.get_by_role("button", name="Continue to profile")).to_be_enabled()
    expect(files.locator("li.docs-file", has_text="apple-2025.pdf").get_by_role("checkbox", name="Keep")).to_be_checked()
    page.get_by_role("button", name="apple-2025.pdf").hover()
    page.get_by_role("img", name="First page of apple-2025.pdf").wait_for()
    page.get_by_role("button", name="apple-2025.pdf").click()
    page.locator(".source-panel").wait_for()
    page.reload()
    page.get_by_text("Continue with 1 file for 1 company").wait_for()
    assert page.locator('[role="tablist"]').count() == 0
    bar = page.locator("aside.wb-list ol.dot-stepper > li")
    assert bar.nth(0).get_attribute("aria-current") == "step" and bar.nth(0).inner_text() == "Companies and documents"
    assert page.console_errors == []
