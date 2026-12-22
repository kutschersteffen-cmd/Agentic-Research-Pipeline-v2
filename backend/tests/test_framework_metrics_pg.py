"""One verdict engine, slice 1 (spec one-verdict-engine, AC-1 to AC-9, AC-36): a framework component scores its own
metrics with the rating engine. Fixture F is built through the API in a custom framework's own project."""

# ruff: noqa: F811 - the fixtures come from the ratings module and are used by name
from __future__ import annotations

import copy

import pytest

from arp.domains.transition.argus_values import argus_companies
from arp.domains.transition.framework_metrics import component_results
from arp.domains.transition.frameworks import default_scoring
from tests.test_ratings_api_pg import ANALYST, APPROVER, YES_NO, api, facts  # noqa: F401

FW = "/api/design-studio/frameworks"
X, Y, Z = "f1x-1", "f1y-1", "f1z-1"
GRADES = [{"grade": "A", "min": 75}, {"grade": "B", "min": 55}, {"grade": "C", "min": 0}]
ENUM_YES = {"type": "enum", "map": {"yes": 2, "no": 0}}
RANK_HIGHER = {"type": "rank", "better": "higher"}


def metric(field_id: str, rule: dict | None = None, weight: float = 1, **extra) -> dict:
    return {"field_id": field_id, "weight": weight, "rule": rule or YES_NO, **extra}


def scoring(*ambition: dict, levers: tuple[dict, ...] = ()) -> dict:
    """S: the default components and weights, grades A 75 / B 55 / C 0, no rules, metrics on Ambition (and Levers)."""
    base = default_scoring()
    components = [{**c, "metrics": list(ambition) if c["id"] == "ambition" else list(levers) if c["id"] == "levers" else []}
                  for c in base["components"]]
    return {"components": components, "rules": [], "grades": GRADES}


def call(api, user, method, url, body=None):
    return getattr(api.as_(user), method)(url, **({"json": body} if body is not None else {}))


def indicator(api, project: str, iid: str, data_type: str = "boolean") -> None:
    base = f"/api/transition-projects/{project}/indicators"
    assert call(api, ANALYST, "post", base, {"id": iid, "data_type": data_type, "question": f"Is {iid}?"}).status_code == 201
    assert call(api, APPROVER, "post", f"{base}/{iid}/ratify").status_code == 200


def fixture_f(api, *, n1: bool = False, refs: tuple[str, str, str] = (X, Y, Z)) -> dict:
    """A framework (live, default scoring) with ratified boolean indicators i1, i2 (and number n1) in its own project,
    and companies X (i1 true, i2 false), Y (true, true), Z (i1 true, i2 not set)."""
    made = call(api, ANALYST, "post", FW, {"name": "F1 verdict", "theme": {"source": "blank"}, "sectors": ["Steel"],
                                           "schema_id": "transition_plan_indicators"}).json()
    project, base = made["project_id"], f"{FW}/{made['framework_id']}/versions/1"
    for iid in ("i1", "i2"):
        indicator(api, project, iid)
    if n1:
        indicator(api, project, "n1", "number")
    x, y, z = refs
    values = {x: {"i1": True, "i2": False}, y: {"i1": True, "i2": True}, z: {"i1": True}}
    for ref, indicators in values.items():
        body = {"company": ref, "sector": "Steel", "region": "European Union", "indicators": indicators}
        if n1:
            body["indicators"]["n1"] = {x: 1, y: 2, z: 3}[ref]
        assert call(api, ANALYST, "put", f"/api/transition-projects/{project}/companies/{ref}/inputs", body).status_code == 200
    made["base"] = base
    return made


def put_scoring(api, fw: dict, scoring: dict):
    return call(api, ANALYST, "put", fw["base"], {"scoring": scoring})


def make_live(api, fw: dict, scoring: dict) -> None:
    assert put_scoring(api, fw, scoring).status_code == 200
    assert call(api, ANALYST, "post", fw["base"] + "/submit").status_code == 200
    assert call(api, APPROVER, "post", fw["base"] + "/ratify").status_code == 200


def tried(api, fw: dict, ref: str, scoring: dict):
    return call(api, ANALYST, "post", f"{FW}/{fw['framework_id']}/companies/{ref}/try", {"scoring": scoring})


def live_detail(api, fw: dict, ref: str) -> dict:
    res = call(api, ANALYST, "get", f"{FW}/{fw['framework_id']}/companies/{ref}")
    assert res.status_code == 200, res.text
    return res.json()


def components(detail: dict) -> dict:
    return {c["id"]: c["score"] for c in detail["components"]}


@pytest.fixture
def live_fw(api):
    fw = fixture_f(api)
    make_live(api, fw, default_scoring())  # a live framework to try on: no metrics
    return fw


def test_try_scores_a_component_by_its_metrics(api, live_fw):  # AC-1
    both = scoring(metric("i1"), metric("i2"))
    x, y = (tried(api, live_fw, ref, both).json() for ref in (X, Y))
    assert components(x) == {"ambition": 50.0, "levers": None, "resources": None, "governance": None, "delivery": None}
    assert (x["credibility"], x["grade"]) == (50.0, "C")
    assert (components(y)["ambition"], y["credibility"], y["grade"]) == (100.0, 100.0, "A")


def test_a_missing_metric_follows_its_policy(api, live_fw):  # AC-2
    assert tried(api, live_fw, Z, scoring(metric("i1"), metric("i2"))).json()["components"][0]["score"] == 100.0
    zero = scoring(metric("i1"), metric("i2", missing_policy="score_0"))
    assert tried(api, live_fw, Z, zero).json()["components"][0]["score"] == 50.0


def test_the_score_is_weighted_and_not_floored(api, live_fw):  # AC-3
    res = tried(api, live_fw, X, scoring(metric("i1", weight=2), metric("i2")))
    assert components(res.json())["ambition"] == 66.7


def test_a_metric_on_an_unknown_field_is_refused_on_save_and_on_try(api, live_fw):  # AC-4, AC-4b
    nope = scoring(metric("nope"))
    before = call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}?version=1").json()["scoring"]
    draft = call(api, ANALYST, "post", f"{FW}/{live_fw['framework_id']}/versions").json()
    saved = call(api, ANALYST, "put", f"{FW}/{live_fw['framework_id']}/versions/{draft['version']}", {"scoring": nope})
    assert (saved.status_code, saved.json()["detail"]) == (422, "Unknown field: nope.")
    assert call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}?version={draft['version']}").json()["scoring"] == before
    res = tried(api, live_fw, X, nope)
    assert (res.status_code, res.json()["detail"]) == (422, "Unknown field: nope.")


def test_a_field_may_be_used_once_in_the_framework(api, live_fw):  # AC-5
    res = tried(api, live_fw, X, scoring(metric("i1"), levers=(metric("i1"),)))
    assert (res.status_code, res.json()["detail"]) == (422, "field i1 is used more than once")


def test_rank_needs_a_number_field(api, live_fw):  # AC-6
    res = tried(api, live_fw, X, scoring(metric("i1", RANK_HIGHER)))
    assert (res.status_code, res.json()["detail"]) == (422, "field i1: rank needs a number field")


def test_rank_compares_all_companies_of_the_framework(api):  # AC-7b
    fw = fixture_f(api, n1=True)
    make_live(api, fw, default_scoring())
    ranked = scoring(metric("n1", RANK_HIGHER))
    assert [components(tried(api, fw, ref, ranked).json())["ambition"] for ref in (X, Y, Z)] == [0.0, 50.0, 100.0]


def test_a_metric_of_weight_zero_gives_no_score(api, live_fw):  # AC-7c
    res = tried(api, live_fw, X, scoring(metric("i1", weight=0)))
    assert components(res.json())["ambition"] is None


def test_an_argus_enum_field_keeps_its_text(api, facts, live_fw):  # AC-7
    facts("E", "f_yn", "yes")
    (ref,) = argus_companies(["f_yn"])
    project = live_fw["project_id"]
    body = {"company": "Co E", "sector": "Steel", "region": "European Union"}
    assert call(api, ANALYST, "put", f"/api/transition-projects/{project}/companies/{ref}/inputs", body).status_code == 200
    res = tried(api, live_fw, ref, scoring(metric("f_yn", ENUM_YES)))
    assert components(res.json())["ambition"] == 100.0


def test_a_company_with_only_a_non_preset_fact_is_not_a_member(api, facts):  # AC-7d
    climate = {"framework_id": "fw_climate_transition"}  # the framework whose members are all of its project's companies
    facts("E", "f_bool", True)
    (ref,) = argus_companies(["f_bool"])
    assert tried(api, climate, ref, scoring(metric("f_bool"))).status_code == 404
    listed = call(api, ANALYST, "get", f"{FW}/{climate['framework_id']}/company-refs").json()["refs"]
    assert ref not in listed


def test_a_component_without_metrics_reads_the_scorecard_group(api, live_fw):  # AC-8, AC-9
    project = live_fw["project_id"]
    groups = [{"id": gid, "name": gid, "weight": 50, "indicators": [
        {"id": i, "name": i, "weight": 1, "rule": {"type": "yes_no"}} for i in ("i1", "i2")]} for gid in ("ambition", "levers")]
    card = call(api, ANALYST, "post", f"/api/transition-projects/{project}/scorecards",
                {"name": "F1 card", "scorecard": {"groups": groups}}).json()
    assert call(api, APPROVER, "post", f"/api/transition-projects/{project}/scorecards/{card['id']}/versions/1/ratify").status_code == 200
    x = live_detail(api, live_fw, X)
    assert (components(x)["ambition"], components(x)["levers"], x["credibility"], x["grade"]) == (50.0, 50.0, 50.0, "C")
    y = live_detail(api, live_fw, Y)
    assert (components(y)["ambition"], y["credibility"], y["grade"]) == (100.0, 100.0, "A")
    mixed = tried(api, live_fw, Z, scoring(metric("i1")))  # Z: ambition from its metric (100), levers from the group (100)
    assert components(mixed.json())["ambition"] == 100.0
    only_i2 = tried(api, live_fw, X, scoring(metric("i2", weight=1)))  # X: ambition from i2 alone (0), levers still the group's
    assert (components(only_i2.json())["ambition"], components(only_i2.json())["levers"]) == (0.0, 50.0)


def test_a_save_drops_the_inputs_of_a_component(api, live_fw):  # AC-36
    draft = call(api, ANALYST, "post", f"{FW}/{live_fw['framework_id']}/versions").json()
    stored = copy.deepcopy(draft["scoring"])
    stored["components"][0]["inputs"] = ["x"]
    url = f"{FW}/{live_fw['framework_id']}/versions/{draft['version']}"
    got = call(api, ANALYST, "put", url, {"scoring": stored}).json()
    assert all("inputs" not in c for c in got["scoring"]["components"])
    again = call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}?version={draft['version']}").json()
    assert all("inputs" not in c for c in again["scoring"]["components"])


def test_component_results_skip_components_without_metrics():
    companies = {"a": {"indicators": {"i1": True}}, "b": {"indicators": {"i1": False}}}
    assert component_results(companies, scoring(metric("i1"))) == {
        "a": {"ambition": (100.0, {"i1": 1.0})}, "b": {"ambition": (0.0, {"i1": 0.0})}}
    assert component_results(companies, default_scoring()) == {"a": {}, "b": {}}
