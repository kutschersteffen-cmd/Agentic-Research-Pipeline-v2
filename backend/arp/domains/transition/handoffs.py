"""Composed schemas published as Argus presets (spec Screen 7, D17, D24).

Argus is reached only through its `public.py`. Where it reads back (the preset list), it calls a provider that
`arp/runtime/container.py::wire()` registers in `arp.platform.hooks`.
"""

from __future__ import annotations

import logging

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from arp.config import get_settings
from arp.db.postgres_models import CustomArgusPresetModel
from arp.domains.argus import public as argus
from arp.domains.transition.barrier.register_mirror import RULEBOOK_SCHEMA_ID
from arp.domains.transition.overlays import indicators
from arp.domains.transition.projects import get_project
from arp.domains.transition.store import Conflict, Invalid, tx
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

log = logging.getLogger(__name__)
COMPOSE_PRESETS = ("transition_plan_indicators", "sch_transition_capex", "sch_transition_plan_actions",
                   "sch_transition_delivery_kpis")


# --- Argus presets (Screen 7, D17, D24) --------------------------------------------------------------------


def _bundled_field_id(identifier: str) -> str:
    return "tp_" + identifier.lower().replace(" ", "_")  # as arp/transition_data/presets/plan.py names them


def _indicator_field(item: dict) -> FieldDefinition:
    data_type = item.get("data_type") or "boolean"
    return FieldDefinition(
        field_id=item["id"], name=item.get("identifier") or item["id"], description=item.get("question") or item["id"],
        data_type=FieldDataType(data_type), extraction_instructions=item.get("guideline") or "",
        allowed_values=item.get("allowed_values") if data_type == "enum" else None, required=False, high_risk=True,
        rules=item.get("rules") or [],
    )


def compose_schema(project_id: str) -> dict:
    """The bundled transition presets' fields with the project's ratified indicator edits applied and its ratified
    analyst-added indicators appended (Screen 3's sync to Screen 7)."""
    project = get_project(project_id)
    fields: dict[str, FieldDefinition] = {}
    for preset_id in COMPOSE_PRESETS:
        for f in argus.PRESETS[preset_id]().fields:
            fields.setdefault(f.field_id, f)
    for item in indicators(project_id):
        if item["status"] != "ratified":
            continue
        if item["has_bundled"]:
            fid = _bundled_field_id(item["identifier"])
            if fid in fields:
                f = fields[fid]
                fields[fid] = f.model_copy(update={
                    "description": item.get("question") or f.description,
                    "extraction_instructions": item.get("guideline") or f.extraction_instructions,
                    "rules": [*f.rules, *(_indicator_field(item).rules)], "version": f.version + 1})
        else:
            fields[item["id"]] = _indicator_field(item)
    schema = DataPointSchema(schema_id=f"sch_ti_{project_id}", name=f"Transition Intel: {project['name']}",
                             description="Composed in the Transition Intel workbench.", fields=list(fields.values()))
    return schema.model_dump(mode="json")


def publish_preset(project_id: str, body: dict, by: str) -> dict:
    """Validates the schema (422 with the invariant's message), refuses a bundled id or the rule-book mirror (409, D17), saves it to the
    schema registry and lists it among the Argus presets under its own `schema_id`."""
    get_project(project_id)
    schema_id = body.get("schema_id") if isinstance(body, dict) else None
    if schema_id in (*argus.PRESETS, RULEBOOK_SCHEMA_ID):
        raise Conflict(f"preset id {schema_id} is bundled")
    try:
        schema = DataPointSchema.model_validate(body)
    except ValidationError as exc:
        raise Invalid("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from None
    if schema.schema_id in (*argus.PRESETS, RULEBOOK_SCHEMA_ID):
        raise Conflict(f"preset id {schema.schema_id} is bundled")
    saved = argus.save_schema(schema)
    dump = schema.model_dump(mode="json")
    with tx() as session:
        row = session.get(CustomArgusPresetModel, schema.schema_id)
        if row is not None and row.project_id != project_id:
            raise Conflict(f"preset id {schema.schema_id} belongs to project {row.project_id}")
        if row is None:
            session.add(CustomArgusPresetModel(schema_id=schema.schema_id, project_id=project_id, schema_jsonb=dump))
        else:
            row.project_id, row.schema_jsonb, row.published_at = project_id, dump, func.now()
    log.info("preset %s published by %s (registry v%s)", schema.schema_id, by, saved.version)
    return {"preset_id": schema.schema_id, "registry_version": saved.version, "schema": dump}


def published_presets() -> list[DataPointSchema]:
    """Every published schema, oldest first: the Argus preset provider. Empty without a reachable database, so the
    bundled presets still list."""
    if not get_settings().postgres_dsn:
        return []
    try:
        with tx() as session:
            rows = session.scalars(select(CustomArgusPresetModel).order_by(CustomArgusPresetModel.published_at))
            return [DataPointSchema.model_validate(r.schema_jsonb) for r in rows]
    except OperationalError:
        log.warning("published presets unavailable: database unreachable")
        return []
