---
type: runtime architecture
title: Runtime, worker and the job engine
description: How background work runs in v2. The API writes rows to the Postgres jobs table, `arp worker run` claims them with SKIP LOCKED under a heartbeat lease, one elected leader runs the schedulers and the plan worker, and job kinds are registered in the runtime layer. Notes the threads and run files that remain.
tags: [worker, jobs, postgres, leases, schedulers, runtime]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-20T17:32:31.802Z
sources:
  - id: openwiki-source-0999d3dca6df18bf3c7b6a57
    resource: repo://backend/arp/argus/scheduled_runs.py
  - id: openwiki-source-8ddd9726c2c9bdeb05540951
    resource: repo://backend/arp/job_runtime/jobs.py
  - id: openwiki-source-2ac0ba4e87cb6df9254169ee
    resource: repo://backend/arp/orchestration/plan_worker.py
  - id: openwiki-source-d655fa5b48cd5818c784afb8
    resource: repo://backend/arp/runtime/job_kinds.py
  - id: openwiki-source-775b8d1c9aa91d65eb8e5e52
    resource: repo://backend/arp/worker/main.py
generated: { by: "claude-code", at: "2026-12-20T17:32:31.802Z" }
---

# Runtime, worker and the job engine

Work that outlives a request is a row in the `jobs` table. The API creates the run, writes the row and returns; a
separate process, `arp worker run`, claims and executes it. This replaced the in-process asyncio launcher of v1, and
no code in `backend/arp` calls `keep_task` any more.

## Enqueue

`enqueue` in `backend/arp/job_runtime/jobs.py` inserts a `queued` row with the kind, its JSON params, an optional
`run_id` and the kind's `max_attempts`. A unique partial index `uq_jobs_active_run` allows one queued or running job per
run: a second enqueue raises `RunBusy`. Helpers wrap it: `enqueue_run` (kind `run`), `enqueue_new_run` and
`enqueue_other`, which both finish the just-created run as `failed` when no job can be queued, so a run never sits
`running` without a job. The settings the request ran under travel in the params (`settings_patch`; secrets are never
stored). Routers reach this through `schedule_job` in `backend/arp/api/run_scheduling.py`, which first builds the LLM
clients so a missing key fails before any run exists.

## Claim, lease and heartbeat

`work()` is the loop of one worker process. While fewer than `job_slots` jobs run it claims one with a single
`UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED)` statement (`_CLAIM`): oldest first, only registered kinds,
and jobs of a batch strictly in batch order. The claim sets `lease_owner`, bumps `attempts` and sets
`lease_expires_at`. A heartbeat thread (`_beat_loop`) renews the leases of all held jobs every
`job_heartbeat_seconds`; a job whose renewal reports it lost, or whose renewals keep failing near expiry (`_fence`), is
cancelled so another worker never runs it a second time alongside it. A job ends with `done` or `failed`
(`_FINISH` only if the lease owner still matches). On shutdown `stop()` cancels the tasks, waits for their threads, then
expires their leases at once.

## Recovery and sweeping

Every heartbeat interval each worker calls `recover`: a `running` job whose lease ran out goes back to `queued` while
`attempts < max_attempts`, otherwise it is failed with `interrupted` and the kind's `on_fail` runs. At startup
`sweep_orphans` calls each kind's `sweep`, which ends rows that claim to be `running` with no job behind them. A kind
that owns a row (a turn, an upload, a review) therefore sets `on_fail` and `sweep` so that row never stays `running`.

## Job kinds

`register_job_kinds` in `backend/arp/runtime/job_kinds.py` registers the kinds at `wire()` time: `run` and the other run
types (retries allowed, `on_fail` ends the run as failed), further run-shaped kinds (risk theme run, taxonomy research,
dossier research, RFP, authority taxonomy, calibration, emerging themes, transition refresh), and request-shaped kinds
with timeouts (presentation, refine turn, desk upload and turn, run review, schema draft, profile test). Handlers live in
`backend/arp/runtime/job_handlers.py`. The runtime layer owns this registration so domains never import the worker.

## The worker process

`arp worker run` (`backend/arp/worker/main.py`) always runs the job loop. Unless started with `jobs_only`, it also
competes for a Postgres advisory leader lock; the one instance that wins starts the schedulers and the plan worker, the
others only run jobs. The schedulers (`_build_schedulers`) are runs, taxonomy researcher, calibration, emerging themes,
light scan, portfolio monitoring, publishing and review analytics, built in `backend/arp/runtime/schedulers.py`. The
leader also runs trace retention, an attempt check and scheduled Argus runs. The API does not start schedulers.

## The plan worker

`start_plan_worker` (`backend/arp/orchestration/plan_worker.py`) scans for runnable plans every `plan_worker_seconds`.
Each plan it picks up runs in its own daemon thread, protected by a plan lease; a restart drops the thread and the next
scan resumes the plan.

## What is still not a job

- Daemon threads remain: one per plan (above), the observation fill started by the API
  (`backend/arp/stewardship/universe.py`), the heartbeat thread, and the in-process runner used by tests
  (`jobs_in_process`).
- A run's input and side files (`step_settings.json`, `inputs.json`, `schema.json`, ...) are files under
  `runs/<run_id>/`, so the API and the worker must see the same disk.
- `run_lease` (a Postgres advisory lock on the run id, `backend/arp/job_runtime/jobs.py`) predates the job engine. Plan
  execution and the resume endpoints still take it so they can answer 409 at once, but job workers do not take it for
  jobs they claim. Code that asks whether a run is still going must use `job_alive`; `_still_going` in
  `backend/arp/argus/scheduled_runs.py` still probes the advisory lock, which the audit of 2026-12-20 flagged as letting
  scheduled runs overlap.

See also [System architecture](overview.md) and [Runs, persistence and review](../operations/runs-and-review.md).
