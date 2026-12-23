"""Fields built from Reference Library indicators (spec schema-workbench-a, slice 2: AC-35 to AC-37)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.transition.reference_library import build_indicator_schema, get_reference_library
from arp.schemas.datapoints import DataPointSchema, FieldDataType

URL = "/api/design-studio/reference-library/schema-draft"


@pytest.fixture
def client(pg):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="a", role="analyst")
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(current_user, None)


def test_every_indicator_becomes_a_valid_field():  # AC-37
    indicators = get_reference_library().indicators
    fields = [build_indicator_schema("sch_x", "X", "x", [ind.key]).fields[0] for ind in indicators]
    assert len(fields) == 127
    assert [f.field_id for f in fields] == [f"x_{ind.key}" for ind in indicators]
    percentages = [f for f in fields if f.data_type == FieldDataType.PERCENTAGE]
    assert len(percentages) == 24 and {f.unit for f in percentages} == {"%"}
    assert {f.unit for f in fields} == {None, "%", "$/t", "%/yr"}
    assert all(f.allowed_values for f in fields if f.data_type == FieldDataType.ENUM)
    price = next(f for f in fields if f.field_id == "x_tcfd_mt_a_internal_carbon_price")
    assert (price.data_type, price.check_config.min_value, price.check_config.max_value) == (FieldDataType.NUMBER, 0, 250)


def test_the_endpoint_answers_a_schema_it_does_not_register(client):  # AC-35
    keys = ["tcfd_mt_a_internal_carbon_price", "tcfd_gov_a_board_oversight"]
    r = client.post(URL, json={"name": "X1", "indicator_keys": keys})
    assert r.status_code == 200
    schema = DataPointSchema.model_validate(r.json())
    assert (schema.schema_id, [f.field_id for f in schema.fields]) == ("sch_x1", [f"x1_{k}" for k in keys])
    oversight = schema.fields[1]
    indicator = next(i for i in get_reference_library().indicators if i.key == keys[1])
    assert (oversight.data_type, oversight.unit, oversight.description) == (FieldDataType.BOOLEAN, None, indicator.assessmentQuestion)
    assert oversight.extraction_instructions == f"{indicator.formula}\nWhere to look: {indicator.evidenceSources}\nWatch out: {indicator.edgeCases}"
    assert client.get("/api/extraction/schemas/sch_x1").status_code == 404


def test_a_name_that_starts_with_a_digit_gives_ids_that_start_with_a_letter(client):  # AC-35b
    schema = client.post(URL, json={"name": "2030 targets", "indicator_keys": ["tcfd_gov_a_board_oversight"]}).json()
    assert (schema["schema_id"], schema["fields"][0]["field_id"]) == ("sch_2030_targets", "f_2030_targets_tcfd_gov_a_board_oversight")


def test_what_cannot_be_built(client):  # AC-36, AC-47c
    r = client.post(URL, json={"name": "X", "indicator_keys": ["nope"]})
    assert (r.status_code, r.json()["detail"]) == (404, "Unknown indicator: nope.")
    keys = ["tcfd_gov_a_board_oversight"]
    assert client.post(URL, json={"name": " ", "indicator_keys": keys}).json()["detail"] == "Give the schema a name."
    client.post("/api/extraction/schemas", json=DataPointSchema(schema_id="sch_taken", name="Taken").model_dump(mode="json"))
    r = client.post(URL, json={"name": "Taken", "indicator_keys": keys})
    assert (r.status_code, r.json()["detail"]) == (409, "A schema with id sch_taken exists. Choose another name.")
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer")
    assert client.post(URL, json={"name": "X", "indicator_keys": keys}).status_code == 403
