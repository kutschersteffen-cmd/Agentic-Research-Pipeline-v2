# Company Stewardship page: goals, contacts and votes of one company

Status: Approved. The owner approved the prototype and the build on 23 Dec 2026, 09:05 UTC ("Ja, so bauen"). The acceptance table was checked with
the spec-critic (25 findings, all worked in) and released by the building thread under the owner's standing rule for specs; the owner has not read it.
Slug: `company-stewardship-page`
Risk: every slice is `risk:normal`. No Alembic revision, no change to stored rows, no new dependency, no model call.
Size: `M`, three slices, one PR each. Each PR says `Spec: company-stewardship-page` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/9EstfP7wYVQrPw1amx3X3K, group "Companies in ARP: Stewardship", source
`/mnt/project-files/engagement-tool-prototype/` (`stew.js`, `prof.js`). It fixes look, order and wording; this spec wins where they differ.
All its companies, people and texts are invented and must not appear in the app or the demo pack.

## Summary

The `Stewardship` tab of a company (`#/companies/<ref>/stewardship`) shows engagements as folded rows with little detail. This spec
rebuilds it for the stewardship team: the programmes the company is selected for, every active objective with its target date and five
steps, all contacts since 2024 on one time line per theme, a page for each contact with the notes word for word, and every vote with our
reason. Analysts can set an objective and log a contact from the page, because without that most of it would stay empty.

## Non-goals

The rest of the Engagement Desk prototype (Today, engagement list, letters, reports, standards). Reading an uploaded file and proposing a
summary (needs a model). Adding a second objective to a theme from the page (the API can). Editing or deleting a contact. Uploading files to a contact. Attaching one contact to several themes. The share
of votes cast for a resolution: ARP does not store it, so the prototype's column `Result, for` is left out. A held amount in euro.

## What is stored where

No new table and no new column. `extension_metadata` (JSONB, already on both tables, unused by any code for these keys) takes what has no column.

| Shown | Stored in |
|---|---|
| Theme, start, lead, stage | `stw_engagements`: `theme`/`fir_theme`, `started_at`, `lead_engager`, `milestone_stage` |
| Next step and its date | `stw_engagements.extension_metadata.next_step` = `{"text", "due"}` |
| Objective, target date, measured by | `stw_objectives`: `description`, `target_date`, `proof_statement` |
| Dates of the steps | `stw_transitions` with `kind = 'milestone'` |
| Promise and its date | `stw_commitments`: `text`, `target_date`, `status`, `source_activity_id` |
| Contact: date, kind, summary, with whom, who logged it, file link | `stw_activities`: `occurred_at`, `activity_type` (else `type`), `summary`, `participants`, `logged_by`, `doc_ref` |
| Contact: everything else | `stw_activities.extension_metadata.contact` = `{"title", "notes", "points": [{"question", "answer"}], "sent_text", "place", "minutes", "our_side", "answered", "step_before", "step_after"}`; every key is optional, a missing one is null in the answer (`points` is `[]`, `answered` see the API) |
| Programmes | `stw_programme_lifecycle_events` as the war room reads them, plus confirmed members of the programme log (`ProgrammeLog.memberships`) |
| Votes and our reason | the meetings endpoint of spec `company-page`, `rationale` |

## Decisions

1. **Five steps.** `milestone_stage` maps to a step: `identified` → `Goal set`, `contacted` → `Contacted`, `dialogue_opened` and
   `response_received` → `Acknowledged`, `commitment_made` → `Promised`, `commitment_verified` → `Delivered`. A step's date is the first
   transition to one of its stages; `Goal set` has the `started_at` of the engagement's oldest objective, else none. A step passed without a transition has no date.
2. **Answered.** A company counts as engaged only once it answered, called or met us. So a letter, an e-mail or a shareholder meeting
   without an answer moves the engagement to `Contacted` at most; a call or a meeting, or a tick at `The company answered`, moves it to `Acknowledged` (stored: `dialogue_opened` for a call or
   meeting, `response_received` for a tick); a promise counts as an answer: `answered` is stored as true and the step is `Promised`. The step's date is the contact's date, also when it is logged later. Steps never go back. `Delivered` still needs the check of the commitment that exists today.
3. **Objectives of one theme share the steps.** ARP stores the stage per engagement. An engagement with two active objectives shows both sentences under
   one theme heading with one row of steps. An engagement is open when its status is `open` or `stalled`, everywhere in this spec; any other status is closed.
   An objective is active when its engagement is open, it has no `closed_at` and no `result`, and neither `status` nor `objective_status` is (case ignored) `closed`, `achieved`, `unachieved`, `abandoned` or starts with `Closed -`.
   A commitment is open with status `open` or `Monitoring`, as the war room counts.
4. **Theme name.** The label of `fir_theme` when set, else `theme` with `_` as spaces and a capital first letter. Two engagements with the same name share one line on the time line.
5. **Programmes.** Only `enrolled` (war room) and `confirmed` (programme log) count. A member of the log counts when its `issuer_id` is the stewardship company id of X (`stewardship_company_id`). The same `programme_id` appears once, with the label of `stw_programmes`, else the log's name.
   A programme is covered by an open engagement whose `fir_theme` equals the programme's or whose theme name equals its label (case ignored). A programme that only the log knows has no `fir_theme`, so only the name is compared.
6. **Example data.** Rows with a source in `SIMULATED_SOURCES` (`mock_voice_seed`, `voice_demo`, `cockpit_demo`) or `war_room_demo` are marked: one line `Some entries are example data.` at the
   end of the page, and `Example data` in a contact's details.
7. **Long lists** (more than ten rows) sit in the shared `.scroll-box` with the shared search `useListSearch` of PR 1011, so slice 1 merges after that PR. The search of the interactions covers title, summary, with whom and theme. The interactions always sit in the window.
8. **Buttons.** On this tab the head shows `Start engagement`, `Log contact` and `Export` instead of the three buttons of the other tabs. A viewer sees none.
   Each appears with its slice: until slice 2 there is no `Log contact` and no `Set objective`, until slice 3 the third button stays `Export fact sheet`.
9. **No bar charts** on this page. Theme colours are fixed by the order of the themes on the page and never amber, which means "a person must act".

10. **Dates.** Every date in an answer is `YYYY-MM-DD`, the UTC day. "Today" is the UTC day, in the forms and in the checks.

## Slice 1: the page and the contact page

Order of the tab:

1. `Engagement Programme` with one tag per programme; none: `Not in a programme.`
2. Four facts: `Last contact` (date, note = kind), `Contacts since 2024` (count), `Last shareholder meeting` (date, note = vote summary as today), `Held` (`<n> portfolios`, note =
   largest weight; left out for a user without the right to read holdings). None: `None yet`; not held: `Not held`. Only contacts dated today or earlier count as the last one.
   Not an engagement's start.
3. `Active objectives, <n>`: per engagement with an active objective, newest activity first: theme with its colour and the link `Case study`
   (`#/engagements/case-studies/<company_id>/<engagement_id>`); then per objective its sentence, `Target date: <date>` (none: `No target date`), `Measured by: <text>` and `Lead: <name>` when stored; the five steps with
   dates; beside them `Next step` with text and `Due <date>` (none: `None set`; a date in the past: `Late since <date>` in amber) and, for each open commitment, `Promised on <date>`, its text and `Due <date>`.
   After them one line each for an open engagement without an active objective and for a programme no engagement covers: theme and `No objective yet`. None of all: `None yet.`
4. `Since 2024`: one line per theme with at least one contact since 1 Jan 2024, the theme's name at its first point; filled point = call, meeting or shareholder meeting, ring = letter, e-mail or other; a step reached with that contact is written
   below the point; the last line `Our votes` has one square per meeting held since 2024 with `<n> against`, `All for`, or without a vote against but with other votes as in `8 for, 1 abstained`; only own votes count (meeting source `vds`), not meetings from fund filings. A point has a tooltip and opens the contact. Left out when there is neither.
5. `Interactions`: every stored contact, also before 2024, newest first, grouped by year (without a date: last, under `No date`), filter `All, <n>`, `Calls and meetings` (call, meeting, shareholder meeting), `Letters and e-mails` (letter, e-mail). A row: day, kind and with whom, title, summary, step reached. Without a title the
   summary is the title and is not repeated. A click opens the contact. None: `None yet.`
6. Beside them `People` (with whom, last contact; one row per distinct text of `With`, not split, with the newest date) and `Holding` (portfolio, weight). Each is left out when empty.
7. `Shareholder meetings` as today (rows, order, which one is open), plus the column `Our reason` in the table of votes against management (left out on a phone, where a click on the row shows it) and one small square per item in the closed row (up to 40 items). A click on an item opens the vote in the
   right panel: meeting, management, our vote, our reason (none: `No reason stored`), proponent when it is a shareholder. Below, `ARP shows votes only. They are cast in the voting system.`

`Programmes: …`, `Our influence (VOICE)` and the folded engagements leave the tab; the link `Open in Issuer 360`, which has them, stays at the end.

**Contact page** `#/companies/<ref>/stewardship/<contact id>`: link `Stewardship page`, `Earlier` and `Later` (disabled at the ends); kind and date, title, summary; `Points discussed` (`Our question`, `Answer`; no answer: `Not answered`);
`Notes` word for word with `Written by <name>, <date>`; the sent text (`Text of the letter`, `Text of the e-mail`, `Our statement`); `How we voted` for a shareholder meeting on a date with a stored
own-vote meeting: the votes against management with our reason and `<n> other items`; `What followed`: step before and after, promises made with this contact, next contact, case study; `File` link when `doc_ref` is an http(s) address, else its text.
A part without data is not drawn. The right panel `Details` shows date, length, place, with, our side, theme, objective, target date, measured by, step after, written by; only those stored. An unknown id reads `Contact not found.` with a link back.

**API**: `GET /api/stewardship/issuers/{company_uuid}/stewardship`, viewer or higher, 404 for an unknown and 422 for a malformed id:

```
{programmes: [{programme_id, label, covered}],
 engagements: [{engagement_id, company_id, theme, open, simulated, lead, reason, started_at,
                step, steps: [{name, date}], next_step: {text, due} | null,
                objectives: [{objective_id, description, target_date, measured_by}],
                promises: [{commitment_id, text, made_at, due, contact_id}]}],
 contacts: [{contact_id, engagement_id, objective_id, theme, simulated, date, kind, title, summary, with_whom, our_side, place, minutes,
             answered, notes, points: [{question, answer}], sent_text, step_before, step_after, logged_by, file}]}
```

`theme` is the name of decision 4. `step` is the name of the current step, `steps` always has the five names in order. `objectives` holds the active ones, `promises` the open ones. `kind` is one of `call`, `meeting`, `letter`, `email`, `shareholder_meeting`, `other`
(`agm_intervention` → `shareholder_meeting`; `resolution_filed` and unknown values → `other`). `answered` is true for a call or a meeting and for a stored tick. Contacts come newest first, undated ones last, equal dates by id.
`engagements` holds closed ones too (`open` false), because their contacts are listed.

## Slice 2: Set objective and Log contact

- **`Set objective`** stands on every `No objective yet` line and opens the right panel: `Theme` (that line's, fixed), `Objective` (required), `Target date` (required), `Measured by`, `Next step`, `Due`. No proposed text.
  `POST /api/engagement/companies/{ref}/objectives` `{theme, engagement_id?, description, target_date, measured_by?, next_step?, next_step_due?}` → 201 `{engagement_id, objective_id}`. Without `engagement_id` it uses the newest open engagement whose theme name (decision 4) equals `theme`
  (case ignored), else it opens one as `Start engagement` does. The objective starts as `initiated`, type `strategic`, started now; `fir_theme` stays empty. The page sends `engagement_id` when the line stands for an engagement.
- **`Log contact`** in the head opens the right panel. Without an open engagement it reads `Start an engagement first.` Fields: `Theme` (open engagements; the newest chosen), `Kind` (`Call`, `Meeting`, `E-mail`, `Letter`, `Shareholder meeting`), `Date` (today; not later), `Title` (required), `With`,
  `Summary` (required), `Questions and answers` (rows, `Add question`), `Notes`, `The company answered` (letter, e-mail and shareholder meeting only), sent text (same three kinds, label as on the contact page), `Promise` with `Due`, `Next step` with `Due`, and closed under `More details`: `Place`,
  `Minutes`, `Our side`. `Save` shows the new contact's page.
- The shareholder meetings section has the button `Log questions and statement`: the same panel with the kind `Shareholder meeting` and the date of the last meeting held.
- `POST /api/engagement/companies/{ref}/contacts` `{engagement_id, kind, date, title, summary, with_whom?, points?, notes?, answered?, sent_text?, promise?: {text, due?}, next_step?: {text, due?}, place?, minutes?, our_side?}` → 201 `{contact_id}`. One transaction writes the activity, the commitment
  (linked by `source_activity_id`), the next step and the milestone. A new next step replaces the old one; without one the old stays. `logged_by` is the signed-in user.
- Both answer 403 to a viewer, 404 for an unknown company or an engagement of another company, 409 `This engagement is closed.` for a closed one, 422 for a blank required text, a date that is no ISO day, a contact date in the future, an unknown kind or minutes below 1.
- An error stays in the panel and keeps what was typed. After saving, the page shows the new state without a reload.

## Slice 3: Export

- `Export` on the tab opens a panel: `What` (`Objectives, steps and promises`, `Interactions since 2024`, `Votes with our reasons`, all ticked; `Names of contact persons`, not ticked), `Format` (`Word`, `PDF`, `PowerPoint`, `Excel`), `Download`. On a contact page: `Points discussed and answers`, `What followed`
  (ticked), `Internal notes, word for word` and `Names of contact persons` (not ticked), `Format` `Word` and `PDF`.
- `POST /api/engagement/companies/{ref}/export` `{format, parts: [..], contact_id?}` with parts `objectives`, `interactions`, `votes`, `points`, `followed`, `notes`, `names`. The first three belong to the page, the next three to a contact, `names` to both; a part of the other kind, no part besides `names`, or `pptx`/`xlsx`
  with a `contact_id` answers 422. Any signed-in analyst or higher. Files are made by the shared report writers (`arp/reporting/standard`) and named `<company> stewardship.<ext>` and `<company> contact <date>.<ext>`.
- Without `names` the file holds neither `with_whom` nor `our_side` nor `logged_by`. Notes are left out unless ticked. `Lead` stays in the file and names inside free text are not removed; the panel says `Names inside texts are not removed.`
- Notes, questions, answers, sent texts and summaries are never cut in any format, and every contact since 2024 is in the file: they are written as text, not as cells of the shared tables, which cut at 90 characters and 60 rows.
- 404 for an unknown company and for a contact of another company (`Contact not found.`); 503 without the reporting extra and 409 for a failed release check, as `POST /api/reports/standard/{report}`. A contact without a date: `<company> contact.<ext>`.

## Superseded rows

`company-page` AC-26, AC-28 and AC-29 (the tab's old head and lists) and the second half of AC-34 (`Last engagement activity` after starting): retired with slice 1. Everything else of `company-page` stays, including
`Extract missing values` and `Export fact sheet` on the other three tabs.

## Acceptance

`X` is a registry company with stewardship company `acme`. `GET …` is `GET /api/stewardship/issuers/<X>/stewardship`. The tab is `#/companies/<X>/stewardship`. Rows without a source are written with source `app`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | engagement `e1`, theme `board_pay`, no `fir_theme`, stage `contacted` | `GET …` | `engagements[0].theme` is `Board pay`, `step` is `Contacted`, `steps[].name` are `Goal set`, `Contacted`, `Acknowledged`, `Promised`, `Delivered` | holdout |
| AC-2 | 1 | `e1` with milestone transitions `contacted` on 2026-03-11, `dialogue_opened` on 2026-05-02, `response_received` on 2026-06-01 | `GET …` | the dates of `Contacted` and `Acknowledged` are `2026-03-11` and `2026-05-02`; `Promised` and `Delivered` have null | holdout |
| AC-3 | 1 | `e1` with objectives `o1` (`status` `in_progress`), `o2` (`status` `closed`) and `o3` (`status` `in_progress`, `objective_status` `Closed - Achieved`) | `GET …` | `objectives` holds only `o1` | holdout |
| AC-4 | 1 | activities of `activity_type` `agm_intervention`, `email`, `resolution_filed`, and one with `activity_type` null and `type` `call` | `GET …` | their kinds are `shareholder_meeting`, `email`, `other`, `call`; `answered` is false, false, false, true | holdout |
| AC-5 | 1 | `isin_<ISIN of X>` is the stewardship company of X and confirmed in the programme log for `climate`; no engagement | `GET …` | `programmes` is one entry with `programme_id` `climate`, `label` as in `stw_programmes`, `covered` false | holdout |
| AC-6 | 1 | as AC-5, X also has an open engagement with `fir_theme` `climate_mitigation` | `GET …` | `covered` is true | holdout |
| AC-7 | 1 | X only proposed for `nature` | `GET …` | `programmes` is empty | holdout |
| AC-8 | 1 | a random uuid; `not-a-uuid` | `GET …` | 404; 422 | holdout |
| AC-9 | 1 | an engagement with source `mock_voice_seed` | open the tab | the page holds `Some entries are example data.` | holdout |
| AC-10 | 1 | `e1` (theme `Transition`) with objective `Set a target for 2030`, target date 2027-05-05, proof statement `Published plan`, lead `M. Test` | open the tab | `Active objectives, 1`; `Transition`, `Set a target for 2030`, `Target date: 5 May 2027`, `Measured by: Published plan` and `Lead: M. Test` are visible without a click | holdout |
| AC-11 | 1 | AC-10 plus `next_step` `{"text":"Call the chair","due":"<yesterday>"}` | open the tab | `Next step`, `Call the chair` and `Late since <yesterday>` | holdout |
| AC-12 | 1 | AC-10 plus an open commitment `Plan in spring` made 2026-09-24, due 2027-03-31 | open the tab | `Promised on 24 Sep 2026`, `Plan in spring`, `Due 31 Mar 2027` beside the steps | holdout |
| AC-13 | 1 | X enrolled in `nature`, no engagement | open the tab | the line `Engagement Programme` holds `Nature`; the objectives hold a line `Nature` with `No objective yet` | holdout |
| AC-14 | 1 | contacts on 2023-05-01, 2026-02-01 and 2026-09-24 (call) | open the tab | `Last contact` reads `24 Sep 2026` with note `call`; `Contacts since 2024` reads `2`; the filter reads `All, 3` | holdout |
| AC-15 | 1 | engagement started 2026-02-01 without a contact | open the tab | `Last contact` reads `None yet` | holdout |
| AC-16 | 1 | two themes with contacts in 2025 and 2026, and an own-vote meeting in 2026 with 2 of 5 items against management | open the tab | `Since 2024` holds the names of both themes, `Our votes` and `2 against` | holdout |
| AC-17 | 1 | 15 contacts, 1440 × 900 | open the tab | the interactions list scrolls inside its own box (its scroll height is larger than its height) and has a search field; typing a word only one title holds leaves one row | holdout |
| AC-18 | 1 | one call and one letter | choose `Letters and e-mails` | only the letter is listed; `All, 2` lists both again | holdout |
| AC-19 | 1 | an item voted against management with rationale `No target for 2030` | open the tab | the column `Our reason` holds `No target for 2030` | holdout |
| AC-20 | 1 | an item voted for, without a rationale | click its row | the right panel holds `No reason stored` | holdout |
| AC-21 | 1 | a contact whose metadata has title `Call with IR`, notes of two lines, points `Q1`/`A1` and `Q2` without an answer | click it in the list | the address ends with its id; `Call with IR`, both lines of the notes, `Q1`, `A1`, `Q2` and `Not answered` are visible | holdout |
| AC-22 | 1 | three contacts | open the newest, press `Earlier` twice | the oldest is shown and `Earlier` is disabled | holdout |
| AC-23 | 1 | an activity with only a date, `type` `letter` and summary `Sent a letter` | open its page | `Sent a letter` is the title; no heading `Points discussed` or `Notes` is drawn | holdout |
| AC-24 | 1 | a shareholder-meeting contact on the date of an own-vote meeting with one vote against management | open its page | `How we voted` holds that item and `Against` | holdout |
| AC-25 | 1 | id `nope` | open `#/companies/<X>/stewardship/nope` | `Contact not found.` | holdout |
| AC-26 | 1 | company without engagement, programme and meeting | open the tab | `Not in a programme.`; `Active objectives`, `Interactions` and `Shareholder meetings` each read `None yet.`; no `Since 2024` | holdout |
| AC-27 | 1 | a user without the right to read holdings, where it is enforced | open the tab | neither `Held` nor `Holding` is on the page | holdout |
| AC-28 | 1 | demo pack, a company with engagements and votes, 1440 and 390 px, dark and light | compare with the prototype's screens 'Die Stewardship-Seite' and 'Eine Interaktion mit allen Details' | same order and wording apart from this spec's differences; no bar chart; nothing overlaps; the page does not scroll sideways | evaluator |
| AC-29 | 1 | X with an engagement and an own-vote meeting | `GET /api/stewardship/issuers/<X>/warroom`, `/history` and `/meetings` | the answers hold every key that `arp/schemas/war_room.py` declared on 2026-12-23 (commit 9faa28b2) (must not change); the regression folders `company-page` and `stewardship-cockpit` stay green beside the retired rows | holdout |
| AC-30 | 2 | X without an engagement | `POST …/objectives` `{"theme":"Nature","description":"Publish water use","target_date":"2027-12-31"}`, then `GET …` | 201; one engagement `Nature` with that objective and step `Goal set` | holdout |
| AC-31 | 2 | as after AC-30 | the same POST with theme `nature` and another description | 201 with the same `engagement_id`; it has two objectives | holdout |
| AC-32 | 2 | `e1` at `identified` | `POST …/contacts` kind `letter` | step `Contacted`, the contact has `step_before` `Goal set` and `step_after` `Contacted` | holdout |
| AC-33 | 2 | as AC-32 | the same with `"answered": true` | step `Acknowledged`; the engagement's `stage` in `/warroom` is `response_received` | holdout |
| AC-34 | 2 | `e1` at `identified` | kind `call` with `promise` `{"text":"Plan in spring","due":"2027-03-31"}` | step `Promised`; `promises` holds it with this contact's id | holdout |
| AC-35 | 2 | `e1` at `commitment_made` | `POST …/contacts` kind `letter` | the step stays `Promised`; the contact's `step_before` and `step_after` are null | holdout |
| AC-36 | 2 | `e1` with a next step | a contact without one; then a contact with `{"text":"Call","due":"2027-02-01"}` | the old one stays; then it is `Call`, `2027-02-01` | holdout |
| AC-37 | 2 | a viewer | `POST …/contacts` with a valid body | 403; no contact is stored | holdout |
| AC-38 | 2 | an analyst; description `" "`, then target date `soon` | `POST …/objectives` | 422 each; no engagement is opened | holdout |
| AC-39 | 2 | Journey: X enrolled in `nature`, an analyst | press `Set objective` on the line `Nature`, fill objective and target date, save, reload | the objective stands under `Nature` with its target date before and after the reload | holdout |
| AC-40 | 2 | Journey: X with an open engagement, an analyst | press `Log contact`, choose `Call`, fill title, summary, one question with an answer and notes, save; go back to the tab; reload | the contact's page shows all of it; after the reload the tab's `Last contact` is today and the steps show `Acknowledged` with today's date | holdout |
| AC-41 | 2 | X without an open engagement | press `Log contact` | the panel reads `Start an engagement first.` | holdout |
| AC-42 | 2 | a viewer | open the tab | none of `Start engagement`, `Log contact`, `Set objective`, `Log questions and statement` is present, nor a button whose name starts with `Export` | holdout |
| AC-43 | 2 | an own-vote meeting on 2026-05-07 | press `Log questions and statement` | the kind is `Shareholder meeting`, the date 2026-05-07 | holdout |
| AC-44 | 2 | any sequence of contacts, promises and commitment checks on one engagement (`backend/tests/state_models/test_engagement_steps.py`) | after each | rule `E1`: the step never goes back | unit |
| AC-45 | 2 | the commitment insert fails | `POST …/contacts` with a promise | no activity, transition or next step is stored | unit |
| AC-46 | 3 | X with one objective, one contact with `With` `Jane Roe` and notes `Secret note` | `POST …/export` as `xlsx` with `["objectives","interactions","votes"]` | a workbook that holds the objective and the contact's title and neither `Jane Roe` nor `Secret note` | holdout |
| AC-47 | 3 | as AC-46 | the same plus `names` | the workbook holds `Jane Roe` | holdout |
| AC-48 | 3 | as AC-46 | as `docx` with that `contact_id` and `["points","notes"]` | a Word file that holds `Secret note` and not `Jane Roe` | holdout |
| AC-49 | 3 | as AC-46 | parts `[]`; `["names"]`; `["notes"]` without `contact_id`; `xlsx` with `contact_id` | 422 each | holdout |
| AC-50 | 3 | Journey: company `Test Co`, an analyst | press `Export`, choose `Excel`, press `Download` | `Test Co stewardship.xlsx` is saved and opens as a workbook | holdout |
| AC-51 | 1 | company with an engagement | open `/overview` | the head has `Log engagement`, `Start engagement`, `Export fact sheet` and `Extract missing values` | holdout |
| AC-52 | 2 | `e1` at `identified` | kind `letter` with a promise and without `answered` | step `Promised`; the contact's `answered` is true | holdout |
| AC-53 | 2 | `e1` at `identified`; today is later than 2026-05-02 | kind `call` dated `2026-05-02` | the step `Acknowledged` has the date `2026-05-02` | holdout |
| AC-54 | 2 | `e1` with status `stalled` | `POST …/contacts` | 201 | holdout |
| AC-55 | 2 | an unknown company; an engagement of another company | `POST …/contacts` | 404 each | holdout |
| AC-56 | 2 | an engagement with status `closed` | `POST …/contacts`; `POST …/objectives` with its `engagement_id` | 409 `This engagement is closed.` each | holdout |
| AC-57 | 2 | an open engagement | `POST …/contacts` with date tomorrow; date `soon`; title `" "`; kind `fax`; minutes 0 | 422 each; no contact is stored | holdout |
| AC-58 | 2 | a viewer | `POST …/objectives` with a valid body | 403 | holdout |
| AC-59 | 2 | an open engagement with stored theme `board_pay` | `POST …/objectives` with theme `Board pay` and no `engagement_id` | the same `engagement_id` comes back | holdout |
| AC-60 | 2 | as AC-44 | after each | rule `E2`: letters, e-mails and shareholder meetings without an answer and without a promise never move it past `Contacted` | unit |
| AC-61 | 2 | as AC-44 | after each | rule `E3`: a closed engagement gets no new contact and no new objective; rule `E4`: a refused call changes neither step, next step nor commitments | unit |
| AC-62 | 1 | X has a meeting from a fund filing in 2026 and no contact | open the tab | no `Since 2024` | holdout |
| AC-63 | 1 | two contacts with `participants` `Jane Roe`, on 2026-03-01 and 2026-04-01 | open the tab | `People` has one row `Jane Roe` with `1 Apr 2026` | holdout |
| AC-64 | 1 | an analyst | open the tab | the head has `Start engagement` and a button whose name starts with `Export`, and no `Extract missing values` | holdout |
| AC-65 | 2 | an analyst | open the tab | the head has `Log contact` | holdout |
| AC-66 | 1 | Journey: X with the contact of AC-21 | click it in the list, reload, press `Stewardship page` | after the reload `Call with IR` and the notes are still there; the link leads back to the tab | holdout |
| AC-67 | 2 | Journey: X with an open engagement and an own-vote meeting on 2026-05-07, an analyst | press `Log questions and statement`, fill title, summary, one question without an answer and `Our statement`, save, reload | the contact's page shows the question with `Not answered`, the statement and `How we voted` | holdout |
| AC-68 | 3 | Journey: company `Test Co`, a contact on 2026-09-24, an analyst, on its page | press `Export`, choose `Word`, press `Download` | `Test Co contact 2026-09-24.docx` is saved and holds the contact's title | holdout |
| AC-69 | 3 | a contact with a note of 500 characters that ends with `lastword` | `POST …/export` as `docx` and as `pdf` with its id and `["notes"]` | both files hold `lastword` | holdout |
| AC-70 | 3 | a `contact_id` of another company; an unknown company | `POST …/export` | 404 each | holdout |
| AC-71 | 3 | a viewer | `POST …/export` with a valid body | 403 | holdout |
| AC-72 | 1 | X confirmed in the log for a programme created there, `Water`, with an open engagement whose theme is `water` | `GET …` | the programme `Water` has `covered` true | holdout |

Must not change: the other three tabs (AC-51), the war room, history and meetings answers (AC-29), Issuer 360, the StewardIQ Engagements screens.
