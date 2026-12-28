# Key figures with one fixed formula each

Spec: `key-figures` · Date: 2026-12-28 · Status: approved on 2026-12-28 under the owner's standing rule for recommended decisions; the load of real data and the merge need the owner's own yes

## Goal

The owner asked on 2026-12-28 where ARP keeps its corporate finance rules, and chose "key figures and valuation". Ask answers a question
about a margin, a return or a debt ratio with one fixed formula that everybody can read, not with a calculation the model picks. This spec
is the first of two PRs: 20 key figures. The valuation calculator is the second one and has its own spec.

## What is missing today

- The semantic layer knows no formulas. A margin exists only when a model asks `query_companies` for one figure divided by another.
- There is no EBITDA, no return on equity or invested capital, no interest expense, no income before tax and no total debt. Net debt is
  stored for 490 of 5,907 companies, from an imported dataset.
- That imported net debt is wrong in places: Oracle's for the year to May 2026 is minus 24,090 USD million, although its filing tags about
  98 billion more debt than cash and securities.

## Design

### The 20 key figures

They stand in one table in code, `arp/platform/semantic/key_figures.py`. `average` is the mean of the balance at the end and at the start of
the fiscal year. Percentages are stored as 40, not 0.4.

| Id | Name | Formula | Unit | Also called (in questions) |
|---|---|---|---|---|
| `gross_margin` | Gross margin | Gross profit / Revenue | % | Bruttomarge, gross profit margin |
| `ebitda` | EBITDA | Operating income + Depreciation and amortization | currency of the inputs |  |
| `ebitda_margin` | EBITDA margin | EBITDA / Revenue | % | EBITDA-Marge |
| `ebit_margin` | EBIT margin | Operating income / Revenue | % | operating margin, operating profit margin, operating income margin, EBIT-Marge, operative Marge |
| `net_margin` | Net margin | Net income / Revenue | % | net profit margin, net income margin, profit margin, Nettomarge, Nettogewinnmarge |
| `fcf_margin` | Free cash flow margin | Free cash flow / Revenue | % | FCF margin, Free-Cashflow-Marge |
| `rnd_ratio` | R&D ratio | R&D / Revenue | % | R&D intensity, R&D to revenue, Forschungsquote, F&E-Quote |
| `capex_ratio` | Capex ratio | Capex / Revenue | % | capex intensity, capital intensity, capex to revenue |
| `tax_rate` | Effective tax rate | Income tax / Income before tax | % | tax rate, effektiver Steuersatz, effektive Steuerquote, Steuerquote |
| `roe` | Return on equity | Net income / average(Equity) | % | ROE, Eigenkapitalrendite |
| `roa` | Return on assets | Net income / average(Total assets) | % | ROA |
| `roic` | Return on invested capital | Operating income × (1 - Effective tax rate) / average(Equity + Total debt) | % | ROIC, Kapitalrendite |
| `debt_to_equity` | Debt to equity | Total debt / Equity | % | debt equity ratio, D/E ratio, Verschuldungsgrad |
| `equity_ratio` | Equity ratio | Equity / Total assets | % | Eigenkapitalquote |
| `leverage` | Net debt to EBITDA | Net debt / EBITDA | x | leverage, leverage ratio, net leverage, net debt/EBITDA, dynamischer Verschuldungsgrad |
| `interest_cover` | Interest cover | Operating income / Interest expense | x | interest coverage, interest coverage ratio, Zinsdeckung, Zinsdeckungsgrad |
| `current_ratio` | Current ratio | Current assets / Current liabilities | x | Liquidität 3. Grades |
| `cash_conversion` | Cash conversion | Free cash flow / Net income | % | cash conversion rate, cash conversion ratio, free cash flow conversion, FCF conversion |
| `payout_ratio` | Payout ratio | Dividends paid / Net income | % | dividend payout ratio, Ausschüttungsquote |
| `asset_turnover` | Asset turnover | Revenue / average(Total assets) | x | Kapitalumschlag |

EBITDA is not adjusted for one-offs. Cash is not taken off the capital in the return on invested capital, and the
capital leaves out the share of minorities, so the figure is on the high side where minorities are large. Left out as names because they usually
mean another formula: Gesamtkapitalrendite, Umsatzrendite, Investitionsquote, Nettoverschuldungsgrad. In the return on invested capital
the tax rate is a fraction; outside 0 to 50 % the figure has no value.

### Rules for every value (`key_figure_values.py`)

1. All inputs come from one source, one fiscal year and one currency; an average also needs the year before from the same source.
2. No value, and a reason, when an input is missing (`missing`), when it is stored only from another source than the rest (`other_source`), when the divisor or one of the two balances of an average is zero or less
   (`not_positive`), when the divisor is below 0.1 % of total assets (`too_small`), when the tax rate of the return on invested capital is outside
   its range (`out_of_range`), or when the inputs are in different units (`different_units`). The 0.1 % rule does not apply to interest cover, nor
   where total assets are not stored.
3. A year whose inputs are all stored but give no meaningful result is not replaced by an older year, unless the question names that year.
4. The value carries the trust tier of its least trusted input.
5. Only whole-company annual values count; no segment, no forecast.

### Where they appear

- `POST /api/semantic/query/companies`: a key figure is a column like any stored figure (rank, bounds, growth, groups, fiscal year). Bounds on a
  "%" figure are percent; growth is the relative change in percent, so 9 % after 5 % is 80. New fields of the answer:
  - `formulas`: the key figure's formula, then the formula of each key figure inside it.
  - `inputs`: a list of {`company`, `figure`, `value`, `unit`, `period_end`}, when the table has at most 5 companies, else empty; of a growth also those of
    the start year, of a key figure over or under a stored figure also that one. A figure of an earlier year than the newest one shown carries its
    year: "Equity 2024".
  - `why_no_value`: {company name: {`reason`, `figure`}} for the companies listed in `companies_without_value`, unless the
    key figure itself has a value and only the ratio has none; for a growth without a positive start `figure` is that start: "Net margin 2024". `figure` is the name of the
    missing figure or of the divisor: "Equity"; for an average that is too small "average Equity"; for invested capital "Equity + Total debt".
- `POST /api/semantic/query/facts`: a key figure id gives one row per fiscal year.
- `GET /api/semantic/metrics`: the 20 are listed with `source_kind` "formula" and their `formula`.
- Ask: common questions ("What is Apple's EBITDA margin?", "Eigenkapitalrendite von Microsoft") are answered without a model. The text ends
  with a paragraph "Formula: … With, in USD million: …" for one company and "Formula: …" for several, in German "Formel: … Eingesetzt, in Mio. USD: …". For a
  named company without a value the text says why, then the formula: "No value for <company> (<reason>).", "Kein Wert für <company> (<reason>).". The
  reasons are "<figure> is not stored" / "<figure> ist nicht gespeichert", "… is stored only from another source than the rest" / "… ist nur aus einer anderen
  Quelle gespeichert als die übrigen Werte", "… is zero or less" / "… ist null oder negativ", "… is almost zero" /
  "… ist fast null", "… is not a usual value in that year" / "… ist in diesem Jahr kein üblicher Wert", "the inputs are stored in different
  units" / "die Eingangswerte haben verschiedene Einheiten". Where a model
  wrote the text and left the formula out, a line "Formula: …" stands under the table or the bars. Where a question about named companies finds no value at all, no empty table stands under the text.

### Four more figures from SEC company facts

`arp db companies load-sec` also loads income before tax, interest expense, total debt and net debt. Rules, in `sec_debt.py` and
`sec_tags.py`:

- **Total debt** adds long-term debt and the short-term part once, by what the tags say they cover. Operating leases are not debt. Where a figure has
  several tags the first that is not zero counts; for the part due within one year the larger one. "Part due" is that part, "whole" is long-term debt
  with its current part. In this order:
  1. Long-term debt due after one year is tagged, and `DebtCurrent` or the part due, or no whole is: that debt plus `DebtCurrent`, else plus the part due and
     borrowings, whichever are tagged. The whole is ignored when it is more than 5 % below the debt due after one year (Arthur J. Gallagher).
  2. The whole, plus borrowings. Where no part due is tagged and the whole less the debt due after one year is within 1 % of the borrowings, they are that
     part and are not added (T-Mobile US).
  3. `DebtLongtermAndShorttermCombinedAmount`.
  Borrowings within 1 % of the part due are the same line tagged twice and count once (Intercontinental Exchange). A `DebtCurrent` more than 5 % below
  the part due is ignored when no borrowings are tagged (Dollar Tree). There is **no figure** when
  - the part due and borrowings are both tagged and `DebtCurrent` differs by more than 5 % from their sum and from the borrowings alone;
  - in rule 1 neither `DebtCurrent` nor the part due is tagged and the maturity table names more than 5 % of the total for the next twelve months (Caterpillar);
  - in rule 1 the whole is more than 5 % above the debt due after one year plus the part due (plus `DebtCurrent` where the part due is not tagged) (Lyft);
  - in rule 1 the part due and borrowings are tagged, and the debt due after one year plus the part due is more than 5 % above the whole: the part due may
    hold the borrowings (Parker-Hannifin);
  - in rule 2 the part due, the next twelve months of the maturity table or `DebtCurrent` less borrowings is more than 5 % of the whole, unless every total the
    notes give (the maturity table when all six lines are tagged, `DebtInstrumentCarryingAmount`) is within 5 % of the whole and nearer to it than to
    the whole plus that part (Tesla, Adobe);
  - `DebtLongtermAndShorttermCombinedAmount` is more than 5 % above the result, or the full maturity table more than 20 %;
  - no short-term debt is tagged, and `NotesPayableCurrent` or `NotesPayable` is between 5 % and half of the result and not the part due (Consolidated Edison);
  - only short-term debt is tagged, or the debt is more than 1 % above all liabilities.
- **Net debt** is total debt less cash and short-term investments. It may be negative. When the filing holds securities and does not tag how
  many are short-term (NVIDIA), there is no figure.
- **Interest expense**: a negative one is no figure. Below 0.2 % of total debt it is no figure (TSMC tags the interest on its leases only); without a total,
  the largest amount under any debt tag counts instead, at most total liabilities, or total assets where those are not tagged. IFRS
  "finance costs" are not used, because they can hold losses on shares (SAP).
- Interest, income before tax and the two parts of depreciation never add a fiscal year: a year counts when another figure states it.
- **Depreciation and amortization**: a filer that tags the two parts and no total gets their sum (Nucor).

Where two tags stand for one figure, the first that is tagged counts, for debt and short-term investments the first that is not zero. us-gaap tags:

| Figure | Tags |
|---|---|
| Income before tax | `IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`, `IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments` |
| Interest expense | `InterestExpense`, `InterestExpenseNonoperating`, `InterestAndDebtExpense`, `InterestExpenseDebt` |
| Long-term debt due after one year | `LongTermDebtNoncurrent`, `LongTermDebtAndCapitalLeaseObligations` |
| … due within one year | `LongTermDebtCurrent`, `LongTermDebtAndCapitalLeaseObligationsCurrent` |
| Long-term debt with its current part | `LongTermDebt`, `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities` |
| Checks only: maturity table; loans; notes | `LongTermDebtMaturitiesRepaymentsOfPrincipal` + `InNextTwelveMonths`, `InYearTwo`, `InYearThree`, `InYearFour`, `InYearFive`, `AfterYearFive`; `DebtInstrumentCarryingAmount`; `NotesPayableCurrent`, `NotesPayable` |
| Short-term debt: borrowings; in total | `ShortTermBorrowings`, `CommercialPaper`; `DebtCurrent` |
| All debt, used when no long-term debt is tagged | `DebtLongtermAndShorttermCombinedAmount` |
| Short-term investments | `ShortTermInvestments`, `MarketableSecuritiesCurrent`, `AvailableForSaleSecuritiesDebtSecuritiesCurrent`, `DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent`, `OtherShortTermInvestments` |
| Securities of any term | `AvailableForSaleSecuritiesDebtSecurities` (counts when above 5 % of current assets) |
| Depreciation in two parts | `Depreciation` + `AmortizationOfIntangibleAssets` |

ifrs-full tags: income before tax `ProfitLossBeforeTax`; interest expense `InterestExpense`, `InterestExpenseOnBorrowings`; total debt `Borrowings`, else
`LongtermBorrowings` or `NoncurrentPortionOfNoncurrentBorrowings` plus `CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings`, or plus
`ShorttermBorrowings` and `CurrentPortionOfLongtermBorrowings`; the last two count once when they
are within 1 % of each other. There is no figure when `Borrowings` is more than 5 % below the sum of those long-term and short-term tags (GSK, Diageo: it is net of cash
or leaves a part out), or when bonds with a tag of their own are above the result (TSMC, Telefónica): `BondsIssued`, `NotesAndDebenturesIssued`, or the sum of
their non-current part (`NoncurrentPortionOfNoncurrentBondsIssued`, `NoncurrentPortionOfNoncurrentNotesAndDebenturesIssued`) and current part
(`CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued`, `CurrentNotesAndDebenturesIssuedAndCurrentPortionOfNoncurrentNotesAndDebenturesIssued`). Under IFRS some
filers' `Borrowings` hold their leases (AstraZeneca) and others' do not (Unilever, BP), so these figures are not fully comparable. Short-term investments: `ShorttermDepositsNotClassifiedAsCashEquivalents`,
`CurrentInvestments`.

`GET /api/companies/{ref}/sec/figures` accepts and lists the four as well. The company page keeps its 26 figures; only the values of net debt and of
depreciation change there.

This replaces decision 4 of `sec-company-data` for net debt: the loaded net debt takes the place of the imported one, and where the tags
give none, the imported one stays. A dry run over 4,140 filers gave a value for 2024 or later to 3,609 (income before tax), 2,571
(interest expense), 2,388 (total debt) and 2,077 (net debt); it changes the imported net debt of 263 companies.

The load of real data is not part of the merge. It has a dry run whose differences the owner sees and approves first.

## Not in this spec

Prices, multiples and valuation; adjusted figures; quarterly figures; key figures for portfolios; key figures on the company page; a screen on which
people write their own formulas; any model run.

## Acceptance

Every `holdout` row loads made-up company facts through the stand-in for SEC with `arp db companies load-sec`, then calls the API. "Base company" is a
US filer with these values for the fiscal year to 2025-12-31, in USD million: revenue 1,000, gross profit 400, operating income 150, depreciation
and amortization 50, net income 90, income tax 30, income before tax 120, interest expense 30, R&D 60, operating cash flow 115, capex 70,
dividends paid 27, equity 500, total assets 1,100, total liabilities 600, current assets 300, current liabilities 200, cash 150, long-term debt
due after one year 230, long-term debt due within one year 20; and for the fiscal year to 2024-12-31: revenue 900, equity 400, total assets 900,
long-term debt due after one year 350, cash 100. A row that names only some values has a revenue of 1,000 for each of its fiscal years and total
assets of 1,100 beside them (SEC's answer needs a value with a start date to know the year).

"→ <figure>" means: run `load-sec`, then `POST /api/semantic/query/companies` with `columns` [{"metric": "<figure>"}] and the company's id in
`company_ids`; the value stands in the one row, in USD million where the figure is an amount. "No value" means: status 200, `rows` is [], the company is
in `companies_without_value`. Wherever a stored figure is asked, a second company has that figure stored, else the metric is not known (422).

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | the base company | `POST /api/semantic/query/companies` once per key figure, with `columns` [{"metric": "<id>"}] and `company_ids` | gross margin 40, EBITDA 200, EBITDA margin 20, EBIT margin 15, net margin 9, free cash flow margin 4.5, R&D ratio 6, capex ratio 7, tax rate 25, return on equity 20, return on assets 9, return on invested capital 15, debt to equity 50, equity ratio 45.45 (± 0.01), net debt to EBITDA 0.5, interest cover 5, current ratio 1.5, cash conversion 50, payout ratio 30, asset turnover 1 | holdout |
| AC-2 | the base company | the same request for `ebitda_margin` | `formulas` is ["EBITDA margin = EBITDA / Revenue", "EBITDA = Operating income + Depreciation and amortization"] | holdout |
| AC-3 | the base company | the same request for `roe` | `inputs` holds Net income 90, Equity 500 (2025-12-31) and Equity 2024 400 (2024-12-31), all "USD million" | holdout |
| AC-4 | the base company without interest expense | → `interest_cover` | no value; `why_no_value` for the company is reason "missing", figure "Interest expense" | holdout |
| AC-5 | the base company with net income -5 | → `payout_ratio` | no value; reason "not_positive", figure "Net income" | holdout |
| AC-6 | the base company with equity 1 at 2025-12-31 | → `debt_to_equity` | no value; reason "too_small", figure "Equity" | holdout |
| AC-7 | the base company with income tax 90 | → `roic` | no value; reason "out_of_range", figure "Effective tax rate" | holdout |
| AC-8 | equity 500 at 2023-12-31, 400 at 2024-12-31 and -390 at 2025-12-31; net income 90 for 2024 and 2025 | → `roe` | no value; reason "not_positive", figure "Equity" | holdout |
| AC-9 | as AC-8 | → `roe` with `fiscal_year` 2024 | 20 | holdout |
| AC-10 | net income from one source and revenue from another source only | `net_margin` | no value | unit |
| AC-11 | net income in USD and revenue in EUR from one source | `net_margin` | no value; reason "different_units" | unit |
| AC-12 | two companies with net margins 20 and 9 | rank by `net_margin` without `company_ids`, `limit` 200 | both are in `rows`; the one with 20 has the smaller `rank` | holdout |
| AC-13 | the base company, with revenue 1,000 and net income 50 for 2024 | `load-sec`, then `POST /api/semantic/query/facts` with `field_ids` ["net_margin"] and `company_ids` | two rows: 9 for 2025-12-31 and 5 for 2024-12-31 | holdout |
| AC-14 | any database | `GET /api/semantic/metrics` | the 20 ids of the table above, each with `source_kind` "formula" and a `formula` that is not empty | holdout |
| AC-15 | `LongTermDebtNoncurrent` 80, `LongTermDebtCurrent` 10, `CommercialPaper` 5 | → Total debt | 95 | holdout |
| AC-16 | `LongTermDebt` 90, `LongTermDebtNoncurrent` 80, `LongTermDebtCurrent` 10 | → Total debt | 90 | holdout |
| AC-17 | `LongTermDebtNoncurrent` 80, `DebtCurrent` 40, `LongTermDebtCurrent` 10, `CommercialPaper` 5 | → Total debt | no value | holdout |
| AC-30 | as AC-17 with `DebtCurrent` 15 | → Total debt | 95 | holdout |
| AC-31 | `CommercialPaper` 5 and no other debt | → Total debt | no value | holdout |
| AC-32 | `DebtLongtermAndShorttermCombinedAmount` 90 and no other debt | → Total debt | 90 | holdout |
| AC-47 | `LongTermDebt` 66, `DebtCurrent` 16 | → Total debt | no value | holdout |
| AC-48 | `LongTermDebtNoncurrent` 24, `LongTermDebtCurrent` 10, `DebtCurrent` 0, `LongTermDebt` 34 | → Total debt | 34 | holdout |
| AC-49 | `LongTermDebtNoncurrent` 307, `ShortTermBorrowings` 55, `LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths` 71 | → Total debt | no value | holdout |
| AC-50 | `LongTermDebtNoncurrent` 57, `LongTermDebtCurrent` 4, `LongTermDebt` 100 | → Total debt | no value | holdout |
| AC-51 | `LongTermDebtNoncurrent` 68, `LongTermDebtCurrent` 18, `CommercialPaper` 10, `LongTermDebt` 75 | → Total debt | no value | holdout |
| AC-56 | `LongTermDebtNoncurrent` 173, `LongTermDebtCurrent` 30, `ShortTermBorrowings` 30, `LongTermDebt` 203 | → Total debt | 203 | holdout |
| AC-57 | `LongTermDebtNoncurrent` 127, `LongTermDebt` 2 | → Total debt | 127 | holdout |
| AC-58 | `LongTermDebtNoncurrent` 38, `LongTermDebtCurrent` 0, `LongTermDebtAndCapitalLeaseObligationsCurrent` 12 | → Total debt | 50 | holdout |
| AC-59 | `LongTermDebt` 41, `LongTermDebtCurrent` 15, `DebtCurrent` 15, `DebtInstrumentCarryingAmount` 56 | → Total debt | no value | holdout |
| AC-60 | as AC-59 with `DebtInstrumentCarryingAmount` 41 | → Total debt | 41 | holdout |
| AC-61 | `LongTermDebtNoncurrent` 80, `LongTermDebtCurrent` 10, `DebtLongtermAndShorttermCombinedAmount` 100 | → Total debt | no value | holdout |
| AC-62 | `LongTermDebtNoncurrent` 80, `LongTermDebtCurrent` 10, `NotesPayable` 8 | → Total debt | no value | holdout |
| AC-65 | `LongTermDebt` 783, `LongTermDebtNoncurrent` 742, `ShortTermBorrowings` 41 | → Total debt | 783 | holdout |
| AC-66 | `LongTermDebt` 800, `LongTermDebtNoncurrent` 740, `ShortTermBorrowings` 65 | → Total debt | 865 | holdout |
| AC-63 | a 20-F (ifrs-full) with `Borrowings` 145, `LongtermBorrowings` 147, `ShorttermBorrowings` 30 | → Total debt | no value | holdout |
| AC-64 | a 20-F (ifrs-full) with `LongtermBorrowings` 32, `CurrentPortionOfLongtermBorrowings` 60, `NoncurrentPortionOfNoncurrentBondsIssued` 927 | → Total debt | no value | holdout |
| AC-52 | the base company with interest expense 30 for 2024 and none for 2025, operating income 90 for 2024 | `columns` EBIT margin and interest cover | `inputs`: Operating income 150, Revenue 1,000, "Operating income 2024" 90, "Interest expense 2024" 30 | holdout |
| AC-53 | as AC-13 | `net_margin` with `growth_years` 1 | `inputs`: Net income 90, Revenue 1,000, "Net income 2024" 50, "Revenue 2024" 1,000 | holdout |
| AC-54 | the base company without cash and with an imported net debt of 100 for 2025 | → `leverage` | no value; reason "other_source", figure "Net debt" | holdout |
| AC-55 | net income 90 for 2025 and -50 for 2024, revenue 1,000 each, total assets only for 2023 | `net_margin` with `growth_years` 1 | no value; reason "not_positive", figure "Net margin 2024" | unit |
| AC-33 | `LongTermDebt` 90, `Liabilities` 80 | → Total debt | no value | holdout |
| AC-18 | `LongTermDebt` 90, `CashAndCashEquivalentsAtCarryingValue` 40, `MarketableSecuritiesCurrent` 70 | → Net debt | -20 | holdout |
| AC-19 | `LongTermDebt` 90, `CashAndCashEquivalentsAtCarryingValue` 40, `AssetsCurrent` 100, `AvailableForSaleSecuritiesDebtSecurities` 50; no imported net debt | → Net debt | no value | holdout |
| AC-20 | an imported net debt of 700 for 2025, and the figures of AC-18 at SEC | `load-sec --dry-run <file>` | the file has a row for `net_debt` 2025 with 700 before and -20 after; the company page still shows 700 | holdout |
| AC-21 | as AC-20 | `load-sec`, then `GET /api/companies/{ref}/ledger?tab=finances` | net debt 2025 is -20 with source "SEC company facts" | holdout |
| AC-22 | an imported net debt of 700 for 2025 and SEC facts without any debt tag | the same | net debt 2025 is still 700 | holdout |
| AC-23 | `LongTermDebt` 90 and `InterestExpense` 0.1 | → Interest expense | no value | holdout |
| AC-34 | `InterestExpense` -3 | → Interest expense | no value | holdout |
| AC-35 | a 20-F with `FinanceCosts` 50 (ifrs-full) and no interest tag | → Interest expense | no value | holdout |
| AC-24 | `Depreciation` 11 and `AmortizationOfIntangibleAssets` 2, no total | → Depreciation and amortization | 13 | holdout |
| AC-36 | the base company | `GET /api/companies/{ref}/sec/figures?metric=total_debt&year=2025` | one figure, 250,000,000 `USD`, `found` | holdout |
| AC-37 | the base company without the equity of 2024 | → `roe` | no value; reason "missing", figure "Equity" | holdout |
| AC-38 | the base company with interest expense 1 and no debt | → `interest_cover` | 150 | holdout |
| AC-39 | one input of a lower trust tier than the others | `net_margin` | the value has the lower tier: with a floor above it there is no value | unit |
| AC-40 | revenue 1,000 of the company and 400 of one segment | `net_margin` with net income 90 | 9 | unit |
| AC-41 | two companies with net margins 20 and 9 | `net_margin` with `min` 10 and both `company_ids` | one row, 20 | holdout |
| AC-42 | as AC-13 | `net_margin` with `growth_years` 1 | 80, unit "%" | holdout |
| AC-43 | six companies with a net margin | `net_margin` with all six `company_ids` | six rows; `inputs` is [] | unit |
| AC-25 | a stored company with a return on invested capital of 15 | ask "What is the ROIC of <company>?" with known questions on | answered without a model; the text starts "<company>: Return on invested capital 15%, fiscal year to 2025-12-31." and holds the formula and every input | unit |
| AC-26 | equity 500 and total assets 1,100 | ask "Wie hoch ist die Eigenkapitalquote von <company>?" | "Equity ratio 45,45 %", then "Formel: Equity ratio = Equity / Total assets. Eingesetzt, in Mio. USD: Equity 500; Total assets 1.100." | unit |
| AC-44 | a stored company | ask "<word> of <company>" with each name and each word under "Also called" | the read asks for the key figure of that line | unit |
| AC-46 | the base company without interest expense | ask "Interest cover of <company>" | the text starts "No value for <company> (Interest expense is not stored)." and ends with the formula | unit |
| AC-27 | a stored answer with a key figure whose text does not hold the formula | open it | one line "Formula: …" under the table or the bars; no such line when the text holds the formula | unit |
| AC-45 | a new company "Zentrix Steel Corp" (no other name starts with "Zentrix") with the base company's figures, stored through `load-sec`; the app runs with `ARP_AGENT_KNOWN_QUESTIONS` on and without `ARP_STANDINS_DIR` or a model | on the Ask page type "What is Zentrix's EBITDA margin?", send, reload, open the chat | before and after the reload: "EBITDA margin 20%, fiscal year to 2025-12-31." and "Formula: EBITDA margin = EBITDA / Revenue; EBITDA = Operating income + Depreciation and amortization. With, in USD million: Operating income 150; Depreciation and amortization 50; Revenue 1,000." | holdout |
| AC-28 | as AC-45, 1440 px dark and 390 px light | ask for the EBITDA margin, then for the interest cover of a second company without interest expense | each formula readable in full, for the second company also "(Interest expense is not stored)", no overlap, no console error | evaluator |
| AC-29 | the base company | `columns` [{"metric": "Net income", "divided_by": "Revenue"}] and its `company_ids` | one row with 9 and unit "%"; `formulas` is [] | holdout |

Must not change: a ratio the caller builds with `divided_by` (AC-29). In the load, every figure other than net debt, depreciation and the four new
ones stays as it is (the existing tests of `sec-company-data` and `sec-us-companies`).

Supersedes in `sec-company-data`: decision 4 and AC-37, both only for net debt where the SEC facts tag debt. In `sec-us-companies`: "all 26 metrics" is now
30 for `load-sec` and `/sec/figures`.
