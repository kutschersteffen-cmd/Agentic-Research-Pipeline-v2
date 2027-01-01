# Count and hand over fields with several rows per company

Status: Approved by the owner on 2027-01-01 (head 03d08f10)
Slug: `gaps-and-handover-of-rows`
Risk: `risk:normal` (no DDL, no stored document changes)
Size: `S`, one PR.

## Summary

Some fields have several rows per company: one per AI use, risk, supplier, green bond or segment. An Argus project lets a person approve these rows, but the list of what is missing (`list_gaps`) and the hand-over to the Data Hub leave them out. And a value whose row names no period lands in the year before the run, not in the year of the report. In a real test on 1 January 2027 (five reports, the AI schema) a person's 156 approved values became `2 values ready to hand over`. After this change both count and hand over every approved row, in the year of the report.

It extends the specs `task-files` (decision 7), `argus-project-screens` (decision 11), `data-hub` (decision 27) and the year rule of `desk-uploads-ledger`.

## Words

- **Row field**: a field with at least one *row*, for the company in question.
- **Row**: a stored value whose `basis` starts with one of `LIST_ITEM_BASES` (`arp/schemas/review.py`), such as `object:` or `segment:`. Every other value is a *single value*.

## Decisions

1. **The year of a value without a period.** Today: the reporting year of the flow that started the run, else the year before the run. New, between the two: the year that most values of the same company in the same run name as their period end, the newer on a tie, leaving out years after the year the run was created. All stored values count here, single ones and rows. It holds wherever `arp/argus/ledger_grid.py` gives a year, so for calculations too. Nothing stored changes.
2. **Which rows stand.** For a company, field, year and basis at most one row stands. A settled one (approved, corrected, or confirmed as not disclosed) comes before an undecided one, whatever run it is from; among settled ones the one decided last, among undecided ones the one of the newer run; then the one with the latest period end. A row a person rejected for another reason than `not_disclosed` never stands and is left out before choosing. An undecided row stands only if it comes from the newest run that has a row of this field for the company in any year. All bases of `LIST_ITEM_BASES` count, not only the two `ledger_grid.py` scans today.
3. **Gaps.** Each standing row of the year counts one by itself: `ready` when a person approved it with a value, else `waiting`, `not_approved` or `not_disclosed`, with the meanings they have today. An undecided row without a value that waits for nobody is not counted. A field with at least one standing row in the year is never `nothing_found`, and its single value without a value is not counted. A field without a standing row in the year counts as today.
4. **Year of the project.** Where the matrix, a dataset or `list_gaps` takes the project's default year and today's rule (single values, then calculated values) gives none, it is the year with the most standing rows that hold a value or are confirmed as not disclosed, the newer on a tie. `GET .../results` and the calculations keep today's rule.
5. **Hand-over.** A dataset also holds the standing rows of its year that are approved or confirmed as not disclosed, after the single values, in the order of the project's companies, then of the schema's fields, then by `item`, then by `basis`. Every dataset value gets `item` (the object's name as printed, else the part of the basis after its first `:`; null for a single value) and `basis` (as stored; null for a single value). A field without a value that is confirmed as not disclosed as a single value is left out when it has a standing row in the year. `counts.approved` and `counts.not_disclosed` count values and rows; `counts.open` is the number of standing rows that stay behind and count under decision 3, plus the company and field pairs without a row counted under decision 3 whose single value does not go along. Versions stored before stay as they are and read with `item` and `basis` null.
6. **CSV.** A dataset with at least one row has the columns `item` and `basis` right after `reviewer`, through `csv_row`. A dataset without one keeps its header byte for byte.
7. **The server counts.** `GET /api/argus/projects/{id}/matrix` gets `hand_over`: one entry per year with something to hand over, newest first, with `year`, `approved`, `not_disclosed`, `open`, as decision 5 would count a dataset of that year now. It is for the schema asked for (`addon`) and over every year, whatever `years` says. The hand-over page offers these years and shows these counts, and its own counting goes. Preselected is `default_year` if it is in `hand_over`, else the newest entry. Without an entry the page shows no year and no counts, `No approved value yet.`, and `Hand over` disabled. The cells of the matrix stay as they are.
8. **Data Hub.** It takes the rows like every other value. `ReleasedValue` gets `item` and `basis`, null by default, so loads released before read as they are. The table of released Argus values on the company page shows `item` in muted type below the field's name.

## Non-goals

- Showing rows in the results table, the matrix cells or the results CSV. The run page shows them by object.
- Finding that two runs name the same object differently, such as `Copilot` and `GitHub Copilot`. Both stand until a person rejects one.
- Saying which answers about one object are missing, for example a risk without a measure.
- Changing which values wait for a person. That work is under way elsewhere.
- Moving values the Data Hub already has. A dataset handed over for the wrong year stays in use under that year.

## Limits

- The year of decision 1 is a rule, not a reading: a run that reads a company's reports of two years puts all its values without a period into one of them.
- Calculations read the new year too. A calculated value stored for the old year shows again only after the step runs again, and a case stays under the year it was made for.

## Tests that change on purpose

- `frontend/tests/ArgusProjectScreens.test.tsx`, AC-42 and the matrix stand-in: the counts come from `hand_over`.
- `calculation-workbench` AC-82 (the JSON differs only by `calculation`): superseded for the matrix and for datasets by `hand_over`, `item` and `basis`.

## Acceptance

Given for all rows, unless the row says otherwise: the app of `backend/scripts/e2e_stack.sh` with Postgres, `ARP_SECOND_REVIEW_SAMPLE_RATE=0`, the users of `config/users.e2e.json` (the analyst is `analyst1`), no review rules, no field that needs a second person. Project R has a released schema with the plain text field `policy` and the field `risk` of an object type, and the companies A and B. Run 1 of R is complete, was created in 2027 by no flow, and stored for A: `risk` for the objects `Bias`, `Outage` and `Privacy`, period end 2025-12-31, all three in the review queue; `policy` with a value, without a period end, in the queue. For B it stored both fields without a value, without a period end, not queued. "Gaps" is the `result` of a plan with the one step `list_gaps` of R after it ran; "hand over" is `POST /api/argus/projects/R/datasets`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | R, nothing decided | the gaps are listed | `year` 2025, `ready` 0; A has `waiting` 4 and 0 elsewhere; B has `nothing_found` 2 and 0 elsewhere | holdout |
| AC-2 | R; `policy` of A, `Bias` and `Outage` approved, `Privacy` rejected with the reason `wrong_value` | the gaps are listed | `ready` 3; B is the only company in `gaps` | holdout |
| AC-3 | R; `Bias` approved, `Outage` rejected with the reason `not_disclosed` | the gaps are listed | `ready` 1; A has `waiting` 2, `not_disclosed` 1, `nothing_found` 0 | holdout |
| AC-4 | R; all three rows of `risk` rejected with the reason `wrong_value` | the gaps are listed | A has `waiting` 1 and `nothing_found` 1 | holdout |
| AC-5 | R where `Outage` was accepted without review and nobody decided it | the gaps are listed | A has `waiting` 3 and `not_approved` 1 | holdout |
| AC-6 | R; `policy` of A approved | the matrix is read | the cell of A and `policy` has `year` 2025 | holdout |
| AC-7 | a run created in 2027 whose record names the period ends 2025-12-31 once, 2024-12-31 once and 2030-12-31 three times, and has a value without one | the matrix is read | that value has `year` 2025 | unit |
| AC-8 | a run created in 2027 whose record names no period end | the matrix is read | its value has `year` 2026, as today | unit |
| AC-9 | R, where a flow with the reporting year 2024 started the run | the matrix is read | the value of `policy` has `year` 2024, as today | unit |
| AC-10 | AC-2 | the analyst hands over | 201; `year` 2025; `counts` `{"approved": 3, "not_disclosed": 0, "open": 2}`; 3 values: `policy` with `item` and `basis` null, then two of `risk` with the `item` `Bias` and `Outage`, a `basis` that starts with `object:`, their page, quote and reviewer `analyst1` | holdout |
| AC-11 | R; only `Bias` approved | the analyst hands over | `counts` `{"approved": 1, "not_disclosed": 0, "open": 5}` (`policy` of A, two rows of `risk`, two fields of B) | holdout |
| AC-12 | AC-10 | the version's CSV is read | the header is `company_id,company,field,value,unit,status,page,quote,reviewer,item,basis`; 3 lines follow | holdout |
| AC-13 | R; only `policy` of A approved | the analyst hands over and reads the CSV | one value; the header is `company_id,company,field,value,unit,status,page,quote,reviewer` | holdout |
| AC-14 | a project whose schema has only the field `risk`, with a run like run 1, `Bias` approved | the analyst hands over without a year | 201, `year` 2025, one value | holdout |
| AC-15 | R, nothing decided | the analyst hands over | 409 `No approved value to hand over.` | holdout |
| AC-16 | AC-2 | the matrix is read | `hand_over` is `[{"year": 2025, "approved": 3, "not_disclosed": 0, "open": 2}]`; no cell of `risk` has a value | holdout |
| AC-17 | AC-2; then run 2 of R, newer, stored for A `risk` for `Bias`, `Outage` and `Theft`, all queued, period end 2025-12-31 | the gaps are listed | `ready` 3; A has `waiting` 1 | holdout |
| AC-18 | R, nothing decided; then run 2 of R, newer, stored for A only `risk` for `Theft`, queued, period end 2025-12-31 | the gaps are listed | A has `waiting` 2 (`Theft` and `policy`) | holdout |
| AC-19 | AC-17, with `Bias` approved in run 2 with another value | the analyst hands over | one value with the `item` `Bias`, the one of run 2 | unit |
| AC-20 | a field with two rows of the basis `segment:`, both approved | the gaps are listed and the analyst hands over | `ready` counts both; the dataset has both, each with the segment as `item` | unit |
| AC-21 | AC-3; `policy` approved | the analyst hands over | `counts` `{"approved": 2, "not_disclosed": 1, "open": 3}` (`Privacy`, two fields of B); the value of `Outage` is null with the status `not_disclosed` | holdout |
| AC-22 | a dataset stored before this change | it is read, and its CSV | `item` and `basis` null in every value; the CSV is byte for byte as before | unit |
| AC-23 | AC-10, and the state is released in the Data Hub | the released values of A are read | 3 values; two of `risk` with the `item` `Bias` and `Outage` | holdout |
| AC-24 | the results table and the results CSV of R after AC-2 | they are read | no value under `risk`, the value of `policy` in 2025 | unit |
| AC-25 | journey: AC-2, signed in as the analyst | they open `#/argus/projects/R/results/handover`, press `Hand over`, and reload | before the press the page shows the year 2025 and `Approved values` 3, `Still open, left out` 2; after the reload `Version 1` with the year 2025 and 3 values | holdout |
| AC-26 | AC-23 | the company page of A with the released Argus values is opened | `Bias` and `Outage` stand below the name of the field `risk`; no horizontal scroll of the page at 390 px | evaluator |
| AC-27 | the hidden tests of `task-files`, `argus-project-screens`, `data-hub` and `calculation-workbench` | they run | all pass, except AC-82 of the last, which is superseded | holdout |
| AC-28 | run 1 stored `risk` for `Bias` without a period end, approved; run 2, newer, has the same basis with the period end 2025-12-31, queued; both name 2025 elsewhere | the gaps are listed | `Bias` counts once, in `ready` | unit |
| AC-29 | `Bias` approved in run 2, later in run 1 with another value | the analyst hands over | one `Bias`, the value of run 1 | unit |
| AC-30 | an approved row with the basis `action:x` | the gaps are listed and the analyst hands over | `ready` counts it; the dataset has it with the `item` `x` | unit |
| AC-31 | R, nothing decided | the matrix is read, and the hand-over page opened | `hand_over` is `[]`; the page shows `No approved value yet.` and a disabled `Hand over` | unit |
| AC-32 | most values of a project are in 2025, the only approved one in 2024 | the hand-over page is opened | 2024 is selected, `Approved values` 1 | unit |
| AC-33 | a load released in the Data Hub before this change | the released values are read | 200, `item` and `basis` null | unit |
| AC-34 | a project with only row fields and no calculation | `GET .../results` | `year` null, as today | unit |
| AC-35 | one run with `Bias` at 2025-06-30, approved, and at 2025-12-31, queued | the gaps are listed | `Bias` counts once, in `ready` | unit |

Must not change: AC-8, AC-9, AC-13, AC-15, AC-22, AC-24, AC-27, AC-33, AC-34.
