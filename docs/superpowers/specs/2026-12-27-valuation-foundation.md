# Valuation foundation

Spec: `valuation-foundation`. Status: approved on 2026-12-28 under the owner's standing rule for recommended decisions. He chose "Kennzahlen und
Bewertung" that day: a PR to `main` after the one of `key-figures`, which he sees before the merge. The calculator was built on the branch
`research/evidence-platform`; the figures from stored data are new.

Stage 1 of the target picture "ARP as an evidence-based research platform": https://claude.ai/artifact/S2U9EZRxDAZSft7Yd9ewcR (German).

## Goals

1. An agent puts an effect on one cash flow line and gets the change in company value from code, not from the language model.
2. A risk is counted once, a temporary effect stays out of the terminal value, and an assumption is named as one.
3. The agent has written methods for valuation, for effects on cash flows and for reading capital market studies.
4. An exam with known answers measures how reliably the agent values companies. It does not block the calculator; until it is passed, every
   answer names its assumptions.
5. The starting figures come in code from the company figures ARP stores, and what is not stored or misleads is named, never estimated.

## Non-goals (later stages or open decisions)

- Share prices and market values. Steffen decided on 2026-12-27 "Nein, nur Cashflows rechnen": ARP shows the effect on margin, cash flow and
  company value, and never compares the value with a price. So there is no reverse calculation from a market value, and beta and debt share
  come from the person or are named as assumptions.
- A store for findings from studies, the copper pilot, replication and factor tests, a screen.
- Banks and insurers, options, tax loss carry-forwards, depreciation on extra capex.

## Design

`arp/core/valuation` holds pure functions, as `arp/core/rule_formula` does. The one entry point is `value_company(request)`. The agent
reaches it as the capability `value_company` (route `POST /api/semantic/query/value-company`, `am_sdk.value_company` in code mode).
Three skills explain when to use it: `company-valuation`, `cash-flow-effects`, `capital-market-evidence`.

Rules of the calculation:

- Rates are in percent, not fractions. Cash flows come at the end of a year.
- Without effects, each line keeps its share of revenue. Materials and energy move with volume, other cost by `other_cost_variable_pct`.
- `pct` effects on costs act on the cost at the changed volume. An `amount` is the same in each forecast year and in the
  first year after it, then it grows with the terminal rate.
- After the forecast, growth takes `growth / return on new capital` of the income after tax; without a given return it is the wacc.
  A loss after tax needs no such investment and sets no cash free. So capex equals depreciation plus that growth investment after the forecast,
  whatever it was before.
- A permanent capex effect lowers the terminal cash flow in full: it earns nothing by itself.
- A loss year pays no tax and carries nothing forward; a warning says so.

| Input | Default | Range | Refused (422) when |
|---|---|---|---|
| `years` | 5 | 1 to 30 | |
| `revenue_growth_pct` | none; one value per year, the last one stays | above -100 to 100 | more values than `years` |
| `terminal_growth_pct` | 0 | -10 to 10 | not below the wacc |
| `terminal_return_on_new_capital_pct` | none: the wacc | above 0 | not above `terminal_growth_pct` |
| `wacc_pct` or `capital_cost` | none | above 0 to 50 | both or neither given |
| `other_cost_variable_pct` | 0 | 0 to 100 | |
| `pass_through_pct` | [0]; the last one stays | 0 to 200 | on a line that is no cost, or when its last value falls after the last forecast year (`start_year` + number of values - 1 > `years`) |
| `start_year` | 1 | 1 to 30 | after the last forecast year |
| `end_year` | none: permanent | 1 to 30 | before `start_year`, or not before the last forecast year |
| `change_range` | none | | `change` lies outside it, or the higher value comes first |

Units of an effect: `price`, `volume` and `working_capital` take `pct`; the three cost lines and `capex` take `pct` or `amount`; `tax_rate` and `wacc`
take `points`. Another unit, a `pct` below -100, a tax rate that leaves 0 to 100, or an `amount` that takes off more than the line has in
`figures` is refused.

A `warnings` entry names each assumption, a loss year, terminal growth above the risk-free rate, terminal growth below zero, a wacc below 1 (probably a fraction), capex and
depreciation of which one is more than 1.5 times the other, and a terminal value of more than 75 % of the
enterprise value before effects. When that enterprise value is zero or less, a warning says so and `value_change_pct` is null.
Two effects with the same `cause` text (case and spaces ignored), one on the wacc and one on another line, are refused as counted twice; the
same risk in other words is not recognised. An effect on material or energy cost is refused when the figures lack that cost: filings do not state it, so
the person gives it, or the agent finds it in the report, and it comes off `other_cost`. Unknown fields are refused, so a share price cannot be passed in.

## Figures to start from

`POST /api/semantic/query/valuation-figures` with `company_id` and, if wanted, `fiscal_year` answers with `company`, `period_end`, `figures` (what
`value_company` takes as `figures`, as far as they are safe), `missing` (a list of "<input>: <reason>"), `notes` and `stored` (the stored figures
read for that year and source, used or not, each with `figure`, `value`, `unit`, `period_end`). The agent reaches it as the capability `valuation_figures`. A company
reference that is not known answers 422. The code is `arp/platform/semantic/valuation_figures.py`.

- `fiscal_year` is the calendar year the fiscal year ends in; an end in the first seven days of January counts to the year before.
- Everything comes from one fiscal year and one source: the asked year, else the newest with a revenue. Of several sources, the one with the
  fewest missing inputs, then the first by name. Only values at trust floor `accepted` from sources the person may read count; others
  are treated as not stored. A figure whose period ends more than 7 days from that of the revenue does not count either.
- `other_cost` is revenue less operating income less depreciation and amortization. Filings do not tag materials or energy.
- `working_capital` is current assets less cash and short-term investments (total debt less net debt), less current liabilities without
  short-term debt. Above 50 % of revenue, in either direction, `notes` says so: "Working capital is <n>% of revenue; check what it holds before you let
  it grow with revenue".
- `tax_rate_pct` is income tax over income before tax.
- `depreciation`, `capex`, `net_debt` and `shares` are the stored figures. Operating leases stay out of the debt: their rent is already a cost.
- Without a stored operating income, income before tax plus interest expense stands in, and `notes` says so.

Reasons: "<Figure> is not stored" (the first one missing in the order in which the rules above name them), "the company made a loss before tax", "<n>% of income before tax is a one-off, no
rate to forecast with" (below 0 or above 50 %), "Operating income and depreciation are more than revenue",
"<Figure> is stored as a negative amount" (depreciation, capex), "the figures are stored in different units"
and "Revenue is zero or less" (both for `revenue`; the other inputs stay), and "revenue: not stored" when the company has no revenue for the year. An input in `missing` is
not in `figures`.

`arp db companies load-sec` also loads **short-term debt**, the part of total debt (spec `key-figures`) due within a year. In this order: total debt less the
debt due after one year where that is tagged (0 when nothing else is); `DebtCurrent`; the part due within one year, plus borrowings when tagged. No figure when
total debt has none, when it is more than 1 % above current liabilities, when the debt due after one year is above it, or when only `LongTermDebt`, with or without borrowings, is tagged. IFRS:
`CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings`; total debt less `LongtermBorrowings` or `NoncurrentPortionOfNoncurrentBorrowings`;
`CurrentPortionOfLongtermBorrowings` plus `ShorttermBorrowings`. Two of these within 1 % of each other count once.
`GET /api/companies/{ref}/sec/figures` lists it as `short_term_debt`. The company page does not show it.

Tried on 2026-12-28 on the 400 companies with the largest revenue: 184 have every input a valuation needs. The others lack one that is not
stored or not safe: banks and insurers (no current assets), unclear debt tags, a loss year, no tagged capex. In 73 of the 400 operating income is stood in for.

## Exam

Until the exam (AC-14) is passed with a real model, the agent may use the calculator, and every answer names its assumptions. The exam gives all figures in the
question; that an agent takes them from `valuation_figures` is not examined yet. There is no new screen and no new path for a person besides a question to Ask that a
model answers, so there is no journey row.

`backend/tests/golden/valuation_basics.jsonl`: 17 own tasks, 14 to calculate, 3 with a missing input or a built-in error. The answer keys
come from closed formulas. `arp agent golden --cases` runs them with a real model; that costs model money and needs Steffen's release.
Bar: 16 of 17 right (the 95 % of the target picture, rounded down to whole tasks).

2026-12-27: 18 of 18 at the first try. Claude Sonnet wrote the code from the real system prompt, the SDK stub, the two skills and the
questions, without the answer keys; the code ran in the real sandbox and was scored by the same rules. It wrote one answer per task and saw
no result, so the loop of `arp agent golden` was not run, and Gemini has not taken the exam. It found that the SDK stub does not show defaults
or units. The task on what a market price implies was taken out afterwards, with the decision above; the other 17 stand.

## Acceptance

Rows AC-1 to AC-13d, without AC-3 and AC-12, send the **base request** to `POST /api/semantic/query/value-company`, with the change the row names: `figures` {unit "EUR m",
revenue 1000, material_cost 400, other_cost 450, depreciation 50, capex 50, working_capital 200, tax_rate_pct 25}, `revenue_growth_pct` [0],
`wacc_pct` 8. "Effect <line> <change>" is an entry in `effects` with that `line` and `change`, `unit` "pct" ("points" for `tax_rate` and `wacc`), `basis`
"assumption" and `cause` "<line> shock". Values are exact to 0.01.

"The stored company" is a US filer loaded through the
stand-in for SEC with `arp db companies load-sec`, in USD million for the fiscal year to 2025-12-31: revenue 1,000, operating income 100, depreciation
and amortization 50, capex 55, income tax 20, income before tax 80, interest expense 20, current assets 400, current liabilities 250, cash 70,
short-term investments 30, long-term debt due after one year 300, `DebtCurrent` 40, diluted shares 30 million, total assets 1,100. The tags are those of
`sec-company-data` and `key-figures`: `DepreciationDepletionAndAmortization`, `PaymentsToAcquirePropertyPlantAndEquipment`,
`IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`, `ShortTermInvestments`, `LongTermDebtNoncurrent`,
`WeightedAverageNumberOfDilutedSharesOutstanding`. A row that names only debt tags has a revenue of 1,000 and total assets of 1,100 beside them. A second company
has every figure stored, so that each metric is known.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | the base request | sent | 200; `before.enterprise_value` 937.5, `after` null, `warnings` [] | holdout |
| AC-2 | effect material_cost 30 with `pass_through_pct` [60, 90] | sent | `after.years` have `free_cash_flow` 24.6, 58.8, then 66; `value_change_pct` -16.75 | holdout |
| AC-3 | `years` 4, growth [8, 6, 3], `terminal_growth_pct` 2, `terminal_return_on_new_capital_pct` 12 | valued a second time as capital plus economic profit | enterprise values agree within 0.01 | unit |
| AC-4a | `working_capital` 0, effect price -10 | sent | `value_change` -937.5 | holdout |
| AC-4b | `working_capital` 0, effect volume -10 | sent | `value_change` -562.5 | holdout |
| AC-5 | effect material_cost 10 with `end_year` 2 | sent | `after.value_of_terminal` equals `before.value_of_terminal`; `value_change` -53.50 | holdout |
| AC-6 | effects volume -10 and material_cost 10 | sent | `joint_change` 37.5; `value_change` is the sum of the two `effects[].value_change` plus 37.5 | holdout |
| AC-7 | effect material_cost 10 with `change_range` [5, 15] | sent | `effects[0].value_change_range` is [-562.5, -187.5] | holdout |
| AC-8 | effects wacc 1 and volume -5, both with `cause` "Water risk" | sent | 422, the text holds "counted twice" | holdout |
| AC-8b | effects wacc 1 with `cause` "Rates" and volume -5 with `cause` "Water risk" | sent | 200; `effects` has 2 entries, `after.years[0].wacc_pct` 9, `value_change` -344.99 | holdout |
| AC-32 | `other_cost` 350, `energy_cost` 100 in `figures`, effect energy_cost 10 | sent | `value_change` -93.75 | holdout |
| AC-33a | effect capex 20 | sent | `value_change` -125 | holdout |
| AC-33b | effect capex 10 with `unit` "amount" | sent | `value_change` -125 | holdout |
| AC-34 | `other_cost` 600, `working_capital` 0, `terminal_growth_pct` 6 | sent | `before.value_of_terminal` -1803.55 | holdout |
| AC-35 | `terminal_growth_pct` 4, `terminal_return_on_new_capital_pct` 4 | sent | 422, the text holds "must stay above terminal_growth_pct" | holdout |
| AC-36 | effect material_cost -500 with `unit` "amount" | sent | 422, the text holds "cannot fall by more than it is" | holdout |
| AC-9 | effect price 1 with `basis` "evidence" and no `source` | sent | 422, the text holds "names no source" | holdout |
| AC-10 | `terminal_growth_pct` 9 | sent | 422, the text holds "wacc must stay above" | holdout |
| AC-11a | effect material_cost 10 | sent | `warnings` holds "assumed, not measured: material_cost shock" | holdout |
| AC-11b | effect price -20 | sent | `after.years[0].tax` 0; an entry of `warnings` holds "loss year" | holdout |
| AC-11c | `capital_cost` {risk_free_rate_pct 2, beta 1, equity_risk_premium_pct 5, credit_spread_pct 1, debt_share_pct 0} instead of `wacc_pct` | sent | `wacc_pct` 7 | holdout |
| AC-11d | as AC-11c with `terminal_growth_pct` 3 | sent | `warnings` holds "terminal growth is above the risk-free rate" | holdout |
| AC-11e | `years` 1 | sent | an entry of `warnings` holds "lies after the forecast" | holdout |
| AC-13a | effect material_cost 10 with `end_year` 5 | sent | 422, the text holds "must end before forecast year 5" | holdout |
| AC-13b | effect energy_cost 10 | sent | 422, the text holds "needs the company's energy_cost" | holdout |
| AC-13c | the base request plus `"share_price": 10` | sent | 422 | holdout |
| AC-13d | effect other_cost 10 with `unit` "amount", `terminal_growth_pct` 2 | sent | `value_change` -93.75 | holdout |
| AC-12 | The 14 exam tasks with a calculation | their `solution` is run | each result is within the tolerance written in its `expect` | unit |
| AC-14 | A real model and the sandbox | `arp agent golden --cases tests/golden/valuation_basics.jsonl --min-pass 16` | exits 0 | golden, waits for the release |
| AC-15 | the stored company | `POST /api/semantic/query/valuation-figures` | `figures` is unit "USD million", revenue 1,000, other_cost 850, depreciation 50, capex 55, working_capital 90, tax_rate_pct 25, net_debt 240, shares 30; `missing` and `notes` are [] | holdout |
| AC-16 | the `figures` of AC-15 | valued with no growth and a wacc of 8 % | free cash flow 70 in year 1 | holdout |
| AC-17 | the stored company with income before tax -10 | valuation-figures | `missing` is ["tax_rate_pct: the company made a loss before tax"]; no `tax_rate_pct` in `figures` | holdout |
| AC-18 | the stored company with income tax 60 | valuation-figures | `missing` is ["tax_rate_pct: 75% of income before tax is a one-off, no rate to forecast with"] | holdout |
| AC-19 | the stored company without capex, while another company has capex stored | valuation-figures | `missing` is ["capex: Capex is not stored"]; `figures` holds the other inputs | holdout |
| AC-20 | the stored company without operating income | valuation-figures | `other_cost` 850; `notes` is ["Operating income is not stored; income before tax plus interest expense stands in, which contains other income"] | holdout |
| AC-21a | the stored company with a second fiscal year to 2024-12-31 and revenue 900 | valuation-figures without a year | `period_end` "2025-12-31", revenue 1,000 | holdout |
| AC-21b | as AC-21a | the same with `fiscal_year` 2024 | `period_end` "2024-12-31", revenue 900 | holdout |
| AC-22a | `company_id` "Nucor", a bare name | valuation-figures | 422 | holdout |
| AC-22b | a random UUID | valuation-figures | 422, the text holds "unknown company" | holdout |
| AC-23a | `LongTermDebt` 90, `LongTermDebtNoncurrent` 80 | `load-sec`, then `POST /api/semantic/query/companies` with `columns` [{"metric": "Short-term debt"}] and its `company_ids` | one row with 10, "USD million" | holdout |
| AC-23b | `LongTermDebtNoncurrent` 80 and no other debt | the same | 0 | holdout |
| AC-23c | a 20-F (ifrs-full) with `Borrowings` 95 and `LongtermBorrowings` 80 | the same | 15 | unit |
| AC-37 | a 20-F (ifrs-full) with `Borrowings` 1,325, `LongtermBorrowings` 31, `CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings` 175 | as AC-23a | 175 | holdout |
| AC-38 | the stored company with current assets 900 | valuation-figures | `notes` is ["Working capital is 59% of revenue; check what it holds before you let it grow with revenue"] | holdout |
| AC-24 | `LongTermDebt` 90 and no other debt | `GET /api/companies/{ref}/sec/figures?metric=short_term_debt&year=2025` | 200; one figure with `value` null and `status` "not_reported" | holdout |
| AC-27 | the stored company without any debt tag | valuation-figures | `missing` is ["working_capital: Total debt is not stored", "net_debt: Net debt is not stored"] | holdout |
| AC-28 | operating income 990; amounts in two units; revenue 0; no revenue | the read | the four reasons of the text above | unit |
| AC-29 | capex only at a tier below the floor | the read | "capex: Capex is not stored" | unit |
| AC-30 | the skills `company-valuation` and `cash-flow-effects` | loaded | both may use `valuation_figures` and `value_company` | unit |
| AC-31 | the stored company | `load-sec`, then `GET /api/companies/{ref}/ledger?tab=finances` | no "Short-term debt" in the answer | holdout |
| AC-25 | capex from one source, all other figures from another | the read | `missing` names capex; every entry of `stored` is from the source that holds revenue | unit |
| AC-26 | any database | `GET /api/capabilities` | `valuation_figures` and `value_company` are listed with lane "sandbox" and effect "read" | holdout |

Must not change: every figure `load-sec` stores today (the existing tests of `key-figures`, `sec-company-data` and `sec-us-companies`); the company page (AC-31).
Supersedes the closing note of `key-figures`: `load-sec` and `/sec/figures` now know 31 figures, not 30. No row of an earlier spec counts them.
