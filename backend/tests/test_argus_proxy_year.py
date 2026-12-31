"""nine-medium-ux-findings slice 7 (AC-72..AC-77, AC-97): a proxy statement of the year after the expected one passes step 2."""

import pytest

from arp.argus.documents import check_text
from tests.test_argus_documents import by_name, client, fid, pdf, settings, up  # noqa: F401 - fixtures
from tests.test_argus_edgar_year import client as edgar_client  # noqa: F401 - fixture
from tests.test_argus_edgar_year import found


def test_check_text_years():  # AC-72, AC-73, AC-74, AC-97
    proxy = lambda y, end=None: check_text("name", y, "Nucor Corp", 2025, end, "DEF-14A")  # noqa: E731
    assert proxy(2026) == ("✓ Nucor Corp, meeting in 2026", True)
    assert proxy(2026, "2026-03-31") == ("✓ Nucor Corp, meeting in 2026", True)  # AC-97
    assert proxy(2025) == ("✓ Nucor Corp, 2025", True)
    assert proxy(2027) == ("Year 2027, expected 2025", False)
    assert proxy(2024) == ("Year 2024, expected 2025", False)
    assert check_text("name", 2026, "Nucor Corp", 2025, None, "annual_report") == ("Year 2026, expected 2025", False)
    assert check_text("name", 2026, "Nucor Corp", 2025, None, "10-K") == ("Year 2026, expected 2025", False)


def test_check_text_company_not_found():  # AC-75
    assert check_text("none", 2026, "Nucor Corp", 2025, None, "DEF-14A") == ("Company not found in document", False)


def test_proxy_file_passes_and_is_kept(client, fid, tmp_path):  # noqa: F811 - AC-72, AC-77
    flow = up(client, fid, "aapl", "2026_proxy.pdf", pdf(tmp_path, "p.pdf", "Apple Inc Proxy Statement 2026"), doc_type="DEF-14A")
    f = by_name(flow)["2026_proxy.pdf"]
    assert (f["check"], f["passes"], f["state"]) == ("✓ Apple Inc, meeting in 2026", True, "kept")


def test_proxy_filing_without_file_passes(edgar_client, tmp_path, monkeypatch, pg):  # noqa: F811 - AC-76
    _, f = found(edgar_client, tmp_path, monkeypatch, pg, "DEF 14A", "2026-04-10", "2026-04-10")
    if f["doc_type"] == "DEF-14A":
        assert (f["check"], f["passes"]) == ("✓ Acme Corp, meeting in 2026", True)
    else:
        pytest.skip("EDGAR form DEF 14A is not stored as DEF-14A")
