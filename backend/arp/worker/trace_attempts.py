"""The worker's attempt check: every minute, an attempt that still says `running` while its run has no active job
is marked `interrupted` (spec argus-run-backend, slice 2). A resume does the same for the attempt it follows."""

from __future__ import annotations

from arp.db import trace_store
from arp.db.runs import RunStore
from arp.job_runtime.jobs import job_alive


def interrupt_dead_attempts(run_store: RunStore) -> int:
    """Marks the attempts of runs nobody is running `interrupted`; returns how many."""
    dead = [(run_id, attempt_no) for run_id, attempt_no in trace_store.running_attempts()
            if not job_alive(run_store.dsn, run_id)]
    for run_id, attempt_no in dead:
        trace_store.interrupt_attempt(run_id, attempt_no)
    return len(dead)
