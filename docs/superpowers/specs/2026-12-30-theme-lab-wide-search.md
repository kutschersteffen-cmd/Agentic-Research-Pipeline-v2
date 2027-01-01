# Theme Lab: several ways to find a company

Status: Approved 2026-12-30 (by the coordinator of the project under the owner's delegation "entscheidungskarten darfst du für mich beantworten", not by a tap; PR 1348 at 57ba984)
Slug: `theme-lab-wide-search`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no additional model call to an LLM by default.
Size: `L`, three slices, one PR each: 1 the ways that need no report plus the run's rule, 2 similar meaning and the two small models, 3 screens. Each PR says `Spec: theme-lab-wide-search`; the PRs of slices 1 and 2 add a line `Rows:` with their ids from
"Slices", the PR of slice 3 has none.
Order: after both slices of `2026-12-29-theme-lab-link-types.md`.

## Summary

For analysts who build a list of companies for a theme. Today one test decides whether the model reads a report: the report holds one of the search words. A company that describes the business in other words is lost. After this change the analyst has five ways to find a company
and sets each to Off, Can find or Must match. Two small models can also be switched on that sort out reports before the large one reads them. With the settings of today nothing changes.

## Basis

The owner's words of 2026-12-29: the analyst decides on every pre-filter; we compete with MSCI and Solactive with a better model to find stocks linked to a theme; add the open points, but keep all options and functions of today. Prototype, group "How ARP finds them": https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX.
This spec counts where the two differ.

What is known, from the finished run "Electrolyser makers" over 1,249 companies and the data ARP has:

- 645 companies were not read because of the search words. Teledyne would have been one of them with narrow words: its report says "hydrogen-based energy generation" and never "electrolysis".
- Search words or the industry codes 27 and 28 together would have sent 176 companies to the model where the search words alone sent 106.
- Names of reported segments and product lines are known for 518 companies. None names an electrolyser or hydrogen; 2 name robots, 5 a data centre. The method of MSCI from 2022 starts from such names. Alone this way finds little.
- ARP knows 19 supply relations between companies of MSCI World. So Supply chain finds almost nothing until more relations are loaded.
- How many right companies Similar meaning finds is not measured.

## Decisions taken (defaults; any can be changed before approval)

1. **The defaults are today's behaviour**: Search words "Must match", all other ways off, the two small models as the server's setting says.
2. **"Must match" is stronger than "Can find".** A company has to pass every way set to "Must match". If at least one is, it is found by that, and "Can find" leaves nobody out and adds nobody. Only without any "Must match" one hit among the "Can find" ways is needed, and is enough.
3. **With all ways off the model reads every report.**
4. **Similar meaning works by rank, not by a limit on the score.** The companies whose reports come closest to the activity count, 50 per activity, and the analyst can choose 25, 50 or 100. A fixed limit would have to be measured for each theme.
5. **"Check anyway" stays what it is.** It brings a company back that a filter on the list left out, and then it counts as found by these ways. Search words and Similar meaning on "Must match" still apply to it.
6. **The two small models, once chosen, leave companies out.** Today they only store their scores. If they cannot run, the large model reads the report as today.

## Non-goals

- Loading more supply relations or segment names.
- New search words proposed by a model.
- Limits for the two small models that are tuned to a theme; that stays with the existing commands.
- Risk themes, and runs started outside the Theme Builder.

## Slice 1: the ways and the rule

**Settings.** The five ways are `words`, `code`, `meaning`, `segments`, `chain`. `CompanyScope` gets

| Field | Type, default | Meaning |
|---|---|---|
| `can_find` | list of ways, `[]` | the ways set to "Can find" |
| `must_match` | list of `meaning`, `segments`, `chain`, `[]` | the ways set to "Must match" |
| `meaning_top` | 25, 50 or 100, `50` | how many companies per activity Similar meaning finds |
| `small_models` | bool or null, `null` | the two small models leave companies out; null: as the server's setting says, without leaving anybody out |

`search_words` and `industry_codes` of `theme-lab-run-settings` stay: `search_words` true is "Must match" for `words`, a filter on codes is "Must match" for `code`. With `code` in `can_find` the chosen codes filter nobody out of the list, and `without_code` has no effect. A 422 answers: a way in both lists; `words` in `can_find` with `search_words` true; `code` in `can_find` without
`industry_codes`. All four fields belong to profiles and studies. Until slice 2 is merged `meaning` in either list and `small_models` true are a 422 too, "Not available yet."

**Hits that need no report**, worked out when the list is built (`company_list`):

- `code`: as the filter of today finds it, without the companies that have no code.
- `segments`, per activity: the name of a reported segment or product line holds one of the activity's search words, plain or not, with the words added in the theme's schema. The names are those of `segment_axes` in `arp/db/company_ledger.py` without the axis `geography`, for the registry company, read for the whole index in a fixed number of queries. A search word is found as `_in` in `arp/research/search_words.py` finds it, after the same
  normalisation, so "robot" finds "Industrial robots", not "Robotics".
- `chain`: a relation `supplier_of` or `ppa_supplier_of` known today (`relations_at`), in either direction, joins the company to another one that is rated `High`, `Medium` or `Low`; or the company itself is rated so. The ratings are those before the applied filter is taken off, as `company_list` gets them, so applying the same settings again changes nothing.

`ThemeCompanies` gets `found`: per way of these three the number of companies of the index with a hit, whatever is chosen, and null for `chain` if the version has no rating yet. For `code` without `industry_codes` it is null too.

`must_match` with `segments` or `chain` leaves out companies without a hit in any activity: `left_out` with `by` `segments` or `chain`, checked after the industry code. `check_anyway` brings a company back as for the other filters.

**The run.** `POST …/run` passes to `RunRequest`, which stores them in the params: `can_find`, `must_match`, `meaning_top`, `small_models`, `code_must_match` (true if the scope has `industry_codes` and `code` is not in `can_find`), `check_anyway` and `hits`, a map from company id to its real hits: `code`, `chain`, and `segments` with the ids of the activities. A resumed run and `retry` use the stored values; with `retry` they are copied from the run that is
repeated. `RunView.settings` gets the first five; a run without them has the defaults. A company in `check_anyway` counts in the rules below as one with the hits `code`, `segments` and `chain`.

In `_gather_evidence`, for each company and activity, the first rule that fits decides:

| # | Case | Result |
|---|---|---|
| 1 | the company has no usable document | `no_documents`, as today |
| 2 | `search_words` true and `words_not_found` has words | `no_search_word`, as today |
| 3 | `meaning` in `must_match` and no hit by meaning | `no_similar_meaning` |
| 4 | any "Must match" is set (`search_words`, `code_must_match`, or `must_match` not empty) or `can_find` is empty | the model reads it |
| 5 | a way in `can_find` has a hit | the model reads it |
| 6 | all others | `not_found` |

For rule 5 `words` has a hit if `words_not_found` returns nothing; so a report that is not in English, or an activity without a plain search word, counts as a hit, as today.

`not_found` and `no_similar_meaning` are new values of `evidence_status` and `NotRead`. The rationale is "Not read by the model: none of the chosen ways found it (search words, industry code)." with the names of the ways in `can_find`, in the order of the list above, and "Not read by the model: its report is not among the 50 closest in meaning." The names in such texts are "search
words", "industry code", "similar meaning", "reported segments", "supply chain".

Both have the verdict `uncertain`, like `no_search_word`, the estimate `none`, the confidence 0 and no citation, and are never flagged because of these rules.

If the model reads a report, today's selection of passages stays. A report without any passage stays `no_matching_chunks`.

The company's result row gets `found_by`: the ways with a hit among those that are not off, in that order, over all activities; `CompanyRating` gets it too, null for a run without `can_find` in its params. A way that is off is not in it, and `check_anyway` adds nothing.

**Stages.** `reason` `segments` and `chain` with `stopped_at` `filters`, `detail` "None of its reported segments has a search word in its name." and "ARP knows no supplier or customer of it that is in the theme." `not_found` and `no_similar_meaning` have `stopped_at` `words` by rule 5 of `theme-lab-stages`.

## Slice 2: similar meaning and the two small models

**Similar meaning.** The new `arp/research/meaning_search.py` runs at the start of a run, before the first company is matched, if `meaning` is in `can_find` or `must_match`.

- Its companies are all in `rows` of the list the run was started with whose `filing` is not null, also those the run does not read. A filing that is not stored yet is fetched as the run does it. `POST …/run` stores their ids in the params as `meaning_companies`; `retry` copies them. So the rank of a new company in a later run is one among all.
- Their usable documents are indexed with vectors, as `document_evidence` does it (`index_documents` with `embed` true). What is already indexed is not worked out again.
- The score of a company for an activity is the highest cosine similarity between the stored vector of one of its passages and the vector of "{name} {in_scope_description}" of the activity, in the model `minilm`.
- The `meaning_top` companies with the highest score per activity have a hit; equal scores are ordered by company id.

The scores are stored in a new `JsonDocumentRepo` namespace `theme_lab_meaning` with the run id as key (company id, activity id, `score`, `rank`, `chunk_id`), so a continued run does not work them out again; `retry` copies them. While this goes on, the new field `phase` of `RunView` is `meaning`; at all other times it is null. Stopping the run also ends this step; when it is
continued, the step starts again and uses what is already indexed. If the vectors cannot be worked out, the run fails with "Similar meaning needs the
embedding model, and it could not be loaded. Turn this way off or try again." If a company's document cannot be read, that company has no score.

If a company has a hit by meaning, its 12 passages (or 6 or 24) take turns: one of the closest by vector, one of today's selection, and so on, each passage once (`merge_evidence`). So a report that shares no word with the activity has passages too.

For tests: with `settings.standins_dir` set and a file `meaning.json` there (company id to activity id to score), its scores replace the vectors; companies that are not in `meaning_companies` are ignored, and the passages by vector are the first ones of the report.

**The two small models.** With `small_models` true the funnel of `arp/research/funnel.py` runs with `thresholds_for(theme_id)` for every theme, after the passages are picked. The passages are the same as without it: the wider word list of `funnel_query` is not used to pick them. If `passed` is false, the match has the verdict `exclude`, the `evidence_status` `screened_out` (also a new value of `NotRead`), the estimate `none`, the confidence 0, its `funnel` record, is not flagged, and has the rationale "Not read by the large model: the two small models found no passage that states this
business." If `funnel` is null, the reranker gave no score or a model failed, the large model reads it. With `small_models` null or false: null as today; false: the funnel does not run, whatever the server's setting says. `reported_revenue` still comes first. 

If `small_models` is true and `funnel` or its `rerank_max` is null for at least one activity whose passages reached the funnel, the company's result row has `small_models_failed` true; `RunView` gets the number of such companies as `small_models_failed`.

**Stages.** A new value `models` of `stopped_at`, between `words` and `theme`, for `not_read` `screened_out`, with the same name as `reason` and the rationale as `detail`.

**Labels.** Slices 1 and 2 commit the generated API types and add the names of their new `not_read` values to `NOT_READ` in `themeApi.ts`, so that `tsc -b` passes; nothing else on the screens.

## Slice 3: the screens

**Companies.** The settings get a third group between the two of `theme-lab-run-settings`: "2. How ARP finds them", with the sentence "“Can find”: one hit is enough. “Must match”: without it the company drops out, even if another way finds it." The rows Industry code and Search words move there from their groups. Every row has the choice "Off" / "Can find" / "Must match".

| Setting | Text below the name | Leaves out |
|---|---|---|
| Search words | "A report holds one of the search words of the theme." | as in `theme-lab-run-settings` |
| Industry code | "The company's industry code is one of the codes below." With "Can find" or "Must match" the buttons of the codes | as there |
| Similar meaning | "A passage says the same in other words, also in other languages." With "Can find" or "Must match" the choice "25 / 50 / 100 closest companies" | "Finds 25 / 50 / 100 per activity" |
| Reported segments | "The name of a reported segment holds a search word." | number in `left_out` |
| Supply chain | "ARP knows it as a supplier or customer of a company in the theme." | number in `left_out` |

With "Can find" the last column says "Finds 41" (`found`) for Industry code, Reported segments and Supply chain, "Known after a run" for Search words and for a null, and for Off "–". Choosing "Can find" for Industry code with no code chosen turns all codes of the index on and saves them all; they are always saved in full there, and "No code" is not shown. "Must match" works as in `theme-lab-run-settings`.

Below the group stands one line for the choice: "A company needs: search words." (each "Must match", joined with " and "); "One hit is enough: search words, industry code." (no "Must match"); "The model reads every report." (all off). If a "Must match" and a "Can find" are both chosen: "A company needs: search words. “Can find” has no effect beside “Must match”."

In the last group the row "Reranker and NLI": "Two small models check the passages and leave out companies whose passages do not state the business", a switch, last column "–", or "12 in the last run" (ratings with `not_read` `screened_out`). With it on: "Not tested for this theme yet. It can leave out companies that fit.", unless the theme's entry in the thresholds file has `tuned`
(`ThemeCompanies.small_models_tuned`). With null the switch is off; switching off saves false.

If `small_models_failed` is above 0, the page of the run says "Reranker and NLI did not run for 3 companies. The large model read them."

**Results.** The panel of a company says after its way through the stages "Found by: search words, similar meaning." if `found_by` is not empty. The line with the settings names the ways, taken from the `settings` of the newest run (Industry code on "Must match" stands as today under "industry codes", from the applied scope; if it is the only way on "Must match", nothing more is said about the ways): today's "search words must match" stays for that case; otherwise "search words and similar meaning must match", "found by any of: search words, industry code" or "the model reads all reports"; with
`small_models` true ", reranker and NLI" is added before the links.

The field and row "Search words" of the graphic is called "Search" if the newest run had another way than search words. A field "Reranker and NLI" stands between it and Theme check if a company stopped there; its number is that of the companies not stopped before it, with the words "found by the search", and its button reads "12 dropped out". `ReasonNames`: `segments` "No reported segment fits", `chain` "Not in the supply chain", `not_found` "Not found by any way",
`no_similar_meaning` "No passage with a similar meaning", `screened_out` "Left out by reranker and NLI".

While `phase` is `meaning` the page of the run says "Comparing the reports with the theme by meaning."

**On a phone** the new rows are blocks as the others. The slice updates `.claude/skills/verify/features/README.md`.

**Tests that change.** With slice 3 the hidden tests of `theme-lab-run-settings` that find "Off" / "Must match" in the rows Industry code and Search words keep working, because both buttons stay.

## Not proven

Whether these settings find more right companies than MSCI or Solactive. The blind test on AI and robotics shows it, once the labels are fixed. It needs a run with the real model and the owner's own yes. Until then the defaults stay as today.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-47, AC-48, AC-49, AC-50, AC-51, AC-52, AC-53, AC-54, AC-55, AC-69, AC-70
- Slice 2: AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-32, AC-56, AC-57, AC-58, AC-59, AC-60, AC-61, AC-62
- Slice 3: AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-63, AC-64, AC-65, AC-66, AC-67, AC-68

## Acceptance

`…` is `/api/theme-builder/themes/{taxonomy_id}/{version}`. "The five" is an index with five companies that all have an English report, in an approved theme with one activity whose search words are "robot" and "cobot"; stand-ins answer the three matching calls with `include`:
A has a search word in its report. B has none, code 28. C has none, code 35, and a reported segment "Industrial robots". D has none, code 35, and is known as `supplier_of` A. E has none, code 35, nothing else. All reports hold words of the activity's in-scope text. "The thirty" is an index of these five and 25 more companies, all with a
filing in English without a search word; `meaning.json` scores all 30, E the highest and D the lowest. "Read" means that `calls.jsonl` has the three matching calls for the company.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | The five, default settings | a run finishes | A is read; B, C, D and E have `not_read` `no_search_word` | holdout |
| AC-2 | The five, `search_words` false, `can_find` `["words", "code"]`, codes 28 | a run finishes | A and B are read; C, D and E have `not_read` `not_found` | holdout |
| AC-3 | As AC-2 | `GET …/ratings` | the `rationale` of E is "Not read by the model: none of the chosen ways found it (search words, industry code)." | holdout |
| AC-4 | As AC-2 | `GET …/ratings` | `found_by` of B is `["code"]` | holdout |
| AC-5 | As AC-2 | `GET …/companies` | `left_out` is empty | holdout |
| AC-6 | The five, `search_words` true, `can_find` `["segments"]` | a run finishes | C has `not_read` `no_search_word` | holdout |
| AC-7 | The five, `search_words` false, nothing else | a run finishes | all five are read | holdout |
| AC-8 | The five, `must_match` `["segments"]` | `GET …/companies` | C is in `rows`; the other four are in `left_out` with `by` `segments` | holdout |
| AC-9 | As AC-8, `search_words` false | E is put into `check_anyway` and a run finishes | C and E are read | holdout |
| AC-10 | The five, A rated `High` | `GET …/companies` | `found.chain` is 2 | holdout |
| AC-11 | The five, nothing rated | `GET …/companies` | `found.chain` is null, `found.segments` is 1 | holdout |
| AC-12 | The five, A rated `High`, `search_words` false, `can_find` `["chain"]` | a run over B, C, D and E finishes | D is read; B, C and E have `not_read` `not_found` | holdout |
| AC-13 | Any theme | a scope with `words` in `can_find` and `search_words` true is saved | 422 | holdout |
| AC-14 | Any theme | a scope with `code` in `can_find` and no `industry_codes` is saved | 422 | holdout |
| AC-15 | The settings of AC-2 saved as profile "Wide" | another theme uses "Wide" | its scope has the same `can_find` and `industry_codes` | holdout |
| AC-16 | A run as in AC-2 was stopped, then the scope was set back to the defaults | the run is continued | E gets `not_found`, not `no_search_word` | unit |
| AC-17 | As AC-8, applied after a run | `GET …/stages` | B has `stopped_at` `filters`, `reason` `segments` | holdout |
| AC-18 | A company whose report is in German and holds no search word, but a word of the activity's name; `can_find` `["words"]`, `search_words` false | a run finishes | it is read | holdout |
| AC-19 | The thirty; `search_words` false, `can_find` `["words", "meaning"]`, `meaning_top` 25 | a run finishes | E is read; D has `not_read` `not_found` | holdout |
| AC-20 | As AC-19 with `must_match` `["meaning"]` and `can_find` `[]` | a run finishes | D has the `rationale` "Not read by the model: its report is not among the 25 closest in meaning." | holdout |
| AC-21 | An index of 30 rated companies that each have a filing, and a new one with the lowest score of the 31; `must_match` `["meaning"]`, `meaning_top` 25 | a run over the new one finishes | it has `not_read` `no_similar_meaning` | holdout |
| AC-22 | A report whose passages share no word with name, scope or search words of the activity, and a hit by meaning | it is matched | the model gets at least one passage | unit |
| AC-23 | Reports that are already indexed with vectors | the scores are worked out again | no passage is embedded a second time | unit |
| AC-24 | A run with `meaning` was stopped after the scores were stored | it is continued | the scores are not worked out again | unit |
| AC-25 | The embedding model cannot be loaded, `meaning` in `can_find` | a run is started | it fails with "Similar meaning needs the embedding model, and it could not be loaded. Turn this way off or try again." | unit |
| AC-26 | The five, `small_models` true; the stand-in `funnel/<id of A>__<activity id>.json` has `rerank_max` 0 and `entail_positive` 0 | a run finishes | A has `rating` `None`, `not_read` `screened_out` | holdout |
| AC-27 | As AC-26 | the log `calls.jsonl` is read | no matching call was made for A | holdout |
| AC-28 | As AC-26, `small_models` null | a run finishes | A is read and rated | holdout |
| AC-29 | The five, search words on "Must match", `small_models` true; the small models raise an error | a run finishes | A is read; `GET …/run` has `small_models_failed` 1 | unit |
| AC-30 | As AC-26 | `GET …/stages` | A has `stopped_at` `models`, `reason` `screened_out` | holdout |
| AC-32 | TW10 of `theme-lab-run-settings`, with all fields of this spec among the changes | all settings are back at their defaults and applied | every company rated before is in the list, with its rating and its correction | unit |
| AC-33 | The five | Companies is open | Search words stands on "Must match", the four other ways on "Off", and "A company needs: search words." is there | holdout |
| AC-34 | As AC-33 | "Can find" is chosen for Search words and for Industry code | "One hit is enough: search words, industry code." | holdout |
| AC-35 | As AC-33 | "Off" is chosen for Search words | "The model reads every report." | holdout |
| AC-36 | As AC-33 | "Can find" is chosen for Reported segments | "A company needs: search words. “Can find” has no effect beside “Must match”." | holdout |
| AC-37 | As AC-36 | the row Reported segments is read | "Finds 1" | holdout |
| AC-38 | The five | "Can find" is chosen for Similar meaning, then "100" | "Finds 100 per activity", also after a reload | holdout |
| AC-39 | The five | "Reranker and NLI" is switched on | "Not tested for this theme yet. It can leave out companies that fit." | holdout |
| AC-40 | A run as in AC-2 | the panel of B is opened on Results | "Found by: industry code." | holdout |
| AC-41 | A run as in AC-2 | Results is open | the graphic has the field "Search" with "3 dropped out" and "Not found by any way" | holdout |
| AC-42 | A run as in AC-26 | Results is open | the graphic has the field "Reranker and NLI" with "1 dropped out" | holdout |
| AC-43 | A run with the default settings | Results is open | the graphic has the field "Search words" and no field "Reranker and NLI" | holdout |
| AC-44 | A run as in AC-2 | Results is open | the line with the settings contains "found by any of: search words, industry code" | holdout |
| AC-45 | Journey: the five; Companies was opened from Themes & Radar | "Can find" is chosen for Search words, Industry code (only code 28 on) and Reported segments, "Start run" clicked, the run finishes, Results is opened and reloaded | A, B and C are rated by the model; the panel of C reads "Found by: reported segments." | holdout |
| AC-46 | The five | Companies is open at 390 px and at 1280 px, in dark and light | the three choices can be told apart without colour; the page does not scroll sideways | evaluator |
| AC-69 | The five, codes 28 as a filter with `without_code` false, `search_words` false, `can_find` `["segments"]` | a run over the list finishes | B is read | holdout |
| AC-70 | The five, `search_words` false, `can_find` `["segments"]`, a filter on region leaves out E, E in `check_anyway` | a run finishes | E is read, and its `found_by` is `[]` | holdout |
| AC-47 | The five, default settings, a filter on region leaves out E, E in `check_anyway` | a run finishes | E has `not_read` `no_search_word` | holdout |
| AC-48 | As AC-9 | `GET …/ratings` | `found_by` of E is `[]` | holdout |
| AC-49 | The five, `search_words` true, `must_match` `["segments"]` | a run over the list finishes | C has `not_read` `no_search_word`; A is in `left_out` with `by` `segments` | holdout |
| AC-50 | The five, A rated `High`, `must_match` `["chain"]`, `search_words` false | `POST …/companies/apply` twice | after both, `rows` are A and D | holdout |
| AC-51 | `can_find` `["code"]`; a company without a usable document and without a hit | it is matched | `evidence_status` is `no_documents` | unit |
| AC-52 | Any theme | a scope with `segments` in `can_find` and `must_match` is saved | 422 | holdout |
| AC-53 | A finished run as in AC-2; the scope is back at the defaults | `POST …/run` with `retry` true finishes | `settings.can_find` is `["words", "code"]`, E has `not_read` `not_found` | holdout |
| AC-54 | A profile stored without the fields of this spec | a theme uses it | `can_find` and `must_match` are `[]`, `meaning_top` is 50, `small_models` is null | unit |
| AC-55 | An index of 1,000 companies and one of 10 | `GET …/companies` | both take the same number of database queries for the segment names | unit |
| AC-56 | As AC-19, stopped while `phase` is `meaning` | the run is continued | it finishes, and no passage is embedded twice | unit |
| AC-57 | A run with `meaning` in `can_find` works out the scores | `GET …/run` | `phase` is `meaning`; after the run it is null | unit |
| AC-58 | `small_models` false; the server's setting `models_universe_funnel_enabled` is true | a company is matched | `funnel` is null | unit |
| AC-59 | A report with more than 12 passages | it is matched with `small_models` true and false | the passages are the same | unit |
| AC-60 | A company that the small models leave out and whose `indirect_exposure` is above the review limit | it is matched | `flagged_for_review` is false | unit |
| AC-61 | A finished run as in AC-20; `meaning.json` now scores D the highest | `POST …/run` with `retry` true finishes | D still has `not_read` `no_similar_meaning` | holdout |
| AC-62 | `small_models` true; a company without a search word | a run finishes | `small_models_failed` of `GET …/run` is 0 | holdout |
| AC-63 | The five | "Can find" is chosen for Industry code, the page reloaded | the row stands on "Can find" and all codes are on | holdout |
| AC-64 | The switch "Reranker and NLI" was switched on | it is switched off, the page reloaded | it is off, and `small_models` in `GET …/companies` is false | holdout |
| AC-65 | `small_models_failed` is 3 | the page of the run is open | "Reranker and NLI did not run for 3 companies. The large model read them." | unit |
| AC-66 | `phase` is `meaning` | the page of the run is open | "Comparing the reports with the theme by meaning." | unit |
| AC-67 | Journey: the thirty; Companies was opened from Themes & Radar | "Off" is chosen for Search words and "Must match" for Similar meaning with "25", "Start run" clicked, the run finishes, Results is opened and reloaded | the field "Search" has "5 dropped out" and "No passage with a similar meaning" | holdout |
| AC-68 | Journey: the five, with the stand-in of AC-26 | on Companies "Reranker and NLI" is switched on, "Start run" clicked, the run finishes, Results is opened and reloaded | the field "Reranker and NLI" reads "1 dropped out" | holdout |

Must not change: a run with the default settings (AC-1, AC-43), profiles and studies saved before (AC-54), and what "Check anyway" does with the default settings (AC-47).
