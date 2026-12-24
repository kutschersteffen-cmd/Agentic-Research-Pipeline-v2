# RFP answers with live StewardIQ figures, case studies and one page to review them

Status: Approved 2026-12-23. The owner approved the content ("Ja, Zahlen und Fallstudien") and the page ("fine. übernehmen", "Ja, so übernehmen") on 23 Dec 2026. The acceptance table was checked with the spec-critic (two rounds, 25 findings, all worked in) and released by the writing thread under the owner's standing rule for decisions; the owner has not read this file.
Slug: `rfp-live-figures`
Risk: every slice is `risk:normal`. No Alembic revision, no change to stored rows, no new dependency.
Size: `M`, four slices, one PR each. Each PR says `Spec: rfp-live-figures` and has a `Rows:` line with single ids.
Prototype of the page: https://claude.ai/artifact/MfV2ssLoKm15LXuhGvfe3T. It fixes look and order; this spec wins where they differ. Its investors, companies and figures are invented and must not appear in the app or the demo pack.
Depends: slice 2 needs PR 1107, slice 1 of `company-360` (the escalation stages) and PR 1124 (`engagement-votes-targets`) on `main`; slice 3 needs slice 2; slice 4 needs slice 3 and slice 2 of `company-360`. Slice 1 needs PR 1107 only.

## Summary

People who answer investor questionnaires read, correct and approve all answers on one page, without switching between a table and an answer. Questions about engagement, emissions, escalation and voting are drafted from
the figures ARP holds today, with the day they are from, and questions for an example from a released case study. From a company's Stewardship tab a released case study goes into an open RFP question with a few clicks.

## Basis (v2 `main` 8b95ea39)

- `rfp/draft.py::draft_answer` tries the library entries alone, then adds reference documents by priority. `_passes` accepts a number only from the question, a cited entry or a quoted span; `fact_check` asks a second model.
- `rfp/stewardship_bridge.py` adds a text of live evidence as a reference document, only after a tick under Steps, Draft again. Ranked against other documents it reached the model for 1 of 6 test questions; it counts votes over all years.
- PR 1107: an answer that cites that evidence (`cites_live`) opens again and is no library entry.
- `domains/stewardiq/desk/figures.py::figures(dsn, year, sees_holdings)`; `vote_stats.py::stats`; `case_studies/store.py::CaseStudies`; settings of the desk in `desk/desk_settings.py` (`app_documents`, `engagement_settings/settings`).
- The page: `frontend/src/pages/RfpAnswers.tsx` at `#/agent?mode=rfp&project=<id>`; the chat box below it belongs to `frontend/src/pages/Agent.tsx`.

## Decisions

1. **The code writes the numbers.** The model writes a placeholder, the code replaces it. A StewardIQ number the model types itself fails the step.
2. **Always on.** There is no tick. Whether figures or case studies are offered depends on the words of the question alone.
3. **Figures are of one day.** The draft stores the value and the day. Nothing changes them afterwards; the answer says the day.
4. **Not in the library.** An answer that uses a figure or a case study is written into the investor's file and never becomes a library entry.
5. **No company in a figure.** Companies are named only by a case study that is released and may be named.
6. **Our own votes only** (source `vds`). Filed votes of the index fund are never given as ours.
7. **Holdings.** The share of financed emissions is one percentage for the whole house. It is offered only when the person who started the run has the right `holdings_reader`. Once in an answer, everyone who may read the RFP sees it.
8. **A second person approves**, as today. Nothing here approves, sends or downloads by itself.

## Slice 1: one page for all answers

- **Bar** above the list: file name; `Due <15 January 2027>` when there is a due date; progress `<n> of <m> approved` with one short segment per question; a filter `All` / `Open`; `Download Excel` or `Download Word`.
  Open = neither approved nor left blank. Download is always possible; while questions are open it writes only the approved answers, as today. The fold `File` under Steps goes away.
- **List.** Every question stands below the one before it, divided by a hairline, no boxes: `Q<n>`, the question, its status, the whole answer, the source chips. The list scrolls in itself; the bar and the chat box stay. The table of questions goes away.
- **The open question** has the answer as an editable field, its ticks, `Leave blank` and `Approve`. A click on another question opens that one. One is open at a time. The page opens on the first question that waits for a person, as today.
  Typed text that is not saved stays when another question is opened; then the field shows `Discard` and `Save answer` in place of the decision, as today. The rules who may edit, approve or reopen, the comparison with the approved answer, the wording check and the message `A second person is needed: …` stay.
- After `Approve` or `Leave blank` the next open question below opens, after the last one the first open one. When none is left, no question is open and the heading `All <n> questions are done` stands at the top of the list.
- A settled question shows its answer as text. Opened, it has `Reopen`.
- **Source chips** under an answer, one per source: `Approved answer <Unchanged | n% unchanged>` for the base entry, `Approved answer` for another entry, `Document <title>`. A click shows that source in the right panel under `Sources`; at widths where the panel is not docked it opens as a sheet from the bottom with `Close`.
  The chip of the source shown has `aria-pressed="true"`.
- **What stays:** `Approve <n> unchanged answers` with its tick, `Read the rest`, `Assigned to me`, the text while a run works, the results of a change with `Undo this change`. They stand between the bar and the list.
- **Dropping a file** (`.xlsx`, `.docx`) anywhere on the RFP pages opens the list of RFPs with the file already chosen, so that investor and due date can be typed. Another type: `Only Excel (.xlsx) and Word (.docx) files can be read.` A viewer cannot drop a file. With unsaved text on the page the drop is refused with `Save or discard your text first.`
- **No frame for the upload.** On the list of RFPs `Upload a questionnaire` is a button in one line with its hint; the dashed frame goes. While a file is dragged over the page its background takes the hover fill and the text `Drop the questionnaire to start an RFP` appears; no frame, dashed or solid, at any time.
  A decision on the open question has no frame either.
- **Chat box** on an RFP: one line high until something is typed; its placeholder is `Change Q<n>, for example: make it shorter`, without an open question `Change the answers, for example: make Q2 shorter`.
- The address may carry `&question=<id>`: that question is open and in view. An id that is not in the RFP is ignored.

## Slice 2: figures as a source

**When.** Figures are offered when the question contains, ignoring case, one of `stewardship`, `engage`, `dialogue`, `escalat`, `commitment`, `financed emission`, `pcaf`, `proxy`, `vote`, `voting`, `agm`, `annual general meeting`, `shareholder meeting`.
**Years.** Every year from 2000 to the current one that the question names, at most the three latest; `last year` and `previous year` count as the year before the current one. Two years joined by `to`, `-`, `–` or `until`, or as `between … and …`, name every year between them too. Without any, the current year. A question that names only later years is offered no figures.
**Groups.** Each group of each year is one source. A figure without a value is left out; a group without a headline is left out.

| Label (id) | Headline, placeholder `count` (`share` for `emissions`) | Further figures: placeholder, label of the row | Left out when |
|---|---|---|---|
| Engagements (`engagements`) | number of `figures(year).engagements` | `target` (no row, it is `of`); `companies`, `Companies`; `theme_<theme_id>`, the theme's name, most engagements first, then by name | the number is 0 |
| Contacts (`contacts`) | the five kinds together | `call` `Calls`, `meeting` `Meetings`, `letter` `Letters`, `email` `E-mails`, `shareholder_meeting` `Shareholder meetings` | the number is 0 |
| Financed emissions covered (`emissions`) | `covered_pct` of the last point | `target`: its `target_pct` (no row, it is `of`) | decision 7; no value |
| Overdue commitments (`commitments`) | open commitments of open engagements with a due date before today | `companies`, `Companies` | not the current year; no engagement stored |
| Escalations (`escalations`) | open engagements whose current stage (`company-360`, decision 2) is 2 or higher | `stage_<n>`, the label of the stage, lowest first, only stages that occur | same |
| Votes (`votes`) | items with a decision (`voted`), source `vds`, at meetings of the year dated up to today | `meetings` `Meetings`; `against` `Against management`; `against_share` `Share against management` = against ÷ these items | the number is 0 |

- **Open** engagement = status `open` or `stalled`. A row stands in the source in the order of this table.
- **As of:** today for the current year, 31 December for an earlier one; for `emissions` the day of the holdings used (`emissions.as_of`). Today is the UTC day.
- **Form:** whole numbers as `1,234`, shares as `43.8%`.
- **Target.** The `total` of the year from spec `engagement-votes-targets` (`desk/target_path.py::engagement_targets`), typed on Settings → `Targets`. Null or 0 means no target. This spec stores no target of its own.
- **Drafting** (new module `backend/arp/domains/stewardiq/rfp_figures.py`, reached through `stewardiq.public`; wired into `arp.rfp` through a hook in `wire()`, so `arp.rfp` imports nothing of StewardIQ). For a question with figures or case studies the first step shows the model the library entries and all offered figures, each with its placeholder,
  for example `{{engagements.2026.count}}`, its label, its value and its day (`{{<group>.<year>.<placeholder>}}`); the later steps add the documents as today. The model may use entries, figures or both. The prompt says that a number a figure gives comes from the figure, never from an entry.
  The step fails on an unknown placeholder and on a number that comes neither from a placeholder nor from today's allowed sources; the year of a figure used is allowed too. The second model gets the finished text and the figures used, as sentences with their values. A draft that uses only figures needs no quote.
- **The day in the answer.** The code adds a last sentence `Figures as of 23 December 2026.`, with several days `Figures as of 30 November 2026 and 23 December 2026.`, earliest first. A placeholder for the day is not offered.
- **Flags.** `check figure` as today. New flag `simulated figures` when a used group is simulated. This is worked out per group, not from `figures().simulated`: `engagements`, `commitments` and `escalations` when a counted engagement is simulated, `contacts` when an engagement with a counted contact is, `emissions` when a held position used or a Transition engagement that counts as covering is, `votes` never. Its tick reads `Simulated figures seen`. Like every flag it blocks `Approve` until it is ticked. It is worked out from the stored sources, so an edit keeps it.
- **Stored source:** `{"kind": "figure", "figure": <group id>, "year": 2026, "label", "value", "of", "as_of": "2026-12-23", "simulated": false, "rows": [{"label", "value"}]}`; label, value, `of` (the target, or null) and rows are the texts shown, `year` is a number. One source per group and year used, with all its rows. `RfpSourceOut` gains the kind `figure` and these fields; `quote` is `""` for it.
- **Page.** The chip reads `Engagements 286 of 400`, for a year before the current one `Engagements 2025 240`. The panel shows the label, `StewardIQ, as of 23 December 2026`, the rows as a small table and for the first three groups the link `Open the figures` to `#/stewardiq/reports`, for `votes` `Open the votes` to `#/proxybeacon/analytics`; the other two have no link.
  For an answer with a source of kind `figure` or `case_study` the page does not say `From approved answers only`, and the decision text does not mention the library.
- **Chat box.** A rewrite (`refine/rfp_ops.py`) drafts with the figures offered now, by the same rules, and also with the groups the answer already uses; so it brings today's figures and today's day. The holdings right is that of the person who asks. Undo puts the old answer and its sources back.
- **Inbox.** An RFP answer there lists a figure as `<chip text>, as of <day>` and a case study as `<title>`, without an empty quote; the new flags have the same texts as on the page. Taking back the approval of an answer with such a source gives it its earlier status and touches no library entry, as PR 1107 does for the old evidence.
  Approving stores the approver as `approved_by` on each source of these kinds (and of the old evidence); only that person can take the approval back in the Inbox, as the owner of the library entry decides it for other answers.
- **The old evidence goes.** `live_stewardship_refdoc` and the tick `Live StewardIQ evidence (external-safe)` are removed. `include_live_stewardship` stays in the request, is ignored and is marked deprecated. Answers stored with the old source open as after PR 1107.
- A failure while the figures are read is logged, and the question is drafted without them; the run goes on. The figures of a year are read once per run.

## Slice 3: released case studies as a source

- **When.** The question contains `case stud`, or `example` together with a word of slice 2.
- **Which text.** For every engagement with a released case study: the named version when the case study's `naming` is `named` and that version is released; else the anonymous one when it is released; else none. The text is the released content, never the current record.
  The three that fit the question best (the ranking of the reference documents, `_rank`) are shown whole to the model, together with entries and figures.
- **How the model cites it:** `Cited` gains `case_study_id` (the `issue_id`); exactly one of `entry_id`, `document_id` and `case_study_id` is set.
- Quotes and numbers are checked against the released text as for a document. Naming follows from the version shown: of an anonymous one the model never gets the company's name.
- **Stored source:** `{"kind": "case_study", "issue_id", "slot": "named" | "anonymous", "content_sha256", "title", "released_at", "quote"}`; `title` is `<company>, <theme>`, of an anonymous one `Anonymous, <theme>`. The chip reads `Case study <title>`, the panel shows the title, `Released on <day>`, the quote and a link to the case study.
- **Withdrawn since.** A cited version is *gone* when it is no longer the one released (`content_sha256`) or no longer the one that rule `Which text` picks. `POST …/approve` then answers 409 `The case study was withdrawn or released again. Change this answer first.`, also from the Inbox; `approve-unchanged` never contains such an answer. An answer already approved stays.
  Ways out: a rewrite in the chat box, which offers only what is released now; inserting the case study again (slice 4); `Leave blank`; or a person's edit. Saving an edit of an answer whose version is gone sets `"withdrawn": true` on that source and the flag `withdrawn case study`, whose tick reads `Withdrawn case study: text checked`; with it the answer can be approved.
  The source stays, so the answer never enters the library; its chip reads `Case study withdrawn`. The next rewrite or insert replaces the source.
- **Chat box.** A rewrite also offers the case study the answer already cites, when it is not gone.

## Slice 4: Use in RFP Q&A

- **Button** `Use in RFP Q&A` in the head of a company's Stewardship tab, beside `Log engagement`, `Start engagement` and `Export`; not shown to a viewer.
- It opens the pane `RFP` in the context panel, like `Export`; the app has no dialogs. **No released case study** of this company: `No case study of this company is released yet.` with a link per engagement to its case study page. **No open RFP:** `No RFP has an open question.` with a link to the RFPs.
- Else: the case study (only the version the rule of slice 3 picks; preselected when there is one), the RFP (those with an open question, newest first), the question (search and a list that scrolls in itself, open questions only, `Has a draft` where there is an answer) and a preview of the text. Picking a question with a draft shows `This replaces the draft.`
  `Insert as draft` stores it, then the pane reads `Inserted in Q<n> of <investor>.` with a link to that question (`&question=<id>`).
- `GET /api/rfp/case-studies?company_uuid=<uuid>` (analyst) → `{"released": [{issue_id, title, slot, released_at, content_sha256, text}], "engagements": [{company_id, issue_id, theme}]}`; 404 for an unknown company.
  `POST /api/rfp/projects/{id}/questions/{qid}/case-study` (analyst) with `{issue_id, content_sha256, seen_answer}` → the RFP. 409 `The answer has changed. Load the RFP again.` when the stored answer is not `seen_answer`; 409 `This question is already settled.`; 409 `The case study is no longer released.` when the version picked now has another hash; 404 for an unknown RFP, question or engagement.
- **The text** is put together by the code without a model: `<title>, <period>`, then the parts Reason, Goal, Result and Next step of the released version, each as its own paragraph `<name of the part>: <text>`, joined by one blank line; an empty part is left out. No timeline.
  The question gets this answer, the status `edited`, the person as last editor, the flags `flags_for` gives, and the case study as its only source; its `quote` is everything after the first line, trimmed.

## Non-goals

- The prototype's boxes around questions, dashed pills, a permanent upload area, `Approve All Drafts`, Markdown and CSV export, a second entry for RFP in StewardIQ, answers by keyword and filler sentences.
- Figures of a single portfolio or client; a target per theme in an answer.
- Refreshing a figure by itself. `Draft again` drafts open questions without an answer, as today; a rewrite in the chat box brings today's figures.
- A tracker or control answer (`#/stewardiq/tracker`): such questions stay with the library and the documents.

## Superseded rows

- `2026-12-14-research-workbench`: AC-64 (tab `Answer` in the panel) is retired with slice 1. `2026-12-13-legacy-screens-linear`: AC-11 keeps its part on `All RFPs`.
- `fast-rfp-and-reports`: its non-goal "Answers from live app data beyond today's stewardship bridge" no longer holds. AC-38 stays; AC-48 now reads the texts `<n> of <m> approved` and, while a run works, `<n> of <m> answered`.
- The own tests of the old evidence (`backend/tests/test_rfp_stewardiq_bridge.py`, the tick in `RfpBatches.test.tsx` and `Wave1AgentUx.test.tsx`) are retired with slice 2; its PR lists them.

## Test setup

`T` = an empty database with one RFP of investor `Northfield`, an Excel file with the questions named in the row, and the stand-in model (`arp/standins.py`). "Year Y" is the current year. `E3` = three open engagements with an answered meeting in Y at two companies: two on the theme `transition`, one on `corporate_governance`, none simulated.
The stand-in returns the text given in the row as its draft and finds nothing in the check, unless the row says otherwise. Approver = `approver1`, another approver = `approver2`, analyst = `analyst1`, signed in by token; never the user without a token, who may approve their own work. Holdout rows need no real model and no demo pack unless named.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | T with 3 drafted answers, approver | open `#/agent?mode=rfp&project=<id>` | all 3 questions and all 3 answers are visible as text or in a field; there is no table `Questions`; exactly one `textarea` named `Answer` | holdout |
| AC-2 | 1 | same | look at the bar | it shows the file name and `0 of 3 approved` | holdout |
| AC-3 | 1 | same, no flags | `Approve` on Q1 | Q1 reads `Approved`, the bar `1 of 3 approved`, and the field `Answer` holds Q2's answer | holdout |
| AC-4 | 1 | same, Q1 and Q2 approved | `Leave blank` on Q3 | no `textarea` named `Answer`; the heading `All 3 questions are done` | holdout |
| AC-5 | 1 | same, Q1 open and Q3 approved | `Approve` on Q2 | Q1 is open | unit |
| AC-6 | 1 | Q1 approved, filter `All` | press `Open` | Q1 is not in the list, Q2 and Q3 are | holdout |
| AC-7 | 1 | Q1 approved | open Q1, press `Reopen`, reload | Q1's status reads `Second person` and it has no `Approve`; the bar reads `0 of 3 approved` | holdout |
| AC-8 | 1 | an answer with the flag `check figure` | open it | `Approve` is disabled until `Figures checked` is ticked | holdout |
| AC-9 | 1 | text typed in Q1 and not saved | open Q2, then Q1 | the typed text is in the field, with `Discard` and `Save answer` | unit |
| AC-10 | 1 | an answer from an entry, unchanged | look at its chips, click it | the chip reads `Approved answer Unchanged`; the panel shows the entry's source; the chip has `aria-pressed="true"` | holdout |
| AC-11 | 1 | same at 390 px | click the chip, then `Close` | the source covers the lower part of the page, then is gone | evaluator |
| AC-12 | 1 | an analyst on an open RFP | drop `new.xlsx` on the page | the list of RFPs shows `new.xlsx` and the field `Investor` has the focus; no RFP is stored yet | unit |
| AC-13 | 1 | same | drop `new.pdf` | `Only Excel (.xlsx) and Word (.docx) files can be read.` | unit |
| AC-14 | 1 | Q2 open | look at the chat box | placeholder `Change Q2, for example: make it shorter` | holdout |
| AC-15 | 1 | T with 3 questions | open the address with `&question=<id of Q3>` | the field `Answer` holds Q3's answer | holdout |
| AC-16 | 1 | T with 60 answers, 1440x900 | scroll the list to its end | bar and chat box have not moved; the page itself does not scroll | evaluator |
| AC-17 | 1 | must not change: an answer last edited by the approver, second person required | open it | no `Approve`; the text contains `A second person is needed` | holdout |
| AC-18 | 1 | must not change: one approved, one open answer | `Download Excel` | the file holds the approved answer, the other cell is empty | holdout |
| AC-19 | 1 | Marine and Schneeweiß, 1440 and 390 px | look at the page with the demo pack | no border around a question, no horizontal page scroll, amber only on statuses that wait for a person | evaluator |
| AC-20 | 2 | T, E3, target of Y 400 (`PUT /api/engagement/desk/figures/<Y>/targets` with `total` 400); question `How many engagements did you conduct in Y?`; draft `We held {{engagements.Y.count}} engagements; our target is {{engagements.Y.target}}.` | the job ends | the answer is `We held 3 engagements; our target is 400. Figures as of <today>.`, status `drafted` | holdout |
| AC-21 | 2 | same | `GET /api/rfp/projects/{id}` | the only source has kind `figure`, figure `engagements`, year Y, value `3`, of `400`, as_of today; its rows are `[{"label": "Companies", "value": "2"}, {"label": <name of the theme transition>, "value": "2"}, {"label": <name of corporate_governance>, "value": "1"}]` | holdout |
| AC-22 | 2 | same, draft `We held 3 engagements.` without a placeholder and without a citation | the job ends | status `no source`, empty answer | holdout |
| AC-23 | 2 | same, draft with `{{engagements.Y.unknown}}` | the job ends | status `no source`; the text `{{` is in no stored answer | holdout |
| AC-24 | 2 | same as AC-20 with no `include_live_stewardship` in any request | upload | the result of AC-20: nothing has to be ticked | holdout |
| AC-25 | 2 | AC-20's answer | approve it with its flags | `GET /api/rfp/library` has as many entries as before | holdout |
| AC-26 | 2 | question `Where is your registered office?` | the job ends | the prompt the stand-in got contains no `{{` | unit |
| AC-27 | 2 | questions with the texts `in 2025`; `last year`; `in <Y-3>, <Y-2>, <Y-1> and <Y>`; `from <Y-3> to <Y>`; `in <Y+1>`; no year | the offered years | 2025; Y-1; Y-2, Y-1 and Y; the same three; none; Y | unit |
| AC-28 | 2 | an engagement answered in Y-1 only | question on Y-1 | as_of is 31 December of Y-1; the answer ends with `Figures as of 31 December <Y-1>.` | unit |
| AC-29 | 2 | holdings with emissions; the run started by a user without `holdings_reader` | question on financed emissions | the prompt contains no `emissions.` placeholder | unit |
| AC-30 | 2 | same, started by a user with it; covered 43.75 % | same, draft with the placeholder | the answer contains `43.8%`; as_of is the day of the holdings | unit |
| AC-31 | 2 | an open commitment due yesterday of an open and one of a stalled engagement at two companies, one due today, one verified, one of a closed engagement due yesterday | the group `commitments` | value `2`, `Companies` `2` | unit |
| AC-32 | 2 | open engagements at stages 1 and 2, a stalled one at stage 4, a closed one at 5 | the group `escalations` | value `2`; one row each for the labels of stages 2 and 4 | unit |
| AC-33 | 2 | past meetings in Y with 4 decided `vds` items, 1 against management, one `vds` item without a decision, a `vds` item at a meeting tomorrow, and filed items of the index fund | the group `votes` | value `4`, against `1`, share `25.0%` | unit |
| AC-34 | 2 | only filed votes of the index fund | same | the group is not offered | unit |
| AC-35 | 2 | E3 with one simulated engagement | AC-20's question | flags contain `simulated figures`; approve without it in `confirmed_flags` is refused as for any other flag | holdout |
| AC-36 | 2 | reading the figures raises an error | the job ends | the other questions are drafted, run status `done` | unit |
| ~~AC-37~~ | 2 | ~~settings with a target for Y~~ | ~~`PUT /api/engagement/desk/settings` without `engagement_targets`~~ | ~~the target is still stored~~ | retired: the target is that of `engagement-votes-targets` |
| ~~AC-38~~ | 2 | ~~same~~ | ~~`PUT` with `{"<Y>": 0}`~~ | ~~422~~ | retired: the target is that of `engagement-votes-targets` |
| ~~AC-39~~ | 2 | ~~an analyst on the desk's Settings~~ | ~~type 400 in `Engagements planned in <Y>`, `Save`, reload~~ | ~~the field holds 400~~ | retired: the target is that of `engagement-votes-targets` |
| AC-40 | 2 | AC-20's answer | open the RFP, click the chip `Engagements 3 of 400` | the panel shows `StewardIQ, as of <today>` and a table with the rows of AC-21 | holdout |
| AC-41 | 2 | must not change: an answer stored with `document_id` -9001 | open the RFP | 200; its source has the title `StewardIQ Live External Evidence` | holdout |
| AC-42 | 2 | must not change: a question identical to an approved entry with a figure | upload | the entry's answer character for character, flags [`check figure`], no source of kind `figure` | holdout |
| AC-43 | 2 | after AC-20 an engagement is added | reload the RFP | the answer and the source still say 3 | holdout |
| AC-44 | 2 | open the fold `Draft again` | look | there is no tick `Live StewardIQ evidence (external-safe)` | unit |
| AC-45 | 2 | the demo pack; run started by `approver1` (has `holdings_reader`); a stand-in draft that uses the headline of `engagements`, `contacts` and `emissions` | upload a file with the question `Describe your engagement and the financed emissions it covers in Y.` | three chips; their values equal those for Y on `#/stewardiq/reports` | evaluator |
| AC-46 | 3 | a case study released named, `naming` `named`; question `Give a case study of an engagement.`; the draft quotes a sentence of it | the job ends | one source of kind `case_study`, slot `named`; its title starts with the company's name | holdout |
| AC-47 | 3 | same case study with `naming` `anonymous`, both versions released | same | the prompt does not contain the company's name; slot `anonymous` | unit |
| AC-48 | 3 | `naming` `named`, only the anonymous version released | same | slot `anonymous` | unit |
| AC-49 | 3 | only a draft case study, nothing released | same | the prompt contains no text of it | unit |
| AC-50 | 3 | AC-46's draft, then the release is withdrawn | approve it | 409 `The case study was withdrawn or released again. Change this answer first.`; the status stays `drafted` | holdout |
| AC-51 | 3 | AC-46's answer | approve it | approved; the number of library entries is unchanged | holdout |
| AC-52 | 3 | the record changes after the release | the job ends | the quote is from the released text | unit |
| AC-53 | 3 | AC-50's answer | an analyst edits and saves it; an approver approves it with its flags | flags contain `withdrawn case study`; approved; the number of library entries is unchanged | unit |
| AC-54 | 4 | a released case study, an RFP with an open question without an answer | `POST …/case-study` as analyst | the answer begins with `<title>, <period>`, status `edited`, last editor is the analyst, one source of kind `case_study` whose `quote` is the answer after its first line, trimmed | holdout |
| AC-55 | 4 | same, `seen_answer` `x` | same | 409 `The answer has changed. Load the RFP again.`; the answer is unchanged | holdout |
| AC-56 | 4 | an approved question | same | 409 `This question is already settled.` | holdout |
| AC-57 | 4 | the release was withdrawn after the pane was opened | same | 409 `The case study is no longer released.` | holdout |
| AC-58 | 4 | a viewer | same; open the Stewardship tab | 403; no button `Use in RFP Q&A` | holdout |
| AC-59 | 4 | a company with an engagement and no released case study | press the button | `No case study of this company is released yet.` and a link to `#/stewardiq/reports/case-studies/<company>/<issue>` | holdout |
| AC-60 | 4 | no RFP has an open question | press the button | `No RFP has an open question.` | unit |
| AC-61 | 4 | an RFP with 60 open questions, 1440 and 390 px | open the pane | the list of questions scrolls in itself; the pane fits the window | evaluator |
| AC-62 | 1 | journey: approver, T with 3 drafted answers, one with a figure | open the RFP, tick `Figures checked`, approve the three one after the other without choosing a question, reload | `3 of 3 approved`; the downloaded file contains the 3 answers | holdout |
| AC-63 | 2 | journey: approver, E3, target 400 set on Settings → `Targets` | upload a file with AC-20's question, open the RFP, click the chip, tick, approve, reload | `1 of 1 approved`; the downloaded file contains `We held 3 engagements; our target is 400.` | holdout |
| AC-64 | 4 | journey: analyst on the Stewardship tab of a company with a released case study | `Use in RFP Q&A`, choose RFP and question, `Insert as draft`, follow the link, reload | the question is open and holds the inserted text; another approver can approve it | holdout |
| AC-65 | 3 | state rule F4: approving (RFP page, Inbox, `approve-unchanged`) never succeeds while the answer cites a case study version that is gone and not marked `withdrawn`; an answer approved before that keeps its status | any order of release, withdraw, draft, edit, approve, reopen | F4 holds in `backend/tests/state_models/test_rfp_project.py` | unit |
| AC-66 | 2 | state rule F5: approving an answer with a source of kind `figure` never changes the library | any order of draft, edit, approve, reopen, approve | F5 holds in the same file | unit |
| AC-67 | 4 | state rule F1 (`fast-rfp-and-reports`) with an inserted case study | same, with "Auto-fill again" | the job never changes the inserted answer | unit |
| AC-68 | 2 | AC-20's question without a year; draft `In <Y> we held {{engagements.Y.count}} engagements.` | the job ends | status `drafted` | holdout |
| AC-69 | 2 | AC-35's answer | an analyst edits and saves it | flags still contain `simulated figures` | holdout |
| AC-70 | 2 | AC-20's answer, then a fourth answered engagement; the stand-in returns the same draft | chat box: `make Q1 shorter` | the answer says 4 and the source has the value `4`; after `Undo this change` both say 3 | unit |
| AC-71 | 2 | AC-20's answer, approved in the Inbox | `reopen` in the Inbox | status `drafted`; the number of library entries never changed | holdout |
| AC-72 | 2 | AC-20's answer | open its part in the Inbox | it contains `Engagements 3 of 400, as of <today>` and no empty quote | unit |
| AC-73 | 2 | AC-20's answer, open on the page | look at the decision and the steps | neither contains `library` nor `From approved answers only` | unit |
| ~~AC-74~~ | 2 | ~~targets stored for Y-1 and Y~~ | ~~empty the field for Y on Settings, `Save`~~ | ~~the target for Y-1 is stored, none for Y~~ | retired: the target is that of `engagement-votes-targets` |
| ~~AC-75~~ | 2 | ~~settings~~ | ~~`PUT` with `{"26": 400}` in `engagement_targets`~~ | ~~422~~ | retired: the target is that of `engagement-votes-targets` |
| AC-76 | 1 | the list of RFPs and an open RFP, also while a file is dragged over them | read the computed borders | no element around the upload or a question has a border on more than one side, except fields and buttons | unit |
| AC-77 | 1 | text typed and not saved | drop `new.xlsx` | `Save or discard your text first.`; the text is still in the field | unit |
| AC-78 | 2 | AC-20's answer, edited and saved by `analyst1`; `approver1` approves it in the Inbox; `analyst1` presses `Reopen` on the RFP page; `approver2` approves it there | `approver1` presses `reopen` in the Inbox | 409; the answer stays `approved` | unit |
| AC-79 | 2 | E3 with simulated holdings; run started by a user with `holdings_reader` | AC-20's question | the source `engagements` has `simulated` false; no flag `simulated figures` | unit |
| AC-80 | 3 | state rule F5 with a source of kind `case_study` | the orders of AC-66 | F5 holds | unit |
| AC-81 | 4 | state rules F4 and F5 with inserting a case study among the actions | any order | both hold | unit |
