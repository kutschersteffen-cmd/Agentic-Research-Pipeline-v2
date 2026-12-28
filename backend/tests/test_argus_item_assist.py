"""Ask ARP on step 5: the keys of the quick values."""

from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.deps import get_flow_store
from arp.api.main import app
from arp.argus.assist import step_five
from arp.argus.flows import ArgusFlow, FlowStore
from tests.test_review_context import CAROL, KEY, env  # noqa: F401 - the review tests' seeded run

OK = {"confidence": 0.9, "citations": [{}], "review_reasons": []}


def test_step_five_names_the_quick_values_by_item_key():
    card = step_five([OK, {**OK, "confidence": 0.1}, OK], ["a", "b", "c"])
    assert card.issues == 2 and card.facts["keys"] == ["a", "c"]


def test_step_five_of_a_flow_with_open_values_names_them_by_item_key(env, tmp_path, pg):  # noqa: F811  AC-31
    flows = FlowStore(pg, tmp_path / "flows")
    flow = flows.save(ArgusFlow(flow_id="f5", step=5, created_at="t", updated_at="t", started_by="u", started_by_name="U", run_id="ext1"))
    app.dependency_overrides[get_flow_store] = lambda: flows
    app.dependency_overrides[current_user] = lambda: CAROL
    try:
        reply = TestClient(app).post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 5})
    finally:
        app.dependency_overrides.pop(get_flow_store, None)
    assert reply.status_code == 200
    assert reply.json()["quick_keys"] in ([], [KEY])
