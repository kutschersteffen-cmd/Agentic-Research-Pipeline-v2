"""Read-only semantic layer: ontology, metric catalog and the query primitives (spec agent-semantic-layer-ontology)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.core.auth import Principal
from arp.core.valuation.company_value import ValueCompanyResponse, value_company
from arp.core.valuation.request import ValueCompanyRequest
from arp.domains.data_hub.public import CompanyGraphRequest, CompanyGraphResponse
from arp.domains.rd_lab.public import QueryThemeGraphResponse
from arp.platform.semantic import actions as act
from arp.platform.semantic import company_query as cq
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import InvalidAggregationError, MetricDef, merge_catalog, search_catalog
from arp.platform.semantic.ontology import OntologySpec, build_ontology
from arp.platform.semantic.query_engine import (
    SemanticAccessError,
    SemanticQueryError,
    UnknownEntityError,
    UnknownMetricError,
    UnresolvedEntityReference,
)
from arp.platform.semantic.valuation_figures import ValuationFiguresRequest, ValuationFiguresResponse, valuation_figures
from arp.retrieval import section_search

router = APIRouter(prefix="/api/semantic", tags=["semantic"])


@router.get("/ontology", response_model=OntologySpec)
def get_ontology(settings: Settings = Depends(settings_dep)) -> OntologySpec:
    """Entity kinds, relation kinds (optional ones with `available`) and trust tiers, highest first."""
    vc = settings.value_chain_dir
    return build_ontology(value_chain_built=vc is not None and (vc / "manifest.json").is_file())


@router.get("/metrics", response_model=list[MetricDef])
def list_metrics(q: str | None = None, domain: str | None = None, include_retired: bool = False) -> list[MetricDef]:
    """Built-in, live and preset metrics with overlays applied, filtered by keyword, domain and retirement."""
    source = registry.get("MetricSource")
    catalog = merge_catalog(source.list_metrics(include_retired=include_retired), source.overlays())
    return search_catalog(catalog, q=q, domain=domain, include_retired=include_retired)


def _run_action(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except act.ActionForbiddenError as exc:
        raise HTTPException(403, str(exc)) from None
    except act.ActionNotFoundError as exc:
        raise HTTPException(404, str(exc)) from None
    except act.ActionConflictError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/actions/propose", response_model=act.ActionReceipt)
def propose_ontology_action(req: act.ActionProposal, user: Principal = Depends(current_user)) -> act.ActionReceipt:
    """Propose a governed write-back action (`PENDING_APPROVAL`); refuses viewers and restricted (MNPI) issuers."""
    return _run_action(act.propose_action, registry.get("ActionStore"), req, user)


@router.get("/actions/catalog")
def list_kinetic_action_catalog(domain: str | None = None):
    """List declarative kinetic actions with their risk tier (`low`=1-click, `medium`/`high`=2-click inspect) and schemas."""
    from arp.platform.semantic import action_registry

    return action_registry.list_action_definitions(domain=domain)


@router.post("/actions/preview")
def preview_kinetic_action(
    req: dict,
    user: Principal = Depends(current_user),
):
    """Compute a structured before/after diff, cost estimate, and `preview_hash` for 2-click inspection."""
    from pydantic import ValidationError

    from arp.platform.semantic import action_registry

    try:
        parsed = action_registry.ActionPreviewRequest.model_validate(req)
        return _run_action(action_registry.preview_action, registry.get("ActionStore"), parsed, user)
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/actions/execute", response_model=act.ActionReceipt)
def execute_kinetic_action(
    req: dict,
    user: Principal = Depends(current_user),
) -> act.ActionReceipt:
    """Execute a registered kinetic action (`1-click` for low risk, `2-click` verified by `preview_hash` for medium/high)."""
    from pydantic import ValidationError

    from arp.platform.semantic import action_registry

    try:
        parsed = action_registry.ActionExecuteRequest.model_validate(req)
        return _run_action(action_registry.execute_action, registry.get("ActionStore"), parsed, user)
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/discover")
def discover_semantic_capabilities(req: dict) -> dict:
    """Progressive capability discovery across core reads, Wave-1 workspaces, Kinetic Actions, and worker jobs."""
    from pydantic import ValidationError

    from arp.runtime.wave1_capabilities import DiscoverCapabilitiesRequest, discover_capabilities

    try:
        parsed = DiscoverCapabilitiesRequest.model_validate(req)
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from None
    return discover_capabilities(parsed)


@router.post("/workspace-read")
def read_wave1_workspace(req: dict, user: Principal = Depends(current_user)) -> dict:
    """Read Wave-1 domain workspaces (`theme_lab`, `argus`, `rfp`, `reports`)."""
    from pydantic import ValidationError

    from arp.runtime.wave1_capabilities import WorkspaceReadRequest, query_workspace

    try:
        parsed = WorkspaceReadRequest.model_validate(req)
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from None
    return query_workspace(parsed, user)


@router.get("/jobs/catalog")
def list_semantic_jobs(domain: str | None = None) -> list[dict]:
    """List all registered background worker job kinds with domain and 2-click inspection policy."""
    from arp.runtime.wave1_capabilities import list_job_manifests

    return list_job_manifests(domain=domain)


@router.get("/actions", response_model=list[act.ActionReceipt])
def list_ontology_actions(
    status: act.ActionStatus | None = None, company_id: str | None = None,
    action_kind: act.ActionKind | None = None, limit: int = 50,
) -> list[act.ActionReceipt]:
    """List governed ontology action receipts, newest first."""
    return registry.get("ActionStore").list_actions(
        status=status, company_id=company_id, action_kind=action_kind, limit=limit)


@router.get("/actions/{action_id}", response_model=act.ActionReceipt)
def get_ontology_action(action_id: str) -> act.ActionReceipt:
    """Fetch one governed ontology action receipt by id."""
    found = registry.get("ActionStore").get(action_id)
    if found is None:
        raise HTTPException(404, f"unknown action {action_id}")
    return found


@router.post("/actions/{action_id}/approve", response_model=act.ActionReceipt)
def approve_ontology_action(
    action_id: str, body: act.ActionDecisionRequest | None = None, user: Principal = Depends(current_user),
) -> act.ActionReceipt:
    """Approve a pending ontology action receipt (requires an independent `approver`)."""
    return _run_action(act.decide_action, registry.get("ActionStore"), action_id, "approve", user,
                       note=body.note if body else None)


@router.post("/actions/{action_id}/reject", response_model=act.ActionReceipt)
def reject_ontology_action(
    action_id: str, body: act.ActionDecisionRequest | None = None, user: Principal = Depends(current_user),
) -> act.ActionReceipt:
    """Reject a pending ontology action receipt (requires `approver`)."""
    return _run_action(act.decide_action, registry.get("ActionStore"), action_id, "reject", user,
                       note=body.note if body else None)


# --- Slice 2: agent-callable query primitives (D14: tags=["agent-semantic"], explicit operation_id) -----------
# Viewer and up may call them (they only read); `aggregate_holdings` also needs the holdings grant, checked in the
# engine. Mounted with its own dependency in `arp.api.main`, since `authorize` asks an analyst for every POST.

query_router = APIRouter(prefix="/api/semantic/query", tags=["agent-semantic"])


def _run(fn, *args):
    try:
        return fn(*args)
    except SemanticAccessError as exc:
        raise HTTPException(403, str(exc)) from None
    except (InvalidAggregationError, UnresolvedEntityReference, UnknownMetricError, SemanticQueryError) as exc:
        raise HTTPException(422, str(exc)) from None
    except UnknownEntityError as exc:
        raise HTTPException(404, str(exc)) from None


@query_router.post("/describe-ontology", operation_id="describe_ontology", response_model=qe.DescribeOntologyResponse)
def describe_ontology(
    req: qe.DescribeOntologyRequest, settings: Settings = Depends(settings_dep),
) -> qe.DescribeOntologyResponse:
    """Compact entity, edge and trust-tier schema, optionally for one entity kind."""
    vc = settings.value_chain_dir
    return qe.describe_ontology(req, value_chain_built=vc is not None and (vc / "manifest.json").is_file())


@query_router.post("/search-metrics", operation_id="search_metrics", response_model=qe.SearchMetricsResponse)
def search_metrics(req: qe.SearchMetricsRequest) -> qe.SearchMetricsResponse:
    """Metrics by keyword, domain, synonym, XBRL tag or id, with unit, aggregation policy and relations."""
    return _run(qe.search_metrics, req)


@query_router.post("/resolve-entities", operation_id="resolve_entities", response_model=qe.ResolveEntitiesResponse)
def resolve_entities(req: qe.ResolveEntitiesRequest) -> qe.ResolveEntitiesResponse:
    """Free text or a typed identifier to canonical ids: `exact`, `ambiguous` (ranked candidates) or `not_found`."""
    return _run(qe.resolve_entities, req)


@query_router.post("/facts", operation_id="query_facts", response_model=qe.QueryFactsResponse)
def query_facts(req: qe.QueryFactsRequest, user: Principal = Depends(current_user)) -> qe.QueryFactsResponse:
    """Company facts at a trust floor (default `accepted`), filtered to the caller's entitled sources."""
    return _run(qe.query_facts, req, user)


@query_router.post("/companies", operation_id="query_companies", response_model=cq.QueryCompaniesResponse)
def query_companies(req: cq.QueryCompaniesRequest, user: Principal = Depends(current_user)) -> cq.QueryCompaniesResponse:
    """Rank, filter, count and compare companies by their figures; every company in scope is compared before the cut to `limit`."""
    return _run(cq.query_companies, req, user)


@query_router.post("/aggregate-holdings", operation_id="aggregate_holdings", response_model=qe.AggregateHoldingsResponse)
def aggregate_holdings(
    req: qe.AggregateHoldingsRequest, user: Principal = Depends(current_user),
) -> qe.AggregateHoldingsResponse:
    """A metric over portfolio holdings under its aggregation policy, with coverage and weight accounting."""
    return _run(qe.aggregate_holdings, req, user)


@query_router.post("/stewardship", operation_id="query_stewardship", response_model=qe.QueryStewardshipResponse)
def query_stewardship(
    req: qe.QueryStewardshipRequest, user: Principal = Depends(current_user),
) -> qe.QueryStewardshipResponse:
    """StewardIQ engagements with objectives, commitments, activities, transitions, vote meetings and portfolio coverage."""
    return _run(qe.query_stewardship, req, user)


@query_router.post("/votes", operation_id="query_votes", response_model=qe.QueryVotesResponse)
def query_votes(
    req: qe.QueryVotesRequest, user: Principal = Depends(current_user),
) -> qe.QueryVotesResponse:
    """Historical proxy votes with rationales, policy overrides, engagement links and summary-first totals."""
    return _run(qe.query_votes, req, user)


@query_router.post("/voice-ledger", operation_id="query_voice_ledger", response_model=qe.QueryVoiceLedgerResponse)
def query_voice_ledger(
    req: qe.QueryVoiceLedgerRequest, user: Principal = Depends(current_user),
) -> qe.QueryVoiceLedgerResponse:
    """FIR VOICE Layer A ledger with external/internal_audit reporting gate enforcement and assessments."""
    return _run(qe.query_voice_ledger, req, user)


@query_router.post("/stewardship-policy", operation_id="query_stewardship_policy",
                   response_model=qe.QueryStewardshipPolicyResponse)
def query_stewardship_policy(
    req: qe.QueryStewardshipPolicyRequest, user: Principal = Depends(current_user),
) -> qe.QueryStewardshipPolicyResponse:
    """Hybrid house stewardship stance: structured programmes, expectations, sector risks and cited policy passages."""
    return _run(qe.query_stewardship_policy, req, user)


@query_router.post("/stewardship-brief", operation_id="query_stewardship_brief",
                   response_model=qe.QueryStewardshipBriefResponse)
def query_stewardship_brief(
    req: qe.QueryStewardshipBriefRequest, user: Principal = Depends(current_user),
) -> qe.QueryStewardshipBriefResponse:
    """Parallel composite stewardship executive brief combining house stance, proxy votes and engagements."""
    return _run(qe.query_stewardship_brief, req, user)


@query_router.post("/operations", operation_id="query_operations", response_model=qe.QueryOperationsResponse)
def query_operations(req: qe.QueryOperationsRequest) -> qe.QueryOperationsResponse:
    """Data Hub open issues, output catalog or feed freshness, filtered without any model call."""
    return _run(qe.query_operations, req)


@query_router.post("/traverse-relations", operation_id="traverse_relations", response_model=qe.TraverseRelationsResponse)
def traverse_relations(req: qe.TraverseRelationsRequest) -> qe.TraverseRelationsResponse:
    """Multi-hop typed traversal (`depth <= 3`) over the company relations `SUPPLIES_TO`, `PPA_SUPPLIES_TO` and
    `PARENT_OF` and optional EXIOBASE `FLOWS_TO`; an unconfigured store answers `available: false` with its
    `unavailable_reason`."""
    return _run(qe.traverse_relations, req, registry.get("RelationSource"))


@query_router.post("/themes", operation_id="query_themes", response_model=qe.QueryThemesResponse)
def query_themes(req: qe.QueryThemesRequest) -> qe.QueryThemesResponse:
    """R&D Lab: a Theme Dossier with its candidate, ratified taxonomy and activities, approved research notes and the
    3-layer company exposure (`direct`, `supply_chain`, `io_indirect`) of the newest completed theme run."""
    return _run(qe.query_themes, req, registry.get("ThemeSource"))


@query_router.post("/theme-graph", operation_id="query_theme_graph", response_model=QueryThemeGraphResponse)
def query_theme_graph(req: qe.QueryThemeGraphRequest) -> QueryThemeGraphResponse:
    """R&D Lab: the approved theme knowledge graph of a taxonomy version (nodes, edges, knowledge entries), each node
    with its `distance` (hops, sub-themes free) and `path_to_theme` (edge ids) to the theme node, valid on `as_of`."""
    return _run(registry.get("ThemeSource").query_theme_graph, req)


@query_router.post("/ontology-context", operation_id="ontology_context", response_model=qe.OntologyContextResponse)
def ontology_context(req: qe.OntologyContextRequest) -> qe.OntologyContextResponse:
    """A company's theme-node exposures (with each node's path to the theme and approved codes) and classifications, or
    a theme graph node's approved codes, neighbours, bills of materials and exposed companies. Approved knowledge only."""
    return _run(qe.ontology_context, req, registry.get("ThemeSource"))


@query_router.post("/driver-impact", operation_id="driver_impact", response_model=qe.DriverImpactResponse)
def driver_impact(req: qe.DriverImpactRequest) -> qe.DriverImpactResponse:
    """A theme driver's affected graph nodes (walked along the flow edges by mechanism and band) and the companies
    exposed to them, or, with `company_id`, the drivers that reach that company. Approved links and graph items only."""
    return _run(qe.driver_impact, req, registry.get("ThemeSource"))


@query_router.post("/search-sections", operation_id="search_sections", response_model=section_search.SearchSectionsResponse)
def search_sections(req: section_search.SearchSectionsRequest) -> section_search.SearchSectionsResponse:
    """Full-text search over the stored filing chunks (`document_chunks`, current chunker version): web-search syntax,
    optional company and document-type filters; each hit is a chunk with its section heading and page."""
    return _run(section_search.search_sections, req)


@query_router.post("/valuation-figures", operation_id="valuation_figures", response_model=ValuationFiguresResponse)
def figures_to_value_a_company(req: ValuationFiguresRequest, user: Principal = Depends(current_user)) -> ValuationFiguresResponse:
    """The `figures` of value_company for one company and fiscal year, worked out from its stored figures. What is not stored or misleads is
    in `missing` with the reason, never estimated."""
    return _run(valuation_figures, req, user)


@query_router.post("/value-company", operation_id="value_company", response_model=ValueCompanyResponse)
def value_company_from_cash_flows(req: ValueCompanyRequest) -> ValueCompanyResponse:
    """Enterprise value from forecast cash flows, before and after effects on price, volume, costs, investment, working
    capital, tax or the wacc. It calculates only from the figures given and reads nothing. Rates are 0 to 100."""
    return value_company(req)


@query_router.post("/company-graph", operation_id="query_company_graph", response_model=CompanyGraphResponse)
def query_company_graph(req: CompanyGraphRequest) -> CompanyGraphResponse:
    """Parents, subsidiaries, directors and officers of up to 10 companies, and the other companies in ARP these people serve.
    `elsewhere` holds the shared directorships; `caveats` say what the sources leave out."""
    return _run(registry.get("CompanyGraphSource").query_company_graph, req)
