# Theme Lab: how a company is linked to the theme, and which links count

Status: Approved 2026-12-29 (by the coordinator of the project under the owner's delegation "entscheidungskarten darfst du für mich beantworten", not by a tap; PR 1347 at f9c50af, findings of the third critique worked in after that)
Slug: `theme-lab-link-types`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency. One more model call per company that is read.
Size: `M`, two slices, one PR each: 1 backend, 2 screens. Each PR says `Spec: theme-lab-link-types`; the slice 1 PR adds a line `Rows:`
with its ids from "Slices", the PR of slice 2 has none.
Order: after `2026-12-29-theme-lab-run-settings.md` and `2026-12-29-theme-lab-stages.md`, both slices each.

## Summary

For analysts who build a list of companies for a theme. Today a run says that a company belongs to the theme or not. It does not say how: a company that makes electrolysers and
one that supplies membranes for them look alike, or the second one is just "None". After this change the run names the type of link, with a quote from the report, and
the analyst chooses which types count. The choice can be changed after the run without asking the model again.

## Basis

The owner's words of 2026-12-29: assume an index provider in competition with MSCI and Solactive, whose task is the better model to find stocks linked to a theme; add the open points. The type of link is one of them.
Prototype: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX. This spec counts where the two differ.

In the finished run "Electrolyser makers", 37 of the 106 companies the model read have a link by the labels Claude gave from the run's reasons: 4 make it, 8 supply parts, 15 use it, 3 hold a stake or are partners, 7 develop it. Today the list shows the first 4 as in and 5 of the 7 developing it as unclear; the other 28 are excluded.
No person has checked these labels.

## Decisions taken (defaults; any can be changed before approval)

1. **"As the theme says" is the default.** The boundary written in the theme decides, as today. In the electrification theme a grid operator counts although it "only" uses the equipment, so "Makes it" as a fixed default, as in the
   prototype, would be wrong there.
2. **A call of its own names the links.** The three calls that decide in or out stay word for word as they are, because their results were measured (48 of 48 companies right).
3. **One company can have several links**, each with its own quote. It counts if one of them is chosen.
4. **A person's word wins.** A decision or a standing correction is never changed by the choice of links. A correction that was undone stays undone. An unclear company stays unclear until a person decides.
5. **A company that only counts because of the choice is "Unclear" until a person chooses its level** with the existing "Choose". The level comes from the share of revenue in the theme's own business, and a supplier or user has none, so the model
   cannot give one. In the electrolyser run "Supplies parts" would mean 8 levels by hand.
6. **A company that reported revenue put in the theme stays in.** No model read its report, so it has no link that could count against it.

## Non-goals

- A link through a supplier or customer that only the Theme Graph knows: spec for the wide search.
- Correcting a type of link by hand.
- Naming links for runs from before this change; they show "–" and count as today.
- Risk themes.
- A level from the model, or the reading of risks and opportunities, for companies that only count because of the choice.

## Slice 1: the links

**The types**

| `type` | Name | Means |
|---|---|---|
| `makes` | Makes it | makes or sells the product or service of the activity itself, also through a company it controls |
| `supplies` | Supplies parts | makes parts, materials, machines or software that go into it |
| `uses` | Runs it | buys, runs or uses it in its own business |
| `holds` | Holds a stake or is a partner | holds a stake in, finances or partners with a company that makes or runs it |
| `develops` | Develops it | researches, develops or tests it or a part for it, without a sale in the report |

**The call.** The new `arp/research/company_links.py`, called by `_match_company` after the matches and before the company reading, if the run's param `link_types` is true, the theme's kind is `activity`, it is not the screening phase and at least one
match has the `evidence_status` `selected`. `llm` gets the passages of these matches, each once and at most 60. First come all passages of the matches with `include`: the best of each match in turn, in the order of the activities, then the second best of each, and so on. Then the passages of the other matches follow in the same way.
The text of a passage is cut from its document with `doc_id`, `char_start` and `char_end` of the match's `evidence`. `max_tokens` is that of the company reading. The output model `CompanyLinksDraft` has `links`: a list of `type`, `activity_id` and `evidence` (`quote`, `passage_id`).
The system prompt names the theme, each activity with its id and in-scope text, and the table above, and says: name every type the passages prove; a plan, a market description or the statement that others do it is no link; a plant the company ordered, builds or runs is `uses`, not `develops`, which is work on the technology itself, and running its own technology as a test or demonstration stays `develops`; a business, project or stake that the report says was abandoned, divested or written off is no link, but a company that still sells the product keeps `makes`, also after a write-down or with a plan to stop; with `makes` for an activity, name neither `develops` nor `holds` for the same product; buying from or selling to a company is no partnership; quotes are copied word for word from one passage; an empty list is a
valid answer. It does not mention the verdict. If the call fails, the company fails like any other.

`RunRequest` gets `link_types: bool = False`, stored in the params; a resumed run and `retry` use the stored value. `RunView.settings` gets `link_types`, false for a run without the param. A run with `deep_check_budget` or `field_request_budget` and `link_types` is refused: 400,
"The type of link does not work with a deep-check or field-request budget."

**Stored** in the company's result row under `company_links`, beside `company_reading`: the draft, each quote with `found` and `page` as in the company reading, and in each link's `evidence` a `document` (`title`, `url`, as `_source` in `ratings.py` builds them). An entry with an unknown `activity_id` is dropped before storing.
Its cost is part of the company's cost.

**The choice.** `CompanyScope` gets `link_types: bool = true` (the next run reads them) and `links`, a list of types or null (default null: as the theme says). An empty list is a 422. Both belong to profiles and studies. `POST …/run` passes `link_types` on.

The `links` in the `scope` of the applied list counts for the ratings, so a change shows in Results after a run or "Apply filters". Without an applied list `links` counts as null. `filters_changed` is also true if `links` of the saved scope and of the applied list differ and a
rating has `links` that are not null. A list that is submitted or approved stays as it was submitted.

**What counts.** A link is proven if its quote was found; only proven links count. It does not matter to which activity a link belongs. With `links` not null, the first rule that fits decides:

| # | Company | Result |
|---|---|---|
| 1 | no `company_links` stored; or a match has `include` and an `evidence_status` other than `selected` (decision 6); or its `decision` is `open`, `belongs` or `left_out` | as today |
| 2 | a match has the verdict `include`, and a chosen link is proven | as today |
| 3 | a match has the verdict `include`, and no chosen link is proven | `rating` `None`, `verdict` `exclude`, `left_out_by_link` true. `rationale` stays; without any proven link " No type of link was proven." is added to it |
| 4 | no `include`, a chosen link is proven | `rating` `Unclear`, `verdict` `include`. `activity`, `activity_id` and `source` come from the first chosen link; `rationale` is "It counts because of its type of link: Supplies parts.", with all chosen proven names joined with ", " |
| 5 | all others | as today |

Corrections apply after these rules, as today. A company with a correction that stands has `left_out_by_link` false.

*An undone correction.* Today `corrected` knows it by its value being the rating of the run, which no longer holds when the choice changes. So `correct` writes `undone` true into the entry of the `override_log` if the chosen level is `correction.before`, and `corrected` treats such an entry as no
correction. Entries without the key count as today.

`CompanyRating` gets `links`: null without `company_links`, else the proven ones with `type`, `activity` (its name) and `source` (a `RatingSource`), in the order of the table above, then of the activities; and `left_out_by_link` (bool, default false). Wherever names of links are joined, each type is named once. The export
gets a last column `links`: the names, joined with "; "; empty in a redacted row.

**Stages.** `reason` `link` with `stopped_at` `theme` for `left_out_by_link`, before rule 7 of `theme-lab-stages`. `detail`: "Supplies parts. You did not choose this type of link.", with all proven names joined with ", "; without one "No type of link was proven."

**Test seed.** A match list of `scripts/e2e_theme_lab_seed.py` may carry `company_links` like `company_reading`.

**Labelled set.** `tests/golden/link_types/cases.json` holds one case per company: `company`, `theme` (as in `ReadingCase`), `passages` and the expected `types`. The file is not part of slice 1: the author of this spec delivers it in its own pull request, with 36 linked and 22 unlinked companies of the finished run "Electrolyser makers", and a
person checks the types. The builder writes the command and tests it with a small made-up file. The new command `arp golden-set links --cases <file> --min-score 0.9` runs only this call, prints per company the expected and the found types and at the end the share of companies whose set is exactly right, and exits 1 below the score. It is not part of the pull request checks.

**Tests that change.** Any Theme Builder run with stand-ins now asks for `CompanyLinksDraft`. A holdout pull request that is merged before slice 1 adds a stand-in `CompanyLinksDraft.json` with an empty list to the older hidden tests that run one to its end; tests in this repository send
`link_types` false. The hidden test of AC-42 of `theme-company-reading` gets the new last column: its row ends with `Hedges copper,,`. With slice 2 the hidden tests of AC-31 and AC-32 of `theme-lab-run-settings` change to 36 and 24, and that of AC-50 of `theme-lab-stages` to the line in AC-45.

## Slice 2: the screens

**Companies.** Group 2 of the settings gets two rows at its top.

| Setting | Choice | Leaves out |
|---|---|---|
| Type of link, "Which links count as being in the theme" | "As the theme says", then one button per type. A type switches the first one off; several types can be on; "As the theme says" switches all types off. The last type that is on cannot be turned off | "28 in the last run", counted at once for the choice on the page: the ratings with at least one link in `links`, none of them chosen, without a `decision` and without a correction. Companies that reported revenue put in, and companies without a proven link, are not looked at here, so after "Apply filters" the stages can name a slightly different number; "Known after a run" if no rating has `links` other than null; "–" for "As the theme says" |
| Read the type of link | switch, "One more model call per company" | "–" |

The number of model calls gets companies to read × 1 with `link_types` on. With `link_types` off and types chosen, a line below that number says "The next run does not read the type of link, so new companies count as the theme says."

**Results.** The table gets the column Link after Verdict: the names, or "–". It is there if one company of the list has `links` other than null. 

*Room.* From 1024 px on, with the panel closed or open at its default width, the columns Company, Verdict, Exposure and Review and the buttons of a row are in view without scrolling the list sideways. From 861 to 1023 px that holds with the panel closed. With a wider panel the list may scroll sideways, and the buttons stay in view as today.
If there is too little room, the other columns go in this order: Link, Risks / Opp., Share of revenue, Confidence. The panel shows what they hold. If that is not enough, "Correct" and "Source" show only their icons, with their names for screen readers and as a tooltip. This also solves
what the review of slice 2 of `theme-company-reading` found: at 1024 px, and at 1280 and 1366 px beside the panel, Review could only be reached by scrolling.

 The panel of a company gets the section "How it is linked" after "Why ARP rated it so": per link its name, the quote and the file with its page, as the source is shown today. "Read, but no
link to the theme was proven." if `links` is empty. For a company under rule 4, "Choose" is the button of its row, as for each `Unclear` today.

**The stages** show the reason `link` as "Linked in a way you did not choose". The line with the settings names the choice at its end: ", links: Makes it, Supplies parts." or ", links: as the theme says."

**On a phone** the column becomes a line of the company's block, as the others.

The slice updates `.claude/skills/verify/features/README.md`.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36
- Slice 2: AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50, AC-51, AC-52, AC-53, AC-54

## Acceptance

"The four": A, B, C and D are the only companies of the chosen index of an approved theme with one activity, and a seeded, finished run rated them: A (`include`, `High`, link `makes`), B (`exclude`, link `supplies`), C (`include`, `Low`, link `uses`) and D (`exclude`, `company_links` with an
empty list). All quotes are found and all matches have the `evidence_status` `selected`; nobody has a decision, a correction or a company reading, and no filter was applied before. "Applied" means saved in the scope and applied with `POST …/companies/apply`. Every seeded match has the `evidence_status` `selected`, unless a row says otherwise. "Stand-ins" are files in `ARP_STANDINS_DIR`; `calls.jsonl` is their log.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | The four | `GET …/ratings` | the ratings are A `High`, B `None`, C `Low`, D `None` | holdout |
| AC-2 | The four | `links` `["makes"]` is applied | C has `rating` `None`, `verdict` `exclude`, `left_out_by_link` true | holdout |
| AC-3 | As AC-2 | `GET …/ratings` | A is `High` with `left_out_by_link` false | holdout |
| AC-4 | The four | `links` `["makes", "supplies"]` is applied | B has `verdict` `include`, `rating` `Unclear`, `rationale` "It counts because of its type of link: Supplies parts." | holdout |
| AC-5 | As AC-4 | `links` null is applied | the ratings of AC-1 | holdout |
| AC-6 | The four | `links` `["makes"]` is saved, not applied | the ratings are those of AC-1 | holdout |
| AC-7 | As AC-6 | `GET …/companies` | `filters_changed` is true | holdout |
| AC-8 | The four, C corrected to `Medium` | `links` `["makes"]` is applied | C has `rating` `Medium`, `left_out_by_link` false | holdout |
| AC-9 | The four, C corrected to `Medium` and then back to `Low` | `links` `["makes"]` is applied | C has `rating` `None`, `correction` null | holdout |
| AC-10 | As AC-4, B corrected to `Low` and then back to `Unclear` | `links` null is applied | B has `rating` `None`, `correction` null | holdout |
| AC-11 | A company that is flagged and undecided, with the link `develops` | `links` `["makes"]` is applied | its `decision` is `open`, `left_out_by_link` is false | holdout |
| AC-12 | As AC-11, with `uncertain` and the estimate `minor` | a person decides that it belongs | `decision` `belongs`, `verdict` `include`, `rating` `Low` | holdout |
| AC-13 | A company with `include` whose only link has a quote that was not found | `links` `["makes"]` is applied | `links` is empty, `rating` `None`, `rationale` ends with "No type of link was proven." | holdout |
| AC-14 | A company with `include` and `High` in one activity without `evidence_status`, and `exclude` with `selected` and the link `uses` in a second one | `links` `["makes"]` is applied | it is `High`, `left_out_by_link` is false | holdout |
| AC-15 | A company with `include` and the links `uses` and `makes` | `links` `["makes"]` is applied | its `rating` is as before; `links` names `makes` first, then `uses` | holdout |
| AC-16 | A run without `company_links` | `links` `["makes"]` is applied | its ratings are unchanged and `links` is null | holdout |
| AC-17 | Any theme | `links` `[]` is saved | 422 | holdout |
| AC-18 | The four, submitted | `links` `["makes"]` is saved, then `POST …/companies/apply` | 409; the ratings are unchanged | holdout |
| AC-19 | As AC-2 | `GET …/stages` | C has `stopped_at` `theme`, `reason` `link`, `detail` "Runs it. You did not choose this type of link." | holdout |
| AC-20 | As AC-2, submitted and approved | `POST …/export` with `internal` | the last column is `links`; the only row is A and ends with "Makes it" | holdout |
| AC-21 | As AC-4, B corrected to `Low` on non-public information, submitted and approved | `POST …/export` with `public` | the cell `links` of B is empty | holdout |
| AC-22 | `links` `["makes"]` and `link_types` false saved as the profile "Makers" | another theme uses "Makers" | its scope has both values | holdout |
| AC-23 | Stand-ins; the same theme and companies | one run with `link_types` true and one with false | the prompts and system texts of the three matching calls in `calls.jsonl` are the same for both | holdout |
| AC-24 | Stand-ins; a company without a search word and one with passages | a run with `link_types` true | `calls.jsonl` has one entry `CompanyLinksDraft`, for the second company | holdout |
| AC-25 | As AC-24 | a run with `link_types` false | `calls.jsonl` has no entry `CompanyLinksDraft` | holdout |
| AC-26 | Stand-ins; `CompanyLinksDraft.json` answers with an error | the run finishes | the company has the status `failed` in `GET …/run` | holdout |
| AC-27 | Stand-ins; `CompanyLinksDraft.json` names an activity the theme does not have | the run finishes | `links` of the company is empty | holdout |
| AC-28 | A finished run with `link_types` true; the scope now has false | `POST …/run` with `retry` true | `settings.link_types` in `GET …/run` is true | holdout |
| AC-29 | A stopped run with `link_types` true; the scope now has false | the run is continued | the remaining companies get `company_links` | unit |
| AC-30 | A risk theme | a run with `link_types` true | no call for links | unit |
| AC-31 | Six activities with 12 passages each, all different; only the sixth has `include` | the passages for the call are chosen | there are 60; the first is the best one of the sixth activity, and all 12 of it are among them | unit |
| AC-32 | `RunRequest` with `link_types` and `deep_check_budget` 5 | `POST /api/themes/runs` | 400 "The type of link does not work with a deep-check or field-request budget." | holdout |
| AC-33 | TW11: choices of links saved and applied, corrections, undone corrections, decisions, submits, take-backs and approvals in any order | after each step | a submitted or approved list equals the one that was submitted, and no standing decision or correction has changed | unit |
| AC-34 | TW12: as TW11, then the list is a draft | `links` null is applied | every rating is the one that the same decisions and the corrections still standing (not `undone`) give without any choice of links | unit |
| AC-35 | A run without `link_types` in its params | `GET …/run` | `settings.link_types` is false | holdout |
| AC-36 | The labelled set, checked by a person, and a real model | `arp golden-set links --cases tests/golden/link_types/cases.json --min-score 0.9` | exits 0 | golden |
| AC-37 | The four | Companies is open | "As the theme says" is on, no type is | holdout |
| AC-38 | As AC-37 | "Makes it" is clicked | "Makes it" is on, "As the theme says" is off | holdout |
| AC-39 | As AC-38 | before anything is applied | Leaves out reads "2 in the last run" | holdout |
| AC-52 | The four, C corrected to `Medium` | "Makes it" is clicked | Leaves out reads "1 in the last run" | holdout |
| AC-40 | As AC-38 | "Makes it" is clicked again | it stays on | holdout |
| AC-41 | As AC-38 | "As the theme says" is clicked | no type is on, and Leaves out reads "–" | holdout |
| AC-42 | "Makes it" is on | "Read the type of link" is switched off | "The next run does not read the type of link, so new companies count as the theme says." | holdout |
| AC-43 | "The list of 6" of `theme-lab-run-settings`, nothing rated | Companies is open | "Up to 36 model calls." | holdout |
| AC-44 | The four | Results is open | the column Link reads "Makes it" for A, "Supplies parts" for B, "–" for D | holdout |
| AC-45 | As AC-50 of `theme-lab-stages` | Results is open | the line reads "Profile “Narrow”: all regions, sectors: Industrials, all industry codes, search words must match, links: as the theme says." | holdout |
| AC-46 | A run without `company_links` | Results is open | there is no column Link | holdout |
| AC-47 | The four | the panel of B is opened | "How it is linked" with "Supplies parts" and its quote | holdout |
| AC-48 | The four | the panel of D is opened | "Read, but no link to the theme was proven." | holdout |
| AC-49 | Journey: the four; Companies was opened from Themes & Radar | "Makes it" and "Supplies parts" are clicked, "Apply filters" clicked, Results opened, B rated "Minor" with "Choose" and a reason, the page reloaded | B stands on "Minor" with "Supplies parts", and the stage Theme check names "Linked in a way you did not choose: 1" | holdout |
| AC-50 | Journey: stand-ins; an approved theme whose companies have no rating; `CompanyLinksDraft.json` names `makes` with a quote from the report | "Start run" is clicked on Companies, the run finishes, Results is opened and reloaded | the column Link reads "Makes it" | holdout |
| AC-51 | The four; A also has a company reading with the shares 52.7 to 79.3, C is corrected, a fifth company is flagged and undecided | Results is open at 1024, 1280, 1366 and 1440 px, each with the panel closed and open at its default width | Review and the button to correct are in view in every row; neither list nor page scrolls sideways | evaluator |
| AC-53 | As AC-51 | the window is narrowed from 1440 to 1024 px with the panel open | the columns that go are taken in the order Link, Risks / Opp., Share of revenue, Confidence | evaluator |
| AC-54 | As AC-51 | Results is open at 390 px | the link stands in the company's block; the page does not scroll sideways | evaluator |

Must not change: the ratings with the default (AC-1), runs from before (AC-16), what a person decided (AC-8, AC-12), a submitted list (AC-18, AC-33), and the three matching calls (AC-23).

AC-36 needs a run with the real model over 57 companies, one call each. It waits for the owner's yes and for a person who has checked the labels; until then the pull request of slice 1 lists it as owed.
