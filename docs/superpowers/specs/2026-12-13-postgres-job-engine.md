# One Postgres job engine for all background work

Status: Approved (self-approved 2026-12-13 under the owner's standing rule, after five spec-critic rounds; the last finding fixed as the critic proposed)
Slug: `postgres-job-engine`
Risk: `risk:high` for every slice (slices 1 and 4 add Alembic revisions; slices 2 and 3 change how every background
task of the app starts and ends).
Size: `L`, four slices, one PR each. Each PR says `Spec: postgres-job-engine`; a slice's PR runs the rows of its slice
and of the earlier slices.
Basis: architecture review of v2 main 3a0a575 (2026-12-13, findings A1 and A2,
https://claude.ai/artifact/WJjj641gQtgnhoFhV8UFMk); the owner chose "Jetzt spezifizieren" on its card the same morning.

## Summary

Work that outlives a request runs today in four different ways, three of them inside the API process. A restart of
the API loses whatever was in flight: the queued sub-runs of an extraction batch are held only in RAM, and six
`keep_task` sites, the refine turn, two daemon threads and every `LocalJobLauncher` job die with the process. Six
separate reapers then guess, from timestamps, which `running` rows lost their task.

This spec gives the app one job engine in Postgres. The API writes a row to a new `jobs` table and returns. The
`arp worker run` process claims rows with `FOR UPDATE SKIP LOCKED`, keeps a lease alive with a heartbeat, and runs
the job. A job whose worker died is found by one shared recovery: it is retried or given up, and giving up writes
the same failure the old reapers wrote. Last, the run files that the worker writes and the API reads (event log, live
log, restatements, snapshots, per-company traces) move into Postgres next to `stage_events` and `model_calls`.

Who notices: the owner and analysts see runs, batches, desk questions, uploads, drafts and reviews survive an API
restart. Developers find one place where background work starts (`enqueue`) and one place where it is recovered.

## Decisions (defaults taken; the owner allows self-approval)

1. **Four slices, not three.** Moving the 15 other `LocalJobLauncher` sites and the 9 `keep_task`/thread sites in one
   PR is too large for one builder. Slice 2 moves the launcher sites, slice 3 the rest plus the shared recovery.
2. **Jobs run only in `arp worker run`.** Without a worker nothing starts; `scripts/launch_jupyter.sh` already
   starts one, and slice 1 adds one to `backend/scripts/e2e_stack.sh`. The setting `jobs_in_process` (default
   `false`) is for tests only: it makes the API run the jobs it enqueued, through the same claim.
3. **Retry after a lost worker.** A kind whose run type can be resumed (`orchestration/resume.py::_RESUME`: `theme`,
   `extraction`, `identity`, `discovery`, `xbrl_fetch`) gets 3 attempts, and attempts 2 and 3 run `resume_run`, which
   skips the companies already done. Every other kind gets 1 attempt: a lost desk question, upload, refine turn,
   draft, review, presentation or non-resumable run fails with today's message and the user starts it again.
   `risk_theme_run` also gets 1 attempt although its run type is `theme`: `create_risk_theme_run` stores no
   `extraction_schema_id`, so `resume_run` would raise `NotResumable` instead of continuing.
4. **Timeouts are wall-clock time per kind**, enforced by the worker that runs the job (table in slice 3). Desk and
   refine turns get 30 minutes (today: failed after 10 minutes without progress); reviews 15 minutes and profile tests
   2 hours as today; uploads 60 minutes as today; schema drafts 30 minutes (today: none, failed only at API start).
   Runs have no timeout.
5. **What stays on disk.** Downloaded documents, `schema.json`, `theme.json`, `step_settings.json`,
   `start_request.json`, `inputs.json`, `documents.json` and the other run-folder files not named in slice 4 stay in
   `runs_dir`. API and worker keep sharing `runs_dir` on one machine, as they do today for scheduled runs.
6. **Old run files** are copied into the new tables by `arp runs import-files` (also run by
   `scripts/demo_pack.py import`). The files are left where they are.
7. **Where the code goes.** The engine replaces `LocalJobLauncher` in the existing `arp/job_runtime/jobs.py`; the
   handlers of all kinds live in one new module `arp/runtime/job_kinds.py`, registered by `wire()`. No new top-level
   package (PR #529's rule). Moving the engine into `arp/platform` would need a database layer there; not here.
8. **The Stack runs jobs only.** `e2e_stack.sh` starts `arp worker run --jobs-only`: the job loop without the leader
   lock, schedulers or plan worker, so the stack behaves as today apart from where jobs run.
9. **`run_lease` stays** as the plain advisory lock it is for plan locks (`orchestration/plan_executor.py:67`, `:92`)
   and scheduled-run starts (`argus/scheduled_runs.py:68`). `hold_run`, `run_alive` and `_LEASE_GRACE` go in slice 3.

## What exists today (`origin/main` `558a8ea`)

| Path | Where | What it does |
|------|-------|--------------|
| `LocalJobLauncher` | `arp/job_runtime/jobs.py:104-166` | Runs a run's job as an `asyncio` task in the calling process under `hold_run`. Batch sub-runs wait in `self._queued` (a dict in RAM, line 112) until `start_next` (line 118) starts the next one. |
| Run lease | `arp/job_runtime/jobs.py:42-57` | `pg_try_advisory_lock` on its own connection. Lines 47-48 note the gap: a dropped lease connection frees the lease while the worker runs on. `run_alive` (line 185) reads "alive" from that lock plus a 60 s grace. Pipelines take it themselves through `hold_run` (`batch_runner.py:231`, `discovery/pipeline.py:226`, `xbrl_pipeline/fetch.py:202`, `orchestration/resume.py:113`). |
| `schedule_llm_run` | `arp/api/run_scheduling.py:46` | Builds both LLM clients first (fail fast), creates the run, launches a closure on the launcher. |
| `keep_task` | `arp/api/run_scheduling.py:34` | `asyncio.ensure_future` in the API. Six callers: `routers/discovery.py:56` (discovery run), `routers/desk.py:261` (upload read), `routers/desk.py:370` (desk turn), `routers/run_review.py:99` (run review suggestions), `routers/schema_drafts.py:175` (schema draft), `routers/argus.py:501` (Argus document find, a discovery run with `web` and `expected_year`). |
| Refine turn | `routers/refine.py:148-156` | Not inline as the review said: it goes through `schedule_llm_run`, but its closure holds the message and history in memory only. |
| Daemon threads | `arp/argus/run_review.py:170`, `arp/argus_bench/profile_test.py:139` | Argus run review and profile test run in `threading.Thread(daemon=True)` in whichever process called them. |
| CLI starts | `cli/extraction.py:95` and `:109`, `cli/discovery.py:32`, `cli/xbrl.py:58` | Run pipelines in the CLI process; `_and_drain` (`cli/_shared.py:27`) waits for jobs they launched. |
| Launcher sites | 22 calls | Slice 1 set: `routers/extraction.py:266` (also reached by `/start` and `/batches`), `routers/extraction.py:326` (`start_next`), `api/deps.py:143`, `routers/argus.py:910` (retry one company), `argus/scheduled_start.py:62`, `routers/runs.py:134` (resume), `discovery/refresh.py:122`. Slice 2 set: see slice 2's table. |
| Reapers | `arp/worker/main.py:126-127`, `api/main.py:142`, `run_review/store.py:63`, `argus/run_review.py:78`, `argus_bench/profile_test.py:61`, `routers/desk.py:343`, `routers/refine.py:141`/`:227`, `routers/argus.py:89`/`:495` | `reap_stale_turns`, `reap_stale_desk_turns` (with `reap_stale_uploads`), `fail_interrupted` at API start, read-side staleness (`_stale`, `as_read`, `STALE_AFTER`), and `DISCOVERY_STALE_AFTER` (a second document find answers 409 for 30 minutes). |
| Run files | `arp/db/run_files.py:38-79`, `arp/job_runtime/run_events.py:14`, `arp/job_runtime/trace.py:112-141` | `events.jsonl`, `restatement_candidates.jsonl`, `snapshots/<id>.json`, `live_log.jsonl`, `traces/<company>.json` under `runs_dir/<run_id>/`. |
| `LegacyRunStore` | `arp/storage/run_store.py:25` | The pre-Postgres file store; no production caller, used by 5 test files. |
| Alembic | `backend/migrations/versions/` | Head `0021_vote_recommendations`; open PR #527 adds `0022_vote_shadow_season`. |

## The engine (slice 1)

### Table `jobs` (revision `0023_jobs`)

`down_revision` is the single head at build time (`0022_vote_shadow_season` once #527 has merged, else
`0021_vote_recommendations`); the builder runs `cd backend && alembic heads` first and renumbers if `0023` is taken.
Idempotent like the other revisions (`if_not_exists`, existence guards). ORM class `Job` in `arp/db/postgres_models.py`.

| Column | Type | Note |
|--------|------|------|
| `id` | `bigint` identity, PK | |
| `kind` | `text` not null | a registered kind |
| `params` | `jsonb` not null, default `{}` | JSON only; everything the handler needs |
| `run_id` | `text` null, FK `runs.run_id` | set for kinds that work on a run |
| `status` | `text` not null | `queued`, `running`, `done`, `failed`, `cancelled` (check constraint) |
| `batch_id`, `batch_index` | `text` null, `int` null | an extraction batch's sub-runs |
| `attempts`, `max_attempts` | `int` not null | `attempts` starts at 0 and counts claims |
| `lease_owner` | `text` null | `<hostname>:<pid>:<8 hex>` of the claiming process |
| `lease_expires_at`, `heartbeat_at` | `timestamptz` null | |
| `error` | `text` null | |
| `created_at`, `started_at`, `finished_at` | `timestamptz` | `created_at` default `now()` |

Indexes: partial index on `(created_at, id) WHERE status = 'queued'`; `(run_id)`; `(batch_id, batch_index) WHERE
batch_id IS NOT NULL`; partial unique index `uq_jobs_active_run` on `(run_id) WHERE status IN ('queued', 'running')
AND run_id IS NOT NULL` (at most one active job per run).

### Lifecycle

```
queued --claim--> running --handler returns--> done
  |                  |----handler raises------> failed (error "<Type>: <message>")
  |                  |----timeout------------> failed (error "timed out after <n> s", on_fail called)
  |                  |----lease expired, attempts < max_attempts--> queued (recovery)
  |                  '----lease expired, attempts = max_attempts--> failed (error "interrupted", on_fail called)
  '--cancel--> cancelled
```

- **Claim**: one statement takes the oldest `queued` job (`ORDER BY created_at, id`) with `FOR UPDATE SKIP LOCKED`,
  skipping a batch job while a job of the same `batch_id` with a lower `batch_index` is `queued` or `running`. It sets
  `running`, `attempts + 1`, `lease_owner`, `lease_expires_at = now() + job_lease_seconds`, `started_at`.
- **Heartbeat**: one thread per process (not an asyncio task, so a blocked event loop does not lose the lease) runs
  every `job_heartbeat_seconds`: `UPDATE jobs SET lease_expires_at = now() + lease, heartbeat_at = now() WHERE
  lease_owner = :me AND status = 'running' RETURNING id`. A job this process runs whose id is not returned has lost
  its lease: its task is cancelled. This closes the gap of `jobs.py:47`.
- **Recovery**: every heartbeat interval each process running `work()` makes one pass over `running` jobs with
  `lease_expires_at < now()` (`FOR UPDATE SKIP LOCKED`): back to `queued` (lease cleared) or given up, as above.
- **on_fail** is called only when the handler had no chance to record the failure itself (timeout, give-up). A
  handler that raises records its own failure, as the pipelines do today.
- **Finish**: the worker sets `done`/`failed`, `finished_at` and clears the lease, only where `lease_owner` is still
  its own; a job that lost its lease is not overwritten.
- **Stop**: on SIGTERM a worker stops claiming, cancels its running tasks and sets their `lease_expires_at = now()`
  (status stays `running`), so the next recovery pass of any worker handles them at once.

### Code

`arp/job_runtime/jobs.py` gains (and after slice 3 holds only these names plus `RunBusy`, `run_lease`,
`traceback_tail`):

- `JobKind(name, handler, max_attempts=1, timeout_s=None, on_fail=None, sweep=None)`;
  `handler(params: dict) -> Awaitable[None]`; `on_fail(params: dict, error: str) -> None`; `sweep(dsn) -> int` (slice
  3, see "Orphan sweep"). `register_kind(kind)`; registering a name twice raises `ValueError`.
- `enqueue(dsn, kind, params, *, run_id=None, batch_id=None, batch_index=None) -> int`: inserts a `queued` row and
  returns its id; `max_attempts` comes from the kind. With `run_id` and an active job for that run it raises
  `RunBusy("Run <run_id> already has a worker")` (the existing class and message) and inserts nothing.
- `cancel_queued(dsn, run_id) -> bool`: a `queued` job of the run becomes `cancelled`.
- `job_alive(dsn, run_id) -> bool`: the run has a `queued` job, or a `running` one whose lease has not expired.
- `async def work(settings, stop)`: the worker loop: claims while fewer than `job_slots` jobs run, polls every 1 s
  when idle, runs each claimed job under `asyncio.wait_for(timeout_s)`, starts the heartbeat thread, runs recovery.
- `async def run_now(settings, job_ids)`: claims exactly these jobs in this process (same claim, lease, finish) and
  returns when all have ended. It starts the process's heartbeat thread if it is not already running, and its jobs are
  heartbeated like `work()`'s. `cli/_shared.py::_and_drain` runs the jobs its call enqueued (ids collected by
  `enqueue` in a `ContextVar`).
- With `jobs_in_process`: `enqueue`, called on a thread with a running event loop, schedules `run_now([id])` as a task
  on that loop; called without one, it starts a daemon thread running `asyncio.run(run_now([id]))`. It returns at once.
- `settings_patch(settings) -> dict` and `restore_settings(patch) -> Settings`: the fields of `settings` that differ
  from `get_settings()`, as `model_dump(mode="json")`, and back with validation. Fields whose name ends with `_key`,
  `_secret`, `_password`, `_token` or `_dsn` are never written; the worker uses its own.

Settings (`arp/config.py`): `job_slots: int = 8`, `job_lease_seconds: float = 60`, `job_heartbeat_seconds: float = 15`
(must be at most a third of the lease, else `Settings` raises a `ValidationError` containing `job_heartbeat_seconds
must be at most job_lease_seconds / 3`), `jobs_in_process: bool = False`.

`arp/worker/main.py`: `work()` starts as a task before the leader-lock wait, so every worker instance runs jobs; only
schedulers and the plan worker stay leader-only. `arp worker run --jobs-only` runs `work()` alone. `arp jobs list
[--status S] [--limit N, default 20]` (new `arp/cli/jobs.py`, on the main app) prints the header
`id\tkind\tstatus\trun_id\tattempts\terror`, then one line per job, highest id first:
`<id>\t<kind>\t<status>\t<run_id or ->\t<attempts>/<max_attempts>\t<error or ->`.

`backend/scripts/e2e_stack.sh`: `start_worker` mirrors `start_api` (same exports, the sandbox secret), runs
`python3 -m arp worker run --jobs-only`, writes `$state/worker.pid` and `$state/worker.log`. `up` starts it after the
API. New `stop-worker` sends SIGTERM by pid, waits up to 10 s for exit (then SIGKILL) and removes the pid file; new
`start-worker` starts it. `down` stops the worker the way `stop-worker` does. `restart-api` restarts the API and, only
if `$state/worker.pid` exists, also stops and starts the worker, so a changed environment (as argus-bench's holdouts
use) reaches both; a stopped worker stays stopped. New `restart-api-only` restarts the API alone and leaves a running
worker and its jobs alone.

### Rules for every start path

1. **Enqueue last.** Everything a handler reads (manifest, companies, `schema.json`, `step_settings.json`,
   `start_request.json`) is written before the job row is committed. `_dispatch` writes its files before it enqueues.
2. **Fail fast stays.** A path that builds LLM clients before creating the run (today `schedule_llm_run`) keeps doing
   so, to answer 503 on a missing key without creating a run or a job; the handler builds its own clients.
3. **Params are JSON.** A handler rebuilds every object from `params`, the stored run and `restore_settings`. A
   dependency that only `arp.api` builds today moves into the package that owns it or into `arp/runtime`, and the
   API dependency calls it there.
4. **Run statuses keep their meaning.** A run is created `running` as today (batch sub-runs `pending`); the job row
   is the engine's own state.

### Kind `run` (slice 1)

`params`: `{"mode": "start" | "resume", "settings": <settings_patch>, "company_ids": [..], "review_after": bool,
"restore_errors": [..]}`; a missing key means `null` (`company_ids`, `restore_errors`) or `false` (`review_after`),
a missing `settings` means `{}`. `run_id` set, `max_attempts` 3, no timeout. `on_fail`: the run is finished `failed`
with error `interrupted` and a `run_failed` event.

- `start`: for a batch sub-run, `JobManager.start_if_pending` first (cancelled: the job ends `done` without work).
  Then the run type's stored execution: the body `resume_run` uses today, without `check_resumable` and
  `restart_run`, so a fresh run is not marked restarted. Works for every type in `_RESUME`.
- `resume`: today's `resume_run(..., company_ids=...)`. Retry-one-company (`argus.py:887-909`) writes its two files
  in the request, enqueues `resume` with `company_ids` and `restore_errors`; the handler restores those error rows if
  the company did not run again, and drops `params.retrying` from the manifest however the job ends.
- `review_after`: `review_after_run(run_store, run_id, settings)` after a successful start, as the extraction
  endpoints and scheduled starts do today.
- Attempts 2 and 3 run as `resume`, whatever the first mode was.
- Until slice 3 the handler runs inside `hold_run`, so `run_alive` keeps its meaning for the code that reads it.

Slice 1 moves the slice 1 launcher sites onto `enqueue`, and `arp extract run --run-id` enqueues a `resume` job and
`run_now`s it (`RunBusy` prints its message, exit 1). `POST /api/extraction/batches` enqueues all sub-runs at once
with `batch_id`/`batch_index`; `start_next`, `enqueue` and `_queued` of `LocalJobLauncher` go, and `cancel_batch`
also calls `cancel_queued` for each sub-run. `POST /api/runs/{id}/cancel` on a run whose job is still `queued`
cancels the job and finishes the run `cancelled`. `tests/state_models/test_batch_runs.py` moves onto the engine and
keeps rules B1..B4 and B6; B5 becomes "no sub-run is `pending` while no job of its batch is `queued` or `running`".

`discovery/refresh.py:122` enqueues a `run` job (`start`) for each refresh run it creates. `cli/_shared.py::_and_drain`
then runs, with `run_now`, every job enqueued during its call, including jobs enqueued by the jobs it runs (the
`ContextVar` is inherited by their tasks), and prints `Refresh runs started: <ids>` as today. That line lists the runs of
every job `_and_drain` ran except the run the command itself started or resumed, and is printed only when that list
is not empty. A CLI start needs no worker. `argus/scheduled_start.py:62` enqueues a `run` job (`start`, `review_after` true) after writing its two files.

Planted bugs (`scripts/state_model_mutants.py` `BUGS`): `check_finds()` exits 2 on any find string that no longer
occurs, even with `--only`. Slice 1 replaces `B1-1` (find `self.start_next(batch_id)`) with a bug in the finish step
that lets the next sub-run's job be claimed twice, and `B3-1` (find `queue.pop(min(queue))`) with a bug in the claim's
batch-order condition (`batch_index` order reversed). Every other entry whose find string the slice removes is replaced
the same way: same rule id, a bug in the code that now holds the rule.

## Slice 2: the other run launchers

| Site | Endpoint | Kind |
|------|----------|------|
| `routers/themes.py:210` | `POST /api/themes/runs` | `theme_run` |
| `routers/themes.py:261` | `POST /api/themes/risk-runs` | `risk_theme_run` |
| `routers/identity.py:57` | `POST /api/identity/runs` | `identity_run` |
| `routers/taxonomy_researcher.py:57` | `POST /api/taxonomy-researcher/runs` | `taxonomy_research_run` |
| `routers/presentations.py:113` | `POST /api/agent/presentations` | `presentation` |
| `routers/dossier_research.py:176` | `POST /api/dossiers/{id}/research/propose` | `dossier_research` |
| `routers/dossier_research.py:312` | `POST /api/dossiers/{id}/research/note` | `dossier_research` |
| `routers/rfp.py:230` | `POST /api/rfp/projects` | `rfp_detect` |
| `routers/rfp.py:278` | `POST /api/rfp/projects/{id}/autofill` | `rfp_draft` |
| `routers/refine.py:156` | `POST /api/refine/{kind}/{doc_id}/turns` | `refine_turn` |
| `routers/authority_taxonomy.py:82` | `POST /api/authority-taxonomy/runs` | `authority_taxonomy` |
| `routers/authority_taxonomy.py:131` | `POST /api/authority-taxonomy/runs/{id}/sources` | `authority_taxonomy` |
| `routers/calibration.py:35` | `POST /api/calibration/runs` | `calibration_run` |
| `routers/emerging_themes.py:87` | `POST /api/emerging-themes/runs` | `emerging_themes_run` |
| `routers/transition_barrier.py:151` | `POST /api/transition-barrier/refresh/runs` | `transition_refresh_run` |

Every kind has `run_id` set. Attempts follow decision 3; `on_fail` for run kinds as for `run`. `refine_turn`:
timeout 30 min, `params` `turn_id`, `kind`, `doc_id`, `message`, `history`; `on_fail` finishes the turn `failed` with
error `interrupted` and its run `failed`. `presentation`: `on_fail` marks the report failed as the closure's `except`
does today. The handlers take what the closures captured from the stored run and `restore_settings`; where today's
closure had a resolver built from API dependencies (themes: `indirect_model`, `revenue_resolver`, `rd_resolver`;
emerging themes: `topic_store`, `signal_store`, sources), rule 3 applies.

Then `LocalJobLauncher`, `get_job_launcher` and `schedule_llm_run` are deleted. `BATCH_SLOT` and `LAUNCH_KEY` stay.

## Slice 3: the rest, and one recovery

| Site | Kind | `run_id` | `params` | Attempts | Timeout | `on_fail` (give-up or timeout) |
|------|------|----------|----------|----------|---------|--------------------------------|
| `routers/discovery.py:56` | `run` (`start`) | yes | as `run` | 3 | none | run `failed`, `interrupted` |
| `routers/argus.py:501` | `run` (`start`) | yes | as `run` | 3 | none | run `failed`, `interrupted` |
| `routers/desk.py:261` | `desk_upload` | no | `{"upload_id": int}` | 1 | 60 min | upload still `reading`: `failed`, error `Reading stopped. Upload the file again.` |
| `routers/desk.py:370` | `desk_turn` | no | `{"turn_id": int}` | 1 | 30 min | turn still `running`: `failed`, error `interrupted`, `finished_at` set |
| `routers/run_review.py:99` | `run_review` | no | `{"run_id": str}` | 1 | 15 min | review still `running`: `failed`, error `The review was interrupted.` |
| `routers/schema_drafts.py:175` | `schema_draft` | yes | `{"draft_id": str}` | 1 | 30 min | draft still `running`: `failed`, message `Drafting was interrupted. Start it again.`; its run `failed` with that error |
| `argus/run_review.py:170` (from `routers/argus_review.py:41` and `review_after_run`) | `argus_run_review` | no | `{"run_id": str, "started_at": str}` | 1 | 15 min | review still `running`: `failed`, error `The review was interrupted.` |
| `argus_bench/profile_test.py:139` (from `routers/argus_profiles.py:92`) | `profile_test` | no | `{"name": str, "started_at": str}` | 1 | 2 h | test still `running` with that `started_at`: `failed`, error `The test was interrupted.` |

A handler that ends on its own (success or a caught failure) writes the outcome as today. The Argus document find
stores `web` and `expected_year` in the discovery run's params (`DiscoveryRunParams` gains both, default `false` and
`null`) and the stored discovery execution passes them. `POST /api/argus/flows/{id}/documents/find` answers 409
`Documents are still being searched for.` while `job_alive` is true for the flow's discovery run, instead of for 30
minutes after `updated_at`. The CLI starts `arp extract run --schema ... --universe ...`, `arp discover run` and
`arp xbrl fetch` create their run, enqueue a `run` job (`start`) and `run_now` it, printing what they print today.

Deleted: `keep_task`, the two daemon threads, `reap_stale_turns`, `reap_stale_desk_turns`, `reap_stale_uploads`,
`fail_interrupted` and its call in `api/main.py`, `_stale`/`as_read` staleness in `run_review/store.py`, the
`STALE_AFTER` reads in `argus/run_review.py` and `argus_bench/profile_test.py`, `DISCOVERY_STALE_AFTER`, `hold_run`,
`run_alive` and `_LEASE_GRACE`. Readers of `run_alive` (`routers/rfp.py:251`, `api/dossier_deps.py:23`,
`research/authority_taxonomy/run.py:187`, `worker/trace_attempts.py:21`) call `job_alive`. On a raised exception the
run kinds' handlers mark the run failed with a `run_failed` event (today's `_mark_failed`) and re-raise. State
models: RS3 reads "while a review is `running` and its job is active"; RS4, PT4, PT5 and SD follow the give-up rule.

The two review kinds keep the `run_id` column null and carry the reviewed run in `params`: their run is finished or
still held by its own `run` job (`review_after_run` enqueues the Argus review from inside that job), so the unique
index must not apply to them. A second review of the same run is still refused by the review store (RS3), not by the
index. `job_alive` looks only at the `run_id` column.

**Runs executed outside the API.** The plan steps run their pipelines inline in the leader worker
(`orchestration/plan_steps.py`: `_background.finish` at line 67, `universe_finish` at line 110, and the discovery,
extraction, xbrl and identity steps at lines 139, 164, 181 and 198). Once `hold_run` is gone nothing would mark those
runs busy, so a resume or Argus retry could start a second execution, and `trace_attempts` would mark their attempt
`interrupted`. Slice 3 makes each of them enqueue a `run` job (`start`) for the step's run and `run_now` it in the plan
thread, as the CLI does. No extra params are needed: the stored executions rebuild every argument from the manifest
(the universe step's indirect model from the stored `use_sample_io`). If the run already has an active job
(a plan resumed after a crash), the step waits, polling every 2 s, until `job_alive` is false, then reads the result.
The same holds for these callers that execute a run through a pipeline's create-and-execute wrapper or
`resume_run`: `discovery/scheduler.py:34` (`run_discovery`, recurring in the leader worker), `cli/theme.py:314`
(`run_thematic_universe`), `cli/theme.py:350` (`resume_run`), `cli/identity.py:41` (`run_identity_resolution`) and
`research/stock_inference/profile.py:53` (`run_discovery`, from `arp taxonomy infer`). Any other caller that executes a
run of a `_RESUME` type outside a job handler, found with
`grep -rn "execute_[a-z_]*run(\|run_discovery(\|run_extraction(\|run_identity_resolution(\|run_thematic_universe(\|resume_run(" backend/arp`,
does the same, except the pipelines' own modules, `resume.py` and the handlers in `runtime/job_kinds.py`.

Two CLI inputs are not stored today, so slice 3 stores them at create time: `create_identity_run(...,
previous_run_id=None)` writes `params.previous_run_id` and `_resume_identity` (`resume.py:136`) passes it on;
`create_theme_run(..., resolver_extract: bool = False)` writes `params.resolver_extract`, `cli/theme.py` passes
`True`, and `resume_theme_run` builds both resolvers with `extract_enabled=manifest.params.get("resolver_extract",
False)`. Known change: the plan universe step, which passes `revenue_resolver=None` today, gets the revenue resolver
the stored execution builds when `theme_revenue_share_enabled` is on, as API theme runs do.

**Orphan sweep.** The kinds that own a row outside `runs` (`desk_upload`, `desk_turn`, `run_review`, `schema_draft`,
`argus_run_review`, `profile_test`, and slice 2's `refine_turn`) each register a `sweep`. `work()` calls every sweep
once when it starts. A sweep finishes, with its kind's `on_fail` values, each of its rows that is still `running` (an
upload: `reading`), was started more than 5 minutes ago, and has no `queued` or `running` job of that kind naming it
in `params`. This ends the rows that were running when slice 3 was deployed, and rows whose enqueue failed after the
row was committed; it returns how many it finished. `worker/trace_attempts.py` stays a leader task: on the Stack's
`--jobs-only` worker it does not run.

Planted bugs: slice 3 replaces, as slice 1 does, `RS3-1` and `RS4-1` (`run_review/store.py`), `PT4-1`, `PT4-2` and
`PT5-2` (`argus_bench/profile_test.py`) and any other entry whose find string it removes, each by a bug for the same
rule in the code that now holds it.

## Slice 4: run files into Postgres

Revision `0024_run_artifacts` (after slice 1's revision; renumber if taken), idempotent, ORM in
`arp/db/trace_models.py`:

- `run_log`: `id bigint identity PK`, `run_id text FK runs.run_id ON DELETE CASCADE`, `stream text` check in
  (`events`, `live_log`, `restatements`), `body jsonb`, `created_at timestamptz default now()`; index `(run_id, stream,
  id)`.
- `run_snapshots`: `run_id` FK (cascade), `snapshot_id text`, `data jsonb`, `saved_at`; PK `(run_id, snapshot_id)`.
- `run_traces`: `run_id` FK (cascade), `company_key text`, `trace jsonb`, `saved_at`; PK `(run_id, company_key)`.

`RunArtifactFiles` (`db/run_files.py`) becomes Postgres-backed with the same method names; `RunStore` keeps its
`read_events`/`append_event`/`read_restatements`/`append_restatement`/`read_snapshot`/`save_snapshot`.
`run_events.log_event`/`read_events` use stream `live_log` (`after` counts rows of that stream). `trace.write_trace`
upserts `run_traces`, still best effort; `read_trace` reads it; `trace_path` goes. Appends call `RunStore._ensure_run`
first. `walkthrough/view.py::_has_folder` checks the run row instead of the folder; `_not_recorded_reason` keeps its
logic. `research/theme_trend.py::find_run` (line 91) reads `run_snapshots` rows with `snapshot_id` `infer` in
`run_id` order, whether or not the run has a manifest (`run_type` `""` stub rows included), instead of listing
folders. `review/quality.py::_recent_timings` (line 124) reads each run's `run_traces` rows instead of globbing
`traces/*.json`. The rows live as long as the run row: file retention no longer removes traces or snapshots.

`arp runs import-files [--runs-dir PATH]` (code in new `arp/db/run_files_import.py`, the only module that still
names the old file names) copies, for every folder in `runs_dir` that has a run row, the five file
kinds into the tables, skipping a run whose rows for that stream, snapshot or trace already exist; it prints
`imported <r> runs: <l> log rows, <s> snapshots, <t> traces` (r counts runs with at least one row copied) and leaves
the files. `scripts/demo_pack.py import` runs it after restoring `runs_dir`. `LegacyRunStore` is deleted; its 5 test
files use the Postgres `RunStore`.

## Non-goals

- The interval schedulers and the plan worker keep running inline in the leader worker; they do not become jobs.
- No job UI and no job API endpoint beyond `arp jobs list`.
- No move of the engine into `arp/platform`, no multi-machine worker setup, no shared blob store for `runs_dir`.
- The observation-cache fill thread (`stewardship/universe.py:143`), the plan worker's threads
  (`orchestration/plan_worker.py:91`) and the golden-set server thread (`agent/golden.py:115`) stay.
- No retention for the slice 4 tables.

## Acceptance

`Stack` means the app started by `backend/scripts/e2e_stack.sh up` with the stand-in LLM (`ARP_STANDINS_DIR`), which
after slice 1 includes the jobs-only worker. "Worker stopped" means `e2e_stack.sh stop-worker` was run first. `S1` is
`POST /api/extraction/runs` with one stand-in company and a one-field schema. "Expired by SQL" means the job row is
updated to `status` `running`, `attempts` 1, `lease_owner` `gone:1:00000000`, `lease_expires_at` one minute ago, with
`max_attempts` as given; then `start-worker` is run if the worker was stopped.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | A database at the `down_revision` the builder chose | `arp db upgrade`, twice | both exit 0; table `jobs` has exactly the columns of the spec's table | holdout |
| AC-2 | 1 | AC-1 | `cd backend && alembic heads` | prints exactly one line, ending `(head)`, naming the `jobs` revision | holdout |
| AC-3 | 1 | Stack, worker stopped | S1, then wait 20 s | 200 with `run_id`; `jobs` has one row `kind` `run`, `status` `queued`, that `run_id`, `params.mode` `start`; the run has 0 result rows | holdout |
| AC-4 | 1 | AC-3 | `e2e_stack.sh start-worker`, poll the run up to 120 s | the run's status is `completed`; its job is `done` with `attempts` 1 | holdout |
| AC-5 | 1 | Stack, worker stopped | `POST /api/extraction/batches` over 5 stand-in companies, `batch_size` 2 | 200 with 3 `run_ids`; `jobs` has 3 rows with that `batch_id`, `batch_index` 0, 1, 2, all `queued` | holdout |
| AC-6 | 1 | AC-5 | `e2e_stack.sh restart-api` (the worker stays stopped), then `start-worker`, poll up to 180 s | all 3 sub-runs `completed` | holdout |
| AC-7 | 1 | AC-6 finished | read the 3 jobs | for i = 1, 2: job i's `started_at` is not earlier than job i-1's `finished_at` | holdout |
| AC-8 | 1 | Stack, worker stopped, AC-5's request answered | `POST /api/extraction/batches/{id}/cancel`, then `start-worker`, wait 30 s | the 3 runs are `cancelled` with 0 result rows; the 3 jobs are `cancelled` | holdout |
| AC-9 | 1 | Stack, worker stopped, S1 answered 200 (its job `queued`) | `POST /api/runs/{id}/cancel` | the run is `cancelled`; its job is `cancelled`; after `start-worker` and 30 s the run has 0 result rows | holdout |
| AC-10 | 1 | Stack, worker stopped, S1 answered (its job `queued`) | `POST /api/runs/{id}/resume` | 409, `detail` `Run <id> already has a worker` | holdout |
| AC-11 | 1 | Stack, worker stopped, S1 answered; by SQL its job set `failed` and its run's status `failed` | `POST /api/runs/{id}/resume` | 200 `{"run_id": "<id>", "status": "resumed"}`; one new `jobs` row `run`, `queued`, `params.mode` `resume` | holdout |
| AC-12 | 1 | Stack, worker stopped | `POST /api/extraction/start` with `step_settings` `{"pre_identity_enabled": true}` | its job's `params.settings.pre_identity_enabled` is `true` | holdout |
| AC-13 | 1 | Stack, an Argus flow whose company C failed in run R (stand-in error entry for C), worker then stopped | `POST /api/argus/flows/{flow}/companies/C/retry` | 200; one new `jobs` row for R, `params.mode` `resume`, `params.company_ids` `["C"]` | holdout |
| AC-14 | 1 | Stack, worker stopped, S1 answered; its job expired by SQL with `max_attempts` 3 | wait up to 90 s | the job is `done` with `attempts` 2 and `lease_owner` not `gone:1:00000000`; the run is `completed` | holdout |
| AC-15 | 1 | As AC-14 but `attempts` set to 3 | wait up to 90 s | the job is `failed`, `error` `interrupted`; the run's status is `failed` with error `interrupted` | holdout |
| AC-16 | 1 | Two `work()` loops on one database, `job_slots` 4 each; 40 `queued` jobs of a test kind that appends its job id to a list | both loops run until no job is queued | the list has 40 entries, each id once | unit |
| AC-17 | 1 | A test kind that sleeps 3 s; `job_lease_seconds` 1, `job_heartbeat_seconds` 0.3 | run one job | it ends `done`, `attempts` 1 | unit |
| AC-18 | 1 | A test kind that sleeps 10 s and records `CancelledError`; lease 1 s, heartbeat 0.3 s | while it runs, set its row's `lease_owner` to `other:1:00000000` by SQL | within 1 s the handler recorded `CancelledError`; the row still has `lease_owner` `other:1:00000000` and `status` `running` | unit |
| AC-19 | 1 | A test kind with `timeout_s` 1 that sleeps 5 s and an `on_fail` that records its arguments | run one job | the row is `failed`, `error` `timed out after 1 s`; `on_fail` was called once with that error | unit |
| AC-20 | 1 | A test kind that raises `ValueError("boom")`, with an `on_fail` that records calls | run one job | the row is `failed`, `error` `ValueError: boom`; `on_fail` was not called | unit |
| AC-21 | 1 | `job_lease_seconds` 30 and `job_heartbeat_seconds` 11 | construct `Settings` | `ValidationError` whose text contains `job_heartbeat_seconds must be at most job_lease_seconds / 3` | unit |
| AC-22 | 1 | `Settings` differing from `get_settings()` in `runs_dir` (a `Path`), `pre_identity_enabled`, `extraction_group_size` and `anthropic_api_key` | `settings_patch` then `restore_settings` | the patch has exactly the keys `runs_dir`, `pre_identity_enabled`, `extraction_group_size`; the restored values equal the originals, `runs_dir` as a `Path` | unit |
| AC-23 | 1 | Stack, at least 3 jobs | `arp jobs list --limit 2` | 3 lines: the header `id\tkind\tstatus\trun_id\tattempts\terror` and the 2 highest ids in the spec's format | holdout |
| AC-24 | 1 | Stack after `e2e_stack.sh up` | read `$state/worker.pid`, `kill -0` it; then `e2e_stack.sh down` | `kill -0` exits 0; once `down` has returned, the pid file is gone and `kill -0` on the old pid exits non-zero | holdout |
| AC-25 | 1 | `jobs_in_process` true, no worker, `with TestClient(app)` and stand-ins | S1, poll up to 30 s | the run is `completed` | unit |
| AC-26 | 1 | A run with an active job | `enqueue` of a second job for the run | raises `RunBusy`, message `Run <id> already has a worker`; `jobs` still has 1 row for the run | unit |
| AC-27 | 1 | No LLM key, stand-ins off | S1 | 503; no new `runs` row and no new `jobs` row (must not change) | unit |
| AC-28 | 1 | A worker running a test-kind job J that sleeps 30 s | SIGTERM to that worker | within 2 s the worker exits; J is `running` with `lease_expires_at` not later than now; one recovery pass of a second `work()` loop makes J `queued` | unit |
| AC-29 | 1 | The jobs state model (new `tests/state_models/test_jobs.py`, rules J1..J7) over enqueue, claim by two workers, heartbeat, lease expiry, recovery, finish, cancel | `python scripts/state_model_mutants.py --only J1` | prints `J1-1: caught`; exit 0. J1: a job is never `running` for two lease owners at once | unit |
| AC-30 | 1 | as AC-29 | `--only J2` | `J2-1: caught`. J2: a run never has two jobs in `queued`/`running` | unit |
| AC-31 | 1 | as AC-29 | `--only J3` | `J3-1: caught`. J3: a `done`, `failed` or `cancelled` job never changes status | unit |
| AC-32 | 1 | as AC-29 | `--only J4` | `J4-1: caught`. J4: after a recovery pass no `running` job has an expired lease; each such job became `queued` if `attempts` < `max_attempts`, else `failed` with `interrupted` | unit |
| AC-33 | 1 | as AC-29 | `--only J5` | `J5-1: caught`. J5: a batch job is never `running` while a job of its batch with a lower index is `queued` or `running` | unit |
| AC-34 | 1 | as AC-29 | `--only J6` | `J6-1: caught`. J6: a `cancelled` job is never claimed | unit |
| AC-35 | 1 | as AC-29 | `--only J7` | `J7-1: caught`. J7: a job is finished only by its current lease owner | unit |
| AC-36 | 1 | `tests/state_models/test_batch_runs.py` on the engine | `python scripts/state_model_mutants.py --only B3` | prints a `B3-` bug `caught` (planted in the claim's batch-order condition); exit 0 | unit |
| AC-37 | 1 | as AC-36 | `--only B5` | prints a `B5-` bug `caught`; exit 0. B5: no sub-run is `pending` while no job of its batch is `queued` or `running` | unit |
| AC-37b | 1 | The PR build | `python scripts/state_model_mutants.py` (all bugs) | no line contains `bad find` or `missed`; exit 0 | unit |
| AC-37c | 1 | Settings with event refresh on for schema S; a stubbed change detector that fires one event for company C | the discovery run's refresh hook runs | `jobs` has one new `queued` `run` job, `params.mode` `start`, whose run is the refresh run for C | unit |
| AC-37d | 1 | As AC-37c, no worker, stand-in LLM | `arp discover run` over C | exit 0; stdout has the line `Refresh runs started: <refresh run id>` exactly; that run's job is `done` | unit |
| AC-37e | 1 | A saved Argus schedule with one stand-in company | its scheduled start fires | one new `queued` `run` job, `params.mode` `start`, `params.review_after` `true`; the run folder has `step_settings.json` and `start_request.json` | unit |
| AC-38 | 1 | Must not change: argus-run-backend AC-20, AC-21, AC-22 (batches) | their hidden tests on the Stack | pass | holdout |
| AC-39 | 1 | Stack, worker stopped, S1 answered; its job and run set `failed` by SQL | `arp extract run --run-id <id>` | exit 0; stdout ends `Run complete: <id> (see runs/<id>/)` and has no line starting `Refresh runs started`; the run is `completed`; its newest job is `done` | holdout |
| AC-40 | 2 | Stack, worker stopped | each POST of slice 2's table, with the body and setup that endpoint's tests in `backend/tests` on main `558a8ea` use | each leaves exactly one new `queued` `jobs` row of the kind in that table, with `run_id` the run the response names or created | unit |
| AC-41 | 2 | The same POSTs | compare with main `558a8ea` | each answers the same status code and the same body keys (must not change) | unit |
| AC-42 | 2 | The setup that `POST /api/themes/runs`'s tests in `backend/tests` on main `558a8ea` use, `jobs_in_process` false | POST answered, the `TestClient` closed, then `run_now([job id])` in the test | the run ends `completed` (the handler needs nothing the request held in memory) | unit |
| AC-43 | 2 | Stack, worker stopped, a refine turn T posted on report P (refine-chat's stand-in fixture) | `start-worker`, poll T up to 60 s | `status` `done` with a non-empty `reply` | holdout |
| AC-44 | 2 | Stack, worker stopped, refine turn T posted; its job expired by SQL with `max_attempts` 1 | wait up to 90 s | T has `status` `failed`, `error` `interrupted`; a new turn on P answers 202 | holdout |
| AC-45 | 2 | The PR build | `grep -rn "LocalJobLauncher\|get_job_launcher\|schedule_llm_run" backend/arp` | no output | holdout |
| AC-46 | 2 | A `theme_run` job expired with `attempts` 1, `max_attempts` 3, for a run with 1 of 2 companies done | recovery, then the worker runs it | attempt 2 runs only the other company; the run ends `completed` | unit |
| AC-47 | 2 | A `calibration_run` job expired with `attempts` 1 | recovery pass | the job is `failed`, `error` `interrupted` (1 attempt: not resumable) | unit |
| AC-47b | 2 | A `risk_theme_run` job expired with `attempts` 1 | recovery pass | the job is `failed`, `error` `interrupted`; its run is `failed` with error `interrupted` | unit |
| AC-48 | 2 | Must not change: authority-taxonomy-ui AC-1, AC-4, AC-54, AC-55 | their tests | pass | unit |
| AC-50 | 3 | Stack, worker stopped | each POST of slice 3's sites (`/api/discovery/runs`, `/api/desk/chats/{id}/uploads`, `/api/desk/chats/{id}/turns`, `/api/runs/{id}/review-suggestions`, `/api/extraction/schemas/draft-from-document`, `/api/argus/flows/{id}/documents/find`, `/api/argus/runs/{id}/review`, `/api/argus/profiles/{name}/test`) with the setup their tests in `backend/tests` on main `558a8ea` use | each leaves exactly one new `queued` `jobs` row of the kind in slice 3's table | unit |
| AC-51 | 3 | The same POSTs | compare with main `558a8ea` | each answers the same status code and the same body keys (must not change) | unit |
| AC-52 | 3 | Stack, a schema draft whose `WindowFields` stand-in entry has `delay_seconds` 20, its job `running` | `restart-api-only`, poll the draft up to 90 s | the draft ends `done` | holdout |
| AC-53 | 3 | Stack, a desk turn whose answer stand-in has `delay_seconds` 20, `running` | `restart-api-only`, poll the turn up to 120 s | the turn ends `done` | holdout |
| AC-54 | 3 | Stack, run-review-agent's stand-in fixture with `delay_seconds` 20, a review `running` | `restart-api-only`, poll `GET /api/runs/{id}/review-suggestions` up to 90 s | `status` `done` | holdout |
| AC-55 | 3 | Stack, worker stopped, a desk turn T posted; its job expired by SQL, `max_attempts` 1 | wait up to 90 s | T is `failed`, `error` `interrupted`, `finished_at` set; a new turn in that chat answers 202 | holdout |
| AC-56 | 3 | Stack, worker stopped, an upload U posted (`reading`); its job expired by SQL, `max_attempts` 1 | wait up to 90 s | U is `failed`, `error` `Reading stopped. Upload the file again.` | holdout |
| AC-57 | 3 | A `desk_upload` job for U given up while U is already `ready` | recovery pass | U stays `ready` | unit |
| AC-58 | 3 | Stack, worker stopped, a completed stand-in extraction run R; review suggestions posted for R; the job expired by SQL, `max_attempts` 1 | wait up to 90 s, `GET /api/runs/R/review-suggestions` | `status` `failed`, `error` `The review was interrupted.` | holdout |
| AC-59 | 3 | Stack, worker stopped, a draft D posted from a document; its job expired by SQL, `max_attempts` 1 | wait up to 90 s, `GET` D | `failed`, message `Drafting was interrupted. Start it again.` | holdout |
| AC-60 | 3 | Stack, worker stopped, a completed stand-in extraction run R; `POST /api/argus/runs/R/review`; the job expired by SQL, `max_attempts` 1 | wait up to 90 s, `GET /api/argus/runs/R/review` | `status` `failed`, `error` `The review was interrupted.` | holdout |
| AC-61 | 3 | Stack with argus-bench's profile setup, profile `Few` created by `POST /api/argus/profiles`, worker stopped; `POST /api/argus/profiles/Few/test`; the job expired by SQL, `max_attempts` 1 | wait up to 90 s, `GET /api/argus/profiles/Few/test` | `profile.status` `failed`, `profile.error` `The test was interrupted.` | holdout |
| AC-62 | 3 | A `desk_turn` kind with `timeout_s` patched to 1 and a stand-in delayed 5 s | a turn | the turn ends `failed`, `error` `interrupted` | unit |
| AC-63 | 3 | A stored run review `running` with `started_at` 16 minutes ago and a `run_review` job for it (`params.run_id` R) `running` with a live lease | `GET /api/runs/R/review-suggestions` | `status` `running` (no read-side staleness) | unit |
| AC-64 | 3 | Stack, worker stopped, an Argus flow with source `filings_web` | `POST /api/argus/flows/{id}/documents/find` | 200; its discovery run's `params.web` is `true`; one `queued` `run` job for it | holdout |
| AC-65 | 3 | AC-64 (job still `queued`) | the same POST again | 409, `detail` `Documents are still being searched for.` | holdout |
| AC-66 | 3 | AC-64, then its job given up (expired by SQL with `attempts` 3, `max_attempts` 3, wait 90 s) | the same POST again | 200 and a new discovery run | holdout |
| AC-67 | 3 | The PR build | `grep -rln "keep_task\|threading.Thread\|reap_stale\|fail_interrupted\|run_alive\|hold_run\|DISCOVERY_STALE_AFTER" backend/arp --include=*.py` | prints exactly `backend/arp/job_runtime/jobs.py`, `backend/arp/stewardship/universe.py`, `backend/arp/orchestration/plan_worker.py`, `backend/arp/agent/golden.py` (any order); in `jobs.py` the only match is `threading.Thread` | holdout |
| AC-68 | 3 | A `run_attempts` row `running` for run R, no job for R | `interrupt_dead_attempts` (`worker/trace_attempts.py`) | that attempt reads `interrupted` | unit |
| AC-68d | 3 | A plan with one extraction step on a stand-in company whose stand-in has `delay_seconds` 90, executed by the plan worker | 70 s after the step started, `interrupt_dead_attempts` runs | the run has one `jobs` row, `running`; its attempt still reads `running` | unit |
| AC-68e | 3 | As AC-68d, while the step runs | `POST /api/runs/{id}/resume` | 409, `detail` `Run <id> already has a worker` | unit |
| AC-68f | 3 | A discovery run started by the discovery scheduler (`discovery/scheduler.py`) on a stubbed source that blocks until released | while it executes, `POST /api/runs/{id}/resume` | 409, `detail` `Run <id> already has a worker`; the run has one `jobs` row, `running` | unit |
| AC-68g | 3 | Stand-in LLM, no worker, a completed identity run P over companies A and B | `arp identity resolve` over A and B with `--previous-run P` | exit 0; the new run's job is `done`; no LLM call is made for A or B (results reused from P) | unit |
| AC-68h | 3 | Stand-in LLM, no worker | `arp theme run` with `--enable-rd-exposure` over one company | the run's `params.resolver_extract` is `true`; the R&D resolver it executes with has `extract_enabled` `True` | unit |
| AC-68b | 3 | A desk turn `running`, started 6 minutes ago, with no job; a second turn `running`, started 1 minute ago, with no job | `work()` starts | the first turn is `failed`, `error` `interrupted`, `finished_at` set; the second is still `running`; a new turn in the first chat answers 202 | unit |
| AC-68c | 3 | Stack with the worker running, an Argus flow F with `run_review` on, run on one stand-in company | wait until F's run R is `completed`, then up to 60 s | `GET /api/argus/runs/R/review` shows `status` `running` or `done`; no `jobs` row has `error` containing `RunBusy` | holdout |
| AC-69 | 3 | Must not change: a second `POST /api/desk/chats/{id}/turns` in a chat with a `running` turn | POST | 409, `detail` `A question is already running in this chat.` | holdout |
| AC-70 | 3 | Stand-in LLM, no worker | `arp extract run --schema S --universe U` (one company) | exit 0; stdout ends `Run complete: <id> (see runs/<id>/)` and has no line starting `Refresh runs started`; that run has one job, `done` | unit |
| AC-71 | 3 | No worker, a stubbed discovery source | `arp discover run` over one company | exit 0; its run has one job, `done` | unit |
| AC-72 | 3 | RS4: a `running` review whose job was given up reads `failed`, and the next POST starts a new one | `python scripts/state_model_mutants.py --only RS4` | prints an `RS4-` bug `caught`; exit 0 | unit |
| AC-73 | 3 | PT4: a `running` test whose job was given up reads `failed`, `The test was interrupted.`; a POST starts a new one | `--only PT4` | prints a `PT4-` bug `caught`; exit 0 | unit |
| AC-74 | 3 | PT5: only the job of the current POST finishes a test | `--only PT5` | prints a `PT5-` bug `caught`; exit 0 | unit |
| AC-75 | 3 | The PR build | `python scripts/state_model_mutants.py` (all bugs) | no line contains `bad find` or `missed`; exit 0 | unit |
| AC-80 | 4 | A database at slice 1's head | `arp db upgrade`, twice | both exit 0; tables `run_log`, `run_snapshots`, `run_traces` exist; `alembic heads` prints one line | holdout |
| AC-81 | 4 | Stack, a completed stand-in extraction run R | list `runs_dir/R/` | no `events.jsonl`, `live_log.jsonl`, `restatement_candidates.jsonl`, `snapshots/` or `traces/` | holdout |
| AC-82 | 4 | AC-81 started through an Argus flow F | `GET /api/argus/flows/F/log?after=0` | `events` has as many entries as `run_log` rows with stream `live_log` for R, at least 1; `next` equals that count | holdout |
| AC-83 | 4 | AC-81; R's first company K's `run_traces.trace` updated by SQL so its first field's first passage has `section` `ZZ-MARK` | `GET /api/walkthrough/runs/R/companies/K` | the response contains `ZZ-MARK` | holdout |
| AC-84 | 4 | A pipeline stub that raises `RuntimeError("boom")` in a run | `GET /api/runs/{id}/failure` | `traceback` non-null and contains `boom`; one `run_log` row, stream `events`, `body.type` `run_failed` | unit |
| AC-85 | 4 | Stack; a fresh empty folder D holding only the run folder D/R with `events.jsonl` 2 lines, `live_log.jsonl` 3, `restatement_candidates.jsonl` 1, `snapshots/state.json`, `traces/c1.json`; R's run row inserted by SQL (`INSERT INTO runs (run_id, run_type, status) VALUES ('R', 'extraction', 'completed')`, R a fresh id) | `arp runs import-files --runs-dir D` | stdout `imported 1 runs: 6 log rows, 1 snapshots, 1 traces`; the files are still there | holdout |
| AC-86 | 4 | AC-85 done | `arp runs import-files --runs-dir D` again | stdout `imported 0 runs: 0 log rows, 0 snapshots, 0 traces` | holdout |
| AC-87 | 4 | `write_trace` with a `run_traces` insert that raises | a company finishes | the run continues; one `run_log` `events` row with `type` `trace_write_failed` | unit |
| AC-88 | 4 | The PR build | `grep -rn "LegacyRunStore\|trace_path" backend/arp backend/tests`; `grep -n "events.jsonl\|live_log.jsonl\|restatement_candidates.jsonl" backend/arp/db/run_files.py backend/arp/job_runtime/*.py backend/arp/storage/run_store.py` (the importer `backend/arp/db/run_files_import.py` is not searched) | both print nothing | holdout |
| AC-89 | 4 | Two runs created only by `RunStore.save_snapshot(run_id, "infer", ...)` (no manifests, no run folders), taxonomy ids `t1` and `t2` | `find_run(run_store, "t2")` | returns the `t2` run's snapshot | unit |
| AC-89b | 4 | Must not change: theme-trend-snapshot AC-1..AC-35 | their hidden tests | pass | holdout |
| AC-89c | 4 | An extraction run with one `run_traces` row whose one field has `seconds`, `extractor.input_tokens` and `verifier` set | `_recent_timings(run_store)` | returns one entry with that field's `seconds`, `extractor` and `verifier` | unit |
| AC-90 | 4 | A demo pack whose `runs_dir` holds a run folder with `traces/c1.json` | `scripts/demo_pack.py import` | `run_traces` has the row for that run and `c1` | unit |

Superseded rows (their hidden tests are retired in the slice that ships the replacement):

- `state-model-tests` AC-8 (planted bug in `queue.pop(min(queue))`, code gone): replaced by AC-36 (slice 1).
- `state-model-tests` AC-21 (test count `41 passed` on 504744c): retired in slice 1, the batch tests change.
- `refine-chat` AC-53 (API restart fails a running turn): replaced by AC-44 (slice 2).
- `research-desk-wave1` AC-30 (11-minute-old turn reaped by the next POST): replaced by AC-55, AC-62 (slice 3).
- `desk-uploads-ledger` AC-24, AC-24b (`reap_stale_desk_turns` on uploads): replaced by AC-56, AC-57 (slice 3).
- `run-review-agent` AC-31 (16-minute-old document reads failed), AC-31b (a POST over a 16-minute-old `running`
  review starts a new one) and AC-44c (RS4 by time): replaced by AC-58, AC-63, AC-68b, AC-72 (slice 3). AC-44b (RS3) stays, with "not stale" read as "its job is active".
- `argus-bench` AC-22 (3-hour-old test reads failed), AC-31 (PT4 by time) and AC-32 (PT5 thread within 2 hours):
  replaced by AC-61, AC-73, AC-74 (slice 3).
- `schema-from-document` AC-3c (API restart fails a running draft): replaced by AC-52, AC-59 (slice 3).
- `argus-target-state` AC-26 (log read from a run folder's `events.jsonl`) and AC-27 (the run writes that file):
  replaced by AC-82 and AC-85 (slice 4).
- `authority-taxonomy-ui` AC-11 and AC-12 stay: "no live worker" now means `job_alive` is false (slice 3).
