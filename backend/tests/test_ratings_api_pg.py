"""Rating builder, slice 1 (spec rating-builder): /api/ratings over Argus facts, on Postgres."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.fields import SchemaRegistry
from arp.db.postgres_models import ScorecardModel
from arp.db.session import transaction
from arp.domains.transition import ratings
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from tests.transition_alignment_helpers import publish, register_documents

ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst")
APPROVER = Principal(user_id="approver1", name="approver1", role="approver")
VIEWER = Principal(user_id="viewer1", name="viewer1", role="viewer")
QUOTE = "we aim for 50 %"

YES_NO = {"type": "yes_no"}
F_PCT_BANDS = {"type": "scale", "bands": [{"op": ">=", "value": 50, "score": 3}, {"op": ">=", "value": 30, "score": 2},
                                           {"op": ">", "value": 0, "score": 1}]}


def metric(field_id: str, rule: dict, weight: float = 1, **extra) -> dict:
    return {"id": field_id, "weight": weight, "rule": rule, **extra}


def definition(*metrics: dict, **extra) -> dict:
    """One group G1 of weight 100 holding `metrics`."""
    return {"groups": [{"id": "G1", "weight": 100, "normalisation": "pct_of_max", "indicators": list(metrics)}], **extra}


def base(**extra) -> dict:
    """The spec's base rating: `f_pct` (scale) and `f_bool` (yes/no), both reweighted when missing."""
    return definition(metric("f_pct", F_PCT_BANDS, missing_policy="reweight"),
                      metric("f_bool", YES_NO, missing_policy="reweight"), **extra)


def body(defn: dict, name: str = "ESG") -> dict:
    return {"name": name, "definition": defn}


@pytest.fixture
def api(pg):
    """`as_(principal)` signs in as that user, with the router-level role check (`authorize`) switched back on."""
    client = TestClient(app)
    app.dependency_overrides.pop(authorize, None)

    def as_(principal: Principal) -> TestClient:
        app.dependency_overrides[current_user] = lambda: principal
        return client

    client.as_ = as_
    yield client
    app.dependency_overrides.pop(current_user, None)


def _fields(pg) -> None:
    def field(field_id, data_type, **kw):
        return FieldDefinition(field_id=field_id, name=field_id.upper(), description=field_id, data_type=data_type,
                               extraction_instructions="-", **kw)

    registry = SchemaRegistry(pg)
    fields = [field("f_pct", "percentage", unit="%"), field("f_bool", "boolean"), field("f_str", "string"),
              field("f_none", "number"), field("f_num", "number"), field("coverage_pct", "number"),
              field("f_enum", "enum", allowed_values=["low", "high"]),
              field("f_yn", "enum", allowed_values=["yes", "no", "not_disclosed"])]
    fields += [field(f"f_{x}", "boolean") for x in "abcd"]
    saved = registry.save(DataPointSchema(schema_id="sch_ratings_test", name="Ratings test", fields=fields))
    registry.release(saved.schema_id, saved.version)


@pytest.fixture
def facts(pg, run_store):
    """`put(company, field, value, quote=None)` approves a fact; companies are created on first use."""
    _fields(pg)
    register_documents(pg, "P2")
    ids: dict[str, object] = {}

    def put(company: str, field_id: str, value, quote: str | None = None) -> None:
        if company not in ids:
            with transaction(pg) as s:
                ids[company] = resolve(s, [(m.IdScheme.UNIVERSE, company.lower())], name=f"Co {company}",
                                       allow_create=True).company_id
        publish(pg, run_store, [(ids[company], field_id, None, value, None, "P2", 47, quote)])

    return put


@pytest.fixture
def base_facts(facts):
    """X: f_pct 50, f_bool true (cited); Y: f_pct 31 only."""
    facts("X", "f_pct", 50, QUOTE)
    facts("X", "f_bool", True)
    facts("Y", "f_pct", 31)
    return facts


def preview(api, defn: dict) -> dict[str, dict]:
    res = api.as_(ANALYST).post("/api/ratings/preview", json={"definition": defn})
    assert res.status_code == 200, res.text
    return {c["company"]: c for c in res.json()["companies"]}


def test_fields_offer_only_counted_metric_types(api, facts):  # AC-1, AC-2
    for company in "XYZ":
        facts(company, "f_pct", 10)
    facts("X", "f_bool", True)
    facts("X", "f_str", "text")
    facts("X", "f_enum", "low")
    listed = {f["field_id"]: f for f in api.get("/api/ratings/fields").json()}
    assert listed["f_pct"]["companies_with_value"] == 3
    assert listed["f_pct"]["suggested_rule"] == {"type": "scale", "bands": []}
    assert (listed["f_bool"]["companies_with_value"], listed["f_bool"]["suggested_rule"]) == (1, YES_NO)
    assert listed["f_enum"]["suggested_rule"] == {"type": "enum", "map": {"low": 0, "high": 0}}
    assert "f_str" not in listed and "f_none" not in listed


def _format_1(pg) -> str:
    """A rating of the old format stored as one ratified version: a group `G1` with one yes/no metric."""
    with transaction(pg) as s:
        s.add(ScorecardModel(
            scorecard_id="rt_old", version=1, project_id=ratings.RATINGS, name="Old", status="ratified",
            groups_jsonb=[{"id": "G1", "weight": 100, "normalisation": "pct_of_max"}],
            indicator_rules_jsonb={"G1": [{"id": "f_bool", "weight": 1, "missing_policy": "reweight", "rule": YES_NO}]},
            conditional_functions_jsonb={}, rating_scale_jsonb="7_band"))
    return "rt_old"


def test_a_rating_of_the_old_format_is_gone_from_results_but_still_readable(api, base_facts, pg):  # AC-28, AC-28b
    rid = _format_1(pg)
    res = api.as_(ANALYST).get(f"/api/ratings/{rid}/versions/1/results")
    assert (res.status_code, res.json()["detail"]) == (410, "This version uses the old format; open the newest version.")
    assert api.get(f"/api/ratings/{rid}").json()["versions"][0]["definition"]["groups"][0]["id"] == "G1"
    assert api.get("/api/ratings/by-company/co%20x").status_code == 200
    assert rid not in [r["rating_id"] for r in api.get("/api/ratings/by-company/x").json()]
    assert api.as_(ANALYST).post(f"/api/ratings/{rid}/versions").status_code == 410  # a copy of the old format


def test_a_definition_with_groups_is_a_422(api, base_facts):  # AC-28c
    groups = {"groups": [{"id": "G1", "weight": 100, "indicators": [{"id": "f_bool", "rule": YES_NO}]}]}
    assert api.as_(ANALYST).post("/api/ratings/preview", json={"definition": groups}).status_code == 422
    assert api.as_(ANALYST).post("/api/ratings", json=body(groups)).status_code == 422


def test_no_ratings_path_hands_off(api):  # AC-23b
    assert not [path for path in api.get("/openapi.json").json()["paths"] if path.startswith("/api/ratings") and "handoff" in path]



RECORDED = {"Co X": (100, "AAA"), "Co Y": (66, "A")}  # the results of this rating before slice 4


def _format_2() -> dict:
    metrics = [{"field_id": "f_pct", "weight": 50, "missing_policy": "reweight", "rule": F_PCT_BANDS},
               {"field_id": "f_bool", "weight": 50, "missing_policy": "reweight", "rule": YES_NO}]
    return {"pillars": [{"id": "P1", "name": "P1", "weight": 100, "themes": [{"id": "T1", "name": "T1", "weight": 100, "metrics": metrics}]}],
            "rating_scale": "7_band"}


def test_a_ratified_format_2_rating_scores_as_recorded_before_slice_4(api, base_facts):  # AC-23
    rid = api.as_(ANALYST).post("/api/ratings", json=body(_format_2())).json()["scorecard_id"]
    assert api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/ratify").status_code == 200
    got = {c["company"]: (c["score"], c["letter"]) for c in api.get(f"/api/ratings/{rid}/versions/1/results").json()["companies"]}
    assert got == RECORDED


def test_a_version_of_the_old_format_cannot_be_ratified(api, base_facts, pg):
    rid = _format_1(pg)
    with transaction(pg) as s:
        s.add(ScorecardModel(scorecard_id=rid, version=2, project_id=ratings.RATINGS, name="Old", status="draft",
                             groups_jsonb=[{"id": "G1", "weight": 100, "normalisation": "pct_of_max"}], indicator_rules_jsonb={},
                             conditional_functions_jsonb={}, rating_scale_jsonb="7_band"))
    assert api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/2/ratify").status_code == 410
