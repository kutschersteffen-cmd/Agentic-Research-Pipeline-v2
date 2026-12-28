# An assignment: Agent ARP writes a company analysis on its own

Spec: `analyst-assignment` · Date: 2026-12-28 · Status: draft. Asked for by the owner on 2026-12-28: "Ich möchten den agent layer als
vollwertige Mitarbeiter nutzen. Stelle sicher dass er die verschiedenen Tätigkeiten eines research Analysten ausführen kann".

Builds on `agent-layer-parity` (reads, figure check) and `agent-reads-filings` (report passages, filing lists). Risk: `risk:normal`, no DDL.

## Goal

Today Agent ARP answers one question at a time. An assignment is a whole piece of work for an analyst: the person asks for "a company analysis of
Microsoft", ARP takes the steps an analyst takes, checks its own text and puts the result into the Inbox, where a second person approves it
or sends it back. The first assignment is the company analysis. Later ones add their own list of steps.

## Design

1. **It is a turn of a chat.** Route `assignment` beside `read`, `code` and `plan`, run by the existing `agent_turn` job. So steps, sources,
   export, reload and follow-up questions are the ones every answer has; there is no new page and no new store. The words "company analysis of
   <company>", "analyse <company>" and "Unternehmensanalyse <company>", each with an optional "against <peers>" / "gegen <peers>", start it
   without a model call; other wordings go through the router model, which gets the route with `args` `{company, peers}`. An ambiguous or unknown
   company or peer asks back with the known choice buttons, and nothing is started. The analysis, its files and its audit trail are in the language of the question, German or English (owner, 2026-12-28).
2. **The steps are fixed in code** (`arp/agent/assignment.py`). Code writes the figures; the model writes three short texts.

   | # | Section | Reads | Written by |
   |---|---|---|---|
   | 1 | Key figures | `query_facts` Revenue, Operating income, Net income, Operating cash flow, Capex: newest fiscal year, change on the year before, value 4 years before | code |
   | 2 | Compared with peers | `query_companies` Revenue, revenue growth over 1 year, operating income / revenue, net income / revenue | code |
   | 3 | Why the figures moved | `read_annual_report` `management_discussion`, query "revenue operating income increased decreased driven by", limit 10 | model |
   | 4 | Risks the company names | `read_annual_report` `risk_factors` without a query; each heading line is a passage | model |
   | 5 | Since the annual report | `list_filings` from the day after the report was filed: reports, 8-Ks and proxy statements, limit 50 (stake reports and insiders' trades are left out, twenty of them would hide an 8-K); without a report from 12 months ago | code |
   | 6 | Our votes and engagements | `query_votes`, `query_stewardship` | code |
   | 7 | Summary (stands first in the text) | none; the text of sections 1 to 6 | model |
   | 8 | Sources (stands last) | the passages the sentences name, word for word, with form, date and link; where the stored figures come from | code |

   Peers: 1 to 5 named by the person, else the 5 companies of the same stored sector with the smallest absolute difference in revenue, both in the
   unit of the company's revenue, the company itself left out. Without a sector or a revenue the section says so.
3. **Texts with proof.** The model returns `AssignmentText {sentences: [{text, sources: [int]}]}`; `sources` are the numbers of the passages
   (sections 3, 4) or of the sections (7) shown to it. Each sentence is followed by the marks of its sources: "[1]" for a passage, "[Key figures]"
   for a section. A sentence goes back once, with the whole text, when it names no source shown to it, when the sources it names do not hold a
   figure of it for the company it speaks of (the company analysed, when it names none), or when it advises to buy, sell or hold; if it still fails it is left out and its figures are listed in `narrative_unverified`.
   At most 5 sentences. If none is left, or the model does not answer after its own retries, the section says "ARP could not write this section."
   and the analysis goes on: the figures never depend on a model.
4. **Gaps are said, not filled.** Each section without data says which: "ARP holds no annual report text for this company.", "ARP holds no
   figures for this company.", "ARP holds no list of filings for this company.", "ARP holds no votes and no engagements for this company."
   The model is not called for it. When a read fails, the section says "ARP could not read all the data for this section, so something may be missing here." and never
   that ARP holds nothing. A company without any data still ends as an analysis that says so.
5. **Approval.** The finished turn carries `assignment {kind, company_id, company, peers, state, decided_by, decided_at, remark}` with state
   `to_approve`. It is an Inbox task `assignment:<turn_id>` in Agent ARP for approvers other than the asker (the existing rule; the dev sign-in may
   decide alone). The Inbox shows the sections. "Approve" sets `approved`. "Send back" needs a remark, sets `sent_back` and starts a new turn in the
   same chat of the asker with the remark in each prompt; the old turn stays as it was. A decision is final: `approved` and `sent_back` never change.
   Until approval the answer and its exports begin with "Draft, not approved."
6. **Rights.** Reads run with the asker's rights, as every `agent_turn`. The chat stays the asker's own; approvers see the text in the Inbox.

## Not included

Forecasts, valuation, prices, multiples (own specs), news, calls, consensus. No buy, sell or hold recommendation: the prompt forbids it, and
a sentence that advises one is left out (`assignment_check.recommends`), as is one the disclosure check blocks. No automatic start. The research folder of `research/evidence-platform` stays the
place for a thesis with studies and a valuation.

## Acceptance

Unit rows use fixtures `sec_library.store_report` / `store_filings` and stored facts. Stand-in for the model: `model/AssignmentText.json`, a list
answered in the order sections 3, 4, 7, a repair right after its section.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | company Alpha with figures, report, filings; three stand-in texts that hold | ask "company analysis of Alpha", the worker runs | the turn is `done` with route `assignment`, the headings stand in the order Summary, Key figures, Compared with peers, Why the figures moved, Risks the company names, Since the annual report, Our votes and engagements, Sources; the stand-in sentences stand word for word, each followed by the mark of its source | unit |
| AC-2 | the text of section 3 holds "Revenue rose 99 %." and no read holds 99, twice | the worker runs | the sentence is missing, `narrative_unverified` is `[99]`, its other sentences stand | unit |
| AC-3 | a sentence whose `sources` is empty or names passage 40 of 3, twice | the worker runs | the sentence is missing | unit |
| AC-4 | a company without a report | the worker runs | sections 3 and 4 are "ARP holds no annual report text for this company."; the model is called once, for the summary | unit |
| AC-5 | the model raises on every call | the worker runs | the turn is `done`; sections 1, 2, 5, 6 stand as in AC-1; sections 3, 4 and Summary say "ARP could not write this section." | unit |
| AC-6 | seven companies of one sector with revenue 100, 90, 120, 50, 200, 900, 105 and Alpha with 100 | analysis without named peers | peers are those with 100, 105, 90, 120, 50 | unit |
| AC-7 | "company analysis of Alpha against Beta" | the worker runs | the only peer is Beta | unit |
| AC-8 | "Siemens" fits SIEMENS N AG and SIEMENS ENERGY N AG | ask "company analysis of Siemens" | both names as choices; no job is queued | unit |
| AC-9 | a finished analysis | its asker decides in the Inbox with `t_approver1` as asker; then an analyst who is not the asker | both 403 | unit |
| AC-10 | a finished analysis | "Send back" without a remark; then with "Say more about cloud" | 422 "Write a reason"; then state `sent_back`, the task is gone, a second turn runs in the same chat, and the remark stands in each of its three prompts | unit |
| AC-11 | an approved analysis | approve or send back again | 404, the state stays `approved` | unit |
| AC-12 | a finished analysis | export as Word, or copy the text, before and after approval | before: "Draft, not approved."; after: "Approved by <name>" and no "Draft, not approved." | unit |
| AC-13 | the API and worker with stand-ins, no company data loaded beyond the seed | `t_analyst1` asks for an analysis of a seeded company, `t_approver1` approves in the Inbox, the analyst loads the chat again | the turn is `done`, `assignment.state` is `approved`, `decided_by` names the approver; the Inbox no longer lists the task | holdout |
| AC-14 | Microsoft in the demo pack, 1440 px dark and 390 px light | ask, watch the steps, open a source, approve, reload | no sideways scroll; the source shows the passage and "Open the document" leads to sec.gov; "Approved by" stands after the reload | evaluator |
| AC-15 | ten companies with known points per section in `tests/golden/company_analysis.json`, written from the filings and checked by a second reader; a real model | `arp agent analysis-exam --max-wrong-figures 0 --min-points 0.95` | exits 0; prints per section right / wrong / missing | golden |
| AC-16 | passages "Our plants are safe." [1] and "Interest rose 7 %." [2] | the text holds "Revenue fell 7 % because plants are safe." with source 1, twice | the sentence is missing | unit |
| AC-17 | an analysis of Nucor whose comparison holds 17,540 for Kinder Morgan only | the summary holds "Revenue was 17,540 USD million." | the sentence is missing; "Kinder Morgan had revenue of 17,540 USD million." stands | unit |
| AC-18 | the text holds "Investors should buy the stock." or "Wir empfehlen, die Aktie zu kaufen." | the worker runs | the sentence is missing; the audit trail says that an analysis gives no advice to buy or sell | unit |
| AC-19 | the votes read fails | the worker runs | the section says that ARP could not read all the data, not that ARP holds no votes | unit |
| AC-20 | a finished analysis | open its audit trail | every number of Key figures has a place; the changes on the year before stand in a step of their own that calculates them again | unit |
| AC-21 | an analysis sent back with "Say more about copper" | the new version is written | its question, and so the title of its files, is "Company analysis of <company>, new version. Remark: Say more about copper" | unit |
| AC-22 | the dev sign-in, where one person approves everything | the asker approves the own analysis | it is approved | unit |

Must not change: the routes `read`, `code`, `plan`, `documents`, `edit`, `act` (existing tests of `test_ask_loop_pg`, `test_agent_turns_pg` stay as they are).
