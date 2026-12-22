"""Field ids of `sch_segment_revenue` (spec sector-schemas, slice 3), kept apart from the preset so the checks, the database
and the extraction can name them without importing it."""

from __future__ import annotations

from arp.schemas.datapoints import FieldDefinition

SCHEMA_ID = "sch_segment_revenue"
EXTERNAL, INTERNAL, OTHER, GROUP = "seg_revenue_external", "seg_revenue_internal", "seg_revenue_other", "seg_revenue_group"
NACE_SHARE, ACT_LOW, ACT_HIGH = "seg_nace_share_pct", "act_revenue_low", "act_revenue_high"
CALCULATED = "calculated"  # qualifier of a group revenue that is the sum of the segments, not a reported figure
SEGMENT_FIELDS = (EXTERNAL, INTERNAL, OTHER, GROUP, NACE_SHARE, ACT_LOW, ACT_HIGH)
ACTIVITIES = (
    "thermal_coal_mining", "coal_power", "oil_gas_production", "unconventional_oil_gas", "nuclear_power", "tobacco",
    "controversial_weapons", "conventional_weapons", "palm_oil", "gambling",
)


def canonical_id(field: FieldDefinition) -> str | None:
    """The id this field has in `sch_segment_revenue` (its own or the one it was copied from); none for any other field."""
    return next((i for i in (field.field_id, field.source_field_id) if i in SEGMENT_FIELDS), None)
