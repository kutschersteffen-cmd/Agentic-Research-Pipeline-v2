"""Which schemas Argus Setup offers (spec nine-fact-schemas, AC-26)."""

from fastapi.testclient import TestClient

from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.presets.registry import PRESETS, SETUP_SCHEMAS
from arp.runtime.extraction_kinds import setup_group
from arp.schemas.datapoints import DataPointSchema, FieldDefinition


def _schema(schema_id: str) -> DataPointSchema:
    return DataPointSchema(schema_id=schema_id, name=schema_id, description="", fields=[
        FieldDefinition(field_id="x_a", name="A", data_type="string", description="", extraction_instructions="")])


def test_a_schema_is_standard_own_or_not_offered():
    def of_theme(schema_id):
        return schema_id == "sch_theme_v1"

    assert setup_group("sch_transition", of_theme) == "standard"
    assert setup_group("sch_my_own", of_theme) == "own"
    assert [setup_group(i, of_theme) for i in ("sch_sector_kpis", "sch_ballot_questions", "sch_theme_v1")] == [None, None, None]


def test_the_list_names_the_group_and_puts_the_standard_schemas_first(pg):
    registry = SchemaRegistry(pg)
    for schema in (_schema("sch_my_own"), _schema("esg__sch_my_own"), PRESETS["sch_sector_kpis"](), PRESETS["sch_company_profile"](), PRESETS["sch_green_lowcarbon"]()):
        registry.save(schema)
    rows = TestClient(app).get("/api/extraction/schemas").json()
    assert [(r["schema_id"], r["setup"]) for r in rows] == [
        ("sch_green_lowcarbon", "standard"), ("sch_company_profile", "standard"), ("sch_my_own", "own"), ("esg__sch_my_own", None), ("sch_sector_kpis", None)]
    assert len(SETUP_SCHEMAS) == len(set(SETUP_SCHEMAS)) == 9
