"""Tests for the Kinetic Layer: governed ActionProposal / ActionReceipt lifecycle, MNPI guardrails, and RBAC."""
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
            evidence_refs=list(req.evidence_refs),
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


@pytest.fixture
def action_client(monkeypatch):
    store = InMemoryActionStore(restricted_companies={"restricted-co"})
    orig = registry._adapters
    registry.register_semantic_adapters(ActionStore=store)
    app = FastAPI()
    app.include_router(semantic.router)
    state = {"user": Principal(user_id="analyst_1", name="Alice", role="analyst")}
    app.dependency_overrides[current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state, store
    finally:
        registry._adapters = orig


def _proposal(**overrides) -> dict:
    return {
        "action_kind": act.ActionKind.PROPOSE_FACT_CORRECTION.value,
        "target_entity_kind": EntityKind.FACT.value,
        "target_entity_id": "fact_123",
        "company_id": "co_1",
        "rationale": "Unit normalized from kt to tCO2e per 2025 sustainability report p.42.",
        "payload": {"corrected_value": 125000.0, "unit": "tCO2e"},
        "evidence_refs": ["chk_doc1_10_20"],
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

    # List & get
    assert [r["action_id"] for r in client.get("/api/semantic/actions?status=PENDING_APPROVAL").json()] == [aid]
    assert client.get(f"/api/semantic/actions/{aid}").json()["action_id"] == aid

    # Analyst cannot approve
    assert client.post(f"/api/semantic/actions/{aid}/approve", json={"note": "lgtm"}).status_code == 403

    # Independent approver approves
    state["user"] = Principal(user_id="approver_1", name="Bob", role="approver")
    approved = client.post(f"/api/semantic/actions/{aid}/approve", json={"note": "verified"}).json()
    assert (approved["status"], approved["decided_by"], approved["decision_note"]) == ("APPROVED", "approver_1", "verified")

    # Second decision conflicts (409)
    assert client.post(f"/api/semantic/actions/{aid}/reject", json={"note": "too late"}).status_code == 409


def test_mnpi_restricted_company_and_viewer_and_self_approval_blocked(action_client):
    client, state, _store = action_client

    # Restricted MNPI company blocked (403)
    mnpi = client.post("/api/semantic/actions/propose", json=_proposal(company_id="restricted-co"))
    assert mnpi.status_code == 403 and "MNPI" in mnpi.json()["detail"]

    # Viewer cannot propose (403)
    state["user"] = Principal(user_id="viewer_1", name="Vic", role="viewer")
    assert client.post("/api/semantic/actions/propose", json=_proposal()).status_code == 403

    # Approver proposes, then attempts self-approval -> blocked (403), but can reject own proposal
    state["user"] = Principal(user_id="approver_1", name="Bob", role="approver")
    aid = client.post("/api/semantic/actions/propose", json=_proposal()).json()["action_id"]
    self_approve = client.post(f"/api/semantic/actions/{aid}/approve", json={})
    assert self_approve.status_code == 403 and "self-approve" in self_approve.json()["detail"]

    rejected = client.post(f"/api/semantic/actions/{aid}/reject", json={"note": "withdrawn"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"
