"""Plan JSON for tests (spec declarative-plans D1): `plan(universe(), step("e", "extraction", ...))`."""
from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import patch

from arp.orchestration.plan_spec import dump


def step(id: str, kind: str, **args: Any) -> dict:
    return {"id": id, "kind": kind, "args": args}


def universe(id: str = "u", taxonomy_id: str = "t", source: str = "u.csv") -> dict:
    return step(id, "universe_build", taxonomy_id=taxonomy_id, source=source)


def ref(id: str, field: str = "run_id") -> dict:
    return {"ref": f"{id}.{field}"}


def plan(*steps: dict) -> str:
    return dump(list(steps))


def planned(*steps: dict):
    """What the planner model answers: the `PlanSteps` output of `fake_llm({"PlanSteps": [...]})`."""
    from arp.orchestration.plan_planner import PlanSteps

    return PlanSteps(steps=list(steps))


def scan_and_run(store, steps, reviewed) -> list[str]:
    """The plan worker's scan, then a worker (this process) running the `plan_run` jobs it queued with `steps`."""
    from sqlalchemy import text

    from arp.config import get_settings
    from arp.db.engine import get_engine
    from arp.job_runtime.jobs import run_now
    from arp.orchestration import plan_worker

    queued = plan_worker.scan(store, reviewed)
    with get_engine(store.dsn).connect() as conn:
        ids = [r[0] for r in conn.execute(text("SELECT id FROM jobs WHERE kind = 'plan_run' AND status = 'queued' ORDER BY id"))]
    with patch.object(plan_worker, "build_runtime", lambda _settings: (steps, reviewed)):
        asyncio.run(run_now(get_settings(), ids))
    return queued
