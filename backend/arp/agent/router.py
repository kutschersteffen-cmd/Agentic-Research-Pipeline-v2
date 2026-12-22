"""The agent turn router's shared parts (spec agent-turn-router): the routing model output, its prompts, the read
dispatch over the capability catalog and the stored turns and threads. The routes that need the API's helpers (documents,
edit) live in `arp/api/routers/agent.py`; code and plan run in `arp/agent/turn_run.py`."""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy import and_, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased

from arp.agent.read_args import ReadArgError, names_line, resolve_read_args, similar_metrics_suffix
from arp.agent.skills import ROUTE_ORDER, Skill
from arp.core.auth import Principal
from arp.db.agent_models import AgentThreadModel as Thread
from arp.db.agent_models import AgentTurnModel as Turn
from arp.db.companies import company_for
from arp.db.engine import get_engine
from arp.db.session import transaction
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, no_job_names
from arp.platform.agent.catalog import Capability, catalog
from arp.platform.semantic.metrics import InvalidAggregationError
from arp.platform.semantic.query_engine import (
    SemanticAccessError,
    SemanticQueryError,
    UnknownEntityError,
    UnknownMetricError,
    UnresolvedEntityReference,
    check_company_ids,
)

HISTORY_TURNS = 5
THREAD_TITLE_CHARS = 80
THREAD_LIST_LIMIT = 50
READ_LANES = ("sandbox", "router")
# What `POST /api/semantic/query/<name>` answers with a 403, 404 or 422: a failed turn carries the same text.
READ_ERRORS = (SemanticAccessError, InvalidAggregationError, UnresolvedEntityReference, UnknownMetricError,
               SemanticQueryError, UnknownEntityError)

SYSTEM = """\
You route one question about an investment research tool's data to one route. You never answer the question.

{routes}

read: one capability below answers the question; prefer it whenever one does. Set capability and args (leave out
company_ids and taxonomy_id when the context holds them).
In args, a company, portfolio, theme or metric may be given by its name; ARP resolves names to ids.
code: new analysis that no capability answers; Python code is written and run for it.
documents: what a company's reports or filings say (needs a company in the context).
plan: new data must be produced first (extraction, documents, a universe); a plan is drafted for a person to approve.
edit: change the open document (only when the context has one).

write_summary: set it when the question asks for a summary, overview, executive summary, Zusammenfassung or briefing.

standalone_question: the question rewritten so it reads on its own, using the context and the thread's earlier
questions. reason: one sentence on why this route.

Read capabilities, one per line as `<id>: <summary> <input JSON schema>`:
{capabilities}
"""


class TurnRouting(BaseModel):
    """The model's whole output: which route, for `read` which capability and its arguments."""

    route: Literal["read", "code", "documents", "plan", "edit"]
    capability: str | None = None
    args: dict[str, Any] | None = None
    standalone_question: str
    reason: str
    write_summary: bool = False


def _enum_values(spec: dict[str, Any], defs: dict[str, Any]) -> list[Any] | None:
    """The values of the enum an argument's schema is, or leads to through `anyOf` and `$ref`; `None` left out."""
    if "$ref" in spec:
        spec = defs.get(spec["$ref"].rsplit("/", 1)[-1], {})
    if "enum" in spec:
        return [v for v in spec["enum"] if v is not None]
    for member in spec.get("anyOf", []):
        if isinstance(member, dict) and (found := _enum_values(member, defs)) is not None:
            return found
    return None


def _compact_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip verbose JSON Schema metadata (titles, descriptions, defaults, $defs) so router prompts stay ~70% smaller."""
    props = schema.get("properties")
    if not isinstance(props, dict):
        return {}
    compact_props: dict[str, Any] = {}
    for name, spec in props.items():
        if not isinstance(spec, dict):
            continue
        enum = _enum_values(spec, schema.get("$defs", {}))
        if "enum" in spec:
            compact_props[name] = {"enum": spec["enum"]}
        elif enum is not None:
            compact_props[name] = {"enum": enum}
        elif "type" in spec:
            compact_props[name] = spec["type"]
        elif "anyOf" in spec:
            types = [s["type"] for s in spec["anyOf"] if isinstance(s, dict) and "type" in s and s["type"] != "null"]
            compact_props[name] = types[0] if len(types) == 1 else (types or "any")
        else:
            compact_props[name] = "any"
    out: dict[str, Any] = {"args": compact_props}
    if schema.get("required"):
        out["required"] = schema["required"]
    return out


def system_prompt(has_document: bool, skill: Skill | None = None) -> str:
    """With a skill: only its routes and read capabilities, plus compact schemas for <3s routing latency."""
    limit = skill.limited_capabilities if skill else None
    if skill is None or skill.advisory:
        routes = "Routes: read, code, documents, plan" + (", edit" if has_document else "")
    else:
        routes = "Routes: " + ", ".join(r for r in ROUTE_ORDER if r in skill.routes)
    reads = [f"{c.id}: {c.summary} {json.dumps(_compact_schema(c.input_model.model_json_schema()), separators=(',', ':'))}"
             for c in catalog() if _is_read(c) and (limit is None or c.id in limit)]
    prompt = SYSTEM.format(routes=routes, capabilities="\n".join(reads))
    return prompt if skill is None else prompt + skill.prompt_block()


_FORMAT_SUFFIX_RE = re.compile(r"\s*\[Output format:\s*[^\]]+\]\s*$", re.IGNORECASE)
_VOICE_RE = re.compile(r"\b(voice\s+ledger|fir\s+voice|voice\s+classif|l3\+|influence\s+level)\b", re.IGNORECASE)
_VOTE_RE = re.compile(r"\b(proxy\s+vot|how\s+have\s+we\s+voted|voting\s+(?:history|record|rationale|summary)|against\s+management|abstimmungs)\b", re.IGNORECASE)
_ENG_RE = re.compile(r"\b(engag(?:ed|ements?)|milestone|company\s+feedback|outreach|escalat)\b", re.IGNORECASE)
# On its own, "milestone" or "engaged" is ordinary English ("What milestone did Shell set?"); only these words alone mean StewardIQ engagements
_ENG_ALONE_RE = re.compile(r"\b(engagements?|company\s+feedback|outreach|escalat)", re.IGNORECASE)
_POLICY_RE = re.compile(r"\b(house\s+stance|our\s+stance|stewardship\s+(?:policy|statement|guideline))\b", re.IGNORECASE)


def try_fast_route(
    question: str,
    context: dict[str, Any],
    skill: Skill | None,
    history: list[str],
) -> TurnRouting | None:
    """0ms deterministic fast-path for unambiguous single-capability stewardship read queries (skips router LLM). Vote
    questions never take it: the model keeps their company, year and topic (spec ask-voting-answers)."""
    if history or context.get("document") is not None:
        return None
    clean_q = _FORMAT_SUFFIX_RE.sub("", question).strip()
    if not clean_q:
        return None

    def allowed(cap_id: str) -> bool:
        if skill is not None and not skill.advisory and ("read" not in skill.routes or cap_id not in skill.capabilities):
            return False
        return any(c.id == cap_id and _is_read(c) for c in catalog())

    has_voice = bool(_VOICE_RE.search(clean_q))
    has_vote = bool(_VOTE_RE.search(clean_q))
    has_eng = bool(_ENG_RE.search(clean_q))
    has_policy = bool(_POLICY_RE.search(clean_q))

    portfolio_id = context.get("portfolio_id")
    base_scope: dict[str, Any] = {"portfolio_id": portfolio_id} if portfolio_id else {}

    if has_voice and allowed("query_voice_ledger"):
        return TurnRouting(
            route="read", capability="query_voice_ledger",
            args={**base_scope, "audience": "external"},
            standalone_question=clean_q,
            reason="Fast-path deterministic route to FIR VOICE ledger (external-safe).",
        )
    if has_policy and not has_vote and not has_eng and allowed("query_stewardship_policy"):
        return TurnRouting(
            route="read", capability="query_stewardship_policy",
            args={"query": clean_q, "include_documents": True},
            standalone_question=clean_q,
            reason="Fast-path deterministic route to stewardship policy & approved library.",
        )
    if (has_eng and _ENG_ALONE_RE.search(clean_q) and not has_vote and not has_policy and context.get("company_id")
            and allowed("query_stewardship")):
        return TurnRouting(
            route="read", capability="query_stewardship",
            args={**base_scope, "include_activities": True},
            standalone_question=clean_q,
            reason="Fast-path deterministic route to stewardship engagements.",
        )
    return None


def user_prompt(question: str, context: dict, history: list[str], earlier_summary: str | None = None, *,
                portfolios: Sequence[tuple[str, str]] = (), themes: Sequence[tuple[str, str]] = ()) -> str:
    parts = [f"Today: {datetime.now(UTC).date().isoformat()}", f"Question: {question}", f"Context: {json.dumps(context)}",
             *filter(None, [names_line("Portfolios", portfolios), names_line("Themes", themes)])]
    if earlier_summary:
        parts.append(f"Earlier thread summary:\n{earlier_summary}")
    parts.append(f"Thread, oldest first:\n{chr(10).join(history) or '(none)'}")
    return "\n".join(parts)


def compact_earlier_turns(turns: list[dict]) -> str | None:
    """Deterministically compact turns older than `HISTORY_TURNS` into a brief structured memory block (routes,
    capabilities, referenced entities and produced exploration/plan ids) without replaying raw transcripts."""
    if not turns:
        return None
    routes = sorted({t["route"] for t in turns if t.get("route")})
    caps = sorted({t["capability"] for t in turns if t.get("capability")})
    companies = sorted({t.get("context", {}).get("company_id") for t in turns if t.get("context", {}).get("company_id")})
    taxonomies = sorted({t.get("context", {}).get("taxonomy_id") for t in turns if t.get("context", {}).get("taxonomy_id")})
    artifacts = [
        *(f"exploration:{t['exploration_id']}" for t in turns if t.get("exploration_id")),
        *(f"plan:{t['plan_id']}" for t in turns if t.get("plan_id")),
    ]
    lines = [f"{len(turns)} earlier turns; routes={', '.join(routes) or 'none'}"]
    if caps:
        lines.append(f"capabilities={', '.join(caps)}")
    if companies:
        lines.append(f"companies={', '.join(companies)}")
    if taxonomies:
        lines.append(f"taxonomies={', '.join(taxonomies)}")
    if artifacts:
        lines.append(f"artifacts={', '.join(artifacts[-10:])}")
    return "; ".join(lines)


def _is_read(cap: Capability | None) -> bool:
    return cap is not None and cap.effect == "read" and cap.lane in READ_LANES and cap.handler is not None


def failed(error: str) -> dict:
    """The outcome of a turn that did not run; `AgentTurn` defaults the other fields to None."""
    return {"status": "failed", "error": error}


def read_company_id(value: str) -> str:
    """The company id a read gets for the page's company (spec agent-turn-router D7): a UUID or typed id as it is, an
    Argus universe id as its company's UUID, anything else as it is (the capability then refuses it)."""
    try:
        check_company_ids([value])
        return value
    except UnresolvedEntityReference:
        pass
    with transaction() as session:
        found = company_for(session, universe_id=value.strip())
    return str(found) if found else value


def run_read(routing: TurnRouting, context: dict, trust_floor: str, who: Principal) -> dict:
    """Runs the routed read as the caller: `{status, result, error}`. The turn's company, taxonomy and trust floor
    fill the arguments the model left out."""
    cap = next((c for c in catalog() if c.id == routing.capability), None)
    if not _is_read(cap):
        return failed(f"{routing.capability} is not a read capability")
    args = dict(routing.args or {})
    fields = cap.input_model.model_fields
    if context.get("company_id") and "company_ids" in fields and args.get("company_ids") is None:
        args["company_ids"] = [read_company_id(context["company_id"])]
    if context.get("taxonomy_id") and "taxonomy_id" in fields and args.get("taxonomy_id") is None:
        args["taxonomy_id"] = context["taxonomy_id"]
    if "trust_floor" in fields:
        args["trust_floor"] = trust_floor
    try:
        args = resolve_read_args(cap.id, args, who)
    except ReadArgError as exc:
        return failed(str(exc))
    try:
        req = cap.input_model.model_validate(args)
    except ValidationError as exc:
        first = exc.errors()[0]
        return failed(f"{cap.id}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}")
    try:
        return {"status": "done", "result": cap.handler(req, who)}
    except READ_ERRORS as exc:
        return failed(str(exc) + similar_metrics_suffix(str(exc)))


class TurnStore:
    """Ask threads and their turns in `agent_threads` and `agent_turns` (spec run-inputs-in-postgres, slice 3): a turn
    is one row, numbered within its thread from 0, so the 5 newest or the first one are a query, not a document load."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _bodies(self, s: Session, thread_id: str, user_id: str, *, newest: int | None = None, skip_newest: int = 0) -> list[dict] | None:
        """The thread's turn bodies, oldest first; None when `user_id` has no such thread."""
        if s.scalar(select(Thread.asked_by).where(Thread.thread_id == thread_id)) != user_id:
            return None
        query = select(Turn.body).where(Turn.thread_id == thread_id)
        if newest is not None:
            return [dict(b) for b in reversed(s.scalars(query.order_by(Turn.seq.desc()).limit(newest)).all())]
        found = [dict(b) for b in s.scalars(query.order_by(Turn.seq))]
        return found[: max(0, len(found) - skip_newest)]

    def history(self, thread_id: str, user_id: str) -> list[str] | None:
        """The thread's last 5 turns as `Q: <question> -> <route>: <standalone question>`, oldest first; None when the
        user has no such thread."""
        with Session(get_engine(self.dsn)) as s:
            turns = self._bodies(s, thread_id, user_id, newest=HISTORY_TURNS)
        return None if turns is None else [f"Q: {t['question']} -> {t['route']}: {t['standalone_question']}" for t in turns]

    def earlier_summary(self, thread_id: str, user_id: str) -> str | None:
        """Compacted summary of turns older than `HISTORY_TURNS`, or None when the thread has <= 5 turns."""
        with Session(get_engine(self.dsn)) as s:
            turns = self._bodies(s, thread_id, user_id, skip_newest=HISTORY_TURNS)
        return compact_earlier_turns(turns) if turns else None

    def add(self, turn: dict, user_id: str, context: dict) -> None:
        """Stores the turn and moves its thread's `updated_at` in one transaction."""
        now = datetime.now(UTC)
        stored = {**turn, "asked_by": user_id, "context": context, "created_at": now.isoformat()}
        thread_id = turn["thread_id"]
        with Session(get_engine(self.dsn)) as s, s.begin():
            s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"agent_thread:{thread_id}"})
            s.execute(pg_insert(Thread).values(thread_id=thread_id, asked_by=user_id, created_at=now, updated_at=now)
                      .on_conflict_do_update(index_elements=[Thread.thread_id], set_={"updated_at": now}))
            seq = s.scalar(select(func.coalesce(func.max(Turn.seq) + 1, 0)).where(Turn.thread_id == thread_id))
            s.add(Turn(turn_id=turn["turn_id"], thread_id=thread_id, seq=seq, asked_by=user_id, body=stored, created_at=now))

    def finish(self, turn_id: str, outcome: dict) -> bool:
        """Writes a job's outcome into a turn that is still `running`. False when the turn is not (a sweep ended it)."""
        with Session(get_engine(self.dsn)) as s, s.begin():
            return s.execute(update(Turn).where(Turn.turn_id == turn_id, Turn.body["status"].astext == "running")
                             .values(body=Turn.body.concat(outcome))).rowcount > 0

    def get(self, turn_id: str, user_id: str) -> dict | None:
        with Session(get_engine(self.dsn)) as s:
            body = s.scalar(select(Turn.body).where(Turn.turn_id == turn_id, Turn.asked_by == user_id))
        return None if body is None else dict(body)

    def thread_turns(self, thread_id: str, user_id: str) -> list[dict] | None:
        """The thread's turns, oldest first; None when the user has no such thread."""
        with Session(get_engine(self.dsn)) as s:
            return self._bodies(s, thread_id, user_id)

    def threads(self, user_id: str) -> list[dict]:
        """The user's threads as `{thread_id, title, workspace, updated_at, turns}`, newest first, at most 50, in one
        statement: the first turn gives the title and workspace."""
        first = aliased(Turn)
        count = select(func.count()).where(Turn.thread_id == Thread.thread_id).scalar_subquery()
        query = (
            select(Thread.thread_id, Thread.updated_at, count, first.body["question"].astext, first.body["context"]["workspace"].astext)
            .join(first, and_(first.thread_id == Thread.thread_id, first.seq == 0))
            .where(Thread.asked_by == user_id)
            .order_by(Thread.updated_at.desc(), Thread.thread_id)
            .limit(THREAD_LIST_LIMIT)
        )
        with Session(get_engine(self.dsn)) as s:
            return [
                {"thread_id": thread_id, "workspace": workspace, "turns": turns,
                 "title": question if len(question) <= THREAD_TITLE_CHARS else question[:THREAD_TITLE_CHARS] + "…",
                 "updated_at": updated_at.astimezone(UTC).isoformat()}
                for thread_id, updated_at, turns, question, workspace in s.execute(query)
            ]


INTERRUPTED = "interrupted"
JOB_ROUTES = ("code", "plan")  # the routes that run as an `agent_turn` job; documents and edit turns are settled from their own rows


def fail_running(dsn: str, turn_id: str) -> None:
    """Kind `agent_turn`, after the job was given up: the turn is `failed`."""
    TurnStore(dsn).finish(turn_id, failed(INTERRUPTED))


def sweep(dsn: str) -> int:
    """`running` code and plan turns older than `ORPHAN_AFTER_MINUTES` that no `agent_turn` job names: failed."""
    routes = ", ".join(f"'{r}'" for r in JOB_ROUTES)
    with get_engine(dsn).begin() as conn:
        return conn.execute(text(
            "UPDATE agent_turns t SET body = t.body || CAST(:outcome AS jsonb) "
            f"WHERE t.body->>'status' = 'running' AND t.body->>'route' IN ({routes}) "
            "AND t.created_at < now() - make_interval(mins => :age) "
            f"AND {no_job_names('agent_turn', 'turn_id', 't.turn_id')}"),
            {"outcome": json.dumps(failed(INTERRUPTED)), "age": ORPHAN_AFTER_MINUTES}).rowcount
