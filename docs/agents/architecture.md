# Architecture detail

Detail behind the "Architecture" section of [`AGENTS.md`](../../AGENTS.md). Read it before you change the
worker, jobs, the database or frontend state.

## Domains and legacy packages

- The `argus` domain is a 67-line facade; its code is in `arp/argus` and neighbours. Example of hook wiring:
  `register_extraction_runner` in `wire()`.
- `argus_bench`, `run_review` and `walkthrough` move into `arp/domains/argus/` with the next PR that changes them
  anyway; no move-only PRs. Today the rule "no new top-level package" is not enforced: those three are still
  top-level, and `provider_benchmark` and `compliance` were added as top-level packages after the rule. Follow it
  anyway; a frozen package list in the guard is planned (hardening bundle H16). Don't add a `LEGACY_DOMAINS`
  entry in `arch_guard.py`.
- `.github/arch_domain_baseline.json` held 61 accepted cross-domain edges on 2026-12-20.

## Worker and jobs

- Schedulers and the plan worker run only in `arp worker run` (`arp/worker/main.py`), with a Postgres advisory
  lock so one instance leads.
- Work that outlives a request: `enqueue`/`enqueue_run` in `arp/job_runtime/jobs.py`, its handler registered in
  `arp/runtime/job_kinds.py`. A row the work owns (a turn, an upload, a review) gets the kind's `on_fail` and
  `sweep`, so it never stays `running` without a job.
- A plan is a `plan_run` job (one active per plan, unique index `uq_jobs_active_plan`); a `code` or `plan` agent
  turn is an `agent_turn` job (the turn is stored `running`, the job writes its outcome); a barrier derivation is
  a `barrier_derivation` job on its run.
- The worker sweeps orphans every 3 minutes (rows and runs a job no longer holds), run counters are recounted
  from rows, and a job that lost its lease writes nothing (`still_mine()` in `job_runtime/jobs.py`).
- Daemon threads remain in `stewardship/universe.py` (observation fill) and `job_runtime/jobs.py` (the
  heartbeat). They are debt, not a pattern to copy.
- A run's input and side files (`runs/<run_id>/step_settings.json`, `inputs.json`, …) are still files, so the
  API and the worker need the same disk.

## Database

- Startup requires a Postgres DSN, but Postgres is not yet the only store: StewardIQ policy and draft stores,
  reports, run input files, saved universes and some state directories are still files, and a SQLite
  `content.db` caches parsed documents.
- The ORM is split over five modules on one `Base`: `arp/db/postgres_models.py`, `models.py` (the company
  foundation), `trace_models.py`, `agent_models.py`, `plan_models.py`. Put a new table with its neighbours.
- Write revisions idempotent (`if_not_exists`, existence guards). Revision 0004 is not, and ids are not
  monotonic, so read the chain with `arp db current` and `alembic heads`. Apply with `arp db upgrade`;
  `arp db stamp-head` completes the set.

## Kept values and answers

Finished values and answers stay in memory until the data they were made of changes.

- The trigger `trg_table_changed` (revision 0052) counts the committed changes of every table in `table_changes`;
  `app_documents` has a counter per namespace. A revision that creates a table calls
  `SELECT arp_count_changes('<table>')`. Without it nothing that reads the table is kept.
- `@kept` (`arp/db/table_versions.py`) keeps the value of a function of `dsn`. It notes the tables the function reads and
  compares their counters on every call. Everyone shares the value, so nobody may change it. It is made on connections from
  a small pool of its own (`connections_of_its_own`), so callers may hold a connection while they wait for it. The function
  itself must not: call another kept function before or after its `transaction`, never inside it.
- `arp/api/kept_answers.py` keeps the answers of the routes listed in `arp/api/kept_routes.py`, per user, day and settings.
  Add a read route there only when its answer depends on the database, those three and the folders named beside it: no
  clock, no running job, no outside service, no other file (`content.db` and a run's `step_counts.json` are files).
  A POST that only reads goes into `KEPT_QUESTIONS` there, on the same terms and per body.
- `arp/api/warm_up.py` prepares the slow ones in the background after a start (`ARP_WARM_UP=false` turns it off).

## Extras

`parsing`, `reporting`, `embeddings`, `rdf`, `all`, plus `emerging_themes`, `replication`, `models`. `postgres` is
empty and kept for old install lines; `dev` is the test tooling.

## Frontend

- Five domain barrels plus `agent`; about 180 page and component files still sit outside `features/`.
- Older code has about 316 hand-written `request<T>()` calls in `src/api/client.ts` and 88 fetches inside
  effects: don't copy them.
- Panel content lives in `App` state (`useContextSelection`), so an unstable `useMemo` or `?? []` dependency can
  loop the whole screen.
