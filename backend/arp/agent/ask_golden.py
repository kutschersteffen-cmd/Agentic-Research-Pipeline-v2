"""Ask golden set (spec one-ask-loop, Quality gate): each case is a question posted to `POST /api/agent/turns` on the
app in this process, so the same runner scores the old and the new code. No worker runs: `code`, `documents`, `plan`
and `edit` cases are scored on the router's decision and the first response. The LLM disk cache is off, and the calls
and cost of each case are counted at the model clients."""
from __future__ import annotations

import json
import statistics
import sys
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from arp.agent.golden import check_result

# Per type: (max model calls, median seconds, median cost in USD); None where the spec sets no budget (spec one-ask-loop,
# "Latency and cost budget"). `retry: true` on a case allows one more call.
SINGLE_READ = (1, 4.0, 0.002)
BUDGETS: dict[str, tuple[int, float, float] | None] = {
    "single_read": SINGLE_READ, "stewardship": SINGLE_READ, "documents": SINGLE_READ, "plan": SINGLE_READ,
    "edit": SINGLE_READ, "name": SINGLE_READ, "vote_summary": (2, 20.0, 0.02), "multi_read": (4, 45.0, 0.05), "code": None,
    "known": (0, 1.0, 0.0),  # answered without a model (spec agent-layer-parity)
}


@dataclass
class Observed:
    """What one posted question cost: the stored turn, the model calls it made, the reads it asked for."""

    turn: dict[str, Any]
    calls: int = 0
    cost: float = 0.0
    seconds: float = 0.0
    reads: list[dict[str, Any]] = field(default_factory=list)  # {capability, args} of every read run


@dataclass
class CaseResult:
    case: dict[str, Any]
    why: str | None  # None: the case passes
    observed: Observed


Post = Callable[[dict[str, Any]], Awaitable[Observed]]


def load_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _same(want: Any, got: Any) -> bool:
    """`want` is a text (case ignored), a list of alternatives inside a list, or any other value as it is."""
    if isinstance(want, str) and isinstance(got, str):
        return want.casefold() == got.casefold()
    return want == got


def _holds(want: Any, got: Any) -> bool:
    """`want` is a subset of `got`: dict keys all there and holding, list items each in `got` (an item that is itself a
    list is a set of alternatives, any one of which counts)."""
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _holds(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        items = got if isinstance(got, list) else [got]
        return all(any(_same(w, g) for w in (item if isinstance(item, list) else [item]) for g in items) for item in want)
    return _same(want, got)


def _reads(turn: dict[str, Any]) -> set[str]:
    done = [turn["capability"]] if turn.get("capability") else []
    return {*done, *(r["capability"] for r in turn.get("earlier_reads") or [])}


def score(case: dict[str, Any], seen: Observed) -> str | None:
    """None when the turn is what the case expects; else the first thing that is not."""
    turn, want = seen.turn, case["expected"]
    for key in ("route", "capability", "status"):
        if key in want and turn.get(key) != want[key]:
            return f"{key} is {turn.get(key)!r}, expected {want[key]!r}" + (f" ({turn['error']})" if turn.get("error") else "")
    missing = sorted(set(want.get("reads", [])) - _reads(turn))
    if missing:
        return f"did not read {', '.join(missing)}"
    if "args" in want:
        asked = [r["args"] for r in seen.reads]
        if not any(_holds(want["args"], a) for a in asked):
            return f"no read had the arguments {json.dumps(want['args'], ensure_ascii=False)}; asked {json.dumps(asked, ensure_ascii=False)}"
    if "narrative" in want and bool((turn.get("narrative") or "").strip()) != want["narrative"]:
        return "the turn has no narrative" if want["narrative"] else "the turn has a narrative"
    held = {"result": turn.get("result"), "earlier_reads": turn.get("earlier_reads"), "narrative": turn.get("narrative"),
            "error": turn.get("error")}
    return check_result(held, {k: want[k] for k in ("numbers", "texts") if k in want})


def _limit(case: dict[str, Any]) -> int | None:
    row = BUDGETS.get(case["type"])
    return None if row is None else row[0] + (1 if case.get("retry") else 0)


def budget_breaks(results: list[CaseResult]) -> list[str]:
    """What breaks the budget table: a case over its max calls, a type whose median seconds or cost is over its row."""
    breaks = [f"{r.case['id']}: {r.observed.calls} model calls, max {_limit(r.case)}"
              for r in results if _limit(r.case) is not None and r.observed.calls > _limit(r.case)]
    for kind, row in BUDGETS.items():
        mine = [r.observed for r in results if r.case["type"] == kind]
        if row is None or not mine:
            continue
        seconds, cost = statistics.median(o.seconds for o in mine), statistics.median(o.cost for o in mine)
        if seconds > row[1]:
            breaks.append(f"{kind}: median {seconds:.1f} s, budget {row[1]} s")
        if cost > row[2]:
            breaks.append(f"{kind}: median ${cost:.4f}, budget ${row[2]}")
    return breaks


async def run_cases(cases: list[dict[str, Any]], post: Post) -> list[CaseResult]:
    """One case at a time, so each case's calls and cost are its own."""
    results = []
    for case in cases:
        try:
            seen = await post(case)
            why = score(case, seen)
        except Exception as exc:  # noqa: BLE001 - a case that raised fails that case, not the run
            seen, why = Observed(turn={}), f"{type(exc).__name__}: {exc}"
        results.append(CaseResult(case, why, seen))
    return results


def summary(results: list[CaseResult], cases_name: str, min_pass: int, breaks: list[str] | None) -> tuple[list[str], bool]:
    """The printed lines and whether the run passes (a `must` case that fails, too few passes, a broken budget fail it)."""
    lines = [f"{r.case['id']}: {'pass' if r.why is None else 'fail: ' + r.why} "
             f"[{r.observed.calls} calls, ${r.observed.cost:.4f}, {r.observed.seconds:.1f} s]" for r in results]
    passed = sum(r.why is None for r in results)
    lines.append(f"{cases_name} golden: {passed}/{len(results)} passed (min {min_pass})")
    lines += [f"must case failed: {r.case['id']}" for r in results if r.case.get("must") and r.why is not None]
    lines += [f"budget: {b}" for b in breaks or []]
    ok = passed >= min_pass and not any(r.case.get("must") and r.why is not None for r in results) and not breaks
    return lines, ok


# --- Counting the model calls --------------------------------------------------------------------------------------


class Meter:
    """The model calls, their cost and the reads run since `reset`."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.calls, self.cost, self.reads = 0, 0.0, []


@contextmanager
def metered(meter: Meter) -> Iterator[None]:
    """Counts every `complete_structured` of the real clients (the Gemini and Claude clients, the stand-ins) and keeps
    the arguments of every read the turn runs, whichever route chose it (the fast route makes no model call)."""
    import arp.agent.router as reading
    from arp.llm.gemini_client import GeminiClient
    from arp.llm.langchain_client import LangChainAnthropicClient
    from arp.platform.cost_tracker import estimate_cost_usd
    from arp.standins import StandInLLMClient

    classes = (GeminiClient, LangChainAnthropicClient, StandInLLMClient)
    original = {c: c.complete_structured for c in classes}

    def wrap(cls):
        async def counted(self, **kwargs):
            out, usage = await original[cls](self, **kwargs)
            meter.calls += 1
            meter.cost += estimate_cost_usd(usage.model or getattr(self, "model", ""), usage)
            return out, usage
        return counted

    def run_read(routing, *rest):
        meter.reads.append({"capability": routing.capability, "args": dict(routing.args or {})})
        return reading.run_read(routing, *rest)

    # `run_read` is imported by name into the modules that call it; each is pointed at the recording one
    callers = [m for n in ("arp.api.routers.agent", "arp.agent.loop") if (m := sys.modules.get(n)) and hasattr(m, "run_read")]
    for cls in classes:
        cls.complete_structured = wrap(cls)
    for module in callers:
        module.run_read = run_read
    try:
        yield
    finally:
        for cls, method in original.items():
            cls.complete_structured = method
        for module in callers:
            module.run_read = reading.run_read
