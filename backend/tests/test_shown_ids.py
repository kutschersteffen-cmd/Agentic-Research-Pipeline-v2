"""The stored ids hold a word the app never shows (Steffen, 2026-12-22): what an agent read returns and takes."""
import asyncio

import pytest

from arp.agent import sandbox
from arp.agent.read_args import resolve_read_args
from arp.core.auth import Principal
from arp.db.strata_dataset import shown_ids, shown_json, stored_ids
from arp.platform.semantic import query_engine as qe

WHO = Principal(user_id="u", name="u", role="analyst")


@pytest.mark.parametrize("slug", ["sec_xbrl", "esef_xbrl", "jrc"])
def test_a_provider_field_id_goes_there_and_back(slug):
    stored = f"prov:strata_{slug}:revenue"
    assert shown_ids(stored) == f"prov:{slug}:revenue"
    assert stored_ids(shown_ids(stored)) == stored_ids(stored) == stored


def test_ids_change_and_prose_does_not():
    quote = "The ore lies in deep strata; strata-title units were sold."
    assert shown_json({"rows": [{"source": "strata_jrc", "quote": quote, "value": 1.5}], "by": "strata-pilot-1"}) == {
        "rows": [{"source": "jrc", "quote": quote, "value": 1.5}], "by": "pilot-1"}


def test_a_code_run_reads_a_metric_by_the_id_it_was_shown(monkeypatch):
    asked = []

    def read(args, _principal):
        asked.append(args.field_ids)
        return qe.SearchMetricsResponse(metrics=[])

    monkeypatch.setitem(sandbox.PRIMITIVES, "query_facts", read)
    asyncio.run(sandbox.call_capability("query_facts", qe.QueryFactsRequest(field_ids=["prov:jrc:revenue"]), WHO))
    assert asked == [["prov:strata_jrc:revenue"]]


def test_a_routed_read_takes_the_id_it_was_shown(monkeypatch):
    monkeypatch.setattr("arp.agent.read_args._registered_metrics", list)
    assert resolve_read_args("query_facts", {"field_ids": ["prov:jrc:revenue"]}, WHO)["field_ids"] == [
        "prov:strata_jrc:revenue"]
