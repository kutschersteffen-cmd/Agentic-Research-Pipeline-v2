# Finish the job engine: plans, agent turns and barrier derivation as jobs, sweeps for run-owning kinds

Status: Approved (self-approved 2026-12-20 under the owner's H1 to H17 rule, after spec-critic: 27 findings fixed)
Slug: `job-engine-completion`
Risk: `risk:high` for slice 1 (Alembic revision), `risk:normal` for slices 2 to 4.
Size: `L`, four slices, one PR each. Each PR says `Spec: job-engine-completion`; a slice's PR runs the rows of its slice and
of the earlier slices.
Basis: audit of v2 main d97244b (2026-12-20), bundle H3: findings B1-02, B1-03, B2-E08, B2-D05, B2-D06, B2-D09
(`/mnt/project-files/audit-2026-12-20/REPORT.md`, B1.md, B2.md). The owner chose "S fixes now, job-engine spec next" on the
H3 card; the small fixes are PR #716. Continues `postgres-job-engine` (2026-12-13), whose A1 finding it closes.

## Summary

Since `postgres-job-engine` almost all background work is a row in `jobs`, claimed and leased by `arp worker run`. Four
things are still outside it:

1. **Plans** run in an unbounded `threading.Thread` per due plan, guarded by the old advisory `run_lease`
   (`plan_executor.py`, `plan_worker.py`). A dropped connection frees that lease while the thread runs on.
2. **The plan worker becomes an enqueuer.** `scan()` in the leader no longer runs plans: for every `running` plan with no
   active job, and every `awaiting_review` plan whose waiting call `reviewed()` accepts, it enqueues a `plan_run` job. The
   thread per plan (`_in_thread`) goes. `POST /api/plans/{id}/run` claims the plan, enqueues the job itself and keeps
   answering 202, so a run starts at the next worker poll, not the next scan. `max_attempts` is 3: attempts 2 and 3
   resume, because `run_plan` reuses finished calls. A plan's timeout is none (as today).
3. **`run_lease` is deleted**, `RunBusy` stays (the engine uses it). The probes in `api/routers/runs.py` and
   `api/routers/argus.py` go; the real guard there is `uq_jobs_active_run`. `plan_alive` becomes "has an active `plan_run`
   job". `argus/scheduled_runs.py` already skips a run that has an active job (`job_alive`, PR #716) and no longer touches
   the lease. `arp plan worker` (`cli/plan.py`) enqueues like the leader's scan and prints the plan ids it enqueued;
   `arp plan run` keeps running one plan in the foreground. `run_plan` is called only from the `plan_run` handler, that
   command and tests: the unique index, not a lease, stops a second job for the same plan.
4. **Agent turns: only the long routes become jobs.** The router call and the `read` route stay in the request (one fast
   model call, a typed read). `code` and `plan` become kind `agent_turn`; `documents` stays inline. `POST /api/agent/turns`
   for those routes stores the turn with `status: "running"` and answers 200 at once with it; the client polls
   `GET /api/agent/turns/{id}` (exists) until `status` is not `running`. `AgentTurn.status` already has `done`, `running`,
   `draft` and `failed`; no field is added. A finished `plan` turn is `draft` with its `plan_id`, as today; a finished
   `code` turn is `done`; a failed one is `failed` with `error`. `edit` already answers `running` with its own refine
   turn and is unchanged. Kind `agent_turn`: `max_attempts` 1, timeout 30 minutes, `on_fail` marks the turn `failed`
   with `error` `interrupted`, and a `sweep` ends `running` turns older than `ORPHAN_AFTER_MINUTES` that no `agent_turn`
   job names (as `refine_turns.sweep` does, with `no_job_names`).
## Decisions (defaults taken; the owner allows self-approval)

1. **Plans: one job kind `plan_run`, no `run_id`.** Plans are not rows of `runs`, so the `uq_jobs_active_run` guard does not
   apply. Slice 1 adds a partial unique index on `(params->>'plan_id')` for kind `plan_run` while queued or running, so a
   second job for a plan raises `RunBusy`. The job runs `run_plan(..., return_at_gate=True)` as today: it ends at a review
   gate with the plan `awaiting_review`.
2. **The plan worker becomes an enqueuer.** `scan()` in the leader no longer runs plans: for every `running` plan with no
   active job, and every `awaiting_review` plan whose waiting call `reviewed()` accepts, it enqueues a `plan_run` job. The
   thread per plan (`_in_thread`) goes. `POST /api/plans/{id}/run` claims the plan and enqueues the job itself, so a run
   starts at the next worker poll, not the next scan. `max_attempts` is 3: attempts 2 and 3 resume, because `run_plan`
   reuses finished calls. A plan's timeout is none (as today).
3. **`run_lease` is deleted** with `RunBusy` kept (the engine uses it). The probes in `api/routers/runs.py` and
   `api/routers/argus.py` go; the real guard there is `uq_jobs_active_run`. `plan_alive` becomes "has an active
   `plan_run` job".
4. **Agent turns: only the long routes become jobs.** The router call and the `read` route stay in the request (one fast
   model call, a typed read). `code` and `plan` become kind `agent_turn`; `documents` stays inline. `POST /api/agent/turns` for those routes stores the turn with `status: "running"` and
   answers 200 at once with it; the client polls `GET /api/agent/turns/{id}` (exists) until `status` is `done` or
   `failed`. `AgentTurn` gets `status` (`done` is the default, so stored turns and fast routes read as today). `edit`
   already answers `running` with its own refine turn and is unchanged.
5. **`/turns/stream` follows.** For `code` and `plan` it enqueues the same job and streams `status` events while it polls
   the stored turn, then `delta` and `done` as today. If the stream ends without `done` (the API restarted), the client
   polls the turn. For other routes it is unchanged.
6. **Barrier derivation: kind `barrier_derivation`** with the run (run type `transition_barrier_derivation`) as its
   `run_id`; `max_attempts` 1, timeout 60 minutes. `POST /derive` (200) and `POST /cells/{code}/{region}/choices` (201)
   create the run, enqueue, and answer `{run_id}` (the choice route also `id`) at once; today they answer after the run.
   The pages poll `GET /api/runs/{id}` and read the cell when it is `completed`. `on_fail` fails the run.
7. **One periodic sweep for run-owning kinds.** `sweep_orphans` runs every `job_heartbeat_seconds * 12` (3 minutes at the
   default 15 s) in every worker, not only at start. A generic sweep ends a `runs` row that is `pending` or `running`,
   whose `updated_at` is more than `ORPHAN_AFTER_MINUTES` (5) ago, that at least one `jobs` row of any status has named
   (`jobs.run_id`), and that has no `queued` or `running` job: `failed`, `interrupted`, with a `run_failed` event. A
   queued batch sub-run has a queued job and is not touched; a run no job ever named (a CLI run in the foreground) is not
   touched either.
8. **A failing `on_fail` is visible.** The error is appended to the job row's `error` (`interrupted; on_fail failed: ...`)
   and the sweep of decision 7 picks the row up on its next pass.
9. **Progress counters come from rows, not increments.** `completed_count` and `failed_count` of a run are set to the
   number of distinct company keys with a result row, and with an error row that is not a review row and no result
   row; `review_count` to the number of distinct review items (`item_key`) of the run, as the old per-item increments counted them; every time one is written.
   A job that runs again after a lost lease therefore cannot count a company twice, and a crash between a result row
   and its counter (D09) heals at the next write. The cost counter stays additive (a model call that was made was paid).
10. **A re-run job does not repeat finished work.** Before a company's model calls, the handler reads whether its result
    row exists (it already does for `resume`); the cancelled task's threads stop writing after the lease is lost: every
    write in `run_company_batch` goes through a `still_mine()` check of the job's `lease_owner`, and a write from a job
    that no longer holds the lease is dropped and logged.
11. **Frontend.** `lib/useAskChat.ts` polls `GET /api/agent/turns/{id}` with `usePoll` (2 s) when the stream ends without
    `done` or a reloaded thread has a `running` turn; `BarrierCellDetail` and `TransitionBarrierAssessment` poll
    `GET /api/runs/{id}` with `usePoll` after derive or choose. No new screens. The API contract file and
    `schema.gen.ts` are regenerated per slice.
12. **Nothing is removed from the public API.** No field is added or removed; the two derive routes keep their path and
    body, and answer faster; `code` and `plan` turns answer `running` first.

## Slices

| # | What | Risk |
|---|------|------|
| 1 | `plan_run` kind, partial unique index (Alembic), `scan` as enqueuer, `arp plan worker`, `run_lease` and the dead probes deleted, `plan_alive` from jobs, plan state model rules | high |
| 2 | `agent_turn` kind for `code` and `plan` with `on_fail` and sweep, polling in `useAskChat`, `/turns/stream` over the same job, turn state model | normal |
| 3 | `barrier_derivation` kind, both routes answer at once, page polls the run | normal |
| 4 | Periodic generic sweep, visible `on_fail` errors, counters from rows (D09), write fencing (D06) | normal |

Slices 2 to 4 do not depend on each other; slice 1 comes first because it deletes `run_lease`.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | An approved plan, a worker running | `POST /api/plans/{id}/run` | 202 `{plan_id, status: "running"}`; one `jobs` row of kind `plan_run`, `params.plan_id` = the id, status `queued` or `running` | holdout |
| AC-2 | 1 | The plan of AC-1 with an active `plan_run` job | A second `POST /api/plans/{id}/run` | 409 and still one active `plan_run` row for the plan | holdout |
| AC-3 | 1 | A plan with a review gate at step 2, a worker running | The plan reaches the gate | The `plan_run` job is `done`; the plan is `awaiting_review`; no `plan_run` job is active | holdout |
| AC-4 | 1 | The plan of AC-3 with the waiting step reviewed | `scan()` is called once | A `plan_run` job is queued for the plan; after it runs the plan is `done` and step 2 was started once | unit |
| AC-5 | 1 | A running plan whose `plan_run` job lost its worker (lease expired, attempt 1 of 3) | `recover` runs, then a worker runs the job | Attempt 2 finishes the plan as `done`; steps that were `done` are not started again | holdout |
| AC-6 | 1 | A `running` plan with no job row | `scan()` is called once | One `plan_run` job is queued for it | unit |
| AC-7 | 1 | `backend/arp` on the PR's head | `grep -rn "run_lease" backend/arp` | No match | unit |
| AC-8 | 1 | A run with an active job | `POST /api/runs/{id}/resume` | 409 `Run <id> already has a worker` | holdout |
| AC-9 | 1 | The plan state model, steps run through the `plan_run` handler claimed from `jobs` | `pytest tests/state_models/test_plan_steps.py` | P1 to P6 hold | unit |
| AC-9b | 1 | The same model | The same | `P7: a plan has at most one active plan_run job` holds; with the unique index dropped (planted mutant) it fails | unit |
| AC-10 | 1 | A cancelled plan with an active `plan_run` job | The job reaches its next step | No step starts after the cancel; the plan stays `cancelled` | holdout |
| AC-10b | 1 | `arp plan worker --once` with one `running` plan without a job | It runs | Prints that plan's id; one `plan_run` job is queued; the plan has not run in this process | unit |
| AC-11 | 2 | A `code`-routed question, a worker running, a sandbox stand-in that takes 3 s | `POST /api/agent/turns` | Answers 200 in under 2 s with `status` `running`, a `turn_id` and `result` null; one `jobs` row of kind `agent_turn` | holdout |
| AC-12 | 2 | The turn of AC-11, the stand-in returns the answer text `42` | `GET /api/agent/turns/{id}` until `status` is not `running` | `status` is `done` and the answer text in `result` is `42` | holdout |
| AC-13 | 2 | The same, the API process restarted while the job runs | The job finishes | `GET /api/agent/turns/{id}` returns `done` with the answer `42` | holdout |
| AC-14 | 2 | A `read`-routed question | `POST /api/agent/turns` | `status` is `done` in the same response, as on `main` | holdout |
| AC-15 | 2 | The `agent_turn` job given up (worker lost, attempt 1 of 1) | `recover` runs | The turn's `status` is `failed` with `error` `interrupted` | holdout |
| AC-15b | 2 | A turn stored `running`, older than 5 minutes, with no `agent_turn` job | `sweep_orphans` runs | The turn's `status` is `failed`, `error` `interrupted` | holdout |
| AC-16 | 2 | A `plan`-routed question | `POST /api/agent/turns/stream` | A `status` event first, then a `done` event whose turn has `status` `draft` and a `plan_id`; one stored turn for that `turn_id` | holdout |
| AC-17 | 2 | The Ask panel on `#/home`, a code question, the stack's worker running | Type the question, press Enter | An element with `role="status"` reads `Running analysis…`, then the stand-in's answer shows; after a reload of the page the same answer shows | holdout |
| AC-17b | 2 | The same, the API restarted while the turn runs | Reload the page | The answer appears without typing the question again | holdout |
| AC-18 | 3 | A derivation of one cell, a worker running, a fetch stand-in that takes 3 s | `POST /api/transition-barrier/derive` | 200 in under 2 s with `run_id`; the run is `running`; one `jobs` row of kind `barrier_derivation` | holdout |
| AC-19 | 3 | The run of AC-18 | `GET /api/runs/{id}` until it is not `running` | `completed`; `GET /api/transition-barrier/cells/{code}/{region}` has a `latest_result` whose run id is that run | holdout |
| AC-20 | 3 | The `barrier_derivation` job given up | `recover` runs | The run is `failed` with `error` `interrupted` | holdout |
| AC-21 | 3 | A valid choice, a worker running | `POST /api/transition-barrier/cells/{code}/{region}/choices` | 201 in under 2 s with `id` and `run_id`; the run is `running`, then `completed` as in AC-19 | holdout |
| AC-21b | 3 | The barrier cell page of a cell, a 3 s fetch stand-in | Press the derive button | A working state shows, then the cell's new `latest_result`; after a reload the same result shows | holdout |
| AC-22 | 4 | `job_heartbeat_seconds` 15, a worker running, an extraction run with a `done` job row, status `running`, `updated_at` 10 minutes old, no active job | One sweep period (3 minutes) passes | The run is `failed`, `error` `interrupted`, with one `run_failed` event | unit |
| AC-23 | 4 | A `pending` run with a `queued` job, `updated_at` 10 minutes old | A sweep runs | The run is unchanged | unit |
| AC-24 | 4 | A kind whose `on_fail` raises `ValueError("x")` | The job is given up | The job row's `error` is `interrupted; on_fail failed: ValueError: x` | unit |
| AC-24b | 4 | The run of AC-24, still `running`, `updated_at` 10 minutes old | A sweep runs | The run is `failed`, `interrupted`, one `run_failed` event | unit |
| AC-25 | 4 | A run of 3 companies, the job lost after 2 results, attempt 2 resumes | The run ends | `completed_count` is 3 | unit |
| AC-26 | 4 | A result row stored and the process killed before the counter was set | The next result is written | `completed_count` equals the number of result rows | unit |
| AC-27 | 4 | A job whose lease was lost, its thread still writing | The thread writes a result row | The row is not stored | unit |
| AC-27b | 4 | The same | The same | A warning naming the job id is logged | unit |
| AC-27c | 4 | The same, attempt 2 runs the company | Attempt 2 ends | The company has exactly one result row | unit |
| AC-28 | 4 | The job state model | `pytest tests/state_models/test_jobs.py` | J1 to J7 hold, plus `J8: a run with a job row and no active job, older than the orphan age, is not left running after a sweep` (planted mutant: the sweep removed) | unit |
| AC-28b | 2 | The new model `tests/state_models/test_agent_turns.py` | `pytest` it | `T1: a turn that left running never returns to running` and `T2: after a sweep no turn is running, older than the orphan age, without an active agent_turn job` hold (planted mutants for both) | unit |
| AC-29 | all | A `read` question; `POST /api/plans`; `GET /api/runs/{id}/failure`; `GET /api/agent/turns/{id}` of a turn stored before the change | Called as on `main` | The same status codes and the same keys and types in the bodies | holdout |
| AC-30 | all | A scheduled run whose previous run has an active job | The scheduler fires | No new run is created; `skipped_slots` of the previous run goes up by 1 | unit |

Must not change: scheduled-run skipping (AC-30) and the worker leader behaviour of PR #716; `read` turns answer in the
request (AC-14); the plan review gate (AC-3, AC-4); `GET /api/agent/turns/{id}` of a stored turn (AC-29).

### Earlier rows this spec supersedes

The test-writer finds, and retires in the same holdout PR, rows of `postgres-job-engine`, `agent-turn-router`,
`agent-panel-code-mode` and the transition-barrier specs that read a turn, a derive route or a plan thread as
synchronous (a `POST /api/agent/turns` that carries the code result; `POST /derive` that has finished when it answers).
It lists them in its PR.

## Out of scope

Moving `run_dir` side files into Postgres (B1-05), the 17 await-less async routes (B1-04) and any change to run
resumption rules.
