"""Argus projects extras, slice 7 (spec argus-projects-extras): add-on schemas, flows on them, results and the CSV export."""

# ruff: noqa: F401, F811 - the fixtures are imported from the slice 1 tests
from __future__ import annotations

import uuid

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.db.companies import universe_key
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.argus.projects import addons as project_addons
from arp.domains.argus.projects.results import ProjectResults, ResultCell, ResultField, ResultRow
from arp.schemas.common import CompanyRef, RunManifest
from tests.test_argus_projects_api import (
    PROJECTS,
    _company,
    _copy,
    _source,
    _started,
    client,
    run_store,
    settings,
)

SRC = {"schema_id": "sch_src", "version": 1}


def _add(client, label="Allocation", project="esg", source=SRC):
    return client.post(f"{PROJECTS}/{project}/addons", json={"label": label, "from": source})


def _ready(client, settings, project="esg"):
    _copy(client, _source(settings), project)


def test_a_project_starts_without_add_ons(client):  # AC-1
    assert client.get(f"{PROJECTS}/esg").json()["addons"] == []


def test_an_add_on_is_a_released_copy_and_does_not_raise_rev(client, settings):  # AC-2, AC-34
    _ready(client, settings)
    rev = client.get(f"{PROJECTS}/esg").json()["rev"]
    r = _add(client)
    assert r.status_code == 200, r.text
    [entry] = r.json()["addons"]
    assert (entry["addon_id"], entry["label"], entry["schema_ref"]) == ("a1", "Allocation", {"schema_id": "esg__a1__sch_src", "version": 1})
    assert entry["source_schema_ref"] == SRC and r.json()["rev"] == rev
    copy = SchemaRegistry(settings.postgres_dsn).get("esg__a1__sch_src", 1)
    assert copy.release_flag and [f.field_id for f in copy.fields] == ["esg__a1__f1", "esg__a1__f2"]
    assert copy.fields[1].check_config.sum_of == ["esg__a1__f1"] and copy.name == "ESG: Allocation"
    assert SchemaRegistry(settings.postgres_dsn).quality("esg__a1__f1", 1).first_audit_passed  # f1 passed in the source
    _copy(client, _source(settings, schema_id="sch_other"), "proxy-usa")
    p = _add(client, project="proxy-usa").json()
    assert {f.field_id[:15] for f in SchemaRegistry(settings.postgres_dsn).get(p["addons"][0]["schema_ref"]["schema_id"], 1).fields} == {"proxy_usa__a1__"}


def test_an_add_on_needs_a_main_schema_a_new_label_and_room(client, settings):  # AC-3, AC-35
    r = _add(client)
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")
    _ready(client, settings)
    assert _add(client, "").status_code == 422 and _add(client, "x" * 61).status_code == 422
    assert _add(client, "One").status_code == 200
    assert _add(client, "one").status_code == 422  # a label already used
    assert all(_add(client, label).status_code == 200 for label in ("Two", "Three", "Four", "Five"))
    r = _add(client, "Six")
    assert (r.status_code, r.json()["detail"]) == (409, "A project can have at most 5 add-on schemas.")
    assert [a["addon_id"] for a in client.get(f"{PROJECTS}/esg").json()["addons"]] == ["a1", "a2", "a3", "a4", "a5"]


def test_the_source_rules_of_the_main_copy_apply(client, settings):  # AC-2
    _ready(client, settings)
    draft = _source(settings, released=False, schema_id="sch_draft")
    r = _add(client, source={"schema_id": draft.schema_id, "version": 1})
    assert (r.status_code, r.json()["detail"]) == (422, "Release this version first.")
    assert _add(client, source={"schema_id": "missing", "version": 1}).status_code == 422
    assert client.get(f"{PROJECTS}/esg").json()["addons"] == []


def test_the_add_on_rules_save_makes_a_new_version_of_that_schema_only(client, settings):  # AC-4
    _ready(client, settings)
    _add(client)
    before = client.get(f"{PROJECTS}/esg").json()
    body = {"fields": {"esg__a1__f1": {"check_config": {"max_value": 80}}}}
    r = client.put(f"{PROJECTS}/esg/addons/a1/rules", json=body)
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["addons"][0]["schema_ref"]["version"] == 2
    assert (after["schema_ref"], after["rev"]) == (before["schema_ref"], before["rev"])
    saved = SchemaRegistry(settings.postgres_dsn).get("esg__a1__sch_src", 2)
    assert saved.release_flag and saved.fields[0].check_config.max_value == 80
    again = client.put(f"{PROJECTS}/esg/addons/a1/rules", json=body).json()  # nothing changes: no new version
    assert again["addons"][0]["schema_ref"]["version"] == 2


def test_an_unknown_add_on_is_404_for_save_and_delete(client, settings):  # AC-5
    _ready(client, settings)
    _add(client)
    assert client.put(f"{PROJECTS}/esg/addons/a9/rules", json={"fields": {}}).status_code == 404
    assert client.delete(f"{PROJECTS}/esg/addons/a9").status_code == 404


def test_a_removed_add_on_is_hidden_keeps_its_schema_and_its_number(client, settings):  # AC-6, AC-33
    _ready(client, settings)
    _add(client)
    client.put(f"{PROJECTS}/esg/addons/a1/rules", json={"fields": {"esg__a1__f1": {"check_config": {"max_value": 80}}}})
    rev = client.get(f"{PROJECTS}/esg").json()["rev"]
    r = client.delete(f"{PROJECTS}/esg/addons/a1")
    assert (r.status_code, r.json()["addons"], r.json()["rev"]) == (200, [], rev)
    assert client.get(f"{PROJECTS}/esg/addons/a1").status_code in (404, 405)
    assert SchemaRegistry(settings.postgres_dsn).get("esg__a1__sch_src", 2).release_flag
    assert client.delete(f"{PROJECTS}/esg/addons/a1").status_code == 404 and client.put(f"{PROJECTS}/esg/addons/a1/rules", json={"fields": {}}).status_code == 404
    r = _add(client)
    [entry] = r.json()["addons"]
    assert (r.status_code, entry["addon_id"], entry["schema_ref"]) == (200, "a2", {"schema_id": "esg__a2__sch_src", "version": 1})
    assert len(client.get(f"{PROJECTS}/esg").json()["addons"]) == 1


def test_removed_add_ons_do_not_count_towards_the_limit(client, settings):
    _ready(client, settings)
    for label in ("One", "Two", "Three"):
        _add(client, label)
    client.delete(f"{PROJECTS}/esg/addons/a2")
    r = _add(client, "Four")
    assert r.status_code == 200 and [a["addon_id"] for a in r.json()["addons"]] == ["a1", "a3", "a4"]


def test_a_viewer_cannot_change_add_ons(client, settings):  # AC-7
    _ready(client, settings)
    _add(client)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert _add(client, "Two").status_code == 403
    assert client.put(f"{PROJECTS}/esg/addons/a1/rules", json={"fields": {}}).status_code == 403
    assert client.delete(f"{PROJECTS}/esg/addons/a1").status_code == 403
    assert len(client.get(f"{PROJECTS}/esg").json()["addons"]) == 1


def test_a_flow_on_an_add_on_uses_its_schema(client, settings):  # AC-8, AC-36
    _ready(client, settings)
    _add(client)
    client.patch(f"{PROJECTS}/esg", json={"universe": [_company("Alpha")]})
    flow = client.post(f"{PROJECTS}/esg/flows", json={"addon_id": "a1"}).json()
    assert flow["schema_choice"]["schema_id"] == "esg__a1__sch_src" and flow["schema_choice"]["version"] == 1
    assert (flow["project_addon"], flow["project_id"]) == ("a1", "esg")
    main = client.post(f"{PROJECTS}/esg/flows").json()
    assert (main["schema_choice"]["schema_id"], main["project_addon"]) == ("esg__sch_src", None)
    r = client.post(f"{PROJECTS}/esg/flows", json={"addon_id": "a9"})
    assert (r.status_code, r.json()["detail"]) == (422, "Unknown add-on.")


def test_start_records_the_add_on_in_the_run_params(client, settings, tmp_path, monkeypatch):  # AC-8
    params = _started(client, settings, tmp_path, monkeypatch, project=True, addon="a1")
    assert (params["project_id"], params["project_addon"]) == ("esg", "a1")


def test_start_without_an_add_on_leaves_the_key_out(client, settings, tmp_path, monkeypatch):  # AC-8
    assert "project_addon" not in _started(client, settings, tmp_path, monkeypatch, project=True)


def _store_values(client, settings, run_store, project_fields: dict[str, dict[str, object]], name_a="Alpha", name_b="Beta"):
    """Two universe companies; `project_fields` maps field_id -> {company index: value} stored in one run."""
    a, b = _company(name_a), _company(name_b)
    client.patch(f"{PROJECTS}/esg", json={"universe": [a, b]})
    with transaction() as session:
        keys = [universe_key(session, uuid.UUID(i)) for i in (a, b)]
    run_id = f"extraction_{uuid.uuid4().hex[:6]}"
    run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", company_count=1, created_at="2026-12-01T00:00:00Z", params={"project_id": "esg"}))
    run_store.save_companies(run_id, [CompanyRef(company_id=keys[0], name=name_a)])
    run_store.append_result(run_id, {"company_id": keys[0], "name": name_a, "issuer_key": "ik0", "fields": [
        {"field_id": fid, "field_name": fid, "value": by_company[0], "confidence": 0.9, "value_state": "found", "unit": "t",
         "period_end": "2025-12-31", "route": "auto_accept"} for fid, by_company in project_fields.items()]})
    return a, b


def test_results_of_an_add_on_show_its_fields(client, settings, run_store):  # AC-10, AC-36
    _ready(client, settings)
    _add(client)
    _store_values(client, settings, run_store, {"esg__a1__f1": {0: 7}})
    body = client.get(f"{PROJECTS}/esg/results", params={"addon": "a1"}).json()
    assert [f["field_id"] for f in body["fields"]] == ["esg__a1__f1", "esg__a1__f2"]
    assert body["rows"][0]["values"]["esg__a1__f1"]["value"] == 7 and body["rows"][1]["values"] == {}
    assert [f["field_id"] for f in client.get(f"{PROJECTS}/esg/results").json()["fields"]] == ["esg__f1", "esg__f2"]
    assert client.get(f"{PROJECTS}/esg/results", params={"addon": "a9"}).status_code == 404
    assert client.get(f"{PROJECTS}/esg/results.csv", params={"addon": "a9"}).status_code == 404


def test_the_csv_has_a_comment_line_a_header_and_one_row_per_company(client, settings, run_store):  # AC-11
    _ready(client, settings)
    a, b = _store_values(client, settings, run_store, {"esg__f1": {0: 5}})
    r = client.get(f"{PROJECTS}/esg/results.csv")
    assert r.status_code == 200 and r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == 'attachment; filename="esg-results.csv"'
    lines = r.text.split("\r\n")
    assert lines[0] == "# project: ESG; schema: esg__sch_src v1; year: 2025"
    assert lines[1] == "company_id,company,F1,F1 unit,F2,F2 unit"
    assert lines[2:] == [f"{a},Alpha,5,t,,", f"{b},Beta,,,,", ""]


def test_the_add_on_csv_is_named_after_the_add_on(client, settings, run_store):  # AC-11
    _ready(client, settings)
    _add(client)
    r = client.get(f"{PROJECTS}/esg/results.csv", params={"addon": "a1"})
    assert r.headers["content-disposition"] == 'attachment; filename="esg-a1-results.csv"'
    assert r.text.split("\r\n")[0] == "# project: ESG; schema: esg__a1__sch_src v1; year: "


def test_the_csv_needs_a_schema(client):
    r = client.get(f"{PROJECTS}/esg/results.csv")
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")


def _csv(name: str, cells: dict[str, object], monkeypatch, unit: str | None = None) -> str:
    from arp.domains.argus.projects import results as project_results
    from arp.domains.argus.projects.model import Project
    from arp.schemas.datapoints import SchemaRef

    data = ProjectResults(
        year=2025, fields=[ResultField(field_id=k, name=k, unit=None) for k in cells],
        rows=[ResultRow(company_id="c1", name="Co", values={k: ResultCell(value=v, unit=unit, status="unreviewed", needs_review=False, schema_version=1) for k, v in cells.items()})])
    monkeypatch.setattr(project_results, "results", lambda *a, **k: data)
    project = Project(project_id="esg", name=name, schema_ref=SchemaRef(schema_id="s", version=3))
    return project_results.results_csv(project, None, None)


def test_a_text_that_starts_a_formula_gets_a_quote_and_lines_end_with_crlf(monkeypatch):  # AC-37
    text = _csv("ESG", {"f": "=1+1", "g": "-x", "h": "-12.5"}, monkeypatch)
    assert text.split("\r\n")[2] == "c1,Co,'=1+1,,'-x,,-12.5," and text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")


def test_a_comma_and_a_quote_in_a_cell_are_quoted_and_doubled(monkeypatch):  # AC-12
    assert _csv("ESG", {"f": 'a "b", c'}, monkeypatch).split("\r\n")[2] == 'c1,Co,"a ""b"", c",'


def test_a_value_is_followed_by_its_own_unit(monkeypatch):  # AC-11
    assert _csv("ESG", {"f": 11115.0}, monkeypatch, unit="€ million").split("\r\n")[1:3] == ["company_id,company,f,f unit", "c1,Co,11115.0,€ million"]


def test_line_breaks_in_the_project_name_become_a_space(monkeypatch):
    assert _csv("E\nSG\r\nx", {"f": 1}, monkeypatch).split("\r\n")[0] == "# project: E SG x; schema: s v3; year: 2025"


def test_the_add_on_number_never_repeats():
    assert project_addons._next_number([]) == 1
    assert project_addons._next_number([{"addon_id": "a1", "removed": True}, {"addon_id": "a2"}]) == 3


def test_an_empty_add_on_means_the_main_schema(client, settings):
    _ready(client, settings)
    client.patch(f"{PROJECTS}/esg", json={"universe": [_company("Alpha")]})
    assert [f["field_id"] for f in client.get(f"{PROJECTS}/esg/results", params={"addon": ""}).json()["fields"]] == ["esg__f1", "esg__f2"]
    r = client.get(f"{PROJECTS}/esg/results.csv", params={"addon": ""})
    assert r.status_code == 200 and r.headers["content-disposition"] == 'attachment; filename="esg-results.csv"'
    assert client.post(f"{PROJECTS}/esg/flows", json={"addon_id": ""}).json()["project_addon"] is None
