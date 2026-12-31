"""The schema of the involvement reading (spec schema-per-extraction, slice 3): one choice and one share per activity of the bundled rules
(`data/standard_rules.json`, version 1), and the three fields every activity shares. A test keeps the field ids equal to the activities."""

from __future__ import annotations

from arp.domains.argus.involvement.rules import Activity, standard_rules
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.template_fill import NOTE

SCHEMA_ID = "sch_involvement_activities"
FITS = ("stated", "denied", "possible", "unlikely")
SORTS = ("sells", "own_use", "mention", "denied")
_BLOCK = {"whose": "part", "part": "one block of the company's report (a segment, division or business unit)",
          "part_words": ["segment", "division", "business unit", "reportable segment"]}
_FIT_MEANING = (
    "Answers for a block of the report and an activity: stated = the text names the activity as something the company sells; "
    "denied = the text names the activity and says the company does not do it, the whole of it as defined (a denial of one part, such as one "
    "fuel of several, is not enough); possible = the activity is not named, but it is related to the named products, or the wording leaves "
    "room for it; unlikely = the activity is not named and is unrelated to every named product. Own use and minority stakes are not sales. "
    "Silence is never a denial. Making a product and trading products somebody else made are separate activities.")
_SORT_MEANING = (
    "What a passage says about one activity: sells = the company or a company it controls earns revenue from third parties with the activity; "
    "own_use = the company uses the product or does the activity only for itself; denied = the passage says the company does not do the whole "
    "of the activity as defined (a denial of one part is a mention); mention = anything else, such as a market report, a law, a supplier, a "
    "customer, a minority stake or another meaning of the word. \"Not material\" is never a denial.")


def _fit(a: Activity) -> FieldDefinition:
    return FieldDefinition(
        field_id=f"inv_{a.id}", name=f"{a.name}: what the report says", data_type=FieldDataType.ENUM, allowed_values=list(FITS),
        description=f"Whether the report says the company is active in: {a.definition}",
        extraction_instructions=f"Activity: {a.definition}", seed_keywords=list(a.search_words), group=a.name[:60], **_BLOCK)


def _share(a: Activity) -> FieldDefinition:
    return FieldDefinition(
        field_id=f"inv_{a.id}_share_pct", name=f"{a.name}: share of revenue", data_type=FieldDataType.PERCENTAGE,
        description=f"Share of the group's revenue that comes from: {a.definition} Worked out by ARP from the published segment revenue, not read by a model.",
        extraction_instructions="Computed from published segment revenue; no model reads it.", seed_keywords=list(a.search_words[:3]),
        whose="part", part=f"the business in {a.name.lower()}", part_words=list(a.search_words[:5]), value_kind="actual",
        measured_against="the group's total revenue",
        does_not_count="A target or a forecast. A share of another year. A share of the revenue of a segment only, not of the group.",
        check_config=CheckConfig(min_value=0.0, max_value=100.0), group=a.name[:60])


def _shared() -> list[FieldDefinition]:
    return [
        FieldDefinition(
            field_id="inv_passage_sort", name="What a passage says about the activity", data_type=FieldDataType.ENUM, allowed_values=list(SORTS),
            description="How a search passage relates to one activity.", extraction_instructions=_SORT_MEANING,
            seed_keywords=["sells", "own use", "mention"], whose="part", part="one passage of a document", part_words=["passage"], group="Passages"),
        FieldDefinition(
            field_id="inv_segment_text", name="What a segment does and sells", data_type=FieldDataType.STRING,
            description="The passage that says what one segment of the company does and sells.",
            extraction_instructions="The passage, as completely as the report states it in one place, that names the segment's products.",
            seed_keywords=["segment", "reportable segment", "business description"], group="Segments", **_BLOCK),
        FieldDefinition(
            field_id="inv_other_amount", name="Other amount inside a segment", data_type=FieldDataType.CURRENCY_AMOUNT, unit_as_printed=True,
            description="Revenue inside one segment that the report labels other, miscellaneous or explains with open wording.",
            extraction_instructions="The amount as printed with its currency and scale word; never converted. Group consolidation and reconciliation amounts are no segment amount.",
            seed_keywords=["other", "miscellaneous", "among other things"], value_kind="actual",
            does_not_count="The consolidation and reconciliation amounts of the group.", check_config=CheckConfig(non_negative=True),
            group="Segments", **_BLOCK),
    ]


def build_involvement_schema() -> DataPointSchema:
    activities = standard_rules().activities
    fields = [f for a in activities for f in (_fit(a), _share(a))] + _shared()
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Involvement in business activities", fields=fields,
        description=f"{_FIT_MEANING} {NOTE}")
