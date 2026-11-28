"""The operational ontology: entity kinds, typed relations and trust tiers (spec Phase 1.1)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel

from arp.platform.semantic.trust import TRUST_TIER_ORDER, TrustTier


class EntityKind(StrEnum):
    COMPANY = "Company"
    SECTOR = "Sector"
    SECURITY = "Security"
    PORTFOLIO = "Portfolio"
    HOLDING = "Holding"
    FACT = "Fact"
    DOCUMENT = "Document"
    TRANSITION_BARRIER = "TransitionBarrier"
    THEME_DOSSIER = "ThemeDossier"
    EMERGING_THEME_CANDIDATE = "EmergingThemeCandidate"
    TAXONOMY = "Taxonomy"
    BUSINESS_ACTIVITY = "BusinessActivity"
    THEME_RESEARCH_NOTE = "ThemeResearchNote"
    VALUE_CHAIN_SECTOR = "ValueChainSector"
    ENGAGEMENT = "Engagement"
    VOTE_MEETING = "VoteMeeting"
    RUN = "Run"


class RelationKind(StrEnum):
    HELD_IN = "HELD_IN"
    ISSUES = "ISSUES"
    HAS_FACT = "HAS_FACT"
    CITES = "CITES"
    EXPOSED_TO_THEME = "EXPOSED_TO_THEME"
    SUPPLIES_TO = "SUPPLIES_TO"
    FLOWS_TO = "FLOWS_TO"
    IN_SECTOR = "IN_SECTOR"
    SUBJECT_TO_BARRIER = "SUBJECT_TO_BARRIER"
    ORIGINATED_FROM = "ORIGINATED_FROM"
    DEFINED_BY = "DEFINED_BY"
    HAS_RESEARCH_NOTE = "HAS_RESEARCH_NOTE"
    HAS_ENGAGEMENT = "HAS_ENGAGEMENT"
    HAS_VOTE_MEETING = "HAS_VOTE_MEETING"


class EntitySpec(BaseModel):
    kind: EntityKind
    key: str
    store: str
    workspaces: list[str]


class RelationSpec(BaseModel):
    kind: RelationKind
    from_kind: EntityKind
    to_kind: EntityKind
    attributes: list[str]
    store: str
    optional: bool
    available: bool
    unavailable_reason: str | None = None


class OntologySpec(BaseModel):
    entity_kinds: list[EntitySpec]
    relation_kinds: list[RelationSpec]
    trust_tiers: list[TrustTier]


E = EntityKind
_ENTITIES: tuple[EntitySpec, ...] = tuple(EntitySpec(kind=k, key=key, store=store, workspaces=ws) for k, key, store, ws in (
    (E.COMPANY, "company_uuid", "companies + company_identifiers", ["All"]),
    (E.SECTOR, "(scheme, code)", "companies, IssuerSectorStore, standards_mapping crosswalk", ["All"]),
    (E.SECURITY, "security_id", "securities + security_resolutions", ["Data Hub", "Transition Intel"]),
    (E.PORTFOLIO, "portfolio_id", "portfolios", ["Transition Intel"]),
    (E.HOLDING, "(portfolio_id, security_id, as_of_date)", "holdings", ["Transition Intel"]),
    (E.FACT, "fact_id", "company_facts, published_facts, field_observations", ["Argus", "Data Hub", "Transition Intel"]),
    (E.DOCUMENT, "doc_id", "documents, value_citations", ["Argus", "Data Hub"]),
    (E.TRANSITION_BARRIER, "(sector, jurisdiction, criterion_id)", "barrier_facts, barrier_choices", ["Transition Intel"]),
    (E.THEME_DOSSIER, "dossier_id", "themes/dossiers", ["R&D Lab"]),
    (E.EMERGING_THEME_CANDIDATE, "(run_id, theme_id)", "emerging_themes runs", ["R&D Lab"]),
    (E.TAXONOMY, "(taxonomy_id, version)", "TaxonomyStore", ["R&D Lab"]),
    (E.BUSINESS_ACTIVITY, "(taxonomy_id, version, activity_id)", "Taxonomy.theme.activities", ["R&D Lab"]),
    (E.THEME_RESEARCH_NOTE, "(dossier_id, round)", "themes/research", ["R&D Lab"]),
    (E.VALUE_CHAIN_SECTOR, "(region, sector_code)", "EXIOBASE value_chain (optional)", ["R&D Lab"]),
    (E.ENGAGEMENT, "engagement_id", "stw_engagements, stw_objectives, stw_commitments", ["StewardIQ"]),
    (E.VOTE_MEETING, "meeting_id", "vote_meetings, vote_items, vote_decisions", ["StewardIQ"]),
    (E.RUN, "run_id", "runs", ["All"]),
))

R = RelationKind
# (kind, from, to, attributes, store, optional)
_RELATIONS: tuple[tuple[RelationKind, EntityKind, EntityKind, list[str], str, bool], ...] = (
    (R.HELD_IN, E.SECURITY, E.PORTFOLIO, ["as_of_date", "weight", "market_value_eur"], "holdings", False),
    (R.ISSUES, E.COMPANY, E.SECURITY, [], "security_resolutions + company_identifiers", False),
    (R.HAS_FACT, E.COMPANY, E.FACT, ["period_end", "basis", "status", "valid_from", "valid_to"],
     "company_facts / published_facts", False),
    (R.CITES, E.FACT, E.DOCUMENT, ["page", "quote", "grounded"], "value_citations", False),
    (R.EXPOSED_TO_THEME, E.COMPANY, E.TAXONOMY, ["layer", "exposure_tier", "revenue_share"],
     "theme runs + 3-layer exposure", False),
    (R.SUPPLIES_TO, E.COMPANY, E.COMPANY, ["revenue_share", "effective_date", "published_at"],
     "Neo4j company_graph", True),
    (R.FLOWS_TO, E.VALUE_CHAIN_SECTOR, E.VALUE_CHAIN_SECTOR, ["upstream", "downstream"], "EXIOBASE value_chain", True),
    (R.IN_SECTOR, E.COMPANY, E.SECTOR, ["scheme"], "companies + IssuerSectorStore + crosswalk", False),
    (R.SUBJECT_TO_BARRIER, E.COMPANY, E.TRANSITION_BARRIER, ["sector", "jurisdiction"], "barrier_facts", False),
    (R.ORIGINATED_FROM, E.THEME_DOSSIER, E.EMERGING_THEME_CANDIDATE, [], "Dossier", False),
    (R.DEFINED_BY, E.THEME_DOSSIER, E.TAXONOMY, [], "Dossier", False),
    (R.HAS_RESEARCH_NOTE, E.THEME_DOSSIER, E.THEME_RESEARCH_NOTE, ["round"], "themes/research", False),
    (R.HAS_ENGAGEMENT, E.COMPANY, E.ENGAGEMENT, ["status", "milestone_stage", "escalation_stage", "commitments"],
     "stw_engagements via stewardship_keys", False),
    (R.HAS_VOTE_MEETING, E.COMPANY, E.VOTE_MEETING, ["meeting_date", "items", "decisions"],
     "vote_meetings via stewardship_keys", False),
)

NEO4J_NOT_CONFIGURED = "neo4j_not_configured"
VALUE_CHAIN_NOT_BUILT = "value_chain_not_built"


def build_ontology(*, neo4j_configured: bool, value_chain_built: bool) -> OntologySpec:
    """The full ontology; the two optional relations carry `available` from the caller's configuration."""
    unavailable = {
        R.SUPPLIES_TO: None if neo4j_configured else NEO4J_NOT_CONFIGURED,
        R.FLOWS_TO: None if value_chain_built else VALUE_CHAIN_NOT_BUILT,
    }
    relations = [
        RelationSpec(kind=k, from_kind=f, to_kind=t, attributes=a, store=s, optional=o,
                     available=unavailable.get(k) is None, unavailable_reason=unavailable.get(k))
        for k, f, t, a, s, o in _RELATIONS
    ]
    return OntologySpec(entity_kinds=list(_ENTITIES), relation_kinds=relations, trust_tiers=list(TRUST_TIER_ORDER))


def compact_skeleton() -> str:
    """The always-in-prompt skeleton (D12): entity kinds with keys, relation edges, trust tiers."""
    lines = ["Entities: " + "; ".join(f"{e.kind}({e.key})" for e in _ENTITIES)]
    lines.append("Relations: " + "; ".join(
        f"{f}-[{k}{'?' if o else ''}]->{t}" for k, f, t, _a, _s, o in _RELATIONS))
    lines.append("Trust tiers (high to low): " + ", ".join(TRUST_TIER_ORDER))
    return "\n".join(lines)
