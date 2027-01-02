"""Read ports the semantic layer reaches stores through; adapters live in the owning domains (D18).

Each slice adds the protocol of the ports it builds; `PORT_NAMES` is the full list `registry` accepts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from arp.platform.semantic.metrics import MetricDef, MetricOverlay
from arp.platform.semantic.ontology import RelationKind

PORT_NAMES: tuple[str, ...] = (
    "MetricSource", "EntityResolver", "FactSource", "HoldingsSource", "TransitionSource",
    "ThemeSource", "RelationSource", "StewardshipSource", "OperationsSource", "ActionStore", "CompanyGraphSource",
)


@runtime_checkable
class MetricSource(Protocol):
    """Live metric introspection: fields, field definitions, provider metric codes, presets and overlays."""

    def list_metrics(self, *, include_retired: bool = False) -> list[MetricDef]: ...

    def overlays(self) -> list[MetricOverlay]: ...


# --- Slice 2: entity resolver, facts, holdings, transition, stewardship, operations ------------------------------


@dataclass(frozen=True)
class CompanyInfo:
    """One registry company as the resolver describes it."""

    company_uuid: str
    name: str
    country: str | None = None
    sector: str | None = None
    is_restricted: bool = False
    identifiers: tuple[tuple[str, str], ...] = ()  # active (scheme, value) pairs


@dataclass(frozen=True)
class NameHit:
    """A resolver candidate: a company (or portfolio, sector) and why it matched."""

    id: str
    name: str
    exact: bool  # the normalised name, id or identifier equals the query
    match_reason: str
    company: CompanyInfo | None = None


@runtime_checkable
class EntityResolver(Protocol):
    """Canonical identity: typed identifiers and names to `companies.id`, and the cross-store bridge."""

    def search(self, query: str, kind: str, limit: int) -> list[NameHit]: ...

    def resolve_refs(self, refs: list[str]) -> dict[str, str | None]: ...

    def describe(self, company_uuids: list[str]) -> dict[str, CompanyInfo]: ...

    def companies(self) -> list[CompanyInfo]:
        """Every registry company, without identifiers."""
        ...

    def restricted(self, company_uuids: list[str]) -> list[str]:
        """The sorted ids among `company_uuids` that are restricted, without describing the others."""
        ...

    def bridge_company_keys(self, company_uuids: list[str]) -> dict[str, list[str]]: ...


@dataclass(frozen=True)
class StoredFact:
    """One stored value with its trust tier (Phase 1.2), before the precedence rule picks per key."""

    company_uuid: str
    field_id: str
    period_end: str | None
    basis: str
    tier: str
    value: Any
    unit: str | None = None
    canonical_value: float | None = None
    canonical_unit: str | None = None
    valid_from: datetime | None = None
    source: str | None = None       # label for conflict detection: data_sources.slug, else the store
    source_slug: str | None = None  # data_sources.slug, the key of the entitlement filter (D15)
    licence: str | None = None
    observation_id: int | None = None
    citations: tuple[dict, ...] = ()
    fx_rate: float | None = None     # what the canonical value was converted at, when the company reports in another currency
    reported_currency: str | None = None
    wall_id: str | None = None       # optional information-barrier wall tag checked against Principal.wall_id


@runtime_checkable
class FactSource(Protocol):
    """Company facts from Postgres (`published_facts`, `company_facts`, `field_observations`) and PostgresPortfolioStore
    data points. Returns every tiered candidate; the engine applies trust floor, entitlements and precedence."""

    def facts(
        self, company_uuids: list[str] | None, field_ids: list[str], *, period_end: str | None, as_of: str | None,
        include_citations: bool, limit: int, snapshot_date: str | None = None,
    ) -> list[StoredFact]:
        """`as_of` is bitemporal (known by then); `snapshot_date` (portfolio maths) keeps facts whose period ends by
        then and resolves data points as of that date."""
        ...

    def convert(self, value: float, from_unit: str, to_unit: str, period_end: str | None) -> float | None: ...


@dataclass(frozen=True)
class HoldingRow:
    portfolio_id: str
    security_id: str
    as_of_date: str
    market_value_eur: float
    company_uuid: str | None  # None: the security did not resolve to a registry company
    dimensions: dict[str, str | None]  # group_by / filter values: sector, country, currency, asset_class, ...


@runtime_checkable
class HoldingsSource(Protocol):
    """Portfolio holdings snapshots and the portfolio maths of `arp.portfolio` (never re-implemented here)."""

    def portfolio_ids(self) -> list[str]: ...

    def holdings(self, portfolio_ids: list[str], as_of: str | None) -> list[HoldingRow]: ...

    def weighted_average(self, holdings: list[HoldingRow], values: list[float | None]) -> float | None:
        """`values[i]` is holding i's value (None: not covered)."""
        ...

    def financed_emissions(
        self, holdings: list[HoldingRow], allowed_tiers: frozenset[str],
    ) -> Callable[[list[HoldingRow]], dict]:
        """Reads the issuer data of `holdings` once; the returned function gives the figures of any part of them."""
        ...


@runtime_checkable
class TransitionSource(Protocol):
    """Transition-plan summary metrics (`tp_*`) from the newest finished run per company created by as_of inclusive. None for
    `company_uuids` means every company a run scored."""

    def plan_metrics(
        self, company_uuids: list[str] | None, metric_ids: list[str], *, as_of: datetime | None = None,
    ) -> list[StoredFact]: ...


@runtime_checkable
class StewardshipSource(Protocol):
    """StewardIQ engagements, VOICE ledger, historical proxy votes, and house policy/expectations."""

    def engagements(
        self, company_uuids: list[str] | None, *, status: str | None, theme: str | None,
        include_commitments: bool, include_votes: bool,
        date_from: str | None = None, date_to: str | None = None,
        include_activities: bool = False, include_transitions: bool = False,
        voice_eligible_only: bool = False, limit: int = 200,
    ) -> tuple[list[dict], list[str]]: ...

    def votes(
        self, company_uuids: list[str] | None, *, date_from: str | None = None, date_to: str | None = None,
        category: str | None = None, against_management_only: bool = False, overrides_only: bool = False,
        summary_only: bool = False, limit: int = 200, name_scopes: list[tuple[str, list[str]]] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]: ...

    def voice_ledger(
        self, company_uuids: list[str] | None, *, audience: Literal["external", "internal_audit"] = "external",
        theme: str | None = None, category: str | None = None, min_level: int | None = None,
        include_assessments: bool = True, limit: int = 200,
    ) -> dict[str, Any]: ...

    def policy(
        self, query: str | None = None, *, programme_id: str | None = None, sector_code: str | None = None,
        pillar: str | None = None, include_documents: bool = True, doc_limit: int = 10,
    ) -> dict[str, Any]: ...

    def open_counts(self, company_uuids: list[str], metric_id: str) -> dict[str, int]: ...


@runtime_checkable
class OperationsSource(Protocol):
    """Data Hub operations lists: open issues, the output catalog and feed freshness, as JSON rows."""

    def rows(self, target: str) -> list[dict]: ...


@runtime_checkable
class ThemeSource(Protocol):
    """R&D Lab: dossiers, emerging-theme candidates, ratified taxonomies, approved notes and 3-layer exposures."""

    def find(self, kind: Literal["taxonomy", "dossier"], query: str, limit: int) -> list[NameHit]:
        """Taxonomies (latest version's name) or dossiers whose id or name matches `query`."""
        ...

    def query_themes(self, req: Any) -> Any: ...  # QueryThemesRequest -> QueryThemesResponse

    def query_theme_graph(self, req: Any) -> Any: ...  # QueryThemeGraphRequest -> the rd_lab QueryThemeGraphResponse

    def ontology_context(self, req: Any) -> Any: ...  # OntologyContextRequest -> OntologyContextResponse

    def driver_impact(self, req: Any) -> Any: ...  # DriverImpactRequest -> DriverImpact or CompanyDrivers


@runtime_checkable
class RelationSource(Protocol):
    """Typed edges from the stores that own them (`SUPPLIES_TO` from company relations, optional EXIOBASE `FLOWS_TO`)."""

    traversable: frozenset[RelationKind]

    def traverse(self, req: Any) -> Any: ...  # TraverseRelationsRequest -> TraverseRelationsResponse


@runtime_checkable
class CompanyGraphSource(Protocol):
    """Subsidiaries, directors and officers of a company, and the other companies these people serve."""

    def query_company_graph(self, req: Any) -> Any: ...  # CompanyGraphRequest -> CompanyGraphResponse
