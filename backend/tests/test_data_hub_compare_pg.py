"""A new data state against the one in use (spec `data-hub`, decision 21)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.db.session import transaction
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


def test_a_preview_carries_what_it_replaces(hub):
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 60), (FUND, "Money fund", 40)]))
    path = f"/states/{hub.state()['new']['state_id']}/preview"
    shown = hub.get(f"{path}/P1")
    assert [h["company"] for h in shown["largest"]] == ["Siemens", "Money fund"]
    assert (shown["before"]["as_of"], shown["before"]["value_eur"], shown["before"]["positions"]) == (OLD, 100_000, 2)
    # the sold company is there; the names and weights are those of the preview
    assert [(h["company"], h["weight_pct"]) for h in shown["before"]["largest"]] == [("Siemens", 60), ("SAP", 40)]
    assert hub.get(f"{path}/P2")["before"] is None  # stays as it is


def test_a_security_stored_under_an_older_id_is_the_same_position(hub):
    """A seeded installation names securities and companies by ids of its own."""
    with transaction(hub.dsn) as s:
        s.execute(text("""INSERT INTO securities (security_id, isin, name, asset_class, currency, company_id)
                          SELECT 'sec_sap', isin, 'SAP', 'equity', 'EUR', :company FROM securities WHERE security_id = :sap"""), {"sap": SAP, "company": str(hub.sap)})
        s.execute(text("UPDATE holdings SET security_id = 'sec_sap' WHERE security_id = :sap"), {"sap": SAP})
        s.execute(text("DELETE FROM security_resolutions WHERE security_id = :sap"), {"sap": SAP})
        s.execute(text("DELETE FROM securities WHERE security_id = :sap"), {"sap": SAP})
        s.execute(text("DELETE FROM company_identifiers WHERE company_id = :sap"), {"sap": hub.sap})
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 60), (SAP, "SAP SE", 40)], P2=[(SIEMENS, "Siemens", 70), (SAP, "SAP SE", 30)]))
    path = f"/states/{hub.state()['new']['state_id']}"
    assert hub.get(f"{path}/compare")["position_counts"] == {"new": 0, "sold": 0, "changed": 2}
    assert [(r["company"], r["kind"]) for r in hub.get(f"{path}/positions")["rows"]] == [("SAP", "changed"), ("Siemens", "changed")]
    assert hub.point("unmatched") is None  # it keeps the company it has
