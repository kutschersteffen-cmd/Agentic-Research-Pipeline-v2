"""The Theme Builder API from a new theme to the Argus project: describe, propose boxes, check, four eyes, schema, companies,
run, unclear assignments, corrections, export and hand-over. Real Postgres; the model is a stand-in."""

from __future__ import annotations

import asyncio
import csv
import io
import os
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from arp.api import deps, run_scheduling
from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.api.review_endpoints import submit_review
from arp.api.routers import theme_builder as router
from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db.companies import ensure_universe_company
from arp.db.fields import SchemaRegistry
from arp.db.models import CompanyIdentifier, Document
from arp.db.postgres_models import Job
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus import public as argus
from arp.domains.argus.projects.store import get_project
from arp.domains.argus.projects.themes import take_theme
from arp.domains.rd_lab.theme_builder import proposals
from arp.domains.rd_lab.theme_builder.proposals import ActivityWords, ProposedBox, ProposedBoxes
from arp.domains.rd_lab.theme_builder.store import BuilderStore
from arp.domains.rd_lab.theme_graph import load_taxonomy
from arp.domains.rd_lab.universe_companies import UnknownUniverseSource
from arp.job_runtime.job_manager import JobManager
from arp.research.taxonomy_schema import schema_id_for
from arp.runtime import job_handlers
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.datapoints import SchemaRef
from arp.storage.taxonomy_store import TaxonomyStore
from tests.job_helpers import run_queued

ANA = Principal(user_id="ana", name="Ana", role="approver")
BEN = Principal(user_id="ben", name="Ben", role="approver")
DEV = Principal(user_id="dev", name="dev", role="approver", approves_own=True)  # signed in without a token: works alone
VIC = Principal(user_id="vic", name="Vic", role="analyst")
FORM = {
    "name": "Electrolyser makers", "description": "Companies that make machines which split water into hydrogen and oxygen.",
    "sources": [{"title": "Hydrogen Review", "url": "https://example.org/h2"}],
    "activities": [{"name": "Electrolyser manufacturing"}, {"name": "Operating electrolysers", "belongs": False}],
}
QUOTE = "PEM electrolysers use iridium as the catalyst."
BOXES = [
    ProposedBox(kind="technology", name="PEM electrolyser", definition="A machine.", why="It is made.", links_to=["Electrolyser manufacturing"]),
    ProposedBox(kind="material", name="Iridium", definition="A metal.", why="Catalyst.", quote=QUOTE, source_title="Hydrogen Review", links_to=["PEM electrolyser"]),
    ProposedBox(kind="application", name="Green hydrogen", definition="A fuel.", why="Use.", quote="Not in any source.", links_to=["PEM electrolyser"]),
    ProposedBox(kind="material", name="iridium", definition="Twice.", why="Twice."),
]
REFS = [CompanyRef(company_id=c, name=n, country=k, sector=s) for c, n, k, s in (
    ("NEL", "Nel ASA", "NO", "Industrials"), ("GHS", "Green Hydrogen Systems", "DK", "Industrials"),
    ("SUN", "Sungrow", "CN", "Industrials"), ("SAP", "SAP", "DE", "Technology"))]


class _Model:
    def __init__(self, boxes=BOXES, fail: str | None = None, search_words=()) -> None:
        self.boxes, self.fail, self.search_words, self.prompts = boxes, fail, list(search_words), []

    async def complete_structured(self, *, system, prompt, output_model, **_):
        self.prompts.append(prompt)
        if self.fail:
            raise RuntimeError(self.fail)
        return ProposedBoxes(boxes=self.boxes, search_words=self.search_words), None


class Env:
    def __init__(self, dsn: str) -> None:
        self.dsn, self.http, self.user = dsn, TestClient(app), ANA
        self.taxonomies, self.builder, self.runs = TaxonomyStore(dsn), BuilderStore(dsn), RunStore(dsn, get_settings().runs_dir)
        self.model = _Model()

    def approve_clear(self, base: str) -> None:
        """A person approves the clear results of the list; a list is submitted only after that (spec theme-lab-three-pages)."""
        res = self.http.get(f"/api/theme-builder{base}/clear")
        groups = res.json() if res.status_code == 200 else []
        ids = [c["company_id"] for g in groups for c in g.get("companies", []) if c["approved_by"] is None]
        pairs = [[i["company_id"], i["field_id"]] for g in groups for i in g.get("items", []) if i["approved_by"] is None]  # clear values (spec theme-lab-values)
        if ids or pairs:
            self.http.put(f"/api/theme-builder{base}/clear", json={"company_ids": ids, "values": pairs, "approved": True})

    def call(self, method: str, path: str, body: dict | None = None, status: int = 200):
        if method == "POST" and path.endswith("/ratings-submit") and status == 200:
            self.approve_clear(path.removesuffix("/ratings-submit"))
        res = self.http.request(method, f"/api/theme-builder{path}", json=body)
        assert res.status_code == status, res.text
        return res.json()

    def propose(self, state: dict) -> dict:
        """What the worker does with the queued job."""
        taxonomy = load_taxonomy(self.taxonomies, state["taxonomy_id"], state["version"])
        asyncio.run(proposals.run_proposals(self.builder, taxonomy, self.model, get_settings()))
        return self.call("GET", at(state))

    def boxes(self, state: dict) -> dict[str, dict]:
        graph = self.http.get(f"/api/theme-graph/{state['taxonomy_id']}/{state['version']}").json()
        self.edges = graph["edges"]
        return {n["name"]: n for n in graph["nodes"]}

    def decide(self, state: dict, name: str, decision: str, reason: str = "", status: int = 200):
        return self.call("POST", f"{at(state)}/boxes/{self.boxes(state)[name]['node_id']}", {"decision": decision, "reason": reason}, status)

    def judge(self, state: dict, action: str, status: int = 200, **body):
        """The second person's approval or send-back of what waits now."""
        now = self.call("GET", at(state))
        shown = now["ratings"]["submission"] if action.startswith("ratings-") else now["submission"]
        return self.call("POST", f"{at(state)}/{action}", {"submission": shown or "none", **body}, status)

    def new_theme(self) -> dict:
        return self.propose(self.call("POST", "/themes", FORM, 201))

    def approve_schema(self, state: dict) -> dict:
        """The approver releases the draft of the schema, as the button on the Theme Machine does."""
        draft = self.call("GET", f"{at(state)}/schema-draft")["schema"]
        res = self.http.post(f"/api/extraction/schemas/{draft['schema_id']}/versions/{draft['version']}/release", json={"expected": draft})
        assert res.status_code == 200, res.text
        return self.call("GET", at(state))

    def approved_theme(self) -> dict:
        state = self.new_theme()
        for name in ("PEM electrolyser", "Iridium", "Green hydrogen"):
            self.decide(state, name, "approve")
        self.user = ANA
        self.call("POST", f"{at(state)}/submit")
        self.user = BEN
        state = self.judge(state, "approve")
        state = self.approve_schema(state)
        self.user = ANA
        return state

    def finished_run(
        self, state: dict, results: dict[str, tuple[str, bool]], failed: tuple[str, ...] = (), also_sure: str = "", readings: dict[str, dict] | None = None,
        rejected_too: str = "",
    ) -> str:
        """A finished run with one match per company: (exposure, flagged as unclear). `also_sure` has a second activity, rated High for sure.
        `readings` are stored company readings by company id. `rejected_too` has a second flagged match that a reviewer rejected (0.9), beside the first, which a reviewer approved."""
        companies = [c for c in REFS if c.company_id in {*results, *failed}]
        manifest = JobManager(self.runs).create_run(
            "theme", {"taxonomy_id": state["taxonomy_id"], "taxonomy_version": state["version"]}, len(companies), companies=companies)
        activity = self.taxonomies.get(state["taxonomy_id"], state["version"]).theme.activities[0]
        for ref in companies:
            if ref.company_id in failed:
                self.runs.append_error(manifest.run_id, {"key": ref.company_id, "error": "The PDF has no readable text"})
                continue
            exposure, unclear = results[ref.company_id]
            evidence, exposure = (exposure, "none") if exposure in ("no_documents", "no_search_word") else ("selected", exposure)
            match = {
                "company_id": ref.company_id, "name": ref.name, "activity_id": activity.activity_id, "activity_name": activity.name,
                "verdict": "exclude" if exposure == "none" else "include", "exposure_estimate": exposure, "confidence": 0.6 if unclear else 0.9,
                "adjudicator_rationale": "Because.", "flagged_for_review": unclear, "evidence_status": evidence, "generated_at": now_iso(),
                "citations": [{"doc_id": "d1", "doc_type": "10-K", "quote": "We make electrolysers.", "page": 3, "company_id": ref.company_id, "source_filename": "report.pdf"}]}
            sure = match | {"activity_id": "other", "exposure_estimate": "pure_play", "verdict": "include", "flagged_for_review": False}
            matches = [match, sure] if ref.company_id == also_sure else [match]
            if ref.company_id == rejected_too:
                matches = [match | {"review_decision": "approve"}, match | {"activity_id": "other", "confidence": 0.9, "adjudicator_rationale": "Rejected one.", "review_decision": "reject"}]
            self.runs.append_result(manifest.run_id, {"company_id": ref.company_id, "company_matches": matches,
                                                      **({"company_reading": readings[ref.company_id]} if ref.company_id in (readings or {}) else {})})
            if unclear:
                self.runs.append_review_item(manifest.run_id, {"item_key": f"{ref.company_id}:{activity.activity_id}", **match})
        JobManager(self.runs).finish_run(manifest.run_id)
        return manifest.run_id


def at(state: dict) -> str:
    return f"/themes/{state['taxonomy_id']}/{state['version']}"


@pytest.fixture
def env(pg, monkeypatch, tmp_path):
    async def text(url, *_a, **_k):
        return f"Intro. {QUOTE.replace(' use ', chr(10) + 'use ')} More."

    monkeypatch.setattr(proposals, "fetch_source_text", text)

    def companies(_store, _dir, source_id):
        if source_id != "index:H2":
            raise UnknownUniverseSource(source_id)
        return REFS

    monkeypatch.setattr(router, "source_companies", companies)
    monkeypatch.setattr(run_scheduling, "build_llm_client", lambda _settings: "unused")  # a run start checks the model key
    monkeypatch.setattr(run_scheduling, "build_verifier_llm_client", lambda _settings: "unused")
    env = Env(pg)
    app.dependency_overrides.update({
        deps.get_taxonomy_store: lambda: env.taxonomies, deps.get_run_store: lambda: env.runs, current_user: lambda: env.user,
        deps.get_portfolio_store: lambda: SimpleNamespace(), deps.get_registry: lambda: SimpleNamespace()})
    yield env
    app.dependency_overrides.clear()


# --- step 1 ------------------------------------------------------------------------------------------------------


def test_a_new_theme_gets_proposed_boxes_with_a_source_that_is_really_there(env):
    started = env.call("POST", "/themes", FORM, 201)
    assert (started["build"]["state"], started["next_step"], started["next_text"]) == ("running", "machine", "The graph is being built")
    assert env.call("PUT", at(started), FORM, 409)["detail"] == "The graph is being built. Wait until it is done."

    state = env.propose(started)
    assert (state["boxes"], state["boxes_open"], state["next_step"], state["next_text"]) == (4, 3, "machine", "Check 3 boxes")
    assert "Operating electrolysers" in env.model.prompts[0] and QUOTE.split()[0] in env.model.prompts[0]
    boxes = env.boxes(state)
    assert boxes["Electrolyser manufacturing"]["status"] == "approved"  # the user named it
    assert boxes["Iridium"]["sources"][0] == {"title": "Hydrogen Review", "url": "https://example.org/h2", "doc_id": None, "page": None, "quote": QUOTE}
    assert boxes["Green hydrogen"]["sources"][0]["title"] == "Description of the theme"  # its quote stands in no source
    links = {(e["relation"], e["from_node_id"], e["to_node_id"]) for e in env.edges if e["status"] == "proposed"}
    pem = boxes["PEM electrolyser"]["node_id"]
    assert links == {("PRODUCES", boxes["Electrolyser manufacturing"]["node_id"], pem), ("INPUT_TO", boxes["Iridium"]["node_id"], pem),
                     ("USED_IN", pem, boxes["Green hydrogen"]["node_id"])}


def test_a_failed_build_is_told_and_can_be_started_again(env):
    started = env.call("POST", "/themes", FORM, 201)
    env.model = _Model(fail="No model is set up.")
    failed = env.propose(started)
    assert (failed["build"]["state"], failed["build"]["error"], failed["next_text"]) == ("failed", "No model is set up.", "Build the graph")
    env.model = _Model()
    form = {**FORM, "name": "Electrolysers", "activities": [{"name": "Stack manufacturing"}]}
    state = env.propose(env.call("PUT", at(started), form))
    assert (state["name"], state["activities"], state["not_in_theme"], state["build"]["state"]) == ("Electrolysers", ["Stack manufacturing"], [], "idle")
    boxes = env.boxes(state)
    assert "Electrolyser manufacturing" not in boxes and boxes["Stack manufacturing"]["status"] == "approved"
    assert boxes["Electrolysers"]["kind"] == "Theme"


def test_the_queued_job_builds_the_graph_and_one_that_is_given_up_ends_the_build(env, monkeypatch):
    started = env.call("POST", "/themes", FORM, 201)
    monkeypatch.setattr(job_handlers, "build_llm_client", lambda _settings: env.model)
    (job,) = run_queued(env.dsn)
    assert (job["kind"], job["status"]) == ("theme_graph_proposals", "done")
    assert env.call("GET", at(started))["boxes_open"] == 3

    other = env.call("POST", "/themes", {**FORM, "name": "Fuel cells"}, 201)
    job_handlers.theme_graph_proposals_gave_up({"taxonomy_id": other["taxonomy_id"], "version": 1}, "lost worker")
    assert env.call("GET", at(other))["build"]["error"] == proposals.INTERRUPTED


def test_a_build_whose_job_is_lost_ends_after_a_while(env):
    lost, queued = env.call("POST", "/themes", FORM, 201), env.call("POST", "/themes", {**FORM, "name": "Fuel cells"}, 201)
    with transaction(env.dsn) as session:
        session.execute(delete(Job).where(Job.params["taxonomy_id"].astext == lost["taxonomy_id"]))
    assert proposals.sweep(env.dsn) == 0  # it only just started
    for state in (lost, queued):
        BuilderStore(env.dsn).change(state["taxonomy_id"], 1, lambda r: setattr(r.build, "started_at", "2026-01-01T00:00:00+00:00"))
    assert proposals.sweep(env.dsn) == 1
    assert env.call("GET", at(lost))["build"]["error"] == proposals.INTERRUPTED
    assert env.call("GET", at(queued))["build"]["state"] == "running"


def test_the_form_needs_an_activity_that_belongs_and_a_file_that_was_uploaded(env):
    only_out = {**FORM, "activities": [{"name": "Trading", "belongs": False}]}
    assert env.call("POST", "/themes", only_out, 422)["detail"] == "Add at least one activity that belongs to the theme."
    foreign = {**FORM, "sources": [{"title": "Passwords", "file": "/etc/passwd"}]}
    assert env.call("POST", "/themes", foreign, 422)["detail"] == "Upload Passwords again: the file is not there."
    assert env.call("GET", "/themes") == []


# --- step 2 ------------------------------------------------------------------------------------------------------


def test_a_link_follows_its_boxes_and_a_rejection_can_be_undone(env):
    state = env.new_theme()
    env.user = VIC
    env.decide(state, "PEM electrolyser", "approve")
    assert env.decide(state, "Iridium", "reject", status=422)["detail"] == "Say in one sentence why the box does not fit."
    state = env.decide(state, "Iridium", "reject", "Not part of the theme")
    assert (state["boxes"], state["boxes_open"]) == (3, 1)
    boxes = env.boxes(state)
    status = {(e["relation"]): e["status"] for e in env.edges}
    assert (boxes["Iridium"]["review_reason"], boxes["Iridium"]["reviewed_by"]) == ("Not part of the theme", "vic")
    assert status == {"INCLUDES_ACTIVITY": "approved", "PRODUCES": "approved", "INPUT_TO": "rejected", "USED_IN": "proposed"}
    env.decide(state, "Iridium", "reopen")
    assert env.boxes(state)["Iridium"]["status"] == "proposed"
    assert {e["relation"]: e["status"] for e in env.edges}["INPUT_TO"] == "proposed"


def test_a_second_person_approves_the_theme_and_its_schema_is_released(env):
    state = env.new_theme()
    assert env.call("POST", f"{at(state)}/submit", status=409)["detail"] == "3 boxes are still to check."
    env.decide(state, "PEM electrolyser", "approve")
    env.decide(state, "Iridium", "reject", "No")
    env.decide(state, "Green hydrogen", "approve")
    state = env.call("POST", f"{at(state)}/submit")
    assert (state["status"], state["submitted_by"]) == ("in_review", "ana")
    assert env.decide(state, "Iridium", "approve", status=409)["detail"] == "This theme waits for approval. Take it back before you change it."
    assert "Another person" in env.judge(state, "approve", status=403)["detail"]
    assert env.call("GET", f"{at(state)}/schema") is None
    env.user = VIC
    env.judge(state, "approve", status=403)  # an analyst does not approve
    env.user = BEN
    env.call("POST", f"{at(state)}/take-back", status=403)
    state = env.judge(state, "send-back", reason="Check iridium")
    assert (state["status"], state["reason"], state["next_text"]) == ("sent_back", "Check iridium", "Change what the approver asked for")
    env.user = ANA
    env.call("POST", f"{at(state)}/submit")
    assert env.call("POST", f"{at(state)}/take-back")["status"] == "draft"
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    state = env.judge(state, "approve")
    assert (state["status"], state["approved_by"], state["next_step"], state["next_text"]) == ("approved", "ben", "machine", "The schema is not approved yet.")
    assert (state["schema"]["approved_version"], state["schema"]["draft_version"]) == (None, 1)
    assert env.call("GET", f"{at(state)}/schema") is None
    state = env.approve_schema(state)
    assert (state["next_step"], state["next_text"], state["schema"]["approved_version"], state["schema"]["approved_by"]) == ("companies", "Choose companies", 1, "ben")
    schema = SchemaRegistry(env.dsn).latest_released(schema_id_for(state["taxonomy_id"], 1))
    # "Recommended" is 23 values; the rejected Iridium leaves no material, so "Materials it names" is not there
    assert len(schema.fields) == 27 and "PEM electrolyser" in schema.fields[0].seed_keywords and "Iridium" not in schema.fields[0].seed_keywords
    assert env.call("POST", f"{at(state)}/schema")["version"] == schema.version  # nothing new to build
    assert env.call("GET", f"{at(state)}/schema")["version"] == schema.version


def test_the_graph_routes_do_not_change_a_theme_that_waits_for_approval(env):
    state = env.new_theme()
    for name in ("PEM electrolyser", "Iridium", "Green hydrogen"):
        env.decide(state, name, "approve")
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    graph = f"/api/theme-graph/{state['taxonomy_id']}/1"
    boxes = env.boxes(state)
    edge = {"relation": "INPUT_TO", "from_node_id": boxes["Iridium"]["node_id"], "to_node_id": boxes["PEM electrolyser"]["node_id"], "sources": [{"title": "T", "quote": "Q"}]}
    review = {"item": "node", "id": boxes["Iridium"]["node_id"], "decision": "reject", "comment": "No"}
    answers = [env.http.post(f"{graph}/{route}", json=body) for route, body in (("edges", edge), ("review", review))]
    assert [(a.status_code, a.json()["detail"]) for a in answers] == [(409, "This theme waits for approval. Take it back before you change it.")] * 2


@pytest.mark.parametrize("stage", ["draft", "in review", "approved"])
def test_versions_from_the_old_pages_need_the_second_person_too(env, stage):
    state = env.approved_theme() if stage == "approved" else env.new_theme()
    if stage == "in review":
        for name in ("PEM electrolyser", "Iridium", "Green hydrogen"):
            env.decide(state, name, "approve")
        env.call("POST", f"{at(state)}/submit")
    old = f"/api/taxonomies/{state['taxonomy_id']}"
    theme = env.http.get(old).json()["theme"]
    for version in (2, 3):  # version 3 follows a draft, not the approved theme
        assert env.http.post(f"{old}/versions", json={"theme": theme}).json()["version"] == version
    assert [env.http.post(f"{old}/ratify", json={"version": v}).status_code for v in (2, 3)] == [409, 409]


def test_an_approval_covers_only_the_submit_the_approver_was_shown(env):
    state = env.new_theme()
    for name in ("PEM electrolyser", "Iridium", "Green hydrogen"):
        env.decide(state, name, "approve")
    shown = env.call("POST", f"{at(state)}/submit")["submission"]
    env.call("POST", f"{at(state)}/take-back")
    env.decide(state, "Iridium", "reject", "No")
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    for action, body in (("approve", {}), ("send-back", {"reason": "No"})):
        assert "submitted again" in env.call("POST", f"{at(state)}/{action}", {"submission": shown, **body}, 409)["detail"]
    assert env.judge(state, "approve")["status"] == "approved"


def test_the_dev_sign_in_approves_its_own_theme_and_ratings(env):
    env.user = DEV
    state = env.new_theme()
    for name in ("PEM electrolyser", "Iridium", "Green hydrogen"):
        env.decide(state, name, "approve")
    assert env.call("POST", f"{at(state)}/submit")["submitted_by"] == "dev"
    state = env.judge(state, "approve")
    assert state["status"] == "approved"
    env.finished_run(state, {"NEL": ("pure_play", False)})
    env.call("POST", f"{at(state)}/ratings-submit")
    assert env.judge(state, "ratings-approve")["ratings"]["state"] == "approved"


def test_the_old_ratify_route_does_not_skip_the_second_person(env):
    state = env.new_theme()
    refused = TestClient(app).post(f"/api/taxonomies/{state['taxonomy_id']}/ratify", json={"version": 1})
    assert (refused.status_code, env.call("GET", at(state))["status"]) == (409, "draft")


def test_a_newer_version_takes_the_place_of_the_older_one_in_the_project(env):
    state = env.approved_theme()
    schema = SchemaRegistry(env.dsn).latest_released(schema_id_for(state["taxonomy_id"], 1))
    refs = {}
    for name, theme_id in (("main", "tax_main:1"), ("grid_v1", "tax_grid:1"), ("grid_v2", "tax_grid:2")):
        copy = SchemaRegistry(env.dsn).save(schema.model_copy(update={"schema_id": f"sch_other_{name}"}))
        SchemaRegistry(env.dsn).release(copy.schema_id, copy.version)
        refs[name] = SchemaRef(schema_id=copy.schema_id, version=copy.version)
        argus.add_to_project("themes", argus.ProjectSource(kind="theme", id=theme_id, label=name, schema_ref=refs[name]), "ben")
        take_theme("themes", theme_id, "ben")
    project = get_project("themes")
    assert (project.source_schema_ref, [a.source_schema_ref for a in project.addons]) == (refs["main"], [refs["grid_v2"]])


def test_an_approved_activity_box_becomes_an_activity_of_the_next_version_too(env):
    env.model = _Model([ProposedBox(kind="activity", name="Stack repair", definition="Repairs stacks.", why="Asked for.", synonyms=["stack service"])])
    state = env.new_theme()
    env.decide(state, "Stack repair", "approve")
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    env.judge(state, "approve")
    repair = env.taxonomies.get(state["taxonomy_id"], 1).theme.activities[1]
    assert (repair.name, repair.out_of_scope_description, repair.seed_keywords) == ("Stack repair", "Operating electrolysers", ["Stack repair", "stack service"])

    env.model = _Model([])
    v2 = env.propose(env.call("POST", f"{at(state)}/versions", {"instruction": "Add membranes"}, 201))
    assert (v2["version"], v2["boxes"], v2["boxes_open"], v2["not_in_theme"]) == (2, 2, 0, ["Operating electrolysers"])
    assert "Add membranes" in env.model.prompts[0]
    assert [(t["version"], t["status"]) for t in env.call("GET", "/themes")] == [(1, "approved"), (2, "draft")]
    assert env.call("POST", f"{at(v2)}/versions", {"instruction": "x"}, 409)["detail"].startswith("Only an approved theme")
    again = env.call("POST", f"{at(state)}/versions", {"instruction": "x"}, 409)["detail"]  # a second person was slower
    assert again == "Version 2 has been started already. Work on that one."


def test_the_search_words_of_a_stated_activity_reach_its_box_and_the_run(env):
    env.model = _Model(search_words=[
        ActivityWords(activity="electrolyser manufacturing ", words=["electrolyser", "electrolyzer", "electrolyser", " ", "水電解"]),
        ActivityWords(activity="No such box", words=["nothing"])])
    state = env.approved_theme()
    assert env.boxes(state)["Electrolyser manufacturing"]["synonyms"] == ["electrolyser", "electrolyzer", "水電解"]
    activity = env.taxonomies.get(state["taxonomy_id"], 1).theme.activities[0]
    assert activity.seed_keywords == ["Electrolyser manufacturing", "electrolyser", "electrolyzer", "水電解"]


def test_search_words_are_added_without_cutting_the_ones_that_are_there(env):
    first = [f"word{n}" for n in range(15)]
    env.model = _Model(search_words=[ActivityWords(activity="Electrolyser manufacturing (BusinessActivity)", words=first)])
    state = env.new_theme()
    env.model = _Model([], search_words=[ActivityWords(activity="Electrolyser manufacturing", words=["word3", *(f"more{n}" for n in range(25))])])
    env.propose(state)
    words = env.boxes(state)["Electrolyser manufacturing"]["synonyms"]
    assert words == [*first, *(f"more{n}" for n in range(20))]
    env.model = _Model([])
    env.propose(state)
    assert env.boxes(state)["Electrolyser manufacturing"]["synonyms"] == words


def test_a_company_whose_report_no_model_read_says_so(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "SAP": ("no_search_word", False)})
    assert {r["name"]: (r["rating"], r["not_read"]) for r in env.call("GET", f"{at(state)}/ratings")} == {
        "Nel ASA": ("High", None), "SAP": ("None", "no_search_word")}
    assert {r["name"]: r["not_read"] for r in env.call("GET", f"{at(state)}/run")["rows"]} == {"Nel ASA": None, "SAP": "no_search_word"}


def test_extending_a_graph_copies_its_approved_boxes_and_leaves_the_original(env):
    base = env.approved_theme()
    env.model = _Model([ProposedBox(kind="material", name="Nickel", definition="A metal.", why="Asked for.", links_to=["PEM electrolyser"])])
    body = {"name": "Hydrogen materials", "taxonomy_id": base["taxonomy_id"], "version": 1, "instruction": "Catalysts"}
    state = env.propose(env.call("POST", "/themes/extend", body, 201))
    assert (state["name"], state["version"], state["boxes"], state["boxes_open"]) == ("Hydrogen materials", 1, 5, 1)
    assert state["taxonomy_id"] != base["taxonomy_id"] and "Hydrogen materials" in env.boxes(state)
    assert env.call("GET", at(base))["boxes"] == 4


# --- step 4 ------------------------------------------------------------------------------------------------------


def _store_document(dsn: str, company_id: str, title: str, doc_type: str = "10-K") -> None:
    with transaction(dsn) as session:
        session.add(Document(doc_id=f"doc-{company_id}-{title}", company_id=ensure_universe_company(session, company_id), universe_id=company_id,
                             doc_type=doc_type, title=title, content_key=title))


def test_the_company_list_says_who_is_read_who_has_a_result_and_who_has_no_filing(env):
    state = env.approved_theme()
    assert env.call("GET", f"{at(state)}/companies")["rows"] == []
    _store_document(env.dsn, "NEL", "Annual report 2025")
    _store_document(env.dsn, "GHS", "Court filing 2025")
    env.finished_run(state, {"NEL": ("pure_play", False)})
    listed = env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2", "sectors": ["Industrials"]})
    assert (listed["total"], listed["sectors"], listed["regions"]) == (4, ["Industrials", "Technology"], ["EM / RoW", "Europe"])
    assert [(r["company_id"], r["filing"], r["action"]) for r in listed["rows"]] == [
        ("NEL", "Annual report 2025", "has_result"), ("GHS", "Court filing 2025", "read"), ("SUN", None, "missing")]
    assert env.call("GET", f"{at(state)}/companies") == listed  # the choice is kept

    with transaction(env.dsn) as session:  # a filing that came in after the rating
        session.scalar(select(Document).where(Document.universe_id == "NEL")).first_seen_at = "2099-01-01T00:00:00+00:00"
    row = env.call("GET", f"{at(state)}/companies")["rows"][0]
    assert (row["action"], row["new_filing"]) == ("read", True)
    assert env.call("GET", at(state))["next_text"] == "1 new filing: check the list again"


def test_a_company_with_a_result_is_not_offered_again_under_its_other_id(env, monkeypatch):
    state = env.approved_theme()
    _store_document(env.dsn, "NEL", "Annual report 2025")
    with transaction(env.dsn) as session:
        session.add(CompanyIdentifier(company_id=ensure_universe_company(session, "NEL"), scheme="UNIVERSE", value="ISIN_NO0010081235"))
    env.finished_run(state, {"NEL": ("pure_play", False)})
    monkeypatch.setattr(router, "source_companies", lambda *_: [CompanyRef(company_id="ISIN_NO0010081235", name="Nel ASA"), REFS[1]])
    rows = env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2"})["rows"]
    assert [(r["company_id"], r["action"]) for r in rows] == [("ISIN_NO0010081235", "has_result"), ("GHS", "missing")]


def test_ratings_that_are_all_none_cannot_be_submitted_and_the_reason_says_so(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("none", False)})
    assert env.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"] == "Every company is rated None, so there is nothing to submit."


def test_an_uploaded_report_shows_in_the_row_before_a_run_has_stored_it(env, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "documents_dir", tmp_path)
    _store_document(env.dsn, "GHS", "Annual report 2019")
    state = env.approved_theme()
    env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2"})

    def filing() -> str:
        return next(r["filing"] for r in env.call("GET", f"{at(state)}/companies")["rows"] if r["company_id"] == "GHS")

    upload = tmp_path / "GHS" / "10-K" / "annual-report-2025.pdf"
    upload.parent.mkdir(parents=True)
    upload.write_bytes(b"%PDF")
    os.utime(upload, (0, 0))  # the file the stored report came from is older than its entry
    assert filing() == "Annual report 2019"
    os.utime(upload)
    assert filing() == "annual-report-2025.pdf"


def test_a_company_known_only_by_its_id_is_found_at_the_sec_and_a_proxy_statement_is_no_report(env, monkeypatch):
    lilly, apple = CompanyRef(company_id="isin_US5324571083", name="Eli Lilly"), CompanyRef(company_id="isin_US0378331005", name="Apple")
    monkeypatch.setattr(router, "source_companies", lambda *_: [lilly, apple])
    with transaction(env.dsn) as session:
        session.add(CompanyIdentifier(company_id=ensure_universe_company(session, lilly.company_id), scheme="CIK", value="0000059478"))
    _store_document(env.dsn, apple.company_id, "Annual report 2024")
    _store_document(env.dsn, apple.company_id, "Apple statement", "other")
    _store_document(env.dsn, apple.company_id, "Apple DEF 14A", "DEF-14A")
    _store_document(env.dsn, lilly.company_id, "Lilly DEF 14A", "DEF-14A")
    state = env.approved_theme()
    rows = env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2"})["rows"]
    assert [(r["name"], r["filing"], r["action"]) for r in rows] == [
        ("Eli Lilly", "Annual report from the SEC", "read"), ("Apple", "Annual report 2024", "read")]


def test_a_run_starts_only_for_listed_companies_of_an_approved_theme(env):
    draft = env.new_theme()
    assert env.call("POST", f"{at(draft)}/run", {"company_ids": ["NEL"]}, 409)["detail"] == "The theme is not approved yet."
    state = env.approved_theme()
    env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2"})
    assert "Not in the chosen list: XYZ" in env.call("POST", f"{at(state)}/run", {"company_ids": ["XYZ"]}, 422)["detail"]
    view = env.call("POST", f"{at(state)}/run", {"company_ids": ["NEL", "SUN"]}, 201)
    assert [(r["name"], r["status"]) for r in view["rows"]] == [("Nel ASA", "waiting"), ("Sungrow", "waiting")]
    assert view["state"] == "running" and env.call("GET", at(state))["next_text"] == "The run reads the filings"


def test_an_unclear_company_is_decided_as_a_whole_and_can_be_undone(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "GHS": ("significant", True)}, failed=("SUN",))
    view = env.call("GET", f"{at(state)}/run")
    assert [(r["company_id"], r["status"], r["rating"]) for r in view["rows"]] == [("NEL", "done", "High"), ("GHS", "unclear", "Medium"), ("SUN", "failed", None)]
    assert view["rows"][2]["error"] == "The PDF has no readable text"
    assert env.call("GET", at(state))["next_text"] == "Decide 1 company"
    assert env.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"] == "1 unclear assignments are still to decide."
    assignment = f"{at(state)}/companies/GHS/assignment"
    env.call("POST", assignment, {"decision": "left_out"})
    assert [(r["company_id"], r["rating"], r["verdict"], r["decision"]) for r in env.call("GET", f"{at(state)}/ratings")] == [("NEL", "High", "include", None), ("GHS", "None", "exclude", "left_out")]
    assert env.call("POST", assignment, {"decision": "open"})["ratings"]["unclear"] == 1
    assert env.call("POST", assignment, {"decision": "belongs"})["ratings"] | {"reason": None} == {
        "state": "draft", "submitted_by": None, "reason": None, "rated": 2, "unclear": 0, "unclear_levels": 0, "clear_open": 1, "points_open": 0, "submission": None, "sent_at": None,
        "sent_count": 0, "values_open": 0}
    env.call("POST", f"{at(state)}/companies/NEL/assignment", {"decision": "belongs"}, 409)


def test_a_company_that_was_left_out_has_no_rating_even_with_another_sure_activity(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "SAP": ("minor", True)}, also_sure="SAP")
    env.call("POST", f"{at(state)}/ratings/SAP/correction", {"rating": "Medium", "reason": "Before the decision"})
    env.call("POST", f"{at(state)}/companies/SAP/assignment", {"decision": "left_out"})
    env.call("POST", f"{at(state)}/ratings-submit")
    env.user = BEN
    assert env.judge(state, "ratings-approve")["ratings"]["rated"] == 1
    assert [r["company_id"] for r in env.call("POST", f"{at(state)}/export", {})["rows"]] == ["NEL"]


def test_a_company_without_a_report_is_not_read_and_has_no_rating(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "SAP": ("no_documents", False)})
    assert [(r["company_id"], r["status"], r["rating"]) for r in env.call("GET", f"{at(state)}/run")["rows"]] == [("NEL", "done", "High"), ("SAP", "no_report", None)]
    assert [r["company_id"] for r in env.call("GET", f"{at(state)}/ratings")] == ["NEL"]


def test_an_undecided_company_of_an_earlier_run_can_still_be_decided(env):
    state = env.approved_theme()
    env.finished_run(state, {"GHS": ("significant", True), "SAP": ("minor", True)})
    env.finished_run(state, {"NEL": ("pure_play", False)}, failed=("SAP",))  # SAP was read again and failed

    def shown(part: str) -> list[tuple[str, str]]:
        return [(r["company_id"], r["status"]) for r in env.call("GET", f"{at(state)}/run")[part]]

    assert (shown("rows"), sorted(shown("earlier"))) == ([("NEL", "done"), ("SAP", "failed")], [("GHS", "unclear"), ("SAP", "unclear")])
    for company_id in ("GHS", "SAP"):
        env.call("POST", f"{at(state)}/companies/{company_id}/assignment", {"decision": "belongs"})
    assert sorted(shown("earlier")) == [("GHS", "belongs"), ("SAP", "belongs")]
    assert env.call("POST", f"{at(state)}/ratings-submit")["ratings"]["state"] == "in_review"


def test_a_stored_result_without_a_date_counts_from_its_run(env):
    state = env.approved_theme()
    run_id = env.finished_run(state, {"NEL": ("pure_play", False)})
    match = env.runs.read_results(run_id)[0]["company_matches"][0]
    del match["generated_at"]
    old = JobManager(env.runs).create_run("theme", {"taxonomy_id": state["taxonomy_id"], "taxonomy_version": state["version"]}, 1, companies=REFS[:1])
    env.runs.append_result(old.run_id, {"company_id": "NEL", "company_matches": [match]})
    JobManager(env.runs).finish_run(old.run_id)
    assert [r["rated_at"] for r in env.call("GET", f"{at(state)}/ratings")] == [env.runs.load_manifest(old.run_id).created_at]
    assert env.call("GET", "/themes")


def test_a_refusal_of_the_model_service_is_told_in_plain_words(env):
    state = env.approved_theme()
    run_id = env.finished_run(state, {"NEL": ("pure_play", False)}, failed=("SUN",))
    env.runs.append_error(run_id, {"key": "SUN", "error": "500 Internal Server Error. {'message': 'x', 'status': 'Internal'}"})
    assert env.call("GET", f"{at(state)}/run")["rows"][1]["error"] == "The model service did not answer. Try it again later."


def test_a_run_that_read_no_company_leads_back_to_the_companies(env):
    state = env.approved_theme()
    env.finished_run(state, {"SAP": ("no_documents", False)})
    told = env.call("GET", at(state))
    assert (told["next_step"], told["next_text"]) == ("search", "No company has a result yet: check the run")


# --- step 5 ------------------------------------------------------------------------------------------------------


def test_ratings_go_through_correction_four_eyes_export_and_the_project(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "GHS": ("minor", False), "SAP": ("none", False)})
    first = env.call("GET", f"{at(state)}/ratings")[0]
    assert first["source"] == {"quote": "We make electrolysers.", "title": "report.pdf", "page": 3, "url": "/api/documents/NEL/10-K/report.pdf/raw"}
    env.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "Medium", "reason": "Only a part", "non_public": True})
    row = env.call("GET", f"{at(state)}/ratings")[0]
    assert (row["rating"], row["correction"]) == ("Medium", {"before": "High", "reason": "Only a part", "by": "ana", "non_public": True})
    env.call("POST", f"{at(state)}/export", {}, 409)
    env.call("POST", f"{at(state)}/ratings-submit")
    env.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "High", "reason": "x"}, 409)
    env.judge(state, "ratings-approve", status=403)
    env.user = BEN
    state = env.judge(state, "ratings-send-back", reason="Check Nel")
    assert (state["ratings"]["state"], state["ratings"]["reason"]) == ("sent_back", "Check Nel")
    env.user = ANA
    assert env.call("POST", f"{at(state)}/ratings-submit")["ratings"]["reason"] is None
    env.call("POST", f"{at(state)}/ratings-take-back")
    env.call("POST", f"{at(state)}/ratings-submit")
    env.call("POST", f"{at(state)}/send", status=409)
    env.user = BEN
    state = env.judge(state, "ratings-approve")
    assert (state["ratings"]["state"], state["next_text"]) == ("approved", "Send to project Themes")

    public = env.call("POST", f"{at(state)}/export", {"audience": "public"})
    assert (public["redacted_count"], [r["company_id"] for r in public["rows"]]) == (1, ["NEL", "GHS"])
    assert "Medium" not in public["csv"] and "Medium" in env.call("POST", f"{at(state)}/export", {"audience": "internal"})["csv"]

    with transaction(env.dsn) as session:
        ids = {str(ensure_universe_company(session, c)) for c in ("NEL", "GHS")}
    state = env.call("POST", f"{at(state)}/send")
    waiting = get_project("themes")  # argus-project-screens AC-66: it waits until a person takes it
    assert (state["ratings"]["sent_count"], state["next_text"], waiting.universe, waiting.schema_ref) == (2, "Done", [], None)
    [source] = waiting.setup.sources  # argus-project-screens AC-29
    assert (source.kind, source.id, waiting.setup.themes_taken) == ("theme", f"{state['taxonomy_id']}:1", [])
    project = take_theme("themes", source.id, "ben")
    assert set(project.universe) == ids and all(UUID(i) for i in ids)
    assert project.source_schema_ref.schema_id == schema_id_for(state["taxonomy_id"], 1)
    assert set(source.company_ids) == ids == {r.company_id for r in source.ratings} and all(r.rated_at for r in source.ratings)
    env.call("POST", f"{at(state)}/send")  # a second time adds nothing
    again = get_project("themes")
    assert (again.universe, again.addons, again.setup.themes_taken) == (project.universe, [], [source.id])
    env.finished_run(state, {"NEL": ("minor", False)})  # argus-project-screens AC-100: a new run in Theme Lab changes nothing here
    assert {r.rating for r in get_project("themes").setup.sources[0].ratings} == {r.rating for r in source.ratings}


def test_submitted_ratings_do_not_change_until_they_are_taken_back(env):
    state = env.approved_theme()
    run_id = env.finished_run(state, {"NEL": ("pure_play", False), "GHS": ("minor", True)})
    env.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "belongs"})
    first = env.call("POST", f"{at(state)}/ratings-submit")["ratings"]["submission"]
    rows = env.call("GET", f"{at(state)}/ratings")
    item = next(i["item_key"] for i in env.runs.read_review_queue(run_id))
    submit_review(env.runs, run_id, item_key=item, decision="reject", principal=ANA, edited_value=None, comment="No")  # the older Match review
    assert env.call("GET", f"{at(state)}/ratings") == rows
    env.call("POST", f"{at(state)}/ratings-take-back")
    assert env.call("GET", f"{at(state)}/ratings") != rows  # a draft follows the decision
    env.call("POST", f"{at(state)}/ratings-submit")
    env.user = BEN
    assert "submitted again" in env.call("POST", f"{at(state)}/ratings-approve", {"submission": first}, 409)["detail"]
    assert env.judge(state, "ratings-approve")["ratings"]["rated"] == 1


def test_ratings_are_submitted_only_after_the_run(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False)})
    env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2"})
    env.call("POST", f"{at(state)}/run", {"company_ids": ["GHS"]}, 201)
    assert env.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"] == "The run is not finished, so the list is not complete."
    assert "going already" in env.call("POST", f"{at(state)}/run", {"company_ids": ["SUN"]}, 409)["detail"]


def test_a_company_that_belongs_needs_a_rating_before_the_submit(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "SAP": ("none", True)})
    env.call("POST", f"{at(state)}/companies/SAP/assignment", {"decision": "belongs"})
    assert "SAP. Correct their rating first." in env.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"]
    env.call("POST", f"{at(state)}/ratings/SAP/correction", {"rating": "Low", "reason": "A small line of business"})
    assert {r["company_id"]: r["verdict"] for r in env.call("GET", f"{at(state)}/ratings")}["SAP"] == "include"  # the correction counts
    assert env.call("POST", f"{at(state)}/ratings-submit")["ratings"]["rated"] == 2


def test_a_later_run_adds_to_the_list_and_opens_the_approved_ratings_again(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False)})
    env.call("POST", f"{at(state)}/ratings-submit")
    env.user = BEN
    env.judge(state, "ratings-approve")
    env.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2"})
    env.call("POST", f"{at(state)}/run", {"company_ids": ["GHS"]}, 201)
    after = env.call("GET", at(state))
    assert (after["ratings"]["state"], after["ratings"]["rated"]) == ("draft", 1)  # Nel's rating is still there


# --- the company reading (spec theme-company-reading) -----------------------------------------------------------------


def quote(text: str, found: bool = True, page: int | None = 3) -> dict:
    return {"quote": text, "passage_id": "p1", "found": found, "page": page}


def stored(low: float | None, high: float | None, check_low: float | None = None, check_high: float | None = None, risks=(), supported=True) -> dict:
    """A stored reading with these shares; each risk is (title, quote found, management text, management quote found, check's management_supported)."""
    items = [{"title": t, "text": f"{t}.", "evidence": quote(f"{t} quote", found), "management": m, "management_evidence": quote("We hedge.", m_found) if m else None}
             for t, found, m, m_found, _ in risks]
    return {"document": {"doc_id": "d1", "title": "Annual report", "url": "/api/documents/NEL/10-K/report.pdf/raw"},
            "draft": {"businesses": [{"name": "Electrolysers", "revenue": "71 million", "matches": "fully", "evidence": quote("Electrolysers 71")},
                                     {"name": "Gas", "revenue": "9 million", "matches": "no", "evidence": quote("Gas 9", False)}],
                      "share_low_pct": low, "share_high_pct": high, "calculation": "71 / 100", "risks": items, "opportunities": [],
                      "fossil_power_pct": 48, "fossil_power_evidence": quote("Coal and gas 48.0%")},
            "check": {"share_low_pct": check_low, "share_high_pct": check_high, "share_note": "Own sum.", "fossil_power_supported": True,
                      "items": [{"kind": "risk", "index": i, "supported": supported and found, "management_supported": ok, "note": ""}
                                for i, (_, found, _, _, ok) in enumerate(risks)]}}


def unclear_pair(env):
    """An approved theme with Alpha rated High (NEL) and Beta Unclear (GHS), both read."""
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False), "GHS": ("pure_play", False)}, readings={
        "NEL": stored(71, 78, 71, 78), "GHS": stored(61.3, 61.3, 38.1, 61.3)})
    return state


def test_a_reading_sets_the_level_and_shows_its_shares_and_counts(env):  # AC-9, AC-10, AC-45
    state = unclear_pair(env)
    rows = {r["company_id"]: r for r in env.call("GET", f"{at(state)}/ratings")}
    assert [(k, v["rating"], v["share_low"], v["share_high"], v["risks"], v["opportunities"]) for k, v in rows.items()] == [
        ("GHS", "Unclear", 38.1, 61.3, 0, 0), ("NEL", "High", 71, 78, 0, 0)]  # Unclear stands first
    plain = env.approved_theme()
    env.finished_run(plain, {"NEL": ("significant", False)})
    assert [(r["rating"], r["share_low"], r["share_high"], r["risks"], r["opportunities"]) for r in env.call("GET", f"{at(plain)}/ratings")] == [("Medium", None, None, None, None)]


def test_the_reading_of_a_company_shows_only_what_is_proven(env):  # AC-18, AC-19, AC-20, AC-21, AC-22
    state = env.approved_theme()
    risks = [("Copper", True, "Hedges copper.", True, True), ("Lost quote", False, None, True, True), ("Rejected", True, None, True, True),
             ("Quiet", True, None, True, True), ("Not proven", True, None, True, False), ("Management not found", True, "Hedges.", False, True)]
    reading = stored(71, 78, 71, 78, risks)
    reading["check"]["items"][2]["supported"] = False
    env.finished_run(state, {"NEL": ("pure_play", False)}, readings={"NEL": reading})
    got = env.call("GET", f"{at(state)}/ratings/NEL/reading")
    assert [(r["title"], r["management_state"], r["management"]) for r in got["risks"]] == [
        ("Copper", "stated", "Hedges copper."), ("Quiet", "not_mentioned", None), ("Not proven", "not_proven", None), ("Management not found", "not_proven", None)]
    assert got["risks_left_out"] == 2 and got["opportunities_left_out"] == 0
    assert got["risks"][0]["management_source"] == {"quote": "We hedge.", "title": "Annual report", "page": 3, "url": "/api/documents/NEL/10-K/report.pdf/raw"}
    assert [(b["name"], b["source"] is None) for b in got["businesses"]] == [("Electrolysers", False), ("Gas", True)]
    assert (got["share_low"], got["share_high"], got["fossil_power_pct"], got["calculation"], got["document"]["title"]) == (71, 78, 48, "71 / 100", "Annual report")
    env.finished_run(state, {"SAP": ("pure_play", False)})
    assert env.call("GET", f"{at(state)}/ratings/SAP/reading") is None  # a rating without a reading
    assert env.call("GET", f"{at(state)}/ratings/XYZ/reading", status=404)["detail"] == "This company has no rating yet."


def test_an_unclear_exposure_is_chosen_before_the_ratings_are_submitted(env):  # AC-23 to AC-27
    state = unclear_pair(env)
    assert env.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"] == "These companies have an unclear exposure: Green Hydrogen Systems. Correct it first."
    now = env.call("GET", at(state))
    assert (now["ratings"]["unclear_levels"], now["ratings"]["unclear"], now["next_step"], now["next_text"]) == (1, 0, "review", "Choose the exposure of 1 company")
    correction = f"{at(state)}/ratings/NEL/correction"
    assert env.call("POST", correction, {"rating": "Unclear", "reason": "Why"}, 422)["detail"] == "Unclear is not an exposure you can choose."
    beta = f"{at(state)}/ratings/GHS/correction"
    assert env.call("POST", beta, {"rating": "Unclear", "reason": "Why"}, 422)["detail"] == "Unclear is not an exposure you can choose."
    env.call("POST", beta, {"rating": "Medium", "reason": "Second reading is right"})
    assert env.call("POST", beta, {"rating": "Unclear", "reason": "Undo"})["ratings"]["unclear_levels"] == 1  # undoing it
    env.call("POST", beta, {"rating": "Medium", "reason": "Second reading is right"})
    assert env.call("POST", f"{at(state)}/ratings-submit")["ratings"]["state"] == "in_review"
    assert {r["company_id"]: r["rating"] for r in env.call("GET", f"{at(state)}/ratings")} == {"NEL": "High", "GHS": "Medium"}


def test_a_submitted_list_keeps_the_reading_it_was_submitted_with(env):  # AC-28
    state = unclear_pair(env)
    env.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "Low", "reason": "Because"})
    env.call("POST", f"{at(state)}/ratings-submit")
    env.finished_run(state, {"NEL": ("pure_play", False), "GHS": ("pure_play", False)}, readings={"NEL": stored(10, 12, 10, 12), "GHS": stored(5, 5)})
    assert env.call("GET", f"{at(state)}/ratings/NEL/reading")["share_low"] == 71


def test_the_export_ends_with_the_reading_of_each_company_and_leaves_it_out_when_public_and_non_public(env):  # AC-42, AC-43
    state = env.approved_theme()
    risks = [("Copper prices", True, "Hedges copper.", True, True), ("Quiet", True, None, True, True), ("Lost quote", False, None, True, True)]
    env.finished_run(state, {"NEL": ("pure_play", False), "GHS": ("minor", False), "SAP": ("pure_play", False)},
                     readings={"NEL": stored(70.96, 78, 71, 78, risks), "GHS": stored(10.04, 10.04, 10, 10)})
    env.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "Medium", "reason": "Private knowledge", "non_public": True})
    env.call("POST", f"{at(state)}/ratings-submit")
    env.user = BEN
    state = env.judge(state, "ratings-approve")
    rows = lambda audience: {r["company_id"]: r for r in csv.DictReader(io.StringIO(env.call("POST", f"{at(state)}/export", {"audience": audience})["csv"]))}  # noqa: E731
    cells = lambda row: [row[c] for c in ("share_low_pct", "share_high_pct", "coal_gas_power_pct", "risks", "opportunities")]  # noqa: E731
    assert list(rows("internal")["NEL"])[-7:] == ["share_low_pct", "share_high_pct", "coal_gas_power_pct", "risks", "opportunities", "links", "kind"]  # `links` came after: spec theme-lab-link-types; `kind` last: spec theme-lab-values
    internal = rows("internal")
    assert cells(internal["NEL"]) == ["71", "78", "48", "Copper prices (p. 3): Hedges copper. | Quiet (p. 3): not mentioned", ""]
    assert cells(internal["GHS"])[:3] == ["10", "10", "48"] and cells(internal["SAP"]) == ["", "", "", "", ""]
    public = rows("public")
    assert cells(public["GHS"]) == ["", "", "", "", ""] and cells(public["NEL"]) == cells(internal["NEL"])


def test_a_risk_title_that_starts_like_a_formula_stays_text_in_the_export(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("pure_play", False)}, readings={"NEL": stored(71, 78, 71, 78, [("=2+5 Formula", True, "Hedges copper.", True, True)])})
    env.call("POST", f"{at(state)}/ratings-submit")
    env.user = BEN
    state = env.judge(state, "ratings-approve")
    [row] = csv.DictReader(io.StringIO(env.call("POST", f"{at(state)}/export", {"audience": "internal"})["csv"]))
    assert row["risks"].startswith("'=2+5 Formula")


def test_a_match_a_reviewer_rejected_does_not_speak_for_a_company_with_a_reading(env):
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("significant", True)}, rejected_too="NEL", readings={"NEL": stored(60, 60, 60, 60)})
    [row] = env.call("GET", f"{at(state)}/ratings")
    assert (row["rating"], row["rationale"], row["decision"]) == ("High", "Because.", "belongs")  # the approved 0.6 match, not the rejected 0.9 one


def test_a_company_in_by_a_persons_decision_takes_the_level_of_its_reading(env):  # AC-16, AC-17, AC-47, AC-51, AC-52
    state = env.approved_theme()
    env.finished_run(state, {"NEL": ("none", True), "GHS": ("none", False)}, readings={"NEL": stored(60, 60, 60, 60), "GHS": stored(60, 60, 60, 60)})
    rows = lambda: {r["company_id"]: (r["rating"], r["decision"]) for r in env.call("GET", f"{at(state)}/ratings")}  # noqa: E731
    assert rows() == {"NEL": ("High", "open"), "GHS": ("None", None)}  # GHS: the match left it out, whatever the reading says
    assignment = f"{at(state)}/companies/NEL/assignment"
    env.call("POST", assignment, {"decision": "belongs"})
    assert rows()["NEL"] == ("High", "belongs")
    env.call("POST", assignment, {"decision": "left_out"})
    assert rows()["NEL"] == ("None", "left_out")
    env.call("POST", assignment, {"decision": "open"})
    assert rows()["NEL"] == ("High", "open")


def test_an_index_that_cannot_be_read_leaves_its_cell_empty_and_the_list_of_themes_loads(env, monkeypatch):
    env.state = env.approved_theme()
    env.call("PUT", f"{at(env.state)}/companies", {"source_id": "index:H2"})
    app.dependency_overrides[deps.get_portfolio_store] = lambda: SimpleNamespace(list_holders=list, list_portfolios=list)
    monkeypatch.setattr(router.rd_lab, "collect_universe_sources", lambda *_: SimpleNamespace(sources=[SimpleNamespace(source_id="index:H2", name="Mine")]))

    def index() -> list[tuple]:
        return [(t["source_name"], t["source_count"]) for t in env.call("GET", "/themes")]

    assert index() == [("Mine", len(REFS))]

    def broken(*_):
        raise ClientInputError("Row 1: company_id is required.")

    monkeypatch.setattr(router, "source_companies", broken)
    assert index() == [(None, None)]
