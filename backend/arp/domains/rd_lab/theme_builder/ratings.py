"""Step 5, Results: one rating per company from the theme's runs, corrections, and the second person's approval.

A run rates every company x activity pair. A company's rating is its best activity; the newest run that read the company
counts, so a run over the companies that are new or failed adds to the list instead of replacing it. Corrections and the
approval live in the version's `ThemeWorkspace` (same four-eyes rules and audit log as before).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel

from arp.db.runs import RunStore
from arp.domains.rd_lab.governance import (
    ExportRow,
    ForkDraftRequest,
    GovernanceError,
    OverrideRequest,
    RatifyWorkspaceRequest,
    RedactedExportRequest,
    RedactedExportResult,
    SubmitReviewRequest,
    build_redacted_export,
    fork_draft,
    ratify_workspace,
    record_override,
    return_to_draft,
    submit_for_review,
)
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderStore, builder_key
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore
from arp.job_runtime.review_queue import ESTIMATE_OF_TIER, decided_results
from arp.schemas.common import RunManifest
from arp.schemas.taxonomy import Taxonomy

Tier = Literal["High", "Medium", "Low", "None"]
Decision = Literal["open", "belongs", "left_out"]
RatingsState = Literal["draft", "in_review", "sent_back", "approved"]
_TIER = {estimate: tier for tier, estimate in ESTIMATE_OF_TIER.items()}
_RANK = {"High": 3, "Medium": 2, "Low": 1, "None": 0}


class RatingSource(BaseModel):
    quote: str
    title: str
    page: int | None = None
    url: str | None = None


class Correction(BaseModel):
    before: Tier
    reason: str
    by: str
    non_public: bool


class CompanyRating(BaseModel):
    company_id: str
    name: str
    run_id: str
    rated_at: str
    activity_id: str
    activity: str
    rating: Tier
    confidence: float
    rationale: str
    source: RatingSource | None = None
    decision: Decision | None = None  # only a company with an unclear assignment has one
    correction: Correction | None = None


def runs_of(manifests: Iterable[RunManifest], taxonomy_id: str, version: int) -> list[RunManifest]:
    """The runs of one version, newest first (the order of `RunStore.list_runs`). A run from before versions were stored counts for version 1."""
    return [m for m in manifests if m.params.get("taxonomy_id") == taxonomy_id and (m.params.get("taxonomy_version") or 1) == version]


def _tier(match: dict) -> str:
    return "None" if match["verdict"] == "exclude" else _TIER.get(match["exposure_estimate"], "None")


def _source(match: dict) -> RatingSource | None:
    cited = next((c for c in match.get("citations") or [] if (c.get("quote") or "").strip()), None)
    if cited is None:
        return None
    title = cited.get("source_filename") or cited.get("location") or str(cited["doc_type"])
    url = cited.get("source_url")
    if cited.get("company_id") and cited.get("source_filename"):
        url = f"/api/documents/{cited['company_id']}/{cited['doc_type']}/{quote(cited['source_filename'])}/raw"
    return RatingSource(quote=cited["quote"], title=title, page=cited.get("page"), url=url)


def _decision(matches: list[dict]) -> Decision | None:
    """An unclear assignment stays open until a person decided every flagged pair of the company."""
    flagged = [m for m in matches if m.get("flagged_for_review")]
    if not flagged:
        return None
    decided = [m.get("review_decision") for m in flagged]
    if any(d in (None, "escalate") for d in decided):
        return "open"
    return "left_out" if all(d == "reject" for d in decided) else "belongs"


def _rating(run_id: str, matches: list[dict]) -> CompanyRating:
    best = max(matches, key=lambda m: (_RANK[_tier(m)], m["confidence"]))
    decision = _decision(matches)
    return CompanyRating(
        company_id=best["company_id"], name=best["name"], run_id=run_id,
        rated_at=max(best.get("decided_at") or "", best["generated_at"]), activity_id=best["activity_id"], activity=best["activity_name"],
        rating=_tier(best), confidence=best["confidence"], rationale=best["adjudicator_rationale"], source=_source(best), decision=decision)


def without_report(matches: list[dict]) -> bool:
    """The run found no document of the company. Its `none` means "not read", so it is no rating."""
    return bool(matches) and all(m.get("evidence_status") == "no_documents" for m in matches)


def rated_companies(run_store: RunStore, runs: list[RunManifest]) -> list[CompanyRating]:
    """One rating per company over the version's runs, without corrections, best rating first. A company without a report has none."""
    newest: dict[str, CompanyRating] = {}
    for run in runs:
        for row in decided_results(run_store, run.run_id):
            matches = row.get("company_matches") or []
            if matches and not without_report(matches) and matches[0]["company_id"] not in newest:
                newest[matches[0]["company_id"]] = _rating(run.run_id, matches)
    return sorted(newest.values(), key=lambda r: (-_RANK[r.rating], r.name.casefold()))


def corrected(ratings: list[CompanyRating], workspace: ThemeWorkspace) -> list[CompanyRating]:
    """The ratings with each company's latest correction, unless the company was rated or decided again after it."""
    latest = {entry["company_id"]: entry for entry in workspace.override_log}
    rows = []
    for row in ratings:
        entry = latest.get(row.company_id)
        if entry is None or entry["new_tier"] not in _RANK or entry["at"][:19] < row.rated_at[:19]:
            rows.append(row)
            continue
        if entry["new_tier"] == row.rating:  # an undone correction
            rows.append(row)
            continue
        rows.append(row.model_copy(update={"rating": entry["new_tier"], "correction": Correction(
            before=row.rating, reason=entry["rationale"], by=entry["actor"], non_public=entry.get("mnpi", False))}))
    return rows


def workspace_of(workspaces: ThemeWorkspaceStore, taxonomy: Taxonomy) -> ThemeWorkspace:
    return workspaces.get(builder_key(taxonomy.taxonomy_id, taxonomy.version))


def ratings_state(workspace: ThemeWorkspace, record: BuilderRecord) -> RatingsState:
    if workspace.lifecycle_state == "ratified":
        return "approved"
    if workspace.lifecycle_state == "in_review":
        return "in_review"
    return "sent_back" if record.ratings_reason else "draft"


def _rated(rows: list[CompanyRating]) -> int:
    return sum(r.rating != "None" for r in rows)


def correct(workspaces: ThemeWorkspaceStore, taxonomy: Taxonomy, row: CompanyRating, tier: Tier, reason: str, non_public: bool, user: str) -> None:
    workspace = workspace_of(workspaces, taxonomy)
    if workspace.lifecycle_state == "ratified":
        raise GovernanceError("The ratings are approved. A new run opens them again.", 409)
    if workspace.lifecycle_state == "in_review":
        raise GovernanceError("The ratings wait for approval. Take them back before you change one.", 409)
    record_override(workspaces, workspace.taxonomy_id, OverrideRequest(
        expected_version=workspace.version, company_id=row.company_id, activity_id=row.activity_id, old_tier=row.rating,
        new_tier=tier, rationale=reason, mnpi=non_public), actor=user)


def submit_ratings(workspaces: ThemeWorkspaceStore, builder: BuilderStore, taxonomy: Taxonomy, rows: list[CompanyRating], user: str) -> None:
    still_open = sum(r.decision == "open" for r in rows)
    if still_open:
        raise GovernanceError(f"{still_open} unclear assignments are still to decide.", 409)
    if not _rated(rows):
        raise GovernanceError("No company has a rating, so there is nothing to submit.", 409)
    workspace = workspace_of(workspaces, taxonomy)
    submit_for_review(workspaces, workspace.taxonomy_id, SubmitReviewRequest(
        expected_version=workspace.version, company_count=_rated(rows)), actor=user)
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "ratings_reason", None))


def approve_ratings(workspaces: ThemeWorkspaceStore, snapshots, taxonomy: Taxonomy, rows: list[CompanyRating], user: str) -> None:
    workspace = workspace_of(workspaces, taxonomy)
    if workspace.submitted_by == user:
        raise GovernanceError("You submitted these ratings. Another person has to approve them.", 403)
    ratify_workspace(workspaces, snapshots, workspace.taxonomy_id, RatifyWorkspaceRequest(
        expected_version=workspace.version, company_count=_rated(rows)), approver_id=user)


def return_ratings(workspaces: ThemeWorkspaceStore, builder: BuilderStore, taxonomy: Taxonomy, reason: str | None, user: str) -> None:
    """Back to draft: the submitter takes the ratings back (`reason` None), or the second person sends them back with a reason."""
    workspace = workspace_of(workspaces, taxonomy)
    if workspace.lifecycle_state != "in_review":
        raise GovernanceError("The ratings do not wait for approval.", 409)
    mine = workspace.submitted_by == user
    if reason is None and not mine:
        raise GovernanceError("Only the person who submitted the ratings can take them back.", 403)
    if reason is not None and mine:
        raise GovernanceError("You submitted these ratings. Another person has to check them.", 403)
    return_to_draft(workspaces, workspace, actor=user)
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "ratings_reason", reason))


def open_for_run(workspaces: ThemeWorkspaceStore, builder: BuilderStore, taxonomy: Taxonomy, user: str) -> None:
    """A new run changes the list: approved ratings become the next draft (the approved list stays as a snapshot)."""
    workspace = workspace_of(workspaces, taxonomy)
    if workspace.lifecycle_state == "in_review":
        raise GovernanceError("The ratings wait for approval. Finish that before you start a new run.", 409)
    if workspace.lifecycle_state == "ratified":
        fork_draft(workspaces, workspace.taxonomy_id, ForkDraftRequest(expected_version=workspace.version), actor=user)
        builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "sent_at", None))


def export_ratings(workspace: ThemeWorkspace, taxonomy: Taxonomy, rows: list[CompanyRating], audience: Literal["public", "internal"]) -> RedactedExportResult:
    if workspace.lifecycle_state != "ratified":
        raise GovernanceError("The ratings are not approved yet.", 409)
    named = workspace.model_copy(update={"taxonomy_id": taxonomy.taxonomy_id, "taxonomy_version": taxonomy.version})
    return build_redacted_export(named, RedactedExportRequest(audience=audience, rows=[
        ExportRow(
            company_id=r.company_id, name=r.name, exposure=r.rating, provenance=r.source.title if r.source else "",
            quote=r.source.quote if r.source else "", filing_url=(r.source.url or "") if r.source else "",
            mnpi=r.correction is not None and r.correction.non_public)
        for r in rows if r.rating != "None"]))
