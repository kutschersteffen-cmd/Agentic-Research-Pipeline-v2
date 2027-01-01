"""Calculations, slice 2 (spec calculation-workbench): the tables, the API, the step and the values in Results, the matrix, CSV and data sets.
Project P is the spec's: companies Alpha, Beta and Gamma, an own schema, the values of the acceptance table."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.argus.calculations import step
from arp.schemas.datapoints import DataPointSchema
from tests.test_argus_project_setup import ESG, NOW, _run
from tests.test_argus_projects_api import PROJECTS, _company, _copy, client, run_store, settings  # noqa: F401 - fixtures

CALC = f"{ESG}/calculations"
W1 = "[Renewable energy] / [Total energy use] * 100"
W2 = "All energy = [Renewable energy] + [Fossil energy] + [Nuclear energy] + [Unverified grid power]\n[Renewable energy] / [All energy] * 100"
E = "([Target emissions] / value_in([Target emissions], [Base year]) - 1) * 100"
S = "shares([Segment revenue], [Industry], [Total revenue])"

NUMBERS = {  # name -> (unit, data type)
    "Renewable energy": ("MWh", "number"), "Fossil energy": ("MWh", "number"), "Nuclear energy": ("MWh", "number"),
    "Unverified grid power": ("MWh", "number"), "Total energy use": ("MWh", "number"), "Grid power": ("MWh", "number"),
    "Target emissions": ("t", "number"), "Base year": (None, "number"), "Total revenue": ("EUR", "currency_amount"),
    "Segment revenue": ("EUR", "currency_amount"), "Renewable share": ("%", "percentage"), "Emissions change": ("%", "percentage"),
    "Revenue by industry": (None, "string"),
}


def _fid(name: str) -> str:
    return "esg__" + name.lower().replace(" ", "_")


def _schema(settings) -> DataPointSchema:
    fields = [{"field_id": _fid(n).removeprefix("esg__"), "name": n, "unit": u, "data_type": t, "description": "d", "extraction_instructions": "Look"}
              for n, (u, t) in NUMBERS.items()]
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = registry.save(DataPointSchema.model_validate({"schema_id": "sch_calc", "name": "Calc", "fields": fields}))
    return registry.release(saved.schema_id, saved.version, "approver")


def _f(name: str, value, *, year: int = 2025, unit: str | None = "", basis: str | None = None, route: str = "auto_accept") -> dict:
    unit = NUMBERS[name][0] if unit == "" else unit
    return {"field_id": _fid(name), "field_name": name, "value": value, "value_state": "found", "unit": unit, "period_end": f"{year}-12-31",
            "route": route, "confidence": 0.9, **({"basis": basis} if basis else {})}


def _approve(run_store, run_id: str, company: str, field: dict) -> None:
    key = f"{company}:{field['field_id']}:{field['period_end']}"
    if field.get("basis"):
        key += "|" + field["basis"].replace(":", "|")
    run_store.append_decision_row(run_id, {
        "item_key": key, "decision": "approve", "reason_code": "confirmed", "reviewer": "Ana", "user_id": "u_ana", "role": "analyst", "step": "first",
        "snapshot_id": "s", "decided_at": NOW.isoformat()})


def _store(run_store, run_id: str, rows: dict[str, list[dict]], *, approve: bool = True, started=NOW) -> None:
    """A project run over the companies of `rows`; every value is approved unless `approve` is off."""
    _run(run_store, run_id, list(rows), rows, started=started)
    if approve:
        for company, fields in rows.items():
            for f in fields:
                _approve(run_store, run_id, company, f)


class P:
    """The project of the spec, with its three companies and values."""

    def __init__(self, client, settings, run_store):
        self.client, self.settings, self.run_store = client, settings, run_store
        self.a, self.b, self.g = _company("Alpha"), _company("Beta"), _company("Gamma")
        client.patch(ESG, json={"universe": [self.a, self.b, self.g]})
        source = _schema(settings)
        assert _copy(client, source).status_code == 200
        _store(run_store, "r1", {
            self.a: [_f("Renewable energy", 2_073_773), _f("Fossil energy", 2_622_126), _f("Nuclear energy", 8_044), _f("Unverified grid power", 17_270),
                     _f("Renewable share", 43.9)],
            self.b: [_f("Renewable energy", 1_260_860), _f("Total energy use", 5_263_457), _f("Total revenue", 17_628, unit="EUR million"),
                     *(_f("Segment revenue", v, unit="EUR million", basis=f"segment:{n}")
                       for n, v in {"Offshore": 1_083, "Onshore": 2_638, "Flexible": 1_185, "Phaseout": 754, "Trading": 11_965}.items())],
            self.g: [_f("Target emissions", 145_868_723, year=2005), _f("Target emissions", 45_935_629)]})

    def create(self, name: str) -> dict:
        r = self.client.post(CALC, json={"field_id": _fid(name)})
        assert r.status_code == 201, r.text
        return r.json()

    def release(self, name: str, *ways: str, group=None, scope=None) -> dict:
        made = self.create(name)
        return self.release_into(made, *ways, group=group, scope=scope)

    def release_into(self, made: dict, *ways: str, group=None, scope=None) -> dict:
        body = {"ways": list(ways), "scope": scope, "group": group}
        saved = self.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": made["rev"], "body": body})
        assert saved.status_code == 200, saved.text
        out = self.client.post(f"{CALC}/{made['calculation_id']}/release", json={"rev": saved.json()["rev"]})
        assert out.status_code == 200, out.text
        return out.json()

    def step(self) -> None:
        step.run(ESG.rsplit("/", 1)[1], self.settings)

    def results(self, addon: str = "") -> dict:
        return self.client.get(f"{ESG}/results").json()

    def cell(self, company: str, name: str, body: dict | None = None) -> dict | None:
        return (body or self.results())["rows"][[r["company_id"] for r in (body or self.results())["rows"]].index(company)]["values"].get(_fid(name))

    def try_(self, name: str, *ways: str, year: int = 2025, group=None) -> dict:
        made = self.client.get(CALC).json()["calculations"]
        calc = next((c for c in made if c["field_id"] == _fid(name)), None) or self.create(name)
        r = self.client.post(f"{CALC}/{calc['calculation_id']}/try", json={"body": {"ways": list(ways), "group": group}, "year": year})
        assert r.status_code == 200, r.text
        return {"errors": r.json()["errors"], "works_for": r.json()["works_for"], "rows": {x["company_id"]: x for x in r.json()["rows"]}}


@pytest.fixture
def p(client, settings, run_store):
    return P(client, settings, run_store)


def test_try_gives_every_company_its_result_without_storing(p):  # AC-1, AC-2, AC-3, AC-4
    one = p.try_("Renewable share", W1)
    assert one["rows"][p.b]["state"] == "calculated" and one["rows"][p.b]["value"] == pytest.approx(23.955, abs=1e-3)
    assert one["rows"][p.b]["worked"] == "1,260,860 ÷ 5,263,457 × 100 = 23.955" and one["rows"][p.b]["way"] == 1
    assert (one["rows"][p.a]["state"], one["rows"][p.a]["reason"], one["rows"][p.a]["value"]) == ("missing", "Missing: Total energy use", None)
    two = p.try_("Renewable share", W1, W2)
    assert two["works_for"] == [1, 1]
    assert (two["rows"][p.a]["way"], two["rows"][p.a]["printed"], two["rows"][p.a]["gap"]) == (2, 43.9, 0.02)
    assert two["rows"][p.a]["value"] == pytest.approx(43.9246, abs=1e-3) and two["rows"][p.b]["way"] == 1
    assert two["rows"][p.g]["reason"] == "Missing: Renewable energy, Total energy use"
    assert p.cell(p.b, "Renewable share") is None  # nothing stored, nothing shown


def test_the_messages_of_the_language_and_the_units_come_back_per_way(p):  # AC-7, AC-8
    r = p.try_("Renewable share", "", "[Renewable energy] > 1", "[Renewable energy]")
    assert [e and e["message"] for e in r["errors"]] == ["Write a formula.", "A calculation needs a number, not yes or no.", "The result is in MWh, not in %."]
    assert r["works_for"] == [0, 0, 0]


def test_an_amount_in_another_scale_is_converted(p):  # AC-9
    _store(p.run_store, "r2", {p.b: [_f("Total energy use", 5_263.457, unit="GWh")]}, started=NOW.replace(year=NOW.year + 1))
    assert p.try_("Renewable share", W1)["rows"][p.b]["value"] == pytest.approx(23.955, abs=1e-3)


def test_a_sum_of_segments_and_a_total_are_calculated(p):  # AC-11c
    r = p.try_("Renewable share", "total([Segment revenue]) / [Total revenue] * 100")
    assert r["rows"][p.b]["value"] == pytest.approx(99.983, abs=1e-3)


def test_a_group_list_asks_for_every_part(p):  # AC-12
    group = {"name": "Industry", "choices": ["Energy trading", "Power generation"]}
    row = p.try_("Revenue by industry", S, group=group)["rows"][p.b]
    assert (row["state"], row["reason"], row["value"]) == ("check", "5 parts have no Industry.", "Not assigned 100.0 %")


def test_scope_zero_and_negative_inputs(p):  # AC-16, AC-17, AC-18
    _store(p.run_store, "r3", {p.b: [_f("Total energy use", 0)]}, approve=True, started=NOW.replace(year=NOW.year + 1))
    assert p.try_("Renewable share", W1)["rows"][p.b]["reason"] == "Division by zero."


def _rows(company: str | None = None) -> list[tuple]:
    with transaction() as s:
        return [tuple(r) for r in s.execute(text(
            "SELECT company_id, year, state, replaced_at IS NOT NULL FROM calculation_results ORDER BY result_id"))
            if company is None or r[0] == company]


def test_a_released_calculation_fills_the_gap_after_the_step(p):  # AC-20, AC-21, AC-22
    p.release("Renewable share", W1, W2)
    assert p.cell(p.b, "Renewable share") is None  # the step has not run yet
    p.step()
    beta = p.cell(p.b, "Renewable share")
    assert (beta["status"], beta["unit"], beta["calculation"]["version"]) == ("calculated", "%", 1)
    assert beta["value"] == pytest.approx(23.955, abs=1e-3)
    assert p.cell(p.a, "Renewable share")["value"] == 43.9 and p.cell(p.a, "Renewable share")["status"] == "approved"  # a printed value wins
    _store(p.run_store, "r2", {p.b: [_f("Renewable share", 24)]}, started=NOW.replace(year=NOW.year + 1))
    shown = p.cell(p.b, "Renewable share")
    assert (shown["value"], shown["status"]) == (24, "approved")
    p.step()
    row = next(r for r in p.client.get(f"{CALC}/{p.client.get(CALC).json()['calculations'][0]['calculation_id']}/results").json()["rows"] if r["company_id"] == p.b)
    assert (row["printed"], row["gap"]) == (24, -0.05)


def test_a_value_nobody_decided_makes_the_result_wait(p):  # AC-19, AC-19b
    _store(p.run_store, "r2", {p.a: [_f("Total energy use", 4_000_000, route="review")]}, approve=False, started=NOW.replace(year=NOW.year + 1))
    p.release("Renewable share", W1)
    p.step()
    calc = p.client.get(CALC).json()["calculations"][0]
    stored = next(r for r in p.client.get(f"{CALC}/{calc['calculation_id']}/results").json()["rows"] if r["company_id"] == p.a)
    assert (stored["state"], stored["reason"]) == ("waiting", "Waits for review of Total energy use")
    assert stored["value"] == pytest.approx(51.8443, abs=1e-3)
    assert p.cell(p.a, "Renewable share")["value"] == 43.9  # and a printed value would win anyway
    assert calc["counts"]["waiting"] == 1 and calc["counts"]["calculated"] == 1


def test_a_changed_input_takes_the_value_out_at_once(p):  # AC-23, AC-24
    p.release("Renewable share", W1)
    p.step()
    assert p.cell(p.b, "Renewable share")["value"] == pytest.approx(23.955, abs=1e-3)
    _store(p.run_store, "r2", {p.b: [_f("Total energy use", 5_000_000)]}, started=NOW.replace(year=NOW.year + 1))
    assert p.cell(p.b, "Renewable share") is None  # the worker has not run yet
    p.step()
    assert p.cell(p.b, "Renewable share")["value"] == pytest.approx(25.2172, abs=1e-4)
    assert [r for r in _rows(p.b) if r[1] == 2025] == [(p.b, 2025, "calculated", True), (p.b, 2025, "calculated", False)]


def test_an_input_that_an_earlier_way_lacked_is_watched_too(p):  # the review of slice 1: a result stops being current when one appears
    p.release("Renewable share", "[Renewable energy] / [Grid power] * 100", W1)  # Beta has no Grid power: way 2 gives the result
    p.step()
    assert p.cell(p.b, "Renewable share")["calculation"]["version"] == 1
    _store(p.run_store, "r2", {p.b: [_f("Grid power", 2_000_000)]}, started=NOW.replace(year=NOW.year + 1))
    assert p.cell(p.b, "Renewable share") is None  # way 1 would give the result now
    p.step()
    assert p.cell(p.b, "Renewable share")["value"] == pytest.approx(63.0430, abs=1e-3)


def test_the_step_writes_nothing_when_nothing_changed(p):  # AC-25
    p.release("Renewable share", W1)
    p.step()
    before = _rows()
    assert p.client.post(f"{CALC}/run").status_code == 202 and p.client.post(f"{CALC}/run").json() == {"queued": False}
    p.step()
    assert _rows() == before


def test_a_draft_is_not_released_until_a_person_releases_it(p):  # AC-31, AC-32, AC-33, AC-34
    made = p.release("Renewable share", W1)
    assert (made["released"]["ways"], made["draft"]) == ([W1], None)
    saved = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": made["rev"], "body": {"ways": [W2]}}).json()
    assert saved["released"]["ways"] == [W1] and saved["draft"]["ways"] == [W2] and saved["rev"] == made["rev"] + 1
    stale = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": made["rev"], "body": {"ways": [W2]}})
    assert (stale.status_code, stale.json()["detail"]) == (409, "Someone else changed this calculation. Load it again.")
    again = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": saved["rev"], "body": {"ways": ["[Total enrgy]"]}})
    assert again.status_code == 200
    bad = p.client.post(f"{CALC}/{made['calculation_id']}/release", json={"rev": again.json()["rev"]})
    assert (bad.status_code, bad.json()["detail"]) == (422, "No field “Total enrgy” in this schema.")
    kept = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": again.json()["rev"], "body": {"ways": [W2]}}).json()
    done = p.client.post(f"{CALC}/{made['calculation_id']}/release", json={"rev": kept["rev"]}).json()
    assert [(v["version"], v["body"]["ways"]) for v in done["versions"]] == [(1, [W1]), (2, [W2])] and done["draft"] is None
    assert p.client.get(CALC).json()["calculations"][0]["released_version"] == 2
    assert p.client.post(f"{CALC}/{made['calculation_id']}/release", json={"rev": done["rev"]}).json()["detail"] == "There is no draft to release."
    second = p.client.post(CALC, json={"field_id": _fid("Renewable share")})
    assert (second.status_code, second.json()["detail"]) == (409, "Renewable share already has a calculation.")


def test_a_removed_calculation_ends_its_results(p):  # AC-36
    made = p.release("Renewable share", W1)
    p.step()
    assert p.client.delete(f"{CALC}/{made['calculation_id']}").status_code == 204
    assert p.cell(p.b, "Renewable share") is None
    assert p.client.post(CALC, json={"field_id": _fid("Renewable share")}).status_code == 201


def test_another_project_does_not_see_the_calculation(p):  # AC-38
    p.release("Renewable share", W1)
    p.step()
    step.run("themes", p.settings)  # a project without calculations
    assert p.client.get("/api/argus/projects/themes/results").json()["rows"] == []


def test_the_csv_matrix_and_data_set_carry_the_calculated_value(p):  # AC-28, AC-29, AC-30, AC-82
    plain = p.client.get(f"{ESG}/results.csv").text
    made = p.release("Renewable share", W1)
    p.step()
    csv = p.client.get(f"{ESG}/results.csv").text
    assert csv != plain and "23.95" in csv and ",%" in csv
    table = p.client.get(f"{ESG}/matrix").json()
    beta = next(c for c in table["cells"] if c["company_id"] == p.b and c["field_id"] == _fid("Renewable share"))
    assert (beta["status"], beta["run_id"], beta["item_key"], beta["calculation"]["version"]) == ("calculated", None, None, 1)
    assert all(c["calculation"] is None for c in table["cells"] if c is not beta)
    made_set = p.client.post(f"{ESG}/datasets", json={"year": 2025}).json()
    value = next(v for v in made_set["values"] if v["company_id"] == p.b and v["field_id"] == _fid("Renewable share"))
    assert (value["status"], value["run_id"], value["calculation"]["version"]) == ("calculated", None, 1)
    assert [i["field_id"] for i in value["calculation"]["inputs"]] == [_fid("Renewable energy"), _fid("Total energy use")]
    assert all(v["calculation"] is None for v in made_set["values"] if v is not value)
    lines = p.client.get(f"{ESG}/datasets/{made_set['version']}.csv").text.splitlines()
    assert lines[0].endswith(",calculation") and next(line for line in lines if "Renewable share" in line and "23.95" in line).endswith(",version 1")
    p.release_into(made, W2)
    p.step()
    assert p.client.get(f"{ESG}/datasets/{made_set['version']}").json()["values"] == made_set["values"]  # a data set never changes


def test_a_run_that_ends_and_a_decision_queue_the_step(p):  # AC-26, AC-20
    from arp.job_runtime.job_manager import JobManager
    p.release("Renewable share", W1)
    with transaction() as s:
        s.execute(text("DELETE FROM jobs"))
    JobManager(p.run_store).finish_run("r1")
    with transaction() as s:
        queued = [tuple(r) for r in s.execute(text("SELECT kind, params->>'project_id', status FROM jobs"))]
    assert queued == [("project_calculations", "esg", "queued")]
    assert step.queue("esg", p.settings) is False  # one waits already


def test_a_failing_hook_never_fails_the_run_or_the_decision(p, monkeypatch):  # AC-84
    from arp.job_runtime.job_manager import JobManager
    from arp.platform import hooks

    def broken(*args):
        raise RuntimeError("no")

    monkeypatch.setattr(hooks, "_calculation_trigger", broken)
    assert JobManager(p.run_store).finish_run("r1").status == "completed"


def test_a_viewer_reads_and_cannot_write(p):  # AC-37
    from arp.api.auth import Principal, current_user
    from arp.api.main import app

    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert p.client.get(CALC).status_code == 200
    assert p.client.post(CALC, json={"field_id": _fid("Renewable share")}).status_code == 403


def test_a_renamed_field_changes_the_text_and_not_the_result(p):  # AC-35
    from arp.domains.argus.projects import store as projects
    made = p.release("Renewable share", W1)
    p.step()
    registry = SchemaRegistry(p.settings.postgres_dsn)
    ref = projects.get_project("esg").schema_ref
    schema = registry.get(ref.schema_id, ref.version)
    renamed = schema.model_copy(update={"fields": [f.model_copy(update={"name": "Energy used", "version": 2}) if f.name == "Total energy use" else f for f in schema.fields]})
    saved = registry.release(*(lambda s: (s.schema_id, s.version))(registry.save(renamed)), "approver")
    from arp.schemas.datapoints import SchemaRef
    projects.update_project("esg", "test", schema_ref=SchemaRef(schema_id=saved.schema_id, version=saved.version))
    assert p.client.get(f"{CALC}/{made['calculation_id']}").json()["released"]["ways"] == ["[Renewable energy] / [Energy used] * 100"]
    assert p.cell(p.b, "Renewable share")["value"] == pytest.approx(23.955, abs=1e-3)


def test_a_field_the_schema_lost_refuses_every_result(p):
    from arp.domains.argus.projects import store as projects
    from arp.schemas.datapoints import SchemaRef
    made = p.release("Renewable share", W1)
    registry = SchemaRegistry(p.settings.postgres_dsn)
    ref = projects.get_project("esg").schema_ref
    schema = registry.get(ref.schema_id, ref.version)
    fewer = schema.model_copy(update={"fields": [f for f in schema.fields if f.name != "Total energy use"]})
    saved = registry.release(*(lambda s: (s.schema_id, s.version))(registry.save(fewer)), "approver")
    projects.update_project("esg", "test", schema_ref=SchemaRef(schema_id=saved.schema_id, version=saved.version))
    p.step()
    rows = p.client.get(f"{CALC}/{made['calculation_id']}/results", params={"year": 2025}).json()["rows"]
    assert {(r["state"], r["reason"]) for r in rows} == {("refused", "Total energy use is no longer in the schema.")}
    assert p.client.get(f"{CALC}/{made['calculation_id']}").json()["released"]["ways"] == [W1]


def test_the_standard_report_shows_the_calculated_value(p):  # AC-29c
    from datetime import date

    from arp.api.report_inputs import project_report_content
    from arp.argus.flows import FlowStore
    p.release("Renewable share", W1)
    p.step()
    flows = FlowStore(p.settings.postgres_dsn, p.settings.runs_dir / "_flows")
    content = str(project_report_content("esg", None, None, p.run_store, flows, date(2026, 12, 29)))
    assert "calculated" in content


def test_a_calculation_made_for_a_field_that_is_already_calculated_or_no_number_is_refused(p):
    assert p.client.post(CALC, json={"field_id": "esg__nothing"}).status_code == 422
    assert p.client.post(CALC, json={"field_id": _fid("Renewable share"), "addon_id": "a1"}).status_code == 422


def test_the_step_makes_no_model_call_and_a_data_set_hands_over_no_calculated_value(p):  # AC-27, AC-29b
    p.release("Renewable share", W1)
    p.step()
    with transaction() as s:
        assert s.execute(text("SELECT count(*) FROM model_calls")).scalar_one() == 0
    made = p.client.post(f"{ESG}/datasets", json={"year": 2025}).json()
    calculated = [v for v in made["values"] if v["calculation"] is not None]
    assert len(calculated) == 1 and made["data_hub"] == {"state_name": "New state"}
    [load] = p.client.get("/api/data-hub/state").json()["new"]["loads"]
    assert load["rows"] == len(made["values"]) - len(calculated)


def test_the_step_is_asked_for_after_the_decision_is_committed_and_once_per_bulk_call(p, monkeypatch):  # AC-20, review of PR 1304
    from arp.api.auth import Principal
    from arp.platform import hooks
    from arp.review import decide as review
    from arp.schemas.review import BulkAcceptRequest, BulkItem, ItemDecisionRequest

    asked = []
    monkeypatch.setattr(hooks, "_calculation_trigger", lambda store, run_id, settings: asked.append(store.is_locked_here(run_id)))
    monkeypatch.setattr(review, "_decide_locked", lambda *a, **k: {"state": "final", "second_reasons": []})
    monkeypatch.setattr(review, "_bulk_refusal", lambda *a, **k: None)
    who = Principal(user_id="u", name="U", role="analyst")
    review.decide(p.run_store, "r1", "k", ItemDecisionRequest(decision="approve", reason_code="confirmed", context_etag="e"), who, settings=p.settings, content_store=None)
    review.bulk_accept(p.run_store, BulkAcceptRequest(run_id="r1", items=[BulkItem(item_key=f"k{n}", context_etag="e") for n in range(5)]), who,
                       settings=p.settings, content_store=None)
    assert asked == [False, False]  # one ask for the decision, one for the five items, neither while the run is locked


def test_a_result_that_is_not_current_is_not_listed_or_counted(p):  # AC-23, answer of the spec thread
    made = p.release("Renewable share", W1)
    p.step()
    url = f"{CALC}/{made['calculation_id']}/results"
    assert p.client.get(CALC).json()["calculations"][0]["counts"]["calculated"] == 1
    assert [r["state"] for r in p.client.get(url).json()["rows"] if r["company_id"] == p.b] == ["calculated"]
    _store(p.run_store, "r2", {p.b: [_f("Total energy use", 5_000_000)]}, started=NOW.replace(year=NOW.year + 1))  # the worker has not run
    assert p.client.get(CALC).json()["calculations"][0]["counts"]["calculated"] == 0
    assert [r for r in p.client.get(url).json()["rows"] if r["company_id"] == p.b] == []
    p.step()
    assert [r["value"] for r in p.client.get(url).json()["rows"] if r["company_id"] == p.b] == [pytest.approx(25.2172, abs=1e-4)]


def test_a_data_set_never_pairs_a_value_with_inputs_of_another_step(p, monkeypatch):  # review of PR 1304, item 3
    from arp.domains.argus.calculations import store

    p.release("Renewable share", W1)
    p.step()
    real = store.calculated_rows
    monkeypatch.setattr(store, "calculated_rows", lambda *a: _then(p, real, *a))  # a step runs right after the stored value was read
    made = p.client.post(f"{ESG}/datasets", json={"year": 2025}).json()
    shown = [v for v in made["values"] if v["company_id"] == p.b and v["field_id"] == _fid("Renewable share")]
    assert [[i["value"] for i in v["calculation"]["inputs"]] for v in shown] in ([], [[1_260_860, 5_263_457]])  # never inputs that are not its own
    assert shown == []  # the input changed before the cells were read: the stored value is no longer current


def _then(p, real, *args):
    found = real(*args)
    _store(p.run_store, "r9", {p.b: [_f("Total energy use", 5_000_000)]}, started=NOW.replace(year=NOW.year + 2))
    p.step()
    return found


def test_a_way_with_an_error_keeps_its_number_and_a_group_list_has_its_own_names(p):  # review of PR 1304, items 4 and 5
    one = p.try_("Renewable share", "[Nope]", W1)
    assert one["works_for"] == [0, 1] and one["rows"][p.b]["way"] == 2
    made = p.create("Revenue by industry")
    for choices in (["A", "A"], ["A", "Not assigned"], ["Leave out", "A"], ["Not in a segment", "A"]):
        bad = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": made["rev"], "body": {"ways": [S], "group": {"name": "Industry", "choices": choices}}})
        assert bad.status_code == 422, choices


def test_a_run_that_ends_while_the_list_is_read_still_counts_as_running(p, monkeypatch):
    """Else the list has the old results and nothing running, and the screen stops asking."""
    from arp.domains.argus.calculations import store

    with transaction() as session:
        session.execute(text("INSERT INTO jobs (kind, params, status) VALUES (:k, CAST(:p AS jsonb), 'running')"), {"k": store.KIND, "p": f'{{"project_id": "{ESG.rsplit("/", 1)[-1]}"}}'})
    real = store.current_results

    def read_then_end(*args):
        found = list(args[0]) if args else []
        with transaction() as session:
            session.execute(text("UPDATE jobs SET status = 'done', finished_at = now() WHERE kind = :k"), {"k": store.KIND})
        return real(found)

    monkeypatch.setattr(store, "current_results", read_then_end)
    assert p.client.get(CALC).json()["running"] is True
