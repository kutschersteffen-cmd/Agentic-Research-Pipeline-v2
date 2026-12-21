"""The Agent screen's routes: the inbox, what waits on a person in the agent lanes (spec agent-panel-code-mode,
Phase 3), explorations and the plans drafted from them (Phases 4 and 6), and ask threads (Phase 7)."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from arp import ask
from arp.agent import quant_loop, turn_run, vote_summary
from arp.agent.explorations import ExplorationStore, NotDone, explore, plan_context, write_miniapp
from arp.agent.read_args import stored_portfolios, stored_themes
from arp.agent.router import JOB_ROUTES, TurnRouting, TurnStore, failed, run_read, system_prompt, try_fast_route, user_prompt
from arp.agent.skills import Skill, match_skill, skills
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, get_reporting_store, get_run_store, resolve, settings_dep
from arp.api.routers import desk, plans, refine
from arp.api.routers.ask import ERROR_DETAIL, AskDeps, answer, ask_deps
from arp.api.routers.plans import plan_store
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.db import models as m
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.job_runtime.jobs import enqueue
from arp.orchestration.ask_store import AskStore
from arp.orchestration.plan_planner import PlanRejected, draft_plan
from arp.orchestration.plan_store import PlanStore
from arp.platform.llm.base import LLMClient
from arp.platform.semantic.trust import TrustFloor
from arp.refine.turns import turn_out as refine_turn_out
from arp.research_desk.uploads import registry_entities
from arp.schemas.reporting import ReportStatus
from arp.storage.reporting_store import ReportingStore

router = APIRouter(prefix="/api/agent", tags=["agent"])


class InboxRow(BaseModel):
    kind: Literal["plan_approval", "step_review", "exploration", "storyline_review"]
    plan_id: str | None
    seq: int | None
    exploration_id: str | None
    report_id: str | None = None
    title: str
    href: str


def _step_href(call: dict, run_store: RunStore) -> str:
    """The review route for the call's run; a report's gate (its storyline) is on the Agent screen."""
    manifest = run_store.load_manifest(call["run_id"]) if call["run_id"] and call["kind"] != "report_render" else None
    if manifest is None:
        return f"#/agent/{call['plan_id']}"
    return f"#/review/{manifest.run_type}/{call['run_id']}"


def exploration_store(settings: Settings = Depends(settings_dep)) -> ExplorationStore:
    return ExplorationStore(require_dsn(settings))


@router.get("/inbox", response_model=list[InboxRow])
def inbox(store: PlanStore = Depends(plan_store), run_store: RunStore = Depends(get_run_store),
          explorations: ExplorationStore = Depends(exploration_store),
          reports: ReportingStore = Depends(get_reporting_store)) -> list[InboxRow]:
    """Draft plans, calls awaiting review, `done` explorations not yet accepted and Present storylines awaiting review,
    oldest first (a plan, an exploration or a report by its `created_at`, a call by its `started_at`). A plan's report
    has its `step_review` row only: one gate, one row."""
    rows = [(p["created_at"], InboxRow(kind="plan_approval", plan_id=p["id"], seq=None, exploration_id=None,
                                       title=p["brief"][:60], href=f"#/agent/{p['id']}"))
            for p in store.list() if p["status"] == "draft"]
    rows += [(c["started_at"], InboxRow(kind="step_review", plan_id=c["plan_id"], seq=c["seq"], exploration_id=None,
                                        title=f"{c['kind']} step {c['seq']}", href=_step_href(c, run_store)))
             for c in store.calls_awaiting_review()]
    rows += [(e["created_at"], InboxRow(kind="exploration", plan_id=None, seq=None, exploration_id=e["id"],
                                        title=e["question"][:60], href=f"#/agent/exploration/{e['id']}"))
             for e in explorations.list() if e["status"] == "done" and e["accepted_at"] is None]
    rows += [(datetime.fromisoformat(r.created_at), InboxRow(
        kind="storyline_review", plan_id=None, seq=None, exploration_id=None, report_id=r.report_id,
        title=f"Review storyline: {r.title}", href=f"#/agent/presentation/{r.report_id}"))
        for r in reports.list_reports() if r.presentation is not None and r.presentation.source_kind != "plan"
        and r.status == ReportStatus.STORYLINE_READY]
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


THREAD_NOT_FOUND = "ask thread not found"


def ask_store(store: PlanStore = Depends(plan_store)) -> AskStore:
    return AskStore(store.dsn)


class AgentAskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    thread_id: str | None = None


class AskPlanLink(BaseModel):
    plan_id: str
    brief: str
    status: str


class AskExplorationLink(BaseModel):
    exploration_id: str
    question: str
    status: str
    label: str


class AgentAsk(BaseModel):
    id: str
    thread_id: str
    question: str
    standalone_question: str | None
    tool: str | None
    response: ask.AskResponse | None
    error: str | None
    asked_by: str
    created_at: datetime
    plans: list[AskPlanLink]
    explorations: list[AskExplorationLink]


class AskThread(BaseModel):
    thread_id: str
    title: str
    status: Literal["answered", "failed"]
    created_at: datetime
    asks: int


@router.post("/asks", response_model=AgentAsk)
async def post_agent_ask(req: AgentAskRequest, asks: AskStore = Depends(ask_store), d: AskDeps = Depends(ask_deps)) -> dict:
    """One ask, stored in its thread (a new one without `thread_id`). A failed ask is stored and answered with 200."""
    if req.thread_id is not None and not await run_in_threadpool(asks.is_thread, req.thread_id, d.principal.user_id):
        raise HTTPException(404, THREAD_NOT_FOUND)
    history = await run_in_threadpool(asks.history, req.thread_id) if req.thread_id else []
    try:
        response = await answer(ask.AskRequest(question=req.question, history=history), d)
        stored = {"tool": response.tool, "standalone_question": response.standalone_question,
                  "response": response.model_dump(mode="json")}
    except HTTPException as exc:  # a refusal (no holdings grant) says so
        stored = {"error": str(exc.detail)}
    except Exception:  # noqa: BLE001 - answer() logged it in the audit store; the thread keeps the turn
        stored = {"error": ERROR_DETAIL}
    return await run_in_threadpool(lambda: asks.add(thread_id=req.thread_id, question=req.question,
                                                    asked_by=d.principal.user_id, **stored))


@router.get("/asks", response_model=list[AgentAsk])
def list_thread_asks(thread_id: str, asks: AskStore = Depends(ask_store), principal: Principal = Depends(current_user)) -> list[dict]:
    """The thread's asks, oldest first. A thread is its starter's: anyone else gets the not-found answer."""
    if not asks.is_thread(thread_id, principal.user_id):
        raise HTTPException(404, THREAD_NOT_FOUND)
    return asks.thread(thread_id)


@router.get("/ask-threads", response_model=list[AskThread])
def list_ask_threads(asks: AskStore = Depends(ask_store), principal: Principal = Depends(current_user)) -> list[dict]:
    """The caller's own threads."""
    return asks.threads(principal.user_id)


class ExplorationRequest(BaseModel):
    question: str = Field(min_length=1)
    tier: Literal["python"] = "python"  # the only code mode (spec agent-catalog-python-code-mode); "js" answers 422
    source_ask_id: str | None = None  # the ask whose `Explore` sent this question
    max_turns: int = 1  # 1..5, checked in the route (hardened-execution-sandbox Phase 0); 1 is the single-turn path
    skill: str | None = None  # optional skill id from `GET /api/agent/skills` (must allow the `code` route)


class SourceAsk(BaseModel):
    question: str
    thread_id: str


class ToolCall(BaseModel):
    capability_id: str
    args: Any
    result_bytes: int


class Turn(BaseModel):
    turn_index: int
    tier: Literal["js", "python"]
    code: str
    status: Literal["done", "failed", "timeout", "stopped"]
    artifact_id: str | None
    summary: Any
    error: str | None
    tool_calls: list[ToolCall]
    cost_usd: float


class Exploration(BaseModel):
    id: str
    question: str
    code: str
    status: Literal["done", "failed", "timeout", "stopped"]
    result: Any
    error: str | None
    tool_calls: list[ToolCall]
    model: str | None
    cost_usd: float
    created_at: datetime
    accepted_by: str | None
    accepted_at: datetime | None
    label: Literal["exploratory", "accepted"]
    source_ask_id: str | None
    source_ask: SourceAsk | None
    miniapp_html: str | None
    miniapp_asks: list[str] | None
    final_artifact_id: str | None = None  # spec hardened-execution-sandbox Slice 3: the multi-turn loop
    breach: str | None = None
    warnings: list[str] = []  # the run's (or the final turn's), e.g. non_finite_values_coerced_to_null
    turns: list[Turn] = []
    narrative: str | None = None
    narrative_unverified: list[float] = []


@router.post("/explorations", response_model=Exploration)
async def create_exploration(req: ExplorationRequest, store: ExplorationStore = Depends(exploration_store),
                             settings: Settings = Depends(settings_dep),
                             principal: Principal = Depends(current_user)) -> dict:
    """Runs the question's code in the sandbox; answers 200 with the stored exploration whether it ran or failed.
    A `source_ask_id` that names no ask answers 404 and runs nothing."""
    if not 1 <= req.max_turns <= quant_loop.MAX_TURNS:
        raise HTTPException(422, f"max_turns must be between 1 and {quant_loop.MAX_TURNS}")
    skill = _skill_or_404(req.skill)
    if skill is not None and "code" not in skill.routes:
        raise HTTPException(422, f"route code is not allowed by skill {skill.id}")
    if req.source_ask_id is not None and not await run_in_threadpool(AskStore(store.dsn).exists, req.source_ask_id):
        raise HTTPException(404, "ask not found")
    try:
        if req.max_turns > 1:
            return await quant_loop.explore(store, settings, req.question, principal, max_turns=req.max_turns,
                                            source_ask_id=req.source_ask_id, skill=skill)
        return await explore(store, settings, req.question, principal, source_ask_id=req.source_ask_id, skill=skill)
    except NotConfigured:
        raise
    except Exception as exc:  # noqa: BLE001 - RuntimeError, but also a ValidationError or gateway error after the clients' retries
        raise HTTPException(502, f"no code was written for this question: {exc}") from exc


@router.get("/explorations", response_model=list[Exploration])
def list_explorations(store: ExplorationStore = Depends(exploration_store)) -> list[dict]:
    """Every exploration, newest first."""
    return store.list()


@router.get("/explorations/{exploration_id}", response_model=Exploration)
def get_exploration(exploration_id: str, store: ExplorationStore = Depends(exploration_store)) -> dict:
    found = store.get(exploration_id)
    if found is None:
        raise HTTPException(404, "exploration not found")
    return found


@router.post("/explorations/{exploration_id}/accept", response_model=Exploration)
def accept_exploration(exploration_id: str, store: ExplorationStore = Depends(exploration_store),
                       principal: Principal = Depends(current_user)) -> dict:
    """A person accepts the exploration's result; its label becomes `accepted`. Only a `done` exploration has a result."""
    current = store.get(exploration_id)
    if current is None:
        raise HTTPException(404, "exploration not found")
    if current["status"] != "done":
        raise HTTPException(409, "only a done exploration can be accepted")
    found = store.accept(exploration_id, principal.user_id)
    if found is None:
        raise HTTPException(404, "exploration not found")
    return found


@router.post("/explorations/{exploration_id}/miniapp", response_model=Exploration)
async def create_miniapp(exploration_id: str, store: ExplorationStore = Depends(exploration_store),
                         settings: Settings = Depends(settings_dep)) -> dict:
    """"Show as mini-app" (and "Regenerate mini-app"): one model call writes a script-free page and follow-up questions
    for the done exploration's result, cleaned and stored on it."""
    try:
        found = await write_miniapp(store, settings, exploration_id)
    except NotDone:
        raise HTTPException(409, "only a done exploration can be shown as a mini-app") from None
    except NotConfigured:
        raise
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    if found is None:
        raise HTTPException(404, "exploration not found")
    return found


class ExplorationPlanRequest(BaseModel):
    brief: str | None = None  # missing, null or blank: the exploration's question


@router.post("/explorations/{exploration_id}/plan")
async def plan_from_exploration(exploration_id: str, req: ExplorationPlanRequest | None = None,
                                store: ExplorationStore = Depends(exploration_store),
                                plan_store_: PlanStore = Depends(plan_store)) -> dict:
    """"Turn into a plan…" (D9): the planner drafts a plan from an accepted exploration. The plan stays a draft, so
    nothing runs until a person approves it. Answers the plan as `GET /api/plans/{id}` does."""
    from arp.api.deps import get_llm_client

    found = await run_in_threadpool(store.get, exploration_id)
    if found is None:
        raise HTTPException(404, "exploration not found")
    if found["status"] != "done" or found["accepted_at"] is None:
        raise HTTPException(409, "only an accepted exploration can become a plan")
    brief = req.brief if req and req.brief and req.brief.strip() else found["question"]
    context = await run_in_threadpool(plans._context) + "\n\n" + plan_context(found)
    try:
        plan_id = await draft_plan(brief, get_llm_client(), plan_store_, context, check=plans._check_planned,
                                   source_exploration_id=found["id"])
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return await run_in_threadpool(plans.get_plan, plan_id, plan_store_)


# --- One turn with context: `POST /api/agent/turns` (spec agent-turn-router) -----------------------------------------


class TurnDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["deck", "rfp", "storyline"]
    id: str


class TurnContext(BaseModel):
    """What the person is looking at; ids are passed on as given, in the id space the screen uses."""

    model_config = ConfigDict(extra="forbid")
    workspace: Literal["home", "argus", "rd_lab", "transition", "stewardiq", "data_hub"]
    company_id: str | None = None
    run_id: str | None = None
    taxonomy_id: str | None = None
    document: TurnDocument | None = None


ThinkingLevel = Literal["minimal", "low", "medium", "high"]


class AgentTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    context: TurnContext
    thread_id: str | None = None
    trust_floor: TrustFloor = "accepted"
    skill: str | None = None  # a skill id from `GET /api/agent/skills` (spec agent-skills)
    max_turns: int | None = Field(default=None, ge=1, le=quant_loop.MAX_TURNS)
    thinking_level: ThinkingLevel | None = None


class AgentTurn(BaseModel):
    turn_id: str
    thread_id: str
    route: Literal["read", "code", "documents", "plan", "edit"]
    capability: str | None
    question: str
    standalone_question: str
    reason: str
    status: Literal["done", "running", "draft", "failed"]
    result: Any = None
    error: str | None = None
    exploration_id: str | None = None
    desk_chat_id: int | None = None
    desk_turn_id: int | None = None
    plan_id: str | None = None
    refine_turn_id: int | None = None
    skill: str | None = None
    narrative: str | None = None
    narrative_unverified: list[float] = []


class LazyLLM:
    """The model client, built on first use: a question the fast route answers needs no model key. It answers
    `complete_structured` like an `LLMClient`; `get()` is the real client, for the one check that needs its type."""

    def __init__(self, build: Callable[[], LLMClient]) -> None:
        self._build = build
        self._client: LLMClient | None = None

    def get(self) -> LLMClient:
        if self._client is None:
            self._client = self._build()
        return self._client

    async def complete_structured(self, **kwargs: Any):
        return await self.get().complete_structured(**kwargs)


def lazy_llm(request: Request) -> LazyLLM:
    return LazyLLM(lambda: resolve(request, get_llm_client))


def turn_store(settings: Settings = Depends(settings_dep)) -> TurnStore:
    return TurnStore(require_dsn(settings))


def _desk_key(company_id: str) -> str:
    """The Research Desk names a company by its key (its UNIVERSE id, e.g. NUE); a company page sends the company UUID."""
    by_uuid = {str(cid): key for cid, key, _ in registry_entities().values()}
    return by_uuid.get(company_id.lower(), company_id)


async def _documents(question: str, company_id: str | None, user: Principal) -> dict:
    """A Research Desk chat scoped to the company with a quick turn started; the caller is an analyst (`authorize`)."""
    if not company_id:
        return failed("documents needs context.company_id")
    try:
        chat = await run_in_threadpool(desk.create_chat, desk.DeskChatIn(title=question[:80]), user)
        key = await run_in_threadpool(_desk_key, company_id)
        scope = desk.DeskScopeIn(items=[desk.DeskScopeItemIn(kind="company", ref=key)])
        await run_in_threadpool(desk.put_scope, chat["id"], scope, user)
        started = await desk.post_turn(chat["id"], desk.DeskTurnIn(question=question, mode="quick"), user)
    except HTTPException as exc:
        return failed(str(exc.detail))
    return {"status": "running", "desk_chat_id": chat["id"], "desk_turn_id": started.turn_id}


def _skill_or_404(skill_id: str | None) -> Skill | None:
    if skill_id is None:
        return None
    found = next((s for s in skills() if s.id == skill_id), None)
    if found is None:
        raise HTTPException(404, "skill not found")
    return found


def _turn_skill(req: AgentTurnRequest) -> Skill | None:
    """The skill the request names, else the one its question matches, as an advisory one: ordinary words such as
    "engagement" must not refuse a question. With a document open the question is most likely an edit, which no skill
    allows, so a matched skill is not applied then."""
    if req.skill is not None:
        return _skill_or_404(req.skill)
    matched = None if req.context.document is not None else match_skill(req.question)
    return replace(matched, advisory=True) if matched else None


async def _edit(message: str, document: TurnDocument | None, user: Principal, reports: ReportingStore,
                run_store: RunStore, settings: Settings) -> dict:
    """Refine's own checks run: viewer, unknown document, a document that is not ready, a busy document."""
    if document is None:
        return failed("edit needs context.document")
    try:
        kind = refine._kind(document.kind)
        started = await refine.post_turn(refine.RefineTurnIn(message=message), kind=kind, user=await refine._editor(user),
                                         doc_id=refine._doc(document.id, kind), store=reports, run_store=run_store,
                                         settings=settings)
    except HTTPException as exc:
        return failed(str(exc.detail))
    return {"status": "running", "refine_turn_id": started.turn_id}


async def _with_vote_summary(outcome: dict[str, Any], routing: TurnRouting, question: str, llm: LLMClient | LazyLLM,
                             settings: Settings) -> dict[str, Any]:
    """A done read of the proxy votes, when a summary was asked for, gets the model-written `narrative`, written at the
    turn's Thinking level (`settings` are the turn's own)."""
    if (routing.route != "read" or routing.capability not in vote_summary.SUMMARY_CAPABILITIES or outcome.get("status") != "done"
            or not vote_summary.asked_for(question, routing.write_summary)):
        return outcome
    result = outcome["result"]
    payload = result.model_dump(mode="json") if isinstance(result, BaseModel) else result
    try:
        client = _summary_llm(llm, settings)
    except Exception:  # noqa: BLE001 - like a model error: the read's own answer stands, the turn stays done
        return {**outcome, "narrative": None, "narrative_unverified": []}
    return {**outcome, **await vote_summary.write_summary(client, question, payload)}


def _summary_llm(llm: LazyLLM | LLMClient, settings: Settings) -> LLMClient | LazyLLM:
    """The request's Gemini client, rebuilt when the turn picked another Thinking level; injected fakes in tests stay."""
    from arp.llm.factory import build_llm_client
    from arp.llm.gemini_client import GeminiClient

    real = llm.get() if isinstance(llm, LazyLLM) else llm
    if isinstance(real, GeminiClient) and real.thinking_level != settings.gemini_thinking_level:
        return build_llm_client(settings)
    return llm


def _router_llm(llm: LazyLLM | LLMClient, settings: Settings, thinking_level: ThinkingLevel | None = None) -> LLMClient:
    """Use the ultra-fast Gemini router model (default `gemini-4-hydrogen`, `minimal` thinking) in production; keep injected fakes in tests."""
    from arp.llm.factory import build_router_llm_client
    from arp.llm.gemini_client import GeminiClient

    if isinstance(llm, LazyLLM):
        llm = llm.get()

    target_thinking = thinking_level or settings.gemini_router_thinking_level
    if (
        isinstance(llm, GeminiClient)
        and settings.gemini_available
        and (llm.model != settings.agent_router_model or llm.thinking_level != target_thinking)
    ):
        return build_router_llm_client(settings, thinking_level=target_thinking)
    return llm


def _turn_settings(settings: Settings, thinking_level: ThinkingLevel | None) -> Settings:
    """Apply an explicit per-turn Gemini thinking level when the user picked one."""
    return settings.model_copy(update={"gemini_thinking_level": thinking_level}) if thinking_level else settings


@router.post("/turns", response_model=AgentTurn)
async def post_agent_turn(req: AgentTurnRequest, turns: TurnStore = Depends(turn_store),
                          llm: LazyLLM | LLMClient = Depends(lazy_llm), settings: Settings = Depends(settings_dep),
                          principal: Principal = Depends(current_user),
                          reports: ReportingStore = Depends(get_reporting_store),
                          run_store: RunStore = Depends(get_run_store)) -> dict:
    """Routes one question, with what the person is looking at, to a typed read, Python code, the Research Desk, a
    plan draft or an edit of the open document, and answers 200 with the stored turn whether it ran or failed. A code
    or plan turn answers `running` at once: `arp worker run` runs it and `GET /api/agent/turns/{id}` has the outcome."""
    from arp.platform import telemetry

    skill = _turn_skill(req)
    history: list[str] = []
    earlier: str | None = None
    if req.thread_id is not None:
        history = await run_in_threadpool(turns.history, req.thread_id, principal.user_id)
        if history is None:
            raise HTTPException(404, "thread not found")
        earlier = await run_in_threadpool(turns.earlier_summary, req.thread_id, principal.user_id)
    context = req.context.model_dump(exclude_none=True)
    effective_settings = _turn_settings(settings, req.thinking_level)
    with telemetry.span("agent.turn", workspace=req.context.workspace, user_id=principal.user_id, skill=req.skill):
        routing = try_fast_route(req.question, context, skill, history)
        if routing is None:
            try:
                router_client = _router_llm(llm, effective_settings, req.thinking_level)
                portfolios = await run_in_threadpool(stored_portfolios)
                themes = await run_in_threadpool(stored_themes, settings)
                routing, _usage = await router_client.complete_structured(
                    system=system_prompt(req.context.document is not None, skill),
                    prompt=user_prompt(req.question, context, history, earlier_summary=earlier,
                                       portfolios=portfolios, themes=themes),
                    output_model=TurnRouting)
            except NotConfigured:
                raise
            except Exception as exc:  # noqa: BLE001 - whatever the model call raised, nothing is stored
                raise HTTPException(502, "router model failed") from exc
    question = routing.standalone_question
    refusal = skill.refusal(routing.route, routing.capability) if skill else None
    if refusal is None and routing.route in JOB_ROUTES:
        return await _queue_turn(req, routing, skill, effective_settings, principal, turns, context)
    if refusal:
        outcome = failed(refusal)
    elif routing.route == "read":
        outcome = await _with_vote_summary(
            await run_in_threadpool(run_read, routing, context, req.trust_floor, principal), routing, req.question, llm,
            effective_settings)
    elif routing.route == "documents":
        outcome = await _documents(question, req.context.company_id, principal)
    else:
        outcome = await _edit(req.question, req.context.document, principal, reports, run_store, effective_settings)
    turn = _new_turn(req, routing, skill, outcome)
    await run_in_threadpool(turns.add, turn, principal.user_id, context)
    return turn


def _new_turn(req: AgentTurnRequest, routing: TurnRouting, skill: Skill | None, outcome: dict[str, Any]) -> dict:
    turn_id = str(uuid.uuid4())
    return AgentTurn(
        turn_id=turn_id, thread_id=req.thread_id or turn_id, route=routing.route,
        capability=routing.capability if routing.route == "read" else None, question=req.question,
        standalone_question=routing.standalone_question, reason=routing.reason, skill=skill.id if skill else None,
        **outcome).model_dump(mode="json")


async def _queue_turn(req: AgentTurnRequest, routing: TurnRouting, skill: Skill | None, settings: Settings,
                      principal: Principal, turns: TurnStore, context: dict[str, Any]) -> dict:
    """A `code` or `plan` turn: stored `running`, queued as an `agent_turn` job (`arp worker run` runs it) and answered
    at once; the client reads the outcome from `GET /api/agent/turns/{id}`."""
    turn = _new_turn(req, routing, skill, {"status": "running"})
    await run_in_threadpool(turns.add, turn, principal.user_id, context)
    params = turn_run.job_params(routing.route, turn["turn_id"], routing.standalone_question, principal, settings,
                                 max_turns=req.max_turns or 1, skill=skill)
    try:
        await run_in_threadpool(enqueue, turns.dsn, "agent_turn", params)
    except Exception as exc:  # noqa: BLE001 - nothing would ever end the turn, so it ends here
        outcome = failed(f"the turn could not be queued: {exc}")
        await run_in_threadpool(turns.finish, turn["turn_id"], outcome)
        return {**turn, **outcome}
    return turn


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"


def _stage_label(route: str, capability: str | None) -> str:
    if route == "read" and capability:
        return f"Reading {capability.replace('_', ' ')}…"
    if route == "code":
        return "Running analysis…"
    if route == "documents":
        return "Searching documents…"
    if route == "plan":
        return "Drafting plan…"
    return "Applying edit…"


def _extract_stream_text(outcome: dict[str, Any]) -> str:
    narrative = outcome.get("narrative")
    if isinstance(narrative, str) and narrative.strip():
        return narrative
    res = outcome.get("result")
    if isinstance(res, dict) and isinstance(res.get("answer_text"), str):
        return res["answer_text"]
    return ""


async def _dispatch_inline(routing: TurnRouting, req: AgentTurnRequest, context: dict[str, Any], skill: Skill | None,
                           settings: Settings, principal: Principal, reports: ReportingStore, run_store: RunStore,
                           llm: LLMClient | LazyLLM) -> dict[str, Any]:
    """The routes that answer in the request: a refusal, a read, the Research Desk and an edit."""
    refusal = skill.refusal(routing.route, routing.capability) if skill else None
    if refusal:
        return failed(refusal)
    if routing.route == "read":
        return await _with_vote_summary(
            await run_in_threadpool(run_read, routing, context, req.trust_floor, principal), routing, req.question, llm,
            settings)
    if routing.route == "documents":
        return await _documents(routing.standalone_question, req.context.company_id, principal)
    return await _edit(req.question, req.context.document, principal, reports, run_store, settings)


STREAM_POLL_SECONDS = 0.5


STREAM_MAX_SECONDS = 5 * 60


async def _wait_for_job_turn(turn_id: str, turns: TurnStore, user_id: str, route: str, label: str):
    """Yields a `status` event every second or so while the stored turn is `running`, for at most
    `STREAM_MAX_SECONDS` (the client then reads the turn with GET)."""
    deadline = time.monotonic() + STREAM_MAX_SECONDS
    ticks = 0
    while time.monotonic() < deadline:
        current = await run_in_threadpool(turns.get, turn_id, user_id)
        if current is None or current["status"] != "running":
            return
        await asyncio.sleep(STREAM_POLL_SECONDS)
        ticks += 1
        if ticks % 2 == 0:
            yield _sse("status", {"stage": "executing", "route": route, "label": label})


@router.post("/turns/stream")
async def stream_agent_turn(req: AgentTurnRequest, turns: TurnStore = Depends(turn_store),
                            llm: LazyLLM | LLMClient = Depends(lazy_llm), settings: Settings = Depends(settings_dep),
                            principal: Principal = Depends(current_user),
                            reports: ReportingStore = Depends(get_reporting_store),
                            run_store: RunStore = Depends(get_run_store)) -> StreamingResponse:
    """SSE streaming variant of `POST /api/agent/turns` emitting live `status`, `delta`, and final `done` events."""
    skill = _turn_skill(req)
    history: list[str] = []
    earlier: str | None = None
    if req.thread_id is not None:
        history = await run_in_threadpool(turns.history, req.thread_id, principal.user_id)
        if history is None:
            raise HTTPException(404, "thread not found")
        earlier = await run_in_threadpool(turns.earlier_summary, req.thread_id, principal.user_id)
    context = req.context.model_dump(exclude_none=True)
    effective_settings = _turn_settings(settings, req.thinking_level)

    async def events():
        yield _sse("status", {"stage": "routing", "label": "Routing question…"})
        routing = try_fast_route(req.question, context, skill, history)
        if routing is None:
            try:
                router_client = _router_llm(llm, effective_settings, req.thinking_level)
                portfolios = await run_in_threadpool(stored_portfolios)
                themes = await run_in_threadpool(stored_themes, settings)
                routing, _usage = await router_client.complete_structured(
                    system=system_prompt(req.context.document is not None, skill),
                    prompt=user_prompt(req.question, context, history, earlier_summary=earlier,
                                       portfolios=portfolios, themes=themes),
                    output_model=TurnRouting,
                )
            except Exception as exc:  # noqa: BLE001
                yield _sse("error", {"detail": f"router model failed: {exc}"})
                return

        yield _sse("status", {
            "stage": "executing",
            "route": routing.route,
            "capability": routing.capability,
            "label": _stage_label(routing.route, routing.capability),
        })
        refusal = skill.refusal(routing.route, routing.capability) if skill else None
        if routing.route in JOB_ROUTES and refusal is None:
            turn = await _queue_turn(req, routing, skill, effective_settings, principal, turns, context)
            if turn["status"] == "running":
                yield _sse("status", {"stage": "queued", "route": routing.route, "label": _stage_label(routing.route, None),
                                      "turn_id": turn["turn_id"], "thread_id": turn["thread_id"]})
                label = _stage_label(routing.route, None)
                async for event in _wait_for_job_turn(turn["turn_id"], turns, principal.user_id, routing.route, label):
                    yield event
                settled = await run_in_threadpool(turns.get, turn["turn_id"], principal.user_id)
                if settled is not None and settled["status"] == "running":
                    return  # still going: the client reads the turn with GET
                turn = settled or {**turn, **failed("the turn is gone")}
        else:
            outcome = await _dispatch_inline(routing, req, context, skill, effective_settings, principal, reports, run_store, llm)
            turn = _new_turn(req, routing, skill, outcome)
            await run_in_threadpool(turns.add, turn, principal.user_id, context)
        text = _extract_stream_text(turn)
        for i in range(0, len(text), 120):
            yield _sse("delta", {"text": text[i : i + 120]})
        yield _sse("done", turn)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class SkillOut(BaseModel):
    id: str
    description: str
    routes: list[str]
    capabilities: list[str]
    triggers: list[str] = []


@router.get("/skills", response_model=list[SkillOut])
def list_skills() -> list[Skill]:
    """The skills a turn may pick, sorted by id."""
    return skills()


class TurnThread(BaseModel):
    thread_id: str
    title: str
    workspace: str
    updated_at: str
    turns: int


@router.get("/turn-threads", response_model=list[TurnThread])
def list_turn_threads(turns: TurnStore = Depends(turn_store), principal: Principal = Depends(current_user)) -> list[dict]:
    """The signed-in person's `POST /api/agent/turns` threads, newest first, at most 50 (the Ask drawer's Chats)."""
    return turns.threads(principal.user_id)


def _settled(turn: dict) -> dict:
    """A documents or edit turn is stored as `running` and never written again: its state is the Research Desk's or
    Refine's turn, read here."""
    if turn["status"] != "running":
        return turn
    if turn.get("refine_turn_id") is not None:
        got = refine_turn_out(turn["refine_turn_id"])
        return {**turn, "status": got["status"], "error": got["error"]}
    if turn.get("desk_turn_id") is not None:
        with transaction() as s:
            desk_turn = s.get(m.DeskTurn, turn["desk_turn_id"])
            return turn if desk_turn is None else {**turn, "status": desk_turn.status, "error": desk_turn.error}
    return turn


@router.get("/turn-threads/{thread_id}", response_model=list[AgentTurn])
def get_turn_thread(thread_id: str, turns: TurnStore = Depends(turn_store),
                    principal: Principal = Depends(current_user)) -> list[dict]:
    found = turns.thread_turns(thread_id, principal.user_id)
    if found is None:
        raise HTTPException(404, "thread not found")
    return [_settled(t) for t in found]


@router.get("/turns/{turn_id}", response_model=AgentTurn)
def get_agent_turn(turn_id: str, turns: TurnStore = Depends(turn_store), principal: Principal = Depends(current_user)) -> dict:
    found = turns.get(turn_id, principal.user_id)
    if found is None:
        raise HTTPException(404, "turn not found")
    return _settled(found)


class TurnExportRequest(BaseModel):
    question: str = Field(min_length=1)
    route: str = "read"
    skill: str | None = None
    capability: str | None = None
    reason: str | None = None
    narrative: str | None = None
    narrative_unverified: list[float] = []
    result: Any = None
    allow_blocked: bool = False


@router.post("/turns/export-docx")
def export_turn_docx(req: TurnExportRequest, _principal: Principal = Depends(current_user)) -> Response:
    """Export an AgentTurn as a cleanly formatted executive Word (.docx) brief."""
    from arp.agent.export_docx import DisclosureBlockedError, render_turn_docx

    try:
        data = render_turn_docx(req.model_dump(), allow_blocked=req.allow_blocked)
    except DisclosureBlockedError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": str(exc),
                "scan": exc.scan.to_dict(),
            },
        ) from exc
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": 'attachment; filename="arp-executive-brief.docx"'},
    )
