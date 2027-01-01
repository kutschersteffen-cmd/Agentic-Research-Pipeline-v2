"""The schema of the three research drafting agents (spec schema-per-extraction, slice 5): one field per key of `FIELDS` in `research.py`,
named `tr_<agent>_<key>`. A test keeps the ids and the choices equal to `research.py`."""

from __future__ import annotations

from arp.domains.transition.research import FIELDS
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.template_fill import NOTE

SCHEMA_ID = "sch_transition_research"
_CHOICES = {
    "barrier_rating": ["H", "M", "L"], "barrier_confidence": ["high", "medium", "low"],
    "indicator_category": ["target", "governance", "strategy", "tracking"], "indicator_classification": ["walk", "talk"],
    "indicator_data_type": ["boolean", "percentage", "number", "currency_amount", "enum"]}
_MEANING = {
    "barrier_rating": "H = feasible today, low barrier; M = partly feasible; L = major barrier. Judged against the rating rubric of the criterion.",
    "barrier_confidence": "How well the approved sources support the rating: high, medium or low.",
    "barrier_evidence": "The facts found, one or two sentences, from the approved sources.",
    "barrier_rationale": "Why the facts give that rating.",
    "benchmark_low_carbon_capex_pct": "The share of the sector's capex that must be low-carbon, in percent, as a target the sources state.",
    "benchmark_rd_tests": "The research and development tests of the pathway, as a list of objects as the source states them.",
    "benchmark_redlines": "The red lines of the pathway, as a list of objects as the source states them.",
    "benchmark_delivery_kpis": "The delivery indicators of the pathway, as a list of objects as the source states them.",
    "benchmark_scenario_prices": "The scenario prices of the pathway, as a list of objects as the source states them.",
    "indicator_category": "target, governance, strategy or tracking.",
    "indicator_classification": "walk = an implemented action; talk = a commitment or a disclosure.",
    "indicator_data_type": "The type of value the indicator takes: boolean, percentage, number, currency_amount or enum.",
    "indicator_question": "The question the indicator asks of a transition plan.",
    "indicator_guideline": "Extraction guidance for an analyst.",
    "indicator_rules": "The rules that sort an answer, as a list of objects."}
_PART = {"barrier": ("one barrier criterion in one region", ["criterion", "barrier", "region"]),
         "benchmark": ("one sector's pathway", ["sector", "pathway", "benchmark"]),
         "indicator": ("one indicator of a transition plan", ["indicator", "plan", "disclosure"])}


def _field(kind: str, key: str) -> FieldDefinition:
    name = f"{kind}_{key}"
    part, words = _PART[kind]
    base = {"field_id": f"tr_{name}", "name": f"{kind.capitalize()}: {key.replace('_', ' ')}", "description": _MEANING[name],
            "extraction_instructions": f"{_MEANING[name]} Only from the approved sources; leave the field out when they do not support it.",
            "seed_keywords": [kind, key.replace("_", " "), "transition"], "whose": "part", "part": part, "part_words": words, "group": kind.capitalize()}
    if name in _CHOICES:
        return FieldDefinition(**base, data_type=FieldDataType.ENUM, allowed_values=_CHOICES[name])
    if key == "low_carbon_capex_pct":
        return FieldDefinition(
            **base, data_type=FieldDataType.PERCENTAGE, value_kind="target", measured_against="the sector's total capex",
            does_not_count="The share the sector spends today.", check_config=CheckConfig(min_value=0.0, max_value=100.0))
    return FieldDefinition(**base, data_type=FieldDataType.STRING)


def build_transition_research_schema() -> DataPointSchema:
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Transition research drafts", fields=[_field(kind, key) for kind, keys in FIELDS.items() for key in keys],
        description=f"What the three research drafting agents propose from approved sources: a barrier rating, a sector benchmark and an indicator. {NOTE}")
