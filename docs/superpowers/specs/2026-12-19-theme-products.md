# Theme products: slim index construction in Theme Lab with point-in-time backtest, methodology, export

Status: Draft 2026-12-19 (owner go 2026-12-19 23:54 Berlin, feature branch only, not reviewed by spec-critic yet: owner token limit 2026-12-19)
Slug: `theme-products`
Risk: slices 1–2 `risk:normal`, slice 3 `risk:high` (stored products, Alembic), slice 4 `risk:normal`
Size: `L`, four slices. PRs say `Spec: theme-products`.
Plan: stream 4 of https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j. Owner card 2026-12-19 23:31: rebuild slim in
Theme Lab, do not port the v1 Index Builder.

## Summary

Turn a theme (catalog, graph, exposure scores) into an investable basket: screens, selection, weighting, capping,
rebalancing, a point-in-time backtest, a generated methodology document and a CSV export for the PM or index provider.

## Basis

- v2 keeps the grammar `arp/schemas/index.py::ConstructionSpec` (screens, selection, base weighting, tilts,
  `GroupCap`) and `arp/research/stock_inference/index_rules.py` (methodology text → draft spec).
- v1 engine `arp/index/` (3,103 LOC): only the pure core is ported in spirit (screens, selection, weighting, capping,
  calc ≈ 950 LOC); optimizer, risk model and trajectory are not.
- Theme exposure scores and catalog (theme-catalog spec #260), publish layer with `known_at` (wave1-foundation).

## Decisions taken (defaults)

1. Engine in `arp/domains/rd_lab/construction/` (no new top-level package): `build(spec, universe, as_of) ->
   Basket`, pure.
2. Capping: iterative redistribution to an issuer cap (default 10 %) and `GroupCap`; ≤ 50 iterations, else error
   `capping did not converge`.
3. Rebalancing quarterly (third Friday of Mar/Jun/Sep/Dec); backtest reads every input with `known_at` = rebalance
   date, so no look-ahead.
4. Methodology document: Markdown generated from the spec (universe, screens, selection, weighting, caps, rebalancing,
   data sources), exported as HTML.
5. Export CSV columns: `date, isin, name, weight, theme_score`.

## Slices

1. Engine (screens, selection, weighting, capping). 2. Backtest with `known_at`. 3. Stored products + Theme Lab
screen "Product". 4. Methodology doc + export.

## Non-goals

Optimizer, risk models, index calculation agent services, licensing third-party index names.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | universe of 4 stocks, equal weight, no cap | `build` | weights 0.25 each | holdout |
| AC-2 | free-float weights 0.40/0.30/0.20/0.10, issuer cap 0.30 | `build` | 0.30/0.30/0.2667/0.1333 (rounded 4 dp) | holdout |
| AC-3 | 2 stocks, issuer cap 0.30 | `build` | error `capping did not converge` | holdout |
| AC-4 | TopN 2 by theme score 0.9/0.5/0.7 | `build` | the 0.9 and 0.7 stocks only | holdout |
| AC-5 | MetricThreshold excludes `thermal_coal_revenue_pct > 5` | `build` | a stock with 6 % is excluded | holdout |
| AC-6 | a fact published 2026-04-15 that would change selection | backtest rebalance 2026-03-20 | selection ignores that fact | holdout |
| AC-7 | backtest 2025-01-01..2025-12-31 | run | 4 rebalance dates: 2025-03-21, 2025-06-20, 2025-09-19, 2025-12-19 | holdout |
| AC-8 | a stored product | `GET /api/theme-products/{id}/export.csv?date=` | header `date,isin,name,weight,theme_score`; weights sum to 1.0000 | holdout |
| AC-9 | a stored product | methodology export | HTML contains the sections Universe, Screens, Selection, Weighting, Capping, Rebalancing, Data sources | holdout |
| AC-10 | Theme Lab, theme "Electrification" | create a product, set cap 10 %, run backtest | chart and holdings table show; after reload the product is listed | holdout |
| AC-11 | must not change | `arch_guard.py --strict` | 0 violations, no new top-level package | unit |
