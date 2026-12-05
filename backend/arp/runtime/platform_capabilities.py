"""The 16 capabilities of the platform layer: 10 sandbox-lane semantic reads and 6 plan-lane steps, registered by `wire()`.

Sandbox lane (effect `read`): the zero-LLM semantic primitives (spec agent-semantic-layer-ontology), each the
`agent-semantic` route of the same `operation_id`. Plan lane (effect `run`): the step functions a plan script may
call (spec agent-panel-code-mode)."""
from __future__ import annotations

from pydantic import BaseModel

from arp.orchestration.step_inputs import (
    DocumentDiscovery,
    Extraction,
    IdentityResolution,
    ReportRender,
    UniverseBuild,
    XbrlFacts,
)
from arp.platform.agent.catalog import Capability
from arp.platform.semantic import query_engine as qe


def _run(id: str, summary: str, model: type[BaseModel]) -> Capability:
    return Capability(id, summary, "platform", "run", "plan", model, "Result: id, run_id, companies")


def _read(id: str, summary: str, model: type[BaseModel], output: str) -> Capability:
    return Capability(id, summary, "platform", "read", "sandbox", model, output)


PLATFORM_CAPABILITIES: tuple[Capability, ...] = (
    _read("describe_ontology", "Entity, edge and trust-tier schema of ARP's ontology.", qe.DescribeOntologyRequest,
          "DescribeOntologyResponse"),
    _read("search_metrics", "Metrics by keyword, domain, synonym or XBRL tag, with unit and aggregation policy.",
          qe.SearchMetricsRequest, "SearchMetricsResponse"),
    _read("resolve_entities", "Free text or an identifier to canonical ids (exact, ambiguous or not_found).",
          qe.ResolveEntitiesRequest, "ResolveEntitiesResponse"),
    _read("query_facts", "Company facts at a trust floor, filtered to the caller's entitled sources.",
          qe.QueryFactsRequest, "QueryFactsResponse"),
    _read("aggregate_holdings", "A metric over portfolio holdings under its aggregation policy, with coverage.",
          qe.AggregateHoldingsRequest, "AggregateHoldingsResponse"),
    _read("traverse_relations", "Typed multi-hop relations (SUPPLIES_TO, FLOWS_TO) from companies or sectors.",
          qe.TraverseRelationsRequest, "TraverseRelationsResponse"),
    _read("query_themes", "R&D Lab dossiers, taxonomies, approved notes and 3-layer company exposures.",
          qe.QueryThemesRequest, "QueryThemesResponse"),
    _read("query_theme_graph", "The approved theme knowledge graph of a taxonomy version, with each node's distance to the theme.",
          qe.QueryThemeGraphRequest, "QueryThemeGraphResponse"),
    _read("query_stewardship", "StewardIQ engagements with objectives, commitments and vote meetings.",
          qe.QueryStewardshipRequest, "QueryStewardshipResponse"),
    _read("query_operations", "Data Hub open issues, output catalog or feed freshness.", qe.QueryOperationsRequest,
          "QueryOperationsResponse"),
    _run("universe_build", "Build a theme universe from a saved company universe.", UniverseBuild),
    _run("document_discovery", "Find and download each company's documents.", DocumentDiscovery),
    _run("extraction", "Extract a schema's fields from each company's documents.", Extraction),
    _run("xbrl_facts", "Fetch each company's XBRL facts.", XbrlFacts),
    _run("report_render", "Draft a house deck from runs; it stops at its storyline for review.", ReportRender),
    _run("identity_resolution", "Resolve each company's website, CIK and LEI.", IdentityResolution),
)
