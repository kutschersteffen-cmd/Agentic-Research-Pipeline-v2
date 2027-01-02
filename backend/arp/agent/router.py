"""The agent turn router's shared parts (spec agent-turn-router): the routing model output, its prompts, the read
dispatch over the capability catalog and the stored turns and threads. The routes that need the API's helpers (documents,
edit) live in `arp/api/routers/agent.py`; code and plan run in `arp/agent/turn_run.py`."""
from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy import and_, case, func, or_, select, text, update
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
from arp.db.strata_dataset import shown_ids
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, no_job_names
from arp.platform import hooks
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
Which companies of one theme are held, and what they are worth: read the theme first, then the holdings, not code.
The largest holdings, sectors or countries of a portfolio: aggregate_holdings with metric_id portfolio_weight_pct,
group_by and top_n (10 when the question names no number).
Companies ranked, filtered or counted by a company figure (largest revenue, highest margin, growth above 10 %, how many
make a loss), also within a portfolio, sector or country: query_companies, not query_facts and not code.
In args, a company, portfolio, theme or metric may be given by its name; ARP resolves names to ids.
code: new analysis that no capability answers; Python code is written and run for it.
documents: what a company's reports or filings say (needs a company in the context). For US-listed companies read_annual_report
answers this from any page, also for several companies at once.
plan: new data must be produced first (extraction, documents, a universe); a plan is drafted for a person to approve.
edit: change the open document (only when the context has one).
act: the person tells ARP to record something about an engagement. capability is commitment (a promise the company made)
or next_step (what we do next); args: company, engagement (its topic, when named), text (the promise or step in the
person's own words) and due (a date as YYYY-MM-DD, null when none is named; "by June 2027" is 2027-06-30). ARP shows the
change and writes nothing. A question about engagements is a read, not act.
act in a project (the context has project_id) also takes these changes of the project's calculations; ARP shows the suggestion and
stores nothing. Take reason, source and numbers only from the person's words and leave out what the person did not say.
  propose_calculation: args calculation (the calculation's name, or the name of the field it fills) and text (the formula as the
  person typed it, with field names in [brackets]; else what to calculate, in the person's words).
  propose_calculation_case: a different value or formula for one company. args calculation, company, year (only when named),
  values (a list of {{field, year (only for another year), number (a JSON number), unit (as typed, with its scale word, such as
  million MWh), source (where the person says it comes from), leave_out (true to leave the input out)}}), formula (for this company
  only: as the person typed it with field names in [brackets], else what to calculate, in the person's words) and reason.
  run_calculations: no args; starts the calculation step of the project.
The project's calculations and what each reads are in the context line "Calculations of the open project", its number fields in
"Number fields of the open project". Use their names exactly as written there for calculation, company and field, also when the
person words them differently or in German; put [brackets] only in a formula the person typed with them, never add your own.
In a project (the context has project_id), a question or message that asks for a measure is routed so:
  - a measure that a calculation of the project gives, also in other words: read explain_calculation;
  - a measure of companies that no calculation gives and is made of figures of the companies, or a message that says how something
    is to be calculated: act with propose_calculation, not code and not query_companies, also when it is a question and also when the
    project has no number field for a part of it or the person gives no number that it needs (ARP then tells the person what is
    missing). text is the person's words; calculation only what the person named;
  - a message that corrects the last card ("use revenue instead"): propose_calculation again, with the whole description put together
    from the chat as text.
Releasing or approving a formula or a case, or anything else of the calculations that is none of these three, is no change ARP makes:
choose act with the capability release_or_approve and no args.
assignment: the person wants a whole company analysis or company report written, not one question answered. args: company
(its name as typed) and peers (a list of names, only when the person names them).

then_continue: set it on a read when the question needs another read after it, or asks for a summary, comparison,
overview, explanation, Zusammenfassung, briefing or a number of sentences; without it no text is written. Leave it out
when the read's table answers the question.

more_reads: further reads (capability and args each) the question needs beside this one, when none depends on another's
result: they run at the same time. The same figure for several companies is one read with several company_ids.

standalone_question: the question rewritten so it reads on its own, using the context and the thread's earlier
questions. reason: one sentence on why this route.

Read capabilities, one per line as `<id>: <summary> <input JSON schema>`:
{capabilities}
"""


class ReadCall(BaseModel):
    capability: str | None = None
    args: dict[str, Any] | None = None


class TurnRouting(BaseModel):
    """The model's whole output of one deciding step: which route, for `read` which capability and its arguments, for `answer`
    the text (spec one-ask-loop)."""

    route: Literal["read", "code", "documents", "plan", "edit", "act", "assignment", "answer"]
    capability: str | None = None
    args: dict[str, Any] | None = None
    standalone_question: str
    reason: str
    text: str | None = None  # answer: the written answer
    then_continue: bool = False  # read: the loop goes on after this read
    more_reads: list[ReadCall] = []  # read: other reads that run at the same time (spec agent-layer-parity)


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


def _item_props(spec: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any] | None:
    """The fields of a list's items when they are objects."""
    ref = spec.get("items", {}).get("$ref") if spec.get("type") == "array" else None
    return _compact_schema(defs[ref.rsplit("/", 1)[-1]]).get("args") if ref else None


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
        elif item := _item_props(spec, schema.get("$defs", {})):
            compact_props[name] = [item]
        elif "propertyNames" in spec:
            compact_props[name] = {"type": spec["type"], "keys": spec["propertyNames"]["enum"], "values": "string or list of strings"}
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


SYSTEM_LATER = """\
You continue answering one question about an investment research tool's data. The reads done so far and their results
are shown; you never answer from memory.

Routes: read, answer

read: one more capability below; set capability and args (leave out company_ids and taxonomy_id when the context holds
them). In args, a company, portfolio, theme or metric may be given by its name. Set then_continue when another read
follows, and whenever the question asks for words: a summary, comparison, overview, explanation, Zusammenfassung,
Vergleich or a number of sentences. Put reads that do not depend on each other into more_reads: they run at the same time.
answer: text is the written answer, only from the reads shown; copy every number exactly as it appears there, never
compute a new one. It ends the turn. Choose it as soon as the reads hold what the question needs.
Leave standalone_question and reason as empty strings: only the first step's are kept.

Read capabilities, one per line as `<id>: <summary> <input JSON schema>`:
{capabilities}
"""


_EXTRA_READS: dict[str, tuple[str, type[BaseModel], Any]] = {}


def register_extra_read(cap_id: str, summary: str, input_model: type[BaseModel], handler: Any) -> None:
    """Register an additional read handler (e.g. Wave-1 workspaces) callable by the agent loop without altering the 37-item catalog."""
    _EXTRA_READS[cap_id] = (summary, input_model, handler)


def system_prompt(has_document: bool, skill: Skill | None = None, *, later: bool = False) -> str:
    """With a skill: only its routes and read capabilities, plus compact schemas for <3s routing latency. `later`: the
    system prompt of a step after the first, which may only read or answer."""
    limit = skill.limited_capabilities if skill else None
    if skill is None or skill.advisory:
        routes = "Routes: read, code, documents, plan, act" + (", edit" if has_document else "") + "\nOne more route: assignment"
    else:
        routes = "Routes: " + ", ".join(r for r in ROUTE_ORDER if r in skill.routes)
    reads = [f"{c.id}: {c.summary} {json.dumps(_compact_schema(c.input_model.model_json_schema()), separators=(',', ':'))}"
             for c in catalog() if _is_read(c) and (limit is None or c.id in limit)]
    for cap_id, (summary, model, _) in sorted(_EXTRA_READS.items()):
        if limit is None or cap_id in limit:
            reads.append(f"{cap_id}: {summary} {json.dumps(_compact_schema(model.model_json_schema()), separators=(',', ':'))}")
    prompt = (SYSTEM_LATER.format(capabilities="\n".join(reads)) if later
              else SYSTEM.format(routes=routes, capabilities="\n".join(reads)))
    if not later and (skill is None or skill.advisory):
        prompt += (
            "\nFor Wave-1 Kinetic Actions (Theme Lab folder, Argus project, RFP library entry, Standard Report, Presentation, "
            "or allowlisted worker job), choose route `act` with capability `kinetic_action` and args "
            "{action_id, payload, rationale}. ARP previews the diff and never executes without user confirmation."
        )
    return prompt if skill is None else prompt + skill.prompt_block()


def user_prompt(question: str, context: dict, history: list[str], earlier_summary: str | None = None, *,
                portfolios: Sequence[tuple[str, str]] = (), themes: Sequence[tuple[str, str]] = (), calculations: str = "") -> str:
    parts = [f"Today: {datetime.now(UTC).date().isoformat()}", f"Question: {question}", f"Context: {json.dumps(context)}",
             *filter(None, [names_line("Portfolios", portfolios), names_line("Themes", themes), calculations])]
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


def reads() -> list[Capability]:
    """The read capabilities a question, or another agent, can use."""
    return [c for c in catalog() if _is_read(c)]


def failed(error: str) -> dict:
    """The outcome of a turn that did not run; `AgentTurn` defaults the other fields to None."""
    return {"status": "failed", "error": error}


def wrong_call(error: str) -> dict:
    """A read the model called wrongly (unknown capability, bad arguments, unknown metric, invalid aggregation): the loop
    may give it one more try. Every other failure is for the person to decide."""
    return {**failed(error), "retry": True}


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


def _run_extra_read(cap_id: str, args: dict[str, Any], who: Principal) -> dict:
    _, model, handler = _EXTRA_READS[cap_id]
    try:
        req = model.model_validate(args)
    except ValidationError as exc:
        first = exc.errors()[0]
        return wrong_call(f"{cap_id}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}")
    try:
        raw = handler(req, who)
        out = raw.model_dump(mode="json") if isinstance(raw, BaseModel) else raw
        return {"status": "done", "result": out, "args": args}
    except READ_ERRORS as exc:
        return failed(shown_ids(str(exc)))


def run_read(routing: TurnRouting, context: dict, trust_floor: str, who: Principal) -> dict:
    """Runs the routed read as the caller: `{status, result, error}`. The turn's company, taxonomy and trust floor
    fill the arguments the model left out."""
    if routing.capability in _EXTRA_READS:
        return _run_extra_read(routing.capability, dict(routing.args or {}), who)
    cap = next((c for c in catalog() if c.id == routing.capability), None)
    if not _is_read(cap):
        return wrong_call(f"{routing.capability} is not a read capability")
    args = dict(routing.args or {})
    fields = cap.input_model.model_fields
    if unknown := sorted(k for k, v in args.items() if v is not None and k not in fields):  # left out silently, a filter would widen the answer
        return wrong_call(f"{cap.id} has no argument {', '.join(unknown)}; it has {', '.join(fields)}")
    # a ranking asked on a company's page is over every company, so `query_companies` names its companies itself
    if context.get("company_id") and "company_ids" in fields and args.get("company_ids") is None and cap.id != "query_companies":
        args["company_ids"] = [read_company_id(context["company_id"])]
    if context.get("taxonomy_id") and "taxonomy_id" in fields and args.get("taxonomy_id") is None:
        args["taxonomy_id"] = context["taxonomy_id"]
    adjusted = hooks.read_context(cap.id, args, context)  # a read of another domain takes what its page gives
    if isinstance(adjusted, str):
        return failed(adjusted)
    args = adjusted or args
    if "trust_floor" in fields:
        args["trust_floor"] = trust_floor
    for shown in ("include_citations", "include_names"):  # the person sees the passage and the names behind each value
        if shown in fields:
            args.setdefault(shown, True)
    try:
        args = resolve_read_args(cap.id, args, who)
    except ReadArgError as exc:
        return failed(shown_ids(str(exc))) | ({"choice": exc.choice} if exc.choice else {})
    try:
        req = cap.input_model.model_validate(args)
    except ValidationError as exc:
        first = exc.errors()[0]
        return wrong_call(f"{cap.id}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}")
    try:
        return {"status": "done", "result": cap.handler(req, who), "args": args}
    except (UnknownMetricError, InvalidAggregationError) as exc:
        return wrong_call(shown_ids(str(exc)) + similar_metrics_suffix(str(exc)))
    except READ_ERRORS as exc:
        return failed(shown_ids(str(exc)) + similar_metrics_suffix(str(exc)))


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

    def questions(self, thread_id: str, user_id: str) -> list[str]:
        """What the person asked in the thread, oldest first; none when the user has no such thread."""
        with Session(get_engine(self.dsn)) as s:
            return [t["question"] for t in self._bodies(s, thread_id, user_id) or []]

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

    @contextmanager
    def locked(self, turn_id: str, user_id: str) -> Iterator[dict | None]:
        """The person's turn body to change in place, stored at the end; nobody else changes it meanwhile."""
        with Session(get_engine(self.dsn)) as s, s.begin():
            row = s.scalar(select(Turn).where(Turn.turn_id == turn_id, Turn.asked_by == user_id).with_for_update())
            body = None if row is None else dict(row.body)
            yield body
            if row is not None:
                row.body = body

    def assignments_to_approve(self) -> list[dict]:
        """Every person's finished assignments that wait for a decision, newest first."""
        with Session(get_engine(self.dsn)) as s:
            return [dict(b) for b in s.scalars(select(Turn.body).where(Turn.body["assignment"]["state"].astext == "to_approve").order_by(Turn.created_at.desc()))]

    def thread_turns(self, thread_id: str, user_id: str) -> list[dict] | None:
        """The thread's turns, oldest first; None when the user has no such thread."""
        with Session(get_engine(self.dsn)) as s:
            return self._bodies(s, thread_id, user_id)

    def threads(self, user_id: str) -> list[dict]:
        """The user's threads as `{thread_id, title, workspace, updated_at, turns, status, exploration_ids, plan_ids}`,
        newest first, at most 50, in one statement: the first turn gives the title and workspace, the last one the
        status; the ids are what the thread's turns made, so a list can show each of those once, with its thread."""
        first = aliased(Turn)
        in_thread = Turn.thread_id == Thread.thread_id
        count = select(func.count()).where(in_thread).scalar_subquery()
        # a question that waits for a choice, or a change nobody sent yet, waits for its asker; an analysis for its approver
        waits = or_(Turn.body["choice"]["typed"].astext.is_not(None),
                    and_(Turn.body["proposal"]["title"].astext.is_not(None), Turn.body["proposal"]["action_id"].astext.is_(None),
                         Turn.body["proposal"]["state"].astext.is_(None)),
                    Turn.body["assignment"]["state"].astext == "to_approve")
        status = select(case((waits, "waiting"), else_=Turn.body["status"].astext)).where(in_thread).order_by(Turn.seq.desc()).limit(1).scalar_subquery()

        def made(key: str):
            return select(func.array_remove(func.array_agg(Turn.body[key].astext), None)).where(in_thread).scalar_subquery()

        query = (
            select(Thread.thread_id, Thread.updated_at, count, first.body["question"].astext,
                   first.body["context"]["workspace"].astext, status, made("exploration_id"), made("plan_id"))
            .join(first, and_(first.thread_id == Thread.thread_id, first.seq == 0))
            .where(Thread.asked_by == user_id)
            .order_by(Thread.updated_at.desc(), Thread.thread_id)
            .limit(THREAD_LIST_LIMIT)
        )
        with Session(get_engine(self.dsn)) as s:
            return [
                {"thread_id": thread_id, "workspace": workspace, "turns": turns,
                 "title": question if len(question) <= THREAD_TITLE_CHARS else question[:THREAD_TITLE_CHARS] + "…",
                 "updated_at": updated_at.astimezone(UTC).isoformat(), "status": status,
                 "exploration_ids": explorations or [], "plan_ids": plans or []}
                for thread_id, updated_at, turns, question, workspace, status, explorations, plans in s.execute(query)
            ]


INTERRUPTED = "interrupted"
STOPPED = "stopped"  # the error of a turn its asker stopped
JOB_ROUTES = ("code", "plan", "assignment")  # the routes that run as an `agent_turn` job; documents and edit turns are settled from their own rows


def fail_running(dsn: str, turn_id: str) -> None:
    """Kind `agent_turn`, after the job was given up: the turn is `failed`."""
    TurnStore(dsn).finish(turn_id, failed(INTERRUPTED))


def sweep(dsn: str) -> int:
    """`running` turns of these routes older than `ORPHAN_AFTER_MINUTES` that no `agent_turn` job names: failed."""
    routes = ", ".join(f"'{r}'" for r in JOB_ROUTES)
    with get_engine(dsn).begin() as conn:
        return conn.execute(text(
            "UPDATE agent_turns t SET body = t.body || CAST(:outcome AS jsonb) "
            f"WHERE t.body->>'status' = 'running' AND t.body->>'route' IN ({routes}) "
            "AND t.created_at < now() - make_interval(mins => :age) "
            f"AND {no_job_names('agent_turn', 'turn_id', 't.turn_id')}"),
            {"outcome": json.dumps(failed(INTERRUPTED)), "age": ORPHAN_AFTER_MINUTES}).rowcount
