# Run inputs and file stores into Postgres

Status: Draft (waiting for the owner's Approve)
Slug: `run-inputs-in-postgres`
Risk: `risk:high` for every slice (slices 1, 2, 3 and 5 add an Alembic revision and move or constrain stored data; slice 4
edits the downgrades of migrations 0002 to 0015, adds a CI test and changes retention).
Size: `L`, five slices, one PR each. Each PR says `Spec: run-inputs-in-postgres`; a slice's PR runs the rows of its
slice and of the earlier slices.
Basis: audit of v2 main d97244b (2026-12-20); the code was read again on main `6d0765e`. Lane findings B1-05 = B4-05, B4-06, B4-08, B4-09, B4-11 to B4-16 and
B2-D10 = B4-15 (bundle H11 of the audit report). The owner chose "Spec now, volumes this week" on the H11 card the
same day. The volumes half is PR #704 (B4-04). The Engine spec of the Argus rollout plan builds on this one.
The audit's "nine stores with a file branch" (B4-16) are seven classes in the code; decision 10 lists them.

## Summary

"Postgres is the only store" is not true yet. A run's inputs (schema, step settings, the original start request,
theme, routing, the screening log, the review) are files in `runs/<run_id>/`, written by the API and read by the
worker, so both must see one disk. A resume without `step_settings.json` silently continues with today's settings.
StewardIQ policy versions and the four-eyes activation log are files too, written without a lock, so two saves at the
same moment give the same version number. Five append-only logs and the Ask threads sit in one `app_documents` row
each, rewritten whole on every append. Small leftovers: text dates, indexes the checker never compares, downgrades that
drop tables 0001 owns, a retention guard that reads a file nobody writes.

This spec moves those into Postgres in five slices, smallest risk to the Engine first, and adds the CI checks that stop
the drift coming back. Nothing a user sees changes, except one thing: a resume that has lost its stored settings now
says so instead of guessing, and offers one new option, `use_current_settings`, to resume anyway.

Who notices: an operator can run API and worker on different machines, recreate a container and keep policy
approvals, and gets an error instead of a wrong-settings resume. Developers get a failing test when the ORM and the
migrations disagree.

## Decisions (defaults taken; the owner can change any before Approve)

1. **Run inputs are one table, `run_inputs(run_id, name, body JSONB, saved_at)`**, primary key `(run_id, name)`,
   foreign key to `runs` with `ON DELETE CASCADE`, and a CHECK `ck_run_inputs_name` on `name` for the nine names in slice 1, `saved_at timestamptz NOT NULL DEFAULT now()`. One
   table, not nine, so the Engine adds a name instead of a table. ORM: `db/trace_models.py`, next to `run_log`.
2. **The screening log is a stream of `run_log`**, not a run input: it is appended one company at a time by
   concurrent workers and "the last row of a company wins". The CHECK `ck_run_log_stream` gains `'screening'`.
3. **What stays on disk:** the downloaded documents and everything that names them (`kept_names.json`, the documents
   folder, `documents.json`), `step_counts.json` (a counter), parsed-document files. The Engine spec decides how those
   reach a second host; this spec makes the *inputs* independent of the disk, not the documents.
4. **No silent fallback.** `create_extraction_run` itself stores `step_settings` (`StepSettings.effective(settings)`), so
   every extraction run has the row, whoever creates it (API, CLI, scheduled start, plan worker, discovery refresh,
   quality review, scale load); the three writers that stored the file themselves stop. `check_resumable` raises
   `NotResumable`, as its last check after every existing one, for an `extraction` run that has no stored
   `step_settings`: HTTP 400
   `Run <id> did not store the settings it started with. Resume with use_current_settings=true, or start the run again.`
   and exit code 1 with the same text. The override is the query parameter `use_current_settings=true` of
   `POST /api/runs/{id}/resume` (query only, no body field) and the new flag `--use-current-settings` of
   `arp extract run --run-id <id>`; either puts `use_current_settings: true` in the job's params, and `_run_clients`
   then keeps today's settings, knowingly. The four callers of `check_resumable`: the resume route and `arp extract run`
   (above); the worker's `resume_run` (`orchestration/resume.py`), which passes the job's `use_current_settings` on;
   Argus retry-company (`api/routers/argus.py`) and `arp theme resume` (`cli/theme.py`), which return the same text
   unchanged (they gain no override; theme runs are not covered by the rule anyway). A job that reaches the worker
   without the row and without the param (enqueued by an older API) fails the run with the same text. Other run types
   (`theme`, `identity`, `discovery`, `xbrl_fetch`) store no step settings today and keep using the settings the job was
   enqueued with; this spec adds no new rule for them.
5. **Policy versions get tables, drafts and the house setting use `app_documents`.** `stw_policy_versions` and
   `stw_policy_activations` (ORM in `db/postgres_models.py` with the other `stw_*` tables; the four-eyes record needs a
   real table and a unique key); drafts and the house universe
   setting are small documents, one `app_documents` row each (`put`, last write wins, as today).
6. **One log table for the append-only logs:** `app_log_rows(id bigint identity, log text NOT NULL, scope text NOT NULL DEFAULT '', body JSONB NOT NULL,
   at timestamptz NOT NULL DEFAULT now())`, index `(log, scope, id)`, ORM in `db/postgres_models.py`. One row per event.
   The logs, each named by the `app_documents` namespace it comes from: `stewardship_triggers`, `stewardship_notes`,
   `stewardship_programmes`, `identifier_map`, `topic_candidates`, and `stewardship_selection` (new, from files;
   `scope` = `<cycle>/<scope key>`). `topic_periods` and `topic_lineage` stay in `app_documents`: they are one document
   per period, not a growing log. The migration copies the existing `app_documents` events of the first five in order
   and deletes the source rows in the same transaction; the downgrade writes them back.
7. **Ask threads get two tables:** `agent_threads(thread_id, asked_by, created_at, updated_at)` and
   `agent_turns(turn_id, thread_id, seq, asked_by, body JSONB, created_at)`: primary keys `thread_id` and `turn_id`, unique
   `(thread_id, seq)`, index `(asked_by, updated_at DESC)` on the threads. Timestamps are `timestamptz NOT NULL DEFAULT
   now()`. ORM in `db/agent_models.py`. No retention for them (not in this spec).
8. **Text dates get a CHECK, not a new type** (named `ck_<table>_<column>_iso`). Converting the ten columns to `date`/`timestamptz` touches about twenty
   modules and every API shape; a CHECK that the value starts with an ISO date keeps string comparison correct and stops
   a bad writer today. The type change is a later spec if it is ever needed.
9. **Import, not conversion.** Old files are copied by `arp runs import-files` (extended) and the new
   `arp stewardship import-files`, both also run by `scripts/demo_pack.py import` after its `db upgrade` (they need the
   head schema). The files are left where they are.
   The new code reads only the tables; it never falls back to a file.
10. **File branches go.** Every store in this spec takes only a `dsn`; the `root`/`path` constructor arguments and their
    file branches are deleted, since startup already requires a DSN (`require_cutover`). The seven dual stores:
    `TriggerStore`, `NoteLog`, `ProgrammeLog` (`arp/stewardship`), `IdentifierMapStore` (`storage/identifier_map.py`),
    `TaxonomyStore` (`storage/taxonomy_store.py`), `TopicStateStore` (`storage/topic_store.py`), `IssuerSectorStore`
    (`storage/issuer_sectors.py`). `PolicyStore`, `DraftStore` (`stewardship/drafting.py`), `HouseUniverseSetting` and
    `SelectionLog` become dsn-only in slices 2 and 3.
11. **Migrations:** each slice's revision takes the next free number when its PR is built and `Revises` the head at
    that moment (main is at `0028_vds_voting_analytics`; PR #714 (H8) takes `0029`, so these start at `0030` or later). One head after every
    slice. Idempotent (`if_not_exists`, existence guards), imports nothing from `arp`.
12. **No change of what the volumes do.** PR #704 keeps the compose volumes; `reports/`, `report_templates/`,
    `report_images/`, `data/publish/`, `data/desk_uploads/`, `data/xbrl/`, `data/review_quality/`,
    `data/review_analytics/`, `data/value_chain_recipes/`, `scorecards/` and the six `backend/.*_state` dirs stay file
    stores on those volumes. Moving them is not in this spec. `backend/arp/data/authority_library` (written by the
    worker's authority-taxonomy job inside the package directory) gets no volume, which would freeze the seeded
    library; it needs a setting outside the package and is left for the Engine spec.

## What exists today (main `6d0765e`)

| Where | What it does |
|-------|--------------|
| `db/runs.py:155` `run_dir` | 37 callers. Creates `runs/<run_id>/` and returns it. |
| `api/routers/extraction.py:332-336`, `argus/scheduled_start.py:49-51`, `cli/extraction.py:124` | Write `step_settings.json`, `start_request.json`, `inputs.json` when a run starts. |
| `extraction/pipeline.py:676,706` | `schema.json`, written at run creation, read by the worker. |
| `research/pipeline.py:296,327,370,381,475` | `theme.json`; `screening.jsonl` appended per company; `field_requests.json` (pairs a resume never asks twice). |
| `xbrl_pipeline/fetch.py:126-131` | `routing.json`; recreated from the stored companies when missing. |
| `argus/run_review.py:31,81`; `ingestion/registry.py:78` | `argus_review.json`; `only_documents.json` (Argus step 2). |
| `orchestration/resume.py:77-80` | Reads `step_settings.json`; if missing, silently keeps the current settings. |
| `stewardship/config_store.py:141-168` | `PolicyStore.save` takes `max(version)+1` and writes `v<n>.json` with `atomic_write_text` (not exclusive); `activate` reads `activations.jsonl`, appends in memory and rewrites it, no lock. |
| `stewardship/drafting.py`, `stewardship/universe.py:53`, `stewardship/worklist.py:488` | Drafts, the house universe setting and the selection log as files under `stewardship_streams/`. |
| `stewardship/trigger_store.py`, `notes.py`, `programmes.py`, `storage/identifier_map.py`, `storage/topic_store.py` | One `app_documents` row per log, whole value rewritten per append, plus an unreachable file branch each. |
| `agent/router.py:262` `TurnStore` | Turns and threads in `app_documents`; `threads(user)` loads every user's threads; `add` is two transactions. |
| `retention.py:70-74` | Guards running runs by reading `manifest.json`, which v2 no longer writes. |
| `db/postgres_models.py`; `db/schema_check.py:21-46` | ORM and migrations differ in 3 indexes; `check-postgres` compares only tables, columns and nullability. |
| `migrations/versions/0002…0015` | Their downgrades drop 33 tables that `0001_baseline.sql` itself creates. |

## Slice 1: run inputs (B4-05, B1-05)

Revision: `run_inputs` table; `ck_run_log_stream` gains `'screening'`.

| What | Detail |
|------|--------|
| Names | `schema`, `theme`, `step_settings`, `start_request`, `inputs`, `routing`, `field_requests`, `argus_review`, `only_documents`. |
| API | `RunStore.put_input(run_id, name, body)` (upsert), `get_input(run_id, name)` (a dict, or None), `append_screening`, `screenings(run_id)` (last row of a company wins). Every reader and writer of the nine names under `backend/arp/` uses these, among them the ones in the table above and `runtime/job_handlers.py` (`theme`), `research/company_exposure.py` and `research/theme_exposures.py` (`theme`), `catalog.py` (`inputs`), the `_saved` reads in `api/routers/extraction.py`, `argus/run_review.py` (`step_settings`). None touches the nine files any more. |
| Argus restart | `start_with_files(files=…)` routes the name `only_documents` to `run_inputs` and keeps every other name (`kept_names.json`, `restarted_from.json`) as a file; a restart copies the `only_documents` row to the new run. |
| Resume | `_run_clients` reads `step_settings` from the table; `check_resumable` raises `NotResumable` when it is missing for an `extraction` run and `use_current_settings` is not set (decision 4). A plain `POST /api/extraction/start` writes `schema`, `step_settings` and `start_request`; `inputs` only when the request has a `universe_path`. |
| Import | `arp runs import-files` copies the nine files and `screening.jsonl` (a name or stream that already has rows for the run is skipped) and prints the existing line extended: `imported N runs: X log rows, Y snapshots, Z traces, R run inputs, S screening rows` (screening rows are not counted in the log rows). |
| Cleanup | A run's `run_inputs` and `screening` rows go with its `runs` row (cascade; `run_log` already cascades). |
| Downgrade | Deletes the `run_log` rows of stream `screening`, restores `ck_run_log_stream` without it, drops `run_inputs`. The data is lost; files are not written back. |

## Slice 2: stewardship policy stores (B4-06)

Revision: `stw_policy_versions(policy_id, version, note, created_by, created_at, content JSONB)` primary key
`(policy_id, version)`; `stw_policy_activations(id identity, policy_id, version, approved_by, approved_at)`, index
`(policy_id, id)`. Downgrade drops both tables; the data is lost, the files are not written back.

| What | Detail |
|------|--------|
| Save | One transaction under `pg_advisory_xact_lock(hashtext('stw_policy:' || policy_id))`: next version = `max+1`, insert. Two saves at once get two numbers, never one. |
| Activate | Same lock: check the content exists, apply the four-eyes rule (creator ≠ approver, compared case-insensitively and trimmed, as today), insert the row. The log only grows; the active version is the last row. |
| Version 0 | The bundled draft stays in code, as today. |
| Drafts, house setting | `app_documents` namespaces `stewardship_drafts` (key = draft id) and `stewardship_house` (key `universe`). |
| Selection log | The `app_log_rows` log `stewardship_selection` of slice 3; its reader keeps folding the same events. Until slice 3 lands it stays a file. |
| Import | New `arp stewardship import-files`: `v<n>.json`, `activations.jsonl`, `drafts/drf_*.json`, `house/universe.json`. Keeps `created_by`, `created_at`, `approved_at` as written. Prints `imported versions=<n> activations=<n> drafts=<n> house=<n>`; slice 3 appends ` selection=<n>`. A row that exists is skipped. |

## Slice 3: append logs and Ask threads (B4-08, B4-09)

Revision: `app_log_rows`, `agent_threads`, `agent_turns`; copies the existing `app_documents` rows
(namespaces of decision 6, plus `agent_thread` and `agent_turn`) into them and deletes the sources; downgrade writes
them back. The five stores and `TurnStore` change from "update one document" to one `INSERT` per event; reads fold only
the log's own rows. `IdentifierMapStore.replace` is `DELETE` + `INSERT` in one transaction. `TurnStore.threads(user)`
is one query (`asked_by = :user ORDER BY updated_at DESC LIMIT 50`), `add` writes the turn and the thread in one
transaction. The selection log file of slice 2 moves in here and is imported by `arp stewardship import-files`.

## Slice 4: guards and hygiene (B4-12, B4-13, B4-14, B4-15, B4-16, B2-D10)

| What | Detail |
|------|--------|
| Retention guard | `retention.py` takes a run's status from `runs.status` (`running`, `pending` are never cleaned). Needs the DSN; without one the run folders are not cleaned at all (fail closed). `manifest.json` is no longer read. |
| Index drift | Declare `ix_ontology_action_logs_company` (partial), `ix_vote_npx_rows_decision_id` and the `DESC` order of `ix_ontology_action_logs_status_proposed` in the ORM. New test `tests/test_schema_matches_orm.py`: fresh DB at head, `alembic.autogenerate.compare_metadata` with `compare_type=True` over the shared `Base.metadata`, importing all five ORM modules (`postgres_models`, `models`, `trace_models`, `agent_models`, `plan_models`), as the audit's `B4/scripts/drift.py` did: at `d97244b` its only differences were these 3 indexes. Only `alembic_version` is excluded; any other difference found at build time is fixed in the ORM, not filtered. No new revision (the indexes already exist in the database). |
| Downgrades | The downgrades of 0002 to 0015 (0016 and later are unchanged) drop only tables their own upgrade created that `0001_baseline.sql` does not define (the frozen set is a constant in the migration helpers). |
| 0004 | Docstring says what is true: not idempotent, order of the chain (`0001→0002→0003→0006→0007→0005→0004→0008…`). No code change; the applied migration is not rewritten. |
| File-era leftovers | The seven stores of decision 10 take only `dsn` (the ones that slices 2 and 3 touch are done there). `scripts/demo_pack.py export` ignores `snapshots` folders in its `copytree` of `runs_dir` (they are rows in `run_snapshots`) and runs `pg_dump --exclude-table=schema_migrations` (the stray table); `import` still accepts packs that have them and ignores both. The SQLite `content.db` per-host parsed-document cache stays as it is; it is a cache that can be rebuilt. |
| Volumes | Nothing removed. A volume is only dropped by a later PR, after one release has shipped `import-files`. |

## Slice 5: date format CHECKs (B4-11)

Revision: ten CHECK constraints named `ck_<table>_<column>_iso` (added `NOT VALID`, then validated in the same revision) on `holdings.as_of_date`,
`holdings_revisions.as_of_date`, `published_facts.period_end`, `fact_events.period_end` (`^\d{4}-\d{2}-\d{2}$`) and
`portfolio_observations.observed_at`, `published_facts.observed_at`, `published_facts.reconfirmed_at` (nullable),
`releases.published_at`, `releases.withdrawn_at` (nullable), `security_resolutions.resolved_at`
(`^\d{4}-\d{2}-\d{2}([T ].*)?$`). Before it adds anything, the revision counts the rows that would fail each CHECK and,
if any, aborts with `<table>.<column>: <n> row(s) are not ISO dates, e.g. <primary keys of up to 5 rows, each as a tuple>` and changes nothing.
Writers are not changed: the audit found 0 bad rows in the demo pack for the two columns it checked; the abort covers
the rest.

## Not in this spec

- Moving `reports/`, `report_templates/`, `report_images/`, `data/publish/`, the `.*_state` dirs, downloaded documents
  and `content.db` into Postgres or blob storage (decisions 3 and 12).
- Changing the date columns' types, a company-id unification (B4-10), foreign-key indexes (B4-07, H12), the company
  merge repair (B4-01, H10), the VDS purge and DWS rename (B4-02/03, H8).
- Retention of `run_log`, `run_snapshots`, `run_traces`, `stage_events`, `app_documents`, Ask threads.
- Step settings for `theme`, `identity`, `discovery` and `xbrl_fetch` runs (decision 4).
- Three demo-pack Argus flows that point at run folders with no `runs` row (data fix in `arp-demo-data`).

Supersedes: any earlier row that reads or writes `schema.json`, `step_settings.json`, `start_request.json`,
`theme.json`, `inputs.json`, `routing.json`, `field_requests.json`, `argus_review.json`, `only_documents.json` or
`screening.jsonl` in a run folder, a file under `stewardship_streams/`, an `app_documents` row of the namespaces in
decisions 5 to 7, or `manifest.json` in the retention job. The test-writer lists each in its holdout PR and retires or
rewrites it in the same change.


## Acceptance

Snapshots named below are JSON files the test-writer takes from main `6d0765e` with the demo pack imported, before
any slice merges, and stores with the holdout tests. "Concurrent" rows run in the test process, not through the app.
Downgrades in tests use the Alembic command API (`command.downgrade(cfg, "-1")`); there is no `arp db downgrade`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A fresh database | `arp db upgrade` to head | Table `run_inputs` exists with primary key `(run_id, name)` | unit |
| AC-2 | A `run_inputs` row for a run | The `runs` row is deleted | The `run_inputs` row is gone (and the run's `screening` rows in `run_log`) | unit |
| AC-3 | A fresh database at head | An insert of `run_inputs` name `foo`; an insert of a `run_log` row with stream `screening` | The first fails with `ck_run_inputs_name`; the second succeeds | unit |
| AC-4 | The API with stand-in LLM and sources | `POST /api/extraction/start` (no `universe_path`) returns | `run_inputs` has exactly the names `schema`, `step_settings`, `start_request` for the run | holdout |
| AC-5 | The same start | It returns | `runs/<run_id>/` holds none of `schema.json`, `step_settings.json`, `start_request.json`, `inputs.json` | holdout |
| AC-6 | `POST /api/extraction/start` with a `universe_path` | It returns | `run_inputs` also has `inputs` with `{"universe_path": "<path>"}` | holdout |
| AC-7 | A scheduled Argus run due | `run_due` starts it | `run_inputs` has `step_settings` and `start_request` for the new run and its folder has neither file | unit |
| AC-8 | A stored `step_settings` with `evidence_max_chunks` 3; the current settings have 8; stand-in documents that give at least 8 candidate chunks per field | The worker resumes the run | At least one `model_calls` row of the resumed attempt exists, and each such row has at most 3 `model_call_chunks` rows | unit |
| AC-9 | A `failed` `extraction` run with stored companies, no `step_settings` row and no file | `POST /api/runs/<id>/resume` | HTTP 400, detail exactly `Run <id> did not store the settings it started with. Resume with use_current_settings=true, or start the run again.` | holdout |
| AC-10 | The same run | `POST /api/runs/<id>/resume` | No `jobs` row is inserted for the run | holdout |
| AC-11 | The same run | `POST /api/runs/<id>/resume?use_current_settings=true` | HTTP 200 `{"run_id": "<id>", "status": "resumed"}` | holdout |
| AC-12 | The same run | The same request | One `jobs` row of kind `run` whose params have `mode` `resume` and `use_current_settings` `true` | holdout |
| AC-13 | The same run | `arp extract run --run-id <id>` | Exit code 1; stderr has the AC-9 text | unit |
| AC-14 | The same run, stand-in LLM | `arp extract run --run-id <id> --use-current-settings` | Exit code 0; the last line is `Run complete: <id> (see runs/<id>/)` | unit |
| AC-15 | A `failed` `theme` run with `params.extraction_schema_id` set, stored companies and no `step_settings` row | `POST /api/runs/<id>/resume` | HTTP 200 `{"run_id": "<id>", "status": "resumed"}` (decision 4: unchanged for other run types) | holdout |
| AC-16 | A `theme` run with a deep-check budget, stopped after 3 of 5 companies were screened | It is resumed with a stand-in screening model | That model receives calls for exactly the 2 unscreened company ids | unit |
| AC-17 | The run of AC-16 after it ended | The run folder is listed | No `screening.jsonl` in it | unit |
| AC-18 | Two `screening` rows for one company, the second with another `status` | `screenings(run_id)` | One entry for that company, with the second row's values | unit |
| AC-19 | An `xbrl_fetch` run with `routing` stored | Its routing is read | The stored entries | unit |
| AC-20 | The same run, the `routing` row deleted | Its routing is read | Entries rebuilt from the stored companies, and a `routing` row exists afterwards | unit |
| AC-21 | An Argus run whose review was finished by `POST /api/argus/runs/<id>/review` with the stand-in model | `GET /api/argus/runs/<id>/review` | The body equals the `argus_review` body in `run_inputs` | holdout |
| AC-22 | The same review | The run's folder is listed | No `argus_review.json` | holdout |
| AC-23 | API and worker built with two different, empty `runs_dir` paths and stand-in sources | A plain `POST /api/extraction/start` (companies given, no files) is made on the API and the job executed by `arp worker run --jobs-only` | `runs.status` is `completed` and `runs.error` is NULL | unit |
| AC-24 | A `runs_dir` folder of the old format with the nine files and a 3-line `screening.jsonl`, plus its `runs` row | `arp runs import-files` | Its last line is `imported 1 runs: 0 log rows, 0 snapshots, 0 traces, 9 run inputs, 3 screening rows` | unit |
| AC-25 | The same folder, after AC-24 | `arp runs import-files` again | `imported 0 runs: 0 log rows, 0 snapshots, 0 traces, 0 run inputs, 0 screening rows`; the files are still in the folder | unit |
| AC-26 | A run started and finished through the app | The run folder is listed | `kept_names.json`, `step_counts.json`, `documents.json` and the downloaded documents are there | holdout |
| AC-27 | The same run | `GET /api/runs/<id>` | `.documents` equals the snapshot taken on main for the same stand-in run | holdout |
| AC-28 | A fresh database at head, `PolicyStore(dsn)`, policy `voting_guidelines` | 8 threads call `save` at the same moment with different valid content | Versions 1 to 8 each exist once | unit |
| AC-29 | The same | Each version is read | Its content equals what its caller passed | unit |
| AC-30 | Saved versions 1 and 2 by user `a` | Users `b` and `c` activate version 1 and version 2 at the same moment | `stw_policy_activations` has two rows with distinct, ascending `id` | unit |
| AC-31 | The state after AC-30 | `active_version` is read | The version of the row with the highest `id` | unit |
| AC-32 | Version 1 saved by `Alice` | `activate(…, 1, "alice ")` | `ValueError` whose message starts `Four-eyes rule:`, and no activation row | unit |
| AC-33 | The demo pack's policies imported | `GET /api/stewardship/policies/<id>` and `/versions/<n>` for every policy | Equal to `policies_snapshot.json` | holdout |
| AC-34 | A saved and activated policy version | The `PolicyStore` is rebuilt over an empty `stewardship_streams_dir` | The same active version and content | unit |
| AC-35 | A streams folder with `v1.json`, `v2.json`, `activations.jsonl` (2 rows), 2 drafts, `house/universe.json` | `arp stewardship import-files` | Prints `imported versions=2 activations=2 drafts=2 house=1` | unit |
| AC-36 | The same folder, after AC-35 | `arp stewardship import-files` again | Prints `imported versions=0 activations=0 drafts=0 house=0`; each imported row's `created_by` and `approved_at` equals the file's; the files are still there | unit |
| AC-37 | Two drafts saved at the same moment through `arp.stewardship.drafting.DraftStore` | `list()` | Both, ordered by `created_at`, then draft id | unit |
| AC-38 | The house universe setting set to `sample` through `HouseUniverseSetting(dsn)` | A new instance reads it | `source` is `sample`, and `stewardship_streams/house/` has no file | unit |
| AC-39 | A new `tests/state_models/test_policy_versions.py`; rule PV1 | `python scripts/state_model_mutants.py --only PV1` | PV1 (a version number is never reused) holds, and the planted bug is caught | unit |
| AC-40 | The same model; rule PV2 | `--only PV2` | PV2 (the activation log only grows; the active version is its last row) holds, and the planted bug is caught | unit |
| AC-41 | The same model; rule PV3 | `--only PV3` | PV3 (a version is never activated by its creator) holds, and the planted bug is caught | unit |
| AC-42 | The database at the revision before slice 3, with `app_documents` rows for `stewardship_triggers`, `stewardship_notes`, `stewardship_programmes`, `identifier_map`, `topic_candidates`, `agent_thread`, `agent_turn` | `command.upgrade(cfg, "<slice-3 revision>")` | `app_log_rows`, `agent_threads`, `agent_turns` hold the same events in the same order, each body equal to its source's | unit |
| AC-43 | The same database | The same upgrade | No `app_documents` row of those seven namespaces is left | unit |
| AC-44 | The database after AC-42 | `command.downgrade(cfg, "-1")` | The seven namespaces' `app_documents` rows are back with equal contents | unit |
| AC-45 | The same database | The downgrade, then the upgrade again | `app_log_rows` and `agent_*` hold the same rows as after AC-42 | unit |
| AC-46 | A fresh database | 8 threads, each with its own `TriggerStore(dsn)`, append 25 events each | `app_log_rows` has 200 rows for log `stewardship_triggers` | unit |
| AC-47 | The same | The statements of AC-46 are recorded with a `before_cursor_execute` listener | None is an `UPDATE` of `app_log_rows` or of `app_documents` | unit |
| AC-48 | The demo pack after slice 3 | `GET /api/stewardship/triggers` and `GET /api/stewardship/studio/monitoring/triggers` | Each equals its entry in `triggers_snapshot.json` | holdout |
| AC-49 | Identifier-map rows A, B, C stored | `replace([D])` with a failure forced on the insert | `rows()` is still A, B, C | unit |
| AC-50 | The same | `replace([D])` without the failure | `rows()` is D | unit |
| AC-51 | 12 selection events (added, removed, confirmed) written through `SelectionLog(dsn)` for cycle `2026-Q4`, scope `house` | `rows("2026-Q4")` | Equal to the fold the file store gave for the same events (fixture) | unit |
| AC-52 | A streams folder with `selection/2026-Q4/house.jsonl` of 12 lines | `arp stewardship import-files` | Ends `selection=12` and `app_log_rows` has 12 rows for log `stewardship_selection`, scope `2026-Q4/house` | unit |
| AC-53 | 5,000 threads and 30,000 turns of 20 users | `TurnStore.threads(user)` counted with a SQLAlchemy `before_cursor_execute` listener | Exactly 1 statement | unit |
| AC-54 | The same | The same call | At most 50 threads, newest `updated_at` first, all of that user's | unit |
| AC-55 | A thread of 3 turns | `TurnStore.add` with the thread update forced to fail | 0 new `agent_turns` rows | unit |
| AC-56 | The demo pack after slice 3 | `GET /api/agent/turn-threads`, `/turn-threads/<id>`, `/turns/<id>` | Equal to `agent_threads_snapshot.json` | holdout |
| AC-57 | A run with `runs.status` `running`, files 11 years old | `arp retention cleanup --apply` | Its folder is untouched | unit |
| AC-58 | The same with status `pending` | The same | Untouched | unit |
| AC-59 | A `completed` run with the same age | The same | Its files are deleted | unit |
| AC-60 | Settings without a DSN, a `completed` run folder and a blob prefix, both 11 years old | `arp.retention.cleanup(settings, apply=True)` | `report.deleted` has no path under `runs_dir` (blobs are cleaned as before) | unit |
| AC-61 | A fresh database at head | `test_schema_matches_orm` runs `compare_metadata(compare_type=True)` | The diff is empty | unit |
| AC-62 | The same test with a column added to a model and no migration | It runs | It fails and names the column | unit |
| AC-63 | A fresh database at head, one row each in `desk_uploads`, `document_chunks`, `boms` | Each revision from head down to `0001` is downgraded one step | After every step each table of `0001_baseline.sql` exists and the three rows are there | unit |
| AC-64 | The same database | Downgrade to `0001`, upgrade to head | Both end without error and `compare_metadata` is empty | unit |
| AC-65 | The seven stores of decision 10 | Built with only a `dsn`; `inspect.signature` of each constructor | Add + read works on each; none has a `root`, `path`, `taxonomies_dir` or `topics_dir` parameter | unit |
| AC-66 | A demo pack export | The archive's `folders/runs_dir` is listed | No `snapshots` entries | unit |
| AC-67 | The same export | `db.sql` is searched | No `schema_migrations` table | unit |
| AC-68 | A pack made before this change (has both) | `demo_pack.py import` | Exit code 0, no output line starts with `FAIL`, and `run_snapshots` has the pack's row count | unit |
| AC-69 | A fresh database at head | Each of the ten columns of slice 5 gets `15.12.2026` | Every insert fails with `ck_<table>_<column>_iso` | unit |
| AC-70 | The same | Each date column gets `2026-12-15`, each timestamp column `2026-12-15T10:00:00+00:00`; `reconfirmed_at` and `withdrawn_at` get NULL | Every insert is stored | unit |
| AC-71 | The demo pack imported, at the revision before slice 5 | `command.upgrade(cfg, "<slice-5 revision>")` | Ends without error | unit |
| AC-72 | The same | `SELECT count(*) FROM pg_constraint WHERE convalidated AND conname = ANY(<the ten names>)` | 10 | unit |
| AC-73 | A copy of that database at the earlier revision with one `holdings.as_of_date` set to `15.12.2026` | `command.upgrade(cfg, "<slice-5 revision>")` | Fails with a message starting `holdings.as_of_date: 1 row(s) are not ISO dates, e.g. (` | unit |
| AC-74 | The same copy | `arp db current` | Still the earlier revision, and none of the ten constraints exists | unit |
| AC-75 | After every slice | `alembic heads` | Exactly one revision | unit |
| AC-76 | After slice 1 | `python scripts/export_openapi.py` | The only change against main is the `use_current_settings` query parameter of `POST /api/runs/{run_id}/resume` | unit |
| AC-77 | A database at head | `arp db check-postgres` | Exit code 0 and a line starting `Current -- the database is at the Alembic head` (it still compares only tables, columns and nullability) | unit |
| AC-78 | An extraction run created by the plan worker's extraction step (`create_extraction_run`, no API) | It is created | `run_inputs` has `step_settings` for it | unit |
| AC-79 | An Argus flow whose `extraction` run is `failed`, with company X `failed`, at least one kept file for X, and no `step_settings` row | `POST /api/argus/flows/<flow_id>/companies/<X>/retry` | HTTP 400, detail exactly the AC-9 text; no `jobs` row is inserted | holdout |
| AC-80 | A `failed` `extraction` run with no `step_settings` and a `run` job of `mode` `resume` without `use_current_settings` | `arp worker run --jobs-only` takes the job | The run is `failed` and `runs.error` is the AC-9 text | unit |
| AC-81 | A `theme` run whose `field_requests` row lists pair P as resolved | It is resumed | No field request is made for P | unit |
| AC-82 | An Argus run with `only_documents` stored and no `only_documents.json` | Step 2 reads documents | Only the listed content keys are read | unit |
| AC-83 | A `theme` run with a `theme` row and no `theme.json` | Its company exposures are requested | The response is the same as for a run with the file (compared with a snapshot taken on main) | unit |
| AC-84 | A restart of an Argus run that has an `only_documents` row | The new run exists | It has the same `only_documents` body, and `kept_names.json` is still a file in the new folder | unit |
| AC-85 | The database after slice 1 with a `screening` row in `run_log` | The slice-1 revision is downgraded | The `screening` rows and `run_inputs` are gone, and `alembic current` is the earlier revision | unit |
| AC-86 | The database after slice 2 | The slice-2 revision is downgraded | `stw_policy_versions` and `stw_policy_activations` are gone, and `alembic current` is the earlier revision | unit |
| AC-87 | `NoteLog`, `ProgrammeLog`, `IdentifierMapStore` and `TopicStateStore` (candidates), each built with a `dsn` | One event is appended to each, statements recorded with a `before_cursor_execute` listener | Each append is exactly one `INSERT INTO app_log_rows`, and no statement is an `UPDATE` of `app_documents` | unit |

Must not change: documents, `kept_names`, `step_counts` and `documents.json` stay in the run folder (AC-26, AC-27);
a `theme` run without step settings still resumes (AC-15); the four-eyes rule (AC-32); the API shapes of the policy,
trigger and Ask-thread routes (AC-33, AC-48, AC-56); `content.db` stays; the compose volumes of PR #704 stay; one
Alembic head (AC-75); `check-postgres` (AC-77).
