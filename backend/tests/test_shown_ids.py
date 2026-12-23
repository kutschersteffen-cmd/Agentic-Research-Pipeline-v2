"""The stored ids hold a word the app never shows (Steffen, 2026-12-22): what an agent read returns and takes."""
import asyncio
from types import SimpleNamespace

import pytest

from arp.agent import router, sandbox
from arp.agent.read_args import resolve_read_args
from arp.core.auth import Principal
from arp.db.strata_dataset import shown_ids, shown_json, stored_ids
from arp.domains.transition import ratings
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


def test_a_refused_read_names_the_metric_by_the_id_it_was_shown(monkeypatch):
    def refuse(args, _principal):
        raise qe.UnknownMetricError(f"unknown field or metric: {args.field_ids[0]}")

    req = qe.QueryFactsRequest(field_ids=["prov:jrc:nonsense"])
    monkeypatch.setitem(sandbox.PRIMITIVES, "query_facts", refuse)
    with pytest.raises(sandbox.CapabilityRefused, match="^unknown field or metric: prov:jrc:nonsense$"):
        asyncio.run(sandbox.call_capability("query_facts", req, WHO))

    cap = SimpleNamespace(id="query_facts", input_model=qe.QueryFactsRequest, handler=refuse, effect="read")
    monkeypatch.setattr(router, "catalog", lambda: [cap])
    monkeypatch.setattr(router, "_is_read", lambda _cap: True)
    monkeypatch.setattr(router, "similar_metrics_suffix", lambda _error: "")
    monkeypatch.setattr("arp.agent.read_args._registered_metrics", list)
    routing = SimpleNamespace(capability="query_facts", args={"field_ids": ["prov:jrc:nonsense"]})
    assert router.run_read(routing, {}, "accepted", WHO)["error"] == "unknown field or metric: prov:jrc:nonsense"


def test_the_rating_csv_names_its_metric_columns_by_the_shown_id(monkeypatch):
    sid = "prov:strata_jrc:revenue"
    row = dict.fromkeys(["company", "issuer_ref", "score", "letter", "calc_letter", "coverage_pct", "provisional"], 1)
    monkeypatch.setattr(ratings, "_stored", lambda *_a: (None, {"status": "draft"}))
    monkeypatch.setattr(ratings, "metrics_of", lambda _d: [SimpleNamespace(field_id=sid)])
    monkeypatch.setattr(ratings, "_envelope", lambda *_a, **_k: {
        "version": 1, "status": "draft", "companies": [{**row, "indicators": {sid: {"value": 5, "points": 2}}}]})
    head, line = ratings.results_csv("r", 1).splitlines()
    assert head.endswith("rating_status,prov:jrc:revenue,prov:jrc:revenue_points") and line.endswith("draft,5,2")
