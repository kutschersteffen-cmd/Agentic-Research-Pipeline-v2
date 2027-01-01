"""Every kind of extraction ARP does, and the schema each one reads (spec schema-per-extraction).

Lives in the composition root because a kind's schema is built in the package of the module that reads it, and `presets/registry.py` may not
import those packages. `schema_for` is what the callers of the readers use, so a version a person releases in the Workbench is the one read."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from arp.db.fields import SchemaRegistry
from arp.db.semantic_seed import CAPEX_SCHEMA_ID
from arp.domains.argus.involvement.schema import build_involvement_schema
from arp.domains.stewardiq.vote_dossier_schema import build_ballot_schema
from arp.domains.stewardiq.vote_facts import voting_schema
from arp.domains.transition.research_schema import build_transition_research_schema
from arp.portfolio.climate.schemas import build_climate_schema
from arp.presets.registry import PRESETS, SETUP_SCHEMAS
from arp.research.reading_schemas import build_company_link_schema, build_company_reading_schema
from arp.risk_view.facts_import import _schema as build_risk_schema
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.news_schemas import build_controversy_schema, build_relevance_schema, build_topic_tags_schema
from arp.schemas.schema_template import open_entries
from arp.schemas.showcase import build_simulated_schema


@dataclass(frozen=True)
class ExtractionKind:
    kind: str
    schema_id: str | None
    owner: str
    build: Callable[[], DataPointSchema] | None  # None until the slice that builds the schema; `install-builtins` skips it


def _arp(kind: str, schema_id: str, build: Callable[[], DataPointSchema] | None = None) -> ExtractionKind:
    return ExtractionKind(kind, schema_id, "arp", build)


def _preset(schema_id: str) -> ExtractionKind:
    return _arp(schema_id if not schema_id.startswith("sch_") else schema_id.removeprefix("sch_"), schema_id, PRESETS[schema_id])


EXTRACTION_KINDS: tuple[ExtractionKind, ...] = (
    *(_preset(schema_id) for schema_id in PRESETS),
    _arp("proxy_governance_facts", "sch_proxy_governance_facts", voting_schema),
    _arp("risk_factors_v1", "sch_risk_factors_v1", build_risk_schema),
    _arp("climate_core_v1", "sch_climate_core_v1", build_climate_schema),
    _arp("transition_rulebook", "sch_transition_rulebook"),
    _arp("simulated_esg", "simulated_esg", build_simulated_schema),
    _arp("involvement_activities", "sch_involvement_activities", build_involvement_schema),
    _arp("company_reading", "sch_company_reading", build_company_reading_schema),
    _arp("company_link_type", "sch_company_link_type", build_company_link_schema),
    _arp("ballot_questions", "sch_ballot_questions", build_ballot_schema),
    _arp("transition_research", "sch_transition_research", build_transition_research_schema),
    _arp("news_topic_tags", "sch_news_topic_tags", build_topic_tags_schema),
    _arp("news_controversy", "sch_news_controversy", build_controversy_schema),
    _arp("news_relevance", "sch_news_relevance", build_relevance_schema),
    ExtractionKind("theme_activity_values", None, "theme-lab", None),
)


def kind_of(kind: str) -> ExtractionKind:
    return next(k for k in EXTRACTION_KINDS if k.kind == kind)


def setup_group(schema_id: str, of_theme: Callable[[str], bool]) -> Literal["standard", "own"] | None:
    """Where Argus Setup offers the schema: one of the nine, a person's own, or not at all (another shipped schema, one Theme Lab made)."""
    if schema_id in SETUP_SCHEMAS:
        return "standard"
    shipped = {CAPEX_SCHEMA_ID, *(k.schema_id for k in EXTRACTION_KINDS)}  # the capex schema is seeded, not a kind
    if schema_id in shipped or of_theme(schema_id):
        return None
    return "own"


def schema_for(kind: str, registry: SchemaRegistry) -> DataPointSchema:
    """The latest released version of the kind's schema if the register has one, else the schema its module builds."""
    entry = kind_of(kind)
    if entry.schema_id is not None:
        try:
            return registry.latest_released(entry.schema_id)
        except KeyError:
            pass
    if entry.build is None:
        raise LookupError(f"{kind}: no released schema and none built yet")
    return entry.build()


def kinds_overview(registry: SchemaRegistry) -> list[dict]:
    """One row per kind for `GET /api/extraction/kinds` and `arp extract kinds`; a kind without a released version has nulls."""
    released = registry.latest_released_many([k.schema_id for k in EXTRACTION_KINDS if k.schema_id is not None])
    rows = []
    for entry in EXTRACTION_KINDS:
        row = {"kind": entry.kind, "schema_id": entry.schema_id, "schema_name": None, "owner": entry.owner,
               "version": None, "fields": None, "open_entries": None, "template_complete": None}
        if (schema := released.get(entry.schema_id)) is not None:
            gaps = sum(len(open_entries(f)) for f in schema.fields)
            row.update(schema_name=schema.name, version=schema.version, fields=len(schema.fields), open_entries=gaps, template_complete=gaps == 0)
        rows.append(row)
    return rows


_ANY = "reads the fields of whichever schema a run uses (the Argus pipeline), not a kind of its own"
_AGENT = "an agent turn or a written answer for a person, not a value read from a document"
_DRAFT = "drafts a schema, rule, formula or text for a person to check; it reads no value about a company"
_STRUCTURE = "builds the structure of a theme or taxonomy (decision 7 of the spec)"
_REPORT = "writes, checks or lays out a report, slide or card from facts ARP already holds"
_TOOL = "a golden-set, benchmark or review tool around a reading, not a reading"
_JUDGEMENT = "a model judgement over a company or theme (a classification or an opinion), not a value read from a document; named for the owner, not covered by this spec"
_DOCS = "works on the document itself (outline, summary, search) before any value is read"

# Every module under arp/ that calls the structured model call (text search `complete_structured` plus an opening bracket) outside arp/llm, arp/platform and arp/api/routers, as (kind, reason): a kind of
# EXTRACTION_KINDS with an empty reason, or None and why it is not a kind of this spec. A test finds the modules by that text search.
READERS: dict[str, tuple[str | None, str]] = {
    "domains/argus/involvement/reading.py": ("involvement_activities", ""),
    "research/company_reading.py": ("company_reading", ""),
    "research/company_links.py": ("company_link_type", ""),
    "domains/stewardiq/vote_analysis.py": ("ballot_questions", ""),
    "domains/transition/research.py": ("transition_research", ""),
    "emerging_themes/extraction.py": ("news_topic_tags", ""),
    "portfolio/news/classifier.py": ("news_controversy", ""),
    "research/rd_exposure/news_scoring.py": ("news_relevance", ""),
    "extraction/segment_extraction.py": ("segment_revenue", ""),
    "extraction/plan_extraction.py": ("transition_plan_actions", ""),
    "risk_view/view.py": ("risk_factors_v1", ""),
    "extraction/extractor_agent.py": (None, _ANY),
    "extraction/shared_reading.py": (None, _ANY),
    "extraction/verifier_agent.py": (None, _ANY),
    "extraction/adjudicator.py": (None, _ANY),
    "extraction/evidence_gate.py": (None, _ANY),
    "extraction/read_again.py": (None, _ANY),
    "extraction/read_unread.py": (None, _ANY),
    "extraction/object_reading.py": (None, _ANY),
    "extraction/vision_check.py": (None, _ANY),
    "extraction/rule_questions.py": (None, _ANY),
    "extraction/critical_review.py": (None, _ANY),
    "extraction/formula_draft.py": (None, _DRAFT),
    "extraction/schema_builder.py": (None, _DRAFT),
    "extraction/schema_from_document.py": (None, _DRAFT),
    "domains/argus/calculations/draft.py": (None, _DRAFT),
    "domains/argus/calculations/words.py": (None, _DRAFT),
    "domains/argus/projects/improve.py": (None, _DRAFT),
    "domains/argus/projects/schema_check.py": (None, _DRAFT),
    "cli/calculation_words_golden.py": (None, _TOOL),
    "agent_board/golden.py": (None, _TOOL),
    "argus_bench/bench.py": (None, _TOOL),
    "golden_set/refine.py": (None, _TOOL),
    "refine/agent.py": (None, _TOOL),
    "run_review/agent.py": (None, _TOOL),
    "job_runtime/run_trace.py": (None, _TOOL),
    "agent/assignment.py": (None, _AGENT),
    "agent/explorations.py": (None, _AGENT),
    "agent/loop.py": (None, _AGENT),
    "agent/presentation/gather.py": (None, _AGENT),
    "agent/quant_loop.py": (None, _AGENT),
    "agent_board/draw.py": (None, _AGENT),
    "argus/assist_text.py": (None, _AGENT),
    "portfolio/qa_agent.py": (None, _AGENT),
    "research_desk/turn.py": (None, _AGENT),
    "smart_search.py": (None, _AGENT),
    "standins.py": (None, "the stand-in model used instead of a paid one"),
    "preflight.py": (None, "a check that a model key works"),
    "cli/theme.py": (None, _STRUCTURE),
    "domains/rd_lab/theme_builder/proposals.py": (None, _STRUCTURE),
    "domains/rd_lab/theme_catalog.py": (None, _STRUCTURE),
    "research/activity_generator.py": (None, _STRUCTURE),
    "research/authority_taxonomy/discovery.py": (None, _STRUCTURE),
    "research/authority_taxonomy/extract.py": (None, _STRUCTURE),
    "research/authority_taxonomy/matching.py": (None, _STRUCTURE),
    "research/taxonomy_sources/activity_merge.py": (None, _STRUCTURE),
    "research/taxonomy_sources/authority_extraction.py": (None, _STRUCTURE),
    "research/taxonomy_sources/compare.py": (None, _STRUCTURE),
    "research/taxonomy_sources/corpus_synthesis.py": (None, _STRUCTURE),
    "research/taxonomy_sources/discovery.py": (None, _STRUCTURE),
    "themes/research.py": (None, _STRUCTURE),
    "research/indirect_exposure/company_mapper.py": (None, "maps sectors to companies (decision 7 of the spec)"),
    "research/indirect_exposure/core_sectors.py": (None, "maps sectors to companies (decision 7 of the spec)"),
    "discovery/identity_agents.py": (None, "decides whether two records are the same company, not a value about it"),
    "ingestion/doc_tree.py": (None, _DOCS),
    "domains/rd_lab/research_folder/agent.py": (None, _AGENT),
    "domains/rd_lab/research_folder/watch_agent.py": (None, "finds numbers in a new report for the watch of a research folder; named for the owner, not covered by this spec"),
    "domains/rd_lab/company_risks/run.py": (None, "collects and compares company risks and proposes theses; named for the owner, not covered by this spec"),
    "research/risk_assessment.py": (None, "finds mitigation quotes in a risk disclosure; named for the owner, not covered by this spec"),
    "research/lifecycle_classifier.py": (None, _JUDGEMENT),
    "emerging_themes/company_role.py": (None, _JUDGEMENT),
    "research/matcher_agents.py": (None, _JUDGEMENT),
    "research/standards_mapping/gics.py": (None, _JUDGEMENT),
    "emerging_themes/context_brief.py": (None, _REPORT),
    "emerging_themes/synthesis.py": (None, _REPORT),
    "domains/stewardiq/desk/proposals.py": (None, _REPORT),
    "domains/stewardiq/desk/report_check.py": (None, _REPORT),
    "domains/stewardiq/desk/report_draft.py": (None, _REPORT),
    "reporting/content_planner.py": (None, _REPORT),
    "reporting/fit.py": (None, _REPORT),
    "reporting/slide_fill.py": (None, _REPORT),
    "reporting/storyline.py": (None, _REPORT),
    "reporting/visual_qa.py": (None, _REPORT),
    "rfp/detect.py": (None, _REPORT),
    "rfp/draft.py": (None, _REPORT),
    "rfp/library.py": (None, _REPORT),
    "orchestration/plan_planner.py": (None, _AGENT),
    "orchestration/task_plan.py": (None, _AGENT),
}
