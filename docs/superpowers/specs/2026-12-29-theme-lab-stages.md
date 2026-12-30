# Theme Lab: how the list came about, stage by stage

Status: Approved 2026-12-29 (owner tapped "Freigeben und bauen" on the card for PR 1344 at 43855e3)
Slug: `theme-lab-stages`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model call.
Size: `M`, two slices, one PR each: 1 backend, 2 screen. Each PR says `Spec: theme-lab-stages`; the slice 1 PR adds a line `Rows:`
with its ids from "Slices", the PR of slice 2 has none.
Order: slice 1 after slice 1 of `2026-12-29-theme-lab-run-settings.md`, which stores the list a run was started with (`theme_lab_lists`, called "the applied list" here). Slice 2 after
slice 2 of `2026-12-29-theme-company-reading.md`, because both change Results.

## Summary

For analysts who check the result of a theme run. Results shows one rating per company, but not how the list came about: in a run over
1,249 companies, 498 were never checked and appear on Results only as one number or not at all. After this change Results shows a
graphic of the whole run: how many companies went into each stage, how many stopped there and why. A click on a stage lists its
companies, each with its reason. A search finds any company of the run and says where it stopped.

## Basis

The owner's request of 2026-12-29: on the results page, show the development over every stage as a graphic, with what was thrown out,
and for each stage which company dropped out and why. Prototype with two real runs: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX.
After the first version the owner corrected it: the analyst's own filters are a stage too. The prototype also shows parts of later specs
(ways of searching, type of link, quarterly review); this spec counts where the two differ.

Companies without any filing and companies a filter leaves out are not part of a run; the applied list names them. One fact is still missing: a company
whose newest SEC filing is too old is stored like one without a filing.

## Decisions taken (defaults; any can be changed before approval)

1. **Up to four stages**: Filters, Report, Search words, Theme check. Filters is only there if the analyst's filters left out a company. The other three are the points at which a run stops
   working on a company. Picking the passages and checking the quotes drop nobody, so they are one line of text.
2. **A company that waits for a person has not dropped out.** It shows as "Needs you".
3. **The graphic and the list agree.** Both come from the same ratings, over all runs of the theme version, with the decisions and corrections
   of people. "Try it again" adds to the picture and does not start a new one.
4. **Old runs are not filled in later.** They show what was stored, and the page says that companies without a report are missing.
5. **Third number**: "106 checked against the theme", where the prototype says "name the theme in the report". A report that is not in English
   passes this stage without a search word, so the prototype's words would be wrong for it.
6. **The line with the counts** ("2 companies: 1 Unclear, 1 Pure play.") stays, because `theme-company-reading` relies on it. 

## Non-goals

- Changing which companies a run drops, or any rating.
- Uploading a report or deciding an assignment from the graphic. That stays on Companies.
- The graphic in the CSV export, in the Argus project Themes, or for risk themes.
- A comparison of two runs.

## Slice 1: the stages of a run

**An old filing is named.** If `without_stale_filings` leaves `_match_company` no document although some were fetched, the company's result row gets the key
`older_report`: the title of the newest one that was dropped, by the date `without_stale_filings` uses. `company_matches` stays as it is,
with `evidence_status` `no_documents`. In all other cases the key is absent. A run with a deep-check or field-request budget does not store it.

**API.** `GET /api/theme-builder/themes/{taxonomy_id}/{version}/stages`, built in the new `arp/domains/rd_lab/theme_builder/stages.py`. It returns null
if the version has no run, else:

| Field | Meaning |
|---|---|
| `list_stored` | the theme version has an applied list |
| `scope` | the `scope` of the applied list, else null |
| `companies` | one entry per company, sorted by name without regard to case |

An entry has `company_id`, `name`, `stopped_at` (`filters`, `report`, `words`, `theme` or null), `reason` (null if it did not stop), `outcome` (`High`, `Medium`, `Low`,
`needs_person`, or null if it stopped) and `detail` (text, null if it did not stop). Exactly one of `stopped_at` and `outcome` is set.

*Which companies.* All companies in the applied list and in the ratings, and all that any run of the version was created over or has a result for. Entries with the same registry
company (`_registry_ids`) are one company. Its id and name come from the rating, else from the newest run that knows it, else from the applied list. A `left_out_by` or `has_report` of the applied list counts for it
under whichever id it stands there. Then the rules below apply once.

*A company with a `left_out_by` in the applied list* and without a rating in `ratings_now` has `stopped_at` `filters`, the value of `left_out_by` as `reason`, and `detail` "You did not choose its region.",
"You did not choose its sector." or "Its industry code is not among the ones you chose." This rule comes before all others.

*A company with a rating* (`ratings_now`, so a submitted list as it was submitted). The first rule that fits counts:

| # | Rating | `stopped_at` | `reason` | `outcome` | `detail` |
|---|---|---|---|---|---|
| 1 | `decision` `left_out` | `theme` | `left_out` | | "A person decided that it does not belong to the theme." |
| 2 | `decision` `open`; or `belongs` with `rating` `None`; or `rating` `Unclear` | | | `needs_person` | |
| 3 | `rating` `High`, `Medium` or `Low` | | | the rating | |
| 4 | corrected to `None` | `theme` | `left_out` | | the reason of the correction |
| 5 | `not_read` is set | `words` | the value of `not_read`: `no_search_word` or `no_matching_chunks` | | the rationale |
| 6 | `verdict` `uncertain` | `theme` | `not_judged` | | the rationale |
| 7 | all others | `theme` | `not_in_theme` | | the rationale |

*A company without a rating.* The newest run that was created over it or has a result for it decides; the first rule that fits counts:

| # | Run | `stopped_at` | `reason` | `detail` |
|---|---|---|---|---|
| 8 | the run has an error for it | `report` | `failed` | the text `GET …/run` gives as `error` |
| 9 | its result has only matches with `no_documents` | `report` | `no_usable_report` | "The newest report is too old: {older_report}." or, without that key, "The run found no report it could use." |
| 10 | neither | `report` | `not_read_yet` | "The run did not get to this company." |

*A company only in the applied list.* `has_report` false gives `report`, `no_report`, "ARP has no report of this company."; true gives rule 10.

**Test seed.** The object form of the file for `scripts/e2e_theme_lab_seed.py` gets three optional keys: `applied` (an object with `companies` and
optionally `scope`, fields that are missing with their default, stored in `theme_lab_lists` with the run's `created_at` as `applied_at`), `older_reports` (company id to title, written into the result row) and `failed` (a list of `company_id`, `name`, `error`; each is stored as a company of the
run and as a run error under the key `company_id`). A match may already carry `verdict` and `evidence_status` when slice 1 of `theme-company-reading` is merged; until then this slice
adds these two keys in the form that spec gives.

## Slice 2: the graphic on Results

The prototype fixes layout and behaviour; where its words differ from this spec, the spec counts. Colours and type follow `DESIGN.md`. New components go into
`frontend/src/pages/theme-builder/`, data through `typedApi` and TanStack Query under a key that starts with `theme-builder`, so a decision or correction refreshes the
graphic with the ratings.

**Where.** A section "How the list came about" on Results, below the notes and the line with the counts, above the list. It is not shown while the newest run is
`pending` or `running`. If `GET …/ratings` is empty, `GET …/stages` is not null and the newest run is neither `pending` nor `running`, Results shows the
section and its lists instead of "There is no finished run yet.", whether the run rated nobody or the filters leave out everybody rated. The line with the counts, the ratings table and "Submit ratings" are not shown then. The line "… missing here because the last run found no report" goes away. While the stages load, the section keeps its height; if they cannot be loaded, it shows the
error and the rest of the page works.

**The settings.** Below the heading one line names the settings of `scope`, for example "Profile “Standard”: all regions, all sectors, all industry codes, search words must match." With a filter: "regions: Europe", "sectors: Industrials, Utilities",
"industry codes: 27, 28, no code"; with `search_words` false "the model reads all reports". Without a `profile` the line starts with "Settings:". Regions, sectors and codes come from `scope`; the words on
the search words come from `settings.search_words` of the newest run (`GET …/run`). If the settings differ from the saved profile of that name, or it no longer exists, the line starts with "Profile “Narrow” (changed):", as on Companies. The button "Change filters" behind it opens Companies. Without an applied list there is no line.

Below the chart stands: "Before the verdict ARP picks up to 12 passages per activity. One model call argues for the company, one against, a third decides. Then ARP checks every quote, and doubtful companies go to you."
The number is `passages` of the newest run.

**The chart.** Three or four fields of dots from left to right, then the outcomes. Above each field and above the outcomes stands a number with its words:

| Field | Companies in it | Words |
|---|---|---|
| Filters, if a company stopped there | all | "companies in the list" |
| Report | not stopped at `filters` | "pass your filters"; without the field Filters "companies in the list", or "companies in the run" if `list_stored` is false |
| Search words | not stopped at `report` | "have a usable report" |
| Theme check | also not stopped at `words` | "checked against the theme" |
| Outcomes | with an `outcome` | "fit or may fit the theme" |

For 1 company the words are "company in the list", "company in the run", "passes your filters", "has a usable report", "checked against the theme", "fits or may fit the theme". Numbers have thousands separators (`1,249`).

- One dot is one company, up to 1,500 companies. Above that one dot is `n` companies, `n` = all companies / 1,500, rounded up; a group's dots are its companies / `n`,
  rounded up. The key below the chart says "One dot is one company." or "One dot is 4 companies."
- Petrol dots (`--cat-1`) go on to the next stage, grey dots stop here. The key names both: "Goes on to the next stage", "Stops at this stage".
- Below each field a button gives the number and the reasons: "1,086 left out" (Filters), "498 not checked" (Report), "645 dropped out" (Search words, Theme check). With more than one reason each has its number, largest first: "No
  report found: 426". With one reason only its name stands there. At 0 the button reads "None dropped out" and is disabled.
- Outcomes are cards in the order "Pure play" (`High`), "Significant" (`Medium`), "Minor" (`Low`), "Needs you" (`needs_person`), each with its number. Empty ones are not shown. Only "Needs you" is amber.
- Pointing at a dot shows the company's name and its reason, or its outcome. A click on it opens the company's panel, marks its dots with a ring and, if it stopped, chooses its stage. With more than
  one company per dot, a dot has no name; a click chooses the stage of a grey dot and does nothing on a petrol one.

If `list_stored` is false, a line below the chart says "Companies without a report were not stored with this run, so they are missing here."

**Names of the reasons**

| `reason` | Name |
|---|---|
| `region` | Region not chosen |
| `sector` | Sector not chosen |
| `industry_code` | Industry code not chosen |
| `no_report` | No report found |
| `no_usable_report` | No usable current report |
| `failed` | Reading failed |
| `not_read_yet` | Not read yet |
| `no_search_word` | No search word in the report |
| `no_matching_chunks` | No matching passage in the report |
| `not_in_theme` | Read, does not fit the theme |
| `not_judged` | Not judged by the run |
| `left_out` | Left out by a person |

**Table.** A switch "Chart" / "Table" (`ShowSwitch`) at the head of the section. The table has the columns Stage, Companies in, Dropped out, Why, Go on and the rows Filters (if it is there), Report, Search
words, Theme check. The number under Dropped out chooses the stage like the button in the chart. Everything the chart says is also in the table and the lists, which
work with the keyboard; the dots are one image with a text, for example "1,249 companies, 498 of them stop here".

**The list below.**

- A click on a stage's button replaces the ratings by the companies that stopped there: heading "Search words: 645 dropped out" ("Report: 498 not checked"), columns Company, Why, and the button
  "Details". Why shows the name of the reason and below it the `detail`. For stage Report a line says "Nobody judged these companies. Upload a report under Companies, then run them again.", with a link to Companies. For Filters: "Your filters leave these companies out. Change the filters, or bring back single companies under Companies.", with the same link.
- A click on an outcome shows the ratings table with only these companies, under the heading "Pure play: 4".
- A second click on the same button, or "Show all ratings", brings back the full list with its filters. The chosen button has `aria-pressed`.
- The search field reads "Find any company of the run" and looks through all companies of the stages, whatever is chosen. The column Stage says "Filters", "Report", "Search words", "Theme check",
  "In the theme" or "Needs you". Clearing the field brings back what was there before. 
  Its columns are Company, Stage, Why and the button "Details"; for a company with an `outcome`, Why shows its name ("Pure play", "Significant", "Minor", "Needs you"). The field is there when the section is shown, the stages are loaded and they
  have more than 10 companies. In every other case the ratings table keeps its own field "Find a company".
- All lists scroll inside `ListWindow`.

**The panel of a company** starts with its way through the stages: one line per stage it reached, "Passes your filters" (only with the field Filters), "Has a usable report", "Checked against the theme", "Fits the theme: Pure play" or "Needs your decision",
and at the stage where it stopped the name of the reason with the `detail`. For a company with a rating what the panel shows today follows. For one without a rating the panel ends there.

**On a phone** (up to 860 px) the fields stand one below the other, without the lines between them, and the page does not scroll sideways.

**Tests that change.** `frontend/tests/themeBuilderSteps.test.tsx` expects "1 company is missing here because the last run found no report"; it expects "1 not checked" instead. The fixture of "keeps a long list in a window with a search" has no stages, so that test stays. The slice adds a row for the graphic to
`.claude/skills/verify/features/README.md` and the dot chart to `DESIGN.md`.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-45, AC-46, AC-47, AC-51, AC-52, AC-55
- Slice 2: AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-48, AC-49, AC-50, AC-53, AC-54, AC-56

## Acceptance

"Seeded" means a finished run written by the seed script. `…` is `/api/theme-builder/themes/{taxonomy_id}/{version}`. "The mixed run" is a seeded run with 20 companies in `applied.companies`, none with a `left_out_by`:
6 with `has_report` false, 2 with a result that has only `no_documents` matches (one with an `older_reports` title), 1 in `failed`, 5 `no_search_word`, 2 read and excluded, 1 flagged and undecided with the estimate `minor`, 1 `pure_play`, 2 `minor`. So the
numbers are 20, 11, 6, 4.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Stand-ins; an approved theme; a list of 3 companies, one of them without a filing | a run is started with the ids of the other two and finishes | `GET …/stages` has 3 companies; the one without a filing has `stopped_at` `report`, `reason` `no_report` | holdout |
| AC-2 | As AC-1, with a region filter that leaves 2 of the 3 | the run finishes | `GET …/stages` has all 3; the third has `stopped_at` `filters`, `reason` `region` | holdout |
| AC-3 | A theme version without a run | `GET …/stages` | 200 with null | holdout |
| AC-4 | A company whose only document is an SEC filing dated 600 days ago with the title "Old Corp 10-K (2025-05-08)" | it is matched | its result row has `older_report` "Old Corp 10-K (2025-05-08)" | unit |
| AC-5 | A company without any document | it is matched | its result row has no key `older_report` | unit |
| AC-6 | The mixed run | `GET …/stages` | `stopped_at` is `report` 9 times, `words` 5 times, `theme` 2 times and null 4 times | holdout |
| AC-7 | The mixed run | `GET …/stages` | every entry has exactly one of `stopped_at` and `outcome` | holdout |
| AC-8 | The mixed run, with the older report "Old Corp 10-K (2015-12-31)" | `GET …/stages` | that company has `reason` `no_usable_report`, `detail` "The newest report is too old: Old Corp 10-K (2015-12-31)." | holdout |
| AC-9 | The mixed run | `GET …/stages` | the other company with only `no_documents` matches has `detail` "The run found no report it could use." | holdout |
| AC-10 | The mixed run | `GET …/stages` | the company in `failed` has `reason` `failed` | holdout |
| AC-11 | A seeded run whose `applied` has a company with `has_report` true that is not in the run | `GET …/stages` | `reason` `not_read_yet`, `detail` "The run did not get to this company." | holdout |
| AC-12 | A company flagged and undecided | `GET …/stages` | `outcome` `needs_person`, `stopped_at` null | holdout |
| AC-13 | As AC-12 | a person decides "left out" | `stopped_at` `theme`, `reason` `left_out` | holdout |
| AC-14 | A company rated `Low` | it is corrected to `None` with the reason "Sold the business" | `reason` `left_out`, `detail` "Sold the business" | holdout |
| AC-15 | A company with `no_search_word` | it is corrected to `Medium` | `outcome` `Medium`, `stopped_at` null | holdout |
| AC-16 | A company with the verdict `uncertain`, estimate `none`, not flagged, `evidence_status` `not_assessed` | `GET …/stages` | `stopped_at` `theme`, `reason` `not_judged` | holdout |
| AC-17 | An older run in which company A failed, a newer one that rates A `High` | `GET …/stages` | A is there once, with `outcome` `High` | holdout |
| AC-18 | An older run that rates A `High`, a newer one in which A failed | `GET …/stages` | A has `outcome` `High` | holdout |
| AC-19 | A rated company, and in the applied list the same registry company under another id | `GET …/stages` | it is there once, under the id of the rating | unit |
| AC-20 | A seeded run without `applied` | `GET …/stages` | `list_stored` is false | holdout |
| AC-21 | A list that is submitted, then approved | `GET …/stages` before the submit and after the approval | both answers are equal | holdout |
| AC-22 | The mixed run | `GET …/ratings` | 11 companies: 1 `High`, 3 `Low` (one of them with `decision` `open`), 7 `None`, of which 5 have `not_read` `no_search_word` | holdout |
| AC-23 | The mixed run | Results is open | the numbers read "20 companies in the list", "11 have a usable report", "6 checked against the theme", "4 fit or may fit the theme" | holdout |
| AC-24 | The mixed run | Results is open | the button of stage Report reads "9 not checked", with "No report found: 6", "No usable current report: 2", "Reading failed: 1" in this order | holdout |
| AC-25 | The mixed run | Results is open | the outcomes are "Pure play" 1, "Minor" 2, "Needs you" 1; "Significant" is not there | holdout |
| AC-26 | A run in which no company stopped at the search words | Results is open | the button of that stage reads "None dropped out" and is disabled | holdout |
| AC-27 | The mixed run | "5 dropped out" is clicked | the list has the heading "Search words: 5 dropped out" and 5 rows, each with "No search word in the report" | holdout |
| AC-28 | As AC-27 | "Show all ratings" is clicked | the ratings table is back with the filters "All", "Needs me", "Exposed", "Excluded" | holdout |
| AC-29 | The mixed run | "9 not checked" is clicked | "Nobody judged these companies. Upload a report under Companies, then run them again." stands above 9 rows | holdout |
| AC-30 | The mixed run | the outcome "Minor" is clicked | the ratings table has the heading "Minor: 2" and 2 rows | holdout |
| AC-31 | The mixed run | the name of a company without a report is typed into "Find any company of the run" | one row with the Stage "Report" and "No report found" | holdout |
| AC-32 | The mixed run | "Table" is chosen | the row "Search words" reads Companies in 11, Dropped out 5, Why "No search word in the report", Go on 6 | holdout |
| AC-33 | The mixed run | "Details" of a company without a report is clicked | the panel shows "No report found" and "ARP has no report of this company." | holdout |
| AC-34 | A company rated `High` | "Source" in its row is clicked | the panel starts with "Has a usable report", "Checked against the theme", "Fits the theme: Pure play" | holdout |
| AC-35 | A finished run in which every company lacks a usable report | Results is open | the section is shown, and "There is no finished run yet." is not | holdout |
| AC-36 | A running run | Results is open | there is no section "How the list came about" | holdout |
| AC-37 | A seeded run without `applied` | Results is open | "Companies without a report were not stored with this run, so they are missing here." | holdout |
| AC-38 | A run with 1,249 companies | Results is open at 1440 px | the first field has 1,249 dots | unit |
| AC-39 | A run with 5,000 companies | Results is open | the key reads "One dot is 4 companies." | unit |
| AC-40 | The mixed run | a grey dot of the field Search words is clicked | the panel of its company opens, and the button "5 dropped out" of Search words has `aria-pressed` true | evaluator |
| AC-41 | The mixed run | Results is open at 390 px | the fields stand one below the other; the page does not scroll sideways | evaluator |
| AC-42 | The mixed run, dark and light | Results is open | petrol dots go on, grey ones stop; amber is only on what needs a person | evaluator |
| AC-43 | Journey: the mixed run in an approved theme, Results open from Themes & Radar | the rating of a "Minor" company is corrected to "None" with a reason, then the page is reloaded | stage Theme check reads "3 dropped out" with "Left out by a person: 1", and "Minor" reads 1 | holdout |
| AC-44 | The mixed run | `GET …/stages` answers with an error | the section shows an error and the ratings table is still there | unit |
| AC-45 | The mixed run, with 5 more companies in `applied` with `left_out_by` `sector`, which no run knows | `GET …/stages` | 25 companies, 5 with `stopped_at` `filters` and `reason` `sector` | holdout |
| AC-46 | A company rated `High` in an older run | a filter that leaves it out is applied | `stopped_at` `filters`, `outcome` null | holdout |
| AC-47 | As AC-46 | the filter is removed and applied | `outcome` `High`, `stopped_at` null | holdout |
| AC-48 | The run of AC-45 | Results is open | the numbers read "25 companies in the list", "20 pass your filters", "11 have a usable report"; the first button reads "5 left out" with "Sector not chosen" | holdout |
| AC-49 | The mixed run | Results is open | there is no field Filters and no "pass your filters" | holdout |
| AC-50 | A saved profile "Narrow" with only the sector "Industrials"; a seeded run with `applied.scope` `{"sectors": ["Industrials"], "profile": "Narrow"}` | Results is open | the line reads "Profile “Narrow”: all regions, sectors: Industrials, all industry codes, search words must match." | holdout |
| AC-51 | A company failed in a run as X; `applied` has the same registry company as Y with `left_out_by` `sector` | `GET …/stages` | one entry, id X, `stopped_at` `filters` | unit |
| AC-52 | A company rated `High` as R, failed in a newer run as I, the same registry company | `GET …/stages` | one entry, id R, `outcome` `High` | unit |
| AC-53 | A run with `search_words` true; then `search_words` false and a sector filter are saved and applied | Results is open | the line names the sector and says "search words must match" | unit |
| AC-54 | Two companies rated `High`; a filter that leaves out both is applied | Results is open | "2 left out" is there, "There is no finished run yet." is not | holdout |
| AC-55 | The mixed run, decided, submitted and approved | `POST …/export` with `internal` | the CSV has exactly the companies rated `High`, `Medium` or `Low` | holdout |
| AC-56 | The mixed run | the name of the company rated `High` is typed into "Find any company of the run" | one row with the Stage "In the theme" and Why "Pure play" | holdout |

Must not change: the ratings (AC-22), the export (AC-55), who may submit and approve, the decision on unclear assignments on Companies, and what the Argus project gets (covered by the existing tests of `theme-builder`).
