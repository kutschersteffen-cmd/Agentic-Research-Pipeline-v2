"""Which values of a run a person would look at, once its schema is released and the first audits are done.

A new field version sends every row to a person, so the stored routes hide what the checks and the review rules would do."""

from __future__ import annotations

from arp.extraction.computed import reroute_computed
from arp.extraction.pipeline import _route_and_derive
from arp.extraction.project_review import NOT_APPLICABLE, apply_project_review_rows
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldQuality, FieldStatus, RouteKind


def routed_rows(schema: DataPointSchema, record: dict, qualities: dict, review: dict | None, seed: str) -> list[ExtractedField]:
    """The company's rows, routed as a released run would route them, then the review rules.
    A derived row is worked out again from the routed inputs, except one a rule skipped. `seed` takes the place of the run
    id in the review sample, so both variants sample the same values."""
    released = schema.model_copy(update={"fields": [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]})
    derived = {f.field_id for f in schema.fields if f.derived_rule}
    computed = {f.field_id for f in schema.fields if f.computed_from}
    rows, computed_rows = [], []
    for raw in record.get("fields", []):
        row = ExtractedField.model_validate(raw)
        if row.field_id in computed and NOT_APPLICABLE not in row.route_reasons and row.route != "hold":
            computed_rows.append(row)  # routed again below, from the routed inputs
        elif row.field_id not in derived or NOT_APPLICABLE in row.route_reasons:
            rows.append(row)
    all_held = bool(record.get("held_documents")) and not record.get("documents")
    rows = _route_and_derive(released, rows, qualities=qualities, all_held=all_held, trial=False, traces=None)
    rows = apply_project_review_rows(rows, review, run_id=seed, company_id=record["company_id"])
    if computed_rows:
        rows = reroute_computed(released, [*rows, *computed_rows], project_review=review, run_id=seed, company_id=record["company_id"])
    return rows


def judged_rows(schema: DataPointSchema, record: dict, review: dict | None, seed: str) -> list[dict]:
    """The company's rows as the comparison with the checked values takes them: `to_person` says why a person would look at
    the value, empty when nobody would. A row of a field the schema no longer has is left out."""
    known = {f.field_id for f in schema.fields}
    audited = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in schema.fields}
    mine = {**record, "fields": [r for r in record.get("fields") or [] if r.get("field_id") in known]}
    return [{**r.model_dump(mode="json"), "to_person": [] if r.route == RouteKind.AUTO_ACCEPT else r.route_reasons or ["review"]}
            for r in routed_rows(schema, mine, audited, review, seed)]
