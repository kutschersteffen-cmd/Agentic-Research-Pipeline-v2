# Perf harness: SQL budgets on every PR, a nightly latency report at 1,000 / 4,000 / 10,000 companies

Status: Approved. Self-approved by thread "Prüfe Performance von ARPv2" on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved; 13 critic passes, the last one clean). Scope and CI strictness are the owner's card choices of 2026-12-13 11:24 UTC.
Slug: `perf-harness`
Risk: `risk:normal` (test code, two scripts, one new workflow; no app code, no schema change, no response change)
Size: `M`, one PR that says `Spec: perf-harness`.

## Summary

The performance review of v2 main on 2026-12-13 (page "ARPv2 Performance-Review",
https://claude.ai/artifact/4qQf2uCaXxivXrzhZYfhVE) found that the slow paths are almost all read paths whose number of
SQL statements, or whose work in Python, grows with the number of companies: client mandates 5,135 statements at
2,577 companies and 19,903 at 10,000 (fixed since by `hot-paths`, PR #541); `POST /api/semantic/query/facts` 7,622
and 15,045 (still open). Nothing in CI notices such a
path when it is written, and nobody measures the app above the demo pack's 2,577 companies.

The owner chose (decision cards in thread "Prüfe Performance von ARPv2", 2026-12-13 11:24 UTC):

- **all four performance specs now**: this one, `stewardship-speed`, `evidence-speed`, `frontend-polling`;
- **SQL count as a PR gate**; time budgets run nightly and only report for two weeks.

This spec builds the harness the other three use:

1. A **synthetic data set** of any size, built from nothing (CI has no copy of the demo pack).
2. A **budget file** with one entry per API route: the most SQL statements one call may run, and whether that count
   may grow with the number of companies.
3. A **PR gate**: a backend test that seeds 100 and then 300 companies, calls every budgeted route, and fails when a
   route runs more statements than its budget, grows when it must not, or has no budget.
4. A **nightly report**: warm median time, statements and response bytes per route at 1,000, 4,000 and 10,000
   companies, plus a 50-user load run at 4,000, written to the job summary, an artifact and one GitHub issue. It
   fails nothing before 2026-12-28; from then on the nightly job turns red when a route is over its time budget at
   4,000 companies.

## Decisions taken while writing

- **Gate on statements, not time.** Statement counts are the same on every machine; times on shared CI runners vary
  too much to block a PR. This is the owner's card choice.
- **Synthetic data, not the demo pack.** The demo pack is a 252 MB private download; CI would need a token and minutes
  to import it. The seed is small at PR size (100 and 300 companies, seconds) and grows to 10,000 at night.
- **Known offenders are listed, not hidden.** A route whose count grows today gets `"flat": false` and names the spec
  that fixes it (`"until"`). The fixing spec's PR flips it to `"flat": true`. The report lists every `flat: false`
  entry, so the list cannot quietly grow.
- **Every no-parameter GET route needs an entry.** A new route without one fails the gate with its name. Routes with
  path parameters and POST routes are budgeted when listed; the initial file lists the ones named below.
- **The load run is report-only, also after 2026-12-28.** At 4,000 companies one API process with two users on heavy
  pages already pushes other users' p95 to about 1 s (review finding 3); the fix needs more than one API worker, which
  waits for the Postgres job engine (`postgres-job-engine`, PR #537). Enforcing it now would make the nightly red for a
  reason no PR can fix.
- **Time budgets by class** at 4,000 companies, warm median: `interactive` 400 ms, `page` 2,000 ms, `export` 5,000 ms.
  These follow the targets saved for the project (p95 company API under 400 ms, a view under 2 s).
- **Other specs plug in.** `evidence-speed` and `frontend-polling` measure things this harness does not (passage search
  per field, browser requests per page). They add a step to
  `perf_nightly.sh` that writes `<out dir>/<name>.json` in the format of AC-30; `report` adds every such file to the
  report.

## What changes

### 1. `backend/scripts/perf_seed.py`

`python scripts/perf_seed.py --dsn <dsn> --companies <N>` applies all migrations to the database (`upgrade_head`),
then brings the synthetic set up to `N` companies, deterministically: company `i`'s values come from `random.Random(f"7-{i}")`, so its rows are the same whether
it was seeded in one call or across several. It refuses (exit 2, nothing written) when the database holds a `legacy_companies` row whose `company_id` does
not start with `perf-`, or already holds more than `N` synthetic companies. On success it prints one JSON line
`{"<table>": <rows in that table after the call>, ...}` for every table it writes (`runs` included) and exits 0.

Company number `i` (1-based; `iii` is `i` zero-padded to 5 digits) gets:

- a `legacy_companies` row with `company_id` `perf-iii`, `name` `Perf Company iii`, `ticker` `PFiii`;
- a `companies` row with id `uuid5(NAMESPACE_URL, "arp-perf/perf-iii")` and the same name;
- one `securities` row `perf-sec-iii`, ISIN `XS` + `i` zero-padded to 10 digits, linked to both company ids,
  `name` the company name, `asset_class` `equity`, `currency` `EUR`;
- three `company_identifiers` rows on the `companies` id: scheme `ISIN` (that ISIN), `LEI` (`PERF` + `i`
  zero-padded to 16 digits) and `UNIVERSE` (`PERF-iii`, the upper-cased legacy id, which is how the semantic facts
  path finds a company);
- holdings of that security in each of the four portfolios `perf-p1` to `perf-p4` on the two dates `2026-06-30` and
  `2026-09-30`, `market_value_eur` = `market_value` = `1000 * i`, `kind` `portfolio`, `currency` `EUR`, `fx_rate_to_eur` 1.0,
  `source` NULL (eight `holdings` rows); portfolio names `Perf portfolio 1` to `4`; `perf-p3` is tagged `client:perf-a`, `perf-p4`
  `client:perf-b`, so there are two client mandates besides `house`;
- 60 `portfolio_observations` rows: `company_id` `perf-iii`, `source` `simulated`, one row per field id below and
  date, `observed_at` `2026-06-30T00:00:00+00:00` or `2026-09-30T00:00:00+00:00`, `payload` in the shape of
  `DataPointObservation` (`field_id`, `field_name` = the field id, `company_id`, `value`, `unit`, `period`, `source`,
  `observed_at`, `notes` `perf seed`), `value` by
  field: `true`/`false` (seeded) for `controversial_weapons`, `norms_violation` and `severe_controversy`; one of `A`
  to `F` (seeded) for `transition_grade`; `Peer group <i mod 10>` for `peer_group`; a number from the seeded
  generator for every other field. `period` is `2026-06` or `2026-09`, `unit` null. Field ids (30): `climate_revenue_eur_m`, `climate_scope1_tco2e`,
  `climate_scope2_tco2e`, `climate_scope3_tco2e`, `climate_carbon_intensity`, `climate_evic_eur_m`,
  `climate_green_revenue_pct`, `esg_score`, `esg_e_score`, `esg_s_score`, `esg_g_score`, `esg_trend`,
  `ghg_intensity`, `green_revenue_pct`, `lct_score`, `transition_score`, `transition_grade`, `peer_group`,
  `severe_controversy`, `controversy_level`, `norms_violation`, `controversial_weapons`, `coal_revenue_pct`,
  `oil_revenue_pct`, `gas_revenue_pct`, `high_intensity_power_revenue_pct`, `tobacco_revenue_pct`,
  `alcohol_revenue_pct`, `gambling_revenue_pct`, `weapons_revenue_pct` (the demo pack's fields);
- one `vote_meetings` row `perf-vm-iii`, ten `vote_items` `perf-vi-iii-01` to `-10` and one `vote_decisions` row
  per item `perf-vd-iii-01` to `-10` with `vote` `for`, all with `company_uuid` the company's id and `company_id`
  NULL. Other not-null columns get fixed values the builder picks; no row depends on them.

Independent of `N`, the first call also writes 10 runs `perf-run-01` to `perf-run-10` (`run_type` `extraction`,
`status` `completed`) through `RunStore` (`save_manifest`, `append_review_item`, `append_decision_row`, as in
`tests/test_review_list_query_count.py`): each run gets 50 review items `k001` to `k050`, item `knnn` with payload
`{"item_key": "knnn", "company_id": "perf-00nnn", "field": {"field_id": "climate_scope1_tco2e"}}`, and a decision row
`{"item_key": <key>, "decision": "approve", "step": "first", "second_required": false, "user_id": "perf",
"decided_at": "2026-09-30T00:00:00+00:00"}` for `k001` to `k010` (those ten are final, the other forty open).

### 2. `backend/tests/perf/budgets.json`

A JSON object. Key: `"<METHOD> <route template>"` exactly as in `app.openapi()` (for example
`"GET /api/stewardship/worklist"`). Value:

| Field | Type | Meaning |
|-------|------|---------|
| `max_sql` | int | Required unless `skip`. Most SQL statements one call may run, at 300 seeded companies |
| `flat` | bool | Required unless `skip`. `true`: the count at 100 and at 300 companies must be equal |
| `until` | string | Required when `flat` is `false`, not allowed when `true`: slug of the spec that fixes it, or `unassigned` |
| `class` | string | `interactive` (default), `page` or `export`: the nightly time budget |
| `params` | object | Values for the path parameters |
| `query` | object | Query string parameters |
| `body` | object | JSON body (POST) |
| `skip` | string | Reason the route is not called; a skipped entry may hold no other field |

A "no-parameter GET route" is a path in `app.openapi()["paths"]` with a `get` operation and no `{` in it; a key
"is not a route" when its method and path are not in `app.openapi()`. Routes outside the schema (`/docs`,
`/openapi.json`, ...) are never budgeted.

The initial file has an entry for every no-parameter GET route on the PR's head, plus exactly these four:

| Key | Request |
|-----|---------|
| `POST /api/semantic/query/facts` | `body` `{"field_ids": ["climate_scope1_tco2e"], "trust_floor": "include_simulated", "limit": 5000}` |
| `POST /api/semantic/query/resolve-entities` | `body` `{"query": "Perf Company 00001", "kind": "company"}` |
| `GET /api/stewardship/mandates/{mandate_id}/overlay` | `params` `{"mandate_id": "perf-a"}` |
| `GET /api/review/items` | the no-parameter entry; the run filter is not a separate key |

No-parameter GET routes that answer 422 without a query parameter get the smallest `query` that makes them answer
2xx on the seed. Routes that answer 503 on a fresh database because the value-chain graph is not built get `skip`
`value-chain graph not built`. A route that needs a network fetch, or a row the seed does not write, gets `skip`
`needs network` or `needs data the seed does not write: <what>`; the initial file skips
`GET /api/taxonomies/sources/inspect` (`needs network`) and `GET /api/agent/asks`
(`needs data the seed does not write: an ask thread`). The builder writes `max_sql` as the count at 300 companies on the PR's head (no head
room: one statement more is a change someone should see), `flat` from whether the two counts are equal, and `until`
`stewardship-speed` for the `/api/semantic/` and `/api/stewardship/` routes that grow, `unassigned` for any other
that grows. `class` is `export` for routes ending in `.csv`, `.xlsx`, `.pptx`, `.pdf` or `.zip`; `page` for
`GET /api/stewardship/worklist`, `GET /api/stewardship/worklist/scopes`, `GET /api/stewardship/report`,
`GET /api/stewardship/studio/monitoring/triggers` and `GET /api/review/items`; `interactive` for every other entry.

### 3. `backend/scripts/perf_budget.py`

One script, four commands. `check` and `time` call the app in process through FastAPI `TestClient` on
`arp.api.main:app` as `TestClient(app, client=("127.0.0.1", 50000))` with no `Authorization` header, so the dev
auth mode signs each call in as `dev_user` (approver). The client is not entered as a context manager, so the app's
lifespan does not run. Before importing the app they remove every `ARP_*` variable from the environment, then set
`ARP_POSTGRES_DSN` to `--dsn` and point each of these at its own folder in a new temp dir: `ARP_RUNS_DIR`,
`ARP_PORTFOLIOS_DIR`, `ARP_DOCUMENTS_DIR`, `ARP_XBRL_DIR`, `ARP_PUBLISH_STATE_DIR`, `ARP_DESK_UPLOADS_DIR`,
`ARP_CACHE_DIR`, `ARP_DOCUMENT_STORE_DIR`, `ARP_DISCOVERY_STATE_DIR`, `ARP_STEWARDSHIP_STREAMS_DIR`, `ARP_REPORTS_DIR`,
`ARP_REPORT_IMAGES_DIR`, `ARP_REVIEW_QUALITY_DIR`, `ARP_REVIEW_ANALYTICS_DIR`, `ARP_REVIEW_ANALYTICS_STATE_DIR`,
`ARP_EVENT_REFRESH_STATE_DIR`, `ARP_EMERGING_THEMES_STATE_DIR`, `ARP_TAXONOMY_RESEARCHER_STATE_DIR`,
`ARP_CALIBRATION_AGENT_STATE_DIR`, `ARP_PORTFOLIO_MONITORING_STATE_DIR`, `ARP_BLOB_STORE_DIR` (the other `*_dir`
settings hold data shipped in the repo and keep their defaults). They run with a new temp dir as working directory so no `.env` file is read; path arguments (`--budgets`,
`--out`, `--dir`) are resolved against the caller's working directory before the switch, every `--budgets` default
is `tests/perf/budgets.json` under `backend/`, and `--app` is imported with `backend/` on `sys.path`; the counts do not depend on the
caller's settings. "SQL statements" counts SQLAlchemy `before_cursor_execute`
events on `Engine` during one call, after one warm-up call of the same request.

- `check --dsn <dsn> [--budgets <file>] [--app <module:attr>]`: `--app` (default `arp.api.main:app`) names the
  FastAPI app to call, imported after the environment is set; tests use it to call a changed app. Needs a database with no `legacy_companies` rows (else exit 2,
  `perf_budget: check needs an empty database`). Seeds 100 companies (as `perf_seed.py`), counts every non-skipped
  entry, seeds up to 300, counts again. `check` writes nothing to stdout except the entry lines, the `FAIL` lines and
  the summary line; the seed's JSON line and any migration or log output go to stderr. Prints one line per entry in key order (AC-11), then one `FAIL` line per
  problem, then `perf budgets: <n> problems`; exits 1 if `n` > 0, else 0. Problems, each with its exact line in the
  rows below: count at 300 over `max_sql`; count at 300 under `max_sql`
  (`FAIL <key>: sql=<n> under max=<m>, lower max_sql`, so a fixed route cannot quietly grow back to its old count); `flat` `true` and the counts differ; `flat` `false` without `until`;
  `flat` `false` and the counts equal (`FAIL <key>: no longer grows, set flat true`); a response status outside
  200-299 on a non-skipped entry (`FAIL <key>: status=<code>`); a no-parameter GET route without an entry; a key that
  is not a route; an entry with a missing, unknown or wrong-typed field (`FAIL invalid entry <key>: <field>`).
- `check ... --write-missing`: before checking, adds an entry for every no-parameter GET route that has none, from
  that route's counts (`max_sql` the count at 300, `flat` whether the counts are equal, `until` `unassigned` when
  not), and writes the file back with keys sorted and two-space indent.
- `time --dsn <dsn> --companies <N> --calls <C> --out <file> [--budgets <file>]`: does not seed; `--companies` is copied into each row.
  For every non-skipped entry: the median time over `C` calls after one warm-up call, the statements of the last
  call, the bytes of its uncompressed body and its status. A call that raises is recorded as status 0. A route
  whose call takes over 60 s gets no more calls; its row records that call's time. Writes AC-30's format.
- `load --url <base url> --users <U> --seconds <S> --companies <N> --out <file> [--budgets <file>]`: `U` concurrent
  users against a running API, each calling a random non-skipped `interactive` entry of the budget file (default
  `tests/perf/budgets.json`) with its `params`, `query` and `body`, then waiting 0.2 to 0.6 s, for `S` seconds.
  `errors` counts responses outside 200-299 plus requests that raised or timed out (timeout 30 s). `p50_ms`, `p95_ms` and
  `max_ms` are taken over every request, errors included (time until the response, the exception or the timeout),
  and are `0` when `requests` is 0. Writes AC-31's format and exits 0 once the file is written, whatever `errors` is.
- `report --dir <dir> [--budgets <file>] [--today <YYYY-MM-DD>]`: `--budgets` defaults to `tests/perf/budgets.json`,
  `--today` to the UTC date. Reads every `load-*.json` in `dir` as a load run and every other `*.json` as rows in
  AC-30's format. Prints the Markdown report of AC-32 to AC-34 and exits 1 only when `today` is on or after
  `2026-12-28` and a row with `companies` 4000 has `median_ms` over its `budget_ms`; else 0. Load runs never decide
  the exit code. In tables, integers are printed without separators and times rounded to whole ms (`450`, `3000`,
  `4000`); only headings and the `Enforced` line use `1,000`-style separators. A row whose `status` is outside
  200-299 shows `error <status>` in the `Status` column. Each load run is a heading `Load run` followed by a table
  with columns `Users`, `Seconds`, `Companies`, `Requests`, `Errors`, `p50 ms`, `p95 ms`, `max ms`, in that order.

### 4. The PR gate: `backend/tests/perf/test_budgets.py`

Runs `python scripts/perf_budget.py check --dsn <the pg fixture's DSN>` as a subprocess and fails with its `FAIL`
lines when it exits non-zero. It runs in the existing backend shards (no new CI job), so it runs on every PR that
touches the backend. Two more tests in the same folder keep AC-22 and AC-23 checked (see the rows).

### 5. The nightly job: `.github/workflows/perf-nightly.yml` and `backend/scripts/perf_nightly.sh`

`perf_nightly.sh <dsn> <out dir>` expects an empty database and creates `<out dir>` (with parents) when it is
missing. For each size in `PERF_SIZES` (default `1000 4000 10000`,
ascending) it runs `perf_seed.py` up to that size and `perf_budget.py time --calls $PERF_CALLS` (default 20)
`--out <out dir>/api-<size>.json`; it does no emptiness check of its own (a refused or failed seed is a failed step:
that size's `time` and load run, and every later size, are skipped);
at 4,000 (when listed) it also starts `uvicorn arp.api.main:app` on 127.0.0.1 port 8011 in the environment `time` uses (same variables,
temp dirs and working directory), runs
`load --users 50 --seconds 45 --companies 4000 --out <out dir>/load-4000.json`, and stops uvicorn (also on failure).
Then it runs `report --dir <out dir>` (with `--today $PERF_TODAY` when `PERF_TODAY` is set) into
`<out dir>/report.md`, also when a size's step failed, and exits 1 if
any step failed, else with `report`'s exit code. It runs on a
laptop or a cloud container with any sizes.

The workflow runs at 02:17 UTC and by hand (`workflow_dispatch`), only on `main`, with a `pgvector/pgvector:pg16`
service and `pip install -e ".[all,postgres]"`; timeout 90 minutes; it is not a required check and runs on no PR.
Steps: `bash scripts/perf_nightly.sh "$DSN" perf-report` from `backend/`; `report.md` appended to `$GITHUB_STEP_SUMMARY`; the out dir uploaded as artifact `perf-report`
(kept 30 days); label `perf-nightly` created if missing; the one open issue titled `Nightly performance report` with
that label gets `report.md` as its body (created if none is open). The four steps after the script run with `if: always()`; the job's result is the script's exit code.

## Non-goals

- Fixing any slow route: that is `stewardship-speed`, `evidence-speed`, `frontend-polling`, and the merged
  `hot-paths`.
- Browser request counts and passage-search timing (those specs add their own step to `perf_nightly.sh`).
- More than one API worker, and enforcing the load run (see Decisions).
- Changing the existing statement-count tests (`tests/test_review_list_query_count.py`,
  `tests/test_company_list_query_count.py`, `tests/test_stewardiq_client_overlay.py`).
- Any app code, table, index or Alembic revision.

## Acceptance

**Setup of the `holdout` rows.** The app checkout of `backend/scripts/e2e_stack.sh up` (its Python environment and
Postgres). Each row uses a fresh database: `create database perf_<random hex>`, then `create extension vector` in it;
dropped after the row. Commands run from `backend/` of that checkout. `<dsn>` names the fresh database
(`postgresql+psycopg://...`). "A copy of the budget file" is `tests/perf/budgets.json` copied to a temp file that the
row edits; rows never edit the checkout's file. AC-12, AC-12b, AC-14, AC-15, AC-16b, AC-16c and AC-17 edit different keys and may
share one `check` run on one copy that holds all their edits. "The seed at 120" is a fresh database after
`python scripts/perf_seed.py --dsn <dsn> --companies 120`.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | A fresh database | `python scripts/perf_seed.py --dsn <dsn> --companies 120` | Exit 0; `legacy_companies` has 120 rows, `company_id` exactly `perf-00001` to `perf-00120` | holdout |
| AC-1c | AC-1 | Its stdout | One JSON line, an object with `legacy_companies` 120, `portfolio_observations` 7200 and `runs` 10 among its keys | holdout |
| AC-1b | The seed at 120 | Count rows | `companies` 120; `securities` 120; `company_identifiers` 360; `holdings` 960; `portfolio_observations` 7,200; `vote_meetings` 120; `vote_items` 1,200; `vote_decisions` 1,200 | holdout |
| AC-2 | The seed at 120 | `select id from companies where name = 'Perf Company 00007'` | Equals `uuid5(NAMESPACE_URL, "arp-perf/perf-00007")` | holdout |
| AC-2b | The seed at 120 | `company_identifiers` of AC-2's id | Exactly `ISIN` `XS0000000007`, `LEI` `PERF0000000000000007`, `UNIVERSE` `PERF-00007` | holdout |
| AC-3 | The seed at 120 | Read `portfolios` | Exactly 4 with ids starting `perf-`: `perf-p1` to `perf-p4`; `perf-p3`'s tags include `client:perf-a`, `perf-p4`'s `client:perf-b` | holdout |
| AC-3b | The seed at 120 | Read `holdings` | `as_of_date` values exactly `2026-06-30` and `2026-09-30`; the 8 holdings of `perf-sec-00007` each have `market_value_eur` 7000 | holdout |
| AC-4 | The seed at 120 | Read `portfolio_observations` | Exactly the 30 field ids listed in "What changes" 1; every `company_id` `perf-00001` to `perf-00120` has exactly 60 rows, all `source` `simulated` | holdout |
| AC-5 | The seed at 120 | `GET /api/review/items?run_id=perf-run-01` on an app pointed at that database (`time`'s environment) | 40 items, `k011` to `k050` in that order | holdout |
| AC-5b | The seed at 120 | Read `runs` | Exactly 10 rows with ids starting `perf-run-`, `perf-run-01` to `perf-run-10`, `run_type` `extraction`, `status` `completed` | holdout |
| AC-6 | Two fresh databases | `perf_seed.py --companies 120` on each | `legacy_companies`, `securities`, `company_identifiers` (`scheme`, `value`), `holdings` (security, portfolio, date, value) and `portfolio_observations` (`company_id`, `field_id`, `observed_at`, `payload`) are equal between the two | holdout |
| AC-6b | Database A after `perf_seed.py --companies 150`; database B after `--companies 120`, then `--companies 150` | Compare | The same tables and columns as AC-6 are equal between A and B | holdout |
| AC-7 | The seed at 120 | `perf_seed.py --dsn <dsn> --companies 150` | Exit 0; `legacy_companies` 150; runs with ids starting `perf-run-` still exactly 10; `perf-00001`'s `legacy_companies` row, `securities` row and `holdings` rows (security, portfolio, date, `market_value`, `market_value_eur`) unchanged; `holdings.id` may change | holdout |
| AC-8 | The seed at 120 | `perf_seed.py --dsn <dsn> --companies 100` | Exit 2; stderr contains `perf_seed: database already holds 120 synthetic companies`; `legacy_companies` still 120 | holdout |
| AC-9 | A fresh database after `arp db upgrade` with one `legacy_companies` row `company_id` `acme` | `perf_seed.py --dsn <dsn> --companies 10` | Exit 2; stderr contains `perf_seed: database holds non-synthetic companies`; `legacy_companies` has only `acme` | holdout |
| AC-10 | A fresh database, the checkout's budget file, any `ARP_*` variables of the e2e stack in the environment | `python scripts/perf_budget.py check --dsn <dsn>` | Exit 0; the last line is `perf budgets: 0 problems` | holdout |
| AC-11 | AC-10 | Its stdout before the last line | One line per entry of the budget file, sorted by key (Python string order): `ok <key> sql=<count at 100>/<count at 300> max=<max_sql>`, or `skip <key>: <reason>` (an entry with a problem prints `fail` in place of `ok`, without `sql=`/`max=` when it was not called) | holdout |
| AC-11b | The seed at 120 | `check --dsn <dsn>` | Exit 2; stderr contains `perf_budget: check needs an empty database` | holdout |
| AC-12 | A copy of the budget file with `max_sql` of `GET /api/companies` lowered by 1 | `check --dsn <dsn> --budgets <copy>` | Exit 1; stdout contains `FAIL GET /api/companies: sql=<n> over max=<n-1>`, `n` the count at 300 | holdout |
| AC-12b | A copy of the budget file with `max_sql` of `GET /api/stewardship/universe` raised by 1 | `check --budgets <copy>` | Exit 1; stdout contains `FAIL GET /api/stewardship/universe: sql=<n> under max=<n+1>, lower max_sql` | holdout |
| AC-13 | A copy of the budget file where `POST /api/semantic/query/facts` is set to `"flat": true` with `until` removed (its count grows on main) | `check --budgets <copy>` | Exit 1; stdout contains `FAIL POST /api/semantic/query/facts: grows with companies (<a> -> <b>)`, `a` < `b` | holdout |
| AC-14 | A copy of the budget file with the entry `GET /api/company-list` removed | `check --budgets <copy>` | Exit 1; stdout contains `FAIL missing budget: GET /api/company-list` | holdout |
| AC-15 | A copy of the budget file with an added entry `"GET /api/not-a-route": {"max_sql": 1, "flat": true}` | `check --budgets <copy>` | Exit 1; stdout contains `FAIL unknown route: GET /api/not-a-route` | holdout |
| AC-16 | A copy of the budget file where `POST /api/semantic/query/facts` has its `until` removed | `check --budgets <copy>` | Exit 1; stdout contains `FAIL invalid entry POST /api/semantic/query/facts: until` | holdout |
| AC-16b | A copy of the budget file where `GET /api/waiting` has `"class": "fast"` | `check --budgets <copy>` | Exit 1; stdout contains `FAIL invalid entry GET /api/waiting: class` | holdout |
| AC-16c | A copy of the budget file where `GET /api/stewardship/worklist` (flat on main) is set to `"flat": false, "until": "x"` | `check --budgets <copy>` | Exit 1; stdout contains `FAIL GET /api/stewardship/worklist: no longer grows, set flat true` | holdout |
| AC-17 | A copy of the budget file where `GET /api/value-chain/status` has `skip` replaced by `{"max_sql": 100, "flat": true}` | `check --budgets <copy>` | Exit 1; stdout contains `FAIL GET /api/value-chain/status: status=503` | holdout |
| AC-18 | A copy of the budget file with `GET /api/companies` removed | `check --budgets <copy> --write-missing` | Exit 0; the copy again has `GET /api/companies` with the checkout's `max_sql` and `"flat": true`; the copy's keys are in sorted order | holdout |
| AC-19 | The checkout's budget file | Read it | Every entry whose `flat` is `false` has a non-empty `until`; `POST /api/semantic/query/facts` has `flat` `false` and `until` `stewardship-speed` | holdout |
| AC-19b | The checkout's budget file | Read it | The four entries of the table in "What changes" 2 are present with the `body` or `params` given there; `GET /api/value-chain/status` has `skip` `value-chain graph not built`; `GET /api/taxonomies/sources/inspect` has `skip` `needs network`; `GET /api/agent/asks` has `skip` `needs data the seed does not write: an ask thread`; the file's keys are in sorted order | holdout |
| AC-19c | The checkout's budget file | Read `class` | `export` exactly for the keys ending in `.csv`, `.xlsx`, `.pptx`, `.pdf` or `.zip`; `page` exactly for the five keys listed in "What changes" 2; `interactive` (or no `class`) for all others | holdout |
| AC-20 | The checkout's budget file and `app.openapi()` | Compare | Every GET path without `{` is a key; every key is a method and path in `app.openapi()` | holdout |
| AC-21 | The PR head in CI | The Backend shard that holds `tests/perf/test_budgets.py` | That test passes | unit |
| AC-21b | The PR head in a cloud container | `pytest tests/perf --durations=0` | Each test in `tests/perf/` takes at most 180 s; the PR body gives the times | unit |
| AC-21c | `tests/perf/test_budgets.py` pointed at a copy of `budgets.json` with `max_sql` of `GET /api/companies` lowered by 1 (e.g. the budgets path monkeypatched in a test beside it) | That test runs on an empty test database | It fails, and its failure message contains `FAIL GET /api/companies: sql=<n> over max=<n-1>` | unit |
| AC-22 | `tests/perf`, a module whose `app` is `arp.api.main:app` after patching `arp/domains/stewardiq/overlay.py` so held-company names are read with one `store.get_company` call per company | A test runs `check --app <that module>:app` on an empty test database | `check` exits 1 and its stdout contains `FAIL GET /api/stewardship/mandates` | unit |
| AC-23 | `tests/perf`, a module whose `app` is `arp.api.main:app` with an added route `GET /api/perf-probe` returning `{}` | A test runs `check --app <that module>:app` on an empty test database | `check` exits 1 and its stdout contains `FAIL missing budget: GET /api/perf-probe` | unit |
| AC-24 | The seed at 120 | `perf_budget.py time --dsn <dsn> --companies 120 --calls 3 --out <dir>/api-120.json` | Exit 0; the file holds one row per non-skipped entry of the budget file, each with `companies` 120; each row's `class` is its entry's `class` (`interactive` when absent) and `budget_ms` is 400, 2000 or 5000 for `interactive`, `page` or `export`; `GET /api/stewardship/worklist` has `class` `page` and `budget_ms` 2000 | holdout |
| AC-24b | The seed at 120, a copy of the budget file where `GET /api/value-chain/status` has `skip` replaced by `{"max_sql": 100, "flat": true}` | `time --budgets <copy> --dsn <dsn> --companies 120 --calls 1 --out <file>` | Exit 0; the row of `GET /api/value-chain/status` has `status` 503 | holdout |
| AC-25 | AC-24's file and database | The row of `GET /api/companies` | `sql` equals the statements of one call after a warm-up call, counted as in "What changes" 3; `bytes` equals the length of that call's uncompressed body | holdout |
| AC-26 | A temp dir with `api-4000.json` holding the JSON list `[{"key": "GET /api/x", "companies": 4000, "median_ms": 450, "sql": 3, "bytes": 10, "class": "interactive", "budget_ms": 400, "status": 200}]` | `perf_budget.py report --dir <dir> --today 2026-12-27` | Exit 0; the table row of `GET /api/x` has `ms` `450`, `Budget` `400`, `Verdict` `over` | holdout |
| AC-27 | AC-26's dir | `report --dir <dir> --today 2026-12-28` | Exit 1 | holdout |
| AC-28 | AC-26's dir with `median_ms` 350 | `report --dir <dir> --today 2026-12-28` | Exit 0; that row's `Verdict` is `ok` | holdout |
| AC-29 | AC-26's dir with the row's `companies` 10000 and `median_ms` 9000 | `report --dir <dir> --today 2026-12-28` | Exit 0; that row's `Verdict` is `over` | holdout |
| AC-30 | Any file `time` writes | Read it | A JSON list of objects with exactly the keys `key` (string), `companies` (int), `median_ms` (number), `sql` (int), `bytes` (int), `class` (string), `budget_ms` (int: 400, 2000 or 5000 by class), `status` (int) | holdout |
| AC-31 | Any file `load` writes | Read it | A JSON object with exactly the keys `users`, `seconds`, `companies`, `requests`, `errors` (int) and `p50_ms`, `p95_ms`, `max_ms` (number) | holdout |
| AC-31b | AC-28's dir plus `load-4000.json` `{"users": 50, "seconds": 45, "companies": 4000, "requests": 3000, "errors": 0, "p50_ms": 300, "p95_ms": 9000, "max_ms": 12000}` | `report --dir <dir> --today 2026-12-28` | Exit 0; a heading `Load run` followed by a table whose row reads `50`, `45`, `4000`, `3000`, `0`, `300`, `9000`, `12000` in the columns of "What changes" 3 | holdout |
| AC-31c | AC-28's dir plus `frontend.json` `[{"key": "page /#/", "companies": 4000, "median_ms": 3000, "sql": 0, "bytes": 0, "class": "page", "budget_ms": 2000, "status": 200}]` | `report --dir <dir> --today 2026-12-28` | Exit 1; the row of `page /#/` has `Verdict` `over` | holdout |
| AC-31d | Nothing listens on `127.0.0.1:1` | `perf_budget.py load --url http://127.0.0.1:1 --users 2 --seconds 2 --companies 4000 --out <file>` | Exit 0; the file has `requests` > 0, `errors` equal to `requests`, and numbers in `p50_ms`, `p95_ms`, `max_ms` | holdout |
| AC-32 | AC-26's dir | `report --dir <dir> --today 2026-12-27` | The first line is `# Nightly performance report`; a line reads `Enforced from 2026-12-28 at 4,000 companies` | holdout |
| AC-32b | AC-26's dir | `report --dir <dir> --today 2026-12-28` | A line reads `Enforced since 2026-12-28 at 4,000 companies` | holdout |
| AC-33 | AC-26's dir plus `api-1000.json`, a JSON list of two rows `GET /api/a` (`median_ms` 10, budget 400) and `GET /api/b` (`median_ms` 500, budget 400), both `companies` 1000, other keys as in AC-26 | `report --dir <dir> --today 2026-12-27` | One table per company count, `1,000 companies` before `4,000 companies`, columns `Route`, `ms`, `Budget`, `Verdict`, `SQL`, `Bytes`, `Status`, in that order (`Verdict` `over` when `median_ms` > `budget_ms`, else `ok`); in the 1,000 table `GET /api/b` comes before `GET /api/a` (rows over budget first) | holdout |
| AC-34 | AC-26's dir, the checkout's budget file | `report --dir <dir>` | A heading `Grows with companies` followed by one line per `flat: false` entry of the budget file, each naming its key and `until` | holdout |
| AC-35 | A fresh database; `<dir>` does not exist yet | `PERF_SIZES="150 300" PERF_CALLS=1 bash scripts/perf_nightly.sh <dsn> <dir>` | Exit 0; `<dir>` holds `api-150.json`, `api-300.json` and `report.md`, and no `load-*.json` | holdout |
| AC-35b | The seed at 120 | `PERF_SIZES="100" PERF_CALLS=1 bash scripts/perf_nightly.sh <dsn> <dir>` | Exit 1; `<dir>/report.md` exists and its first line is `# Nightly performance report`; no `api-100.json` | holdout |
| AC-35c | A fresh database; `<dir>` already holds AC-26's `api-4000.json` | `PERF_SIZES="150" PERF_CALLS=1 PERF_TODAY=2026-12-28 bash scripts/perf_nightly.sh <dsn> <dir>` | Exit 1; `<dir>/report.md` has the `GET /api/x` row with `Verdict` `over` | holdout |
| AC-36 | A fresh database, a laptop or cloud container | `PERF_SIZES="4000" bash scripts/perf_nightly.sh <dsn> <dir>` | `<dir>` holds `api-4000.json`, `load-4000.json` (with `users` 50, `requests` > 0 and `errors` < `requests`) and `report.md`; afterwards nothing listens on port 8011 | evaluator |
| AC-37 | `.github/workflows/perf-nightly.yml` | Read it | `on:` has only `schedule` (`17 2 * * *`) and `workflow_dispatch`; the job has `if: github.ref == 'refs/heads/main'`, `timeout-minutes: 90`, service image `pgvector/pgvector:pg16`, `permissions` `contents: read` and `issues: write`; a step without `continue-on-error` runs exactly `bash scripts/perf_nightly.sh "$DSN" perf-report` from `backend/`; steps append `report.md` to `$GITHUB_STEP_SUMMARY`, upload artifact `perf-report` with `retention-days: 30`, create label `perf-nightly` if missing and update the issue titled `Nightly performance report`; those last steps have `if: always()` | unit |
| AC-37b | `perf_nightly.sh` with `PERF_SIZES` and `PERF_CALLS` unset, `perf_seed.py` and `perf_budget.py` replaced by stubs that log their arguments | Run it | The stubs log seeds and `time` runs for sizes `1000`, `4000`, `10000` in that order, each `time` with `--calls 20`; `perf-nightly.yml` sets neither variable | unit |
| AC-38 | The PR | `git diff --name-only origin/main...HEAD` | Only files under `backend/tests/perf/`, `backend/scripts/perf_seed.py`, `backend/scripts/perf_budget.py`, `backend/scripts/perf_nightly.sh`, `.github/workflows/perf-nightly.yml` and `docs/`; nothing under `backend/arp/` or `backend/migrations/` | unit |
| AC-39 | `main`'s tests | `pytest tests/test_review_list_query_count.py tests/test_company_list_query_count.py tests/test_stewardiq_client_overlay.py` | All pass, with no edits to those files | unit |

Must not change: the app (AC-38), the existing statement-count tests (AC-39), and the required CI jobs other than the
new tests inside the backend shards (AC-21, AC-37).

## For the other performance specs

This harness merges before `stewardship-speed` slice 1 (the one that makes `POST /api/semantic/query/facts` flat);
AC-13, AC-16 and AC-19 need that route to grow on `main` when they are written.

A spec that makes a growing route flat changes its budget entry in the same PR. The spec that makes
`POST /api/semantic/query/facts` flat lists this spec's AC-13, AC-16 and the facts clause of AC-19 as superseded and
gives AC-13 and AC-16 another growing key (or retires them if none is left), so the nightly holdout run stays green.
In that PR: `"flat": true`, `until` removed,
`max_sql` equal to its new count (a higher value fails with `under max`). Its acceptance row can
read: "`backend/tests/perf/budgets.json` entry `<key>` has `flat` `true` and `max_sql` X (its new count), and
`tests/perf/test_budgets.py` passes" (Checked by `unit`). A spec with its own nightly numbers adds a step to
`perf_nightly.sh` that writes `<out dir>/<name>.json` in AC-30's format; `report` picks it up (AC-31c).

## Slices and order

| Slice | Rows | Files | Depends on |
|-------|------|-------|------------|
| 1 harness | all | `backend/scripts/perf_seed.py`, `backend/scripts/perf_budget.py`, `backend/scripts/perf_nightly.sh`, `backend/tests/perf/`, `.github/workflows/perf-nightly.yml` | none |

The builder puts the budget file's `flat: false` list and the counts of the five slowest routes at 300 companies in
the PR body.
