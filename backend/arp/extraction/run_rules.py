"""Rules one run uses instead of its schema's own: checks, auto-accept thresholds and typed rules per field, and which
accepted values a person still sees. The saved schema version stays as it is; the run's schema snapshot holds the rules."""

from __future__ import annotations

from pydantic import BaseModel, Field

from arp.schemas.datapoints import CheckConfig, DataPointSchema
from arp.schemas.rules import FieldRule


class RunFieldRules(BaseModel):
    """One field's rules in full, not as changes."""

    check_config: CheckConfig
    auto_accept_min: float = Field(ge=0, le=1)
    rules: list[FieldRule] = []


class RunRules(BaseModel):
    fields: dict[str, RunFieldRules] = {}
    review: dict | None = Field(default=None, description='`{"sample_pct", "always_review_fields"}`, applied after routing.')

    def manifest_params(self) -> dict:
        """What the run's manifest records: the changed fields with their rules, and the review rules."""
        out: dict = {}
        if self.fields:
            out["field_rules"] = {i: r.model_dump(mode="json") for i, r in self.fields.items()}
        if self.review:
            out["project_review"] = self.review
        return out

    def apply(self, schema: DataPointSchema) -> DataPointSchema:
        """`schema` with these rules; ids and versions stay, so the values still belong to the saved fields."""
        fields = [f.with_rules_replaced(**dict(self.fields[f.field_id])) if f.field_id in self.fields else f for f in schema.fields]
        return schema.model_copy(update={"fields": fields})
