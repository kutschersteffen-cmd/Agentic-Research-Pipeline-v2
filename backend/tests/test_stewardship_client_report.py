from __future__ import annotations

import pytest

from arp.stewardship.client_report import client_report
from arp.stewardship.config_store import StreamStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore

pytestmark = pytest.mark.usefixtures("sample_house_universe", "pg")


def test_report_summarises_universe_and_open_engagements(tmp_path, pg):
    streams = StreamStore(tmp_path)
    eng = PostgresEngagementStore(pg)
    eng.open_issue("SYN10", "Synthetic Company 10", theme="climate_transition")
    report = client_report(streams.root, "House programme", eng.list_all())
    assert sum(s["companies"] for s in report["sectors"]) == 12
    assert len(report["engagements"]) == 1
    assert report["engagements"][0]["company"] == "Synthetic Company 10"
