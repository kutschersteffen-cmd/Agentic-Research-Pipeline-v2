---
type: runtime architecture
title: Runtime, worker and the job engine
description: How background work runs in v2. The API writes rows to the Postgres jobs table, `arp worker run` claims them with SKIP LOCKED under a heartbeat lease, one elected leader runs the schedulers and the periodic loops, and job kinds are registered in the runtime layer. Notes the threads and run files that remain.
tags: [worker, jobs, postgres, leases, schedulers, runtime]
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
  - id: openwiki-source-9a176e75effccf8863826bbd
    resource: repo://backend/arp/worker/project_runs.py
generated: { by: "claude-code", at: "2026-12-24T21:43:41.614Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:43:41.614Z
---

# Runtime, worker and the job engine

Work that outlives a request is a row in the `jobs` table. The API creates the run, writes the row and returns; a
separate process, `arp worker run`, claims and executes it. This replaced the in-process asyncio launcher of v1, and
no code in `backend/arp` calls `keep_task` any more.

## Enqueue

`enqueue` in `backend/arp/job_runtime/jobs.py` inserts a `queued` row with the kind, its JSON params, an optional
`run_id` and the kind's `max_attempts`. A unique partial index `uq_jobs_active_run` allows one queued or running job per
run, and `uq_jobs_active_plan` one `plan_run` job per plan: a second enqueue raises `RunBusy`. Helpers wrap it: `enqueue_run` (kind `run`), `enqueue_new_run` and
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
`attempts < max_attempts`, otherwise it is failed with `interrupted` and the kind's `on_fail` runs. At startup and every
12 heartbeats `sweep_orphans` calls each kind's `sweep` and `sweep_runs`, which end rows that claim to be `running` with no
job behind them. A kind that owns a row (a turn, an upload, a review) therefore sets `on_fail` and `sweep` so that row never
stays `running`. Code that asks whether a run is still going uses `job_alive`: a queued job, or a running one whose lease has
not run out.

## Job kinds

`register_job_kinds` in `backend/arp/runtime/job_kinds.py` registers the 32 kinds at `wire()` time:

- `run`, `theme_run` and `identity_run`, which may be retried: attempts two and three resume the run.
- run-shaped kinds with one attempt, whose loss fails the run: risk theme run, taxonomy research, dossier research, RFP
  detection and drafting, authority taxonomy, calibration, emerging themes, transition refresh, barrier derivation.
- kinds that own a row outside `runs` and mostly have a timeout: presentations, refine, agent and desk turns, plan runs,
  uploads and library reads, run reviews, schema drafts, theme graph proposals, profile tests, project calibrations, the
  release of a data state.
- voting and engagement: backtest, comparison, gap fill, filings, analysis and the tracker check.

Handlers live in `backend/arp/runtime/job_handlers.py`. The runtime layer owns this registration so domains never import the
worker.

## The worker process

`arp worker run` (`backend/arp/worker/main.py`) always runs the job loop. Unless started with `jobs_only`, it also
competes for a Postgres advisory leader lock; the one instance that wins starts the schedulers and the plan worker, the
others only run jobs. Every 10 seconds the leader checks that its lock connection still answers; when it is gone it stops
its schedulers at once and competes again. Every 10 seconds the leader checks that its lock connection still answers; when it is gone it stops
its schedulers at once and competes again. The schedulers (`_build_schedulers`) are runs, taxonomy researcher, calibration, emerging themes,
light scan, portfolio monitoring, publishing and review analytics, built in `backend/arp/runtime/schedulers.py`. The
leader also runs one loop each for:

- trace retention and an attempt check;
- scheduled Argus runs (`backend/arp/worker/scheduled_runs.py`);
- Argus projects, hourly: company lists brought up to date and automatic runs (`backend/arp/worker/project_runs.py`);
- data states whose release is due, every five minutes (`backend/arp/worker/data_states.py`);
- the engagement tracker control, hourly when both connections are set up (`backend/arp/worker/tracker_control.py`);
- the daily load of voting files, when `vds_auto_load` is on (`backend/arp/worker/vds_autoload.py`).

The API does not start schedulers.

## The plan worker

`start_plan_worker` (`backend/arp/orchestration/plan_worker.py`) scans for runnable plans every `plan_worker_seconds`.
It only queues: a `plan_run` job for every running plan nobody works on, and for a plan at a review gate once the review is
done. The job runs the plan to its next gate or its end, and a lost lease leaves the plan for the next attempt.

## What is still not a job

- Daemon threads remain: the thread a `plan_run` job runs its plan on, the observation fill started by the API
  (`backend/arp/stewardship/universe.py`), the heartbeat thread, and the in-process runner used by tests
  (`jobs_in_process`).
- A run's inputs (schema, step settings, start request, ...) are rows in `run_inputs` now, but restatement candidates,
  `regrounds.jsonl` and downloaded documents are still files under `runs/<run_id>/`, so the API and the worker must see the
  same disk.

See also [System architecture](overview.md) and [Runs, persistence and review](../operations/runs-and-review.md).
