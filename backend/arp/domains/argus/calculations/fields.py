"""The fields a calculation can read: those of a project's main schema and its add-ons."""

from __future__ import annotations

from dataclasses import dataclass, replace

from arp.config import get_settings
from arp.core.rule_formula import FormulaField
from arp.db.fields import SchemaRegistry
from arp.domains.argus.calculations.model import ObjectField
from arp.domains.argus.projects.model import Project
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition, SchemaRef


def formula_field(f: FieldDefinition) -> FormulaField:
    """The field as a formula reads it. A number worked out in the extraction (`computed_from`) is a number; only a yes or no stays `made`."""
    field = f.for_formulas()
    if field.kind == "made" and not f.derived_rule:
        return replace(field, kind="yes_no" if f.data_type == FieldDataType.BOOLEAN else "number")
    return field


@dataclass(frozen=True)
class Schema:
    addon_id: str | None  # None: the project's main schema
    ref: SchemaRef
    schema: DataPointSchema

    def formula_fields(self) -> list[FormulaField]:
        return [formula_field(f) for f in self.schema.fields]


@dataclass(frozen=True)
class ProjectSchemas:
    """The project's schemas, the main one first, then the add-ons in their order."""

    schemas: tuple[Schema, ...]

    def all_fields(self) -> list[FormulaField]:
        """Every field under its id, whatever its name: what a stored formula names."""
        return [f for s in self.schemas for f in s.formula_fields()]

    def for_parsing(self, addon_id: str | None) -> list[FormulaField]:
        """The fields a formula for a field of this schema can name: a name that two schemas have means the one in the result field's own."""
        own = [s for s in self.schemas if s.addon_id == addon_id]
        fields, names = [], set()
        for schema in [*own, *(s for s in self.schemas if s.addon_id != addon_id)]:
            for f in schema.formula_fields():
                if f.name.strip().casefold() not in names or schema in own:
                    fields.append(f)
                    names.add(f.name.strip().casefold())
        return fields

    def object_fields(self) -> dict[str, ObjectField]:
        """The fields with one value per object, by id."""
        out = {}
        for s in self.schemas:
            types = {t.type_id: t.name for t in s.schema.object_types}
            for f in s.schema.fields:
                if f.object_type:
                    out[f.field_id] = ObjectField(f.object_type, types.get(f.object_type, f.object_type), {k: tuple(a) for k, a in f.distinguish.items()})
        return out

    def object_types(self) -> dict[str, str]:
        """The object types of the project's schemas: type id -> name."""
        return {t.type_id: t.name for s in self.schemas for t in s.schema.object_types}

    def definition(self, field_id: str) -> tuple[Schema, FieldDefinition] | None:
        return next(((s, f) for s in self.schemas for f in s.schema.fields if f.field_id == field_id), None)

    def of(self, addon_id: str | None) -> Schema | None:
        return next((s for s in self.schemas if s.addon_id == addon_id), None)


def project_schemas(project: Project) -> ProjectSchemas:
    registry = SchemaRegistry(get_settings().postgres_dsn)
    refs = [(None, project.schema_ref), *((a.addon_id, a.schema_ref) for a in project.addons)]
    return ProjectSchemas(tuple(Schema(addon_id, ref, registry.get(ref.schema_id, ref.version)) for addon_id, ref in refs if ref is not None))


def can_be_calculated(f: FieldDefinition) -> bool:
    """A number, a yes or no, a text or a choice that no formula of the schema or the extraction already works out."""
    return not f.computed_from and not f.derived_rule and not f.object_type and f.data_type != FieldDataType.DATE
