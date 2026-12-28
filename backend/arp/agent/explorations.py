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
from arp.agent.miniapp_html import (
    ATTRIBUTES,
    HTML_ELEMENTS,
    SVG_ATTRIBUTES,
    SVG_ELEMENTS,
    clean_miniapp_html,
    trim_asks,
)
from arp.config import Settings
from arp.db.agent_models import AgentExploration
from arp.db.plan_models import AgentAsk
from arp.platform.llm.base import LLMClient
from arp.platform.semantic.key_figures import KEY_FIGURES
from arp.platform.semantic.metrics import BUILTIN_METRICS, MetricDef


def _out(row: AgentExploration) -> dict[str, Any]:
    out = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    out["id"] = str(row.id)
    out["cost_usd"] = float(row.cost_usd or 0)
    out["label"] = "accepted" if row.accepted_at else "exploratory"
    out["turns"] = row.turns_json or []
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


DISCARDED_BY = "Discarded by"


class ExplorationStore:
    def __init__(self, dsn: str):
        from arp.db.engine import get_engine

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

    def discard(self, exploration_id: str, user_id: str) -> dict | None:
        """Ends a `done`, not accepted exploration as `stopped`; None when it is in any other state."""
        key = _uuid(exploration_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            row = s.get(AgentExploration, key, with_for_update=True) if key else None
            if row is None or row.status != "done" or row.accepted_at is not None:
                return None
            row.status, row.error = "stopped", f"{DISCARDED_BY} {user_id}"
        return self.get(exploration_id)

    def set_miniapp(self, exploration_id: str, html: str, asks: list[str]) -> dict | None:
        key = _uuid(exploration_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            row = s.get(AgentExploration, key, with_for_update=True) if key else None
            if row is None:
                return None
            row.miniapp_html, row.miniapp_asks = html, asks
        return self.get(exploration_id)


def _metric_line(m: MetricDef) -> str:
    unit = f" ({m.unit})" if m.unit else ""
    return f"- {m.field_id}: {m.name}{unit}, aggregation {m.aggregation_policy.value}"


# Spec code-mode-eval D4: what the model kept getting wrong, said once. Shared with the Quant Loop's system prompt.
SDK_RULES = """Call every function as `am_sdk.<name>(...)`: the bare names are not defined.

Built-in metrics (`metric_id` and field ids):
""" + "\n".join(_metric_line(m) for m in BUILTIN_METRICS) + """

SDK rules:
- `aggregate_holdings`: leave `aggregation` out (each metric has one policy; another raises); count holdings with
  `holding_count`. Portfolio ids come from `resolve_entities(query=<portfolio name or id>, kind="portfolio")` or from the
  group keys of `aggregate_holdings(metric_id="holding_count", group_by="portfolio_id")` with `portfolio_ids` left out
  (all portfolios). To find which portfolios hold a company pass `filters={"company_id": <uuid>}` and
  `group_by="portfolio_id"`. A filter takes one value or a list of values per dimension.
- `query_facts` returns at most `limit` rows (default 500, up to 5000): pass `limit=5000` to read a field for all
  companies. `tp_*` metrics are the newest transition plan assessment per company.
- Key figures (""" + ", ".join(f"`{k.id}`" for k in KEY_FIGURES) + """) are worked out by ARP with one formula each: read them with `query_companies`
  or `query_facts` like any metric and never calculate them yourself. A `%` figure of 12.5 is 12.5 percent.
- `search_sections`: filing passages as `hits` (`heading`, `page`, `doc_type`); `text` is the chunk, not the whole section.
  `query` takes web-search syntax (quotes, `-word`).
- `ontology_context`: give `company_id` (its theme-node exposures with `path` and approved `codes`, plus its classifications)
  or `taxonomy_id`, `version` and `node_id` (the node's approved codes, neighbours, BoMs and up to 50 exposed companies).
- `driver_impact`: give `driver_id` (the graph nodes its approved links reach, each with `step`, `direction`, `mechanism` and
  `band`, and the exposed `companies`, at most 200) or `company_id` (the `drivers` that reach it). It lists, it does not score.
- `traverse_relations`: only `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF` and `FLOWS_TO` can be traversed. Read holdings, sectors and themes with
  `aggregate_holdings`, `resolve_entities` and `query_themes`.
- `value_company`: every discounted cash flow, wacc and effect on value goes through it, never through own formulas. It reads
  nothing: pass the `figures` that `valuation_figures` gives for `company_id` and name every entry of its `missing`. Rates are 0 to 100. A 422 names the input that is missing or contradicts another.
- `query_company_graph`: `subsidiary_count` and `subsidiaries_by_country` cover all, `subsidiaries` only `entity_limit`. `people` are
  directors and officers with their `roles` here and `elsewhere`; same person means same `sec_number`, never same name.
- `query_operations`: every issue it returns is open. An issue row has `source` (`check`, `feed`, `security_master`),
  `severity` (`block` or `warn`), `title`, `detail`, `subject` and `ref`; `subject` is the company name for `check`
  issues, which also carry `run_id`.
- `resolve_entities` answers `ambiguous` for any match that is not an exact id or name, even a single one: use the
  candidate whose name fits the question (the only one, if there is one); stop only on `not_found`.
- Rows carry company UUIDs; `resolve_entities(query=<uuid>)` returns that company's name, sector and country (one
  call each; mind the call limit)."""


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
