"""A project's own copy of a schema (spec argus-projects, decision 3): new schema id, new field ids, every reference to a
field inside the schema rewritten, released at once with the source's first audits carried over."""

from __future__ import annotations

from collections.abc import Callable

from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Conflict, Invalid, update_project
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldStatus, SchemaRef
from arp.schemas.rules import with_new_ids
from arp.transition_data.presets.plan import SCHEMA_ID as TRANSITION_PLAN_SCHEMA_ID
from arp.transition_data.presets.plan_actions import SCHEMA_ID as TRANSITION_PLAN_ACTIONS_SCHEMA_ID

RULEBOOK_SCHEMA_ID = "sch_transition_rulebook"  # arp.domains.transition.barrier.register_mirror; not imported: that would make argus and transition a cycle

# Code binds these by id (the plan preset, the transition plan schema, the rule book): a copy under another id would not be used.
BOUND_SCHEMA_IDS = frozenset({TRANSITION_PLAN_SCHEMA_ID, TRANSITION_PLAN_ACTIONS_SCHEMA_ID, RULEBOOK_SCHEMA_ID})


def field_prefix(project_id: str) -> str:
    return project_id.replace("-", "_") + "__"


def project_fields(project: Project) -> list[tuple[str | None, FieldDefinition]]:
    """Every field of the project's schemas with the add-on it belongs to, None for the main schema."""
    registry = SchemaRegistry(get_settings().postgres_dsn)
    refs = [(None, project.schema_ref), *((a.addon_id, a.schema_ref) for a in project.addons)]
    return [(addon_id, f) for addon_id, ref in refs if ref for f in registry.get(ref.schema_id, ref.version).fields]


def copy_field(f: FieldDefinition, new: Callable[[str], str]) -> FieldDefinition:
    c = f.check_config
    check = c.model_copy(update={
        "part_of": new(c.part_of) if c.part_of else None, "sum_of": [new(i) for i in c.sum_of],
        "le_of": [new(i) for i in c.le_of], "ratio_of": [new(i) for i in c.ratio_of],
        "sum_target_field": new(c.sum_target_field) if c.sum_target_field else None})
    d = f.derived_rule
    derived = d.model_copy(update={"all_of": [new(i) for i in d.all_of], "any_of": [new(i) for i in d.any_of]}) if d else None
    computed = f.computed_from.model_copy(update={"inputs": [new(i) for i in f.computed_from.inputs]}) if f.computed_from else None
    return f.model_copy(deep=True, update={
        "field_id": new(f.field_id), "version": 1, "status": FieldStatus.DRAFT, "effective_from": None, "check_config": check,
        "derived_rule": derived, "rules": [with_new_ids(r, new) for r in f.rules], "computed_from": computed,
        "during_extraction": [f"le_of:{new(k.removeprefix('le_of:'))}" if k.startswith("le_of:") else k for k in f.during_extraction],
        "source_field_id": f.source_field_id or f.field_id,  # a copy of a copy keeps the id of the first schema
        "planned_field_id": new(f.planned_field_id) if f.planned_field_id else None})


def build_copy(project_id: str, project_name: str, source: DataPointSchema, *, addon_id: str | None = None, label: str | None = None) -> DataPointSchema:
    """The source as the project's schema (or, with `addon_id`, as that add-on's schema), unsaved: version 1, draft fields
    under the project's field ids (`<project>__<addon>__<old id>` for an add-on)."""
    if source.schema_id in BOUND_SCHEMA_IDS or any(":" in f.field_id for f in source.fields):
        raise Invalid("This schema cannot be copied.")
    ids = {f.field_id for f in source.fields}
    prefix = field_prefix(project_id) + (f"{addon_id}__" if addon_id else "")
    scope = f"{project_id}__{addon_id}" if addon_id else project_id

    def new(field_id: str) -> str:
        return prefix + field_id if field_id in ids else field_id

    return source.model_copy(deep=True, update={
        "schema_id": f"{scope}__{source.schema_id}", "name": f"{project_name}: {label or source.name}", "version": 1,
        "fields": [copy_field(f, new) for f in source.fields],
        "release_flag": False, "released_by": None, "released_at": None})


def register_copy(source_ref: SchemaRef, make: Callable[[DataPointSchema], DataPointSchema], by: str) -> DataPointSchema:
    """Reads the released source, registers the copy `make` builds from it and releases it with the source's first audits."""
    registry = SchemaRegistry(get_settings().postgres_dsn)
    try:
        source = registry.get(source_ref.schema_id, source_ref.version)
    except KeyError:
        raise Invalid("That schema version does not exist.") from None
    if not source.release_flag:
        raise Invalid("Release this version first.")
    saved = registry.save(make(source))
    released = registry.release(saved.schema_id, saved.version, released_by=by)
    qualities = registry.qualities({(f.field_id, f.version) for f in source.fields})
    for old, new in zip(source.fields, released.fields, strict=True):
        if qualities[(old.field_id, old.version)].first_audit_passed:
            registry.record_first_audit(new.field_id, new.version, f"copied from {source.schema_id}")
    return released


def copy_schema(project: Project, source_ref: SchemaRef, by: str) -> Project:
    """Registers and releases the copy, then points the project at it. Two copies at once leave one project schema:
    the second caller finds the project's `schema_ref` set under the row lock and gets the 409."""
    if project.schema_ref is not None:
        raise Conflict("This project already has its schema.")
    released = register_copy(source_ref, lambda source: build_copy(project.project_id, project.name, source), by)

    def only_without_schema(p: Project) -> None:
        if p.schema_ref is not None:
            raise Conflict("This project already has its schema.")

    return update_project(
        project.project_id, by, schema_ref=SchemaRef(schema_id=released.schema_id, version=released.version),
        source_schema_ref=source_ref, require=only_without_schema)
