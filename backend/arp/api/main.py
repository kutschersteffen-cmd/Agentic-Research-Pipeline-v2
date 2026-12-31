from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError

from arp.agent import tool_router
from arp.api.auth import Principal, authorize, check_token_strength, current_user, load_users, require_role
from arp.api.deps import settings_dep
from arp.api.kept_answers import COMPRESS_LEVEL, KeptAnswers
from arp.api.request_limit import RequestSizeLimit
from arp.api.routers import (
    agent,
    agent_audit,
    agent_board,
    agent_export,
    argus,
    argus_calculations,
    argus_profiles,
    argus_project_meetings,
    argus_project_workbench,
    argus_projects,
    argus_saved,
    argus_schedules,
    ask,
    audit_package,
    authority_taxonomy,
    benchmarks,
    bom,
    calibration,
    capabilities,
    climate,
    companies,
    company_gaps,
    company_ledger,
    company_logos,
    company_risks,
    company_stewardship,
    data_hub,
    data_hub_changes,
    data_hub_checks,
    data_hub_master,
    data_library,
    design_studio,
    design_studio_analytics,
    design_studio_send,
    desk,
    discovery,
    documents,
    dossier_research,
    dossiers,
    drivers,
    emerging_themes,
    engagement,
    engagement_desk,
    engagement_desk_case_studies,
    engagement_desk_engagements,
    engagement_desk_figures,
    engagement_desk_letters,
    engagement_desk_report_documents,
    engagement_desk_reports,
    engagement_desk_standards,
    engagement_desk_today,
    engagement_desk_voice,
    engagement_tracker,
    extraction,
    green_bonds,
    holdings,
    identity,
    inbox,
    involvement,
    mcp,
    originals,
    outputs,
    plans,
    portfolio,
    portfolio_workspace,
    presentations,
    preview_hits,
    publish,
    ratings,
    rd_lab_workspace,
    refine,
    reporting,
    research_folders,
    review,
    rfp,
    rule_formulas,
    run_review,
    run_trace,
    runs,
    schema_cases,
    schema_drafts,
    schema_trials,
    schema_versions,
    search,
    sec_data,
    security_master,
    semantic,
    standard_reports,
    stewardship,
    stewardship_case_studies,
    stewardship_voting_builder,
    stewardship_worklist,
    taxonomies,
    taxonomy_researcher,
    theme_builder,
    theme_graph,
    theme_tracking,
    theme_values,
    themes,
    transition_alignment,
    transition_barrier,
    transition_plan,
    transition_projects,
    universe,
    waiting,
    walkthrough,
)
from arp.api.security_headers import SecuredStaticFiles
from arp.api.warm_up import warm_up
from arp.core.errors import ClientInputError, NotConfigured
from arp.db.change_journal import InTheWay
from arp.db.session import require_cutover, require_postgres
from arp.domains.argus.projects.store import ProjectError
from arp.domains.data_hub.public import UnknownPortfolio
from arp.domains.rd_lab.public import GovernanceError, ThemeGraphError, WorkspaceConflictError
from arp.domains.transition.barrier.dataset import check_rule_book
from arp.domains.transition.public import WorkbenchError
from arp.platform.llm.base import ModelTimeout
from arp.platform.semantic import openapi_sdk
from arp.runtime.container import wire as wire_runtime
from arp.schemas.thematic import OLD_FORMAT_MESSAGE
from arp.stewardship.universe import wait_for_fill
from arp.transition_data.benchmarks import check_benchmarks

wire_runtime()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _fill_observations(settings) -> None:
    """Starts `universe.fill_observation_cache` in a thread; start-up waits for it, at most `universe.FILL_WAIT_S`
    (spec workbench-review-fixes). `warm_up` follows in the same thread. Best effort: a failure only leaves the cache cold."""
    from arp.stewardship.universe import start_fill
    from arp.storage.portfolio_store_factory import build_portfolio_store

    try:
        start_fill(build_portfolio_store(settings), (lambda: warm_up(settings)) if settings.warm_up else (lambda: None))
    except Exception:  # noqa: BLE001 -- a cold cache is only slower, never wrong
        logger.warning("Could not fill the observation cache", exc_info=True)


DEV_MODE_WARNING = (
    "ARP_AUTH_MODE=dev: every process on this machine (and every container on dev_trusted_networks) is signed in as an "
    "approver with every grant, no token needed. Fine on your own laptop; anywhere else set ARP_AUTH_MODE=local."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = settings_dep()
    if settings.auth_mode == "dev" and "*" in settings.allowed_origins:
        raise NotConfigured(
            'ARP_AUTH_MODE=dev with "*" in ARP_ALLOWED_ORIGINS lets any website act as the dev approver. '
            "List the real origins in ARP_ALLOWED_ORIGINS, or set ARP_AUTH_MODE=local."
        )
    if settings.auth_mode == "local" and not settings.sandbox_shared_secret:
        raise NotConfigured("ARP_SANDBOX_SHARED_SECRET must be set when ARP_AUTH_MODE=local")
    if settings.auth_mode == "dev":
        logger.warning(DEV_MODE_WARNING)
    check_rule_book()  # an invalid rule book stops startup, naming its first error
    check_benchmarks()  # so does an invalid benchmarks file
    require_postgres(settings)  # Postgres is the system of record: no DSN or no answer, no app
    require_cutover(settings)  # nor on an un-migrated or un-imported database
    settings.ensure_dirs()
    if settings.standins_dir is not None:
        logger.warning("Test stand-ins are ON: web search, fetch and model answers come from %s", settings.standins_dir)
    if settings.auth_mode == "local":
        check_token_strength(load_users(settings.users_file), settings.users_file)  # a bad users file stops startup
    _fill_observations(settings)
    await asyncio.to_thread(wait_for_fill)  # ~2 s on the 2,581-company showcase house, with the compact file
    yield


app = FastAPI(title="Agentic Research Pipeline", version="0.1.0", lifespan=lifespan)
openapi_sdk.register_openapi(app.openapi)  # the Code Mode SDK reads the agent-semantic routes from it (D14)

# Read routes answer from memory while their data is unchanged. First, so innermost: every check below comes before it.
app.add_middleware(KeptAnswers)

# Host check for every route: a host check, not auth. Stops
# DNS rebinding from turning a foreign site into a loopback "dev" caller.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings_dep().trusted_hosts)

# Whole-request size limit: inside CORS (the browser can read the 413), before sign-in and any body read.
app.add_middleware(RequestSizeLimit)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings_dep().allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-RFP-Unapproved"],
)
# The 8 MB stewardship worklist goes compressed when the browser accepts it; event streams are left as they are.
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=COMPRESS_LEVEL)

app.include_router(themes.router, dependencies=[Depends(authorize)])
app.include_router(companies.router, dependencies=[Depends(authorize)])
app.include_router(company_gaps.router, dependencies=[Depends(authorize)])
app.include_router(involvement.router, dependencies=[Depends(authorize)])
app.include_router(involvement.rules_router, dependencies=[Depends(authorize)])
app.include_router(company_ledger.router, dependencies=[Depends(authorize)])
app.include_router(sec_data.router, dependencies=[Depends(authorize)])
app.include_router(extraction.router, dependencies=[Depends(authorize)])
app.include_router(schema_drafts.router, dependencies=[Depends(authorize)])
app.include_router(rule_formulas.router, dependencies=[Depends(authorize)])
app.include_router(schema_trials.router, dependencies=[Depends(authorize)])
app.include_router(preview_hits.router, dependencies=[Depends(require_role("viewer"))])  # POST reads, viewer+
app.include_router(schema_cases.router, dependencies=[Depends(authorize)])
app.include_router(schema_versions.router, dependencies=[Depends(authorize)])
app.include_router(documents.router, dependencies=[Depends(authorize)])
app.include_router(originals.router, dependencies=[Depends(authorize)])
app.include_router(discovery.router, dependencies=[Depends(authorize)])
app.include_router(plans.router, dependencies=[Depends(authorize)])
app.include_router(agent_board.router, dependencies=[Depends(authorize)])
app.include_router(capabilities.router, dependencies=[Depends(authorize)])
app.include_router(mcp.router, dependencies=[Depends(require_role("viewer"))])  # POST reads, viewer+
app.include_router(semantic.router, dependencies=[Depends(authorize)])
app.include_router(semantic.query_router, dependencies=[Depends(require_role("viewer"))])  # POST reads, viewer+
app.include_router(presentations.router, dependencies=[Depends(current_user)])  # own role check, as refine's
app.include_router(agent.router, dependencies=[Depends(authorize)])
app.include_router(agent_export.router, dependencies=[Depends(require_role("viewer"))])  # POST builds a file and stores nothing, viewer+
app.include_router(agent_audit.router, dependencies=[Depends(authorize)])
app.include_router(tool_router.router)  # signed in by its execution token, not a user (spec agent-panel-code-mode)
app.include_router(identity.router, dependencies=[Depends(authorize)])
app.include_router(runs.router, dependencies=[Depends(authorize)])
app.include_router(run_trace.router, dependencies=[Depends(authorize)])
app.include_router(audit_package.router, dependencies=[Depends(authorize)])
app.include_router(run_review.router, dependencies=[Depends(authorize)])
app.include_router(argus_schedules.router, dependencies=[Depends(authorize)])
app.include_router(design_studio.router, dependencies=[Depends(authorize)])
app.include_router(universe.router, dependencies=[Depends(authorize)])
app.include_router(argus.router, dependencies=[Depends(authorize)])
app.include_router(argus_profiles.router, dependencies=[Depends(authorize)])
app.include_router(argus_project_meetings.router, dependencies=[Depends(authorize)])
app.include_router(argus_project_workbench.router, dependencies=[Depends(authorize)])
app.include_router(argus_projects.router, dependencies=[Depends(authorize)])
app.include_router(argus_calculations.router, dependencies=[Depends(authorize)])
app.include_router(green_bonds.router, dependencies=[Depends(authorize)])
app.include_router(argus_saved.router, dependencies=[Depends(authorize)])
app.include_router(benchmarks.router, dependencies=[Depends(authorize)])
app.include_router(taxonomies.router, dependencies=[Depends(authorize)])
app.include_router(authority_taxonomy.router, dependencies=[Depends(authorize)])
app.include_router(theme_tracking.router, dependencies=[Depends(authorize)])
app.include_router(theme_graph.router, dependencies=[Depends(authorize)])
app.include_router(theme_builder.router, dependencies=[Depends(authorize)])
app.include_router(theme_values.router, dependencies=[Depends(authorize)])
app.include_router(research_folders.router, dependencies=[Depends(authorize)])
app.include_router(company_logos.router, dependencies=[Depends(require_role("viewer"))])  # POST reads, viewer+
app.include_router(company_risks.router, dependencies=[Depends(authorize)])
app.include_router(rd_lab_workspace.router, dependencies=[Depends(authorize)])
app.include_router(drivers.router, dependencies=[Depends(authorize)])
app.include_router(drivers.company_router, dependencies=[Depends(authorize)])
app.include_router(design_studio_analytics.router, dependencies=[Depends(authorize)])
app.include_router(design_studio_send.router, dependencies=[Depends(authorize)])
app.include_router(bom.router, dependencies=[Depends(authorize)])
app.include_router(engagement.router, dependencies=[Depends(authorize)])
app.include_router(company_stewardship.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_case_studies.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_engagements.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_figures.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_letters.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_report_documents.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_reports.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_standards.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_today.router, dependencies=[Depends(authorize)])
app.include_router(engagement_desk_voice.router, dependencies=[Depends(authorize)])
app.include_router(engagement_tracker.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_case_studies.collection_router, dependencies=[Depends(require_role("viewer"))])  # POST reads, viewer+
app.include_router(stewardship_voting_builder.trial_router, dependencies=[Depends(require_role("viewer"))])  # POST evaluates without storing, viewer+
app.include_router(stewardship.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_worklist.router, dependencies=[Depends(authorize)])
app.include_router(transition_plan.router, dependencies=[Depends(authorize)])
app.include_router(transition_barrier.router, dependencies=[Depends(authorize)])
app.include_router(transition_alignment.router, dependencies=[Depends(authorize)])
app.include_router(transition_projects.router, dependencies=[Depends(authorize)])
app.include_router(ratings.router, dependencies=[Depends(current_user)])  # own role checks: preview is open to viewers
app.include_router(rfp.router, dependencies=[Depends(authorize)])
app.include_router(refine.router, dependencies=[Depends(current_user)])  # own role check: a viewer's 403 names the page
app.include_router(desk.router)  # every endpoint requires an analyst
app.include_router(portfolio.router, dependencies=[Depends(authorize)])
app.include_router(portfolio_workspace.router, dependencies=[Depends(authorize)])
app.include_router(data_library.router, dependencies=[Depends(authorize)])
app.include_router(climate.router, dependencies=[Depends(authorize)])
app.include_router(search.router, dependencies=[Depends(authorize)])
app.include_router(emerging_themes.router, dependencies=[Depends(authorize)])
app.include_router(dossiers.router, dependencies=[Depends(authorize)])
app.include_router(dossier_research.router, dependencies=[Depends(authorize)])
app.include_router(taxonomy_researcher.router, dependencies=[Depends(authorize)])
app.include_router(calibration.router, dependencies=[Depends(authorize)])
app.include_router(standard_reports.router, dependencies=[Depends(authorize)])  # before the builder's /{report_id} routes
app.include_router(reporting.router, dependencies=[Depends(authorize)])
app.include_router(review.router, dependencies=[Depends(authorize)])
app.include_router(inbox.router, dependencies=[Depends(authorize)])
app.include_router(waiting.router, dependencies=[Depends(authorize)])
app.include_router(walkthrough.router, dependencies=[Depends(authorize)])
app.include_router(publish.router, dependencies=[Depends(authorize)])
app.include_router(holdings.router, dependencies=[Depends(authorize)])
app.include_router(data_hub.router, dependencies=[Depends(authorize)])
app.include_router(data_hub.datasets_router, dependencies=[Depends(authorize)])
app.include_router(data_hub_changes.router, dependencies=[Depends(authorize)])
app.include_router(data_hub_checks.router, dependencies=[Depends(authorize)])
app.include_router(data_hub_master.router, dependencies=[Depends(authorize)])
app.include_router(security_master.router, dependencies=[Depends(authorize)])
app.include_router(outputs.router, dependencies=[Depends(authorize)])
app.include_router(security_master.feeds_router, dependencies=[Depends(authorize)])
app.include_router(security_master.issues_router, dependencies=[Depends(authorize)])
app.include_router(ask.router, dependencies=[Depends(authorize)])


@app.exception_handler(NotConfigured)
async def runtime_error_handler(request: Request, exc: NotConfigured) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(WorkbenchError)
async def workbench_error_handler(request: Request, exc: WorkbenchError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(ProjectError)
async def project_error_handler(request: Request, exc: ProjectError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(ThemeGraphError)
async def theme_graph_error_handler(request: Request, exc: ThemeGraphError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(GovernanceError)
async def governance_error_handler(request: Request, exc: GovernanceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(WorkspaceConflictError)
async def workspace_conflict_handler(request: Request, exc: WorkspaceConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(UnknownPortfolio)
async def unknown_portfolio_handler(request: Request, exc: UnknownPortfolio) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ClientInputError)
async def client_input_error_handler(request: Request, exc: ClientInputError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(InTheWay)
async def in_the_way_handler(request: Request, exc: InTheWay) -> JSONResponse:
    blocked_by = [b.model_dump(mode="json") for b in exc.blocked_by]
    return JSONResponse(status_code=exc.status_code, content={"detail": {"message": str(exc), "blocked_by": blocked_by}})


@app.exception_handler(DataError)
async def data_error_handler(request: Request, exc: DataError) -> JSONResponse:
    # The database refused a value the client sent (NUL character, number out of range): a 422, not a server fault.
    logger.warning("Database refused a value on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=422, content={"detail": "A value in the request is not valid."})


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
    # An unmigrated core_isic_codes theme is 422 (spec 2026-11-04 decision 8) on every load path;
    # any other bare ValueError stays a server fault.
    if OLD_FORMAT_MESSAGE in str(exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return await server_error_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Same 422 as FastAPI's default, minus `input`, `ctx` and `url`: they echo what the client sent.
    detail = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


def _model_failure(exc: Exception) -> str | None:
    """What to tell the user when the model service failed, not this app; None for any other error. By module name: importing
    the model clients here would add seconds to the start."""
    if isinstance(exc, ModelTimeout):  # the client's own retries are used up; a plain TimeoutError is not matched
        return "The model service did not answer. Try again."
    modules = {c.__module__ for c in type(exc).__mro__}
    if "google.genai.errors" not in modules and not {m.partition(".")[0] for m in modules} & {"aiohttp", "anthropic"}:
        return None
    if getattr(exc, "code", None) == 429 or getattr(exc, "status_code", None) == 429:
        return "The model service has reached its limit. Try again later."
    return "The model service did not answer. Try again."


@app.exception_handler(Exception)
async def server_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Anything that is not a marker class is a server fault: log it with its traceback, tell the client nothing.
    request_id = uuid.uuid4().hex
    logger.error("Unhandled error on %s %s (request_id=%s)", request.method, request.url.path, request_id, exc_info=exc)
    if (detail := _model_failure(exc)) is not None:
        return JSONResponse(status_code=502, content={"detail": detail, "request_id": request_id})
    return JSONResponse(status_code=500, content={"detail": "Internal error", "request_id": request_id})


if settings_dep().standins_dir is not None:

    @app.middleware("http")
    async def stand_ins_header(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-ARP-Stand-ins"] = "on"
        return response


@app.get("/api/health")
def health() -> dict:
    if settings_dep().standins_dir is not None:
        return {"status": "ok", "stand_ins": True}
    return {"status": "ok"}


@app.get("/api/me")
def me(user: Principal = Depends(current_user)) -> Principal:
    return user


def mount_frontend(app: FastAPI, dist: Path | None) -> None:
    """Serve the built frontend at / (ARP_FRONTEND_DIST). Mounted last, so every API route wins."""
    if dist is not None:
        app.mount("/", SecuredStaticFiles(directory=dist, html=True), name="frontend")


mount_frontend(app, settings_dep().frontend_dist)
