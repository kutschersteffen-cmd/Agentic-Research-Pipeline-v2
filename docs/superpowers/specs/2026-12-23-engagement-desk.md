# Engagement Desk: StewardIQ's engagement screens in one design

Status: Approved. The owner released all engagement and stewardship screens of the prototype for building on 23 Dec 2026, 14:08 UTC ("Ich gebe alle engagement und stewardship screens frei").
The acceptance table was checked three times with the spec-critic (28, 17 and 7 findings, all worked in) and released by the building thread under the owner's standing rule for specs; the owner has not read it.
Slug: `engagement-desk`
Risk: every slice is `risk:normal`. No Alembic revision, no new dependency, no change to stored rows.
Size: `L`, eight slices, one PR each. Each PR says `Spec: engagement-desk` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/9EstfP7wYVQrPw1amx3X3K, 255 screens, source `/mnt/project-files/engagement-tool-prototype/`. It fixes look, order and
wording; this spec wins where they differ. All its companies, people, figures and texts are invented and must not appear in the app or the demo pack.

## Summary

The stewardship team gets one workspace that starts from a yearly list of companies with given themes, shows who has answered, keeps one page per engagement, and
turns every logged contact into figures, case studies and reports. It replaces the Overview, Engagements and Reporting entries of StewardIQ. Proxy Desk, Review Queue
and the company's Stewardship tab stay; the tab already exists (spec `company-stewardship-page`) and only gains links and the themes of the list.

## Non-goals

Casting votes. Own ratings. Sending anything: ARP makes files, a person sends them and marks them as sent. E-mail and calendar connections. Client questionnaires (Agent ARP). Answers by a public link: colleagues answer signed in, or the lead writes the answer down.
Inviting users and changing roles. Order of the escalation steps. Reading a guideline document with a model and loading earlier contacts from a file (both later).
Separate pages for tasks, promises or documents. A people directory with deletion dates (`#/companies` has the contacts). Phone-only screens: the same pages work at 390 px.

## Open with Legal and Compliance

Whether letters to US companies (Schedules 13D/13G) and joint engagements are allowed, and in which wording, is **not decided**. This spec only builds a gate: nothing for a US company and no joint
engagement goes on until a named person records the check. The gate does not replace that check. It stays open until Legal and Compliance have answered.

## Decisions

1. **Addresses.** `#/stewardiq` Today, `#/stewardiq/companies`, `#/engagements` (Open), `#/engagements/closed`, `#/engagements/letters[/<campaign id>]`, `#/engagements/<engagement id>`, `#/stewardiq/log`, `#/stewardiq/reports/figures|case-studies|reports`, `#/stewardiq/standards/guidelines|themes`, `#/stewardiq/settings`.
   Left panel of StewardIQ, in this order: Today, Companies, Engagements, Reports, Standards, Proxy Desk, Review Queue, Settings. An entry appears with the slice that builds its page; until then the old entries stay.
   `#/engagements/universes` keeps its page without a tab, linked from Themes. With slice 7 `#/engagements/case-studies` moves to `#/stewardiq/reports/case-studies` (the rest of the path comes along); until then the tab `Case studies` stays on `#/engagements`. `#/engagements?company=<c>&issue=<id>` opens `#/engagements/<id>` from slice 2 on. `#/stewardship/reporting` keeps its page, linked from Reports.
2. **Engagement list.** One list per year, predefined and never computed: registry companies, each with one or more themes. Themes change only with a reason. Every change goes into the history with who, when, before, after and reason.
3. **Themes.** Eight, with fixed ids: `corporate_governance` Corporate Governance (G), `nature` Nature (E), `transition` Transition (E), `ai` AI (G), `supply_chain_human_rights` Supply Chain & Human Rights (S), `norm_violations` Norm Violations (S), `financial_matters` Financial Matters (G), `individual` Individual (no pillar).
   The desk stores the default name in `stw_engagements.theme` and the id in `extension_metadata.theme_id`. An engagement belongs to, in this order: its stored `theme_id`; the theme whose default or current name equals its `theme` (case ignored); the one its `fir_theme` maps to; the one its stored `theme` maps to; `individual`. So renaming a theme moves nothing:

   | Theme | `fir_theme` | stored `theme` |
   |---|---|---|
   | transition | climate_mitigation, climate_adaptation | climate_transition, climate |
   | nature | natural_capital, resources_circular, pollution | nature, biodiversity |
   | ai | digital_responsibility | ai |
   | supply_chain_human_rights | human_capital, human_rights, communities | supply_chain_labour, human_rights |
   | corporate_governance | governance_board_pay, shareholder_rights, business_ethics | board_governance, executive_compensation, lobbying_disclosure |
   | norm_violations | | governance_controversy |
   | financial_matters | tax_accounting | |

4. **Engaged.** A company counts as engaged in a year from the first contact dated in that year for which `answered` is true (calls, meetings, an answered letter, e-mail or shareholder meeting; a promise counts). With such contacts but none answered it is `Written`, without contacts `Not yet` (past years: `Not engaged`). This one rule feeds list, trend line, covered emissions, letters and reports.
   Only the kinds call, meeting, letter, email and shareholder_meeting count; `other` (filings, imported notes) counts nowhere, neither for `Written` nor in the numbers of contacts. Contacts of any engagement of the company count, open or closed. An engagement counts from its own first answered contact in the year.
5. **Financed emissions.** Scope 1 + 2 as `financed_12` of the Portfolios workspace times the held value, all portfolios together. For a date D the holdings are each portfolio's latest snapshot on or before D and the facts those known at that snapshot. Covered at D = emissions of companies with an answered contact on a `transition` engagement between 1 January of D's year and D, divided by the emissions of all companies.
   Points: the last day of every month of the year up to today, and in the current year today. A past year has twelve points; a year in the future has `points` `[]` and `as_of` null. `as_of` (the newest snapshot used), `total_t`, `coverage_pct` and `share_pct` are those of the last point. No snapshot on or before D: `covered_pct` of that point is null; its date and `target_pct` are always there. A company without a value is left out and never counted as zero; the share of the volume with a value is shown.
6. **Target path** per year, four numbers in percent (end of March, June, September, December); default from 2026 on: 5, 20, 45, 50, before 2026: none. From 1 January to the end of March it is flat at the first number, then straight lines between the ends of the quarters. The y axis ends at 100 %.
7. **Nothing is sent by ARP.** `Mark as sent` needs an approved letter and logs the contact. A letter is approved by a second person. Without a sign-in one person may do both (`approves_own`, as everywhere in the app).
8. **Legal gate.** A company is a US company when `country_name(companies.country)` of the registry is `United States`, or when the country is missing and an ISIN of the company starts with `US`; with neither country nor ISIN the check is needed too. An engagement without a registry company (older routes) is not blocked, but its letter shows `This company is not linked. Is it a US company?`. Role and second person (403) are checked before the gate (409). A letter or e-mail to it cannot be approved, and a joint engagement cannot start, until a check is recorded: name of the checker, date (not in the future) and note, all three required. A later change of the text or of the investors removes the check. Settings cannot switch it off.
9. **Escalation** has five fixed steps: `letter_to_chair` Letter to the chair, `call_with_pm` Call together with the portfolio manager, `join_investors` Join other investors, `recommend_vote_against` Recommend a vote against, `propose_reduce` Propose to reduce or sell. Steps may be skipped, never repeated or lowered; the reason is required.
   They are kept in `stw_engagements.extension_metadata.escalation`. `letter_to_chair` and `recommend_vote_against` also raise `escalation_stage` to `escalation_to_chair` and `vote_against_management` when it is lower, so the existing reports stay right. ARP recommends a vote, it never casts one.
10. **Checking a promise** in the desk. `Yes` → commitment `verified`; the step is `Delivered` when no other promise is open, else it stays `Promised`; the engagement stays open. `Partly` → commitment `verified` with the part that is there as evidence, a new open commitment for the rest with a new date, step stays `Promised`. `No` → commitment `missed`; with no other open or verified commitment the step goes back to `Acknowledged`; with a verified one and none open it is `Delivered`, with another open one it stays `Promised` (stored for `Acknowledged`: the furthest stage reached before `commitment_made`, at least `dialogue_opened`). This is the only way a step goes back. The steps after the current one have no date. The older routes (`/verify-commitment`, confirming a suggestion) stay as they are, including closing the engagement.
11. **Example data** is marked as in spec `company-stewardship-page`, decision 6: one line `Some entries are example data.` at the end of a page that shows such a row.
12. **Lists** with more than ten rows sit in `.scroll-box` with `useListSearch`. Filters stand behind one button `Filter`, active ones as chips. The frame of 44 px at the top holds only the title. Amber only where a person must act.
13. **Roles.** Reading: viewer. Changing: analyst. Approving and releasing: approver, and not an author. Amounts, portfolios and emissions need `holdings_reader`; without it the field is null and the column or widget is left out with the line `You may not see holdings.` Which companies are held is part of that: without the right `All <n> companies` is missing, `not_held` and the numbers and lists of `Not met` and `Try it` are null, nothing says `Not held`, and `Next on the engagement list` follows the company name.
14. **Model.** Two steps may ask the configured model: `Read notes` and the summary of a shareholder meeting. Both only propose, every proposal carries the passage it rests on, and a proposal whose passage is not word for word in the text is dropped. Without a configured model the button is disabled with the note `No model is set up. Fill in by hand.` Everything else works without a model.
15. **Dates** are `YYYY-MM-DD`, the UTC day. "Today" is the UTC day. Years run from 1 January to 31 December.
16. **Conflicts.** Lists, expectations, campaigns, reports, dashboards, themes and settings have a `version` in their answer; a call whose body lists `version` sends the one it saw, and another one stored answers 409 `Someone else changed this. Reload and try again.` A target path is part of the settings but has its own version in `/figures`. The other calls check only the state. Calls on one engagement send none; they run under the store's lock per company.
17. **Goal.** The goal of an engagement is its oldest active objective (active as in `company-stewardship-page`, decision 3). Closing sets the result on every active objective; without one the result is kept in `extension_metadata.result` only. The result is always kept there too.

## What is stored where

New code: `backend/arp/domains/stewardiq/desk/` and router `backend/arp/api/routers/engagement_desk.py` with the prefix `/api/engagement/desk`. Documents through `JsonDocumentRepo`:

| Namespace | Key | Holds |
|---|---|---|
| `engagement_lists` | year | entries (`company_uuid`, `themes`, `individual_theme`, `lead`, `why`, `not_engaged_reason`, `removed`), `history` |
| `engagement_themes` | `themes` | name, what it covers, pillar per theme |
| `engagement_expectations` | id | text, theme, objective text, measured by, rule or manual check, versions |
| `engagement_campaigns` | id | kind, scope, companies, texts, passages, letters, state, readers |
| `engagement_settings` | `settings` | no-reply days, target paths, second reader for reports |
| `engagement_dashboards` | id | own dashboards of figures |
| `engagement_reports` | id | kind, scope, texts, state, frozen figures |
| `engagement_case_versions` | engagement id | versions of the case study |
| `stewardship_drafts` (exists) | draft id | one letter, with the new keys `recipient`, `subject`, `legal_check`, `version`; changes run through `JsonDocumentRepo.update` |

Everything about one engagement stays in the `stw_*` tables; what has no column goes into `stw_engagements.extension_metadata` under `theme_id`, `purpose` (`change`, `information`), `question`, `wait_until`, `escalation`, `investment_view`, `joint`, `result`, `goal_history`.
Holdings come from `arp.domains.data_hub.public`, which gets one new function that returns the financed emissions and held values per company for a list of dates in one read.

## Slice 1: shell, engagement list, Companies

**Companies** (`?year=`, default the current year; a year without a list shows `There is no engagement list for <year> yet.` with `Load list` and `Add company`). Bar: year, `Engagement list <year>, <n>` | `All <n> companies` (held companies), `Filter` (theme, lead, stage, sector, region), `Add company`, `Load list`, `Export` (xlsx of the rows shown). Lead line `<a> of <n> engaged in <year>` and `Holdings of <date>`. Switch `All` / `Engaged` / `Not yet`.
Columns: Company, ISIN, Themes, Engaged in <year> (`<day>, <kind>`, `Written, no reply`, `Not yet`), In <year-1> and In <year-2> (number of contacts), Stage (dots of the furthest open engagement, else `Not started`), Held €m, Lead. Past years: Company, Themes, Engaged in <year> (`<n> contacts`, `Written, no reply`, `Not engaged`), Result at year end (`Goal reached`, `Partly reached`, `Not reached`, `Goal, still open`, `No goal`; several engagements: the first that applies in this order); a company not engaged shows its reason, or in amber `Reason missing` and a field for it.

A click opens the **profile** in the right panel, which scrolls: name, sector, region, link `Stewardship page`; held, portfolios, financed emissions; `Latest` = the newest contact with title, summary, theme, objective, target date, with, by, stage, next step and link `All details and notes` (the contact page); `Earlier interactions` by year; `Last votes` (at most three meetings: date and `<n> against` or `All for`); `Themes` with `Change themes`; `Changes` (history); `Take off list`. There is no `Open engagement` button.

- `Change themes`: eight boxes, `Why the change` required, `Save` disabled until a theme and a reason are there. After saving a notice with `Undo`, which writes the themes before with the reason `Undone`.
- `Add company`: search by name, ISIN or LEI in the registry; themes and reason required, lead optional, `Individual` needs its own text. Not held: a note, no block.
- `Take off list`: reason required. The entry stays in the history and can be added again.
- `Load list`: xlsx or csv, first sheet, columns `ISIN`, `LEI`, `Company`, `Theme` or `Themes` (separated by `;` or `,`), `Lead`; headers without regard to case. Match: ISIN, then LEI, never the name. The check page counts rows, already on the list, new, not held, would be taken off, and lists every open case with a choice: `Taken off` (Take off | Keep), `Themes differ` (Keep my change | Use file; only when a person changed them, else the file wins), `Not found` (Leave out), `Not held` (Add | Leave out), `Unknown theme` (one of the eight | Ignore). The defaults are Keep, Keep my change, Leave out, Leave out, Ignore. A new company held nowhere counts under `not_held` and not under `new`. A different `Lead` in the file wins and is logged. Entries from a file have the reason `Loaded from <file name>`, a lead changed by a hand-over `Handed over`. Nothing is stored before `Save list`.
- The Stewardship tab of a company shows the themes of the current year's list in the line `Engagement Programme`; without an entry it shows what it shows today. In the answer of `GET /api/stewardship/issuers/{id}/stewardship` the `programmes` of a listed company are its list themes: `programme_id` the theme id, `label` the name, `covered` an open engagement with that `theme_id`; an uncovered one gets the line `No objective yet`.

API under `/lists`: `GET /lists` → `{years: [{year, companies, engaged}]}`; `GET /lists/{year}` →
`{year, version, holdings_as_of, companies: [{company_uuid, name, isin, lei, country, sector, region, themes, individual_theme, lead, why, state, engaged_on, engaged_kind, contacts: {"<year>": n for the year and the two before}, stage, result, not_engaged_reason, held_eur, portfolios, financed_t, simulated}], history: [{at, by, company_uuid, action, before, after, reason}]}` with `state` in `engaged`, `written`, `none` and `action` in `added`, `themes`, `lead`, `not_engaged`, `removed`, `loaded`;
`POST /lists/{year}/companies` `{company_uuid, themes, why, lead?, individual_theme?, version}` → 201 (409 `Already on the list.`); `PUT /lists/{year}/companies/{company_uuid}` `{themes, reason, individual_theme?, lead?, version}`; `POST /lists/{year}/companies/{company_uuid}/remove` `{reason, version}`; `PUT /lists/{year}/companies/{company_uuid}/not-engaged` `{reason, version}`;
`POST /lists/{year}/check` (multipart `file`) → `{rows, on_list, new, not_held, taken_off, changes: [{row, company_uuid, name, change, detail, file_themes, choices, default}], entries}`; `POST /lists/{year}/load` `{entries, removed: [company_uuid], file_name, version}` → the list. A year without a list has version 0 and an empty list, not 404. `GET /lists/{year}?scope=held` gives every held company in the same shape (`themes` `[]` when it is not on the list; 403 without `holdings_reader`). `GET /lists/{year}/file` gives the xlsx. Every change answers with the whole list. Year outside 2000 to 2100, no theme, unknown theme or a blank reason: 422.

## Slice 2: Engagements

**List** with the tabs `Open, <n>`, `Closed, <n>`, later `Letters`. Open: Company, Goal (without: `Information talk` or `No goal yet`), Theme, Stage, Next step, Due (late in amber), Lead; `All` / `Mine` (lead equals the signed-in name). Closed: Company, Goal, Result, Our part, Closed on. `New engagement`.

**Page of an engagement**: company; the goal as a sentence; `<theme> · Measured by: … · Until <date> · Lead: <name>`; the five dated steps; the next-step box with `Log contact`, `Prepare`; `Promises` with `Check`; `What happened` = contacts, goal changes, escalations, hand-overs, checks, newest first, a contact opens its contact page. Right panel: held, portfolios, last or next shareholder meeting, `Investment view` with `Ask for their view`, `Case study`, `Open company`, `Hand over`. Buttons `Edit goal`, `Close`; for a closed one `Open again`.

- **New engagement**: company, purpose `Ask for a change` (goal, measured by, until, theme, lead) or `Ask for information` (question, theme, lead; counted apart, no goal, no steps shown). When an open engagement of the company belongs to the same theme: 409 `{"detail": "There is already an open engagement on <theme>.", "engagement_id": "<id>"}`; the page links it. A theme that is not on the company's list entry is allowed with a note.
- **Edit goal**: reason required when goal text or date changes; the change is listed under `What happened`.
- **Prepare**: a page made from the record, no model: goal, where we stand (last contact), open promises, questions (the unanswered `points` of earlier contacts), facts of not-met expectations of the theme (from slice 4 on), `Export` (docx, pdf). It carries the line `Internal`.
- **No reply**: an engagement whose newest contact is a letter or e-mail without an answer that is at least the set number of days old (default 60) shows `No reply for <n> days` in amber with `Send a reminder` (opens the letter editor from slice 6 on, until then Log contact with kind letter), `Wait 30 days` (next step `Check for a reply`, due in 30 days; `no_reply_days` is null until that day and then counts from the letter again) and `Escalate`.
- **Escalate**: the steps above the current one, reason required, next step with date optional. `Join other investors` opens the joint form.
- **Joint engagement**: investors with role (`Lead`, `Supports`; exactly one lead, `We` always listed), our part, and the fixed table of what they see (goal and stage, joint letters: yes; our holding, our notes, how we plan to vote: no). State `Waiting for compliance` until the check of decision 8 is recorded, then `active`. The page says `Nothing is shared before that.` Saved to `collaboration_mode`, `coalition_name`, `coalition_role` only when active: `Collaborative`, the names joined with `, `, and `Lead Engager` when we lead, else `Active Participant`. Back in `waiting` they return to `Individual`, null and `N/A (Individual)`.
- **Ask for their view**: to (name), question; the answer (`Agrees`, `Disagrees`, `No view`, with a text) is entered by any analyst and shown with name and date.
- **Hand over**: new lead required, note optional. The list entry of the company in the current year gets the new lead when it had the old one.
- **Close**: `Reached`, `Partly reached`, `Not reached` (information talk: `Finished`), what changed (required), evidence (required for reached and partly), our part (`The company confirms our influence` → influence level 5, `We were one of several investors` → 3, `Not known` → 2), note to the investment team. Sets on every active objective `result` (`achieved`, `partially_achieved`, `not_achieved`), `outcome`, `evidence_url` or `influence_evidence`, `influence_level`, `closed_at` and the engagement's status `resolved` (reached) or `closed`. Open promises stay as they are. `Open again` needs a reason, sets status `open`, clears `result`, `outcome` and `closed_at` on every objective that this closing set; the closing stays under `What happened`.

API: `GET /engagements?state=open|closed` → `{engagements: [{engagement_id, company_uuid, company, goal, purpose, theme, theme_id, step, steps, next_step, lead, result, our_part, closed_on, escalation, no_reply_days, simulated}]}`, `GET /engagements/{id}` → the same plus `objective`, `promises`, `events: [{at, kind, title, text, by, contact_id}]`, `joint`, `investment_view`, `held_eur`, `portfolios`; `POST /engagements` → 201 `{engagement_id}`;
the others answer 200 with the engagement as `GET` gives it:

| Call | Body |
|---|---|
| `POST /engagements` | `{company_uuid, purpose: change\|information, theme_id, lead, goal?, measured_by?, until?, question?}`; `change` needs `goal` and `until`, `information` needs `question` |
| `PUT /engagements/{id}/goal` | `{goal, until, measured_by?, lead?, reason?}`; `reason` required when `goal` or `until` differs |
| `POST …/wait` | `{days?: 30}` |
| `POST …/escalate` | `{step, reason, next_step?, next_step_due?}` |
| `POST …/joint` | `{investors: [{name, role: lead\|supports}], our_role: lead\|supports, our_part}` |
| `POST …/joint/check` | `{checked_by, checked_on, note}` |
| `POST …/investment-view` | `{to, question}`; `PUT` the same address `{answer: agrees\|disagrees\|no_view, text?}` |
| `POST …/hand-over` | `{lead, note?}` |
| `POST …/promises/{commitment_id}/check` | `{kept: yes\|partly\|no, evidence, rest?, rest_due?}`; `partly` needs `rest` and `rest_due`; a promise that is not open: 409 `This promise is already checked.` |
| `POST …/close` | `{result: reached\|partly\|not_reached\|finished, what_changed, evidence?, our_part: company_confirms\|one_of_several\|not_known, note?}`; `finished` only for `information`, the other three only for `change`; `evidence` required for `reached` and `partly` |
| `POST …/reopen` | `{reason}` |
| `GET …/brief?format=docx\|pdf` | the file of `Prepare` |

Answers use the same codes: `result` and `our_part` as above, `joint` = `{state: waiting\|active, investors, our_role, our_part, check: {checked_by, checked_on, note} \| null}`, `escalation` = `[{step, reason, at, by}]`, `investment_view` = `{to, question, asked_at, asked_by, answer: agrees|disagrees|no_view|null, text, answered_at, answered_by}` or null. The page shows the labels of the text. `theme_id` is the id of decision 3, `theme` its current name.
Unknown id 404, an action on a closed engagement other than `reopen` 409 `This engagement is closed.`, a blank required text or a missing required field 422.
An engagement without a registry company is listed with its stored name and `company_uuid` null, its company links are left out.

## Slice 3: Figures and Charts

`Reports > Figures` and the switch `List | Charts` on Companies show widgets of the shared chart system (`frontend/src/components/charts/widget`): the page, edit panel, 12 chart types, colour styles, own dashboards, export (Word, PDF, PowerPoint, Excel through `vote_dashboard_files`) work as in Voting Analytics. The generic parts of `features/stewardiq/voting` are reused, not copied.

Bar: dashboard (`Overview`, `Transition and emissions`, own ones), year, `No comparison` / `With <year-1>` / `All years since 2024`, `Style`, `Export`, `Add widget`. Default `Overview`, in this order: key figures (`Engagements`, `Engagement list` `<a> of <n>`, `Financed emissions` covered, `Goals reached`), `Engagements in the year` (running count, line), `Financed emissions under Transition engagement` (percent of all, axis to 100 %, target path), `By sector`, `By region`, `By theme`, `What engagements with a goal led to` (five steps reached by 31 December or today), `Contacts by kind`. Under Companies the charts are the two trend widgets, then `By sector`, `By region` and `By theme` of the list, `Engaged` against `Not yet`.
A company with two themes counts in both, and the widget says so. A click on a mark opens the companies or engagements behind it in the right panel. `Companies and calculation` lists every held company that has an emission value with held value, financed emissions, share of the total and `Since <date>` or `Not yet`, below it the number of companies without a value, with a link to `#/portfolios`. `Edit` on the emissions widget has the four target numbers (0 to 100, each at least the one before).
Nothing in the year: `No engagement has an answer in <year> yet.`; the line then stays at 0.

API: `GET /figures/{year}` → `{year, list: [{company_uuid, name, sector, region, themes, state, engaged_on}], engagements: [{engagement_id, company_uuid, company, sector, region, theme_id, purpose, answered_on, step, escalation, result, joint}], contacts: {call, meeting, letter, email, shareholder_meeting, other}, emissions: {as_of, coverage_pct, total_t, points: [{date, covered_pct, target_pct}], companies: [{company_uuid, name, sector, region, held_eur, financed_t, share_pct, since}]} | null, target: [q1, q2, q3, q4] | null}`; percentages have one decimal. `emissions` is null only without `holdings_reader`; `target` is always there. The answer also has `version` of the target path. `engagements` holds those with an answered contact in the year. `PUT /figures/{year}/target` `{target: [q1, q2, q3, q4], version}`; `GET /dashboards`, `POST /dashboards` `{title, widgets}`, `PUT /dashboards/{id}` `{title, widgets, version}`, `DELETE /dashboards/{id}`. A widget is `{title, kind, size, table, chart}` as in Voting Analytics with the kinds `key_figures`, `trend`, `emissions`, `emissions_by_company`, `emissions_by_sector`, `by_sector`, `by_region`, `by_theme`, `steps`, `contacts`, `escalated`, `results`.

## Slice 4: Standards and Settings

**Guidelines**: `All, <n>`, `Voting guidelines, <n>`, `Engagement expectations, <n>`; columns Theme, Guideline, Kind, Checked with (`<fact>`, `Checked by a person`, `Not linked yet`), Not met (count of held companies; without a rule empty). Voting guidelines are read from the released version of Proxy Desk and cannot be changed here: the panel has `Open in Proxy Desk`. Each voting guideline's theme comes from its policy issue id: `climate.` → Transition, `nature.` → Nature, `gov.tax_transparency` → Financial Matters, `gov.controversy_accountability` → Norm Violations, `capital.` → Financial Matters, `social.` → Supply Chain & Human Rights, `board.`, `pay.`, `gov.`, `rights.`, `stewardship.` → Corporate Governance, else (`audit.`, `general.`) no theme. The more exact entry wins.
An **expectation** has theme (or none), text, objective for the company, measured by, and either a rule or a check by a person (who, how often: once a year, every six months). A rule is one fact of the published company facts, a condition (`is at least`, `is at most`, `is`, `exists`) and a limit; the unit is the fact's. Without a value the result is `Not checked`, never `Not met`. `Try it on our companies` shows Met, Not met, Not checked and three examples each before saving. Every save makes a version (number, what changed, by, since). `Remove` keeps the versions and hides it from the list. `Not met` opens the companies with value, held and the engagement on that theme (else `None`).
Shipped expectations: one per theme except Individual, in own words, all `Not linked yet`; they are seeded on first read and can be changed.

**Themes**: name, what it covers, pillar, number of guidelines, companies on this year's list; a theme's page lists its guidelines and companies; name, description and pillar can be edited, the id not.
A new engagement (slice 2) offers the objective texts of the theme's expectations as buttons that fill the empty fields.

**Settings**: `Escalation and checks` (the five steps as text; `No reply after` 7 to 365 days; what counts as engaged, as text; `Letters are read by a second person` and `US companies: Legal reads every letter`, as text, always on; second reader for reports, switch, default on), `Team` (leads found on open engagements and list entries with their number of open engagements), `Data` (state of holdings: date and number of companies; link `Load holdings` to Portfolios; where the emissions come from).

API: `GET /guidelines` → `{voting: [{id, text, theme_id, checked_with, not_met}], expectations: [Expectation]}` with `Expectation` = `{id, text, theme_id, objective, measured_by, rule, manual, not_met, version, versions: [{version, text, what_changed, by, at}]}`; `rule` = `{fact, op: at_least|at_most|is|exists, value?}` or null, `manual` = `{who, every: year|half_year}` or null, at most one of the two.
`GET /facts` → `[{fact, label, unit, type}]`; `POST /expectations` `{text, theme_id?, objective?, measured_by?, rule?, manual?}` → 201; `PUT /expectations/{id}` the same plus `version` and `what_changed?`; `POST /expectations/{id}/remove` `{version}`; `POST /expectations/try` `{rule}` → `{met, not_met, not_checked, examples: [{company_uuid, name, result: met|not_met|not_checked, value}]}`; `GET /expectations/{id}/companies`;
`GET /themes` → `{version, themes: [{id, name, covers, pillar: E|S|G|null, guidelines, companies}]}`, `PUT /themes/{id}` `{name, covers, pillar, version}`; `GET /settings` → `{version, no_reply_days, second_reader_reports}`, `PUT /settings` the same fields. `is` compares text without case and numbers exactly. An unknown fact or a limit of the wrong type is 422.

## Slice 5: Today, Log contact, Search

**Today**: `Needs you` (Company, What is waiting, Due, button), the items in this order of due date, undated last: next step due today or earlier (`Log contact`), promise due today or earlier (`Check`), no reply (`Decide`), letter waiting for a second reader, not for its authors (`Read letter`, slice 6), compliance or legal check missing (`Record check`), report with open points (`Finish`, slice 8). `Mine` / `Whole team`; without a sign-in `Whole team`. `Planned meetings` (next steps and `planned_meeting_date` in the next 7 days). `Promises companies made to us` (open, by date). All three parts take only open engagements. None: `Nothing is waiting for you.` and `Next on the engagement list`: the first five companies not yet engaged by held value.
First start (no list for any year): `Set up in four steps`: holdings, guidelines, engagement list, first contact, each with a link and a tick when done.

**Log contact** is a button at the top of the left panel and a page: company (search), kind `Meeting or call`, `E-mail or letter`, `Shareholder meeting`, date, notes. `Read notes` proposes, `Fill in by hand` opens the empty fields: engagement, with, what was said (summary), promise and date, next step and date; the step that follows is shown, not chosen. Kinds are stored as `call` or `meeting`, `email` or `letter` by a second choice. The page writes through `POST /api/engagement/companies/{ref}/contacts`. Without an open engagement it offers to start one on a theme of the list. The saved page says what changed: step, promise, next step, `Counts as engaged in <year>` or `Written, no reply`, case study version (slice 7).
`POST /notes/read` `{company_uuid, notes}` → `{fields: [{name, value, passage}]}` with names `with_whom`, `summary`, `promise`, `promise_due`, `next_step`, `next_step_due`; 503 `No model is set up.`

**Shareholder meeting**: three fields for text or file (docx, pdf, txt, at most 20 MB): our questions, our remarks and statement, answers (optional). A file that cannot be read says `This file has no readable text. Paste the text instead.` and keeps the others. Questions are split by rule (numbered lines, bullets, or sentences ending in `?`). `POST /meetings/text` (multipart `file`) gives `{text}` or 422; `POST /meetings/questions` `{text}` gives `{questions}`; `POST /meetings/read` `{company_uuid, questions, statement, answers?}` proposes summary, themes with their passage and the answer to each question; without a model the person sets the themes and answers. The check page: summary, themes (change, remove, add; a theme not on the list entry proposes `Add <theme> for <company>` with a reason, which goes through slice 1), `<a> of <n> answered`, next step, `Save`. One contact is written per theme, on the open engagement of that theme or a new one, with that theme's questions and answers as `points`, and the statement as `sent_text`. `Add answers later` on the saved contact (`POST /api/engagement/companies/{ref}/contacts/{contact_id}/answers` `{answers: [{index, answer}]}`, only for questions without an answer) fills missing answers; an answer makes `answered` true and moves the step as decision 2 of `company-stewardship-page`.

**Search** in the bar of Today, Companies and Engagements: companies, people (`with_whom`), titles, summaries and notes; at least two characters, at most 20 hits a group. `GET /search?q=` → `{companies: [{company_uuid, name}], people: [{name, company_uuid, company}], contacts: [{contact_id, company_uuid, company, title, date}]}`. `GET /today?scope=mine|team` → `{waiting: [{kind, company_uuid, company, engagement_id, text, due, action}], planned, promises, next}`.

## Slice 6: Letters

**One letter**: editor on an engagement, `Letter` or `E-mail`, recipient, subject, text, prefilled from goal and next step without a model. `Before you send`: the style flags of today, a flag for every sentence `drafting.PRESSURE` finds with `Rewrite` (jumps to it) and `Keep` (needs a note), the facts used with source, and the US check. It uses the existing drafts (`stewardship_drafts`, create, approve, sent) with the new fields `recipient`, `subject`, `legal_check`. The states stay as they are: `draft` (waits for the second person in the Review Queue as today), `approved`, `sent`. `Send back` needs a reason, keeps the draft in `draft` and shows the reason to its author. Routes: the existing `/api/stewardship/drafts*`, where create and update take `recipient` and `subject` too, plus `POST /api/stewardship/drafts/{id}/legal-check` `{checked_by, checked_on, note}`, `POST …/send-back` `{reason}` and `GET …/file?format=docx|pdf`; `POST …/sent` takes an optional `sent_on`. `version` is optional on these routes; an old one answers 409, without one they work as today. Download as docx or pdf; before approval the file says `Draft`. `Mark as sent` with a date logs the contact and sets the next step `Check for a reply` after the set number of days.

**Many letters** (`Letters` tab: Name, Reason for writing, Letters, State, Replies). `After votes against management`: year; one row per company with own votes against in that year and the exact reasons (rationale of the vote, grouped by guideline section as Voting Analytics does). `For the themes a company is selected for`: this year's list; companies with a contact this year are listed but not ticked. Four steps:
1 `Companies` (tick). 2 `Text`: the part that is the same in every letter with the placeholders `{company}`, `{held}`, `{count}`, `{lead}`, and one passage per reason or theme, prefilled with the expectation from Standards; a passage without text is `Own text missing`; `{held}` is only filled for users who may see holdings; for others `POST …/review` answers 422 while the text holds it. 3 `Check`: state per letter `Recipient missing`, `Legal has to read it`, `Own text missing`, `Ready` (the first that applies in this order); edit one letter or the passage for all; `Leave out`. `Send for reading` needs every letter that is not left out to be ready.
The second person reads the common text, every passage and every letter changed by hand once (tick) and then `Approve all`, or `Send back` with a reason. Any change after that puts the campaign back to draft and clears the ticks of the changed texts only. Only ticked letters that are not left out are checked, read, sent and counted. `Send back` works only while the campaign is in review. 4 `Send`: `Download` (docx, pdf, xlsx list; one file per company as zip, or all in one), `Mark as sent` with a date: for every letter one contact of kind letter on the open engagement of each theme it names; without one an engagement is opened (after votes: theme of the guideline). An engagement opened by a campaign or a shareholder meeting has the purpose `change`, no goal (`No goal yet`), and as lead the lead of the list entry, else the signed-in user.
Replies: `Waiting`, `Answered` (an answered contact dated on or after `sent_on` exists on one of the letter's engagements; its date), `Address not valid` (set by hand). `Remind` makes a new campaign with the companies still waiting.
Held placeholder and text are fixed when the campaign is sent.

API: `GET /campaigns`; `POST /campaigns` `{name, kind: votes|themes, year}` → 201; `GET /campaigns/{id}` → `{id, version, name, kind, year, state: draft|in_review|approved|sent, common_text, passages: [{key, label, text, read_by}], letters: [{company_uuid, company, ticked, left_out, keys, reasons, recipient, own_text, state: recipient_missing|legal|own_text|ready, legal_check, reply: waiting|answered|address_not_valid, replied_on}], common_read_by, send_back_reason, sent_on}`.
`PUT /campaigns/{id}` `{version, name?, common_text?, passages?: [{key, text}], letters?: [{company_uuid, ticked?, left_out?, recipient?, own_text?}]}`; `POST …/legal-check` `{company_uuid, checked_by, checked_on, note}`; `POST …/review` `{version}`, 409 `Some letters are not ready.`; `POST …/read` `{version, parts: [common|<passage key>|<company_uuid>]}`; `POST …/approve` `{version}`; `POST …/send-back` `{reason}`; `POST …/sent` `{sent_on}`; `POST …/reply` `{company_uuid, reply: address_not_valid|waiting}`; `POST …/remind` → 201, a new campaign; `GET …/file?format=docx|pdf|xlsx&each=true|false`. An action in the wrong state 409, an author approving 403.

## Slice 7: Case study for every engagement

Builds on `case_studies`; its rules stay: lengths (600 and 300 characters), figure, problems, names, release by a second person per slot, withdrawal, `Download collection` (now labelled `Download all` when nothing is ticked). Every engagement has a case study from its start. `Reports > Case studies`: All, Open, Closed; Company, Goal, Theme, Stage or result, Updated, Version, Released.
A page has four parts, made from the stored ones: `Why we engaged` = reason and goal, `What we did` = timeline, `What changed` = result and figure, `What comes next` = next step. The timeline's entries get a new key `detail` with the first sentence of the contact's summary, scrubbed of names like every other text; `text` stays as it is, and the one-page files do not show `detail`. The entries of the last contact are marked; the right panel lists the versions with date and what caused them, `May we name the company?` with `Yes` / `Without name`, `Download`. The answer is stored as `naming` (`named`, `anonymous`; default `anonymous`) in the case study's document and set by an analyst with `PUT /case-studies/{engagement_id}/naming` `{naming}`.
A **version** is a copy of the content of both slots with number, date and cause (title of the newest event on the engagement). It is written after a contact, a goal change, a promise check, a closing or a reopening through the desk or the contact log, and at any read, when the content made from the record and the person's texts differs from the newest version. So changes through older routes and imports get their version at the next read, and an engagement without versions gets number 1. Versions are never changed or deleted.
A sentence a person wrote stays in the new version; when the record under it changed, the page asks in amber `Your text was written before <date>` with `Keep mine` and `Use the record`. An older version opens read-only with `See the newest version`. A report keeps the version it was approved with.
API: `GET /case-studies/{engagement_id}/versions` → `[{version, at, cause}]`, `GET /case-studies/{engagement_id}/versions/{n}` → the content.

## Slice 8: Reports

`Reports > Reports`: Report, For, Due, State (`Not started`, `<n> points open`, `Draft`, `Being read`, `Approved`), `New report`, and under `More` links to the existing standard reports and Layer A and B. Kinds: `client` (portfolios, year), `uk_code` (year; our engagement principle filled from the record, the other principles are text fields), `icswg` (year; figures as an Excel file), `annual` (year; names only where the case study allows it).
A report is made from the figures of slice 3 and the case studies without a model. A section without content is an open point with a proposal from the record (`Use the record`) or a text field. `Send for reading` needs no open points; an approver who is not an author approves; when the switch in Settings is off the author may approve. A case study in a report uses the slot of its `naming`; one that is not released in that slot is an open point. Approving freezes figures and case study versions; later contacts do not change it. `Make a new version` copies it into a draft. Files: docx and pdf, `icswg` xlsx. Before approval the file says `Draft`.
The ICSWG figures: entities engaged, engagements, by pillar, share with a goal and more than one contact, reached per step, escalated, three case studies picked by a person. A figure of 0 is written as 0, a missing one as `Not recorded`.
API: `GET /reports`; `POST /reports` `{kind, year, portfolio_ids?, title?, due?}` → 201; `GET /reports/{id}` → `{id, version, kind, year, title, due, state: draft|in_review|approved, open_points: [{section, question, proposal}], sections: [{key, title, text}], figures: {…}, case_studies: [{engagement_id, version}]}`; `PUT /reports/{id}` `{version, sections?: [{key, text}], case_studies?, due?}`; `POST …/review` `{version}`, 409 `<n> points are open.`; `POST …/approve` `{version}`; `POST …/send-back` `{reason}`; `POST …/new-version` → 201; `GET …/file?format=docx|pdf|xlsx`.
The `icswg` figures have the keys `entities`, `engagements`, `by_pillar`, `with_goal_and_contacts` (`{n, of, pct}`), `steps`, `escalated`.

## Order

Slice 1 first. Then 2, 3 and 4 in parallel. Then 5, 6 and 7 in parallel (6 needs 2 and 4, 7 needs 3; the slice that merges last of 2 and 4 joins the set number of days to `no_reply_days`). Slice 8 needs 3 and 7. Everything that names a later slice in brackets appears with that slice.
Each slice adds its routes to `backend/tests/perf/budgets.json` and the generated OpenAPI files.

## Superseded rows

- `stewardiq-stewardos`: AC-101, AC-106b with slice 1 and each slice that adds an entry to the left panel; AC-86, 87, 88, 89, 89b, 89c with slice 2; AC-39, AC-102 with slice 5. AC-90, 91, 92, 95 (universes page) stay. AC-94 stays: the process steps keep their label. AC-97b with slice 6: the same row, but its company gets the country `Germany`, because a company without country and ISIN now needs the check. AC-106: the half about `#/stewardship` stays, the half about the button `New engagement →` is retired.
- `research-workbench`: AC-59 with slice 1; the route `#/engagements` of AC-61 with slice 2; AC-58 with slice 5.
- `engagement-case-studies`: AC-84, 85, 86, 87 with slice 7 (new address, columns and labels; replaced by AC-107, 108, 137, 138). AC-84 goes through the tab that stays until then.
- `company-stewardship-page`: AC-5 to AC-7 and AC-13 hold for a company without an entry on this year's list, with slice 1. AC-44 (`E1`) becomes: the step goes back only when a promise is marked as not kept, with slice 2.

## Acceptance

`X`, `Y`, `Z` are registry companies, `X` and `Y` held, `Z` held nowhere. `Y0` is the current year. Paths without a host start with `/api/engagement/desk`. "Analyst", "approver" and "viewer" are the roles of `config/users.e2e.json`. Contacts are written with `POST /api/engagement/companies/{ref}/contacts` unless a row says otherwise.

**Setup of the hidden tests.** The stack has demo portfolios, votes and meetings, and tests share one database. A test makes its own companies, securities, holdings and engagements and looks only at their rows; it never asserts a total over the whole database unless the row says so. Rows about a whole list use a year of their own between 2030 and 2099, which has no list. Rows about figures use the year 2026 with a portfolio snapshot of 2025-12-31 and contacts written in the past; the share they assert is computed by the test from `emissions.companies` of the same answer. The user is `monitor1` (analyst, may see holdings) unless a role is named; approvals by `approver1`. The emission facts are observed on 2025-12-31. A test that changes a theme, the settings or a target path puts the old value back; a row that relies on a default sets it first. Rows with contacts use the list of `Y0` with the version just read. Rows that need an empty database are `unit`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | a year without a list | `GET /lists/<year>` | 200, `version` 0, `companies` `[]` | holdout |
| AC-2 | 1 | AC-1 | `POST /lists/<that year>/companies` for `X` with themes `["transition"]`, why `Largest emitter`, version 0 | 201; `GET` lists `X` with state `none` and one history entry with action `added` and that reason | holdout |
| AC-3 | 1 | AC-2 | the same `POST` again with the current version | 409 `Already on the list.` | holdout |
| AC-4 | 1 | AC-2 | `PUT /lists/Y0/companies/X` with `["transition","ai"]` and reason `  ` | 422; the themes stay `["transition"]` | holdout |
| AC-5 | 1 | AC-2 | the same with reason `New AI model` | 200; the history has action `themes`, before `["transition"]`, after `["transition","ai"]`, that reason and the signed-in user | holdout |
| AC-6 | 1 | AC-2 | a change with an old version | 409 `Someone else changed this. Reload and try again.` | holdout |
| AC-7 | 1 | AC-2 | a viewer sends the `PUT` of AC-5 | 403 | holdout |
| AC-8 | 1 | AC-2, a theme `climate_x` | `PUT` | 422 | holdout |
| AC-9 | 1 | AC-2 and an open engagement of `X` with one letter dated in `Y0`, `answered` false | `GET /lists/Y0` | `X` has state `written`, `engaged_on` null | holdout |
| AC-10 | 1 | AC-9 plus a call on `Y0-01-01` or later | `GET` | state `engaged`, `engaged_on` that day, `engaged_kind` `call` | holdout |
| AC-11 | 1 | AC-2 and a call in `Y0 - 1` only | `GET` | state `none`; `contacts["<Y0-1>"]` is 1 | holdout |
| AC-12 | 1 | AC-2 | `POST …/X/remove` with a reason | `X` is no longer in `companies`; history action `removed` | holdout |
| AC-13 | 1 | a csv with three rows: `X` with `Transition; AI; Algorithms`, `Z` with `Nature`, an unknown ISIN with `AI`; empty list | `POST /lists/{year}/check` | `rows` 3, `new` 1, `not_held` 1; `changes` hold one `Not held` for `Z`, one `Not found` and one `Unknown theme` for `X` with `Algorithms` in `detail` | holdout |
| AC-119 | 1 | AC-13 | `GET /lists/{year}` | `companies` is still `[]` | holdout |
| AC-14 | 1 | list with `X` and `Y` as loaded; `X`'s themes then changed by a person; a file with `X` (old themes) only | `POST /lists/Y0/check` | `changes` hold `Themes differ` for `X` with default `Keep my change` and `Taken off` for `Y` with default `Keep` | holdout |
| AC-15 | 1 | a user without `holdings_reader` | `GET /lists/Y0` with `X` | `held_eur`, `portfolios` and `financed_t` are null | holdout |
| AC-16 | 1 | a list of last year with `X`, no contact last year, no reason | open `#/stewardiq/companies?year=<Y0-1>` | the row of `X` shows `Not engaged` and `Reason missing` | holdout |
| AC-17 | 1 | the app, `monitor1`, `X` not on the list of `Y0` | open `#/stewardiq/companies`, `Add company`, search `X`, tick `Transition`, type a reason, `Add to list`, reload | `X` is in the list with `Transition` and `Not yet` | holdout |
| AC-18 | 1 | AC-17 | click `X`, `Change themes`, tick `AI` | `Save` is disabled; after typing a reason it is enabled; after `Save` and a reload the row shows both themes | holdout |
| AC-19 | 1 | AC-17 | load a csv with `X` and `Y` through `Load list`, `Save list`, reload | both are listed | holdout |
| AC-20 | 1 | `X` with `Transition`; its themes changed to `Transition`, `AI`, page not reloaded | click `Undo` in the notice | the row shows only `Transition`; the history's newest entry has the reason `Undone` | holdout |
| AC-21 | 1 | 15 companies, 1440 × 900 | open Companies | the list scrolls in its own box, has a search field, and the page itself does not scroll sideways | holdout |
| AC-22 | 1 | `X` on the list of `Y0` with `ai`, no engagement | `GET /api/stewardship/issuers/<X>/stewardship` | `programmes` is `[{programme_id: "ai", label: "AI", covered: false}]` | holdout |
| AC-120 | 1 | AC-22 | open `#/companies/<X>/stewardship` | `Engagement Programme` holds `AI`; a line `AI` with `No objective yet` | holdout |
| AC-23 | 1 | a company with two contacts, three meetings with own votes | click it in Companies | the panel shows the newest contact's title first, the other under `Earlier interactions`, `Last votes` and the link `Stewardship page`; it has no button `Open engagement` | evaluator |
| AC-24 | 1 | dark and light, 1440 and 390 px | compare Companies with the prototype screens `co`, `prof`, `co-2026` | same order, wording and columns; the 44 px frame holds only `Companies`; nothing overlaps | evaluator |
| AC-25 | 1 | a list for `Y0` | any sequence of adding, changing, removing, loading and undoing (`tests/state_models/test_engagement_list.py`) | rule `L1`: every company on the list has at least one theme; `L2`: each change of the entries adds exactly one history entry per changed company, with a reason; `L3`: a refused call changes nothing | unit |
| AC-26 | 2 | `X` without an engagement | `POST /engagements` purpose `change`, goal `Publish a target for 2030`, theme `transition`, until, lead | 201; `GET /engagements/{id}` has step `Goal set`, that goal, `theme_id` `transition` | holdout |
| AC-27 | 2 | AC-26 | the same `POST` again | 409 with `detail` `There is already an open engagement on Transition.` and `engagement_id` of AC-26 | holdout |
| AC-28 | 2 | `X` without an engagement | `POST /engagements` purpose `information` with a question | 201; `purpose` is `information`, `goal` null | holdout |
| AC-29 | 2 | an engagement with `fir_theme` `climate_mitigation`; one with theme `board_governance` and no `fir_theme`; one with theme `position_review` | `GET /engagements` | `theme_id` `transition`, `corporate_governance`, `individual` | holdout |
| AC-30 | 2 | AC-26 | `PUT …/goal` with a new date and no reason | 422 | holdout |
| AC-31 | 2 | AC-26 | the same with reason `Board asked for more time` | 200; `events` hold it with old and new date | holdout |
| AC-32 | 2 | AC-26, a letter without an answer dated 61 days ago | `GET /engagements/{id}` | `no_reply_days` is 61 | holdout |
| AC-33 | 2 | the same, dated 59 days ago | `GET` | `no_reply_days` null | holdout |
| AC-34 | 2 | AC-32 | `POST …/wait` | next step `Check for a reply`, due today + 30 days; `no_reply_days` null | holdout |
| AC-35 | 2 | AC-26 | `POST …/escalate` step `recommend_vote_against` with a reason | 200; `escalation` ends with that step; `escalation_stage` in `stw_engagements` is `vote_against_management` | holdout |
| AC-36 | 2 | AC-35 | escalate to `letter_to_chair` | 409 `This step is not above the current one.` | holdout |
| AC-37 | 2 | AC-26 | `POST …/joint` with `Investor A` as `supports`, `our_role` `lead` | `joint.state` is `waiting`; `collaboration_mode` in the table is still `Individual` | holdout |
| AC-38 | 2 | AC-37 | `POST …/joint/check` with a blank `checked_by` | 422 | holdout |
| AC-121 | 2 | AC-37 | the same with name, date and note | `joint.state` is `active`; in the table `Collaborative` and `Lead Engager` | holdout |
| AC-39 | 2 | AC-121 | `POST …/joint` with a further investor | `joint.state` is `waiting` again; `collaboration_mode` in the table is `Individual` | holdout |
| AC-40 | 2 | one open promise on AC-26 | check `yes` with evidence | commitment `verified`, step `Delivered`, the engagement is still under `state=open` | holdout |
| AC-122 | 2 | two open promises | check the first `yes` | step `Promised` | holdout |
| AC-41 | 2 | an open promise | check `partly` with evidence, rest `9 audits`, a date | one commitment `verified`, one open with that text and date; step `Promised` | holdout |
| AC-42 | 2 | a call, then one open promise | check `no` with evidence | commitment `missed`, step `Acknowledged`, the date of `Promised` is null | holdout |
| AC-43 | 2 | AC-26 | `POST …/close` result `reached` without evidence | 422 | holdout |
| AC-44 | 2 | AC-26 with a second active objective | close `reached` with `what_changed`, evidence and `one_of_several` | it is under `state=closed` with result `reached`; both objectives have `result` `achieved` and `influence_level` `3` | holdout |
| AC-45 | 2 | AC-44 | `POST …/escalate` | 409 `This engagement is closed.` | holdout |
| AC-46 | 2 | AC-44 | `POST …/reopen` with a reason | it is under `state=open`, `result` null, both objectives are active again; `events` still hold the closing | holdout |
| AC-47 | 2 | AC-26 | `POST …/hand-over` to `M. Test` | `lead` is `M. Test`; `events` hold the hand-over with both names | holdout |
| AC-48 | 2 | the app, `monitor1` | `#/engagements`, `New engagement`, fill in, `Start`, on the page `Close` with result `Not reached`, reload the tab `Closed` | the engagement is listed there with `Not reached` | holdout |
| AC-49 | 2 | an engagement with a goal, a call, a next step and an open promise | open its page | goal sentence, five steps, next step and `What happened` are visible without a click; there are no tabs | evaluator |
| AC-50 | 2 | as AC-49 | `Prepare`, `Export` as docx | the file holds the goal and `Internal` | holdout |
| AC-51 | 2 | any sequence of contacts, checks, escalations, closings and reopenings (`test_engagement_steps.py`) | after each | `E1` (changed): the step goes back only after a promise is marked not kept; `E5`: the escalation never goes down; `E6`: a closed engagement takes no desk action except reopening; `E8`: a checked promise never changes again through the desk, and one check creates at most one new promise | unit |
| AC-52 | 2 | any sequence of joint changes and checks | after each | `E7`: a joint engagement is `active` only with a check recorded after its last change of investors | unit |
| AC-53 | 3 | `X` and `Y` held since 2025-12-31 with an emission value; a call with `X` on a `transition` engagement on 2026-02-10, no other contact of the test | `GET /figures/2026` before and after the call | the last point's `covered_pct` rises by the `share_pct` of `X` (± 0.1), 28 February rises too, 31 January stays the same | holdout |
| AC-54 | 3 | AC-53, but the contact is a letter without an answer | `GET /figures/2026` before and after | no `covered_pct` changes; the engagement is not in `engagements` | holdout |
| AC-55 | 3 | AC-53, but the engagement is `corporate_governance` | `GET /figures/2026` before and after | no `covered_pct` changes; the engagement is in `engagements` | holdout |
| AC-56 | 3 | no stored target | `GET /figures/2026` | `target` `[5, 20, 45, 50]`; `target_pct` is 5.0 on 28 February, 20.0 on 30 June, 45.0 on 30 September | holdout |
| AC-57 | 3 | no stored target | `GET /figures/2025` | `target` null | holdout |
| AC-58 | 3 | — | `PUT /figures/2027/target` `[5, 4, 45, 50]` | 422 | holdout |
| AC-123 | 3 | — | `PUT /figures/2027/target` `[10, 20, 45, 50]`, then `GET` | `target` is `[10, 20, 45, 50]` | holdout |
| AC-59 | 3 | a third held company without an emission value | `GET /figures/2026` | it is in no row of `emissions.companies`; `coverage_pct` is below 100 | holdout |
| AC-60 | 3 | `analyst1` (may not see holdings) | open the figures page | `You may not see holdings.` stands in place of the emissions widget, and `emissions` in `GET /figures/2026` is null | holdout |
| AC-61 | 3 | AC-53 | open `#/stewardiq/reports/figures` | the widgets `Engagements in the year`, `Financed emissions under Transition engagement`, `By sector`, `By region`, `By theme` are there in this order; the emissions axis ends at `100 %` | holdout |
| AC-62 | 3 | AC-61 | `Add widget`, save as dashboard `Mine`, reload, choose `Mine` | the added widget is there | holdout |
| AC-63 | 3 | AC-53 and a list | Companies, `Charts` | the same two first widgets, then the list by sector, region, theme with `Engaged` and `Not yet` | holdout |
| AC-64 | 3 | AC-61 | `Export`, Excel | a file with one sheet per widget; the trend sheet's last value equals the key figure `Engagements` | evaluator |
| AC-65 | 3 | AC-61 | click a mark of `By theme` | the right panel lists the engagements behind it | evaluator |
| AC-66 | 4 | an empty database | `GET /guidelines` | seven expectations, each with a theme and without a rule | unit |
| AC-124 | 4 | the released house policy | `GET /guidelines` | every guideline with id `climate.…` has `theme_id` `transition`, `nature.…` `nature`, `audit.…` null | holdout |
| AC-67 | 4 | a rule on a numeric published fact `at_least` 50; held companies `X` with 40, `Y` with 60, a third without a value | `POST /expectations/try` before and after writing the facts | `not_met` and `met` each rise by 1, `not_checked` falls by 2 | holdout |
| AC-68 | 4 | a new expectation | `PUT` with a new text, twice, each with the current `version` | `versions` has three entries with numbers 1, 2, 3 and who changed them | holdout |
| AC-69 | 4 | — | `PUT /expectations/<id of a voting guideline>` | 404; the page shows `Open in Proxy Desk` and no `Edit` for it | holdout |
| AC-70 | 4 | the demo pack, analyst | `#/stewardiq/standards/guidelines`, `Add expectation`, fill in, `Save`, reload | it is in the list with `Not linked yet` | holdout |
| AC-71 | 4 | an open engagement on `transition` | `PUT /themes/transition` name `Climate transition` | `GET /engagements/{id}` has `theme_id` `transition` and `theme` `Climate transition` | holdout |
| AC-72 | 4 | — | `PUT /settings` with `no_reply_days` 6 | 422 | holdout |
| AC-125 | 4 | slices 2 and 4 merged, an unanswered letter of 31 days | `PUT /settings` with 30, `GET /engagements/{id}` | `no_reply_days` is 31 | holdout |
| AC-73 | 4 | dark and light | compare Guidelines, a theme and Settings with the prototype screens `std`, `std-th1`, `set-esc` | same order and wording except for the parts under Non-goals | evaluator |
| AC-74 | 5 | an engagement with a next step due yesterday and an open promise due yesterday | open `#/stewardiq`, `Whole team` | `Needs you` holds both with `Log contact` and `Check` | holdout |
| AC-75 | 5 | nothing due, `X` on the list and not engaged | `GET /today?scope=team` | `waiting` is `[]`, `next` holds `X`; the page then reads `Nothing is waiting for you.` | unit |
| AC-76 | 5 | no list for any year | open `#/stewardiq` | `Set up in four steps` | unit |
| AC-77 | 5 | no model set up | open `Log contact` and choose a company | `Read notes` is disabled, `No model is set up. Fill in by hand.` is shown, and `Fill in by hand` works | holdout |
| AC-78 | 5 | a stand-in model that returns a promise with a passage that is in the notes and a next step with one that is not | `POST /notes/read` | `fields` hold the promise and not the next step | unit |
| AC-79 | 5 | `X` on the list with an open engagement | `Log contact`, `X`, call, by hand, `Save`, then open Companies | the saved page says `Counts as engaged in <Y0>`; the row of `X` shows the date and `call` | holdout |
| AC-80 | 5 | as AC-79 with an unanswered letter | save | `Written, no reply` | holdout |
| AC-81 | 5 | pasted questions `1. A? 2. B? 3. C?` on three lines, no model | shareholder meeting, set two to theme `AI` and one to `Nature`, answer only the first, save | `1 of 3 answered`; two contacts of kind `shareholder_meeting`, the one on AI with two points and `answered` true, the one on Nature with one point and `answered` false | holdout |
| AC-82 | 5 | a pdf without text | upload it as questions | `This file has no readable text. Paste the text instead.` | holdout |
| AC-83 | 5 | the check page of AC-81 before `Save`, `X` on the list without `nature` | tick `Add Nature for <X>`, give a reason, `Save` | `GET /lists/Y0` has `nature` for `X` with that reason in the history | holdout |
| AC-84 | 5 | AC-81 | `Add answers later` for the Nature question | that contact has `answered` true and the engagement's step is `Acknowledged` | holdout |
| AC-85 | 5 | a contact with `Kiln budget` in its notes | `GET /search?q=kiln budget` | the contact is found | holdout |
| AC-126 | 5 | — | `GET /search?q=k` | 422 | holdout |
| AC-86 | 5 | 390 px | Today, Log contact, an engagement | usable without sideways scrolling; every button is visible | evaluator |
| AC-87 | 6 | an engagement of a company with country `US`, a draft letter without a check | `approver1` approves it | 409 `Legal has to read this letter first.` | holdout |
| AC-127 | 6 | the same for a company without country and without ISIN | approve | 409 with the same text | holdout |
| AC-88 | 6 | AC-87 | record the check, approve | 200, `status` `approved` | holdout |
| AC-89 | 6 | AC-88, before sending | change the text | `status` `draft`, `legal_check` null | holdout |
| AC-90 | 6 | a draft letter to a German company written by `approver1` | `approver1` approves | 403 | holdout |
| AC-91 | 6 | an approved letter | `Mark as sent` today | a contact of kind `letter` with `answered` false; next step `Check for a reply` due in 60 days | holdout |
| AC-92 | 6 | `X` with own votes against on two sections in `Y0 - 1`, `Y` with none | `POST /campaigns` kind `votes`, that year | `X` with two reasons that carry the stored rationales; `Y` is not in it | holdout |
| AC-93 | 6 | `X`, `Y` on the list, `X` with a contact this year | `POST /campaigns` kind `themes` | both are listed, only `Y` is ticked | holdout |
| AC-94 | 6 | AC-93, no recipient for `Y` | `GET /campaigns/{id}` | the letter of `Y` has state `recipient_missing` | holdout |
| AC-128 | 6 | AC-94 | `POST …/review` | 409 `Some letters are not ready.` | holdout |
| AC-95 | 6 | a campaign with a US company, recipient and texts filled | `GET` | its letter has state `legal` | holdout |
| AC-96 | 6 | a campaign in review with a common text and two passages, one unread | an approver approves | 409 `Read every text first.` | holdout |
| AC-97 | 6 | AC-96 approved, then one passage changed | `GET` | state `draft`; the tick of that passage is gone, the others stay | holdout |
| AC-98 | 6 | an approved campaign with `Y` on `transition`, no engagement | `POST …/sent` | `Y` has an open engagement with `theme_id` `transition` and one contact of kind `letter`, `answered` false | holdout |
| AC-99 | 6 | AC-98, then an answered e-mail on that engagement | `GET /campaigns/{id}` | the reply of `Y` is `answered` with that date | holdout |
| AC-100 | 6 | an approved campaign with two letters | export pdf, one file per company | a zip with two pdf files; each names only its own company | holdout |
| AC-101 | 6 | the demo pack | walk the four steps for themes to `Mark as sent` as one person without sign-in, reload `Letters` | the campaign is listed as `Sent`, replies `0 of <n>` | holdout |
| AC-102 | 6 | no page or route | search the app for a way to send | no button or text says that ARP sends a letter; `Mark as sent` and `Download` are the only ones | evaluator |
| AC-103 | 6 | any sequence of edits, reviews, readings, approvals, sendings and send-backs (`tests/state_models/test_engagement_campaigns.py`) | after each | `C1`: after sending, texts, companies and letters never change, only the reply state does; `C2`: only an approved one is sent; `C3`: no approval by an author (without `approves_own`); `C4`: no US letter is approved or sent without a check recorded after its last change | unit |
| AC-104 | 7 | an engagement with a goal and no contact | `GET /case-studies/{id}/versions` | one version, number 1 | holdout |
| AC-105 | 7 | AC-104 | log a call with title `Call with IR` | two versions; the newest has `cause` `Call with IR` | holdout |
| AC-129 | 7 | AC-105 | `GET …/versions/1` | the same content as before the call | holdout |
| AC-106 | 7 | a sentence written by a person in `Why we engaged`, then a contact | open the case study | the sentence is still there; `What we did` holds the new contact | holdout |
| AC-107 | 7 | AC-105 | `#/stewardiq/reports/case-studies`, open it, click version 1 | the old text and `See the newest version` | holdout |
| AC-108 | 7 | the old address `#/engagements/case-studies/<company>/<id>` | open it | the same case study under `#/stewardiq/reports/case-studies/<company>/<id>` | holdout |
| AC-109 | 7 | any sequence of contacts, edits, releases and withdrawals (`test_case_study.py`) | after each | `V1`: a stored version never changes; `V2`: the number rises by exactly one when the content changed, else not at all | unit |
| AC-110 | 8 | a portfolio-free `icswg` report of 2026, before and after adding an engagement with a goal and two answered contacts in 2026 | compare `figures` of two new drafts | `engagements` rises by 1 and `with_goal_and_contacts.n` by 1 | holdout |
| AC-111 | 8 | a `client` report with an open point | `POST …/review` | 409 `<n> points are open.` | holdout |
| AC-112 | 8 | an approved report, then a new contact | `GET /reports/{id}` | its figures are the same as before | holdout |
| AC-113 | 8 | an `annual` report with a case study set to `Without name` | download docx | the company's name is not in the file | holdout |
| AC-114 | 8 | the app without sign-in | `New report`, `Client report`, fill the open points, send for reading, approve, reload | state `Approved`; `Download` gives a pdf | holdout |
| AC-115 | 8 | any sequence of edits, reviews and approvals (`tests/state_models/test_engagement_reports.py`) | after each | `R1`: an approved report never changes; `R2`: none is approved with open points; `R3`: no approval by an author while the second reader is on | unit |
| AC-116 | 1 | the app after each slice | the left panel of StewardIQ | `Proxy Desk` and `Review Queue` are there and open the same pages as before | holdout |
| AC-117 | 1 | — | search the built frontend and the demo pack for `Falkenberg`, `Hafenbank`, `Nordwind` | no hit | unit |
| AC-118 | 1 | rows of `stw_*` written before | open the Stewardship tab of a company without a list entry | the same content as before the slice | holdout |
| AC-130 | 2 | an engagement with an open promise | journey: open its page, `Check`, `Partly`, evidence, rest and date, `Save`, reload | the old promise is gone from the open ones, the rest is listed with its date; the step is `Promised` | holdout |
| AC-131 | 2 | an open engagement | journey: `Escalate`, `Letter to the chair`, a reason, save, reload | `What happened` holds `Letter to the chair` with the reason | holdout |
| AC-132 | 2 | an open engagement | journey: `Escalate`, `Join other investors`, add `Investor A`, save, reload; then record the check, reload | first `Waiting for compliance` and `Nothing is shared before that.`; then the name of the checker | holdout |
| AC-133 | 2 | an open engagement | journey: `Hand over` to `M. Test`, save, reload | `Lead: M. Test` | holdout |
| AC-134 | 2 | an open engagement | `POST …/escalate` with a blank reason | 422 | holdout |
| AC-135 | 2 | a viewer | `POST /engagements` | 403 | holdout |
| AC-136 | 6 | a US company's engagement, no sign-in | journey: write a letter, `Record check`, approve, `Mark as sent`, reload the engagement | `What happened` holds the letter; next step `Check for a reply` | holdout |
| AC-137 | 7 | an engagement without a reason; an analyst and an approver | journey: open its case study under Reports, write the reason, the approver releases it, download the PowerPoint | the list shows it as released; the file holds the reason | holdout |
| AC-138 | 7 | one case study without a released version ticked | look at the download button of the list | it is disabled and the reason stands next to it | unit |
| AC-139 | 5 | slices 1 to 5 merged | open `#/stewardiq` | the left panel's links are `Today`, `Companies`, `Engagements`, `Reports`, `Standards`, `Proxy Desk`, `Review Queue`, `Settings` in this order | holdout |
| AC-140 | 2 | — | open `#/engagements/universes`; `#/stewardship/reporting` | the same pages as before the slice | holdout |
| AC-141 | 2 | an engagement `e` of company `c` | open `#/engagements?company=c&issue=e` | the page of `e` | holdout |
| AC-142 | 1 | a list with `X` | `Export` | an xlsx with a row for `X` and its themes | holdout |
| AC-143 | 1 | `X` with only a row of type `other` in `stw_activities`, dated in the year | `GET /lists/{year}` | state `none`, number of contacts 0 | holdout |
| AC-144 | 2 | an open engagement | `POST …/investment-view`, then `PUT` with `agrees` | `investment_view` has that `question`, `answer` `agrees` and `answered_by` the signed-in user | holdout |
| AC-145 | 6 | a common text with `{held}`, every ticked letter ready, `analyst1` | `POST …/review` | 422 | holdout |
| AC-146 | 6 | a sent campaign with one answered and one waiting letter | `POST …/remind` | a new draft campaign with only the waiting company ticked | holdout |
| AC-147 | 6 | a campaign in state `in_review` | `POST …/send-back` with a blank reason | 422 | holdout |
| AC-148 | 6 | any sequence of edit, check, approve, send back and sent on one letter (`tests/state_models/test_engagement_letters.py`) | after each | `D1`: no letter that needs a check is approved or sent without one recorded after its last change; `D2`: a sent letter never changes | unit |
| AC-149 | 4 | an expectation, `monitor1` | journey: open it, change the text, `Save`, reload, `Versions` | the new text and two versions | holdout |
| AC-150 | 8 | a report or a campaign changed since it was read | `PUT` with the old `version` | 409 `Someone else changed this. Reload and try again.` | holdout |
| AC-151 | 1 | `analyst1` | open Companies | there is no `All <n> companies` and no column `Held` | holdout |
| AC-152 | 2 | an engagement stored before this change through `POST /api/engagement/records/{id}/issues` | `GET /engagements` | it is listed with its theme mapped by decision 3 | holdout |
| AC-153 | 2 | one promise checked `yes`, a second one open | check the second `no` | step `Delivered` | holdout |
| AC-155 | 5 | an open promise and a next step due yesterday, the engagement then closed | `GET /today?scope=team` | neither is in `waiting` or `promises` | holdout |
| AC-154 | 7 | a case study | `PUT /case-studies/{id}/naming` `named`, reload its page | `Yes` is chosen | holdout |

Must not change: Proxy Desk, Review Queue (AC-116), the Stewardship tab for companies without a list entry (AC-118), stored engagements.
