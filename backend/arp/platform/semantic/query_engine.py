"""Read primitives of the semantic layer (spec Phase 2.2): typed requests, policy checks, then the port call.

Slice 3 adds `traverse_relations` and `query_themes`. Every primitive is deterministic, zero-LLM and read-only."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from arp.platform.semantic.ontology import EntityKind, RelationKind
from arp.platform.semantic.trust import DEFAULT_TRUST_FLOOR, ProvenanceEnvelope, TrustFloor

TYPED_ID_SCHEMES = ("ISIN", "LEI", "CIK", "UNIVERSE", "PERMID")
UNRESOLVED_MESSAGE = "Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first."
MAX_DEPTH = 3
MAX_EDGES_PER_RELATION = 500


class UnresolvedEntityReference(ValueError):
    """A free-text company name where a canonical UUID or typed identifier is required (D8)."""

    def __init__(self) -> None:
        super().__init__(UNRESOLVED_MESSAGE)


class InvalidQueryError(ValueError):
    """A request the primitive cannot answer as asked (a relation no adapter traverses, no selector)."""


class UnknownEntityError(LookupError):
    """A dossier or taxonomy id that names nothing."""


def check_company_ids(ids: list[str]) -> None:
    """Each id is a UUID or `SCHEME:value` with a scheme of `TYPED_ID_SCHEMES`; else UnresolvedEntityReference."""
    for raw in ids:
        scheme, sep, value = raw.partition(":")
        if sep and scheme in TYPED_ID_SCHEMES and value.strip():
            continue
        try:
            uuid.UUID(raw)
        except ValueError:
            raise UnresolvedEntityReference() from None


def split_company_id(raw: str) -> tuple[str | None, str]:
    """(scheme, value) for a typed id, (None, uuid) for a canonical UUID; call `check_company_ids` first."""
    scheme, sep, value = raw.partition(":")
    return (scheme, value.strip()) if sep and scheme in TYPED_ID_SCHEMES else (None, raw)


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
    source_key: str = Field(description="The key in the backing store (Neo4j issuer key, EXIOBASE node id).")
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
        raise InvalidQueryError(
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


class QueryThemesResponse(BaseModel):
    dossier: ThemeDossierSummary | None = None
    candidate: EmergingCandidateSummary | None = None
    taxonomy: TaxonomySummary | None = None
    activities: list[ActivitySummary] = []
    notes: list[ThemeNoteSummary] = []
    exposures: list[ThemeExposure] = []
    provenance: ProvenanceEnvelope


def query_themes(req: QueryThemesRequest, source: Any) -> QueryThemesResponse:
    """R&D Lab read through the registered `ThemeSource`; needs a dossier, a taxonomy or company ids."""
    if not (req.dossier_id or req.taxonomy_id or req.company_ids):
        raise InvalidQueryError("pass dossier_id, taxonomy_id or company_ids")
    if req.company_ids:
        check_company_ids(req.company_ids)
    return source.query_themes(req)
