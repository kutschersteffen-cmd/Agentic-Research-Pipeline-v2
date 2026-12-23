"""Tests for the Kinetic Layer: governed ActionProposal / ActionReceipt lifecycle, MNPI guardrails, RBAC, and executors."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.routers import semantic
from arp.platform.semantic import actions as act
from arp.platform.semantic import registry
from arp.platform.semantic.ontology import EntityKind


class InMemoryActionStore:
    def __init__(self, restricted_companies: set[str] | None = None) -> None:
        self._restricted = set(restricted_companies or ())
        self._rows: dict[str, act.ActionReceipt] = {}

    def is_company_restricted(self, company_id: str) -> bool:
        return company_id in self._restricted

    def create(self, req: act.ActionProposal, proposed_by: str) -> act.ActionReceipt:
        receipt = act.ActionReceipt(
            action_id=f"act_{uuid.uuid4().hex}",
            action_kind=req.action_kind,
            status=act.ActionStatus.PENDING_APPROVAL,
            target_entity_kind=req.target_entity_kind,
            target_entity_id=req.target_entity_id,
            company_id=req.company_id,
            rationale=req.rationale,
            payload=dict(req.payload),
            evidence_ids=list(req.evidence_ids),
            skill_id=req.skill_id,
            exploration_id=req.exploration_id,
            proposed_by=proposed_by,
            proposed_at=datetime.now(UTC),
        )
        self._rows[receipt.action_id] = receipt
        return receipt

    def get(self, action_id: str) -> act.ActionReceipt | None:
        return self._rows.get(action_id)

    def list_actions(self, *, status=None, company_id=None, action_kind=None, limit=50) -> list[act.ActionReceipt]:
        rows = sorted(self._rows.values(), key=lambda r: r.proposed_at, reverse=True)
        if status is not None:
            rows = [r for r in rows if r.status == status]
        if company_id is not None:
            rows = [r for r in rows if r.company_id == company_id]
        if action_kind is not None:
            rows = [r for r in rows if r.action_kind == action_kind]
        return rows[:limit]

    def decide(self, action_id: str, status: act.ActionStatus, decided_by: str, note: str | None) -> act.ActionReceipt:
        existing = self._rows[action_id]
        updated = existing.model_copy(update={
            "status": status, "decided_by": decided_by, "decided_at": datetime.now(UTC), "decision_note": note,
        })
        self._rows[action_id] = updated
        return updated

    def record_execution(self, action_id: str, status: act.ActionStatus, result, error) -> act.ActionReceipt:
        existing = self._rows[action_id]
        updated = existing.model_copy(update={
            "status": status, "execution_result": result, "execution_error": error,
        })
        self._rows[action_id] = updated
        return updated


@pytest.fixture
def action_client():
    store = InMemoryActionStore(restricted_companies={"restricted-co"})
    orig_adapters = registry._adapters
    orig_executors = dict(act.action_executors())
    act.clear_action_executors()
    registry.register_semantic_adapters(ActionStore=store)
    app = FastAPI()
    app.include_router(semantic.router)
    state = {"user": Principal(user_id="analyst_1", name="Alice", role="analyst")}
    app.dependency_overrides[current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state, store
    finally:
        registry._adapters = orig_adapters
        act.clear_action_executors()
        for kind, fn in orig_executors.items():
            act.register_action_executor(kind, fn)


def _proposal(**overrides) -> dict:
    return {
        "action_kind": act.ActionKind.PROPOSE_FACT_CORRECTION.value,
        "target_entity_kind": EntityKind.FACT.value,
        "target_entity_id": "fact_123",
        "company_id": "co_1",
        "rationale": "Unit normalized from kt to tCO2e per 2025 sustainability report p.42.",
        "payload": {"corrected_value": 125000.0, "unit": "tCO2e"},
        "evidence_ids": ["chk_doc1_10_20"],
        "skill_id": "xbrl-extraction-reconciliation",
        **overrides,
    }


def test_propose_list_get_and_independent_approval_lifecycle(action_client):
    client, state, _store = action_client

    res = client.post("/api/semantic/actions/propose", json=_proposal())
    assert res.status_code == 200
    receipt = res.json()
    assert receipt["status"] == "PENDING_APPROVAL"
    assert receipt["proposed_by"] == "analyst_1"
    aid = receipt["action_id"]

    assert [r["action_id"] for r in client.get("/api/semantic/actions?status=PENDING_APPROVAL").json()] == [aid]
    assert client.get(f"/api/semantic/actions/{aid}").json()["action_id"] == aid

    # Analyst cannot approve
    assert client.post(f"/api/semantic/actions/{aid}/approve", json={"note": "lgtm"}).status_code == 403

    # Independent approver approves (without executor -> stays APPROVED)
    state["user"] = Principal(user_id="approver_1", name="Bob", role="approver")
    approved = client.post(f"/api/semantic/actions/{aid}/approve", json={"note": "verified"}).json()
    assert (approved["status"], approved["decided_by"], approved["decision_note"]) == ("APPROVED", "approver_1", "verified")

    # Second decision conflicts (409)
    assert client.post(f"/api/semantic/actions/{aid}/reject", json={"note": "too late"}).status_code == 409


def test_post_approval_executor_records_executed_and_failed(action_client):
    client, state, _store = action_client

    # Registered executor succeeds -> EXECUTED
    act.register_action_executor(
        act.ActionKind.PROPOSE_FACT_CORRECTION,
        lambda receipt, approver: {"applied": True, "approved_by": approver.user_id, "target": receipt.target_entity_id},
    )
    aid = client.post("/api/semantic/actions/propose", json=_proposal()).json()["action_id"]
    state["user"] = Principal(user_id="approver_1", name="Bob", role="approver")
    executed = client.post(f"/api/semantic/actions/{aid}/approve", json={"note": "apply"}).json()
    assert executed["status"] == "EXECUTED"
    assert executed["execution_result"] == {"applied": True, "approved_by": "approver_1", "target": "fact_123"}
    assert executed["execution_error"] is None

    # Failing executor -> FAILED with audited execution_error
    def _boom(_receipt, _approver):
        raise RuntimeError("downstream store unavailable")

    act.register_action_executor(act.ActionKind.PROPOSE_ALERT_ACKNOWLEDGEMENT, _boom)
    state["user"] = Principal(user_id="analyst_1", name="Alice", role="analyst")
    aid2 = client.post(
        "/api/semantic/actions/propose",
        json=_proposal(action_kind=act.ActionKind.PROPOSE_ALERT_ACKNOWLEDGEMENT.value),
    ).json()["action_id"]
    state["user"] = Principal(user_id="approver_1", name="Bob", role="approver")
    failed = client.post(f"/api/semantic/actions/{aid2}/approve", json={}).json()
    assert failed["status"] == "FAILED"
    assert failed["execution_error"] == "downstream store unavailable"


def test_mnpi_restricted_company_and_viewer_and_self_approval_blocked(action_client):
    client, state, _store = action_client

    mnpi = client.post("/api/semantic/actions/propose", json=_proposal(company_id="restricted-co"))
    assert mnpi.status_code == 403 and "MNPI" in mnpi.json()["detail"]

    state["user"] = Principal(user_id="viewer_1", name="Vic", role="viewer")
    assert client.post("/api/semantic/actions/propose", json=_proposal()).status_code == 403

    state["user"] = Principal(user_id="approver_1", name="Bob", role="approver")
    aid = client.post("/api/semantic/actions/propose", json=_proposal()).json()["action_id"]
    self_approve = client.post(f"/api/semantic/actions/{aid}/approve", json={})
    assert self_approve.status_code == 403 and "self-approve" in self_approve.json()["detail"]

    rejected = client.post(f"/api/semantic/actions/{aid}/reject", json={"note": "withdrawn"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"

    state["user"] = Principal(user_id="dev", name="dev", role="approver", approves_own=True)  # signed in without a token
    aid = client.post("/api/semantic/actions/propose", json=_proposal()).json()["action_id"]
    assert client.post(f"/api/semantic/actions/{aid}/approve", json={}).json()["status"] == "APPROVED"


def test_postgres_action_store_roundtrip_and_guards(monkeypatch):
    import uuid
    from contextlib import contextmanager
    from types import SimpleNamespace

    from arp.domains.data_hub.semantic import actions as pg_actions

    rows: dict[str, object] = {}
    cid = uuid.uuid4()
    companies = {cid: SimpleNamespace(is_restricted=True)}

    class _FakeSession:
        def get(self, model, key):
            if model.__name__ == "Company":
                return companies.get(key)
            return rows.get(key)

        def add(self, row):
            rows[row.action_id] = row

        def flush(self):
            return None

        def scalars(self, _stmt):
            return list(rows.values())

    @contextmanager
    def _fake_tx():
        yield _FakeSession()

    monkeypatch.setattr(pg_actions, "transaction", _fake_tx)
    store = pg_actions.PostgresActionStore()

    assert store.is_company_restricted("not-a-uuid") is False
    assert store.is_company_restricted(str(cid)) is True

    req = act.ActionProposal(**_proposal(company_id=str(cid)))
    created = store.create(req, proposed_by="alice")
    assert created.status == act.ActionStatus.PENDING_APPROVAL
    assert store.get(created.action_id) is not None
    assert store.get("missing") is None

    listed = store.list_actions(
        status=act.ActionStatus.PENDING_APPROVAL,
        company_id=str(cid),
        action_kind=act.ActionKind.PROPOSE_FACT_CORRECTION,
    )
    assert len(listed) == 1

    decided = store.decide(created.action_id, act.ActionStatus.APPROVED, "bob", "looks good")
    assert decided.status == act.ActionStatus.APPROVED and decided.decided_by == "bob"

    with pytest.raises(act.ActionNotFoundError):
        store.decide("missing", act.ActionStatus.APPROVED, "bob", None)
    with pytest.raises(act.ActionConflictError):
        store.decide(created.action_id, act.ActionStatus.REJECTED, "bob", None)

    executed = store.record_execution(created.action_id, act.ActionStatus.EXECUTED, {"ok": True}, None)
    assert executed.status == act.ActionStatus.EXECUTED and executed.execution_result == {"ok": True}
    with pytest.raises(act.ActionNotFoundError):
        store.record_execution("missing", act.ActionStatus.FAILED, None, "err")

