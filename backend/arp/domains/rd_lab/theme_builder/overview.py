"""Where a theme stands: the state behind the list on Themes & Radar, the left pane's dots and every step's buttons."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from arp.db.runs import RunStore
from arp.domains.rd_lab.theme_builder.applied import AppliedStore
from arp.domains.rd_lab.theme_builder.clear import ClearDoc, ClearStore, decided_in
from arp.domains.rd_lab.theme_builder.clear import counts as clear_counts
from arp.domains.rd_lab.theme_builder.companies import new_filing_count
from arp.domains.rd_lab.theme_builder.ratings import (
    CompanyRating,
    RatingsState,
    ratings_now,
    ratings_state,
    runs_of,
    submission_of,
)
from arp.domains.rd_lab.theme_builder.reviews import BaseInfo, OpenReview, ReviewInfo, Reviews
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderSource, BuilderStore, BuildState, builder_key
from arp.domains.rd_lab.theme_graph import box_counts
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.taxonomy_store import TaxonomyStore

Step = Literal["graph", "activities", "schema", "companies", "results"]
ThemeStatus = Literal["draft", "in_review", "sent_back", "approved"]


class RatingsSummary(BaseModel):
    state: RatingsState
    submitted_by: str | None = None
    submission: str | None = None
    reason: str | None = None
    rated: int
    unclear: int
    unclear_levels: int  # ratings whose revenue shares do not agree on one exposure level
    clear_open: int = 0  # clear results nobody approved yet, and companies that need a person (spec theme-lab-three-pages); 0 once the list is submitted
    points_open: int = 0
    sent_at: str | None = None
    sent_count: int = 0


class ThemeState(BaseModel):
    taxonomy_id: str
    version: int
    name: str
    description: str
    status: ThemeStatus
    submitted_by: str | None = None
    submission: str | None = None  # names the submit that waits for approval; the approval has to name it
    approved_by: str | None = None
    reason: str | None = None
    build: BuildState
    sources: list[BuilderSource]
    activities: list[str]
    not_in_theme: list[str]
    signal_id: str | None = None
    boxes: int
    boxes_open: int
    run_id: str | None = None
    run_status: JobStatus | None = None
    ratings: RatingsSummary
    new_filings: int = 0
    next_step: Step
    next_text: str
    reviews: Literal["none", "can_start", "open"]  # the quarterly review: none while no version has an approved list (spec theme-lab-quarterly-review)
    open_review: OpenReview | None
    last_approved: BaseInfo | None


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _next_of_draft(s: dict, record: BuilderRecord) -> tuple[Step, str]:
    if record.build.state == "running":
        return "graph", "The graph is being built"
    if record.build.state == "failed" or not s["boxes"]:
        return "graph", "Build the graph"
    if s["status"] == "in_review":
        return "activities", "The theme waits for approval"
    if s["status"] == "sent_back":
        return "activities", "Change what the approver asked for"
    if s["boxes_open"]:
        return "activities", f"Check {_count(s['boxes_open'], 'box', 'boxes')}"
    return "activities", "Submit the theme"


def _next_of_approved(run: RunManifest | None, ratings: RatingsSummary, new_filings: int, has_result: bool) -> tuple[Step, str]:
    if run is None:
        return "companies", "Choose companies"
    if run.status in (JobStatus.RUNNING, JobStatus.PENDING):
        return "companies", "The run reads the filings"
    if run.status in (JobStatus.CANCELLED, JobStatus.FAILED):
        return "companies", "Continue the run"
    if ratings.unclear:
        return "companies", f"Decide {_count(ratings.unclear, 'company', 'companies')}"
    if new_filings:
        return "companies", f"{_count(new_filings, 'new filing', 'new filings')}: check the list again"
    if not has_result:
        return "companies", "No company has a result yet: check the run"
    if ratings.state == "in_review":
        return "results", "The ratings wait for approval"
    if ratings.unclear_levels:
        return "results", f"Choose the exposure of {_count(ratings.unclear_levels, 'company', 'companies')}"
    if ratings.state == "sent_back":
        return "results", "Change what the approver asked for"
    if ratings.state == "draft":
        return "results", "Check and submit the ratings"
    return "results", "Done" if ratings.sent_at else "Send to project Themes"


def theme_state(
    taxonomy: Taxonomy, record: BuilderRecord, boxes: tuple[int, int], run: RunManifest | None, rows: list[CompanyRating], workspace: ThemeWorkspace,
    review: ReviewInfo, clear: tuple[int, int] = (0, 0),
) -> ThemeState:
    """`clear`: `clear_open` and `points_open` from `clear.counts`."""
    approved = taxonomy.status == TaxonomyStatus.RATIFIED
    ratings = RatingsSummary(
        state=ratings_state(workspace, record), submitted_by=workspace.submitted_by, submission=submission_of(workspace), reason=record.ratings_reason,
        rated=sum(r.rating != "None" for r in rows), unclear=sum(r.decision == "open" for r in rows),
        unclear_levels=sum(r.rating == "Unclear" for r in rows), clear_open=clear[0], points_open=clear[1], sent_at=record.sent_at, sent_count=record.sent_count)
    state = {
        "status": "approved" if approved else record.sign_off.state, "boxes": boxes[0], "boxes_open": boxes[1],
        "new_filings": new_filing_count(rows) if approved and rows else 0,
    }
    step, text = _next_of_approved(run, ratings, state["new_filings"], bool(rows)) if approved else _next_of_draft(state, record)
    return ThemeState(
        taxonomy_id=taxonomy.taxonomy_id, version=taxonomy.version, name=taxonomy.name, description=taxonomy.theme.description,
        submitted_by=record.sign_off.submitted_by, submission=record.sign_off.submission, approved_by=taxonomy.ratified_by, reason=record.sign_off.reason, build=record.build,
        sources=record.sources, activities=[a.name for a in taxonomy.theme.activities], not_in_theme=record.not_in_theme,
        signal_id=record.signal_id, run_id=run.run_id if run else None, run_status=run.status if run else None, ratings=ratings,
        next_step=step, next_text=text, reviews=review.reviews, open_review=review.open_review, last_approved=review.last_approved, **state)


def shown_versions(taxonomies: TaxonomyStore) -> list[Taxonomy]:
    """The newest version of every theme and, next to a draft, the version that is approved."""
    by_theme: dict[str, list[Taxonomy]] = {}
    for taxonomy in taxonomies.all_versions():
        if taxonomy.theme.kind == "activity":
            by_theme.setdefault(taxonomy.taxonomy_id, []).append(taxonomy)
    shown = []
    for versions in by_theme.values():
        approved = [t for t in versions if t.status == TaxonomyStatus.RATIFIED]
        shown += [versions[-1]] if not approved or approved[-1] is versions[-1] else [approved[-1], versions[-1]]
    return shown


def all_themes(
    taxonomies: TaxonomyStore, builder: BuilderStore, workspaces: ThemeWorkspaceStore, run_store: RunStore, applied: AppliedStore, reviews: Reviews,
    default_passages: int, clearing: ClearStore | None = None,
) -> list[ThemeState]:
    """Every theme, the ones with work first: drafts someone started and approved themes, then by name."""
    records, boxes, runs = builder.all(), box_counts(), run_store.list_runs("theme")
    lists = applied.all() if any(m.params.get("taxonomy_id") for m in runs) else {}  # only a theme with a run has a list
    shown = shown_versions(taxonomies)
    approvals = clearing.many([builder_key(t.taxonomy_id, t.version) for t in shown]) if clearing else {}
    states = []
    for taxonomy in shown:
        key = builder_key(taxonomy.taxonomy_id, taxonomy.version)
        mine = runs_of(runs, taxonomy.taxonomy_id, taxonomy.version)
        workspace, applied_list = workspaces.get(key), lists.get(key)
        layer = reviews.layer(taxonomy, applied_list, mine, default_passages)
        record = records.get(key) or BuilderRecord()
        rows = ratings_now(run_store, mine, workspace, applied_list.left_out() if applied_list else (), applied_list.scope.links if applied_list else None, layer)
        states.append(theme_state(
            taxonomy, record, boxes.get((taxonomy.taxonomy_id, taxonomy.version), (0, 0)), mine[0] if mine else None, rows, workspace,
            reviews.info(taxonomy.taxonomy_id), clear_counts(rows, ratings_state(workspace, record), approvals.get(key) or ClearDoc(), decided_in(layer))))
    return sorted(states, key=lambda s: (s.status != "approved" and not s.boxes, s.name.casefold(), s.version))
