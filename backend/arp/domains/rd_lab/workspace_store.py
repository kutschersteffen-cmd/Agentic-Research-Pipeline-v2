"""Persistent Theme Lab workspace state backed by Postgres `app_documents` (zero new DDL).

Stores Step 1–2 analyst setup per taxonomy (authoritative sources, value-chain scope,
descoped activities, pre-screen exclusions, and market-cap bounds) with optimistic
concurrency locking via `expected_version` (AC-1, AC-21).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from pydantic import BaseModel, Field, model_validator

from arp.db.json_document_repo import JsonDocumentRepo

DEFAULT_SOURCES: tuple[str, ...] = ("Theme catalog", "Filings", "News")
DEFAULT_ROLES: tuple[str, ...] = ("Core", "Upstream", "Downstream")
WORKSPACE_NAMESPACE = "theme_workspace"


class _DocumentRepo(Protocol):
    def get(self, doc_key: str) -> dict[str, Any] | None: ...
    def update(self, doc_key: str, updater: Any) -> dict[str, Any]: ...


class WorkspaceConflictError(Exception):
    """Raised when `PUT` supplies a stale `expected_version` (maps to HTTP 409)."""

    def __init__(self, taxonomy_id: str, expected_version: int, actual_version: int) -> None:
        self.taxonomy_id = taxonomy_id
        self.expected_version = expected_version
        self.actual_version = actual_version
        super().__init__(
            f"Workspace for {taxonomy_id} was modified concurrently "
            f"(expected version {expected_version}, current version {actual_version})."
        )


class _WorkspaceFields(BaseModel):
    sources: list[str] = Field(default_factory=lambda: list(DEFAULT_SOURCES))
    graph_enabled: bool = True
    roles: list[str] = Field(default_factory=lambda: list(DEFAULT_ROLES))
    depth: int = Field(default=2, ge=1, le=3)
    descoped_activity_ids: list[str] = Field(default_factory=list)
    regions_excluded: list[str] = Field(default_factory=list)
    sectors_excluded: list[str] = Field(default_factory=list)
    market_cap_min_usd_m: float | None = Field(default=None, ge=0.0)
    market_cap_max_usd_m: float | None = Field(default=None, ge=0.0)
    inclusion_rules: list[str] = Field(default_factory=list)
    exclusion_rules: list[str] = Field(default_factory=list)
    universe_source_id: str | None = None
    data_rules: list[dict[str, Any]] = Field(default_factory=list)
    lifecycle_state: str = "draft"
    taxonomy_version: int = Field(default=1, ge=1)
    submitted_by: str | None = None
    ratified_by: str | None = None
    ratified_at: datetime | None = None
    override_log: list[dict[str, Any]] = Field(default_factory=list)
    submitted_ratings: list[dict[str, Any]] | None = None  # the Theme Builder's list as it was submitted, and later approved
    values_copy: str | None = None  # the key of the copy of its values and Classification in `theme_lab_values`; none for a list without values
    mnpi_doc_ids: list[str] = Field(default_factory=list)
    reuse_cached_filings: bool = True
    thesis_text: str = ""
    authority_sources: list[dict[str, Any]] = Field(default_factory=list)
    schema_config: dict[str, Any] = Field(default_factory=dict)
    scope_overrides: dict[str, str] = Field(default_factory=dict)
    research_state: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_market_cap_bounds(self) -> _WorkspaceFields:
        if (
            self.market_cap_min_usd_m is not None
            and self.market_cap_max_usd_m is not None
            and self.market_cap_min_usd_m > self.market_cap_max_usd_m
        ):
            raise ValueError("market_cap_min_usd_m cannot exceed market_cap_max_usd_m")
        return self


class ThemeWorkspace(_WorkspaceFields):
    """Persisted workspace state for one taxonomy."""

    taxonomy_id: str
    version: int = Field(default=0, ge=0)
    updated_by: str | None = None
    updated_at: datetime | None = None


class ThemeWorkspaceUpdate(_WorkspaceFields):
    """Optimistically locked update of one workspace."""

    expected_version: int = Field(ge=0)


class ThemeWorkspaceStore:
    """Optimistically locked Theme Lab workspace persistence over `app_documents`."""

    def __init__(self, repo: _DocumentRepo) -> None:
        self._repo = repo

    @classmethod
    def from_dsn(cls, dsn: str) -> ThemeWorkspaceStore:
        return cls(JsonDocumentRepo(dsn, WORKSPACE_NAMESPACE))

    def get(self, taxonomy_id: str) -> ThemeWorkspace:
        raw = self._repo.get(taxonomy_id)
        if raw is None:
            return ThemeWorkspace(taxonomy_id=taxonomy_id, version=0)
        return ThemeWorkspace.model_validate(raw)

    def save(
        self,
        taxonomy_id: str,
        update: ThemeWorkspaceUpdate,
        *,
        updated_by: str | None = None,
    ) -> ThemeWorkspace:
        now = datetime.now(UTC)

        def _apply(current: dict[str, Any] | None) -> dict[str, Any]:
            current_version = int(current.get("version", 0)) if current is not None else 0
            if current_version != update.expected_version:
                raise WorkspaceConflictError(taxonomy_id, update.expected_version, current_version)
            workspace = ThemeWorkspace(
                taxonomy_id=taxonomy_id,
                version=current_version + 1,
                updated_by=updated_by,
                updated_at=now,
                **update.model_dump(exclude={"expected_version"}),
            )
            return workspace.model_dump(mode="json")

        saved = self._repo.update(taxonomy_id, _apply)
        return ThemeWorkspace.model_validate(saved)
