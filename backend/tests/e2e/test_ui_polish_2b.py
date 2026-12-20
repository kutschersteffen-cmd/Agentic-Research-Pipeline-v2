"""UI polish 2, PR B (docs/superpowers/specs/2026-11-16-ui-polish-2-linear-design.md) against the running app."""

import pytest

from tests.e2e.test_ui_polish_2 import URL, _open, _style, page  # noqa: F401  (page is a fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


def _box(loc):
    return loc.bounding_box()


# theme-lab-unified (Proposal D): #/rdLab uses the locked 44px .tl-pd-screen-head bar across widths.
@pytest.mark.parametrize("path", ["/#/rdLab"])
def test_ac11_two_column_head(page, path):  # noqa: F811
    _open(page, path)
    bar, h1 = _box(page.locator(".tl-pd-screen-head")), _box(page.locator(".tl-pd-screen-head h1"))
    assert bar and h1 and abs(bar["height"] - 44) <= 2, (bar, h1)
    assert h1["y"] >= bar["y"], (bar, h1)


@pytest.mark.parametrize("path,width", [("/#/rdLab", 1099), ("/#/rdLab", 1440)])
def test_ac11b_stacked_below_1100_and_elsewhere(page, path, width):  # noqa: F811
    _open(page, path, width)
    bar, h1 = _box(page.locator(".tl-pd-screen-head")), _box(page.locator(".tl-pd-screen-head h1"))
    assert bar and h1 and h1["width"] > 0 and bar["height"] <= 48, (bar, h1)


# removed with research-workbench slice 6 and 9: no screen renders the workspace page's cards any more
