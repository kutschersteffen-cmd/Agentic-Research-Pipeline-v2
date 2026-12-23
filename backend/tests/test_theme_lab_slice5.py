"""Theme Lab Slice 5 tests: Four-Eyes governance (AC-11, AC-12), mandatory override rationale (AC-20),
immutable version snapshots & fork (AC-19), and MNPI auto-redaction export (AC-23, AC-24)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from arp.api.auth import Principal, current_user
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.governance import (
    REDACTED_MARKER,
    ExportRow,
    ForkDraftRequest,
    GovernanceError,
    OverrideRequest,
    RatifyWorkspaceRequest,
    RedactedExportRequest,
    SubmitReviewRequest,
    build_redacted_export,
    fork_draft,
    ratify_workspace,
    record_override,
    submit_for_review,
)
from arp.domains.rd_lab.workspace_store import ThemeWorkspaceStore


class _MemoryRepo:
    def __init__(self) -> None:
        self._docs: dict[str, dict] = {}

    def get(self, doc_key: str) -> dict | None:
        raw = self._docs.get(doc_key)
        return dict(raw) if raw is not None else None

    def put_if_absent(self, doc_key: str, payload: dict) -> bool:
        if doc_key in self._docs:
            return False
        self._docs[doc_key] = dict(payload)
        return True

    def update(self, doc_key: str, updater) -> dict:
        updated = dict(updater(self.get(doc_key)))
        self._docs[doc_key] = updated
        return dict(updated)


def test_override_requires_non_empty_rationale_and_appends_audit_entry():
    with pytest.raises(ValidationError, match="rationale"):
        OverrideRequest(
            expected_version=0,
            company_id="c1",
            activity_id="a1",
            old_tier="Medium",
            new_tier="High",
            rationale="   ",
        )

    store = ThemeWorkspaceStore(_MemoryRepo())
    saved = record_override(
        store,
        "tax_h2",
        OverrideRequest(
            expected_version=0,
            company_id="c1",
            activity_id="a1",
            old_tier="Medium",
            new_tier="High",
            rationale="FY2025 segment footnote confirms 54% electrolyser revenue.",
            mnpi=True,
        ),
        actor="analyst_a",
    )
    assert saved.version == 1
    assert len(saved.override_log) == 1
    assert saved.override_log[0]["actor"] == "analyst_a"
    assert saved.override_log[0]["old_tier"] == "Medium"
    assert saved.override_log[0]["new_tier"] == "High"
    assert saved.override_log[0]["mnpi"] is True


def test_four_eyes_lifecycle_blocks_zero_companies_self_ratify_and_freezes_snapshot():
    store = ThemeWorkspaceStore(_MemoryRepo())
    snaps = _MemoryRepo()

    # 0-company theme cannot be submitted (AC-12)
    with pytest.raises(GovernanceError) as exc:
        submit_for_review(store, "tax_h2", SubmitReviewRequest(expected_version=0, company_count=0), actor="analyst_a")
    assert exc.value.status_code == 422

    # Valid submit -> in_review
    in_rev = submit_for_review(store, "tax_h2", SubmitReviewRequest(expected_version=0, company_count=5), actor="analyst_a")
    assert in_rev.lifecycle_state == "in_review"
    assert in_rev.submitted_by == "analyst_a"

    # Self-ratification rejected (Four-Eyes, AC-11)
    with pytest.raises(GovernanceError) as exc_self:
        ratify_workspace(store, snaps, "tax_h2", RatifyWorkspaceRequest(expected_version=1, company_count=5), approver_id="analyst_a")
    assert exc_self.value.status_code == 403

    # Independent approver ratifies v1 and freezes immutable snapshot
    ratified = ratify_workspace(store, snaps, "tax_h2", RatifyWorkspaceRequest(expected_version=1, company_count=5), approver_id="approver_b")
    assert ratified.lifecycle_state == "ratified"
    assert ratified.ratified_by == "approver_b"
    assert snaps.get("tax_h2:v1") is not None

    # Ratified workspace refuses overrides until forked
    with pytest.raises(GovernanceError) as exc_ro:
        record_override(
            store,
            "tax_h2",
            OverrideRequest(
                expected_version=ratified.version,
                company_id="c1",
                activity_id="a1",
                old_tier="Low",
                new_tier="High",
                rationale="Late edit",
            ),
            actor="analyst_a",
        )
    assert exc_ro.value.status_code == 409

    # Fork creates v2 draft while v1 snapshot stays frozen
    forked = fork_draft(store, "tax_h2", ForkDraftRequest(expected_version=ratified.version), actor="analyst_a")
    assert forked.lifecycle_state == "draft"
    assert forked.taxonomy_version == 2
    assert forked.ratified_by is None
    assert snaps.get("tax_h2:v1")["taxonomy_version"] == 1


def test_mnpi_redacted_export_strips_mnpi_rows_on_public_and_keeps_on_internal():
    store = ThemeWorkspaceStore(_MemoryRepo())
    ws = store.get("tax_h2")
    rows = [
        ExportRow(
            company_id="c1",
            name="Public OEM",
            isin="DE0001",
            lei="LEI1",
            exposure="High",
            role="Pure Player",
            provenance="10-K p.42",
            quote="65% electrolyser revenue.",
            filing_url="https://sec.gov/1",
            mnpi=False,
        ),
        ExportRow(
            company_id="c2",
            name="Restricted Issuer",
            isin="DE0002",
            lei="LEI2",
            exposure="Medium",
            role="Innovator",
            provenance="Confidential Management Call",
            quote="Internal capex plan is confidential.",
            filing_url="https://internal.corp/mnpi.pdf",
            mnpi=True,
        ),
    ]

    pub = build_redacted_export(ws, RedactedExportRequest(audience="public", rows=rows))
    assert pub.redacted_count == 1
    assert pub.rows[0].exposure == "High"
    assert pub.rows[1].exposure == REDACTED_MARKER
    assert pub.rows[1].quote == REDACTED_MARKER
    assert pub.rows[1].filing_url == ""
    assert "Confidential Management Call" not in pub.csv
    assert REDACTED_MARKER in pub.csv

    internal = build_redacted_export(ws, RedactedExportRequest(audience="internal", rows=rows))
    assert internal.redacted_count == 0
    assert internal.rows[1].quote == "Internal capex plan is confidential."


def test_slice5_governance_router_endpoints():
    store = ThemeWorkspaceStore(_MemoryRepo())
    snaps = _MemoryRepo()
    user = {"principal": Principal(user_id="analyst_1", name="Analyst", role="analyst")}

    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store
    app.dependency_overrides[rd_lab_workspace.get_snapshot_repo] = lambda: snaps
    app.dependency_overrides[current_user] = lambda: user["principal"]

    client = TestClient(app)

    # Empty rationale -> 422
    bad = client.post(
        "/api/rd-lab/workspaces/tax_h2/override",
        json={"expected_version": 0, "company_id": "c1", "activity_id": "a1", "old_tier": "Low", "new_tier": "High", "rationale": "  "},
    )
    assert bad.status_code == 422

    # Valid override -> 200 (v1)
    ovr = client.post(
        "/api/rd-lab/workspaces/tax_h2/override",
        json={"expected_version": 0, "company_id": "c1", "activity_id": "a1", "old_tier": "Low", "new_tier": "High", "rationale": "Verified note 4."},
    )
    assert ovr.status_code == 200
    assert ovr.json()["version"] == 1

    # Submit -> 200 (v2)
    sub = client.post("/api/rd-lab/workspaces/tax_h2/submit", json={"expected_version": 1, "company_count": 3})
    assert sub.status_code == 200
    assert sub.json()["lifecycle_state"] == "in_review"

    # Analyst cannot ratify -> 403
    no_role = client.post("/api/rd-lab/workspaces/tax_h2/ratify", json={"expected_version": 2, "company_count": 3})
    assert no_role.status_code == 403

    # Independent approver ratifies -> 200 (v3)
    user["principal"] = Principal(user_id="approver_2", name="Approver", role="approver")
    rat = client.post("/api/rd-lab/workspaces/tax_h2/ratify", json={"expected_version": 2, "company_count": 3})
    assert rat.status_code == 200
    assert rat.json()["lifecycle_state"] == "ratified"

    # Fork -> 200 (taxonomy_version 2 draft)
    frk = client.post("/api/rd-lab/workspaces/tax_h2/fork", json={"expected_version": 3})
    assert frk.status_code == 200
    assert frk.json()["taxonomy_version"] == 2

    # Who submitted it cannot ratify it, except the dev sign-in without a token, which works alone
    sub = client.post("/api/rd-lab/workspaces/tax_h2/submit", json={"expected_version": frk.json()["version"], "company_count": 3})
    body = {"expected_version": sub.json()["version"], "company_count": 3}
    assert client.post("/api/rd-lab/workspaces/tax_h2/ratify", json=body).status_code == 403
    user["principal"] = user["principal"].model_copy(update={"approves_own": True})
    assert client.post("/api/rd-lab/workspaces/tax_h2/ratify", json=body).json()["lifecycle_state"] == "ratified"

    # Export with MNPI redaction -> 200
    exp = client.post(
        "/api/rd-lab/workspaces/tax_h2/export",
        json={"audience": "public", "rows": [{"company_id": "c1", "name": "Secret", "mnpi": True, "quote": "MNPI quote"}]},
    )
    assert exp.status_code == 200
    assert exp.json()["redacted_count"] == 1
