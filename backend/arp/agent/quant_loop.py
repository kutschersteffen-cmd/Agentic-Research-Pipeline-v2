"""The bounded multi-turn analytical loop of `QuantCodeAnalyst` (spec hardened-execution-sandbox, Phase 3.2):
generate code, run it, read a compact summary of what it returned, refine; at most `max_turns` turns (2..5 here,
`max_turns=1` stays the single-turn path in `explorations.py`), 25 tool calls per turn, 50 per exploration and
`exploration_max_cost_usd` of model cost. Every successful turn's full output is stored as an immutable
`agent_artifacts` row; the model only ever sees its summary (<= 16 KB)."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from arp import standins
from arp.agent import sandbox
from arp.agent.explorations import SDK_RULES, ExplorationStore
from arp.agent.narrative_check import unverified_numbers
from arp.compliance.disclosure_guard import PROMPT_GUARD_RULES, scan_disclosure_text
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.agent_models import AgentArtifact, AgentExploration
from arp.platform import telemetry
from arp.platform.llm.base import LLMClient
from arp.platform.semantic import openapi_sdk
from arp.platform.semantic.ontology import compact_skeleton

MAX_TURNS = 5
RECENT_FULL_TURNS = 2
TURN_CALL_LIMIT = 25
SESSION_CALL_LIMIT = 50
ARTIFACT_BYTES = 2 * 1024 * 1024
RESULT_BYTES = 256 * 1024
SUMMARY_BYTES = 16_384
SAMPLE_ROWS = 10
SAMPLE_CHARS = 200
SUMMARY_COLUMNS = 50
PREVIEW_CHARS = 4000


class QuantTurnAction(BaseModel):
    action: Literal["run_code", "finish"]
    tier: Literal["python"] | None = Field(default=None, description="The language of this turn's code: always python.")
    code: str | None = Field(default=None, description="run_code: the code to run.")
    final_artifact_id: str | None = Field(default=None, description="finish: the artifact that answers the question.")
    narrative: str | None = Field(default=None, description="finish: a short answer; every number from the artifact.")


class NarrativeRewrite(BaseModel):
    narrative: str = Field(
        description="Rewritten narrative with all prohibited public-disclosure phrases fixed while keeping every number and fact intact.",
    )


_DISCLOSURE_REWRITE_SYSTEM = (
    "You are a compliance editor for institutional asset-management research and stewardship briefs. "
    "Rewrite ONLY the flagged phrases in the draft narrative using the suggested safe rewrites. "
    "Preserve EVERY number, percentage, date, company name, and factual finding verbatim — do not invent, "
    "round, or drop any number. Keep the exact same language (English or German) and Markdown structure.\n\n"
    + PROMPT_GUARD_RULES
)


QUANT_SYSTEM = """You answer a question over ARP's data in turns. Each turn you either run code (`run_code`) or end
(`finish`). After each run you see a compact summary of its output (columns, row count, the first rows), never the
full output; the output is stored as an artifact under the `artifact_id` in that summary.

- `run_code`: `code` is Python that reads ARP's data only through the `am_sdk` module and assigns its output to
  `RESULT`. It has no network, files or secrets.
- Prefer a table: a list of flat objects, one per row. Each turn may make at most 25 tool calls, the whole
  exploration 50; each output is at most 2 MB.
- If a run failed, read its error and fix the code. When an artifact answers the question, `finish` with its
  `final_artifact_id` and a short `narrative`; every number in the narrative must appear in that artifact.

""" + PROMPT_GUARD_RULES + "\n\n" + SDK_RULES + """

ARP's ontology:
""" + compact_skeleton()


def _cleared_summary(summary: dict) -> dict:
    """Tool-result clearing for older turns: drop bulky sample rows/columns/preview while keeping artifact_id,
    row_count, provenance and any error so the model still knows what was computed and can finish on it."""
    keep = ("artifact_id", "status", "kind", "row_count", "provenance", "error")
    cleared = {k: summary[k] for k in keep if k in summary}
    cleared["cleared"] = True
    return cleared


def build_prompt(question: str, turns: list[dict], max_turns: int) -> str:
    """The prompt of the next turn: the `am_sdk` module, the question and each earlier turn's code and summary,
    with tool-result clearing applied to turns older than the most recent `RECENT_FULL_TURNS`."""
    am_sdk = openapi_sdk.artifacts().get("am_sdk")
    parts = [f"The `am_sdk` module:\n```python\n{am_sdk}\n```"] if am_sdk else []
    parts.append(f"Question: {question}\nTurns left, this one included: {max_turns - len(turns)}.")
    cutoff = max(0, len(turns) - RECENT_FULL_TURNS)
    for pos, t in enumerate(turns):
        summary = t["summary"] if pos >= cutoff else _cleared_summary(t["summary"])
        parts.append(f"Turn {t['turn_index'] + 1}, status {t['status']}:\n```\n{t['code']}\n```\n"
                     f"Summary: {json.dumps(summary, sort_keys=True)}")
    return "\n\n".join(parts)


async def next_action(settings: Settings, prompt: str, llm: LLMClient | None = None, *,
                      skill: Any | None = None) -> tuple[QuantTurnAction, str, float]:
    """(action, model, cost) of one model call; with stand-ins, the next entry of model/QuantTurnAction.json."""
    if settings.standins_dir is not None:
        action, cost = standins.quant_turn_action(settings.standins_dir, prompt, QuantTurnAction)
        return action, "stand-in", cost
    from arp.llm.factory import build_llm_client
    from arp.platform.cost_tracker import estimate_cost_usd

    llm = llm or build_llm_client(settings)
    system = QUANT_SYSTEM if skill is None else QUANT_SYSTEM + skill.prompt_block()
    out, usage = await llm.complete_structured(system=system, prompt=prompt, output_model=QuantTurnAction)
    model = usage.model or settings.llm_model
    return out, model, estimate_cost_usd(model, usage)


# --- artifacts and summaries ---------------------------------------------------------------------------------------

def _nbytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _type(values: list) -> str:
    present = [v for v in values if v is not None]
    if not present:
        return "null"
    if all(isinstance(v, bool) for v in present):
        return "boolean"
    if all(isinstance(v, int | float) and not isinstance(v, bool) for v in present):
        return "number"
    if all(isinstance(v, str) for v in present):
        return "string"
    return "mixed"


def _table(names: list[str], rows: list[list]) -> dict:
    columns = [{"name": n, "type": _type([r[i] if i < len(r) else None for r in rows])} for i, n in enumerate(names)]
    return {"columns": columns, "rows": rows}


def _as_table(output: Any) -> dict | None:
    """The output as a `kind="table"` payload, `{"columns": [{name, type}], "rows": [[...]]}`, or None. A list of
    flat objects, or `{"columns": [...], "rows": [...]}` with rows as lists or objects, is a table."""
    if isinstance(output, list) and output and all(isinstance(r, dict) for r in output):
        names = list(dict.fromkeys(k for r in output for k in r))
        return _table(names, [[r.get(n) for n in names] for r in output])
    if not (isinstance(output, dict) and isinstance(output.get("columns"), list) and isinstance(output.get("rows"), list)):
        return None
    names = [c.get("name") if isinstance(c, dict) else c for c in output["columns"]]
    if not all(isinstance(n, str) for n in names):
        return None
    rows = output["rows"]
    if all(isinstance(r, dict) for r in rows):
        rows = [[r.get(n) for n in names] for r in rows]
    elif not all(isinstance(r, list) for r in rows):
        return None
    return _table(names, rows)


def to_payload(output: Any) -> tuple[str, Any, int | None]:
    """(kind, payload_json, row_count) of a turn's output: a table, one Vega-Lite spec (`chart_spec`), else `json`."""
    table = _as_table(output)
    if table is not None:
        return "table", table, len(table["rows"])
    if isinstance(output, dict) and "vega-lite" in str(output.get("$schema", "")):
        return "chart_spec", output, None
    return "json", output, None


def _cut(v: Any) -> Any:
    return v[:SAMPLE_CHARS] if isinstance(v, str) else v


def _column_summary(i: int, column: dict, rows: list[list]) -> dict:
    values = [r[i] if i < len(r) else None for r in rows]
    out = {**column, "nulls": sum(v is None for v in values)}
    if column["type"] == "number":
        nums = [v for v in values if v is not None]
        out |= {"min": min(nums), "max": max(nums)}
    return out


def _fit(summary: dict) -> dict:
    """Spec "Summary size rule": drop sample rows from the end, then columns beyond the first 50, until it fits."""
    def size() -> int:
        return len(json.dumps(summary, sort_keys=True).encode("utf-8"))

    if size() <= SUMMARY_BYTES:
        return summary
    rows, columns = summary.get("sample_rows", []), summary.get("columns", [])
    while rows and size() > SUMMARY_BYTES:
        rows.pop()
    while len(columns) > SUMMARY_COLUMNS and size() > SUMMARY_BYTES:
        columns.pop()
    _shrink(summary, size)
    summary["truncated"] = True
    return summary


def _shrink(summary: dict, size) -> None:
    """Still too big after the drops (a long preview or error, non-ASCII text, long column names): halve the preview
    and the error, then cut column names shorter and shorter, then drop columns, until the sorted JSON's encoded
    bytes fit."""
    for key in ("preview", "error"):
        while size() > SUMMARY_BYTES and summary.get(key):
            summary[key] = summary[key][: len(summary[key]) // 2]
    columns = summary.get("columns", [])
    limit = SAMPLE_CHARS
    while size() > SUMMARY_BYTES and limit:
        for c in columns:
            c["name"] = c["name"][:limit]
        limit //= 2
    while size() > SUMMARY_BYTES and columns:
        columns.pop()


def summarize(artifact_id: str, kind: str, payload: Any, provenance: dict) -> dict:
    """The compact, LLM-safe summary of a stored output (at most 16 384 bytes as sorted JSON)."""
    summary: dict[str, Any] = {"artifact_id": artifact_id, "status": "done", "kind": kind, "provenance": provenance}
    if kind == "table":
        rows = payload["rows"]
        summary |= {"row_count": len(rows),
                    "columns": [_column_summary(i, c, rows) for i, c in enumerate(payload["columns"])],
                    "sample_rows": [[_cut(v) for v in r] for r in rows[:SAMPLE_ROWS]]}
    else:
        summary["preview"] = json.dumps(payload, ensure_ascii=False, sort_keys=True)[:PREVIEW_CHARS]
    return _fit(summary)


def failure_summary(status: str, error: str | None) -> dict:
    return _fit({"status": status, "error": (error or "")[:2000]})


def _provenance(tool_calls: list[dict]) -> dict:
    return {"capabilities": sorted({c["capability_id"] for c in tool_calls}), "tool_calls": len(tool_calls)}


# --- the loop ------------------------------------------------------------------------------------------------------

def _turn(index: int, code: str, status: str, cost: float, *, error: str | None = None,
          tool_calls: list | None = None, summary: dict | None = None) -> dict:
    return {"turn_index": index, "tier": "python", "code": code, "status": status, "artifact_id": None,
            "summary": summary or failure_summary(status, error), "error": error, "tool_calls": tool_calls or [],
            "cost_usd": cost, "warnings": []}


async def run_turn(settings: Settings, principal: Principal, eid: uuid.UUID, index: int, code: str,
                   cost: float, used: int, *,
                   allowed_capabilities: list[str] | None = None) -> tuple[dict, dict | None, Any, tuple | None]:
    """Runs one `run_code` turn: (turn, artifact or None, raw output, stop or None). `stop` is (status, error, breach)
    when the exploration ends here: an unlisted operation, or the exploration's 50th call refused."""
    limit = min(TURN_CALL_LIMIT, SESSION_CALL_LIMIT - used)
    with telemetry.span("quant_loop.turn", exploration_id=str(eid), turn_index=index, user_id=principal.user_id):
        run = await sandbox.execute(code, principal, settings, exploration_id=eid, call_limit=limit,
                                    max_result_bytes=ARTIFACT_BYTES, allowed_capabilities=allowed_capabilities)
    turn = _turn(index, code, run["status"], cost, error=run["error"], tool_calls=run["tool_calls"])
    turn["warnings"] = list(run.get("warnings") or [])
    if run.get("breach"):
        return turn, None, None, ("failed", run["error"], run["breach"])
    if run["status"] != "done":
        session = (run["error"] or "").startswith("capability call limit") and used + limit >= SESSION_CALL_LIMIT
        stop = ("stopped", f"session call limit reached ({SESSION_CALL_LIMIT})", "session_call_limit")
        return turn, None, None, stop if session else None
    kind, payload, row_count = to_payload(run["result"])
    size = _nbytes(payload)
    if size > ARTIFACT_BYTES:
        turn |= {"status": "failed", "error": "output exceeds 2 MB", "summary": failure_summary("failed", "output exceeds 2 MB")}
        return turn, None, None, None
    artifact_id = f"art_{uuid.uuid4()}"
    provenance = _provenance(run["tool_calls"])
    summary = summarize(artifact_id, kind, payload, provenance)
    artifact = {"artifact_id": artifact_id, "turn_index": index, "sandbox_tier": "python", "kind": kind,
                "payload_json": payload, "summary_json": summary, "provenance_json": provenance,
                "row_count": row_count, "byte_size": size, "created_by": principal.user_id}
    turn |= {"artifact_id": artifact_id, "summary": summary}
    return turn, artifact, run["result"], None


def _final_result(output: Any, artifact: dict | None) -> Any:
    if artifact is None or _nbytes(output) <= RESULT_BYTES:
        return output
    return {"artifact_id": artifact["artifact_id"], "summary": artifact["summary_json"]}


def _finish(action: QuantTurnAction, turns: list[dict], artifacts: dict, outputs: dict) -> dict:
    """The exploration's end state after `finish`: the named artifact if it is one of this exploration's, else the
    last successful turn's."""
    final = action.final_artifact_id if action.final_artifact_id in artifacts else next(
        (t["artifact_id"] for t in reversed(turns) if t["artifact_id"]), None)
    if final is None:
        last = turns[-1] if turns else None
        return {"status": "failed", "error": "no turn produced a result", "breach": None, "final_turn": last,
                "final_artifact_id": None, "result": None, "narrative": action.narrative, "narrative_unverified": []}
    turn = next(t for t in turns if t["artifact_id"] == final)
    narrative = action.narrative
    return {"status": "done", "error": None, "breach": None, "final_turn": turn, "final_artifact_id": final,
            "result": _final_result(outputs[final], artifacts[final]), "narrative": narrative,
            "narrative_unverified": unverified_numbers(narrative, artifacts[final]["payload_json"]) if narrative else []}


def _stopped(stop: tuple, turns: list[dict], artifacts: dict, outputs: dict) -> dict:
    status, error, breach = stop
    last = turns[-1] if turns else None
    artifact_id = last["artifact_id"] if last else None
    result = _final_result(outputs[artifact_id], artifacts[artifact_id]) if artifact_id else None
    return {"status": status, "error": error, "breach": breach, "final_turn": last, "final_artifact_id": None,
            "result": result, "narrative": None, "narrative_unverified": []}


async def _maybe_rewrite_disclosure(
    settings: Settings,
    end: dict,
    artifacts: dict[str, dict],
    spent_usd: float,
    cap_usd: float,
    llm: LLMClient | None = None,
) -> tuple[dict, float]:
    """Run one targeted LLM self-correction pass when a finished narrative triggers a BLOCK disclosure finding."""
    narrative = end.get("narrative")
    if end.get("status") != "done" or not narrative or settings.standins_dir is not None or spent_usd >= cap_usd:
        return end, 0.0
    scan = scan_disclosure_text(narrative)
    if not scan.has_block:
        return end, 0.0

    from arp.llm.factory import build_llm_client
    from arp.platform.cost_tracker import estimate_cost_usd

    client = llm or build_llm_client(settings)
    issues = "\n".join(
        f"- [{f.severity}] '{f.matched_text}' ({f.category}): {f.reason} Suggested rewrite: {f.suggestion}"
        for f in scan.findings
    )
    prompt = f"Draft narrative:\n{narrative}\n\nFlagged disclosure phrases:\n{issues}"
    try:
        with telemetry.span("agent.disclosure_rewrite", block_count=len(scan.blocked)):
            out, usage = await client.complete_structured(
                system=_DISCLOSURE_REWRITE_SYSTEM,
                prompt=prompt,
                output_model=NarrativeRewrite,
            )
    except Exception:  # noqa: BLE001 -- preserve original narrative; downstream export guard still enforces BLOCK
        return end, 0.0

    model = usage.model or settings.llm_model
    cost = estimate_cost_usd(model, usage)
    candidate = (out.narrative or "").strip()
    if not candidate:
        return end, cost
    new_scan = scan_disclosure_text(candidate)
    if len(new_scan.blocked) >= len(scan.blocked):
        return end, cost

    final_id = end.get("final_artifact_id")
    unverified = unverified_numbers(candidate, artifacts[final_id]["payload_json"]) if final_id in artifacts else []
    updated = {
        **end,
        "narrative": candidate,
        "narrative_unverified": unverified,
        "disclosure_rewritten": True,
    }
    return updated, cost


async def run_loop(settings: Settings, question: str, principal: Principal, eid: uuid.UUID, max_turns: int,
                   llm: LLMClient | None = None, *, skill: Any | None = None) -> dict:
    """Runs up to `max_turns` turns and returns the exploration's end state with its turns, artifacts, model and cost."""
    allowed = skill.limited_capabilities if skill is not None else None
    turns: list[dict] = []
    artifacts: dict[str, dict] = {}
    outputs: dict[str, Any] = {}
    total, model, cap = 0.0, None, settings.exploration_max_cost_usd
    end = None
    for index in range(max_turns):
        try:
            action, model, cost = await next_action(settings, build_prompt(question, turns, max_turns), llm, skill=skill)
        except Exception as exc:  # noqa: BLE001 - RuntimeError, but also a ValidationError or gateway error after the clients' retries
            if not turns:
                raise  # nothing ran yet: the route answers 502 as on the single-turn path
            end = _stopped(("failed", f"model call for turn {index + 1} failed: {exc}", None), turns, artifacts, outputs)
            end["result"] = None
            break
        total += cost
        if action.action == "finish":
            end = _finish(action, turns, artifacts, outputs)
            end, rewrite_cost = await _maybe_rewrite_disclosure(settings, end, artifacts, total, cap, llm)
            total += rewrite_cost
            break
        code = action.code or ""
        stop = None
        if total > cap:
            stop = ("stopped", f"cost limit reached (${cap:.2f})", None)
        elif (used := sandbox.exploration_call_count(eid)) >= SESSION_CALL_LIMIT:
            stop = ("stopped", f"session call limit reached ({SESSION_CALL_LIMIT})", "session_call_limit")
        if stop:
            turns.append(_turn(index, code, "stopped", cost, error=stop[1]))
        else:
            turn, artifact, output, stop = await run_turn(
                settings, principal, eid, index, code, cost, used, allowed_capabilities=allowed)
            turns.append(turn)
            if artifact:
                artifacts[artifact["artifact_id"]], outputs[artifact["artifact_id"]] = artifact, output
        if stop:
            end = _stopped(stop, turns, artifacts, outputs)
            break
    if end is None:
        end = _stopped(("stopped", f"turn limit reached ({max_turns})", None), turns, artifacts, outputs)
    return {**end, "turns": turns, "artifacts": list(artifacts.values()), "model": model, "cost_usd": total}


def store(es: ExplorationStore, eid: uuid.UUID, question: str, out: dict, source_ask_id: str | None) -> dict:
    """Stores the exploration, then its artifacts, then points it at its final artifact, in one transaction. `code`,
    `result` and `tool_calls` come from the final turn, so every single-turn reader keeps working."""
    final = out["final_turn"] or {}
    now = datetime.now(UTC)
    row = AgentExploration(
        id=eid, question=question, code=final.get("code", ""), status=out["status"], result=out["result"],
        error=out["error"], tool_calls=final.get("tool_calls", []), model=out["model"],
        cost_usd=Decimal(repr(out["cost_usd"])), created_at=now, source_ask_id=source_ask_id,
        turns_json=out["turns"], narrative=out["narrative"], narrative_unverified=out["narrative_unverified"],
        breach=out["breach"])
    with Session(es.engine) as s, s.begin():
        s.add(row)
        s.flush()
        s.add_all([AgentArtifact(exploration_id=eid, created_at=now, **a) for a in out["artifacts"]])
        s.flush()
        row.final_artifact_id = out["final_artifact_id"]
    return es.get(str(eid))


async def explore(es: ExplorationStore, settings: Settings, question: str, principal: Principal, *, max_turns: int,
                  llm: LLMClient | None = None, source_ask_id: str | None = None, skill: Any | None = None) -> dict:
    """A multi-turn exploration (`max_turns` 2..5), stored whatever its outcome."""
    eid = uuid.uuid4()
    out = await run_loop(settings, question, principal, eid, max_turns, llm, skill=skill)
    return store(es, eid, question, out, source_ask_id)
