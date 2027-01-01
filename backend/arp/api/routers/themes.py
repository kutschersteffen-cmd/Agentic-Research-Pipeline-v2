from __future__ import annotations

import asyncio
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from arp.api.auth import Principal, require_role
from arp.api.deps import Limit, Offset, get_registry, get_run_store, get_taxonomy_store, settings_dep
from arp.api.review_endpoints import ReviewDecisionRequest, get_review_queue, submit_review
from arp.api.run_scheduling import schedule_job
from arp.api.saved_universe import CATALOGUE_NOT_UPLOADED, load_saved_universe, saved_universe_file
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.discovery.site_finder import build_web_search_client
from arp.extraction.steps import MODES
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.review_queue import ESTIMATE_OF_TIER, apply_review, latest_decisions
from arp.llm.factory import batch_settings
from arp.research.indirect_exposure.factory import resolve_indirect_exposure_model
from arp.research.pipeline import create_theme_run
from arp.research.rd_exposure.resolver import RDResolverContext
from arp.research.revenue_exposure.catalogue import by_company as catalogue_by_company
from arp.research.revenue_exposure.catalogue import load_catalogue
from arp.research.revenue_exposure.resolver import RevenueResolverContext
from arp.research.risk_mode import build_risk_theme, create_risk_theme_run
from arp.research.taxonomy_schema import THEME_NOT_ALLOWED, ThemeRunRefused, released_run_schema
from arp.research.wide_search import WideSearch
from arp.retrieval import sections
from arp.schemas.common import CompanyRef
from arp.schemas.exposure import upgrade_stored_exposure
from arp.schemas.revenue_exposure import ActivityCatalogueMapping, MetricExposure
from arp.schemas.thematic import CompanyMatch, RiskAssessment, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from arp.storage.xbrl_store import XbrlStore

router = APIRouter(prefix="/api/themes", tags=["themes"])
READING_WITH_BUDGET = "The company reading does not work with a deep-check or field-request budget."
LINKS_WITH_BUDGET = "The type of link does not work with a deep-check or field-request budget."


class RunRequest(BaseModel):
    batch: bool = Field(default=False, description="Run through the Message Batches API: 50% cheaper, slower.")
    theme: ThemeDefinition | None = Field(default=None, description="Refused: theme runs start from a taxonomy version.")
    taxonomy_id: str | None = Field(default=None, description="The saved taxonomy to run; its version's schema must be released.")
    taxonomy_version: int | None = Field(default=None, description="Defaults to the taxonomy's latest version.")
    schema_version: int | None = Field(default=None, ge=1, description="Exact released schema revision within this taxonomy version.")
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None
    use_sample_io: bool = Field(
        default=False,
        description=(
            "Enable the indirect (input-output) exposure tier using the bundled illustrative sample input-output "
            "model. For a real run, set ARP_VALUE_CHAIN_DIR to an `arp io build-full` output instead and leave "
            "this false."
        ),
    )
    revenue_catalogue_path: str | None = Field(
        default=None, description="Server-side path to a structured revenue/capex catalogue CSV."
    )
    catalogue_mapping: list[ActivityCatalogueMapping] | None = Field(
        default=None, description="The reviewed activity->catalogue-label mapping. Required alongside revenue_catalogue_path."
    )
    enable_rd_exposure: bool = Field(
        default=False,
        description=(
            "Enable Method C (R&D-spend-intensity + news-mention scoring, arp/research/rd_exposure/) for "
            "activities whose lifecycle_stage is ideation or innovation -- a supplementary signal for "
            "pre-revenue themes where revenue-percentage scoring doesn't apply. Never short-circuits the "
            "qualitative debate. Off by default."
        ),
    )
    deep_check_budget: int | None = Field(
        default=None, ge=0,
        description=(
            "How many company x activity pairs get the full debate. Every pair is screened first (documents, revenue, "
            "evidence, funnel score); the best-scored pairs still undecided go on, the rest are stored `uncertain` with "
            "`evidence_status` `not_assessed`. Empty: every pair goes on."
        ),
    )
    field_request_budget: int = Field(
        default=0, ge=0,
        description=(
            "How many missing metrics (revenue, CapEx, OpEx, R&D intensity) the run may ask the Argus extraction for, after "
            "the screening phase, in company order. 0: none, and no pair is extracted. The metrics beyond the budget get "
            "the source `budget_exhausted`."
        ),
    )
    search_words: bool = Field(
        default=True, description="False: the model also reads a company whose reports hold none of the search words.")
    passages: int | None = Field(
        default=None, ge=1, le=50, description="Passages the model gets per activity. Empty: the setting `evidence_max_chunks`.")
    reported_revenue: bool | None = Field(
        default=None, description="Whether reported revenue decides the exposure. Empty: the setting `theme_revenue_share_enabled`.")
    company_reading: bool = Field(
        default=False,
        description=(
            "Also read each company's newest annual report for the share of revenue that belongs to the theme, risks, "
            "opportunities and how they are managed (two more model calls per company). Not with a deep-check or "
            "field-request budget."
        ),
    )
    link_types: bool = Field(
        default=False,
        description=(
            "Also name how each company is linked to the theme (makes it, supplies parts, runs it, holds a stake, develops it), "
            "with a quote: one more model call per company. Not with a deep-check or field-request budget."
        ),
    )
    wide_search: WideSearch | None = Field(
        default=None, description="The ways that find a company (spec theme-lab-wide-search); the Theme Builder sets it. Empty: the search words decide.")
    cut_off: date | None = Field(
        default=None, description="Documents published after this day are not used (spec theme-lab-quarterly-review); the Theme Builder sets it from a review.")
    models: Literal["cheap", "normal", "max"] = Field(
        default="normal", description="`normal`: the models of the app; the others run on the two models of the mode of that name (arp/extraction/steps.py MODES).")
    cost_limit_usd: float | None = Field(
        default=None, gt=0, description="The run stops when the companies it has finished cost this much in US dollars; the ones being read finish. Empty: no limit.")
    search: Literal["every", "narrow", "wide"] | None = Field(default=None, description="Which of the three searches the run is; the Theme Builder sets it.")
    schema_values: bool = Field(default=False, description="After the run, also read the values of the schema for the companies in the theme (spec theme-lab-values); the Theme Builder sets it.")
    meaning_list: list[CompanyRef] | None = Field(
        default=None, description="The companies Similar meaning ranks (`wide_search.meaning_companies` names them by id); the Theme Builder sets it.")


def _refuse_budget_with_reading(req: RunRequest) -> None:
    """The company reading and the types of link read a whole report, which a budgeted run does not."""
    if req.deep_check_budget is None and req.field_request_budget == 0:
        return
    if req.company_reading:
        raise HTTPException(400, READING_WITH_BUDGET)
    if req.link_types:
        raise HTTPException(400, LINKS_WITH_BUDGET)


@router.post("/runs")
async def start_theme_run(
    req: RunRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    registry: DocumentSourceRegistry = Depends(get_registry),
    taxonomy_store: TaxonomyStore = Depends(get_taxonomy_store),
) -> dict:
    return await start_theme_run_by(req, settings, run_store, registry, taxonomy_store)


async def start_theme_run_by(
    req: RunRequest, settings: Settings, run_store: RunStore, registry: DocumentSourceRegistry, taxonomy_store: TaxonomyStore,
    started_by: Principal | None = None,
) -> dict:
    """What `POST /runs` does; the Theme Builder also says who started the run."""
    _refuse_budget_with_reading(req)
    settings = batch_settings(settings, req.batch)
    if req.models != "normal":  # the two models of the mode, and nothing else of it
        mode = MODES[req.models]
        settings = settings.model_copy(update={"llm_model": mode.llm_model, "llm_verifier_model": mode.llm_verifier_model})
    reported_revenue = settings.theme_revenue_share_enabled if req.reported_revenue is None else req.reported_revenue
    if req.theme is not None:
        raise HTTPException(400, THEME_NOT_ALLOWED)
    if req.taxonomy_id is None:
        raise HTTPException(400, "Provide `taxonomy_id`.")
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")
    catalogue_path = None
    if req.revenue_catalogue_path:
        catalogue_path = saved_universe_file(req.revenue_catalogue_path, settings)
        if catalogue_path is None:
            raise HTTPException(400, CATALOGUE_NOT_UPLOADED)
    try:
        taxonomy, schema = released_run_schema(
            taxonomy_store, SchemaRegistry(settings.postgres_dsn), req.taxonomy_id, req.taxonomy_version,
            schema_version=req.schema_version,
        )
    except ThemeRunRefused as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    theme = taxonomy.theme
    try:  # the evidence index counts tokens with a model file that comes with the `embeddings` extra
        await asyncio.to_thread(sections._tokenizer)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc

    if bool(req.revenue_catalogue_path) != bool(req.catalogue_mapping):
        raise HTTPException(400, "Provide both revenue_catalogue_path and catalogue_mapping together, or neither.")

    try:
        indirect_model = await run_in_threadpool(resolve_indirect_exposure_model, settings, use_sample=req.use_sample_io)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    revenue_resolver = None
    if catalogue_path is not None:
        catalogue = load_catalogue(catalogue_path)
        revenue_resolver = RevenueResolverContext(
            catalogue_by_company=catalogue_by_company(catalogue),
            mappings=req.catalogue_mapping or [],
            registry=registry,
            settings=settings,
            schema=schema,
            isic_model=indirect_model,
            xbrl_store=XbrlStore(settings.xbrl_dir) if reported_revenue else None,
            extract_enabled=False,  # the run's field-request budget asks for the rest
        )
    elif reported_revenue:
        revenue_resolver = RevenueResolverContext(
            catalogue_by_company={}, mappings=[], registry=registry, settings=settings, schema=schema,
            isic_model=indirect_model, xbrl_store=XbrlStore(settings.xbrl_dir), extract_enabled=False,
        )

    rd_resolver = None
    if req.enable_rd_exposure:
        rd_resolver = RDResolverContext(
            registry=registry,
            settings=settings,
            schema=schema,
            isic_model=indirect_model,
            search_client=build_web_search_client(settings.discovery_user_agent),
            extract_enabled=False,  # the run's field-request budget asks for it
        )

    def _create() -> str:
        return create_theme_run(
            theme, companies, settings, run_store,
            universe_path=req.universe_path,
            use_sample_io=req.use_sample_io,
            revenue_catalogue_path=req.revenue_catalogue_path,
            catalogue_mapping=req.catalogue_mapping,
            enable_rd_exposure=req.enable_rd_exposure,
            taxonomy_id=taxonomy.taxonomy_id,
            taxonomy_version=taxonomy.version,
            extraction_schema=schema,
            deep_check_budget=req.deep_check_budget,
            field_request_budget=req.field_request_budget,
            company_reading=req.company_reading,
            link_types=req.link_types,
            search_words=req.search_words,
            passages=req.passages,
            theme_revenue_share=reported_revenue,
            wide=req.wide_search,
            meaning_refs=req.meaning_list,
            cut_off=req.cut_off.isoformat() if req.cut_off else None,
            model_choice=req.models,
            cost_limit_usd=req.cost_limit_usd,
            search=req.search,
            schema_values=req.schema_values,
        )

    run_id = schedule_job("theme_run", create_fn=_create, settings=settings, run_store=run_store, started_by=started_by)
    return {
        "run_id": run_id,
        "company_count": len(companies),
        "indirect_exposure_enabled": indirect_model is not None,
        "revenue_exposure_enabled": revenue_resolver is not None,
        "rd_exposure_enabled": rd_resolver is not None,
    }


class RiskRunRequest(BaseModel):
    """The stable entry point for Theme Radar 21c: keys change only through a spec that names it."""

    topic: str
    search_terms: list[str]
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None
    batch: bool = False


class RiskRunStarted(BaseModel):
    run_id: str
    theme_id: str
    company_count: int


@router.post("/risk-runs", response_model=RiskRunStarted)
def start_risk_run(
    req: RiskRunRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    registry: DocumentSourceRegistry = Depends(get_registry),
) -> RiskRunStarted:
    settings = batch_settings(settings, req.batch)
    try:
        build_risk_theme(req.topic, req.search_terms)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")

    run_id = schedule_job(
        "risk_theme_run", create_fn=lambda: create_risk_theme_run(req.topic, req.search_terms, companies, settings, run_store),
        settings=settings, run_store=run_store,
    )
    manifest = run_store.load_manifest(run_id)
    return RiskRunStarted(run_id=run_id, theme_id=manifest.params["theme_id"], company_count=len(companies))


class RiskCounts(BaseModel):
    exposed_disclosed: int = 0
    exposed_undisclosed: int = 0
    not_exposed: int = 0
    not_assessed: int = 0


class RiskResults(BaseModel):
    topic: str
    counts: RiskCounts
    results: list[RiskAssessment]


class ThemeResults(BaseModel):
    total: int
    results: list[CompanyMatch]


@router.get("/runs/{run_id}/results", responses={200: {"model": ThemeResults}})  # documented, not validated: stored rows may be older
def get_theme_results(
    run_id: str, offset: Offset = 0, limit: Limit = 200, run_store: RunStore = Depends(get_run_store)
) -> dict:
    rows = run_store.read_results(run_id)
    matches = [m for row in rows for m in row.get("company_matches", [])]
    decisions = latest_decisions(run_store, run_id)
    for m in matches:  # rows stored before OpEx: the model default
        if (rev := m.get("revenue_exposure")) is not None and "opex" not in rev:
            rev["opex"] = MetricExposure().model_dump(mode="json")
        upgrade_stored_exposure(m)
        apply_review(m, decisions.get(f"{m.get('company_id')}:{m.get('activity_id')}"))
    return {"total": len(matches), "results": matches[offset : offset + limit]}


@router.get("/runs/{run_id}/risk", response_model=RiskResults)
def get_theme_risk(run_id: str, run_store: RunStore = Depends(get_run_store)) -> RiskResults:
    """The risk assessments of a risk theme run (`POST /api/themes/risk-runs`), with a count per label."""
    manifest = run_store.load_manifest(run_id)
    if manifest is None or manifest.run_type != "theme" or manifest.params.get("mode") != "risk":
        raise HTTPException(404, "Not a risk run.")
    results = [RiskAssessment.model_validate(row["risk"]) for row in run_store.read_results(run_id) if row.get("risk")]
    counts = RiskCounts()
    for r in results:
        setattr(counts, r.label, getattr(counts, r.label) + 1)
    return RiskResults(topic=manifest.params.get("topic", ""), counts=counts, results=results)


@router.get("/runs/{run_id}/review-queue")
def get_theme_review_queue(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    q = get_review_queue(run_store, run_id)  # sector codes live in the review workbench, with their reviewers hidden
    return {
        "pending": [r for r in q["pending"] if not r["item_key"].startswith("isic:")],
        "decided": [d for d in q["decided"] if not d["item"]["item_key"].startswith("isic:")],
    }


@router.post("/runs/{run_id}/review")
def submit_theme_review(
    run_id: str, req: ReviewDecisionRequest, run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    if req.item_key.startswith("isic:"):
        raise HTTPException(400, "decide sector codes through the review workbench")
    if req.decision == "edit" and (req.edited_value or {}).get("value") not in ESTIMATE_OF_TIER:
        raise HTTPException(422, f"an edit sets the exposure tier: one of {', '.join(ESTIMATE_OF_TIER)}")
    return submit_review(
        run_store, run_id, item_key=req.item_key, decision=req.decision, principal=principal,
        edited_value=req.edited_value, comment=req.comment,
    )
