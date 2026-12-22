"""Revenue by segment and by critical activity (spec sector-schemas, slice 3).

Every field is a list field: one row per item, the item in `basis` (`segment:<name>`, `segment:<name> nace:<class>`,
`activity:<id>`) and none of the rows in a project's Results table. Rows are made by `arp/extraction/segment_extraction.py`,
not by the per-field graph; a project copy keeps the work because the code finds the fields by `source_field_id` too."""

from __future__ import annotations

from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDefinition
from arp.schemas.datapoints import FieldDataType as T
from arp.schemas.segment_fields import ACT_HIGH, ACT_LOW, EXTERNAL, GROUP, INTERNAL, NACE_SHARE, OTHER, SCHEMA_ID

_CURRENCY = " Report it in the reporting currency (never convert): give the unit as the ISO 4217 code, with the scale word separate."

# (field_id, name, type, definition, seed keywords)
_FIELDS = [
    (EXTERNAL, "Segment revenue, external", T.CURRENCY_AMOUNT,
     "Revenue of one reportable segment with third parties, the segment name as the report prints it." + _CURRENCY,
     ["segment information", "revenue by segment", "reportable segments", "external revenue", "segment note"]),
    (INTERNAL, "Segment revenue, with other segments", T.CURRENCY_AMOUNT,
     "Revenue of one reportable segment with other segments of the group." + _CURRENCY,
     ["intersegment revenue", "inter-segment sales", "revenue from other segments", "segment note"]),
    (OTHER, "Revenue, consolidation and other", T.CURRENCY_AMOUNT,
     "The consolidation, elimination and 'other' amount that links the segments to group revenue, with its sign." + _CURRENCY,
     ["consolidation", "eliminations", "reconciliation", "other and eliminations", "segment note"]),
    (GROUP, "Group revenue", T.CURRENCY_AMOUNT,
     "Revenue of the whole group in the financial year." + _CURRENCY,
     ["group revenue", "total revenue", "net sales", "consolidated revenue"]),
    (NACE_SHARE, "Share of segment revenue in a NACE class", T.PERCENTAGE,
     "The share of one segment's external revenue in one NACE Rev. 2 class, in percent (0-100).",
     ["NACE", "activity", "business description", "segment description"]),
    (ACT_LOW, "Revenue of a critical activity, low", T.CURRENCY_AMOUNT,
     "Revenue of a critical activity (coal, oil and gas, tobacco, weapons and others): the lower figure; equal to the "
     "higher one when the report states one figure." + _CURRENCY,
     ["revenue from coal", "thermal coal", "tobacco", "controversial weapons", "share of revenue", "palm oil"]),
    (ACT_HIGH, "Revenue of a critical activity, high", T.CURRENCY_AMOUNT,
     "Revenue of a critical activity: the higher figure; equal to the lower one when the report states one figure." + _CURRENCY,
     ["revenue from coal", "thermal coal", "tobacco", "controversial weapons", "share of revenue", "palm oil"]),
]


def _field(spec: tuple) -> FieldDefinition:
    fid, name, dtype, definition, keywords = spec
    kw: dict = {"unit": "%", "check_config": CheckConfig(min_value=0, max_value=100)} if dtype == T.PERCENTAGE else {}
    if fid in (EXTERNAL, INTERNAL, GROUP, ACT_LOW, ACT_HIGH):
        kw["check_config"] = CheckConfig(non_negative=True)
    return FieldDefinition(
        field_id=fid, name=name, description=definition, data_type=dtype, extraction_instructions=definition,
        seed_keywords=keywords, required=False, high_risk=True, version=1, **kw)


def build_segment_revenue_schema() -> DataPointSchema:
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Revenue by segment and by critical activity",
        description="External revenue per segment, the reconciliation to group revenue, NACE shares and critical activities; one row per item.",
        fields=[_field(s) for s in _FIELDS])

