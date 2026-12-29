# Theme Lab: the analyst sets every filter of a run, and saves it as a profile or a study

Status: Approved 2026-12-29 (owner tapped "Freigeben und bauen" on the card for PR 1344 at 43855e3)
Slug: `theme-lab-run-settings`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency. With the default settings a run makes the same model calls as today
(where `ARP_EVIDENCE_MAX_CHUNKS` is not set; the number of passages now comes from the settings of the theme).
Size: `M`, two slices, one PR each: 1 backend, 2 screen. Each PR says `Spec: theme-lab-run-settings`; the slice 1 PR adds a line `Rows:`
with its ids from "Slices", the PR of slice 2 has none.
Order: after slice 2 of `2026-12-29-theme-company-reading.md`. `2026-12-29-theme-lab-stages.md` comes after this spec.

## Summary

For analysts who start theme runs. Today they choose an index, regions and sectors; everything else is fixed: a company whose report holds
none of the search words is never read by the model, the model gets 12 passages, and nobody can narrow the list by industry code. After this change
the analyst sets each of these on the page Companies, sees how many companies each filter leaves out, and can bring single companies back. All
settings together can be saved under a name as a profile and used in any theme. A study is a theme with its index and its settings; it is
loaded again for the next quarter.

## Basis

The owner's words of 2026-12-29: sectors and the like are possible pre-filters; the analyst decides on every pre-filter; copy what Argus has with study and
profile; add the open points, but keep all options and functions of today. Prototype: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX. It also shows
settings of later specs (see Non-goals); this spec counts where the two differ.

Measured on the finished run "Electrolyser makers" over 1,249 companies: the industry codes 27 and 28 as a filter would have left out 2 of the 4 companies in
the theme and 5 of the 6 that needed a person. So this filter is off by default.

## Decisions taken (defaults; any can be changed before approval)

1. **The default is today's behaviour**: all regions, sectors and codes, search words must match, 12 passages, reading of revenue share, risks and opportunities on.
2. **A company without an industry code is not dropped silently.** The filter has its own choice "No code", which is on.
3. **A filter also applies to companies that already have a rating.** Once a run has started with it, or "Apply filters" was clicked, they are no longer in Results. Their
   rating is kept and comes back with the filter's change.
4. **Companies of another index stay in Results**, as today, when the analyst chooses a second index for the same theme. Only the filters take companies out, and one that an applied filter took out stays out.
5. **A study always opens the newest approved version of its theme.**

## Non-goals

- "Can find" as a third choice, search by similar meaning, reported segments and supply chain, the switch for reranker and NLI: spec for the wide search.
- The type of link between company and theme: its own spec. The quarterly review: its own spec.
- Deleting or renaming a profile or study; Argus cannot do that either.
- Settings for risk themes and for runs started outside the Theme Builder.

## Slice 1: settings, profiles and studies

**Settings.** `CompanyScope` in `arp/domains/rd_lab/theme_builder/store.py` gets these fields. `PUT …/companies` takes and returns them as it does today's three.

| Field | Type, default | Meaning |
|---|---|---|
| `industry_codes` | list of two-digit NACE Rev. 2.1 divisions, `[]` | only companies with one of these; empty: no filter |
| `without_code` | bool, `true` | with a filter on codes, companies without a code pass |
| `check_anyway` | list of company ids, `[]` | these pass the filters for region, sector and code |
| `search_words` | bool, `true` | false: the model also reads companies whose report holds none of the search words |
| `passages` | 6, 12 or 24, `12` | passages the model gets per activity |
| `reported_revenue` | bool or null, `null` | the run's value of today's setting `theme_revenue_share_enabled`; null: the setting's value |
| `company_reading` | bool, `true` | also read revenue share, risks and opportunities |
| `read_again` | bool, `false` | companies with a rating are read again even without a new filing |
| `profile` | text or null, `null` | the name of the profile that was used or saved last |
| `study` | text or null, `null` | the name of the study that was used or saved last |

A code that is not two digits is a 422. The code of a company is the current row of `company_classifications` with the scheme `NACE2.1` of its registry company (`_registry_ids`), cut
to its first two digits; with several, one that is chosen is enough.

**The list.** `ThemeCompanies` keeps `rows` (the companies that pass) and gets

- `left_out`: `company_id`, `name`, `by` (`region`, `sector` or `industry_code`), sorted by name. The first filter in this order that a company fails is its `by`.
- `industry_codes`: `code`, `title` (`nace_title` with revision 2.1), `count`, for every division that occurs in the index or portfolio, sorted by code, and `no_code`: the number of companies without one.
  Both count the whole index, before any filter.
- `activities`: the number of activities of the theme, for the number of model calls.

- `reported_revenue_default`: today's setting `theme_revenue_share_enabled`.

`company_list` gets the ratings before the applied filter is taken off, so a rated company that a filter left out has the `action` `has_result` again as soon as it passes. That also holds for an approved list; there the ratings of
the companies left out come from the runs and corrections.

With `read_again` a company with a rating has the `action` `read`, if it has a filing. `new_filing` stays false then, unless there is one.

**Applied filters.** A new `JsonDocumentRepo` namespace `theme_lab_lists` with the key `builder_key` keeps the list a run was started with:

```json
{"applied_at": "2026-12-29T22:00:00+00:00", "scope": {},
 "companies": [{"company_id": "ABC", "name": "ABC Corp", "has_report": true, "left_out_by": null}]}
```

It holds `rows` and `left_out` of the list as they are at that moment, before the run is created. `scope` is the whole `CompanyScope`. `has_report` is false if the row's `action` is `missing`; for a company in
`left_out` it is null. If a rated company is the same registry company under another id, the entry has the id of the rating.

When the list is written, entries of the previous list with a `left_out_by` whose company is not in the chosen index are kept unchanged.

It is written by `POST …/run` right after the run was created, and by the new `POST …/companies/apply`, which starts no run and answers with `ThemeCompanies`. `apply` is refused with 409 like a
run while a run is going or the ratings wait for approval, and it opens approved ratings again like a run (`open_for_run`). It is a 409 "The theme is not approved yet." for a theme that is not approved, and a 409
"Choose an index or portfolio first." without an index or if the index no longer exists; the applied list stays. A theme version without this document behaves as today.

`ratings_now` leaves out each company with a `left_out_by`, unless the list is submitted or approved: that one stays as it was submitted. So it is also gone from the open assignments and the export. `RunView` leaves it
out of `rows` and shows it in `earlier`, if a person had to decide on it, with the new field `left_out_by`; there it does not count as unclear and cannot be decided.

`ThemeCompanies` gets `filters_changed`: true if a rated company's `left_out_by` in the applied list differs from the one the saved scope gives it now. Without an
applied list every company counts there as null. Companies are matched by registry company, as in `company_list`; a rated company that is not in the chosen index is ignored.

**The run.** `POST …/run` reads the settings of the saved scope. `RunIn` keeps `company_reading`, now `bool | None = None`; null takes the scope's value. `RunIn` gets `retry: bool = False`. With `retry` the four
settings of the newest run are used instead of those of the scope, and the applied list is not written. "Try it again" sends it. Without an earlier run `retry` is a 409, "There is no run to repeat." Without `retry` the call sets `read_again` of the scope back to
false after the run was created.

`RunRequest` gets `search_words: bool = True`, `passages: int | None = None` and `reported_revenue: bool | None = None`. `start_theme_run` stores them in the run's params: `search_words`, `passages` (null: the setting
`evidence_max_chunks`) and the existing `theme_revenue_share`. A resumed run uses the stored values; a run without them runs as today.

- `search_words` false: `_gather_evidence` in `arp/research/match_graph.py` skips `words_not_found`. The passages are still ranked by the search words. A report that shares no word with
  the activity's name, scope text or search words has no passages and stays `no_matching_chunks`; the model does not read it.
- `passages` replaces `evidence_max_chunks` in the settings the run's matching uses. The company reading keeps its own number.
- `reported_revenue` replaces `theme_revenue_share_enabled` where `start_theme_run` and `create_theme_run` use it.

`RunView` gets `settings` with `search_words`, `passages`, `reported_revenue`, `company_reading` as the run used them. For a run without these params they are true, `evidence_max_chunks`, the param
`theme_revenue_share` or false, and the param `company_reading` or false. `retry` uses the same values.

**Profiles.** A profile is the scope without `source_id`, `check_anyway`, `read_again`, `profile` and `study`. A new `arp/domains/rd_lab/theme_builder/saved_settings.py` keeps them in the namespace `theme_lab_profiles`, with `saved_at` and `saved_by`. Two are
built in and not stored: "Standard" (all defaults) and "Model reads all" (`search_words` false, else the defaults).

| Endpoint, below `/api/theme-builder` | Does |
|---|---|
| `GET /profiles` | the two built-in ones first, then the saved ones by name: `name`, `settings`, `built_in`, `saved_at`, `saved_by` (both null for built-in ones) |
| `POST /themes/{taxonomy_id}/{version}/save-profile` with `name`, `replace` (default false) | saves the settings of the theme version. A taken name without `replace` is a 409, 'A profile named "X" exists.'; the name of a built-in one is always a 409, '"Standard" is built in. Choose another name.' |
| `POST /themes/{taxonomy_id}/{version}/use-profile` with `name` | puts the settings on the theme version and answers with `ThemeCompanies`; `source_id` and `check_anyway` stay. An unknown name is a 404, "Profile not found" |

**Studies.** Namespace `theme_lab_studies`: `taxonomy_id`, `source_id`, the settings, `check_anyway`, `profile`, `saved_at`, `saved_by`.

| Endpoint, below `/api/theme-builder` | Does |
|---|---|
| `GET /studies` | by name: `name`, `taxonomy_id`, `theme_name`, `version` (the newest approved one, null without one), `source_id`, `settings`, `check_anyway`, `profile`, `saved_at`, `saved_by` |
| `POST /themes/{taxonomy_id}/{version}/save-study` with `name`, `replace` | as for a profile; 409 "Choose an index or portfolio first." without a `source_id` |
| `POST /use-study` with `name` | puts index and settings on the newest approved version of the study's theme and answers with `taxonomy_id` and `version`. 404 "Study not found"; 409 "This theme has no approved version." |

Saving sets `profile` or `study` of the theme version to the name and answers 200 with the entry as in the list. Using a profile sets `profile`; using a study sets both. Names are 1 to 60 characters after trimming, without `/` and `\`, as in Argus (`Name` in `extraction_profiles.py`, moved to a place both may import). Reading needs a signed-in user, all else the role analyst.

## Slice 2: the page Companies

The prototype fixes the layout, in dark and light, for desktop and phone; colours and type follow `DESIGN.md`. Everything the page can do today stays: choosing index, regions and sectors, the sentence with the numbers, upload of a report, start,
"Back to the run", the note while ratings wait for approval, and the whole view of a run.

**Study and profile** are two selects above the settings. The study's shows the name in `study`, or "No study", with " (changed)" if
index, settings or `check_anyway` differ from it. The profile's shows the name in `profile`, with " (changed)" behind it if the settings differ from it, and "Standard" if `profile` is null.
If one is changed, its select stands on an extra option "Q1 (changed)", which does nothing; the option "Q1" stays in the list, and choosing it loads what was saved again. Choosing a study of another theme opens that theme's page Companies. Below the study select stands "Theme, companies and profile. Load it again every quarter."

**The settings** are a table with the accessible name "Settings" and the columns Setting, Your choice, Leaves out, in two groups. A change is saved at once. Choosing another
index sets regions, sectors, codes and `check_anyway` back, as today for the first two, and keeps the rest. Saved regions, sectors and codes that do not occur in the index are shown as buttons too, on, codes with the number 0, so that they can be turned off.

| Setting | Choice | Leaves out |
|---|---|---|
| *1. Who can be checked* | | |
| Index or portfolio | the select of today | "–" |
| Region, Sector | one button per value, all on; a click turns a value off or on. The last one that is on cannot be turned off. With all on the list is saved empty | number in `left_out` |
| Industry code | "Off" / "Must match"; with "Must match" one button per code, "27 Electrical equipment 41" (`title` without "Manufacture of " at its start, first letter upper case), and "No code 59". At first all are on. With all codes and "No code" on, no filter is saved, and after a reload the row stands on "Off". With all codes on and "No code" off, all codes are saved with `without_code` false. The last code that is on cannot be turned off, whether "No code" is on or not | number in `left_out` |
| Report | "Always" | number with `action` `missing` |
| *2. How ARP reads and rates them* | | |
| Search words | "Off" / "Must match" | "645 in the last run": the ratings with `not_read` `no_search_word`; "Known after a run" without one; "–" if off |
| Passages per activity | 6 / 12 / 24 | "–" |
| Reported revenue decides | switch; with null it shows `reported_revenue_default`, and choosing that value saves null | "–" |
| Revenue share, risks and opportunities | switch | "–" |
| Companies with a result | "Keep the result" / "Read again" | "–" |

The checkbox for the company reading from `theme-company-reading` goes away; its value is now the fourth of these. `ReadingChoice.tsx` is deleted. "Start run"
no longer sends `company_reading`; "Try it again" sends `retry` true and still the run's `company_reading`. This supersedes AC-40 and AC-41 of `theme-company-reading`; their hidden tests are retired with slice 2. Its AC-54 stays.

Below the table stands today's sentence with the numbers, then "Up to 2,253 model calls." The number is companies to read × activities × 3, plus companies to read × 2 with `company_reading`.

**Save bar**, like `StartBar` in Argus: the text 'Uses the profile "Standard" as saved.' or 'Changed since the profile "Standard".', the buttons "Save study" and "Save profile". A click asks for the name in place of the text; with a taken name the button reads "Replace".

**Start.** "Start run" as today. If no company is to be read and `filters_changed` is true, the button reads "Apply filters" and calls `apply`; then the page shows "Filters applied. Results now shows the companies that pass."

**The list** keeps the name "Companies" and is only there once an index is chosen. (AC-36 of `2026-12-25-new-screens.md` says "first no table"; from slice 2 on that means no table "Companies". Its hidden test is adapted before slice 2 merges.) It shows `rows` and `left_out` together, by name. A company in `left_out` has under What happens "Left out: region", "Left out: sector" or "Left out: industry code" and the button "Check anyway", which adds it to `check_anyway`. A company in `check_anyway` has the button
"Undo". It stays a `ListWindow` with its search.

**The view of a run** shows under "From earlier runs" the companies the filters leave out, with "Left out: …" as status and no button. They do not count for the amber note, and "Next: Results"
can be clicked although they were never decided.

**On a phone** (up to 860 px) each setting is a block: name, choice, number.

**Tests that change.** Tests of `CompaniesStep` that open the closed lists "Regions" and "Sectors" click the buttons instead. The slice updates `.claude/skills/verify/features/README.md` and `DESIGN.md` (the settings table).

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50
- Slice 2: AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-51, AC-52, AC-53, AC-54, AC-55

## Acceptance

`…` is `/api/theme-builder/themes/{taxonomy_id}/{version}`. "The list of 6" is an index with six companies that all have a filing, in an approved theme with one activity: A and B in Europe, sector Industrials, code 27; C in Europe, Utilities, code 35; D in Europe,
Industrials, without a code; E and F in North America, Industrials, code 28. "Rated" means rated by a run written with the seed script.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | The list of 6, no setting changed | `GET …/companies` | `rows` has 6, `left_out` 0; `scope` has `search_words` true, `passages` 12, `company_reading` true, `read_again` false | holdout |
| AC-2 | The list of 6 | `industry_codes` `["27"]` is saved | `rows` are A, B, D; C, E, F are in `left_out` with `by` `industry_code` | holdout |
| AC-3 | As AC-2 | `without_code` false is saved too | `rows` are A, B | holdout |
| AC-4 | The list of 6 | regions Europe, sectors Industrials and codes 27 are saved | C has `by` `sector`, E and F have `by` `region` | holdout |
| AC-5 | As AC-2 | `check_anyway` with E is saved | `rows` are A, B, D, E | holdout |
| AC-6 | The list of 6 | `GET …/companies` | `industry_codes` has 27 with `count` 2, 28 with 2, 35 with 1; `no_code` is 1 | holdout |
| AC-7 | The list of 6 | `industry_codes` `["2710"]` is saved | 422 | holdout |
| AC-8 | The list of 6, A rated, no new filing | `read_again` true is saved | A has the `action` `read` | holdout |
| AC-9 | Stand-ins; a company whose English report holds no search word | a run with `search_words` true finishes | its rating has `not_read` `no_search_word` | holdout |
| AC-10 | The same company; its report holds words of the activity's in-scope text | a run with `search_words` false finishes | its rating has `not_read` null | holdout |
| AC-11 | A theme with one activity and a report with more than 24 passages that name it | a run with `passages` 6 | the match has 6 entries in `evidence` | unit |
| AC-12 | A run with `passages` 24, `search_words` false and `reported_revenue` true was stopped, then the scope was set back to the defaults | the run is continued | it goes on with 24, false and true | unit |
| AC-13 | A finished run with `search_words` false; the scope now has true | `POST …/run` with `retry` true | `settings.search_words` of the new run is false | holdout |
| AC-14 | A theme version without a run | `POST …/run` with `retry` true | 409, "There is no run to repeat." | holdout |
| AC-15 | The list of 6, all rated `High` | codes 27 without "No code" are saved, then `POST …/companies/apply` | `GET …/ratings` has only A and B | holdout |
| AC-16 | As AC-15 | the filter is removed, then `apply` | `GET …/ratings` has all 6 again, with `High` | holdout |
| AC-17 | The list of 6, all rated `High`; a filter is saved, not applied | `GET …/ratings` and `GET …/companies` | 6 ratings; `filters_changed` is true | holdout |
| AC-18 | Ratings that wait for approval | `POST …/companies/apply` | 409; `GET …/ratings` is unchanged | holdout |
| AC-19 | Approved ratings | `POST …/companies/apply` | the ratings are a draft again | holdout |
| AC-20 | The list of 6, all rated `High`; only E is flagged and undecided; a filter that leaves out E is applied | `POST …/ratings-submit` | 200 | holdout |
| AC-21 | Companies rated for one index; then another index without them is chosen and a run started | `GET …/ratings` | the companies of the first index are still there | holdout |
| AC-22 | Settings with codes 27 and `passages` 24 | they are saved as profile "Narrow" and used in another theme | `GET …/companies` of the other theme has these settings, `profile` "Narrow" and its own `source_id` | holdout |
| AC-23 | A profile "Narrow" | another one is saved as "Narrow" without `replace`, then with it | 409 'A profile named "Narrow" exists.', then 200 | holdout |
| AC-24 | Any theme | its settings are saved as "Standard" with `replace` | 409 '"Standard" is built in. Choose another name.' | holdout |
| AC-25 | A study saved from version 1 of a theme; version 2 is approved since | `POST /api/theme-builder/use-study` | `version` is 2, and `GET …/companies` of version 2 has the study's `source_id` and settings | holdout |
| AC-26 | A viewer | `POST …/run`, `POST …/save-profile`, `POST …/save-study`, `POST …/companies/apply` | 403 each | holdout |
| AC-27 | The list of 6 | on Companies "Must match" is chosen for Industry code and "28 Machinery and equipment n.e.c. 2" is turned off | "2" stands under Leaves out | holdout |
| AC-28 | As AC-27 | the list is open | E and F have "Left out: industry code" and "Check anyway" | holdout |
| AC-29 | As AC-28 | "Check anyway" of E is clicked | "1" stands under Leaves out; E has "Undo" | holdout |
| AC-30 | The list of 6, two rated `no_search_word` | Companies is open under "Choose companies" | the row Search words says "2 in the last run" | holdout |
| AC-31 | The list of 6, nothing rated | Companies is open | "Up to 30 model calls." | holdout |
| AC-32 | As AC-31 | "Revenue share, risks and opportunities" is switched off | "Up to 18 model calls." | holdout |
| AC-33 | The list of 6 with the profile "Standard" | 24 passages are chosen | the profile select reads "Standard (changed)" | holdout |
| AC-34 | The list of 6, all rated | a filter is chosen that leaves out two | the button reads "Apply filters"; after a click "Filters applied. Results now shows the companies that pass." | holdout |
| AC-35 | Europe is the only region that is on | its button is clicked | it stays on | unit |
| AC-36 | Journey: an approved theme, Companies open from Themes & Radar | codes are chosen, "Save study" with the name "Q1", all codes are turned on again, the page is reloaded, the study "Q1" is chosen and the page is reloaded again | the study select reads "Q1", the codes of the study are chosen and the numbers under Leaves out are those from before | holdout |
| AC-37 | Journey: as AC-36 | the settings are saved as profile "Narrow", another approved theme is opened and "Narrow" chosen, the page is reloaded | the second theme shows the codes of "Narrow" and "Narrow" in the select | holdout |
| AC-38 | The list of 6 | Companies is open at 390 px | each setting is a block; the page does not scroll sideways | evaluator |
| AC-39 | The list of 6, dark and light | a value is turned off and on again | on and off can be told apart without colour; nothing else on the page moves except the numbers and the list | evaluator |
| AC-40 | As AC-15 | the filter is removed, not applied | `GET …/companies`: all 6 have the `action` `has_result`; `filters_changed` is true | holdout |
| AC-41 | Company E of a first index is rated and left out by an applied filter | a second index without E is chosen and a run started | `GET …/ratings` does not have E | holdout |
| AC-42 | As AC-20 | `GET …/run` | E is not in `rows`; it is in `earlier` with `left_out_by` `industry_code` | holdout |
| AC-43 | The scope has `passages` 24, `search_words` false, `reported_revenue` true, `company_reading` false | `POST …/run` without `company_reading` | `settings` of the answer has 24, false, true, false | holdout |
| AC-44 | The list of 6, all rated, `read_again` true | a run is started | `read_again` of `scope` is false | holdout |
| AC-45 | An approved theme without an index | `POST …/companies/apply`, `POST …/save-study` | 409 "Choose an index or portfolio first." each | holdout |
| AC-46 | No profile or study "X" | `use-profile` and `use-study` with "X" | 404 "Profile not found", 404 "Study not found" | holdout |
| AC-47 | Any theme | a profile is saved as "a/b" | 422 | holdout |
| AC-48 | As AC-15, submitted and approved | `POST …/export` with `internal` | only A and B | holdout |
| AC-49 | TW9: scope changes, `apply`, runs, submits, take-backs and approvals in any order | after each step | a submitted or approved list holds the same companies and ratings as when it was submitted | unit |
| AC-50 | TW10: filters applied and removed again on a draft in any order | all filters are off and applied | every company rated before is in the list, with its rating and its correction | unit |
| AC-51 | As AC-20 | the run is open | E reads "Left out: industry code" without a button; "Next: Results" can be clicked | holdout |
| AC-52 | Settings that differ from "Standard" | they are saved as profile "Narrow" | the profile select reads "Narrow", also after a reload | holdout |
| AC-53 | All codes are on, "No code" is turned off | `GET …/companies` | `industry_codes` of `scope` has every code of the index, `without_code` is false | unit |
| AC-54 | Journey: the list of 6, all rated `High` | on Companies code 28 is turned off, "Check anyway" of E clicked, "Apply filters" clicked, Results opened and reloaded | Results lists A, B, C, D and E, not F | holdout |
| AC-55 | The study "Q1" was just saved | one more code is turned off | the study select reads "Q1 (changed)" | holdout |

Must not change: a run with the default settings (AC-1, AC-9), the ratings as long as no filter was applied (AC-17), a submitted or approved list (AC-18), and who may start a run (AC-26).
