"""What a company does and how many people it employs (spec company-page, slice 5), read from its annual report."""

from __future__ import annotations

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


def build_company_profile_schema() -> DataPointSchema:
    return DataPointSchema(schema_id=SCHEMA_ID, name="Company profile", description="What the company does and its number of employees.",
                           fields=_FIELDS)
