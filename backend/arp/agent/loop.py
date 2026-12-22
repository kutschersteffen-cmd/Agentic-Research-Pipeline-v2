"""The deciding steps of an Ask turn as one bounded loop (spec one-ask-loop). Step 1 is the router's `TurnRouting`; a
`read` runs, and the model may then look at the result and go on: another read, or an `answer` written from the reads.
At most `MAX_STEPS` model calls per turn. `documents`, `plan`, `edit` and `code` are accepted from step 1 only, in
`arp/api/routers/agent.py`, before any tool result is in a prompt."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from arp.agent import vote_summary
from arp.agent.narrative_check import unverified_numbers
from arp.agent.quant_loop import _DISCLOSURE_REWRITE_SYSTEM, NarrativeRewrite
from arp.agent.router import TurnRouting, failed, run_read, system_prompt
from arp.agent.skills import Skill
from arp.compliance.disclosure_guard import scan_disclosure_text
from arp.config import Settings
from arp.core.auth import Principal

MAX_STEPS = 4
MODEL_TIMEOUT_S = 120
SHOWN_ITEMS = 30  # of every top-level list of a read the model sees
SHOWN_BYTES = 16_384
NO_DATA = "no data was read for this answer"
_BRIEF = re.compile(r"\[Output format:\s*Executive Brief\]\s*$", re.IGNORECASE)


@dataclass
class Ask:
    """What the loop needs of the request: the question and where it was asked, the caller, the turn's settings and
    skill, the model for the steps after the first and the step-1 prompt every later prompt starts from."""

    question: str
    context: dict[str, Any]
    trust_floor: str
    who: Principal
    settings: Settings
    skill: Skill | None
    llm: Any
    base_prompt: str
    has_document: bool = False


def _plain(result: Any) -> Any:
    return result.model_dump(mode="json") if isinstance(result, BaseModel) else result


def shown(result: Any) -> str:
    """What the model sees of a read: no `provenance`, every top-level list cut to its first items, the JSON cut to a
    size with a final `(cut)` line, then the provenance warnings."""
    body = result
    if isinstance(result, dict):
        body = {k: (v[:SHOWN_ITEMS] if isinstance(v, list) else v) for k, v in result.items() if k != "provenance"}
    text = json.dumps(body, default=str, ensure_ascii=False)
    raw = text.encode()
    if len(raw) > SHOWN_BYTES:
        text = raw[:SHOWN_BYTES].decode(errors="ignore") + "\n(cut)"
    provenance = result.get("provenance") if isinstance(result, dict) else None
    warnings = provenance.get("warnings") if isinstance(provenance, dict) else None
    return text + (f"\nWarnings: {json.dumps(warnings, default=str, ensure_ascii=False)}" if warnings else "")


def _step_prompt(ask: Ask, reads: list[dict[str, Any]], error: str | None) -> str:
    parts = [ask.base_prompt, "Reads so far, oldest first:"]
    parts += [f"Read {i}: {r['capability']} {json.dumps(r['args'], default=str, ensure_ascii=False)}\n{shown(r['result'])}"
              for i, r in enumerate(reads, 1)] or ["(none)"]
    if error:
        parts.append(f"The last read failed: {error}\nCorrect the call, or answer from the reads above.")
    return "\n".join(parts)


def _step_system(ask: Ask, reads: list[dict[str, Any]]) -> str:
    system = system_prompt(ask.has_document, ask.skill, later=True)
    votes = [r for r in reads if r["capability"] in vote_summary.SUMMARY_CAPABILITIES]
    if votes and isinstance(votes[-1]["result"], dict):
        system += "\n\n" + vote_summary.rules(ask.question, votes[-1]["result"])
    return system


async def _next(ask: Ask, reads: list[dict[str, Any]], error: str | None) -> TurnRouting | None:
    """The model's next decision; None when the call fails, times out or answers something that is not a `TurnRouting`."""
    try:
        out, _usage = await asyncio.wait_for(
            ask.llm.complete_structured(system=_step_system(ask, reads), prompt=_step_prompt(ask, reads, error),
                                        output_model=TurnRouting), MODEL_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - the reads so far stand
        return None
    return out


async def _guarded(text: str, ask: Ask) -> str:
    """The text, rewritten once when it holds a BLOCK public-disclosure phrase (the rewrite is kept only when it clears some)."""
    scan = scan_disclosure_text(text)
    if not scan.has_block or ask.settings.standins_dir is not None:
        return text
    issues = "\n".join(f"- [{f.severity}] '{f.matched_text}' ({f.category}): {f.reason} Suggested rewrite: {f.suggestion}"
                       for f in scan.findings)
    try:
        out, _usage = await ask.llm.complete_structured(
            system=_DISCLOSURE_REWRITE_SYSTEM, prompt=f"Draft narrative:\n{text}\n\nFlagged disclosure phrases:\n{issues}",
            output_model=NarrativeRewrite)
    except Exception:  # noqa: BLE001 - the export guard still enforces BLOCK
        return text
    candidate = (out.narrative or "").strip()
    return candidate if candidate and len(scan_disclosure_text(candidate).blocked) < len(scan.blocked) else text


def _done(reads: list[dict[str, Any]], narrative: str | None = None, unverified: list[float] | None = None) -> dict[str, Any]:
    """The last read is the turn's own; the ones before it are `earlier_reads`, oldest first."""
    last = reads[-1]
    return {"status": "done", "result": last["result"], "capability": last["capability"], "narrative": narrative,
            "narrative_unverified": unverified or [],
            "earlier_reads": [{"capability": r["capability"], "result": r["result"]} for r in reads[:-1]]}


def _stopped(reads: list[dict[str, Any]], error: str | None, narrative: str | None = None) -> dict[str, Any]:
    """The turn ends with what it has: the reads that worked, or the read's message when none did."""
    return _done(reads, narrative) if reads else failed(error or NO_DATA)


async def _answered(ask: Ask, reads: list[dict[str, Any]], text: str | None) -> dict[str, Any]:
    if not (text or "").strip():
        return _done(reads)
    final = await _guarded(text.strip(), ask)
    return _done(reads, final, unverified_numbers(final, [r["result"] for r in reads]))


async def run(first: TurnRouting, ask: Ask) -> dict[str, Any]:
    """Runs step 1's `read` (or `answer`) and the steps after it; the outcome is a done turn with the last read as its
    result and the earlier ones in `earlier_reads`, or a failed one."""
    reads: list[dict[str, Any]] = []
    routing, calls, retried, error = first, 1, False, None
    while True:
        if routing.route == "answer":
            return await _answered(ask, reads, routing.text) if reads else failed(NO_DATA)
        if routing.route != "read":  # a write route after step 1: not accepted, the turn ends with what it has
            return _stopped(reads, error)
        refusal = ask.skill.refusal("read", routing.capability) if ask.skill else None
        outcome = failed(refusal) if refusal else await run_in_threadpool(
            run_read, routing, ask.context, ask.trust_floor, ask.who)
        if outcome["status"] == "done":
            reads.append({"capability": routing.capability, "args": routing.args or {}, "result": _plain(outcome["result"])})
            error = None
            if not (routing.then_continue or _BRIEF.search(ask.question)):
                return _done(reads)
            if calls >= MAX_STEPS:
                return _done(reads, f"Incomplete: step limit reached ({MAX_STEPS})")
        else:
            error = outcome["error"]
            if not outcome.get("retry") or retried or calls >= MAX_STEPS:
                return _stopped(reads, error, f"Not read: {error}")
            retried = True
        next_step = await _next(ask, reads, error)
        if next_step is None:
            return _stopped(reads, error)
        routing, calls = next_step, calls + 1
