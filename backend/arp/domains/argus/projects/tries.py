"""The log of what was tried on a project: every dry run with what was expected of it and what came out.

The dry runs themselves are stored by `workbench.py`; this module reads them as a log and gives the calibration agent its
memory: a wording that brought nothing is not proposed again, and new wording is written with the earlier attempts in view."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from arp.config import Settings
from arp.db.runs import RunStore
from arp.domains.argus.projects import store, workbench
from arp.domains.argus.projects.gain import Gain
from arp.domains.argus.projects.improve import Idea

MAX_TOLD = 6  # earlier attempts per object type that the model sees, newest first
VERDICTS = {"better": "better", "maybe_chance": "could be chance", "no_better": "no better", "worse": "worse"}


class Try(BaseModel):
    """One dry run. `gain` is null while it runs, when it failed, when no value of its companies was checked, and when it only
    changes the review rules."""

    workbench_id: str
    started_at: str
    started_by: str
    status: Literal["running", "done", "failed"]
    kind: str | None = Field(description="Of the proposal it came from; null for a person's own change.")
    field_id: str | None = Field(description="Of the proposal; empty for a change of the tools.")
    expected: str | None = Field(description="What the proposal said it would do; null for a person's own change.")
    change: dict[str, Any] = Field(description="The workbench variant; empty for a dry run older than the log.")
    companies: int
    gain: Gain | None
    review_only: bool = Field(description="It changes nothing but the review rules or the limits of a check, so it cannot read more or fewer values right.")
    adopted_at: str | None
    adopted_by: str | None


class Tries(BaseModel):
    """`GET /api/argus/projects/{id}/tries`, newest first."""

    tries: list[Try]


def log(project_id: str, settings: Settings, run_store: RunStore) -> list[Try]:
    store.get_project(project_id)
    out = []
    for doc, status in workbench.settled(project_id, settings, run_store):
        proposal = doc.get("proposal") or {}
        out.append(Try(
            workbench_id=doc["workbench_id"], started_at=doc["started_at"], started_by=doc["started_by"], status=status, kind=proposal.get("kind"),
            field_id=proposal.get("field_id"), expected=proposal.get("sentence"), change=doc.get("change") or {}, companies=len(doc["companies"]),
            gain=doc.get("gain"), review_only=workbench.review_only(doc), adopted_at=doc.get("adopted_at"), adopted_by=doc.get("adopted_by")))
    return out[::-1]


# --- what the agent makes of it --------------------------------------------------------------------------------------


def _parts(change: dict[str, Any], part: str) -> dict[str, dict]:
    return (change.get("rules") or {}).get(part) or {}


def _targets(change: dict[str, Any]) -> set[tuple[str, str, str]]:
    """What a change touches: (fields or object_types, id, the key it sets)."""
    return {(part, i, key) for part in ("fields", "object_types") for i, c in _parts(change, part).items() for key in c}


def _outcome(t: Try) -> str:
    assert t.gain is not None
    return f"{t.gain.gained} more right, {t.gain.lost} fewer, {VERDICTS[t.gain.verdict]}"


def _same(change: dict[str, Any]) -> str:
    return json.dumps(change, sort_keys=True)


def with_memory(ideas: list[Idea], tries: list[Try]) -> list[Idea]:
    """The ideas without those whose very change was measured and brought nothing; one that sets anew what an earlier try
    set says how that try ended. A tool recommendation stays: it rests on the measurement, and as accurate but cheaper is a reason."""
    measured = [t for t in tries if t.gain]
    useless = {_same(t.change) for t in measured if t.gain and t.gain.verdict in ("no_better", "worse")}
    out = []
    for idea in ideas:
        if idea.kind != "tools" and _same(idea.change) in useless:
            continue
        before = next((t for t in measured if _targets(t.change) & _targets(idea.change)), None)
        told = [f"Tried on {datetime.fromisoformat(before.started_at):%d %b %Y}: {_outcome(before)}"] if before else []
        out.append(idea.model_copy(update={"evidence": [*idea.evidence, *told]}))
    return out


def told(tries: list[Try], field_ids: set[str], type_id: str | None) -> list[str]:
    """The earlier wordings of these fields and their search terms with what came out, for the model's prompt."""
    lines = []
    for t in tries:
        if t.gain is None:
            continue
        texts = [f"{i}, {key}: {c[key]}" for i, c in _parts(t.change, "fields").items() if i in field_ids
                 for key in ("extraction_instructions", "description") if c.get(key)]
        texts += [f"search_queries: {c['search_queries']}" for i, c in _parts(t.change, "object_types").items() if i == type_id and c.get("search_queries")]
        if texts:
            lines.append(f"- {'; '.join(texts)}\n  Result: {_outcome(t)}")
    return lines[:MAX_TOLD]
