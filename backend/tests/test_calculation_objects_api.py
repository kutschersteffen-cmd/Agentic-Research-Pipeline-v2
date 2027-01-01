"""Calculations, slice 6 (spec calculation-workbench, "Values per object"): the API, the step and Results for a project with object fields.
Project Q is the spec's: Alpha, Beta and Gamma, object types of their own, rows of objects."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.argus.flows import FlowStore
from arp.db.fields import SchemaRegistry
from arp.db.session import require_dsn
from arp.domains.argus.calculations import step
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.review import results_field_key
from tests.test_argus_project_setup import ESG, _run
from tests.test_argus_projects_api import _company, _copy, client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculations_api import CALC, _rows

NOW = datetime(2026, 12, 31, tzinfo=UTC)  # a value without a year of its own counts for the year before its run: 2025, as in the rows below
LATER = NOW + timedelta(days=1)
FIELD = {"description": "d", "extraction_instructions": "Look"}
TYPES = [{"type_id": t, "name": n, "description": "d", "search_queries": ["q"], "dated": dated}
         for t, n, dated in [("energy", "Energy use", True), ("emissions", "Emissions", True), ("target", "Climate target", False), ("taxonomy", "Taxonomy figure", True)]]
LEVEL = {"level": ["group", "segment"]}
OBJECT_FIELDS = [
    ("energy_total", "Energy total", "MWh", "energy", LEVEL), ("energy_renewable", "Energy renewable", "MWh", "energy", LEVEL),
    ("scope_2", "Scope 2", "t", "emissions", {**LEVEL, "s2": ["location", "market"]}),
    ("base_level", "Base level", "t", "target", {"net": ["gross", "net"]}), ("current_level", "Current level", "t", "target", {"net": ["gross", "net"]}),
    ("aligned_amount", "Aligned amount", "EUR", "taxonomy", {}), ("total_amount", "Total amount", "EUR", "taxonomy", {}),
]
PLAIN = [("green_share", "Green share", "%", "percentage"), ("target_change", "Target change", "%", "percentage"),
         ("aligned_share", "Aligned share", "%", "percentage"), ("scope_2_used", "Scope 2 used", "t", "number")]
G = "[Energy renewable] / [Energy total] * 100"
T = "([Current level] / [Base level] - 1) * 100"
X = "[Aligned amount] / [Total amount] * 100"


def fid(field: str) -> str:
    return f"esg__{field}"


def _schema(settings) -> DataPointSchema:
    fields = [{"field_id": i, "name": n, "unit": u, "data_type": "number", "object_type": t, "distinguish": d, **FIELD} for i, n, u, t, d in OBJECT_FIELDS]
    fields += [{"field_id": i, "name": n, "unit": u, "data_type": k, **FIELD} for i, n, u, k in PLAIN]
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = registry.save(DataPointSchema.model_validate({"schema_id": "sch_q", "name": "Q", "fields": fields, "object_types": TYPES}))
    return registry.release(saved.schema_id, saved.version, "approver")


def obj(field: str, value, name: str, *answers: str, slug: str | None = None, year: int | None = 2025, **more) -> dict:
    """A row of an object as a run stores it; a field of an undated type has no period."""
    spec = next(f for f in OBJECT_FIELDS if f[0] == field)
    slug = slug or name.lower().replace(" ", "-")
    return {"field_id": fid(field), "field_name": spec[1], "value": value, "value_state": "found", "unit": spec[2], "route": "auto_accept", "confidence": 0.9,
            "period_end": f"{year}-12-31" if year else None, "basis": ":".join(["object", spec[3], slug, *answers]), "object_type": spec[3],
            "object_name": name, **more}


def settle(run_store, run_id: str, *, skip=lambda f: False) -> None:
    for record in run_store.read_results(run_id):
        for f in record["fields"]:
            if not skip(f):
                run_store.append_decision_row(run_id, {
                    "item_key": results_field_key(record, f), "decision": "approve", "reason_code": "confirmed", "reviewer": "Ana", "user_id": "u_ana",
                    "role": "analyst", "step": "first", "snapshot_id": "s", "decided_at": NOW.isoformat()})


def store(run_store, run_id: str, rows: dict[str, list[dict]], *, started=NOW, approve=True) -> None:
    _run(run_store, run_id, list(rows), rows, started=started)
    if approve:
        settle(run_store, run_id)


class Q:
    def __init__(self, client, settings, run_store):
        self.client, self.settings, self.run_store = client, settings, run_store
        self.a, self.b, self.g = _company("Alpha"), _company("Beta"), _company("Gamma")
        client.patch(ESG, json={"universe": [self.a, self.b, self.g]})
        assert _copy(client, _schema(settings)).status_code == 200
        store(run_store, "r1", {
            self.a: [obj("energy_total", 400, "Alpha SE", "level=group"), obj("energy_renewable", 100, "Alpha SE", "level=group"),
                     obj("scope_2", 50, "Alpha SE", "level=group", "s2=location"), obj("scope_2", 20, "Alpha SE", "level=group", "s2=market"),
                     obj("energy_total", 300, "Power", "level=segment"), obj("energy_renewable", 90, "Power", "level=segment"),
                     obj("aligned_amount", 10, "Turnover"), obj("total_amount", 100, "Turnover"), obj("aligned_amount", 30, "CapEx"), obj("total_amount", 120, "CapEx")],
            self.b: [obj("base_level", 200, "Scope 1 and 2 target 2030", year=None), obj("current_level", 160, "Scope 1 and 2 target 2030", year=None),
                     obj("base_level", 1000, "Scope 3 target 2030", year=None), obj("current_level", 900, "Scope 3 target 2030", year=None)],
            self.g: [obj("base_level", 100, "A", year=None), obj("current_level", 50, "B", year=None)]})

    def create(self, name: str) -> dict:
        found = next((c for c in self.client.get(CALC).json()["calculations"] if c["name"] == name), None)
        if found:
            return self.client.get(f"{CALC}/{found['calculation_id']}").json()
        field = next(i for i, n, *_ in PLAIN if n == name)
        r = self.client.post(CALC, json={"field_id": fid(field)})
        assert r.status_code == 201, r.text
        return r.json()

    def body(self, *ways: str, **more) -> dict:
        return {"ways": list(ways), **more}

    def try_(self, name: str, *ways: str, year: int = 2025, **more):
        calc = self.create(name)
        return self.client.post(f"{CALC}/{calc['calculation_id']}/try", json={"body": self.body(*ways, **more), "year": year})

    def rows(self, name: str, *ways: str, year: int = 2025, **more) -> dict:
        r = self.try_(name, *ways, year=year, **more)
        assert r.status_code == 200, r.text
        return {x["company_id"]: x for x in r.json()["rows"]}

    def release(self, name: str, *ways: str, **more) -> dict:
        calc = self.create(name)
        saved = self.client.put(f"{CALC}/{calc['calculation_id']}/draft", json={"rev": calc["rev"], "body": self.body(*ways, **more)})
        assert saved.status_code == 200, saved.text
        out = self.client.post(f"{CALC}/{calc['calculation_id']}/release", json={"rev": saved.json()["rev"]})
        assert out.status_code == 200, out.text
        return out.json()

    def step(self) -> None:
        step.run(ESG.rsplit("/", 1)[1], self.settings)

    def stored(self, calc: dict, company: str, year: int = 2025) -> dict:
        rows = self.client.get(f"{CALC}/{calc['calculation_id']}/results", params={"year": year}).json()["rows"]
        return next(r for r in rows if r["company_id"] == company)


@pytest.fixture(autouse=True)
def one_person(client):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)


@pytest.fixture
def q(client, settings, run_store):
    return Q(client, settings, run_store)


def test_a_group_row_is_read_and_the_inputs_say_which_object(q):  # AC-90
    alpha = q.rows("Green share", G)[q.a]
    assert (alpha["state"], alpha["value"]) == ("calculated", 25)
    assert [(i["object"], i["answers"]) for i in alpha["inputs"]] == [("Alpha SE", {"level": "group"})] * 2
    assert alpha["objects"] == [{"type_id": "energy", "name": "Energy use", "options": ["Alpha SE"], "chosen": "Alpha SE"}]
    assert q.rows("Green share", G, figures={"level": "segment"})[q.a]["value"] == 30  # AC-91


def test_a_key_the_calculation_does_not_answer_is_refused_until_it_is(q):  # AC-92
    row = q.rows("Scope 2 used", "[Scope 2]")[q.a]
    assert (row["state"], row["reason"]) == ("refused", "Scope 2 has values for location and market. Choose one.")
    row = q.rows("Scope 2 used", "[Scope 2]", figures={"s2": "market"})[q.a]
    assert (row["state"], row["value"]) == ("calculated", 20)


def test_gross_is_assumed_and_the_object_can_be_named(q):  # AC-94, AC-95, AC-96, AC-97
    row = q.rows("Target change", T)
    assert row[q.b]["reason"] == "Several objects of Climate target: Scope 1 and 2 target 2030, Scope 3 target 2030. Choose one."
    assert row[q.b]["objects"][0]["options"] == ["Scope 1 and 2 target 2030", "Scope 3 target 2030"] and row[q.b]["objects"][0]["chosen"] is None
    assert (row[q.g]["state"], row[q.g]["reason"], row[q.g]["objects"][0]["chosen"]) == ("missing", "Missing: Current level", "A")
    named = q.rows("Target change", T, objects={"target": "Scope 1 and 2 target 2030"})[q.b]
    assert (named["state"], named["value"]) == ("calculated", pytest.approx(-20))
    assert [i["assumed"] for i in named["inputs"]] == [{"net": "gross"}] * 2 and [i["answers"] for i in named["inputs"]] == [{}, {}]
    assert q.rows("Aligned share", X)[q.a]["reason"] == "Several objects of Taxonomy figure: CapEx, Turnover. Choose one."
    assert q.rows("Aligned share", X, objects={"taxonomy": "CapEx"})[q.a]["value"] == 25


def test_a_field_with_one_value_per_object_has_no_calculation_of_its_own(q):  # AC-103
    r = q.client.post(CALC, json={"field_id": fid("energy_total")})
    assert (r.status_code, r.json()["detail"]) == (422, "Energy total has one value per object. Choose a field with one value per company.")


def test_total_and_shares_read_segments_only(q):  # AC-104
    errors = q.try_("Green share", "total([Energy total])").json()["errors"]
    assert errors[0]["message"] == "Energy total has values per object. total and shares read segments only."
    assert (errors[0]["start"], errors[0]["end"]) == (6, 20)


def test_an_unknown_figure_or_object_is_refused_and_nothing_is_stored(q):  # AC-105, AC-118
    assert q.try_("Green share", G, figures={"level": "planet"}).status_code == 422
    assert q.try_("Green share", G, figures={"per": "year"}).status_code == 422
    assert q.try_("Green share", G, objects={"planet": "X"}).status_code == 422
    calc = q.create("Green share")
    bad = q.client.put(f"{CALC}/{calc['calculation_id']}/draft", json={"rev": calc["rev"], "body": q.body(G, figures={"level": "planet"})})
    assert bad.status_code == 422
    assert q.client.get(f"{CALC}/{calc['calculation_id']}").json()["draft"] is None


def test_a_case_names_the_object_and_the_step_stores_it(q):  # AC-98, AC-116
    calc = q.release("Target change", T)
    q.step()
    assert q.stored(calc, q.b)["state"] == "refused"
    body = {"objects": {"target": "Scope 1 and 2 target 2030"}}
    made = q.client.post(f"{CALC}/{calc['calculation_id']}/cases", json={"company_id": q.b, "year": 2025, "body": body, "reason": "The target we mean"})
    assert made.status_code == 201, made.text
    assert made.json()["body"]["objects"] == body["objects"] and made.json()["result"]["value"] == pytest.approx(-20)
    assert q.client.post(f"{CALC}/{calc['calculation_id']}/cases/{made.json()['case_id']}/decision", json={"decision": "approve"}).status_code == 200
    q.step()
    row = q.stored(calc, q.b)
    assert (row["state"], row["value"], row["case_id"]) == ("calculated", pytest.approx(-20), made.json()["case_id"])
    store(q.run_store, "r2", {q.b: [obj("base_level", 200, "Scope 1 and 2 target 2030", year=None), obj("current_level", 160, "Scope 1 and 2 target 2030", year=None),
                                    obj("base_level", 1000, "Scope 3 target 2030", year=None), obj("current_level", 900, "Scope 3 target 2030", year=None)]},
          started=NOW - timedelta(days=365))
    q.step()
    assert (q.stored(calc, q.b, 2024)["state"], q.stored(calc, q.b, 2024)["value"]) == ("calculated", pytest.approx(-20))  # the case counts for the other year


def test_the_stored_values_of_a_company_say_which_object_each_is_of(q):  # what "Another stored value" offers
    calc = q.release("Green share", G)
    found = q.client.get(f"{CALC}/{calc['calculation_id']}/values", params={"company_id": q.a}).json()["fields"]
    total = next(f for f in found if f["field_id"] == fid("energy_total"))
    assert sorted((v["object"], v["value"], v["answers"].get("level")) for v in total["values"]) == [("Alpha SE", 400, "group"), ("Power", 300, "segment")]


def test_a_case_with_an_unknown_object_type_is_refused(q):
    calc = q.release("Target change", T)
    r = q.client.post(f"{CALC}/{calc['calculation_id']}/cases", json={"company_id": q.b, "year": 2025, "body": {"objects": {"planet": "X"}}, "reason": "x"})
    assert r.status_code == 422


def test_the_input_fields_count_the_companies_with_a_row_that_fits(q):  # AC-119
    calc = q.create("Green share")

    def one(body: dict) -> int:
        q.client.put(f"{CALC}/{calc['calculation_id']}/draft", json={"rev": calc["rev"], "body": body})
        got = q.client.get(f"{CALC}/{calc['calculation_id']}").json()
        return next(c for c in got["inputs"] if c["name"] == "Energy total")["companies_with_value"]

    store(q.run_store, "r2", {q.g: [obj("energy_total", 70, "Gamma plc", "level=group")]}, started=LATER)
    assert one(q.body(G)) == 2
    calc = q.create("Green share")
    assert one(q.body(G, figures={"level": "segment"})) == 1


def test_a_stored_result_without_objects_is_the_same_as_before(q):  # AC-109
    q.release("Green share", G)
    q.step()
    before = _rows()
    q.step()
    assert _rows() == before
    calc = q.create("Green share")
    stored = q.stored(calc, q.a)
    assert stored["inputs"][0]["object"] == "Alpha SE" and stored["objects"][0]["chosen"] == "Alpha SE"


def test_results_show_the_year_of_a_calculated_value_when_the_schema_has_none_of_its_own(q):  # AC-117, AC-106
    q.release("Green share", G)
    assert q.client.get(f"{ESG}/results").json()["year"] is None  # nothing calculated yet
    q.step()
    results = q.client.get(f"{ESG}/results").json()
    assert results["year"] == 2025
    alpha = next(r for r in results["rows"] if r["company_id"] == q.a)["values"][fid("green_share")]
    assert (alpha["value"], alpha["status"]) == (25, "calculated")
    from arp.domains.argus.projects import results as project_results
    from arp.domains.argus.projects import store as projects

    assert project_results.default_year(projects.get_project("esg"), q.run_store, FlowStore(require_dsn(q.settings), q.settings.runs_dir / "_flows")) == 2025  # the year the chat finds
    table = q.client.get(f"{ESG}/matrix").json()
    assert (table["default_year"], table["years"]) == (2025, [2025])
    assert any(c["company_id"] == q.a and c["field_id"] == fid("green_share") and c["value"] == 25 for c in table["cells"])


def test_a_correction_in_review_takes_the_value_out_until_the_step_has_run(q):  # AC-101
    q.release("Green share", G)
    q.step()
    store(q.run_store, "r2", {q.a: [obj("energy_total", 200, "Alpha SE", "level=group"), obj("energy_renewable", 100, "Alpha SE", "level=group")]}, started=LATER)
    results = q.client.get(f"{ESG}/results").json()
    assert fid("green_share") not in next(r for r in results["rows"] if r["company_id"] == q.a)["values"]
    q.step()
    assert next(r for r in q.client.get(f"{ESG}/results").json()["rows"] if r["company_id"] == q.a)["values"][fid("green_share")]["value"] == 50


def test_the_agent_suggests_a_case_with_its_object_and_explains_the_result(q):  # AC-120
    from arp.platform.agent.catalog import catalog
    from arp.runtime.container import wire

    wire()
    agent = Principal(user_id="agent", name="Agent", role="analyst")

    def call(name: str, **args):
        cap = next(c for c in catalog() if c.id == name)
        return cap.handler(cap.input_model.model_validate({"project_id": "esg", **args}), agent)

    calc = q.release("Target change", T)
    suggested = call("propose_calculation_case", calculation="Target change", company="Beta", year=2025, reason="The target we mean",
                     body={"objects": {"target": "Scope 1 and 2 target 2030"}})
    assert (suggested["state"], suggested["body"]["objects"]) == ("suggested", {"target": "Scope 1 and 2 target 2030"})
    taken = q.client.post(f"{CALC}/{calc['calculation_id']}/cases/{suggested['case_id']}/decision", json={"decision": "take"})
    assert taken.status_code == 200, taken.text
    assert q.client.post(f"{CALC}/{calc['calculation_id']}/cases/{suggested['case_id']}/decision", json={"decision": "approve"}).status_code == 200
    q.step()
    said = call("explain_calculation", calculation="Target change", company="Beta")
    assert (said["state"], said["value"]) == ("calculated", pytest.approx(-20))
    assert [i["object"] for i in said["inputs"]] == ["Scope 1 and 2 target 2030"] * 2 and said["objects"][0]["chosen"] == "Scope 1 and 2 target 2030"


def test_the_agent_proposes_a_formula_with_figures_and_objects(q):
    from arp.platform.agent.catalog import catalog
    from arp.runtime.container import wire

    wire()
    cap = next(c for c in catalog() if c.id == "propose_calculation")
    agent = Principal(user_id="agent", name="Agent", role="analyst")
    made = cap.handler(cap.input_model.model_validate({"project_id": "esg", "calculation": "Green share", "formula": G, "figures": {"level": "segment"}}), agent)
    assert made["suggestion"]["figures"] == {"level": "segment"} and "objects" not in made["suggestion"]
    bad = cap.input_model.model_validate({"project_id": "esg", "calculation": "Green share", "formula": G, "figures": {"level": "planet"}})
    with pytest.raises(Exception, match="planet"):
        cap.handler(bad, agent)


def test_a_value_in_a_card_names_the_object_it_is_of():
    from arp.domains.argus.calculations.chat import _of_object

    assert _of_object("300 MWh", "Power", {"level": "segment"}) == "300 MWh (Power, segment)"
    assert _of_object("300 MWh", None, {}) == "300 MWh"
