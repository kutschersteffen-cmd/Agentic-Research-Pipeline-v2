# Six findings of the screen review: no data is not zero, nothing is lost, every wait ends

Status: Approved by the owner on 2026-12-31
Slug: `six-severe-ux-findings`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call. Slice 2 changes what the client ledger says.
Size: `L`, six slices, one PR each. Slice 4 comes after slice 3, the others in any order. Each PR says `Spec: six-severe-ux-findings` and has a line `Rows:` with its ids from "Slices".

## Summary

For everybody who works in ARP. The review of all screens on 2026-12-31 found six severe faults. After this change a missing value no longer looks like a checked zero, the client ledger and the page VOICE influence say the same about a goal, a form asks before typed text is lost, a page or a save that gets no answer says so, a decision in Review can be taken back, and Research & Ballot shows what ARP has already read instead of "Not found".

## Basis

The owner saw today beside new as a prototype and chose "Ja, so bauen" on 2026-12-31. The prototype fixes the look and the wording. Where the two differ, this spec counts; the differences are the decisions 3, 6 and 7.

## Decisions taken (defaults; any can be changed before approval)

1. **The VOICE rule decides, also over a stored assessment.** A level that somebody recorded for a goal that is still open does not go into the ledger. For a closed goal the ledger has the level of the rule, not the stored one. An assessment that waits for a second person is held back as today.
2. **Both audiences of the ledger follow this.** Stored assessments stay in the database; nothing is deleted.
3. **A page that gets no answer also names what is missing**: "The ledger could not be loaded: ARP did not answer." The prototype had only "ARP did not answer. Nothing was changed.", which does not help when several parts of a page fail.
4. **30 seconds** for a read and for a save. A save is never broken off: its answer still counts when it comes later.
5. **"Combined" is shown, but no voting rule uses it.** A recommendation changes only through a checked fact, as today.
6. **"—" as in the other cells** of Plan Assessments, where the prototype had "–".
7. **Undo is for approve, override and reject**, not only for approve.

## Non-goals

- The nine medium and ten small findings of the review.
- A time limit for writes other than the forms of slice 4: runs, model calls, uploads, chats and plans.
- Undo for decisions in "Needs you" that are not values of an Argus run. They have their own controls.
- Restoring a text after the person chose Discard.
- Reading "Separate" from a sentence. Only "Combined" is derived.

## Slice 1: no data is not zero

**Portfolio Analytics.** A *company* here is a position whose `key` is not `cash`. A fact is missing when it is null. Each change below stands only while a company lacks the fact it is about: the note and the second lines while one has no ESG score, a key figure, a criterion or a rule while one lacks the fact it uses. Where no company lacks it, the text is as today.

- Under the key figures, on every view: "ESG data for <n> of <m> companies, <share> of the value. The other <m − n> are not checked." `<share>` is the market value of the n companies divided by that of the m, in the format of the key figure Emissions coverage. With n = 0: "No ESG data for this portfolio. Its <m> companies are not checked." It is a grey note, not amber. When two portfolios are compared, each that has a gap gets its own note, with its name in front ("<name>: ESG data for …").
- The key figures ESG score, WACI and Financed emissions add ", <k> companies" to their small text, k being the companies that have that fact ("1 company" for one). With k = 0 the figure is a dash without small text, as today. In a comparison the key figures keep the small text of today.
- The widget group ESG criterion: a criterion's text is "<hit> of <k>" instead of a percentage, k being the companies with an ESG score that have the fact of this criterion; with k = 0 it is "—" and there is no bar. The length of the bar stays the share by value among those k. The second line reads "Share of the <n> companies with ESG data, by market value". In its table and its file the column Weight stays a number, and it is empty for k = 0. In a comparison, when either portfolio has a gap in a criterion, both sides read "<hit> of <k>", Difference is "—", and the second line is "Share of the companies with ESG data, by market value".
- The widget group ESG score, and widgets of companies that show the ESG score, add ", <n> companies" to their second line. The group Transition grade adds ", <x> without a grade" when x > 0.
- Exclusions: a company is *not checked* when no rule that is on takes it out and at least one rule that is on needs a fact it does not have. Rules by sector or country never count here. With at least one of them the headline is "<out> companies out, <x> not checked", followed by the line "A company without data stays in the portfolio." Without one the headline is as today. Below a rule whose fact is missing for some companies stands "<hit> of <k> checked companies". Which companies a rule takes out does not change.

**Plan Assessments.**

- `abatement_on_l_or_m_tech_pct` is null when no lever has a `promised_abatement_share`. The cell Hard-tech abatement shows "—" for null, with the tip "The plan states no share per lever", or "No levers" when there are none. The company page shows "—". A share that is given as 0 still gives 0%.
- `redlines` gets two numbers: `rules`, the red lines of the company's sector pathway, and `checked`, those of them that are not `NO_DATA`. `breached` is the number an analyst entered; without one it is the number of rules that are `BREACHED`. Today those are not counted.
- The cell Red lines shows the first that fits: "<n> crossed"; "<n> flags"; "none crossed" when an analyst entered a number or `checked` > 0; "no rule" when `rules` is 0; "not checked". The tips of the last three: "Checked, not crossed" (or "<checked> of <rules> checked, none crossed"), "No red line applies to this sector", "The report was not read for this red line yet".
- The tile: "red lines crossed, <a> of <b> companies checked" while a < b, else as today. Its number stays `tiles.redline_breaches`, which follows the new `breached`; a and b are counted on the page from `companies[]`, without a new field. b are the companies with a rule or an entered number, a those of them with an entered number or `checked` > 0. The tile of the company page shows "—" instead of 0 when its cell reads "no rule" or "not checked".

**Review of a run that does not exist.** `GET /api/review/items?run_id=<unknown>` answers 404 with the detail "Run not found". The page shows, in place of counts, chips and table, "This run does not exist. It may have been deleted." and the button "Open Run history", which leads to `#/argus/runs`. A run without open values is as today.

## Slice 2: the ledger follows the VOICE rule

`complete_from_rule` in `reporting/layer_a.py` handles every row that is not held (`is_held`), not only rows without a stored assessment. Its callers stay: the ledger with its CSV and PDF, the drafts made from then on, `StewardshipSource.voice_ledger`.

| Goal | Stored assessment | Row |
|---|---|---|
| any | held | as today |
| closed, the rule gives a level | any other or none | the cells of the rule, as decision 18 of `voice-influence` defines them |
| closed, no level by the rule | any other or none | `IN PROGRESS - UNSCORED` |
| open | one that is not held | `IN PROGRESS - GOAL OPEN` |
| open | none | `IN PROGRESS - UNSCORED`, as today |

A row that becomes `IN PROGRESS - …` has `reportable_influence_level` null, `derived_voice_category` "Pending Assessment", `validation_status` "Unscored", `role_cap_check_pass` as the view gives it for a row without an assessment, and `voice_derivation_formula` null. `influence_rationale` is "The goal is still open. Its level goes into the file once it is closed." for an open goal, else null. All other columns stay and no column is added: `assessed_by`, `validator_name`, `triad_*`, `validation_required_l3_plus` and, for internal audit, `proposed_influence_level` keep their stored values. In `StewardshipSource.voice_ledger`, `latest_assessment` for the external audience is masked for every row that is not `REPORTABLE`, as it is for held rows today, and null for a row whose level comes from the rule.

On the screen `IN PROGRESS - GOAL OPEN` reads "Goal is still open" with the mark of "No level yet". The count after "columns in the file" is "<n> held back", n being the rows that do not read "Can be reported"; it is left out for 0. `masked_l3_count` in the API does not change. Under the toolbar stands: "A level goes into the file once its goal is closed, as on VOICE influence."

## Slice 3: a form asks before typed text is lost

The question is the one the app has: `useLeaveQuestion`, "Discard your changes?", "What you typed here is lost.", "Keep editing", "Discard".

| Form | Unsaved when |
|---|---|
| Log contact | the notes, or a field filled in after "Read notes" or "Fill in by hand", or the texts of a shareholder meeting, differ from how they opened, and nothing was stored |
| New engagement, New letters, Letter to a company, Add and Edit expectation, Edit theme, and every other form drawn by `DeskForm` | a typed field differs from how the form opened |
| Settings, Wording | the list differs from the active version, or New phrase holds text |
| Argus, New project | the name holds text |
| Transition Barriers, the forms for a cell and for a pathway | a field differs from how the form opened |
| Research Desk | the question box holds text |

Only text and number fields count as typed. Selects, choices, ticks and dates do not, except in the two forms of Transition Barriers, where every field counts.

Going to another address of the app asks, also when only its query differs and the form would be reset (Log contact in the menu while Log contact is open for a company); `App.tsx` decides this. "Choose another" in New engagement, and another company or kind in Log contact, ask too when a typed field would be lost. So do Back and a reload; for a reload it is the browser's own question. "Keep editing" and Escape leave address and text as they were. "Discard" goes to the chosen address. The form's own Cancel and a successful save do not ask. Text that is put in by the app (the draft of a letter) counts only once the person changes it. Asking a question in the Research Desk empties the box, so nothing asks afterwards.

## Slice 4: every wait ends

**Reading.** One place shared by `client.ts` and `typedClient.ts` ends a GET whose answer has not begun after 30 seconds, and throws an error with the message "ARP did not answer". A page shows it as it shows any failed read, with "Try again"; "Try again" waits up to 30 seconds again. If a page has data and reads it again in the background, the data stays. No limit: files (`fetchFile`), event streams, writes.

**Saving.** For all forms of slice 3 drawn by `DeskForm`, Log contact, New project and the two forms of Transition Barriers: when 30 seconds pass after the press that sent the form (not after `pending`, which some forms also set while a choice is missing) without an answer, above the buttons stands "No answer yet. It may have been saved. Your text is still here. See the list before you save again." It is announced (`role="alert"`), "See the list" is a link that opens in a new tab, and the button can be pressed again. A button "Save" then reads "Save again", any other keeps its text. If the answer comes after all, the form goes on as after any save, or shows the error. A second press sends the form again and starts the 30 seconds anew. The first successful answer to any press completes the form; an error shows only when no press still waits.

"See the list" leads to: Log contact and the forms of one engagement, that engagement or else Engagements; New engagement, Engagements; New letters, Letters; Letter to a company, its engagement; expectations, Guidelines; themes, Themes; meetings, Outlook & Tracker; New project, the list of projects; Transition Barriers, Transition Barriers. A form of `DeskForm` not named here leads to the page its Cancel goes to.

## Slice 5: Undo in Review

`POST /api/review/runs/{run_id}/items/{item_key}/decision` answers with one more field, `decided_at`, the stored time of the decision. Undo calls `POST /api/inbox/reopen` with the task `values:<run_id>`, the key and this time; no new endpoint.

On `#/argus/review`, `#/argus/review/<run>`, `#/review` and Review in a project, after a decision on a value of an Argus run, a line stands above the table: "Approved <n> values." for several, for one "Approved: <company>, <field>.", "Corrected: …" or "Rejected: …". Where a value still needs somebody, today's ending stays: "Approved 3 values, a second person confirms." or ", the reviewers disagree." Beside it is the button "Undo". This replaces "You approved it: …" beside the search. Every decision on these screens writes to this line, but only one on a value of an Argus run has "Undo"; its room is kept free from the start, so the table does not move when it appears.

- Undo takes back everything of that last action, one after the other. The values are in the table again at their place and not ticked, the first of them is open in the panel, the counts are as before, and the line reads "<n> values are open again." ("1 value is open again.").
- If some cannot be taken back, those stay decided and the line reads "<k> of <n> could not be taken back: <reasons>", each different reason of the server once. "Undo" stays only for those that got no answer; one the server refused has none.
- The next decision replaces the line. Leaving the page ends it; after that the Inbox, Done, takes a decision back, as today.
- When the last open value of a project is decided, the line with "Undo" stands above the page that says the review is done.
- While Undo runs, "Undo", "Approve", "Override" and "Reject" cannot be pressed.

## Slice 6: what is already read is not "Not found"

`key_figures` in `GET /api/stewardship/voting/meetings/{id}/profile` changes:

- `chair_ceo_combined` is the stored fact. Without one it is true when a grounded fact `roles` with `board_chair` has a quote that says so, ignoring capitals: it has "combined" and names both the chair and "CEO" or "Chief Executive Officer", or it has "Chair", "Chairman", "Chairwoman" or "Chairperson", optionally "of the Board", optionally "," and "President", then "and" or "&" and "CEO" or "Chief Executive Officer". A quote with one of these whole words does not count: not, separate, separated, separately, different, two, former, formerly, previously, until. Nor does a chair with "Vice" or "Lead" directly before it. Else it stays null.
- New `chair_ceo_fact_id`: the id of the fact with the quote when the value was derived, else null.
- New `ceo_pay_argus`: null, or `{run_id, item_key, value}` of the CEO's total pay as Argus read it. `value` is null while the fact is `pending_review` and the amount in USD once it is approved. It is set when `ceo_pay` is null and `company_facts` of the meeting's company has a current `fp_exec_total_pay` in USD, not rejected, for a person whose current `fp_exec_role` for the same period is "ceo", with a `period_end` in the 15 months before the meeting. The newest period counts. With two CEOs for that period it is null.

On the page of a meeting:

- Chair and CEO reads "Combined", and below it, when derived, "Proxy statement, p. <page>". It opens the document at the quote, as "Open in the filing" does.
- CEO pay reads "In review" when `ceo_pay_argus` is set without a value, as a link to `#/argus/review/<run_id>/<item_key>`, with "Read, not checked yet" below. The amount is not shown. With a value it shows the amount, as a stored one is shown, with "Checked in Argus" as the same link. Where the meeting has a pay series, the chart shows its years as today, and the line that says "Not found for <year>" gives way to this text. The column CEO pay of the overview does not change.
- "Not found" stays for what ARP has not read. The research memo and the summary say "combined" for the derived value; for CEO pay in review the memo says "in review". No rule reads either.

Recommendations and the facts a rule reads do not change.

## Slices

| Slice | What | Rows |
|---|---|---|
| 1 | No data is not zero | AC-1 to AC-17, AC-61 to AC-64 |
| 2 | Ledger | AC-18 to AC-25 |
| 3 | Question before text is lost | AC-26 to AC-34, AC-65 to AC-67 |
| 4 | Every wait ends | AC-35 to AC-42, AC-68, AC-69 |
| 5 | Undo in Review | AC-43 to AC-51, AC-70 |
| 6 | Research & Ballot | AC-52 to AC-60, AC-71 to AC-73 |

`DESIGN.md` gets one line per rule that holds for every screen: "—" and the number of companies behind a figure (1), the question before text is lost for every form (3), the texts for no answer (4). Slices 1, 5 and 6 commit the regenerated API contract.

## Acceptance

Superseded: `voice-influence` AC-51 and AC-52, and in its decision 18 the limit to rows without a stored assessment; in `stewardiq-reporting-design` AC-2, AC-3 and AC-37, as far as they expect the level of a stored assessment that is not held. AC-4, AC-10, AC-11 and AC-17 there stay. The views in the database do not change, so AC-33 to AC-39 of `stewardiq-voice-schema-design` stay.

"P" is a portfolio with companies A (EUR 60), B (EUR 30) and C (EUR 10). Only A has facts: ESG score 6.2, oil and gas 10 %, no controversial weapons, coal null.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | P | the view ESG is open | the note reads "ESG data for 1 of 3 companies, 60.0% of the value. The other 2 are not checked." | unit |
| AC-2 | P | Exposure to ESG criteria is shown | Oil and gas "1 of 1", Controversial weapons "0 of 1", Coal "—" without a bar | unit |
| AC-3 | P plus a cash position of EUR 20 | the note is read | the numbers of AC-1 | unit |
| AC-4 | P, the rule "Oil and gas revenue above 5%" is off, "Controversial weapons" is on | Exclusions is open | "0 companies out, 2 not checked"; the rule reads "0 of 1 checked companies" | unit |
| AC-5 | P, only a rule by sector is on | Exclusions is open | the headline is as today, without "not checked" | unit |
| AC-6 | A portfolio whose companies all have every fact | ESG and Exclusions are open | no note; criteria in percent; the headline as today | unit |
| AC-7 | The demo pack, portfolio "Companies in no index (equal weight)" | ESG, then Exclusions, are opened | the note names 13 of 3,369 companies; no criterion reads "0.00%"; the headline is "0 companies out, 3,356 not checked" | holdout |
| AC-8 | P compared with a portfolio without a gap | the page is open | one note, "<name of P>: ESG data for 1 of 3 companies, …" | unit |
| AC-9 | A company with levers, none with a share | `GET` `…/{project_id}/analysis` of Transition Intel | `companies[].abatement_on_l_or_m_tech_pct` is null | holdout |
| AC-10 | A company with one lever, share 0 | the same | 0.0 | unit |
| AC-11 | A company whose sector has two red lines: one indicator true, one missing; no number entered | the same | `companies[].redlines` has `breached` 1, `rules` 2, `checked` 1; `tiles.redline_breaches` is 1 | holdout |
| AC-12 | A company whose sector has red lines, all indicators missing | Plan Assessments is open | the cell reads "not checked" | unit |
| AC-13 | A company whose sector has no red line | Plan Assessments is open | the cell reads "no rule" | unit |
| AC-14 | An analyst entered `redlines_breached` 0 | Plan Assessments is open | the cell reads "none crossed" | unit |
| AC-15 | The demo pack | Plan Assessments is open | "red lines crossed, 5 of 7 companies checked"; Hard-tech abatement "—" for all ten companies; Duke and NextEra "not checked" | holdout |
| AC-16 | No run `extraction_unknown` | `GET /api/review/items?run_id=extraction_unknown` | 404, "Run not found" | holdout |
| AC-17 | As AC-16 | `#/argus/review/extraction_unknown` is opened, then the button is pressed | "This run does not exist. It may have been deleted.", no count and no table; then the run history | holdout |
| AC-18 | A closed goal, level 3 by the rule, stored assessment 2 that is not held | `GET /api/stewardship/reporting/layer-a` | level 3, `REPORTABLE`, the rationale starts with "Worked out by the VOICE rule" | holdout |
| AC-19 | An open goal with a stored, approved assessment 4 | the same | `IN PROGRESS - GOAL OPEN`, level null, `derived_voice_category` "Pending Assessment", the rationale "The goal is still open. Its level goes into the file once it is closed." | holdout |
| AC-20 | As AC-19 | the audience is `internal_audit` | the same values | holdout |
| AC-21 | A closed goal without a level by the rule, stored assessment 3 that is not held | `GET …/layer-a` | `IN PROGRESS - UNSCORED`, level null | holdout |
| AC-22 | An open goal whose assessment waits for a second person | the same | `HELD - PENDING VALIDATION` and "Held pending four-eyes validation", as before | holdout |
| AC-23 | Goals as in AC-18 and AC-19 | `layer-a.csv`, and the VOICE ledger of the semantic API | the same gate and level as `layer-a`; in the semantic API, external, no `latest_assessment` carries a level for the goal of AC-19 | holdout |
| AC-24 | The demo pack | `#/stewardiq/reports/ledger`, For clients; then VOICE influence | both goals of BASF "Held back", "Not assessed", "Goal is still open"; "4 held back"; on VOICE influence both read "No level yet" | holdout |
| AC-25 | Any of these goals | the ledger was read | the rows of `stw_evidence_assessments` are unchanged | unit |
| AC-26 | Log contact, text in Notes | Companies in the menu is clicked, then "Keep editing" | the question is shown; then the address is still Log contact and the text is there | holdout |
| AC-27 | As AC-26 | Companies, then "Discard", then Log contact | Companies opens; then Notes is empty | holdout |
| AC-28 | Log contact, nothing typed, a kind chosen | Companies is clicked | Companies opens without a question | unit |
| AC-29 | Each other form of the table in slice 3, one field typed | another address of the app is opened | the question is shown | unit |
| AC-30 | New engagement with a goal | "Start" is pressed and the server answers | the engagement opens without a question | unit |
| AC-31 | Add expectation with text | "Cancel" is pressed | Guidelines opens without a question | unit |
| AC-32 | Letter to a company, the text put in by ARP is unchanged | another address is opened | no question | unit |
| AC-33 | Research Desk, a question typed, then asked | another address is opened | no question | unit |
| AC-34 | The question is open | Escape | it closes, the text is there, and the focus is back in the page | evaluator |
| AC-35 | A GET that gets no answer, time in the test's hands | 29 s, then 30 s pass | still waiting; then the error "ARP did not answer" | unit |
| AC-36 | As AC-35 with the answer begun after 29 s and its body ending after 40 s | 40 s pass | the body is returned, no error | unit |
| AC-37 | A file, an event stream and a POST without an answer | 60 s pass | none of them is ended | unit |
| AC-38 | The app, reads of Portfolio Analytics, Plan Assessments and Engagement ledger held back | each page is opened and 35 s pass; then the reads are let through and "Try again" is pressed | each names what is missing and "ARP did not answer" with "Try again", none still says "Loading…"; then the page is there | holdout |
| AC-39 | A page with data, its read in the background gets no answer | 30 s pass | the data is still shown | unit |
| AC-40 | Add expectation filled in, the save gets no answer | "Save" is pressed and 30 s pass | the text of slice 4 with the link to Guidelines, the button "Save again" can be pressed, the fields hold their text | holdout |
| AC-41 | As AC-40 | the first answer comes after 35 s | Guidelines opens as after any save | unit |
| AC-42 | As AC-40 | "Save again" is pressed and answered | exactly two requests were sent, and Guidelines opens | unit |
| AC-43 | An open value | `POST …/decision` with approve | `decided_at` equals the time `GET /api/inbox/done` gives for it | holdout |
| AC-44 | A run with 5 open values | the first is approved, then "Undo" is pressed, then the page is reloaded | "Approved: <company>, <field>" and "4 values need a decision"; then "1 value is open again." and 5; after the reload 5 | holdout |
| AC-45 | The same run | three are ticked, "Approve 3 selected", then "Undo" | "Approved 3 values."; then "3 values are open again.", all three in their place and not ticked | holdout |
| AC-46 | One value approved, then another rejected | "Undo" is pressed | only the rejected one is open again | unit |
| AC-47 | Three approved, for one the server refuses to reopen | "Undo" is pressed | "1 of 3 could not be taken back: <reason>" without "Undo"; two are open again | unit |
| AC-48 | A value approved that needs a second person | the line is read; then "Undo" is pressed | it ends with ", a second person confirms."; then the value is open again and counts as needing a decision | unit |
| AC-49 | A project with one open value | it is approved | the line with "Undo" stands above the page that says the review is done | unit |
| AC-50 | Review at 1440 and 390 px | a value is approved | the first row of the table is at the same height before and after; the line covers nothing | evaluator |
| AC-51 | "Needs you" with an item that is no value of an Argus run | it is approved | the line reads "Approved: …" without "Undo" | unit |
| AC-52 | A meeting with a grounded `roles` fact of a `board_chair`, quote "Mr. Topalian currently serves in the combined positions of Chair of the Board and CEO", no `chair_ceo_combined` | `GET …/profile` | `chair_ceo_combined` true, `chair_ceo_fact_id` the id of that fact | holdout |
| AC-53 | As AC-52 with the quote "Mr. Kinder has served as Executive Chairman of the Board since June 2015" | the same | null, null | holdout |
| AC-54 | As AC-52 with "The roles of Chair and CEO are separate"; "She was Chair and CEO until 2024"; "The roles of Chair and CEO are held by different people"; "Vice Chairman and CEO"; "Chairman, President and Chief Executive Officer" | the same | null, null, null, null, true | unit |
| AC-55 | As AC-52, and a stored `chair_ceo_combined` false | the same | false, null | unit |
| AC-56 | As AC-52 | the recommendations are worked out | the same as without this change | holdout |
| AC-57 | No `ceo_pay`; total pay of the CEO for 2025-12-31 waits for review; the meeting is on 2026-05-14 | `GET …/profile` | `ceo_pay` null, `ceo_pay_argus` with run and key of that item, `value` null | holdout |
| AC-58 | As AC-57, but the period is 2024-12-31 (more than 15 months before); two CEOs in 2025; the fact is rejected | the same | `ceo_pay_argus` null in each case | unit |
| AC-59 | A meeting as in AC-52 (the quote on page 17) and AC-57, without a pay series and without a pay ratio | Research & Ballot; then "Proxy statement, p. 17"; back; then "In review" | CEO pay "In review", Chair and CEO "Combined", CEO pay to median employee "Not found"; then the document at page 17; then this value in Argus Review | holdout |
| AC-60 | All changed pages at 1440 and 390 px, dark and light | looked at | nothing overlaps or is cut off, no sideways scrolling; no new amber | evaluator |
| AC-61 | P | the key figures, the widget ESG score and Transition grade (grades for A only) are shown | "of 10, 1 company"; the second lines end with ", 1 company" and ", 2 without a grade" | unit |
| AC-62 | P | the table of ESG criterion is saved as a file | Weight is a number for Oil and gas and empty for Coal | unit |
| AC-63 | Every company has an ESG score, none has a fact for coal | ESG is open | no note; Coal reads "—", the other criteria are percentages | unit |
| AC-64 | P compared with a portfolio without a gap | the widget ESG criterion is shown | both sides "<hit> of <k>", Difference "—" | unit |
| AC-65 | As AC-26 | Back is pressed, then "Keep editing"; then the page is reloaded | the question, then the same address and text; then the browser's own question | holdout |
| AC-66 | Log contact opened for a company, text in Notes | "Log contact" in the menu is clicked | the question is shown | unit |
| AC-67 | New engagement with a typed goal; Log contact with a field typed after "Fill in by hand" | "Choose another"; another kind | the question is shown in both | unit |
| AC-68 | Log contact, New project and a form of Transition Barriers, the save gets no answer | 30 s pass | each shows the text of slice 4 with its own link, and its fields hold their text | unit |
| AC-69 | As AC-40 | "Save again" at 31 s; the first press is answered at 35 s, the second never | Guidelines opens | unit |
| AC-70 | A value overridden | "Undo" is pressed and its answer held back | "Undo", "Approve", "Override" and "Reject" cannot be pressed until it comes; then the value is open with its first value | unit |
| AC-71 | AC-52 and AC-57 | the summary and the memo are made | both say the roles are combined; the memo says CEO pay is in review and names no amount | unit |
| AC-72 | As AC-57, but the fact is approved with 14,945,471 USD | `GET …/profile`; then Research & Ballot | `ceo_pay` null, `ceo_pay_argus.value` 14945471; then the amount with "Checked in Argus" | holdout |
| AC-73 | As AC-57 and AC-72 | the recommendations are worked out | the same as without the facts from Argus | unit |

Must not change: portfolios with full data (AC-6), which companies a rule takes out (AC-5), a given share of 0 (AC-10), assessments that are held (AC-22), stored assessments (AC-25), forms without typed text (AC-28), writes, files and streams (AC-37), decisions outside Argus values (AC-51), voting recommendations (AC-56, AC-73).
