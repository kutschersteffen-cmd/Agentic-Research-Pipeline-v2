"""Calculations that give yes, no or a level (spec rule-core, slice 2). The fields and values are those of the spec's project P."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

from datetime import timedelta

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.domains.argus.calculations import step
from arp.schemas.datapoints import DataPointSchema
from tests.test_argus_project_setup import ESG, NOW
from tests.test_argus_projects_api import _company, _copy, client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculations_api import CALC, _fid, _store

FIELDS = {  # name -> (unit, data type)
    "Coal share": ("%", "percentage"), "Country": (None, "string"), "Plan approved": (None, "boolean"), "Report date": (None, "date"),
    "Electricity use": ("MWh", "number"), "Footprint": ("tCO2e", "number"), "Coal level": (None, "string"), "Coal class": (None, "enum"),
    "Over limit": (None, "boolean"),
}
L = 'if([Coal share] > 25, "high", if([Coal share] > 5, "medium", "low"))'


def _value(name: str, value) -> dict:
    return {"field_id": _fid(name), "field_name": name, "value": value, "value_state": "found", "unit": FIELDS[name][0], "period_end": "2025-12-31",
            "route": "auto_accept", "confidence": 0.9}


class Project:
    def __init__(self, client, settings, run_store):
        self.client, self.settings, self.run_store = client, settings, run_store
        self.a, self.b, self.g = _company("Alpha"), _company("Beta"), _company("Gamma")
        client.patch(ESG, json={"universe": [self.a, self.b, self.g]})
        registry = SchemaRegistry(settings.postgres_dsn)
        saved = registry.save(DataPointSchema.model_validate({"schema_id": "sch_kinds", "name": "Kinds", "fields": [
            {"field_id": _fid(n).removeprefix("esg__"), "name": n, "unit": unit, "data_type": kind, "description": "d", "extraction_instructions": "Look",
             **({"allowed_values": ["high", "medium", "low"]} if kind == "enum" else {})} for n, (unit, kind) in FIELDS.items()]}))
        assert _copy(client, registry.release(saved.schema_id, saved.version, "approver")).status_code == 200
        given = {self.a: {"Coal share": 30, "Country": "Germany", "Electricity use": 1000, "Plan approved": True},
                 self.b: {"Coal share": 3, "Country": "France", "Electricity use": 500, "Plan approved": False},
                 self.g: {"Country": "Peru", "Electricity use": 200}}
        _store(run_store, "r1", {c: [_value(n, v) for n, v in values.items()] for c, values in given.items()})

    def calculation(self, name: str) -> dict:
        r = self.client.post(CALC, json={"field_id": _fid(name)})
        assert r.status_code == 201, r.text
        return r.json()

    def try_(self, calc: dict, formula: str) -> dict:
        r = self.client.post(f"{CALC}/{calc['calculation_id']}/try", json={"body": {"ways": [formula]}, "year": 2025})
        assert r.status_code == 200, r.text
        error = r.json()["errors"][0]
        return {"error": error and error["message"], **{x["company_id"]: x for x in r.json()["rows"]}}

    def release(self, name: str, formula: str) -> str:
        made = self.calculation(name)
        at = f"{CALC}/{made['calculation_id']}"
        saved = self.client.put(f"{at}/draft", json={"rev": made["rev"], "body": {"ways": [formula]}})
        assert self.client.post(f"{at}/release", json={"rev": saved.json()["rev"]}).status_code == 200
        self.step()
        return at

    def step(self) -> None:
        step.run(ESG.rsplit("/", 1)[1], self.settings)

    def stored(self, at: str) -> dict:
        return {r["company_id"]: r for r in self.client.get(f"{at}/results").json()["rows"]}


@pytest.fixture
def p(client, settings, run_store):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)
    return Project(client, settings, run_store)


def _inputs(row: dict) -> list[str]:
    return [i["name"] for i in row["inputs"]]


def test_a_level_is_tried(p):  # AC-23, AC-24, AC-28
    calc = p.calculation("Coal level")
    got = p.try_(calc, L)
    assert [(got[c]["state"], got[c]["value"], got[c]["worked"], got[c]["unit"]) for c in (p.a, p.b)] == [
        ("calculated", "high", "high, because 30 > 25", None), ("calculated", "low", "low, because not 3 > 5", None)]
    assert (got[p.g]["state"], got[p.g]["reason"], got[p.g]["value"]) == ("missing", "Missing: Coal share", None)
    got = p.try_(calc, 'if([Plan approved] = yes, "a", if([Coal share] > 5, "b", "c"))')
    assert _inputs(got[p.a]) == ["Plan approved"] and _inputs(got[p.b]) == ["Plan approved", "Coal share"]


def test_a_yes_or_no_is_tried(p):  # AC-25, AC-28b
    calc = p.calculation("Over limit")
    got = p.try_(calc, "[Coal share] > 25")
    assert [(got[c]["value"], got[c]["worked"]) for c in (p.a, p.b)] == [(True, "30 > 25: yes"), (False, "3 > 25: no")]
    assert got[p.a]["value"] is True  # not 1
    assert p.try_(calc, '[Country] = "Germany"')[p.a]["worked"] == '"Germany" = "Germany": yes'
    assert p.try_(calc, 'at_least(2, [Plan approved] = yes, [Coal share] > 25, [Country] = "Peru")')[p.a]["worked"] == "2 of 3 hold, at least 2 needed: yes"


def test_the_result_must_fit_the_field(p):  # AC-26, AC-27
    level = p.calculation("Coal class")
    assert p.try_(level, L)[p.a]["value"] == "high"
    assert p.try_(level, L.replace('"high"', '"very high"'))["error"] == "“very high” is not a choice of Coal class."
    assert p.try_(p.calculation("Footprint"), "[Coal share] > 25")["error"] == "Footprint needs a number."
    assert p.try_(p.calculation("Over limit"), "[Coal share]")["error"] == "Over limit needs yes or no."
    assert p.try_(p.calculation("Coal level"), "[Coal share]")["error"] == "Coal level needs a text."
    day = p.client.post(CALC, json={"field_id": _fid("Report date")})
    assert (day.status_code, day.json()["detail"]) == (422, "Report date is a date, so it cannot be calculated.")


def test_a_choice_field_takes_only_its_choices(p):
    level = p.try_(p.calculation("Coal class"), 'if([Country] = "Germany", "HIGH", [Country])')
    assert (level[p.a]["state"], level[p.a]["value"]) == ("calculated", "high")
    assert (level[p.b]["state"], level[p.b]["value"], level[p.b]["reason"]) == ("refused", None, "“France” is not a choice of Coal class.")
    at = p.release("Over limit", '[Coal class] = "high"')
    assert _case(p, at, "Coal class", "very high", 422)["detail"] == "“very high” is not a choice of Coal class."
    assert _case(p, at, "Coal class", "high")["state"] == "proposed"


def test_a_stored_level_shows_in_results_matrix_and_csv(p):  # AC-29
    p.release("Coal level", L)
    p.release("Over limit", "[Coal share] > 25")
    rows = {r["company_id"]: r["values"] for r in p.client.get(f"{ESG}/results").json()["rows"]}
    assert [(rows[c][_fid("Coal level")]["value"], rows[c][_fid("Coal level")]["status"]) for c in (p.a, p.b)] == [("high", "calculated"), ("low", "calculated")]
    assert [rows[c][_fid("Over limit")]["value"] for c in (p.a, p.b)] == [True, False]
    csv = p.client.get(f"{ESG}/results.csv").text.splitlines()
    column = csv[1].split(",").index("Coal level")
    assert {line.split(",")[0]: line.split(",")[column] for line in csv[2:]} == {p.a: "high", p.b: "low", p.g: ""}
    cells = {(c["company_id"], c["field_id"]): c["value"] for c in p.client.get(f"{ESG}/matrix").json()["cells"]}
    assert cells[p.a, _fid("Coal level")] == "high" and cells[p.b, _fid("Over limit")] is False


def test_a_printed_level_wins_and_the_result_shows_both(p):  # AC-30
    at = p.release("Coal level", L)
    _store(p.run_store, "r2", {p.a: [_value("Coal level", "medium")]}, started=NOW + timedelta(hours=1))
    p.step()
    [alpha] = [r["values"][_fid("Coal level")] for r in p.client.get(f"{ESG}/results").json()["rows"] if r["company_id"] == p.a]
    assert (alpha["value"], alpha["status"]) == ("medium", "approved")
    made = p.stored(at)[p.a]
    assert (made["printed"], made["value"], made["gap"]) == ("medium", "high", None)


def _case(p, at: str, field: str, own, expect: int = 201) -> dict:
    body = {"values": {_fid(field): {"own": own, "source": "Annual report, page 9"}}}
    r = p.client.post(f"{at}/cases", json={"company_id": p.g, "year": 2025, "body": body, "reason": "Read by hand"})
    assert r.status_code == expect, r.text
    return r.json()


def test_an_own_value_has_the_kind_of_its_field(p):  # AC-31, AC-32
    at = p.release("Over limit", '[Plan approved] = yes and [Country] != "Chile" and [Report date] >= "2025-01-01" and [Coal share] > 1')
    for field, own, message in [
        ("Plan approved", 5, "Plan approved needs a yes or no."), ("Plan approved", 1, "Plan approved needs a yes or no."),
        ("Coal share", "5", "Coal share needs a number."), ("Coal share", True, "Coal share needs a number."),
        ("Country", 5, "Country needs a text."), ("Report date", "2025", "Report date needs a date."),
    ]:
        assert _case(p, at, field, own, 422)["detail"] == message
    _case(p, at, "Country", "x" * 301, 422)
    for field, own in (("Country", "Peru"), ("Report date", "2025-03-31"), ("Coal share", 5), ("Plan approved", False)):
        saved = _case(p, at, field, own)["body"]["values"][_fid(field)]["own"]
        assert saved == own and isinstance(saved, bool) is isinstance(own, bool)


def test_an_approved_own_yes_gives_the_result(p):  # AC-31
    at = p.release("Over limit", "[Plan approved] = yes")
    case = _case(p, at, "Plan approved", True)
    assert p.client.post(f"{at}/cases/{case['case_id']}/decision", json={"decision": "approve"}).status_code == 200
    p.step()
    gamma = p.stored(at)[p.g]
    assert (gamma["state"], gamma["value"], gamma["inputs"][0]["origin"]) == ("calculated", True, "own")
