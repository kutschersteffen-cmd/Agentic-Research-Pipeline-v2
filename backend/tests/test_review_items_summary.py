"""H12 B5-07: the Inbox badge and /api/waiting count open review items from a slim read (no payloads, no result fields),
and the slim read agrees with the full one item for item."""

from __future__ import annotations

from collections import Counter

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.main import app
from arp.checks.prior_period import RestatementCandidate
from arp.db.runs import RunStore
from arp.job_runtime.review_queue import append_decision
from arp.review.items import list_open_items, open_item_summary
from arp.review.waiting import waiting_counts
from arp.schemas.common import RunManifest
from arp.schemas.review import ReviewDecision

ALICE = Principal(user_id="u_alice", name="Alice", role="analyst")
BIG = "x" * 20_000


@pytest.fixture
def seeded(tmp_path, pg):
    rs = RunStore(pg, tmp_path / "runs")
    for run_id, run_type in [("ext1", "extraction"), ("ext2", "extraction"), ("idn1", "identity"), ("thm1", "theme"), ("vot1", "voting")]:
        rs.save_manifest(RunManifest(run_id=run_id, run_type=run_type))
    rs.append_review_item("ext1", {"item_key": "ISS1:f1:2024", "company_id": "C1", "field_id": "f1", "field": {"field_id": "f1", "note": BIG}})
    rs.append_review_item("ext1", {"item_key": "ISS1:f2:2024", "company_id": "C1", "field_id": "f2", "field": {"field_id": "f2"}})
    rs.append_review_item("ext1", {"item_key": "ISS1:f3:2024", "kind": "conflict", "accepted": {"value": 1}, "company_id": "C1", "field_id": "f3"})
    rs.append_review_item("ext1", {"item_key": "C2", "company_id": "C2", "name": "Beta", "rationale": "Identity failed"})  # no field: OTHER
    rs.append_result("ext1", {"company_id": "C1", "name": "Acme", "issuer_key": "ISS1", "fields": [{"field_id": "f1", "blob": BIG}],
                              "held_documents": [{"doc_id": "d1", "title": "T", "covered_entity": "E", "match_status": "mismatch"}]})
    rs.append_restatement("ext1", RestatementCandidate(
        candidate_id="rst_1", item_key="ISS1:f1:2023", issuer_key="ISS1", field_id="f1", period_end="2023-12-31",
        previous_value=9, previous_run_id="ext0", new_value=8, run_id="ext1").model_dump(mode="json"))
    rs.append_review_item("ext2", {"item_key": "ISS9:f1:2024", "company_id": "C9", "field_id": "f1", "field": {"field_id": "f1"}})
    rs.append_review_item("idn1", {"item_key": "C1", "company_id": "C1", "name": "Acme"})
    rs.append_review_item("thm1", {"item_key": "isic:C1", "kind": "sector_code", "company_id": "C1"})
    rs.append_review_item("vot1", {"item_key": "m1"})
    # one item decided for good: the slim read must drop it as the full one does
    append_decision(rs, "ext2", ReviewDecision(item_key="ISS9:f1:2024", decision="approve", reason_code="confirmed", reviewer="Bob",
                                               user_id="u_bob", role="approver", snapshot_id="s1", step="first", second_required=False))
    return rs


def test_the_slim_read_lists_the_same_items_with_the_same_kind_and_state(seeded):
    full = list_open_items(seeded, ALICE)
    slim = list_open_items(seeded, ALICE, slim=True)
    shape = lambda items: [(i.run_id, i.item_key, i.kind, i.state, i.escalated, i.high_risk) for i in items]  # noqa: E731
    assert shape(slim) == shape(full)
    assert {i.kind.value for i in full} >= {"value", "conflict", "other", "quarantined_document", "restatement_candidate", "identity", "sector_code"}
    assert len(str([i.payload for i in slim])) < 2_000 < len(str([i.payload for i in full]))  # the 20 kB blobs stay in the database


def test_the_summary_counts_by_kind_and_names_the_runs_with_values(seeded):
    summary = open_item_summary(seeded, ALICE)
    assert summary["by_kind"] == {"value": 2, "conflict": 1, "other": 1, "quarantined_document": 1, "restatement_candidate": 1, "identity": 1, "sector_code": 1}
    assert summary["total"] == 8 and summary["value_runs"] == ["ext1"]  # ext2's only value is decided; voting is never listed
    assert summary["by_run"] == dict(Counter(i.run_id for i in list_open_items(seeded, ALICE)))  # what each run's Review page lists
    assert "ext2" not in summary["by_run"]


def test_the_summary_counts_the_values_that_wait_for_a_second_person_only_for_who_decided_them(seeded):
    assert open_item_summary(seeded, ALICE)["values_waiting"] == 0
    append_decision(seeded, "ext1", ReviewDecision(item_key="ISS1:f1:2024", decision="approve", reason_code="confirmed", reviewer="Alice",
                                                   user_id="u_alice", role="analyst", snapshot_id="s1", step="first", second_required=True))
    summary = open_item_summary(seeded, ALICE)
    assert (summary["values_waiting"], summary["by_kind"]["value"]) == (1, 2)
    listed = Counter(i.run_id for i in list_open_items(seeded, ALICE))["ext1"]
    assert summary["by_run"]["ext1"] == listed - 1  # nothing left for Alice to do there
    bob = Principal(user_id="u_bob", name="Bob", role="approver")
    assert open_item_summary(seeded, bob)["values_waiting"] == 0
    assert open_item_summary(seeded, bob)["by_run"]["ext1"] == listed


def test_the_waiting_count_is_the_summary_total(seeded):
    assert waiting_counts(seeded, ALICE).review == open_item_summary(seeded, ALICE)["total"]


def test_the_route_serves_the_summary(seeded):
    app.dependency_overrides[get_run_store] = lambda: seeded
    app.dependency_overrides[current_user] = lambda: ALICE
    try:
        body = TestClient(app).get("/api/review/items/summary").json()
    finally:
        app.dependency_overrides.pop(get_run_store, None)
    assert body["total"] == 8 and body["value_runs"] == ["ext1"]
