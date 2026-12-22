# One agent loop behind Ask

Status: Approved 2026-12-22 (Steffen approved the recommended options for the 21 Dec review, 23:41 Berlin). Steps that change stored data (re-scoring, data migrations, dropping tables) still go to the owner with a dry-run diff before they run.
Slug: `one-ask-loop`
Size: 3 slices, one PR each. Risk per slice below.
Basis: review 21 Dec, `S2.md` "Rebuild today", findings S2-03, S2-09..S2-12. Code read at `origin/main` 32f6259.
Needs: fix slice R2 merged first (Agent page Ask posts to `/api/agent/turns`, the old ask engine, the second turn
handler, the extra Word route and the agent register are gone, an auto-matched skill never refuses). Start each
slice by reading what R2 left; line numbers and file sizes here are from before R2.
R2 may keep either turn handler (`POST /turns` or `/turns/stream`). The loop sits behind the survivor; if only the
stream survives, "`POST /api/agent/turns`" and `P` below mean that route and its final `done` event.

## Summary

Ask decides once and then stops. The router picks one route; a wrong argument fails the turn; one question can read
only one thing; only proxy votes can be summarised in words. Beside it run a regex router, a single-shot code path
and a separate multi-turn code loop. This spec replaces them with one bounded loop behind `POST /api/agent/turns`:
the model picks a tool, code runs it, and the model may look at the result and go on. A simple question still costs
one model call and shows the same table as today.

## Design

One function, `arp/agent/loop.py::run`, with a step budget. Each step is one model call that returns an action;
code runs the action.

| Action | What runs | Ends the turn |
|---|---|---|
| `read` (capability, args, `then_continue`) | `router.run_read`, unchanged (names, context ids, trust floor, entitlements) | yes, unless `then_continue`, an earlier read of the turn (several reads get words) or a retryable error |
| `answer` (text) | nothing; accepted only after at least one read | yes |
| `documents`, `plan`, `edit` | the existing Research Desk, plan and Refine helpers, passed in by the API router | yes, first step only |
| `code` | the code steps below, as an `agent_turn` job | yes, first step only |
| code step `run_code` / `finish` | `sandbox.execute`, artifacts and limits as in `quant_loop` today | `finish` or budget |

- **Two action models, one loop.** The deciding steps return `TurnRouting` (kept name; fields `route` gains
  `answer`, plus `text: str | None`, `then_continue: bool = False` in place of `write_summary`). Code steps return
  `QuantTurnAction`, unchanged. The `am_sdk` module (about 9,000 tokens) is in the prompt of code steps only.
- **`answer`.** No skill refuses it (skill files list no such route). At step 1, or as a retry with no read done, the
  turn is `failed` with `no data was read for this answer`. `AgentTurn.route` stays `read`. `text` is ignored on
  other routes; `then_continue` is ignored on routes other than `read`. `standalone_question` and `reason` come from
  step 1.
- **A later model call that fails** (error, timeout, output that does not fit `TurnRouting`) ends the turn `done`
  with the reads kept and `narrative` null. A failure at step 1 stays today's 502 `router model failed`.
- **Models.** Step 1: `agent_router_model` at the router thinking level, as today. Later steps and code steps:
  `llm_model` at the turn's thinking level.
- **Budgets.** Deciding steps: at most 4 model calls per turn (the disclosure rewrite is not counted). A read chosen
  by the 4th call still runs. Code with `max_turns` 1 (default): the first successful run ends the turn `done` with no
  `finish` call and no narrative; a failed run is rewritten at most twice (not after a breach, a timeout or an
  unreachable sandbox, as today). Code with `max_turns` 2..5: exactly as `quant_loop` today (failed runs count,
  running out is `stopped`, `turn limit reached (n)`). `exploration_max_cost_usd` and the 25/50 tool-call limits stay.
  With `max_turns` 1 the exploration now records `turns` and an artifact as multi-turn does today (2 MB artifact cap;
  a result over 256 KB is stored as `{artifact_id, summary}`).
- **What the model sees of a read.** The result without `provenance`, every top-level list cut to its first 30 items
  (a line in front says how many there are), then the JSON cut to 16,384 bytes with a final line `(cut)`, plus the
  provenance warnings. All reads of the turn are in the prompt, each with these limits.
- **Words.** `then_continue` is set when the question needs another read, or asks for a summary, comparison or
  explanation. A question ending `[Output format: Executive Brief]` forces it for any read. Code cannot know that the
  next step will answer, so every step after a `query_votes` or `query_stewardship_brief` read has the vote summary's
  instructions (language, the four headings) in its system prompt. An `answer` text passes the disclosure guard
  rewrite of `quant_loop`. `narrative_unverified` is checked against every read of the turn.
- **Retry.** A read that fails because the model got the call wrong (unknown or non-read capability, argument
  validation, unknown metric, invalid aggregation) goes back to the model once (once per turn). Every other failure (a
  name that matches nothing or several things, an access refusal, a skill refusal, any other read error) is not
  retried: the person decides, not the model. With no successful read, a failure that is not retried (or the second
  failure) makes the turn `failed` with that read's message.
- **Several reads.** `route`, `capability`, `result` describe the last successful read; earlier ones are in a new
  field `AgentTurn.earlier_reads: [{capability, result}]` (default `[]`, oldest first), shown above it. They are in
  every export and in Copy: the export request body and the frontend payload carry `earlier_reads`, and both
  disclosure scans read them. A later read that fails for good ends the turn at once: `done`, the good reads kept,
  `narrative` = `Not read: <error>`. When the 4th call's read asks to continue, `narrative` =
  `Incomplete: step limit reached (4)`.
- **No writes after data.** `documents`, `plan`, `edit` and `code` are accepted only from step 1, before any tool
  result or read error is in the prompt. Text in a filing or a vote rationale cannot start a plan or change a
  document. From a later step they end the turn with what it has: `done` with `narrative` null when a read succeeded,
  else `failed` with the read's message.
- **Skills.** Unchanged files. A skill adds its instructions to every step's prompt; a picked skill's allow-list is
  checked on every read and hand-off step (as R2 leaves it), never on `answer`. A skill's "use exactly one read"
  wording stays as written.

### Gone

`try_fast_route` and its regexes; `vote_summary.asked_for`, `_with_vote_summary`, `_summary_llm`;
`explorations.write_code`, `run_question`, `PythonExplorationCode`, `PYTHON_SYSTEM` and the parse-check retry;
`quant_loop.run_loop` (moves into `loop.py`); the `explore.json` stand-in. `POST /api/agent/explorations` stays
and calls the loop with a code step first. `arp agent golden` calls the loop.

### Stays outside the loop (not Ask)

Research Desk internals, Refine internals, the planner and plan worker, Present gather, assist endpoints, the agent
board and background agents. The loop hands off to the first three; the rest have their own screens and golden sets.

## Quality gate

No golden set covers routing or typed reads today: `explore.jsonl` (4 cases) covers code only, `code_mode.jsonl`
(15 cases) is not in CI, `plans.jsonl` (6) is run by hand. So the gate is built first, on the old code.

- `backend/tests/golden/ask.jsonl`, 36 cases over the demo pack, at least 10 in German: single reads 12,
  stewardship questions the regex router answers today 6 (2 voice ledger, 2 policy, 2 engagement, checking
  `audience`, `include_documents`, `include_activities`), vote summaries 3, documents 3, plan 3, edit 2, code 3,
  ambiguous or unknown names 4. A case is `{id, type, question, context, expected: {route, capability?, reads?, args?,
  status, narrative?, numbers?, texts?}, must?}`. `type` is one of `single_read`, `stewardship`, `vote_summary`,
  `documents`, `plan`, `edit`, `code`, `name`, `multi_read`. `args` is a subset match after name resolution; `reads`
  lists the capabilities that must all be in the turn; `narrative: true` needs a non-empty one; `numbers` and `texts`
  are matched over results and narrative as `check_result` does.
- `arp agent ask-golden --cases <jsonl> --min-pass <n> [--budgets]` posts each case to `POST /api/agent/turns` on the
  app in its own process, so the same runner works on the old and the new code. No worker runs: `code`, `documents`,
  `plan` and `edit` cases are scored on the router's decision and the first response. The runner turns the LLM disk
  cache off (else repeat runs are cached answers at 0 s and $0) and counts calls and cost with a wrapper around the
  model client. It prints per case pass or fail, model calls, cost and seconds. Exit 1 below `n`, or when a `must`
  case fails; with `--budgets`, also when a budget row below is broken: any case over its max calls, or the median
  seconds or median cost of its cases over the row's figure. Rows by type: single read = `single_read`,
  `stewardship`, `documents`, `plan`, `edit`, `name` (max 1 call, 2 for one retry); written answer = `vote_summary`
  (max 2); two or three reads = `multi_read` (max 4). `code` has no budget gate.
- `must` cases: the 2 voice ledger cases (external audience) and the 4 ambiguous or unknown names.
- Baseline: 3 runs in the slice 1 PR (same behaviour as `main`); `B` = the middle score, written into the workflow as
  `--min-pass B-1` in that PR. `C`, the middle score of 3 `code_mode` runs, is written under "Slices" here.
  `B` below 30 means cases are wrong or ambiguous: fix the cases, not the threshold.
- Slice 2 adds `ask_loop.jsonl`, 8 cases the old code cannot pass (two reads, comparison in words, retry).
- CI: the golden-set workflow runs both files on PRs that touch `arp/agent`, `arp/platform/agent` or the files. The
  step needs `ARP_GEMINI_API_KEY` itself (the router is a Gemini model; an Anthropic key alone is not enough) and the
  demo pack (`DEMO_DATA_TOKEN || HOLDOUT_TOKEN`, as the Journeys job does), imported into its own empty database, not
  the one the other golden steps use. Without them it warns and passes, so each slice PR also pastes the scores.
  Slice 1 also adds the `ask_loop.jsonl` line, skipped while the file does not exist, so slice 2 leaves the workflow
  alone.

### Latency and cost budget

Estimates from prompt sizes (router system prompt about 2,100 tokens, `am_sdk` about 9,000) and the list prices in
`cost_tracker.py`; not measured. Slice 1 measures the baseline; if a budget is below today's measured value for a
type that this spec does not change, the measured value is the budget.

| Type | Model calls, today → new | Median time | Cost per question |
|---|---|---|---|
| Single read, documents, plan, edit (first response) | 1 → 1 (stewardship fast path 0 → 1) | 4 s | $0.002 |
| Read with one retry | 1, then failed → 2 | 10 s | $0.01 |
| Read with a written answer | 2 (votes only) → 2 | 20 s | $0.02 |
| Two or three reads with an answer | not possible → 3 or 4 | 45 s | $0.05 |
| Code, `max_turns` 1 | 2 to 4 → 2 to 4 | 60 s | $0.05 |
| Code, `max_turns` 2..5 | as today | as today | $0.50 cap |

## Slices

| # | Content | Risk | Prod LOC (estimate) |
|---|---|---|---|
| 1 | `ask.jsonl`, runner `ask-golden`, workflow step with the demo pack, baseline scores for `ask`, `explore` and `code_mode`. No behaviour change. | `risk:high` (workflow file, a repository secret) | +120 |
| 2 | `loop.py` for the deciding steps: continue, retry, answer, `earlier_reads` in API, TurnCard and exports. Delete the regex router and the vote-summary wiring. `ask_loop.jsonl`. | `risk:normal` | -150 |
| 3 | Code steps move into `loop.py`; single-shot explore and its stand-in go; `arp agent golden` uses the loop. | `risk:normal` | -250 |

Net after R2: about -300 production lines including the runner (-400 without it), tests about -400. The review's
-1,400 counts R2's deletions (about -600) and assumed a rewrite of `routers/agent.py` that this spec does not do.
Quality and one code path are the gain here, more than size.

Slice 2 regenerates the OpenAPI file and the frontend types.

No migration: `earlier_reads` lives in the turn's JSON body. No new turn status, so no new state model; the
existing rule that a finished turn is never written again is unchanged.

## Non-goals

Streaming model tokens; Present, assist endpoints, board, background agents; new capabilities; a new LLM client
method or provider tool-calling; changing Desk, Refine or planner behaviour; merging the thread stores.

## Decisions taken (owner approved recommended options on 21 Dec)

1. A single read answers as today: one call, table, no added words. Words only when asked for. (Writing prose for
   every read would double calls and time.)
2. The regex router is deleted; its three question types are golden cases. Cost: one router call, and those
   questions now need a model key
   (`tests/e2e/journeys/test_ask_without_model.py` asserts the opposite and is removed).
3. Structured actions through `complete_structured`, not provider tool-calling: works on every client and stand-in.
4. The router model decides first; the larger model writes. No model change for code.
5. Ambiguous names still ask the person.
6. `documents`, `plan`, `edit`, `code` only as the first step.
7. Single-shot explore becomes the loop with a budget of one successful run; its two reruns stay.
8. Output model names `TurnRouting` and `QuantTurnAction` are kept so most stand-ins and hidden tests survive.

## Rows of earlier specs superseded

The slice's holdout PR restates or retires: `agent-reads-by-name` AC-17 (fast-path reason), AC-18, AC-19, AC-20
(no stand-in; now need one); `ask-voting-answers` rows that use the `VoteSummaryNarrative` stand-in or
`write_summary`, and AC-23; every row that uses `explore.json` (code turns, explorations, Present from an
exploration), restated with a `QuantTurnAction` stand-in; any `agent-skills` row that relies on the fast path. The
slice PR lists the exact ids after `grep`; the test-writer retires them.

Repository tests removed or rewritten: `test_fast_agent_routing.py` (the fast-path tests go),
`test_vote_summary_pg.py`, `test_quant_loop_pg.py`, `test_agent_explorations_pg.py`, `test_agent_golden.py`,
`test_agent_turns_pg.py`, `test_vote_scope_pg.py` (calls `try_fast_route`), `test_agent_turn_job_pg.py` and
`e2e/test_sandbox_node_stack.py` (use `explore.json`), `e2e/journeys/test_ask_without_model.py` (needs the fast path).
Each PR lists every test change.

## Open risks

- The model may set `then_continue` too often (slower) or too rarely (no words). Watched by the per-type call
  count in the golden runner.
- Read results, including holdings, now go to the model when it continues. Same provider and caller entitlements
  as code mode today, but more often.
- Latency and cost figures are estimates until slice 1 measures them.
- The golden gate passes silently without the two secrets.
- PRs in flight that touch `arp/agent` or `routers/agent.py` will conflict with slices 2 and 3.

## Acceptance

"Demo pack" = `arp-demo-data` imported into an empty database, app started by `backend/scripts/e2e_stack.sh up`,
`ARP_STANDINS_DIR` set unless the row says real model. "Stand-in T = [a, b]" means `model/TurnRouting.json` is a
list of `{"output": …}` entries used in order, the last repeating; every entry also holds
`"standalone_question": "s", "reason": "r"`. "Q" = `model/QuantTurnAction.json`, the same way. RWE =
`7c3df530-407b-468c-9459-b0957ddeb6c8`; context `{workspace: "home"}` and `trust_floor` `accepted` unless said.
`F` = `{route: "read", capability: "query_facts", args: {company_ids: ["RWE"], field_ids: ["tp_h_scope1_emissions"]}}`
(3 rows). `S` = `{route: "read", capability: "query_stewardship", args: {company_ids: ["RWE"]}}` (1 row, `RWE AG`).
The holdout repo needs `specs/one-ask-loop/needs-demo-pack`, else its job starts without the pack.
`P` = `POST /api/agent/turns`. "Turn calls" = the `calls.jsonl` entries named `TurnRouting` added by that request.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | slice 1 merged; real model, demo pack | `arp agent ask-golden --cases tests/golden/ask.jsonl --min-pass 30` on `main` | exit 0; prints 36 case lines, each with pass or fail, calls, cost and seconds, and `ask golden: <n>/36 passed (min 30)` | golden |
| AC-2 | a cases file with one failing case marked `must` and 35 passing | `ask-golden --min-pass 30` with a stand-in model | exit 1; prints `ask golden: 35/36 passed (min 30)` | unit |
| AC-3 | slice 2; real model | `arp agent ask-golden --cases tests/golden/ask.jsonl --min-pass <B-1> --budgets` | exit 0 (B = the recorded baseline) | golden |
| AC-4 | slice 2; real model | `arp agent ask-golden --cases tests/golden/ask_loop.jsonl --min-pass 7 --budgets` | exit 0 | golden |
| AC-5 | T = [F] | P `{question: "RWE Scope 1?"}` | `status` `done`, 3 rows, `narrative` null, `earlier_reads` `[]`, 1 Turn call (regression) | holdout |
| AC-6 | T = [F + `then_continue: true`, `{route: "answer", text: "Three years are reported."}`] | P | `status` `done`, `capability` `query_facts`, 3 rows, `narrative` `Three years are reported.`, 2 Turn calls | holdout |
| AC-7 | T = [F + `then_continue`, S + `then_continue`, `{route: "answer", text: "Both read."}`] | P | `status` `done`, `capability` `query_stewardship`, `result.rows` 1 row, `earlier_reads` has 1 entry with `capability` `query_facts` and 3 rows, `narrative` `Both read.` | holdout |
| AC-8 | the turn of AC-7 | `GET /api/agent/turns/{turn_id}` and `GET /api/agent/turn-threads/{thread_id}` | both return the same `result`, `earlier_reads` and `narrative` | holdout |
| AC-9 | the turn of AC-7 | `POST /api/agent/turns/export/xlsx` with the turn's fields including `earlier_reads` | 200; the workbook has a sheet with the 3 emission rows and another with the 1 engagement row | holdout |
| AC-10 | T = [F + `then_continue`, `{route: "answer", text: "Emissions were 12345."}`] | P | `narrative_unverified` `[12345.0]` | holdout |
| AC-11 | T = [F with `capability: "nope"`, F] | P | `status` `done`, `capability` `query_facts`, 3 rows, 2 Turn calls; the second call's prompt contains `nope is not a read capability` | holdout |
| AC-12 | T = [F with `capability: "nope"`] | P | `status` `failed`, `error` `nope is not a read capability`, `earlier_reads` `[]`, 2 Turn calls | holdout |
| AC-13 | T = [F with `company_ids: ["Siemens Energy"]`, F] | P | `status` `failed`, `error` `Which company do you mean by "Siemens Energy"? SIEMENS ENERGY N AG, SIEMENS ENERGY INDIA LTD`, 1 Turn call | holdout |
| AC-14 | T = [F + `then_continue`, S with `company_ids: ["Zzyzx Nonexistent"]` + `then_continue`] | P | `status` `done`, `capability` `query_facts`, 3 rows, `narrative` `Not read: No company matches "Zzyzx Nonexistent".`, 2 Turn calls | holdout |
| AC-15 | T = [F + `then_continue`] (repeats) | P | `status` `done`, 4 Turn calls, 3 rows, `earlier_reads` has 3 entries, `narrative` `Incomplete: step limit reached (4)` | holdout |
| AC-16 | T = [F + `then_continue`, `{route: "plan"}`] | P, then `GET /api/plans` | turn `route` `read`, `status` `done`, `narrative` null, `plan_id` null; no new plan | holdout |
| AC-17 | T = [F + `then_continue`, `{route: "edit"}`], context `document: {kind: "deck", id: "no-such-deck"}` | P | `status` `done`, 3 rows, `error` null, `refine_turn_id` null | holdout |
| AC-18 | T = [F + `then_continue`, an entry that does not match `TurnRouting`] | P | `status` `done`, 3 rows, `narrative` null | holdout |
| AC-19 | T = [`{route: "read", capability: "query_voice_ledger", args: {}}`], skill `theme-deep-dive` picked | P | `status` `failed`, `error` `query_voice_ledger is not allowed by skill theme-deep-dive` (regression) | holdout |
| AC-20 | T = [F + `then_continue`, `{route: "read", capability: "query_voice_ledger"}`], skill `theme-deep-dive` | P | `capability` `query_facts`, `narrative` `Not read: query_voice_ledger is not allowed by skill theme-deep-dive` | holdout |
| AC-21 | T = [`{route: "read", capability: "query_votes", args: {}, then_continue: true}`, `{route: "answer", text: "ok"}`] | P `{question: "Fasse unsere Abstimmungen zusammen"}` | the second Turn call's system prompt contains `Kernaussage` and `in German` | holdout |
| AC-22 | T = [`{route: "read", capability: "query_votes", args: {}}`, `{route: "answer", text: "ok"}`] | P `{question: "Votes [Output format: Executive Brief]"}` | `narrative` `ok` | holdout |
| AC-23 | a fake model client: a `query_facts` read with `then_continue`, then answer `Following our engagement, BASF changed course.`, then a safe rewrite | the turn | `narrative` is the rewritten text | unit |
| AC-24 | T = [S with `include_activities: true`] | P `{question: "Show our engagements", context: {workspace: "stewardiq", company_id: RWE}}` | `reason` `r` (no fast path), 1 Turn call | holdout |
| AC-25 | T = [`aggregate_holdings` read]; a caller without the holdings grant | the turn | `status` `failed` with the same message as `POST /api/semantic/query/aggregate-holdings` refuses with, 1 model call (regression) | unit |
| AC-26 | T = [`{route: "documents"}`], context with `company_id` RWE | P | `status` `running`, `desk_chat_id` and `desk_turn_id` set, 1 Turn call (regression) | holdout |
| AC-27 | T = [`{route: "plan"}`], `model/PlanSteps.json` a valid one-step plan | P, poll the turn | `status` `draft`, `plan_id` set, 1 Turn call (regression) | holdout |
| AC-28 | demo pack, journey: stand-ins of AC-7 | open the Ask drawer on the RWE company page, ask `Scope 1 and engagements?`, reload, reopen the chat from Chats | both times the answer shows a table with 3 emission rows above a table with the `RWE AG` engagement, and the text `Both read.` | holdout |
| AC-29 | slice 3; T = [`{route: "code"}`], Q = [`{action: "run_code", code: "RESULT = [{\"a\": 1}]"}`] | P, poll until not `running` | `status` `done`, `result` `[{"a": 1}]`, `narrative` null, 1 Q call | holdout |
| AC-30 | as AC-29, Q = [`run_code` with `code: "raise ValueError(\"boom\")"`, `run_code` returning `[{"a": 2}]`] | P, poll | `status` `done`, `result` `[{"a": 2}]`, the exploration has 2 `turns` | holdout |
| AC-31 | as AC-29, Q = [`run_code` raising `boom`] (repeats) | P, poll | `status` `failed`, `error` contains `boom`, the exploration has 3 `turns` | holdout |
| AC-32 | as AC-29 with `max_turns: 3`, Q = [`run_code`, `{action: "finish", narrative: "One row."}`] | P, poll | `narrative` `One row.`, `final_artifact_id` of the exploration set (regression) | holdout |
| AC-33 | Q as AC-29 | `POST /api/agent/explorations` `{question: "x"}` | 200, `status` `done`, `result` `[{"a": 1}]`, `label` `exploratory`; no Turn call (regression) | holdout |
| AC-34 | slice 3; real model | `arp agent golden --cases tests/golden/explore.jsonl --min-pass 3` | exit 0 | golden |
| AC-35 | slice 3; real model | `arp agent golden --cases tests/golden/code_mode.jsonl --min-pass <C-1>` (C = slice 1's middle score of 3 runs) | exit 0 | golden |
| AC-36 | slices 2 and 3 merged | `grep -rnE "try_fast_route\|run_question\|write_code\|quant_loop\.run_loop\|exploration_code\|PythonExplorationCode\|with_vote_summary" backend/arp` | no match | unit |
| AC-37 | T = [F + `then_continue`, S + `then_continue`, `{route: "answer", text: "The reported emissions were 51891063 tCO2e."}`] | P | `narrative_unverified` `[]` (the number is from the earlier read) | holdout |
| AC-38 | T = [F + `then_continue`, `{route: "answer", text: "Done."}`], skill `theme-deep-dive` picked | P | `status` `done`, `narrative` `Done.`; the second Turn call's system prompt contains `Skill theme-deep-dive:` | holdout |
| AC-39 | T = [`{route: "answer", text: "42"}`] | P | `status` `failed`, `error` `no data was read for this answer`, `narrative` null | holdout |
| AC-40 | the turn of AC-5 | `POST /api/agent/turns/export/xlsx` with `earlier_reads: [{capability: "query_facts", result: {rows: [{note: "Following our engagement, BASF changed course"}]}}]` | 422, the disclosure guard names `engagement` | holdout |
| AC-41 | T = [F + `then_continue`, `{route: "code"}`] | P | `status` `done`, `route` `read`, `exploration_id` null, no `QuantTurnAction` call | holdout |
| AC-42 | T = [an entry that does not match `TurnRouting`] | P | 502 `router model failed`; no turn is stored (regression) | holdout |
| AC-43 | a read that returns 100 rows, then `answer` | the second model call | the prompt holds 30 of the rows, at most 16,384 bytes of the result, the provenance warnings and no `provenance` key | unit |
| AC-44 | a cases file whose one `single_read` case takes 2 calls without a retry, stand-in model | `ask-golden --min-pass 0 --budgets` | exit 1 and names the case | unit |
| AC-45 | as AC-29 with `max_turns: 2`, Q = [`run_code` as AC-29] (repeats) | P, poll | `status` `failed`, `error` `turn limit reached (2)` (regression) | holdout |
| AC-46 | T = [`{route: "code"}`], Q as AC-29 | P, poll; read `calls.jsonl` | the Turn call's prompt has no `am_sdk`; the Q call's prompt has it | holdout |

Must not change: a single read (AC-5); ambiguous names ask the person (AC-13); skill allow-list (AC-19);
entitlements (AC-25); documents and plan handoffs (AC-26, AC-27); code turns and explorations (AC-29 to AC-33,
AC-45); a router failure stores nothing (AC-42).

## spec-critic

Applied by the author first; the fresh pass is below. Fixed while applying it: a threshold on an unknown baseline got a floor (AC-1: 30); the budget
claim "not slower" became `--budgets` with numbers; "retries bad calls" got the exact error classes; the step limit,
partial failure and write-after-read got their own rows; a journey row was added for the two-read answer (AC-28;
TurnCard change only, so no separate prototype).

## Spec-critic (fresh pass, 22 Dec)

Checked against `origin/main` 32f6259 and the demo pack (AC-5's 3 Scope 1 rows and RWE's 1 engagement are there).

| # | Flagged | Fixed |
|---|---|---|
| 1 | Skills list no `answer` route, so every picked skill would refuse the written answer | `answer` is never refused (AC-38) |
| 2 | `answer` with no read would be an ungrounded model answer | refused (AC-39) |
| 3 | A failing later model call was undefined although AC-18 expected a result | Design bullet; AC-42 for step 1 |
| 4 | Vote headings "in the answer step": code cannot know which step answers | every step after a vote read (AC-21) |
| 5 | `max_turns` 1 ending without `finish`, and 2..5 "as today" against "successful runs": two readings | both spelled out; new `turns`/artifact behaviour named (AC-45) |
| 6 | Exports cannot include `earlier_reads` (not in the request body), and the disclosure guard would miss them | request body and both scans; AC-9 exact, AC-40 |
| 7 | Retry classes and first-read failure left open | listed; AC-12 |
| 8 | `ask-golden`: interface to old code, hand-off cases, budget rows, types open; LLM cache would fake the baseline | Quality gate; AC-44 |
| 9 | Workflow: Anthropic key alone runs no router; pack needs an empty database; baseline order open | Quality gate |
| 10 | R2 may keep only the stream route, rows say `POST /turns` | note under "Needs" |
| 11 | Tests that will break were missing (including the no-model journey) | list extended |
| 12 | AC-9, 15, 17, 25, 27, 36 not exact or not runnable as written | rewritten |
| 13 | No row for: checking numbers against earlier reads, code after data, read-size limits, `am_sdk` only in code | AC-37, 41, 43, 46 |

Still open for the owner: the golden gate needs `ARP_GEMINI_API_KEY` and a demo-pack token as repository secrets (the
workflow only warns without them; whether they exist was not checked), and slice 1's baseline needs that key.
