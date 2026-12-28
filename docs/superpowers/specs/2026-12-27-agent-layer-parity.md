# Agent layer: right figures, fast, on par with Palantir

Status: built; the owner released it for `main` by PR on 2026-12-28. Measured with a paid model the same day (60 questions).

## Goal

Steffen, 2026-12-27: an agent layer on par with Palantir's, that gives answers without mistakes and is faster than the
agents of Google and Anthropic. It develops the one Ask loop (`2026-12-22-one-ask-loop.md`) further; it replaces nothing.
That is the aim, not a result: a comparison with those agents needs runs with paid models. What the rows below hold is
the speed without a model (AC-1) and the checks against wrong figures.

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
2. **`query_companies`** (`arp/platform/semantic/company_query.py`): one value per company and figure. A figure and a
   growth rate come from one source. A ratio takes both figures of one fiscal year end, from one source if any has both, and never of two currencies. It ranks, filters, divides, and computes growth. It says how many
   companies it covers, names those without a value when there are at most
   25, and names those with another unit. Values older than 2.5 years stay out, unless the company or the year was named.
3. **Figure check** (`arp/agent/answer_check.py`): a sentence whose number no read holds, or that gives one company
   the figure of another, is written again once, else left out. The person
   sees which numbers were left out. This covers answers written from reads. Calculations keep the check they had: numbers are flagged, not removed.
   Years, numbers of the question and lengths of lists are not checked. A number a read states in prose (a passage of a filing,
   the rationale of a vote) is data of the company that record names. A minus said in words ("a net loss of 18,756",
   "fell by 5 %") counts as the minus the data holds, and a gain told as "a net loss of 5,879" is left out. Limits: a wrong rank ("BASF is third" when it is second) is not noticed; a gain told
   with "fell by" is not noticed, because a reduction may be stored without a minus; a loss told only by brackets, "(18,756)", is
   left out; a sentence without a company name is checked for its numbers
   only ("Its revenue was ..."), and one with several numbers beside fewer names does not say which number is whose.
4. **Known questions** (`arp/agent/known_questions.py`): a question that consists of nothing but a stored figure, stored
   companies or a portfolio, a year and filler words is answered without a model. One unknown word, and the model gets it.
   So is "how did we vote at X and Y", with or without a year and one of governance, pay and director elections.
   The router with regular expressions that slice 2 of one-ask-loop deleted guessed from keywords inside any sentence;
   this one has to account for every word. One word counts as a company only when the company goes by it, or when it is
   written as a name inside the question: "German revenue" and "low revenue" go to the model. Switch: `ARP_AGENT_KNOWN_QUESTIONS=false`.
5. **Changes in the chat** (`arp/agent/proposals.py`): the model fills a form, the person sees it and sends it, a second
   person approves it in the Inbox (only the dev sign-in without a token approves its own). Nothing is written before that. The executor checks company, restriction and the
   replaced value again. The router model's output for such a turn is the only model call of that turn:
   `{"route": "act", "capability": "next_step", "args": {"company": "RWE", "text": "Call the chair about the capex plan",
   "due": "2027-01-15"}, "standalone_question": "...", "reason": "..."}`. `capability` is `next_step` or `commitment`;
   `args.text` has 3 to 500 characters; `args.due` (ISO date) and `args.engagement` (its theme) are optional; `args.company`
   is a name or a company id and is optional on a company's page.
6. **MCP** (`arp/api/routers/mcp.py`): the read capabilities as tools, for the signed-in user with their rights. Current
   stateless protocol revision 2026-07-28 and the older `initialize` handshake.

7. **Votes** (`arp/agent/vote_answer.py`): a typed company name means the issuers it fits best, so "Apple" no longer
   brings in Apple Hospitality REIT; a name that begins several registered companies ("Toyota") means every issuer that
   starts with it (this replaces "every issuer that holds the word" of ask-voting-answers). In our own
   votes "governance" leaves out shareholder proposals on other matters, which the loader files under shareholder rights
   for want of a better category (`vote_labels.is_governance_proposal`), and says how many. The text is written from the
   counts, without a model, unless the model itself goes on after the read.
8. **Bounds** of `query_companies` count in ones, as people say them. A bound that can only have been meant in the stored
   unit is refused, and the answer repeats the condition it applied. A bound in another currency is not converted; the
   answer says so.

No new table and no migration. No new dependency.

## Not in this spec

A screen on which people build agents; writes over MCP; other actions than the two; free text over documents without a model.

**A question about one reason is answered as an executive summary** ("Write an executive summary of our votes at Apple and Nvidia
on board independence"), in the language of the question or the one it asks for ("auf Deutsch"). The sections by company and by year
are charts of the shared widget set in the chat, with a table one click away. Word and PDF show the chart above its table, Excel
and PowerPoint get a native chart, and Excel also the reason of every vote in full. Proposals and reasons stay in their own words.

## Acceptance

Data: the demo pack, unless "Given" says otherwise. `ARP_AGENT_KNOWN_QUESTIONS` is on and `ARP_STANDINS_DIR` unset (with
stand-ins every question goes to the router).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | no model key | `arp agent ask-golden --cases tests/golden/ask_known.jsonl --min-pass 6 --budgets` | exits 0: six right answers, 0 model calls, median at most 1.0 s | golden |
| AC-2 | three companies with 300, 200 and 100 of five in scope | ask for the highest | the three in this order, then "3 of 5 companies have a value and were compared." | unit |
| AC-3 | SIEMENS N AG and SIEMENS LTD stored | "What is Siemens' revenue?" | no figure; one button per company; a click answers for that company | unit |
| AC-4 | only MERCK & CO INC stored | a read for "Merck KGaA" | "Which company do you mean", MERCK & CO INC offered | unit |
| AC-5 | the demo pack | "Why did Apple's revenue fall?" | the model decides: 1 router call | unit |
| AC-6 | two portfolios that differ only in brackets | "Top 10 DAX holdings" | the model decides | unit |
| AC-7 | a company with two sources, one older than 2.5 years | rank by the figure | the current value is used and the company is not counted as old | unit |
| AC-8 | a company whose value is in JPY among USD values | compare them | it is not ranked; the answer names it with its unit | unit |
| AC-9 | values 100, 200 and 300 in USD million | rank those with `above` 250000000 (bounds count in ones; a bound of 250 is refused with "give the bound in ones") | `companies_with_value` 3, `companies_matching` 1, and the text says both | unit |
| AC-31 | 28 of 40 DAX companies with revenue in USD million, 9 above 50 billion | the model asks with `above` 50000000000 | `companies_matching` 9; the text starts "**9 companies** with Revenue above 50 billion USD." | unit |
| AC-32 | ELI LILLY and PFIZER stored | "Net income of Eli Lilly and Pfizer, please." | both companies, never one of them alone | unit |
| AC-33 | a figure no read holds, and no words from the model | ask for it | "No value is stored for <company>.", never an empty answer | unit |
| AC-34 | votes at Apple Inc. and Apple Hospitality REIT | `query_votes` with companies ["Apple"] | `matched_issuers` is `["Apple Inc."]` | unit |
| AC-35 | our votes at one company: "Report on Use of Artificial Intelligence", "Require Independent Board Chair" (both shareholder proposals) and "Ratify Ernst & Young LLP as Auditors" | `query_votes` with category "governance" | `total_items` 2 and `not_governance_count` 1 | unit |
| AC-36 | the demo pack | "Wie wir abgestimmt haben bei Apple, meta, alphabet und Microsoft bzgl governance issues" | 103 of 170 items against management, one line per company, "Nicht mitgezählt: 39" | golden |
| AC-37 | HOME DEPOT with share buybacks of 7,951 for the year to 2024-01-28 and 649 for the year to 2025-02-02 | the buybacks of 2024 | both figures, each with the end of its year | unit |
| AC-38 | SAP with 41,560 and BMW with 153,770 | the model writes "SAP's revenue was 153,770" | the sentence is left out, as in AC-11 | unit |
| AC-39 | Intel with a net income of -18,756, Ford with 5,879 | "Intel made a net loss of 18,756, while Ford earned 5,879" | shown; "Intel earned 18,756" is left out | unit |
| AC-40 | a preferred source with a value for 2024, another source with one for 2025 | the figure without a year | the value of 2025 | unit |
| AC-41 | "Siemens Energy and Siemens" both ask back | pick SIEMENS ENERGY N AG, then SIEMENS N AG | the question names both picked companies | unit |
| AC-42 | issuers Toyota Motor, Toyota Tsusho (registered) and Toyota Industries (not registered) | `query_votes` with companies ["Toyota"] | all three in `matched_issuers` | unit |
| AC-10 | the page of one company | the model asks `query_companies` without companies | every company is compared | unit |
| AC-11 | reads with RWE 38.2 % and BASF 32.4 % | the model writes "BASF has 38.2 %", and again when asked once more | the sentence is missing; `narrative_unverified` is `[38.2]` | unit |
| AC-22 | as AC-11 | the second answer is right | it is shown; `narrative_unverified` is `[]` | unit |
| AC-12 | the disclosure rewrite changes a number | answer | the changed number is left out | unit |
| AC-13 | an open engagement with RWE | ask to set its next step, press "Send for approval" | one pending action; the engagement is unchanged until another person approves | unit |
| AC-14 | two engagements of one theme | ask for a change | a button per engagement with its start date; the choice is not asked for again | unit |
| AC-15 | the next step or its date changed after sending | approve | status `FAILED`, the message names the current value, nothing overwritten | unit |
| AC-16 | an action sent to `POST /api/semantic/actions/propose` that names another company than the engagement's | approve | status `FAILED`, nothing written | unit |
| AC-23 | the company became restricted after the action was sent | approve | status `FAILED`, nothing written | unit |
| AC-24 | a closed engagement | approve a change to it | status `FAILED`, nothing written | unit |
| AC-25 | a prepared change | send it twice | one action | unit |
| AC-26 | revenue from two sources, net income from the second only | net income divided by revenue | both figures of the second source | unit |
| AC-27 | net income in USD, revenue in EUR | the same | no value | unit |
| AC-17 | a viewer's token | `tools/list` and `tools/call` over MCP | only reads; a write is an unknown tool | unit |
| AC-18 | a grouped comparison | "revenue by sector" | a table with companies, median and total per sector and the sentence "<n> of <m> companies have a value and were compared.", on screen and in the export | unit |
| AC-19 | 1440 px dark and 390 px light | ranking, choice, table, groups, change | no overlap, no console error, no failed request | evaluator |
| AC-21 | the demo pack, signed in as `t_approver1`, then `t_approver2`; a model or a stand-in that returns the form; RWE has one open engagement | approver 1 asks "Set the next step for RWE: call the chair about the capex plan by 15 January 2027", presses "Send for approval"; approver 2 approves it in the Inbox | the chat shows the change, then "Open in the Inbox"; after the approval and a reload, RWE's engagement shows the next step with its date | holdout |
| AC-20 | a paid model released by the owner | `arp agent ask-golden --cases tests/golden/ask_loop.jsonl --min-pass 12 --budgets` | exits 0 (13 cases) | golden |
| AC-28 | the demo pack | "What is Siemens' revenue?", click SIEMENS N AG, reload, open the chat | 85,116 USD million (2024) before and after the reload | holdout |
| AC-29 | a question handed to documents or a plan | ask it | the same turn as before this change | unit |
| AC-30 | the page of one company | the model asks `query_facts` without a company | that company's facts, as before | unit |
| AC-43 | a read with an argument it does not have (`companies` for `query_companies`) | the model asks for it | the read is not run; the model gets the names of the arguments and one more try | unit |
| AC-44 | the data holds a net income of +5,879 for Ford | the answer says "Ford made a net loss of 5,879 USD million." | the sentence is written again once, else left out | unit |
| AC-45 | net income 2024: General Motors 6,008, Ford 5,879 (also the median), SAP 3,380, with ranks 1 to 3 | "SAP earned 3,120 USD million." and "General Motors earned 5,879 USD million." | both sentences are found wrong (3,120 is not the rank 3; the median stands for no company); "above the median of 5,879" passes | unit |

Must not change: the hand-offs to documents, plan and code (AC-29) and `query_facts` (AC-30).

Supersedes in `2026-12-22-one-ask-loop.md`: AC-4 (now AC-20) and AC-10 (an invented number now costs a second call and its sentence, AC-11).
Supersedes in `agent-turn-router`: AC-17 and AC-18, the prompt's list of routes (it now holds `act`).
Supersedes in `ask-voting-answers`: AC-32 (a vote read now always carries a text, design point 7) and AC-11, the part that "Apple" also matches Apple Hospitality REIT (now AC-34); Pineapple Corp stays out as before.

## Changed existing tests

- `test_agent_turns_pg.py`: the prompt's list of routes now contains `act`.
- `test_agent_catalog.py`, `test_capabilities.py`, `test_drivers_impact.py`, `test_sandbox_tools.py`, `test_semantic_openapi_sdk.py`: the pinned lists contain `query_companies`.
- `test_vote_scope_pg.py`: "Apple" matches Apple Inc. alone; the test had pinned Apple Hospitality REIT beside it, the fault AC-34 corrects.
- No test was deleted or weakened.
