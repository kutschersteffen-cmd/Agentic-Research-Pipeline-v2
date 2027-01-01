# One log for every model call

Status: Approved by the owner on 2027-01-01 (head c37d495f)
Slug: `model-call-log`
Risk: `risk:high` (Alembic revision, access to private text). The owner merges it.
Size: `M`, one PR.

## Summary

Every agent in ARP asks the model through one function, `complete_structured`. Today only Argus reading keeps what was asked, answered and spent (`model_calls`). After this change every call made through a client of `arp/llm/factory.py` is one row in that same table: chat, Theme Lab, Stewardship, RFP, Transition, reports and slides included. What a person asked outside Argus reading can be read only by that person.

It is step 1 of the uniform agent layer. It is for analysts who want to see why an agent said something, and for the owner, who sees which agent steps run and what they cost. No prompt, answer, model or flow changes.

## Owner's decisions (1 January 2027)

- Two steps: first this log, then one form for written briefs.
- The log keeps the full text of chat questions and engagement notes for 365 days, visible only to the person who wrote them.

## Decisions

1. **Same table.** `model_calls` gets three columns: `step`, `job_id`, `asked_by`. `run_id`, `attempt_no`, `company_key`, `stage` and `role` may be empty, but only all five together (a check constraint). `field_ids` is then `[]`. `job_id` is a bigint without a foreign key, filled on both kinds of row whenever a job runs the code.
2. **Two kinds of row.** A *run call* is a call the Argus trace records today: it keeps its five values, and its readers stay as they are. Every other call is an *own call*, with the five values empty. That includes a call inside an Argus run that the trace leaves out today. An own call hands its usage back unchanged, without `call_ids`: that list links stored values to run calls and would carry private text into the audit package.
3. **Recorded where clients are built.** Only the object `build_llm_client` returns records; a client inside it (the Gemini fallback, the parent class of the batch client) does not. No caller changes. The client keeps its class, because `arp/api/routers/agent.py` and existing tests check it with `isinstance`. While `RecordingClient` records a call, the client under it does not, so a call never has two rows.
4. **One row per `complete_structured` call** that returned or failed. Retries inside it are `retry_no`, as today. An answer from the disk cache is a row with cost 0. A call that was stopped half way leaves no row, as today.
5. **`step`** names the kind of question: module and name of the answer type without the leading `arp.`, for example `agent.router.TurnRouting`. Run calls get it too. There is no list of agents to maintain.
6. **`asked_by`** is the `user_id` of the signed-in person. `current_user` notes it for the request. `jobs` gets a column `asked_by`, filled when a job is queued during a request or during another job, and the worker notes it again while the job runs. The thread that runs a plan (`_in_daemon_thread`) gets a copy of the job's context. Work that a clock or the command line starts has no person (empty).
7. **Who reads the text of an own call** (`system`, `prompt`, `answer`, `error`): only the person in `asked_by`, whatever their role; an approver cannot read a colleague's. Without a person, nobody reads it through the app. So a person lost on the way hides a text and never shows it. This holds for every own call, not only chat and notes: a list of private steps would leak the first time someone forgets to extend it.
8. **A failed write never stops the work.** As in the Argus trace: a warning in the server log that names only the step and the class of the error (a database error can carry the whole prompt), and the caller gets its answer. Without a configured database nothing is recorded and nothing is logged.
9. **Secrets are masked and rows deleted** by the code that does it for Argus today (`arp.core.secrets_mask`, `trace_retention_days` = 365).
10. **A demo package is public**, so `scripts/demo_pack.py export` leaves own calls out of `db.sql`: it drops the lines of the `model_calls` block whose `run_id` is `\N`, before the check for company graph reads (the chat's prompt names `query_company_graph`, which would stop every export). Run calls stay in it.

## API

- `GET /api/model-calls/steps?days=30` (`days` 1 to 365, viewer and above): one entry per step with `step`, `calls`, `failed`, `input_tokens`, `output_tokens`, `cost_usd`, `last_at`, newest `last_at` first. A row from before this change has no step and counts under its `role`. `cost_usd` adds up the known costs and is null when none is known.
- `GET /api/model-calls?limit=100` (`limit` 1 to 500, viewer and above): own calls, newest first: `call_id`, `step`, `job_id`, `model`, `provider`, `input_tokens`, `output_tokens`, `cost_usd`, `seconds`, `failed`, `mine`, `created_at`. No text, no error message, and not who asked: only `mine`, true for the reader's own calls.
- `GET /api/model-calls/{call_id}` stays. Its answer gets `step` and `job_id`, and `company_id`, `attempt_no`, `stage` and `role` may be null in it. `CallSummary` and `/api/runs/{run_id}/calls` keep their fields and types. For an own call it follows decision 7 and answers `redacted: true` with null texts to everybody else.

## Non-goals

- A screen. First the log has to be right; what to show is a later decision.
- Any change to a prompt, to the chat's audit trail, or to the Argus run page.
- Storing pictures sent to the model, calls to the embedding model, calls of clients that tests pass in by hand, and the two shortcuts that answer from a stand-in file without a client (`next_action` in `arp/agent/quant_loop.py`, `write_miniapp` in `arp/agent/explorations.py`).
- Filling in calls made before this change.

## Limits

- In `dev` sign-in everybody is the same person, so everybody reads everything. The separation needs the users file.
- A person with direct access to the database can read every row.
- If a text written by one person is part of what another person asks, for example an engagement note in a report draft, it is in the prompt of the one who asked.

- The next part of a plan that waited at a review gate is queued by a clock, so its calls have no person and nobody reads their text in the app. The same holds for scheduled scans. Opening scheduled work to analysts is a later decision.
- A demo package still holds the stored chat turns and jobs, as today. Export only from a demo database.

## Measured before the merge

The builder puts both numbers into the PR: the median time one stored call adds (100 calls of a stand-in, local Postgres), target below 20 ms; and the median size of a stored own call.

## Acceptance

Given for all rows, unless the row says otherwise: the app with Postgres, `ARP_STANDINS_DIR` set (its `calls.jsonl` has one line of kind `model` per call), and the users of `config/users.e2e.json`: the analysts A (`analyst1`) and B (`monitor1`), a viewer and an approver.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `calls.jsonl` and `model_calls` empty; the `TurnRouting` stand-in chooses a `read` | A asks one chat question (`POST /api/agent/turns`) and it finishes | `model_calls` has as many rows as `calls.jsonl` has `model` lines, at least one; each `prompt` in the table equals the `prompt` of one line | holdout |
| AC-2 | both empty | an Argus extraction of one company with two fields finishes | as many rows as `model` lines | holdout |
| AC-3 | both empty | A starts a draft of an engagement report and it finishes | as many rows as `model` lines; every row has `job_id` = the draft's job | holdout |
| AC-4 | both empty | a theme run of one company finishes | as many rows as `model` lines | holdout |
| AC-5 | the rows of AC-1 | they are read from the table | `asked_by` = A's `user_id`; `run_id`, `attempt_no`, `company_key`, `stage` and `role` are null; `step` ends with the `name` of the matching `calls.jsonl` line | holdout |
| AC-6 | the finished run of `test_run_trace_pg.py` (companies `c1` and `c2`) | `GET /api/runs/{run_id}/calls` | four calls: per company one `extract`/`extractor` and one `check`/`verifier` | unit |
| AC-7 | one call of AC-1 | A reads `GET /api/model-calls/{call_id}` | 200, `redacted` false, `prompt` contains A's question | holdout |
| AC-8 | the same call | B, the viewer and the approver each read it | 200, `redacted` true, `system`, `prompt`, `answer` and `error` null, for each of them | holdout |
| AC-9 | an own call inserted with `asked_by` = the viewer's `user_id` | the viewer reads it | `redacted` false | holdout |
| AC-10 | an own call with `asked_by` null | the approver reads it | `redacted` true | holdout |
| AC-11 | a run call | an analyst reads it | `redacted` false and the texts, as today | holdout |
| AC-12 | a run call | the viewer reads it | `redacted` true, as today | holdout |
| AC-13 | AC-1 is done | B reads `GET /api/model-calls` | as many entries as AC-1 has rows, each with `mine` false and without a key `asked_by`, `system`, `prompt`, `answer` or `error` | holdout |
| AC-14 | AC-1 is done | A reads `GET /api/model-calls` | every entry has `mine` true | holdout |
| AC-15 | three own calls of step `x.Y` (one failed; costs 0.10, 0.20 and unknown; 10 input and 2 output tokens each) and nothing else | `GET /api/model-calls/steps` | one entry: `step` `x.Y`, `calls` 3, `failed` 1, `input_tokens` 30, `output_tokens` 6, `cost_usd` 0.3 | holdout |
| AC-16 | one call 40 days old, nothing else | `GET /api/model-calls/steps?days=30` and `?days=60` | `[]` for 30, one entry for 60 | holdout |
| AC-17 | one run call without `step`, role `extractor`, no cost, nothing else | `GET /api/model-calls/steps` | one entry with `step` `extractor` and `cost_usd` null | holdout |
| AC-18 | the same | `GET /api/model-calls` | `[]` | holdout |
| AC-19 | any | `GET /api/model-calls/steps?days=0` | 422 | holdout |
| AC-20 | a stand-in that answers with an error | an own call fails | one row with `answer` null and the error's first 500 characters; the caller gets the same exception as without the log | unit |
| AC-21 | writing to `model_calls` fails with a database error that contains the prompt | an own call is made | the caller gets its answer; one warning is logged, and it contains neither the prompt nor the answer | unit |
| AC-22 | no database configured | an own call is made | the caller gets its answer, no warning is logged | unit |
| AC-23 | a prompt that contains a key matching `AIza` plus 35 characters | an own call is made | the stored `prompt` has `***` in its place | unit |
| AC-24 | own calls 366 and 364 days old, `trace_retention_days` 365 | the nightly deletion runs | only the younger one is left | unit |
| AC-25 | Claude refuses a call for credit, Gemini answers it | an own call is made | one row, `fallback_from` is the Claude model | unit |
| AC-26 | a batch client | an own call is made | one row | unit |
| AC-27 | a job queued during A's request; it queues a second job | the worker runs both | `asked_by` is A's `user_id` on both jobs and on their calls | unit |
| AC-28 | a plan A started, with one report step and one run step | the worker runs it | every own call and every queued job has `asked_by` = A's `user_id`, every call a `job_id` | unit |
| AC-29 | a job queued by a clock | the worker runs it after a job of A, in the same process | `asked_by` of its calls is null | unit |
| AC-30 | an extraction with a field read by `arp/extraction/plan_extraction.py` | it finishes | the value is stored and `observation_calls` has no row that points to an own call | unit |
| AC-31 | a database with one run call and one own call whose `system` contains `query_company_graph` | `demo_pack.py export`, then `import` into an empty database | both succeed; the run call is there, the own call is not | unit |
| AC-32 | a database at revision `0057_company_logos` with run calls | `arp db upgrade` | all rows are unchanged, with `step`, `job_id` and `asked_by` null | unit |
| AC-33 | the upgraded database | the new revision runs a second time | no error, and the rows are still unchanged | unit |
| AC-34 | the upgraded database | a row with `run_id` set and `role` null is inserted | Postgres refuses it | unit |
| AC-35 | the existing tests of run trace, run review, audit package, chat routing and client factory | the suite runs | all pass without a change to them | unit |
| AC-36 | an extraction that has finished, and an own call with cost 5 made by its job | the run's cost in the run review is read | the same as without the own call | unit |
| AC-37 | the same | the audit package of the run is built | the same model calls as without the own call | unit |

Must not change: prompts and answers (AC-1, AC-35), the Argus run trace and who reads it (AC-6, AC-11, AC-12), the run's cost and audit package (AC-30, AC-36, AC-37), the class of the clients (AC-35).

After the merge: `openwiki/` needs the new columns and routes (the weekly refresh does it).
