# Agent layer: right figures, fast, on par with Palantir

Status: built on the feature branch `claude/project-thread-msteo8`, not on `main`. No run with a paid model yet.

## Goal

Steffen, 2026-12-27: an agent layer on par with Palantir's, that gives answers without mistakes and is faster than the
agents of Google and Anthropic. It develops the one Ask loop (`2026-12-22-one-ask-loop.md`) further; it replaces nothing.

## What was missing

Read from Palantir's documentation (Agent Studio tools, announcements of December 2026) and measured on `main`.

| Palantir | ARP on `main` | This spec |
|---|---|---|
| Object query: filter, rank, aggregate | needs Python written by the model, in a background run | `query_companies`, one read (slice 1) |
| Request clarification, by click | the names as text | a button per name (slice 3) |
| Action tool, applied after confirmation | none in the chat | next step and commitment of an engagement (slice 3) |
| Parallel tool calls | one read after the other | up to five reads at once (slice 1) |
| Ontology MCP server for other agents | none | `POST /api/mcp`, reads only (slice 4) |
| AIP Evals | golden sets | golden cases for the new reads |
| Function tool, Agent Studio (people build agents) | capability catalog, skills | not in this spec |

## Design

1. **Company names.** `arp/core/company_names.py` grades how well a typed name fits a registry name. Only a clear best fit
   becomes a company; otherwise ARP asks. A typed legal form counts: "Merck KGaA" is not MERCK & CO INC.
2. **`query_companies`** (`arp/platform/semantic/company_query.py`): one value per company and figure, always from one
   source and one fiscal year end, in one unit. It ranks, filters, divides, and computes growth. It says how many
   companies it covers, which have no value and which cannot be compared. Values older than 2.5 years stay out of rankings.
3. **Figure check** (`arp/agent/answer_check.py`): a sentence whose number no read holds, or that gives one company
   the figure of another, is left out of the answer. The person sees which numbers were left out.
4. **Known questions** (`arp/agent/known_questions.py`): a question that consists of nothing but a stored figure, stored
   companies or a portfolio, a year and filler words is answered without a model. One unknown word, and the model gets it.
   The router with regular expressions that slice 2 of one-ask-loop deleted guessed from keywords inside any sentence;
   this one has to account for every word. Switch: `ARP_AGENT_KNOWN_QUESTIONS=false`.
5. **Changes in the chat** (`arp/agent/proposals.py`): the model fills a form, the person sees it and sends it, a second
   person approves it in the Inbox. Nothing is written before that. The executor checks company, restriction and the
   replaced value again.
6. **MCP** (`arp/api/routers/mcp.py`): the read capabilities as tools, for the signed-in user with their rights. Current
   stateless protocol revision 2026-07-28 and the older `initialize` handshake.

No new table and no migration. No new dependency.

## Not in this spec

A screen on which people build agents; writes over MCP; other actions than the two; free text over documents without a model.

## Acceptance

Data: the demo pack, unless "Given" says otherwise. `ARP_AGENT_KNOWN_QUESTIONS` is on.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | no model key | "What was BMW's revenue in 2024?" | status `done`, the text holds 153,770 USD million, no model call | golden |
| AC-2 | no model key | "Which DAX companies have the highest revenue?" | Mercedes-Benz, BMW, Deutsche Telekom in this order; the text says how many of 40 companies have a value | golden |
| AC-3 | SIEMENS N AG and SIEMENS LTD stored | "What is Siemens' revenue?" | no figure; one button per company; a click answers for that company | unit |
| AC-4 | only MERCK & CO INC stored | a read for "Merck KGaA" | "Which company do you mean", MERCK & CO INC offered | unit |
| AC-5 | a question with a word outside the known forms | ask it | the model decides, as before | unit |
| AC-6 | two portfolios that differ only in brackets | "Top 10 DAX holdings" | the model decides | unit |
| AC-7 | a company with two sources, one older than 2.5 years | rank by the figure | the current value is used and the company is not counted as old | unit |
| AC-8 | a company whose value is in JPY among USD values | compare them | it is not ranked; the answer names it with its unit | unit |
| AC-9 | a threshold | rank | `companies_with_value` ignores the threshold, `companies_matching` applies it, the text says both | unit |
| AC-10 | the page of one company | the model asks `query_companies` without companies | every company is compared | unit |
| AC-11 | reads with RWE 38.2 % and BASF 32.4 % | the model writes "BASF has 38.2 %" | the sentence is missing; 38.2 is listed as left out | unit |
| AC-12 | the disclosure rewrite changes a number | answer | the changed number is left out | unit |
| AC-13 | an open engagement with RWE | ask to set its next step, press "Send for approval" | one pending action; the engagement is unchanged until another person approves | unit |
| AC-14 | two engagements of one theme | ask for a change | a button per engagement with its start date; the choice is not asked for again | unit |
| AC-15 | the next step or its date changed after sending | approve | status `FAILED`, the message names the current value, nothing overwritten | unit |
| AC-16 | an action that names another company, or a company restricted since | approve | status `FAILED`, nothing written | unit |
| AC-17 | a viewer's token | `tools/list` and `tools/call` over MCP | only reads; a write is an unknown tool | unit |
| AC-18 | a grouped comparison | "revenue by sector" | a table with companies, median and total per sector, and how many companies it covers, on screen and in the export | unit |
| AC-19 | 1440 px dark and 390 px light | ranking, choice, table, groups, change | no overlap, no console error, no failed request | evaluator |
| AC-21 | the demo pack, approver 1 and approver 2, Agent ARP | approver 1 asks "Set the next step for RWE: call the chair about the capex plan by 15 January 2027", presses "Send for approval"; approver 2 approves it in the Inbox | the chat shows the change, then "Open in the Inbox"; after the approval and a reload, RWE's engagement shows the next step with its date | holdout |
| AC-20 | a paid model released by the owner | `ask_loop.jsonl` | at least 11 of 12 pass | golden |

Must not change: every other route of `/api/agent/turns`, and `query_facts` for callers that name it.

## Changed existing tests

- `test_agent_turns_pg.py`: the prompt's list of routes now contains `act`.
- `test_agent_catalog.py`, `test_capabilities.py`, `test_sandbox_tools.py`, `test_semantic_openapi_sdk.py`: the pinned lists contain `query_companies`.
- No test was deleted or weakened.
