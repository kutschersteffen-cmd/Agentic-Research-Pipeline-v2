# Agent reads take names: facts, portfolios, themes and Present decks answer from the right data

Status: Approved (self-approved 2026-12-20 after three spec-critic rounds, under the owner's standing overnight rule)
Slug: `agent-reads-by-name`
Risk: `risk:normal` (reads only, no schema change).
Size: `M`, two PRs (slice 1 router reads, slice 2 Present).
Source: agent check of v2 main d9f902a7 on 2026-12-20 (`/mnt/project-files/agent-check-2026-12-20/BERICHT.md`,
findings F1, F2, F6, F9): 8 of 15 read questions in the Ask panel failed or answered something else, and a Present deck
had no figure at all.

## Summary

The agent turn router (`POST /api/agent/turns`) and the Present gatherer send one read capability with ids the model
has to know: metric `field_ids`, `company_ids`, `portfolio_ids`, `taxonomy_id`. The model knows none of them, so it
guesses (`scope_1_emissions`; the demo pack's id is `tp_h_scope1_emissions`, name "Scope 1 emissions"), spends the turn on
a lookup (`search_metrics`, `resolve_entities`) instead of answering, or sends a company name (`RWE`) and the read is
refused. This spec lets every such argument be a name: the server resolves it to ids before the read runs, the
router prompt lists the portfolios and themes, the engagement fast path no longer drops a company named in the question,
and Present turns an exploration's table into a dataset the deck can chart.

## What changes

### Slice 1 (router reads)

1. **Names resolve to ids before a read runs.** A new function `resolve_read_args(capability_id, args, principal)` in
   `backend/arp/agent/read_args.py` returns the arguments with names replaced, or raises `ReadArgError(message)`.
   `router.run_read` calls it after filling the context's ids and before `input_model.model_validate`, so a context id
   goes through it too (a UUID or typed id is kept; a value nothing resolves, such as an unknown universe id, now fails
   with `No company matches "<value>".` instead of the capability's unresolved-reference message); a `ReadArgError`
   fails the turn (`status` `failed`, `error` = the message). "Contains the value as whole words" below means: value
   and name are split on every character outside `A-Za-z0-9`, case ignored, and the value's tokens appear one after
   another in the name's tokens (`E.ON` is in `E.ON SE`, not in `AEON` or `LEONARDO`). It changes only these
   arguments, on any capability that has them:
   - **Metrics** (`field_ids` items, `metric_id`). `norm(s)` is `s` lowercased with every character outside `a-z0-9`
     removed. A value that is a registered metric `field_id` (the registry `search_metrics` reads) is kept. Every
     value in `field_ids` (kept or not) also brings in each registered metric whose `norm(name)` equals `norm(name)` of
     the kept metric, or, for a value that is not a `field_id`, each metric whose `norm(field_id)`, `norm(name)` or
     `norm(synonym)` equals `norm(value)`, and then each such match's name siblings (every metric whose `norm(name)`
     equals the match's `norm(name)`), as for a kept id. Result order: the given order; for each value, the kept id or
     its direct matches (registry order), then their name siblings not yet listed (registry order); no duplicates. A value with no match stays as given (the capability then answers its own
     `unknown field or metric: <value>`, and the turn's `error` gets the suffix
     `. Metrics with a similar name: <a>, <b>, …` listing up to 5 `field_id (name)` pairs that
     `search_metrics(query=<value with "_" as " ">, limit=5)` returns, nothing when it returns none).
     `metric_id` is a single id: a non-id value with exactly one match is replaced by it; with two or more matches the
     builtin metric (`source_kind` `builtin`) is taken when there is exactly one, else `ReadArgError`
     `Several metrics are called "<value>": <field_id>, <field_id>, …` (registry order); with no match it stays as
     given and its error gets the same `. Metrics with a similar name: …` suffix.
   - **Companies** (`company_ids` items). A value that `check_company_ids` accepts (UUID or typed id) is kept. Any other
     value is looked up with `resolve_entities(query=value, kind="company")`: status `exact` → the candidate's `id`;
     status `ambiguous` with exactly one candidate whose `name` contains the value as whole words, case ignored → that
     candidate's `id`; else `ReadArgError`: `No company matches "<value>".` for `not_found`, or
     `Which company do you mean by "<value>"? <name>, <name>, …` (up to 5 candidate names, in the order
     `resolve_entities` returns them) for `ambiguous`.
   - **Portfolios** (`portfolio_ids` items, and the single `portfolio_id` of `query_stewardship`, `query_votes`,
     `query_voice_ledger` and `query_stewardship_brief`): the same rule with `kind="portfolio"`, kept when the value
     is the id of a stored portfolio; messages `No portfolio matches "<value>".` and
     `Which portfolio do you mean by "<value>"? …`.
   - **Themes** (`taxonomy_id`): the same rule with `kind="taxonomy"`, kept when the value is the id of a stored
     taxonomy; messages `No theme matches "<value>".` and `Which theme do you mean by "<value>"? …`.
2. **The router sees the portfolios and themes.** `router.user_prompt` gains keyword arguments
   `portfolios: list[tuple[str, str]] = ()` and `themes: list[tuple[str, str]] = ()` (`(id, name)` pairs) and stays
   free of storage; the turn endpoints read the lists and pass them in. It prints two lines after `Context:`:
   `Portfolios: <id> = <name>; …` (every stored portfolio, sorted by id, at most 50) and
   `Themes: <id> = <name>; …` (every taxonomy that has a ratified version, `TaxonomyStore.latest_ratified(id)` not
   None, with that version's `name`; sorted by id, at most 50); a line with no entry is left out. When a list cannot be
   read, the turn goes on without that line. The router system prompt (`router.SYSTEM`) gains, as its own line directly
   after the `read:` paragraph and not wrapped, the sentence "In args, a company, portfolio, theme or metric may be
   given by its name; ARP resolves names to ids."
3. **Enum arguments show their values.** In the router prompt's capability lines (`_compact_schema`), an argument whose
   schema is an `anyOf` or `$ref` that leads to an `enum` shows `{"enum": [...]}` (the enum's values, `null` left
   out), as a plain `enum` argument already does. Example: `describe_ontology`'s `entity_kind`.
4. **The engagement fast path keeps the company.** `try_fast_route` returns its engagement route
   (`query_stewardship`) only when the context holds a `company_id`; otherwise the question goes to the router model.
   The voice and policy fast paths stay as they are; the vote and composite-brief fast paths are left to spec
   `ask-voting-answers` (which removes them) and this spec does not change them.

8. **The holdout run can import the demo pack.** The holdout rows below need the demo pack's data, but
   `.github/actions/holdout-run/action.yml` starts the app on `arp portfolio seed-demo` only. When the checked-out
   holdout repo holds a file `specs/<slug>/needs-demo-pack` for a spec under test (or any such file on a full run), the
   action fetches `kutschersteffen-cmd/arp-demo-data` with its `token` input, runs `reassemble.py` and
   `scripts/demo_pack.py import` (as the `Journeys (demo pack)` job in `ci.yml` does) before
   `backend/scripts/e2e_stack.sh up`. Without that file the action runs as today. Slice 1's PR makes this change; the
   holdout PR for this spec adds `specs/agent-reads-by-name/needs-demo-pack`.

### Slice 2 (Present)

5. **Present reads resolve names too.** `presentation.gather._read` calls `resolve_read_args` before
   `input_model.model_validate`; a `ReadArgError` is recorded like a failed read: the note
   `(read not run: <message>)`. The gather system prompt (`gather._SYSTEM`) gains the line (not wrapped) "Companies, portfolios
   and metrics may be given by name.", its `aggregate_holdings` line gains the argument
   `"portfolio_ids": ["<portfolio id or name>", ...] | null` and stays one line, and the gather user prompt gains the
   same `Portfolios:` line as item 2 (gather reads the list itself and passes nothing when it cannot be read).
6. **An exploration's table becomes a dataset.** `_Gathered.add_value` takes as rows: the value itself when it is a
   list of 1 or more dicts; else `value["rows"]` as today; else the first key of a dict value (in key order) whose value
   is a list of 1 or more dicts. Those rows become dataset `<dataset_id>`. The dict's other keys with a scalar value
   (str, int, float, bool) go to the notes as one block: `Source: <…>` then one line `<key>: <value>` per key, in key
   order. A value with no such list stays one note as today. The block's first line is the `head` `add_value` gets
   (`Source: exploration <id>` for an exploration). The scalar block is added only when the rows came from a dict (the
   `rows` key or the first list key) and that dict has at least one scalar key; never when the value itself is the list.
7. **A storyline that still breaks a limit after its retry is kept.** `reporting.storyline.draft_storyline` no longer
   raises `ValueError("Storyline: …")` when `_errors` is not empty after the retry. It returns the second storyline and
   logs one WARNING `Storyline limits not met: <errors joined by "; ">`; the presentation reaches `storyline_ready`
   and the person sees the storyline before anything is built, as today. (Before: the presentation failed, and a rerun
   failed again because the model client's disk cache replays the same two answers.)

## Non-goals

- Narrative text for read answers (`narrative` stays null for reads; votes get one in `ask-voting-answers` slice 2).
- More than one read per turn, or a multi-step router.
- Changing `query_votes` / `query_stewardship_brief` arguments (spec `ask-voting-answers` owns them); item 1 still
  applies to their `company_ids` and `portfolio_id`.
- Merging duplicate registry companies or metrics.
- German theme names: `resolve_entities` matches stored names only ("Elektrolyseur" does not find
  "Electrolyser makers"); item 2 lets the router pick the id from the list.

## Defaults chosen (no owner question)

- Resolution happens in code, not by a second model call: deterministic, no extra latency.
- A metric name brings every metric of that name (item 1), because the demo pack stores RWE's Scope 1 emissions under
  the extracted field `tp_h_scope1_emissions` while the builtin `scope1_emissions` has no facts.
- The engagement fast path needs a company in the context (item 4): without one the fast path answered "engagements
  with RWE" with every engagement, BASF first.
- v2 PR #747 (job engine slice 2) changes `router.py` and `api/routers/agent.py`. If it is not merged when slice 1
  starts, slice 1 builds on `main` and whichever PR lands second rebases; the same for `ask-voting-answers` slice 1
  (both edit `user_prompt`).
- Item 7 keeps the presentation statuses and their order; it only changes which status a limit error leads to, so no
  state model is added (AC-38 covers the rule: a storyline that breaks only its limits never ends `failed`).

## Supersedes and test changes

Supersedes spec `agent-turn-router` AC-34 and AC-37 (a company value that is not an id is now resolved by name, so
`NOPE` fails with `No company matches "NOPE".` and a model-written `RWE` resolves), and AC-3, AC-27a and AC-33 (a
`query_facts` turn now also reads the name siblings of a given `field_id`, so it no longer equals the plain `/facts`
call). Also superseded: `agent-turn-router` AC-4 and `agent-skills` AC-9 (both compare the turn's provenance
`missing_count` with the plain `/facts` call, which the name-sibling read changes), and `ask-voting-answers` AC-23
("Show our engagements with BASF" in the `stewardiq` workspace no longer takes the engagement fast path without a
company in the context, item 4). Their hidden tests are retired by this spec's holdout PR; AC-1, AC-3, AC-6, AC-8,
AC-17 and AC-18 below replace them.

Repository tests this spec changes (the builder lists them in the PR):
- `tests/test_agent_turns_pg.py::test_an_unknown_universe_id_still_fails_the_read`: now asserts
  `error` = `No company matches "<id>".`.
- `tests/test_agent_turns_pg.py::test_company_ids_the_model_wrote_are_not_translated`: renamed
  `test_company_names_the_model_wrote_resolve`; asserts the read runs with the company's UUID.
- `tests/test_fast_agent_routing.py::test_try_fast_route_matches_stewardship_reads_in_zero_ms`: `r5` with context `{}`
  now returns `None`; with `{"company_id": "c1"}` it still returns `query_stewardship`.
- `tests/test_fast_agent_routing.py::test_milestone_or_engaged_alone_is_not_a_stewardship_question`: the question
  with context `{}` now returns `None`; with `{"company_id": "c1"}` it returns `query_stewardship`.
- `tests/test_agent_turns_pg.py::test_the_model_client_is_built_only_when_the_fast_route_does_not_answer` (F4-10): its
  two engagement questions are sent with `context.company_id` set to the test company, so no model client is built;
  the half that needs the router model is unchanged.
- `tests/test_agent_context_telemetry.py` and `tests/test_presentation_gather.py`: unchanged; a test that now reaches
  the metric registry or the portfolio list without a database stubs it.
- `tests/test_deck_assembly.py::test_storyline_rejects_long_subheading` and `::test_storyline_rejects_short_closing`:
  now assert the second storyline is returned and one WARNING `Storyline limits not met: …` is logged.

The context `portfolio_id` the fast paths copy is not tested: `TurnContext` does not accept a `portfolio_id` today.

## Acceptance

Demo pack = `arp-demo-data` imported into an empty database (`scripts/demo_pack.py import`, item 8 in the holdout
run), app started by `backend/scripts/e2e_stack.sh up`. Model answers come from stand-ins (`ARP_STANDINS_DIR`: `model/TurnRouting.json`,
`model/GatherPlan.json`, `model/Storyline.json`, `explore.json`); "routing {…}" below is the stand-in `TurnRouting`
answer. Turns use the request default `trust_floor` `accepted`. RWE = company `7c3df530-407b-468c-9459-b0957ddeb6c8`.
"Poll" = `GET /api/agent/presentations` until the row with the returned `report_id` has `status` `storyline_ready` or
`failed`, then `GET /api/agent/presentations/<report_id>` (its `datasets` entries are `{dataset_id, name, rows}`, `rows`
a count).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Demo pack; routing `{route: read, capability: query_facts, args: {field_ids: ["scope_1_emissions"]}}` | `POST /api/agent/turns` `{question: "RWE Scope 1?", context: {workspace: "argus", company_id: "7c3df530-407b-468c-9459-b0957ddeb6c8"}}` | `status` `done`; `result.rows` has exactly 3 rows, all `field_id` `tp_h_scope1_emissions`, `period_end` `2022-12-31`, `2024-12-31`, `2025-12-31` | holdout |
| AC-2 | Demo pack; routing as AC-1 but `field_ids: ["Scope 1 emissions"]` | same request | same 3 rows as AC-1 | holdout |
| AC-3 | Demo pack; routing as AC-1 but `field_ids: ["scope1_emissions"]` | same request | same 3 rows as AC-1 (the name sibling `tp_h_scope1_emissions` is added) | holdout |
| AC-4 | Demo pack; routing as AC-1 but `field_ids: ["zz_no_such_metric"]` | same request | `status` `failed`; `error` starts with `unknown field or metric: zz_no_such_metric` | holdout |
| AC-5 | Demo pack; routing as AC-1 but `field_ids: ["emissions_scope"]` | same request | `status` `failed`; `error` = `unknown field or metric: emissions_scope. Metrics with a similar name: ` followed by 5 `field_id (name)` pairs joined by `, `, the first `scope1_emissions (Scope 1 emissions)` | holdout |
| AC-6 | Demo pack; routing `{route: read, capability: query_facts, args: {company_ids: ["RWE"], field_ids: ["tp_h_scope1_emissions"]}}` | `POST /api/agent/turns` with context `{workspace: "home"}` | `status` `done`; exactly 3 rows, each `company_id` `7c3df530-407b-468c-9459-b0957ddeb6c8` | holdout |
| AC-7 | Demo pack; routing as AC-6 but `company_ids: ["E.ON"]`, `field_ids: ["tp_a_emissions_59"]` | same | `status` `done`; exactly 2 rows (`period_end` `2024-12-31`, `2025-12-31`), each `company_id` `ff98f3ce-7b8a-4180-90b4-d56dc9daedfb` | holdout |
| AC-8 | Demo pack; routing as AC-6 but `company_ids: ["Zzyzx Nonexistent"]` | same | `status` `failed`; `error` = `No company matches "Zzyzx Nonexistent".` | holdout |
| AC-9 | Demo pack; routing `{route: read, capability: aggregate_holdings, args: {portfolio_ids: ["DAX"], metric_id: "portfolio_weight_pct", group_by: "country"}}` | `POST /api/agent/turns` with context `{workspace: "home"}` | `status` `done`; the result's groups (every key except `provenance`) `[{key, value} for each entry of result.groups]` equals the same list from `POST /api/semantic/query/aggregate-holdings` `{portfolio_ids: ["portfolio_dax"], metric_id: "portfolio_weight_pct", group_by: "country", trust_floor: "accepted"}` | holdout |
| AC-10 | Demo pack; routing `{route: read, capability: query_themes, args: {taxonomy_id: "Electrolyser makers", include_exposures: true}}` | `POST /api/agent/turns` with context `{workspace: "home"}` | `status` `done`; `result.taxonomy.taxonomy_id` = `tax_electrolyser_makers` | holdout |
| AC-11 | Demo pack; routing as AC-10 but `taxonomy_id: "Elektrolyseur"` | same | `status` `failed`; `error` = `No theme matches "Elektrolyseur".` | holdout |
| AC-12 | Demo pack; any routing | `POST /api/agent/turns` `{question: "Which suppliers?", context: {workspace: "rd_lab"}}` | the stand-in call log (`calls.jsonl`, last `TurnRouting` entry) has a prompt line starting `Portfolios: ` that contains `portfolio_dax = DAX (public ETF holdings, 2026-11-02)` | holdout |
| AC-13 | as AC-12 | as AC-12 | the same prompt has a line starting `Themes: ` that contains `tax_electrolyser_makers = Electrolyser makers` | holdout |
| AC-14 | as AC-12 | as AC-12 | the logged system prompt contains `In args, a company, portfolio, theme or metric may be given by its name; ARP resolves names to ids.` | holdout |
| AC-15 | as AC-12 | as AC-12 | the logged system prompt's line starting `describe_ontology: ` contains `"entity_kind":{"enum":[` | holdout |
| AC-16 | Demo pack; routing `{route: read, capability: describe_ontology, args: {}}` | `POST /api/agent/turns` `{question: "What does the ontology hold?", context: {workspace: "home"}}` | `status` `done` (regression: no argument means the whole ontology) | holdout |
| AC-17 | Demo pack; routing `{route: read, capability: query_stewardship, args: {company_ids: ["RWE"]}}` | `POST /api/agent/turns` `{question: "Show our engagements with RWE", context: {workspace: "stewardiq"}}` | `reason` is the stand-in's reason (not `Fast-path deterministic route to stewardship engagements.`); `result.rows` has 1 row with `company_name` `RWE AG` | holdout |
| AC-18 | Demo pack, no stand-in | `POST /api/agent/turns` `{question: "Show our engagements", context: {workspace: "stewardiq", company_id: "7c3df530-407b-468c-9459-b0957ddeb6c8"}}` | `reason` = `Fast-path deterministic route to stewardship engagements.`; `result.rows` has 1 row with `company_name` `RWE AG` (regression) | holdout |
| AC-19 | Demo pack, no stand-in | `POST /api/agent/turns` `{question: "What is our house stance on coal?", context: {workspace: "stewardiq"}}` | `capability` `query_stewardship_policy`; `reason` starts with `Fast-path` (regression) | holdout |
| AC-20 | Demo pack, no stand-in | `POST /api/agent/turns` `{question: "Show the VOICE ledger", context: {workspace: "stewardiq"}}` | `capability` `query_voice_ledger`; `reason` starts with `Fast-path` (regression) | holdout |
| AC-21 | Demo pack; routing as AC-6 | `POST /api/agent/turns/stream` with the AC-6 body | the `done` event's turn has `status` `done` and exactly 3 rows | holdout |
| AC-22 | Demo pack; routing as AC-6 but `company_ids: ["Siemens Energy"]` | `POST /api/agent/turns` with context `{workspace: "home"}` | `status` `failed`; `error` = `Which company do you mean by "Siemens Energy"? SIEMENS ENERGY N AG, SIEMENS ENERGY INDIA LTD` | holdout |
| AC-23 | Demo pack; routing as AC-9 but `portfolio_ids: ["MSCI"]` | same as AC-9 | `status` `failed`; `error` = `Which portfolio do you mean by "MSCI"? MSCI EM (public ETF holdings, 2026-11-02), MSCI World (public ETF holdings, 2026-11-02), MSCI Europe (public ETF holdings, 2026-11-02)` | holdout |
| AC-24 | A metric registry, in this order, with `tp_h_scope1_emissions` (extracted) and `scope1_emissions` (builtin), both named `Scope 1 emissions` | `resolve_read_args("query_facts", {"company_ids": ["7c3df530-407b-468c-9459-b0957ddeb6c8", "ISIN:DE0007037129"], "field_ids": ["x"]}, p)` | `company_ids` is returned unchanged | unit |
| AC-25 | as AC-24 | `resolve_read_args("query_facts", {"field_ids": ["tp_h_scope1_emissions"]}, p)` | `field_ids` = `["tp_h_scope1_emissions", "scope1_emissions"]` | unit |
| AC-26 | as AC-24 | `resolve_read_args("aggregate_holdings", {"metric_id": "Scope 1 emissions"}, p)` | `metric_id` = `scope1_emissions` | unit |
| AC-27 | A registry with two extracted metrics named `Capex` (`a_capex`, `b_capex`) and no builtin of that name | `resolve_read_args("aggregate_holdings", {"metric_id": "capex"}, p)` | raises `ReadArgError("Several metrics are called \"capex\": a_capex, b_capex")` | unit |
| AC-28 | Demo pack; routing as AC-9 but `metric_id: "zz_no_such_metric"` | same as AC-9 | `status` `failed`; `error` starts with `unknown field or metric: zz_no_such_metric` | holdout |
| AC-29 | 51 stored portfolios `p00`…`p50`, one ratified and one draft taxonomy | `router.user_prompt(..., portfolios=[...], themes=[...])` with those lists as the endpoint reads them | the `Portfolios:` line holds 50 entries, `p00` first, `p49` last; the `Themes:` line holds only the ratified taxonomy | unit |
| AC-30 | No stored portfolio and no ratified taxonomy | `router.user_prompt(...)` | the prompt has no line starting `Portfolios:` or `Themes:` | unit |
| AC-31 | Demo pack; stand-in `GatherPlan` `{reads: [{capability_id: "query_facts", args: {company_ids: ["RWE"], field_ids: ["Scope 1 emissions"]}}]}` and a valid stand-in `Storyline` | `POST /api/agent/presentations` `{prompt: "RWE emissions"}`, then poll | `status` `storyline_ready`; `datasets` contains `{dataset_id: "query_facts_1", rows: 3}`; `notes` contains neither `read failed` nor `read not run` | holdout |
| AC-32 | as AC-31 | as AC-31 | the last `GatherPlan` entry of `calls.jsonl` has a system prompt containing `Companies, portfolios and metrics may be given by name.` and a prompt line starting `Portfolios: ` that contains `portfolio_dax = DAX (public ETF holdings, 2026-11-02)` | holdout |
| AC-33 | Demo pack; stand-in `explore.json` `{"DAX top 10": [{"code": "RESULT = {\"top10\": [{\"name\": \"SAP\", \"weight_pct\": 11.77}, {\"name\": \"SIEMENS N AG\", \"weight_pct\": 11.26}], \"combined_weight_pct\": 64.95, \"portfolio\": \"DAX\"}"}]}`; `POST /api/agent/explorations` `{question: "DAX top 10"}` then `POST /api/agent/explorations/<id>/accept`; stand-in `GatherPlan` `{reads: []}` | `POST /api/agent/presentations` `{prompt: "DAX top 10", source: {kind: "exploration", id: <id>}}`, then poll | `datasets` contains `{dataset_id: "exploration_<id>", rows: 2}` | holdout |
| AC-34 | as AC-33 | as AC-33 | `notes` contains the line `combined_weight_pct: 64.95` and the line `portfolio: DAX` | holdout |
| AC-35 | The value `{"top10": [{"name": "SAP", "weight_pct": 11.77}]}` | `_Gathered.add_value("d", "Source: x", value)` | dataset `d` has columns `name`, `weight_pct` | unit |
| AC-36 | The value `{"rows": [{"a": 1}], "n": 2}` | `_Gathered.add_value("d", "Source: x", value)` | dataset `d` with 1 row (regression: `rows` key still used); notes hold `Source: x` then `n: 2` | unit |
| AC-37 | The value `[{"a": 1}]` | `_Gathered.add_value("d", "Source: x", value)` | dataset `d` with 1 row; no note is added | unit |
| AC-38 | Demo pack; stand-in `GatherPlan` `{reads: []}`; stand-in `model/Storyline.json` is a list of 2 entries `{"output": <storyline>}`, each storyline with a title of at most 10 words, every subheading at most 16 words, every slide with a `visual`, and a `closing` of 1 entry | `POST /api/agent/presentations` `{prompt: "x"}`, then poll | `status` `storyline_ready` (rule: a storyline that breaks only its limits never ends `failed`) | holdout |
| AC-39 | as AC-38 | as AC-38 | the lines of `$state/worker.log` (`e2e_stack.sh`) added during this request include exactly one containing `Storyline limits not met: closing: 2 to 5 next actions` | holdout |
| AC-40 | Demo pack; stand-in `GatherPlan` with `company_ids: ["Zzyzx Nonexistent"]`, `field_ids: ["tp_h_scope1_emissions"]` | as AC-31 | `notes` contains `(read not run: No company matches "Zzyzx Nonexistent".)` | holdout |
| AC-40a | The holdout repo has `specs/agent-reads-by-name/needs-demo-pack` | the Holdout acceptance job runs on a PR with `Spec: agent-reads-by-name` | its log has a line starting `ok restore: database at revision` (printed by `demo_pack.py import`) before the line of `e2e_stack.sh up` | evaluator |
| AC-40b | No spec under test has a `needs-demo-pack` file | the Holdout acceptance job runs | no demo-pack step runs (regression: other specs' runs are unchanged) | evaluator |
| AC-41 | Demo pack; `e2e_stack.sh up` with `ARP_STANDINS_DIR` unset and a model API key set (router model = setting `agent_router_model`) | the Ask panel questions below, each in a new thread | at least 3 of the 4 turns end `done` with the listed value: (1) "What were RWE's Scope 1 emissions in 2024?", context `{workspace: "argus", company_id: "RWE"}` → a `result.rows` entry with `period_end` `2024-12-31` and `value` `53242042.0`; (2) "What is our exposure to Germany in the DAX portfolio?", `{workspace: "home"}` → a result group with key `Germany`; (3) "Which companies are most exposed to the Electrolyser makers theme?", `{workspace: "home"}` → `result.taxonomy.taxonomy_id` `tax_electrolyser_makers`; (4) "Show our engagements with RWE", `{workspace: "stewardiq"}` → `result.rows` all `company_name` `RWE AG` | evaluator |
| AC-42 | Demo pack; routing `{route: read, capability: query_stewardship, args: {portfolio_id: "DAX"}}` | `POST /api/agent/turns` `{question: "Engagement coverage of the DAX?", context: {workspace: "home"}}` | `status` `done`; `result.portfolio_coverage.portfolio_id` = `portfolio_dax` and `total_company_count` = `40` | holdout |
| AC-43 | as AC-31 but the `GatherPlan` read is `{capability_id: "aggregate_holdings", args: {portfolio_ids: ["DAX"], metric_id: "portfolio_weight_pct", group_by: "country"}}` | as AC-31 | the last `GatherPlan` system prompt contains `"portfolio_ids": ["<portfolio id or name>", ...] \| null`; `notes` contains neither `read failed` nor `read not run` | holdout |
| AC-44 | as AC-24, and `scope1_emissions` has the synonym `GHG scope 1` | `resolve_read_args("query_facts", {"field_ids": ["GHG scope 1"]}, p)` | `field_ids` = `["scope1_emissions", "tp_h_scope1_emissions"]` | unit |
| AC-45 | The value `{"rows": [{"a": 1}], "provenance": {}}` | `_Gathered.add_value("d", "Source: x", value)` | dataset `d` with 1 row; no note is added | unit |

Must not change: the voice and policy fast paths (AC-19, AC-20); the engagement fast path with a company in context
(AC-18); a read whose ids are already ids (AC-24); an exploration result under `rows` (AC-36); `describe_ontology`
without arguments (AC-16).
