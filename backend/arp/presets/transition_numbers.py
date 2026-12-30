"""Transition figures of a company: its near-term emission target, the rates that follow from it, capex, offsets, pay and
assurance (29 fields, `sch_transition_numbers`, spec sector-schemas slice 4). The yes/no indicators of the transition plan
stay in `sch_transition_plan_indicators`.

`field(...)` builds the fields of this and the nature preset alike, so the two read the same way."""

from __future__ import annotations

from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.rules import ComputedFrom, ComputedRule
from arp.transition_data.presets.plan import build_transition_plan_schema

SCHEMA_ID = "sch_transition_numbers"

# The facts the voting rules read, by their name in the vote fact catalogue: fact name -> field id. `origin_facts` finds the
# values of these fields in a project's copy of the schema as well.
VOTE_FACT_FIELD_IDS: dict[str, str] = {
    "net_zero_target": "tn_netzero_target",
    "interim_target": "tn_interim_target",
    "scope1_2_disclosed": "tn_scope12_disclosed",
    "scope3_disclosed": "tn_scope3_disclosed",
    "framework_aligned": "tn_framework_aligned",
    "tnfd_aligned": "na_tnfd_aligned",
}

STATED = (
    "Report each financial year stated, under that year's period_end, and only figures the company states as achieved, never a "
    "target, plan or forecast. Give the unit as the report prints it; it is converted afterwards. Use the group level as "
    "consolidated in the report: a figure for a part of the group is not a value for the group."
)
PLAN = (
    "Report what the report states, under the period_end of the financial year the report covers. Use the group level as "
    "consolidated in the report: a target of a part of the group is not a target of the group."
)
_TYPES = {"%": (FieldDataType.PERCENTAGE, "%"), "currency": (FieldDataType.CURRENCY_AMOUNT, None), "count": (FieldDataType.NUMBER, "1"),
          "year": (FieldDataType.NUMBER, None), "number": (FieldDataType.NUMBER, None), "bool": (FieldDataType.BOOLEAN, None),
          "text": (FieldDataType.STRING, None)}


def field(
    field_id: str, name: str, kind: str, definition: str, *, unit: str | None = None, keywords: list[str] = (), not_to_use: str = "",
    rng: tuple[float, float] | None = None, allowed: list[str] | None = None, plan: bool = False, computed: dict | None = None,
    rules: list[dict] = (), signed: bool = False, **checks,
) -> FieldDefinition:
    """`kind`: `%`, `currency`, `count`, `year`, `number`, `bool` or `text`; `allowed` makes it an enum. A number is non-negative
    unless `rng` is given or it is `signed`; `checks` are the other `CheckConfig` settings."""
    data_type, fixed_unit = _TYPES[kind]
    if allowed:
        data_type = FieldDataType.ENUM
    if rng is not None:
        checks.update(min_value=rng[0], max_value=rng[1])
    elif data_type in (FieldDataType.NUMBER, FieldDataType.PERCENTAGE, FieldDataType.CURRENCY_AMOUNT) and not signed:
        checks["non_negative"] = True
    never = f" Do not use: {not_to_use}" if not_to_use else ""
    return FieldDefinition(
        field_id=field_id, name=name, description=definition, data_type=data_type, unit=unit or fixed_unit, allowed_values=allowed,
        extraction_instructions=(f"{definition}{never} {PLAN if plan else STATED}" if computed is None
                                 else "Computed from other fields; never extracted."),
        seed_keywords=list(keywords), required=False, high_risk=True, version=1, check_config=CheckConfig(**checks),
        rules=[ComputedRule(**r) for r in rules], computed_from=ComputedFrom(**computed) if computed else None,
    )


def _reused(*ids: str) -> list[FieldDefinition]:
    return [f for f in build_transition_plan_schema().fields if f.field_id in ids]


def build_transition_numbers_schema() -> DataPointSchema:
    near = (" The near-term target is the company's group-wide emission target with the target year nearest to 2030 and not after 2035; "
            "an absolute target goes before an intensity target. A net-zero pledge is never a reduction target. Every figure of "
            "this target comes from that one target.")
    scope1, scope2, scope3 = _reused("tp_h_scope1_emissions", "tp_h_scope2_emissions", "tp_h_scope3_emissions")
    fields = [
        field("tn_near_kind", "Kind of near-term target", "text", f"Whether the near-term target is an absolute reduction or an intensity reduction.{near}",
              allowed=["absolute", "intensity"], plan=True, keywords=["near-term target", "absolute reduction", "intensity target", "SBTi"]),
        field("tn_near_target_year", "Target year", "year", f"Target year of the near-term target.{near}", rng=(2025, 2035), plan=True,
              keywords=["target year", "by 2030", "near-term target", "reduction target"],
              not_to_use="The year of a net-zero pledge, or of a target for a part of the group."),
        field("tn_near_base_year", "Base year", "year", f"Base year of the near-term target. If the report restates the base year, the restated year counts.{near}",
              rng=(1990, 2030), plan=True, keywords=["base year", "baseline year", "compared with"]),
        field("tn_near_reduction_pct", "Reduction against the base year", "%", f"Reduction in percent the near-term target aims for against its base year, in the target's own scope boundary.{near}",
              rng=(0, 100), plan=True, keywords=["reduce by", "reduction target", "% by 2030"]),
        field("tn_near_scopes", "Scopes covered", "text", f"The scopes the near-term target covers: Scope 1 only, 1 and 2, Scope 3 only, or all three.{near}",
              allowed=["1", "1+2", "3", "1+2+3"], plan=True, keywords=["scope 1 and 2", "scope 3", "target boundary", "scopes covered"]),
        field("tn_near_coverage_pct", "Share of these scopes covered", "%", f"Share of the emissions of the target's scopes that the target covers, in percent.{near}",
              rng=(0, 100), plan=True, keywords=["coverage", "boundary", "% of emissions covered"]),
        field("tn_near_base_emissions", "Base-year emissions in the target boundary", "number", f"Emissions of the base year in the near-term target's own scope boundary. Filled only for an absolute target. If the report restates the base year, the restated value counts.{near}",
              unit="tCO2e", plan=True, keywords=["base year emissions", "baseline emissions", "restated"], not_to_use="Emissions of the whole group when the target covers fewer scopes, or any value for an intensity target."),
        field("tn_near_current_emissions", "Emissions of the row year in the target boundary", "number", f"Emissions of the row's year in the near-term target's own scope boundary, the figure the company compares with the base year. Filled only for an absolute target.{near}",
              unit="tCO2e", keywords=["progress against target", "emissions in target boundary", "scope 1 and 2 emissions"], not_to_use="Emissions outside the target's scopes, or any value for an intensity target."),
        field("tn_near_annual_rate_pct", "Reduction needed per year", "%", "Yearly reduction the target needs, from the reduction, the base year and the target year.",
              computed={"formula": "annual_reduction_pct", "inputs": ["tn_near_reduction_pct", "tn_near_base_year", "tn_near_target_year"]}),
        field("tn_near_actual_rate_pct", "Reduction reached per year", "number", "Yearly reduction reached so far, from the base-year and current emissions.",
              signed=True, computed={"formula": "actual_reduction_pct", "inputs": ["tn_near_base_emissions", "tn_near_current_emissions", "tn_near_base_year"]}),
        field("tn_near_path_gap_pct", "Distance to a straight path", "number", "How far the current emissions are above (positive) or below the straight path from the base year to the target.",
              signed=True, computed={"formula": "path_gap_pct", "inputs": ["tn_near_base_emissions", "tn_near_reduction_pct", "tn_near_base_year", "tn_near_target_year", "tn_near_current_emissions"]}),
        field("tn_netzero_year", "Net-zero year", "year", "Year by which the company states it will reach net zero emissions, as a firm commitment.", rng=(2025, 2070), plan=True,
              keywords=["net zero", "net-zero by", "climate neutral"], not_to_use="An aspiration without a year, or the year of a near-term reduction target."),
        field("tn_levers_reduction", "Reduction the named measures add up to", "number", "Emission reduction in tCO2e that the measures named in the report add up to, as the report totals them.",
              unit="tCO2e", plan=True, keywords=["decarbonisation levers", "abatement", "reduction from measures"], not_to_use="Offsets and removals."),
        field("tn_capex_transition_planned", "Transition capex planned", "currency", "Capital expenditure the company plans for its transition, as the report states it. Report the period it covers with the figure.",
              plan=True, keywords=["planned transition capex", "capex plan", "green capex plan"]),
        field("tn_capex_transition_invested", "Transition capex invested in the year", "currency", "Capital expenditure on its transition actually spent in the year.",
              part_of="tn_capex_total", keywords=["transition capex", "climate capex", "taxonomy-aligned capex"], not_to_use="Planned or budgeted capex."),
        field("tn_capex_total", "Total capex", "currency", "Total capital expenditure of the group in the year.", keywords=["total capex", "capital expenditure", "additions to property, plant and equipment"]),
        field("tn_capex_share_pct", "Transition share of capex", "%", "Share of capex invested in the transition.", rng=(0, 100),
              computed={"formula": "ratio_pct", "inputs": ["tn_capex_transition_invested", "tn_capex_total"]}),
        field("tn_offsets_used", "Carbon credits used", "number", "Carbon credits (offsets) the company retired or used in the year. Offsets are never netted against emissions.",
              unit="tCO2e", keywords=["carbon credits", "offsets", "retired credits", "VCU"], not_to_use="Own removals."),
        field("tn_removals", "Own removals", "number", "Greenhouse gas the company removes itself in the year, for instance by forests or storage it owns.",
              unit="tCO2e", keywords=["removals", "carbon removals", "sequestration"], not_to_use="Purchased carbon credits."),
        field("tn_pay_climate_weight_pct", "Weight of climate goals in executive pay", "%", "Share of variable executive pay that depends on climate goals, in percent.",
              rng=(0, 100), keywords=["ESG-linked pay", "climate in remuneration", "variable pay weight"], not_to_use="A weight for ESG targets that names no climate target."),
        field("tn_assurance", "Assurance of the emissions figures", "text", "Level of external assurance of the reported emissions figures: none, limited or reasonable.",
              allowed=["none", "limited", "reasonable"], keywords=["limited assurance", "reasonable assurance", "assurance report"], not_to_use="Assurance of the financial statements only."),
        field("tn_framework_aligned", "Reports in line with TCFD, ISSB or ESRS E1", "bool", "Whether the company states that its climate reporting follows TCFD, ISSB (IFRS S2) or ESRS E1.",
              keywords=["TCFD", "IFRS S2", "ISSB", "ESRS E1"], not_to_use="A statement that the company supports a framework without reporting under it."),
        scope1, scope2, scope3,
        field("tn_netzero_target", "Has a net-zero year", "bool", "True when a net-zero year is found.", computed={"formula": "all_found", "inputs": ["tn_netzero_year"]}),
        field("tn_interim_target", "Has a near-term target", "bool", "True when a near-term target year is found.", computed={"formula": "all_found", "inputs": ["tn_near_target_year"]}),
        field("tn_scope12_disclosed", "Discloses Scope 1 and 2", "bool", "True when Scope 1 and Scope 2 emissions are both found.", computed={"formula": "all_found", "inputs": ["tp_h_scope1_emissions", "tp_h_scope2_emissions"]}),
        field("tn_scope3_disclosed", "Discloses Scope 3", "bool", "True when Scope 3 emissions are found.", computed={"formula": "all_found", "inputs": ["tp_h_scope3_emissions"]}),
    ]
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Transition numbers",
        description="Emission target, reduction rates, transition capex, offsets, pay link and assurance of a company; one value per fiscal year.",
        fields=fields,
    )


__all__ = ["SCHEMA_ID", "VOTE_FACT_FIELD_IDS", "build_transition_numbers_schema", "field"]
