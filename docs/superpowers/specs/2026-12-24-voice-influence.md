# VOICE influence: which engagement reaches which level, from the record

Status: Approved. The owner approved page and new fields (24 Dec 2026, 12:05 UTC) and the client report per portfolio (12:14 UTC) on decision cards; the acceptance table was checked with the spec-critic (25 findings, worked in) and released by the building thread under the owner's standing rule for specs.
Slug: `voice-influence`
Risk: slices 1, 2 and 4 `risk:normal`; slice 3 `risk:high` (it replaces two database views).
Size: `L`, four slices, one PR each, in this order. Each PR says `Spec: voice-influence` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/8YpaczqR29mmS23mPYPmS8. It fixes look, order and wording; this spec wins where they differ. Its sample companies are invented and must not appear in the app.
Method: [FIR, engagement assessment method VOICE](https://www.frenchsif.org/isr_esg/wp-content/uploads/FIR_Methode-Voice-GB_Interactif_08-06.pdf), pages 10 to 22 and 28 to 32.

## Summary

StewardIQ gets a page `VOICE influence` that shows, for every engagement goal, which criteria of the FIR method VOICE it meets, the level (1 to 5) and the class that follows from it.
Nobody types a level: 17 yes-or-no tests read dated records, and the level is the highest one whose tests are all yes, so it is a minimum. People can only add facts with a source, link a record to a goal, or exclude a wrong record with a reason.
The existing VOICE export uses the same grid as FIR, and a client gets a report on its portfolios as PDF, PowerPoint or Excel.

## Decided by the owner (24 Dec 2026)

Levels 3 and 4A come from the data; every criterion is exact, without interpretation; level 4A needs 3 of 5 clues, one of them from the company; a change counts up to 730 days after the last contact before it; page, new fields, FIR grid as recommended.
The client report is built per client portfolio as PDF, PowerPoint and Excel, as in the prototype.

## Non-goals

Editing the rule or its limits in the app. Reading documents with a model. Asking a second person before a level shows. Changing stored assessments, stored levels or stored reports. Filling facts for existing engagements. Receptiveness (FIR report field) stays `Not recorded`: no exact rule for it exists.

## Decisions

1. **What is on the list.** Every row of `stw_objectives`, whatever its engagement's state. An engagement without a goal (information talk) is not on it.
2. **Where facts are kept.** One JSON document per goal in `app_documents`, namespace `voice_facts`, key = `objective_id`: `version` (0 when nothing is stored), `records`, `contacts` and `links` below. No `stw_` row changes, no Alembic revision in slices 1, 2 and 4. Every change carries the `version` the caller saw; another one gives 409 `Someone else changed this. Reload and try again.` Every entry keeps `by` and `at`.
3. **Linked.** A contact, a promise or an escalation stage of the engagement is linked to the goal when the contact's or promise's `objective_id` is this goal; or it is in `links`; or the engagement has exactly one goal and the row has no `objective_id`. A row whose `objective_id` is another goal is never linked and cannot be linked. An excluded one is not used until it is restored. So a second goal on an engagement unlinks the rows without an `objective_id`; this is intended, they then stand under `Not linked to a goal`. Their ids are `contact:<activity_id>`, `promise:<commitment_id>`, `escalation:<stage>`.
4. **Counted contact.** A linked contact with a day (`occurred_at`) and a type. The type is `channel` when it is one of `1-on-1 Meeting`, `Group / Coalition Meeting`, `Board Call`, `AGM Question`, `Formal Letter`, `Email`; else it follows the desk's kind: call → `Call`, meeting → `Meeting`, shareholder_meeting → `AGM Question`, letter → `Formal Letter`, email → `Email`; else the type a person chose while linking (the first four of the list).
   Never counted, and not linkable: channel `PM Voice Capture` or `Other`; and a row of kind `other` with channel `Formal Letter` or `Email` whose `workflow_status` is `draft` (a draft that was not sent). `workflow_status` of rows with another kind is not read: the desk stores every logged contact as `draft`.
   For the roles lead and active support only contacts with a non-empty `our_side` (decision 5) count; for bilateral and passive support all do.
5. **Details of a contact**, each optional: `level` (the seven values of `company_counterparty_level`), `answer_requested` (true/false), `started_by` (`us`/`company`), `about_obstacle` (true/false), `our_side` (names of our people, up to 200 characters). They are read from the facts document, else from `extension_metadata.contact`, else (`level` only) from the column. `ContactIn` of `Log contact` takes `level`, `answer_requested` and `started_by` as optional fields and stores them in `extension_metadata.contact`.
6. **Role.** `collaboration_mode` `Individual` → `bilateral`. Else `coalition_role` `Lead Engager` or `Co-Lead` with a `role` record → `lead`. Else, with a linked contact that has `our_side`, a day and a type → `active`. Else `passive`.
7. **Records** a person adds. At most one of each kind is in use; adding a second gives 409 `Exclude the stored record first.`, and so does restoring one while another of its kind is in use. All fields are required. Dates are ISO days, not in the future (422). `source` is free text of 1 to 500 characters: a link or a document with its page.

   | kind | fields |
   |---|---|
   | `reason` | `text`, `source`. Used for test 1.1 only while `stw_engagements.rationale` is blank |
   | `request` | `request` (a key of decision 8), `terms` (1 to 5, each at least 4 characters and contained in the goal's description, case ignored, else 422 `This term is not in the goal.`) |
   | `change` | `proven`, `total` (1 ≤ proven ≤ total ≤ 20), `document` (kind C), `date`, `source` |
   | `added_value` | `value` (`Benchmark`, `Expert`, `Method`, `Argument paper`, `Proposed milestones`), `source` |
   | `obstacle` | `text`, `document` (`Letter from the company`, `Email from the company`, `Meeting minutes`, or kind C), `date`, `source` |
   | `obstacle_removed` | `document` (as `obstacle`), `date`, `source` |
   | `recognition` | `document` (`Email from the company`, `Letter from the company`, `Joint statement`, `Annual or sustainability report`, `Press release`, `AGM transcript`), `date`, `quote` (1 to 2,000 characters), `source` |
   | `role` | `document` (`Coalition list`, `Coalition letter`), `date`, `source` |

   Kind C: `Annual or sustainability report`, `Company web page`, `Press release`, `Stock exchange notice`, `AGM minutes`, `Policy or charter`, `Register entry`.
8. **Requests** (fixed in code) and the goal type they carry. Transparency: `publish_figure` Publish a figure, `publish_report` Publish a report, `publish_method` Publish a method, `publish_skills_matrix` Publish a skills matrix. Strategic: `set_target` Set a target, `change_strategy` Change a strategy, `capex_plan` Change the capex plan, `phase_out_date` Set a phase-out date, `pay_policy` Change the pay policy, `board_or_committee` Change the board or a committee, `join_initiative` Join an initiative. Operational: `change_process` Change a process, `change_site` Change a site, `change_product` Change a product, `change_supplier` Change a supplier.
   Without a `request` record the goal type is null. The stored `objective_type` is not used: the desk writes `strategic` for every goal.
9. **Our names.** `GET/PUT /api/engagement/desk/settings` gets `our_names`: up to 10 names of at least 3 characters, default `[]`. Test 5.2 looks for these only. `coalition_name` is not used: the desk stores the names of the other investors there, and a quote that names only them does not recognise us. A coalition that we belong to is added to `our_names`.
10. **The tests.** Each gives `yes`, `no` or `no_data` and one line of text. `F` is the first counted contact, `C` the date of the `change` record, `L` the last counted contact with a day before `C`. A test first looks at the tests it needs, in the order given: the first one that is not `yes` gives its answer (`no` or `no_data`) and the line `Needs test <id>.` Then `no_data` is checked, then `no`; otherwise it is `yes`.

    | Test | Needs | `no_data` | `no` |
    |---|---|---|---|
    | 1.1 Request on record | | the goal's description or the reason (`rationale`, else the `reason` record) is blank. Not asked for a dialogue | `interaction_class` is `Dialogue` |
    | 1.2 First contact | | no counted contact | |
    | 1.3 Answer asked for | 1.2 | every counted contact is a `Formal Letter` or `Email`, none has `answer_requested` true and one or more have no value | the same, and all have false |
    | 2.1 Later contact | 1.2 | | no counted contact on a day after `F` |
    | 3.1 Goal reached or partly reached | | no `change`, no kept promise, the goal has ended and its `result` is not `not_achieved` | no `change`, no kept promise, and the goal is active or its `result` is `not_achieved` |
    | 3.2 Proof of the change | 3.1 | no `change` record | |
    | 3.3 Not too early | 3.2, 1.2 | | `C` is less than 30 days after `F`, or before it |
    | 3.4 Not too late | 3.2, 1.2 | | there is no `L`, or `C` is more than 730 days after `L` |
    | 4.1 Our added value | | role is not `passive` and there is no `added_value` record | role `passive` |
    | 4A.1 Enough clues | 1.2 | fewer than 3 clues yes, but yes and no_data together 3 or more | yes and no_data together fewer than 3 |
    | 4A.2 A clue from the company | 1.2 | | neither clue 4 nor clue 5 is yes |
    | 4B.1 Obstacle on record | | | no `obstacle` record |
    | 4B.2 Worked on together | 4B.1 | | counted contacts with `about_obstacle` true, before `C` (without `C`: all), are on fewer than 2 days |
    | 4B.3 Obstacle removed | 4B.1 | no `obstacle_removed` record | its date is before the `obstacle` date or after `C` |
    | 5.1 Company document | | | no `recognition` record |
    | 5.2 Names us | 5.1 | `our_names` is empty | the quote has none of these names (case ignored, whole words, a line break counts as a space) |
    | 5.3 Names the goal | 5.1 | no `request` record | the quote has none of the `terms` (case ignored, a line break counts as a space) |

    A kept promise is a linked one with status `verified` or `Fulfilled`. A `recognition` dated before `F` makes 5.1 `no`; without a counted contact 5.1 is `no_data` when there is such a record. The goal is active as the desk decides it (`company_stewardship._is_active`).

11. **The five clues of 4A**, over the counted contacts before `C` (without `C`: all). No counted contact at all: every clue is `no_data`.
    1 *Repeated contact*: contacts on 3 days or more. 2 *Top-level contact*: a contact with level `Board / Chair`, `Lead Independent Director` or `C-Suite / Executive`; `no_data` when none has one and at least one has no level. 3 *Escalation*: a linked escalation stage above `private_engagement` dated on or after `F` and before `C`. 4 *Company came to us*: a contact on a day after `F` with `started_by` `company`. 5 *Promise before the change*: a linked promise with a day 1 day or more after `F` and before `C`. Clues 1, 3, 4 and 5 are otherwise `no`.
12. **Criteria and level.** Six criteria: `request` = 1.1 to 1.3, `follow_up` = 2.1, `outcome` = 3.1 to 3.4, `clues` = 4.1, 4A.1, 4A.2, `obstacle` = 4.1, 4B.1 to 4B.3, `recognised` = 4.1, 5.1 to 5.3. A criterion is `no` when one of its tests is no, else `no_data` when one has no data, else `yes`. A criterion that is not `no` takes the answer of the criterion below it when that one is not `yes` (`follow_up` below it `request`; `outcome` `follow_up`; the last three `outcome`).
    The level is the first `yes` of `recognised` (`5`), `obstacle` (`4B`), `clues` (`4A`), `outcome` (`3`), `follow_up` (`2`), `request` (`1`), else null. The names: `1 No influence`, `2 Not demonstrable`, `3 Probable`, `4A Very likely`, `4B Very likely`, `5 Recognised`.
13. **Class** (FIR page 32). Level null → null, `Not an engagement` for a dialogue. Level 1 → `No influence`. Level 2, or role `passive` → `Signal`. Level 3: goal type Transparency → `Signal`, else `Contributory`. Levels 4A, 4B, 5: goal type Transparency or role `active` → `Contributory`, else `Transformation`. Where the result depends on the goal type and it is null, the class is null.
14. **What is missing.** `missing` is one text or null. First: `Request of the goal`, when the class is null only because the goal type is. Else the line of the first test that is `no_data` by itself (not through a test it needs) in the first criterion above the level whose answer is `no_data`, in the order `request`, `follow_up`, `outcome`, `clues`, `obstacle`, `recognised`; the list ends at the first of `request`, `follow_up`, `outcome` that is `no`. Else null.
15. **Reportable.** A level is always shown; `reportable` is true only when the goal has ended (not active). Reports and the export of slice 3 use reportable levels only.
16. **API**, router `engagement_desk_voice.py`, prefix `/api/engagement/desk/voice`; reading needs a viewer, changing an analyst.
    `GET ""` → `{goals: [VoiceGoal], requests, rule}`; `rule` is `{"clues_needed": 3, "company_clues_needed": 1, "min_days": 30, "max_days": 730}`, `requests` a list of `{key, text, goal_type}`. `GET /{objective_id}` → `VoiceDetail`. `POST /{objective_id}/records`, `POST …/records/{record_id}/exclude` and `/restore`, `PUT …/links/{link_id}` (`linked` true/false, `type`, the details of decision 5), `POST …/links/{link_id}/exclude` and `/restore`; each answers with the `VoiceDetail`. `linked` false removes a stored link; on a row that is linked by itself it gives 422 `Exclude it instead.` `type` is needed for a contact without one (422 `Choose the kind of contact.`) and refused for one that has one; a promise or a stage takes neither `type` nor details (422). Unknown goal, record or row of another engagement: 404. `GET /file` → CSV with all goals and the header `Company,Goal,Theme,Goal type,Role,Level,Class,Request,Follow-up,Outcome,Clues,Obstacle,Recognised,Missing,Open`; criteria read `yes`, `no`, `no data`, the level its name.
    `VoiceGoal`: `objective_id`, `engagement_id`, `company_uuid`, `company`, `goal`, `theme`, `request`, `goal_type`, `role`, `open`, `closed_on`, `level`, `level_name`, `voice_class`, `criteria` (six keys), `missing`, `reportable`, `simulated`. `VoiceDetail` adds `version`, `tests` (id, name, criterion, state, text), `clues`, `records` (in use and excluded), `linked` and `not_linked` (contacts, promises, stages; what can never count has `why_not`).
17. **Page.** `#/stewardiq/voice`, entry `VOICE influence` after `Engagements`. Tabs `Engagements` and `Rules`. `Engagements`: criteria table, class grid with one button per field that filters the list, role toggle, search, toggle `All / Needs data`, the list in a scroll box, `Download CSV`. A goal without a goal type is in no field of the grid; below it `<n> goals have no goal type yet.` From slice 4 on a button `Client report` leads people with the right to see holdings to `#/stewardiq/reports/reports/new?kind=voice` with this year. A click on a goal opens a dialog with level, goal type, role, class, the six criteria with their tests, records, `Not linked to a goal`, `Add a record`. `Rules` shows decisions 4, 6, 8, 10 to 13 with the FIR wording as in the prototype. The company page and the engagement page change only through the shared form below.
    The form `Log contact` (`LogContact.tsx`, used on both) gets under `More details`: `Level of the contact person`, `Started by`, and for letters and e-mails `We asked for an answer`. `#/stewardiq/log` stays as it is; the dialog takes the details afterwards. Settings gets `Our names in company documents`.
18. **FIR grid in the existing export** (slice 3). A new Alembic revision replaces the views `v_voice_layer_a_external` and `v_voice_layer_a_internal_audit` as revision 0047 left them, with the same columns in the same order; downgrade restores exactly those. Only three things change, for stored assessments that are not held:
    `derived_voice_category`: level 1 → `N/A (No influence)`; level 2 → `Signal`; level 3 with goal type Transparency → `Signal`, else `Contributory`; level 4 or 5 with Transparency, with `coalition_role` `Active Participant`, or without a goal type → `Contributory`, else `Transformation`; `Passive Signatory` → `Signal` from level 2 on. The goal type is the view's own `COALESCE(ambition_level, INITCAP(objective_type))`. `voice_derivation_formula` says the same in words.
    `objective_status`: a closed goal without a stored one reads by `result`: `achieved` → `Closed - Achieved`, `partially_achieved` → `Closed - Partially Achieved`, `not_achieved` → `Closed - Unachieved`, no result → `Closed - Achieved` as today. Role caps, gates and stored levels do not change.
    **Rows from the rule.** One function in `layer_a.py` completes rows without a stored assessment whose goal is reportable and has a level; `layer_a.ledger` (export, Layer B drafts made from then on, runs) and `StewardshipSource.voice_ledger` use it. It sets: `reportable_influence_level` the whole number (4A and 4B → 4), `derived_voice_category` the class of decision 13 (`N/A (No influence)` for level 1; `Pending Assessment` when the class is null), `ambition_level` the goal type of the request, `reporting_gate_status` `REPORTABLE`, `validation_status` `Not Required`, `max_allowed_influence_cap` 3 for a passive role and else 5, `role_cap_check_pass` true, `influence_rationale` `Worked out by the VOICE rule: level <level name>.`, `voice_derivation_formula` `VOICE rule: <level name>, <goal type or "no goal type">, <role>`. Every other column stays. Case studies show the level of the rule for a closed goal, never a stored assessment.
19. **Client report** (slice 4). A new kind `voice` in Reports, title `VOICE influence report <year>`, with portfolios and the right to see holdings, like `client`. It has no sections and no case studies; it holds the goals closed in the year (`closed_at` day) of the companies those portfolios held at the end of any month of the year. The states draft, being read, approved, the second reader and the freezing are those of the other reports.
    `DeskReport` gets `voice`, null for the other kinds: `{goals: [{engagement_id, company, named, goal, goal_type, role, started_on, contacts, escalated, closed_on, result, level, level_name, voice_class, criteria, sources: [{shows, source}]}], open_goals: [{engagement_id, company, named, goal, goal_type, role, started_on, contacts, escalated}], unnamed}`. Sending for reading freezes it. `unnamed` counts the companies of the closed goals that stand there without their name. Both lists are sorted by what the reader sees, the named ones first, so that a place in the list gives no name away. `started_on` is the day of the goal; without one it is the day of its engagement, `started_with_engagement` is true and the screen and Excel write `1 Feb 2026 (engagement)`. No test of the rule reads it. An open goal that started after the year is left out. A request to pick case studies: 422 `This report has no case studies.`
    Files `pdf`, `pptx`, `xlsx` (another format: 422). All three hold, in this order: `Summary` (numbers of goals closed, of those with level 3 or higher, of goals still open, of companies without a name, and the sentence `Reporting carried out in accordance with the FIR – engagement assessment method VOICE.`); `Classes in <year>` (rows Transformation, Contributory, Signal, No influence, No class, All; columns Transparency, Operational, Strategic, No type, Total); `Goals closed in <year>` (Company, Goal, Goal type, Role, Level, Class); `Criteria met` (Company and the six criteria, `Yes`/`No`); `Sources` (Company, Shows, Source); `Method`. PowerPoint adds a bar chart of the goals by class after the classes.
    Excel adds at the end `FIR reporting fields`: Issuer, Goal, Goal type, Role, Started, Status, Closed, Result, Contacts, Escalation, Receptiveness, Level, Class, Evidence; the open goals stand there with status `Ongoing` and without level, class and evidence. A value that is missing reads `–`, receptiveness `Not recorded`, a goal without a level `No level`.
    A company is named only when the case study of that engagement is `named`. Otherwise it reads `<sector> company` or `A company`, its goal is the text of its request (without one: `Goal on <theme>`, or `Individual goal` for an engagement without a theme), and its sources show document kind and date only, no quote and no `source` text. When a company shown by name may no longer be named at approval: 409 `What may be shown of a case study changed since this report was sent. Send it back.`

20. **Design.** The owner asks for the new design (24 Dec 2026, 12:18 UTC). `DESIGN.md` and `frontend/src/styles/shapes.css` hold it, and the page and the report screens use only shared tokens and classes: `.page-bar`, `.tabs`, `.seg`, `.chips`, `.scroll-box`, `btn-primary`, `wg-button`, `--arp-*` for colours, `--r-*` for corners. No colour value and no radius number stands in the new CSS. Tables are square; dialogs have 12 px corners; buttons and fields 8 px, 32 px high, 13 px text, in table rows 28 px; toggles are round; the open tab has a straight line. Buttons and links are mid blue. Amber stands only on what is missing and a person can add; without anything missing there is none. A mark for yes, no and no data differs by shape, not only by colour. No thick bar on one side of a box.
    The files have a white ground, dark ink, hairlines, one sans font and mid blue `#2B6CD9` as the only accent.

21. **Bodies.** All answers are 200 with the `VoiceDetail`. Adding a record: `{version, kind, ...}` with the fields of decision 7 beside `kind`. Excluding a record or a link: `{version, reason}`, the reason not blank. Restoring: `{version}`. A link: `{version, linked, type?, level?, answer_requested?, started_by?, about_obstacle?, our_side?}`; on a row that is linked by itself `linked` true only stores the details. Excluding what is excluded or restoring what is not: 409. A row of another goal, or excluding or unlinking one that is not linked: 422. Unlinking an excluded row: 409, so that no exclusion is lost. `type` null is the same as no `type`. A detail that is sent as null reads `Not recorded`, also over what the contact log says. Unlinking a contact drops the kind a person chose, so that a wrong one can be chosen anew.
    In `VoiceDetail` a test is `{id, name, criterion, state, text}`, a clue `{id, name, state, text}` with `id` 1 to 5; `tests` lists 4.1 once, with criterion `clues`. An entry of `records` is the stored fields with `id`, `kind`, `by`, `at` and `excluded` (null or `{reason, by, at}`). An entry of `linked` and `not_linked` is `{id, kind, day, title, type, level, answer_requested, started_by, about_obstacle, our_side, by_itself, why_not, excluded}` with `kind` `contact`, `promise` or `escalation`; an excluded row stays in `linked`. `VoiceGoal.request` is the key of the request, `role` one of `bilateral`, `lead`, `active`, `passive`, `level` one of `1`, `2`, `3`, `4A`, `4B`, `5` as text.

## Acceptance

`G` is an engagement of a registry company with one goal, created through `POST /api/engagement/desk/engagements`, with a `reason` record unless a row says otherwise. Contacts are logged through `POST /api/engagement/companies/{ref}/contacts` as meetings unless a row says otherwise; `day n` is n days after the first one. `V` is `GET /api/engagement/desk/voice/{objective_id}`.
`G3` is `G` with contacts on day 0, 10 and 20, an `added_value` record, a `request` `set_target` and a `change` 1 of 1 on day 60.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | `G` without a reason and without a contact | `V` | level null, test 1.1 `no_data`, 1.2 `no_data`, `missing` is the line of 1.1 | holdout |
| AC-2 | 1 | `G` with one letter without `answer_requested` | `V` | level null, test 1.3 `no_data` | holdout |
| AC-3 | 1 | `G` with one letter, `answer_requested` false | `V` | level null, test 1.3 `no` | holdout |
| AC-4 | 1 | `G` with one letter, `answer_requested` true | `V` | level `1`, class `No influence` | holdout |
| AC-5 | 1 | `G` with two meetings on the same day | `V` | level `1`, test 2.1 `no` | holdout |
| AC-6 | 1 | `G` with meetings on day 0 and day 1 | `V` | level `2`, class `Signal`, test 3.1 `no` | holdout |
| AC-7 | 1 | meetings on day 0 and 10, a `change` on day 29 | `V` | level `2`, test 3.3 `no` | holdout |
| AC-8 | 1 | the same with the `change` on day 30 and a `request` `set_target` | `V` | level `3`, class `Contributory` | holdout |
| AC-9 | 1 | the same with `request` `publish_figure` | `V` | level `3`, class `Signal` | holdout |
| AC-10 | 1 | meetings on day 0 and 100, a `change` on day 830 | `V` | level `3`, test 3.4 `yes` | holdout |
| AC-11 | 1 | the same with the `change` on day 831 | `V` | level `2`, test 3.4 `no` | holdout |
| AC-12 | 1 | meetings on day 0 and 10, a `change` dated before day 0 | `V` | level `2`, tests 3.3 and 3.4 `no` | holdout |
| AC-13 | 1 | `G3` | `V` | level `3`; clue 1 `yes`, clue 2 `no_data`, test 4A.2 `no` | holdout |
| AC-14 | 1 | `G3`, one contact with level `Board / Chair`, a promise made on day 10 | `V` | level `4A`, class `Transformation`, test 4A.1 `yes` | holdout |
| AC-15 | 1 | `G3`, one contact with level `Board / Chair`, an escalation dated between first contact and change, no promise | `V` | three clues `yes`, test 4A.2 `no`, level `3` | unit |
| AC-16 | 1 | AC-14 without the `added_value` record | `V` | level `3`, test 4.1 `no_data` | holdout |
| AC-17 | 1 | `G3` with an `obstacle` on day 5 and an `obstacle_removed` on day 50, one contact `about_obstacle` | `V` | level `3`, test 4B.2 `no` | holdout |
| AC-18 | 1 | the same with two contacts on two days `about_obstacle` | `V` | level `4B` | holdout |
| AC-19 | 1 | `our_names` `["Example House"]`; `G3` with a `recognition` on day 70 whose quote has `Example House` and a term of the request | `V` | level `5`, level_name `5 Recognised` | holdout |
| AC-20 | 1 | the same, the quote has `our investors` instead of the name | `V` | level `3`, test 5.2 `no` | holdout |
| AC-21 | 1 | AC-14 on an engagement with `coalition_role` `Active Participant` whose contacts have `our_side` | `V` | role `active`, level `4A`, class `Contributory` | unit |
| AC-22 | 1 | `G3` on an engagement with `coalition_role` `Active Participant`, no contact with `our_side` | `V` | role `passive`, level `3`, class `Signal`, test 4.1 `no` | unit |
| AC-23 | 1 | the 24 boundary cases of the prototype, stored with input and expected level in `backend/tests/data/voice_rule_cases.json` | the rule | the level of each case | unit |
| AC-24 | 1 | `G3` without the `request` | `V` | level `3`, `goal_type` null, class null, `missing` `Request of the goal` | holdout |
| AC-25 | 1 | an engagement with two goals and a logged meeting | `V` of the first goal | the meeting is in `not_linked`, test 1.2 `no_data` | holdout |
| AC-26 | 1 | AC-25 | `PUT …/links/contact:<id>` `linked` true | test 1.2 `yes` for the first goal; still `no_data` for the second | holdout |
| AC-27 | 1 | a row of `stw_activities` with channel `PM Voice Capture` | `PUT …/links/contact:<id>` | 422; in `V` it has a `why_not` | holdout |
| AC-28 | 1 | a row of kind `other`, channel `Formal Letter`, `workflow_status` `draft` | `PUT …/links/contact:<id>` | 422 | holdout |
| AC-29 | 1 | `G3` | exclude the `change` with a reason | level `2`; the record is in `records` with the reason, who and when | holdout |
| AC-30 | 1 | AC-29 | restore it | level `3` | holdout |
| AC-31 | 1 | `G3` | add a second `change` | 409 `Exclude the stored record first.` | holdout |
| AC-73 | 1 | AC-29, then a second `change` | restore the first | 409 `Exclude the stored record first.` | holdout |
| AC-74 | 1 | `G` without a contact, with a `recognition` | `V` | tests 2.1, 4A.2 and 5.1 `no_data` | holdout |
| AC-75 | 1 | `G3` with a `recognition` on day 70, no `our_names`, `coalition_name` set | `V` | test 5.2 `no_data`, level `3` | holdout |
| AC-76 | 1 | `G3` with an `obstacle` on day 50 and an `obstacle_removed` on day 40 | `V` | test 4B.3 `no` | holdout |
| AC-77 | 1 | `G` with one contact | `PUT …/links/contact:<id>` `linked` false | 422 `Exclude it instead.` | holdout |
| AC-32 | 1 | `G3` | add a record with the `version` of before the last change | 409 `Someone else changed this. Reload and try again.` | holdout |
| AC-33 | 1 | `G` | add a `request` with a term that is not in the goal | 422 with `This term is not in the goal.` | holdout |
| AC-34 | 1 | `G` | add a `change` dated tomorrow; one with proven 2 of 1 | 422 each | holdout |
| AC-35 | 1 | `viewer1` | `POST …/records` | 403 | holdout |
| AC-36 | 1 | an engagement with `interaction_class` `Dialogue` | `V` | level null, class `Not an engagement`, test 1.1 `no`, `missing` null | unit |
| AC-37 | 1 | `G3` open, then closed as `reached` | `V` | `reportable` false, then true; the level is the same | holdout |
| AC-38 | 1 | meetings on day 0 and 10, the goal closed `not_reached` | `V` | level `2`, test 3.1 `no` | holdout |
| AC-39 | 1 | meetings on day 0 and 10, the goal closed `reached`, no `change` | `V` | level `2`, test 3.1 `no_data`, and `missing` is its line | holdout |
| AC-40 | 1 | several goals | `GET /api/engagement/desk/voice` | one entry per row of `stw_objectives`; level and class are those of `V` | holdout |
| AC-41 | 1 | the same | `GET …/voice/file` | CSV with one line per goal and the columns company, goal, goal type, role, level, class, six criteria, missing, open | holdout |
| AC-42 | 1 | 1,000 goals with 3 contacts each | `GET /api/engagement/desk/voice` | at most 15 SQL statements | unit |
| AC-43 | 1 | any sequence of add, link, exclude and restore on one goal (`tests/state_models/test_voice_facts.py`) | after each | `VF1`: at most one record of a kind is in use | unit |
| AC-66 | 1 | the same | after each | `VF2`: every test equals the result without the excluded records and rows | unit |
| AC-67 | 1 | the same | after each | `VF3`: the version rises by one per stored change and not on 409 or 422 | unit |
| AC-44 | 1 | the demo pack freshly imported | `GET /api/engagement/desk/voice` | the goals `wrdemo_basf_e1_o1`, `wrdemo_basf_e1_o2`, `wrdemo_rwe_e1_o1`, `wrdemo_rwe_e1_o2` are there with `level` null | unit |
| AC-45 | 2 | an engagement with two goals and a logged meeting, `analyst1` | journey: StewardIQ, `VOICE influence`, open the first goal, link the meeting, add a reason, reload, open it again | `At least 1 No influence`; the meeting stands under `Records used` | holdout |
| AC-46 | 2 | a goal at level 2 with a Strategic request | click the grid field level 2, Strategic, then again | first only goals of that field, then all | evaluator |
| AC-47 | 2 | the page | tab `Rules` | 17 tests with yes, no, no data and FIR wording, the five clues, the limits 3 of 5, 30 days, 730 days, and the 15 requests | evaluator |
| AC-48 | 2 | `viewer1` | open a goal | no button that changes anything | holdout |
| AC-49 | 2 | an open engagement with one goal, opened from its own page; `Log contact`, kind Letter, `We asked for an answer` ticked, level `Investor Relations` | save, open the goal on the VOICE page | test 1.3 `yes`; the contact shows its level | holdout |
| AC-50 | 2 | the page at 1440, 1280 and 390 px, light and dark | look at it | as the prototype; no sideways scroll of the page, no overlap | evaluator |
| AC-68 | 2 | a goal at level 2 with a request | journey: add a `change` in the dialog, exclude it with a reason, reload, restore it | level 3, level 2, level 3 | holdout |
| AC-69 | 2 | `Settings` | type a name under `Our names in company documents`, save, reload | the name is there | holdout |
| AC-70 | 2 | goals with and without missing data | use search, role toggle, `Needs data`, `Download CSV` | the list follows each; the file downloads | evaluator |
| AC-51 | 3 | stored assessments: level 1; level 3 validated with Transparency; level 4 validated, `Active Participant`, Strategic | `GET /api/stewardship/reporting/layer-a` | `N/A (No influence)`; `Signal`; `Contributory` | holdout |
| AC-52 | 3 | a stored level 4, validated, `Individual`, Strategic | the same | `Transformation`, level 4 | holdout |
| AC-53 | 3 | goals closed with `result` `not_achieved` and `partially_achieved`, no `objective_status` | the same | `Closed - Unachieved` and `Closed - Partially Achieved` | holdout |
| AC-54 | 3 | `G3` closed, no stored assessment | the same | level 3, class `Contributory`, `REPORTABLE`, the rationale of decision 18 | holdout |
| AC-55 | 3 | `G3` open, no stored assessment | the same | `IN PROGRESS - UNSCORED`, no level | holdout |
| AC-71 | 3 | AC-14 closed; AC-24 closed; no stored assessment | the same | level 4 with rationale `Worked out by the VOICE rule: level 4A Very likely.`; level 3 with `Pending Assessment` | holdout |
| AC-72 | 3 | AC-54 | the VOICE ledger of the semantic API | the same level and class as the export | holdout |
| AC-56 | 3 | a database on the revision before | upgrade, downgrade, upgrade | no error; the same columns in the same order; after the downgrade `pg_get_viewdef` of both views is the text from before the upgrade | unit |
| AC-57 | 4 | a portfolio that held `X` in the year, `G3` of `X` closed in it, a goal of `Y` that it did not hold | `POST /api/engagement/desk/reports` kind `voice`, `GET` it | `voice.goals` has one entry, level `3`, class `Contributory` | holdout |
| AC-58 | 4 | a user without `holdings_reader` | `POST /reports` kind `voice` | 403 `You may not see holdings.` | holdout |
| AC-59 | 4 | AC-57, the case study of `X` not `named` | the three files | no file contains the name of `X` or the `source` text; each has `<sector> company` | holdout |
| AC-60 | 4 | AC-57, the case study `named` | the three files | each has the name of `X`, the level name, the class and the FIR sentence | holdout |
| AC-61 | 4 | AC-57 | `GET …/file?format=docx` | 422 | holdout |
| AC-62 | 4 | AC-60 sent for reading, then the `change` excluded | `GET` the report | level and class are those of before | holdout |
| AC-63 | 4 | AC-60 sent for reading, then naming taken back | approve | 409 with the text of decision 19 | holdout |
| AC-64 | 4 | `monitor1` with `holdings_reader`, the VOICE page | journey: `Client report`, choose a portfolio, `Create`, choose `Excel`, `Download`, reload | the heading `VOICE influence report <this year>`; the file name ends on `.xlsx` | holdout |
| AC-65 | 1 | existing contacts and engagements | the hidden tests of `engagement-desk` | pass as before; `POST …/contacts` without the new fields is accepted | holdout |
| AC-78 | 2 | the VOICE page, dark and light | read the computed styles of the first `.seg`, a primary button in the dialog, the dialog, the open tab and a table cell | `.seg` radius 999px; button radius 8px, height 32px, text 13px, background `rgb(43, 108, 217)`; dialog radius 12px; tab radius 0px; table radius 0px | holdout |
| AC-79 | 2 | the VOICE page at 390 px | open a goal | `document.documentElement.scrollWidth` is at most 390; the dialog is inside the window | holdout |
| AC-80 | 2 | the new CSS files | search for hex, `rgb(` and `border-radius` with a number | none | unit |
| AC-81 | 2 | a goal without missing data; a goal with | look at the page | amber only on the missing fact | evaluator |
| AC-82 | 4 | the report screens and the three files of AC-60, light, dark and 390 px | look at them | as decision 20 and the prototype; nothing cut off | evaluator |

No row of an earlier spec is superseded.

Must not change: stored assessments, levels and reports (AC-52, AC-65); the four existing report kinds; closing an engagement.
