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
from fastapi.staticfiles import StaticFiles

from arp.api.auth import Principal, authorize, current_user, load_users
from arp.api.deps import settings_dep
from arp.api.request_limit import RequestSizeLimit
from arp.api.routers import (
    agent,
    agent_board,
    argus,
    ask,
    authority_taxonomy,
    calibration,
    capabilities,
    climate,
    companies,
    desk,
    discovery,
    documents,
    dossier_research,
    dossiers,
    emerging_themes,
    engagement,
    extraction,
    holdings,
    identity,
    outputs,
    overlap,
    plans,
    portfolio,
    publish,
    refine,
    reporting,
    revenue_catalogue,
    review,
    rfp,
    runs,
    sandbox_tools,
    search,
    security_master,
    stewardship_cases,
    stewardship_intake,
    stewardship_lifecycle,
    stewardship_policies,
    stewardship_programmes,
    stewardship_reporting,
    stewardship_voice,
    stewardship_worklist,
    taxonomies,
    taxonomy_researcher,
    themes,
    transition_alignment,
    transition_barrier,
    transition_plan,
    universe,
    universe_workbench,
    value_chain,
    waiting,
    walkthrough,
)
from arp.db.session import require_cutover, require_postgres
from arp.errors import ClientInputError, NotConfigured
from arp.runtime.container import wire as wire_runtime
from arp.stewardship.universe import wait_for_fill
from arp.transition_alignment.benchmarks import check_benchmarks
from arp.transition_barrier.dataset import check_rule_book

wire_runtime()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _fill_observations(settings) -> None:
    """Starts filling the per-file observation cache (PortfolioStore.latest_observation) from
    `observations_latest.json` in a thread; start-up waits for it, at most `universe.FILL_WAIT_S`, so the first
    Workbench request after a restart is a warm one (spec workbench-review-fixes). Best effort: a failure only leaves
    the cache cold."""
    from arp.stewardship.universe import start_fill
    from arp.storage.portfolio_store_factory import build_portfolio_store

    try:
        start_fill(build_portfolio_store(settings))
    except Exception:  # noqa: BLE001 -- a cold cache is only slower, never wrong
        logger.warning("Could not fill the observation cache", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from arp.api.oidc import validate_oidc_config

    settings = settings_dep()
    if settings.auth_mode == "dev" and "*" in settings.allowed_origins:
        raise NotConfigured(
            'ARP_AUTH_MODE=dev with "*" in ARP_ALLOWED_ORIGINS lets any website act as the dev approver. '
            "List the real origins in ARP_ALLOWED_ORIGINS, or set ARP_AUTH_MODE=local."
        )
    validate_oidc_config(settings)
    check_rule_book()  # an invalid rule book stops startup, naming its first error
    check_benchmarks()  # so does an invalid benchmarks file
    require_postgres(settings)  # Postgres is the system of record: no DSN or no answer, no app
    require_cutover(settings)  # nor on an un-migrated or un-imported database
    # Background schedulers, plan_worker, and heartbeat-aware stale turn reaping run in `arp worker run` (F32),
    # so API workers (`--workers N`) never start duplicate schedulers or unconditionally wipe live peer turns.
    settings.ensure_dirs()
    if settings.standins_dir is not None:
        logger.warning("Test stand-ins are ON: web search, fetch and model answers come from %s", settings.standins_dir)
    if settings.auth_mode == "local":
        load_users(settings.users_file)  # a bad users file stops startup
    _fill_observations(settings)
    await asyncio.to_thread(wait_for_fill)  # ~2 s on the 2,581-company showcase house, with the compact file
    yield


def _flatten_routes(routes):
    out = []
    for r in routes:
        if hasattr(r, "original_router"):
            out.extend(_flatten_routes(r.original_router.routes))
        else:
            out.append(r)
    return out


class _ArpFastAPI(FastAPI):
    @property
    def routes(self):
        return _flatten_routes(self.router.routes)

    def openapi(self):
        from fastapi.openapi.utils import get_openapi

        routes_version = self.router._get_routes_version()
        if not self.openapi_schema or self._openapi_routes_version != routes_version:
            self.openapi_schema = get_openapi(
                title=self.title,
                version=self.version,
                openapi_version=self.openapi_version,
                summary=self.summary,
                description=self.description,
                terms_of_service=self.terms_of_service,
                contact=self.contact,
                license_info=self.license_info,
                routes=self.router.routes,
                webhooks=self.webhooks.routes,
                tags=self.openapi_tags,
                servers=self.servers,
                separate_input_output_schemas=self.separate_input_output_schemas,
                external_docs=self.openapi_external_docs,
            )
            self._openapi_routes_version = routes_version
        return self.openapi_schema


app = _ArpFastAPI(title="Agentic Research Pipeline", version="0.1.0", lifespan=lifespan)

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
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.include_router(themes.router, dependencies=[Depends(authorize)])
app.include_router(companies.router, dependencies=[Depends(authorize)])
app.include_router(extraction.router, dependencies=[Depends(authorize)])
app.include_router(documents.router, dependencies=[Depends(authorize)])
app.include_router(discovery.router, dependencies=[Depends(authorize)])
app.include_router(plans.router, dependencies=[Depends(authorize)])
app.include_router(plans.templates_router, dependencies=[Depends(authorize)])
app.include_router(agent_board.router, dependencies=[Depends(authorize)])
app.include_router(capabilities.router, dependencies=[Depends(authorize)])
app.include_router(agent.router, dependencies=[Depends(authorize)])
app.include_router(sandbox_tools.router)  # signed in by its execution token, not a user (spec agent-panel-code-mode)
app.include_router(identity.router, dependencies=[Depends(authorize)])
app.include_router(runs.router, dependencies=[Depends(authorize)])
app.include_router(universe.router, dependencies=[Depends(authorize)])
app.include_router(universe_workbench.router, dependencies=[Depends(authorize)])
app.include_router(argus.router, dependencies=[Depends(authorize)])
app.include_router(taxonomies.router, dependencies=[Depends(authorize)])
app.include_router(authority_taxonomy.router, dependencies=[Depends(authorize)])
app.include_router(overlap.router, dependencies=[Depends(authorize)])
app.include_router(revenue_catalogue.router, dependencies=[Depends(authorize)])
app.include_router(engagement.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_cases.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_programmes.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_lifecycle.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_voice.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_policies.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_reporting.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_intake.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_worklist.router, dependencies=[Depends(authorize)])
app.include_router(transition_plan.router, dependencies=[Depends(authorize)])
app.include_router(transition_barrier.router, dependencies=[Depends(authorize)])
app.include_router(transition_alignment.router, dependencies=[Depends(authorize)])
app.include_router(rfp.router, dependencies=[Depends(authorize)])
app.include_router(refine.router, dependencies=[Depends(current_user)])  # own role check: a viewer's 403 names the page
app.include_router(desk.router)  # every endpoint requires an analyst
app.include_router(portfolio.router, dependencies=[Depends(authorize)])
app.include_router(climate.router, dependencies=[Depends(authorize)])
app.include_router(search.router, dependencies=[Depends(authorize)])
app.include_router(emerging_themes.router, dependencies=[Depends(authorize)])
app.include_router(dossiers.router, dependencies=[Depends(authorize)])
app.include_router(dossier_research.router, dependencies=[Depends(authorize)])
app.include_router(taxonomy_researcher.router, dependencies=[Depends(authorize)])
app.include_router(calibration.router, dependencies=[Depends(authorize)])
app.include_router(reporting.router, dependencies=[Depends(authorize)])
app.include_router(review.router, dependencies=[Depends(authorize)])
app.include_router(waiting.router, dependencies=[Depends(authorize)])
app.include_router(walkthrough.router, dependencies=[Depends(authorize)])
app.include_router(publish.router, dependencies=[Depends(authorize)])
app.include_router(holdings.router, dependencies=[Depends(authorize)])
app.include_router(security_master.router, dependencies=[Depends(authorize)])
app.include_router(outputs.router, dependencies=[Depends(authorize)])
app.include_router(security_master.feeds_router, dependencies=[Depends(authorize)])
app.include_router(security_master.issues_router, dependencies=[Depends(authorize)])
app.include_router(security_master.search_router, dependencies=[Depends(authorize)])
app.include_router(value_chain.router, dependencies=[Depends(authorize)])
app.include_router(ask.router, dependencies=[Depends(authorize)])
app.include_router(stewardship_cases.evidence_router, dependencies=[Depends(authorize)])


@app.exception_handler(NotConfigured)
async def runtime_error_handler(request: Request, exc: NotConfigured) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(ClientInputError)
async def client_input_error_handler(request: Request, exc: ClientInputError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Same 422 as FastAPI's default, minus `input`, `ctx` and `url`: they echo what the client sent.
    detail = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(Exception)
async def server_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Anything that is not a marker class is a server fault: log it with its traceback, tell the client nothing.
    request_id = uuid.uuid4().hex
    logger.error("Unhandled error on %s %s (request_id=%s)", request.method, request.url.path, request_id, exc_info=exc)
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
    from arp.stewardship.rbac import normalized_principal

    return normalized_principal(user)


def mount_frontend(app: FastAPI, dist: Path | None) -> None:
    """Serve the built frontend at / (ARP_FRONTEND_DIST). Mounted last, so every API route wins."""
    if dist is not None:
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")


mount_frontend(app, settings_dep().frontend_dist)
