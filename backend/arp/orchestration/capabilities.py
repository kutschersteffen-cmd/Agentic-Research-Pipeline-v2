"""The capability catalog: every function an agent may call, with its effect and lane (spec agent-panel-code-mode).

Plan lane (effect `run`): the step functions a plan script may call; `plan_api.STEPS`, the checker, the dry run and the
planner's stubs read them from here. Sandbox lane (effect `read`): the 9 zero-LLM semantic primitives
(spec agent-semantic-layer-ontology), each the `agent-semantic` route of the same `operation_id`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from arp.platform.semantic import query_engine as qe


class _Step(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UniverseBuild(_Step):
    taxonomy_id: str  # a ratified Taxonomy Library entry whose schema is released
    source: str  # the starting company universe: a CSV or JSON file path


class DocumentDiscovery(_Step):
    universe_run_id: str
    doc_types: list[str] | None = None
    companies: list[str] | None = None


class Extraction(_Step):
    universe_run_id: str
    schema_id: str
    companies: list[str] | None = None


class XbrlFacts(_Step):
    universe_run_id: str
    companies: list[str] | None = None
    market: str = "auto"




class ReportRender(_Step):
    source_ids: list[str]
    template_id: str | None = None
    title: str = "Research plan report"
    goal: str = ""
    qualitative_notes: str = ""
    profile: Literal["executive", "client_pitch", "committee", "workshop"] = "committee"
    purpose: Literal["recommendation", "review", "process", "briefing"] = "recommendation"
    detail: Literal["concise", "balanced", "comprehensive"] = "balanced"
    theme: Literal["light", "dark"] = "light"


class IdentityResolution(_Step):
    universe_run_id: str
    companies: list[str] | None = None


@dataclass(frozen=True)
class Capability:
    id: str
    summary: str
    effect: Literal["read", "run"]
    lane: Literal["plan", "sandbox"]
    input_model: type[BaseModel]
    output_note: str


def _run(id: str, summary: str, model: type[BaseModel]) -> Capability:
    return Capability(id, summary, "run", "plan", model, "Result: id, run_id, companies")


def _read(id: str, summary: str, model: type[BaseModel], output: str) -> Capability:
    return Capability(id, summary, "read", "sandbox", model, output)


CATALOG: list[Capability] = [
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
]
