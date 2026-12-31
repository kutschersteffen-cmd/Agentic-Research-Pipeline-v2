# Theme Lab: read the values of the schema, review them, and classify the companies

Status: Approved by the owner on 2026-12-30
Slug: `theme-lab-values`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency. No change under `arp/extraction`, `arp/llm`, `arp/golden_set` or in `arp/config.py`. New model calls only in a run a person starts with the switch on.
Size: `L`, four slices, one PR each: 1 reading (backend), 2 review and classification (backend), 3 Search, Run and Review, 4 the tabs Values and Classification. Each PR says `Spec: theme-lab-values` and has a line `Rows:` with its ids from "Slices".
Order: slice 1 after slice 1 of `theme-lab-three-pages` and slice 1 of `theme-lab-draft-schema`; slice 2 after slice 1 and slice 4 of `theme-lab-three-pages`; slice 3 after slice 2 and slice 3 of `theme-lab-three-pages`; slice 4 after slice 2 and slice 5 of `theme-lab-three-pages`. Slices 3 and 4 can be built side by side.

## Summary

For analysts who deliver a list of companies for a theme. With `theme-lab-draft-schema` they choose which values ARP should find out about each activity, but no run reads them. After this change a run reads these values for the companies in the theme, with a quote for each; doubtful ones come to the analyst in the same list as doubtful companies, clear ones are approved as a group; and two new tabs show the values and what kind of company each one is: a pure play, growing, investing now, on the market or in an early stage. The classification follows fixed rules, no model takes part, and it changes with every value the analyst corrects.

The owner's words of 2026-12-30:

- 17:36, by voice: classify the companies from the information that was read; 17:37: very graphical, with Sankey, heatmap and bar charts; tell producers from suppliers
- 18:52 (tap): the six groups "So lassen"; 18:53 (tap): companies and values in one list, "Eine Liste für alles"
- 17:47: "Wir lassen sie erstmal weg." (companies under pressure); 21:08: gains, losses and early warning are for 31 December
- by voice: the classification is preliminary before the review and changes with every reviewed value

Prototype: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX, 3 Search & Results, tabs Review, Values and Classification. Where the prototype and this spec differ, this spec wins; the differences are at the end of "Decisions".

## Decisions

1. **Values are read right after the companies are found**, by a second run that starts by itself when the run of the theme is finished and the switch "Read the values of the schema" is on. So a company that is not in the theme costs nothing, and values can also be read later without searching again.
2. **Only what is missing is read.** A value that was read from the same newest report with the same version of its field is not read again. So a quarter in which a company published nothing costs nothing for it.
3. **The Argus extraction reads them**: one model reads, a second one checks, code looks for the quote, and the rules of the schema are applied. Eight values share one reading call. A value that is not stated stays empty, ARP never estimates.
4. **One list for a person.** Doubtful values stand in Review below the doubtful companies. Clear values are one more group of "Clear results". The list cannot be submitted while a value is open.
5. **Fixed rules classify**, from top to bottom, the first that fits counts. The two limits (50 % for a pure play, 10 % for growing) can be changed per list. Only 50 % is agreed; 10 % is a proposal that is not tested yet, and the page says so.
6. **Values never change who is in the theme**, nor its exposure High, Medium or Low.
7. **What was submitted is frozen** with its values, its limits and its classification.

Differences from the prototype: no switch to a made-up example; the columns Order change and Capacity (change) are Volume change and Capacity change, because these are the values the schema has; a yes/no value that is answered "no" counts as not stated; impact and companies under pressure are not there.

## Non-goals

- Gains, losses, early warning, impact, and businesses under pressure (own plan of 31 December).
- Writing the values into the Company Ledger, or showing the reading in Argus' lists of runs or in the Inbox. "Send to project" stays the way into Argus.
- A history of the values over the quarters. The tab Changes stays as it is.
- Calculated values such as order cover.
- A first paid run. It needs the owner's own yes.

## Slice 1: reading the values

**The switch.** `RunSettings` gets `schema_values`, default false, so a study or profile from before keeps its costs. It counts for the next run; `RunIn` with `retry` takes that of the newest run. It is in `RunSettingsUsed` and in `PUT …/companies` as every other setting.

**The run of the values** has the run type `theme_values`, with `taxonomy_id`, `taxonomy_version`, `schema_id`, `schema_version` (the newest released one), `theme_run_id` and the pairs `wanted` (company id → field ids) in its params. It can be stopped and continued as a theme run: `arp/orchestration/resume.py` gets a function that registers how a run type is executed, and `wire()` registers `theme_values` with the code from `rd_lab`. `arp.research` and `arp.orchestration` import nothing from `rd_lab`. It is not a run of the theme: `runs_of`, the stages and the ratings do not see it. `GET /api/runs` leaves the type out unless `run_type` asks for it, and so do the failed runs of the Inbox, `catalog`, `ask` and `availability`. A failed one is shown only on the tab Run, with "Continue".

*Who and what.* Companies: of `GET …/ratings` those with a level High, Medium, Low or Unclear, and those whose decision is `open`. Fields: of the activities whose match includes the company or is open, and always of the activity of its rating (`activity_id`, that of the correction for a company a person let in), plus the fields that belong to no activity ("Other values", and all of a schema with `source` `schema`). A pair of company and field is missing if no run of values of this theme (any version) has a row for the field id and field version from the company's newest report (`report.doc_id` of its rating), or if that row is an `error`. A company whose rating has no `report` is missing until it was read once; one without any document has no missing pair and is not in the run. Rows and their decisions are shared by all versions of the theme, because field ids stay the same.

*Fields that hang together.* If a missing field names other fields in a rule, check or formula, or is named by one, those are read again with it, also over several steps, because the rules see only the fields of one reading. Only the missing field and fields whose value changed replace their stored row; a decision on an unchanged row stays.

*When.*

- When a theme run with `schema_values` on is completed, also with single failed companies, its job creates the run of the values, if a pair is missing. A stopped or failed run does not. The step also runs in a repeated job whose theme run is already over, and it creates nothing if a run of values with this `theme_run_id` exists. It stands in `arp/runtime/job_kinds.py` for the kind `theme_run` and calls `arp.domains.rd_lab.public`.
- `POST …/values/run` starts one by hand, role analyst: 409 "The schema is not approved yet. Open it on the Theme Machine and approve it." without a released schema, 409 "A run is going. Wait until it is finished." while a theme run or a run of values goes, 409 with today's sentences while the ratings wait for approval or are approved, 409 "Every value is read." with nothing missing. Its body has `cost_limit_usd` as `RunIn`.
- `POST …/values/stop` and `POST …/values/continue` as for the run of the theme; 409 "There is no run of the values to stop." and "There is no stopped run to continue.", and to continue also today's sentences while the ratings wait for approval or are approved. `ratings-submit` answers 409 "ARP is reading the values. Stop that first, or wait." while a run of values goes; decisions and `PUT …/clear` work meanwhile.
- A new theme run cannot start while values are read: 409 "ARP is reading the values. Stop that first, or wait."

*How.* Companies side by side up to the app's limit, each through a new function in `arp/domains/argus/public.py` that calls `_extract_company` with the company's fields only, `corrections` on, `extraction_group_size` 8, the models of the run's `models` (`reads` and `checks`; without the setting those of the app). The documents are fetched and filtered as the matching does it (`_match_company`: no stale filing, none after the cut-off of a review) and passed in; the newest of them is the `doc_id` of the rows. Settings are changed in a copy, `arp/config.py` stays. The first audit of a field (`first_audit_pending`) plays no part, because a person approves every value here. If a field has rows for several periods, the one with the newest `period_end` counts, else the first.

*Stored* per company: `company_id` and `values`, the extracted rows with `field_id`, field version, `activity_id`, `doc_id` of the newest report, and `read_at`. No observation and no fact is written.

*Cost.* The limit of the theme run covers both: the run of the values gets what is left. If nothing is left it is not started, and its state is `not_started` with the reason `limit`. `GET …/companies` gets `value_calls_per_activity`: for the activity with the most fields that are on, one reading call for each eight begun and one check for each field, with the fields of "Other values" added once. It is an estimate: a disagreement or a rule can add calls, a field without any passage saves its check.

**`GET …/values`**, every user:

| Field | Meaning |
|---|---|
| `state` | `off` (the switch is off and nothing was read), `not_started`, `running`, `stopping`, `stopped`, `failed`, `finished` (also with single failed companies) |
| `reason` | null, `limit` or `cost` (stopped at its limit) |
| `done`, `total`, `cost_usd`, `cost_limit_usd` | of the newest run of values; null without one |
| `missing` | companies of the theme with at least one missing pair |
| `schema_version` | of the released schema |
| `fields` | field id, key (null for an own value), name, activity id and name, type, unit; in the order of the schema |
| `rows` | one per company and field that was read, see below |

A row has `company_id`, `name`, `field_id`, `status`, `value`, `text` (as printed), `unit`, `period`, `quote`, `title`, `page`, `url`, `confidence`, `reasons` and `decision` (slice 2; null before). `status`:

| `status` | when |
|---|---|
| `not_stated` | any empty value that is no `error`, also with a review reason; not applicable; or a yes/no value answered "no" |
| `error` | the reading of this field or company failed (`not_found_reason` `extraction_failed` or `held`); the pair stays missing |
| `doubtful` | a value whose quote was not found in the report, or with one of the `review_reasons`, a failed check, `conflicting_sources`, or a confidence below the app's `confidence_review_threshold` |
| `clear` | every other value; `route_reasons` play no part |

`reasons` are sentences: "The quote was not found in the report.", "The second model does not agree.", "The sources contradict each other.", "A rule is broken: <name of the rule>.", "ARP is not sure." (confidence), "ARP corrected the unit or the period." and, for any other code, "ARP marks this value for a check." A company that is no longer in the theme has no rows; back in the theme, its rows count again.

`RunView` gets `values`: `state`, `done`, `total`, `cost_usd`; null with the switch off and nothing read.

## Slice 2: review and classification

**Deciding a value.** `PUT …/values/{company_id}/{field_id}` with `decision` (`approve`, `correct`, `reject`, or null to undo), `value` (only with `correct`) and `note` (up to 2,000 characters), role analyst, answers with the row.

- It is stored in the run of the values that holds the row, as the decisions on companies are, with who and when. It counts for that row only: a value read again from a new report is open again.
- `decision` of a row: `state` (`approved`, `corrected`, `rejected`), `value`, `by`, `at`, `note`; null while open.
- `correct` checks the type of the field: a number for number, amount and percentage, yes or no, one of the allowed values, else text up to 2,000 characters. 422 "This value has to be a number." and the like. The limits `min_value` and `max_value` of the field count too.
- A clear value and a `not_stated` one can be decided as well: `correct` gives the latter a value; its `approve` and `reject` are 422 "There is no value to decide."
- 409 with today's sentences while the ratings wait for approval or are approved.
- A rejected value counts as not stated from then on, everywhere.

**What is open.** `ThemeState.ratings` gets `values_open`: rows with `doubtful` and no decision. `points_open` of `theme-lab-three-pages` stays the companies, `next_step` is `review` also with `values_open` above 0 or a clear value without an approval, and `clear_open` counts these values too. `GET …/clear` gets the group `values`: `items` (company, field, value, unit) instead of `companies`, with every `clear` row without a decision. `PUT …/clear` takes `{"values": [[company_id, field_id], …], "approved": true}`; an approval counts for the row it was given for. It writes the `decision` of each of these rows with the state `approved`, `by` and `at`, as a single Approve does; `approved: false` sets it back to null. `ratings-submit` answers 409 "3 values are still to decide under Review." ("1 value is …"), after the refusals of today and before that of the clear results, whose sentence becomes "745 clear results are not approved yet. …" with companies and values together. Values that are missing do not block a submit.

**Classification.** `GET …/classification`, every user, works out for each company of the theme, from the values that count (approved, corrected, clear or still doubtful; never rejected ones), for each of its activities, the first rule that fits; the company gets the best of its activities in this order, and of two equal ones the activity of its rating:

| `kind` | Name | Rule |
|---|---|---|
| `pure_play` | Pure play | the revenue share is at least the limit `pure_play` (50) |
| `growing` | Growing | it sells, and the change of revenue, of volume or of capacity is at least the limit `growing` (10), looked at in this order |
| `investing` | Investing now | the CapEx share is higher than the revenue share, a revenue share that is not stated counting as 0; or the text of the capacity contains "planned" |
| `market` | On the market | it sells |
| `early` | Early stage | a milestone lab, pilot or demonstration, or Research stage, Pilot stage or a Named R&D programme is stated |
| `unknown` | Not enough values | nothing of this fits |

- "It sells": a revenue share or revenue amount above 0, "On the market" yes, or the milestone first commercial or series production.
- Revenue share: the value `revenue_pct` of the activity; if it is not stated, the lower end of the revenue share from the company reading (`share_low`), for the activity of the company's rating only.
- A schema whose values come from another schema, or without these keys, gives `unknown` with "The schema has none of the values the rules need."
- `decided_by` and `reason`, for `market` and `early` the first that fits in the order of the table:

| `kind` | `decided_by` | `reason` |
|---|---|---|
| `pure_play` | `revenue` | "62 % of its revenue comes from the theme. The limit is 50 %." |
| `growing` | `revenue`, `volume`, `capacity` | "It sells already. Its revenue from it changed by +25 %. The limit is +10 %." ("Its volume", "Its capacity") |
| `investing` | `capex` | "30 % of its CapEx goes into the business, its revenue share is not stated." or "…, but only 12 % of its revenue comes from it." |
| | `capacity` | "It plans new capacity: 500 MW planned." |
| `market` | `revenue` (share, then amount) | "4 % of its revenue comes from it. No growth of 10 % or more is stated." or "It states revenue from it. No growth …" |
| | `stage`, then `milestone` | "The report shows ongoing sales. No growth …" or "Milestone: series production. No growth …" |
| `early` | `milestone`, then `stage`, then `programme` | "Milestone: pilot. No sales are stated.", "The report shows research on it. …" or "… a pilot …", "It names an R&D programme. No sales are stated." |
| `unknown` | `nothing` | "The report states none of the values the rules need." |

- `role`: the first proven type of link of the company in the order Makes it, Supplies parts, Runs it, Holds a stake or is a partner, Develops it; "Not named" without one.

The answer has `limits`, `preliminary` (companies with an open decision, an open or unapproved value, or an unapproved clear result), `companies` and `stated` (per column how many companies have it). A company has `company_id`, `name`, `kind`, `reason`, `decided_by` (`revenue`, `volume`, `capacity`, `capex`, `stage`, `milestone`, `programme` or `nothing`), `activity`, `role`, `final`, and the six columns `revenue_share`, `revenue_change`, `volume_change`, `capex_share`, `capacity_change`, `milestone`, null where not stated.

`PUT …/classification/limits` with `pure_play` (1 to 100) and `growing` (1 to 500), role analyst, stored per theme and version in a `JsonDocumentRepo` namespace `theme_lab_values`, key `builder_key`; a new version starts with those of the version before. 409 with today's sentences while the ratings wait for approval or are approved.

**Submitting and exporting.** `ratings-submit` stores the rows of the values, the limits and the classification in `theme_lab_values` under `<builder_key>:<submission>`, before the list is submitted; the workspace keeps only this key, because it is read for every theme on the overview. While the ratings wait for approval or are approved, `GET …/values` and `GET …/classification` answer from there, with `preliminary` 0. After "Take back" or a new run they answer live again; the stored copy stays with the approved list and its export. "See list" in Delivery does not show values. A list submitted before this change has none: `state` `off`, no companies. The export of an approved list gets the columns `kind` and `role` at the end, by name, empty where there is none. `GET …/values.csv` gives Company, Activity, Value, Result, Unit, Period, Status, Decided by, Note, Quote, Source, Page; one line per row, also `not_stated`.

## Slice 3: Search, Run and Review

**Search**, stage 4 of the chosen column, below "Read revenue share, risks and opportunities": the switch "Read the values of the schema" with "23 values for each activity a company is in. Schema version 1." and "Change" (opens "Draft Schema"). Without a released schema it is off and says "The schema is not approved yet." The end of the stage says "Up to 2,253 model calls, and about 26 more for each activity a company is in." The dialog "Start run" has the same second half, and the expected cost says "without the values" until a run of values has finished, then adds its cost per company.

**Run.** Under the funnel stands "Values" once `values` is not null: "41 of 96 companies read", "1.20 USD", the bar of a run, "Stop" and "Continue". After the limit: "The run reached its limit. The values of 55 companies are not read yet." with "Read the values", which asks for a limit. While the values are read, "Next: Review" is on: companies can be decided meanwhile. The page asks for news as for the run.

**Review.** The filter has "Needs you 12", "Companies 7", "Values 5", "All". The table has two groups with a head: "Does the company belong to the theme?" and "Is the value right?". A row of a value has Company with the name of the value below, "ARP proposes" (the value with unit and period) and Confidence. The panel shows the quote with its source, "Why it is here" (`reasons`), a note, and Approve (A), Override (E: a field of the right type, with "Save"; no reason is asked for), Reject (R: "The value is left out."). Undo, the next open row, the toast, the keys and "Select" work as for companies. "Clear results" has a fourth line "Values with a proven quote": "ARP found the sentence in the report and no rule is broken.", with "See them" and "Approve all 214".

If `missing` is above 0 and nothing is read at the moment, a line says "The values of 3 companies are not read yet." with "Read the values". That includes companies that a person has just let in. "Next: Result" is off while something is open, as before, also a value.

## Slice 4: the tabs Values and Classification

The tabs of Search & Results are Search, Run, Review, Result, Values, Classification, Changes, Delivery; `values` and `classification` are new addresses. With `state` `off` and nothing read, both tabs say "The values of the schema were not read." with "Read the values" and, without a released schema, "Open the schema".

**Values** shows one activity at a time (a choice above the table, with "Other values" at the end if there are any): the companies of the activity in rows, its values in columns in the groups of the schema, the first column fixed, the table in its own frame that scrolls. A cell has the value with its unit; "Not stated" in grey; an open one has the amber dot of a decision; a corrected one says "Corrected". A click opens the panel with quote, source, period, confidence, who decided and when, and "Correct" and "Reject" while the list is not submitted. "Export values" gives the CSV.

**Classification** has from top to bottom:

1. "What kind of companies did we find?" and a line: "Preliminary. 12 of 96 companies still have something to review. This page changes with every value you approve, correct or reject." with "Open Review", or "Final. Every value behind this page is reviewed."
2. The six kinds with their number and one sentence each: "The theme is most of its business", "It sells already, and sales, volume or capacity go up", "It puts money or a new plant into the business", "It sells, but no growth is stated", "Research, pilot or demonstration, no sales yet", "The report does not say enough". A click shows only this kind on the whole page, a second click all.
3. "From role to stage": a Sankey from the role over the kind to the value that decided it; below 560 px without the third column (Revenue, Volume, Capacity, CapEx, Stage, Milestone, R&D programme, Nothing stated). Each band says its number on hover and in the page for a screen reader.
4. "Values by company": a table, grouped by kind, with the six columns; the stronger the colour, the higher the value, one colour for all; what is not stated is striped. A click on a company opens the panel: kind, the reason, role, the values with their quotes, and what is still open.
5. "Revenue against investment": two bars per company, revenue share and CapEx share, the twelve companies with the highest of either; "No company of this list states a share of revenue or CapEx for this business." without any.
6. "How many companies state each value": one bar per column, "31 of 96".
7. "The rules": the table of the rules, the two limits as fields that save at once. "The limits are a proposal. Only 50 % is agreed." For a submitted list they are text.

The charts are drawn with SVG in the app as those of today, no library. They follow `DESIGN.md`; amber stands only for what a person must do. On a phone tables have their rows as blocks and no page scrolls sideways.

## Tests that change

- Tests that name the tabs of Search & Results or the groups of `GET …/clear` get the two new ones; tests of the columns of the export get `kind` and `role`. Nothing else of earlier specs changes: with the switch off a list behaves as before.

## Not proven

- How many of the values real reports state. In the prototype's ten hydrogen companies none stated a share of revenue or CapEx for electrolysers, so many companies may be "Not enough values" or "On the market".
- What reading the values costs. The first such run needs the owner's own yes.
- The limit of 10 % for "Growing".

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31
- Slice 2: AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50, AC-51, AC-52, AC-53, AC-54, AC-55, AC-56
- Slice 3: AC-57, AC-58, AC-59, AC-60, AC-61, AC-62, AC-63, AC-64, AC-65, AC-66
- Slice 4: AC-67, AC-68, AC-69, AC-70, AC-71, AC-72, AC-73, AC-74, AC-75, AC-76, AC-77, AC-78

Must not change: with the switch off, the calls, the cost and the answers of a run (AC-2); who is in the theme and its exposure (AC-19); the golden sets and the extraction of Argus (no file under `arp/extraction` changes).

## Acceptance

Fixture "Values": a theme with the activities M ("Makers") and P ("Parts"), its schema released as version 1 with "Recommended" (23 values for M, 21 for P), a finished run. In the theme: A (High, by M), B (Medium, by M and P), C (Low, by P). D has the decision `open` (M), E the level None, F no report. The model is a stand-in that answers from a table; the rows of "Read" say what it found. "Read": the fixture after its values were read: A `revenue_pct` 62 (clear), `capacity` 500 "500 MW planned" (doubtful, the quote is not in the report); B by M `revenue_pct` 12 and `revenue_change_pct` 25 (clear); C `capex_pct` 30 (clear), `milestone` pilot (clear); D `stage_commercial` yes (clear). Everything else is not stated.

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-1 | A profile and a study saved before this change | they are loaded | `schema_values` is false; everything else is as saved | holdout |
| AC-2 | Values; the switch is off | a theme run finishes | no run of values exists; model calls and cost are those of before this change; `GET …/values` has `state` `off` | holdout |
| AC-3 | Values; the switch is on | a theme run over A to F finishes | a run of values starts by itself; its companies are A, B, C and D | holdout |
| AC-4 | As AC-3 | the run of values is finished | A has rows for the 23 values of M only, B for the 44 of M and P, C for the 21 of P | holdout |
| AC-5 | The schema has a field in "Other values" | the values are read | A, B, C and D each have a row for it | unit |
| AC-6 | Values; the switch is on | the theme run is stopped | no run of values starts | holdout |
| AC-7 | Read; nothing has changed | `POST …/values/run` | 409 "Every value is read."; no model call | holdout |
| AC-8 | Read; a new schema version with one more value of M is released | `POST …/values/run` | only this value is read, for A, B and D | holdout |
| AC-9 | Read; a newer report of A is stored and the theme run read A again | the values are read | all values of A are read again, none of B, C and D | holdout |
| AC-10 | Read; a new version of the theme is approved with the same fields and its run used the same reports | its values are read | 409 "Every value is read."; `GET …/values` of the new version shows the rows of the old one | unit |
| AC-11 | The reading of B fails | the run of values ends | the others have their rows; B counts in `missing`; `POST …/values/run` reads B only | holdout |
| AC-12 | A run of values goes, 1 of 4 companies is done | `POST …/values/stop`, then `…/values/continue` | stopped, `state` is `stopped` and `done` 1; continued, the other three are read and the first is not read again | holdout |
| AC-13 | A run of values goes | a theme run is started | 409 "ARP is reading the values. Stop that first, or wait." | holdout |
| AC-14 | The newest schema is only a draft, no version is released | `POST …/values/run` | 409 "The schema is not approved yet. Open it on the Theme Machine and approve it." | holdout |
| AC-15 | A theme run with the limit 5 USD that cost 5 USD | it finishes with the switch on | no run of values starts; `state` is `not_started`, `reason` `limit`, `missing` 4 | holdout |
| AC-16 | A theme run with the limit 5 USD that cost 3 USD | it finishes with the switch on | the run of values has `cost_limit_usd` 2 | unit |
| AC-17 | Models of the run are "Highest quality" | the values are read | the reading calls use the `reads` model of this choice, the checks its `checks` model | unit |
| AC-18 | A company with 23 fields of one activity | its values are read | at most 3 reading calls and at most 23 checks are made, when the models agree and no rule asks again | unit |
| AC-19 | Values | the values are read, with any answers | `GET …/ratings` and `GET …/stages` answer as before the reading | holdout |
| AC-20 | Read | `GET …/values` | A `revenue_pct` is `clear` with value 62, quote, title and page; A `capacity` is `doubtful` with "The quote was not found in the report."; A `backlog` is `not_stated` | holdout |
| AC-21 | The model answers "no" for `stage_commercial` of C | `GET …/values` | the row is `not_stated` and not `doubtful` | holdout |
| AC-22 | A field has rows for 2024 and 2025 | `GET …/values` | one row, that of 2025 | unit |
| AC-23 | Read | a rule of the schema that `revenue_pct` of A breaks is part of the released schema | its row is `doubtful` with "A rule is broken: <name>." | unit |
| AC-24 | An open quarterly review with a cut-off day; A has a report from after it | the values are read | no value of A comes from that report | unit |
| AC-25 | Read | the runs of Argus, the Inbox and the Company Ledger are opened | none of them shows the run of values or one of its values, also when that run failed; nor do Home and the command palette | holdout |
| AC-26 | Read; a new value of M with a rule that names `revenue_amount` is released | it is read | `revenue_amount` of A is read with it; the new value is not doubtful because of the rule | unit |
| AC-27 | A company that only stored data names, with an open decision and without a document | the theme run finishes with the switch on | it is not in the run of values, and `missing` does not count it | unit |
| AC-28 | One company of the theme run fails, the switch is on | the run ends; its job is run a second time | one run of values exists, for the companies that have a rating | unit |
| AC-29 | A value with quote, confidence 0.85, no failed check, and `first_audit_pending` in `route_reasons`; another with `extraction_failed` | `GET …/values` | the first is `clear`; the second is `error` and counts in `missing` | unit |
| AC-30 | The ratings wait for approval, a run of values was stopped before | `POST …/values/continue` | 409 with today's sentence | unit |
| AC-31 | Values, "Recommended" | `GET …/companies` | `value_calls_per_activity` is 26 | holdout |
| AC-32 | A run of values goes and nothing is open | `ratings-submit`; a decision on a value | 409 "ARP is reading the values. Stop that first, or wait."; the decision is stored | holdout |
| AC-33 | Read | `approve` of A `capacity` | the row has the decision `approved` with name and time; `values_open` goes from 1 to 0 | holdout |
| AC-34 | Read | `correct` of A `capacity` with 450, then null | first `corrected` with 450, then open again with 500 | holdout |
| AC-35 | Read | `correct` of A `revenue_pct` with "much" | 422 "This value has to be a number."; nothing is stored | holdout |
| AC-36 | Read | `correct` of A `backlog` with 1200000 | the row counts with 1200000; `approve` of C `backlog` is 422 "There is no value to decide." | holdout |
| AC-37 | Read; D is left out by a person | `GET …/values` | no row of D; after the decision is undone its rows are back | holdout |
| AC-38 | Read, all companies decided and the clear companies approved | `ratings-submit` | 409 "1 value is still to decide under Review." | holdout |
| AC-39 | Read | `GET …/clear` | the group `values` has the clear rows of A, B, C and D and not A `capacity` | holdout |
| AC-40 | Read, nothing is open but the clear values | `ratings-submit`, then the group is approved, then `ratings-submit` | first 409 with the number of clear values, then the list is submitted | holdout |
| AC-41 | Clear values of A are approved; A gets a newer report and is read again | `GET …/clear` | its new values are open again | unit |
| AC-42 | Read | `GET …/classification` | A `pure_play` with "62 % of its revenue comes from the theme. The limit is 50 %."; B `growing`, decided by `revenue`; C `investing`, decided by `capex`; D `market`, decided by `stage` | holdout |
| AC-43 | Read; `revenue_pct` of A is rejected | `GET …/classification` | A is `investing`, decided by `capacity`, because its new capacity is planned | holdout |
| AC-44 | Read; `capex_pct` of C is rejected | `GET …/classification` | C is `early`, decided by `milestone` | holdout |
| AC-45 | Read | the limits are set to 70 and 30 | A is `investing`, B is `market`; a second user sees the same | holdout |
| AC-46 | Read | `PUT …/classification/limits` with `pure_play` 0 | 422; the limits stay | holdout |
| AC-47 | A company without `revenue_pct` and with `share_low` 55 from the company reading | `GET …/classification` | `pure_play` | unit |
| AC-48 | A company with M `early` and P `growing` | `GET …/classification` | `growing`, with the activity P | unit |
| AC-49 | A company in the theme with nothing stated | `GET …/classification` | `unknown`, decided by `nothing`, all six columns null | holdout |
| AC-50 | A has the proven links "Supplies parts" and "Makes it"; B has none | `GET …/classification` | the role of A is "Makes it", that of B "Not named" | holdout |
| AC-51 | Read | A `capacity` is still open | `preliminary` counts A; `final` of A is false; it is true once A, its values and its clear results are approved | holdout |
| AC-52 | A list submitted with the limits 50 and 10 | `GET …/classification`, `PUT …/classification/limits`, and `PUT` of a value | the first answers as at the submit; the other two are 409 | holdout |
| AC-53 | A list approved before this change | `GET …/values`, `GET …/classification` and the export | `state` `off`, no companies; the export has `kind` and `role` empty | holdout |
| AC-54 | Read, approved; then a new theme run is started and a value corrected | the export of the approved list from its review is opened | its values and kinds are those of the submit | unit |
| AC-55 | Read, approved | the export and `values.csv` | A has "Pure play" in `kind`; the CSV has one line for each row, also the ones not stated | holdout |
| AC-56 | A user with the role viewer | `PUT` of a value, of the limits and of `clear` | 403; `GET …/values` works | unit |
| AC-57 | The tab Search with a released schema | the switch "Read the values of the schema" is turned on and the page reloaded | it is on; stage 4 ends with "and about 26 more for each activity a company is in." | holdout |
| AC-58 | The tab Search without a released schema | the page is open | the switch is off, cannot be turned on, and says "The schema is not approved yet." | holdout |
| AC-59 | A run of values goes, 1 of 4 companies is done | the tab Run is open | "1 of 4 companies read" stands under the funnel; "Next: Review" is on | holdout |
| AC-60 | As AC-15 | the tab Run is open and "Read the values" is clicked, the limit 5 entered | a run of values starts | holdout |
| AC-61 | Read | the tab Review is open | "Needs you" counts D and A `capacity`; A `capacity` stands under "Is the value right?" with "500 MW planned" | holdout |
| AC-62 | Read, A `capacity` is chosen | the key E is pressed, 450 entered, "Save" clicked | the row leaves "Needs you", a toast has "Undo"; under "All" it says "Overridden" | holdout |
| AC-63 | Read, A `capacity` is chosen | "Reject" is clicked, then "Undo" in the toast | the row is open again | holdout |
| AC-64 | Read, nothing else is open | "Approve all" of "Values with a proven quote" is clicked | the line says "Approved by" with name and time; "Next: Result" is on | holdout |
| AC-65 | Read; a person corrects E to Low, its rating is by M | the tab Review is open | "The values of 1 company are not read yet." with "Read the values"; after it E has 23 rows | holdout |
| AC-66 | Theme Lab at 390 px | Search, Run and Review are open | no page scrolls sideways; the rows of values are blocks | evaluator |
| AC-67 | Read | the tab Values is open and P is chosen | the rows are B and C; "Not stated" stands where nothing was found | holdout |
| AC-68 | Read | the cell A `capacity` is clicked | the panel shows quote, source and "Correct"; a corrected value stands in the cell with "Corrected" | holdout |
| AC-69 | Read | "Export values" is clicked | a CSV file is downloaded | holdout |
| AC-70 | The switch is off and nothing was read | the tabs Values and Classification are open | both say "The values of the schema were not read." | holdout |
| AC-71 | Read | the tab Classification is open | Pure play 1, Growing 1, Investing now 1, On the market 1, Early stage 0, Not enough values 0; the line starts with "Preliminary." | holdout |
| AC-72 | Read | "Growing" is clicked | the table "Values by company" shows B only; a second click shows all four | holdout |
| AC-73 | Read, the tab Classification is open | the limit of "Pure play" is set to 70 | A moves to "Investing now" without a reload | holdout |
| AC-74 | Read, everything is reviewed | the tab Classification is open | "Final. Every value behind this page is reviewed." | holdout |
| AC-75 | A submitted list | the tab Classification is open | the limits are text, not fields | holdout |
| AC-76 | A list of 60 companies with many values, dark and light, 1440 and 390 px | the tab Classification is open | the Sankey, the table and the bars show the numbers of `GET …/classification`; no label lies on another; no page scrolls sideways | evaluator |
| AC-77 | The tab Classification | it is used by keyboard and with a screen reader | each kind, company and limit can be reached and is named; the bands of the Sankey have a text | evaluator |
| AC-78 | The two tabs | they are read by someone who has not seen Theme Lab | it is clear what each kind means, why a company has it, and that "Not stated" is not zero | evaluator |
