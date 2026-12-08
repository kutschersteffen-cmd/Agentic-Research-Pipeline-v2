"""theme-tracking slice 3: companies, roles and the company search, the API, the ledger content and the promotion into the
catalog (rows AC-19, AC-20, AC-28 to AC-42f, AC-48, AC-52, AC-53). Real Postgres; reuses the slice 1 fixtures."""

# ruff: noqa: F811 - the slice 1 fixtures are imported and then used as test arguments
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import authorize, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.cli.theme_catalog import theme_catalog_app
from arp.cli.theme_tracking import theme_tracking_app
from arp.config import Settings, get_settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.theme_tracking import NAMESPACE as TRACKING
from arp.emerging_themes import pipeline as pipeline_module
from arp.emerging_themes.pipeline import create_emerging_themes_run, execute_emerging_themes_run
from arp.emerging_themes.signal_store import SignalStore
from arp.research.taxonomy_sources.corpus_synthesis import _SynthesizedActivityDraft, _SynthesizedActivityDraftList
from arp.schemas.common import CompanyRef
from arp.schemas.emerging_themes import EmergingThemeCandidate, MentionCitation, MentionSourceType
from arp.standins import StandInLLMClient
from arp.storage.run_store import RunStore
from tests.conftest import FakeLLMClient
from tests.test_theme_tracking_pg import WEEK, entry, taxonomies, week_document, world  # noqa: F401 - fixtures

UNIVERSE = [{"company_id": "ACME", "name": "Acme", "ticker": "ACM"}, {"company_id": "BETA", "name": "Beta"}]
ROLE = {"output": {"role": "enabler", "rationale": "Builds plants."}}


@pytest.fixture
def setup(world, tmp_path, monkeypatch):
    """The slice 1 world, universe U as a file, a stand-in folder, no role calls unless a test asks for them."""
    call, ids, dsn = world
    universe = tmp_path / "u.json"
    universe.write_text(json.dumps(UNIVERSE))
    standins = tmp_path / "standins"
    (standins / "model").mkdir(parents=True)

    def configure(role_calls: int = 0, stand_in: dict | None = ROLE) -> None:
        monkeypatch.setenv("ARP_THEME_TRACKING_MAX_ROLE_CALLS", str(role_calls))
        monkeypatch.setenv("ARP_STANDINS_DIR", str(standins))
        if stand_in is not None:
            (standins / "model" / "CompanyRoleAssessment.json").write_text(json.dumps(stand_in))
        get_settings.cache_clear()

    configure()

    def track(*extra: str):
        return call(theme_tracking_app, "run", "--period", WEEK, "--universe", str(universe), *extra)

    return track, configure, call, ids, dsn, universe


def companies_of(dsn: str, name: str = "Electrolysers") -> dict[str, dict]:
    return {c["name"]: c for c in entry(week_document(dsn), name)["companies"]}


def test_a_universe_names_the_companies_in_matching_texts_ac28_ac29(setup):
    track, _, call, _, dsn, _ = setup
    assert track()[0] == 0
    electrolysers = companies_of(dsn)
    assert {n: c["mention_count"] for n, c in electrolysers.items()} == {"Acme": 1, "Beta": 1}
    assert [c["name"] for c in entry(week_document(dsn), "Electrolysers")["companies"]] == ["Acme", "Beta"]
    assert [c["title"] for c in electrolysers["Acme"]["evidence"]] == ["Acme opens electrolyser plant"]
    assert "new  40.0%  Electrolysers  (2 texts, 2 companies)" in call(theme_tracking_app, "list")[1]


def test_without_a_universe_the_companies_stay_empty(setup):
    _, _, call, _, dsn, _ = setup
    call(theme_tracking_app, "run", "--period", WEEK)
    assert entry(week_document(dsn), "Electrolysers")["companies"] == []


def test_a_bad_universe_file_is_a_clean_error(setup, tmp_path):
    _, _, call, _, dsn, _ = setup
    bad = tmp_path / "u.txt"
    bad.write_text("x")
    assert call(theme_tracking_app, "run", "--period", WEEK, "--universe", str(bad))[0] == 1
    assert JsonDocumentRepo(dsn, TRACKING).list_keys() == []


def test_companies_get_a_role_from_the_model_ac30_ac31_ac32(setup):
    track, configure, _, _, dsn, _ = setup
    configure(role_calls=100)
    track()
    assert {(c["role"], c["role_rationale"]) for t in week_document(dsn)["themes"] for c in t["companies"]} == {("enabler", "Builds plants.")}
    configure(role_calls=1)
    track()
    roles = [(t["name"], c["name"]) for t in week_document(dsn)["themes"] for c in t["companies"] if c["role"]]
    assert roles == [("Electrolysers", "Acme")]
    configure(role_calls=100, stand_in={"error": "boom"})
    assert track()[0] == 0
    assert all(c["role"] is None for t in week_document(dsn)["themes"] for c in t["companies"])


def with_company(dsn: str, universe_id: str = "ACME") -> str:
    with transaction(dsn) as s:
        return str(resolve(s, [(m.IdScheme.UNIVERSE, universe_id)], name=universe_id.title(), allow_create=True).company_id)


def add_theme_run(dsn: str, taxonomy_id: str, company_uuid: str, verdict: str, run_id: str = "theme_1") -> None:
    with transaction(dsn) as s:
        s.add(m.Run(run_id=run_id, run_type="theme", status=m.RunStatus.COMPLETED, params={"taxonomy_id": taxonomy_id}))
        s.flush()
        s.add(m.RunResult(run_id=run_id, result_key="ACME", company_id=company_uuid, result={"company_matches": [{"verdict": verdict}]}))


def taxonomy_of(dsn: str, name: str = "Electrolysers") -> str:
    return next(r["taxonomy_id"] for r in rd_lab.load_records(dsn).values() if r["name"] == name)


def test_the_company_search_link_ac33_ac34_ac35(setup):
    track, _, _, _, dsn, _ = setup
    uuid = with_company(dsn)
    track()
    electrolysers = companies_of(dsn)
    assert (electrolysers["Acme"]["company_uuid"], electrolysers["Beta"]["company_uuid"]) == (uuid, None)
    assert not electrolysers["Acme"]["in_company_search"]
    add_theme_run(dsn, taxonomy_of(dsn), uuid, "include")
    track()
    assert (companies_of(dsn)["Acme"]["in_company_search"], companies_of(dsn)["Beta"]["in_company_search"]) == (True, False)
    assert not companies_of(dsn, "Solar PV")["Acme"]["in_company_search"]  # another taxonomy
    with transaction(dsn) as s:
        s.query(m.RunResult).update({"result": {"company_matches": [{"verdict": "exclude"}]}})
    track()
    assert companies_of(dsn)["Acme"]["in_company_search"] is False


def test_the_latest_theme_run_decides(setup):
    track, _, _, _, dsn, _ = setup
    uuid = with_company(dsn)
    add_theme_run(dsn, taxonomy_of(dsn), uuid, "include", run_id="theme_1")
    add_theme_run(dsn, taxonomy_of(dsn), uuid, "exclude", run_id="theme_2")
    track()
    assert companies_of(dsn)["Acme"]["in_company_search"] is False


@pytest.fixture
def client(setup):
    track, *_ = setup
    track()
    return TestClient(app)


def test_the_overview_lists_every_tracked_theme_ac36_ac53(setup, client):
    _, _, _, ids, _, _ = setup
    body = client.get("/api/theme-tracking").json()
    assert body["periods"] == [WEEK]
    assert [t["candidate_id"] for t in body["themes"]] == sorted((ids["Electrolysers"], ids["Solar PV"]))
    electrolysers = next(t for t in body["themes"] if t["name"] == "Electrolysers")
    assert {a["activity_id"]: a["flag"] for a in electrolysers["activities"]} == {"a1": "new", "a2": "new"}
    assert (electrolysers["share"], electrolysers["company_count"], electrolysers["history"]) == (
        0.4, 2, [{"period": WEEK, "mention_count": 2, "share": 0.4}])
    detail = client.get(f"/api/theme-tracking/themes/{ids['Electrolysers']}").json()
    assert {a["activity_id"]: a["flag"] for a in detail["activities"]} == {"a1": "new", "a2": "new"}


def test_the_overview_without_tracking_is_empty_ac38(pg):
    assert TestClient(app).get("/api/theme-tracking").json() == {"periods": [], "themes": []}


def test_tracked_themes_without_any_stored_week_answer_empty_ac38(setup):
    _, _, _, _, dsn, _ = setup
    client = TestClient(app)
    assert client.get("/api/theme-tracking").json() == {"periods": [], "themes": []}
    uuid = with_company(dsn)
    response = client.get(f"/api/companies/{uuid}/ledger", params={"tab": "activities"})
    assert (response.status_code, response.json()["content"]["tracked_themes"]) == (200, [])


def test_the_api_needs_a_logged_in_user_ac37(pg):
    local = get_settings().model_copy(update={"auth_mode": "local"})
    app.dependency_overrides.pop(authorize)
    app.dependency_overrides.pop(current_user)
    app.dependency_overrides[settings_dep] = lambda: local
    try:
        client = TestClient(app)
        assert client.get("/api/theme-tracking").status_code == 401
        assert client.get("/api/theme-tracking/themes/tc_000000000000").status_code == 401
    finally:
        app.dependency_overrides.pop(settings_dep)


def test_a_theme_detail_has_companies_and_evidence_ac39_ac40_ac42e(setup, client):
    _, _, call, ids, _, _ = setup
    detail = client.get(f"/api/theme-tracking/themes/{ids['Electrolysers']}").json()
    assert (detail["period"], [c["name"] for c in detail["companies"]], len(detail["evidence"])) == (WEEK, ["Acme", "Beta"], 2)
    missing = client.get(f"/api/theme-tracking/themes/{ids['Water']}")
    assert (missing.status_code, missing.json()) == (404, {"detail": "Theme not tracked"})
    call(theme_catalog_app, "untrack", ids["Solar PV"])
    assert [t["name"] for t in client.get("/api/theme-tracking").json()["themes"]] == ["Electrolysers"]
    assert client.get(f"/api/theme-tracking/themes/{ids['Solar PV']}").status_code == 404


def seed(dsn: str, weeks: dict[str, dict], cid: str, name: str = "Electrolysers") -> None:
    repo = JsonDocumentRepo(dsn, TRACKING)
    for week, (count, share, sources) in weeks.items():
        repo.put(week, {"period": week, "tracked_at": "", "total_mentions": 10, "themes": [{
            "candidate_id": cid, "name": name, "taxonomy_id": "tax", "taxonomy_version": 1, "mention_count": count, "share": share,
            "source_counts": sources, "activities": [], "evidence": [], "companies": []}]})


def test_the_trend_over_stored_weeks_ac19_ac20(world):
    _, ids, dsn = world
    seed(dsn, {f"2026-W{w}": (2, 0.1, {"news": 2}) for w in (45, 46, 47, 48)} | {WEEK: (8, 0.5, {"news": 8})}, ids["Electrolysers"])
    electrolysers = next(t for t in TestClient(app).get("/api/theme-tracking").json()["themes"] if t["name"] == "Electrolysers")
    assert (electrolysers["flag"], electrolysers["baseline_share"], electrolysers["burst"]) == ("accelerating", 0.1, 87.889)
    seed(dsn, {f"2026-W{w}": ((1 if w == 43 else 0), 0.2 if w == 43 else 0.0, {"news": 1}) for w in range(43, 50)}, ids["Solar PV"], "Solar PV")
    body = TestClient(app).get("/api/theme-tracking").json()
    assert body["periods"] == [f"2026-W{w}" for w in range(44, 50)]
    assert next(t for t in body["themes"] if t["name"] == "Solar PV")["flag"] == "quiet"


def test_the_ledger_lists_the_tracked_themes_of_a_company_ac41_ac41b(setup, client):
    track, _, _, _, dsn, _ = setup
    uuid = with_company(dsn)
    tab = lambda: client.get(f"/api/companies/{uuid}/ledger", params={"tab": "activities"}).json()["content"]  # noqa: E731
    before = tab()
    assert before["tracked_themes"] == []
    add_theme_run(dsn, taxonomy_of(dsn), uuid, "include")
    track()
    after = tab()
    assert [(t["name"], t["flag"], t["period"], t["in_company_search"]) for t in after["tracked_themes"]] == [
        ("Electrolysers", "new", WEEK, True), ("Solar PV", "new", WEEK, False)]
    assert after["tracked_themes"][0]["evidence"][0]["title"] == "Acme opens electrolyser plant"
    assert (after["classifications"], after["themes"]) == (before["classifications"], before["themes"])
    assert client.get(f"/api/companies/{uuid}/ledger", params={"tab": "profile"}).status_code == 200


def test_the_radar_answers_as_before_ac48(setup):
    track, *_ = setup
    client = TestClient(app)
    before = client.get("/api/emerging-themes/radar")
    track()
    after = client.get("/api/emerging-themes/radar")
    assert (after.status_code, after.json()) == (before.status_code, before.json())


# --- promotion into the catalog (AC-42, AC-42b, AC-42c, AC-42f) ---


@pytest.fixture
def promoting(pg, tmp_path, taxonomies):
    """A radar run holding the candidate `Tidal Power`; the promote endpoint with a stand-in model."""
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", taxonomies_dir=tmp_path / "tax", cache_dir=tmp_path / "cache")
    run_store, store = RunStore(pg, settings.runs_dir), taxonomies
    draft = _SynthesizedActivityDraftList(
        activities=[_SynthesizedActivityDraft(name="a", in_scope_description="x", out_of_scope_description="y")], corpus_assessment="ok")
    overrides = {
        settings_dep: lambda: settings, deps.get_run_store: lambda: run_store, deps.get_taxonomy_store: lambda: store,
        deps.get_llm_client: lambda: FakeLLMClient({"_SynthesizedActivityDraftList": [draft] * 4}),
    }
    app.dependency_overrides |= overrides
    run_id = create_emerging_themes_run(run_store, [CompanyRef(company_id="acme", name="Acme")], "manual")
    candidate = EmergingThemeCandidate(
        theme_name="Tidal Power", description="Energy from tides.", first_detected_date="2026-12-01", signal_velocity=5.0,
        corroborating_sources=[MentionCitation(mention_id="m0", source_type=MentionSourceType.GDELT, url="https://news.example.com/0",
                                               quote="q", grounded=True)],
        candidate_sectors_companies=["acme"], economic_rationale="x", cluster_id="cl", run_id=run_id,
    )
    run_store.append_result(run_id, candidate.model_dump(mode="json"))
    url = f"/api/emerging-themes/runs/{run_id}/candidates/{candidate.theme_id}/promote"
    yield TestClient(app), url, store
    for dep in overrides:
        app.dependency_overrides.pop(dep, None)


def catalog_line(dsn: str, name: str) -> str:
    return next(line for line in rd_lab.list_lines(rd_lab.load_records(dsn)) if f"  {name}  " in line)


def test_a_promoted_candidate_enters_the_catalog_drafted_ac42(promoting, pg):
    client, url, _ = promoting
    response = client.post(url, json={"reason": "test"})
    assert response.status_code == 200
    line = catalog_line(pg, "Tidal Power")
    assert line.split("  ")[1] == "drafted" and line.endswith(f"-> {response.json()['promoted_to_taxonomy_id']}")


def test_a_drafted_catalog_candidate_keeps_its_taxonomy_ac42b(promoting, pg):
    client, url, _ = promoting
    JsonDocumentRepo(pg, "theme_catalog").put("tc_000000000001", {
        "candidate_id": "tc_000000000001", "name": "Tidal Power", "description": "", "wikidata_id": None, "sources": [],
        "status": "drafted", "taxonomy_id": "tax_X", "merged_into": None, "error": None, "created_at": "2026-12-01T00:00:00Z"})
    assert client.post(url, json={"reason": "test"}).status_code == 200
    assert catalog_line(pg, "Tidal Power").endswith("-> tax_X")


def test_a_new_version_of_a_taxonomy_adds_no_catalog_row_ac42f(promoting, world):
    client, url, _ = promoting
    _, _, dsn = world
    before = rd_lab.list_lines(rd_lab.load_records(dsn))
    taxonomy_id = taxonomy_of(dsn)
    assert client.post(url, json={"reason": "test", "taxonomy_id": taxonomy_id}).status_code == 200
    assert rd_lab.list_lines(rd_lab.load_records(dsn)) == before


def test_a_catalog_error_does_not_fail_the_promotion_ac42c(promoting, monkeypatch):
    client, url, _ = promoting

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(rd_lab, "import_rows", boom)
    body = client.post(url, json={"reason": "test"}).json()
    assert body["status"] == "promoted" and body["promoted_to_taxonomy_id"] and body["dossier_id"]


# --- a radar run tracks two weeks with the run's companies (AC-52) ---


async def test_a_radar_run_names_companies_and_roles_in_its_week_ac52(setup, tmp_path, monkeypatch):
    _, configure, _, _, dsn, _ = setup
    configure(role_calls=100)

    async def no_tags(_mention, _llm):
        return [], None

    monkeypatch.setattr(pipeline_module, "tag_mention", no_tags)
    monkeypatch.setattr(pipeline_module, "current_period", lambda: WEEK)
    monkeypatch.setattr(pipeline_module, "get_theme_tracker", lambda: rd_lab.track_after_scan)
    settings = Settings(runs_dir=tmp_path / "runs", emerging_themes_state_dir=tmp_path / "et")
    run_store = RunStore(dsn, settings.runs_dir)
    companies = [CompanyRef.model_validate(c) for c in UNIVERSE]
    run_id = create_emerging_themes_run(run_store, companies, "manual")
    await execute_emerging_themes_run(
        run_id, companies, llm=StandInLLMClient(tmp_path / "standins"), sources=[], settings=settings, run_store=run_store,
        topic_store=pipeline_module.TopicStateStore(tmp_path / "topics"), signal_store=SignalStore(dsn), fetch=False,
    )
    assert JsonDocumentRepo(dsn, TRACKING).list_keys() == [WEEK]
    named = [c for t in week_document(dsn)["themes"] for c in t["companies"]]
    assert len(named) == 3 and {c["role"] for c in named} == {"enabler"}
