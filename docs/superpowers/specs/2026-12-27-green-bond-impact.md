# Impact of a list of green bonds

Spec: `green-bond-impact` · Date: 2026-12-27 · Status: written after the prototype. The owner clicked through the prototype and the report and asked for it on `main` on 2026-12-27.

Builds on the Green Bonds project of `argus-project-screens`; none of that spec's rows is retired.

## Goal

For the green bonds of a portfolio on a date, ARP says what the issuers report as avoided CO2, renewable energy and energy saved, how much of it belongs to the nominal held, and what is missing and why. A saved result can be opened again years later, checked by a person, released, and turned into one report for investors. New lists and new bonds run through the same steps.

## Decisions

1. **Pro rata.** A bond takes the part of a reported figure that its nominal is of the amount the report relates to. This holds for reports on one bond, on an issue year and on all green bonds of an issuer. Together the bonds of a report get at most the whole figure; where ARP has no exchange rate for one of them, the figure is marked as doubtful.
2. **Older bonds do not count.** A report that covers only earlier bonds of the issuer gives a newer bond no figure.
3. **Never an invented value.** A missing figure is a state with its reason, never zero and never estimated from money. Every figure that ARP keeps out names a rule of the rulebook (`rulebook.py`); one that a person left out keeps the person's reason.
4. **Versions, not changes.** A corrected figure is a new version. What a person decided about a figure in ARP stands when the same package comes in again, and gives way when the package itself brings something new. A stored list is never changed. A saved result keeps its inputs.
5. **The conservative estimate only lowers.** It stands beside the reported total and is never above it.
6. **People release.** Confirmed first are: 95 % of the avoided tonnes, a tonne only together with the statements about its figure (stage, financed part, country); every assignment of a counted report to its bond; every figure, use, region and quote of the ten largest positions; 95 % of each sum the report shows over all bonds (uses, regions, EU Taxonomy, every other measure); kind and date of every counted document. A result whose list, reports or figures have changed since it was saved is not released. Another person than the one who saved the result releases it.
7. **The report invents nothing.** It holds only what the saved result, its inputs and the rules hold. The same saved result gives the same file, byte for byte. So a draft names only what was open when the result was saved. The report of a released result is stored at the release and never changes, also when ARP changes.
8. **Holdings need the right.** Every path below `/api/argus/green-bonds` answers 403 without the grant `holdings_reader`; the project then shows the pages it had before lists existed.
9. **No data in the repository.** Lists, figures, quotes and report files come in as a package. Tests use invented data.

## Parts

- **Calculation** (`arp/domains/argus/green_bonds/`, revisions 0050 and 0051, `risk:high`): package import, dated lists, calculation, comparison of two lists, rules, criteria of ICMA and the EU standard, EU Taxonomy levels, environmental goals, stages, estimate, sign-off, Excel file, file for auditors, investor report.
- **Pages**: Overview, Results (by bond, changes, saved results), a bond, Check figures, Add a list.
- **Reading**: the preset `sch_green_bond_report` and, in `arp/extraction/`, tables by position, text of scanned pages, a second look at figures nobody read, units and currencies of such reports.
- **Calibration agent** (`arp/domains/argus/projects/`): compares a run with checked values, names the cause of each error, learns stop words and page words, and proposes changes. Held-out values never enter what it learns from.
- **Search for new reports**: off by default; only names of issuers leave ARP.

## Data used by the rows

Package A, invented. `A(1,000)` below means this file:

```json
{"bonds": [{"isin": "XS9990000010", "name": "Alpha 2030", "issuer": "Alpha", "currency": "EUR", "coupon_pct": 4, "issue_size": 100000000}],
 "pools": [{"pool_id": "alpha-1", "issuer": "Alpha", "name": "Alpha report", "level": "bond", "bonds": [{"isin": "XS9990000010", "relation": "covers"}]}],
 "figures": [{"ref": "alpha-1-1", "pool_id": "alpha-1", "field": "ghg_avoided", "value": 1000, "unit": "tCO2e", "yearly": true, "whole_project": false,
   "allocated_amount": 100000000, "reference_amount": 100000000, "reference_currency": "EUR", "document": "alpha.pdf", "page": 7, "quote": "1,000 t"}],
 "documents": [],
 "lists": [{"portfolio_id": "P", "portfolio": "Fund P", "as_of_date": "2026-06-30", "volume_eur": 20000000,
   "positions": [{"isin": "XS9990000010", "nominal": 10000000, "market_value_eur": 10000000}]}]}
```

- Every part may be left out. A row that shares its database with others uses its own `portfolio_id`, `pool_id`, `ref` and issuer.
- All users of the rows below have the grant `holdings_reader` unless a row says otherwise: in the browser stack these are `t_monitor1` (analyst), `t_approver1` and `t_approver2`. `t_analyst1` has it not.
- Import: `arp green-bonds import <file>`. With sign-in on, the command needs `ARP_CLI_TOKEN` of an analyst.
- "The impact" is `GET /api/argus/green-bonds/impact?portfolio_id=P&as_of_date=2026-06-30`. Other paths below start with `/api/argus/green-bonds` too. A bond's `security_id` is in the impact.
- `POST /calculations` takes `{"portfolio_id": "P", "as_of_date": "2026-06-30"}` and answers `calculation_id`. `GET /figures?portfolio_id=P&as_of_date=2026-06-30` lists figures with their `figure_id`; `POST /figures/{figure_id}/check` with `{}` confirms one. `POST /bonds/{security_id}/reports/{pool_id}/confirm` confirms an assignment.
- `POST /lists` is a form: `portfolio`, `portfolio_id`, `as_of_date`, `volume_eur`, `file`. The CSV has the header `ISIN;Name;Issuer;Currency;Nominal;Market value EUR`.
- "Everything confirmed" means: every figure of `GET /figures` and the assignment confirmed, `{"documents": [{"document": "alpha.pdf", "kind": "report", "dated": "2026-04"}]}` imported, and only then the result saved. A result saved before a change of its list, reports or figures cannot be released any more.

## Out of scope

Impact of bonds without a figure, carbon accounting of the issuers, a scheduled load of prices or lists, an approval by Legal or Compliance of the report's wording. The accuracy of reading reports with a model: no measured threshold is part of this change; the preset and the calibration agent are the means to reach one.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | no Green Bonds data, no company named Alpha | import A(1,000) | output `1 issuers, 1 bonds, 1 pools, 1 figures, 0 documents, 1 lists added` | holdout |
| AC-2 | AC-1 | import A(1,000) again | output `0 issuers, 0 bonds, 0 pools, 0 figures, 0 documents, 0 lists added` | holdout |
| AC-3 | A(1,000) | the impact | `totals.ghg_avoided` has `amount` 100 and `per_million` 5 | holdout |
| AC-4 | A plus figures `re_generation` 5,000 MWh and `energy_savings` 2,000 MWh, all else as in the first figure | the impact | the totals of these measures are 500 and 200 | holdout |
| AC-5 | one report (`level` `portfolio`, 1,000 t for EUR 100m) that covers two bonds, each issued and held with 100m | the impact | the two bonds together have 1,000 | holdout |
| AC-6 | A(1,000), then the same file with 2,000 | the impact | 200 | holdout |
| AC-7 | AC-6 | table `impact_figures` | version 1 with 1000 and version 2 with 2000 | holdout |
| AC-8 | A stored | SQL `UPDATE impact_figures SET value = 1` | the database refuses it; the message has `only takes new rows` | holdout |
| AC-9 | A stored | import A with `nominal` 11,000,000 | exit code 1; the message has `A stored list is never changed` | holdout |
| AC-10 | a file whose list names an ISIN that is neither in the file nor in ARP | import | exit code 1; the message names the ISIN; `GET /portfolios` has no portfolio with the file's id | holdout |
| AC-11 | A with `relation` `older_bond` | the impact | total 0; the bond's `state` is `older_bond_only` | holdout |
| AC-12 | A with `whole_project` true | the impact | total 0; `derived` has one line with `kind` `upper_limit` and `amount` 100 | holdout |
| AC-13 | AC-12 | `GET /bonds/{security_id}` | the figure's `rule.number` is 3 | holdout |
| AC-14 | A without figures | the impact | total 0; the bond's `state` is `not_reported` | holdout |
| AC-15 | A stored | `POST /lists` for 2026-12-31, volume 30,000,000: Alpha with nominal and value 20,000,000, a new bond Beta (XS9990000028, EUR) with 5,000,000 | 201; `new_bonds` is 1 | holdout |
| AC-16 | AC-15 | the impact on 2026-12-31 | 200 | holdout |
| AC-17 | AC-15 | `GET /changes?portfolio_id=P&before=2026-06-30&after=2026-12-31` | Alpha is `changed` with `avoided_after` 200; Beta is `new` with `state` `not_read` | holdout |
| AC-18 | A stored | `POST /lists` with the ISIN XS9990000011 | 422; `detail` has `wrong check digit` | holdout |
| AC-19 | A saved as a result, then the figure corrected to 2,000 | `GET /calculations/{id}` | `same_again` true and `avoided` 100 | holdout |
| AC-20 | A saved, nothing confirmed | `GET /calculations/{id}/release` | `missing` has four entries; the first has `95 % are needed` | holdout |
| AC-21 | AC-20 | an approver who did not save it: `POST /calculations/{id}/release` | 422 | holdout |
| AC-22 | everything confirmed, saved by an approver without the right to approve own work | the same person: `POST .../release` | 409 | holdout |
| AC-23 | AC-22 | an analyst: `POST .../release` | 403 | holdout |
| AC-24 | AC-22 | another approver: `POST .../release` | 204 | holdout |
| AC-25 | AC-24 | a second `POST .../release` | 409 | holdout |
| AC-26 | AC-20 | `GET /calculations/{id}/report` | 200, HTML; it has `Draft, not released` and `100 t` | holdout |
| AC-27 | AC-26 | import a date for `alpha.pdf`, confirm the assignment, correct the figure; then the report again | the same bytes as before | holdout |
| AC-28 | AC-24 | the report | it has `Released on` and no `Draft` | holdout |
| AC-29 | AC-28 | import A with 2,000 t and another date for `alpha.pdf`; then the report again | the same bytes as before | holdout |
| AC-30 | A saved | the report's section `How far it has happened` | `100.0 %` beside `Mixed or not stated` | holdout |
| AC-31 | A plus a `report_statement` whose quote has `<b>wind</b>` | the report | the quote stands word for word as text; the page has no such element | unit |
| AC-32 | A whose figure a reader left out with a reason in their own words | the report | the reader's words are not in the file | unit |
| AC-33 | A stored | `arp green-bonds estimate P 2026-06-30` | `reported 100 t a year`, step `open_points` -100, `Standard: 0 t a year`: nothing in the report says the figure is the financed part | holdout |
| AC-34 | any figures and any settings | the estimate | no step raises the amount; reported less all steps is the estimate | unit |
| AC-35 | A stored | `GET /impact/workbook` | an Excel file; the cell with the total of avoided CO2 holds a formula | holdout |
| AC-36 | a fresh start | `GET /report-finds/schedule` | `enabled` is false | holdout |
| AC-37 | issuers without a current report | the search runs | a question to the search engine has the issuer's name and no portfolio, nominal or ISIN | unit |
| AC-38 | an Argus project with checked values, some held out | an analysis | no held-out value is in the findings book or in what a model is asked | unit |
| AC-39 | an Argus project with checked values | `POST /api/argus/projects/{id}/calibration` without `wording` | no model is called | unit |
| AC-40 | A stored, an analyst on `#/argus/projects/green-bonds` | click `Save result`, open Results, `Saved results`, reload | one row for 30 Jun 2026 with 100 and the button `Draft` | holdout |
| AC-41 | A stored, an analyst on the overview | open the bond Alpha 2030, reload | the figure 1,000, page 7 and the quote `1,000 t` are shown | holdout |
| AC-42 | A stored, an analyst on Results, `Check figures` | confirm the figure, reload | the figure is shown as confirmed by this person | holdout |
| AC-43 | everything confirmed and saved, another approver on `Saved results` | release it, reload | the row shows the release and the button `Report` | holdout |
| AC-44 | the pages of AC-40 to AC-43 and the report, 390 px wide, dark and light | look at each | the page is not wider than the window; no error in the console | evaluator |
| AC-45 | no dated list in ARP | `#/argus/projects/green-bonds` | the overview of `argus-project-screens` | evaluator |
| AC-46 | a database at revision 0049 with data | `arp db upgrade`, twice | revision `0051_green_bond_sign_off`; the second run changes nothing | unit |
| AC-47 | the golden sets of today | `arp golden-set run` | exit code 0 | golden |

| AC-53 | everything confirmed and saved, then A imported with 2,000 t | another approver: `POST .../release` | 422; `detail` has `changed since this result was saved` | holdout |
| AC-54 | A stored, a person answered the figure with `{"value": 500}` | import A(1,000) again | `0 figures`; the impact stays 50 | holdout |
| AC-55 | AC-54 | import A with 700 | the impact is 70; the figure is unconfirmed | holdout |
| AC-56 | A with `value` `NaN` (or `Infinity`) | import | exit code 1; nothing is stored | holdout |
| AC-57 | A stored | `POST /lists` with `volume_eur` `nan` | 422 | holdout |
| AC-58 | an analyst without `holdings_reader` | `GET /portfolios`, the impact, `GET /figures` | 403 each | holdout |
| AC-59 | A plus `use_of_proceeds` (category `Green Building`, 100,000,000 EUR), the CO2 figure, assignment and document confirmed, saved | `GET /calculations/{id}/release` | `missing` has one entry; it starts with `Nobody has compared 1 of 2` | holdout |
| AC-60 | A plus an `impact_stage` `realised` whose `category` is `alpha-1-1`; only the CO2 figure confirmed, saved | `GET /calculations/{id}/release` | the first entry has `confirmed 0 %` | holdout |
| AC-61 | A stored in EUR | import A with `currency` `USD` for the same ISIN | exit code 1; the message has `ARP holds the bond` | holdout |
| AC-62 | a user without `holdings_reader` | `#/argus/projects/green-bonds` | the overview of `argus-project-screens`, with the line `Lists of bonds show holdings` | evaluator |
| AC-64 | A plus two uses and two regions of 50 % each | a person rejects one use and one region | the other use and the other region stay at 50 %, also in the EU Taxonomy and the criteria; the rest is not stated | unit |

State rules, in `backend/tests/state_models/test_green_bond_results.py`; each holds after any sequence of correcting, assigning, confirming, saving and releasing:

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-48 | a released result | any sequence | G1: it is never released a second time | unit |
| AC-49 | two people | any sequence | G2: nobody without the right to approve own work releases a result they saved | unit |
| AC-50 | a stored version of a figure | any sequence | G3: its value never changes | unit |
| AC-51 | a confirmed assignment | the report is assigned to the bond in another way | G4: the assignment is not confirmed any more | unit |
| AC-52 | a saved result | any sequence but its own release | G5: its report stays the same file | unit |
| AC-63 | a saved result | any sequence | G6: it is never released after its figures or reports have changed | unit |

Must not change: the rows of `argus-project-screens` (AC-45) and of the golden sets (AC-47).
