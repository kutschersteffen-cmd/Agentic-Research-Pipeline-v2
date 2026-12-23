"""A project's rules: the checks, auto-accept thresholds and typed rules inside its own copy of a schema, and the review
rules next to it (spec argus-projects, "Rules save"). `apply_rules` is the pure part, shared with the workbench's draft."""

from __future__ import annotations

from typing import Any, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Project, ReviewRules
from arp.domains.argus.projects.store import Conflict, Invalid
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldStatus, SchemaRef
from arp.schemas.rules import FieldRule

CHANGEABLE = ("check_config", "auto_accept_min", "rules")


class FieldChange(BaseModel):
    """What the rules save may change on one field. A key that is null keeps the field's value; the given keys of
    `check_config` are merged over the stored ones, and a null inside it clears that key."""

    model_config = ConfigDict(extra="forbid")

    check_config: dict[str, Any] | None = None
    auto_accept_min: float | None = Field(default=None, ge=0, le=1)
    rules: list[FieldRule] | None = None


class RulesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: dict[str, FieldChange]


REFERENCES = ("part_of", "sum_of", "le_of", "sum_target_field", "ratio_of")


def _cleared(key: str) -> Any:
    """What a null inside `check_config` sets: null where the key allows it, else the key's default."""
    info = CheckConfig.model_fields[key]
    return None if type(None) in get_args(info.annotation) else info.get_default(call_default_factory=True)


def _merged_check_config(stored: CheckConfig, given: dict[str, Any], field_id: str, schema_ids: set[str]) -> CheckConfig:
    unknown = sorted(set(given) - set(CheckConfig.model_fields))
    if unknown:
        raise Invalid(f"{field_id}: unknown check_config keys: {', '.join(unknown)}.")
    try:
        merged = CheckConfig.model_validate({**stored.model_dump(), **{k: _cleared(k) if v is None else v for k, v in given.items()}})
    except ValidationError as exc:
        raise Invalid(f"{field_id}: {exc.errors()[0]['msg']}") from exc
    for key in REFERENCES:
        value = getattr(merged, key)
        missing = [i for i in ([value] if isinstance(value, str) else value or []) if i not in schema_ids]
        if missing:
            raise Invalid(f"{field_id}: {key} names {', '.join(missing)}, which the schema does not have.")
    return merged


def _highest_registered_version(field_id: str, base: int) -> int:
    """The highest version the registry holds for this field, an abandoned draft's included, so a new version never
    reuses a number that already names other content."""
    with transaction() as session:
        top = session.scalar(select(func.max(m.FieldDefinition.version)).where(m.FieldDefinition.field_id == field_id))
    return max(top or 0, base)


def apply_rules(schema: DataPointSchema, fields: dict[str, Any]) -> DataPointSchema:
    """`schema` with the changes of `fields` (field_id -> `FieldChange` or its dict). A field that ends up different gets
    the next free `version` (above every version the registry holds for it) and status draft; every other field and the schema's own keys stay as they are. Raises `Invalid` for an
    unknown field id, a bad value, a rule id that repeats or a rule that reads a field the schema does not have."""
    by_id = {f.field_id: f for f in schema.fields}
    unknown = [i for i in fields if i not in by_id]
    if unknown:
        raise Invalid(f"The schema has no field {', '.join(unknown)}.")
    out = []
    for f in schema.fields:
        try:
            change = FieldChange.model_validate(fields[f.field_id]) if f.field_id in fields else FieldChange()
        except ValidationError as exc:
            raise Invalid(f"{f.field_id}: {exc.errors()[0]['msg']}") from exc
        update: dict[str, Any] = {}
        if change.check_config is not None:
            update["check_config"] = _merged_check_config(f.check_config, change.check_config, f.field_id, set(by_id))
        if change.auto_accept_min is not None:
            update["auto_accept_min"] = change.auto_accept_min
        if change.rules is not None:
            update["rules"] = change.rules
        new = f.model_copy(update=update)
        kept = new.rule_keys()  # a rule taken away here takes its "during extraction" mark with it
        new = new.model_copy(update={"during_extraction": [k for k in f.during_extraction if k in kept]})
        if new.model_dump(mode="json") != f.model_dump(mode="json"):
            new = new.model_copy(update={"version": _highest_registered_version(f.field_id, f.version) + 1, "status": FieldStatus.DRAFT, "effective_from": None})
        out.append(new)
    try:
        return DataPointSchema.model_validate({**schema.model_dump(mode="json"), "fields": [f.model_dump(mode="json") for f in out]})
    except ValidationError as exc:
        raise Invalid(exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc


def changed_fields(before: DataPointSchema, after: DataPointSchema) -> list[str]:
    """The field ids whose version `apply_rules` raised."""
    old = {f.field_id: f.version for f in before.fields}
    return [f.field_id for f in after.fields if f.version != old[f.field_id]]


def carry_first_audits(registry: SchemaRegistry, before: DataPointSchema, after: DataPointSchema, audited_by: str) -> None:
    """A changed field keeps the first audit its previous version passed: the rules are the project's own."""
    old = {f.field_id: f for f in before.fields}
    changed = changed_fields(before, after)
    qualities = registry.qualities({(i, old[i].version) for i in changed})
    for field_id in changed:
        prev = old[field_id]
        if qualities[(field_id, prev.version)].first_audit_passed:
            registry.record_first_audit(field_id, next(f.version for f in after.fields if f.field_id == field_id), audited_by)


def release_rules(ref: SchemaRef, body: RulesBody, by: str) -> SchemaRef | None:
    """The next version of the schema `ref` names, with the changes, released with the audits carried over; its ref, or
    None when nothing changed."""
    registry = SchemaRegistry()
    base = registry.get(ref.schema_id, ref.version)
    changed = apply_rules(base, body.fields)
    if not changed_fields(base, changed):
        return None
    saved = registry.save(changed)
    released = registry.release(saved.schema_id, saved.version, released_by=by)
    carry_first_audits(registry, base, released, f"{by} (rules edit)")
    return ref.model_copy(update={"version": released.version})


def save_rules(project_id: str, by: str, body: RulesBody) -> Project:
    """The next version of the project's schema with the changes, released, audits carried over, `schema_ref` moved to
    it and `rev` raised by 1. Nothing changed: the project is returned as it is."""
    project = store.get_project(project_id)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    ref = release_rules(project.schema_ref, body, by)
    if ref is None:
        return project

    def still_based_on_base(current: Project) -> None:  # a concurrent save moved the schema: refuse, do not overwrite
        if current.schema_ref != project.schema_ref:
            raise Conflict("The project's schema changed. Reload and save again.")

    return store.update_project(project_id, by, schema_ref=ref, require=still_based_on_base)


def check_review_fields(project: Project, review: ReviewRules) -> None:
    """Every always-reviewed field must be a field of the project's schema."""
    if not review.always_review_fields:
        return
    ids = set() if project.schema_ref is None else {
        f.field_id for f in SchemaRegistry().get(project.schema_ref.schema_id, project.schema_ref.version).fields}
    unknown = [i for i in review.always_review_fields if i not in ids]
    if unknown:
        raise Invalid(f"The project's schema has no field {', '.join(unknown)}.")


def save_review_rules(project_id: str, by: str, review: ReviewRules) -> Project:
    """Replaces the project's review rules; `rev` rises by 1 when they differ."""
    check_review_fields(store.get_project(project_id), review)
    return store.update_project(project_id, by, review=review, require=lambda p: check_review_fields(p, review))
