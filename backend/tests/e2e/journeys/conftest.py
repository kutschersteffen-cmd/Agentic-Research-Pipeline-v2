"""Fixtures of the journey tests: a real browser per journey and width, signed in as approver 1 (Marine theme)."""

import pytest

from arp.config import Settings
from tests.e2e.journeys.harness import TOKEN, URL, Walker


@pytest.fixture(params=[1440, 390], ids=["w1440", "w390"])
def width(request):
    return request.param


@pytest.fixture
def walk(width):
    """`walk("name")` -> a Walker on a fresh page of this width; the test ends with `w.finish()`."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)

        def make(name: str, token: str = TOKEN) -> Walker:
            ctx = browser.new_context(viewport={"width": width, "height": 844 if width == 390 else 900}, accept_downloads=True)
            ctx.add_init_script(f"localStorage.setItem('arp.token', '{token}')")
            page = ctx.new_page()
            page.set_default_timeout(10_000)
            return Walker(page, name, width)

        yield make
        browser.close()


# Without a stack the journeys are not collected at all (the backend shards run this folder too).
collect_ignore_glob = [] if URL else ["test_*.py"]


def pytest_collection_modifyitems(items):
    for item in items:
        if item.fspath.dirname.endswith("journeys"):
            item.add_marker(pytest.mark.journey)
