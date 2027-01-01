# Theme Lab: an overview and three pages

Status: Approved by the owner on 2026-12-30
Slug: `theme-lab-three-pages`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency. No change in `arp/config.py`. No new kind of model call; a run can use other models or more text than today if the analyst chooses so.
Size: `L`, five slices, one PR each. Each PR says `Spec: theme-lab-three-pages` and has a line `Rows:` with its ids from "Slices".
Order: after both slices of `2026-12-30-theme-lab-known-data.md`. Three points that were open for the page of the quarterly review are on `main` already: the base is a reference, the state is checked under the lock, and a kept company without a result answers 409. This spec replaces the screens of two approved specs that were put on hold: slice 3 of `theme-lab-wide-search` and slice 2 of `theme-lab-quarterly-review`. Neither of them is built on its own any more.

## Summary

For analysts who build and deliver a list of companies for a theme. Today Theme Lab has six pages per theme, and the way a search works is spread over a table of settings. After this change there is an overview of all lists and three pages per list: Theme Machine, Companies, Search & Results.
The analyst sees three searches side by side, picks one, sees what the run will cost and sets a limit, watches the run stage by stage, decides every open point in one list, approves the clear results group by group, and delivers the list. Every setting and function of today stays.

## Basis

The owner's words of 2026-12-30: "wir müssen zunächst die obergreifende struktur des prozesses optimieren und die anzahl der screens reduzieren." "Ich würde mit Overview starten, dann ein Screen Theme Machine der sowohl theme graph als auch schema umfasst. Danach Companies das die funktionen von universe übernimmt. Danach Suche, Ergebnis und Werte". "Dann nennen wir das enge Suche, breite Suche, und Suche über jeden Report."
"Danach lässt sich dann der run starten und über einen screen wie in argus beobachten. Final muss eine review screen wie in argus ebenfalls vorhanden sein", "weil das am Schluss alles approved werden muss". Of 2026-12-29: "behalte alle optionen und funktionalitäten von heute bei". Taps of 2026-12-30: one review list for everything; the process of the Theme Machine as in the prototype.

Prototype: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX. It fixes the layout; colours, type and controls follow `DESIGN.md`. Where the two differ, this spec counts.

## Decisions taken (defaults; any can be changed before approval)

1. **Nobody searches by accident.** A list without a run has no search chosen; "Start run" is off until the analyst picks one. Wide search carries the word "Recommended".
2. **Only the chosen search can be changed.** The other two show what they would do. Which of the three is marked follows from the settings, so a setting can move the mark.
3. **ARP does not guess numbers before a run.** It says how many companies have a report and how many the stored data names. How many reports hold a search word is known only after a run.
4. **The cost limit starts at 25 USD**, as in Argus, and can be changed or emptied for each run.
5. **Clear results are approved as groups, and nothing can be submitted before.** This holds for the API too. An approval counts for the result the person saw: after a new result the company is open again.
6. **The Theme Machine keeps today's approval of the theme** on one page: description, sources and graph. The schema opens in a window from the head and does not stand on the page (the owner's words of 2026-12-30, 19:03). What the window "Draft Schema" of the prototype can change and the theme text come with the two specs that follow.
7. **The three choices of a way are Off, Include and Require** (chosen by the owner on 2026-12-30, 19:19). Include: a hit brings the company in, and one hit is enough. Require: without a hit the company drops out. With a required way, the included ones have no effect. Only the words on the pages change, also in the settings line and in Result: `can_find` and `must_match` keep their names and rules, and the pages never send a request that the API refuses with its old words.
8. **The funnel is made of dots, one dot per company** (the owner's words of 2026-12-30, 19:15), on Search and on Run. The companies that go on lie in the middle in colour, the others outside and faded. With more than 2,000 companies a dot stands for several, and a line says so: "One dot is 5 companies." On Run the funnel grows from left to right (the owner's words of 2026-12-30, 19:36).
9. **Industries have names.** "27" and "28" alone said nothing to the owner (19:17). The row is called "Industry", its choices "Electrical equipment", "Machinery" with their number of companies; the chosen ones have a tick, no choice is crossed out.
10. **Nothing stands below the three searches** (the owner's words of 2026-12-30, 19:27 and 19:28). "What ARP already knows" and "The same for all three searches" of the first prototype are gone. Study and Profile are one line above the searches, revenue share, risks and opportunities is a switch in stage 4 of each search, and the type of link is asked for in the window "Start run". The switch "Read the values of the schema" stands beside it in stage 4; it comes with the next spec, because no run reads these values before.

## Non-goals

- The window "Draft Schema", values that a run reads, "Classification" and "Values" (next spec). Their tabs are not shown before.
- The theme text with source numbers, the reading of whole source documents and the way into a new theme in five steps, "Ask ARP" in the graph (the spec after that). Until then a new theme starts with today's form.
- The 20 themes that come with ARP as a table on the overview, unless they are in the database: the overview shows what is stored.
- Off / Include / Require for Company Pages and earlier results. The approved backend knows them as switches under Search words, and so does the page.
- Weights, sending the list by itself, reminders.

## Slice 1: what a run needs in the backend

**Settings.** `RunSettings` gets three fields; they belong to scopes, profiles and studies, and stored ones without them have the default.

| Field | Values | Meaning |
|---|---|---|
| `models` | `cheap`, `normal` (default), `max` | `normal`: the models of the app, as today. `cheap` and `max`: `llm_model` and `llm_verifier_model` of the mode of the same name in `arp/extraction/steps.py::MODES`, and nothing else of it |
| `whole_report` | default false | the model gets the whole text of the company's newest usable report instead of passages; `passages` then has no effect |
| `without_report` | `keep` (default), `leave_out` | `leave_out`: a company whose `filing` is null and that has no stored hit (`theme-lab-known-data`) is left out by a filter, `left_out_by` `no_report`. It is the last filter. A company with a rating is never left out by it. In the stages its detail is "ARP has no report of this company, and you left these out." |

`CompanyScope` gets `search_chosen`, default false. `PUT …/companies` keeps what it is sent. `use-profile`, `use-study` and a started run set it to true. `GET …/companies` answers true also if the version has a run.

*Whole report.* "Newest usable" is the first by annual report before other documents, then by `published_at`, among the documents the matching uses. Its chunks go to the model in the order of the text. If they are longer than 400,000 tokens by the chunks' `token_count`, the rest from the first chunk that no longer fits is left out, and the result row gets `report_cut` true.
Search words, ways and small models work as without it: they decide whether the model reads, not what it reads. `evidence` of a stored match then holds only the passages a citation names. The company reading keeps its own passages. The type of link gets the passages the selection of today would give with `passages`, not the stored `evidence`.

`GET …/companies` gets `search`, worked out from the scope: `every` if search words are off, no way is chosen and no industry code filters; `narrow` if anything is on "Require" (search words, industry code, or a way in `must_match`); else `wide`. It gets `models`: for each of the three modes `reads` (the model of the three calls about an activity) and `checks` (the model that checks the company reading), and `small_models_tuned`, as slice 3 of `theme-lab-wide-search` defines it.

**The plan of a run.** `GET …/run-plan` answers

| Field | Meaning |
|---|---|
| `scopes` | for `to_read`, `all` and `failed`: the company ids. `to_read`: the rows of the list that have the `action` `read` while `read_again` is off. `all`: every row whose `action` is not `missing`. `failed`: the companies with the status `failed` in the newest run that are still in the list; empty without a run |
| `calls_per_company` | the most model calls for one company: 3 for each activity, 2 more with `company_reading`, 1 more with `link_types` |
| `cost_per_company_usd` | over the last up to five finished theme runs of the app with the same `models`, the same `whole_report` and the same `search`: their cost together, divided by their finished companies together; only runs that cost more than 0 and finished at least one company; null without one |
| `cost_limit_usd` | the limit of the theme version's newest run, null only if that run was started with an empty limit; 25 without a run and after a run from before this change |
| `schema_version` | of the schema the run would use; null before it is built |

**Starting.** `RunIn` gets `cost_limit_usd`, a number above 0 or null for no limit. Left out also means no limit, as today; the dialog of slice 3 always sends one. It is stored in the params of the run. A run stops as an Argus run does when finished companies cost that much; the ones being read finish. With `retry` the settings of the newest run count, as today, also `models`, `whole_report` and `find_in`; the limit is that of the request.
Scores of the small models are copied from the run that is repeated, and only companies without a score are scored. `POST …/run/continue` with `{"cost_limit_usd": …}` (a number, null for no limit, or left out to keep the limit) continues the newest run if it is stopped or failed, and removes the reason of the last stop, so a person can stop it again at once; else 409 "There is no stopped run to continue." The limit must be above what the run has cost so far, else 422 "The run has already cost 12.40 USD. Set a higher limit."

`RunView` gets `cost_usd`, `cost_limit_usd`, `stopped_for_cost`, `search`, `schema_version`, `started_at` and `started_by`; `RunSettingsUsed` gets `models` and `whole_report`. A run from before has `normal`, false and `cost_limit_usd` null. Who starts a run is stored from now on; `started_by` is null before. `GET …/runs` gives all runs of the theme version, newest first: `run_id`, `search`, `models`, `state`, `companies` (how many), `read` (how many the model read), `schema_version`, `started_at`, `started_by`, `cost_usd`, `cost_limit_usd`.

**What ARP has.** `GET …/companies/coverage` answers for every company of the index, whatever the filters say: `company_id`, `reports` (stored documents that are not proxy statements), `newest_report` and `oldest_report` (`day`, `kind`; null without one; the day is `published_at` and may be null), `values` (rows of `company_facts` with `valid_to` null and a status other than `rejected`), `newest_value` and `oldest_value` (by `period_end`, null without one). `fetchable` is true if no report is stored but a run looks for one by itself or finds an uploaded file (`filing` of the list is not null). It takes a fixed number of queries, whatever the number of companies.

## Slice 2: the overview, Theme Machine and Companies

**Addresses.**

| Page | Address |
|---|---|
| Overview | `#/rdLab` |
| Theme Machine | `#/rdLab/machine/<theme>/<version>`; ways into a new graph: `#/rdLab/machine`, `…/machine/new`, `…/machine/extend/<theme>/<version>`, `…/machine/version/<theme>/<version>`, with `?signal=` as today |
| Companies | `#/rdLab/companies/<theme>/<version>` |
| Search & Results | `#/rdLab/search/<theme>/<version>/<tab>`; `tab` is `search`, `run`, `review`, `result`, `changes` or `delivery`; without one it is the tab of `next_step`, or `search` if that is another page |

Old addresses lead to the new ones and replace themselves in the history: `graph` (with its ways), `activities` and `schema` to `machine`; `results` to `search/…/result`; `overview/<theme>/<version>` to the page the theme waits on. `theme/<id>` and `run/<id>` keep working. `ThemeState.next_step` gets the values `machine`, `companies`, `search`, `run`, `review`, `changes` and `delivery` in place of the five of today:

| `next_step` | when, the first that fits |
|---|---|
| `machine` | the theme is not approved |
| `delivery` | the ratings wait for approval |
| `run` | the newest run is going, stopped or failed |
| `changes` | a quarterly review is open and has undecided changes, or `reviews` is `can_start` and a company has a new filing |
| `companies` | no index is chosen |
| `search` | there is no run, or a company has a new filing |
| `review` | `points_open` or `clear_open` is above 0 (slice 4; before it `unclear` or `unclear_levels` of today) |
| `delivery` | else |

`next_text` names what waits, as today. The left pane shows Overview and, for the open theme, "1. Theme Machine", "2. Companies", "3. Search & Results", with the marks of today; a page the theme has not reached has no link. Research Desk and the risks stay in the pane.

**Overview.** The button "New list" opens `machine`. "Your lists" has the columns List, 1. Theme Machine, 2. Companies, 3. Search & Results, Delivery, Next review; one row per theme and version, the name with ", version 2" where a theme has more than one. A click on the row opens the page the theme waits on, each cell with a link its own page. The words:

- Theme Machine: "Approved, version 1", "In review", "Sent back", "3 of 13 boxes to check", "ARP is building it", "Not started".
- Companies: "1,249, MSCI World", or "Not chosen yet". The number is that of the chosen index, before any filter.
- Search & Results: "Running", "Stopped", "Failed", "No run yet", "7 points to review" (before slice 4 `unclear` and `unclear_levels` together), "745 clear results to approve" (from slice 4), "Reviewed"; the first that fits.
- Delivery: "Not submitted yet", "Waits for approval", "Sent back", "Approved 12 Oct 2026", "Sent 12 Oct 2026".
- Next review: the name of the open review, else "–".

Only a cell that waits for a person is amber. Below stands "Emerging radar signals" as today, with "Start" and "Open Theme Radar". `ThemeState` gets `source_name` and `source_count` for the list.

**Theme Machine** holds on one page, from top to bottom, what Theme Graph, Activities, Schema and the overview of one theme hold today: "About this theme" (name, description, what belongs and what does not; "Edit" opens today's form in the page while the theme is a draft), "Sources", "Theme Graph" with the check of its boxes, and "Versions". No table of the schema stands on the page. The button "Schema" in the head opens a window: before the approval it holds "What the schema gets for each activity", after it the values of the schema, with "Open in Schema Workbench", or "Build the schema" where there is none. Beside it stands the one next action: "Submit theme", "Take back", "Send back" and "Approve theme" with today's rules, and after the approval "Next: Companies". The approval is a button that is held (`HoldButton`).

**Companies** has the settings Study (`SavedSelects`), Index or portfolio, Region, Sector and "Companies without a report" ("Keep them" / "Leave them out"), each with the number it leaves out. Below stands "What ARP already has" with the choice "All", "Report and ledger", "Report only", "Ledger only", "Neither" (a report counts here if it is stored), each with its number, and the table Company, Newest report (day and kind), Oldest report ("Only this one" if there is one), In the ledger ("242 values" or "–"), Newest value, Oldest value, In the run. "In the run" says
"Will be read", "New report, will be read", "ARP looks for its report" (`fetchable`), "Has a result", "Read again", "No report", "ARP knows something" (no filing, a stored hit), or "Left out: sector". "Check anyway", its "Undo" and "Upload report" stay in the row. Under the table: "A company without a report is not ruled out. It waits until there is one, or ARP looks for it in the run." The button "Next: Search" opens the tab Search; it is off without an index. A study or profile that is loaded changes this page and Search.

**Between the slices** nobody loses a function:

- Until slice 3 the tab Search shows today's settings that are not on Companies any more, with today's "Start run"; Run shows today's `RunProgress`.
- Until slice 4 Run keeps today's decision on unclear companies, with its panel, and its button is "Next: Result"; Review is not shown, and `review` leads to `run` if `unclear` is above 0, else to `result`, where a missing level is set today.
- Until slice 5 Result keeps today's submit, take back, send back, approve, export, save or send and send to project; Changes and Delivery are not shown, `delivery` leads to `result` and `changes` to `search`.

## Slice 3: Search and Run

**Search** starts with "Choose one of three searches" and three columns side by side, on a phone one below the other: "Narrow search", "Wide search" with "Recommended", "Search every company". Each says what it does, "Use it when" and "The catch" (texts of the prototype), then the five stages from top to bottom, with a funnel of dots between them (decision 8), as wide as the share of the companies that are left: 1 Companies, 2 Reports and Company Ledger, 3 Preselection, 4 The model reads, 5 You decide. The chosen one has a full border and "Chosen"; the others the button "Choose this search".

"Choose this search" saves the settings of stage 3 and leaves all others as they are:

| | Search words | `find_in` | Industry code | Similar meaning | Reported segments | Supply chain |
|---|---|---|---|---|---|---|
| Narrow | Require | all three | Off | Off | Off | Off |
| Wide | Include | all three | Off | Include, 50 | Include | Include |
| Every company | Off | all three | Off | Off | Off | Off |

`near_words` is on in all three. Every scope change of the page saves at once, sets `search_chosen`, and moves the mark to the column of the answer's `search`, with the line "These settings are now a narrow search." if it moved by a single setting.

*Stage 1*: "1,249 companies", without the ones the filters leave out. *Stage 2*, from the coverage and only for the companies of stage 1: "751 have a report", "152 only in the Company Ledger", "346 have neither", and below it "ARP looks for the report of 40 of them" if companies with neither are `fetchable`. *Stage 3* in the chosen column holds the rows Search words, Similar meaning, Industry, Reported segments and Supply chain with Off / Include / Require; the texts, "Finds 41", the closest companies 25 / 50 / 100, the industries (decision 9; below them "From the company's official industry number (NACE)."), and the line for the choice below are those of slice 3 of `theme-lab-wide-search`, with "Include" for its "Can find" and "Require" for its "Must match" (decision 7). Under Search words stand the switches "Also look in: Reported segments, Company Pages, Earlier theme results" with the number each finds (`found`), "Words may stand a little apart" (`near_words`), and "Search words by activity", a window with the words of each activity. On a draft they can be changed there; on an approved version it says "The words belong to the approved theme. Start a new version to change them."
*Stage 4* holds Read per report "6 / 10 / 12 / 20 / 24 passages / The whole report", Models "Low cost / Standard / Highest quality" with the line "gemini-3.8-flash reads", and "gemini-helium checks revenue share, risks and opportunities" if these are read, "Small models sort out first" with its warning, "Reported revenue decides", and "Read revenue share, risks and opportunities" (`company_reading`) with "For each company in the theme." Its end says "Up to 2,253 model calls", `calls_per_company` times the companies `to_read`, and, if the newest run had this `search`, "Last run: the model read 106 reports." With whole report on: "A whole report can cost many times more than 12 passages."
*Stage 5*: "Doubtful companies come to you, under Review."

Above the columns stands one line: Study and Profile (`SavedSelects`), "Undo changes" while they differ from what is saved, "Save study" and "Save profile" (`SaveBar`). While a run goes it is locked. The three searches are not profiles; the built-in profiles stay. Below the columns stands nothing.

**Starting.** "Start run" opens a dialog: "Reports to read" with "New and changed" (`to_read`), "All companies" (`all`) and "Failed last time" (`failed`), each with its number, the first with companies chosen, and "All companies" if the saved `read_again` is on (this choice takes the place of the setting "Companies with a result"); "Who counts as part of the theme?" with the types of link, the chosen ones with a tick, and the switch "Read the type of link", which hides them when it is off; one line with the search, the passages, the models and the schema version; "Up to 318 model calls", Expected cost ("about 4.20 USD" from `cost_per_company_usd` times the companies, or "Not known yet. No run like this one has finished."), "Cost limit in USD" (filled with `cost_limit_usd`), "Cancel" and "Start". Start is off with 0 companies and with a limit that is not above 0; an empty limit means none and says "No limit". Nothing is sent before Start. All three start with the settings the dialog shows (`retry` false); the ids of the choice go into `company_ids`. The types of link are saved when they are changed, as today. If only filters or types of link changed and nothing is to read, the page and the dialog have the button "Apply filters" as today. The blocks of `theme-lab-quarterly-review`, "Between reviews", and of ratings that wait for approval show their sentence beside the button, which is off.

**Run** shows the newest run: a funnel of dots from left to right with the five stages and their numbers, the running stage in the colour of a run. The numbers are those of the companies of this run (`rows` of `RunView`) and always add up: companies of this run; have a report; go to the model (no `not_read`; while the run goes, those already known); read; need you / fit. A company that only stored data names counts as "no report" and as one that needs you. If the list has more companies than the run, a line says "1,239 companies are not part of this run. They keep their result or wait for a report." Above: "41 of 106 done", "You can leave this page, ARP goes on.", "2.10 of 25 USD". The table "Result by company" with Company, Status ("In progress", "Done", "Not read", "Failed", "Stopped", "No report") and Result, with a choice by status and its numbers; "Model calls" lists the calls of the run (`GET /api/runs/{run_id}/calls`) with company, stage, model, tokens and time, a click opens the call as in Argus.

**The funnel of Run grows from left to right.** At the start only stage 1 is there, with a dot for every company of this run (decision 8). In each stage the dots come in, the ones that drop out turn grey and stay there, the others move on to the right, and only then the name and the number of the next stage appear. A paler trace of the dots that moved on stays, so the shape of the funnel remains. While the search runs, the dots wait in stage 3. In stage 4 every company moves on by itself when its report has been read; in stage 5 the ones that fit, may fit or need you keep their colour and the others turn grey. The movement never shows more than the run has reached, and it catches up when the page is opened in the middle of a run. Numbers on the page are at no time ahead of the run and are right without the movement. A run plays once per visit to the app; after the end "Show it again" plays it from the start. With reduced motion set in the system nothing moves: the funnel stands as far as the run has come, and "Show it again" is not there. Stages that have not been reached are in the page for a screen reader. The movement is drawn in the browser from the numbers the page has anyway; no new endpoint.
"Stop run" while it goes; "Continue run" after a stop or failure. After a stop for cost: "The run reached its limit of 25 USD. 60 of 106 companies are done.", and "Continue run" asks for a higher limit. "Read failed companies again" (`retry` true, with the limit of the newest run) and "Upload report" as today. "All runs of this list" below: Run, Schema, Status, Started, Cost. At the end "Next: Review". The page asks for news at most every 3 seconds and only while a run goes. Sentences for `phase` and `small_models_failed` are those of `theme-lab-wide-search`.

## Slice 4: Review and Result

**Approving clear results.** `GET …/clear` gives three groups, each with `group`, `companies` (`company_id`, `name`, `approved_by`, `approved_at`, both null while open). `PUT …/clear` with `{"company_ids": [...], "approved": true}` approves these companies or takes it back, role analyst, and answers with the same. A company is in at most one group:

| `group` | companies of `GET …/ratings` with no `decision`, no `correction`, not `kept`, without a decided change in the open review, and |
|---|---|
| `in_theme` | a level High, Medium or Low |
| `no_link` | the level None and no `not_read` |
| `not_found` | a `not_read` |

- An approval is stored with the `run_id` and the level of the rating, in a `JsonDocumentRepo` namespace `theme_lab_clear`, key `builder_key`. It counts only while both are the same.
- A decision, a correction or a decided change in a quarterly review is the person's word, so it needs no approval. Undone, the company is open again.
- While the ratings wait for approval or are approved, also for lists from before this change, `clear_open` and `points_open` are 0.
- 422 "The results have changed. Look at them again." if a company is in no group; then nothing is stored. 409 with today's sentences while the ratings wait for approval or are approved, and 409 "The run is not finished, so the list is not complete." while a run goes.

`ThemeState.ratings` gets `clear_open`, the number of companies without an approval, and `points_open`, the companies that need a person: decision `open`, level Unclear, or "belongs" with the level None. `ratings-submit` answers 409 "745 clear results are not approved yet. Approve them under Review." ("1 clear result is not approved yet. Approve it under Review.") while `clear_open` is above 0; the refusals of today come first.

**Notes.** `AssignmentIn` gets `note`, up to 2,000 characters, default empty; it is stored as the comment of the decision behind today's text, after ": ". `CompanyRating` gets `decided_by`, `decided_at` and `note`, null without a decision. A correction to High, Medium or Low of a company whose decision is `open` first records "belongs", then the correction; undoing it takes back both. To None it is 422 "Reject the company instead."

**Review** is one list, built like the review of Argus. Its head says "7 need your decision" or "Nothing left to review". The choice "Needs you 7", "Companies", "All" filters it; values join with the next spec. A row has Company, "ARP proposes" ("In the theme, minor", "Unclear", "No level yet"), Confidence. The panel beside it shows the quote with its source, "Why it is here" (the reason) and "Steps" (its way through the stages), a note, and three buttons:

| Button | Does | Key |
|---|---|---|
| Approve | "belongs"; off without a level (Unclear or None), with "ARP has no level for it. Choose one with Override." | A |
| Override | opens the choice Pure play, Significant, Minor (today's words) with a reason that has to be given, then a correction | E |
| Reject | "left_out"; for a company without a `decision` (level Unclear) a correction to None with the note as its reason, "Rejected in Review" without a note | R |

After a decision the next open row is chosen, and a toast names it with "Undo". Arrow keys move the choice. Keys do nothing while a text field has the focus. With "Select" several rows can be approved or rejected at once; rows without a level are left and named: "2 have no level and stay open." Under "All" a decided row can be opened and changed.

Below stands "Clear results. You approve these too, a whole group at a time.": "In the theme", "Read, no link to the theme", "Not found by the search", each with a sentence, its number, "See them" (the list, each with "Correct") and "Approve all 96", after it "Approved by … at 17:54" and "Undo". A group is not shown at 0. "498 companies have no report. They are not part of the list." stands below if there are any. "Next: Result" is off while `points_open` or `clear_open` is above 0. When both are 0, a table shows how many were Approved, Overridden and Rejected.

**Result** shows what Results shows today, from slice 5 on without the submit, approval, export and send: the graphic with "Chart" / "Table", the line of the settings with "Change the search", the ratings with their filters, "Correct", the panel, and the risks. The names of the fields, reasons and ways, the field "Reranker and NLI" and "Found by" are those of slice 3 of `theme-lab-wide-search`; `known_only` reads "No report, but ARP knows something", `no_report` "No report"; the places `pages` and `earlier` are called "Company Page" and "earlier theme results". While something is open in Review a line says "Preliminary. 7 points and 745 clear results are open." with a link. A corrected company of a clear group is no longer open.

## Slice 5: Changes and Delivery

**Changes since last quarter** is the page of slice 2 of `theme-lab-quarterly-review` as a tab, with its words, its form, its rows and rules, without the head's four buttons of the approval and without its switch to "Delivery". Its button "Go to Companies" is "Go to Search". It has a number for the undecided changes. Without any approved list of the theme it says "There is no approved list to compare with yet. It starts with the second delivery."

**Delivery** says "You submit the list, a second person approves it, then you export it. After that the list, its reasons and the settings are frozen." It holds, with today's rules and texts: "Submit list" (`ratings-submit`), "Take back", "Send back", "Hold to approve list", the export "Public" / "Internal", "Save or send", "Send to project Themes". "Submit list" is off while something is open, with one line for each: "7 points to review", "745 clear results to approve", "3 changes to decide", each with its link. The table of quarters has Quarter, Delivery, Status, Companies: one row per review, newest first; without a review one row "This list". The list approved before the first review stays as the last row: "First list", Delivery "–", "Approved" with its date, its number of companies, and "See list" with its members. "See list" opens the theme list of that row: Company, Status (only for a review), Exposure, Link, Reason. A list before its approval says "Preview. You can export it after the list is approved."

`theme-lab-quarterly-review` says "Results" and "Companies" for places that are now Result and Search. After an approved review "Start run" and "Apply filters" are off as it says, with a link to the tab Changes.

**On a phone** every table of the five slices has its rows as blocks, the tabs scroll inside their own row, and no page scrolls sideways. Slices 2 to 5 each update `.claude/skills/verify/features/README.md`. After slice 5 no code of the pages they replace is left.

## Tests that change

- Hidden and unit tests of earlier Theme Lab specs that open `graph`, `activities`, `schema`, `companies`, `results` or `overview` keep their Given, When and Then; the test-writer adapts how they find the page and the control, slice by slice, and lists each in the holdout PR. The same for the title "Themes & Radar", now "Overview".
- Tests that submit ratings approve the clear results first (slice 4).
- Retired, because the thing is gone: tests that a theme has five steps, that its overview page shows a table of the steps, and that `next_step` has the five old values.
- Not built and replaced here: `theme-lab-wide-search` AC-33 to AC-46 and AC-63 to AC-68 (by the rows of slice 3 and AC-108 to AC-110); `theme-lab-quarterly-review` AC-35 to AC-48, AC-67 to AC-74 and AC-80 to AC-83 (by the rows of slice 5). `theme-lab-wide-search` AC-61 stays as it is.

## Not proven

- What a whole report costs and whether it finds more. The first such run needs the owner's own yes.
- Whether "Wide search" as set here finds the right companies that "Narrow search" misses. The numbers after the first real run show it.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34
- Slice 2: AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50, AC-51, AC-52
- Slice 3: AC-53, AC-54, AC-55, AC-56, AC-57, AC-58, AC-59, AC-60, AC-61, AC-62, AC-63, AC-64, AC-65, AC-66, AC-67, AC-68, AC-69, AC-70, AC-71, AC-72, AC-73, AC-74, AC-75, AC-76, AC-77, AC-78, AC-79, AC-80, AC-81, AC-82, AC-83, AC-84, AC-133, AC-134, AC-135, AC-136
- Slice 4: AC-85, AC-86, AC-87, AC-88, AC-89, AC-90, AC-91, AC-92, AC-93, AC-94, AC-95, AC-96, AC-97, AC-98, AC-99, AC-100, AC-101, AC-102, AC-103, AC-104, AC-105, AC-106, AC-107, AC-108, AC-109, AC-110, AC-111, AC-112
- Slice 5: AC-113, AC-114, AC-115, AC-116, AC-117, AC-118, AC-119, AC-120, AC-121, AC-122, AC-123, AC-124, AC-125, AC-126, AC-127, AC-128, AC-129, AC-130, AC-131, AC-132, AC-137

## Acceptance

The examples in the rows:

- **The six**: the approved theme "Electrolyser makers", version 1, one activity with the search word "electrolyser", the index "Test index" with six companies without CIK and LEI; the reports are English and hold words of what the activity covers; `company_reading` and `link_types` off. A, B and E have one stored annual report with the word, C one without it, D nothing at all, F two annual reports without the word (28 February 2026 and 2025) and three values in the Company Ledger (31 December 2025, 2024 and 2023). No stored text, segment or earlier result holds the word unless a row says so.
- **The run**: the six, after a finished run with the narrow search. The stand-in for the model says for A "include", Medium, sure; for B "uncertain", Low, confidence 0.5; for E "exclude", sure; the quotes of A and B stand in their reports. C and F are `no_search_word`.
- **The review**: as in `theme-lab-quarterly-review`, with its companies A to F. It is used only where a row names it.
- **What must stay** (the functions of today): new graph, extend, new version, "Find sources", "Upload PDF", rebuild, approve, reject and undo a box, submit, take back, send back and approve a theme, build a missing schema, open it in the Schema Workbench, index, region, sector, industry code, check anyway, upload a report, profile and study (use, save, replace), every setting of a run, apply filters, start, stop, continue and repeat a run, decide, correct and undo, the graphic with its lists, search for any company, the reading panel, risks, export, save or send, send to project Themes, Theme Radar signals.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | A scope stored before this change, the version has no run | `GET …/companies` | `models` is `normal`, `whole_report` false, `without_report` `keep`, `search_chosen` false; `search` is `narrow` | holdout |
| AC-2 | A version with a run and a scope from before this change | `GET …/companies` | `search_chosen` is true | holdout |
| AC-3 | The six; search words off, no way chosen | `GET …/companies` | `search` is `every` | holdout |
| AC-4 | The six; `can_find` `words`, `segments` | `GET …/companies` | `search` is `wide` | holdout |
| AC-5 | The six; `can_find` `words`, `must_match` `segments` | `GET …/companies` | `search` is `narrow` | holdout |
| AC-6 | The six; search words off, industry code 27 chosen as a filter | `GET …/companies` | `search` is `narrow` | holdout |
| AC-7 | The six; `without_report` is `leave_out` | `GET …/companies` | D is in `left_out` by `no_report`; the other five are rows | holdout |
| AC-8 | As AC-7; D has a reported segment "Electrolysers" | `GET …/companies` | D is a row with the `action` `read` | holdout |
| AC-9 | The six; `models` is `max` | a run is started | its two model names in the params are `llm_model` and `llm_verifier_model` of `MODES["max"]`; its passages and its threshold for the confidence are those of a run with `normal` | unit |
| AC-10 | The six; `models` is `normal` | a run is started | the model calls of the run name the same models as before this change | holdout |
| AC-11 | The six; `whole_report` is true; the report of A has 40 chunks, the word stands in one | a run is started | the prompt of the first call for A holds the text of all 40 chunks in the order of the report | holdout |
| AC-12 | The six; `whole_report` is true | a run is started | C is `no_search_word`, without a model call | holdout |
| AC-13 | `whole_report` is true; the report of A has 500,000 tokens | a run is started | the prompt holds at most 400,000 tokens of it; the result row of A has `report_cut` true | unit |
| AC-14 | `whole_report` is true; F has reports of 2026 and 2025, both with the search word | a run is started | the prompt for F holds text of the report of 2026 and none of 2025 | holdout |
| AC-15 | `whole_report` and `link_types` are on; the report of A has no citation | a run is started | the call for the type of link gets the passages today's selection gives | unit |
| AC-16 | The six, no run | `GET …/run-plan` | `to_read` and `all` hold A, B, C, E, F; `failed` is empty; `calls_per_company` is 3; `cost_per_company_usd` null; `cost_limit_usd` 25 | holdout |
| AC-17 | The six; `company_reading` and `link_types` on | `GET …/run-plan` | `calls_per_company` is 6 | holdout |
| AC-18 | The run; E failed in it | `GET …/run-plan` | `failed` holds E; `all` holds A, B, C, E, F | holdout |
| AC-19 | Two finished runs of any themes with the settings of the scope cost 1.00 USD for 2 companies and 2.00 USD for 8; a third with `whole_report` cost 50 USD | `GET …/run-plan` | `cost_per_company_usd` is 0.3 | holdout |
| AC-20 | A newest run from before this change, without a limit in its params | `GET …/run-plan` | `cost_limit_usd` is 25 | holdout |
| AC-21 | The six, no run | a run is started without the field `cost_limit_usd`, another one with null | neither has a limit; both read all five companies | holdout |
| AC-22 | The six | a run is started with `cost_limit_usd` 5 | `RunView` has `cost_limit_usd` 5, `cost_usd`, `stopped_for_cost` false, and `GET …/run-plan` then gives 5 | holdout |
| AC-23 | A run with the limit 1 USD; the first company costs 1.20 USD, one is read at a time | the first company is done | the run stops with `stopped_for_cost` true and state `stopped`; A keeps its result, the others are not read | unit |
| AC-24 | A stopped run with the cost 1.20 USD and the limit 1 USD | `POST …/run/continue` with 1.10 | 422 "The run has already cost 1.20 USD. Set a higher limit." | holdout |
| AC-25 | As AC-24 | `POST …/run/continue` with 25 | the run goes on and reads only the companies that are left; `stopped_for_cost` is false, and a stop by a person then ends the reading at once | unit |
| AC-26 | The run is finished | `POST …/run/continue` with 25 | 409 "There is no stopped run to continue." | holdout |
| AC-27 | A run with `models` `cheap` and `whole_report` true; then the scope is set to `normal` and passages | a run is started with `retry` true | `RunSettingsUsed` has `cheap` and `whole_report` true | holdout |
| AC-28 | A run with `small_models`; A has a score, B has none | a run is started with `retry` true for A and B | the small models score only B | unit |
| AC-29 | The run, then a second one with search words off | `GET …/runs` | two rows, the newer first, with `search` `every` and `narrow`, `companies` 5 and 5, `read` 5 and 3 | holdout |
| AC-30 | The six | `GET …/companies/coverage` | F: `reports` 2, `newest_report` 2026-02-28 and `oldest_report` 2025-02-28 with their kind, `values` 3, `newest_value` 2025-12-31, `oldest_value` 2023-12-31; D: 0, null, null, 0, null, null; `fetchable` is false for all six | holdout |
| AC-31 | The six, and D has a CIK | `GET …/companies/coverage` | D: `reports` 0, `fetchable` true | holdout |
| AC-32 | The six; Region is set so that F is left out | `GET …/companies/coverage` | F is there as before | holdout |
| AC-33 | An index with 10 and one with 1,000 companies | `GET …/companies/coverage` | the same number of queries | unit |
| AC-34 | `PUT …/companies` was never sent for a theme | `use-profile` with "Standard" | `search_chosen` is true | holdout |
| AC-35 | The run | `#/rdLab/graph/<theme>/1`, `…/activities/…`, `…/schema/…` and `…/results/…` are opened one after the other | the first three show "Theme Machine" at `#/rdLab/machine/<theme>/1`, the last "Search & Results" at `#/rdLab/search/<theme>/1/result`; "back" of the browser does not return to the old address | holdout |
| AC-36 | An approved theme | the left pane is read | the theme has exactly the entries "1. Theme Machine", "2. Companies", "3. Search & Results"; above stands "Overview" | holdout |
| AC-37 | A theme that is a draft | the left pane is read | "2. Companies" and "3. Search & Results" have no link | holdout |
| AC-38 | The run | the overview is open | the row "Electrolyser makers" reads "Approved, version 1", "6, Test index", "1 point to review", "Not submitted yet", "–" | holdout |
| AC-39 | An approved theme without an index | the overview is open | the row reads "Not chosen yet" and "No run yet" | holdout |
| AC-40 | One theme for each line of the table of `next_step` | `GET /api/theme-builder/themes` | each has the value of its line | unit |
| AC-41 | A theme that is a draft with 3 of 13 boxes open | its row on the overview is clicked | Theme Machine is open; the overview had said "3 of 13 boxes to check" | holdout |
| AC-42 | Journey: a draft with a graph and one open box, opened from the overview | the box is approved, "Submit theme" is clicked, "Approve theme" is held, the page is reloaded | "Next: Companies" is there; "Schema" in the head opens the window with the values of the schema | holdout |
| AC-43 | A theme that is a draft | Theme Machine is open | the page has the headings "About this theme", "Sources", "Theme Graph", "Versions" in this order; no table of the schema is on the page | holdout |
| AC-44 | The six | Companies is open | the choice reads "All 6", "Report and ledger 1", "Report only 4", "Ledger only 0", "Neither 1" | holdout |
| AC-45 | The six | "Neither" is chosen | the table holds only D, with "No report" under "In the run" | holdout |
| AC-46 | The six | Companies is open | the row of F shows 28 Feb 2026, 28 Feb 2025, "3 values", 31 Dec 2025, 31 Dec 2023; the row of A shows "Only this one" | holdout |
| AC-47 | The six | "Leave them out" is chosen, the page reloaded | D reads "Left out: no report"; the setting shows 1 | holdout |
| AC-48 | The six | Sector is set so that B is left out, then "Check anyway" of B is clicked | B reads "Will be read" | holdout |
| AC-49 | No index is chosen | Companies is open | "Next: Search" is off | holdout |
| AC-50 | The run | each function of the list "What must stay" is looked for | each is there and works | evaluator |
| AC-51 | The overview, Theme Machine and Companies with the demo pack | they are open at 390, 1024 and 1440 px, in dark and light | rows are blocks at 390 px; no page scrolls sideways; only what waits for a person is amber; nothing jumps while data loads | evaluator |
| AC-52 | A list with `unclear` 0 and `unclear_levels` 1, before slice 4 | Overview is open and the row is opened | the cell reads "1 point to review"; the tab Result opens | unit |
| AC-53 | The six, no run, no search chosen | the tab Search is open | three columns "Narrow search", "Wide search" with "Recommended", "Search every company"; none reads "Chosen"; "Start run" is off | holdout |
| AC-54 | As AC-53 | "Choose this search" of Wide search is clicked, the page reloaded | Wide search reads "Chosen"; `GET …/companies` has `can_find` `words`, `meaning`, `segments`, `chain`, `search_words` false and `search` `wide` | holdout |
| AC-55 | Wide search is chosen, passages are 24, models "Low cost" | "Choose this search" of Narrow search is clicked | search words are on "Require", every way "Off"; passages are still 24 and models "Low cost" | holdout |
| AC-56 | Wide search is chosen | Search words are set to "Require" | Narrow search reads "Chosen", with "These settings are now a narrow search." | holdout |
| AC-57 | Wide search is chosen | the two other columns are read | they have no control but "Choose this search" | holdout |
| AC-58 | Narrow search is chosen | the tab is read | "A company needs: search words." is there | holdout |
| AC-59 | Narrow search is chosen | "Include" is chosen for Reported segments | "A company needs: search words. “Include” has no effect beside “Require”." | holdout |
| AC-60 | Wide search is chosen; the index has codes 27 and 28 | "Include" is chosen for Industry, the page reloaded | both industries are on with their names and without a crossed-out one, and the row shows "Finds" with its number | holdout |
| AC-61 | Wide search is chosen | "100" is chosen for Similar meaning, the page reloaded | "Finds 100 per activity" | holdout |
| AC-62 | Narrow search is chosen | "Small models sort out first" is switched on | "Not tested for this theme yet. It can leave out companies that fit."; switched off again, `small_models` is false | holdout |
| AC-63 | Narrow search is chosen; two companies have a segment with a search word | the tab is read | the switch "Reported segments" under Search words is on and shows 2; switched off and reloaded, `find_in` is `pages`, `earlier` | holdout |
| AC-64 | Narrow search is chosen | the tab is read | "6 companies", "5 have a report", "Up to 15 model calls" | holdout |
| AC-65 | "The whole report" is chosen | the page is reloaded | `whole_report` is true, and the note on the cost of a whole report is there | holdout |
| AC-66 | Narrow search is chosen | "Highest quality" is chosen | the line names `llm_model` of `MODES["max"]` as the one that reads; with revenue share, risks and opportunities on also the one that checks | holdout |
| AC-67 | Narrow search is chosen, no run | "Start run" is clicked | the dialog reads "New and changed 5", "All companies 5", "Failed last time 0", "Up to 15 model calls", "Not known yet. No run like this one has finished.", and the limit 25; no run has started | holdout |
| AC-68 | Stages with 1,249, 751 and 106 companies; one with 5,000 | the funnel is drawn | each stage has as many dots as companies come in, and as many coloured ones as go on; with 5,000 no more than 2,000 dots, and the line says how many companies a dot is | unit |
| AC-69 | The six; Region is set so that F is left out | the tab Search is open | stage 1 reads "5 companies", stage 2 "4 have a report" and "1 has neither" | holdout |
| AC-70 | The run | "Start run" is clicked, "All companies" chosen, "Start" clicked | the new run has the five companies A, B, C, E, F | holdout |
| AC-71 | The run, in which E failed | "Start run" is clicked, "Failed last time" chosen, "Start" clicked | the new run has only E | holdout |
| AC-72 | Narrow search is chosen | the tab Search is open | one line above the three searches has Study, Profile, "Save study" and "Save profile"; below the searches stands no setting | holdout |
| AC-73 | Narrow search is chosen | "Read revenue share, risks and opportunities" is switched on in stage 4 and the page reloaded | it is on; `GET …/companies` has `company_reading` true, and the line of the models also names the one that checks | holdout |
| AC-74 | The dialog is open, "Read the type of link" is on | "Supplies parts" is clicked, the dialog closed with "Cancel" and the page reloaded | opened again, the dialog has a tick at "Supplies parts"; no run has started | holdout |
| AC-75 | The six after a finished run, the saved `read_again` is on | "Start run" is clicked | "All companies 5" is chosen; "New and changed" counts 0 | holdout |
| AC-76 | The dialog is open | 0 is typed as the limit, then the field is emptied | "Start" is off, then on with "No limit" | holdout |
| AC-77 | Journey: the six; opened from the overview by its row | Narrow search is chosen, "Start run" and "Start" are clicked, the run finishes, the page is reloaded | the tab Run shows 5 companies of this run, 5 have a report, 3 go to the model, 3 read, 1 needs you; the button to the next tab is there | holdout |
| AC-78 | The run is going, 1 of 5 done | the tab Run is open | "1 of 5 done", a stage in the colour of a run, "Stop run"; the page updates without a reload | holdout |
| AC-79 | A run stopped for cost at the limit 1 USD | the tab Run is open | "The run reached its limit of 1 USD. 1 of 5 companies is done."; "Continue run" asks for a limit and starts only with one above the cost | holdout |
| AC-80 | The run | "Model calls" is chosen | one row per stored call with company, stage, model, tokens and time; a click shows prompt and answer | holdout |
| AC-81 | Two runs | the tab Run is open | "All runs of this list" has two rows, the newer first | holdout |
| AC-82 | Any run, also one that failed for one company or was stopped | the numbers of the funnel are added up | every company of the run is in exactly one of: no report, not found, being read or waiting, read, failed, stopped | unit |
| AC-83 | `small_models_failed` is 3; another run has `phase` `meaning` | the tab Run is open | "Reranker and NLI did not run for 3 companies. The large model read them."; "Comparing the reports with the theme by meaning." | unit |
| AC-84 | Search, the dialog and Run | they are open at 390, 1024 and 1440 px, in dark and light | the three searches can be compared without scrolling sideways at 1440 px; Off, Include and Require can be told apart without colour; the dialog is used with the keyboard alone | evaluator |
| AC-85 | The run | `GET …/clear` | `in_theme` holds A, `no_link` E, `not_found` C and F; none is approved; `ThemeState.ratings` has `clear_open` 4 and `points_open` 1 | holdout |
| AC-86 | The run; B was decided | `ratings-submit` | 409 "4 clear results are not approved yet. Approve them under Review." | holdout |
| AC-87 | As AC-86; all four were approved with `PUT …/clear` | `ratings-submit` | the ratings wait for approval; `clear_open` and `points_open` are 0 | holdout |
| AC-88 | A list approved before this change | `GET /api/theme-builder/themes` and the tab Result are read | `clear_open` and `points_open` are 0, `next_step` is `delivery`, and there is no line "Preliminary" | holdout |
| AC-89 | A, C, E and F are approved | a new run reads A again with another report | A is open again, C, E and F are still approved | holdout |
| AC-90 | The run | `PUT …/clear` with A and B | 422 "The results have changed. Look at them again."; A is not approved | holdout |
| AC-91 | A is not approved | A is corrected to High | A is in no group; `clear_open` is 3. The correction undone, A is in `in_theme` and open | holdout |
| AC-92 | The ratings wait for approval | `PUT …/clear` with A | 409 "The ratings wait for approval. Take them back before you change one." | holdout |
| AC-93 | A person with the role viewer | `PUT …/clear` with A | 403 | holdout |
| AC-94 | CL1, after any order of run, approve, undo, correct, decide, submit, take back | `clear_open` is 0 or not | a list is submitted only if every company in it has a decision, a correction, a decided change or an approval of its present result | unit |
| AC-95 | The run | `…/companies/B/assignment` with `belongs` and the note "Pilot plant only" | the rating of B has `decided_by`, `decided_at` and `note` "Pilot plant only" | holdout |
| AC-96 | The run; B is open | B is corrected to High with a reason | B has the decision `belongs` and the level High. The correction undone, B is open again | holdout |
| AC-97 | The run; B is open | B is corrected to None | 422 "Reject the company instead."; B is still open | holdout |
| AC-98 | The run | the tab Review is open | "1 needs your decision"; the row of B reads "In the theme, minor", "50%"; the panel has its quote, Approve, Override and Reject; "Next: Result" is off | holdout |
| AC-99 | The run; the keys are not in a text field | A is pressed | B is approved; a toast names B with "Undo"; undone, B is open again | holdout |
| AC-100 | The run; the level of B is None and it is open | the tab Review is open | Approve is off, with "ARP has no level for it. Choose one with Override." | holdout |
| AC-101 | The run; A, C, E and F are approved | R is pressed on B, the page reloaded | B stands under "All" as rejected; the table reads Rejected 1; its decision can be changed there | holdout |
| AC-102 | The run; A, C, E and F are approved | E is pressed on B, Significant chosen, a reason given and saved, the page reloaded | the table reads Overridden 1; without a reason it could not be saved | holdout |
| AC-103 | A company with the level Unclear and no `decision` | it is rejected without a note | it is corrected to None with the reason "Rejected in Review"; it is no point any more | holdout |
| AC-104 | Three open companies, one without a level | all are selected and approved | two are approved; "1 has no level and stays open." | holdout |
| AC-105 | The run | "Approve all 2" of "Not found by the search" is clicked, the page reloaded | the group reads "Approved by" with the name, and has "Undo" | holdout |
| AC-106 | Journey: the run; Review is opened from the overview | B is approved, each group is approved, the page reloaded, "Next: Result" is clicked | Review shows Approved 1, Overridden 0, Rejected 0; Result shows A and B in the list, without "Preliminary" | holdout |
| AC-107 | The run | the tab Result is open | "Preliminary. 1 point and 4 clear results are open." with a link to Review | holdout |
| AC-108 | A run in which only the industry code found B | the panel of B is opened on Result | "Found by: industry." | holdout |
| AC-109 | A run with search words and industry code on "Include"; three companies are found by neither | the tab Result is open | the graphic has the field "Search" with "3 dropped out" and "Not found by any way"; the line of the settings contains "found by any of: search words, industry" | holdout |
| AC-110 | A run in which the small models left out one company; another with the default settings | Result is open for each | the first has the field "Reranker and NLI" with "1 dropped out", the second has no such field | holdout |
| AC-111 | The six; `without_report` `leave_out`, then a run | the tab Result is open | D stands under the filters with "No report" | holdout |
| AC-112 | Review and Result with the demo pack | they are open at 390, 1024 and 1440 px, in dark and light | the whole review of the open points can be done with the keyboard; approving a group is told apart from deciding a company; no page scrolls sideways | evaluator |
| AC-113 | The run | the tab Result is open | there is no button that submits, exports or sends | holdout |
| AC-114 | A theme that never had an approved list | the tab Changes is open | "There is no approved list to compare with yet. It starts with the second delivery." | holdout |
| AC-115 | A list with 4 members approved on 12 October 2026, no review | the tab Changes is open | the form "Start a review" and "It compares with the list approved on 12 Oct 2026 (4 companies)." | holdout |
| AC-116 | The last list was approved on 12 October 2026, today is 30 December 2026 | the form is open | the name reads "Q1 2027" | unit |
| AC-117 | The review | the tab Changes is open | its label shows 4; "4 changes need your decision before you can submit the list."; the row of its company A reads "Leaves", "Minor", "None", "New report", "Keep for now"; the four numbers are "4", "+2 join", "−2 leave", "4" | holdout |
| AC-118 | The review | "Accept suggestions" is clicked, then "Undo" of A | A read "Kept as before", B, D and E "Accepted"; after "Undo" "1 change needs your decision before you can submit the list." | holdout |
| AC-119 | The review, after "Accept suggestions" | `GET …/clear` | B, D and E, whose changes are accepted, and A, which is kept, are in no group | holdout |
| AC-120 | The review with the rule "Only when I say so" | "Accept suggestions" is clicked | A is still undecided | holdout |
| AC-121 | The review | "Leave out" of D is clicked, the page reloaded | D reads "Left out" | holdout |
| AC-122 | The review; one company has a new filing, one no result | the tab Changes is open | "2 of 5 companies are read again: 1 with a new report, 1 without a result." and "Go to Search" | holdout |
| AC-123 | The review | "Cancel review" is clicked and confirmed, the page reloaded | the form "Start a review" is there; Result shows the approved list | holdout |
| AC-124 | An approved review | it is chosen in "Review" | its changes are there without any button "Accept" | holdout |
| AC-125 | An approved review and none open | the tab Search is open | "Start run" is off, with "This list is kept in reviews. Start the next review first." and a link to Changes | holdout |
| AC-126 | The run; nothing was approved or decided | the tab Delivery is open | "Submit list" is off; "1 point to review" and "4 clear results to approve" are there, each with a link to Review; "Preview. You can export it after the list is approved." | holdout |
| AC-127 | Journey: the run, all of Review done; a second person signs in for the approval | "Submit list" is clicked, "Hold to approve list" is held, the page reloaded, "Public" exported, "Send to project Themes" clicked | the overview reads "Sent" with the day; the export holds A and B | holdout |
| AC-128 | Journey: a theme with an approved list; the page is opened from the overview | a review is started, the run of The review is seeded, "Accept suggestions" clicked, Review done, "Submit list" clicked, the list approved by a second person, the page reloaded | Delivery has the row "Q1 2027" with "Approved"; Changes has "Start next review" | holdout |
| AC-129 | As AC-118, before its "Undo" | "See list" of the review is clicked on Delivery | A "Stays, kept", B "Stays, new level", C "Stays", D and E "Joins", F "Leaves" | holdout |
| AC-130 | The review, A kept | the tab Result is open | the row of A reads "Kept from the last list", and "Part of the review "Q1 2027"." stands above | holdout |
| AC-131 | A person who submitted the list and may not approve their own | the tab Delivery is open | "Take back" is there, "Hold to approve list" is not; today's sentence on the second person is there | holdout |
| AC-132 | Changes and Delivery with The review | they are open at 390, 1024 and 1440 px, in dark and light | rows are blocks at 390 px; amber is only what waits for a person; "Accept" and "Keep as before" are in view in every row at 1024 px | evaluator |
| AC-133 | Stages with 1,249, 751 and 106 companies; the search is still going, then finished, 14 of 106 read | the state of the funnel is worked out | while the search goes, stages 1 to 3 have dots and 4 and 5 none; after it, 106 dots are in stage 4 and 14 have moved on to stage 5; a stage without dots shows neither name nor number | unit |
| AC-134 | A finished run and reduced motion set in the system | the tab Run is open | all five stages with their numbers are there at once, "Show it again" is not there | holdout |
| AC-135 | A finished run, no reduced motion | the tab Run is open and the movement has ended, then "Show it again" is clicked | the five stages end with the same numbers as before the click | holdout |
| AC-136 | A run of the demo data, started from the tab Search | the tab Run is watched at 390 and 1440 px, in dark and light | the dots move from left to right stage by stage, those that drop out stay grey in their stage, the page does not jump and the table below stays usable while the dots move | evaluator |
| AC-137 | A list with 4 members approved on 12 October 2026, then the review "Q1 2027" was started | the tab Delivery is open, "See list" of the last row is clicked | the table has the rows "Q1 2027" and "First list"; the second reads "Approved 12 Oct 2026" and 4; its list has the 4 members | holdout |

Must not change: a run with stored settings of before asks the same models with the same passages (AC-10); every function of the list "What must stay" (AC-50).
