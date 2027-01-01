"""Where a theme stands: the state behind the list on Themes & Radar, the left pane's dots and every step's buttons."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from arp.db.fields import SchemaRegistry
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
from arp.domains.rd_lab.theme_builder.schema_draft import NOT_APPROVED_YET, SchemaSummary, has_choice, summary
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderSource, BuilderStore, BuildState, builder_key
from arp.domains.rd_lab.theme_graph import box_counts
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.taxonomy_store import TaxonomyStore

Step = Literal["machine", "companies", "search", "run", "review", "changes", "delivery"]  # the page a theme waits on (spec theme-lab-three-pages)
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
    values_open: int = 0  # doubtful values nobody decided (spec theme-lab-values); 0 once the list is submitted
    sent_at: str | None = None
    sent_count: int = 0


class ThemeState(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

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
    source_name: str | None = None  # the chosen index or portfolio, for the list; set by `all_themes`
    source_count: int | None = None  # its companies before any filter
    run_companies: int | None = None  # the companies its newest run was started with; null without a run
    schema_: SchemaSummary = Field(alias="schema", default_factory=SchemaSummary)
    next_step: Step
    next_text: str
    reviews: Literal["none", "can_start", "open"]  # the quarterly review: none while no version has an approved list (spec theme-lab-quarterly-review)
    open_review: OpenReview | None
    last_approved: BaseInfo | None


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _next_of_draft(s: dict, record: BuilderRecord) -> tuple[Step, str]:
    if record.build.state == "running":
        return "machine", "The graph is being built"
    if record.build.state == "failed" or not s["boxes"]:
        return "machine", "Build the graph"
    if s["status"] == "in_review":
        return "machine", "The theme waits for approval"
    if s["status"] == "sent_back":
        return "machine", "Change what the approver asked for"
    if s["boxes_open"]:
        return "machine", f"Check {_count(s['boxes_open'], 'box', 'boxes')}"
    return "machine", "Submit the theme"


def _review_text(ratings: RatingsSummary) -> str | None:
    """What a person still does in Review, or None when nothing is left."""
    if ratings.unclear:
        return f"Decide {_count(ratings.unclear, 'company', 'companies')}"
    if ratings.unclear_levels:
        return f"Choose the exposure of {_count(ratings.unclear_levels, 'company', 'companies')}"
    if ratings.points_open:
        return f"Decide {_count(ratings.points_open, 'point', 'points')}"
    if ratings.values_open:
        return f"Decide {_count(ratings.values_open, 'value', 'values')}"
    if ratings.clear_open:
        return f"Approve {_count(ratings.clear_open, 'clear result', 'clear results')}"
    return None


def _next_of_approved(
    run: RunManifest | None, ratings: RatingsSummary, new_filings: int, has_result: bool, review: ReviewInfo, undecided: int, index_chosen: bool, schema_waits: bool = False,
) -> tuple[Step, str]:
    """The first line of the table in spec theme-lab-three-pages that fits; a schema that is not approved yet keeps the theme on Theme Machine."""
    if schema_waits:
        return "machine", NOT_APPROVED_YET
    if ratings.state == "in_review":
        return "delivery", "The ratings wait for approval"
    if run is not None and run.status in (JobStatus.RUNNING, JobStatus.PENDING):
        return "run", "The run reads the filings"
    if run is not None and run.status in (JobStatus.CANCELLED, JobStatus.FAILED):
        return "run", "Continue the run"
    if review.reviews == "open" and undecided:
        return "changes", f"Decide {_count(undecided, 'change', 'changes')}"
    if review.reviews == "can_start" and new_filings:
        return "changes", f"{_count(new_filings, 'new filing', 'new filings')}: start the next review"
    if run is None and not index_chosen:  # a run started with explicit companies has a list too
        return "companies", "Choose companies"
    if run is None:
        return "search", "Choose a search and start the run"
    if new_filings:
        return "search", f"{_count(new_filings, 'new filing', 'new filings')}: check the list again"
    if not has_result:
        return "search", "No company has a result yet: check the run"
    if ratings.state in ("draft", "sent_back") and (to_do := _review_text(ratings)):
        return "review", to_do
    if ratings.state == "sent_back":
        return "delivery", "Change what the approver asked for"
    if ratings.state == "draft":
        return "delivery", "Check and submit the ratings"
    return "delivery", "Done" if ratings.sent_at else "Send to project Themes"


def theme_state(
    taxonomy: Taxonomy, record: BuilderRecord, boxes: tuple[int, int], run: RunManifest | None, rows: list[CompanyRating], workspace: ThemeWorkspace,
    review: ReviewInfo, schemas: SchemaRegistry, undecided: int = 0, clear: tuple[int, int] = (0, 0), values_open: int = 0,
) -> ThemeState:
    """`clear`: `clear_open` and `points_open` from `clear.counts`, with the clear values added to the first. `values_open`: doubtful values nobody decided."""
    approved = taxonomy.status == TaxonomyStatus.RATIFIED
    ratings = RatingsSummary(
        state=ratings_state(workspace, record), submitted_by=workspace.submitted_by, submission=submission_of(workspace), reason=record.ratings_reason,
        rated=sum(r.rating != "None" for r in rows), unclear=sum(r.decision == "open" for r in rows),
        unclear_levels=sum(r.rating == "Unclear" for r in rows), clear_open=clear[0], points_open=clear[1], values_open=values_open, sent_at=record.sent_at, sent_count=record.sent_count)
    state = {
        "status": "approved" if approved else record.sign_off.state, "boxes": boxes[0], "boxes_open": boxes[1],
        "new_filings": new_filing_count(rows) if approved and rows else 0,
    }
    schema = summary(schemas, taxonomy) if approved else SchemaSummary()
    waits = schema.approved_version is None and schema.draft_version is not None and has_choice(schemas, taxonomy)  # only a draft with a stored choice
    step, text = (
        _next_of_approved(run, ratings, state["new_filings"], bool(rows), review, undecided, record.scope.source_id is not None, waits) if approved else _next_of_draft(state, record))
    return ThemeState(
        taxonomy_id=taxonomy.taxonomy_id, version=taxonomy.version, name=taxonomy.name, description=taxonomy.theme.description,
        submitted_by=record.sign_off.submitted_by, submission=record.sign_off.submission, approved_by=taxonomy.ratified_by, reason=record.sign_off.reason, build=record.build,
        sources=record.sources, activities=[a.name for a in taxonomy.theme.activities], not_in_theme=record.not_in_theme,
        signal_id=record.signal_id, run_id=run.run_id if run else None, run_status=run.status if run else None, run_companies=run.company_count if run else None, ratings=ratings,
        schema=schema, next_step=step, next_text=text, reviews=review.reviews, open_review=review.open_review, last_approved=review.last_approved, **state)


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
    default_passages: int, schemas: SchemaRegistry, source_of: Callable[[str], tuple[str, int | None] | None] = lambda _: None, clearing: ClearStore | None = None,
    value_counts: Callable[[Taxonomy], tuple[int, int]] = lambda _t: (0, 0), theme_runs: list[RunManifest] | None = None,
) -> list[ThemeState]:
    """Every theme, the ones with work first: drafts someone started and approved themes, then by name.
    `source_of` gives the name and the number of companies of a chosen index or portfolio, for the list.
    `value_counts` gives a theme's doubtful values nobody decided and its clear ones nobody approved; `theme_runs` are the runs of type theme when the caller read them already."""
    records, boxes, runs = builder.all(), box_counts(), theme_runs if theme_runs is not None else run_store.list_runs("theme")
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
        counts = clear_counts(rows, ratings_state(workspace, record), approvals.get(key) or ClearDoc(), decided_in(layer))
        doubtful, unapproved = value_counts(taxonomy)
        state = theme_state(
            taxonomy, record, boxes.get((taxonomy.taxonomy_id, taxonomy.version), (0, 0)), mine[0] if mine else None, rows, workspace,
            reviews.info(taxonomy.taxonomy_id), schemas, layer.undecided() if layer else 0, (counts[0] + unapproved, counts[1]), doubtful)
        source = source_of(record.scope.source_id) if record.scope.source_id else None
        states.append(state.model_copy(update={"source_name": source[0], "source_count": source[1]}) if source else state)
    return sorted(states, key=lambda s: (s.status != "approved" and not s.boxes, s.name.casefold(), s.version))
