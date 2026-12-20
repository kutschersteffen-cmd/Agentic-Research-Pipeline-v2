# Theme products: slim index construction in Theme Lab with point-in-time backtest, methodology, export

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic rounds 1-4, ready for approval)
Slug: `theme-products`
Risk: slices 1–2 `risk:normal`, slice 3 `risk:high` (stored products, Alembic), slice 4 `risk:normal`
Size: `L`, four slices, one PR each, in order 1 → 2 → 3 → 4. PRs say `Spec: theme-products` and list `Rows: AC-…`.
Depends on: `docs/superpowers/specs/2026-12-19-wave1-foundation.md` slice 3 (`known_at` on the publish read) must be
merged before slice 2 of this spec starts.
Plan: stream 4 of https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j. Owner card 2026-12-19 23:31: rebuild slim in
Theme Lab, do not port the v1 Index Builder.

## Summary

For portfolio managers and the product team: turn a Theme Lab theme (its graph and its company exposure verdicts) into
an investable basket with screens, selection, weighting and capping, rebalanced quarterly, backtested without
look-ahead, documented by a generated methodology page and exported as CSV for the PM or an index provider.

## Basis

- Grammar, kept unchanged: `backend/arp/schemas/index.py` — `ConstructionSpec` (`screens`, `selection`,
  `base_weighting`, `tilts`, `constraints`, `calendar`, `rounding`), `IndexCandidate` (`company_id`, `name`, `sector`,
  `country`, `currency`, `price`, `fx_rate`, `shares_outstanding`, `free_float_factor`, `metrics`, `flags`,
  `categories`), `MetricThresholdScreen` (`field`, `min_value`, `max_value`, inclusive), `TopN` (`score_field`, `n`),
  `BaseWeighting.scheme` in `free_float_mcap | equal | metric | inverse_metric`, `ConstraintSet` (`single_name_cap`
  default `None`, `group_caps: list[GroupCap]`, `max_iterations` default 200), `GroupCap` (`dimension`, `max_weight`).
- Draft specs from methodology text: `backend/arp/research/stock_inference/index_rules.py` (unchanged).
- Theme exposure: table `company_theme_exposures` (`backend/arp/db/postgres_models.py::CompanyThemeExposureModel`:
  `run_id`, `company_id`, `taxonomy_id`, `node_id`, `verdict` in `include|exclude|uncertain`, `exposure_estimate` in
  `pure_play|significant|minor|none`, `share` 0..1), read by `backend/arp/db/theme_exposure_read.py`. Specs
  `2026-11-26-theme-company-exposure.md`, `2026-12-03-theme-catalog.md`, `2026-12-12-theme-exposure-index.md`.
- Market data: holdings (`backend/arp/schemas/portfolio.py::Holding`, `kind` `index` or `portfolio`) carry `price`,
  `shares`, `free_float`, `currency`, `fx_rate_to_eur` per `as_of_date`. The demo pack has only `portfolio`-kind
  holdings (seven files, simulated month ends 2026-06 to 2026-11 by `backend/arp/showcase/load.py::_history`, which
  keeps each price unchanged). ISINs: `company_identifiers` scheme `ISIN`.
- Exposure runs are dated by `runs.created_at`; `backend/arp/db/theme_exposure_read.py` reads the newest `completed` or
  `partially_completed` run per taxonomy.
- `CalendarSpec` (`review_frequency` default `quarterly`, `selection_lag_days` default 5, `base_level` default 100).
  `stated_index_rules` (`index_rules.py`) has no tests in `backend/tests`.
- Theme Lab: `frontend/src/pages/ThemeLab.tsx` (`#/rdLab`, tab list `THEME_LAB_TABS`). Demo pack theme
  "Electrification value chain" (`theme_key` `grid_electrification`, `demo-data/prep/build_demo_db.py`).
- v1 engine `Agentic-Research-Pipeline/backend/arp/index/` (3,103 LOC): screens, selection, weighting, capping and calc
  (≈ 950 LOC) are rewritten here; optimizer, risk model and trajectory are not.

## Decisions taken (defaults)

1. **Engine** in `backend/arp/domains/rd_lab/construction/` (no new top-level package): pure
   `build(spec: ConstructionSpec, universe: list[IndexCandidate], as_of: date) -> Basket`. `Basket` is a Pydantic model
   with `as_of: date`, `weights: dict[str, float]` (company_id → weight, rounded to 4 dp, sum exactly 1.0000: the
   rounding residual goes to the largest weight), `excluded: dict[str, str]` (company_id → rule label or rule type that
   removed it). `build()` itself raises `ValueError("not supported in theme products: review_frequency")` when
   `spec.calendar.review_frequency` is not `quarterly`, so preview (slice 1) and backtest refuse it alike. Supported: the three screens, `SelectAll`, `TopN`, the four base weighting schemes, `single_name_cap`,
   `group_caps`. Tilts, `BestInClassCoverage`, `AbsoluteThreshold`, the solver and the trajectory are refused with
   `ValueError("not supported in theme products: <type>")`.
2. **Universe as known at a date `d`.** Companies with `verdict = include` in the newest `completed` or
   `partially_completed` run of the product's theme taxonomy whose `runs.created_at` date is `<= d` (later runs are not
   known yet). Theme score: `metrics["theme_score"]` = the maximum `share` over the company's included nodes in that
   run; where `share` is null, `pure_play` 1.0, `significant` 0.6, `minor` 0.2. Screen metrics other than
   `theme_score` (e.g. `thermal_coal_revenue_pct`) come from the publish read with `field_id` = the metric name and
   `known_at = d` (wave1-foundation decision 7). Market fields: a holding is matched to a company by its `isin` in
   `company_identifiers`; the newest holding with `as_of_date <= d` and a `price` is used, an `index`-kind row before a
   `portfolio`-kind row on the same date (`price`, `shares` → `shares_outstanding`, `free_float` →
   `free_float_factor` default 1.0, `fx_rate_to_eur` → `fx_rate`). Under `free_float_mcap` a company without such a
   holding or without `shares` is dropped with `excluded` reason `no market data`; under `equal`, `metric` and
   `inverse_metric` it is kept with price 1, shares 1, fx 1.
3. **Capping.** Issuer = `company_id`; cap = `spec.constraints.single_name_cap`. Before iterating, the caps are checked: with
   `c` = `single_name_cap` (1 when `None`), it is infeasible when `n × c < 1`, or when for any `GroupCap` the sum over
   that dimension's groups of `min(max_weight, n_g × c)` is `< 1` (`n_g` = names in group `g`; every group of the
   dimension is capped). Infeasible raises `ValueError("capping did not converge")` without iterating.
   Otherwise iterate: clip to the cap, redistribute the excess pro rata to uncapped names, then the same for each
   `GroupCap` (excess to names outside the group, pro rata), until no cap is breached, at most
   `min(spec.constraints.max_iterations, 50)` rounds, else the same error. Schema defaults stay as they are; the
   Product screen pre-fills `single_name_cap` 0.10 for a new product.
4. **Rebalancing** on the third Friday of March, June, September, December; no holiday calendar. Only
   `calendar.review_frequency = "quarterly"` is supported; any other raises
   `ValueError("not supported in theme products: review_frequency")`. `selection_lag_days` is ignored: the basket of a
   rebalance date is built from the inputs as known at that date.
5. **Backtest** runs inside the request (no job, no status column), limited to 10 years and 500 universe companies,
   else `400` with detail `backtest too large: <years> years, <n> companies (max 10, 500)`, where
   `years = end.year - start.year + 1` (calendar years touched) and `n` = companies in the universe at `end`. Each
   rebalance date's basket is built with decision 2 at that date. Response: `rebalance_dates` (ascending), `baskets`
   (date → `Basket`), `levels` (list of `{date, level}`).
   **Level series (price return, EUR, no dividends):** dates are the rebalance dates plus every month end (last calendar
   day) between the first rebalance date and `end`. Level on the first rebalance date = `calendar.base_level`. At each
   rebalance date `t`, `units_i = weight_i × level_t / p_i(t)`, with `p_i(d)` = price × fx of the company's holding
   used by decision 2 at date `d` (1 for kept companies without one). On any later date `d` up to the next rebalance,
   `level_d = Σ units_i × p_i(d)`; on the next rebalance date the level is computed with the old units, then new units
   are set. Levels are rounded to `rounding.level_decimals` only in the response.
6. **Stored products.** Table `theme_products` (`product_id` text pk, `name`, `taxonomy_id`, `spec` JSONB,
   `created_by`, `created_at`, `updated_at`); editing overwrites `spec` and `updated_at` (no versions in this spec).
   Backtest results are not stored. `PUT` replaces `name` and `spec`, keeps `created_at`. Routes: `GET /api/theme-products`, `POST /api/theme-products`,
   `GET /api/theme-products/{id}`, `PUT /api/theme-products/{id}`, `POST /api/theme-products/{id}/backtest`
   (`{"start","end"}`), `POST /api/theme-products/preview` (body `{spec, universe, as_of}` → `Basket`, no storage; an engine `ValueError` answers `422` with its message as detail),
   `GET /api/theme-products/{id}/export.csv?date=`, `GET /api/theme-products/{id}/methodology.html`.
7. **Methodology** is HTML generated from the stored spec with seven `<h2>` sections in this order: Universe, Screens,
   Selection, Weighting, Capping, Rebalancing, Data sources. Values come from the spec (e.g. the cap as `10 %`).
8. **Export CSV** columns `date,isin,name,weight,theme_score`, one row per constituent of the basket on `date`,
   recomputed point-in-time with decision 2 at `date` (nothing stored is read). `date` must be a quarterly rebalance
   date `<=` today; without `date` the latest rebalance date `<=` today is used;
   `isin` = lowest current `ISIN` in `company_identifiers`, empty when none; weight and score with 4 dp. Bad, future or
   non-rebalance `date` → `400` with detail `bad date: <value>`. Download file name `<product name>-<date>.csv`.
9. **UI.** A new tab "Products" in `THEME_LAB_TABS` at `#/rdLab/products`: product list, "New product" (pick theme,
   name, weighting default `equal`, cap default 10), "Run backtest" (chart of `levels` with a marker on each rebalance date + holdings table of the latest
   basket), "Export CSV", "Methodology". "Run backtest" uses the window of the four quarterly rebalance dates ending at
   the latest rebalance date `<=` today (start = the day after the fifth-latest one). No edit button in this spec
   (editing is API only). When a rebalance date has an empty universe or its capping cannot be met, the backtest
   answers `422` with the engine's detail prefixed by the date (`2026-03-20: no candidates` or
   `2026-03-20: capping did not converge`); the tab shows that detail in an error line above the chart and draws no
   chart or holdings table. An empty universe raises `ValueError("no candidates")` before capping.

## Test setup

Preview rows (AC-1 to AC-5, AC-14, AC-15) send their candidates in the request body; nothing is seeded. All other
`holdout` rows seed the e2e database through `ARP_POSTGRES_DSN` before the call, with the repo's own writers: ORM
inserts for `companies`, `company_identifiers`, `runs` (fixed `created_at`, status `completed`),
`theme_graph_nodes` and `company_theme_exposures`; `PostgresPortfolioStore.save_snapshot` for holdings; products via
`POST /api/theme-products`. The demo pack has no company exposure run for "Electrification value chain" (only
`tax_electrolyser_makers` has `company_theme_exposures`), so the journey rows (AC-10, AC-10b, AC-10c, AC-23, AC-23b) first seed, on that theme's taxonomy, one `runs` row (status `completed`, `created_at` 2025-01-02) with 12
`include` exposures for 12 seeded companies, each with a `portfolio`-kind holding (price and shares) dated 2025-01-02.
Fixtures use fixed dates, so no row depends on the clock except where a row says "today".

## Slices

1. Engine and `POST /api/theme-products/preview` (decisions 1–3). 2. Backtest with `known_at` (decisions 4–5).
3. Stored products, routes and the Products tab (decisions 6, 9). 4. Methodology and export (decisions 7–8).

## Non-goals

Optimizer, risk models, tilts, decarbonisation trajectory, holiday calendars, index calculation agent services,
licensing third-party index names, product versioning.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | 4 `IndexCandidate`s A–D, `base_weighting.scheme="equal"`, `single_name_cap=None` | `POST /api/theme-products/preview` | `weights == {"A":0.25,"B":0.25,"C":0.25,"D":0.25}` | holdout |
| AC-2 | 4 candidates whose float mcap (price × shares × free float × fx) is 40/30/20/10, `scheme="free_float_mcap"`, `single_name_cap=0.30` | preview | weights A 0.3000, B 0.3000, C 0.2667, D 0.1333 | holdout |
| AC-3 | 2 candidates, `single_name_cap=0.30` | preview | `422`, detail `capping did not converge` | holdout |
| AC-4 | 3 candidates A, B, C with `metrics["theme_score"]` 0.9/0.5/0.7, `TopN(score_field="theme_score", n=2)` | preview | `weights` keys are exactly A and C | holdout |
| AC-5 | candidates with `metrics["thermal_coal_revenue_pct"]` 4.0, 5.0, 6.0; `MetricThresholdScreen(field="thermal_coal_revenue_pct", max_value=5.0)` | preview | the 4.0 and 5.0 candidates are in `weights`; the 6.0 one is in `excluded` | holdout |
| AC-6 | product with `TopN(n=2)`, `scheme="equal"`; run R1 (`created_at` 2026-01-10) gives shares A 0.9, B 0.8, C 0.4; run R2 (`created_at` 2026-04-15) gives A 0.9, B 0.8, C 0.95 | `POST …/backtest {"start":"2026-03-01","end":"2026-06-30"}` | basket on 2026-03-20 has keys {A, B}; basket on 2026-06-19 contains C | holdout |
| AC-7 | a stored product | `POST …/backtest {"start":"2025-01-01","end":"2025-12-31"}` | `rebalance_dates == ["2025-03-21","2025-06-20","2025-09-19","2025-12-19"]` | holdout |
| AC-8 | a stored product on a seeded theme | `GET …/export.csv?date=2025-12-19` | `200`; first line exactly `date,isin,name,weight,theme_score` | holdout |
| AC-9 | a stored product | `GET …/methodology.html` | `200`, `Content-Type` starts with `text/html`; seven `<h2>` in order Universe, Screens, Selection, Weighting, Capping, Rebalancing, Data sources | holdout |
| AC-10 | demo pack plus the Test setup journey seed, `#/rdLab/products` | click "New product", pick theme "Electrification value chain", name "Grid test", keep weighting `equal` and cap 10, save, click "Run backtest" | the chart marks exactly 4 rebalance dates (one marker each; month-end points are not markers) | holdout |
| AC-10b | same steps as AC-10 | after "Run backtest" | no weight in the holdings table is above 10.00 % | holdout |
| AC-10c | same steps as AC-10 | reload the page | "Grid test" is in the product list | holdout |
| AC-11 | must not change | `python3 .github/scripts/arch_guard.py --strict` | 0 violations; no new top-level package under `backend/arp/` | unit |
| AC-12 | same data as AC-8 | sum the `weight` column | exactly `1.0000` | holdout |
| AC-13 | a stored product | `GET …/export.csv?date=2025-12-18` | `400`, detail `bad date: 2025-12-18` | holdout |
| AC-14 | 5 equal-weight candidates in input order X1, X2 (sector X), Y, Z, W (one sector each); `single_name_cap=None`; `GroupCap(dimension="sector", max_weight=0.30)` | preview | X1 0.1500, X2 0.1500, Y 0.2334 (rounding residual to the largest, ties to the first in input order), Z 0.2333, W 0.2333 | holdout |
| AC-15 | spec with a `MetricTilt` | preview | `422`, detail `not supported in theme products: metric_tilt` | holdout |
| AC-16 | demo theme run with 5 `include` and 2 `exclude` verdicts (fixture) | `POST …/backtest` for a product on that theme | each basket's `weights` and `excluded` together hold exactly the 5 included company_ids | holdout |
| AC-17 | a seeded company on the theme with no holding of any kind (or none with `price` and `shares`) on or before the rebalance date, `scheme="free_float_mcap"` | backtest | it is in `excluded` with reason `no market data` | holdout |
| AC-18 | product with `single_name_cap=0.10` | `GET …/methodology.html` | the Capping section contains `10 %` | holdout |
| AC-19 | backtest `{"start":"2010-01-01","end":"2025-12-31"}` | the call | `400`, detail starts `backtest too large: 16 years` | holdout |
| AC-20 | must not change | `ConstructionSpec()` | `constraints.max_iterations == 200`, `constraints.single_name_cap is None` | unit |
| AC-21 | must not change | `git diff origin/main -- backend/arp/research/stock_inference/index_rules.py` in each slice PR | empty | unit |
| AC-22 | must not change: demo pack | open each existing `THEME_LAB_TABS` entry | each loads with the same content as before the change | evaluator |
| AC-23 | the saved "Grid test" product after a backtest | click "Export CSV" | a file `Grid test-<date>.csv` downloads whose first line is the AC-8 header | holdout |
| AC-23b | same product | click "Methodology" | the page opens with the seven AC-9 `<h2>` headings in order | holdout |
| AC-24 | 2 seeded companies A, B on the theme, `scheme="equal"`, no cap, `base_level` 100; holdings EUR: A price 10 on 2025-03-21 and 12 on 2025-03-31, B price 20 on both dates | `POST …/backtest {"start":"2025-03-01","end":"2025-03-31"}` | `levels == [{"date":"2025-03-21","level":100.0},{"date":"2025-03-31","level":110.0}]` | holdout |
| AC-25 | a stored product | `PUT /api/theme-products/{id}` with `single_name_cap` 0.2, then `GET` | `spec.constraints.single_name_cap == 0.2`; `created_at` unchanged; `updated_at > created_at` | holdout |
| AC-26 | spec with `calendar.review_frequency="monthly"` | preview | `422`, detail `not supported in theme products: review_frequency` | holdout |
| AC-27 | a stored product | `GET …/export.csv?date=2099-03-20` | `400`, detail `bad date: 2099-03-20` | holdout |
| AC-28 | candidate with no market data, `scheme="metric"` on `theme_score` | preview | the candidate is in `weights` (not in `excluded`) | holdout |
| AC-29 | 4 equal candidates, sectors X, X, Y, Y; `GroupCap(dimension="sector", max_weight=0.40)` | preview | `422`, detail `capping did not converge` (0.40 + 0.40 < 1) | holdout |
| AC-30 | a product on a theme whose only exposure run has `created_at` 2026-06-01 | backtest 2026-01-01..2026-03-31 | `422`, detail `2026-03-20: no candidates` | holdout |
| AC-31 | `#/rdLab/products`, the product of AC-30, today 2026-12-20 (default window starts after 2025-12-19, first rebalance 2026-03-20) | click "Run backtest" | an error line reads `2026-03-20: no candidates`; no chart and no holdings table are shown | holdout |
