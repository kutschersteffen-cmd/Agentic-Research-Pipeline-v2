# RFP answers and standard reports in seconds, with every number checked

Status: Draft 2026-12-22
Slug: `fast-rfp-and-reports`
Risk: slices 1 to 4 `risk:normal`. No new table or column, no Alembic revision, no new dependency.
Size: `L`, four slices, one PR each, in the order 1 → 2 → 3 → 4. Slices 1 and 2 (RFP) and 3 and 4 (reports) can run in
parallel. Each PR says `Spec: fast-rfp-and-reports` and lists its rows in a line `Rows: AC-…`.
Depends: nothing open.

## Summary

For client-reporting and stewardship staff. An investor's RFP file is uploaded and every question the firm has already
answered is filled in before the page has finished loading; the rest arrives one answer at a time. A standard report
(stewardship, voting season, company, project results) is one choice and one click away as PowerPoint, Word, PDF or
Excel, and a file only leaves the app when every number in it was found in the data it was made from.

## Basis (v2 `main` f50ca4e8)

- `rfp/detect.py::detect_questions` sends the whole file to the model in one call (output limit 16,384 tokens). Nothing
  is filled before it returns.
- `rfp/draft.py::draft_answer` makes at least two model calls per question, also when an approved answer is copied
  character for character (`use_entry`): the drafting call and the second model's check.
- `rfp/store.py::autofill` writes all answers in one transaction after the last one is done, so the page shows nothing
  for minutes and one failure loses every draft. `max_concurrent_llm_calls` is 8.
- `approve` adds a library entry for every approved answer, also when it is the unchanged copy of an existing one. Each
  question is approved on its own.
- The only standard report is `GET /api/stewardship/report.pptx` (`stewardship/client_report.py`, no model). It reads
  `house_build()`, which returns the synthetic sample when the house universe setting is `sample`, and says so only in
  a note. `domains/stewardiq/vote_stats.py` answers the votes page and exports Excel. Company and project results have
  no report.
- Rendering is fast: measured on `main`, PowerPoint 0.03 to 0.15 s, PDF through Chromium 0.8 to 2.4 s.
- Number checks exist for model-written text only (`reporting/lint.py::number_not_in_source`,
  `agent/narrative_check.py`), not for the finished file.

## Decisions taken (defaults; any can be changed before approval)

1. **An identical question needs no model.** When the normalised question equals the question of an active library
   entry, its answer is copied by code. This replaces, for this case only, the owner decision of 2026-11-15 that a
   second model checks every draft: the text is already approved for that question, and a person still approves it.
2. **A nearly identical question is never copied silently.** It is shown at once with the flag `similar question`, and
   the second model still checks it before the flag can go away.
3. **A person approves every answer.** The four-eyes rule stays. What is new is approving all unchanged copies at once.
4. **Report numbers come from code.** Standard reports contain no model-written text.
5. **The release check reads the finished file** and compares it with the data piece by piece. A miss blocks the
   download.
6. **No synthetic data in a report.** With the sample universe the report is refused; simulated values are left out and
   counted.
7. **Fixed designs.** House deck for PowerPoint and PDF, the existing Word style, plain Excel tables. A free deck stays
   the job of the existing report builder.
8. **Fully in the request.** Standard reports are built while the user waits; nothing is stored.

9. **Approving a copy renews the entry** instead of adding a second one.

## Slice 1: known questions at once

**Matching** (`arp/rfp/match.py`, pure code):

- *Same*: `normalise(question)` equals `normalise(entry.question)` of an active entry.
- *Similar*: not the same, and all of: at least 5 words; Jaccard similarity of the word sets (after `normalise`,
  punctuation removed) of at least 0.85; the same set of numbers; the same set of negation words (`no`, `not`, `never`,
  `without`, `except`, `excluding`, `kein`, `keine`, `nicht`, `nie`, `ohne`, `außer`).
- Several entries match: the one with the latest `approved_on`, then the highest id. If the *same* matches have
  different answers, the flag `several answers` is added.

**Finding by rules** (`arp/rfp/detect.py::known_questions(layout, entries)`): every location whose text matches an
entry and whose answer place is certain. Certain is:

- Excel and Word tables: the cell to the right, else the cell below, when it holds a placeholder (`[Response]`); or the
  cell to the right when it is empty and is the only empty cell of its row within the used columns (in a sheet or table
  with one used column: the next column). A Word table has no next column to add, so there it must exist.
- A Word paragraph: its own place.

Not certain, and left to the model: a merged cell or a cell next to one, a place another question already has, and
every other case.

**Upload.** `POST /api/rfp/projects` runs the finding and matching before it answers and stores the questions found:

- *Same*: status `drafted`, the entry's answer, source and base entry = the entry, flags as today (`check figure`,
  `stale source`, `disclosure wording`), plus `several answers`.
- *Similar*: the same plus the flag `similar question`.

The response holds them. Then the background job runs as today for the rest. The result of this step is ignored when it
is not there after 5 s; the job then does everything as today. Storing happens only after the step came back in time,
in one transaction, before the job is queued. "Auto-fill again" first fills `no source` questions from *same* matches
in the same way; *similar* matches are made only when a question is first found, so a rejected one does not come back.
Similar candidates come from a word index, not from comparing every line with every entry.

**Finding complete or not.** The run's parameters hold `finding_done`. "Auto-fill again" repeats the finding when it is
false, also when the project already has questions (today it only does so when there are none). A location that already
is a question is skipped. A new run copies `finding_done` from the last run in the transaction that sets `run_id`;
without the key (older project) it counts as true when the project has questions, else false.

**The job** never sends a location that already is a question or an answer place to the model as a candidate, and sets
`position` of all questions to file order when it has added its own.

**Check of similar answers.** The job, and "Auto-fill again", runs `fact_check` with the new question and the entry's
answer for every question with the status `drafted` and the flag `similar question`. No findings: the flag is removed.
Findings: answer, sources, base entry and flags are cleared in one step and the question is drafted as today. The model
fails: answer and flag stay. The job writes only when answer, status and flags are still what it read.

**Approve all unchanged.** `POST /api/rfp/projects/{id}/approve-unchanged` (approver), body
`{"question_ids": [...], "confirm_figures": bool}` → `{"approved": n, "skipped": n, "project": {…}}`. The page sends the questions it shows, so
an answer that arrived later is never approved unseen. Each is locked and checked again. Approved is a question that is
`drafted`, whose answer is character for character the answer of its base entry, whose base entry is active and was a
*same* match, or a *similar* match that passed the check (an answer the model chose for a different question is not),
and whose flags are empty or only `check figure`; the latter only with `confirm_figures: true`. `skipped` counts the
other ids sent. All in one transaction. The page shows "Approve 42 unchanged answers"; with figures it asks "12 of them
contain figures. I have checked them." as a tick box before the button works.

**No duplicates in the library.** When an active entry has the same normalised question and the same answer, approving
adds no entry: that entry gets `approved_on` today, `review_by` in 12 months and the approver as `owner`. Otherwise an
entry is added as today. The new wording of a question is thereby learned: the next RFP with it is *same*. When an
approved answer is edited or left blank, only an entry that this project's own approval created (`source_project_id`)
is retired, as today, and not while an approved question of another project has the same normalised question and
answer. An entry that was only renewed is never retired by an edit. The match kind (`same`, `similar`) and whether the
check passed are kept in the question's `sources` JSON next to the source.

## Slice 2: the rest, one by one

- **Finding in batches.** The lines of the file are cut in file order into batches of 150, before known locations are
  taken out, and go to the model in parallel, each with the 10 lines before and after it as context marked as such. A
  question is only accepted from its own batch's lines; its answer place may lie in the context. An answer place named
  twice goes to the question that comes first in the file. A batch that fails is tried once more. If it fails again,
  the run ends as `done`, `finding_done` stays false and `not_checked` lists `{first, last}` per failed batch; the page
  says "Part of the file was not read: <first> to <last>." with the button "Read the rest". Neighbouring ranges are not
  joined over read lines. `first` and `last` are locations (`Sheet1!A12`). A new run starts with the list of the last
  one and removes a range only when it was read. While the list is not empty, every run reads only those ranges; when
  it is empty and `finding_done` is false, the whole file. The button calls `POST /api/rfp/projects/{id}/autofill` with
  `{"only_not_checked": true}`; it drafts only the questions it adds; 409 while a run works, as today. All batches
  fail: `failed`, as today.
- **Every answer is stored when it is ready**, in its own transaction, under today's rule that only a `no source`
  question is written. One failed question stays `no source` and the others go on; the run ends `done`.
- **Progress.** The project has `answered_count` (questions whose status is not `no source`) and `open_count`
  (questions this run has not finished). The page shows "61 of 100 answered" and fills in answers as they arrive (it
  asks every 2 s while the run works).
- Setting `rfp_max_concurrent_llm_calls`, default 16.
- `finding_done`, `not_checked` and the open question ids are kept in the parameters of the run (`RfpProject.run_id`).

**Speed targets**, measured by `backend/scripts/rfp_speed.py` with a library of 5,000 entries: of a file with 2,000
lines, 100 *same* questions are all in the upload response in at most 3 s. With a stand-in model that answers every
call after 3 s, 100 unknown questions of which each needs two calls are done in at most 60 s, the first answer is
visible in at most 15 s.

## Slice 3: standard reports

`arp/reporting/standard/`: one module per report builds a `ReportContent`, one module per format renders it.

- `ReportContent`: `title`, `subtitle`, `as_of`, `sections`. A section has a heading, sentences, at most one table and
  at most one chart. Every number, also in a sentence, is a `Num(value, format, source)`: the raw value, one of a fixed
  list of formats (integer, one decimal, percent with one decimal, amount with unit) from which the shown text is
  derived, and where it comes from (table and key, or a formula over other `Num`s). A sentence is a list of plain text,
  `Num`s, `Label`s and `Quoted`s. `Quoted(text, source)` is stored text character for character: a rationale, an item
  description, a commitment, a text value. A `Label` is a text that may hold digits: names, dates, periods,
  identifiers, fixed headings and field names ("Scope 1"). Plain text with a digit raises `ValueError` when the content
  is built.
- `arp.reporting` gets plain data and imports nothing from a domain or from `arp.rfp` / `arp.stewardship`. The router
  reads through `arp.domains.<x>.public`: slice 3 exports `project_results` from `argus.public` and `house_build`,
  `stats`, `lines` and `VoteFilter` (votes) from `stewardiq.public`.

| Report | Scope | Source and content |
|---|---|---|
| `stewardship` | one year | engagement issues opened on or before 31 December of the year and not closed before 1 January. Open or closed as of the earlier of today and 31 December. Counts by theme and milestone; commitments verified, open, missed (target date passed and not verified, or status missed); list of the issues. Closed = status `resolved` or `closed`; the close date is the `at` of the issue's last `stw_events` row `issue_status_changed` to one of the two (slice 3 adds this read to the engagement store). A closed issue without such a row is listed as closed with "close date not recorded" from its opening year on. Milestone from `milestone_history` as of the date |
| `voting-season` | one year, one fund or all | `vote_stats` with the filters of the votes page: totals, by category, by region, the ten companies with the highest share against among those with at least 5 voted items (rule of the votes page), list of the items against management with vote and rationale of the latest decision, as on that page. The totals equal those of the votes page for the same year and fund |
| `company` | one company | read from `company_view.facts()`, not from the finished ledger tabs: facts that are not shown are dropped first, then the latest fact per year is picked and segments, shares and growth are built from what is left. Votes from `stats` and `lines`, engagements from the engagement store, sources |
| `project-results` | one Argus project, optional add-on | `results()` for the year it returns: per field the number of companies with a value and the share approved (`approved` ÷ cells with a value, one decimal, "–" without any); per company the number of cells with a value. `calculated` cells are shown and marked so, `not_disclosed` is shown as "not disclosed" and is not a value. The full table of companies and fields is only in Excel |

- **Not shown but counted**, one line per kind: values in review (`pending_review` or `held` facts; `needs_you` cells)
  as "14 values are still in review and not shown"; company facts with the source kind `simulated` as "3 simulated
  values are not shown". `unreviewed` project cells are shown and marked "not reviewed".
- **Long lists.** A list longer than 60 rows is cut in PowerPoint, Word and PDF with "Showing 60 of 1,240. The Excel
  file has all rows." Excel has them all.
- An empty section says "No data for this period." No section disappears.
- **Rendering** without a model and without `reporting/fit.py`: long tables go on over several slides, 12 rows each; a
  cell text longer than 90 characters is cut to 89 and "…" in PowerPoint and PDF (the release check expects the cut
  text). Charts are bars, columns or lines, native in PowerPoint, with data labels in the format of the `Num` and
  without numbers on the value axis in every format. A missing value is a gap, never 0. Excel text cells are written as
  strings, also when they start with `=`. The PDF is printed from the deck's HTML, its chart labels are text. Without
  Chromium only `pdf` fails, with today's `BrowserUnavailable` answer.
- `GET /api/reports/standard` lists the reports with their scope fields and formats.
  `POST /api/reports/standard/{report}` with `{"format": "pptx" | "docx" | "pdf" | "xlsx", "scope": {…}}` returns the file.
  Both are registered before the existing `/api/reports/{report_id}` routes. The POST follows today's `authorize` rule:
  a viewer gets 403. Unknown report, company, project or fund → 404 `Unknown <thing>.` A missing scope field → 422.
- House universe setting `sample` → 409 `This report needs real holdings. The house universe is set to the sample.` for
  the `stewardship` report, `GET /api/stewardship/report` and `GET /api/stewardship/report.pptx`. Otherwise these two
  old routes stay as they are. `voting-season` does not use the house universe and is not blocked.
- **Page** "Standard reports" (`#/reports`, sidebar entry in the group of the existing report builder): four cards,
  each with its scope fields and four format buttons. A click downloads the file; while it is built the button is busy;
  an error stands next to the button. The company page and the project's Results page get an "Export report" link to
  `#/reports?report=company&company=<id>` and `#/reports?report=project-results&project=<id>`, which fills in the
  scope.

## Slice 4: the release check

`arp/reporting/standard/release_check.py::check(file bytes, format, content) -> list[Miss]`, run on every standard
report before it is sent.

- It reads the finished file back: text shapes, tables and the data of native charts in PowerPoint; paragraphs and
  tables in Word; cells in Excel; the text layer of the PDF.
- **Piece by piece.** Each piece of the content is compared with the piece at the same place in the file: table cell by
  row and column, chart point by series and category, sentence by whole text after joining white space. In Excel and
  chart data the stored number must equal the `Num` value, not only its display. In the PDF, text is compared without
  white space (report CSS uses no `text-transform`): rows are searched in order by their first cell, and the text up to
  the next row must equal the remaining cells; if not, the row is one miss `different`, and without its first cell one
  miss `missing`. Each sentence and chart label must be there.
- Then every number outside these pieces (headers, footers, notes; not text already part of a miss) must be a page or
  slide number or stand in a `Label`. A number is read with its sign (`-` or `−`), `%` and unit letters.
- Every `Num` with a sum formula has the raw value of the sum of its parts' raw values (relative difference at most
  1e-9). Vote rows by category are not a sum: an item with two categories counts in both.
- No slot of the deck reports `overflow`, `overflow_x`, `subheading_overflow` or `collision` in
  `reporting/browser.py::measure` (PowerPoint and PDF, skipped for PowerPoint when Chromium is missing).
- A miss has one of the reasons `different`, `missing`, `not in data`, `total`, `cut off`. A changed piece is one miss
  (`different`, with `expected` and `text`).
- On a miss the answer is 409 with `{"detail": "The report was not released: <n> figures do not match the data.",
  "misses": [{"where", "text", "expected", "reason"}]}`, at most 20 of them; the page shows them and the miss is
  logged.
- From this slice on every file ends with the line "Data as of <date>. <n> figures checked against the data.", part of
  the content; n counts the `Num`s before it. In Excel it is the last row of the first sheet.

**Speed targets**, measured by `backend/scripts/report_speed.py` on the demo pack, check included, slowest of 5 runs:
PowerPoint, Word and Excel at most 5 s each, PDF at most 10 s.

## Non-goals

- Model-written report text, free design, client logos, scheduled sending, e-mail. The existing report builder stays.
- A green bond impact report (follows with the `green-bonds` data) and engagement case studies (own spec).
- Answers from live app data beyond today's stewardship bridge. OCR of scanned RFPs. PDF questionnaires.
- Releasing an answer without a person.

## Superseded rows

`2026-11-15-rfp-approved-answers-first-design`: Goal 6 ("a second model checks every draft") no longer holds for *same*
questions. Hidden tests that count two model calls for an identical question are retired with slice 1.

## Test setup

Unit and holdout rows use the stand-in model. Holdout rows seed `rfp_library_entries` through `ARP_POSTGRES_DSN` and
build their Excel and Word files in the test. "Library entry E" = question `Do you vote at all meetings?`, answer `Yes,
we vote at all meetings of our funds.`, active, review date in the future. The demo pack is only assumed where named.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | entry E; an Excel file with `do you vote at all  meetings` in A2 and an empty B2 | `POST /api/rfp/projects` | the response has one question at `<sheet>!A2`, answer place `<sheet>!B2`, status `drafted`, E's answer character for character, no flags | holdout |
| AC-2 | 1 | same; the stand-in model records its calls | the job ends | no drafting and no checking call was made for this question | unit |
| AC-3 | 1 | same with `[Response]` in B2 | upload | same as AC-1 | unit |
| AC-4 | 1 | the same table with `[Response]` in A3 and text in B2 | upload | answer place `<sheet>!A3` | unit |
| AC-5 | 1 | a header row `Question`, `Weight`, `Answer`; E's question in A2, B2 and C2 empty | upload | the response has no question; the job sends A2 to the model | unit |
| AC-6 | 1 | E's question in the merged cells A2:C2 | upload | the response has no question; the export after the job is `200` | unit |
| AC-7 | 1 | same with text in B2 and A3 | upload | the response has no question | unit |
| AC-8 | 1 | entry E; a Word file with E's question as a paragraph and once in a table cell with an empty cell to its right | upload | two questions, answer places the paragraph itself and the cell to the right | unit |
| AC-9 | 1 | entry E with a review date in the past | upload | flags equal [`stale source`] | unit |
| AC-10 | 1 | two active entries with E's question and different answers, approved on 2026-01-10 and 2026-06-10 | upload | the answer of 2026-06-10; flags contain `several answers` | unit |
| AC-11 | 1 | entry E retired | upload | the response has no question | unit |
| AC-12 | 1 | entry question `Do you publish a stewardship report every year for clients?`; file: `Do you publish a stewardship report every year for all clients?` (10 of 11 words, 0.91) | upload | status `drafted`, flags contain `similar question` | holdout |
| AC-13 | 1 | same; the stand-in's check finds nothing | the job ends | the flag `similar question` is gone; answer unchanged | unit |
| AC-14 | 1 | same; the check returns one unanswered part and the stand-in's new draft is `D` | the job ends | the answer is `D`; the flag is gone | unit |
| AC-15 | 1 | same, but the stand-in gives no draft | the job ends, then "Auto-fill again" | after both: status `no source`, empty answer, no flags | unit |
| AC-16 | 1 | same; the model raises an error | the job ends, then "Auto-fill again" with a working stand-in that finds nothing | after the job the answer and the flag are still there; after the second run the flag is gone | unit |
| AC-17 | 1 | a question with `similar question` whose answer a person rewrote in the Refine chat while the check runs | the job ends | the person's text is unchanged | unit |
| AC-18 | 1 | a *similar* answer approved with the flag confirmed | "Auto-fill again" with a check that finds something | still `approved`, same answer | unit |
| AC-19 | 1 | pairs that differ only in a number (`2024`/`2025`), only in `not`, or have 4 words with one different | match | none of them is *similar* | unit |
| AC-20 | 1 | the matching step is made to take longer than 5 s | upload | `200`, no question in the response, run status `detecting`; after the job all questions are there | unit |
| AC-21 | 1 | a file with one *same* question and one unknown one; the finding call fails | the job ends; then "Auto-fill again" with a working stand-in | the project has 2 questions, each once; the first is unchanged | unit |
| AC-22 | 1 | a finished project | "Auto-fill again" twice | no finding call | unit |
| AC-23 | 1 | a project made before slice 1, with questions | "Auto-fill again" | no finding call | unit |
| AC-24 | 1 | project with 3 *same* drafts without flags, 2 *same* with `check figure`, 1 draft worded by the model | approver: `POST …/approve-unchanged` with all six ids and `confirm_figures: false` | `approved` 3, `skipped` 3 | holdout |
| AC-25 | 1 | same | with all six ids and `true` | `approved` 5, `skipped` 1 | holdout |
| AC-26 | 1 | same | as analyst | `403`; nothing approved | holdout |
| AC-27 | 1 | a further *same* question that became `drafted` after the page was loaded | approve-unchanged with the older ids | it is still `drafted` | unit |
| AC-28 | 1 | a draft the model made with `use_entry` for a different question | approve-unchanged with its id | it is in `skipped` | unit |
| AC-29 | 1 | an unchanged draft whose base entry was retired after the upload | approve-unchanged with its id | it is in `skipped` | unit |
| AC-30 | 1 | AC-1's question | approve it | the number of library entries is unchanged | holdout |
| AC-31 | 1 | AC-9's question (entry E past its review date), the flag confirmed | approve it | the number of entries is unchanged; E's `review_by` is today plus 12 months | unit |
| AC-32 | 1 | two projects whose approved question both have E as base entry | edit the answer in the first | E is still active | unit |
| AC-33 | 1 | entry E from an uploaded library file; one project approves the copy | that project edits the answer | E is still active | unit |
| AC-34 | 1 | an entry created by a project's own approval and used nowhere else | that project edits the answer | the entry is retired | unit |
| AC-35 | 1 | AC-12's question after AC-13 | approve it, then upload the same file as a new project | the question comes back as `drafted` without `similar question` | unit |
| AC-36 | 1 | must not change: a file whose questions match no entry | upload and wait for the job | questions, answers, statuses and flags equal those on `f50ca4e8` with the same stand-in | unit |
| AC-37 | 1 | must not change: an edited unchanged draft | the editor approves it | `403`, today's text | unit |
| AC-38 | 1 | journey: approver on the RFP answers screen (`#/rfp`); library with 3 entries, a file with their 3 questions, one answer with a figure | upload, open the project, tick the figures box, press "Approve 3 unchanged answers", reload | all 3 show "Approved"; the exported file contains the 3 answers | holdout |
| AC-39 | 1 | state rule F1: an answer with the status `edited`, `approved` or `left blank` is never changed by the job | any order of upload, job steps, edit, approve, leave blank, auto-fill again | F1 holds in the new file `backend/tests/state_models/test_rfp_project.py` | unit |
| AC-40 | 1 | state rule F2: `similar question` goes away only through a passed check, a new draft or a person's edit | same | F2 holds in the same file | unit |
| AC-41 | 2 | state rule F3: a location is never stored as a question twice | any order of failed batches, "Read the rest", auto-fill again | F3 holds in the same file | unit |
| AC-42 | 2 | a file with 320 lines and 6 questions, one of them in line 150 with its `[Response]` in line 151 | the job runs | 3 finding calls; 6 questions, each once; the answer place of the one is line 151 | unit |
| AC-43 | 2 | a file with 450 lines; the first and third of the three batches fail twice | the job ends | run status `done`; the second batch's questions are there; `not_checked` has two ranges and neither contains a line of the second batch | unit |
| AC-44 | 2 | same | normal "Auto-fill again" while the two batches still fail | `not_checked` is unchanged | unit |
| AC-45 | 2 | same | `{"only_not_checked": true}` with a working stand-in | only the lines of the two batches are sent; their questions are added; `not_checked` is empty | unit |
| AC-46 | 2 | 3 unknown questions; the stand-in answers the second one only after the test allows it | read the project meanwhile | the first and third have their answers; `answered_count` 2, `open_count` 1 | unit |
| AC-47 | 2 | 3 unknown questions; drafting the second raises an error | the job ends | first and third `drafted`, second `no source`, run status `done` | unit |
| AC-48 | 2 | the demo pack, a running project | look at the page at 1440 and 390 px | it shows `<n> of <m> answered` and fills in without a reload | evaluator |
| AC-49 | 2 | library of 5,000 entries; a file with 2,000 lines, 100 of them *same* questions | `python scripts/rfp_speed.py --known` | all 100 are in the response; the upload time is at most 3.0 s | evaluator |
| AC-50 | 2 | 100 unknown questions, stand-in with 3 s per call | `python scripts/rfp_speed.py --unknown` | first answer at most 15 s, all at most 60 s | evaluator |
| AC-51 | 3 | signed in | `GET /api/reports/standard` | four reports with the ids `stewardship`, `voting-season`, `company`, `project-results`, each with four formats | holdout |
| AC-52 | 3 | house universe `portfolio`; issues opened 2025-03-01 (open), 2026-02-01 (stalled), 2026-04-01 (closed, event of 2026-06-01), 2024-01-10 (closed, event of 2025-05-01), 2027-01-05 (open) | `POST /api/reports/standard/stewardship`, `xlsx`, year 2026 | 2 open and 1 closed; three rows in the list; the last two issues are not in the file | unit |
| AC-53 | 3 | an issue opened 2025-02-01 with the status `closed` and no status event | `stewardship`, `xlsx`, year 2026 | listed as closed with `close date not recorded` | unit |
| AC-54 | 3 | the same without the issue of 2027 | `pptx`, `docx`, `pdf` | `200` each; the media type of the format; the text contains the company names of the three issues | holdout |
| AC-55 | 3 | house universe `sample` | `POST …/stewardship` | `409` with the text of slice 3 | holdout |
| AC-56 | 3 | same | `GET /api/stewardship/report` and `GET /api/stewardship/report.pptx` | both `409` with the same text | holdout |
| AC-57 | 3 | one meeting in 2026 with 5 items, 2 of them voted against management; one meeting in 2025 | `voting-season`, `xlsx`, year 2026 | 1 meeting, 5 items, 2 against, 40.0 %; the list has the 2 items with their rationale | holdout |
| AC-58 | 3 | a vote rationale `Pay rose by 40 %` | `voting-season`, each format | `200`; the rationale is in the file | unit |
| AC-59 | 3 | a company with an approved fact 100 and a fact 999 in `pending_review` | the `company` report as `xlsx` | contains 100, does not contain 999, contains `1 value is still in review and not shown` | holdout |
| AC-60 | 3 | an approved revenue with the period end 2025-06-30 and one in `pending_review` with 2025-12-31 | the `company` report as `xlsx` | 2025 shows the approved value | unit |
| AC-61 | 3 | a segment revenue in `pending_review` | the `company` report as `xlsx` | the value is not in the file and is counted; the shares are built without it | unit |
| AC-62 | 3 | revenue for 2023 and 2025, none for 2024 | the `company` report as `pptx` | the chart has no point for 2024 | unit |
| AC-63 | 3 | a company with a fact 777 of the source kind `simulated` | the `company` report as `xlsx` | does not contain 777, contains `1 simulated value is not shown` | unit |
| AC-64 | 3 | a company without engagements | the `company` report as `docx` | the section "Engagements" says `No data for this period.` | unit |
| AC-65 | 3 | an Argus project with one field and five companies: `approved`, `unreviewed`, `calculated`, `not_disclosed`, `needs_you` | `project-results` as `xlsx` | 3 companies with a value, share approved 33.3 %; the marks `not reviewed`, `calculated`, `not disclosed`; the fifth value is not there, `1 value is still in review and not shown` is | unit |
| AC-66 | 3 | an Argus project with 250 companies | `project-results` as `pptx` | contains `Showing 60 of 250. The Excel file has all rows.` | unit |
| AC-67 | 3 | same | as `xlsx` | 250 company rows | unit |
| AC-68 | 3 | signed in | an unknown report | `404` | holdout |
| AC-69 | 3 | signed in | `company` with an unknown id | `404` `Unknown company.` | holdout |
| AC-70 | 3 | signed in | `voting-season` without a year | `422` | holdout |
| AC-71 | 3 | viewer | `POST` a report | `403` | holdout |
| AC-72 | 3 | Chromium not available | the `company` report as `pptx` | `200` | unit |
| AC-73 | 3 | same | as `pdf` | the `NotConfigured` answer of `api/main.py`, with the text of `BrowserUnavailable` | unit |
| AC-74 | 3 | a content section with the plain text `We voted 12 times` | build the content | `ValueError` | unit |
| AC-75 | 3 | the value 38.26 in every format of the fixed list | `display` | the exact texts listed in the test, e.g. `38.3 %` for percent | unit |
| AC-76 | 3 | a company named `=1+1` | the `company` report as `xlsx` | the cell is the text `=1+1` | unit |
| AC-77 | 3 | must not change: house universe `portfolio` | `GET /api/stewardship/report` | same body as on `f50ca4e8` | unit |
| AC-78 | 3 | must not change: a saved report of the report builder | `GET /api/reports/{report_id}` | same answer as on `f50ca4e8` | unit |
| AC-79 | 3 | journey: demo pack, `#/reports` | choose "Company", RWE, press "PowerPoint" | a `.pptx` file is downloaded whose text contains `RWE` | holdout |
| AC-80 | 3 | demo pack | `#/reports` at 1440 and 390 px, then "Export report" on RWE's page and on a project's Results page | four cards, no horizontal page scroll; the company or project is already chosen | evaluator |
| AC-81 | 4 | a rendered deck in which one table cell is changed from 38.2 to 32.8 | the release check | one miss: reason `different`, `expected` 38.2, `text` 32.8 | unit |
| AC-82 | 4 | the same change in a Word table cell, an Excel cell, the data of a native chart, a sentence and a PDF table row | the release check | one miss each | unit |
| AC-83 | 4 | two swapped cells of one table column, in each format | the release check | two misses | unit |
| AC-84 | 4 | `-3.2` changed to `3.2` | the release check | one miss | unit |
| AC-85 | 4 | a rendered Word file whose table lost the last of 5 rows (3 cells) | the release check | 3 misses, all `missing` | unit |
| AC-86 | 4 | a report with a bar chart, unchanged, as PowerPoint and PDF | the release check | no miss | unit |
| AC-87 | 4 | content with a total 100 over the parts 60 and 30 | the release check | one miss with the reason `total` | unit |
| AC-88 | 4 | three parts with the raw value 100/3, shown as 33.3, and the total 100.0 | the release check | no miss | unit |
| AC-89 | 4 | counts 10, 10, 10 with the total 31 | the release check | one miss `total` | unit |
| AC-90 | 4 | a slot whose text does not fit | the release check of the PDF | one miss with the reason `cut off` | unit |
| AC-91 | 4 | the renderer is made to write one wrong number | `POST` the report | `409`, `misses` has one entry with `where`, `text` and `reason`; no file | unit |
| AC-92 | 4 | demo pack | all four reports in all four formats | 16 times `200`; each file contains `figures checked against the data` | holdout |
| AC-93 | 4 | demo pack | `python scripts/report_speed.py` | PowerPoint, Word, Excel at most 5.0 s, PDF at most 10.0 s, slowest of 5 | evaluator |
