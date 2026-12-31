"""A field added to a project's own schema (spec calculation-workbench, "API"): the next released version of the main schema or of an
add-on, as saving rules does. The extraction reads the field from the next run on, and only what is printed."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects import addons, store
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.results import schema_ref_of
from arp.domains.argus.projects.schema_copy import field_prefix
from arp.domains.argus.projects.store import Conflict, Invalid
from arp.schemas.common import new_id
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition, SchemaRef
from arp.schemas.schema_template import NUMERIC

_KINDS = {"number": FieldDataType.NUMBER, "amount": FieldDataType.CURRENCY_AMOUNT, "percentage": FieldDataType.PERCENTAGE, "text": FieldDataType.STRING}


class NewSchemaField(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    addon_id: str | None = Field(default=None, description="None: the project's main schema.")
    name: str = Field(min_length=1, max_length=120)
    data_type: Literal["number", "amount", "percentage", "text"]
    unit: str | None = Field(default=None, max_length=40)
    description: str = Field(min_length=1, max_length=2000, description="What the field means, for the model that reads the reports.")


class AddedSchemaField(BaseModel):
    field_id: str
    schema_ref: SchemaRef


def _definition(project: Project, body: NewSchemaField) -> FieldDefinition:
    prefix = field_prefix(project.project_id) + (f"{body.addon_id}__" if body.addon_id else "")
    unit = body.unit or ("%" if body.data_type == "percentage" else None)
    return FieldDefinition(
        field_id=prefix + new_id("fld"), name=body.name, description=body.description, data_type=_KINDS[body.data_type], unit=unit, required=False,
        whose="company", value_kind="actual" if _KINDS[body.data_type] in NUMERIC else None, seed_keywords=[body.name],
        extraction_instructions=f"Read {body.name} where the report prints it. Never calculate it from other values; leave it empty when it is not printed.")


def add_field(project_id: str, by: str, body: NewSchemaField) -> AddedSchemaField:
    """The field in the schema's next released version; `schema_ref` of the project (or the add-on) moves to it."""
    project = store.get_project(project_id)
    base = schema_ref_of(project, body.addon_id)
    if base is None:
        raise Conflict("Copy a schema first.")
    registry = SchemaRegistry()
    schema = registry.get(base.schema_id, base.version)
    if body.name.casefold() in {f.name.strip().casefold() for f in schema.fields}:
        raise Conflict(f"The schema already has a field “{body.name}”.")
    field = _definition(project, body)
    try:
        fields = [f.model_dump(mode="json") for f in (*schema.fields, field)]
        grown = DataPointSchema.model_validate({**schema.model_dump(mode="json"), "fields": fields})
        saved = registry.save(grown)
        released = registry.release(saved.schema_id, saved.version, released_by=by)
    except ValidationError as exc:
        raise Invalid(exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc
    except ValueError as exc:  # someone released the same next version in between
        raise Conflict("The project's schema changed. Reload and add the field again.") from exc
    ref = base.model_copy(update={"version": released.version})

    def still_based_on_base(current: Project) -> None:
        if schema_ref_of(current, body.addon_id) != base:
            raise Conflict("The project's schema changed. Reload and add the field again.")

    if body.addon_id is None:
        store.update_project(project_id, by, schema_ref=ref, require=still_based_on_base)
    else:
        store.update_project(project_id, by, addons=lambda stored: addons.replace(stored, body.addon_id, schema_ref=ref.model_dump(mode="json")),
                             require=still_based_on_base)
    return AddedSchemaField(field_id=field.field_id, schema_ref=ref)
