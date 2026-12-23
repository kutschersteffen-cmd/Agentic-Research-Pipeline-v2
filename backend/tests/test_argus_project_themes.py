"""The project Themes (spec argus-project-screens, slice 5): a theme Theme Lab sent waits, is taken with its schema or
dropped, and what its pages read."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ProjectSetup, Source, ThemeRating
from arp.domains.argus.projects.runs import refresh_or_run
from arp.domains.argus.projects.themes import receive_theme, schemas_read_by_themselves
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.datapoints import DataPointSchema, SchemaRef
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from tests.test_argus_project_setup import NOW, _document, _key
from tests.test_argus_projects_api import PROJECTS, _company, client, run_store, settings  # noqa: F401 - fixtures

THEMES = f"{PROJECTS}/themes"


@pytest.fixture
def send(settings):
    """Sends a version of a theme with its released schema: one revenue share per theme, one more field in version 2."""
    def _send(taxonomy: str, version: int, ratings: dict[str, str]) -> str:
        registry = SchemaRegistry(settings.postgres_dsn)
        names = ["revenue_pct"] + (["capacity"] if version > 1 else [])
        schema = registry.save(DataPointSchema.model_validate({"schema_id": f"sch_{taxonomy}_v{version}", "name": taxonomy, "fields": [
            {"field_id": f"{taxonomy}_{n}", "name": n, "unit": "%", "description": "d", "data_type": "number", "extraction_instructions": "Look",
             "version": version} for n in names]}))
        registry.release(schema.schema_id, schema.version, "ben")
        receive_theme("themes", Source(
            kind="theme", id=f"{taxonomy}:{version}", label=f"{taxonomy.title()} v{version}", company_ids=list(ratings), sent_at=NOW.isoformat(),
            ratings=[ThemeRating(company_id=c, rating=r, rated_at=NOW.isoformat()) for c, r in ratings.items()],
            schema_ref=SchemaRef(schema_id=schema.schema_id, version=schema.version)), "ben")
        return f"{taxonomy}:{version}"
    return _send


def _take(client, theme_id: str) -> dict:
    answer = client.post(f"{THEMES}/themes/{theme_id}/take")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _views(client) -> dict[str, dict]:
    return {t["id"]: t for t in client.get(f"{THEMES}/themes").json()["themes"]}


def test_a_sent_theme_waits_until_it_is_taken(client, send):  # AC-66, AC-67
    a, b = _company("Alpha"), _company("Beta")
    _document(a)
    theme = send("grid", 1, {a: "High", b: "Low"})
    before = client.get(THEMES).json()
    assert (before["universe"], before["schema_ref"], before["addons"]) == ([], None, [])
    view = _views(client)[theme]
    assert (view["name"], view["version"], view["taken"], view["schema_fields"]) == ("Grid", 1, False, ["revenue_pct"])
    assert [(c["name"], c["rating"], c["has_report"]) for c in view["companies"]] == [("Alpha", "High", True), ("Beta", "Low", False)]
    assert client.post(f"{THEMES}/setup/preview", json={"sources": before["setup"]["sources"]}).json()["companies"] == 0
    after = _take(client, theme)
    assert (after["universe"], after["setup"]["themes_taken"], after["source_schema_ref"]["schema_id"]) == ([a, b], [theme], "sch_grid_v1")
    assert _views(client)[theme]["taken"]


def test_a_new_version_replaces_the_old_one_with_its_add_on(client, send):  # AC-68
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    _take(client, send("hydrogen", 1, {c: "High"}))  # the first theme's schema is the main one
    _take(client, send("grid", 1, {a: "High", b: "Low"}))
    share = "themes__a1__grid_revenue_pct"
    assert client.put(f"{THEMES}/setup", json={"revenue_share_fields": {"grid": share}}).status_code == 200
    second = send("grid", 2, {a: "Medium"})
    waiting = client.get(THEMES).json()
    assert (waiting["universe"], waiting["setup"]["themes_taken"]) == ([c, a, b], ["hydrogen:1", "grid:1"])
    project = _take(client, second)
    assert (project["universe"], project["setup"]["themes_taken"]) == ([c, a], ["hydrogen:1", second])
    assert [(x["addon_id"], x["source_schema_ref"]["schema_id"]) for x in project["addons"]] == [("a2", "sch_grid_v2")]
    assert project["setup"]["revenue_share_fields"] == {"grid": "themes__a2__grid_revenue_pct"}  # the same field of the new schema
    views = _views(client)
    assert views[second]["revenue_share"] == {"field_id": "themes__a2__grid_revenue_pct", "name": "revenue_pct", "unit": "%", "addon_id": "a2"}
    assert views["hydrogen:1"]["revenue_share"] is None  # a share of revenue from grid equipment says nothing about hydrogen


def test_a_version_can_be_left_and_nobody_decides_twice(client, send):  # AC-98
    a = _company("Alpha")
    _take(client, send("grid", 1, {a: "High"}))
    second = send("grid", 2, {a: "Low"})
    project = client.post(f"{THEMES}/themes/{second}/drop").json()
    assert ([s["id"] for s in project["setup"]["sources"]], project["addons"], project["universe"]) == (["grid:1"], [], [a])
    for action in ("take", "drop"):
        gone, taken = (client.post(f"{THEMES}/themes/{t}/{action}") for t in (second, "grid:1"))
        assert (gone.status_code, taken.status_code, taken.json()["detail"]) == (404, 409, "This theme is taken already.")
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u_vic", name="Vic", role="viewer")
    assert client.post(f"{THEMES}/themes/grid:1/take").status_code == 403


def test_a_setup_page_opened_before_the_take_leaves_the_theme_taken(client, send):  # AC-99
    a = _company("Alpha")
    theme = send("grid", 1, {a: "High"})
    opened = client.get(THEMES).json()["setup"]["sources"]
    _take(client, theme)
    saved = client.put(f"{THEMES}/setup", json={"sources": opened}).json()
    assert (saved["setup"]["themes_taken"], saved["universe"]) == ([theme], [a])


def test_a_theme_counts_the_open_values_and_runs_of_its_own_schema(client, send, run_store):
    a = _company("Alpha")
    first, second = send("hydrogen", 1, {a: "High"}), send("grid", 1, {a: "Low"})
    _take(client, first)
    _take(client, second)
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction", status="completed", company_count=1, completed_count=1,
                                        created_at=NOW.isoformat(), params={"project_id": "themes", "project_addon": "a1"}))
    run_store.save_companies("r1", [CompanyRef(company_id=_key(a), entity_id=a, name="Alpha")])
    field = {"field_id": "themes__a1__grid_revenue_pct", "field_name": "Share", "value": 31, "value_state": "found", "unit": "%",
             "period_end": "2025-12-31", "route": "review", "confidence": 0.5}
    run_store.append_result("r1", {"company_id": _key(a), "name": "Alpha", "issuer_key": a, "fields": [field]})
    run_store.append_review_item("r1", {"item_key": f"{a}:{field['field_id']}:2025-12-31", "company_id": _key(a), "name": "Alpha", "field_id": field["field_id"], "field": field})
    views = _views(client)
    assert [(v["companies"][0]["open"], v["last_run_at"] is not None) for v in (views[first], views[second])] == [(0, False), (1, True)]


def test_a_new_version_of_the_theme_with_the_main_schema(client, send, run_store):
    """Its schema becomes an add-on: the chosen field moves there, and until then nothing of the main schema counts for it."""
    a = _company("Alpha")
    _take(client, send("grid", 1, {a: "High"}))
    client.put(f"{THEMES}/setup", json={"revenue_share_fields": {"grid": "themes__grid_revenue_pct"}})
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction", status="completed", company_count=1, completed_count=1,
                                        created_at=NOW.isoformat(), params={"project_id": "themes"}))
    run_store.save_companies("r1", [CompanyRef(company_id=_key(a), entity_id=a, name="Alpha")])
    second = send("grid", 2, {a: "Low"})
    views = _views(client)
    assert [views[t]["last_run_at"] is not None for t in ("grid:1", second)] == [True, False]
    assert _take(client, second)["setup"]["revenue_share_fields"] == {"grid": "themes__a1__grid_revenue_pct"}


def _planned(client, addon: str = "") -> list[str]:
    return [c["company_id"] for c in client.get(f"{THEMES}/run-plan", params={"addon": addon}).json()["scopes"]["all"]["companies"]]


def test_a_run_reads_the_companies_of_its_own_theme(client, send):
    a, b, own = _company("Alpha"), _company("Beta"), _company("Own")
    for c in (a, b, own):
        _document(c)
    _take(client, send("hydrogen", 1, {a: "High"}))
    _take(client, send("grid", 1, {b: "High"}))
    sources = client.get(THEMES).json()["setup"]["sources"]
    client.put(f"{THEMES}/setup", json={"sources": [*sources, {"kind": "companies", "label": "Own list", "company_ids": [own]}]})
    assert (_planned(client), _planned(client, "a1")) == ([a, own], [b, own])  # a company of no theme is read with every schema


@pytest.fixture
def general(settings) -> dict:
    """A released schema that belongs to no theme."""
    registry = SchemaRegistry(settings.postgres_dsn)
    schema = registry.save(DataPointSchema.model_validate({"schema_id": "sch_general", "name": "General", "fields": [
        {"field_id": "general_capex", "name": "capex", "description": "d", "data_type": "number", "extraction_instructions": "Look", "version": 1}]}))
    registry.release(schema.schema_id, schema.version, "ben")
    return {"schema_id": schema.schema_id, "version": schema.version}


def test_an_add_on_of_no_theme_reads_the_whole_project(client, send, general):
    a, b = _company("Alpha"), _company("Beta")
    for c in (a, b):
        _document(c)
    _take(client, send("hydrogen", 1, {a: "High"}))
    _take(client, send("grid", 1, {b: "High"}))
    assert client.post(f"{THEMES}/addons", json={"label": "CapEx", "from": general}).status_code < 300
    assert (_planned(client), _planned(client, "a1"), _planned(client, "a2")) == ([a], [b], [a, b])


def test_a_main_schema_copied_by_hand_reads_the_whole_project(client, send, general):
    a, own = _company("Alpha"), _company("Own")
    for c in (a, own):
        _document(c)
    copied = client.post(f"{THEMES}/schema", json={"from": general})
    assert copied.status_code < 300, copied.text
    client.put(f"{THEMES}/setup", json={"sources": [{"kind": "companies", "label": "Own list", "company_ids": [own]}]})
    _take(client, send("grid", 1, {a: "High"}))
    assert (sorted(_planned(client)), sorted(_planned(client, "a1"))) == (sorted([a, own]), sorted([a, own]))


def test_the_worker_reads_the_new_version_of_a_theme(client, send, settings, run_store):
    a = _company("Alpha")
    _document(a)
    _take(client, send("grid", 1, {a: "High"}))
    client.put(f"{THEMES}/setup", json={"auto_run": True})
    asked: list[str] = []

    def start(req) -> str:
        asked.append(req.schema_ref.schema_id)
        return "r1"

    refresh_or_run(store.get_project("themes"), settings, run_store, start)
    _take(client, send("grid", 2, {a: "High"}))
    refresh_or_run(store.get_project("themes"), settings, run_store, start)
    assert asked == ["themes__sch_grid_v1", "themes__a1__sch_grid_v2"]


def test_the_chosen_field_moves_back_with_the_first_version(client, send):
    a = _company("Alpha")
    _take(client, send("grid", 1, {a: "High"}))
    client.put(f"{THEMES}/setup", json={"revenue_share_fields": {"grid": "themes__grid_revenue_pct"}})
    for version, field in ((2, "themes__a1__grid_revenue_pct"), (1, "themes__grid_revenue_pct")):
        assert _take(client, send("grid", version, {a: "High"}))["setup"]["revenue_share_fields"] == {"grid": field}


def test_every_theme_has_its_own_revenue_share(client, send):
    a = _company("Alpha")
    _take(client, send("hydrogen", 1, {a: "High"}))
    _take(client, send("grid", 1, {a: "High"}))
    fields = {"hydrogen": "themes__hydrogen_revenue_pct", "grid": "themes__a1__grid_revenue_pct"}
    client.put(f"{THEMES}/setup", json={"revenue_share_fields": fields})
    assert {t: v["revenue_share"]["field_id"] for t, v in _views(client).items()} == {f"{t}:1": f for t, f in fields.items()}
    sources = [s for s in client.get(THEMES).json()["setup"]["sources"] if s["id"] != "grid:1"]
    left = client.put(f"{THEMES}/setup", json={"sources": sources}).json()  # the choice leaves with its theme
    assert left["setup"]["revenue_share_fields"] == {"hydrogen": fields["hydrogen"]}


def test_the_worker_leaves_the_schema_of_a_removed_theme(client, send, settings):
    a, b = _company("Alpha"), _company("Beta")
    made = TaxonomyStore(settings.postgres_dsn).create("Hydrogen", ThemeDefinition(name="Hydrogen", description="d"), DerivationMethod.LLM_DRAFT)
    _take(client, send(made.taxonomy_id, 1, {a: "High"}))
    _take(client, send("grid", 1, {b: "High"}))
    assert schemas_read_by_themselves(store.get_project("themes")) == [None, "a1"]
    sources = [s for s in client.get(THEMES).json()["setup"]["sources"] if s["id"] != f"{made.taxonomy_id}:1"]
    client.put(f"{THEMES}/setup", json={"sources": sources})
    assert schemas_read_by_themselves(store.get_project("themes")) == ["a1"]
    client.put(f"{THEMES}/setup", json={"sources": [{"kind": "companies", "label": "Own list", "company_ids": [a]}]})
    assert schemas_read_by_themselves(store.get_project("themes")) == [None]  # without any theme the main schema reads the project


def test_a_theme_never_shows_the_revenue_share_of_another(client, send):
    a = _company("Alpha")
    _take(client, send("hydrogen", 1, {a: "High"}))
    _take(client, send("grid", 1, {a: "High"}))
    client.delete(f"{THEMES}/addons/a1")  # the theme stays taken without its schema
    share = "themes__hydrogen_revenue_pct"
    client.put(f"{THEMES}/setup", json={"revenue_share_fields": {"hydrogen": share, "grid": share}})
    assert [bool(_views(client)[t]["revenue_share"]) for t in ("hydrogen:1", "grid:1")] == [True, False]


def test_a_field_chosen_before_every_theme_had_its_own_stays(client, send, settings):
    a = _company("Alpha")
    grid = TaxonomyStore(settings.postgres_dsn).create("Grid", ThemeDefinition(name="Grid", description="d"), DerivationMethod.LLM_DRAFT).taxonomy_id
    _take(client, send("hydrogen", 1, {a: "High"}))
    _take(client, send(grid, 1, {a: "High"}))
    share = f"themes__a1__{grid}_revenue_pct"

    def as_stored_before(setup: ProjectSetup) -> ProjectSetup:
        old = setup.model_dump(exclude={"revenue_share_fields"}) | {"revenue_share_field": share}
        return ProjectSetup.model_validate(old)

    store.update_project("themes", "ben", setup=as_stored_before)
    views = _views(client)
    assert (views["hydrogen:1"]["revenue_share"], views[f"{grid}:1"]["revenue_share"]["field_id"]) == (None, share)
    sources = [s for s in client.get(THEMES).json()["setup"]["sources"] if s["id"] != f"{grid}:1"]
    client.put(f"{THEMES}/setup", json={"sources": sources})
    assert _views(client)["hydrogen:1"]["revenue_share"] is None  # also once the theme it was made for is gone
