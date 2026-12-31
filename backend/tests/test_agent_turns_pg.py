"""POST /api/agent/turns: one question with context, routed to a typed read, code, the Research Desk, a plan or an edit
(spec agent-turn-router). The routing model is scripted; the reads run against the empty test database."""
from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import replace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from arp.agent.explorations import ExplorationStore
from arp.agent.router import TurnRouting, TurnStore
from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import get_llm_client, settings_dep
from arp.api.main import app as main_app
from arp.api.routers import agent, refine
from arp.config import Settings, get_settings
from arp.core.errors import NotConfigured
from arp.db.agent_models import AgentThreadModel as Thread
from arp.db.agent_models import AgentTurnModel as Turn
from arp.db.engine import get_engine
from arp.job_runtime.jobs import run_now
from arp.orchestration.plan_store import PlanStore
from arp.platform.agent import catalog as cat
from arp.platform.semantic import query_engine as qe
from arp.runtime import job_handlers
from tests.plan_fixtures import planned, ref, step, universe
from tests.test_agent_explorations_pg import sandbox_service, standins  # noqa: F401  (fixtures)

FACTS = {"field_ids": ["scope1_emissions"]}


def routing(route="read", capability=None, args=None, standalone="s") -> TurnRouting:
    return TurnRouting(route=route, capability=capability, args=args, standalone_question=standalone, reason="r")


class ScriptedRouter:
    """Answers TurnRouting from a queue and PlanSteps from `plans`; keeps every routing call's system and prompt."""

    def __init__(self) -> None:
        self.routings: list[TurnRouting] = []
        self.plans: list = []
        self.calls: list[tuple[str, str]] = []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        from arp.platform.llm.base import LLMUsage

        if output_model is TurnRouting:
            self.calls.append((system, prompt))
            if not self.routings:
                raise RuntimeError("no routing scripted")
            return self.routings.pop(0), LLMUsage(input_tokens=1, output_tokens=1, provider="fake")
        return self.plans.pop(0), LLMUsage(input_tokens=1, output_tokens=1, provider="fake")


@pytest.fixture
def llm():
    return ScriptedRouter()


@pytest.fixture
def client(pg, standins, llm, monkeypatch):  # noqa: F811
    settings = Settings(standins_dir=standins, anthropic_api_key=None, gemini_api_key=None, sandbox_url="http://sandbox.test")
    monkeypatch.setattr(job_handlers, "current_planner_context", lambda: "")
    monkeypatch.setattr(job_handlers, "check_sources", lambda steps: [])
    monkeypatch.setattr(job_handlers, "build_llm_client", lambda settings: llm)  # the job builds its own client
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.exploration_store] = lambda: ExplorationStore(pg)
    app.dependency_overrides[agent.turn_store] = lambda: TurnStore(pg)
    app.dependency_overrides[agent.plan_store] = lambda: PlanStore(pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="analyst")
    client = TestClient(app)
    client.pg = pg
    return client


def run_agent_jobs(pg) -> None:
    """What `arp worker run` does: runs the queued `agent_turn` jobs."""
    with get_engine(pg).connect() as conn:
        ids = [r[0] for r in conn.execute(text("SELECT id FROM jobs WHERE kind = 'agent_turn' AND status = 'queued' ORDER BY id"))]
    asyncio.run(run_now(get_settings(), ids))


def ask(client, question="q", context=None, **extra):
    """POSTs a turn. A `code` or `plan` turn answers `running` and its job runs here; the answer is then the stored turn."""
    res = client.post("/api/agent/turns", json={"question": question, "context": context or {"workspace": "home"}, **extra})
    body = res.json()
    if res.status_code != 200 or body["status"] != "running" or body["route"] not in ("code", "plan"):
        return res
    run_agent_jobs(client.pg)
    return client.get(f"/api/agent/turns/{body['turn_id']}")


def test_a_read_returns_what_the_typed_endpoint_returns(client, llm):
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn = ask(client, "scope 1?").json()
    assert (turn["route"], turn["capability"], turn["status"], turn["error"]) == ("read", "query_facts", "done", None)
    assert turn["thread_id"] == turn["turn_id"]
    expected = qe.query_facts(qe.QueryFactsRequest(**FACTS), Principal(user_id="alice", name="alice", role="analyst"))
    assert turn["result"] == expected.model_dump(mode="json")


def test_the_context_company_and_the_trust_floor_fill_the_arguments(client, llm, monkeypatch):
    c1, x = "5e0c7f3a-0000-4000-8000-000000000001", "ISIN:DE0000000001"
    seen = []
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    monkeypatch.setitem(cat._CATALOG, "query_facts", replace(facts, handler=lambda req, who: seen.append(req.model_dump()) or {}))
    llm.routings = [routing(capability="query_facts", args=FACTS), routing(capability="query_facts", args={**FACTS, "company_ids": [x]})]
    ask(client, context={"workspace": "argus", "company_id": c1}, trust_floor="published")
    ask(client, context={"workspace": "argus", "company_id": c1})
    assert [(s["company_ids"], s["trust_floor"]) for s in seen] == [([c1], "published"), ([x], "accepted")]


@pytest.mark.parametrize("capability, error", [
    ("universe_build", "universe_build is not a read capability"),
    (None, "None is not a read capability"),
    ("nope", "nope is not a read capability"),
])
def test_only_read_capabilities_run(client, llm, capability, error):
    llm.routings = [routing(capability=capability, args={})]
    turn = ask(client).json()
    assert (turn["status"], turn["error"], turn["result"]) == ("failed", error, None)


def test_invalid_arguments_name_the_first_field(client, llm):
    llm.routings = [routing(capability="aggregate_holdings", args={})]
    turn = ask(client).json()
    assert turn["status"] == "failed"
    assert turn["error"].startswith("aggregate_holdings: metric_id:")


def test_a_refused_read_fails_with_the_endpoints_detail(client, llm):
    llm.routings = [routing(capability="aggregate_holdings", args={"portfolio_ids": ["p"], "metric_id": "no_such_metric"})]
    turn = ask(client).json()
    assert turn["status"] == "failed" and turn["error"]


def test_a_transition_plan_read_without_a_plan_says_so(client, llm):
    token = uuid.uuid4().hex
    llm.routings = [routing(capability="query_transition_plan", args={"company": f"zzz-{token}"})]
    turn = ask(client).json()
    assert turn["result"] == {"answer_text": f"No completed transition plan assessment includes zzz-{token}."}


def test_the_transition_plan_handler_returns_the_card_and_the_sentence(monkeypatch):  # AC-10
    from arp.ask import TransitionPlanCard
    from arp.platform.agent.catalog import catalog
    from arp.runtime.container import wire
    from arp.runtime.platform_capabilities import TransitionPlanQuery
    from arp.storage import factories

    wire()
    card = TransitionPlanCard.model_construct(company="Acme", run_id="r1")
    monkeypatch.setattr(factories, "get_run_store", lambda: "store")
    monkeypatch.setattr("arp.ask.newest_transition_plan",
                        lambda store, who, company: (card, f"{company}: newest transition plan assessment from x ({store})."))
    handler = next(c for c in catalog() if c.id == "query_transition_plan").handler
    got = handler(TransitionPlanQuery(company="Acme"), Principal(user_id="a", name="a", role="analyst"))
    assert (got["company"], got["run_id"]) == ("Acme", "r1")
    assert got["answer_text"].startswith("Acme: newest transition plan assessment")


def test_a_code_route_runs_the_standalone_question(client, llm, standins, sandbox_service):  # noqa: F811
    (standins / "model").mkdir(exist_ok=True)
    (standins / "model" / "QuantTurnAction.json").write_text(json.dumps([{"action": "run_code", "code": 'RESULT = {"n": 1}'}]))
    sandbox_service["reply"] = lambda body: {"status": "done", "result": {"n": 1}, "error": None}
    llm.routings = [routing("code")]
    turn = ask(client, "how many?").json()
    assert (turn["route"], turn["capability"], turn["status"], turn["result"]) == ("code", None, "done", {"n": 1})
    assert client.get(f"/api/agent/explorations/{turn['exploration_id']}").json()["result"] == {"n": 1}


def test_a_code_route_without_code_fails_the_turn(client, llm, standins):  # noqa: F811
    llm.routings = [routing("code")]
    turn = ask(client).json()
    assert turn["status"] == "failed" and turn["exploration_id"] is None
    assert turn["error"].startswith("no code was written for this question:")


def test_documents_needs_a_company_and_an_unknown_one_fails_with_the_desks_detail(client, llm):
    llm.routings = [routing("documents"), routing("documents")]
    assert ask(client).json()["error"] == "documents needs context.company_id"
    turn = ask(client, context={"workspace": "argus", "company_id": "NoSuchCo"}).json()
    assert (turn["status"], turn["error"], turn["desk_turn_id"]) == ("failed", "Unknown company: NoSuchCo", None)


def test_a_plan_route_stores_a_draft_and_a_rejected_plan_fails(client, llm, pg):
    llm.routings = [routing("plan"), routing("plan")]
    llm.plans = [planned(universe())] + [planned(step("x", "no_such_kind"))] * 3
    ok = ask(client).json()
    assert ok["status"] == "draft" and PlanStore(pg).get(ok["plan_id"])["status"] == "draft"
    bad = ask(client).json()
    assert (bad["status"], bad["plan_id"]) == ("failed", None) and bad["error"]


def test_edit_needs_a_document_and_an_unknown_one_fails_with_refines_detail(client, llm):
    llm.routings = [routing("edit"), routing("edit")]
    assert ask(client).json()["error"] == "edit needs context.document"
    turn = ask(client, context={"workspace": "home", "document": {"kind": "deck", "id": "nope"}}).json()
    assert (turn["status"], turn["error"], turn["refine_turn_id"]) == ("failed", "Report not found", None)


def test_the_edit_route_is_offered_only_with_a_document(client, llm):
    llm.routings = [routing("code")] * 2
    ask(client)
    ask(client, context={"workspace": "home", "document": {"kind": "deck", "id": "d"}})
    first, second = (system.splitlines() for system, _ in llm.calls)
    assert "Routes: read, code, documents, plan, act" in first and "Routes: read, code, documents, plan, act, edit" not in first
    assert "Routes: read, code, documents, plan, act, edit" in second


def test_the_prompt_lists_read_capabilities_and_the_context(client, llm):
    llm.routings = [routing("code")]
    ask(client, "qR", context={"workspace": "argus", "company_id": "C-R"})
    [(system, prompt)] = llm.calls
    lines = system.splitlines()
    assert any(line.startswith("query_facts: ") for line in lines)
    assert any(line.startswith("query_transition_plan: ") for line in lines)
    assert not any(line.startswith("universe_build: ") for line in lines)
    assert "qR" in prompt and '"company_id": "C-R"' in prompt


def test_turns_are_stored_per_user_and_threads_carry_the_last_five(client, llm):
    llm.routings = [routing("code", standalone=f"s{i}") for i in range(1, 8)]
    first = ask(client, "q1 R").json()
    for i in range(2, 7):
        ask(client, f"q{i} R", thread_id=first["thread_id"])
    seventh = ask(client, "q7 R", thread_id=first["thread_id"]).json()
    assert seventh["thread_id"] == first["thread_id"]
    prompt = llm.calls[-1][1]
    assert all(f"Q: q{i} R ->" in prompt for i in range(2, 7)) and "Q: q1 R ->" not in prompt
    assert client.get(f"/api/agent/turns/{first['turn_id']}").json() == first


def test_another_user_sees_neither_the_turn_nor_the_thread(client, llm):
    llm.routings = [routing("code")]
    turn = ask(client).json()
    client.app.dependency_overrides[current_user] = lambda: Principal(user_id="bob", name="bob", role="analyst")
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json() == {"detail": "turn not found"}
    assert ask(client, thread_id=turn["thread_id"]).json() == {"detail": "thread not found"}
    assert ask(client, thread_id=str(uuid.uuid4())).status_code == 404
    assert client.get(f"/api/agent/turns/{uuid.uuid4()}").status_code == 404


def test_a_failing_routing_model_is_502_and_stores_nothing(client, llm, pg):
    turn = ask(client)
    assert (turn.status_code, turn.json()) == (502, {"detail": "The model service did not answer."})  # spec nine-medium-ux-findings AC-30
    with Session(get_engine(pg)) as s:
        assert s.scalar(select(func.count()).select_from(Turn)) == 0 and s.scalar(select(func.count()).select_from(Thread)) == 0


@pytest.mark.parametrize("body", [
    {"question": "x" * 1001, "context": {"workspace": "home"}},
    {"question": "q", "context": {"workspace": "x"}},
    {"question": "q", "context": {"workspace": "home"}, "trust_floor": "x"},
    {"question": "q", "context": {"workspace": "home"}, "foo": 1},
])
def test_bad_bodies_are_422(client, body):
    assert client.post("/api/agent/turns", json=body).status_code == 422


def test_a_viewer_is_refused_before_any_routing(pg, llm):
    main_app.dependency_overrides.pop(authorize, None)
    main_app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer")
    main_app.dependency_overrides[get_llm_client] = lambda: llm
    try:
        res = TestClient(main_app).post("/api/agent/turns", json={"question": "q", "context": {"workspace": "home"}})
    finally:
        for dep in (current_user, get_llm_client):
            main_app.dependency_overrides.pop(dep, None)
    assert res.status_code == 403 and llm.calls == []


# --- Skills (spec agent-skills) ----------------------------------------------------------------------------------------

DISCOVERY = planned(universe(), step("d", "document_discovery", universe_run_id=ref("u")))


def test_the_skills_endpoint_lists_them_sorted_for_any_role(client):  # AC-1..3
    body = client.get("/api/agent/skills").json()
    assert [s["id"] for s in body] == [
        "capital-market-evidence",
        "cash-flow-effects",
        "company-valuation",
        "disclosure-pipeline",
        "engagement-dossier",
        "ic-committee-pack-storyline",
        "monthly-alert-triage",
        "pcaf-climate-attribution",
        "stewardship-case-study-draft",
        "theme-deep-dive",
        "transition-walk-vs-talk-audit",
        "value-chain-shock-modeling",
        "voice-portfolio-stewardship",
        "xbrl-extraction-reconciliation",
    ]
    dossier = next(s for s in body if s["id"] == "engagement-dossier")
    assert dossier["routes"] == ["read", "documents"]
    assert dossier["capabilities"] == ["query_stewardship", "query_facts", "query_transition_plan", "resolve_entities"]
    assert set(dossier) == {"id", "description", "routes", "capabilities", "triggers"}


def test_an_unknown_skill_is_404_before_any_routing(client, llm):  # AC-4
    res = ask(client, skill="nope")
    assert (res.status_code, res.json()) == (404, {"detail": "skill not found"}) and llm.calls == []


def test_a_skill_narrows_the_prompt_and_ends_it_with_its_instructions(client, llm):  # AC-5, AC-6
    llm.routings = [routing("code")] * 2
    ask(client, skill="engagement-dossier")
    ask(client)
    skilled, plain = (system for system, _ in llm.calls)
    lines = skilled.splitlines()
    assert "Routes: read, documents" in lines
    assert any(line.startswith("query_stewardship: ") for line in lines)
    assert not any(line.startswith("query_themes: ") for line in lines)
    head, _, instructions = skilled.partition("\n\nSkill engagement-dossier:\n")
    assert instructions.strip() and "Skill " not in head
    assert "Routes: read, code, documents, plan" in plain and "Skill " not in plain


def test_a_route_or_capability_outside_the_skill_fails_the_turn(client, llm):  # AC-7, AC-8
    llm.routings = [routing("code"), routing(capability="query_themes", args={}), routing("edit")]
    codes = [ask(client, skill="engagement-dossier").json() for _ in range(3)]
    assert [(t["status"], t["error"], t["skill"]) for t in codes] == [
        ("failed", "route code is not allowed by skill engagement-dossier", "engagement-dossier"),
        ("failed", "query_themes is not allowed by skill engagement-dossier", "engagement-dossier"),
        ("failed", "route edit is not allowed by skill engagement-dossier", "engagement-dossier")]
    assert codes[0]["exploration_id"] is None


def test_a_skill_matched_from_ordinary_words_adds_instructions_and_refuses_nothing(client, llm):  # S2-02
    llm.routings = [routing(capability="query_facts", args=FACTS), routing("documents")]
    question = "Which customer engagement metrics does SAP report?"  # "engagement" matches voice-portfolio-stewardship
    facts, docs = (ask(client, question).json() for _ in range(2))
    assert (facts["status"], facts["skill"]) == ("done", "voice-portfolio-stewardship")
    assert docs["error"] == "documents needs context.company_id"  # the route's own check, not the skill's refusal
    system = llm.calls[0][0]
    assert "Routes: read, code, documents, plan" in system and any(line.startswith("query_facts: ") for line in system.splitlines())
    assert "\n\nSkill voice-portfolio-stewardship:\n" in system


def test_a_listed_read_runs_as_without_a_skill(client, llm):  # AC-9
    llm.routings = [routing(capability="query_facts", args=FACTS)] * 2
    skilled = ask(client, skill="engagement-dossier").json()
    plain = ask(client).json()
    assert (skilled["status"], skilled["result"]) == ("done", plain["result"])


def test_documents_under_a_skill_keeps_its_own_checks(client, llm):  # AC-12a
    llm.routings = [routing("documents")]
    assert ask(client, skill="engagement-dossier").json()["error"] == "documents needs context.company_id"


def test_a_plan_step_outside_the_skill_is_rejected_twice_and_fails(client, llm):  # AC-10
    llm.routings = [routing("plan")]
    llm.plans = [planned(step("r", "report_render", source_ids=["x"]))] * 2
    turn = ask(client, skill="disclosure-pipeline").json()
    assert (turn["status"], turn["plan_id"]) == ("failed", None)
    assert "step report_render is not allowed by skill disclosure-pipeline" in turn["error"]


def test_a_plan_with_listed_steps_is_drafted_and_the_planner_sees_the_skill(client, llm, pg):  # AC-11, AC-12
    seen = []
    complete = llm.complete_structured

    async def spy(*, system, prompt, output_model, **kw):
        seen.append(prompt)
        return await complete(system=system, prompt=prompt, output_model=output_model, **kw)

    llm.complete_structured = spy
    llm.routings = [routing("plan")]
    llm.plans = [DISCOVERY]
    turn = ask(client, skill="disclosure-pipeline").json()
    assert turn["status"] == "draft" and PlanStore(pg).get(turn["plan_id"])["status"] == "draft"
    assert "Skill disclosure-pipeline:" in seen[-1]


def test_the_stored_turn_keeps_its_skill(client, llm):  # AC-13, AC-14
    llm.routings = [routing("code")] * 2
    skilled = ask(client, skill="theme-deep-dive").json()
    plain = ask(client).json()
    assert client.get(f"/api/agent/turns/{skilled['turn_id']}").json()["skill"] == "theme-deep-dive"
    assert plain["skill"] is None


def _company_with_universe_alias(pg, universe_id="RWE"):
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction

    with transaction() as s:
        return str(resolve(s, [(IdScheme.UNIVERSE, universe_id)], name="RWE AG", allow_create=True).company_id)


def _capture_facts(monkeypatch):
    seen = []
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    monkeypatch.setitem(cat._CATALOG, "query_facts", replace(facts, handler=lambda req, who: seen.append(req.model_dump()) or {}))
    return seen


def test_an_argus_universe_id_in_the_context_reaches_the_read_as_the_company_uuid(client, llm, pg, monkeypatch):  # AC-33
    uuid_ = _company_with_universe_alias(pg)
    seen = _capture_facts(monkeypatch)
    llm.routings = [routing(capability="query_facts", args=FACTS)] * 2
    ask(client, context={"workspace": "argus", "company_id": "RWE"})
    ask(client, context={"workspace": "argus", "company_id": "UNIVERSE:RWE"})
    assert [s["company_ids"] for s in seen] == [[uuid_], ["UNIVERSE:RWE"]]


def test_an_unknown_universe_id_still_fails_the_read(client, llm):  # AC-34
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn = ask(client, context={"workspace": "argus", "company_id": "NOPE"}).json()
    assert turn["status"] == "failed" and turn["error"] == 'No company matches "NOPE".'


def test_the_desk_scope_keeps_the_universe_id(client, llm, pg, monkeypatch):  # AC-35
    _company_with_universe_alias(pg)
    scopes = []

    async def fake_documents(question, company_id, user):
        scopes.append(company_id)
        return {"status": "done"}

    monkeypatch.setattr(agent, "_documents", fake_documents)
    llm.routings = [routing("documents")]
    ask(client, context={"workspace": "argus", "company_id": "RWE"})
    assert scopes == ["RWE"]


def test_a_company_uuid_reaches_the_desk_scope_as_its_desk_key(client, llm, pg, monkeypatch):  # agent check F4
    from types import SimpleNamespace

    from arp.api.routers import desk

    uuid_ = _company_with_universe_alias(pg)

    async def fake_post_turn(chat_id, body, user):
        return SimpleNamespace(turn_id=7)

    monkeypatch.setattr(desk, "post_turn", fake_post_turn)
    llm.routings = [routing("documents")]
    turn = ask(client, context={"workspace": "data_hub", "company_id": uuid_}).json()
    assert (turn["status"], turn["desk_turn_id"]) == ("running", 7)
    with Session(get_engine(pg)) as s:
        assert s.execute(text("SELECT ref FROM desk_scope WHERE chat_id = :c"), {"c": turn["desk_chat_id"]}).scalars().all() == ["RWE"]


def test_the_stored_turn_keeps_the_universe_id(client, llm, pg, monkeypatch):  # AC-36
    _company_with_universe_alias(pg)
    _capture_facts(monkeypatch)
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn_id = ask(client, context={"workspace": "argus", "company_id": "RWE"}).json()["turn_id"]
    with Session(get_engine(pg)) as s:
        body = s.scalars(select(Turn.body).where(Turn.turn_id == turn_id)).one()
    assert body["context"]["company_id"] == "RWE"


def test_company_names_the_model_wrote_resolve(client, llm, pg, monkeypatch):  # AC-37, agent-reads-by-name AC-6
    uuid_ = _company_with_universe_alias(pg)
    seen = _capture_facts(monkeypatch)
    llm.routings = [routing(capability="query_facts", args={**FACTS, "company_ids": ["RWE"]})]
    turn = ask(client, context={"workspace": "home"}).json()
    assert turn["status"] == "done" and [s["company_ids"] for s in seen] == [[uuid_]]


def test_names_that_match_nothing_fail_the_turn_with_the_reason(client, llm):  # agent-reads-by-name AC-5, AC-11
    wrong_metric = routing(capability="query_facts", args={"field_ids": ["emissions_scope"]})
    llm.routings = [wrong_metric, wrong_metric,  # an unknown metric is the model's mistake: it gets one more try
                    routing(capability="query_themes", args={"taxonomy_id": "Elektrolyseur"})]
    metric = ask(client).json()
    assert metric["status"] == "failed"
    assert metric["error"].startswith("unknown field or metric: emissions_scope. Metrics with a similar name: scope1_emissions (Scope 1 emissions), ")
    theme = ask(client).json()
    assert (theme["status"], theme["error"]) == ("failed", 'No theme matches "Elektrolyseur".')


def test_the_router_prompt_lists_the_stored_portfolios(client, llm, pg):  # agent-reads-by-name AC-12
    from arp.db.postgres_models import PortfolioModel
    from arp.db.session import transaction

    with transaction() as s:
        s.add(PortfolioModel(portfolio_id="portfolio_dax", name="DAX", tags=[]))
    llm.routings = [routing("code")]
    ask(client, "Which suppliers?")
    assert "\nPortfolios: portfolio_dax = DAX\n" in llm.calls[-1][1] + "\n"


def as_user(client, user_id):
    client.app.dependency_overrides[current_user] = lambda: Principal(user_id=user_id, name=user_id, role="analyst")


def test_turn_threads_list_the_persons_own_threads_newest_first(client, llm, pg):  # AC-38
    llm.routings = [routing(capability="describe_ontology")] * 4
    first = ask(client, "a" * 100, {"workspace": "argus"}).json()
    ask(client, "second", {"workspace": "home"}, thread_id=first["turn_id"])
    other = ask(client, "other thread").json()
    as_user(client, "bob")
    ask(client, "bobs")
    as_user(client, "alice")
    threads = client.get("/api/agent/turn-threads").json()
    assert [t["thread_id"] for t in threads] == [other["turn_id"], first["turn_id"]]  # the other one was asked last
    assert threads[1]["title"] == "a" * 80 + "…" and threads[1]["workspace"] == "argus" and threads[1]["turns"] == 2
    assert threads[0]["title"] == "other thread"
    with Session(get_engine(pg)) as s:
        second = s.scalars(select(Turn.body).where(Turn.body["question"].astext == "second")).one()
    assert threads[1]["updated_at"] == second["created_at"]


def test_a_turn_thread_is_read_oldest_first_by_its_owner_only(client, llm):  # AC-39
    llm.routings = [routing(capability="describe_ontology")] * 2
    one = ask(client, "one").json()
    two = ask(client, "two", thread_id=one["turn_id"]).json()
    got = client.get(f"/api/agent/turn-threads/{one['turn_id']}")
    assert got.status_code == 200 and [t["turn_id"] for t in got.json()] == [one["turn_id"], two["turn_id"]]
    as_user(client, "bob")
    gone = client.get(f"/api/agent/turn-threads/{one['turn_id']}")
    assert (gone.status_code, gone.json()["detail"]) == (404, "thread not found")
    assert client.get("/api/agent/turn-threads").json() == []


# --- the 20 Dec audit's agent fixes (H7) ---------------------------------------------------------------

DOC = {"kind": "deck", "id": "r_1"}


def test_the_edit_route_hands_refine_the_real_settings(client, llm, monkeypatch):  # B2-C02
    seen = {}
    monkeypatch.setattr(refine, "_check_doc", lambda *a: None)
    monkeypatch.setattr(refine, "start_turn", lambda *a: 41)
    monkeypatch.setattr(refine, "schedule_job", lambda *a, **kw: seen.update(settings=kw["settings"]))
    llm.routings = [routing(route="edit", standalone="make slide 2 shorter")]
    turn = ask(client, "make slide 2 shorter", {"workspace": "argus", "document": DOC}).json()
    assert (turn["status"], turn["refine_turn_id"]) == ("running", 41)
    assert isinstance(seen["settings"], Settings)


def test_a_running_edit_turn_reads_as_the_refine_turns_state(client, llm, monkeypatch):  # B2-C10
    monkeypatch.setattr(refine, "_check_doc", lambda *a: None)
    monkeypatch.setattr(refine, "start_turn", lambda *a: 41)
    monkeypatch.setattr(refine, "schedule_job", lambda *a, **kw: None)
    llm.routings = [routing(route="edit")]
    turn = ask(client, "shorter", {"workspace": "argus", "document": DOC}).json()
    monkeypatch.setattr(agent, "refine_turn_out", lambda _id: {"status": "running", "error": None})
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["status"] == "running"
    monkeypatch.setattr(agent, "refine_turn_out", lambda _id: {"status": "failed", "error": "boom"})
    got = client.get(f"/api/agent/turns/{turn['turn_id']}").json()
    assert (got["status"], got["error"]) == ("failed", "boom")
    assert client.get(f"/api/agent/turn-threads/{turn['thread_id']}").json()[0]["status"] == "failed"


def test_a_model_error_that_is_not_a_runtime_error_is_a_failed_turn(client, llm, monkeypatch):  # B2-C04
    async def explore(*_a, **_kw):
        class Out(BaseModel):
            x: int
        Out.model_validate({"x": "nope"})  # the ValidationError both LLM clients raise after their retries

    monkeypatch.setattr(agent.loop, "explore", explore)
    llm.routings = [routing(route="code")]
    resp = ask(client, "compare")
    assert resp.status_code == 200
    turn = resp.json()
    assert turn["status"] == "failed" and turn["error"].startswith("no code was written")
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").status_code == 200  # the turn is stored


def test_an_engagement_question_needs_the_model_key_like_any_other(client, pg):  # F4-10, spec one-ask-loop: no fast route
    _company_with_universe_alias(pg)
    built = []

    def no_key():
        built.append(1)
        raise NotConfigured("ARP_GEMINI_API_KEY is not set")

    client.app.dependency_overrides[get_llm_client] = no_key
    with pytest.raises(NotConfigured):  # the request says what is missing
        ask(client, "Which companies had engagement milestones this year?", {"workspace": "stewardiq", "company_id": "RWE"})
    assert built == [1]


def test_a_matched_skill_is_not_applied_while_a_document_is_open():  # B2-C03
    open_doc = agent.AgentTurnRequest(question="Shorten the stewardship answer", context={"workspace": "argus", "document": DOC})
    plain = agent.AgentTurnRequest(question="Shorten the stewardship answer", context={"workspace": "argus"})
    explicit = agent.AgentTurnRequest(question="x", skill="nope", context={"workspace": "argus"})
    assert agent._turn_skill(open_doc) is None
    with pytest.raises(HTTPException):
        agent._turn_skill(explicit)
    assert plain.skill is None
