# Valuation foundation

Status: in build on the branch `research/evidence-platform`, asked for by Steffen on 2026-12-27 ("Lass uns diese Erweiterungen bauen
aber in einem neuen research branch"). Nothing of it is on `main`; a merge to `main` is a separate decision.

Stage 1 of the target picture "ARP as an evidence-based research platform": https://claude.ai/artifact/S2U9EZRxDAZSft7Yd9ewcR (German).

## Goals

1. An agent puts an effect on one cash flow line and gets the change in company value from code, not from the language model.
2. A risk is counted once, a temporary effect stays out of the terminal value, and an assumption is named as one.
3. The agent has written methods for valuation, for effects on cash flows and for reading capital market studies.
4. An exam with known answers says whether the agent may value companies at all.
5. The starting figures come from the company's 10-K in code, and what the filing does not state safely is named, never estimated.

## Non-goals (later stages or open decisions)

- Share prices and market values. Steffen decided on 2026-12-27 "Nein, nur Cashflows rechnen": ARP shows the effect on margin, cash flow and
  company value, and never compares the value with a price. So there is no reverse calculation from a market value, and beta and debt share
  come from the person or are named as assumptions.
- An agent capability that fetches a company's figures. It follows once the SEC figures (spec `sec-us-companies`) are on `main`.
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

## Company figures from filings

`arp/domains/data_hub/filing_figures.py::filing_figures(facts_json, fiscal_year)` turns SEC company facts into `CompanyFigures` (millions of
US dollars), with `missing`, `notes` and the tagged facts behind them. It uses the readers that are on `main`, not the open SEC patches.

- Other cost is revenue less operating income less depreciation and amortization. Filings do not tag materials or energy.
- Working capital is current assets without cash and short-term investments, less current liabilities without short-term debt.
- Net debt is debt plus finance leases less cash and short-term investments. Operating leases stay out: their rent is already a cost.
- The tax rate is the year's income tax over income before tax. In a loss year, or above 50 %, it is missing.
- Without a tagged operating income it is income before tax plus interest expense, and a note says so.

Checked on 2026-12-27 against the real facts of 30 large US companies: 19 of the 29 with a 10-K for 2025 or 2026 have all required figures.
The others lack one that their tags do not state safely (a bank, companies that lend to customers, a loss year, a one-off tax rate). Where
both are known, the replacement for operating income is off by 5 % in the median and by more than 17 % in one of five years. Only 10-K filers
are covered.

## Exam

`backend/tests/golden/valuation_basics.jsonl`: 17 own tasks, 14 to calculate, 3 with a missing input or a built-in error. The answer keys
come from closed formulas. `arp agent golden --cases` runs them with a real model; that costs model money and needs Steffen's release.
Bar: 16 of 17 right (the 95 % of the target picture, rounded down to whole tasks).

2026-12-27: 18 of 18 at the first try. Claude Sonnet wrote the code from the real system prompt, the SDK stub, the two skills and the
questions, without the answer keys; the code ran in the real sandbox and was scored by the same rules. It wrote one answer per task and saw
no result, so the loop of `arp agent golden` was not run, and Gemini has not taken the exam. It found that the SDK stub does not show defaults
or units. The task on what a market price implies was taken out afterwards, with the decision above; the other 17 stand.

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
| AC-11 | An assumption, a loss year, a high terminal share, or growth above the risk-free rate | valued | `warnings` names it | unit |
| AC-12 | The 14 exam tasks with a calculation | their `solution` is run | each result matches the answer key | unit |
| AC-13 | The running API | `POST /api/semantic/query/value-company` | 200 with AC-1's value; 422 for AC-10 | unit |
| AC-14 | A real model and the sandbox | `arp agent golden --cases tests/golden/valuation_basics.jsonl --min-pass 16` | exits 0 | golden, waits for the release |
| AC-15 | Facts of an invented company with all tags | `filing_figures` for its year, then `value_company` | the figures match a calculation by hand, and the company is valued | unit |
| AC-16 | The same facts with a loss, a one-off tax rate, a contradicting debt total, securities of unknown term, or a share count in millions | `filing_figures` | the input is in `missing`, `notes` gives the reason, and nothing is estimated | unit |
