# An assignment: Agent ARP writes a company analysis on its own

Spec: `analyst-assignment` · Date: 2026-12-28 · Status: draft. Asked for by the owner on 2026-12-28: "Ich möchten den agent layer als
vollwertige Mitarbeiter nutzen. Stelle sicher dass er die verschiedenen Tätigkeiten eines research Analysten ausführen kann".

Builds on `agent-layer-parity` (reads, figure check) and `agent-reads-filings` (report passages, filing lists). Risk: `risk:normal`, no DDL.

## Goal

Today Agent ARP answers one question at a time. An assignment is a whole piece of work: a person names a company, ARP works through the
steps an analyst takes, checks its own text and puts the result into the Inbox. Nothing counts as finished before a person approves it.
The first assignment is the company analysis. Later ones (update after quarterly results, theme to company list) add a list of steps.

## Design

1. **The steps are fixed in code, the model only writes text.** `arp/domains/rd_lab/assignment/` holds the order. A step is a set of
   reads with fixed arguments and, where the table says so, one text of at most 120 words written from those reads only.

   | Step | Reads | Text by the model |
   |---|---|---|
   | Key figures | `query_facts`: revenue, operating income, net income, operating cash flow, capital spending, last 5 fiscal years | no |
   | Compared with peers | `query_companies`: up to 5 peers of the same sector, nearest by revenue; the person may name others | no |
   | Why the figures moved | `read_annual_report`, management discussion | yes |
   | Risks the company names | `read_annual_report`, headings of the risk factors | yes |
   | Since the report | `list_filings` from the day of the annual report | no |
   | Our votes and engagements | `query_votes`, `query_stewardship` | no |
   | Summary | the steps above, no new read | yes |

2. **Its own check.** Each text goes through `answer_check` against the reads of its step. A sentence with a figure that is not in them goes
   back to the model once and is left out if the figure is still wrong. A text also needs a passage for each sentence: a sentence that names
   no passage of its step is left out. The analysis lists what was left out.
3. **Gaps are shown.** A step whose reads give nothing says what ARP lacks ("ARP holds no annual report text"). It never fills the gap from
   the model's memory. An analysis with gaps can still be approved.
4. **Background.** Job kind `assignment` in `arp worker run`. Each finished step is stored, so a lost worker or a model that does not
   answer costs only the open step. "Continue" starts at that step. The work is kept in `app_documents`, namespace `assignment`.
5. **Approval.** A finished analysis is an Inbox task in Agent ARP with "Approve" and "Send back" (a remark is needed). Sent back, the three
   texts are written again with the remark; figures are read again. Each version is kept. Only an approved version exports without the
   line "Draft, not approved".
6. **Screen.** A fourth choice "Company analysis" in the chat box of Agent ARP takes the company and, if wanted, peers. The analysis opens as a
   chat of its own: steps with their state on the right, the analysis in the middle, sources as in every answer.

## Not included

Forecasts, valuation, prices and multiples (own specs), news, calls, consensus. ARP makes no buy or sell recommendation. No automatic start.
The research folder of `research/evidence-platform` stays the place for a thesis with studies and a valuation; an analysis can be its input later.

## Acceptance

Data: the demo pack for `evaluator` rows; stand-ins for the model.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a company with stored figures, report, filings and votes; stand-in texts whose figures are in the reads | `POST /api/assignments` with kind `company_analysis` and the company, the worker runs | state `to_approve`; seven steps `done` in the order of the table; the three texts stand unchanged | holdout |
| AC-2 | the same, but the text of "Why the figures moved" holds one sentence with 99 %, a figure no read holds, in both attempts | the worker runs | the sentence is missing, `left_out` names it, the other sentences stand | holdout |
| AC-3 | a company without a stored annual report | the worker runs | steps "Why the figures moved" and "Risks the company names" are `gap` with the note "ARP holds no annual report text"; the model is not asked for them; state `to_approve` | holdout |
| AC-4 | the model fails at step 4 | the worker runs, then "Continue" with a working model | first state `stopped` at step 4 with steps 1 to 3 `done`; then `to_approve`; steps 1 to 3 keep their `finished_at` | holdout |
| AC-5 | a finished analysis | open the Inbox, "Send back" without a remark, then with "Say more about cloud" | without: 422; with: state `running`, then version 2 is `to_approve`, version 1 is still readable, and the remark is in the prompt of each text | unit |
| AC-6 | a finished analysis | approve it | state `approved` with name and time, the Inbox task is gone; the export has no line "Draft, not approved" (before: it has) | holdout |
| AC-7 | a name that fits two companies equally well | `POST /api/assignments` | 422 with both names; nothing is started | unit |
| AC-8 | a viewer | start, approve or send back | 403 | unit |
| AC-9 | Microsoft in the demo pack, 1440 px dark and 390 px light | start from the chat box, watch, open a source, approve, reload | the steps fill in without a jump, no overflow, the source shows the passage and its page at SEC, "Approved" stays after the reload | evaluator |
| AC-10 | ten exam companies with known answers for each step (`tests/golden/company_analysis.json`), a real model | `arp assignment exam` | prints for each step right / wrong / missing; the assignment counts as ready for use at 0 wrong figures and at least 95 % of the known points found | evaluator |

Must not change: Ask, research plans and presentations.
