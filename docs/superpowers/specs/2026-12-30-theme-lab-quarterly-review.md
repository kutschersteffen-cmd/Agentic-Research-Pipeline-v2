# Theme Lab: the quarterly review of a list

Status: Approved 2026-12-30 (by the coordinator of the project under the owner's delegation "entscheidungskarten darfst du für mich beantworten", not by a tap; PR 1351 at e40b428)
Slug: `theme-lab-quarterly-review`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no additional model call.
Size: `L`, two slices, one PR each: 1 backend, 2 the page. Each PR says `Spec: theme-lab-quarterly-review`; the slice 1 PR adds a line `Rows:` with its ids from "Slices", the PR of slice 2 has none.
Order: after all slices of `2026-12-30-theme-lab-wide-search.md`.

## Summary

For a team that delivers the list of a theme every quarter, as an index provider does. Today a new run replaces the ratings, and nothing shows what changed since the approved list or why. After this change the analyst starts a review: ARP compares the new ratings with the last approved list, names every company that
joins, leaves or changes its level, with the cause, and the analyst accepts each change or keeps the company as before. The list with these decisions is then submitted and approved as today. Once a review is approved, runs and filters change the list only within the next review.

## Basis

The owner's words of 2026-12-29: assume we are an index provider and have to deliver an update of a thematic universe every quarter; keep all options and functions of today. Prototype, page "Quarterly review": https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX (its changes are made up). This spec counts where the two differ.

What exists: the approved list is frozen (`submitted_ratings`, and a snapshot per approval); a run reads only companies that are new or have a new filing, or all with `read_again`; a second person approves; a study brings theme, index and settings back.

## Decisions taken (defaults; any can be changed before approval)

1. **There is one approval, not two.** A review changes the draft list; the list is submitted and approved with the ratings, as today. While changes are undecided it cannot be submitted.
2. **Nobody joins, leaves or changes level without a person**, with one exception: a member that is no longer in the index leaves by itself.
3. **A member whose new report no longer shows the business stays for one review by default.** That is only the suggestion; the analyst decides, and can set the rule to leave at once or to no suggestion. ARP does not tell "sold" from "not mentioned": the reason stands beside the change, and a person reads it.
4. **ARP names every cause it can prove**, and says "Not known" where the earlier list was made before ARP stored it.
5. **A review is optional, but once a theme has an approved review, its list changes only through the next one.** Otherwise a run in between would silently undo what the team decided. Until the first review is approved everything works as today.
6. **Cancelling a review puts the approved list back.**

## Non-goals

- Weights, a cap per company, liquidity or market value: Theme Lab delivers the list, not an index.
- A calendar that starts reviews by itself, reminders, or sending the list.
- Export of a list older than the newest approved one. It can be read on the page.
- Comparing with the lists of other providers.

## Slice 1: the review

**What a run stores in addition.** Each company's result row gets `report`: `doc_id`, `title` and `published_at` (null if not known) of the newest document the matching used, by the date `without_stale_filings` uses. `CompanyRating` gets `report`, null for older runs. The key is absent if there is no document.

**What an approval stores in addition.** `ratings-approve` writes an entry to `approved` of the document below: `version`, `approved_at`, `approved_by`, `submitted_by`, `ratings` (the submitted list), `companies` (ids and `left_out_by` of the applied list) and `settings` (`RunView.settings` of the newest run and the applied `links`). For a list approved before this change `companies` and `settings` are null.

**The document.** A `JsonDocumentRepo` namespace `theme_lab_reviews`, key `taxonomy_id`, holds the list `approved`, and the list `reviews`, both oldest first:

| Field | Meaning |
|---|---|
| `review_id`, `name` | the name as typed, 1 to 60 characters, for example "Q1 2027"; unique among the open and approved reviews of the theme |
| `version` | the version of the theme it works on |
| `state` | `open`, `approved` or `cancelled` |
| `cut_off` | date or null: reports published after it are not used |
| `due` | date or null: the delivery date, only shown |
| `leave_rule` | `second` (default), `first` or `ask` |
| `base` | the approved list it compares with, copied from `approved` at the start; for a list from before this change from the workspace or its newest snapshot |
| `decisions` | per company `answer` (`accept` or `keep`), `change`, `before`, `after`, `by`, `at` |
| `changes`, `summary`, `members` | null while open; frozen from the submit on, and at a cancel |
| `started_by`, `started_at`, `approved_at` | |

**Endpoints**, below `/api/theme-builder/themes/{taxonomy_id}/{version}`; reading needs a signed-in user, all else the role analyst.

| Endpoint | Does |
|---|---|
| `GET /reviews` | all reviews of the theme, of all versions, newest first: `review_id`, `name`, `version`, `state`, `cut_off`, `due`, `started_at`, `approved_at` |
| `GET /reviews/{review_id}` | the review with `summary`, `changes` and `members`, see below |
| `POST /reviews` (201) with `name`, `cut_off`, `due`, `leave_rule` | starts one on this version. 409 "There is no approved list to compare with." if no version of the theme has one; 409 "The review "Q1 2027" is still open." if one is open; 409 "The theme is not approved yet."; 409 'A review named "Q1 2027" exists.'; 409 if a run of the theme is going, with the text of a run; 409 "The ratings of version 2 wait for approval. Finish that first." if those of any version do |
| `PUT /reviews/{review_id}` with `cut_off`, `due`, `leave_rule` | changes them while it is open and the ratings do not wait for approval, else 409 "This review can no longer be changed." |
| `POST /reviews/{review_id}/decide` with `answers`: company id to `accept`, `keep` or null | null takes a decision back. 409 as for `PUT`; 422 for a company without a change to decide |
| `POST /reviews/{review_id}/cancel` | `state` `cancelled`. If the base is of this version, its list is the approved one again: the workspace gets the base's ratings, submitter, approver and time and is `ratified`, without a new snapshot, and `sent_at` is what it was before the start. If the base is of another version, this version stays a draft. 409 as for `PUT` |

A review is reached only through its own version, else 404 "Review not found". `ThemeState` gets `reviews`: `none` (no version has an approved list), `can_start`, or `open`, and `open_review` (`review_id`, `name`, `version`) or null, and `last_approved` (`version`, `approved_at`, `count` of the members) or null. `GET /reviews/{review_id}` has `base` with these three fields only.

*Between reviews.* If the theme has an approved review and none is open, `POST …/run`, `…/companies/apply` and `…/ratings-submit` of every version answer 409 "This list is kept in reviews. Start the next review first." While a review is open, the same three answer 409 "The review "Q1 2027" works on version 2." for every other version.

The base is the newest approved list of any version of the theme. Starting a review opens approved ratings of this version again, like a run (`open_for_run`).

**The cut-off.** While a review is open, `POST …/run` passes its `cut_off` to `RunRequest`, which stores it in the params; a resumed run and `retry` use the stored value. The day itself still counts, and only the date part of `published_at` is compared. The SEC source then looks for the newest filing on or before that day, so an earlier annual report is read if a newer one came too late. For the European index the day its record was added (`date_added`) becomes `published_at`; it and uploads cannot be looked up for an earlier day, so later documents are left out. The same goes for the company reading. A document without a date counts. A company that has only later documents is
`no_documents`. In `company_list` a later filing is no `new_filing`, and a company without a rating that has only later filings has the `action` `missing`; if it has a CIK, `read`, because the SEC source can look for an earlier one. A rating that was made before the review started stays, even if its report is later. One that was made since the start from a report after the cut-off does not count: the company has its rating from before, else none, and the `action` follows from that as above. Without a cut-off, or with a later one, it counts again. `GET …/run` still shows such a company as the run left it.

**The changes** are worked out from the base and the ratings of this version as they are without the review (`ratings_now` with corrections, decisions, filters and links). Companies are matched by registry company (`_registry_ids`). Without a registry entry the id itself counts. `company_id` is the one in the draft, else in the base, and an answer is matched like the companies. A member is a company rated `High`, `Medium` or `Low`.

"In the index" means in `companies` of this version's newest applied list, whenever it was written; if the version has none, in `companies` of the base; without both, every company counts as in it. So choosing another index without applying it changes nothing. `automatic` is true only if the member is in `companies` of the base, or the base has none; a
member that came from an earlier index and is not in the base's `companies` leaves only by a decision.

| Base | Now | `change` |
|---|---|---|
| no member | not in the index | none; the company is left out of the list |
| member | not in the index | `leaves`, `automatic` as said above |
| no member | member | `joins` |
| member | rated `None`, or without a rating | `leaves` |
| member | member with another level | `level` |
| any | `decision` `open` or `rating` `Unclear` | none; it counts in `waiting` |
| all others | | none |

The first line that fits decides. Each change has `company_id`, `name`, `before` and `after` (`High`, `Medium`, `Low`, `None`, or `not_in_index`), `reason` (the `rationale`, or the reason of the correction; or: "It is not in the index." for a company that is not in it, "Your filters leave it out." with a `left_out_by`, "ARP has no result for this company in this review." for the others without a rating), `source`, `causes`, `suggestion`, `automatic` and `answer`.

`causes`, in this order; the first two stand alone, of the others all that apply:

| Cause | When |
|---|---|
| `left_index` | it is not in the index |
| `new_in_index` | the base has `companies` and the company is not among them |
| `person` | it was corrected or decided after the base was approved |
| `filters` | `left_out_by` is set now, or was in the base |
| `theme` | the review's version is not that of the base |
| `new_report` | both ratings have a `report` and their `doc_id` differ |
| `settings` | the base has `settings`, this version has a run since the base, and its settings or the applied `links` differ from them |
| `not_read` | it has no rating now, and no `left_out_by` |
| `same_report` | none of the above, and both ratings have the same `doc_id` |
| `unknown` | none of the above |

`suggestion`: for `joins` and `level` `accept`. For `leaves`: `accept` if `person` or `filters` is among the causes; null if `not_read` is; else by the `leave_rule`: `first` `accept`, `ask` null, `second` `keep`, but `accept` if the member was kept with a `leaves` in the review that made the base.
An automatic change has `answer` `accept` and cannot be decided.

A decision counts only as long as the change has the same `change`, `before` and `after`. If a run, a correction or a filter changes one of them, the change is undecided again.

**The list during a review.** `ratings_now` of the version with the open review puts the review on top of the draft, as the last step. `GET …/run`, `GET …/companies`, `to_read` and the number of new filings use the ratings without the review.


- Not in the index: the company is left out, unless its answer is `keep`; then the row of the base stands.
- `keep` for `leaves` or `level`: the row of the base stands, with the new field `kept` true.
- `keep` for `joins`: `rating` `None`, `verdict` `exclude`, `kept` true.
- `accept`, or undecided: the draft's own row.

If a row with `kept` true is corrected to the draft's own level, the answer becomes `accept` and no correction is written. With any other level the answer is taken back and the correction is written. In the stages a kept member has its level as `outcome`; a company kept out has `stopped_at` `theme`, `reason` `kept_out`, `detail` "It is not taken up in this review.", a company that is not in the index is not in them, also not in a submitted or approved list, unless it is kept.

**Submit and approve.** `ratings-submit` is a 409 "3 changes of the review are still to decide." ("1 change of the review is still to decide.") if one has no `answer`; this comes after the existing checks. The submit freezes `changes`, `summary` and `members`. Taking back or sending back sets them to null again. `ratings-approve` sets `state` to `approved` and `approved_at`. Export and "Send to project" work
from the approved list as today; for a kept company they take its identifiers from the run named in its row, also if that run belongs to another version.

**Read model.** `summary`: `before` (members of the base), `joins`, `leaves`, `levels` (each `accepted` and `open`), `after` (the members of the list as it stands now), `unchanged`, `waiting` (count), `to_read` (`new_filings`: `new_filing` true; `new_companies`: `action` `read` without a rating; `again`: all others with the `action` `read`; `all`: all in
`rows`). `members`: the companies of the list now and those that left, by name, with `status` (`stays`, `joins`, `level`, `leaves`, `kept`), `rating` and `reason`. For a submitted, approved or cancelled review these are the frozen ones, and `to_read` is null.

**Test seed.** `scripts/e2e_theme_lab_seed.py` takes an optional key `approved_before`: a file in the same form. It is written as an older finished run with its applied list, then submitted by one user and approved by another, with workspace, snapshot and the entry in `approved`. The script can also add a second run to a theme that has a review. A match list may carry `report`.

## Slice 2: the page

A sixth step "Quarterly review" (`/review`) after Results in the navigation of a theme, unless `reviews` of `ThemeState` is `none`. New components go into `frontend/src/pages/theme-builder/`, data through `typedApi` and TanStack Query under a key that starts with `theme-builder`. The prototype fixes the layout; colours and type follow `DESIGN.md`.

**Without an open review** the page shows the newest approved review read-only, with its export and "Send to project", and the button "Start next review". The button opens the form "Start a review"; without any approved review the form stands there at once. On another version than that of the open review the page shows only "The review "Q1 2027" works on version 2." with a link. The form: Name (filled with the quarter after that of the last approval), "Reports published until", "Delivery", "A member leaves" with "After two reviews without the business", "At the first review without it" and "Only when I say so", and the button "Start review". Below: "It compares with the list approved on
12 Oct 2026 (4 companies)." Reviews of before stand in a select "Review"; choosing one shows it read-only.

**With an open review:**

- Head: the name, "Compared with the list of 12 Oct 2026", the state in words, and one button: "Submit ratings", "Take back", "Send back" and "Approve ratings", with the same rules and texts as on Results. "Cancel review" stands in a menu and asks once: "Cancel this review? The approved list counts again, and your decisions here are lost."
- An amber note "3 changes need your decision before you can submit the list." with the button "Accept suggestions", which sends the suggestion of every undecided change that has one. If `waiting` is above 0: "2 companies need a rating first." with a link to Results. Only these notes are amber.
- The three settings, saved at once, and "Read again" with "Only new reports and new companies" / "All companies" (`read_again` of the scope). One line: "520 of 1,251 companies are read again: 512 with a new report, 8 without a result.", with "731 with the same report" as a third part if `again` is above 0, and the button "Go to Companies", which opens the page that starts the run. With nothing to read: "Every company has a result for this review."
- "What changes in the list": four numbers with dots: before, "+2 join", "−1 leaves", now. The two in the middle count accepted and undecided changes, not those kept as before. Up to 200 dots each; above that only the number. The dots are one image with a text.
- A switch "Changes 6" / "Delivery".
  - Changes: a `ListWindow` with the table Company (with the reason below), Change, Last list, Now, Cause, Suggestion, and the buttons "Accept" and "Keep as before", for `joins` "Accept" and "Leave out". After a decision it says "Accepted", "Kept as before" or "Left out", with "Undo". An automatic one says "Leaves by itself". A click on the company opens the panel of Results.
  - Delivery: the table Company, Status, Exposure, Reason of `members`. Until the approval a line says "Preview. You can export it after the list is approved." Then the export and "Send to project" of Results stand here too.

Words: `change` "Joins", "Leaves", "New level"; causes "Left the index", "New in the index", "A person changed it", "Your filters", "New version of the theme", "New report", "Other settings", "Not read in this review", "Read again, same report", "Not known", joined with ", "; suggestion "Accept", "Keep for now", "You decide", "Automatic". Levels as on Results.

**Results** shows during an open review a line above the list "Part of the review "Q1 2027".", with a link, and "Kept from the last list" or "Left out in this review" in the row of a company with `kept`. "Submit ratings" there is disabled while changes are undecided, with the sentence of the 409. The stages name `kept_out` "Left out in this review".

**Companies** shows "Start run" and "Apply filters" disabled while the endpoints would answer with one of the two 409 of "Between reviews", with that sentence and a link to Quarterly review. The next step that `overview.py` names for such a theme then leads to Quarterly review too.

**On a phone** the rows are blocks, and the page does not scroll sideways. The slice updates `.claude/skills/verify/features/README.md`.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-49, AC-50, AC-51, AC-52, AC-53, AC-54, AC-55, AC-56, AC-57, AC-58, AC-59, AC-60, AC-61, AC-62, AC-63, AC-64, AC-65, AC-66, AC-75, AC-76, AC-77, AC-78, AC-79, AC-84, AC-85
- Slice 2: AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-67, AC-68, AC-69, AC-70, AC-71, AC-72, AC-73, AC-74, AC-80, AC-81, AC-82, AC-83

## Acceptance

`…` is `/api/theme-builder/themes/{taxonomy_id}/{version}`. "The review" is an open review "Q1 2027" with the rule `second`, started on version 1 of a theme with one activity, whose seeded base has A `Low`, B `Low`, C `Low`, D `None` and F `Low`, all with a report. The index now has A, B, C, D and E. A finished, seeded run after the base rates, each from a new report, with an applied list of A to E:
A `None`, B `Medium`, D `Low`, E `High` (E was not in the index before); C was not read again. So the changes are A `leaves`, B `level`, D `joins`, E `joins` and F `leaves` by itself.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | The review | `GET …/reviews/{id}` | the changes are A `leaves`, B `level`, D `joins`, E `joins`, F `leaves`; C is not among them | holdout |
| AC-2 | The review | `GET …/reviews/{id}` | `causes` are `["new_report"]` for A, B and D, `["new_in_index"]` for E, `["left_index"]` for F | holdout |
| AC-3 | The review | `GET …/reviews/{id}` | `suggestion` is `keep` for A and `accept` for B, D and E | holdout |
| AC-4 | The review | `leave_rule` is set to `first` | the `suggestion` of A is `accept` | holdout |
| AC-5 | The review | `leave_rule` is set to `ask` | the `suggestion` of A is null | holdout |
| AC-6 | The review | `POST …/ratings-submit` | 409 "4 changes of the review are still to decide." | holdout |
| AC-7 | The review | A is kept, B, D and E are accepted | `GET …/ratings`: A `Low` with `kept` true, B `Medium`, C `Low`, D `Low`, E `High`; F is not there | holdout |
| AC-8 | The review | D is kept | `GET …/ratings`: D `None` with `kept` true | holdout |
| AC-9 | As AC-7 | the answer of A is set to null | `GET …/ratings`: A `None`, `kept` false | holdout |
| AC-10 | As AC-7 | A is corrected to `Medium` | the change of A is `level`, `after` `Medium`, without an `answer` | holdout |
| AC-11 | As AC-7 | the ratings are submitted and approved | the review has `state` `approved`, and `summary` has `before` 4 and `after` 5 | holdout |
| AC-12 | As AC-11 | `POST …/export` with `internal` | the rows are A, B, C, D and E | holdout |
| AC-13 | As AC-11 | `POST …/run` | 409 "This list is kept in reviews. Start the next review first." | holdout |
| AC-14 | As AC-11, then a second review; a run rates A `None` from another new report | `GET …/reviews/{id}` | the `suggestion` of A is `accept` | holdout |
| AC-15 | As AC-7, submitted, then sent back | `decide` A `accept` | 200, and `GET …/ratings` has A `None` with `kept` false | holdout |
| AC-16 | As AC-7, submitted | `PUT`, `decide` and `cancel` | 409 "This review can no longer be changed." each | holdout |
| AC-17 | The review with decisions | `POST …/reviews/{id}/cancel` | `GET …/ratings` is the approved list of the base: A, B, C and F `Low`, D `None` | holdout |
| AC-18 | The review | `POST …/reviews` with the name "Q2 2027" | 409 'The review "Q1 2027" is still open.' | holdout |
| AC-19 | A theme without an approved list | `POST …/reviews` | 409 "There is no approved list to compare with." | holdout |
| AC-20 | The review | `decide` for C, and for F | 422 each | holdout |
| AC-21 | Version 1 has the approved list; version 2 is approved | a review is started on version 2, whose run rates A `None` | A `leaves` with `causes` that contain `theme` | holdout |
| AC-22 | As AC-21, before any run on version 2 | `GET …/reviews/{id}` | A, B, C and F `leaves` with `causes` `["theme", "not_read"]` and the `suggestion` null | holdout |
| AC-23 | The review; a filter that leaves out C is applied | `GET …/reviews/{id}` | C `leaves` with `causes` `["filters"]`, `suggestion` `accept`, `reason` "Your filters leave it out." | holdout |
| AC-24 | The review; the run rates C `None` from the same report, all settings unchanged | `GET …/reviews/{id}` | C has `causes` `["same_report"]` | holdout |
| AC-25 | A base whose ratings have no `report` and no `companies`; the run rates A `None` with the same settings | `GET …/reviews/{id}` | A has `causes` `["unknown"]` | holdout |
| AC-26 | The review; E is flagged and undecided | `GET …/reviews/{id}` | E is not in `changes`; `summary.waiting` is 1 | holdout |
| AC-27 | A review with `cut_off` 2027-02-26; a company has a report of 2026-03-01 and one of 2027-03-05 | it is matched | the passages come from the first one, and `report.published_at` is "2026-03-01" | unit |
| AC-28 | As AC-27, with only the second report, no rating and no CIK | `GET …/companies` | its `action` is `missing` | holdout |
| AC-29 | A run with a `cut_off` was stopped, then the `cut_off` of the review was changed | the run is continued | it uses the stored one | unit |
| AC-30 | A viewer | `POST …/reviews`, `PUT`, `decide`, `cancel` | 403 each | holdout |
| AC-31 | As AC-7 | `GET …/stages` | A has `outcome` `Low`; F is not there | holdout |
| AC-32 | TW13: starts, runs, corrections, filters, decisions, submits, take-backs, approvals and cancels in any order | after each step | an approved review is the same as at its approval, and at most one review of the theme is `open` | unit |
| AC-33 | TW14: as TW13 | after each step | a submitted or approved list of a version with a review holds no company whose change had no `answer` at the submit, and no approved list of a theme with an approved review comes about without an open review | unit |
| AC-34 | A theme without a review | ratings, submit, approve and export as before | every answer is as without this change; `kept` is false | holdout |
| AC-35 | A theme with an approved list that never had a review | "Quarterly review" is open | the form "Start a review" is there | holdout |
| AC-36 | A theme that never had an approved list | the navigation is read | there is no "Quarterly review" | holdout |
| AC-37 | The review | the page is open | "4 changes need your decision before you can submit the list." | holdout |
| AC-38 | The review | the page is open | the row of A reads "Leaves", "Minor", "None", "New report", "Keep for now" | holdout |
| AC-39 | The review | "Accept suggestions" is clicked | A reads "Kept as before", B, D and E "Accepted"; the note is gone | holdout |
| AC-40 | As AC-39 | "Undo" of A is clicked | "1 change needs your decision before you can submit the list." | holdout |
| AC-41 | The review with the rule "Only when I say so" | "Accept suggestions" is clicked | A is still undecided | holdout |
| AC-42 | As AC-39 | "Delivery" is chosen | A "Stays, kept", B "Stays, new level", C "Stays", D and E "Joins", F "Leaves" | holdout |
| AC-43 | As AC-39 | Results is open | the row of A reads "Kept from the last list" | holdout |
| AC-44 | The review | Results is open | "Submit ratings" is disabled | holdout |
| AC-45 | Journey: a theme with an approved list; the page is opened from Themes & Radar | a review is started, the run of The review is seeded, the page reloaded, "Accept suggestions" and "Submit ratings" clicked, the ratings approved by a second person, the page reloaded | "Q1 2027" reads "Approved", and "Start next review" is there | holdout |
| AC-46 | An approved review | it is chosen in "Review" | its changes are there without any button "Accept" | holdout |
| AC-47 | The review | the page is open at 390 px | the rows are blocks; the page does not scroll sideways | evaluator |
| AC-48 | The review, in dark and light | the page is open at 1024 and 1440 px | amber is only on the note; "Accept" and "Keep as before" are in view in every row without scrolling sideways | evaluator |
| AC-49 | The review | another index is saved, not applied | `GET …/reviews/{id}` has the same changes | holdout |
| AC-50 | As AC-11, then a second review, before any run | `GET …/reviews/{id}` and `GET …/ratings` | F is in neither | holdout |
| AC-51 | An approved list; then a run that adds G to the list, then a review is started | `GET …/reviews/{id}` | G `joins` with the cause `new_in_index` | holdout |
| AC-52 | The SEC lists a 10-K of 2026-03-01 and one of 2027-03-05 for a company | a run with the `cut_off` 2027-02-26 reads it through the registry | `report.published_at` starts with "2026-03-01" | unit |
| AC-53 | As AC-7 | `GET …/companies` | A has the `action` `has_result` | holdout |
| AC-54 | As AC-7 | `GET …/run` | the row of A has the status `done` | holdout |
| AC-55 | As AC-7 | A is corrected to `None` | A is `None` with `kept` false and `correction` null | holdout |
| AC-56 | "Q1 2027" was cancelled | `POST …/reviews` with "Q1 2027" | 201 | holdout |
| AC-57 | As AC-17 | `POST …/export` with `internal` | the rows are A, B, C and F | holdout |
| AC-58 | The review, and an approved version 2 of the theme | `GET` of the review through version 2 | 404 "Review not found" | holdout |
| AC-59 | As AC-58 | `POST …/run` of version 2 | 409 "The review "Q1 2027" works on version 1." | holdout |
| AC-60 | As AC-22, D rated `High` by a run of version 2 over D alone; A kept, all others accepted, approved | `POST …/export` with `internal` | the rows are A and D | holdout |
| AC-61 | The base names a company by its ISIN, the draft by its ticker, both the same registry company, and it was kept | the changes are worked out | one change, with the id of the draft and the `answer` `keep` | unit |
| AC-62 | The review; B, without a CIK, was read from a report of 2027-03-05 | `cut_off` is set to 2027-02-26 | B is `Low` in `GET …/ratings`, and there is no change for B | holdout |
| AC-63 | As AC-11 | `GET …/stages` | F is not there | holdout |
| AC-64 | As AC-8 | `GET …/stages` | D has `stopped_at` `theme`, `reason` `kept_out`, `detail` "It is not taken up in this review." | holdout |
| AC-65 | The review | `GET …/reviews/{id}` | `summary`: `before` 4, `joins` 0 accepted and 2 open, `leaves` 1 accepted and 1 open, `levels` 0 accepted and 1 open, `unchanged` 1 | holdout |
| AC-66 | A list approved before this change | a review is started | 201, and its `base` has `companies` and `settings` null | unit |
| AC-67 | As AC-39 | the page is read | the four numbers are "4", "+2 join", "−1 leaves", "5" | holdout |
| AC-68 | Journey: the review | "Leave out" of D is clicked, the page reloaded | D reads "Left out" | holdout |
| AC-69 | Journey: the review | "Cancel review" is clicked and confirmed, the page reloaded, Results opened | the form "Start a review" was there; Results shows the approved list with A "Minor" | holdout |
| AC-70 | As AC-39 | "Delivery" is chosen | "Preview. You can export it after the list is approved." | holdout |
| AC-71 | As AC-11 | "Delivery" is chosen | the export is there | holdout |
| AC-72 | The list was approved on 12 October 2026, today is 30 December 2026 | the form is open | the name reads "Q1 2027" | unit |
| AC-73 | The review | Results is open | "Part of the review "Q1 2027"." with a link to the page | holdout |
| AC-74 | The review; one company has a new filing, one no result | the page is open | "2 of 5 companies are read again: 1 with a new report, 1 without a result." and "Go to Companies" | holdout |
| AC-75 | A member of the base that is not in the base's `companies` and not in the newest applied list | `GET …/reviews/{id}` | it `leaves` with `automatic` false and no `answer` | holdout |
| AC-76 | The ratings of version 2 wait for approval | `POST …/reviews` on version 1 | 409 "The ratings of version 2 wait for approval. Finish that first." | holdout |
| AC-77 | As AC-28, with a CIK | `GET …/companies` | its `action` is `read` | holdout |
| AC-78 | A European filing whose record was added on 2027-03-05; `cut_off` 2027-02-26 | the company is matched | `evidence_status` is `no_documents` | unit |
| AC-79 | An approved list that was sent to the project | a review is started and cancelled | `sent_at` is as before | holdout |
| AC-80 | The review | the page is open | the four numbers are "4", "+2 join", "−2 leave", "4" | holdout |
| AC-81 | As AC-11 | Companies is open | "Start run" is disabled, with "This list is kept in reviews. Start the next review first." | holdout |
| AC-82 | As AC-11, and one company has a new filing | the overview of Theme Lab is open | the next step of the theme leads to Quarterly review | unit |
| AC-83 | A list with 4 members approved on 12 October 2026, no review | "Quarterly review" is open | "It compares with the list approved on 12 Oct 2026 (4 companies)." | holdout |
| AC-84 | As AC-75, the member was `Low` | it is kept | `GET …/ratings` has it `Low` with `kept` true, and `GET …/stages` has it with the `outcome` of `Low` | holdout |
| AC-85 | As AC-62 | `GET …/run` | the row of B has the status `done` | holdout |

Must not change: a theme without a review (AC-34), an approved list (AC-17, AC-32), and the rule that a second person approves (AC-45).
