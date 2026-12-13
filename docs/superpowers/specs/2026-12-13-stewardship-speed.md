# Stewardship speed: semantic facts without a query per company, a cheaper house build, faster worklist and triggers

Status: Approved. Self-approved 2026-12-13 by thread "Spezifiziere schnelleres Stewardship und Semantic Layer" under the owner's standing rule (spec approval after all spec-critic findings are resolved): three critic passes (16, 5, then 1 finding), the last finding fixed as the critic proposed. The owner chose "Ohne Migration" for slice 5 on its card.
Slug: `stewardship-speed`
Risk: `risk:normal` for every slice (no schema change, no response model change, no frontend change; read paths
change how they read and compute, not what they return)
Size: `M`, five slices, one PR each. Slices 2, 3 and 5 start from `main` at the same time; slice 4 starts once
slice 2 is merged (both change `arp/stewardship/universe.py` and `house.py`); slice 1 starts once spec `perf-harness`
is merged (its holdouts need `query/facts` to still grow on `main`). Each PR says `Spec: stewardship-speed`.
Basis: performance review of v2 main `6efe722` on 2026-12-13 (https://claude.ai/artifact/4qQf2uCaXxivXrzhZYfhVE,
scripts and raw numbers in the project files `perf-review-2026-12-13/`). The owner chose "Alle vier Specs jetzt" and
"SQL-Anzahl als PR-Gate" on its two cards the same day. The SQL-count gate itself is spec `perf-harness`; this spec
only adds its endpoints' budgets (see "Budgets for perf-harness").

## Summary

The review found that StewardIQ and the semantic layer slow down from about 4,000 companies on. Measured again for
this spec on main `0b06022` (with hot-paths #541 and #542), in a cloud container (4 vCPU), API in process (FastAPI
`TestClient`), Postgres 16 on localhost, warm median of 3 calls after one warm-up call, as `t_approver1`:

| Call | Demo pack (2,577 companies): time / SQL / bytes | 10k clone (10,000 companies): time / SQL / bytes |
|------|------------------------------------------------:|-------------------------------------------------:|
| `POST /api/semantic/query/facts` `{"field_ids": ["climate_carbon_intensity"]}` | 6,338 ms / 7,622 / 333 | 9,134 ms / 15,045 / 333 |
| `GET /api/stewardship/worklist` | 1,301 ms / 25 / 8,336,950 | 3,934 ms / 25 / 32,539,075 |
| `GET /api/stewardship/worklist/scopes` | 304 ms / 8 / 986 | 1,268 ms / 8 / 990 |
| `GET /api/stewardship/studio/monitoring/triggers` | 467 ms / 12 / 257,250 | 993 ms / 12 / 770,037 |
| `GET /api/stewardship/universe` | 83 ms / 1 / 301 | 293 ms / 1 / 301 |

The 10k clone is the demo pack database grown to 10,000 companies with the review's
`perf-review-2026-12-13/scripts/scale.py` (it clones companies with their securities, holdings and observations).

Where the time goes at 10,000 companies (same container, each function timed directly in its own run, so the
parts do not add up exactly to the call totals above):

| Part | Time | Cause |
|------|-----:|-------|
| `PostgresFactSource._all_keys` + `_datapoints` | ~9 s | one SQL per non-UUID observation key (UNIVERSE lookup), then `load_observations` per key and field |
| `universe.input_version` | 171 ms | `sum(hashtextextended(r::text, 0))` over every row of five tables, on every StewardIQ request |
| `universe.copy_build` | 126 ms | recursive copy of the whole kept universe on every request |
| `worklist.fund_holdings` | 1,286 ms | full read of portfolios, securities (twice), resolutions and the latest holdings, per request, for the worklist, its scopes and the selection |
| `Worklist.model_validate` on the route's dict | 763 ms | FastAPI validates the 32 MB dict against `response_model` before serializing it |
| `monitoring.evaluate` | 583 ms | every rule re-reads each field path (`_get_field`) and re-parses each cell (`_match_cell`, `_parse_literal`) per issuer |
| `PostgresPortfolioStore.latest_observations()` | 4,686 ms | `DISTINCT ON` sorts 667,387 rows with `payload::text` (external merge, 284 MB on disk), then 318,752 payloads are parsed; runs on every house rebuild |

Measured fixes (same data): `sum(hashint8(xmin::text::bigint))` per table instead of the row-text hash takes the
version query from 163 ms to 43 ms. Casting `payload` to text after `DISTINCT ON` instead of before takes the
observation read from about 2.6 s to 1.9 s (the parse, 1.5 s, stays). A raw `json.dumps` of the worklist dict gives
the same JSON as `Worklist.model_validate(...).model_dump_json()` on the demo pack.

## Decisions taken while writing

- **No pagination** of the worklist or any list (owner, 2026-12-13 10:19 Berlin, confirmed again on the hot-paths
  card). The worklist stays one response with every row.
- **The house-universe version check stays a check of the stored rows on every request** (owner, same card: no
  version counter kept by triggers). This spec only makes the check cheaper: it reads each row's `xmin` (the id of the
  transaction that wrote that row version) instead of hashing the row's text. Every committed `INSERT`, `UPDATE` or
  `DELETE` changes the count or a row's `xmin`, so the check still sees every change; `VACUUM FREEZE` or a restore
  can change `xmin` without a data change, which only costs one extra rebuild.
- **No cache of worklist rows.** The review suggested keeping rows per input state; the worklist also depends on
  engagements, triggers, selections, programmes, notes and policies, which the house version does not cover. This
  spec removes the per-request work that depends only on the house inputs (fund holdings, the copy, the version
  hash) and the second validation, and leaves row building per request.
- **Latest observations without a migration** (owner, card "Soll die Spec für den Neubau der neuesten Beobachtungen
  eine DB-Migration enthalten?", option "Ohne Migration", 2026-12-13 12:41 Berlin): only the query changes. A test
  index on `(company_id, field_id, (source = 'simulated'), id DESC)` gave 2.4 s → 1.7 s and the planner did not
  choose it on its own; a maintained "latest value" table would be DDL (`risk:high`).
- **Bodies stay identical.** Every endpoint named here returns the same JSON for the same data and user as the
  PR's base commit.

## What changes

### Slice 1: semantic facts in a fixed number of statements (`arp/domains/data_hub/semantic/facts.py`)

`PostgresFactSource.facts(...)` reads the PortfolioStore data points with a number of SQL statements that does not
depend on the number of companies or observation keys:

- `_all_keys` resolves every non-UUID observation key to its company with one query
  (`company_identifiers` with scheme `UNIVERSE`, `value IN` the upper-cased keys, `valid_to IS NULL`) instead of one
  query per key. A key that resolves to no company is left out, as today.
- `_datapoints` reads each requested field's observations for all keys in one call
  (`store.load_field_observations(keys, field_id)`, which exists) and picks per key with the same rule as
  `datapoint_mapping.resolve_field_value` (`_resolve`: highest-priority source that has an observation on or before
  `as_of`, then the latest of it). The output list, its order (companies sorted, keys sorted, fields in request
  order) and every `StoredFact` field stay as they are.

`query_facts`, `aggregate_holdings` and every other caller of `FactSource.facts` keep their results.

### Slice 2: the house build without the row-text hash and without the deep copy (`arp/stewardship/universe.py`, `arp/stewardship/house.py`, `arp/stewardship/sample.py`)

- `_VERSION_SQL` keeps `count(*)` per table and replaces `sum(hashtextextended(r::text, 0))` for the five tables in
  `_VERSION_TABLES` with `sum(hashint8(xmin::text::bigint))`. The `issuer_sectors` document hash and the
  `portfolio_observations` count and `max(id)` stay. Still one statement.
- `house_build()` hands out a copy in which the universe dict, its `issuers` list, each issuer dict and each issuer's
  `fields` dict are new objects; everything inside `fields` values, `holding` and the other keys is shared with the
  kept build. Before this slice, the builder checks every caller of `house_build()`, `house_universe()` and
  `load_sample()` (`grep -rn "house_build\|house_universe\|load_sample" backend/arp`) and makes any caller that changes
  something other than an issuer's top-level keys or its `fields` dict build a new object instead. `load_sample` keeps
  merging vote and alert fields into `issuer["fields"]` with `update`.
- The sample universe (`source: sample`) gets the same copy.

### Slice 3: monitoring rules compiled once per evaluation (`arp/stewardship/monitoring.py`)

`evaluate(graph, sample, records)` prepares the decision table once per call: the inputs' field paths split once,
each cell's operator, threshold or literal parsed once, each output literal parsed once. Each issuer's input fields
are read once per issuer, not once per rule. Triggers, their order and every key stay as they are.

Errors keep their timing and wording: a malformed cell raises `ValueError` with the same message as on `0b06022`
(`Invalid numeric threshold: '<abc'`, `Invalid rule literal: 'x y'`, ...) only when `0b06022` would raise it. On
`0b06022` a threshold cell (`<`, `<=`, `>`, `>=`) is parsed only for an int or float value (not a bool), a literal
input cell only for a non-null value, cells after the first non-matching cell of a rule are never reached, and an
output cell is parsed only when its rule matches. So preparing cells once means preparing them lazily (or keeping
the error and raising it at the point `0b06022` would). A rule set that `0b06022` evaluates without an error still
evaluates without an error. The structural errors of `_eval_table` (no `decisionTableNode`, inputs not a list, a rule
that is not an object) stay raised on the first issuer, as today: with no issuers, `evaluate` returns `[]` for any
graph (`PolicyStore` validates a saved rule set through `evaluate`). An input or output without `field` or `id`
raises `ValueError` `Malformed decisionTableNode entry: '<key>'` only where `0b06022` reaches it (an input when a
rule's cell chain gets to it, an output when its rule matches).

### Slice 4: fund holdings with the house build, the worklist served without a second validation (`arp/stewardship/universe.py`, `arp/stewardship/house.py`, `arp/stewardship/worklist.py`, `arp/api/routers/stewardship_worklist.py`)

- `HouseBuild` gets `funds: dict = field(default_factory=dict)` (a default, so the existing three-argument
  constructions in tests keep working). `house.py`'s `build()` fills it with `worklist.fund_holdings(store)` for the
  portfolio universe (`universe.py` cannot import `worklist`, which imports `universe`); the sample gets `{}`.
  `house_build()` shares `funds` with the kept build (no caller changes it). Its inputs (portfolios, securities,
  security resolutions, holdings) are all covered by `input_version`. `_funds(...)` and `_in_scope(...)` in the router
  read `funds` from the build instead of calling `fund_holdings` per request: `GET /worklist` from the build `_load`
  already has; `GET /worklist/scopes` calls `house_build()` once and takes both the issuers and `funds` from it;
  `_in_scope` calls `house_build()` for `funds` only for a non-house scope. Every other route keeps taking its
  issuers from `house_universe()` as today (tests patch `route.house_universe`), so a `house`-scope request still
  makes exactly one input check. `fund_holdings` reads `list_securities()` once, not twice.
- `GET /api/stewardship/worklist` returns its body without FastAPI validating the dict against `Worklist` first
  (for example a `JSONResponse` of the dict). The route keeps `response_model=Worklist`, so the OpenAPI document and
  the generated frontend types stay as they are. `GZipMiddleware` still compresses it.

### Slice 5: latest observations cast after the pick (`arp/storage/postgres_portfolio_records.py`)

`PostgresPortfolioStore.latest_observations(as_of, field_ids)` picks each pair's row with `DISTINCT ON` over
`payload` (jsonb) in a subquery and casts the picked payloads to text in the outer query, instead of casting every
row before the sort. The pick rule (real before simulated, then the last appended, limited to `as_of`), the
`field_ids` filter and the returned dict stay as they are. No index, no table, no migration.

## Budgets for perf-harness

Spec `perf-harness` (thread "Prüfe Performance von ARPv2") adds `backend/tests/perf/budgets.json`: keys
`"METHOD /path"` with the route template, entries `max_sql` (int), `flat` (count equal at 200 and 400 seeded
companies), `class` (nightly timing class), optional `params`, `body`, `spec`. It seeds its own synthetic data
(`backend/scripts/perf_seed.py`). Only `query/facts` grows with the number of companies today; the four
stewardship endpoints already use the same SQL count at 2,577 and 10,000 companies (their cost is CPU), so slices 2
to 4 do not edit `budgets.json`:

| Key | Today | After this spec | `body` | Suggested `class` |
|-----|-------|-----------------|--------|-------------------|
| `POST /api/semantic/query/facts` | known offender (`flat: false`, with `until`) | slice 1 sets `flat: true`, removes `until`, sets `max_sql` to exactly its new count | `{"field_ids": ["climate_scope1_tco2e"], "trust_floor": "include_simulated", "limit": 5000}` (the seed's observations are `simulated`) | `interactive` |
| `GET /api/stewardship/universe` | `flat: true`, `max_sql` = its count on the seed | unchanged | | `interactive` |
| `GET /api/stewardship/studio/monitoring/triggers` | `flat: true` | unchanged | | `page` |
| `GET /api/stewardship/worklist` | `flat: true` | unchanged | | `page` |
| `GET /api/stewardship/worklist/scopes` | `flat: true` | unchanged | | `page` (428 ms at 4,000 companies) |

perf-harness merges before slice 1. Once slice 1 makes `query/facts` flat, no route grows with the number of
companies any more, so slice 1 supersedes perf-harness rows AC-13, AC-16 and the `query/facts` clause of AC-19
(they need a growing route): its PR retires them, or points them at another growing key if one exists then.

## Non-goals

- Pagination of any endpoint, and any frontend change.
- A version counter, a trigger, an index, a table or any Alembic revision.
- A cache of worklist rows, or any change to `worklist.indicators`, `worklist.build` or the vote ledger read.
- Mandates, the house overlay, the review list and `/api/waiting` (spec `hot-paths`, merged).
- Evidence search and the frontend's polling (specs `evidence-speed` and `frontend-polling`).
- More than one uvicorn worker (needs spec `postgres-job-engine` first).

## Acceptance

**Setup of the `evaluator` rows.** Two databases, each empty with `create extension vector`:

- **Demo pack:** from `backend/`, `python scripts/demo_pack.py import <arp-demo-data checkout>/arpv2-demo-pack.tar.gz`
  (arp-demo-data `main`, after `python reassemble.py`).
- **10k clone:** a copy of the demo pack database (`createdb -T <demo db> <10k db>`), then
  `python3 backend/scripts/perf_scale.py postgresql://<user>:<pw>@localhost:5432/<10k db> 10000`;
  `select count(*) from companies` then gives 10,000. Slice 1 adds `backend/scripts/perf_scale.py`, a copy of
  `/mnt/project-files/perf-review-2026-12-13/scripts/scale.py` (project files, mounted in every project thread)
  changed only as far as `ruff check` needs (imports split, the lambda as a `def`, one statement per line); its SQL
  and its command line (`perf_scale.py DSN TARGET`) stay as they are; until slice 1 is merged, the other slices' builders and evaluators run that project-files copy.

Settings: `ARP_POSTGRES_DSN` naming the database; every folder setting in `backend/scripts/demo_pack.py`'s
`FOLDERS` (`ARP_RUNS_DIR`, `ARP_STEWARDSHIP_STREAMS_DIR`, `ARP_PORTFOLIOS_DIR`, ...) as absolute paths, set before
the import and the same for both processes and both databases, so the base worktree reads the imported folders too;
`ARP_AUTH_MODE=local`,
`ARP_USERS_FILE=<checkout>/config/users.e2e.json` (absolute path), `ARP_SANDBOX_SHARED_SECRET=<any value>`,
`ARP_NEO4J_URI=` (empty). Calls go in process through FastAPI `TestClient` on `arp.api.main:app` with
`Authorization: Bearer t_approver1`. "Warm median" is the median of 10 calls after one warm-up call. "Body" is the
uncompressed response body parsed as JSON; "equal" means equal after parsing. **Base** is the PR's base commit,
`git merge-base origin/main HEAD` (so a slice built after another is compared with `main` including that slice);
the `0b06022` figures in the rows are the Summary's reference values, not the threshold's base. Every comparison
with the base runs both commits against the same database in the same session: two processes, one per worktree,
alternating one call each until both have their timed calls. "SQL statements per call" counts SQLAlchemy `before_cursor_execute` events
on `Engine` during one call after the warm-up call. **Body F1** is `{"field_ids": ["climate_carbon_intensity"]}`.

**Setup of the `holdout` rows.** The app of `backend/scripts/e2e_stack.sh up`, called over HTTP as `t_approver1`
unless a row says otherwise. No API creates companies, identifiers, securities, holdings or portfolio observations,
so the test-writer inserts Postgres rows directly:

- Ids named in the rows (`A`, `B`, `K`, `P1`, field `F`) are placeholders; every test run uses fresh ids, since the
  database is shared and rows run twice. Company ids are UUIDs in `companies`. `K` is all lower-case
  (e.g. `k_<fresh hex>`).
- `F` is `climate_carbon_intensity` (a stored field the semantic catalog knows).
- A PortfolioStore observation is a `portfolio_observations` row: `company_id` (text: a company UUID, or a legacy key
  such as `K`), `field_id`, `observed_at` (ISO text), `source`, and `payload` = the `DataPointObservation` JSON with
  the same `company_id`, `field_id`, `source`, `observed_at`, plus `field_name`, `value` and `unit`.
- A legacy key `K` names company `B` through a `company_identifiers` row (`company_id` B, scheme `UNIVERSE`,
  `value` = `K` upper-cased, `valid_to` NULL); the observation's `company_id` is `K` as written (lower-case).
- `internal_api` observations have trust tier `provider`, inside the default floor `accepted`; `simulated` ones are
  outside it.
- Each query-facts row sends `"limit": 5000` and asserts only on rows whose `company_id` is a fixture company; other
  data may exist.
- Each row puts back what it changed (rows it inserted, deleted or updated) when it ends, so rows run in any order.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | One `PostgresFactSource` over a `PostgresPortfolioStore` on a fresh database whose `portfolio_observations` hold field `F` for 5 companies, 3 keyed by company UUID and 2 by a lower-case legacy key with a `UNIVERSE` identifier; "count" = `before_cursor_execute` events on `Engine` during one call made after a warm-up call | `facts(None, ["F"], period_end=None, as_of=None, include_citations=False, limit=5000)` counted; then 5 more companies are added the same way (3 UUID, 2 legacy) and the call is counted again | The two counts are equal and greater than 0 | unit |
| AC-2 | The store and counting of AC-1 | `facts(<every company UUID of the fixture>, ["F"], period_end=None, as_of=None, include_citations=False, limit=5000)` counted with 5 companies, then with 10 | The two counts are equal and greater than 0 | unit |
| AC-3 | Company `A` with `F` observations keyed by `A`'s UUID: value 10.0 `internal_api` observed 2026-01-01; company `B` with an `F` observation keyed by legacy key `K`: value 20.0 `internal_api` observed 2026-01-01 | `POST /api/semantic/query/facts` `{"field_ids": ["F"], "limit": 5000}` | Among rows with `company_id` `A` or `B`: exactly 2 rows, `A` with `value` 10.0 and `B` with `value` 20.0, each with `tier` `provider` and `source` `datapoint:internal_api` | holdout |
| AC-4 | Company `A` with two `F` observations keyed by its UUID: 10.0 `internal_api` observed 2026-01-01 and 99.0 `simulated` observed 2026-06-01 | `POST /api/semantic/query/facts` `{"field_ids": ["F"], "company_ids": ["<A>"], "trust_floor": "include_simulated", "limit": 5000}` | Exactly 1 row, with `value` 10.0 and `tier` `provider` (a real source wins over a newer simulated one) | holdout |
| AC-5 | Company `A` with two `F` observations keyed by its UUID, both `internal_api`: 10.0 observed 2026-01-01 and 11.0 observed 2026-06-01 | `POST /api/semantic/query/facts` `{"field_ids": ["F"], "company_ids": ["<A>"], "as_of": "2026-03-01", "limit": 5000}` | Exactly 1 row, with `value` 10.0 | holdout |
| AC-6 | `B` and `K` of AC-3; a typed id `UNIVERSE:<fresh key with no identifier row>` | `POST /api/semantic/query/facts` `{"field_ids": ["F"], "company_ids": ["UNIVERSE:<K>", "UNIVERSE:<fresh key>"], "limit": 5000}` | `rows` is exactly one row, `B` with `value` 20.0; `provenance.unmapped_keys` is `["UNIVERSE:<fresh key>"]`; `provenance.missing_count` is 1 | holdout |
| AC-7 | The demo pack | `POST /api/semantic/query/facts` with body F1 | At most 20 SQL statements per call (7,622 on `0b06022`) | evaluator |
| AC-8 | The demo pack and the 10k clone | `POST /api/semantic/query/facts` with body F1, with `{"field_ids": ["climate_carbon_intensity"], "trust_floor": "include_simulated", "limit": 5000}`, and with `{"field_ids": ["climate_carbon_intensity"], "company_ids": <the first 50 `id`s of `select id from companies order by id`>, "trust_floor": "include_simulated"}` | Each body equal to the base's for the same call and database | evaluator |
| AC-9 | The 10k clone | `POST /api/semantic/query/facts` with body F1 | Warm median at most 0.15 times the base's (9,134 ms on `0b06022` in the Summary's container) | evaluator |
| AC-10 | A store with portfolio holdings (as in `tests/test_house_universe_cache.py`'s store S), `house_universe()` called once | Each of these, in turn, through SQL in another connection: `UPDATE holdings SET market_value_eur = market_value_eur + 1` on one row; `DELETE` one `holdings` row; `UPDATE securities SET name = name \|\| 'x'` on one row; `UPDATE legacy_companies SET name = name \|\| 'x'` on one row; `INSERT` one `security_resolutions` row for a fresh `security_id` (the table has no foreign key); `UPDATE portfolios SET name = name \|\| 'x'` on one row | After each, `universe.input_version(settings)` differs from its value before that statement | unit |
| AC-11 | As AC-10, no write | `universe.input_version(settings)` twice | Both values are equal | unit |
| AC-12 | Store S of AC-10 | `house_universe()`; add key `probe` to the result's `issuers[0]["fields"]`, append `{}` to its `issuers` list and set its key `note` to `"x"`; then `house_universe()` again | The second result has no `probe` in `issuers[0]["fields"]`, the same number of issuers as the first had before the append, and the `note` the first had before the change | unit |
| AC-13 | Store S of AC-10 | `load_sample(alerts=[<one open alert for issuer X that sets alert fields on X>])`, then `load_sample(alerts=[])` | The second result's `issuers` entry for X has none of the alert field keys the first result added | unit |
| AC-14 | Showcase data of spec `stewardship-house-universe-cache` (its Acceptance "Words used below"); `GET /api/stewardship/worklist?scope=house` called once; one held company X such that every portfolio holding X at its latest snapshot also holds another company there | Another process runs SQL `DELETE` of every `holdings` row of X's securities in each portfolio's latest snapshot; then the same GET | No row has `issuer_id` X | holdout |
| AC-15 | Showcase data as AC-14; `GET /api/stewardship/worklist?scope=house` called once; a portfolio P that holds a company Y at its latest snapshot | Another process runs SQL `UPDATE portfolios SET name = 'Renamed Fund <fresh id>' WHERE portfolio_id = '<P>'`; then the same GET | Y's row has a `held_in` entry with `portfolio_id` P and `name` `Renamed Fund <fresh id>` | holdout |
| AC-16 | Showcase data as AC-14; `GET /api/stewardship/worklist/scopes` called once; portfolio P of AC-15 | Another process runs the same `UPDATE` as AC-15; then the same GET | The scope with `key` `portfolio:<P>` has `label` `Renamed Fund <fresh id>` | holdout |
| AC-17 | The demo pack | `GET /api/stewardship/universe`, `GET /api/stewardship/worklist`, `GET /api/stewardship/worklist?scope=portfolio:portfolio_dax`, `GET /api/stewardship/worklist/scopes`, `GET /api/stewardship/selection`, `GET /api/stewardship/selection?scope=portfolio:portfolio_dax`, `GET /api/stewardship/studio/monitoring/triggers` | Each body equal to the base's, except `as_of` of the worklist when the two calls fall on different days | evaluator |
| AC-18 | The 10k clone | The calls of AC-17 | Each body equal to the base's, as in AC-17 | evaluator |
| AC-19 | The 10k clone | `GET /api/stewardship/universe` | Warm median at most 0.5 times the base's (293 ms on `0b06022`) | evaluator |
| AC-20 | The 10k clone | `universe.input_version(get_settings())` called directly in the process, 10 times after one call | Median at most 0.4 times the base's (171 ms on `0b06022`) | evaluator |
| AC-21 | A monitoring graph whose decision table has one input `issuer.portfolio.F` and one rule with that cell `<abc`; a sample with 2 issuers whose `fields` lack `portfolio.F` | `monitoring.evaluate(graph, sample, [])` | Returns `[]` without an error | unit |
| AC-22 | The graph of AC-21; a sample with 1 issuer whose `fields` has `portfolio.F` = 5.0 | `monitoring.evaluate(graph, sample, [])` | Raises `ValueError` with message `Invalid numeric threshold: '<abc'` | unit |
| AC-23 | A graph whose decision table has one input `issuer.flag` and one rule with that cell `x y`; a sample with 1 issuer whose `fields` has `flag` = `"a"` | `monitoring.evaluate(graph, sample, [])` | Raises `ValueError` with message `Invalid rule literal: 'x y'` | unit |
| AC-24 | The bundled `house_monitoring_policy.graph.json`; the universe of store S of AC-10 with each issuer's `fields` extended so that every rule except `position_jump` fires for at least one issuer (the builder picks the values); `position_jump` fires for C1 (store S's `change_pct` 100.0) | `monitoring.evaluate(graph, sample, records)` with one open engagement matching one trigger's issuer and theme | The list equals the list the base's `evaluate` returns for the same inputs (recorded as a fixture before the change) | unit |
| AC-25 | The 10k clone | `GET /api/stewardship/studio/monitoring/triggers` | Warm median at most 0.7 times the base's (993 ms on `0b06022`) | evaluator |
| AC-26 | The 10k clone | `GET /api/stewardship/worklist` | Warm median at most 0.6 times the base's (3,934 ms on `0b06022`) | evaluator |
| AC-27 | The 10k clone | `GET /api/stewardship/worklist/scopes` | Warm median at most 0.35 times the base's (1,268 ms on `0b06022`) | evaluator |
| AC-28 | The demo pack | `GET /api/stewardship/worklist` with header `Accept-Encoding: gzip` | Response header `Content-Encoding` is `gzip`, `Content-Type` is `application/json`, and the decompressed body equals the uncompressed body of the same call without that header | evaluator |
| AC-29 | The demo pack | `GET /api/stewardship/worklist`, `GET /api/stewardship/worklist/scopes`, `GET /api/stewardship/studio/monitoring/triggers`, `GET /api/stewardship/universe` | Each endpoint's SQL statements per call are at most the base's (25, 8, 12 and 1 on `0b06022`) | evaluator |
| AC-30 | Store S of AC-10 | `GET /api/stewardship/worklist` through `TestClient` | `Worklist.model_validate(<the body>)` succeeds and its `model_dump(mode="json")` equals the body | unit |
| AC-31 | A `PostgresPortfolioStore` on a fresh database with these observations appended in this order, all observed 2026-01-01 unless stated: (C1, f1) `internal_api` value 1 (a); (C1, f1) `simulated` value 2 (b); (C1, f2) `internal_api` value 3 (c); (C1, f2) `internal_api` value 4 (d); (C2, f1) `internal_api` value 5 observed 2026-09-01 (e) | `latest_observations()`, `latest_observations("2026-08-01")` and `latest_observations(None, ["f2"])` | The first returns exactly {(C1, f1): a, (C1, f2): d, (C2, f1): e}; the second exactly {(C1, f1): a, (C1, f2): d}; the third exactly {(C1, f2): d} | unit |
| AC-32 | The demo pack and the 10k clone | `PostgresPortfolioStore.latest_observations()` (the app's store, no `as_of`) | The returned dict equals the base's | evaluator |
| AC-33 | The 10k clone | `PostgresPortfolioStore.latest_observations()`, 5 calls after one call | Median at most 0.9 times the base's (4,686 ms on `0b06022`) | evaluator |
| AC-34 | `main`'s tests | `python3 -m pytest tests/test_house_universe_cache.py tests/test_semantic_query.py tests/test_stewardship_universe.py tests/test_stewardship_workbench.py tests/test_portfolio_to_stewardship.py tests/test_monthly_run.py tests/test_stewardship_monitoring.py tests/test_stewardship_worklist.py tests/test_workbench_review_fixes.py tests/test_stewardship_vote_ledger_feed.py tests/test_portfolio_records_pg.py` | All pass, with no edits to those files | unit |
| AC-35 | The PR head | `cd backend && python scripts/export_openapi.py`, then `cd frontend && npm run gen:api` | `git status` shows no change (response models unchanged) | unit |
| AC-36 | The PR | `git diff --name-only origin/main...HEAD` | No file under `backend/migrations/versions/`, and neither `backend/arp/db/models.py` nor `backend/arp/db/postgres_models.py` | unit |
| AC-37 | `backend/tests/perf/budgets.json` on `main` (perf-harness merged) | Slice 1's PR | The entry `POST /api/semantic/query/facts` has `"flat": true`, no `until`, `"spec": "stewardship-speed"` and `max_sql` equal to the count `pytest tests/perf` measures for it on the PR head | unit |
| AC-37b | As AC-37 | `cd backend && python3 -m pytest tests/perf` on slice 1's PR head | Exit code 0 | unit |
| AC-38 | The graph of AC-21; a sample with 1 issuer whose `fields` has `portfolio.F` = `"n/a"` | `monitoring.evaluate(graph, sample, [])` | Returns `[]` without an error | unit |
| AC-39 | A graph with one input `issuer.portfolio.F` and one rule whose input cell is `> 100` and whose output `rule` cell is `x y` | `monitoring.evaluate(graph, sample, [])` with 1 issuer whose `portfolio.F` is 5.0, then with 1 issuer whose `portfolio.F` is 500.0 | The first returns `[]`; the second raises `ValueError` with message `Invalid rule literal: 'x y'` | unit |
| AC-40 | The graph `{"nodes": ["bad"]}` | `monitoring.evaluate(graph, {"issuers": []}, [])` | Returns `[]` without an error | unit |
| AC-41 | The graph `{"nodes": ["bad"]}`; a sample with 1 issuer | `monitoring.evaluate(graph, sample, [])` | Raises `ValueError` with message `Monitoring graph has no decisionTableNode` | unit |
| AC-42 | A graph whose decision table has inputs `[{"id": "a", "field": "issuer.x"}, {"id": "b"}]` and one rule `{"a": "> 5"}` | `monitoring.evaluate(graph, sample, [])` with 1 issuer whose `fields` has `x` = 1, then with 1 issuer whose `x` = 10 | The first returns `[]`; the second raises `ValueError` with message `Malformed decisionTableNode entry: 'field'` | unit |

Must not change: the bodies of every endpoint named above for the same data and user (AC-3 to AC-6, AC-8, AC-14 to
AC-18); the house-universe rebuild on every input change and the caller isolation of spec
`stewardship-house-universe-cache` (AC-10 to AC-13, AC-34); monitoring errors and their timing (AC-21 to AC-23, AC-38 to AC-42); the response models
and `frontend/src/api/schema.gen.ts` (AC-35); no schema change (AC-36).

## Slices and order

| Slice | Rows | Files | Depends on |
|-------|------|-------|------------|
| 1 semantic facts | AC-1 to AC-9, AC-34 to AC-37b | `arp/domains/data_hub/semantic/facts.py`, new `backend/scripts/perf_scale.py`, `backend/tests/perf/budgets.json` | spec `perf-harness` merged |
| 2 house build | AC-10 to AC-14, AC-17 (all calls), AC-18 (all calls), AC-19, AC-20, AC-29 (universe), AC-34 to AC-36 | `arp/stewardship/universe.py`, `house.py`, `sample.py`, callers found by the audit | none |
| 3 monitoring | AC-17 (triggers), AC-18 (same), AC-21 to AC-25, AC-29 (triggers), AC-34 to AC-36, AC-38 to AC-42 | `arp/stewardship/monitoring.py` | none |
| 4 worklist | AC-15 to AC-18 (worklist, scopes, both selections), AC-26 to AC-30, AC-34 to AC-36 | `arp/stewardship/universe.py`, `house.py`, `worklist.py`, `arp/api/routers/stewardship_worklist.py` | slice 2 merged |
| 5 latest observations | AC-31 to AC-33, AC-34 to AC-36 | `arp/storage/postgres_portfolio_records.py` | none |

Each builder measures its evaluator rows on both databases before and after and puts both tables in the PR body.
`openwiki/` needs no update: no behaviour a user sees changes.
