"""Deterministic, zero-LLM read primitives over the registered domain adapters (spec Phase 2.2).

Every primitive checks the metric policy, the caller's `Principal` (holdings grant, vendor entitlements) and the
trust floor here, in the platform, then reaches stores only through the ports registered at `wire()`. The routes in
`arp.api.routers.semantic` and, from Slice 4, the Code Mode sandbox call these same functions."""

from __future__ import annotations

import json
import re
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import cached_property
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from arp.core.auth import Principal
from arp.core.company_names import NameFit, alias_isin, best_fits, fit
from arp.core.gics import sector_name
from arp.core.regions import country_name
from arp.platform.semantic import registry, working
from arp.platform.semantic.holdings_working import Lookup, working_of
from arp.platform.semantic.key_figure_values import amount, work_out
from arp.platform.semantic.key_figure_working import note_inputs
from arp.platform.semantic.key_figures import BY_ID, STORED, stored_inputs
from arp.platform.semantic.metrics import (
    AggregationPolicy,
    InvalidAggregationError,
    MetricDef,
    check_aggregation,
    merge_catalog,
    search_catalog,
)
from arp.platform.semantic.ontology import EntityKind, OntologySpec, RelationKind, build_ontology, compact_skeleton
from arp.platform.semantic.ports import HoldingRow, NameHit, StoredFact
from arp.platform.semantic.trust import (
    DEFAULT_TRUST_FLOOR,
    FactCandidate,
    Pick,
    ProvenanceEnvelope,
    TrustFloor,
    TrustTier,
    allowed_tiers,
    is_entitled,
    pick_fact,
)

P = AggregationPolicy
UNRESOLVED_REFERENCE = "Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first."
_TYPED_ID = re.compile(r"^(ISIN|LEI|CIK|UNIVERSE|PERMID):\S+$")
SIMULATED_NOTE = "Simulated: {n} of the {total} values in scope are simulated ESG data (arp showcase load), not real data."
HOLDINGS_GRANT = "holdings_reader"
GROUP_DIMENSIONS = ("portfolio_id", "company_id", "sector", "country", "currency", "asset_class")
_TP_METRICS = ("tp_walk_share_pct", "tp_indicators_disclosed", "tp_walk_count", "tp_talk_count", "tp_confidence_pct")
_STEWARDSHIP_COUNTS = ("open_engagements", "open_commitments")


class UnresolvedEntityReference(ValueError):
    """A bare company name (or other non-canonical key) passed to an analytical primitive; HTTP 422."""


class UnknownMetricError(ValueError):
    """An id that is neither a stored field nor a built-in metric; HTTP 422."""


class SemanticQueryError(ValueError):
    """A well-formed request the layer cannot answer as asked (e.g. a missing adapter); HTTP 422."""


class SemanticAccessError(PermissionError):
    """The principal lacks a grant the primitive requires; HTTP 403."""


# --- request and response models -----------------------------------------------------------------------------


class DescribeOntologyRequest(BaseModel):
    entity_kind: EntityKind | None = None


class DescribeOntologyResponse(BaseModel):
    ontology: OntologySpec
    skeleton: str


class SearchMetricsRequest(BaseModel):
    query: str | None = None
    domain: str | None = None
    field_ids: list[str] | None = None
    limit: int = Field(25, ge=1, le=500)


class SearchMetricsResponse(BaseModel):
    metrics: list[MetricDef]


class Identifier(BaseModel):
    scheme: str
    value: str


class EntityCandidate(BaseModel):
    id: str
    kind: str
    name: str
    company_uuid: str | None = None
    country: str | None = None
    sector: str | None = None
    is_restricted: bool = False
    identifiers: list[Identifier] = []
    match_reason: str


class ResolveEntitiesRequest(BaseModel):
    query: str = Field(min_length=1)
    kind: Literal["company", "portfolio", "taxonomy", "dossier", "sector"] = "company"
    limit: int = Field(10, ge=1, le=50)


class ResolveEntitiesResponse(BaseModel):
    status: Literal["exact", "ambiguous", "not_found"]
    candidates: list[EntityCandidate]


class QueryFactsRequest(BaseModel):
    company_ids: list[str] | None = None
    field_ids: list[str] = Field(min_length=1)
    period_end: str | None = None
    as_of: str | None = None
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR
    include_citations: bool = False
    include_names: bool = False  # each row with its company's name
    limit: int = Field(500, ge=1, le=5000)


class FactRow(BaseModel):
    company_id: str
    company_name: str | None = None
    field_id: str  # as requested (a built-in metric id or a stored field id)
    field_name: str | None = None
    stored_field_id: str
    period_end: str | None
    basis: str
    value: Any
    unit: str | None = None
    canonical_value: float | None = None
    canonical_unit: str | None = None
    tier: TrustTier
    source: str | None = None
    valid_from: str | None = None
    citations: list[dict[str, Any]] = []


class QueryFactsResponse(BaseModel):
    rows: list[FactRow]
    companies_without_value: list[str] = []  # with include_names: the companies asked for that have no value at this trust floor
    provenance: ProvenanceEnvelope


UNRESOLVED_GROUP = "(unresolved)"


class AggregateHoldingsRequest(BaseModel):
    portfolio_ids: list[str] | None = None
    metric_id: str
    aggregation: str | None = None
    group_by: Literal["portfolio_id", "company_id", "sector", "country", "currency", "asset_class"] | None = None
    filters: dict[str, str | list[str]] = Field({}, json_schema_extra={"propertyNames": {"enum": list(GROUP_DIMENSIONS)}})
    top_n: int | None = Field(None, ge=1, le=100)  # with group_by: only the n largest groups, largest first
    include_names: bool = False  # the names of the asked portfolios, and of groups whose key is an id
    as_of: str | None = None
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR


class AggregateGroup(BaseModel):
    key: str
    label: str | None = None  # with include_names: the company's or portfolio's name; None for a key that already reads as text
    value: float | None
    provenance: ProvenanceEnvelope


class AggregateHoldingsResponse(BaseModel):
    metric_id: str
    aggregation: str
    value: float | None
    numerator_count: int | None = None
    denominator_count: int | None = None
    groups: list[AggregateGroup] | None = None
    group_count: int | None = None  # before `top_n`
    top_value: float | None = None  # the `top_n` groups together, for a metric that adds up
    metric_name: str | None = None
    unit: str | None = None
    portfolio_names: list[str] = []  # with include_names: of the asked portfolios; empty for all of them
    provenance: ProvenanceEnvelope


class QueryStewardshipRequest(BaseModel):
    company_ids: list[str] | None = None
    portfolio_id: str | None = None
    as_of: str | None = None
    status: str | None = None
    theme: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    include_commitments: bool = True
    include_votes: bool = False
    include_activities: bool = False
    include_transitions: bool = False
    voice_eligible_only: bool = False
    limit: int = Field(200, ge=1, le=500)


class PortfolioStewardshipCoverage(BaseModel):
    portfolio_id: str
    total_company_count: int
    engaged_company_count: int
    engaged_weight_pct: float
    unengaged_top_companies: list[dict[str, Any]] = []


class EngagementRow(BaseModel):
    engagement_id: str
    company_id: str | None  # canonical UUID; None when the stewardship key does not bridge (see unmapped_keys)
    stw_company_id: str
    company_name: str | None = None
    theme: str | None = None
    fir_theme: str | None = None
    rationale: str | None = None
    status: str | None = None
    severity: str | None = None
    interaction_class: str | None = None
    voice_eligible: bool = False
    collaboration_mode: str | None = None
    coalition_role: str | None = None
    milestone_stage: str | None = None
    escalation_stage: str | None = None
    started_at: str | None = None
    objectives: list[dict[str, Any]] = []
    commitments: list[dict[str, Any]] = []
    vote_meetings: list[dict[str, Any]] = []
    activities: list[dict[str, Any]] = []
    transitions: list[dict[str, Any]] = []


class QueryStewardshipResponse(BaseModel):
    rows: list[EngagementRow]
    portfolio_coverage: PortfolioStewardshipCoverage | None = None
    provenance: ProvenanceEnvelope


VoteReason = Literal["independence", "overboarding", "attendance", "gender_diversity", "voting_rights"]


class QueryVotesRequest(BaseModel):
    company_ids: list[str] | None = None
    companies: list[str] = Field(default_factory=list, max_length=10)  # company names as typed
    portfolio_id: str | None = None
    as_of: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    category: str | None = None
    reason: VoteReason | None = None  # only the votes against management whose published reason names it
    against_management_only: bool = False
    overrides_only: bool = False
    summary_only: bool = False
    limit: int = Field(200, ge=1, le=500)


class NotableVote(BaseModel):
    """One item voted against management, as `VoteSummary.notable` lists it."""

    issuer: str | None = None
    meeting_date: str | None = None
    description: str | None = None
    vote: str | None = None
    management_recommendation: str | None = None
    categories: list[str] = []
    override: bool = False


class VoteScopeCompany(BaseModel):
    query: str
    matched_issuers: list[str] = []
    meetings: int = 0


class VoteScope(BaseModel):
    """What a `query_votes` answer covered: the typed names with the issuers they matched, the dates and the category."""

    companies: list[VoteScopeCompany] = []
    date_from: str | None = None
    date_to: str | None = None
    category: str | None = None


class VoteSubject(BaseModel):
    """The items of one subject at one company."""

    company: str
    subject: str  # elections | auditor | pay | capital | shareholder_proposals | other
    items: int
    against_management: int


class VoteReasonCount(BaseModel):
    """Votes on the same kind of item: all, against management, of these with a published reason, and of these with the asked one."""

    votes: int
    against_management: int
    with_published_reason: int
    items: int


class VoteReasonCompany(VoteReasonCount):
    company: str
    parts: dict[str, int]  # independence: board | committees | chair_and_ceo; one vote may name several
    candidates: dict[str, list[str]]  # meeting day -> who


class VoteReasonSummary(VoteReasonCount):
    """How often the asked reason was given, among the votes on the same kind of item."""

    reason: VoteReason
    subjects: list[str]  # the kinds of item, as `VoteSubject.subject`
    without_published_reason: int
    by_year: dict[str, VoteReasonCount] = {}
    guidelines: list[str] = []  # what we expect, in the words of the guideline sections the reasons name
    companies: list[VoteReasonCompany] = []  # when at most 10 companies are in scope


class VoteReasonNamed(BaseModel):
    """One of our rules, as the published reasons name it."""

    section: str  # of our voting guidelines, such as `1.1.7`
    expects: str
    votes: int
    alone: int  # of these, the votes that name no other rule
    companies: dict[str, int]


class VoteReasonsNamed(BaseModel):
    """How often each of our rules led to a vote against management. One vote may name several."""

    against_management: int
    without_published_reason: int
    without_section: int  # a reason is stored, but it names none of our rules
    companies: list[str]
    rows: list[VoteReasonNamed]


class VoteSummary(BaseModel):
    total_items: int = 0
    meetings_count: int = 0
    for_count: int = 0
    against_count: int = 0
    abstain_count: int = 0
    withhold_count: int = 0
    against_management_count: int = 0
    override_count: int = 0
    linked_to_engagement_count: int = 0
    by_company: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_year: dict[str, dict[str, Any]] = {}
    against_management_pct: float = 0.0
    against_management_by_company: dict[str, int] = {}
    against_management_by_category: dict[str, int] = {}
    notable: list[NotableVote] = []
    by_subject: list[VoteSubject] = []  # when at most 10 companies are in scope
    first_meeting: str | None = None
    last_meeting: str | None = None
    reason: VoteReasonSummary | None = None  # when the request names a reason
    reasons: VoteReasonsNamed | None = None  # when at most 10 companies are in scope and a vote went against management
    not_governance_count: int = 0  # category `governance`: shareholder proposals on other matters, left out


class VoteRow(BaseModel):
    meeting_id: str
    meeting_date: str | None = None
    meeting_type: str | None = None
    company_id: str | None = None
    stw_company_id: str | None = None
    issuer_name: str | None = None
    item_id: str
    item_number: str | None = None
    description: str | None = None
    categories: list[str] = []
    proponent: str | None = None
    management_recommendation: str | None = None
    vote: str | None = None
    against_management: bool = False
    rationale: str | None = None
    policy_direction: str | None = None
    final_direction: str | None = None
    override_reason: str | None = None
    linked_objectives: list[dict[str, Any]] = []


class QueryVotesResponse(BaseModel):
    summary: VoteSummary
    total_matching: int
    truncated: bool = False
    rows: list[VoteRow] = []
    voted_by: list[str] = []  # whose votes these are, when the store knows
    scope: VoteScope = VoteScope()
    provenance: ProvenanceEnvelope


class QueryVoiceLedgerRequest(BaseModel):
    company_ids: list[str] | None = None
    portfolio_id: str | None = None
    as_of: str | None = None
    audience: Literal["external", "internal_audit"] = "external"
    theme: str | None = None
    category: str | None = None
    min_level: int | None = Field(None, ge=1, le=4)
    include_assessments: bool = True
    limit: int = Field(200, ge=1, le=500)


class QueryVoiceLedgerResponse(BaseModel):
    audience: Literal["external", "internal_audit"]
    view: str
    total_matching: int
    truncated: bool = False
    masked_l3_count: int
    excluded_dialogues_count: int
    rows: list[dict[str, Any]] = []
    provenance: ProvenanceEnvelope


class QueryStewardshipPolicyRequest(BaseModel):
    query: str | None = Field(None, max_length=200)
    programme_id: str | None = None
    sector_code: str | None = None
    pillar: str | None = None
    include_documents: bool = True
    doc_limit: int = Field(10, ge=1, le=30)


class QueryStewardshipPolicyResponse(BaseModel):
    programmes: list[dict[str, Any]] = []
    expectations: list[dict[str, Any]] = []
    objective_library: list[dict[str, Any]] = []
    sector_material_risks: list[dict[str, Any]] = []
    rfp_library_entries: list[dict[str, Any]] = []
    document_passages: list[dict[str, Any]] = []
    provenance: ProvenanceEnvelope


class QueryStewardshipBriefRequest(BaseModel):
    query: str | None = Field(None, max_length=200)
    portfolio_id: str | None = None
    company_ids: list[str] | None = None
    companies: list[str] = Field(default_factory=list, max_length=10)
    date_from: str | None = None
    date_to: str | None = None
    as_of: str | None = None
    audience: Literal["external", "internal_audit"] = "external"
    limit: int = Field(20, ge=1, le=100)


class QueryStewardshipBriefResponse(BaseModel):
    audience: str = "external"
    summary: dict[str, Any] = {}
    answer_text: str
    rows: list[dict[str, Any]] = []
    provenance: ProvenanceEnvelope


class QueryOperationsRequest(BaseModel):
    target: Literal["issues", "outputs", "feeds"]
    filters: dict[str, str | int | float | bool | None] = {}
    contains: str | None = None
    limit: int = Field(200, ge=1, le=2000)


class QueryOperationsResponse(BaseModel):
    target: str
    total: int
    rows: list[dict[str, Any]]
    provenance: ProvenanceEnvelope


# --- shared helpers --------------------------------------------------------------------------------------------


_CATALOG_TTL_S = 5.0
_CATALOG_LOCK = threading.Lock()
_catalog_cache: tuple[object, float, list[MetricDef]] | None = None


def invalidate_catalog_cache() -> None:
    """Clear the short-lived MetricCatalog process cache (called after overlay writes or adapter swaps)."""
    global _catalog_cache
    with _CATALOG_LOCK:
        _catalog_cache = None


def _catalog() -> list[MetricDef]:
    import time

    global _catalog_cache
    source = registry.get("MetricSource")
    now = time.monotonic()
    with _CATALOG_LOCK:
        if _catalog_cache is not None and _catalog_cache[0] is source and now - _catalog_cache[1] < _CATALOG_TTL_S:
            return _catalog_cache[2]
    merged = merge_catalog(source.list_metrics(), source.overlays())
    with _CATALOG_LOCK:
        _catalog_cache = (source, now, merged)
    return merged


def _metric(metric_id: str, catalog: list[MetricDef] | None = None) -> MetricDef:
    for m in catalog if catalog is not None else _catalog():
        if m.field_id == metric_id:
            return m
    raise UnknownMetricError(f"unknown field or metric: {metric_id}")


def _company_refs(company_ids: list[str] | None) -> tuple[list[str] | None, list[str]]:
    """Canonical UUIDs for the given refs, plus the typed ids that resolve to no company. A bare name fails."""
    if company_ids is None:
        return None, []
    uuids: list[str] = []
    typed: list[str] = []
    for ref in company_ids:
        ref = ref.strip()
        try:
            uuids.append(str(UUID(ref)))
            continue
        except ValueError:
            pass
        if not _TYPED_ID.match(ref):
            raise UnresolvedEntityReference(UNRESOLVED_REFERENCE)
        typed.append(ref)
    unmapped: list[str] = []
    if typed:
        resolved = registry.get("EntityResolver").resolve_refs(typed)
        for ref in typed:
            if resolved.get(ref):
                uuids.append(resolved[ref])
            else:
                unmapped.append(ref)
    return list(dict.fromkeys(uuids)), unmapped


def _restricted(company_uuids: Iterable[str]) -> list[str]:
    ids = sorted(set(company_uuids))
    if not ids:
        return []
    return registry.get("EntityResolver").restricted(ids)


def _ts(sf: StoredFact) -> str | None:
    return sf.valid_from.isoformat() if sf.valid_from is not None else None


class _Picked:
    """The precedence rule applied per (company, field, period_end, basis), after entitlement and wall_id filters."""

    def __init__(self, facts: list[StoredFact], floor: TrustFloor, principal: Principal) -> None:
        self.filtered_by: dict[str, set[str]] = defaultdict(set)  # company -> the sources left out
        self.wall_filtered_count = 0
        by_key: dict[tuple, list[StoredFact]] = defaultdict(list)
        for sf in facts:
            fact_wall = getattr(sf, "wall_id", None)
            if fact_wall is not None and principal.wall_id != fact_wall:
                self.wall_filtered_count += 1
                continue
            if not is_entitled(sf.source_slug, principal.entitled_sources):
                self.filtered_by[sf.company_uuid].add(sf.source_slug or "")
                continue
            by_key[(sf.company_uuid, sf.field_id, sf.period_end, sf.basis)].append(sf)
        self.rows: list[tuple[StoredFact, Pick]] = []
        for key in sorted(by_key, key=lambda k: tuple("" if v is None else str(v) for v in k)):
            group = by_key[key]
            cands = [FactCandidate(TrustTier(sf.tier), sf.value, sf.valid_from, sf.source) for sf in group]
            pick = pick_fact(cands, floor)
            if pick is not None:
                self.rows.append((group[next(i for i, c in enumerate(cands) if c is pick.winner)], pick))

    def add(self, facts: list[StoredFact], source: _Picked) -> None:
        """Values worked out from the rows of `source`."""
        self.rows += [(f, Pick(FactCandidate(TrustTier(f.tier), f.value, f.valid_from, f.source))) for f in facts]
        self.wall_filtered_count += source.wall_filtered_count
        for company, left_out in source.filtered_by.items():
            self.filtered_by[company] |= left_out

    @property
    def filtered(self) -> set[str]:
        return set().union(*self.filtered_by.values())

    def envelope(self, floor: TrustFloor, as_of: str | None, **kw) -> ProvenanceEnvelope:
        tiers: dict[str, int] = defaultdict(int)
        for sf, _ in self.rows:
            tiers[sf.tier] += 1
        simulated = tiers.get(TrustTier.SIMULATED.value, 0)
        extra_warnings = set(kw.pop("warnings", []))
        if self.wall_filtered_count:
            extra_warnings.add(f"Filtered {self.wall_filtered_count} facts across information barrier (wall_id)")
        warnings = sorted({w for _, p in self.rows for w in p.warnings} | extra_warnings)
        return ProvenanceEnvelope(
            trust_floor=floor, as_of=as_of, coverage_by_tier=dict(tiers),
            conflicting_sources_count=sum(p.conflicting for _, p in self.rows), simulated_count=simulated,
            simulated_note=SIMULATED_NOTE.format(n=simulated, total=len(self.rows)) if simulated else "",
            licences=sorted({sf.licence for sf, _ in self.rows if sf.licence}),
            filtered_unentitled_sources=sorted(self.filtered), warnings=warnings, **kw,
        )


def _number(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


# --- describe_ontology, search_metrics, resolve_entities -------------------------------------------------------


def describe_ontology(
    req: DescribeOntologyRequest, *, value_chain_built: bool,
) -> DescribeOntologyResponse:
    spec = build_ontology(value_chain_built=value_chain_built)
    if req.entity_kind is not None:
        k = req.entity_kind
        spec = spec.model_copy(update={
            "entity_kinds": [e for e in spec.entity_kinds if e.kind == k],
            "relation_kinds": [r for r in spec.relation_kinds if k in (r.from_kind, r.to_kind)],
        })
    return DescribeOntologyResponse(ontology=spec, skeleton=compact_skeleton())


def search_metrics(req: SearchMetricsRequest) -> SearchMetricsResponse:
    found = search_catalog(_catalog(), q=req.query, domain=req.domain)
    if req.field_ids is not None:
        wanted = set(req.field_ids)
        found = [m for m in found if m.field_id in wanted or m.source_field_id in wanted]
    return SearchMetricsResponse(metrics=found[: req.limit])


def _candidate(hit: NameHit, kind: str) -> EntityCandidate:
    c = hit.company
    return EntityCandidate(
        id=hit.id, kind=kind, name=hit.name, match_reason=hit.match_reason,
        company_uuid=c.company_uuid if c else None, country=c.country if c else None,
        sector=c.sector if c else None, is_restricted=c.is_restricted if c else False,
        identifiers=[Identifier(scheme=s, value=v) for s, v in c.identifiers] if c else [],
    )


def resolve_entities(req: ResolveEntitiesRequest) -> ResolveEntitiesResponse:
    """Exact when exactly one candidate matches by id, typed identifier or normalised name; a fuzzy match is always
    `ambiguous`, never silently one company (anti-goal)."""
    if req.kind in ("taxonomy", "dossier"):
        hits = registry.get("ThemeSource").find(req.kind, req.query, req.limit)
    else:
        hits = registry.get("EntityResolver").search(req.query, req.kind, req.limit)
    exact = [h for h in hits if h.exact]
    if len(exact) == 1:
        return ResolveEntitiesResponse(status="exact", candidates=[_candidate(exact[0], req.kind)])
    if not hits:
        return ResolveEntitiesResponse(status="not_found", candidates=[])
    ordered = exact + [h for h in hits if not h.exact]
    return ResolveEntitiesResponse(status="ambiguous", candidates=[_candidate(h, req.kind) for h in ordered[: req.limit]])


# --- query_facts -----------------------------------------------------------------------------------------------


def _stored_fields(field_ids: list[str], catalog: list[MetricDef]) -> dict[str, str]:
    """Requested id -> the stored field (or `tp_*` metric) it reads. Built-ins map through Phase 1.3."""
    by_id = {m.field_id: m for m in catalog}
    builtin_sources = {m.source_field_id for m in catalog if m.source_kind == "builtin" and m.source_field_id}
    out: dict[str, str] = {}
    for fid in field_ids:
        m = by_id.get(fid)
        if m is not None and m.source_kind == "builtin":
            if m.source_field_id:
                out[fid] = m.source_field_id
            elif fid in _TP_METRICS:
                out[fid] = fid
            else:
                raise SemanticQueryError(f"metric {fid} is not a company fact; use aggregate_holdings")
        elif m is not None or fid in builtin_sources:
            out[fid] = fid
        else:
            raise UnknownMetricError(f"unknown field or metric: {fid}")
    return out


def _formula_inputs(stored: Iterable[str], catalog: list[MetricDef]) -> dict[str, str]:
    """The stored fields the key figures among `stored` are worked out from -> what their formulas call them."""
    figures = [BY_ID[f] for f in stored if f in BY_ID]
    key_of = {STORED[key]: key for figure in figures for key in stored_inputs(figure)}
    return {m.field_id: key_of[m.name] for m in catalog if m.source_kind == "provider" and m.name in key_of}


def _whole_company(rows: Iterable[tuple[StoredFact, Pick]]) -> list[StoredFact]:
    """The annual figures of whole companies: a segment's value has a `basis`, a forecast ends after today."""
    today = datetime.now(UTC).date().isoformat()
    return [sf for sf, _ in rows if not sf.basis and amount(sf) is not None and (sf.period_end is None or sf.period_end <= today)]


def _transition_cutoff(value: str) -> datetime:
    """A date means midnight UTC. A timestamp must specify its own offset."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return datetime.fromisoformat(value).replace(tzinfo=UTC)
        instant = datetime.fromisoformat(value)
        if instant.tzinfo is not None:
            return instant.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise SemanticQueryError("Invalid transition as_of date or timestamp") from exc
    raise SemanticQueryError("Transition as_of timestamps require a UTC offset")


def _gather(
    uuids: list[str] | None, stored: Iterable[str], *, period_end: str | None, as_of: str | None,
    include_citations: bool = False, limit: int = 5000, snapshot_date: str | None = None,
) -> list[StoredFact]:
    stored = list(dict.fromkeys(stored))
    tp = [s for s in stored if s in _TP_METRICS]
    plain = [s for s in stored if s not in _TP_METRICS]
    cutoff = _transition_cutoff(as_of) if tp and as_of is not None else None
    facts: list[StoredFact] = []
    if plain:
        facts += registry.get("FactSource").facts(
            uuids, plain, period_end=period_end, as_of=as_of, include_citations=include_citations, limit=limit,
            snapshot_date=snapshot_date,
        )
    if tp and period_end is None:
        if snapshot_date is not None:
            snapshot = _transition_cutoff(snapshot_date)
            cutoff = min(snapshot, cutoff) if cutoff else snapshot
        facts += registry.get("TransitionSource").plan_metrics(uuids, tp, as_of=cutoff)
    return facts


def query_facts(req: QueryFactsRequest, principal: Principal) -> QueryFactsResponse:
    catalog = _catalog()
    mapping = _stored_fields(req.field_ids, catalog)
    uuids, unmapped = _company_refs(req.company_ids)
    facts = _gather(uuids, [f for f in mapping.values() if f not in BY_ID], period_end=req.period_end, as_of=req.as_of,
                    include_citations=req.include_citations, limit=req.limit)
    picked = _Picked(facts, req.trust_floor, principal)
    if inputs := _formula_inputs(mapping.values(), catalog):  # with every year, as an average needs the year before
        stored = _Picked(_gather(uuids, inputs, period_end=None, as_of=req.as_of), req.trust_floor, principal)
        worked_out = work_out(_whole_company(stored.rows), [f for f in mapping.values() if f in BY_ID], inputs)
        asked = [f for f in worked_out.facts if req.period_end in (None, f.period_end)]
        picked.add(asked, stored)
        note_inputs(worked_out, asked, {cid: c.name for cid, c in registry.get("EntityResolver").describe(sorted({f.company_uuid for f in asked})).items()} if working.recording() else {})
    field_names = {m.field_id: m.name for m in catalog}
    requested_for: dict[str, list[str]] = defaultdict(list)
    for fid, stored in mapping.items():
        requested_for[stored].append(fid)
    rows = [
        FactRow(
            company_id=sf.company_uuid, field_id=fid, field_name=field_names.get(fid), stored_field_id=sf.field_id,
            period_end=sf.period_end, basis=sf.basis, value=sf.value, unit=sf.unit, canonical_value=sf.canonical_value,
            canonical_unit=sf.canonical_unit, tier=TrustTier(sf.tier), source=sf.source, valid_from=_ts(sf),
            citations=list(sf.citations),
        )
        for sf, _ in picked.rows for fid in requested_for[sf.field_id]
    ][: req.limit]
    found = {sf.company_uuid for sf, _ in picked.rows}  # before the cut to `limit`: a company whose rows were cut has values
    named = registry.get("EntityResolver").describe(sorted(found | set(uuids or []))) if req.include_names else {}
    rows = [r.model_copy(update={"company_name": named[r.company_id].name}) if r.company_id in named else r for r in rows]
    missing = 0
    if uuids is not None:
        have = {(r.company_id, r.field_id) for r in rows}
        missing = sum((cid, fid) not in have for cid in uuids for fid in req.field_ids)
        missing += len(unmapped) * len(req.field_ids)
    involved = uuids if uuids is not None else [r.company_id for r in rows]
    envelope = picked.envelope(req.trust_floor, req.as_of, missing_count=missing, unmapped_keys=unmapped,
                               restricted_issuers=_restricted(involved))
    without = [named[c].name for c in uuids or [] if c in named and c not in found] + (unmapped if req.include_names else [])
    return QueryFactsResponse(rows=rows, companies_without_value=without, provenance=envelope)


# --- aggregate_holdings ----------------------------------------------------------------------------------------


class _Values:
    """Values of one metric for a set of holdings, keyed by (company, snapshot date), with what the provenance
    envelope needs. `by_company` is each company's value at the latest snapshot that holds it."""

    def __init__(self) -> None:
        self.by_key: dict[tuple[str, str], tuple[StoredFact, Pick]] = {}
        self.filtered_at: dict[tuple[str, str], set[str]] = {}  # the sources the caller may not read, per key

    @property
    def filtered(self) -> set[str]:
        return set().union(*self.filtered_at.values())

    def only(self, holdings: list[HoldingRow]) -> _Values:
        """The same values for a part of the holdings."""
        out = _Values()
        keys = {(h.company_uuid, h.as_of_date) for h in holdings if h.company_uuid}
        out.by_key = {k: self.by_key[k] for k in keys if k in self.by_key}
        out.filtered_at = {k: self.filtered_at[k] for k in keys if k in self.filtered_at}
        return out

    def at(self, company: str | None, snapshot: str) -> StoredFact | None:
        hit = self.by_key.get((company, snapshot)) if company else None
        return hit[0] if hit else None

    @property
    def _latest(self) -> dict[str, tuple[StoredFact, Pick]]:
        out: dict[str, tuple[str, tuple[StoredFact, Pick]]] = {}
        for (cid, snap), hit in self.by_key.items():
            if cid not in out or snap > out[cid][0]:
                out[cid] = (snap, hit)
        return {cid: hit for cid, (_snap, hit) in out.items()}

    @property
    def by_company(self) -> dict[str, StoredFact]:
        return {cid: hit[0] for cid, hit in self._latest.items()}

    @property
    def picked(self) -> list[tuple[StoredFact, Pick]]:
        return list(self._latest.values())


def _fact_values(
    stored: str, holdings: list[HoldingRow], floor: TrustFloor, principal: Principal, as_of: str | None,
) -> _Values:
    """For each held company and each snapshot date holding it: the fact Phase 1.2 picks with the latest
    period_end on or before that date (spec Phase 2.2 defaults). Data points resolve as of the snapshot date,
    exactly as `compute_waci` does."""
    out = _Values()
    by_date: dict[str, set[str]] = defaultdict(set)
    for h in holdings:
        if h.company_uuid:
            by_date[h.as_of_date].add(h.company_uuid)
    for snap, companies in sorted(by_date.items()):
        facts = _gather(sorted(companies), [stored], period_end=None, as_of=as_of, snapshot_date=snap)
        picked = _Picked(facts, floor, principal)
        out.filtered_at.update({(cid, snap): sources for cid, sources in picked.filtered_by.items()})
        for sf, pick in picked.rows:
            if sf.period_end is not None and sf.period_end > snap:
                continue
            key = (sf.company_uuid, snap)
            current = out.by_key.get(key)
            if current is None or (sf.period_end or "") > (current[0].period_end or ""):
                out.by_key[key] = (sf, pick)
    return out


def _amount(sf: StoredFact, target: str | None, warnings: set[str]) -> float | None:
    """The fact as one number in `target` (FX-converted where a rate exists); None, with a warning, otherwise."""
    if sf.canonical_value is not None and sf.canonical_unit and (target is None or sf.canonical_unit == target):
        return float(sf.canonical_value)
    value, unit = (sf.canonical_value, sf.canonical_unit) if sf.canonical_unit else (_number(sf.value), sf.unit)
    if value is None:
        return None
    if target is None or unit is None or unit == target:
        return float(value)
    converted = registry.get("FactSource").convert(float(value), unit, target, sf.period_end)
    if converted is None:
        warnings.add(f"no_fx_rate:{unit}")
    return converted


class _Result:
    def __init__(self, value: float | None = None, numerator: int | None = None, denominator: int | None = None):
        self.value, self.numerator_count, self.denominator_count = value, numerator, denominator
        self.covered: set[str] = set()  # companies whose value went into the figure
        self.picked: list[tuple[StoredFact, Pick]] = []
        self.filtered: set[str] = set()
        self.warnings: set[str] = set()
        self.missing = 0
        self.covered_mv: float | None = None
        self.simulated: tuple[int, int] | None = None  # (simulated, all) companies, for a figure without `picked`


def _companies(holdings: list[HoldingRow]) -> list[str]:
    return sorted({h.company_uuid for h in holdings if h.company_uuid})


@dataclass
class _Scope:
    """One `aggregate_holdings` call. Everything stored is read once for all its holdings, however many groups it has;
    a group then takes its part."""

    holdings: list[HoldingRow]
    floor: TrustFloor
    principal: Principal
    as_of: str | None
    catalog: list[MetricDef]
    _values: dict[str, _Values] = field(default_factory=dict)
    _open_counts: dict[str, dict[str, int]] = field(default_factory=dict)

    def values(self, stored: str, holdings: list[HoldingRow]) -> _Values:
        if stored not in self._values:
            self._values[stored] = _fact_values(stored, self.holdings, self.floor, self.principal, self.as_of)
        return self._values[stored].only(holdings)

    def open_counts(self, metric_id: str, holdings: list[HoldingRow]) -> dict[str, int]:
        if metric_id not in self._open_counts:
            self._open_counts[metric_id] = registry.get("StewardshipSource").open_counts(_companies(self.holdings), metric_id)
        counts = self._open_counts[metric_id]
        return {cid: counts[cid] for cid in _companies(holdings) if cid in counts}

    @cached_property
    def financed_emissions(self) -> Callable[[list[HoldingRow]], dict]:
        return registry.get("HoldingsSource").financed_emissions(self.holdings, allowed_tiers(self.floor))

    @cached_property
    def restricted(self) -> set[str]:
        return set(_restricted(_companies(self.holdings)))


def _values_for(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope) -> _Values:
    if metric.field_id in _TP_METRICS or metric.source_kind != "builtin" or metric.source_field_id:
        return scope.values(metric.source_field_id or metric.field_id, holdings)
    if metric.domain == "rd_lab":
        raise SemanticQueryError(f"metric {metric.field_id} needs the R&D Lab adapter, not registered yet")
    raise SemanticQueryError(f"metric {metric.field_id} has no per-company values")


def _sum(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope) -> _Result:
    if metric.field_id == "market_value_eur":
        return _Result(round(sum(h.market_value_eur for h in holdings), 2))
    vals = _values_for(metric, holdings, scope)
    res = _Result()
    res.picked, res.filtered = vals.picked, vals.filtered
    total = 0.0
    for cid in _companies(holdings):
        sf = vals.by_company.get(cid)
        amount = _amount(sf, metric.canonical_unit, res.warnings) if sf else None
        if amount is None:
            res.missing += 1
            continue
        total += amount
        res.covered.add(cid)
    res.value = total if res.covered else None
    res.missing += sum(1 for h in holdings if not h.company_uuid)
    return res


def _ratio(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope) -> _Result:
    num_m = _metric(metric.numerator_field_id or "", scope.catalog)
    den_m = _metric(metric.denominator_field_id or "", scope.catalog)
    unit = num_m.canonical_unit or den_m.canonical_unit
    num = _values_for(num_m, holdings, scope)
    den = _values_for(den_m, holdings, scope)
    res = _Result()
    res.picked, res.filtered = num.picked + den.picked, num.filtered | den.filtered
    n_sum = d_sum = 0.0
    for cid in _companies(holdings):
        n = _amount(num.by_company[cid], unit, res.warnings) if cid in num.by_company else None
        d = _amount(den.by_company[cid], unit, res.warnings) if cid in den.by_company else None
        if n is None or d is None:
            res.missing += 1
            continue
        n_sum, d_sum = n_sum + n, d_sum + d
        res.covered.add(cid)
    res.missing += sum(1 for h in holdings if not h.company_uuid)
    res.numerator_count = res.denominator_count = len(res.covered)
    if res.covered and d_sum:
        res.value = n_sum / d_sum
    elif res.covered:
        res.warnings.add("zero_denominator")
    return res


def _weighted(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope) -> _Result:
    """Each holding weighted with its company's value as of the holding's own snapshot date."""
    vals = _values_for(metric, holdings, scope)
    numbers = [_number(sf.value) if (sf := vals.at(h.company_uuid, h.as_of_date)) else None for h in holdings]
    res = _Result(registry.get("HoldingsSource").weighted_average(holdings, numbers))
    used = {(h.company_uuid, h.as_of_date) for h, v in zip(holdings, numbers, strict=True) if v is not None}
    res.picked = [vals.by_key[k] for k in sorted(used)]
    res.filtered = vals.filtered
    res.covered = {cid for cid, _snap in used}
    res.missing = sum(v is None for v in numbers)
    res.covered_mv = sum(h.market_value_eur for h, v in zip(holdings, numbers, strict=True) if v is not None)
    return res


def _pcaf(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope) -> _Result:
    out = scope.financed_emissions(holdings)
    # no covered holding means no figure, not zero emissions
    res = _Result(out["financed_emissions_tco2e"] if out["covered_market_value_eur"] else None)
    res.missing = int(out["uncovered_holding_count"])
    res.covered_mv = float(out["covered_market_value_eur"])
    res.simulated = (out["simulated_company_count"], out["covered_company_count"])
    return res


def _count(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope, distinct: bool) -> _Result:
    if metric.field_id == "holding_count":
        return _Result(float(len(holdings)))
    if metric.field_id in _STEWARDSHIP_COUNTS:
        counts = scope.open_counts(metric.field_id, holdings)
        res = _Result(float(sum(counts.values())))
        res.covered = set(counts)
        return res
    vals = _values_for(metric, holdings, scope)
    res = _Result()
    res.picked, res.filtered, res.covered = vals.picked, vals.filtered, set(vals.by_company)
    res.missing = len(_companies(holdings)) - len(vals.by_company) + sum(1 for h in holdings if not h.company_uuid)
    if distinct:
        res.value = float(len({json.dumps(sf.value, sort_keys=True, default=str) for sf in vals.by_company.values()}))
    else:
        res.value = float(len(vals.by_company))
    return res


def _latest(metric: MetricDef, holdings: list[HoldingRow], scope: _Scope) -> _Result:
    vals = _values_for(metric, holdings, scope)
    if len(vals.by_company) != 1:
        raise InvalidAggregationError(
            f"aggregation 'latest' for {metric.field_id} needs exactly one company with a value; got {len(vals.by_company)}")
    (cid, sf), = vals.by_company.items()
    res = _Result(_number(sf.value))
    res.picked, res.filtered, res.covered = vals.picked, vals.filtered, {cid}
    return res


def _weight_pct(holdings: list[HoldingRow], total: float) -> float | None:
    """The holdings' share of `total`, the market value of all holdings (before filters) of the picked portfolios,
    in percent (spec code-mode-eval D8, amended by design-studio-redesign slice 3); None when there are none or the
    total is 0."""
    return sum(h.market_value_eur for h in holdings) * 100 / total if holdings and total else None


def _compute(agg: AggregationPolicy, metric: MetricDef, holdings: list[HoldingRow], scope: _Scope, *,
             weight_total: float) -> _Result:
    args = (metric, holdings, scope)
    if agg == P.SUM and metric.field_id == "portfolio_weight_pct":
        return _Result(_weight_pct(holdings, weight_total))
    if agg == P.SUM:
        return _sum(*args)
    if agg == P.RATIO_OF_SUMS:
        return _ratio(*args)
    if agg == P.MV_WEIGHTED_AVG:
        return _weighted(*args)
    if agg == P.EVIC_WEIGHTED:
        return _pcaf(*args)
    if agg in (P.COUNT, P.COUNT_DISTINCT):
        return _count(*args, distinct=agg == P.COUNT_DISTINCT)
    return _latest(*args)


def _envelope(res: _Result, holdings: list[HoldingRow], scope: _Scope) -> ProvenanceEnvelope:
    total_mv = sum(h.market_value_eur for h in holdings)
    covered_mv = res.covered_mv
    if covered_mv is None:
        covered_mv = sum(h.market_value_eur for h in holdings if h.company_uuid in res.covered) if res.covered else None
    if covered_mv is None and res.value is not None and not res.picked:  # holdings-only metrics cover every holding
        covered_mv = total_mv
    unresolved_mv = sum(h.market_value_eur for h in holdings if not h.company_uuid)
    tiers: dict[str, int] = defaultdict(int)
    for sf, _ in res.picked:
        tiers[sf.tier] += 1
    simulated, inputs = res.simulated or (tiers.get(TrustTier.SIMULATED.value, 0), len(res.picked))
    dates = sorted({h.as_of_date for h in holdings})
    return ProvenanceEnvelope(
        trust_floor=scope.floor, as_of=scope.as_of or (dates[-1] if dates else None), coverage_by_tier=dict(tiers),
        missing_count=res.missing,
        covered_weight_pct=round(covered_mv / total_mv * 100, 4) if total_mv and covered_mv is not None else None,
        unresolved_weight_pct=round(unresolved_mv / total_mv * 100, 4) if total_mv else None,
        conflicting_sources_count=sum(p.conflicting for _, p in res.picked), simulated_count=simulated,
        simulated_note=SIMULATED_NOTE.format(n=simulated, total=inputs) if simulated else "",
        licences=sorted({sf.licence for sf, _ in res.picked if sf.licence}),
        filtered_unentitled_sources=sorted(res.filtered),
        restricted_issuers=[c for c in _companies(holdings) if c in scope.restricted],
        warnings=sorted(res.warnings | {w for _, p in res.picked for w in p.warnings}),
    )


def _portfolio_name(portfolio_id: str) -> str:
    hits = registry.get("EntityResolver").search(portfolio_id, "portfolio", 5)
    return next((h.name for h in hits if h.id == portfolio_id), portfolio_id)


def _group_labels(group_by: str, keys: list[str]) -> dict[str, str]:
    """Names for the keys that are ids: a table or chart of an answer never shows a company UUID."""
    if group_by == "company_id":
        return {cid: info.name for cid, info in registry.get("EntityResolver").describe(keys).items()}
    return {pid: _portfolio_name(pid) for pid in keys} if group_by == "portfolio_id" else {}


def _largest(groups: list[AggregateGroup], n: int) -> list[AggregateGroup]:
    """The `n` groups with the highest value; the remainder no company was found for is not one of them."""
    named = [g for g in groups if g.value is not None and g.key != UNRESOLVED_GROUP]
    return sorted(named, key=lambda g: -(g.value or 0))[:n]


def _note_working(agg: AggregationPolicy, metric: MetricDef, scope: _Scope, res: _Result, groups: list[AggregateGroup] | None, group_by: str | None,
                  totals: dict[str, float], scope_total: float) -> None:
    """The holdings and company values behind the figures, for the audit trail."""
    held = scope.holdings
    look = Lookup(lambda m: _values_for(m, held, scope), lambda sf, unit: _amount(sf, unit, set()), _number, lambda i: _metric(i, scope.catalog),
                  lambda: scope.financed_emissions(held)["inputs"])
    noted = working_of(agg, metric, held, look, res.value, groups, group_by,
                       lambda key: totals.get(key, 0.0) if key is not None and group_by == "portfolio_id" else scope_total, UNRESOLVED_GROUP)
    if noted:
        working.note(noted)


def aggregate_holdings(req: AggregateHoldingsRequest, principal: Principal) -> AggregateHoldingsResponse:
    if HOLDINGS_GRANT not in principal.roles:
        raise SemanticAccessError(f"Requires role '{HOLDINGS_GRANT}'")
    catalog = _catalog()
    metric = _metric(req.metric_id, catalog)
    agg = check_aggregation(metric.field_id, metric.aggregation_policy, req.aggregation or metric.aggregation_policy)
    for key in req.filters:
        if key not in GROUP_DIMENSIONS:
            raise SemanticQueryError(f"unknown filter dimension: {key}; allowed: {', '.join(GROUP_DIMENSIONS)}")
        if not req.filters[key]:
            raise SemanticQueryError(f"filter {key} is empty; give a value or leave the filter out")
    source = registry.get("HoldingsSource")
    pids = source.portfolio_ids() if req.portfolio_ids is None else req.portfolio_ids
    holdings_date = req.as_of
    if metric.field_id in _TP_METRICS and req.as_of is not None:
        holdings_date = _transition_cutoff(req.as_of).date().isoformat()
    everything = source.holdings(pids, holdings_date)
    totals: dict[str, float] = defaultdict(float)
    for h in everything:
        totals[h.portfolio_id] += h.market_value_eur
    wanted = {k: {v} if isinstance(v, str) else set(v) for k, v in req.filters.items()}
    if "sector" in wanted:
        wanted["sector"] = {sector_name(v) for v in wanted["sector"]}  # as the holdings name it: "Tech" is Information Technology
    if "country" in wanted:
        wanted["country"] = {country_name(v) for v in wanted["country"]}  # "US" is United States
    holdings = [h for h in everything if all(h.dimensions.get(k) in values for k, values in wanted.items())]
    # A portfolio_id filter narrows the total the way group_by portfolio_id does.
    in_scope = wanted.get("portfolio_id", set(totals))
    scope_total = sum(total for pid, total in totals.items() if pid in in_scope)
    scope = _Scope(holdings, req.trust_floor, principal, req.as_of, catalog)
    res = _compute(agg, metric, holdings, scope, weight_total=scope_total)
    groups = None
    if req.group_by:
        by_key: dict[str, list[HoldingRow]] = defaultdict(list)
        for h in holdings:
            by_key[h.dimensions.get(req.group_by) or UNRESOLVED_GROUP].append(h)
        groups = []
        for key in sorted(by_key):
            own = totals.get(key, 0.0) if req.group_by == "portfolio_id" else scope_total  # a portfolio's share is of itself
            g = _compute(agg, metric, by_key[key], scope, weight_total=own)
            groups.append(AggregateGroup(key=key, value=g.value, provenance=_envelope(g, by_key[key], scope)))
    group_count, top_value = len(groups) if groups is not None else None, None
    if groups and req.top_n:
        groups = _largest(groups, req.top_n)
        top_value = sum(g.value or 0 for g in groups) if agg == P.SUM else None
    if groups and req.group_by and req.include_names:
        labels = _group_labels(req.group_by, [g.key for g in groups])
        groups = [g.model_copy(update={"label": labels.get(g.key)}) for g in groups]
    if working.recording():
        _note_working(agg, metric, scope, res, groups, req.group_by, totals, scope_total)
    return AggregateHoldingsResponse(
        metric_id=metric.field_id, aggregation=agg.value, value=res.value, numerator_count=res.numerator_count,
        denominator_count=res.denominator_count, groups=groups,
        group_count=group_count, top_value=top_value, metric_name=metric.name, unit=metric.canonical_unit,
        portfolio_names=[_portfolio_name(pid) for pid in req.portfolio_ids or [] if req.include_names],
        provenance=_envelope(res, holdings, scope),
    )


# --- query_stewardship, query_operations -----------------------------------------------------------------------


def _portfolio_company_scope(
    portfolio_id: str | None, as_of: str | None, company_ids: list[str] | None, principal: Principal,
) -> tuple[list[str] | None, list[str], dict[str, float]]:
    """Resolve optional `portfolio_id` (checking HOLDINGS_GRANT) + optional `company_ids` into company UUIDs and weights."""
    uuids, unmapped_refs = _company_refs(company_ids)
    if not portfolio_id:
        return uuids, unmapped_refs, {}
    if HOLDINGS_GRANT not in principal.roles:
        raise SemanticAccessError(f"Requires role '{HOLDINGS_GRANT}'")
    holdings = registry.get("HoldingsSource").holdings([portfolio_id], as_of)
    mv_by_uuid: dict[str, float] = {}
    for h in holdings:
        if h.company_uuid:
            mv_by_uuid[h.company_uuid] = mv_by_uuid.get(h.company_uuid, 0.0) + max(0.0, float(h.market_value_eur))
    total_mv = sum(mv_by_uuid.values())
    weights = {cid: (mv / total_mv * 100.0 if total_mv > 0 else 0.0) for cid, mv in mv_by_uuid.items()}
    port_uuids = sorted(weights)
    if uuids is not None:
        scoped = [c for c in uuids if c in weights]
        return scoped, unmapped_refs, weights
    return port_uuids, unmapped_refs, weights


def _build_portfolio_coverage(
    portfolio_id: str, weights: dict[str, float], rows: list[EngagementRow],
) -> PortfolioStewardshipCoverage:
    engaged = {r.company_id for r in rows if r.company_id and r.company_id in weights}
    engaged_weight = round(sum(weights[c] for c in engaged), 2)
    unengaged_ids = sorted((c for c in weights if c not in engaged), key=lambda c: weights[c], reverse=True)[:10]
    info = registry.get("EntityResolver").describe(unengaged_ids) if unengaged_ids else {}
    top_unengaged = [
        {"company_id": c, "company_name": info[c].name if c in info else None, "weight_pct": round(weights[c], 2)}
        for c in unengaged_ids
    ]
    return PortfolioStewardshipCoverage(
        portfolio_id=portfolio_id,
        total_company_count=len(weights),
        engaged_company_count=len(engaged),
        engaged_weight_pct=engaged_weight,
        unengaged_top_companies=top_unengaged,
    )


def query_stewardship(req: QueryStewardshipRequest, principal: Principal) -> QueryStewardshipResponse:
    uuids, unmapped_refs, weights = _portfolio_company_scope(req.portfolio_id, req.as_of, req.company_ids, principal)
    extra: dict[str, Any] = {}
    if req.date_from is not None:
        extra["date_from"] = req.date_from
    if req.date_to is not None:
        extra["date_to"] = req.date_to
    if req.include_activities:
        extra["include_activities"] = True
    if req.include_transitions:
        extra["include_transitions"] = True
    if req.voice_eligible_only:
        extra["voice_eligible_only"] = True
    if req.limit != 200:
        extra["limit"] = req.limit
    rows, unmapped_keys = registry.get("StewardshipSource").engagements(
        uuids, status=req.status, theme=req.theme, include_commitments=req.include_commitments,
        include_votes=req.include_votes, **extra,
    )
    out = [EngagementRow(**r) for r in rows]
    coverage = _build_portfolio_coverage(req.portfolio_id, weights, out) if req.portfolio_id else None
    envelope = ProvenanceEnvelope(
        trust_floor=DEFAULT_TRUST_FLOOR, as_of=req.as_of, coverage_by_tier={}, missing_count=len(unmapped_refs),
        unmapped_keys=sorted(set(unmapped_keys) | set(unmapped_refs)),
        restricted_issuers=_restricted(r.company_id for r in out if r.company_id),
    )
    return QueryStewardshipResponse(rows=out, portfolio_coverage=coverage, provenance=envelope)


def _name_scopes(names: list[str]) -> list[tuple[str, list[str]]]:
    """Each typed name with the registry companies it names: of the candidates whose own name holds the typed name, those it
    fits best: "Apple" is Apple Inc., not Apple Hospitality REIT, and never `Pineapple Corp`."""
    out: list[tuple[str, list[str]]] = []
    for name in dict.fromkeys(n.strip() for n in names if n.strip()):
        alias = alias_isin(name)  # "Google" stands in no registry name
        found = resolve_entities(ResolveEntitiesRequest(query=f"ISIN:{alias}" if alias else name, kind="company", limit=50))
        named = {c.company_uuid: c.name for c in found.candidates if c.company_uuid and (alias or fit(name, c.name) < NameFit.LETTERS)}
        out.append((name, list(named) if alias else best_fits(name, named)))
    return out


def query_votes(req: QueryVotesRequest, principal: Principal) -> QueryVotesResponse:
    uuids, unmapped_refs, _weights = _portfolio_company_scope(req.portfolio_id, req.as_of, req.company_ids, principal)
    scopes = _name_scopes(req.companies)
    extra: dict[str, Any] = ({"name_scopes": scopes} if scopes else {}) | ({"reason": req.reason} if req.reason else {})
    data = registry.get("StewardshipSource").votes(
        uuids, date_from=req.date_from, date_to=req.date_to, category=req.category,
        against_management_only=req.against_management_only, overrides_only=req.overrides_only,
        summary_only=req.summary_only, limit=req.limit, **extra,
    )
    rows = [VoteRow(**r) for r in data.get("rows", [])]
    named = {n["query"]: n for n in data.get("name_scope", [])}
    companies = [named.get(q) or {"query": q, "matched_issuers": [], "meetings": 0} for q, _ in scopes]
    envelope = ProvenanceEnvelope(
        trust_floor=DEFAULT_TRUST_FLOOR, as_of=req.as_of, coverage_by_tier={}, missing_count=len(unmapped_refs),
        unmapped_keys=sorted(set(data.get("unmapped_keys", [])) | set(unmapped_refs)),
        restricted_issuers=_restricted(r.company_id for r in rows if r.company_id),
        warnings=[f'No votes found for "{c["query"]}".' for c in companies if not c["meetings"]],
    )
    return QueryVotesResponse(
        summary=VoteSummary(**data["summary"]), total_matching=int(data["total_matching"]),
        truncated=bool(data.get("truncated", False)), rows=rows, provenance=envelope,
        scope=VoteScope(companies=companies, date_from=req.date_from, date_to=req.date_to, category=req.category),
        voted_by=data.get("voted_by", []),
    )


def query_voice_ledger(req: QueryVoiceLedgerRequest, principal: Principal) -> QueryVoiceLedgerResponse:
    uuids, unmapped_refs, _weights = _portfolio_company_scope(req.portfolio_id, req.as_of, req.company_ids, principal)
    data = registry.get("StewardshipSource").voice_ledger(
        uuids, audience=req.audience, theme=req.theme, category=req.category,
        min_level=req.min_level, include_assessments=req.include_assessments, limit=req.limit,
    )
    rows = data.get("rows", [])
    envelope = ProvenanceEnvelope(
        trust_floor=DEFAULT_TRUST_FLOOR, as_of=req.as_of, coverage_by_tier={}, missing_count=len(unmapped_refs),
        unmapped_keys=sorted(set(unmapped_refs)),
        restricted_issuers=_restricted(str(r["company_id_canonical"]) for r in rows if r.get("company_id_canonical")),
    )
    return QueryVoiceLedgerResponse(
        audience=data["audience"], view=data["view"], total_matching=int(data["total_matching"]),
        truncated=bool(data.get("truncated", False)), masked_l3_count=int(data["masked_l3_count"]),
        excluded_dialogues_count=int(data["excluded_dialogues_count"]), rows=rows, provenance=envelope,
    )


_POLICY_CACHE_TTL_S = 60.0
_POLICY_CACHE: dict[tuple[Any, ...], tuple[float, QueryStewardshipPolicyResponse]] = {}


def clear_policy_cache() -> None:
    """Clear the short-TTL stewardship policy cache (used by tests and policy refreshes)."""
    _POLICY_CACHE.clear()


def query_stewardship_policy(
    req: QueryStewardshipPolicyRequest, principal: Principal,
) -> QueryStewardshipPolicyResponse:
    import time

    _ = principal
    key = (req.query, req.programme_id, req.sector_code, req.pillar, req.include_documents, req.doc_limit)
    now = time.monotonic()
    cached = _POLICY_CACHE.get(key)
    if cached is not None and (now - cached[0]) < _POLICY_CACHE_TTL_S:
        return cached[1]
    data = registry.get("StewardshipSource").policy(
        req.query, programme_id=req.programme_id, sector_code=req.sector_code, pillar=req.pillar,
        include_documents=req.include_documents, doc_limit=req.doc_limit,
    )
    envelope = ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=None, coverage_by_tier={}, missing_count=0)
    resp = QueryStewardshipPolicyResponse(
        programmes=data.get("programmes", []), expectations=data.get("expectations", []),
        objective_library=data.get("objective_library", []),
        sector_material_risks=data.get("sector_material_risks", []),
        rfp_library_entries=data.get("rfp_library_entries", []),
        document_passages=data.get("document_passages", []), provenance=envelope,
    )
    _POLICY_CACHE[key] = (now, resp)
    return resp


def _format_stewardship_brief(
    req: QueryStewardshipBriefRequest,
    policy: QueryStewardshipPolicyResponse,
    votes: QueryVotesResponse,
    eng: QueryStewardshipResponse,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    summary = {
        "policy_expectations": len(policy.expectations),
        "approved_qa_entries": len(policy.rfp_library_entries),
        "votes_total": votes.summary.total_items,
        "against_management": votes.summary.against_management_count,
        "vote_overrides": votes.summary.override_count,
        "active_engagements": len(eng.rows),
    }
    parts = [
        f"**{n}** {label}" for n, label in (
            (summary["policy_expectations"], "policy expectations"), (summary["approved_qa_entries"], "approved library Q&As"),
        ) if n
    ]
    overrides = f"; **{summary['vote_overrides']}** overrides" if summary["vote_overrides"] else ""
    parts.append(f"**{summary['votes_total']}** proxy votes (**{summary['against_management']}** against management{overrides})")
    if summary["active_engagements"]:
        parts.append(f"**{summary['active_engagements']}** stewardship engagements")
    lines = ["## Bottom Line", "House stewardship data covers " + ", ".join(parts) + "."]
    if policy.rfp_library_entries:
        lines.append("\n## House Stance (Approved Library & Policy)")
        for entry in policy.rfp_library_entries[:3]:
            q = entry.get("question") or entry.get("title") or "Approved Stance"
            a = str(entry.get("answer") or "")[:240].strip()
            lines.append(f"- **{q}**: {a}")
    elif policy.expectations:
        lines.append("\n## House Stance (Programme Expectations)")
        for exp in policy.expectations[:3]:
            title = exp.get("title") or exp.get("name") or exp.get("expectation_id") or "Expectation"
            desc = str(exp.get("description") or exp.get("summary") or "")[:220].strip()
            lines.append(f"- **{title}**: {desc}")
    lines.append("\n## Voting & Engagement Snapshot")
    overrides_note = f", {votes.summary.override_count} policy overrides" if votes.summary.override_count else ""
    lines.append(
        f"- **Proxy Voting**: {votes.summary.total_items} items recorded "
        f"({votes.summary.against_management_count} against management{overrides_note})."
    )
    lines.append(
        f"- **Engagements**: {len(eng.rows)} engagements in scope"
        + (f" (audience={req.audience})." if req.audience else ".")
    )
    rows: list[dict[str, Any]] = [
        {
            "issuer": n.issuer or "—", "date": n.meeting_date or "—",
            "proposal": n.description or ", ".join(n.categories) or "—", "vote": n.vote or "—",
            "vs_management": "Against", "override": "Yes" if n.override else "No",
        }
        for n in votes.summary.notable[: req.limit]
    ]
    return summary, "\n".join(lines), rows


def query_stewardship_brief(
    req: QueryStewardshipBriefRequest, principal: Principal,
) -> QueryStewardshipBriefResponse:
    """Parallel composite stewardship read (<1s): fetches policy, votes, and engagements concurrently."""
    from concurrent.futures import ThreadPoolExecutor

    policy_req = QueryStewardshipPolicyRequest(query=req.query, include_documents=True, doc_limit=5)
    votes_req = QueryVotesRequest(
        portfolio_id=req.portfolio_id, company_ids=req.company_ids, companies=req.companies, date_from=req.date_from,
        date_to=req.date_to, as_of=req.as_of, summary_only=False, limit=req.limit,
    )
    eng_ids = req.company_ids
    if req.companies:  # the engagements follow the same names as the votes; a name that is no registry company adds none
        eng_ids = [*(req.company_ids or []), *(u for _, ids in _name_scopes(req.companies) for u in ids)]
    eng_req = QueryStewardshipRequest(
        portfolio_id=req.portfolio_id, company_ids=eng_ids, date_from=req.date_from,
        date_to=req.date_to, as_of=req.as_of, include_activities=False, limit=req.limit,
    )
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_policy = pool.submit(query_stewardship_policy, policy_req, principal)
        f_votes = pool.submit(query_votes, votes_req, principal)
        f_eng = pool.submit(query_stewardship, eng_req, principal)
        policy, votes, eng = f_policy.result(), f_votes.result(), f_eng.result()

    summary, answer_text, rows = _format_stewardship_brief(req, policy, votes, eng)
    envelope = ProvenanceEnvelope(
        trust_floor=DEFAULT_TRUST_FLOOR,
        as_of=req.as_of,
        coverage_by_tier={},
        missing_count=votes.provenance.missing_count + eng.provenance.missing_count,
        unmapped_keys=sorted(set(votes.provenance.unmapped_keys) | set(eng.provenance.unmapped_keys)),
        restricted_issuers=sorted(set(votes.provenance.restricted_issuers) | set(eng.provenance.restricted_issuers)),
        warnings=votes.provenance.warnings,
    )
    return QueryStewardshipBriefResponse(
        audience=req.audience, summary=summary, answer_text=answer_text, rows=rows, provenance=envelope,
    )


def _matches(row: dict, filters: dict, contains: str | None) -> bool:
    if any(row.get(k) != v for k, v in filters.items()):
        return False
    return not contains or contains.casefold() in json.dumps(row, default=str).casefold()


def query_operations(req: QueryOperationsRequest) -> QueryOperationsResponse:
    rows = [r for r in registry.get("OperationsSource").rows(req.target) if _matches(r, req.filters, req.contains)]
    envelope = ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=None, coverage_by_tier={}, missing_count=0)
    return QueryOperationsResponse(target=req.target, total=len(rows), rows=rows[: req.limit], provenance=envelope)


# --- Slice 3: traverse_relations and query_themes (R&D Lab and optional graph stores) --------------------------

MAX_DEPTH = 3
MAX_EDGES_PER_RELATION = 500


class UnknownEntityError(LookupError):
    """A dossier or taxonomy id that names nothing; HTTP 404."""


def check_company_ids(ids: list[str]) -> None:
    """Each id is a canonical UUID or a typed id (`ISIN:...`, ...); else UnresolvedEntityReference (D8)."""
    for raw in ids:
        if _TYPED_ID.match(raw.strip()):
            continue
        try:
            UUID(raw)
        except ValueError:
            raise UnresolvedEntityReference(UNRESOLVED_REFERENCE) from None


def split_company_id(raw: str) -> tuple[str | None, str]:
    """(scheme, value) for a typed id, (None, uuid) for a canonical UUID; call `check_company_ids` first."""
    raw = raw.strip()
    if _TYPED_ID.match(raw):
        scheme, _, value = raw.partition(":")
        return scheme, value
    return None, raw


# --- traverse_relations ----------------------------------------------------------------------------------------


class TraverseRelationsRequest(BaseModel):
    start_kind: EntityKind = EntityKind.COMPANY
    start_ids: list[str] = []
    relations: list[RelationKind] = Field(min_length=1)
    depth: int = Field(1, ge=1, le=MAX_DEPTH)
    as_of: date | None = None
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR


class RelationEdge(BaseModel):
    hop: int
    source_kind: EntityKind
    source: str | None = Field(description="Canonical id (company UUID, value-chain node id); None when unmapped.")
    source_key: str = Field(description="The key in the backing store (company id, EXIOBASE node id).")
    target_kind: EntityKind
    target: str | None
    target_key: str
    attributes: dict[str, Any] = {}


class RelationResult(BaseModel):
    available: bool
    unavailable_reason: str | None = None
    edges: list[RelationEdge] = []


class TraverseRelationsResponse(BaseModel):
    relations: dict[str, RelationResult]
    provenance: ProvenanceEnvelope


def traverse_relations(req: TraverseRelationsRequest, source: Any) -> TraverseRelationsResponse:
    """Multi-hop traversal (`depth <= 3`) through the registered `RelationSource`."""
    if req.start_kind == EntityKind.COMPANY:
        check_company_ids(req.start_ids)
    unsupported = [r for r in dict.fromkeys(req.relations) if r not in source.traversable]
    if unsupported:
        raise SemanticQueryError(
            f"relation '{unsupported[0]}' is not traversable; traversable: {', '.join(sorted(source.traversable))}")
    return source.traverse(req)


# --- query_themes ----------------------------------------------------------------------------------------------

ExposureTier = Literal["pure_play", "significant", "minor", "none"]
EXPOSURE_TIER_ORDER: tuple[str, ...] = ("pure_play", "significant", "minor", "none")


class QueryThemesRequest(BaseModel):
    dossier_id: str | None = None
    taxonomy_id: str | None = None
    company_ids: list[str] | None = None
    include_notes: bool = False
    include_exposures: bool = True
    min_tier: ExposureTier | None = Field(None, description="Keep exposures whose best exposure estimate is at least this.")
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR


class ThemeDossierSummary(BaseModel):
    dossier_id: str
    name: str
    status: str
    origin: str
    taxonomy_id: str | None


class EmergingCandidateSummary(BaseModel):
    run_id: str
    theme_id: str
    theme_name: str
    status: str
    description: str


class TaxonomySummary(BaseModel):
    taxonomy_id: str
    version: int
    name: str
    status: str
    ratified_by: str | None


class ActivitySummary(BaseModel):
    activity_id: str
    name: str
    in_scope_description: str


class NoteCitationRef(BaseModel):
    source_id: str
    quote: str
    page: int | None = None
    title: str | None = None
    url: str | None = None


class NoteItemSummary(BaseModel):
    section: str
    title: str
    text: str
    citations: list[NoteCitationRef]


class ThemeNoteSummary(BaseModel):
    round: int
    taxonomy_version: int
    status: str
    approved_by: str | None
    approved_at: str | None
    items: list[NoteItemSummary]
    citations: list[NoteCitationRef] = Field(description="Every citation of the note's items, in item order.")


class IndirectExposure(BaseModel):
    upstream: float
    downstream: float


class ThemePathway(BaseModel):
    """Why a company is exposed: an activity its run included, and that activity's path to the theme in the graph."""

    activity_id: str
    node_id: str
    distance: int | None = Field(description="Least weight to the theme node; None when the node cannot reach it.")
    path: list[str] = Field(description="Edge ids from the activity node to the theme node; empty when distance is None.")


class ThemeExposure(BaseModel):
    company_id: str | None = Field(description="Canonical company UUID; None when the run company does not bridge.")
    company_key: str = Field(description="The company's id in the theme run.")
    issuer_key: str
    name: str
    taxonomy_id: str
    run_id: str
    exposure_tier: ExposureTier
    direct: float | None = Field(description="Layer 1: direct revenue share (percent).")
    supply_chain: float | None = Field(description="Layer 2: revenue from exposed customers via SUPPLIES_TO.")
    io_indirect: IndirectExposure | None = Field(description="Layer 3: input-output (Leontief/Ghosh) exposure.")
    pathways: list[ThemePathway] = Field(
        [], description="Approved theme-graph paths of the activities the run included; see provenance.warnings.")


class QueryThemesResponse(BaseModel):
    dossier: ThemeDossierSummary | None = None
    candidate: EmergingCandidateSummary | None = None
    taxonomy: TaxonomySummary | None = None
    activities: list[ActivitySummary] = []
    notes: list[ThemeNoteSummary] = []
    exposures: list[ThemeExposure] = []
    provenance: ProvenanceEnvelope


class QueryThemeGraphRequest(BaseModel):
    taxonomy_id: str
    version: int | None = Field(None, description="Taxonomy version; None is the highest ratified one with a graph.")
    include_proposed: bool = Field(False, description="Also return proposed (not yet reviewed) nodes, edges and entries.")
    as_of: date | None = Field(None, description="Keep items whose effective window contains this date; None is today.")


def query_themes(req: QueryThemesRequest, source: Any) -> QueryThemesResponse:
    """R&D Lab read through the registered `ThemeSource`; needs a dossier, a taxonomy or company ids."""
    if not (req.dossier_id or req.taxonomy_id or req.company_ids):
        raise SemanticQueryError("pass dossier_id, taxonomy_id or company_ids")
    if req.company_ids:
        check_company_ids(req.company_ids)
    return source.query_themes(req)


# --- ontology_context (spec ontology-context, slice 3) ---------------------------------------------------------


class OntologyContextRequest(BaseModel):
    company_id: UUID | None = Field(None, description="A company: its theme-node exposures and classifications.")
    taxonomy_id: str | None = Field(None, description="With `version` and `node_id`: one theme graph node.")
    version: int | None = None
    node_id: str | None = None


class OntologyCode(BaseModel):
    scheme: str
    code: str
    label: str | None = Field(description="The backbone label; None when the code left the backbone.")
    match: Literal["exact", "broader", "narrower", "related"]


class CompanyNodeExposure(BaseModel):
    taxonomy_id: str
    taxonomy_version: int
    node_id: str
    node_name: str
    verdict: Literal["include", "exclude", "uncertain"]
    share: float | None
    share_low: float | None
    share_high: float | None
    basis: str | None
    run_id: str
    path: list[str] = Field(description="Node names from the theme to this node; empty when it is not approved or cannot reach the theme.")
    codes: list[OntologyCode]


class CompanyClassificationSummary(BaseModel):
    scheme: str
    code: str
    share_pct: float | None
    basis: str


class OntologyNode(BaseModel):
    node_id: str
    kind: str
    name: str
    definition: str
    status: str


class OntologyNeighbour(BaseModel):
    relation: str
    direction: Literal["out", "in"]
    node_id: str
    name: str
    kind: str


class OntologyBom(BaseModel):
    bom_id: str
    label: str
    line_count: int = Field(description="Approved lines only.")


class NodeCompany(BaseModel):
    company_id: str
    name: str
    share: float | None
    share_low: float | None
    share_high: float | None
    basis: str | None
    run_id: str


class OntologyContextResponse(BaseModel):
    """`kind` "company" fills company_id, name, exposures and classifications; "node" fills the other fields."""

    kind: Literal["company", "node"]
    company_id: str | None = None
    name: str | None = None
    exposures: list[CompanyNodeExposure] = []
    classifications: list[CompanyClassificationSummary] = []
    node: OntologyNode | None = None
    codes: list[OntologyCode] = []
    neighbours: list[OntologyNeighbour] = []
    boms: list[OntologyBom] = []
    companies: list[NodeCompany] = []
    provenance: ProvenanceEnvelope


def ontology_context(req: OntologyContextRequest, source: Any) -> OntologyContextResponse:
    """The ontology around a company or a theme graph node, read through the registered `ThemeSource`."""
    node_fields = (req.taxonomy_id, req.version, req.node_id)
    by_company = req.company_id is not None and all(f is None for f in node_fields)
    if not (by_company or (req.company_id is None and all(f is not None for f in node_fields))):
        raise SemanticQueryError("give company_id, or taxonomy_id with version and node_id")
    resp = source.ontology_context(req)
    involved = [str(req.company_id)] if by_company else [c.company_id for c in resp.companies]
    resp.provenance.restricted_issuers = _restricted(involved)
    return resp


# --- driver_impact (spec theme-drivers, slice 2) ----------------------------------------------------------------


class DriverImpactRequest(BaseModel):
    driver_id: str | None = Field(None, description="A driver: the nodes and companies its approved links reach.")
    company_id: UUID | None = Field(None, description="A company: the drivers that reach it.")


class DriverImpactNode(BaseModel):
    taxonomy_id: str
    taxonomy_version: int
    node_id: str
    node_name: str
    node_kind: str
    step: int = Field(description="0 for a linked node, 1 or 2 for a node reached along the flow edges.")
    via: Literal["node", "code", "flow"]
    link_id: str
    direction: Literal["positive", "negative"]
    mechanism: str
    band: Literal["weak", "medium", "strong"]


class DriverHit(BaseModel):
    """`exposure`: through a node (node fields and exposure share set). `classification`: through a code link
    (`scheme` and `code` set, `share` = share_pct / 100, no node, `step` 0)."""

    source: Literal["exposure", "classification"]
    taxonomy_id: str | None
    taxonomy_version: int | None
    node_id: str | None
    node_name: str | None
    scheme: str | None
    code: str | None
    step: int
    direction: Literal["positive", "negative"]
    mechanism: str
    band: Literal["weak", "medium", "strong"]
    share: float | None
    share_low: float | None
    share_high: float | None
    basis: str | None
    run_id: str | None


class DriverImpactCompany(BaseModel):
    company_id: str
    name: str
    hits: list[DriverHit]


class DriverImpact(BaseModel):
    driver_id: str
    nodes: list[DriverImpactNode]
    companies: list[DriverImpactCompany]
    companies_more: int = Field(description="Companies left out after the first 200.")


class CompanyDriver(BaseModel):
    driver_id: str
    title: str
    kind: str
    stage: str
    hits: list[DriverHit]


class CompanyDrivers(BaseModel):
    company_id: str
    drivers: list[CompanyDriver]


class DriverImpactResponse(BaseModel):
    """With `driver_id`: `nodes`, `companies` and `companies_more`. With `company_id`: `drivers`."""

    driver_id: str | None = None
    nodes: list[DriverImpactNode] = []
    companies: list[DriverImpactCompany] = []
    companies_more: int = 0
    company_id: str | None = None
    drivers: list[CompanyDriver] = []
    provenance: ProvenanceEnvelope


def driver_impact(req: DriverImpactRequest, source: Any) -> DriverImpactResponse:
    """The reach of a driver, or the drivers that reach a company, read through the registered `ThemeSource`."""
    if (req.driver_id is None) == (req.company_id is None):
        raise SemanticQueryError("give driver_id or company_id")
    out = source.driver_impact(req)
    involved = [str(req.company_id)] if req.company_id else [c.company_id for c in out.companies]
    provenance = ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=datetime.now(UTC).date().isoformat(),
                                    coverage_by_tier={}, missing_count=0, restricted_issuers=_restricted(involved))
    return DriverImpactResponse(**out.model_dump(), provenance=provenance)
