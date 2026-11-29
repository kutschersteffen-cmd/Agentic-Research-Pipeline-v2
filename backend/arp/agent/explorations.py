"""Explorations: a question, the code written for it, and what the sandbox returned (spec agent-panel-code-mode,
Phase 4). Results stay `exploratory` until a person accepts them; nothing in the plan lane reads them."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp import standins
from arp.agent import sandbox
from arp.agent.miniapp_html import (
    ATTRIBUTES,
    HTML_ELEMENTS,
    SVG_ATTRIBUTES,
    SVG_ELEMENTS,
    clean_miniapp_html,
    trim_asks,
)
from arp.agent.models import AgentExploration
from arp.config import Settings
from arp.core.auth import Principal
from arp.orchestration.plan_models import AgentAsk
from arp.platform.llm.base import LLMClient
from arp.platform.semantic import openapi_sdk
from arp.platform.semantic.ontology import compact_skeleton


def _out(row: AgentExploration) -> dict[str, Any]:
    out = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    out["id"] = str(row.id)
    out["cost_usd"] = float(row.cost_usd or 0)
    out["label"] = "accepted" if row.accepted_at else "exploratory"
    out["turns"] = row.turns_json or []  # multi-turn only (hardened-execution-sandbox Slice 3)
    out["narrative_unverified"] = row.narrative_unverified or []
    out["warnings"] = out["turns"][-1].get("warnings", []) if out["turns"] else []
    return out


def _with_source_ask(s: Session, rows: list[AgentExploration]) -> list[dict[str, Any]]:
    """Each row as `_out` gives it, plus `source_ask: {question, thread_id}` of the ask it came from, or None."""
    ids = {r.source_ask_id for r in rows if r.source_ask_id}
    asks = {a.id: {"question": a.question, "thread_id": a.thread_id}
            for a in s.scalars(select(AgentAsk).where(AgentAsk.id.in_(ids)))} if ids else {}
    return [{**_out(r), "source_ask": asks.get(r.source_ask_id)} for r in rows]


def _uuid(exploration_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(exploration_id)
    except ValueError:
        return None


RESULT_CONTEXT_BYTES = 20_000


def plan_context(exploration: dict[str, Any]) -> str:
    """What the planner reads about an accepted exploration (Phase 6): its id, question and result as compact JSON,
    cut to the longest prefix of whole characters that fits in 20 000 bytes as UTF-8, with a line saying so."""
    text = json.dumps(exploration["result"], ensure_ascii=False, separators=(",", ":"))
    raw = text.encode()
    if len(raw) > RESULT_CONTEXT_BYTES:  # "ignore" drops only the character the cut split; the rest is valid UTF-8
        text = raw[:RESULT_CONTEXT_BYTES].decode(errors="ignore") + f"\n(result truncated at {RESULT_CONTEXT_BYTES} bytes)"
    return f"From exploration {exploration['id']}, question: {exploration['question']}\nResult:\n{text}"


class ExplorationStore:
    def __init__(self, dsn: str):
        from arp.storage.postgres import get_engine

        self.dsn = dsn  # AskStore checks a source_ask_id on it
        self.engine = get_engine(dsn)

    def add(self, *, question: str, code: str, run: dict[str, Any], model: str | None, cost_usd: float = 0.0,
            source_ask_id: str | None = None) -> dict:
        """Stores the exploration; `source_ask_id` is the ask whose `Explore` sent the question."""
        row = AgentExploration(
            id=uuid.uuid4(), question=question, code=code, status=run["status"], result=run["result"],
            error=run["error"], tool_calls=run["tool_calls"], breach=run.get("breach"), model=model, cost_usd=Decimal(repr(cost_usd)),
            created_at=datetime.now(UTC), source_ask_id=source_ask_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            s.add(row)
        return self.get(str(row.id))

    def list(self) -> list[dict]:
        """Every exploration, newest first."""
        with Session(self.engine) as s:
            rows = s.scalars(select(AgentExploration).order_by(AgentExploration.created_at.desc())).all()
            return _with_source_ask(s, list(rows))

    def get(self, exploration_id: str) -> dict | None:
        key = _uuid(exploration_id)
        with Session(self.engine) as s:
            row = s.get(AgentExploration, key) if key else None
            return _with_source_ask(s, [row])[0] if row else None

    def accept(self, exploration_id: str, user_id: str) -> dict | None:
        """Marks the exploration accepted by `user_id`; a second accept keeps the first one's name and time."""
        key = _uuid(exploration_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            row = s.get(AgentExploration, key, with_for_update=True) if key else None
            if row is None:
                return None
            if row.accepted_at is None:
                row.accepted_by, row.accepted_at = user_id, datetime.now(UTC)
        return self.get(exploration_id)

    def set_miniapp(self, exploration_id: str, html: str, asks: list[str]) -> dict | None:
        key = _uuid(exploration_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            row = s.get(AgentExploration, key, with_for_update=True) if key else None
            if row is None:
                return None
            row.miniapp_html, row.miniapp_asks = html, asks
        return self.get(exploration_id)


class ExplorationCode(BaseModel):
    code: str = Field(description="The body of an async JavaScript function that returns the answer as JSON.")


SYSTEM = """You write JavaScript that answers a question over ARP's data. Your code is the body of an async function:
use `await`, and `return` the answer. It runs in an isolate with no network, no file system and no secrets, so `fetch`,
`require` and `process` are unavailable. ARP's data comes only from the methods of the global `codemode` object
declared below; each takes one argument object and returns a Promise of JSON. Call only those methods.

`codemode` exists only inside the sandbox when your code runs. It is not a tool: never call `codemode` or any of its
methods as a tool while answering. Your only output is the code, which calls them when it runs.

Rules:
- Return a JSON value. Prefer a list of flat objects (one row each, plain strings, numbers or booleans) so it shows as
  a table; keep the result under 256 KB.
- At most 400 lines and 50 `codemode` calls. Do not loop forever: the run stops after 30 seconds.
- A method resolves to null when ARP has nothing for the arguments; handle null.
- Never invent figures: every number you return comes from a `codemode` result or arithmetic on one.
- The methods compute nothing with a model: pass canonical company UUIDs or typed ids (`ISIN:...`) to the analytical
  methods; call `resolve_entities` first to turn a name into one. A refused call (an aggregation the metric does not
  allow, a bare name) throws with the rule it broke.

ARP's ontology:
""" + compact_skeleton()


class PythonExplorationCode(BaseModel):
    code: str = Field(description="A Python script that assigns the answer to RESULT.")


PYTHON_SYSTEM = """You write Python that answers a question over ARP's data (spec hardened-execution-sandbox, Tier B). It
runs in Pyodide with no network, no file system outside memory and no secrets, and with numpy, pandas, scipy,
statsmodels and pydantic available. ARP's data comes only from the functions of the module `am_sdk` (already imported)
declared below; each takes one dict of arguments (or keywords) and returns JSON-like dicts and lists. Call only those.

Rules:
- Assign the answer to the top-level variable `RESULT`. A pandas DataFrame becomes a list of records, numpy values plain
  numbers, dates ISO strings and NaN or Inf null. Keep it under 256 KB.
- At most 500 lines and 50 `am_sdk` calls. Do not loop forever: the run stops after 60 seconds.
- Do not import socket, subprocess, ssl, http, urllib, requests, httpx, ctypes, cffi, multiprocessing, js or pyodide.ffi.
- A function returns None when ARP has nothing for the arguments; handle None.
- Never invent figures: every number in RESULT comes from an `am_sdk` result or computation on one.
- The functions compute nothing with a model: pass canonical company UUIDs or typed ids (`ISIN:...`) to the analytical
  functions; call `resolve_entities` first to turn a name into one. A refused call raises with the rule it broke.

ARP's ontology:
""" + compact_skeleton()


def declarations() -> str:
    """The sandbox lane as TypeScript declarations, generated from the `agent-semantic` routes' OpenAPI schema (D14)."""
    return openapi_sdk.artifacts()["declarations"]


def build_prompt(question: str, retry: tuple[str, str] | None = None, tier: str = "js") -> str:
    lang = "python" if tier == "python" else "js"
    sdk = f"```python\n{openapi_sdk.artifacts()['am_sdk']}```" if tier == "python" else f"```ts\n{declarations()}\n```"
    prompt = f"{'Functions' if tier == 'python' else 'Methods'} available to your code:\n{sdk}\n\nQuestion: {question}"
    if retry:
        code, error = retry
        prompt += f"\n\nYour previous code did not parse:\n```{lang}\n{code}\n```\nError: {error}\nWrite it again so it parses."
    return prompt


async def write_code(settings: Settings, question: str, *, llm: LLMClient | None = None,
                     retry: tuple[str, str] | None = None, tier: str = "js") -> tuple[str, str, float]:
    """(code, model, cost) for the question from one model call; `retry` is the (code, error) that did not parse.
    With stand-ins, entry 1 of explore.json answers the first attempt and entry 2 the retry (Python for tier python)."""
    if settings.standins_dir is not None:
        return standins.exploration_code(settings.standins_dir, question, 2 if retry else 1), "stand-in", 0.0
    from arp.llm.factory import build_llm_client
    from arp.platform.cost_tracker import estimate_cost_usd

    llm = llm or build_llm_client(settings)
    python = tier == "python"
    out, usage = await llm.complete_structured(system=PYTHON_SYSTEM if python else SYSTEM,
                                               prompt=build_prompt(question, retry, tier),
                                               output_model=PythonExplorationCode if python else ExplorationCode)
    model = usage.model or settings.llm_model
    return out.code, model, estimate_cost_usd(model, usage)


def _parse_error(checked: dict) -> str | None:
    error = checked.get("error") or ""
    return None if checked.get("ok") or not error.startswith("code does not parse") else error


async def run_question(settings: Settings, question: str, principal: Principal, *,
                       llm: LLMClient | None = None, tier: str = "js") -> tuple[str, str, float, dict[str, Any]]:
    """Writes code for the question (one retry when it does not parse) and runs it in the sandbox tier:
    (code, model, cost, run), `run` as `sandbox.execute` returns it."""
    code, model, cost = await write_code(settings, question, llm=llm, tier=tier)
    error = _parse_error(await sandbox.check(code, settings, tier))
    if error:
        code, model, retry_cost = await write_code(settings, question, llm=llm, retry=(code, error), tier=tier)
        cost += retry_cost
        error = _parse_error(await sandbox.check(code, settings, tier))
    if error:
        return code, model, cost, {"status": "failed", "result": None, "error": error, "tool_calls": [], "warnings": []}
    return code, model, cost, await sandbox.execute(code, principal, settings, tier)


async def explore(store: ExplorationStore, settings: Settings, question: str, principal: Principal, *,
                  llm: LLMClient | None = None, source_ask_id: str | None = None, tier: str = "js") -> dict:
    """Answers the question in the sandbox tier and stores the outcome, whatever it is. The run's `warnings` come
    with the answer only; they are not stored."""
    code, model, cost, run = await run_question(settings, question, principal, llm=llm, tier=tier)
    stored = store.add(question=question, code=code, run=run, model=model, cost_usd=cost, source_ask_id=source_ask_id)
    return {**stored, "warnings": run.get("warnings", [])}


class NotDone(Exception):
    """Only a done exploration can be shown as a mini-app."""


class MiniApp(BaseModel):
    html: str = Field(description="One HTML file with no scripts: markup and CSS only, the data written into it.")
    asks: list[str] = Field(description="Up to 5 follow-up questions a person may ask about this result.")


MINIAPP_SYSTEM = f"""You write a small web page (a "mini-app") that shows the result of an exploration of ARP's data,
and up to 5 follow-up questions a person may want to ask about it. Return them as `html` and `asks`.

The page runs no scripts and can reach nothing: write HTML and CSS only, with the data below written into the page.
Use tables, lists, <details> and inline SVG for charts. Before the page is shown, every element not listed here is
removed together with everything inside it, and every attribute not listed here is removed:
- HTML elements: {", ".join(sorted(HTML_ELEMENTS))}
- SVG elements: {", ".join(sorted(SVG_ELEMENTS))}
- Attributes: {", ".join(sorted(ATTRIBUTES))}; on SVG elements also {", ".join(sorted(SVG_ATTRIBUTES))}
So never wrap content in <main>, <section>, <article>, <header>, <footer> or <nav>: use <div>. No scripts, links
(<a>), forms, images, <iframe>, <meta>, <base> or external styles or fonts; style with <style> and style="...".

Rules:
- Show the data; you may sort it and chart it. Never compute a new figure and present it as an ARP figure: every number
  labelled as ARP's comes straight from the data.
- Set the page's own background and text colours, and keep it readable in a narrow column (about 360 px wide).
- Each follow-up question in `asks` stands alone, in one sentence, at most 200 characters; ARP shows them as buttons
  next to the page."""

MINIAPP_CONTEXT_BYTES = 20_000  # the same cut as the planner's exploration context


def miniapp_prompt(exploration: dict) -> str:
    data = json.dumps(exploration["result"], indent=1, default=str)
    if len(data.encode()) > MINIAPP_CONTEXT_BYTES:
        data = data.encode()[:MINIAPP_CONTEXT_BYTES].decode(errors="ignore") + "\n… (cut)"
    return f"Question: {exploration['question']}\n\nResult:\n```json\n{data}\n```"


async def write_miniapp(store: ExplorationStore, settings: Settings, exploration_id: str, *,
                        llm: LLMClient | None = None) -> dict | None:
    """One model call writes the exploration's mini-app: its HTML, cleaned, as `miniapp_html`, and its follow-up
    questions as `miniapp_asks`. None when there is no such exploration; raises NotDone for one that is not `done`."""
    found = store.get(exploration_id)
    if found is None:
        return None
    if found["status"] != "done":
        raise NotDone
    if settings.standins_dir is not None:
        html, asks = standins.miniapp(settings.standins_dir, found["question"])
    else:
        from arp.llm.factory import build_llm_client

        llm = llm or build_llm_client(settings)
        out, _ = await llm.complete_structured(system=MINIAPP_SYSTEM, prompt=miniapp_prompt(found), output_model=MiniApp)
        html, asks = out.html, out.asks
    return store.set_miniapp(exploration_id, clean_miniapp_html(html), trim_asks(asks))
