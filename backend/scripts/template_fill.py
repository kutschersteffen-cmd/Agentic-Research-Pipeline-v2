"""Writes `arp/schemas/data/template_fill.json`: the template keys of every field of the shipped schemas (spec schema-per-extraction).

The keys come from the field's own id, name, unit and description by fixed rules, with `OVERRIDES` and `template_decisions.py` for what a rule
gets wrong. A field whose keys differ from those on `origin/main` is raised by one version. The result is
committed and reviewed; run it again only when a preset changes (`python scripts/template_fill.py`, then `--check` to see what is open).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import template_decisions as decided

from arp.presets.registry import BUILDERS, PRESETS
from arp.schemas import template_fill
from arp.schemas.company_profile_fields import DESCRIPTION, EMPLOYEES
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.schema_template import NUMERIC, open_entries
from arp.schemas.segment_fields import ACTIVITIES, SEGMENT_FIELDS

OUT = Path(__file__).resolve().parent.parent / "arp" / "schemas" / "data" / "template_fill.json"

# What the rules above get wrong, found by reading every non-actual value and every measured-against text.
SEG = {"whose": "part", "part": "one reportable segment", "part_words": ["segment", "reportable segment", "division", "business unit"]}
ACT = {"whose": "part", "part": "one critical activity", "part_words": [a.replace("_", " ") for a in ACTIVITIES]}
OVERRIDES: dict[str, dict] = {
    "audit_committee_independence_pct": {"measured_against": "the members of the audit committee"},
    "issuance_without_preemption_pct": {"measured_against": "the issued capital"},
    "buyback_pct_of_shares": {"measured_against": "the issued capital"},
    "buyback_max_premium_pct": {"measured_against": "the market price"},
    "controversy_level": {"seed_keywords": ["controversy level", "controversy flag", "simulated controversy"]},
    "controversial_weapons": {"seed_keywords": ["controversial weapons", "weapons involvement", "simulated weapons flag"]},
    "norms_violation": {"seed_keywords": ["norms violation", "UN Global Compact violation", "simulated norms flag"]},
    "severe_controversy": {"seed_keywords": ["severe controversy", "very severe controversy", "simulated severe flag"]},
    "transition_score": {"seed_keywords": ["transition score", "transition rating score", "simulated transition score"]},
    "transition_grade": {"seed_keywords": ["transition grade", "transition rating grade", "simulated transition grade"]},
    "transition_grade_label": {"seed_keywords": ["transition grade label", "transition rating label", "simulated grade label"]},
    "sn_total": {"unit": "count"},
    "gbf_sdg": {"value_kind": "actual", "check_config": {"min_value": 1.0, "max_value": 17.0}},
    "nx_current_value": {"value_kind": "actual"},
    "nx_base_value": {"value_kind": "base_year"},
    "lv_target_share_pct": {"value_kind": "actual", "measured_against": "the target"},
    "sk_fin_sector_targets": {"value_kind": "actual"},
    "ta_target_set_year": {"value_kind": "actual"},
    "tn_near_reduction_pct": {"value_kind": "target", "measured_against": "the base year of the near-term target"},
    "tn_near_current_emissions": {"value_kind": "actual"},
    "tn_near_base_emissions": {"value_kind": "base_year"},
    "ct_achieved_pct": {"value_kind": "change", "measured_against": "the base year of the target"},
    "tn_levers_reduction": {"value_kind": "target"},
    "sf_reduction_pct": {"value_kind": "change", "measured_against": "fossil fuel over the life cycle"},
    "fp_component_cap_pct_of_target": {"value_kind": "actual", "measured_against": "the target award"},
    "fp_component_payout_pct_of_target": {"value_kind": "actual", "measured_against": "the target award"},
    "fp_component_target_pct_of_base": {"value_kind": "actual", "measured_against": "base salary"},
    "bd_lfl_pct": {"measured_against": "the year before, on the same floor area"},
    "am_share_pct": {"measured_against": "all animals or all production"},
    "cm_dcf_pct": {"measured_against": "the volume of this raw material"},
    "cm_sustainable_pct": {"measured_against": "the volume of this raw material"},
    "co_low_pct": {"measured_against": "all buildings built"},
    "co_revenue_pct": {"measured_against": "total revenue"},
    "fb_certified_pct": {"measured_against": "all fibre used"},
    "hs_revenue_pct": {"measured_against": "total revenue"},
    "mn_transition_pct": {"measured_against": "the total it is stated against (revenue, profit, spending or volume, as printed)"},
    "mt_level5_pct": {"measured_against": "all assets or emissions reported"},
    "na_coverage_pct": {"measured_against": "all sites or areas"},
    "pb_share_pct": {"measured_against": "all food sold"},
    "pt_share_pct": {"measured_against": "total generation"},
    "sk_cement_clinker_factor_pct": {"measured_against": "cement and cementitious material"},
    "sk_consumer_plastic_recycled_pct": {"measured_against": "plastic packaging"},
    "sk_food_cocoa_traceable_pct": {"measured_against": "cocoa volume"},
    "sk_food_palm_certified_pct": {"measured_against": "palm oil volume"},
    "sk_food_soy_dcf_pct": {"measured_against": "soy volume"},
    "sk_health_api_sites_ok_pct": {"measured_against": "manufacturing sites"},
    "sk_health_trials_reported_pct": {"measured_against": "finished trials"},
    "sk_oilgas_methane_intensity_pct": {"measured_against": "gas sold or marketed"},
    "sk_tech_ewaste_recycled_pct": {"measured_against": "all e-waste"},
    "sn_share_pct": {"measured_against": "all sites"},
    "ta_phaseout_share_pct": {"measured_against": "the whole activity (capacity, production or revenue, as printed)"},
    "tb_covered_pct": {"measured_against": "all products or markets"},
    "tc_alt_fuel_share_pct": {"measured_against": "kiln thermal energy"},
    "tc_electrolysis_lc_power_pct": {"measured_against": "electrolysis power"},
    "tc_lowcarbon_rnd_share_pct": {"measured_against": "total R&D"},
    "tc_meoh_electrolytic_pct": {"measured_against": "methanol tonnes made"},
    "tc_nh3_electrolytic_pct": {"measured_against": "ammonia tonnes made"},
    "tc_saf_share_pct": {"measured_against": "jet fuel energy"},
    "tc_ship_lc_fuel_share_pct": {"measured_against": "ship fuel energy"},
    "tc_zev_sales_share_pct": {"measured_against": "truck units sold"},
    "wa_stress_share_pct": {"measured_against": "water withdrawal"},
    "wn_loss_pct": {"measured_against": "the water withdrawn"},
    "wo_recycled_pct": {"measured_against": "customers' waste"},
    "ws_diverted_share_pct": {"measured_against": "all waste"},
    "tc_lowcarbon_capex_share_pct": {"measured_against": "total capex"},
    "tc_ccs_capex_share_pct": {"measured_against": "total capex"},
    "kf_biomass_pct": {"measured_against": "the heat used"},
    "kf_alternative_pct": {"measured_against": "the heat used"},
    "fc_scope1_intensity": {"measured_against": "one tonne of cement product"}, "fc_thermal_energy_intensity": {"measured_against": "one tonne of cement product"},
    "sk_cement_gross_intensity": {"measured_against": "one tonne of cementitious product"}, "sk_cement_net_intensity": {"measured_against": "one tonne of cementitious product"},
    "sk_steel_co2_intensity": {"measured_against": "one tonne of crude steel"},
    "sk_power_co2_intensity": {"measured_against": "one MWh of net electricity generated"},
    "sk_realestate_energy_intensity": {"measured_against": "one square metre of floor area"},
    "sk_auto_fleet_co2_eu": {"measured_against": "one kilometre driven (WLTP)"},
    "sk_oilgas_prod_gas": {"measured_against": "one day"}, "sk_oilgas_prod_oil": {"measured_against": "one day"}, "sk_oilgas_prod_total": {"measured_against": "one day"},
    "fb_recovered_pct": {"measured_against": "all fibre used"}, "fl_low_pct": {"measured_against": "the whole fleet"}, "tc_fleet_lc_share_pct": {"measured_against": "the whole truck fleet"},
    "lu_share_pct": {"measured_against": "the total land area"}, "na_dcf_pct": {"measured_against": "all forest-risk commodities together"},
    "sf_share_pct": {"measured_against": "all fuel used"},
    "tf_share_pct": {"measured_against": "all fuel used"}, "vs_share_pct": {"measured_against": "all sales of the year"},
    "sk_auto_battery_recycled_pct": {"measured_against": "all metals used in batteries"},
    "fc_clinker_factor_pct": {"measured_against": "cement or cementitious material"},
    "sf_target_pct": {"measured_against": "all fuel used"}, "vs_target_pct": {"measured_against": "all sales"},
    "fc_share_pct": {"measured_against": "total capital spending"}, "bf_certified_pct": {"measured_against": "all biofuel"},
    "tp_h_target_pct": {"measured_against": "the base-year emissions"},
    "cu_rate_pct": {"measured_against": "the CO2 of the plant"},
    "tc_lowcarbon_capex_share_pct_planned": {"measured_against": "total planned capex"},
    "ta_target_pct": {"measured_against": "the base-year emissions"},
    "sk_air_load_factor_pct": {"measured_against": "available seat kilometres"},
    "tp_a_pathway_12": {"extraction_instructions": "true, if the report states that its interim targets are in line with named 1.5 degrees sector pathways (orderly, frontloaded, no or limited overshoot). false, if the report says they are not. Otherwise empty, with the reason."},
    "tp_a_progress_67": {"extraction_instructions": "true, if the report gives the absolute scope 1 GHG emissions as a figure for each of the past 5 years; the figures may stand in a table or a chart. false, if it gives none or covers fewer than 5 years. Otherwise empty, with the reason."},
    "gbf_isin": {"seed_keywords": ["ISIN", "bond ISIN", "security identifier"]},
    "pd_product": {"seed_keywords": ["product", "product output", "products made"]},
    "rm_material": {"seed_keywords": ["material", "raw material", "recycled material"]},
    "hc_guidance_change_pct": {"measured_against": "the base year"},
    "tx_aligned_pct": {"measured_against": "the total of the table line (turnover, capex or opex)"},
    "tx_eligible_only_pct": {"measured_against": "the total of the table line (turnover, capex or opex)"},
    "tx_not_eligible_pct": {"measured_against": "the total of the table line (turnover, capex or opex)"},
    "am_without_pct": {"measured_against": "all animals or all production"},
    "seg_revenue_external": SEG, "seg_revenue_internal": SEG, "seg_revenue_other": SEG, "seg_nace_share_pct": {**SEG, "measured_against": "the external revenue of the segment"},
    "seg_revenue_group": {"whose": "company"},
    "act_revenue_low": ACT, "act_revenue_high": ACT,
}

_TARGET = re.compile(r"(^|_)(target|targets|planned|plan|goal|ambition|commitment|forecast|guidance)(_|$)|\b(target|planned|goal|ambition|commitment|guidance)\b", re.I)
_BASE = re.compile(r"(^|_)base_?year(_|$)|\bbase year\b", re.I)
_CHANGE = re.compile(r"(^|_)(change|growth|reduction|delta|yoy|increase|decrease|trend)(_|$)|\b(change|growth|reduction|increase|decrease)\b", re.I)
_SIGNED = re.compile(r"change|net|profit|income|balance|difference|delta|gap|margin|growth|variation|cash flow|result|loss|reduction|trend|equity|spread|premium|rating|score|temperature|offset|removal", re.I)
_STOP = r"(?=[.,;:()]|\s+(?:that|which|used|as|printed|reported|stated|the company|are|is|with|by|at|for|from|of|in)\b|$)"
_WHOLE = re.compile(r"\b(?:in|of)\s+(?:the\s+|all\s+|total\s+|its\s+|group\s+)+([a-z][a-z0-9 /&'-]{2,50}?)" + _STOP, re.I)
_PART = re.compile(
    r"(?:share|percentage|proportion|ratio|%|percent|fraction)\s+of\s+(?:the\s+|its\s+|all\s+|total\s+|group\s+)*([a-z][a-z0-9 /&'-]{2,50}?)" + _STOP, re.I)
_PER = re.compile(r"(?:/|\bper\b)\s*([A-Za-z0-9 ]+)")
_ID_UNITS = {"pct": "%", "t": "t", "mwh": "MWh", "gwh": "GWh", "m3": "m3", "tco2e": "tCO2e", "kwh": "kWh", "usd": "USD", "eur": "EUR", "years": "years", "count": "count"}


FALLBACK: list[str] = []


# level 2: pairs the definitions already imply (a part is not larger than its whole; a stated share is the ratio of two fields)
LEVEL2: dict[str, dict] = {
    "tc_lowcarbon_capex": {"check_config": {"le_of": ["tc_capex_total"]}},
    "tc_lowcarbon_capex_planned": {"check_config": {"le_of": ["tc_capex_total_planned"]}},
    "tc_lowcarbon_rnd": {"check_config": {"le_of": ["tc_rnd_total"]}},
    "tc_lowcarbon_rnd_early": {"check_config": {"le_of": ["tc_lowcarbon_rnd"]}},
    "tc_lowcarbon_rnd_share_pct": {"check_config": {"ratio_of": ["tc_lowcarbon_rnd", "tc_rnd_total"]}},
    "tn_capex_share_pct": {"check_config": {"ratio_of": ["tn_capex_transition_invested", "tn_capex_total"]}},
    "na_waste_recovered_t": {"check_config": {"le_of": ["na_waste_total_t"]}},
    "na_waste_disposed_t": {"check_config": {"le_of": ["na_waste_total_t"]}},
    "gb_unallocated_amount": {"check_config": {"le_of": ["gb_issue_size"]}},
}
# Fields whose question names a target, a plan, a pledge or a base year: the generic "a plan does not count" must not contradict it.
for _fid in ("ta_phaseout_year", "ta_phaseout_share_pct", "sk_power_coal_exit_year", "sk_food_deforestation_cutoff_year", "sk_fin_sector_targets",
             "sk_fin_coal_exit_year", "tn_netzero_year", "tp_year", "cm_dcf_cutoff_year", "cx_years", "cx_part_pct", "fe_year"):
    OVERRIDES.setdefault(_fid, {})["value_kind"] = "target"
OVERRIDES.setdefault("ct_base_value", {})["value_kind"] = "base_year"
# Actual values that carry "target" in the name (pay terms, a current level): they keep `actual`, with their own sentence instead of the generic one.
OWN_SENTENCE = {
    "ta_target_set_year": "A year in which the target is to be reached.",
    "tn_near_current_emissions": "The emissions of another year or of another boundary.",
    "nx_current_value": "The target level itself.",
    "fp_component_target_pct_of_base": "A share of another pay element.",
    "fp_component_cap_pct_of_target": "A share of another pay element.",
    "fp_component_payout_pct_of_target": "A share of another pay element.",
    "lv_target_share_pct": "A share of another pay element.",
    "gbf_sdg": "A number that is not one of the 17 goals.",
}
for _fid, _keys in LEVEL2.items():
    OVERRIDES.setdefault(_fid, {}).update(_keys)


for _fid, _kind in decided.KINDS.items():
    OVERRIDES[_fid] = {**OVERRIDES.get(_fid, {}), "value_kind": _kind}
for _fid, _keys in decided.KEYS.items():
    OVERRIDES[_fid] = {**OVERRIDES.get(_fid, {}), **_keys}
for _fid, _check in decided.CHECKS.items():
    _own = OVERRIDES.get(_fid, {})
    OVERRIDES[_fid] = {**_own, "check_config": {**_own.get("check_config", {}), **_check}}
OWN_SENTENCE.update(decided.NOT_COUNTED)


def kind_of(f: FieldDefinition) -> str:
    head = re.sub(r"climate change", "climate", f"{f.field_id} {f.name}", flags=re.I)
    if _BASE.search(head):
        return "base_year"
    if _TARGET.search(head):
        return "target"
    if _CHANGE.search(head):
        return "change"
    return "actual"


def measured_against(f: FieldDefinition, kind: str) -> str | None:
    unit = f.unit or ""
    if kind == "change":
        return "the year before"
    if "/" in unit or re.search(r"\bper\b", unit):
        m = _PER.search(unit)
        return (m.group(1).strip() if m else unit)
    if f.data_type != FieldDataType.PERCENTAGE:
        return None
    for text in (f.description, f.name):
        lead = re.search(r"share|percentage|proportion|ratio|%|percent|fraction|rate", text, re.I)
        m = _WHOLE.search(text[lead.start():]) if lead else None
        if m:
            return m.group(1).strip().rstrip(" ,.").lower()
    for text in (f.description, f.name):
        m = _PART.search(text)
        if m:
            FALLBACK.append(f.field_id)
            return f"the total of the {m.group(1).strip().rstrip(' ,.').lower()}"
    return None


_ASKS_FOR_A_PLAN = re.compile(r"\b(target|plan|strateg\w*|commit\w*|ambition|pledge|roadmap|intend\w*|aim\w*|goal|will)s?\b", re.I)


_DO_NOT_USE = re.compile(r"\s*Do not use:\s*(.+?)(?:\.(?=\s+[A-Z])|\.?\s*$)")


def own_confusion(f: FieldDefinition) -> tuple[str, str]:
    """The field's own "Do not use: ..." sentence and the instructions without it, so it stands once, in does_not_count."""
    text = f.extraction_instructions
    if text.startswith("Do not use:"):  # a field of a fact vocabulary: all of it is the sentence, also when it has several
        own, rest = text.removeprefix("Do not use:"), ""
    elif m := _DO_NOT_USE.search(text):
        own, rest = m.group(1), (text[:m.start()] + text[m.end():]).strip()
    else:
        return "", text
    own = own.strip().rstrip(".")
    return own[:1].upper() + own[1:] + ".", rest


def does_not_count(f: FieldDefinition, kind: str, whose: str | None) -> str:
    if f.data_type == FieldDataType.BOOLEAN:
        asks = _ASKS_FOR_A_PLAN.search(f"{f.name} {f.description} {f.extraction_instructions}")  # then a plan is what the question wants
        group_only = "A statement about another company of the group."
        return group_only if asks else f"A plan, an intention or a promise without a present fact. {group_only}"
    text = {
        "actual": "A target, a plan or a forecast for a later year. A figure without a stated year.",
        "base_year": "The value of the latest year. A target.",
        "target": "A value already reached. A figure for the current year.",
        "change": "The level itself instead of its change. A change over another period.",
        "either": "A figure for something else than the item the entry names.",
    }[kind]
    if whose == "company":
        text += " A figure for one business, site or country only."
    elif whose == "part":
        text += " The figure for the company as a whole."
    return text


def words(f: FieldDefinition) -> list[str]:
    have = list(f.seed_keywords)
    seen = {w.casefold() for w in have}
    extra = [f.name.lower(), re.sub(r"[_]+", " ", re.sub(r"^[a-z]{1,4}_", "", f.field_id)),
             re.split(r"[.;:]", f.description)[0][:70].lower()]
    for w in extra:
        w = " ".join(w.split())
        if w and w.casefold() not in seen and len(have) < 3:
            have.append(w)
            seen.add(w.casefold())
    return have


def unit_for(f: FieldDefinition) -> dict:
    last = f.field_id.rsplit("_", 1)[-1].lower()
    if last in _ID_UNITS:
        return {"unit": _ID_UNITS[last]}
    return {"unit_as_printed": True}


def limits(f: FieldDefinition, kind: str, unit: str | None) -> dict:
    if f.field_id in decided.YEAR_FIELDS:
        return dict(decided.YEARS)
    signed = kind == "change" or _SIGNED.search(f"{f.name} {f.field_id}")
    if f.data_type == FieldDataType.PERCENTAGE:
        return {"min_value": -100.0, "max_value": 100000.0} if kind == "change" else {"min_value": 0.0, "max_value": 100.0}
    largest = decided.LARGEST_AMOUNT if f.data_type == FieldDataType.CURRENCY_AMOUNT else decided.LARGEST.get(unit or "")
    if signed:
        return {"min_value": -(largest or 1e12), "max_value": largest or 1e12}
    return {"non_negative": True, "max_value": largest} if largest else {"non_negative": True}


def checks(f: FieldDefinition, kind: str, unit: str | None) -> dict:
    """The limits of a number; only an actual value is compared with the year before."""
    c, out = f.check_config, {}
    if c.min_value is None and c.max_value is None:
        new = limits(f, kind, unit)
        out = {k: v for k, v in new.items() if k == "max_value"} if c.non_negative else new
    if kind != "actual" and c.prior_change_max is not None:
        out["prior_change_max"] = None
    return out


def fill_field(f: FieldDefinition, in_group: str | None) -> dict:
    out: dict = {}
    number = f.data_type in NUMERIC
    ov = dict(OVERRIDES.get(f.field_id, {}))
    kind = ov.get("value_kind") or (kind_of(f) if number else None)
    whose = None if f.object_type else (f.whose or "company")
    if f.field_id.startswith(("seg_", "act_", "ta_target_", "ta_phaseout_")) and not f.object_type:
        whose = "part" if f.field_id.startswith(("seg_", "act_")) else "company"
    if f.whose is None and whose:
        out["whose"] = whose
    if number and f.value_kind is None:
        out["value_kind"] = kind
    if number and not f.measured_against:
        m = measured_against(f, kind)
        if m:
            out["measured_against"] = m
    if (number or f.data_type == FieldDataType.BOOLEAN) and not f.does_not_count:
        own, rest = own_confusion(f)
        sentence = OWN_SENTENCE.get(f.field_id) or does_not_count(f, kind or "actual", whose or f.whose)
        out["does_not_count"] = f"{own} {sentence}".strip()
        if own:
            out["extraction_instructions"] = rest or f.description
    elif not f.object_type and not f.does_not_count and f.extraction_instructions.startswith("Do not use:"):
        # A text or a choice asked on its own: the model sees only the instructions. In a list it sees the definition too.
        out["does_not_count"], out["extraction_instructions"] = own_confusion(f)[0], f.description
    if len(f.seed_keywords) < 3:
        out["seed_keywords"] = words(f)
    if not f.extraction_instructions.strip() or f.extraction_instructions.strip() == "No additional guidelines":
        out["extraction_instructions"] = f.description
    if f.data_type == FieldDataType.NUMBER and not f.unit and not f.unit_as_printed:
        out.update(unit_for(f))
    if number and (check := checks(f, kind, f.unit or out.get("unit"))):
        out["check_config"] = check
    if in_group and not f.group:
        out["group"] = in_group[:60]
    ov_check = ov.pop("check_config", None)
    out.update(ov)
    if ov_check:
        out.setdefault("check_config", {}).update(ov_check)
    return _with_decisions(f, out)


_CURRENCY = re.compile(r",? in the reporting currency \(never convert currencies\): give the unit as the ISO 4217 code .*?'EUR million'\.")
_NO_AMOUNT = {FieldDataType.PERCENTAGE: ". Give the unit as %.", FieldDataType.BOOLEAN: ".", FieldDataType.ENUM: "."}


def _with_decisions(f: FieldDefinition, out: dict) -> dict:
    """The sentences and the formulas decided for this one field; a share or a yes-or-no field loses the sentence on currencies."""
    now = lambda key: out.get(key) or getattr(f, key) or ""  # noqa: E731
    asks, says = f.description, _CURRENCY.sub(_NO_AMOUNT.get(f.data_type, r"\g<0>"), now("extraction_instructions"))
    for ids, old, new in decided.REWORDED:
        if ids is None or f.field_id in ids:
            asks, says = asks.replace(old, new), says.replace(old, new)
    if asks != f.description:
        out["description"] = asks
    if f.field_id in decided.SAYS:
        says = f"{says} {decided.SAYS[f.field_id]}"
    if says != f.extraction_instructions:
        out["extraction_instructions"] = says
    if f.field_id in decided.NOT_EITHER:
        out["does_not_count"] = f"{decided.NOT_EITHER[f.field_id]} {now('does_not_count')}".strip()
    rules = [
        {"rule_id": f"tpl_{f.field_id}_{n}", "formula": formula, **({"only_if": only_if} if only_if else {}),
         "examples": [{"values": kept, "expect": "kept"}, {"values": broken, "expect": "broken"}]}
        for n, (_, formula, only_if, kept, broken) in enumerate((r for r in decided.FORMULAS if r[0] == f.field_id), 1)]
    return {**out, "rules": rules} if rules else out


_LABELS = {"sk": "Sector KPIs", "eut": "EU Taxonomy", "tp": "Transition plan", "tn": "Transition numbers", "tc": "Transition capex",
           "ta": "Plan actions", "na": "Nature numbers", "gb": "Green bond report"}


# Released without a group while their schema was small. Company profile and Transition hold them now; a group would make a new version of each.
_DELIVERY = {"tc_nh3_electrolytic_pct", "tc_meoh_electrolytic_pct", "tc_electrolysis_lc_power_pct", "tc_ccs_capex_share_pct", "tc_zev_sales_share_pct"}
WITHOUT_GROUP = {DESCRIPTION, EMPLOYEES, *SEGMENT_FIELDS, *_DELIVERY}


def group_of(f: FieldDefinition, big: set[str]) -> str | None:
    director = re.match(r"director_(\d+)_", f.field_id)  # the proxy governance facts: one group per director slot, the rest together
    if director:
        return f"Director {director[1]}"
    if f.field_id in _PROXY_COMPANY_FACTS:
        return "Company governance facts"
    if f.field_id not in big or f.field_id in WITHOUT_GROUP:  # not in big: a field of a schema with fewer than 10 fields, and of no other
        return None
    if f.object_type:
        return f.object_type.replace("_", " ").capitalize()
    if ":" in f.name:
        return f.name.split(":", 1)[0].strip()
    parts = f.field_id.split("_")
    if parts[0] in _LABELS and len(parts) > 2:
        section = parts[2] if parts[:2] == ["tp", "a"] else parts[1]
        return f"{_LABELS[parts[0]]}: {section}"
    return " ".join(parts[:2]).capitalize() if len(parts) > 2 else parts[0].capitalize()


def _code_built(raw: bool = True) -> dict[str, DataPointSchema]:
    """The schemas that modules build in code: without the template keys (`raw`), or as shipped."""
    from arp.domains.stewardiq.vote_facts import voting_schema
    from arp.portfolio.climate.schemas import build_climate_schema
    from arp.risk_view.facts_import import _schema as risk_schema
    from arp.schemas.showcase import build_simulated_schema

    template_fill.disabled = raw
    schemas = [voting_schema("DEF 14A"), voting_schema("10-K"), risk_schema(), build_climate_schema(), build_simulated_schema()]
    return {s.schema_id: s for s in schemas}


_PROXY_COMPANY_FACTS: set[str] = set()


def build() -> dict[str, dict]:
    out: dict[str, dict] = {}
    built = {sid: builder() for sid, builder in BUILDERS.items()} | _code_built()
    _PROXY_COMPANY_FACTS.update(f.field_id for sid, schema in built.items() if sid.startswith("sch_proxy_governance_facts") for f in schema.fields)
    big = {f.field_id for schema in built.values() if len(schema.fields) >= 10 for f in schema.fields}
    for sid, schema in built.items():
        for f in schema.fields:
            if f.derived_rule or f.computed_from:  # worked out from other fields: nothing to read, but still in its group
                group = group_of(f, big)
                fill = {"group": group[:60]} if group else {}
            else:
                fill = fill_field(f, group_of(f, big))
            if fill:
                if f.field_id in out and out[f.field_id] != fill:
                    raise SystemExit(f"{f.field_id} is filled differently in two presets ({sid})")
                out[f.field_id] = fill
    return out


def _shipped() -> dict[str, dict]:
    """The keys on `origin/main`: a field that differs from them is a new version. Fetch `origin/main` first."""
    path = OUT.relative_to(OUT.parents[4])
    return json.loads(subprocess.run(["git", "show", f"origin/main:{path}"], capture_output=True, text=True, check=True, cwd=OUT.parents[4]).stdout)


def main() -> None:
    if "--check" in sys.argv:
        open_n = 0
        for sid, builder in {**PRESETS, **{k: (lambda v=v: v) for k, v in _code_built(raw=False).items()}}.items():
            gaps = [(f.field_id, open_entries(f)) for f in builder().fields if open_entries(f)]
            open_n += len(gaps)
            if gaps:
                print(sid, len(gaps), gaps[:3])
        print("fields with open entries:", open_n)
        return
    fill, shipped = build(), _shipped()
    for field_id, keys in fill.items():
        if old := shipped.get(field_id):
            raised = old.pop("raised", 1) + (old != keys)
            if raised > 1:
                keys["raised"] = raised
    OUT.write_text(json.dumps(fill, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print(len(fill), "fields filled ->", OUT)


if __name__ == "__main__":
    main()
