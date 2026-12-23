"""A new data state against the one in use (spec `data-hub`, decision 21)."""

from __future__ import annotations

import pytest

from tests.data_hub_helpers import FUND, NEW, OLD, SAP, SIEMENS, data_hub, holdings_file


@pytest.fixture
def hub(pg):
    with data_hub(pg) as hub:
        yield hub


def test_a_new_state_is_compared_with_what_is_in_use(hub):
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 60.05), (FUND, "Money fund", 39.95)], P2=[(SIEMENS, "Siemens", 70), (SAP, "SAP", 30)]))
    path = f"/states/{hub.state()['new']['state_id']}"
    compared = hub.get(f"{path}/compare")
    assert compared["position_counts"] == {"new": 1, "sold": 1, "changed": 2}
    assert compared["companies"] == {"before": 2, "now": 2} and compared["positions"] == {"before": 4, "now": 4}
    assert compared["portfolios"][0] == {"id": "P1", "name": "P1", "as_of_before": OLD, "as_of": NEW, "value_before": 100_000, "value": 100_000, "change_pct": 0}
    assert [c["text"] for c in compared["checks"] if not c["ok"]] == ["Every security has a company", "Every company has ESG data"]
    rows = hub.get(f"{path}/positions", portfolio="P1")
    assert [(r["company"], r["kind"]) for r in rows["rows"]] == [("SAP", "sold"), ("Money fund", "new")]  # Siemens moved by 0.05 points only
    assert hub.get(f"{path}/positions", kind="changed", q="sap")["total"] == 1
    assert hub.client.get(f"/api/data-hub{path}/positions.csv?kind=sold").text.splitlines()[1] == "SAP,P1,40.0,,sold"
    shown = hub.get(f"{path}/preview/P2")
    assert (shown["as_of"], shown["positions"], shown["largest"][0]) == (NEW, 2, {"company": "Siemens", "weight_pct": 70, "value_eur": 70_000})
    assert hub.client.get(f"/api/data-hub{path}/preview/P9").status_code == 404
