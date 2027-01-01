"""The core of 12 (spec nine-fact-schemas): total, green total and green share of revenue, CapEx and OpEx, and the three Taxonomy-aligned
shares. Green, Company profile and Transition hold these same fields, so a value read with one of them is the value of all three.

Only what the report prints is asked. Which activity belongs to which green category is a later step, never a question here."""

from __future__ import annotations

from arp.presets.eu_taxonomy import KPIS, build_eu_taxonomy_schema
from arp.schemas.datapoints import CheckConfig, FieldDataType, FieldDefinition

METRICS = {  # measure -> its name in a field's name, and in a sentence
    "revenue": ("Revenue", "revenue (turnover)"), "capex": ("CapEx", "capital expenditure"), "opex": ("OpEx", "operating expenditure")}
_CALLS_GREEN = "that the report itself calls green, sustainable, low-carbon or climate-friendly"
_PERCENT_COLUMN = 'A "%" in a column header applies to the bare cells beneath it: report such a figure with unit "%".'
_AMOUNT = ("Report each fiscal year disclosed, in the reporting currency (never convert currencies): give the unit as the ISO 4217 code "
           f"(USD, EUR, GBP, ...) with the scale word separate, for example 'EUR million'. {_PERCENT_COLUMN}")
_SHARE = f"Report each fiscal year disclosed. Give the unit as %. {_PERCENT_COLUMN}"
_YEAR = "A target, a plan or a forecast for a later year. A figure without a stated year."
_NOT_THE_GROUP = "A segment, a country, a single project."
_TAXONOMY_OPEX = " The narrow OpEx figure of the EU Taxonomy table."


def core_fields() -> list[FieldDefinition]:
    """The 12 fields, the three Taxonomy shares as the EU Taxonomy schema builds them."""
    aligned = {f"eut_{k}_aligned_pct" for k in KPIS}
    return [*(f for m in METRICS for f in _metric_fields(m)), *(f for f in build_eu_taxonomy_schema().fields if f.field_id in aligned)]


def _metric_fields(m: str) -> list[FieldDefinition]:
    name, words = METRICS[m]
    total, green = f"{m}_total", f"green_{m}_total"
    return [
        _field(total, f"Total {name}", f"Total {words} of the group for the year.", _NOT_THE_GROUP + (_TAXONOMY_OPEX if m == "opex" else ""),
               [f"total {m}", words, f"group {m}"]),
        _field(green, f"Green {name}", f"The group total of {words} {_CALLS_GREEN}, as one printed figure.",
               "One activity or product line only. A sum the report does not print. Taxonomy-eligible or -aligned amounts, unless the report calls "
               "them its green total.",
               [f"green {m}", f"low-carbon {m}", f"sustainable {m}", f"climate solutions {m}"], part_of=total),
        _field(f"green_{m}_share_pct", f"Green share of {name}", f"The printed share of total {words} {_CALLS_GREEN}.",
               "A Taxonomy share, unless the report calls it its green share. A share you would have to calculate.",
               [f"share of green {m}", f"green {m} %", f"green {m} share"], ratio_of=[green, total]),
    ]


def _field(field_id: str, name: str, definition: str, not_to_use: str, keywords: list[str], **checks) -> FieldDefinition:
    """An amount, or a share for an id that ends in `_pct`."""
    share = field_id.endswith("_pct")
    return FieldDefinition(
        field_id=field_id, name=name, description=definition, data_type=FieldDataType.PERCENTAGE if share else FieldDataType.CURRENCY_AMOUNT,
        unit="%" if share else None, extraction_instructions=f"{definition} {_SHARE if share else _AMOUNT}", does_not_count=f"{not_to_use} {_YEAR}",
        seed_keywords=keywords, required=False, high_risk=True, version=3 if share else 2, check_config=CheckConfig(non_negative=not share, **checks))
