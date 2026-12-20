# Theme products: slim index construction in Theme Lab with point-in-time backtest, methodology, export

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic round 1 findings fixed)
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
- Market data: holdings (`backend/arp/schemas/portfolio.py::Holding`) of `kind` `index` carry `price`, `shares`,
  `free_float`, `currency`, `fx_rate_to_eur` per `as_of_date`. ISINs: `company_identifiers` scheme `ISIN`.
- Theme Lab: `frontend/src/pages/ThemeLab.tsx` (`#/rdLab`, tab list `THEME_LAB_TABS`). Demo pack theme
  "Electrification value chain" (`theme_key` `grid_electrification`, `demo-data/prep/build_demo_db.py`).
- v1 engine `Agentic-Research-Pipeline/backend/arp/index/` (3,103 LOC): screens, selection, weighting, capping and calc
  (≈ 950 LOC) are rewritten here; optimizer, risk model and trajectory are not.

## Decisions taken (defaults)

1. **Engine** in `backend/arp/domains/rd_lab/construction/` (no new top-level package): pure
   `build(spec: ConstructionSpec, universe: list[IndexCandidate], as_of: date) -> Basket`. `Basket` is a Pydantic model
   with `as_of: date`, `weights: dict[str, float]` (company_id → weight, rounded to 4 dp, sum exactly 1.0000: the
   rounding residual goes to the largest weight), `excluded: dict[str, str]` (company_id → rule label or rule type that
   removed it). Supported: the three screens, `SelectAll`, `TopN`, the four base weighting schemes, `single_name_cap`,
   `group_caps`. Tilts, `BestInClassCoverage`, `AbsoluteThreshold`, the solver and the trajectory are refused with
   `ValueError("not supported in theme products: <type>")`.
2. **Universe.** Companies with `verdict = include` in the newest finished run of the product's theme taxonomy. Theme
   score per company: `metrics["theme_score"]` = the maximum `share` over its included nodes; where `share` is null,
   `pure_play` 1.0, `significant` 0.6, `minor` 0.2. Market fields come from the newest `index`-kind holding of that
   company with `as_of_date <= as_of` (`price`, `shares` → `shares_outstanding`, `free_float` → `free_float_factor`
   default 1.0, `fx_rate_to_eur` → `fx_rate`). A company with no such holding is dropped from `free_float_mcap` products
   with `excluded` reason `no market data`; `equal` products keep it (price 1, shares 1).
3. **Capping.** Issuer = `company_id`; cap = `spec.constraints.single_name_cap`. Before iterating, an infeasible cap
   (`n × cap < 1`, or a group cap below its group's required floor) raises `ValueError("capping did not converge")`.
   Otherwise iterate: clip to the cap, redistribute the excess pro rata to uncapped names, then the same for each
   `GroupCap` (excess to names outside the group, pro rata), until no cap is breached, at most
   `min(spec.constraints.max_iterations, 50)` rounds, else the same error. Schema defaults stay as they are; the
   Product screen pre-fills `single_name_cap` 0.10 for a new product.
4. **Rebalancing** on the third Friday of March, June, September, December; no holiday calendar.
5. **Backtest** runs inside the request (no job, no status column), limited to 10 years and 500 universe companies,
   else `400` with detail `backtest too large: <years> years, <n> companies (max 10, 500)`. Every input (exposure
   verdicts by run finish time, theme score facts, holdings by `as_of_date`) is read as known at the rebalance date:
   facts through the publish read with `known_at = <rebalance date>`. Returns `rebalance_dates`, per date the basket,
   and a level series starting at `spec.calendar.base_level` from index-holding prices.
6. **Stored products.** Table `theme_products` (`product_id` text pk, `name`, `taxonomy_id`, `spec` JSONB,
   `created_by`, `created_at`, `updated_at`); editing overwrites `spec` and `updated_at` (no versions in this spec).
   Backtest results are not stored. Routes: `GET /api/theme-products`, `POST /api/theme-products`,
   `GET /api/theme-products/{id}`, `PUT /api/theme-products/{id}`, `POST /api/theme-products/{id}/backtest`
   (`{"start","end"}`), `POST /api/theme-products/preview` (body `{spec, universe, as_of}` → `Basket`, no storage; an engine `ValueError` answers `422` with its message as detail),
   `GET /api/theme-products/{id}/export.csv?date=`, `GET /api/theme-products/{id}/methodology.html`.
7. **Methodology** is HTML generated from the stored spec with seven `<h2>` sections in this order: Universe, Screens,
   Selection, Weighting, Capping, Rebalancing, Data sources. Values come from the spec (e.g. the cap as `10 %`).
8. **Export CSV** columns `date,isin,name,weight,theme_score`, one row per constituent of the basket on `date`
   (must be a rebalance date inside the last backtest window, default the latest rebalance date on or before today);
   `isin` = lowest current `ISIN` in `company_identifiers`, empty when none; weight and score with 4 dp. Bad or
   non-rebalance `date` → `400` with detail `bad date: <value>`. Download file name `<product name>-<date>.csv`.
9. **UI.** A new tab "Products" in `THEME_LAB_TABS` at `#/rdLab/products`: product list, "New product" (pick theme,
   name, weighting, cap), "Run backtest" (chart + holdings table of the latest basket), "Export CSV", "Methodology".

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
| AC-6 | product with `TopN(n=2)`, candidates A 0.9, B 0.8, C 0.4; a fact published 2026-04-15 raises C's theme score to 0.95 | `POST …/backtest {"start":"2026-03-01","end":"2026-06-30"}` | basket on 2026-03-20 has keys {A, B}; basket on 2026-06-19 contains C | holdout |
| AC-7 | a stored product | `POST …/backtest {"start":"2025-01-01","end":"2025-12-31"}` | `rebalance_dates == ["2025-03-21","2025-06-20","2025-09-19","2025-12-19"]` | holdout |
| AC-8 | a stored product with a backtest window covering 2025-12-19 | `GET …/export.csv?date=2025-12-19` | `200`; first line exactly `date,isin,name,weight,theme_score` | holdout |
| AC-9 | a stored product | `GET …/methodology.html` | `200`, `Content-Type` starts with `text/html`; seven `<h2>` in order Universe, Screens, Selection, Weighting, Capping, Rebalancing, Data sources | holdout |
| AC-10 | demo pack, `#/rdLab/products` | click "New product", pick theme "Electrification value chain", name "Grid test", cap 10, save, click "Run backtest", reload | after "Run backtest": a chart with ≥ 4 rebalance points and a holdings table with no weight above 10.00 %; after reload "Grid test" is in the product list | holdout |
| AC-11 | must not change | `python3 .github/scripts/arch_guard.py --strict` | 0 violations; no new top-level package under `backend/arp/` | unit |
| AC-12 | same data as AC-8 | sum the `weight` column | exactly `1.0000` | holdout |
| AC-13 | a stored product | `GET …/export.csv?date=2025-12-18` | `400`, detail `bad date: 2025-12-18` | holdout |
| AC-14 | 5 equal-weight candidates: 2 in sector X, 2 in Y, 1 in Z; `GroupCap(dimension="sector", max_weight=0.30)` | preview | X weights 0.1500 each; first Y 0.2334 (rounding residual to the largest, ties to the first in input order), second Y 0.2333, Z 0.2333 | holdout |
| AC-15 | spec with a `MetricTilt` | preview | `422`, detail `not supported in theme products: metric_tilt` | holdout |
| AC-16 | demo theme run with 5 `include` and 2 `exclude` verdicts (fixture) | `POST …/backtest` for a product on that theme | each basket's `weights` and `excluded` together hold exactly the 5 included company_ids | holdout |
| AC-17 | a candidate with no `index`-kind holding, `scheme="free_float_mcap"` | backtest | it is in `excluded` with reason `no market data` | holdout |
| AC-18 | product with `single_name_cap=0.10` | `GET …/methodology.html` | the Capping section contains `10 %` | holdout |
| AC-19 | backtest `{"start":"2010-01-01","end":"2025-12-31"}` | the call | `400`, detail starts `backtest too large: 16 years` | holdout |
| AC-20 | must not change | `ConstructionSpec()` | `constraints.max_iterations == 200`, `constraints.single_name_cap is None` | unit |
| AC-21 | must not change | the existing tests of `stated_index_rules` in `backend/tests` | pass unchanged | unit |
| AC-22 | must not change: demo pack | open each existing `THEME_LAB_TABS` entry | each loads with the same content as before the change | evaluator |
| AC-23 | the saved "Grid test" product after a backtest | click "Export CSV", then "Methodology" | a file `Grid test-<date>.csv` downloads whose first line is the AC-8 header; the methodology page opens with the seven AC-9 headings | holdout |
