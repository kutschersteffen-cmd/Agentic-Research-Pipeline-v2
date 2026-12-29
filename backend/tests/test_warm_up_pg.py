"""What the API makes right after its start (arp/api/warm_up.py)."""

from arp.api import warm_up
from arp.core.auth import Principal
from arp.db import runs
from arp.job_runtime import history
from arp.review.items import list_open_items
from arp.schemas.common import RunManifest


def test_the_first_reader_of_the_review_queue_finds_its_rows(run_store, monkeypatch):
    run_store.save_manifest(RunManifest(run_id="extraction_1", run_type="extraction"))
    run_store.append_review_item("extraction_1", {"item_key": "k", "field_id": "f", "field": {"field_id": "f", "value": 1}})
    read = []
    monkeypatch.setattr(history.RunHistory, "_add_run", lambda _self, _store, run_id: read.append(run_id))
    monkeypatch.setattr(warm_up, "get_run_store", lambda: run_store)
    warm_up._review_queue()
    assert read == ["extraction_1"]

    monkeypatch.setattr(runs, "union_all", None)  # reading the rows again would fail
    items = list_open_items(run_store, Principal(user_id="a", name="A", role="approver"))
    assert [i.item_key for i in items] == ["k"]
    assert history.last_decided_before(run_store, "", "k") is None and read == ["extraction_1"]
