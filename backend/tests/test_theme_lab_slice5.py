"""Theme Lab Slice 5 tests: Four-Eyes governance (AC-11, AC-12), mandatory override rationale (AC-20),
immutable version snapshots & fork (AC-19), and MNPI auto-redaction export (AC-23, AC-24)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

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


def test_an_override_after_the_submit_sends_the_workspace_back_to_draft():
    store = ThemeWorkspaceStore(_MemoryRepo())
    submitted = submit_for_review(store, "tax_h2", SubmitReviewRequest(expected_version=0, company_count=2), actor="analyst_a")
    request = OverrideRequest(
        expected_version=submitted.version, company_id="c1", activity_id="a1", old_tier="Medium", new_tier="High", rationale="Verified."
    )
    overridden = record_override(store, "tax_h2", request, actor="analyst_a")
    assert (overridden.lifecycle_state, overridden.submitted_by) == ("draft", None)


def test_the_dev_sign_in_may_ratify_its_own_submit():
    store = ThemeWorkspaceStore(_MemoryRepo())
    submitted = submit_for_review(store, "tax_h2", SubmitReviewRequest(expected_version=0, company_count=2), actor="dev")
    request = RatifyWorkspaceRequest(expected_version=submitted.version, company_count=2)
    ratified = ratify_workspace(store, _MemoryRepo(), "tax_h2", request, approver_id="dev", approves_own=True)
    assert ratified.lifecycle_state == "ratified"
