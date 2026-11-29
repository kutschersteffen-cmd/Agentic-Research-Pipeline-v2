"""The Agent screen's routes: the inbox, what waits on a person in the agent lanes (spec agent-panel-code-mode,
Phase 3), explorations and the plans drafted from them (Phases 4 and 6), and ask threads (Phase 7)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from arp import ask
from arp.agent import quant_loop
from arp.agent.explorations import ExplorationStore, NotDone, explore, plan_context, write_miniapp
from arp.api.auth import Principal, current_user
from arp.api.deps import get_reporting_store, get_run_store, settings_dep
from arp.api.routers import plans
from arp.api.routers.ask import ERROR_DETAIL, AskDeps, answer, ask_deps
from arp.api.routers.plans import plan_store
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.orchestration.ask_store import AskStore
from arp.orchestration.plan_planner import PlanRejected, draft_plan
from arp.orchestration.plan_store import PlanStore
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
    if req.thread_id is not None and not await run_in_threadpool(asks.is_thread, req.thread_id):
        raise HTTPException(404, THREAD_NOT_FOUND)
    history = await run_in_threadpool(asks.history, req.thread_id) if req.thread_id else []
    try:
        response = await answer(ask.AskRequest(question=req.question, history=history), d)
        stored = {"tool": response.tool, "standalone_question": response.standalone_question,
                  "response": response.model_dump(mode="json")}
    except Exception:  # noqa: BLE001 - answer() logged it in the audit store; the thread keeps the turn
        stored = {"error": ERROR_DETAIL}
    return await run_in_threadpool(lambda: asks.add(thread_id=req.thread_id, question=req.question,
                                                    asked_by=d.principal.user_id, **stored))


@router.get("/asks", response_model=list[AgentAsk])
def list_thread_asks(thread_id: str, asks: AskStore = Depends(ask_store)) -> list[dict]:
    """The thread's asks, oldest first."""
    if not asks.is_thread(thread_id):
        raise HTTPException(404, THREAD_NOT_FOUND)
    return asks.thread(thread_id)


@router.get("/ask-threads", response_model=list[AskThread])
def list_ask_threads(asks: AskStore = Depends(ask_store)) -> list[dict]:
    return asks.threads()


class ExplorationRequest(BaseModel):
    question: str = Field(min_length=1)
    tier: Literal["js", "python"] = "js"  # spec hardened-execution-sandbox: Tier A (workerd) or Tier B (Pyodide);
    # with max_turns >= 2 the tier of turn 1, later turns follow the model
    source_ask_id: str | None = None  # the ask whose `Explore` sent this question
    max_turns: int = 1  # 1..5, checked in the route (hardened-execution-sandbox Phase 0); 1 is the single-turn path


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
    if req.source_ask_id is not None and not await run_in_threadpool(AskStore(store.dsn).exists, req.source_ask_id):
        raise HTTPException(404, "ask not found")
    try:
        if req.max_turns > 1:
            return await quant_loop.explore(store, settings, req.question, principal, max_turns=req.max_turns,
                                            tier=req.tier, source_ask_id=req.source_ask_id)
        return await explore(store, settings, req.question, principal, source_ask_id=req.source_ask_id, tier=req.tier)
    except NotConfigured:
        raise
    except RuntimeError as exc:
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
        plan_id = await draft_plan(brief, get_llm_client(), plan_store_, context, check=plans._check_sources,
                                   source_exploration_id=found["id"])
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return await run_in_threadpool(plans.get_plan, plan_id, plan_store_)
