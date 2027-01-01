"""The 32 capabilities registered by `wire()`: 21 sandbox-lane reads, 8 plan-lane steps and 3 router-lane reads.

Sandbox lane (effect `read`): the zero-LLM semantic primitives (spec agent-semantic-layer-ontology), each the
`agent-semantic` route of the same `operation_id`; its `handler` runs what that route runs (spec agent-turn-router D1).
Plan lane (effect `run`): the step kinds a plan may use (spec agent-panel-code-mode). Router lane: the
transition plan read, which only the agent turn router calls (D2)."""
from __future__ import annotations

import uuid
from collections.abc import Callable

from pydantic import BaseModel, Field

from arp.config import get_settings
from arp.core.auth import Principal
from arp.core.valuation.company_value import value_company
from arp.core.valuation.request import ValueCompanyRequest
from arp.db.strata_dataset import shown_json
from arp.domains.data_hub.public import CompanyGraphRequest, filing_reads
from arp.orchestration.step_inputs import (
    DocumentDiscovery,
    Extraction,
    IdentityResolution,
    ListGaps,
    ReadReports,
    ReportRender,
    UniverseBuild,
    XbrlFacts,
)
from arp.platform.agent.catalog import Capability
from arp.platform.semantic import company_query as cq
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry
from arp.platform.semantic.key_figures import KEY_FIGURES
from arp.platform.semantic.valuation_figures import ValuationFiguresRequest, valuation_figures
from arp.retrieval.section_search import SearchSectionsRequest, search_sections


def _run(id: str, summary: str, model: type[BaseModel]) -> Capability:
    return Capability(id, summary, "platform", "run", "plan", model, "Result: id, run_id, companies")


def _read(id: str, summary: str, model: type[BaseModel], output: str,
          call: Callable[[BaseModel, Principal], BaseModel]) -> Capability:
    return Capability(id, summary, "platform", "read", "sandbox", model, output,
                      handler=lambda req, who: shown_json(call(req, who).model_dump(mode="json")))


def _describe_ontology(req: qe.DescribeOntologyRequest, _who: Principal) -> qe.DescribeOntologyResponse:
    settings = get_settings()
    vc = settings.value_chain_dir
    return qe.describe_ontology(req, value_chain_built=vc is not None and (vc / "manifest.json").is_file())


class TransitionPlanQuery(BaseModel):
    company: str = Field(min_length=1, max_length=200)


def _company_name(company: str) -> str:
    """A company UUID as the company's name, since assessments are found by name; anything else as it is. The Ask
    panel of a company page sends its UUID."""
    from arp.db.models import Company
    from arp.db.session import transaction

    try:
        company_uuid = uuid.UUID(company.strip())
    except ValueError:
        return company
    with transaction() as session:
        found = session.get(Company, company_uuid)
        return found.name if found else company


def _transition_plan(req: TransitionPlanQuery, who: Principal) -> dict:
    """The newest transition plan assessment of a company: the card's fields plus the sentence Ask ARP shows."""
    from arp.ask import newest_transition_plan
    from arp.storage import factories

    store = factories.get_run_store()
    name = _company_name(req.company)
    card, text = newest_transition_plan(store, who, name)
    if card is None and name != req.company:  # a run that stored no name is found by the UUID itself
        card, text = newest_transition_plan(store, who, req.company)
    return {**(card.model_dump(mode="json") if card else {}), "answer_text": text}


PLATFORM_CAPABILITIES: tuple[Capability, ...] = (
    _read("describe_ontology", "Entity, edge and trust-tier schema of ARP's ontology.", qe.DescribeOntologyRequest,
          "DescribeOntologyResponse", _describe_ontology),
    _read("search_metrics", "Metrics by keyword, domain, synonym or XBRL tag, with unit and aggregation policy.",
          qe.SearchMetricsRequest, "SearchMetricsResponse", lambda req, _who: qe.search_metrics(req)),
    _read("resolve_entities", "Free text or an identifier to canonical ids (exact, ambiguous or not_found).",
          qe.ResolveEntitiesRequest, "ResolveEntitiesResponse", lambda req, _who: qe.resolve_entities(req)),
    _read("query_facts", "Every stored row of company facts at a trust floor, filtered to the caller's entitled sources: all years, segments and "
          "sources, so one figure can come back with several values (`basis` names a segment).",
          qe.QueryFactsRequest, "QueryFactsResponse", qe.query_facts),
    _read("query_companies",
          "The figure of one or several companies, one value each (revenue, net income, assets, …), and rank, filter, count or compare "
          "companies by such figures, over every stored company or those of portfolios, sectors or "
          "countries: top n, thresholds, key figures with a fixed formula, named as the metric ("
          + ", ".join(k.name for k in KEY_FIGURES) + "), any other ratio (divided_by), growth (growth_years), several figures side by side. Set company_ids for named companies and also "
          "for the company of the context: without them every company is compared.",
          cq.QueryCompaniesRequest, "QueryCompaniesResponse", cq.query_companies),
    _read("aggregate_holdings", "A metric over portfolio holdings under its aggregation policy, with coverage.",
          qe.AggregateHoldingsRequest, "AggregateHoldingsResponse", qe.aggregate_holdings),
    _read("traverse_relations",
          "Typed multi-hop relations (SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO) from companies or sectors.",
          qe.TraverseRelationsRequest, "TraverseRelationsResponse",
          lambda req, _who: qe.traverse_relations(req, registry.get("RelationSource"))),
    _read("query_themes", "R&D Lab dossiers, taxonomies, approved notes and 3-layer company exposures.",
          qe.QueryThemesRequest, "QueryThemesResponse", lambda req, _who: qe.query_themes(req, registry.get("ThemeSource"))),
    _read("search_sections", "Full-text search over the stored filing chunks, with heading, page and document type.",
          SearchSectionsRequest, "SearchSectionsResponse", lambda req, _who: search_sections(req)),
    _read("query_theme_graph", "The approved theme knowledge graph of a taxonomy version, with each node's distance to the theme.",
          qe.QueryThemeGraphRequest, "QueryThemeGraphResponse",
          lambda req, _who: registry.get("ThemeSource").query_theme_graph(req)),
    _read("ontology_context",
          "A company's theme-node exposures and classifications, or a theme graph node's codes, neighbours, BoMs and exposed companies.",
          qe.OntologyContextRequest, "OntologyContextResponse",
          lambda req, _who: qe.ontology_context(req, registry.get("ThemeSource"))),
    _read("driver_impact",
          "A theme driver's affected graph nodes and exposed companies, or the drivers that reach a company; approved links only.",
          qe.DriverImpactRequest, "DriverImpactResponse",
          lambda req, _who: qe.driver_impact(req, registry.get("ThemeSource"))),
    _read("query_stewardship", "StewardIQ engagements with objectives, commitments, activities, transitions and portfolio coverage.",
          qe.QueryStewardshipRequest, "QueryStewardshipResponse", qe.query_stewardship),
    _read("query_votes", "Historical proxy votes with rationales, policy overrides, engagement links and summary-first totals. Pass company names the question names in `companies`; a proxy season is a calendar year; `category` matches part of an N-PX vote category such as `SAY-ON-PAY`, `ENVIRONMENT OR CLIMATE`, `DIRECTOR ELECTIONS`; `governance` covers elections, pay, audit, capital and shareholder rights; `reason` keeps the votes against management whose published reason is `independence` (of the board or its committees), `overboarding`, `attendance`, `gender_diversity` or `voting_rights`.",
          qe.QueryVotesRequest, "QueryVotesResponse", qe.query_votes),
    _read("query_voice_ledger", "FIR VOICE Layer A ledger with external/internal_audit reporting gate enforcement and assessments.",
          qe.QueryVoiceLedgerRequest, "QueryVoiceLedgerResponse", qe.query_voice_ledger),
    _read("query_stewardship_policy", "Hybrid house stewardship stance: structured programmes, expectations, sector risks and policy passages.",
          qe.QueryStewardshipPolicyRequest, "QueryStewardshipPolicyResponse", qe.query_stewardship_policy),
    _read("query_stewardship_brief", "Parallel composite stewardship executive brief combining house stance, proxy votes and engagements in one fast read.",
          qe.QueryStewardshipBriefRequest, "QueryStewardshipBriefResponse", qe.query_stewardship_brief),
    _read("query_operations", "Data Hub open issues, output catalog or feed freshness.", qe.QueryOperationsRequest,
          "QueryOperationsResponse", lambda req, _who: qe.query_operations(req)),
    _read("valuation_figures",
          "The cash flow figures `value_company` starts from, for one company and fiscal year, from its stored figures; what is missing is named.",
          ValuationFiguresRequest, "ValuationFiguresResponse", valuation_figures),
    _read("value_company",
          "Company value from given cash flow figures, before and after effects on price, volume, costs, investment, tax or wacc. "
          "Its inputs are nested: use route code.",
          ValueCompanyRequest, "ValueCompanyResponse", lambda req, _who: value_company(req)),
    _read("query_company_graph",
          "A company's group and board: parents, subsidiaries by country, directors and officers from SEC filings, and which other "
          "companies in ARP these people serve. For shared directors and group structure; not for customers or suppliers.",
          CompanyGraphRequest, "CompanyGraphResponse",
          lambda req, _who: registry.get("CompanyGraphSource").query_company_graph(req)),
    _run("universe_build", "Build a theme universe from a saved company universe.", UniverseBuild),
    _run("document_discovery", "Find and download each company's documents.", DocumentDiscovery),
    _run("extraction", "Extract a schema's fields from each company's documents.", Extraction),
    _run("xbrl_facts", "Fetch each company's XBRL facts.", XbrlFacts),
    _run("report_render", "Draft a house deck from runs; it stops at its storyline for review.", ReportRender),
    _run("identity_resolution", "Resolve each company's website, CIK and LEI.", IdentityResolution),
    _run("read_reports", "Read the reports of an Argus project and wait for the review of its values.", ReadReports),
    _run("list_gaps", "List per company of an Argus project which values are missing and why.", ListGaps),
    Capability("query_transition_plan", "A company's newest transition plan assessment, with its figures.",
               "transition", "read", "router", TransitionPlanQuery, "The plan card's fields and answer_text",
               handler=_transition_plan),
    Capability("read_annual_report",
               "What a US-listed company's newest annual report (10-K, 20-F) says, in its own words: passages of its business, risk factors, "
               "legal proceedings and management discussion for a `query`, or the headings of a `section` (in risk_factors: the risks). "
               "Use it for why, how and what questions; figures come from query_companies.",
               "data_hub", "read", "router", filing_reads.ReadAnnualReportRequest, "ReadAnnualReportResponse",
               handler=lambda req, _who: filing_reads.read_annual_report(req).model_dump(mode="json")),
    Capability("list_filings",
               "Which filings a US-listed company made with SEC and when: annual and quarterly reports, 8-K events, proxy statements, "
               "large shareholders. Says that a filing exists, not what it says.",
               "data_hub", "read", "router", filing_reads.ListFilingsRequest, "ListFilingsResponse",
               handler=lambda req, _who: filing_reads.list_filings(req).model_dump(mode="json")),
)
