"""Which fields of a project may be accepted without a person (spec sector-schemas, slice 5). A field is ready when enough of
its values were decided by people and nearly all of them were approved. Read from the final decisions of the project's runs."""

from __future__ import annotations

from collections import Counter
from typing import Literal

from pydantic import BaseModel

from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.domains.argus.projects import store
from arp.domains.argus.projects.calibration import project_runs, read_values
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.results import schema_ref_of
from arp.domains.argus.projects.store import Conflict
from arp.presets.sector_kpis import sector_of
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.segment_fields import canonical_id

MIN_DECIDED = 20
MIN_RIGHT_PCT = 95


class ProjectFieldReadiness(BaseModel):
    field_id: str
    name: str
    sector: str | None
    decided: int
    right: int
    right_pct: float | None
    status: Literal["needs_checks", "ready", "below_target"]


class ProjectReadiness(BaseModel):
    min_decided: int = MIN_DECIDED
    min_right_pct: int = MIN_RIGHT_PCT
    fields: list[ProjectFieldReadiness]


def _counts_for_readiness(f: FieldDefinition) -> bool:
    """Computed fields, fields with a derived rule and the segment revenue fields follow other values and are never gated."""
    return f.computed_from is None and f.derived_rule is None and canonical_id(f) is None


def _field(f: FieldDefinition, decided: int, right: int) -> ProjectFieldReadiness:
    right_pct = round(100 * right / decided, 1) if decided else None
    status = "needs_checks" if decided < MIN_DECIDED else "ready" if 100 * right >= MIN_RIGHT_PCT * decided else "below_target"  # the unrounded share counts
    return ProjectFieldReadiness(field_id=f.field_id, name=f.name, sector=sector_of(f), decided=decided, right=right, right_pct=right_pct, status=status)


def readiness(project: Project, run_store: RunStore, addon_id: str | None = None, schema: DataPointSchema | None = None) -> ProjectReadiness:
    """The readiness of each field of the project's schema (or of add-on `addon_id`), in schema order. `schema` is the schema
    a run is about to use when it is not the project's own (a flow may pick another): its fields have no decisions yet."""
    ref = schema_ref_of(project, addon_id)
    if ref is None:
        raise Conflict("Copy a schema first.")
    schema = schema or SchemaRegistry(get_settings().postgres_dsn).get(ref.schema_id, ref.version)
    fields = [f for f in schema.fields if _counts_for_readiness(f)] if schema else []
    values = [v for v in read_values(project_runs(project.project_id, run_store, addon_id), {f.field_id for f in fields}, run_store) if v.found]
    decided = Counter(v.field_id for v in values)
    right = Counter(v.field_id for v in values if v.decision == "approve")
    return ProjectReadiness(fields=[_field(f, decided[f.field_id], right[f.field_id]) for f in fields])


def not_ready_fields(project: Project, run_store: RunStore, addon_id: str | None = None, schema: DataPointSchema | None = None) -> list[str]:
    """The ids of the fields that are not `ready` now."""
    return [f.field_id for f in readiness(project, run_store, addon_id, schema).fields if f.status != "ready"]


def with_not_ready(review: dict | None, project_id: str, addon_id: str | None, run_store: RunStore, schema: DataPointSchema | None = None) -> dict | None:
    """The review rules of a run that is starting now: with `require_ready`, plus the fields that are not ready at this moment.
    The list is fixed here and stored with the run, so a field that becomes ready or falls back later does not change it."""
    if not review or not review.get("require_ready"):
        return review
    return {**review, "not_ready_fields": not_ready_fields(store.get_project(project_id), run_store, addon_id, schema)}
