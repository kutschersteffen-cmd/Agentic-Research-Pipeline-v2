# SEC figures for all listed US companies and foreign filers

Spec: `sec-us-companies` · Date: 2026-12-27 · Status: approved on 2026-12-27 under the owner's standing rule for recommended decisions; the owner asked for the load itself on 2026-12-27

Builds on `sec-company-data` and replaces its decision 3 for the load, its list of five loaded metrics and its row AC-39.

## Goal

`arp db companies load-sec` can run over every company with an SEC number in the registry, several thousand of them, and leaves each figure right or empty with a reason. It loads 26 key figures instead of 5, and companies that report in another currency are no longer skipped.

## Decisions

1. **USD on the company page.** A figure in another currency is stored in US dollars, with the exchange rate and its source beside it. Amounts of a period take the average rate of that period's months, balances the rate of the month end nearest to the closing date. That is how accounting standards translate them. Rates: the ECB's daily euro reference rates. The query (`/sec/figures`) keeps the reported currency.
2. **A filer's own statement must add up.** A figure that contradicts the same filer's other figures is empty with status `implausible` and a note. ARP does not correct it.
3. **Repeating a run is the way to resume it.** Answers already fetched are kept for a week, so a run that was cut off passes quickly over the companies it has done.
4. **No new page.** The company page keeps its rows. The additional figures are in the ledger's data and for queries; showing them needs a prototype first.

## Slice 1: more figures, and checks on them (`risk:normal`)

- `arp/domains/data_hub/sec_tags.py` holds the metrics and tags. New metrics: `gross_profit`, `sga`, `depreciation`, `income_tax`, `eps_diluted`, `diluted_shares`, `investing_cash_flow`, `financing_cash_flow`, `dividends`, `buybacks`, `stock_compensation`, `current_assets`, `cash`, `goodwill`, `total_liabilities`, `current_liabilities`, `long_term_debt`. The unit of `eps_diluted` is `<currency>/shares`, of `diluted_shares` it is `shares`.
- Tags, the first with a value wins (the others are as in `sec-company-data`):

  | Metric | us-gaap | ifrs-full |
  |---|---|---|
  | `gross_profit` | `GrossProfit` | `GrossProfit` |
  | `sga` | `SellingGeneralAndAdministrativeExpense` | `SellingGeneralAndAdministrativeExpense` |
  | `depreciation` | `DepreciationDepletionAndAmortization`, `DepreciationAmortizationAndAccretionNet`, `DepreciationAndAmortization` | `AdjustmentsForDepreciationAndAmortisationExpense`, `DepreciationAndAmortisationExpense` |
  | `income_tax` | `IncomeTaxExpenseBenefit` | `IncomeTaxExpenseContinuingOperations` |
  | `eps_diluted` | `EarningsPerShareDiluted`, `EarningsPerShareBasicAndDiluted` | `DilutedEarningsLossPerShare`, `BasicAndDilutedEarningsLossPerShare` |
  | `diluted_shares` | `WeightedAverageNumberOfDilutedSharesOutstanding`, `WeightedAverageNumberOfShareOutstandingBasicAndDiluted` | `AdjustedWeightedAverageShares` |
  | `investing_cash_flow` | `NetCashProvidedByUsedInInvestingActivities`, `NetCashProvidedByUsedInInvestingActivitiesContinuingOperations` | `CashFlowsFromUsedInInvestingActivities` |
  | `financing_cash_flow` | `NetCashProvidedByUsedInFinancingActivities`, `NetCashProvidedByUsedInFinancingActivitiesContinuingOperations` | `CashFlowsFromUsedInFinancingActivities` |
  | `dividends` | `PaymentsOfDividends`, `PaymentsOfDividendsCommonStock` | `DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities`, `DividendsPaidClassifiedAsFinancingActivities` |
  | `buybacks` | `PaymentsForRepurchaseOfCommonStock` | `PaymentsToAcquireOrRedeemEntitysShares` |
  | `stock_compensation` | `ShareBasedCompensation` | `AdjustmentsForSharebasedPayments` |
  | `current_assets` | `AssetsCurrent` | `CurrentAssets` |
  | `cash` | `CashAndCashEquivalentsAtCarryingValue` | `CashAndCashEquivalents` |
  | `goodwill` | `Goodwill` | `Goodwill` |
  | `total_liabilities` | `Liabilities` | `Liabilities` |
  | `current_liabilities` | `LiabilitiesCurrent` | `CurrentLiabilities` |
  | `long_term_debt` | `LongTermDebtNoncurrent` | `LongtermBorrowings`, `NoncurrentPortionOfNoncurrentBorrowings` |

- `net_income` in us-gaap: `NetIncomeLoss`; else `ProfitLoss` less `NetIncomeLossAttributableToNoncontrollingInterest`, because the first includes the minorities' share (Freeport 2025: 4.2 instead of 2.2 bn); else `NetIncomeLossAvailableToCommonStockholdersBasic`, which is after preferred dividends; else `ProfitLoss`.
- A figure gets the field `note` and the status `implausible`. The checks, per period:
  - total assets differ from the tag for liabilities and equity by more than 0.1 %;
  - current assets, cash or goodwill above liabilities and equity (total assets when that tag is missing), gross profit above revenue (1 % tolerance);
  - revenue above 1 bn and above 30 times total assets (Tigo Energy);
  - total assets, current assets, goodwill, diluted shares, capex, buybacks or dividends below zero;
  - diluted earnings per share times diluted shares is less than 1/50 or more than 50 times the net income. When the factor is about a thousand or a million, only the shares are wrong. When it is about 100 (a price in cents), only the earnings per share are. Otherwise both are.
- **A year in another unit.** Of the newest seven periods, one whose revenue, total assets and total liabilities are all 300 to 3,000 times those of most others, or a fraction as small, is `implausible` as a whole (Universe Pharmaceuticals 2024). The same for diluted shares alone at 900 to 1,100 times (New Peoples Bankshares 2022).
- **Share splits.** A filing restates only the two years before its own. A filing that restates the diluted shares of a period to 1.45 times or more, or 0.69 times or less, marks a split. Earnings per share and diluted shares last stated before the newest such filing are `implausible` with the note `Stated before a share split`. A restatement by a thousand or a million is a unit error, not a split.
- **Depreciation** takes the first tag that does not hold a mere detail, as R&D does.
- Free cash flow is `not_reported` when one of its two inputs is empty.
- Of several filings that state one figure:
  - for total assets those count that equal liabilities and equity, if any does;
  - a filing that states it in thousands or millions of what most others say loses;
  - otherwise the one filed last wins, as before.
- A filer whose annual reports carry no tagged figures but whose 6-K does (Canadian National) is read from the 6-K.

## Slice 2: the load (`risk:high`)

- `load-sec` loads all 26 metrics for the five newest fiscal years: amounts in `USD million`, `eps_diluted` in `USD per share`, `diluted_shares` in `million shares`.
- `arp/normalise/usd.py` reads `tables/usd_monthly.csv`: per currency and month since 2019 the average and the last rate. `scripts/build_usd_rates.py` rebuilds it from the ECB's file; the Taiwan dollar, which the ECB does not publish, comes from the Federal Reserve. The Turkish lira has no rate: under hyperinflation accounting filings restate the years before, from 2020 on, in later purchasing power. A period without a rate is not loaded and closes nothing; the run names the currency and the period.
- **Years the import dates wrongly**, for a company with another currency: the import converts all years of a company at one rate. That rate is the one behind most pairs of an imported total and an SEC figure of the same or a neighbouring year, if at least three pairs agree within 0.2 %. A year is wrong when more than half of its totals equal the neighbouring year's at that rate, and more than equal its own year's. In USD the rule stays as it is.
- **The run.** Every company is loaded in a transaction of its own. An answer of SEC that cannot be read, or a request that fails after its retries, costs only that company, and it is tried once more at the end. When SEC refuses the caller (403), the run stops, because every further request would be refused; companies that waited for their second try are then listed as failed.
- **Empty wins.** An `implausible` or `contradictory` figure empties the page also where the import has a value; `not_reported` keeps the import's.
- `--report <file>` writes one line per company: `company, cik, status, newest_year, currency, figures, changed, gaps, note`. `status` is `loaded`, `no_figures` (SEC has no annual figures) or `failed`; `gaps` lists every `contradictory` or `implausible` figure with its year.
- The exit code is 1 when a company failed or the run stopped. The last line stays `<n> companies, <m> figures changed, <k> failed`.
- SEC's answers are kept compressed (about 250 KB a company instead of 3 MB).

## Out of scope

Rows on the company page, a scheduled refresh, segment figures of new companies, other currencies the ECB does not publish (CLP, COP). Which companies are in the registry is the data pack's matter: its build script `build-2026-12-27-sec/add_sec_companies.py` in arp-demo-data adds the listed US companies and the SEC numbers of held ones.

## Acceptance

| ID | Given | When | Then | Check |
|---|---|---|---|---|
| AC-1 | goodwill 900 and total assets 500 for 2025 | `metric=goodwill&year=2025` | value null, `implausible`, note `More than total assets` | holdout |
| AC-2 | assets 23,721 in the 10-K for 2025 and 23,271 in the one for 2026, liabilities and equity 23,721 | `metric=total_assets&year=2025` | 23,721, `found` | holdout |
| AC-3 | net income 8,568 m, diluted earnings per share 11.95, diluted shares 717 | `metric=eps_diluted&metric=diluted_shares&year=2025` | earnings per share 11.95 `USD/shares`; shares null, `implausible` | holdout |
| AC-4 | net income 498.7 m, earnings per share 48.43, shares 1,029.7 m | the same | earnings per share null, `implausible`; shares 1,029,700,000 | unit |
| AC-5 | operating cash flow 50, capex -20 | `metric=free_cash_flow&metric=capex` | capex `implausible`; free cash flow `not_reported` | holdout |
| AC-6 | figures for 2025 only in a 6-K, a 40-F without figures | `metric=revenue&year=2025` | the 6-K's value, form `6-K` | unit |
| AC-7 | a company that reports in EUR, revenue 1,000 m for 2025 | `load-sec`, then the ledger | revenue 2025 is 1,000 times the average USD/EUR rate of 2025, `USD million` | holdout |
| AC-8 | the same company, total assets 5,000 m at 2025-12-31 | `load-sec` | the stored fact uses the rate of 2025-12-31 and names it | unit |
| AC-9 | AC-7, already loaded | `load-sec` again | `0 figures changed` | holdout |
| AC-10 | a company that reports in CLP, imported revenue 2,436 | `load-sec` | the page still shows 2,436; the output has `no CLP exchange rate for 2025-12-31` | holdout |
| AC-11 | an import at one rate that dates the years to March one year early | `load-sec --dry-run` | the imported totals of these years have status `wrong_year` | unit |
| AC-12 | SEC answers 503 once for the first of two companies, then normally | `load-sec` | both are loaded, `0 failed` | unit |
| AC-13 | SEC answers 403 | `load-sec` | exit code 1, `stopped after 0 of 2 companies`, nothing stored | holdout |
| AC-14 | one company with a value but no filing date in SEC's answer, one normal | `load-sec` | the first is `failed`, the second loaded, exit code 1 | unit |
| AC-15 | revenue 2023 `contradictory` for one company, no SEC figures for the other | `load-sec --report r.csv` | the first line has `loaded` and `revenue 2023 contradictory`, the second `no_figures` | holdout |
| AC-16 | net income 60 m and cash 20 m for 2025 | `load-sec` | the facts `prov:sec_company_facts:net_income` and `…:cash` hold 60 and 20 `USD million` | holdout |
| AC-17 | a 10-for-1 split: 10-Ks for 2021 to 2024 state 43 m diluted shares and 10 USD a share, the one for 2025 states 430 m and 1 USD for 2023 to 2025 | `metric=eps_diluted` | 2025 to 2023: 1; 2022 and 2021: null, `implausible`, note `Stated before a share split` | holdout |
| AC-18 | depreciation 447 under the first tag, 2,097 under the second | `metric=depreciation&year=2025` | 2,097 | holdout |
| AC-19 | the data pack with about 6,000 companies and their figures | `GET /api/company-list`, first page by revenue, and a search | each within 1 s on the CI machine | evaluator |
| AC-20 | revenue, assets and liabilities of 2024 a thousand times those of 2021 to 2023 and 2025 | `metric=revenue&metric=total_assets` | 2024 null, `implausible`; the other years `found` | unit |
| AC-21 | revenue 145 bn and total assets 127 m for 2025 | `metric=revenue&year=2025` | null, `implausible` | unit |
