"""Ask ARP on step 3 (fields drafted from a message, profile advice), the run's Ask card and the chat's companies in
from-desk (spec argus-assist-review, slice 1)."""

import json

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.profiles import ProfileStore, standard_settings
from arp.config import Settings
from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

ALICE = Principal(user_id="alice", name="Alice", role="analyst")
OVER = "x" * 501
TEXT_ASSIST = "Want to go through those first?"


def _field(name: str) -> dict:
    return {"name": name, "description": f"{name} as reported", "data_type": "number", "unit": "EUR m",
            "extraction_instructions": f"Find {name}.", "seed_keywords": [], "source_doc_types": []}


def draft(tmp_path, *names: str, rules: list | None = None, helpers: list | None = None):
    """Writes the draft and rule stand-ins; returns the folder."""
    model = tmp_path / "standins" / "model"
    model.mkdir(parents=True, exist_ok=True)
    (model / "_SchemaDraft.json").write_text(json.dumps(
        {"output": {"name": "d", "description": "", "fields": [_field(n) for n in names]}}))
    (model / "RuleSuggestions.json").write_text(json.dumps({"output": {"rules": rules or [], "helper_fields": helpers or []}}))
    return tmp_path / "standins"




@pytest.fixture
def env(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "state", postgres_dsn=pg)
    settings.standins_dir = draft(tmp_path, "Grid capex", "Total capex")
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: ALICE
    yield TestClient(app), settings, tmp_path
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture
def flow_id(env):
    """A flow with a released schema v1 holding the one field `Total capex`."""
    http, settings, _ = env
    schema = DataPointSchema(name="Capex", fields=[FieldDefinition(
        name="Total capex", description="d", data_type=FieldDataType.NUMBER, unit="EUR m", extraction_instructions="Find it.")])
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = registry.release(registry.save(schema).schema_id, 1, "alice")
    fid = http.post("/api/argus/flows").json()["flow_id"]
    choice = {"kind": "schema", "schema_id": saved.schema_id, "version": 1}
    assert http.patch(f"/api/argus/flows/{fid}", json={"schema_choice": choice}).status_code == 200
    return fid


def assist(http, fid, **body):
    return http.post(f"/api/argus/flows/{fid}/assist", json=body)


def test_a_message_drafts_the_fields_the_schema_lacks(env, flow_id):  # AC-1, AC-2
    http, *_ = env
    body = assist(http, flow_id, step=3, message="  grid capex ").json()
    assert body["issues"] == 1
    [action] = body["actions"]
    assert (action["kind"], action["label"], action["field"]["name"], action["field"]["unit"]) == ("add_field", "+ Add Grid capex", "Grid capex", "EUR m")
    assert body["message"] == "I drafted 1 field: Grid capex. Add the ones you want; nothing is saved until you save the schema."


def total_capex_id(http, settings, fid) -> str:
    choice = http.get(f"/api/argus/flows/{fid}").json()["schema_choice"]
    return SchemaRegistry(settings.postgres_dsn).get(choice["schema_id"], choice["version"]).fields[0].field_id


def test_drafted_fields_get_fresh_ids_and_their_rules_follow(env, flow_id):  # AC-3
    http, settings, tmp = env
    series = {"rule_id": "r1", "kind": "series", "field": total_capex_id(http, settings, flow_id), "years": 3}
    draft(tmp, "Grid capex", rules=[{"field_id": "fld_new_1", "rule": series}])  # a rule never names its own field
    actions = [assist(http, flow_id, step=3, message="grid capex").json()["actions"][0] for _ in range(2)]
    ids = [a["field"]["field_id"] for a in actions]
    assert ids[0] != ids[1] and all(i.startswith("fld_") and not i.startswith("fld_new") for i in ids)
    assert [(r["kind"], r["field"]) for r in actions[0]["rules"]] == [("series", series["field"])]


def test_a_rule_between_two_new_fields_follows_their_fresh_ids(env, flow_id):
    http, _, tmp = env
    draft(tmp, "Grid capex", "Opex", rules=[{"field_id": "fld_new_2", "rule": {"rule_id": "r1", "kind": "series", "field": "fld_new_1", "years": 3}}])
    grid, opex = assist(http, flow_id, step=3, message="capex").json()["actions"]
    assert grid["rules"] == [] and [r["field"] for r in opex["rules"]] == [grid["field"]["field_id"]]


def test_a_draft_stores_nothing(env, flow_id):  # AC-4
    http, *_ = env
    before = (http.get(f"/api/argus/flows/{flow_id}").json(), http.get("/api/extraction/schemas").json())
    assist(http, flow_id, step=3, message="grid capex")
    assert (http.get(f"/api/argus/flows/{flow_id}").json(), http.get("/api/extraction/schemas").json()) == before


def test_a_field_the_schema_has_is_not_offered_again(env, flow_id):  # AC-5
    http, _, tmp = env
    draft(tmp, "total capex")
    body = assist(http, flow_id, step=3, message="capex").json()
    assert (body["issues"], body["actions"]) == (0, [])
    assert body["message"] == "I could not draft a new field from that. Name the value and its unit, for example grid capex in EUR m."


def test_a_rule_on_a_helper_field_is_dropped(env, flow_id):
    http, _, tmp = env
    draft(tmp, "Grid capex", "Opex", rules=[{"field_id": "fld_new_2", "rule": {
        "rule_id": "r1", "kind": "computed", "formula": "sum", "inputs": ["fld_new_1", "fld_helper"], "tolerance": 0}}],
        helpers=[{"field_id": "fld_helper", "name": "Revenue", "description": "d", "data_type": "number", "extraction_instructions": "Find it."}])
    assert [a["rules"] for a in assist(http, flow_id, step=3, message="capex").json()["actions"]] == [[], []]


def test_a_failing_draft_is_a_502(env, flow_id):  # AC-6
    http, _, tmp = env
    (tmp / "standins" / "model" / "_SchemaDraft.json").write_text(json.dumps({"error": "down"}))
    r = assist(http, flow_id, step=3, message="grid capex")
    assert (r.status_code, r.json()["detail"]) == (502, "Drafting fields failed. Try again.")


def test_a_message_is_at_most_500_characters_after_the_strip(env, flow_id):  # AC-7
    http, *_ = env
    assert assist(http, flow_id, step=3, message=OVER).status_code == 422
    assert assist(http, flow_id, step=1, message=OVER).status_code == 422
    assert assist(http, flow_id, step=1, message=f"  {'x' * 500}  ").status_code == 200


def test_steps_one_and_two_ignore_the_message_and_step_four_has_no_card(env, flow_id):  # AC-13, AC-14
    http, *_ = env
    assert assist(http, flow_id, step=1, message="anything").json() == assist(http, flow_id, step=1).json()
    assert assist(http, flow_id, step=4).status_code == 422


def put_profiles(pg):
    store = ProfileStore(pg)
    store.create("Precise", standard_settings().model_copy(update={"mode": "max", "passages_per_field": 20}))
    store.update("Standard", standard_settings().model_copy(update={"passages_per_field": 8}))
    tests = JsonDocumentRepo(pg, "argus_profile_tests")
    tests.put("Standard", {"cases": 50, "hits": 41, "seconds": 192.4, "cost_usd": 0.84, "ran_at": "2026-12-10T08:00:00Z"})
    tests.put("Precise", {"cases": 50, "hits": 46, "seconds": 474.0, "cost_usd": 2.1, "ran_at": "2026-12-11T08:00:00Z"})
    return tests


@pytest.mark.usefixtures("reads_passages")
def test_profile_advice_names_a_better_profile(env, flow_id, pg):  # AC-8, AC-9
    http, *_ = env
    put_profiles(pg)
    body = assist(http, flow_id, step=3).json()
    assert body["message"] == (
        "Standard reads up to 8 passages per field in normal mode with the default model. "
        "Standard: 41 of 50 golden-set cases right in 192 s for $0.84 (2026-12-10). Precise got 46 of 50 in 474 s for $2.10.")
    assert body["issues"] == 1
    assert [(a["kind"], a["label"], a["profile"]) for a in body["actions"]] == [("use_profile", "Use Precise", "Precise")]


def test_the_flow_profile_is_the_picked_one_and_nothing_beats_the_best(env, flow_id, pg):  # AC-10
    http, *_ = env
    put_profiles(pg)
    assert http.patch(f"/api/argus/flows/{flow_id}", json={"settings": {"profile": "Precise"}}).status_code == 200
    body = assist(http, flow_id, step=3).json()
    assert (body["issues"], body["actions"]) == (0, [])
    assert body["message"].endswith("Precise: 46 of 50 golden-set cases right in 474 s for $2.10 (2026-12-11).")


def test_without_a_stored_result_the_advice_says_so(env, flow_id):  # AC-11
    http, *_ = env
    body = assist(http, flow_id, step=3).json()
    assert body["message"].endswith("No golden-set result is stored for Standard yet.") and body["issues"] == 0


def test_a_result_that_does_not_parse_is_skipped(env, flow_id, pg):  # AC-12
    http, *_ = env
    put_profiles(pg).put("Standard", {"cases": "x"})
    r = assist(http, flow_id, step=3)
    assert r.status_code == 200 and "No golden-set result is stored for Standard yet." in r.json()["message"]


def test_a_tie_on_hits_goes_to_the_cheaper_profile(env, flow_id, pg):
    http, *_ = env
    tests = put_profiles(pg)
    ProfileStore(pg).create("Cheap", standard_settings())
    tests.put("Cheap", {"cases": 50, "hits": 46, "seconds": 90.0, "cost_usd": 0.5, "ran_at": "2026-12-11T09:00:00Z"})
    assert [a["profile"] for a in assist(http, flow_id, step=3).json()["actions"]] == ["Cheap"]


@pytest.fixture
def run_id(env, pg, tmp_path):
    rs = RunStore(pg, tmp_path / "runs")
    rs.save_manifest(RunManifest(run_id="R1", run_type="extraction"))
    for i, score in enumerate([0.9, 0.85, 0.3]):
        field = {"field_id": "f1", "name": "Total capex", "confidence": score, "citations": [{"quote": "q"}], "review_reasons": []}
        rs.append_review_item("R1", {"item_key": f"k{i}", "company_id": "C1", "name": "Acme", "field_id": "f1",
                                     "period_end": "2024-12-31", "field": field, "route_reasons": []})
    app.dependency_overrides[settings_dep] = lambda: env[1]
    return "R1"


def test_a_run_has_the_step_five_card(env, run_id):  # AC-15
    http, *_ = env
    body = http.post(f"/api/argus/runs/{run_id}/assist").json()
    assert body["issues"] == 2 and sorted(body["quick_keys"]) == ["k0", "k1"]
    assert body["message"] == f"2 of the 3 open values only need a yes: high score, one passage, second model agrees. {TEXT_ASSIST}"


def test_an_unknown_run_is_a_404_and_a_viewer_is_refused(env, run_id):  # AC-16, AC-17
    http, *_ = env
    r = http.post("/api/argus/runs/NOPE/assist")
    assert (r.status_code, r.json()["detail"]) == (404, "Run not found")
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert http.post(f"/api/argus/runs/{run_id}/assist").status_code == 403


FIELDS = [{"field_id": "f1", "name": "Grid capex"}]


def seed_chat(pg, scope: list[tuple[str, str]], owner="alice") -> int:
    with transaction(pg) as s:
        chat = m.DeskChat(owner_id=owner, title="Capex")
        s.add(chat)
        s.flush()
        s.add_all(m.DeskScope(chat_id=chat.id, kind=k, ref=r, label=r) for k, r in scope)
        return chat.id


def add_company(pg, name: str, key: str) -> None:
    with transaction(pg) as s:
        c = m.Company(name=name)
        s.add(c)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=c.id, scheme=str(m.IdScheme.UNIVERSE), value=key))


def test_from_desk_takes_the_chats_companies_in_scope_order(env, pg):  # AC-18
    http, *_ = env
    add_company(pg, "Acme", "ACME")
    add_company(pg, "Beta", "BETA")
    chat = seed_chat(pg, [("company", "ACME"), ("company", "beta"), ("company", "acme")])
    flow = http.post("/api/argus/flows/from-desk", json={"chat_id": chat, "fields": FIELDS}).json()
    assert [c["name"] for c in flow["companies"]] == ["Acme", "Beta"]
    assert (flow["step"], flow["started_from"]) == (3, "Research Desk")
    choice = flow["schema_choice"]
    (field,) = SchemaRegistry(pg).get(choice["schema_id"], choice["version"]).fields
    assert (field.whose, field.value_kind, field.seed_keywords) == ("company", None if field.data_type == "string" else "actual", ["Grid capex"])  # AC-44


def test_from_desk_copies_a_runs_companies_with_their_names(env, pg, tmp_path):  # AC-19
    http, *_ = env
    rs = RunStore(pg, tmp_path / "runs")
    rs.save_manifest(RunManifest(run_id="R2", run_type="extraction"))
    rs.save_companies("R2", [CompanyRef(company_id="ACME", name="Acme"), CompanyRef(company_id="BETA", name="Beta")])
    chat = seed_chat(pg, [("run", "R2")])
    flow = http.post("/api/argus/flows/from-desk", json={"chat_id": chat, "fields": FIELDS}).json()
    assert [c["name"] for c in flow["companies"]] == ["Acme", "Beta"]


def test_from_desk_is_still_the_owners_and_needs_fields(env, pg):  # AC-20, AC-20b
    http, *_ = env
    other = seed_chat(pg, [], owner="bob")
    r = http.post("/api/argus/flows/from-desk", json={"chat_id": other, "fields": FIELDS})
    assert (r.status_code, r.json()["detail"]) == (404, "Chat not found")
    assert http.post("/api/argus/flows/from-desk", json={"chat_id": seed_chat(pg, []), "fields": []}).status_code == 422


def test_from_desk_keeps_the_register_link_and_a_universe_files_own_fields(env, pg):
    http, settings, _ = env
    add_company(pg, "Acme", "ACME")
    folder = settings.runs_dir / "_universes"
    folder.mkdir(parents=True)
    rows = [{"company_id": "ACME", "name": "Acme from file"}, {"company_id": "GAMMA", "name": "Gamma Holdings", "ticker": "GMA", "cik": "123"}]
    (folder / "u.json").write_text(json.dumps(rows))
    chat = seed_chat(pg, [("company", "ACME"), ("universe", "_universes/u.json")])
    acme, gamma = http.post("/api/argus/flows/from-desk", json={"chat_id": chat, "fields": FIELDS}).json()["companies"]
    assert (acme["name"], acme["entity_id"] is not None) == ("Acme", True)
    assert (gamma["name"], gamma["ticker"], gamma["cik"], gamma["entity_id"]) == ("Gamma Holdings", "GMA", "123", None)


def test_a_missing_model_key_is_reported_as_the_settings_error_not_a_failed_draft(env, flow_id, monkeypatch):
    from arp.api.routers import argus as router
    from arp.core.errors import NotConfigured

    def unconfigured(settings):
        raise NotConfigured("ARP_ANTHROPIC_API_KEY is not set.")

    monkeypatch.setattr(router, "build_llm_client", unconfigured)
    r = assist(env[0], flow_id, step=3, message="grid capex")
    assert r.status_code != 502 and "ARP_ANTHROPIC_API_KEY" in r.text
