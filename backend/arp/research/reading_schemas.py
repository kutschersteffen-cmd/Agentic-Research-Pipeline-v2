"""The schemas of the two theme readings (spec schema-per-extraction, slice 3): the company reading (shares, risks, opportunities) and
the link type. Shared by `company_reading.py` and `company_links.py`; the schemas carry the meaning, the readers pin the choices."""

from __future__ import annotations

from arp.research.company_links import LINK_NAMES, LINK_TYPES
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.template_fill import NOTE

READING_ID = "sch_company_reading"
LINKS_ID = "sch_company_link_type"
_THEME = "the businesses that match the theme"
_LINK_MEANING = {
    "makes": "makes or sells the product or service of the activity itself, also through a company it controls",
    "supplies": "makes parts, materials, machines or software that go into it",
    "uses": "buys, runs or uses it in its own business",
    "holds": "holds a stake in, finances or partners with a company that makes or runs it",
    "develops": "researches, develops or tests it or a part for it, without a sale in the report"}
_NOT_FORECAST = "A target, a forecast, a plan or a share of another year."


def _share(field_id: str, name: str, description: str, instructions: str, seed: list[str], le_of: list[str] | None = None) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=name, data_type=FieldDataType.PERCENTAGE, description=description,
        extraction_instructions=f"{instructions} Of the latest full year in the report, no outlook.",
        seed_keywords=seed, whose="part", part=_THEME, part_words=["segment", "business", "division", "product line"], value_kind="actual",
        measured_against="total revenue", does_not_count=_NOT_FORECAST,
        check_config=CheckConfig(min_value=0.0, max_value=100.0, le_of=le_of or []), group="Share of revenue")


def _text(field_id: str, name: str, description: str, instructions: str, seed: list[str], group: str, **extra) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=name, data_type=FieldDataType.STRING, description=description, extraction_instructions=instructions,
        seed_keywords=seed, whose="part", part=_THEME, part_words=["segment", "business", "division"], group=group, **extra)


def build_company_reading_schema() -> DataPointSchema:
    fields = [
        _share("cr_share_low_pct", "Share of revenue, matching businesses", "Revenue of the fully matching businesses divided by total revenue, in percent.",
               "Only from printed figures; never estimate. Count the fully matching businesses only.", ["revenue by segment", "segment revenue", "net sales"],
               le_of=["cr_share_high_pct"]),
        _share("cr_share_high_pct", "Share of revenue, with partly matching", "The same, with the partly matching businesses in full.",
               "Only from printed figures; never estimate. Count the fully and the partly matching businesses in full.", ["revenue by segment", "segment revenue", "net sales"]),
        FieldDefinition(
            field_id="cr_fossil_power_pct", name="Share of coal and gas in generation", data_type=FieldDataType.PERCENTAGE,
            description="Power producers only: the share of coal and gas in the company's generation, as printed.",
            extraction_instructions="As printed, of the company's own generation of the latest full year. null for a company that does not generate power.",
            seed_keywords=["generation mix", "coal", "gas-fired", "electricity generation"], whose="part", part="coal and gas generation",
            part_words=["coal", "gas", "gas-fired", "generation"], value_kind="actual",
            measured_against="the company's total power generation", does_not_count=_NOT_FORECAST, check_config=CheckConfig(min_value=0.0, max_value=100.0),
            group="Share of revenue"),
        _text("cr_business_name", "Business that matches", "The name of one line of the revenue breakdown that matches the theme.",
              "The line as printed.", ["revenue breakdown", "segment", "business"], "Businesses"),
        _text("cr_business_revenue", "Business revenue", "The revenue of that line, as printed, with its unit.",
              "As printed with the currency and scale word; never converted.", ["revenue", "net sales", "segment revenue"], "Businesses"),
        FieldDefinition(
            field_id="cr_business_match", name="How well the business matches", data_type=FieldDataType.ENUM, allowed_values=["fully", "partly", "no"],
            description="Whether the line is fully, partly or not part of the theme.",
            extraction_instructions="fully: the line is the theme's activity; partly: it contains it among other things; no: it does not.",
            seed_keywords=["segment", "business", "product"], whose="part", part=_THEME, part_words=["segment", "business"], group="Businesses"),
        _text("cr_calculation", "Calculation of the share", "The sum with the printed figures behind the share.",
              "The sum written with the printed figures, or 'not stated'.", ["revenue", "total revenue", "segment"], "Share of revenue"),
    ]
    for kind, plural in (("risk", "Risks"), ("opportunity", "Opportunities")):
        fields += [
            _text(f"cr_{kind}_title", f"{kind.capitalize()}: title", f"A {kind} of {_THEME}, in at most 12 words.",
                  f"At most 12 words; at most 3 {plural.lower()}; it concerns the matching business, not the company in general.", [kind, f"{kind}s", "outlook"], plural),
            _text(f"cr_{kind}", f"{kind.capitalize()}: what the report says", f"What the report says about the {kind}, one or two sentences.",
                  "One or two sentences, stated in the passages; copy the quote word for word.", [kind, "uncertainties", "factors"], plural),
            _text(f"cr_{kind}_management", f"{kind.capitalize()}: what the company does", f"What the company says it does about the {kind}.",
                  "What the company says it does about it; null when the passages are silent.", ["management", "mitigation", "measures"], plural)]
    return DataPointSchema(
        schema_id=READING_ID, name="Company reading for a theme", fields=fields,
        description=f"What one company's annual report says about a theme: the share of revenue, risks and opportunities. {NOTE}")


def build_company_link_schema() -> DataPointSchema:
    table = "; ".join(f"{t} ({LINK_NAMES[t]}) = {_LINK_MEANING[t]}" for t in LINK_TYPES)
    field = FieldDefinition(
        field_id="cl_link_type", name="How the company is linked to the theme", data_type=FieldDataType.ENUM, allowed_values=list(LINK_TYPES),
        description=f"The link between a company and one activity of a theme: {table}.",
        extraction_instructions=f"Name every type the passages prove, once for each activity. {table}. A plan, a market description or the statement that others do it is no link.",
        seed_keywords=["makes", "supplies", "develops", "partner", "stake"], whose="company", group="Link")
    return DataPointSchema(
        schema_id=LINKS_ID, name="Company link to a theme", fields=[field],
        description=f"How one company is linked to the activities of a theme. {NOTE}")
