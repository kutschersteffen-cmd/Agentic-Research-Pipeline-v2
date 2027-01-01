"""The Theme Builder API: the five steps of Theme Lab from a theme graph to approved ratings. The steps themselves are in
`arp.domains.rd_lab.theme_builder`; here they meet the run start, the job queue and the Argus project Themes. Router auth is
`authorize` (viewer reads, analyst writes); the two approvals need role `approver` and a person who did not submit; the dev sign-in without a token may approve its own work."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_portfolio_store, get_registry, get_run_store, get_taxonomy_store, settings_dep
from arp.api.review_endpoints import submit_review
from arp.api.routers.themes import RunRequest, start_theme_run_by
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.core.safe_path import file_inside
from arp.core.saved_name import Name
from arp.db.companies import company_for_ref
from arp.db.company_universe import with_registry_ids
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.schema_choice import ChoiceStore, choice_of_schema
from arp.db.session import require_dsn, transaction
from arp.domains.argus import public as argus
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.governance import GovernanceError, snapshot_repo_for
from arp.domains.rd_lab.theme_builder import (
    approval,
    clear,
    describe,
    extraction_profile,
    overview,
    proposals,
    ratings,
    reading,
    review_changes,
    schema_draft,
    values,
    values_decisions,
    values_review,
    values_view,
)
from arp.domains.rd_lab.theme_builder.applied import AppliedStore, LeftOutBy
from arp.domains.rd_lab.theme_builder.classification import ClassificationView, LimitStore, classify, off_classification
from arp.domains.rd_lab.theme_builder.clear import ClearGroup, ClearStore, ClearValuesGroup
from arp.domains.rd_lab.theme_builder.companies import (
    ModeModels,
    Rated,
    RunView,
    ThemeCompanies,
    applied_entries,
    company_list,
    hits_of,
    run_settings,
    run_state,
    run_view,
    search_of,
)
from arp.domains.rd_lab.theme_builder.coverage import Coverage, coverage
from arp.domains.rd_lab.theme_builder.describe import Description
from arp.domains.rd_lab.theme_builder.overview import ThemeState
from arp.domains.rd_lab.theme_builder.review_store import Answer, LeaveRule
from arp.domains.rd_lab.theme_builder.reviews import FirstList, Layer, ReviewRow, Reviews, ReviewView
from arp.domains.rd_lab.theme_builder.run_plan import (
    NOT_READ,
    WITHOUT_REPORT,
    ThemeRunPlan,
    ThemeRunSummary,
    calls_per_company,
    cost_limit,
    cost_per_company,
    run_summary,
    runs_that_count,
    scopes_of,
)
from arp.domains.rd_lab.theme_builder.saved_settings import SavedProfiles, SavedStudies, ThemeProfile, ThemeStudy
from arp.domains.rd_lab.theme_builder.stages import Stages, theme_stages
from arp.domains.rd_lab.theme_builder.store import BuilderSource, BuilderStore, CompanyScope, builder_key
from arp.domains.rd_lab.theme_builder.values_decisions import ValueDoc, ValueStore
from arp.domains.rd_lab.theme_graph_models import GraphNode
from arp.domains.rd_lab.universe_companies import source_companies
from arp.extraction.steps import MODES
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, enqueue_new_run
from arp.orchestration.resume import restart_run
from arp.research import meaning_search
from arp.research.funnel import funnel_query
from arp.research.funnel_thresholds import thresholds_for
from arp.research.taxonomy_schema import schema_id_for
from arp.research.wide_search import Hits, WideSearch
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, now_iso
from arp.schemas.datapoints import DataPointSchema, SchemaRef
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from arp.storage.taxonomy_store import TaxonomyStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/theme-builder", tags=["theme-builder"])

PROJECT = "themes"  # the Argus project that keeps the numbers of approved themes up to date


def get_workspace_store(settings: Settings = Depends(settings_dep)) -> rd_lab.ThemeWorkspaceStore:
    return rd_lab.ThemeWorkspaceStore.from_dsn(require_dsn(settings))


def get_snapshot_repo(settings: Settings = Depends(settings_dep)):
    return snapshot_repo_for(require_dsn(settings))


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ExtendIn(_Body):
    name: str = Field(min_length=1, max_length=200)
    taxonomy_id: str
    version: int
    instruction: str = Field(min_length=1, max_length=2000)


class InstructionIn(_Body):
    instruction: str = Field(min_length=1, max_length=2000)


class ReasonIn(_Body):
    reason: str = Field(min_length=1, max_length=2000)


class ApproveIn(_Body):
    """`submission` names the submit the approver was shown; when it was submitted again since, the answer is 409."""

    submission: str


class SendBackIn(ReasonIn, ApproveIn):
    pass


class BoxDecisionIn(_Body):
    decision: approval.BoxDecision
    reason: str = ""


class WordsIn(_Body):
    words: list[str] = Field(max_length=500, description="The search words of the activity; empty ones and repeats are dropped, at most 60 stay.")


class RunIn(_Body):
    company_ids: list[str] = Field(min_length=1, max_length=5000)
    company_reading: bool | None = Field(
        default=None, description="Also read revenue share, risks and opportunities: two more model calls for each company. Null: the choice of the theme.")
    retry: bool = Field(default=False, description="Read these companies again as the newest run did, not as the theme's settings say now.")
    cost_limit_usd: float | None = Field(
        default=None, gt=0, description="The run stops when the companies it has finished cost this much; the ones being read finish. Empty: no limit.")


class SaveSettingsIn(_Body):
    name: Name
    replace: bool = False


class SavedNameIn(_Body):
    name: str


class StudyOpened(BaseModel):
    taxonomy_id: str
    version: int


class AssignmentIn(_Body):
    decision: Literal["belongs", "left_out", "open"]
    note: str = Field(default="", max_length=2000, description="Why; kept with the decision and shown in Review.")


class CorrectionIn(_Body):
    rating: ratings.Tier
    reason: str = Field(min_length=1, max_length=2000)
    non_public: bool = False


class ExportIn(_Body):
    audience: Literal["public", "internal"] = "public"


@dataclass
class Bench:
    """What a request on one theme version needs."""

    settings: Settings
    dsn: str
    taxonomies: TaxonomyStore
    builder: BuilderStore
    workspaces: rd_lab.ThemeWorkspaceStore
    runs: RunStore
    user: Principal
    applied: AppliedStore
    reviews: Reviews

    def theme(self, taxonomy_id: str, version: int) -> Taxonomy:
        return rd_lab.load_taxonomy(self.taxonomies, taxonomy_id, version)

    def runs_of(self, taxonomy: Taxonomy) -> list[RunManifest]:
        return ratings.runs_of(self.runs.list_runs("theme"), taxonomy.taxonomy_id, taxonomy.version)

    def left_out(self, taxonomy: Taxonomy) -> dict[str, LeftOutBy]:
        """The companies an applied filter left out."""
        applied = self.applied.get(taxonomy.taxonomy_id, taxonomy.version)
        return applied.left_out() if applied else {}

    def links(self, taxonomy: Taxonomy) -> list[str] | None:
        """The types of link that count, as the applied list has them; none: as the theme says."""
        applied = self.applied.get(taxonomy.taxonomy_id, taxonomy.version)
        return applied.scope.links if applied else None

    def newest_run(self, taxonomy: Taxonomy) -> RunView | None:
        runs = self.runs_of(taxonomy)
        rows = ratings.ratings_before_filter(self.runs, runs, ratings.workspace_of(self.workspaces, taxonomy), self.links(taxonomy))
        if not runs:
            return None
        view = run_view(self.runs, runs[0], rows, self.settings.evidence_max_chunks, self.left_out(taxonomy))
        switch = view.settings.schema_values or self.builder.get(taxonomy.taxonomy_id, taxonomy.version).scope.schema_values
        return view.model_copy(update={"values": values_view.values_line(self.runs, taxonomy.taxonomy_id, taxonomy.version, switch, runs)})

    def layer(self, taxonomy: Taxonomy, runs: list[RunManifest] | None = None) -> Layer | None:
        """The open review of the version, to put on its list."""
        runs = self.runs_of(taxonomy) if runs is None else runs
        return self.reviews.layer(taxonomy, self.applied.get(taxonomy.taxonomy_id, taxonomy.version), runs, self.settings.evidence_max_chunks)

    def ratings(self, taxonomy: Taxonomy, layer: Layer | None = None) -> list[ratings.CompanyRating]:
        """The ratings of the list: without the companies an applied filter left out, and with the answers of an open review."""
        return ratings.ratings_now(
            self.runs, self.runs_of(taxonomy), ratings.workspace_of(self.workspaces, taxonomy), self.left_out(taxonomy), self.links(taxonomy),
            layer or self.layer(taxonomy))

    def primed(self, taxonomy: Taxonomy) -> tuple[Layer, list[ratings.CompanyRating]]:
        """The open review with its changes worked out, and the draft they come from. 404 without an open review."""
        layer = self.layer(taxonomy)
        if layer is None:
            raise HTTPException(404, "Review not found")
        draft = ratings.draft_ratings(
            self.runs, self.runs_of(taxonomy), ratings.workspace_of(self.workspaces, taxonomy), self.left_out(taxonomy), self.links(taxonomy), layer.cut_off)
        layer.overlay(draft)
        return layer, draft

    def ratings_before_filter(self, taxonomy: Taxonomy) -> list[ratings.CompanyRating]:
        layer = self.layer(taxonomy)
        return ratings.ratings_before_filter(
            self.runs, self.runs_of(taxonomy), ratings.workspace_of(self.workspaces, taxonomy), self.links(taxonomy), layer.cut_off if layer else None)

    def values_reading(self, taxonomy: Taxonomy) -> values.ThemeValues:
        return values.ThemeValues(self.settings, self.runs, taxonomy)

    def values_switch(self, taxonomy: Taxonomy) -> bool:
        runs = self.runs_of(taxonomy)
        return self.builder.get(taxonomy.taxonomy_id, taxonomy.version).scope.schema_values or bool(runs and runs[0].params.get("schema_values"))

    def locked(self, taxonomy: Taxonomy) -> bool:
        """The ratings wait for approval or are approved: the values answer from the copy of the submitted list."""
        return ratings.workspace_of(self.workspaces, taxonomy).lifecycle_state in ("in_review", "ratified")

    def live_values(self, taxonomy: Taxonomy) -> tuple[values_view.ThemeValuesView, values.Plan]:
        """The values with what a person decided, and the companies they are for."""
        doc = ValueStore(self.dsn).get(taxonomy.taxonomy_id)
        return values_view.values_and_plan(self.values_reading(taxonomy), self.values_switch(taxonomy), doc)

    def live_classification(self, taxonomy: Taxonomy, view: values_view.ThemeValuesView, plan: values.Plan) -> ClassificationView:
        limits = LimitStore(self.dsn).get(taxonomy.taxonomy_id, taxonomy.version)
        if not values_review.read_something(view):
            return off_classification(limits)
        layer = self.layer(taxonomy)
        key = builder_key(taxonomy.taxonomy_id, taxonomy.version)
        waiting = values_review.company_open(self.ratings(taxonomy, layer), ClearStore(self.dsn).get(key), clear.decided_in(layer))
        activities = self.values_reading(taxonomy).activities_of(plan.ratings)
        return classify(view, plan.ratings, activities, limits, waiting)

    def submitted_copy(self, taxonomy: Taxonomy) -> values_review.Snapshot | None:
        return values_review.SnapshotStore(self.dsn).get(ratings.workspace_of(self.workspaces, taxonomy).values_copy)

    def shown_values(self, taxonomy: Taxonomy) -> values_view.ThemeValuesView:
        """What `GET …/values` shows: the copy of the submitted list while the ratings wait or are approved, else the live values."""
        if self.locked(taxonomy):
            copy = self.submitted_copy(taxonomy)
            return copy.view if copy else values_review.off_view()
        return self.live_values(taxonomy)[0]

    def shown_classification(self, taxonomy: Taxonomy) -> ClassificationView:
        """What `GET …/classification` shows: the copy of the submitted list while the ratings wait or are approved, else the live Classification."""
        if self.locked(taxonomy):
            copy = self.submitted_copy(taxonomy)
            return copy.classification if copy else off_classification(LimitStore(self.dsn).get(taxonomy.taxonomy_id, taxonomy.version))
        return self.live_classification(taxonomy, *self.live_values(taxonomy))

    def value_counts(self, taxonomy: Taxonomy) -> tuple[int, int]:
        """Doubtful values nobody decided and clear ones nobody approved; none once the list is submitted or when no value was read."""
        if self.locked(taxonomy) or not values.values_runs(self.runs, taxonomy.taxonomy_id):
            return 0, 0
        return values_review.open_counts(self.live_values(taxonomy)[0])

    def state(self, taxonomy: Taxonomy) -> ThemeState:
        runs, workspace = self.runs_of(taxonomy), ratings.workspace_of(self.workspaces, taxonomy)
        key = (taxonomy.taxonomy_id, taxonomy.version)
        layer, record = self.layer(taxonomy, runs), self.builder.get(*key)
        rows = ratings.ratings_now(self.runs, runs, workspace, self.left_out(taxonomy), self.links(taxonomy), layer)
        approvals = ClearStore(self.dsn).get(builder_key(*key))
        doubtful, unapproved = self.value_counts(taxonomy)
        counts = clear.counts(rows, ratings.ratings_state(workspace, record), approvals, clear.decided_in(layer))
        return overview.theme_state(
            taxonomy, record, rd_lab.box_counts().get(key, (0, 0)), runs[0] if runs else None, rows, workspace, self.reviews.info(taxonomy.taxonomy_id),
            SchemaRegistry(self.dsn), layer.undecided() if layer else 0, (counts[0] + unapproved, counts[1]), doubtful)

    def propose(self, taxonomy: Taxonomy, instruction: str) -> ThemeState:
        proposals.start(self.dsn, self.builder, taxonomy, instruction, self.settings)
        return self.state(taxonomy)


def bench(
    settings: Settings = Depends(settings_dep), taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
    workspaces: rd_lab.ThemeWorkspaceStore = Depends(get_workspace_store), runs: RunStore = Depends(get_run_store),
    user: Principal = Depends(current_user),
) -> Bench:
    dsn = require_dsn(settings)
    builder = BuilderStore(dsn)
    return Bench(settings, dsn, taxonomies, builder, workspaces, runs, user, AppliedStore(dsn), Reviews(dsn, taxonomies, workspaces, builder, runs))


@dataclass
class ThemeBench:
    """The bench with the theme version of the address."""

    b: Bench
    taxonomy: Taxonomy

    def approved(self) -> Taxonomy:
        if self.taxonomy.status != TaxonomyStatus.RATIFIED:
            raise HTTPException(409, "The theme is not approved yet.")
        return self.taxonomy


def theme_bench(taxonomy_id: str, version: int, b: Bench = Depends(bench)) -> ThemeBench:
    return ThemeBench(b, b.theme(taxonomy_id, version))


def _check_files(sources: list[BuilderSource], settings: Settings) -> None:
    """A source file must be one that `POST /api/authority-taxonomy/uploads` stored."""
    for source in sources:
        if source.file is not None and file_inside(source.file, settings.documents_dir / "_authority") is None:
            raise HTTPException(422, f"Upload {source.title} again: the file is not there.")


# --- the list and step 1, Theme Graph ----------------------------------------------------------------------------


def _source_of(b: Bench, portfolios: PostgresPortfolioStore) -> Callable[[str], tuple[str, int | None] | None]:
    """The name and the number of companies of a chosen index or portfolio, each read once for the list of themes. A source that
    cannot be read leaves its two fields empty: the list of themes loads without them."""
    universes = b.settings.runs_dir / "_universes"
    names: dict[str, str] | None = None
    found: dict[str, tuple[str, int | None] | None] = {}

    def source_of(source_id: str) -> tuple[str, int | None] | None:
        nonlocal names
        if names is None:  # read at the first theme that has an index
            try:
                names = {s.source_id: s.name for s in rd_lab.collect_universe_sources(portfolios.list_holders(), portfolios.list_portfolios(), universes).sources}
            except Exception:
                logger.warning("The index list could not be read for the list of themes.", exc_info=True)
                names = {}
        if source_id not in found:
            try:
                found[source_id] = (names[source_id], len(source_companies(portfolios, universes, source_id))) if source_id in names else None
            except (rd_lab.UnknownUniverseSource, ClientInputError):
                found[source_id] = None
        return found[source_id]
    return source_of


@router.get("/themes", response_model=list[ThemeState])
def themes(b: Bench = Depends(bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> list[ThemeState]:
    everything = b.runs.list_runs_of("theme", values.RUN_TYPE)  # one statement for both
    with_values = {m.params.get("taxonomy_id") for m in everything if m.run_type == values.RUN_TYPE}  # only a theme with a run of values has values to decide
    return overview.all_themes(
        b.taxonomies, b.builder, b.workspaces, b.runs, b.applied, b.reviews, b.settings.evidence_max_chunks, SchemaRegistry(b.dsn), _source_of(b, portfolios), ClearStore(b.dsn),
        lambda t: b.value_counts(t) if t.taxonomy_id in with_values else (0, 0), [m for m in everything if m.run_type == "theme"])


@router.post("/themes", status_code=201, response_model=ThemeState)
def create(body: Description, b: Bench = Depends(bench)) -> ThemeState:
    """A new theme from the form; the boxes around its activities are proposed in the background."""
    _check_files(body.sources, b.settings)
    return b.propose(describe.create_theme(b.taxonomies, b.builder, body, b.user.user_id), "")


@router.post("/themes/extend", status_code=201, response_model=ThemeState)
def extend(body: ExtendIn, b: Bench = Depends(bench)) -> ThemeState:
    base = b.theme(body.taxonomy_id, body.version)
    return b.propose(describe.extend_theme(b.taxonomies, b.builder, base, body.name, b.user.user_id), body.instruction)


@router.get("/themes/{taxonomy_id}/{version}", response_model=ThemeState)
def theme(t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    return t.b.state(t.taxonomy)


@router.put("/themes/{taxonomy_id}/{version}", response_model=ThemeState)
def rebuild(body: Description, t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    """Saves the form of a draft and proposes the boxes that are missing now."""
    _check_files(body.sources, t.b.settings)
    return t.b.propose(describe.change_theme(t.b.taxonomies, t.b.builder, t.taxonomy, body, t.b.user.user_id), "")


@router.post("/themes/{taxonomy_id}/{version}/versions", status_code=201, response_model=ThemeState)
def start_version(body: InstructionIn, t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    return t.b.propose(describe.new_version(t.b.taxonomies, t.b.builder, t.taxonomy, t.b.user.user_id), body.instruction)


# --- step 2, Activities ------------------------------------------------------------------------------------------


@router.post("/themes/{taxonomy_id}/{version}/boxes/{node_id}", response_model=ThemeState)
def decide_box(node_id: str, body: BoxDecisionIn, t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    approval.decide_box(t.taxonomy, t.b.builder, node_id, body.decision, body.reason, t.b.user.user_id)
    return t.b.state(t.taxonomy)


@router.put("/themes/{taxonomy_id}/{version}/boxes/{node_id}/words", response_model=GraphNode)
def set_box_words(node_id: str, body: WordsIn, t: ThemeBench = Depends(theme_bench)) -> GraphNode:
    """Replaces the search words of an activity box of a draft; the box keeps its status."""
    return approval.set_words(t.b.taxonomies, t.b.builder, t.taxonomy, node_id, body.words)


@router.post("/themes/{taxonomy_id}/{version}/submit", response_model=ThemeState)
def submit(t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    approval.submit_theme(t.taxonomy, t.b.builder, t.b.user.user_id)
    return t.b.state(t.taxonomy)


@router.post("/themes/{taxonomy_id}/{version}/take-back", response_model=ThemeState)
def take_back(t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    approval.take_back(t.taxonomy, t.b.builder, t.b.user.user_id)
    return t.b.state(t.taxonomy)


@router.post("/themes/{taxonomy_id}/{version}/send-back", response_model=ThemeState)
def send_back(body: SendBackIn, t: ThemeBench = Depends(theme_bench), user: Principal = Depends(require_role("approver"))) -> ThemeState:
    approval.send_back(t.taxonomy, t.b.builder, user.user_id, body.submission, body.reason)
    return t.b.state(t.taxonomy)


@router.post("/themes/{taxonomy_id}/{version}/approve", response_model=ThemeState)
def approve(body: ApproveIn, t: ThemeBench = Depends(theme_bench), user: Principal = Depends(require_role("approver"))) -> ThemeState:
    """Approves the theme, then saves its schema as a draft; an approver releases it on the Theme Machine."""
    return t.b.state(approval.approve_theme(t.b.taxonomies, t.b.builder, SchemaRegistry(t.b.dsn), t.taxonomy, user.user_id, body.submission, user.approves_own))


# --- step 3, Schema ----------------------------------------------------------------------------------------------


@router.get("/themes/{taxonomy_id}/{version}/schema", response_model=DataPointSchema | None)
def schema(t: ThemeBench = Depends(theme_bench)) -> DataPointSchema | None:
    return _released_schema(t)


def _released_schema(t: ThemeBench) -> DataPointSchema | None:
    """The newest released schema of the version, also after a change in the Schema Workbench; null when there is none."""
    try:
        return SchemaRegistry(t.b.dsn).latest_released(schema_id_for(t.taxonomy.taxonomy_id, t.taxonomy.version))
    except KeyError:
        return None


@router.post("/themes/{taxonomy_id}/{version}/schema", response_model=DataPointSchema)
def build_schema(t: ThemeBench = Depends(theme_bench)) -> DataPointSchema:
    """The released schema; for a theme that was approved before themes got one, it is generated now."""
    return approval.ensure_schema(t.taxonomy, SchemaRegistry(t.b.dsn), t.b.user.user_id)


def _draft_of(t: ThemeBench) -> schema_draft.Draft:
    return schema_draft.Draft(schema_draft.Theme(t.taxonomy), SchemaRegistry(t.b.dsn), ChoiceStore(t.b.dsn))


@router.get("/themes/{taxonomy_id}/{version}/schema-draft", response_model=schema_draft.SchemaDraftView)
def get_schema_draft(t: ThemeBench = Depends(theme_bench)) -> schema_draft.SchemaDraftView:
    """The newest schema of the theme in four groups of values, with what is on for all activities and for each one."""
    return schema_draft.view(_draft_of(t))


@router.put("/themes/{taxonomy_id}/{version}/schema-draft", response_model=schema_draft.SchemaDraftView)
def change_schema_draft(
    body: schema_draft.SchemaDraftChange, t: ThemeBench = Depends(theme_bench), _: Principal = Depends(require_role("analyst")),
) -> schema_draft.SchemaDraftView:
    """One change to the draft, saved at once: a preset, values for all activities, values or a reset for one, or the source."""
    return schema_draft.view(schema_draft.change(schema_draft.Theme(t.taxonomy), SchemaRegistry(t.b.dsn), body))


class SchemaDraftDiscard(_Body):
    choice_version: int


@router.post("/themes/{taxonomy_id}/{version}/schema-draft/discard", response_model=schema_draft.SchemaDraftView)
def discard_schema_draft(
    body: SchemaDraftDiscard, t: ThemeBench = Depends(theme_bench), _: Principal = Depends(require_role("analyst")),
) -> schema_draft.SchemaDraftView:
    """Goes back to the newest approved version of the schema."""
    return schema_draft.view(schema_draft.discard(schema_draft.Theme(t.taxonomy), SchemaRegistry(t.b.dsn), body.choice_version))


class StandardRulesAdded(_Body):
    draft: schema_draft.SchemaDraftView
    added: int


@router.post("/themes/{taxonomy_id}/{version}/schema-draft/standard-rules", response_model=StandardRulesAdded)
def add_standard_rules(t: ThemeBench = Depends(theme_bench), _: Principal = Depends(require_role("analyst"))) -> StandardRulesAdded:
    """Adds the standard rules and the entries of the template that a schema from before lacks, as one draft; stores nothing when none is missing."""
    draft, added = schema_draft.add_standard_rules(schema_draft.Theme(t.taxonomy), SchemaRegistry(t.b.dsn))
    return StandardRulesAdded(draft=schema_draft.view(draft), added=added)


# --- step 4, Companies -------------------------------------------------------------------------------------------


def _scope_companies(t: ThemeBench, portfolios: PostgresPortfolioStore, *, required: bool = False) -> list[CompanyRef]:
    """The companies of the chosen index or portfolio. With `required`, no choice, or a list that was removed since, is a 409."""
    scope = t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope
    listed = None
    if scope.source_id is not None:
        with suppress(rd_lab.UnknownUniverseSource):  # the list was removed since it was chosen
            listed = source_companies(portfolios, t.b.settings.runs_dir / "_universes", scope.source_id)
    if listed is None:
        if required:
            raise HTTPException(409, "Choose an index or portfolio first.")
        return []
    with transaction(t.b.dsn) as session:
        return with_registry_ids(session, listed)  # an index names a company only by id; the SEC finds it by its CIK


def _search_words(t: ThemeBench) -> dict[str, list[str]]:
    """The search words of each activity, as a run uses them: its own and, with a schema, the words the schema adds."""
    schema = _released_schema(t)
    choice = choice_of_schema(t.b.dsn, schema.schema_id, schema.version) if schema else None
    theme = t.taxonomy.theme
    return {a.activity_id: list(dict.fromkeys([*a.seed_keywords, *(funnel_query(theme, a, schema, choice).extra_keywords if schema else ())]))
            for a in theme.activities}


def _listing(t: ThemeBench, portfolios: PostgresPortfolioStore, *, required: bool = False) -> tuple[ThemeCompanies, Rated]:
    """The company list with the saved filters, and the ratings it was made with."""
    scope = t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope
    refs = _scope_companies(t, portfolios, required=required)
    rated = Rated(t.b.ratings_before_filter(t.taxonomy), [c.company_id for c in refs])
    opened = t.b.reviews.open_of(t.taxonomy)
    listed = company_list(
        refs, scope, rated, t.b.applied.get(t.taxonomy.taxonomy_id, t.taxonomy.version), documents_dir=t.b.settings.documents_dir,
        esef=t.b.settings.esef_enabled, activities=len(t.taxonomy.theme.activities), reported_revenue_default=t.b.settings.theme_revenue_share_enabled,
        words=_search_words(t), cut_off=opened.cut_off if opened else None, taxonomy_id=t.taxonomy.taxonomy_id,
        models=_mode_models(t.b.settings), small_models_tuned=thresholds_for(t.taxonomy.theme.theme_id, t.b.settings.funnel_thresholds_path, tuned_only=True) is not None)
    if t.b.runs_of(t.taxonomy):  # a version with a run has chosen its search
        listed = listed.model_copy(update={"scope": listed.scope.model_copy(update={"search_chosen": True})})
    activity_ids = [a.activity_id for a in t.taxonomy.theme.activities]
    listed = listed.model_copy(update={"value_calls_per_activity": values.calls_per_activity(_released_schema(t), t.taxonomy.taxonomy_id, activity_ids, extraction_profile.calls_for(t.b.settings, t.taxonomy.taxonomy_id))})
    return listed, rated


def _mode_models(settings: Settings) -> dict[str, ModeModels]:
    """The model that reads and the model that checks, for each mode: `normal` is what the app uses."""
    return {name: ModeModels(reads=settings.llm_model if name == "normal" else mode.llm_model, checks=settings.llm_verifier_model if name == "normal" else mode.llm_verifier_model)
            for name, mode in MODES.items()}


@router.get("/themes/{taxonomy_id}/{version}/companies", response_model=ThemeCompanies)
def companies(t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ThemeCompanies:
    return _listing(t, portfolios)[0]


def _set_scope(t: ThemeBench, change: Callable[[CompanyScope], CompanyScope]) -> None:
    t.b.builder.change(t.taxonomy.taxonomy_id, t.taxonomy.version, lambda r: setattr(r, "scope", change(r.scope)))


@router.get("/themes/{taxonomy_id}/{version}/companies/coverage", response_model=list[Coverage])
def companies_coverage(t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> list[Coverage]:
    """What ARP has of each company of the index, whatever the filters say."""
    return coverage(_scope_companies(t, portfolios), t.b.settings.documents_dir, t.b.settings.esef_enabled)


@router.put("/themes/{taxonomy_id}/{version}/companies", response_model=ThemeCompanies)
def choose_companies(
    scope: CompanyScope, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store),
) -> ThemeCompanies:
    _set_scope(t, lambda _: scope)
    return companies(t, portfolios)


def _keep_applied(t: ThemeBench, listed: ThemeCompanies, rated: Rated) -> None:
    t.b.applied.put(t.taxonomy.taxonomy_id, t.taxonomy.version, listed.scope, applied_entries(listed, rated))


@router.post("/themes/{taxonomy_id}/{version}/companies/apply", response_model=ThemeCompanies)
def apply_filters(t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ThemeCompanies:
    """Keeps the list the saved filters give, without a run: from now on Results shows the companies that pass."""
    t.b.reviews.guard(t.taxonomy)
    taxonomy = _idle_theme(t)
    _scope_companies(t, portfolios, required=True)
    ratings.open_for_run(t.b.workspaces, t.b.builder, taxonomy, t.b.user.user_id)
    _keep_applied(t, *_listing(t, portfolios))
    return companies(t, portfolios)


@router.get("/profiles", response_model=list[ThemeProfile])
def profiles(b: Bench = Depends(bench)) -> list[ThemeProfile]:
    return SavedProfiles(b.dsn).list()


@router.post("/themes/{taxonomy_id}/{version}/save-profile", response_model=ThemeProfile)
def save_profile(body: SaveSettingsIn, t: ThemeBench = Depends(theme_bench)) -> ThemeProfile:
    """Saves the settings of this theme under a name. A taken name is a 409 unless `replace` is set."""
    saved = SavedProfiles(t.b.dsn).save(body.name, t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope, t.b.user.name, replace=body.replace)
    _set_scope(t, lambda s: s.model_copy(update={"profile": body.name}))
    return saved


@router.post("/themes/{taxonomy_id}/{version}/use-profile", response_model=ThemeCompanies)
def use_profile(body: SavedNameIn, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ThemeCompanies:
    """Puts the settings of a saved profile on this theme; its index and the companies to check anyway stay."""
    profile = SavedProfiles(t.b.dsn).get(body.name)
    if profile is None:
        raise HTTPException(404, "Profile not found")
    _set_scope(t, lambda s: s.model_copy(update={**profile.settings.model_dump(), "profile": profile.name, "search_chosen": True}))
    return companies(t, portfolios)


@router.get("/studies", response_model=list[ThemeStudy])
def studies(b: Bench = Depends(bench)) -> list[ThemeStudy]:
    return SavedStudies(b.dsn, b.taxonomies).list()


@router.post("/themes/{taxonomy_id}/{version}/save-study", response_model=ThemeStudy)
def save_study(body: SaveSettingsIn, t: ThemeBench = Depends(theme_bench)) -> ThemeStudy:
    """Saves this theme with its index and settings under a name, to load again for the next quarter."""
    scope = t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope
    saved = SavedStudies(t.b.dsn, t.b.taxonomies).save(body.name, t.taxonomy.taxonomy_id, scope, t.b.user.name, replace=body.replace)
    _set_scope(t, lambda s: s.model_copy(update={"study": body.name}))
    return saved


@router.post("/use-study", response_model=StudyOpened)
def use_study(body: SavedNameIn, b: Bench = Depends(bench)) -> StudyOpened:
    """Puts a study's index and settings on the newest approved version of its theme."""
    study = SavedStudies(b.dsn, b.taxonomies).get(body.name)
    if study is None:
        raise HTTPException(404, "Study not found")
    if study.version is None:
        raise HTTPException(409, "This theme has no approved version.")
    chosen = {**study.settings.model_dump(), "source_id": study.source_id, "check_anyway": study.check_anyway, "profile": study.profile, "study": study.name, "search_chosen": True}
    b.builder.change(study.taxonomy_id, study.version, lambda r: setattr(r, "scope", r.scope.model_copy(update=chosen)))
    return StudyOpened(taxonomy_id=study.taxonomy_id, version=study.version)


@router.get("/themes/{taxonomy_id}/{version}/stages", response_model=Stages | None)
def stages(t: ThemeBench = Depends(theme_bench)) -> Stages | None:
    """How the list came about: for each company of the version's runs where it stopped and why, or its outcome. Null before the first run."""
    return theme_stages(t.b.runs, t.b.runs_of(t.taxonomy), t.b.ratings(t.taxonomy), t.b.applied.get(t.taxonomy.taxonomy_id, t.taxonomy.version),
                        only_index=t.b.reviews.reviewed(t.taxonomy))


@router.get("/themes/{taxonomy_id}/{version}/run", response_model=RunView | None)
def run(t: ThemeBench = Depends(theme_bench)) -> RunView | None:
    """The newest run of the version, company by company; null before the first one."""
    return t.b.newest_run(t.taxonomy)


@router.get("/themes/{taxonomy_id}/{version}/runs", response_model=list[ThemeRunSummary])
def runs(t: ThemeBench = Depends(theme_bench)) -> list[ThemeRunSummary]:
    """Every run of the version, newest first."""
    found = t.b.runs_of(t.taxonomy)
    read = t.b.runs.count_matches_with([r.run_id for r in found], NOT_READ)
    return [run_summary(r, read.get(r.run_id, 0)) for r in found]


@router.get("/themes/{taxonomy_id}/{version}/run-plan", response_model=ThemeRunPlan)
def plan_of_run(t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ThemeRunPlan:
    """What the dialog "Start run" shows: the companies each choice reads, the calls and cost of a company, the limit and the schema."""
    listed, rated = _listing(t, portfolios)
    scope = listed.scope
    alike = runs_that_count(t.b.runs.list_runs("theme"), scope, listed.search)
    runs_here = t.b.runs_of(t.taxonomy)
    newest = run_view(t.b.runs, runs_here[0], rated.ratings, t.b.settings.evidence_max_chunks, t.b.left_out(t.taxonomy)) if runs_here else None
    return ThemeRunPlan(
        scopes=scopes_of(listed.rows, scope, rated, newest), calls_per_company=calls_per_company(listed.activities, scope),
        cost_per_company_usd=cost_per_company(alike, t.b.runs.count_matches_with([r.run_id for r in alike], WITHOUT_REPORT)), cost_limit_usd=cost_limit(runs_here[0] if runs_here else None),
        schema_version=approval.released_schema_version(t.taxonomy, SchemaRegistry(t.b.dsn)))


class ContinueIn(_Body):
    cost_limit_usd: float | None = Field(default=None, gt=0, description="The new limit; null: no limit. Left out: the limit of the run stays.")


@router.post("/themes/{taxonomy_id}/{version}/run/continue", response_model=RunView)
async def continue_run(body: ContinueIn | None = None, t: ThemeBench = Depends(theme_bench)) -> RunView:
    """Goes on with the newest run, if it was stopped or failed: it reads the companies that are left."""
    body = body or ContinueIn()
    newest = next(iter(t.b.runs_of(t.taxonomy)), None)
    if newest is None or run_state(newest) not in ("stopped", "failed"):
        raise HTTPException(409, "There is no stopped run to continue.")
    if values.going(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version):
        raise HTTPException(409, values.READING_VALUES)
    limit = body.cost_limit_usd if "cost_limit_usd" in body.model_fields_set else newest.params.get("cost_limit_usd")
    if limit is not None and limit <= newest.estimated_cost_usd:
        raise HTTPException(422, f"The run has already cost {newest.estimated_cost_usd:.2f} USD. Set a higher limit.")
    jobs = JobManager(t.b.runs)
    jobs.continue_run(newest.run_id, limit)
    restart_run(t.b.runs, newest.run_id)
    try:
        enqueue_new_run(t.b.runs, newest.run_id, t.b.settings, mode="resume")
    except RunBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    return await run_in_threadpool(t.b.newest_run, t.taxonomy)


def _idle_theme(t: ThemeBench) -> Taxonomy:
    """The approved theme, when no run of it is going."""
    taxonomy, runs = t.approved(), t.b.runs_of(t.taxonomy)
    if runs and runs[0].status in (JobStatus.PENDING, JobStatus.RUNNING):
        raise HTTPException(409, "A run of this theme is going already. Wait until it is done, or stop it.")
    return taxonomy


def _scope_for_run(t: ThemeBench, body: RunIn) -> CompanyScope:
    """The saved scope; with `retry` its settings are the ones the newest run used. A `company_reading` in the request counts first."""
    scope = t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope
    if body.retry:
        runs = t.b.runs_of(t.taxonomy)
        if not runs:
            raise HTTPException(409, "There is no run to repeat.")
        used = run_settings(runs[0], t.b.settings.evidence_max_chunks)
        scope = scope.model_copy(update={"search_words": used.search_words, "passages": used.passages, "reported_revenue": used.reported_revenue,
                                         "company_reading": used.company_reading, "link_types": used.link_types,
                                         "models": used.models, "whole_report": used.whole_report, "find_in": used.find_in,
                                         "schema_values": used.schema_values})
    return scope if body.company_reading is None else scope.model_copy(update={"company_reading": body.company_reading})


def _wide_search(t: ThemeBench, scope: CompanyScope, companies: list[CompanyRef], retry: bool) -> WideSearch:
    """The ways of the run. With `retry` they are the ones of the run that is repeated, with its hits; else they come from the saved scope, and
    the hits are worked out for the run's companies now."""
    if retry:
        newest = t.b.runs_of(t.taxonomy)[0]
        return WideSearch.from_params(newest.params).model_copy(update={"meaning_from": newest.run_id})
    rated = Rated(t.b.ratings_before_filter(t.taxonomy), [c.company_id for c in companies])
    hits, _ = hits_of(companies, rated, scope, _search_words(t), t.taxonomy.taxonomy_id)
    return WideSearch(
        can_find=scope.can_find, must_match=scope.must_match, meaning_top=scope.meaning_top, small_models=scope.small_models,
        code_must_match=bool(scope.industry_codes) and "code" not in scope.can_find, check_anyway=scope.check_anyway,
        find_in=scope.find_in, near_words=scope.near_words, whole_report=scope.whole_report,
        hits={company: _chosen_places(found, scope.find_in) for company, found in hits.items() if _chosen_places(found, scope.find_in) != Hits()})  # a company without a hit has no entry: the params stay small


def _chosen_places(hits: Hits, find_in: list[str]) -> Hits:
    """The hits without the stored texts of the places the run does not look in: only the chosen ones go into the params."""
    return hits.model_copy(update={name: [] for name, place in (("segment_names", "segments"), ("pages", "pages"), ("earlier", "earlier")) if place not in find_in})


def _meaning_companies(t: ThemeBench, portfolios: PostgresPortfolioStore, wide: WideSearch, known: dict[str, CompanyRef], retry: bool) -> list[CompanyRef]:
    """The companies Similar meaning ranks: every row of the list that has a report, also the ones this run does not read. A repeated run keeps
    the ones of the run it repeats."""
    if "meaning" not in (*wide.can_find, *wide.must_match):
        return []
    if retry:
        return meaning_search.saved_companies(t.b.dsn, t.b.runs_of(t.taxonomy)[0].run_id)
    return [known[row.company_id] for row in _listing(t, portfolios)[0].rows if row.filing and row.company_id in known]


def _search_of_run(t: ThemeBench, scope: CompanyScope, retry: bool) -> str:
    """Which of the three searches the run is; a repeated run keeps the one of the run it repeats."""
    return (t.b.runs_of(t.taxonomy)[0].params.get("search") if retry else None) or search_of(scope)


def _cut_off(t: ThemeBench, retry: bool) -> date | None:
    """The cut-off of the open review; a repeated run keeps the one of the run it repeats."""
    if retry:
        stored = t.b.runs_of(t.taxonomy)[0].params.get("cut_off")
        return date.fromisoformat(stored) if stored else None
    opened = t.b.reviews.open_of(t.taxonomy)
    return date.fromisoformat(opened.cut_off) if opened and opened.cut_off else None


def _run_request(t: ThemeBench, portfolios: PostgresPortfolioStore, body: RunIn) -> RunRequest:
    """Checks the choice, builds a missing schema and opens approved ratings again."""
    t.b.reviews.guard(t.taxonomy)
    if values.going(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version):
        raise HTTPException(409, values.READING_VALUES)
    taxonomy = _idle_theme(t)
    runs = t.b.runs_of(t.taxonomy)
    scope = _scope_for_run(t, body)
    known = {c.company_id: c for r in runs[:1] for c in t.b.runs.load_companies(r.run_id) or []}
    known |= {c.company_id: c for c in _scope_companies(t, portfolios)}
    company_ids = body.company_ids
    unknown = [c for c in company_ids if c not in known]
    if unknown:
        raise HTTPException(422, f"Not in the chosen list: {', '.join(unknown[:5])}")
    schema = approval.ensure_schema(taxonomy, SchemaRegistry(t.b.dsn), t.b.user.user_id)
    ratings.open_for_run(t.b.workspaces, t.b.builder, taxonomy, t.b.user.user_id)
    chosen = [known[c] for c in dict.fromkeys(company_ids)]
    wide = _wide_search(t, scope, chosen, body.retry)
    refs = _meaning_companies(t, portfolios, wide, known, body.retry)
    if refs and not body.retry:  # a repeated run has them in the params it copies
        wide = wide.model_copy(update={"meaning_companies": [c.company_id for c in refs]})
    return RunRequest(taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=taxonomy.version, schema_version=schema.version,
                      companies=chosen, company_reading=scope.company_reading, link_types=scope.link_types,
                      search_words=scope.search_words, passages=scope.passages, reported_revenue=scope.reported_revenue,
                      wide_search=wide, meaning_list=refs or None, cut_off=_cut_off(t, body.retry), models=scope.models,
                      cost_limit_usd=body.cost_limit_usd, search=_search_of_run(t, scope, body.retry), schema_values=scope.schema_values)


@router.post("/themes/{taxonomy_id}/{version}/run", status_code=201, response_model=RunView)
async def start_run(
    body: RunIn, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store),
    registry: DocumentSourceRegistry = Depends(get_registry),
) -> RunView:
    """Reads the filings of these companies: ones from the chosen list, or ones an earlier run could not finish. Without `retry`
    the list the filters give is kept, so Results shows the companies that pass."""
    request = await run_in_threadpool(_run_request, t, portfolios, body)
    kept = None if body.retry else await run_in_threadpool(_listing, t, portfolios)
    await start_theme_run_by(request, t.b.settings, t.b.runs, registry, t.b.taxonomies, t.b.user)
    if kept is not None:
        await run_in_threadpool(_keep_applied, t, *kept)
        await run_in_threadpool(_set_scope, t, lambda s: s.model_copy(update={"read_again": False, "search_chosen": True}))
    return await run_in_threadpool(t.b.newest_run, t.taxonomy)


def _rating_of(t: ThemeBench, company_id: str) -> ratings.CompanyRating:
    row = next((r for r in t.b.ratings(t.taxonomy) if r.company_id == company_id), None)
    if row is None:
        raise HTTPException(404, "This company has no rating yet.")
    return row


def _forget_approval(t: ThemeBench, company_id: str) -> None:
    """A person's word on a company replaces the approval of its clear result, and taking the word back does not bring the approval back."""
    ClearStore(t.b.dsn).drop(builder_key(t.taxonomy.taxonomy_id, t.taxonomy.version), lambda c: c == company_id)


def _assign(t: ThemeBench, row: ratings.CompanyRating, decision: str, comment: str) -> None:
    """Records `decision` on every flagged pair of the company."""
    for item in t.b.runs.read_review_queue(row.run_id):
        if item.get("company_id") == row.company_id and not item["item_key"].startswith("isic:"):
            submit_review(t.b.runs, row.run_id, item_key=item["item_key"], decision=decision, principal=t.b.user, edited_value=None, comment=comment)


@router.post("/themes/{taxonomy_id}/{version}/companies/{company_id}/assignment", response_model=ThemeState)
def decide_assignment(company_id: str, body: AssignmentIn, t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    """Decides an unclear company as a whole: every pair of it the run was not sure about. `open` undoes the decision."""
    row = _rating_of(t, company_id)
    if row.decision is None:
        raise HTTPException(409, "The run was sure about this company, so there is nothing to decide.")
    state = ratings.workspace_of(t.b.workspaces, t.taxonomy).lifecycle_state
    if state != "draft":
        raise HTTPException(409, "The ratings were submitted. Take them back before you change an assignment.")
    decision, comment = {
        "belongs": ("approve", "It belongs to the theme"), "left_out": ("reject", "Left out of the theme"), "open": ("escalate", "Decision undone"),
    }[body.decision]
    _assign(t, row, decision, f"{comment}: {body.note}" if body.note and body.decision != "open" else comment)
    _forget_approval(t, company_id)
    return t.b.state(t.taxonomy)


# --- step 5, Results ---------------------------------------------------------------------------------------------


@router.get("/themes/{taxonomy_id}/{version}/ratings", response_model=list[ratings.CompanyRating])
def list_ratings(t: ThemeBench = Depends(theme_bench)) -> list[ratings.CompanyRating]:
    return t.b.ratings(t.taxonomy)


@router.get("/themes/{taxonomy_id}/{version}/ratings/{company_id}/reading", response_model=reading.CompanyReading | None)
def company_reading(company_id: str, t: ThemeBench = Depends(theme_bench)) -> reading.CompanyReading | None:
    """What the run read in the company's report: share of revenue, risks, opportunities and how they are managed. Null without a reading.
    It reads the run named in the rating, so a submitted list keeps its reading."""
    row = _rating_of(t, company_id)
    stored = reading.stored_reading_of(t.b.runs, row.run_id, company_id)
    return reading.view(stored) if stored else None


@router.post("/themes/{taxonomy_id}/{version}/ratings/{company_id}/correction", response_model=ThemeState)
def correct_rating(company_id: str, body: CorrectionIn, t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    row = _rating_of(t, company_id)
    if row.kept:  # a row the review keeps: the level of the draft takes the keep back
        layer, draft = t.b.primed(t.taxonomy)
        t.b.reviews.correct_kept(t.taxonomy, row, body.rating, body.reason, body.non_public, layer, draft, t.b.user.user_id)
        _forget_approval(t, company_id)
        return t.b.state(t.taxonomy)
    workspace = ratings.workspace_of(t.b.workspaces, t.taxonomy)
    if row.decision == "open" and body.rating == "None":
        raise HTTPException(422, "Reject the company instead.")
    if row.decision == "open" and body.rating != "Unclear":  # the level is the person's word that it belongs; the decision comes first so the correction counts
        ratings.ensure_draft(workspace)
        _assign(t, row, "approve", f"{ratings.BY_CORRECTION}: {body.reason}")
        row = _rating_of(t, company_id)
    undoing = row.correction is not None and body.rating == row.correction.before
    ratings.correct(t.b.workspaces, t.taxonomy, row, body.rating, body.reason, body.non_public, t.b.user.user_id)
    if undoing and row.decision == "belongs" and ratings.set_by_correction(t.b.runs, row.run_id, company_id):
        _assign(t, row, "escalate", "Decision undone")
    _forget_approval(t, company_id)
    return t.b.state(t.taxonomy)


@router.post("/themes/{taxonomy_id}/{version}/ratings-submit", response_model=ThemeState)
def submit_ratings(t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    t.b.reviews.guard(t.taxonomy)
    if values.going(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version):
        raise HTTPException(409, values.READING_VALUES)
    layer = t.b.layer(t.taxonomy)
    decided = clear.decided_in(layer)
    key = builder_key(t.taxonomy.taxonomy_id, t.taxonomy.version)

    def submit(approvals: clear.ClearDoc) -> None:
        copy = _values_copy(t) if not t.b.locked(t.taxonomy) and values.values_runs(t.b.runs, t.taxonomy.taxonomy_id) else None
        doubtful, unapproved = values_review.open_counts(copy.view) if copy else (0, 0)
        # the values and kinds of this list, for its export and for the pages while it is submitted
        keep = (lambda submission: values_review.SnapshotStore(t.b.dsn).save(key, submission, copy)) if copy and values_review.read_something(copy.view) else None
        ratings.submit_ratings(
            t.b.workspaces, t.b.builder, t.taxonomy, t.b.runs, t.b.runs_of(t.taxonomy), t.b.user.user_id, t.b.left_out(t.taxonomy), t.b.links(t.taxonomy), layer,
            lambda rows: clear.counts(rows, "draft", approvals, decided)[0] + unapproved, doubtful, keep)

    # nobody takes an approval back or decides a value while the list is submitted
    ValueStore(t.b.dsn).change(t.taxonomy.taxonomy_id, lambda _doc: ClearStore(t.b.dsn).hold(key, submit))
    if layer is not None:  # the changes are fixed from here on
        t.b.reviews.freeze(t.taxonomy, layer.view(None))
    return t.b.state(t.taxonomy)


def _values_copy(t: ThemeBench) -> values_review.Snapshot:
    """The values and the Classification as they stand now, with nothing open that a person could still decide."""
    view, plan = t.b.live_values(t.taxonomy)
    classification = t.b.live_classification(t.taxonomy, view, plan)
    final = [c.model_copy(update={"final": True}) for c in classification.companies]  # submitted: nothing is open any more
    return values_review.Snapshot(view=view, classification=classification.model_copy(update={"companies": final, "preliminary": 0}))


@router.post("/themes/{taxonomy_id}/{version}/ratings-take-back", response_model=ThemeState)
def take_back_ratings(t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    ratings.return_ratings(t.b.workspaces, t.b.builder, t.taxonomy, t.b.user.user_id)
    t.b.reviews.freeze(t.taxonomy, None)
    return t.b.state(t.taxonomy)


@router.post("/themes/{taxonomy_id}/{version}/ratings-send-back", response_model=ThemeState)
def send_back_ratings(body: SendBackIn, t: ThemeBench = Depends(theme_bench), user: Principal = Depends(require_role("approver"))) -> ThemeState:
    ratings.return_ratings(t.b.workspaces, t.b.builder, t.taxonomy, user.user_id, body.submission, body.reason)
    t.b.reviews.freeze(t.taxonomy, None)
    return t.b.state(t.taxonomy)


@router.post("/themes/{taxonomy_id}/{version}/ratings-approve", response_model=ThemeState)
def approve_ratings(
    body: ApproveIn, t: ThemeBench = Depends(theme_bench), user: Principal = Depends(require_role("approver")), snapshots=Depends(get_snapshot_repo),
) -> ThemeState:
    opened = t.b.reviews.open_of(t.taxonomy)
    if opened is not None and opened.changes is None and ratings.workspace_of(t.b.workspaces, t.taxonomy).lifecycle_state == "in_review":
        layer, _ = t.b.primed(t.taxonomy)  # a submit that broke off before it fixed the changes: fixed now, as the approval needs them
        t.b.reviews.freeze(t.taxonomy, layer.view(None))
    ratings.approve_ratings(t.b.workspaces, snapshots, t.taxonomy, user.user_id, body.submission, user.approves_own)
    t.b.reviews.record_approval(t.taxonomy, t.b.applied.get(t.taxonomy.taxonomy_id, t.taxonomy.version), t.b.runs_of(t.taxonomy), t.b.settings.evidence_max_chunks)
    return t.b.state(t.taxonomy)


def _rated_refs(t: ThemeBench) -> dict[str, CompanyRef]:
    """The companies of the list that have a rating, as the runs knew them."""
    rows = [r for r in t.b.ratings(t.taxonomy) if r.rating != "None"]
    listed = {r.company_id for r in rows}
    run_ids = [*(run_.run_id for run_ in t.b.runs_of(t.taxonomy)), *dict.fromkeys(r.run_id for r in rows)]  # a kept row names a run of the last list, maybe of another version
    return {c.company_id: c for run_id in dict.fromkeys(run_ids) for c in t.b.runs.load_companies(run_id) or [] if c.company_id in listed}


def _theme_source(t: ThemeBench, ids: dict[str, UUID], schema: DataPointSchema) -> argus.ProjectSource:
    """The approved list and the schema as a project keeps them. `ids`: the registry id of each rated company."""
    ratings_sent = [argus.ThemeRating(company_id=str(ids[r.company_id]), rating=r.rating, rated_at=r.rated_at,
                                      source=r.source.model_dump() if r.source else None)
                    for r in t.b.ratings(t.taxonomy) if r.company_id in ids]
    return argus.ProjectSource(
        kind="theme", id=f"{t.taxonomy.taxonomy_id}:{t.taxonomy.version}", label=f"{t.taxonomy.name} v{t.taxonomy.version}",
        company_ids=[str(i) for i in dict.fromkeys(ids.values())], ratings=ratings_sent,
        schema_ref=SchemaRef(schema_id=schema.schema_id, version=schema.version), sent_at=datetime.now(UTC).isoformat())


@router.post("/themes/{taxonomy_id}/{version}/export", response_model=rd_lab.RedactedExportResult)
def export(body: ExportIn, t: ThemeBench = Depends(theme_bench)) -> rd_lab.RedactedExportResult:
    refs = _rated_refs(t)
    with transaction(t.b.dsn) as session:
        known = dict(zip(refs, with_registry_ids(session, list(refs.values())), strict=True))
    rows = t.b.ratings(t.taxonomy)
    stored = {run_id: reading.stored_readings(t.b.runs, run_id) for run_id in {r.run_id for r in rows}}
    cells = {r.company_id: reading.export_cells(stored[r.run_id][r.company_id]).model_dump() for r in rows if r.company_id in stored[r.run_id]}
    copy = t.b.submitted_copy(t.taxonomy)
    for company in copy.classification.companies if copy else []:  # the kind and role of the submitted list
        cells.setdefault(company.company_id, {}).update(kind=values_review.KIND_NAMES[company.kind], role=company.role)
    return ratings.export_ratings(ratings.workspace_of(t.b.workspaces, t.taxonomy), t.taxonomy, rows, known, body.audience, cells)


@router.post("/themes/{taxonomy_id}/{version}/send", response_model=ThemeState)
def send_to_project(t: ThemeBench = Depends(theme_bench)) -> ThemeState:
    """Hands the companies of the approved list and the theme's schema to the Argus project Themes, where a person takes the theme."""
    taxonomy = t.approved()
    if ratings.workspace_of(t.b.workspaces, taxonomy).lifecycle_state != "ratified":
        raise HTTPException(409, "The ratings are not approved yet.")
    refs = _rated_refs(t)
    with transaction(t.b.dsn) as session:
        ids = {company_id: company_for_ref(session, ref) for company_id, ref in refs.items()}
    missing = [refs[c].name for c, registry_id in ids.items() if registry_id is None]
    if missing:
        raise HTTPException(409, f"Not in the company register, so the project cannot take them: {', '.join(missing[:5])}")
    schema = approval.ensure_schema(taxonomy, SchemaRegistry(t.b.dsn), t.b.user.user_id)
    argus.add_to_project(PROJECT, _theme_source(t, ids, schema), t.b.user.user_id)

    def sent(record) -> None:
        record.sent_at, record.sent_count = datetime.now(UTC).isoformat(), len(ids)

    t.b.builder.change(taxonomy.taxonomy_id, taxonomy.version, sent)
    return t.b.state(taxonomy)


# --- the quarterly review ----------------------------------------------------------------------------------------


class ReviewIn(_Body):
    name: str = Field(min_length=1, max_length=60)
    cut_off: date | None = Field(default=None, description="Reports published after this day are not used.")
    due: date | None = Field(default=None, description="The delivery date; only shown.")
    leave_rule: LeaveRule = "second"


class ReviewChangeIn(_Body):
    """Only the fields that are sent change; `null` clears a date."""

    cut_off: date | None = None
    due: date | None = None
    leave_rule: LeaveRule | None = None


class DecideIn(_Body):
    answers: dict[str, Answer | None] = Field(description="Company id to `accept` or `keep`; null takes a decision back.")


def _to_read(t: ThemeBench, portfolios: PostgresPortfolioStore) -> review_changes.ToRead:
    """What the company list says is left to read, for the page of the review."""
    listed, rated = _listing(t, portfolios)
    reading_rows = [r for r in listed.rows if r.action == "read"]
    new_filings = sum(r.new_filing for r in reading_rows)
    new_companies = sum(rated.of(r.company_id) is None for r in reading_rows)
    return review_changes.ToRead(new_filings=new_filings, new_companies=new_companies, again=len(reading_rows) - new_filings - new_companies, all=len(listed.rows))


def _review_view(t: ThemeBench, portfolios: PostgresPortfolioStore, review_id: str) -> ReviewView:
    review = t.b.reviews.get(t.taxonomy, review_id)
    if review.changes is not None or review.state != "open":
        return t.b.reviews.view(t.taxonomy, review, None)
    layer, _ = t.b.primed(t.taxonomy)
    return t.b.reviews.view(t.taxonomy, review, layer.view(_to_read(t, portfolios)))


@router.get("/themes/{taxonomy_id}/{version}/reviews", response_model=list[ReviewRow])
def list_reviews(t: ThemeBench = Depends(theme_bench)) -> list[ReviewRow]:
    """The reviews of the theme, of all versions, newest first."""
    return t.b.reviews.rows(t.taxonomy.taxonomy_id)


@router.get("/themes/{taxonomy_id}/{version}/first-lists", response_model=list[FirstList])
def list_first_lists(t: ThemeBench = Depends(theme_bench)) -> list[FirstList]:
    """The lists approved without a review, newest first: the first delivery stays reachable once reviews start."""
    return t.b.reviews.first_lists(t.taxonomy.taxonomy_id)


@router.post("/themes/{taxonomy_id}/{version}/reviews", status_code=201, response_model=ReviewView)
def start_review(body: ReviewIn, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ReviewView:
    """Starts a review on this version: it compares the new ratings with the last approved list, and the analyst decides every change."""
    review = t.b.reviews.start(t.taxonomy, t.b.user.user_id, name=body.name, cut_off=body.cut_off, due=body.due, leave_rule=body.leave_rule)
    return _review_view(t, portfolios, review.review_id)


@router.get("/themes/{taxonomy_id}/{version}/reviews/{review_id}", response_model=ReviewView)
def get_review(review_id: str, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ReviewView:
    return _review_view(t, portfolios, review_id)


@router.put("/themes/{taxonomy_id}/{version}/reviews/{review_id}", response_model=ReviewView)
def change_review(
    review_id: str, body: ReviewChangeIn, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store),
) -> ReviewView:
    fields = {k: getattr(body, k) for k in body.model_fields_set if k != "leave_rule" or body.leave_rule is not None}
    t.b.reviews.update(t.taxonomy, review_id, fields)
    return _review_view(t, portfolios, review_id)


@router.post("/themes/{taxonomy_id}/{version}/reviews/{review_id}/decide", response_model=ReviewView)
def decide_review(
    review_id: str, body: DecideIn, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store),
) -> ReviewView:
    t.b.reviews.ensure_changeable(t.b.reviews.get(t.taxonomy, review_id), t.taxonomy)
    layer, _ = t.b.primed(t.taxonomy)
    t.b.reviews.decide(t.taxonomy, review_id, body.answers, layer, t.b.user.user_id)
    answered = {layer.canon(c) for c in body.answers}
    ClearStore(t.b.dsn).drop(builder_key(t.taxonomy.taxonomy_id, t.taxonomy.version), lambda c: layer.canon(c) in answered)
    return _review_view(t, portfolios, review_id)


@router.post("/themes/{taxonomy_id}/{version}/reviews/{review_id}/cancel", response_model=ReviewView)
def cancel_review(review_id: str, t: ThemeBench = Depends(theme_bench), portfolios: PostgresPortfolioStore = Depends(get_portfolio_store)) -> ReviewView:
    """Ends the review: if its last approved list is of this version, that list is the approved one again."""
    t.b.reviews.ensure_changeable(t.b.reviews.get(t.taxonomy, review_id), t.taxonomy)
    layer, _ = t.b.primed(t.taxonomy)
    t.b.reviews.cancel(t.taxonomy, review_id, t.b.user.user_id, layer.view(None))
    return _review_view(t, portfolios, review_id)


# --- step 5, Review: the clear results ---------------------------------------------------------------------------


CHANGED_RESULTS = "The results have changed. Look at them again."


class ClearIn(_Body):
    company_ids: list[str] = Field(default_factory=list, max_length=5000)
    values: list[tuple[str, str]] = Field(default_factory=list, max_length=200_000, description="Clear values by company and field id (spec theme-lab-values).")
    approved: bool

    @model_validator(mode="after")
    def _something(self) -> ClearIn:
        if not self.company_ids and not self.values:
            raise ValueError("Name the companies or the values to approve.")
        return self


def _clear_groups(t: ThemeBench) -> tuple[list[ClearGroup], list[ratings.CompanyRating], Callable[[str], bool], str]:
    layer = t.b.layer(t.taxonomy)
    rows = t.b.ratings(t.taxonomy, layer)
    key, decided = builder_key(t.taxonomy.taxonomy_id, t.taxonomy.version), clear.decided_in(layer)
    return clear.groups(rows, ClearStore(t.b.dsn).get(key), decided), rows, decided, key


@router.get("/themes/{taxonomy_id}/{version}/clear", response_model=list[ClearGroup | ClearValuesGroup])
def clear_results(t: ThemeBench = Depends(theme_bench)) -> list[ClearGroup | ClearValuesGroup]:
    """The results nobody has to decide, in three groups, and the values with a proven quote as a fourth once values were read; a person approves each as a whole."""
    return _clear_all(t, _clear_groups(t)[0])


def _clear_all(t: ThemeBench, groups: list[ClearGroup]) -> list[ClearGroup | ClearValuesGroup]:
    view = t.b.shown_values(t.taxonomy)
    return [*groups, values_review.clear_values(view)] if values_review.read_something(view) else list(groups)


@router.put("/themes/{taxonomy_id}/{version}/clear", response_model=list[ClearGroup | ClearValuesGroup])
def approve_clear_results(body: ClearIn, t: ThemeBench = Depends(theme_bench)) -> list[ClearGroup | ClearValuesGroup]:
    """Approves these companies' or values' clear results, or takes the approval back. 422 if one of them needs a person or has a new result."""
    runs = t.b.runs_of(t.taxonomy)
    if runs and runs[0].status in ratings.UNFINISHED:
        raise HTTPException(409, "The run is not finished, so the list is not complete.")
    draft = lambda: ratings.ensure_draft(ratings.workspace_of(t.b.workspaces, t.taxonomy))  # noqa: E731
    draft()
    _, rows, decided, key = _clear_groups(t)
    store_values = _approve_values(t, body.values, body.approved, draft) if body.values else None  # refuses before anything is stored
    if body.company_ids:
        ClearStore(t.b.dsn).set(key, rows, body.company_ids, body.approved, t.b.user.name, decided, draft)
    if store_values:
        store_values()
    return _clear_all(t, _clear_groups(t)[0])


def _approve_values(t: ThemeBench, pairs: list[tuple[str, str]], approved: bool, guard: Callable[[], None]) -> Callable[[], object]:
    """Approves clear values for the row they were read as, as a decision like any other; taking it back removes it. 422 for a value that was read again
    or decided since. Answers with the step that stores it."""
    view, _ = t.b.live_values(t.taxonomy)
    waiting = {(r.company_id, r.field_id) for r in view.rows if r.status == "clear" and r.decision is None}
    approved_now = {(r.company_id, r.field_id) for r in view.rows if r.approved_by is not None}
    if any(p not in (waiting if approved else approved_now) for p in pairs):
        raise GovernanceError(CHANGED_RESULTS, 422)
    stored = values.Stored.of(t.b.runs, values.values_runs(t.b.runs, t.taxonomy.taxonomy_id))
    at, by = now_iso(), t.b.user.name

    def edit(doc: ValueDoc) -> None:
        for company_id, field_id in pairs:
            read_at = stored.rows[(company_id, field_id)].read_at
            found = values_decisions.decision_for(doc, company_id, field_id, read_at)
            if (found.state if found else None) != (None if approved else "approved"):  # somebody decided it in the meantime
                raise GovernanceError(CHANGED_RESULTS, 422)
            if approved:
                doc.decisions[values_decisions.pair(company_id, field_id)] = values_decisions.StoredDecision(state="approved", by=by, at=at, read_at=read_at)
            else:
                doc.decisions.pop(values_decisions.pair(company_id, field_id), None)

    return lambda: ValueStore(t.b.dsn).change(t.taxonomy.taxonomy_id, edit, guard)
