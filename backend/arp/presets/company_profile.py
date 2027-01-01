"""What a company does, its people, its segments and the core figures (specs company-page slice 5 and nine-fact-schemas), read in one run
from its annual report. The segment fields are those of `sch_segment_revenue`, the core is that of the green schema."""

from __future__ import annotations

from arp.presets.green_core import core_fields
from arp.presets.segment_revenue import build_segment_revenue_schema
from arp.schemas.company_profile_fields import DESCRIPTION, EMPLOYEES, SCHEMA_ID
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDefinition
from arp.schemas.datapoints import FieldDataType as T

_FIELDS = [
    FieldDefinition(
        field_id=DESCRIPTION, name="Business description", data_type=T.STRING, required=False,
        description="What the company does: its main products or services, who buys them and how it is organised.",
        extraction_instructions=(
            "Write two to four plain sentences in English: the main products or services, the customers or markets, and the "
            "business segments. Use only what the report says about the whole group. No advertising words, no figures that "
            "change every year, no outlook. Quote the sentence of the report that says it best."),
        seed_keywords=["business model", "our business", "general", "overview of the group", "products and services", "company profile", "principal activities"]),
    FieldDefinition(
        field_id=EMPLOYEES, name="Employees", data_type=T.NUMBER, required=False, check_config=CheckConfig(non_negative=True),
        description="Employees of the whole group at the end of the financial year, as a number of people.",
        extraction_instructions=(
            "The headcount of the whole group at the end of the financial year. If the report gives only full-time equivalents or a "
            "yearly average, take that. Never a single country, segment or the parent company alone. Give the number of people, "
            "not thousands."),
        seed_keywords=["employees", "headcount", "number of employees", "workforce", "full-time equivalents", "human capital"]),
]


def _as_printed(field_id: str, name: str, definition: str, not_to_use: str, *, en: list[str], de: list[str], fr: list[str]) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=name, description=definition, data_type=T.STRING, extraction_instructions=f"{definition} Do not use: {not_to_use}",
        seed_keywords=[*en, *de, *fr], required=False, group="Company profile")


_PRINTED = [
    _as_printed("cp_products", "Products and services", "The main products and services the report names for the company, as printed.",
                "Your own summary.", en=["products and services", "product portfolio", "our offering"], de=["Produkte und Dienstleistungen", "Produktportfolio"],
                fr=["produits et services", "gamme de produits"]),
    _as_printed("cp_customers", "Customers", "Who buys them, as the report says.",
                "Customers of one segment only, when the report describes the group.", en=["our customers", "customer base", "end markets"],
                de=["Kunden", "Kundengruppen", "Absatzmärkte"], fr=["nos clients", "clientèle", "marchés finaux"]),
    _as_printed("cp_structure", "Structure", "How the report says the company is organised, such as its divisions.",
                "Board and committees.", en=["organisational structure", "divisions", "business units"], de=["Konzernstruktur", "Geschäftsbereiche", "Organisation"],
                fr=["structure du groupe", "organisation du groupe", "divisions opérationnelles"]),
]


def build_company_profile_schema() -> DataPointSchema:
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Company profile",
        description="What the company does, its employees, its revenue by segment and its total, green and Taxonomy-aligned revenue, CapEx and OpEx.",
        fields=[*_FIELDS, *_PRINTED, *build_segment_revenue_schema().fields, *core_fields()])
