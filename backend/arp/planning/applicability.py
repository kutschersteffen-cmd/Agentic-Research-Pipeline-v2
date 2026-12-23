"""Rule-based per-field applicability (E64): no model call decides whether a field applies."""

from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import ApplicabilityRules, DataPointSchema, ExtractedField, FieldDefinition, ValueState


def _norm(values: list[str]) -> set[str]:
    return {v.strip().casefold() for v in values}


def _rules_reason(rules: ApplicabilityRules | None, company: CompanyRef) -> str | None:
    if rules is None:
        return None
    codes = [c.strip() for c in (company.isic_code, *company.activity_codes) if c and c.strip()]
    if rules.sector_codes and codes and not any(c.startswith(p.strip()) for c in codes for p in rules.sector_codes):
        return f"isic {', '.join(codes)} not in sector_codes {rules.sector_codes}"
    if rules.countries and company.country and not _norm([company.country]) & _norm(rules.countries):
        return f"country {company.country} not in countries {rules.countries}"
    if rules.regimes and company.regimes and not _norm(company.regimes) & _norm(rules.regimes):
        return f"regimes {company.regimes} not in regimes {rules.regimes}"
    return None


def not_applicable_reason(
    field: FieldDefinition, company: CompanyRef, default: ApplicabilityRules | None = None
) -> str | None:
    """Why the field does not apply to the company: the schema's default rules first, then the field's own."""
    if default is not None and default.unknown_sector == "exclude" and not (
        (company.isic_code or "").strip() or any(c.strip() for c in company.activity_codes)
    ):
        return "no sector code"
    return _rules_reason(default, company) or _rules_reason(field.applicability_rules, company)


def plan_fields(schema: DataPointSchema, company: CompanyRef) -> tuple[list[FieldDefinition], list[ExtractedField]]:
    to_extract: list[FieldDefinition] = []
    skipped: list[ExtractedField] = []
    for field in schema.fields:
        reason = not_applicable_reason(field, company, schema.default_applicability)
        if reason is None:
            to_extract.append(field)
            continue
        skipped.append(
            ExtractedField(
                field_id=field.field_id, field_name=field.name, value=None, confidence=0.0, grounded=True,
                value_state=ValueState.NOT_APPLICABLE, route_reasons=["not_applicable_by_rule"],
                verifier_notes=reason, review_reasons=[],
            )
        )
    return to_extract, skipped
