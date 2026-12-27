# Valuation foundation

Status: in build on the branch `research/evidence-platform`, asked for by Steffen on 2026-12-27 ("Lass uns diese Erweiterungen bauen
aber in einem neuen research branch"). Nothing of it is on `main`; a merge to `main` is a separate decision.

Stage 1 of the target picture "ARP as an evidence-based research platform": https://claude.ai/artifact/S2U9EZRxDAZSft7Yd9ewcR (German).

## Goals

1. An agent puts an effect on one cash flow line and gets the change in company value from code, not from the language model.
2. A risk is counted once, a temporary effect stays out of the terminal value, and an assumption is named as one.
3. The agent has written methods for valuation, for effects on cash flows and for reading capital market studies.
4. An exam with known answers says whether the agent may value companies at all.

## Non-goals (later stages or open decisions)

- Storing share prices and market values. The 5 December decision ("no valuations") stands until Steffen answers the open card. A person
  may pass a market value in a question; nothing is stored.
- Reading tax, depreciation, working capital and shares from filings into company figures. That needs its own slice.
- A store for findings from studies, the copper pilot, replication and factor tests, a screen.
- Banks and insurers, options, tax loss carry-forwards, depreciation on extra capex.

## Design

`arp/core/valuation` holds pure functions, as `arp/core/rule_formula` does. The one entry point is `value_company(request)`. The agent
reaches it as the capability `value_company` (route `POST /api/semantic/query/value-company`, `am_sdk.value_company` in code mode).
Three skills explain when to use it: `company-valuation`, `cash-flow-effects`, `capital-market-evidence`.

Rules of the calculation:

- Every rate is a percentage from 0 to 100. Cash flows come at the end of a year.
- Without effects, each line keeps its share of revenue. Materials and energy move with volume, other cost by `other_cost_variable_pct`.
- `pct` effects on costs act on the cost at the changed volume. An `amount` is the same each forecast year and grows with the terminal rate after it.
- After the forecast, growth takes `growth / return on new capital` of the income after tax; without a given return it is the wacc.
- A permanent capex effect lowers the terminal cash flow in full: it earns nothing by itself.
- A loss year pays no tax and carries nothing forward; a warning says so.

## Exam

`backend/tests/golden/valuation_basics.jsonl`: 18 own tasks, 15 to calculate, 3 with a missing input or a built-in error. The answer keys
come from closed formulas. `arp agent golden --cases` runs them with a real model; that costs model money and needs Steffen's release.
Bar: 17 of 18 right (the 95 % of the target picture, rounded down to whole tasks).

## Acceptance

On the research branch the rows are checked by the builder's own tests. Hidden tests are owed before anything goes to `main`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Revenue 1,000, materials 400, other cost 450, depreciation 50, capex 50, working capital 200, tax 25 %, wacc 8 %, no growth | valued | enterprise value 937.5 | unit |
| AC-2 | AC-1 and materials +30 % for good, pass-through 60 % then 90 % | valued | free cash flow 24.6, 58.8, then 66; value -16.75 % | unit |
| AC-3 | Growth 8, 6, 3, 3 %, terminal growth 2 %, return on new capital 12 % | valued a second time as capital plus economic profit | both values agree to 0.01 | unit |
| AC-4 | AC-1 without working capital | price -10 %, then volume -10 % | value change -937.5 and -562.5 | unit |
| AC-5 | AC-1 and materials +10 % in years 1 and 2 | valued | terminal value unchanged | unit |
| AC-6 | Two effects that multiply | valued | `value_change` equals the single effects plus `joint_change` | unit |
| AC-7 | An effect with `change_range` | valued | the effect and the total show a lower and an upper value change | unit |
| AC-8 | The same `cause` on `wacc` and on a cash flow line | sent | 422 with "counted twice" | unit |
| AC-9 | An effect marked `evidence` without `source` | sent | 422 with "names no source" | unit |
| AC-10 | Terminal growth at or above the wacc | sent | 422 with "wacc must stay above" | unit |
| AC-11 | An assumption, a loss year, a high terminal share, growth above the risk-free rate, or a market value no growth explains | valued | `warnings` names it | unit |
| AC-12 | The 15 exam tasks with a calculation | their `solution` is run | each result matches the answer key | unit |
| AC-13 | The running API | `POST /api/semantic/query/value-company` | 200 with AC-1's value; 422 for AC-10 | unit |
| AC-14 | A real model and the sandbox | `arp agent golden --cases tests/golden/valuation_basics.jsonl --min-pass 17` | exits 0 | golden, waits for the release |
