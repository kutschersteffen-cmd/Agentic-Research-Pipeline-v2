# Theme Lab: search what ARP already knows

Status: Approved 2026-12-30 (owner's tap "Freigeben und bauen" on PR 1413 at c722d7dc)
Slug: `theme-lab-known-data`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no new kind of model call.
Size: `M`, two slices, one PR each: 1 what ARP already stores, 2 other wordings and passages. Each PR says `Spec: theme-lab-known-data` and has a line `Rows:` with its ids from "Slices".
Order: after slice 2 of `2026-12-30-theme-lab-wide-search.md` (merged). Slice 3 of that spec, the screens, is on hold and is not needed.

## Summary

For analysts who build a list of companies for a theme. Today the search words are looked up only in a company's reports. After this change they are also looked up in what ARP already stores about it: its reported segments, the texts of its Company Page and its results in other themes. A company without a report
is no longer lost if one of these names the theme: a person decides about it. And a report that says the same in slightly other words is found too. The analyst can also correct the search words of an activity, and choose 10 or 20 passages. This is the backend only; the screens follow in a spec of their own once the prototype is agreed.

## Basis

The owner's words of 2026-12-30: "Dann sollten wir sicherstellen, dass ab sofort alle Reports und der Company Ledger und die Company Seiten, was auch immer wir in ARP schon haben, auch durchsucht wird." "Und müssen diese Unternehmen nicht zwangsläufig ausschließen, nur weil wir keinen Report haben."
"Wir sollten auch sicherstellen, dass die Suchworte Variationen abdecken." "Lieber etwas zu breit als zu eng." Prototype, page Search: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX. This spec counts where the two differ.

What holds in the code and the data today:

- A run already reads all stored reports of a company, not only the newest, without those that are too old. This stays.
- ARP already proposes search words for each activity when it builds the graph, also wordings that avoid the technical word, and keeps them as `synonyms` of the box. Nobody can change them.
- Teledyne makes electrolysers, but its report says "hydrogen-based energy generation". The proposed wording "hydrogen generation" does not find it, because the words do not stand side by side.
- Of the 1,249 companies of MSCI World 152 have data in the Company Ledger but no usable report, and 346 have neither.

## Decisions taken (defaults; any can be changed before approval)

1. **What is stored counts like a report.** With search words on, a hit in a segment name, a stored text or an earlier result is as good as a hit in a report. Each of the three can be switched off by the analyst. All three are on, also in settings saved before.
2. **An earlier "no" never leaves anybody out.** Only a run's own verdict that the company is in the theme counts, and only as a hit; what a person decided afterwards is not looked at. "Uncertain" does not count: a company nobody read has that verdict too.
3. **Without a report no model decides.** Such a company with a hit goes to a person with the text that was found. The list can be submitted only when these are decided, as with every unclear company. In the electrolyser data the stored texts name a handful of companies, not hundreds.
4. **Words of a wording may stand a little apart**, also on by default. It sends more reports to the model; how many more is not measured. The analyst can switch it off.
5. **Industry code and supply chain alone are no reason to show a company without a report**: they do not say what it does.

## Non-goals

- Screens. The API types are generated and committed, nothing else changes in the frontend.
- The names "Narrow search", "Wide search" and "Search every company", a choice of the model per run, and reading a whole report. They come with the screens.
- Giving the stored texts to the model as evidence.
- Loading more ledger data or reports.
- Risk themes, and runs started outside the Theme Builder.

## Slice 1: what ARP already stores

**Setting.** `RunSettings` gets `find_in`, a list of `segments`, `pages`, `earlier`, each at most once and in this order, default all three. It belongs to scopes, profiles and studies; one stored without it has all three. It has an effect only if search words are on, so if `search_words` is true or `words` is in `can_find`.

**Hits.** Worked out where the hits of `arp/domains/rd_lab/theme_builder/hits.py` are, for the whole list in a fixed number of queries, per company and activity. The search words are those of `_search_words` in the router; a word is found as in a segment name today (`names_hold_word`).

| Place | What is searched |
|---|---|
| `segments` | the names the way `segments` of `theme-lab-wide-search` uses |
| `pages` | every value of the registry company in `company_facts` that is a text or a list of texts, with `valid_to` null and the status `auto_accepted`, `approved` or `edited`; without fields that start with `theme:`, `vote:` or `vote_decision:` |
| `earlier` | the names of the boxes of `current_exposures` with the verdict `include`, by its rule for the newest run but read for the whole index at once, without those of the same `taxonomy_id` |

`Hits` gets `segment_names`, `pages` and `earlier`, each a list of `StoredHit` (`activity_id`, `text`) with one entry per activity; `segments` stays as it is. `text` is the first text with a hit: names in alphabetical order; stored texts by field id, then the newest `period_end` first, then `basis`, then the place in the list.
A text of more than 300 characters is cut to its first 300 characters and "…"; if the hit is not in them, to the 300 characters that start at the hit, with "…" in front, and after them if the text goes on.

The hits are those of today, also while a quarterly review with a cut-off is open.

`Found` of `GET …/companies` gets `pages` and `earlier`: the number of companies of the index with a hit, whatever is chosen.

**The run.** `POST …/run` stores `find_in` and the hits in the params, as the other ways. A continued run and `retry` use the stored ones. `RunSettingsUsed` gets `find_in`. A run from before has `[]`.

- A pair has a "stored hit" if a place in `find_in` has a hit for its activity and search words are on.
- **With a usable report**, a stored hit counts as a hit of the search words: `no_search_word` is not given, and `words` in `can_find` has a hit. So the model reads the report, with today's selection of passages. The rules for similar meaning, codes, segments and supply chain on "Must match" and for the small models stay.
- **Without a usable report**, a pair with a stored hit gets the new `evidence_status` `known_only`: verdict `uncertain`, estimate `none`, confidence 0, no citation, `flagged_for_review` true, no model call. If one pair of a company is `known_only`, its other pairs stay `no_documents`, but are not flagged, and `known_only` wins for the company's rating. If no pair is, everything stays as today. A report that is there but could not be read stays an error, also with a stored hit.
- `check_anyway` implies no stored hit.

The rationale of `known_only` is "No report to read. ARP knows from its reported segments: “Industrial robots”." The names of the places are "its reported segments", "its Company Page", "an earlier theme"; the first place in the order of `find_in` with a hit counts. 
A `known_only` result never replaces a rating that an earlier run made from a report: `GET …/ratings` keeps that one, as it does today when a run finds no report.

`found_by` of a company also gets the places in `find_in` with a hit: `segments`, `pages`, `earlier`. The order is that of the ways, then `pages`, `earlier`. `words` is in it only if a report holds a word.

**The list.** A company without a filing and with a stored hit has the `action` `read` in `GET …/companies`, with `filing` null, until it is rated; then `has_result`. A filing that comes in later makes it `read` again, as today, and so does `read_again`. A company whose only report is later than the cut-off of an open review stays `missing`. The applied list keeps `has_report` false for every company whose `filing` is null.

**Ratings and stages.** `known_only` is a new value of `NotRead`. Such a company has the `decision` `open`, and in `GET …/stages` the outcome `needs_person`. A person decides about it as about every other: "belongs" or "left out", then the level by a correction. If it belongs and has no level yet, it stays `needs_person`, as today. The name of the value in `NOT_READ` of `themeApi.ts` is "No report, but ARP knows something".

## Slice 2: other wordings and passages

**Words that stand apart.** `RunSettings` gets `near_words`, default true, also for settings stored without it; a run from before has false. With it, a search word of two or more words is also found if all its words stand, in any order, within `n + 3` consecutive words of the text, `n` being the number of its words. Words are what stands between spaces
in the one spelling of `arp/research/search_words.py` (which turns hyphens into spaces), without punctuation at the ends; so "R&D" is one word. Each word of the search word is found in a word of the text by the rule for single words there. So "hydrogen generation" finds "hydrogen-based energy generation" and "generation of green hydrogen", but not "hydrogen is stored near the power plant for generation". It counts wherever search words are looked up: in reports, for the way `segments`, and for the three places of slice 1.
Which reports count as English, and that an activity without a plain search word is always read, stays. It is stored with the run and in `RunSettingsUsed` like `find_in`.

**A person changes the words.** `PUT /api/theme-builder/themes/{taxonomy_id}/{version}/boxes/{node_id}/words` with `{"words": [...]}` replaces the `synonyms` of an activity box and answers with the `GraphNode`. Spaces at the ends are cut, empty and repeated words (without regard to case) are dropped.

- More than 60 words, or one longer than 100 characters: 422.
- A box that is not a `BusinessActivity`: 422 "Only an activity has search words."
- An unknown box: 404. A version that is approved, waits for approval or is being built: 409, with the messages of `require_editable`.
- The box keeps its status. If the draft has an activity with this box, its `seed_keywords` are set to the box's name and these words, so a word that was taken out does not come back when the theme is approved. The words that other boxes of the graph add through the schema stay. When the analyst lets ARP propose boxes again, it may add words, also one that was taken out, as today.

**Passages.** `passages` may also be 10 and 20. The default stays 12.

## Tests that change

`theme-lab-wide-search` says "The defaults are today's behaviour". That stays true for the ways, but from now on "default settings" in its rows means `find_in` `[]` and `near_words` false. Its company C has a segment that holds a search word, so with the new defaults it would be read. The hidden tests and unit tests of these rows set the two values: AC-1, AC-2, AC-6, AC-26, AC-27, AC-28, AC-29, AC-30, AC-41, AC-42, AC-49, AC-68.
What they check stays. The test-writer does the same for any other hidden test with such a company, and lists it in the PR of the holdout repo. No row is retired.

## Not proven

How many more reports the model reads because of the new defaults, and how many right companies that brings. It shows after the first real run, which needs the owner's own yes. Before a run, `found` shows how many companies the stored data names.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38
- Slice 2: AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50, AC-51, AC-52, AC-53, AC-54, AC-55, AC-56, AC-57, AC-58, AC-59, AC-60

## Acceptance

`…` is `/api/theme-builder/themes/{taxonomy_id}/{version}`. "The six" is an index of six companies in an approved theme with one activity, whose box is called "Robot makers", with the search words "robot" and "cobot"; stand-ins answer the three matching calls with `include`. A, B, C and D have an English report without a search word that holds words of the activity's in-scope text; E and F have no report.
A has nothing stored. B has a reported segment "Industrial robots". C has an approved text value "Sells robots to car makers." in `company_facts`. D has the verdict `include` on a box "Robot makers" in a finished run of another theme. E has a reported segment "Industrial robots". F has the industry code 28 and nothing else. "Read" means that `calls.jsonl` has the three matching calls for the company.
"The words" is an approved theme with one activity, whose box is called "Electrolyser makers", with the search words "electrolyser" and "hydrogen generation", and one company whose English report holds "hydrogen-based energy generation systems" and never "electrolyser".

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | The six, default settings | a run over all finishes | B, C and D are read | holdout |
| AC-2 | As AC-1 | `GET …/ratings` | A has `not_read` `no_search_word` | holdout |
| AC-3 | The six, `find_in` `[]`, `near_words` false | a run finishes | A, B, C and D have `not_read` `no_search_word` | holdout |
| AC-4 | The six, `find_in` `["pages"]` | a run finishes | of A, B, C and D only C is read | holdout |
| AC-5 | As AC-1 | `GET …/ratings` | `found_by` is `["segments"]` for B, `["pages"]` for C, `["earlier"]` for D | holdout |
| AC-6 | As AC-1 | `GET …/ratings` | E has `not_read` `known_only`, `decision` `open` and the `rationale` "No report to read. ARP knows from its reported segments: “Industrial robots”." | holdout |
| AC-7 | As AC-1 | the log `calls.jsonl` is read | it has no matching call for E | holdout |
| AC-8 | As AC-1 | `GET …/stages` | E has `outcome` `needs_person` | holdout |
| AC-9 | As AC-1 | `GET …/stages` | F has `stopped_at` `report`, `reason` `no_usable_report` | holdout |
| AC-10 | As AC-1 | E is decided as "left_out" | `GET …/stages` has E with `stopped_at` `theme`, `reason` `left_out` | holdout |
| AC-11 | As AC-1, every other company decided | the ratings are submitted while E is open | 409 | holdout |
| AC-12 | Journey: the six, chosen by `PUT …/companies` | the companies with `action` `read` are run, E is decided as "belongs" and corrected to "Low" with a reason | after a new `GET …/ratings` E has `rating` `Low` | holdout |
| AC-13 | The six, nothing run | `GET …/companies` | E has `action` `read` and `filing` null; F has `action` `missing` | holdout |
| AC-14 | The six, a run over A only finished | `GET …/stages` | E has `stopped_at` `report`, `reason` `no_report` | holdout |
| AC-15 | The six | `GET …/companies` | `found.segments` is 2, `found.pages` is 1, `found.earlier` is 1 | holdout |
| AC-16 | D's result in the other theme has the verdict `uncertain` | `GET …/companies` | `found.earlier` is 0 | holdout |
| AC-17 | A run of the same theme put A in the theme | `GET …/companies` | `found.earlier` is 1 | holdout |
| AC-18 | C's text value has the status `pending_review` | `GET …/companies` | `found.pages` is 0 | holdout |
| AC-19 | The six, `search_words` false, `can_find` `["words", "code"]`, codes 28 | a run finishes | of A, B, C and D only A has `not_read` `not_found` | holdout |
| AC-20 | The six, `search_words` false, `can_find` `["chain"]`, nothing rated | a run finishes | C has `not_read` `not_found` | holdout |
| AC-21 | As AC-20 | `GET …/ratings` | E is not in it | holdout |
| AC-22 | A run as in AC-3; the scope is then set back to the defaults | `POST …/run` with `retry` true finishes | C has `not_read` `no_search_word` | holdout |
| AC-23 | A run as in AC-3 was stopped; the scope is then set back to the defaults | the run is continued | C has `not_read` `no_search_word` | unit |
| AC-24 | A profile stored without `find_in` | a theme uses it | `find_in` is `["segments", "pages", "earlier"]` | unit |
| AC-25 | Any theme | a scope with `find_in` `["news"]` is saved | 422 | holdout |
| AC-26 | Any theme | a scope with `find_in` `["earlier", "pages", "pages"]` is saved | `scope.find_in` is `["pages", "earlier"]` | holdout |
| AC-27 | A company with a stored hit whose report cannot be read | it is matched | the run has an error for it and no result | unit |
| AC-28 | An index of 1,000 companies and one of 10 | `GET …/companies` | both take the same number of database queries for the stored hits | unit |
| AC-29 | A theme with two activities; only the second has a search word in E's segment | a run finishes | E has `not_read` `known_only` | holdout |
| AC-30 | As AC-29 | E is matched | the first match has `evidence_status` `no_documents` and `flagged_for_review` false | unit |
| AC-31 | E was rated `High` from a report in an earlier run and has no usable report now | a run gives `known_only` | `GET …/ratings` has E with `rating` `High` | unit |
| AC-32 | E is rated as in AC-6, then a report of it comes in | `GET …/companies` | E has `action` `read` | holdout |
| AC-33 | E's only report is later than the cut-off of the open review | `GET …/companies` | E has `action` `missing` | unit |
| AC-34 | The six, a filter on region leaves out A, A in `check_anyway` | a run finishes | A has `not_read` `no_search_word` | holdout |
| AC-35 | The six, a filter on region leaves out B | `GET …/companies` | B is in `left_out` with `by` `region` | holdout |
| AC-36 | C, `must_match` `["meaning"]`, no hit by meaning | it is matched | `evidence_status` is `no_similar_meaning` | unit |
| AC-37 | A stored text of 1,000 characters whose only hit starts at character 500 | the hit is worked out | `text` is "…", the 300 characters from the hit, "…" | unit |
| AC-38 | TW10 of `theme-lab-run-settings`, with `find_in` among the changes | all settings are back at their defaults and applied | every company rated before is in the list, with its rating and its correction | unit |
| AC-39 | The words | a run finishes | the report is read | holdout |
| AC-40 | The words, `near_words` false | a run finishes | `not_read` is `no_search_word` | holdout |
| AC-41 | A run as in the row before; `near_words` is then set to true | `POST …/run` with `retry` true finishes | `not_read` is `no_search_word` | holdout |
| AC-42 | The search word "hydrogen generation"; the text "hydrogen is stored near the power plant for generation" | the word is looked up with `near_words` true | it is not found | unit |
| AC-43 | The search word "hydrogen generation"; the text "generation of green hydrogen" | the word is looked up with `near_words` true | it is found | unit |
| AC-44 | The words; a second company without a report and with a segment "Hydrogen and power generation" | `GET …/companies` | `found.segments` is 1 | holdout |
| AC-45 | A run from before this spec | `GET …/run` | `settings.near_words` is false | unit |
| AC-46 | A run from before this spec | `GET …/run` | `settings.find_in` is `[]` | unit |
| AC-47 | A draft with an activity box | `PUT …/boxes/{node_id}/words` with `[" robot ", "Robot", "", "cobot"]` | 200, `synonyms` is `["robot", "cobot"]` | holdout |
| AC-48 | A new version of a theme with one activity box "Handling machines", linked to no other box, with the word "robot" | the words are set to `["cobot"]`, the version is approved and a report that holds only "robot" is run with `find_in` `[]` | `not_read` is `no_search_word` | holdout |
| AC-49 | An approved box in a draft | its words are changed | its `status` is still `approved` | holdout |
| AC-50 | An approved version | `PUT …/boxes/{node_id}/words` | 409 | holdout |
| AC-51 | A draft that waits for approval | `PUT …/boxes/{node_id}/words` | 409 "This theme waits for approval. Take it back before you change it." | holdout |
| AC-52 | A draft whose graph is being built | `PUT …/boxes/{node_id}/words` | 409 | unit |
| AC-53 | A draft | `PUT …/boxes/unknown/words` | 404 | holdout |
| AC-54 | A box of the kind `InputMaterial` in a draft | `PUT …/boxes/{node_id}/words` | 422 "Only an activity has search words." | holdout |
| AC-55 | A draft with an activity box | `PUT …/boxes/{node_id}/words` with 61 different words | 422 | holdout |
| AC-56 | A draft with an activity box | `PUT …/boxes/{node_id}/words` with a word of 101 characters | 422 | holdout |
| AC-57 | Any approved theme with companies | a run with `passages` 20 finishes | `settings.passages` of `GET …/run` is 20 | holdout |
| AC-58 | Any theme | a scope with `passages` 11 is saved | 422 | holdout |
| AC-59 | A theme without any setting changed | `GET …/companies` | `scope.passages` is 12 | holdout |
| AC-60 | TW10 of `theme-lab-run-settings`, with `near_words` among the changes | all settings are back at their defaults and applied | every company rated before is in the list, with its rating and its correction | unit |

Must not change: with `find_in` `[]` and `near_words` false a run gives what it gives today (AC-3, AC-40); the filters on region, sector and code (AC-35); 12 passages by default (AC-59).
