---
type: operations
title: Runs, persistence and review
description: How batch runs are created, executed, checkpointed per company in Postgres, resumed and cancelled; what the RunStore keeps in tables versus side files; how the fact ledger turns observations and review decisions into current company facts; and the review workflow with second review, resolution and grounded corrections.
tags: [runs, batch, postgres, run-store, fact-ledger, review, resume, cancel]
sources:
  - id: openwiki-source-c4a3e84ce5a9dfead5e01f63
    resource: repo://backend/arp/api/routers/runs.py
  - id: openwiki-source-1dfb88e996934157b57a57cf
    resource: repo://backend/arp/core/review_state.py
  - id: openwiki-source-9b81bb4949dbc7ba7a019c5c
    resource: repo://backend/arp/db/models.py
  - id: openwiki-source-df85c6c0a076c4c0b6b761a3
    resource: repo://backend/arp/db/observations.py
  - id: openwiki-source-0fff8f9d3672a8a94f8941da
    resource: repo://backend/arp/db/run_files.py
  - id: openwiki-source-5f3fcfb2040b636f88345e57
    resource: repo://backend/arp/db/runs.py
  - id: openwiki-source-674947e023ab8cdba082e08a
    resource: repo://backend/arp/job_runtime/batch_runner.py
  - id: openwiki-source-8ddd9726c2c9bdeb05540951
    resource: repo://backend/arp/job_runtime/jobs.py
  - id: openwiki-source-ad7eb816c46dc1e75dcf62c3
    resource: repo://backend/arp/job_runtime/review_queue.py
  - id: openwiki-source-b98d882577ad1e83b6eb8e7f
    resource: repo://backend/arp/orchestration/resume.py
  - id: openwiki-source-e0e292b4a39818ec11b2f2ff
    resource: repo://backend/arp/review/decide.py
generated: { by: "claude-code", at: "2026-12-24T21:43:41.614Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:43:41.614Z
---

# Runs, persistence and review

Every batch pipeline (extraction, themes, identity, discovery, ...) shares the same run machinery: a manifest,
the batch runner, the Postgres `RunStore`, the fact ledger and the review queue. This page covers that machinery. For
where it sits in the overall flow, see [Data flow: documents to UI](../architecture/data-flow.md).

## Run lifecycle

`JobManager` (`backend/arp/job_runtime/job_manager.py`) owns the manifest: `create_run`, `mark_running`,
`record_progress` (tokens and cost, and the completed, review and failed counts, which company batches recount from the
stored rows), `finish_run` and `request_cancel`. Each change
is a read-modify-write under `RunStore.lock(run_id)`.

An API endpoint creates the run and enqueues it as a row in the `jobs` table (`enqueue_new_run`, `enqueue_run` in
`backend/arp/job_runtime/jobs.py`); a worker started by `arp worker run` claims the row and executes the run. The
request itself does not run the pipeline. At most one queued or running job per run exists (`RunBusy` otherwise). The
mechanics are in [Runtime, worker and the job engine](../architecture/runtime-and-jobs.md).

### The batch runner

`run_batch` and `run_company_batch` (`backend/arp/job_runtime/batch_runner.py`) provide five guarantees that every
pipeline relies on:

- **Checkpointing.** Each item's result is written as soon as it finishes.
- **Resumability.** Keys already stored (`done_keys_from_rows` in `backend/arp/db/run_files.py`, which also includes
  error rows a worker stopped for review) are skipped on the next invocation.
- **Failure isolation.** One item's exception becomes an error row and affects no other item. A `ReviewRequired`
  exception goes to the run's review queue instead of counting as a failure.
- **Bounded concurrency.** An `asyncio.Semaphore` caps in-flight work.
- **Cancellation.** `cancel_check` reads the manifest's `cancel_requested` before each new item. In company batches a
  person's stop also ends the companies being read within a few seconds (`until_stopped`): they get no result and no error
  row, and a resume reads them. A run that reached its cost limit (`cost_limit_usd`) stops softly, so companies in flight
  still finish.

For company batches, `run_company_batch` uses the run's stored, resolved companies, so a fresh run and a resume see the
same set. It commits each company with `RunStore.record_company_result` in **one transaction**: the result row,
observations, fact updates, held documents and review items. Database writes are retried while Postgres is unreachable
(`retrying` in `backend/arp/db/session.py`), and progress is recorded after the commit. A job that lost its lease
(`still_mine`) stores no result, only the cost of calls it already paid for, because another attempt runs the company.

### Cancel and resume

- `POST /api/runs/{run_id}/cancel` (`backend/arp/api/routers/runs.py`) sets `cancel_requested` for a running or
  pending run and answers 400 for any other status. If no worker has taken the job yet (`cancel_queued`), nothing
  would ever see the request, so the run is finished at once. The CLI equivalent is `arp runs cancel`.
- `POST /api/runs/{run_id}/resume` needs the analyst role. It returns 409 if the run already has a queued or running job,
  and 400 if `check_resumable` (`backend/arp/orchestration/resume.py`) says the run cannot continue. Otherwise
  it enqueues a job in resume mode, which skips every stored key. The run keeps the settings and models it started with
  (its `step_settings` input); an extraction run that stored none is refused unless `use_current_settings` is given.

## What the RunStore keeps

`RunStore` (`backend/arp/db/runs.py`) is the Postgres store, and the only one; the file-era store and its import shim are
gone.

| In tables | As side files under `runs_dir/<run_id>/` |
|---|---|
| `runs` (manifest), `run_companies`, `run_results` (unique `_key` per run), `run_errors`, `run_held_documents`, `review_items`, `review_decisions`, `review_cosigns`, run snapshots, trace and the run log, `run_inputs` (schema snapshot, step settings, start request and the other names in `RUN_INPUT_NAMES`), plus the ledger tables below | restatement candidates, `regrounds.jsonl`, downloaded documents |

The side files need a disk that every API and worker process can reach, because the job worker may run on another
machine than the request that started the run; the Postgres tables do not have that limit.

`append_result` is idempotent per `_key` (`ON CONFLICT DO NOTHING`), which is what makes resume and retried commits
safe. `RunStore.lock(run_id)` holds `SELECT ... FOR UPDATE` on the `runs` row, so it serialises across processes, and it
is re-entrant per thread. While a thread holds the lock, every store call that thread makes for the run reuses the
lock's transaction. Writing the same run through a *different* `RunStore` instance on that thread would wait on the row
lock forever, so callers must use one instance.

## The fact ledger

`backend/arp/db/observations.py` is the fact ledger. It is the only writer of the current-fact table.

- `field_observations` is insert-only. There is one row per extracted value, with `value_citations` attached. A value
  that does not fit its field's data type, or a citation to an unregistered document, is left out and reported in
  `run_errors`.
- `company_facts` is the current-fact layer. It is unique per (company, field, period_end, basis) while
  `valid_to IS NULL` (`backend/arp/db/models.py`), and rows are only ever closed, never edited.
- `decide(current, value, status, value_state)` is the single rule for whether an observation changes the current fact.
  A not-found value never removes a fact. A pending-review value never displaces one. A held value never displaces an
  accepted fact (auto-accepted, approved or edited). An identical value and status changes nothing. Anything else
  supersedes the current fact.
- An observation's status comes from its route: `hold` → held, `review` → pending review, otherwise auto-accepted.
  Trial-run observations are recorded but never make facts.
- `apply_decision` applies a final review decision to the item's linked observations. Approve, edit or correct set
  the fact to approved or edited, and hold sets it to held. Reject retires a pending fact that the rejected observation
  had made current. Escalate does nothing. A corrected number gets its canonical value and unit like an extracted one, and a
  final reject or correction retires facts computed from the changed value.

The one-time file-era importer that `docs/adr/0001-importer-keeps-own-rules-until-cutover.md` describes has been deleted; its
delegate `RunStore._apply_review` is still in `backend/arp/db/runs.py`.

## Review workflow

Rows routed to `review` by the extraction routing (see [Data-point extraction engine](../pipeline/extraction.md))
become `review_items`. The UI lists them with `GET /api/review/items` and posts decisions to
`POST /api/review/runs/{run_id}/items/{item_key}/decision` (`backend/arp/api/routers/review.py`). The rules live in
`backend/arp/review/decide.py`, which runs under the run lock:

- **Decisions are append-only.** `review_decisions` keeps every row. An item's state is folded from its rows, oldest
  first, by `item_state` (`backend/arp/core/review_state.py`, re-exported by `backend/arp/job_runtime/review_queue.py`). The states are `pending`, `first_done`,
  `disagreed`, `second_done` and `final`. Only `second_done` and `final` count as final (`FINAL_STATES`), and
  `effective_decisions` returns the effective row of each final item.
- **Undo.** The person who made the last decision can take it back (`reopen`): a `reopen` row is appended, `live_rows` ignores
  the decision before it, and the facts go back to where they were (`_undo_decision`). A few item kinds whose decision was
  used at once cannot be reopened.
- **Undo.** The person who made the last decision can take it back (`reopen`): a `reopen` row is appended, `live_rows` ignores
  the decision before it, and the facts go back to where they were (`_undo_decision`). A few item kinds whose decision was
  used at once cannot be reopened.
- **Second review.** A first decision needs a second reviewer when any of these reasons applies
  (`second_review_reasons`): it is a correction, the field is high-risk, it would change a published or prior value
  (or the item is a restatement candidate), the field's first audit has not passed, or it is an approval picked by a
  deterministic hash sample. The second reviewer must be a different person. If the two disagree, only an approver who
  reviewed neither side may resolve it (`_step` in `backend/arp/review/decide.py`). In dev auth the one signed-in person has
  `approves_own` and may decide alone; with real sign-in the second person stays. In dev auth the one signed-in person has
  `approves_own` and may decide alone; with real sign-in the second person stays. Escalated items and items an approver resolved are decided again only by an
  approver.
- **Corrections must be grounded.** A `correct` on a value needs a correction citation. The server grounds it against
  the stored text of one of the item's documents with `backend/arp/grounding.py` and discards any offsets the client
  sent. For numeric fields, the corrected number must also appear in the cited span. Otherwise the request fails with
  422.

Final decisions are what publishing reads: `run_candidates` in `backend/arp/publish/candidates.py` uses
`effective_decisions` and the item states. See [Publishing facts](../pipeline/publish.md).
