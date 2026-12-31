"""Theme Lab Four-Eyes Governance, Override Audit Log, Immutable Snapshots & MNPI Export Wall (Slice 5).

Covers AC-3, AC-11, AC-12, AC-19, AC-20, AC-23, and AC-24 with zero new DDL:
- Mandatory non-empty rationale on exposure overrides (`HTTP 422` on blank rationale).
- Four-Eyes lifecycle (`draft -> in_review -> ratified`) enforcing `company_count > 0` and
  `ratified_by != submitted_by`, writing frozen snapshots into `app_documents` namespace
  `theme_workspace_snapshot` and forking `v(N+1) draft` cleanly.
- Automatic MNPI redaction on `public` exports with explicit `redacted_count`.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from arp.core.auth import needs_second_person
from arp.core.csv_safe import csv_row
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.workspace_store import (
    ThemeWorkspace,
    ThemeWorkspaceStore,
    ThemeWorkspaceUpdate,
)

SNAPSHOT_NAMESPACE = "theme_workspace_snapshot"
REDACTED_MARKER = "[REDACTED - MNPI]"
READING_COLUMNS = ("share_low_pct", "share_high_pct", "coal_gas_power_pct", "risks", "opportunities")  # the last five columns of the export


class _SnapshotRepo(Protocol):
    def get(self, doc_key: str) -> dict[str, Any] | None: ...
    def put_if_absent(self, doc_key: str, payload: dict[str, Any]) -> bool: ...


class GovernanceError(Exception):
    """Domain error mapped to HTTP `status_code` by the API router."""

    def __init__(self, detail: str, status_code: int = 422) -> None:
        self.status_code = status_code
        super().__init__(detail)


class OverrideEntry(BaseModel):
    override_id: str
    company_id: str
    activity_id: str
    old_tier: str
    new_tier: str
    rationale: str
    actor: str
    at: datetime
    mnpi: bool = False
    undone: bool = False  # the person chose the level the run gave: the correction is taken back, whatever the run says later


class OverrideRequest(BaseModel):
    expected_version: int = Field(ge=0)
    company_id: str = Field(min_length=1)
    activity_id: str = Field(min_length=1)
    old_tier: str = Field(min_length=1)
    new_tier: str = Field(min_length=1)
    rationale: str
    mnpi: bool = False
    undone: bool = False

    @field_validator("rationale")
    @classmethod
    def _non_empty_rationale(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("rationale must be non-empty")
        return cleaned


class SubmitReviewRequest(BaseModel):
    expected_version: int = Field(ge=0)
    company_count: int = Field(ge=0)


class RatifyWorkspaceRequest(BaseModel):
    expected_version: int = Field(ge=0)
    company_count: int = Field(ge=0)


class ForkDraftRequest(BaseModel):
    expected_version: int = Field(ge=0)


class ExportRow(BaseModel):
    company_id: str
    name: str
    isin: str = ""
    lei: str = ""
    exposure: str = ""
    role: str = ""
    provenance: str = ""
    quote: str = ""
    filing_url: str = ""
    mnpi: bool = False
    stale: bool = False
    links: str = ""  # the names of the proven links to the theme (spec theme-lab-link-types)
    kind: str = ""  # the Classification of the submitted list (spec theme-lab-values); empty for a list without one
    # What the company reading found (spec theme-company-reading), as the file prints it; empty without a reading.
    share_low_pct: str = ""
    share_high_pct: str = ""
    coal_gas_power_pct: str = ""
    risks: str = ""
    opportunities: str = ""


class RedactedExportRequest(BaseModel):
    audience: Literal["public", "internal"] = "public"
    rows: list[ExportRow] = Field(default_factory=list)


class RedactedExportResult(BaseModel):
    taxonomy_id: str
    taxonomy_version: int
    ratified_at: datetime | None = None
    audience: Literal["public", "internal"]
    redacted_count: int
    rows: list[ExportRow]
    csv: str


def _update_from(ws: ThemeWorkspace, expected_version: int, **changes: Any) -> ThemeWorkspaceUpdate:
    base = ws.model_dump(exclude={"taxonomy_id", "version", "updated_by", "updated_at"})
    base.update(changes)
    return ThemeWorkspaceUpdate(expected_version=expected_version, **base)


def back_to_draft(ws: ThemeWorkspace) -> dict[str, Any]:
    """The fields that send an in-review workspace back to draft: a change after the submit must be submitted again, so a
    ratification always covers what the other person submitted."""
    return {"lifecycle_state": "draft", "submitted_by": None, "submitted_ratings": None, "values_copy": None} if ws.lifecycle_state == "in_review" else {}


def record_override(
    store: ThemeWorkspaceStore,
    taxonomy_id: str,
    req: OverrideRequest,
    *,
    actor: str,
) -> ThemeWorkspace:
    """Append an audited exposure override with mandatory non-empty rationale (AC-20)."""
    ws = store.get(taxonomy_id)
    if ws.lifecycle_state == "ratified":
        raise GovernanceError(
            f"Workspace {taxonomy_id} v{ws.taxonomy_version} is ratified; fork a new draft before overriding.",
            status_code=409,
        )
    entry = OverrideEntry(
        override_id=f"ovr_{uuid4().hex[:10]}",
        company_id=req.company_id,
        activity_id=req.activity_id,
        old_tier=req.old_tier,
        new_tier=req.new_tier,
        rationale=req.rationale,
        actor=actor,
        at=datetime.now(UTC),
        mnpi=req.mnpi,
        undone=req.undone,
    )
    next_log = [*ws.override_log, entry.model_dump(mode="json")]
    return store.save(
        taxonomy_id,
        _update_from(ws, req.expected_version, override_log=next_log, **back_to_draft(ws)),
        updated_by=actor,
    )


def return_to_draft(store: ThemeWorkspaceStore, ws: ThemeWorkspace, *, actor: str) -> ThemeWorkspace:
    """An in-review workspace goes back to draft: taken back by the submitter or sent back by the reviewer."""
    return store.save(ws.taxonomy_id, _update_from(ws, ws.version, **back_to_draft(ws)), updated_by=actor)


def submit_for_review(
    store: ThemeWorkspaceStore,
    taxonomy_id: str,
    req: SubmitReviewRequest,
    *,
    actor: str,
    ratings: list[dict[str, Any]] | None = None,
    values_copy: str | None = None,
) -> ThemeWorkspace:
    """Transition `draft -> in_review`; refuses 0-company themes (AC-11, AC-12)."""
    ws = store.get(taxonomy_id)
    if req.company_count <= 0:
        raise GovernanceError("Cannot submit a theme with 0 companies for review.", status_code=422)
    if ws.lifecycle_state != "draft":
        raise GovernanceError(
            f"Workspace is in '{ws.lifecycle_state}' state; only drafts can be submitted.",
            status_code=409,
        )
    return store.save(
        taxonomy_id,
        _update_from(ws, req.expected_version, lifecycle_state="in_review", submitted_by=actor, submitted_ratings=ratings, values_copy=values_copy),
        updated_by=actor,
    )


def ratify_workspace(
    store: ThemeWorkspaceStore,
    snapshot_repo: _SnapshotRepo,
    taxonomy_id: str,
    req: RatifyWorkspaceRequest,
    *,
    approver_id: str,
    approves_own: bool = False,
) -> ThemeWorkspace:
    """Four-Eyes ratification (`in_review -> ratified`) + immutable version snapshot (AC-11, AC-12)."""
    ws = store.get(taxonomy_id)
    if req.company_count <= 0:
        raise GovernanceError("Cannot ratify a theme with 0 companies.", status_code=422)
    if ws.lifecycle_state != "in_review":
        raise GovernanceError(
            f"Workspace must be in 'in_review' state before ratification (current: '{ws.lifecycle_state}').",
            status_code=409,
        )
    if needs_second_person(approver_id, [ws.submitted_by], approves_own):
        raise GovernanceError(
            "Four-eyes violation: approver cannot ratify a workspace they submitted.",
            status_code=403,
        )
    now = datetime.now(UTC)
    ratified = store.save(
        taxonomy_id,
        _update_from(
            ws,
            req.expected_version,
            lifecycle_state="ratified",
            ratified_by=approver_id,
            ratified_at=now,
        ),
        updated_by=approver_id,
    )
    snap_key = f"{taxonomy_id}:v{ratified.taxonomy_version}"
    snapshot_repo.put_if_absent(snap_key, ratified.model_dump(mode="json"))
    return ratified


def fork_draft(
    store: ThemeWorkspaceStore,
    taxonomy_id: str,
    req: ForkDraftRequest,
    *,
    actor: str,
) -> ThemeWorkspace:
    """Fork a ratified workspace into `v(N+1) draft`, preserving the frozen `vN` snapshot (AC-12, AC-19)."""
    ws = store.get(taxonomy_id)
    if ws.lifecycle_state != "ratified":
        raise GovernanceError("Only a ratified workspace can be forked into the next draft version.", status_code=409)
    return store.save(
        taxonomy_id,
        _update_from(
            ws,
            req.expected_version,
            lifecycle_state="draft",
            taxonomy_version=ws.taxonomy_version + 1,
            submitted_by=None,
            ratified_by=None,
            ratified_at=None,
            submitted_ratings=None,
            values_copy=None,
        ),
        updated_by=actor,
    )


def restore_ratified(
    store: ThemeWorkspaceStore, ws: ThemeWorkspace, *, ratings: list[dict[str, Any]], submitted_by: str, ratified_by: str, ratified_at: datetime, actor: str,
    values_copy: str | None = None,
) -> ThemeWorkspace:
    """A draft is the ratified list again, as it was approved (a cancelled review): no new snapshot, the earlier one stays."""
    return store.save(
        ws.taxonomy_id,
        _update_from(
            ws, ws.version, lifecycle_state="ratified", submitted_by=submitted_by, ratified_by=ratified_by, ratified_at=ratified_at, submitted_ratings=ratings,
            values_copy=values_copy),
        updated_by=actor,
    )


def build_redacted_export(ws: ThemeWorkspace, req: RedactedExportRequest) -> RedactedExportResult:
    """Build versioned CSV/JSON export with automatic MNPI redaction on `public` exports (AC-23, AC-24)."""
    out_rows: list[ExportRow] = []
    redacted_count = 0
    for row in req.rows:
        if req.audience == "public" and row.mnpi:
            redacted_count += 1
            out_rows.append(
                row.model_copy(
                    update={
                        "exposure": REDACTED_MARKER,
                        "provenance": REDACTED_MARKER,
                        "quote": REDACTED_MARKER,
                        "filing_url": "",
                        "links": "",
                        "role": "",
                        "kind": "",
                        **dict.fromkeys(READING_COLUMNS, ""),
                    }
                )
            )
        else:
            out_rows.append(row)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ISIN",
            "LEI",
            "taxonomy_id",
            "version",
            "ratified_at",
            "company_id",
            "name",
            "exposure",
            "role",
            "provenance",
            "quote",
            "filing_url",
            "mnpi",
            "stale",
            *READING_COLUMNS,
            "links",
            "kind",
        ]
    )
    ratified_iso = ws.ratified_at.isoformat() if ws.ratified_at else ""
    for r in out_rows:
        writer.writerow(
            csv_row([
                r.isin,
                r.lei,
                ws.taxonomy_id,
                ws.taxonomy_version,
                ratified_iso,
                r.company_id,
                r.name,
                r.exposure,
                r.role,
                r.provenance,
                r.quote,
                r.filing_url,
                str(r.mnpi).lower(),
                str(r.stale).lower(),
                *(getattr(r, column) for column in READING_COLUMNS),
                r.links,
                r.kind,
            ])
        )

    return RedactedExportResult(
        taxonomy_id=ws.taxonomy_id,
        taxonomy_version=ws.taxonomy_version,
        ratified_at=ws.ratified_at,
        audience=req.audience,
        redacted_count=redacted_count,
        rows=out_rows,
        csv=buf.getvalue(),
    )


def snapshot_repo_for(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, SNAPSHOT_NAMESPACE)
