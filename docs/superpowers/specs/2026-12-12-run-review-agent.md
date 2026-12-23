# Run review agent: suggestions for the next run

Status: Approved 2026-12-12, self-approved under the owner's standing rule (2026-11-28, re-confirmed 2026-12-12 23:01 UTC) after four spec-critic rounds (35 findings, all fixed as suggested)
Slug: `run-review-agent`
Risk: `risk:normal` for both slices (a new backend package and API routes, one new page; no migration, no schema
change, no path the golden-set job watches)
Size: `M`, two slices, one PR each. Each slice PR says `Spec: run-review-agent` and runs the Acceptance rows of its
slice and of the earlier slice (the table has a Slice column). A slice-2 row is skipped, not failed, until slice 2 is
on `main`.

## Summary

After an Argus extraction run the analyst wants to know what to change so the next run is better: which field
definition misleads the extractor, which field is never disclosed, which setting costs money without effect, which
company had no usable document. Today ARP sorts the values of a run (the existing review in `arp/argus/run_review.py`:
clean, to look at, not reported) but nothing reads the run's trace to propose changes.

This spec adds the **run review agent**, item B14/F14 of the plan "Argus and Research Desk: implementation plan"
(https://claude.ai/artifact/HEt7XAniY3yB5Gnj5JyMRM, table "Slices and order", PR 14), as the owner listed it on
2026-12-12:

1. **Slice 1, backend.** A package `backend/arp/run_review/` that reads a finished run's values, review decisions and
   trace (`run_attempts`, `stage_events`, `model_calls`), turns them into numbered facts, asks the model once for
   up to five suggestions of four kinds (`fields`, `settings`, `definition`, `documents`), checks every suggestion
   against the facts and the stored schema, profile and flow, and stores what passes. Each suggestion carries its
   evidence, its expected effect and the exact request its button sends. Routes: `POST` and `GET
   /api/runs/{run_id}/review-suggestions`, `PATCH /api/runs/{run_id}/review-suggestions/{suggestion_id}`. The agent
   is registered in the agent register as `run_review`.
2. **Slice 2, frontend.** A **Run review** page `#/argus/run-review/<run_id>`: suggestion cards with their buttons,
   "What I looked at", and a cost bar by stage. Linked from the Monitor of a finished run.

Nothing is applied without a click. A settings suggestion always creates a new profile and never changes an existing
one. The existing `arp/argus/run_review.py` (clean / to look at, `GET`/`POST /api/argus/runs/{run_id}/review`) stays
as it is; it is not this agent.

## Basis

- Owner list of 2026-12-12 22:49 UTC (backend item 9, frontend item 14) and the plan's "Run review agent" section:
  inputs are the run's values and statuses, review decisions with their comments, the trace and earlier runs with
  the same fields; output up to 5 suggestions with kind, evidence, expected effect and the endpoint the button calls.
- Owner rule 2026-12-12 23:01 UTC: recommendations must serve robustness, scale, efficiency and precision. This spec
  serves them as follows: the model sees only computed facts and may only cite them (precision); every suggestion is
  checked by code before it is stored and its request body is built by code, not by the model (robustness); one
  model call per review with a bounded prompt (efficiency, scale); costs come from the trace by SQL aggregation.
- Builds on `argus-run-backend` (trace tables, `arp/db/trace_store.py`), `agent-register` (`AgentSpec`,
  `arp/runtime/platform_agents.py`), `argus-target-state` slice 8 (profiles, `arp/argus/profiles.py`, `POST
  /api/argus/profiles`), the schema registry (`POST /api/extraction/schemas?base_version=`) and the Argus flow API
  (`POST /api/argus/flows/{flow_id}/documents/find`).
- Model access only through `arp.llm.factory.build_llm_client(settings)` (the corporate gateway client in the bank,
  the stand-in client when `ARP_STANDINS_DIR` is set). No other client, no direct HTTP.
- Design: Marine (dark) and Schneeweiß (light) themes; amber (`--warn`) = a person must act, blue (`--arp-run`) =
  an agent works, ink = settled. UI text in English.

## Decisions taken (defaults; the owner can change them in a word)

1. **The model words, code decides.** Facts, evidence texts, request bodies and profile names are made by code. The
   model chooses which facts matter and writes the title, the reasoning, the expected effect and the proposed change.
2. **One suggestion per target.** At most one `settings` suggestion, one `fields` suggestion, one `definition`
   suggestion per field and one `documents` suggestion per company; the first draft that passes all checks wins; a
   dropped draft takes no target.
3. **Schema changes become a new unreleased schema version**, saved through the registry; the run's own schema is
   never changed and nothing is released. A changed field gets a new field version (released field versions are
   immutable).
4. **Suggestions are stored in Postgres** as a JSON document (`app_documents`, namespace `run_review_suggestions`,
   key = run id), not in the run folder. One stored review per run; a new review replaces it.
5. **The review runs as a task in the API process** (`keep_task`), like the existing run review; a review still
   `running` 15 minutes after it started reads as `failed` with `The review was interrupted.`
6. **Golden-set history is not an input yet.** `POST /api/argus/profiles/{id}/test` (plan PR 13) does not exist on
   `main`; when it lands, its results become one more fact kind in a later change. A settings card links to Settings,
   where the person can test the new profile.
7. **New page instead of reworking the old one.** `#/argus/run-review/<run_id>` is new; `pages/ArgusRunReview.tsx`
   (the old clean / to-look-at page, no longer routed) is not touched.

## What changes

### Slice 1: the agent and its API

#### Package `backend/arp/run_review/`

Three modules; names are binding because tests import them:

- `facts.py`: `build_facts(settings, run_store, run_id) -> FactSet`, deterministic, no model.
- `agent.py`: the output models `SuggestionDraft` and `RunReviewDrafts`, the model call, `check_drafts(...)`, and
  `async def review_run(settings, run_store, run_id) -> StoredReview`; the router passes it to `keep_task`.
- `store.py`: read and write the stored review (`JsonDocumentRepo`, namespace `run_review_suggestions`).

It imports only platform, core and legacy packages (`arp.argus`, `arp.db`, `arp.review`, `arp.extraction`,
`arp.storage`, `arp.llm`), never `arp.api` or `arp.runtime`. Map it to the argus domain: add `"run_review": "argus"`
to `LEGACY_DOMAINS` in `.github/scripts/arch_guard.py`; `arch_guard.py --strict` then passes.

#### Facts

A fact is `{"id": str, "text": str, "href": str | null}`. `build_facts` produces them in this order, from the run's
newest attempt where the trace is concerned. `<field name>` is the field's `name` in the run's `schema.json`;
`<company name>` is the run's `CompanyRef.name`; money is `$` with two decimals; seconds are whole numbers.

| Kind | id | text | href | When |
|------|----|------|------|------|
| run values | `run:values` | `<v> values in <c> companies; <nr> not reported, <o> waiting for review` | null | always |
| run cost | `run:cost` | `Cost $<total>` | null | the run has no `cost_limit_usd` in its params |
| run settings | `run:settings` | `Settings: <label>, quality <mode>, <p> passages per field, batch size <b>, send below <s>, model <m>, OCR <ocr>` | null | always |
| cost limit | `run:cost_limit` | `Cost $<total> of a $<limit> limit` (both 2 decimals) | null | the run's params have `cost_limit_usd` |
| field not reported | `field:<field_id>:not_reported` | `<field name>: not reported for <n> of <c> companies` | null | n ≥ 1 |
| field open items | `field:<field_id>:open_items` | `<field name>: <n> values wait for review` | null | n ≥ 1 |
| field decisions | `field:<field_id>:decisions` | `<field name>: <a> approved, <k> corrected, <r> rejected, <e> escalated` | null | any decision on the field |
| reviewer note | `note:<i>` (i = 1, 2, … by `decided_at`, newest first) | `<company name> · <field name>, <decision>: "<comment>"` (comment cut to 200 characters); for a decision on an item that is no value: `<company name or item_key> · <item kind>, <decision>: "<comment>"` | `#/argus/review/<run_id>/<item_key>` | a decision with a non-empty `comment`; at most 20 |
| company failed | `company:<company_key>:failed` | `<company name>: <stage> failed: <error>` (first failed stage event; error cut to 200 characters) | `#/argus/inspector/<run_id>/<company_key>` | the company has a `failed` stage event |
| company no document | `company:<company_key>:no_document` | `<company name>: no document was read` | `#/argus/inspector/<run_id>/<company_key>` | the company has no `read` stage event with status `done` |
| stage cost | `stage:<stage>:cost` | `<Stage label>: $<cost> in <n> calls, <s> s, <e> failed calls, <f> fallbacks` | null | the stage has ≥ 1 model call |
| earlier run | `earlier:<run_id>:<field_id>` | `Earlier run <run_id> (<YYYY-MM-DD>): <field name> not reported for <n> of <c> companies` | `#/argus/monitor/<run_id>` | up to 3 newest extraction runs created before this run, status `completed` or `partially_completed`, same `schema_id`; one fact per field of this run's schema whose `field_id` is in the earlier run's `schema.json`, emitted also when n = 0 |

Details:

- **Order inside a kind**: fields in the run schema's field order, companies in the run's company order
  (`RunStore.load_companies`), stages in the order `read, find, extract, check, combine`, notes newest first, earlier
  runs newest first and inside one run in schema field order.
- **Values** are the fields of `RunStore.read_results(run_id)`; not reported = `value` is null. Waiting for review =
  open items of kind `value` of the run, from `arp.review.items.list_open_items(run_store, Principal(user_id="system",
  name="system", role="approver"), run_id=run_id)`; other open item kinds are not counted.
- **Company and field of a decision**: the results row and field whose `results_field_key(record, f)` equals the
  decision's `item_key`. A decision whose `item_key` matches no results field is a decision on an item that is no
  value: it is left out of `field:*:decisions` and its note uses the second text form (item kind from the review
  queue, else `item`).
- **Recorded settings → profile keys.** The run's `params` (written by `run_params` in `arp/argus/profiles.py`) map to
  `ProfileSettings` as follows; this mapping gives "the run's settings" everywhere in this spec:

  | `ProfileSettings` key | from `params` |
  |-----------------------|---------------|
  | `mode` | `settings.mode` |
  | `passages_per_field` | `settings.evidence_max_chunks` |
  | `batch_size` | `settings.extraction_group_size` |
  | `send_below_score` | `settings.confidence_review_threshold` |
  | `model` | `settings.llm_model`, null when absent |
  | `ocr` | `settings.vision_fallback_enabled`: absent `auto`, true `always`, false `off` |
  | `cost_limit_usd` | `cost_limit_usd` |
  | `run_review` | `run_review` |

  `model` and `ocr` always follow their rows; every other key whose source is absent takes the base profile's value
  (below). A `ProfileSettings` key added later (plan PR
  12) that has no row here takes the base profile's value.
- **Settings label** is the run's `params.settings_profile`, or `none` when absent; `<mode>`, `<p>`, `<b>`, `<s>`,
  `<m>`, `<ocr>` are the run's settings, `<m>` is `default` when `model` is null.
- **Decisions** are `RunStore.read_decisions(run_id)`, counted by `decision` (`approve`, `correct`, `reject`,
  `escalate`); a later decision on the same item counts too (it is what reviewers did).
- **Money**: `cost_usd` is summed as `Decimal`; facts show 2 decimals; `cost_by_stage.cost_usd` is the sum rounded
  to 4 decimals, as a JSON number. `<total>` is the sum over all attempts' model calls of the run. Seconds are
  `round()` of the summed `seconds`.
- **Stage labels**: `read` Reading, `find` Finding, `extract` Extracting, `check` Checking, `combine` Combining.
  Cost is the sum of `cost_usd` (null counts as 0); failed calls have a non-null `error`; fallbacks have a non-null
  `fallback_from`.
- **Prompt bound**: the facts go into the prompt as JSON lines in the order above; once the next line would take the
  fact-lines block past 60,000 characters, it and all later facts are left out. Only facts that went into the prompt can be
  cited. `FactSet` keeps the facts sent and the counts for "What I looked at".

#### The model call

One `complete_structured` call on `build_llm_client(settings)`, `temperature=0`, `max_tokens=4000`,
`output_model=RunReviewDrafts`:

Both output models carry no length or count constraints (no `min_length`, `max_length`, `Field` limits): every
limit is applied by the cuts and checks below, so a draft that breaks a limit is dropped, not a failed review.

```python
class SuggestionDraft(BaseModel):
    kind: Literal["fields", "settings", "definition", "documents"]
    title: str            # cut to 80 characters
    why: str              # cut to 300 characters
    evidence: list[str]   # fact ids, 1 to 5
    expected_effect: str  # cut to 200 characters
    field_id: str | None = None        # definition: the field to change
    company_key: str | None = None     # documents: the company
    settings: dict | None = None       # settings: only the keys that change, with their new values
    add_fields: list[dict] = []        # fields: new FieldDefinition bodies (name, description, data_type, unit,
                                       #   extraction_instructions, seed_keywords), at most 3
    remove_fields: list[str] = []      # fields: field ids to drop, at most 3
    definition: dict | None = None     # definition: any of description, extraction_instructions, seed_keywords

class RunReviewDrafts(BaseModel):
    suggestions: list[SuggestionDraft]  # only the first 8 are read
```

The system prompt says: suggest at most five changes that would make the next run of this schema more precise,
cheaper or more complete; cite only the fact ids given; propose nothing the facts do not support; return an empty
list when nothing is worth changing. The prompt is the fact lines plus the run's schema fields (`field_id`, `name`,
`description`, `extraction_instructions`, `seed_keywords`), the names of the `ProfileSettings` keys with their
current values, and the run's company keys with names. Schema fields are sent with `description` cut to 200
characters, `extraction_instructions` cut to 300 and at most 10 `seed_keywords`; at most 200 fields and 200 companies
are listed (schema and company order). The whole user prompt is then at most 160,000 characters.

If the call raises (no model configured, no stand-in, timeout, invalid output) the review ends `failed` with error
`The model could not answer: <exception class name>`, and nothing else is stored.

#### Checks (code, after the call)

The first 8 drafts are checked in order; a draft that fails any check is dropped and counted in `dropped`. Checking
stops once 5 drafts have passed: later drafts are neither checked nor counted. Checks:

1. `evidence` has 1 to 5 ids, each the id of a fact that went into the prompt. Duplicates are removed first.
2. Its target is not yet taken by a draft that passed (decision 2).
3. Kind-specific:
   - **settings**: `settings` is a non-empty dict whose keys are fields of `ProfileSettings` other than `run_review`;
     the base (below) with these keys applied validates as `ProfileSettings` (including the extractor/verifier rule)
     and differs from the base.
   - **fields**: the run's `schema_id` exists in the `SchemaRegistry`; at least one of `add_fields` / `remove_fields`
     is non-empty; every removed id is a field of the latest schema version; at least one field remains; every added
     body validates as `FieldDefinition` (server-assigned `field_id`, `version` 1, `status` draft) and its `name`
     differs, case-insensitively, from every field name of the latest version and from the other added names.
   - **definition**: the run's `schema_id` exists in the registry; `field_id` is a field of the latest schema version;
     `definition` is non-empty, has only the keys `description`, `extraction_instructions`, `seed_keywords`, and
     changes at least one of them.
   - **documents**: `company_key` is a company of the run; the run is the current `run_id` of an Argus flow
     (`FlowStore.list()`; an older run of a flow that has run again belongs to no flow and gets no documents
     suggestion).
4. The first 5 drafts that pass are stored, numbered `s1` … `s5` in that order.

#### Actions (built by code)

Each stored suggestion has `action = {"label": str, "method": "POST" | "LINK", "path": str, "body": object | null}`.
The page sends exactly this request when the button is pressed (`LINK`: it navigates to `path`).

| Kind | label | method, path | body |
|------|-------|--------------|------|
| settings | `Create profile <name>` | `POST /api/argus/profiles` | `{"name": <name>, "settings": <base with the keys applied>}` |
| fields | `Save schema version <v+1>` | `POST /api/extraction/schemas?base_version=<v>` | the latest version `<v>` with the removed fields taken out and the added fields appended |
| definition | `Save schema version <v+1>` | `POST /api/extraction/schemas?base_version=<v>` | the latest version `<v>` with that field's keys replaced, its `version` raised by 1 and its `status` `draft` |
| documents, flow source `filings` or `filings_web` | `Search documents for <company name>` | `POST /api/argus/flows/<flow_id>/documents/find` | `{"company_id": <company_key>}` |
| documents, any other flow source | `Open documents of this extraction` | `LINK #/argus/<flow_id>/2` | null |

- **Base settings**: the profile named by `params.settings_profile` without a trailing ` (changed)`, read from the
  `ProfileStore` with the run's recorded settings applied on top (the run's actual settings); when the run has no
  `settings_profile` or that profile no longer exists, `standard_settings()` with the recorded settings on top.
- **Profile name**: `<base name> · review <YYYY-MM-DD>` (the date the review started, Europe/Berlin; base name `Standard` when the
  profile is unknown), cut so the whole name has at most 60 characters; when a profile with that name exists, ` 2`,
  ` 3`, … is appended (still at most 60 characters). The profile is created only by the click; it is never made the
  default.
- `<v>` is the registry's latest version of the run's `schema_id` at review time. If the schema changed since, the
  registry answers 409 and the card shows that message.

#### API

New router `backend/arp/api/routers/run_review.py`:

- `POST /api/runs/{run_id}/review-suggestions` (role `analyst`): 404 `Run not found` for an unknown run; 409 `Only a
  finished extraction run can be reviewed.` unless the run is an `extraction` run with status `completed` or
  `partially_completed`. Otherwise 202 with the stored review: when a review is `running` (and not stale) it is
  returned unchanged and no second task starts; else a new review with status `running`, `started_at` now and no
  suggestions replaces the stored one and the task starts.
- `GET /api/runs/{run_id}/review-suggestions` (any signed-in role): 404 for an unknown run; else 200 with:

```json
{
  "run_id": "…", "status": "none | running | done | failed",
  "started_at": "ISO | null", "finished_at": "ISO | null", "error": "string | null",
  "suggestions": [{
    "id": "s1", "kind": "settings", "title": "…", "why": "…", "expected_effect": "…",
    "evidence": [{"id": "stage:check:cost", "text": "…", "href": null}],
    "action": {"label": "…", "method": "POST", "path": "…", "body": {}},
    "state": "open | applied | dismissed", "state_by": "string | null", "state_at": "ISO | null"
  }],
  "dropped": 0,
  "looked_at": [{"label": "Values", "count": 0}],
  "cost_by_stage": [{"stage": "read", "label": "Reading", "cost_usd": 0.0, "calls": 0, "seconds": 0}]
}
```

  `looked_at` has exactly six rows, in this order, from the facts that went into the prompt (zeros before a review):
  `Values` (v of `run:values`), `Review decisions` (all decisions of the run), `Notes from reviewers` (note facts
  sent), `Model calls` (calls of the newest attempt), `Failed company stages` (company-failed facts sent), `Earlier
  runs with the same schema` (distinct earlier run ids sent). `cost_by_stage` is computed on every GET from
  `model_calls` of the newest attempt: always five rows in the order `read, find, extract, check, combine`, labels as
  in Facts, `seconds` rounded to whole numbers. A run with no review yet answers `status` `none`.
- `PATCH /api/runs/{run_id}/review-suggestions/{suggestion_id}` (role `analyst`), body `{"state": "applied" |
  "dismissed"}`: 404 when the run, its review or the suggestion is unknown; 409 `This suggestion was already
  <state>.` unless its state is `open`; else 200 with the suggestion, `state_by` the principal's name, `state_at` now.
  It records what the person did; it applies nothing itself.

**Stored document** (namespace `run_review_suggestions`, key = run id): the GET body without `looked_at` and
`cost_by_stage`, plus `looked_at_counts` (the six counts in `looked_at` order). A missing document reads as status
`none`.

Regenerate `openapi.json` and `frontend/src/api/schema.gen.ts`; add the three routes to `frontend/src/api/contract.ts`
where they have response models.

#### Agent register

`PLATFORM_AGENTS` gets an eighth entry (sorted position between `research_desk` and `turn_router` in `GET
/api/agents`):
`_agent("run_review", "Run review", "Reads a finished run's trace and suggests up to five changes for the next run;
a person applies each.", ("POST /api/runs/{run_id}/review-suggestions",), ("RunReviewDrafts",), (), "accept")`.
`tests/test_agent_register.py` gains `RunReviewDrafts` → `arp.run_review.agent` in `HOME` and `run_review` →
`arp/run_review/agent.py` in `CODE`; its count check becomes 8. Supersedes `agent-register` AC-1 (7 ids) and AC-15
(7 entries), and extends AC-3's table by this row; the test-writer updates those holdout rows in the same change.

#### State rule

New state model `backend/tests/state_models/test_run_review_suggestions.py` (rule ids RS1..RS4) over POST review,
review task finishes, PATCH applied, PATCH dismissed and "15 minutes pass", with the model stand-in.

### Slice 2: the Run review page

Route `#/argus/run-review/<run_id>` (add `run-review` to `ARGUS_SCREENS` in `lib/sidebar.ts`; the sidebar marks
Argus), page `frontend/src/pages/ArgusRunSuggestions.tsx`, exported lazily from `features/argus/index.ts`, styles in
`frontend/src/styles/argusRunSuggestions.css` using theme tokens only. `currentHref` keeps marking the Argus entry
for this route (it is an Argus screen, not a flow page).

- **Entry**: the Monitor head (`#/argus/monitor/<run_id>`) shows a link `Run review` next to `Open inspector` when the
  run's status is `completed` or `partially_completed`.
- **Head**: `ScreenHead` with screen `Run review` and crumbs `<run_id> · <run label>` as on the Monitor; a link
  `Back to monitor`.
- **Start**: with status `none`, the text `Suggestions for the next run, from this run's values, decisions and
  trace.` and a button `Suggest changes` (analyst or approver; a viewer sees the text without the button). With status
  `done` or `failed`, the button reads `Review again` and sits in the head.
- **Running**: a line `Reading the run…` with a blue dot before it, both in the agent colour (`--arp-run`), while
  status is `running`; the page polls GET every 2 s until the status changes.
- **Failed**: the error text in a `role="alert"` line, and `Review again`.
- **Done with no suggestions**: `No changes to suggest for this run.`; when `dropped > 0` also
  `<n> suggestions did not pass the checks.`
- **Suggestion cards**, one per suggestion in id order. A card shows: a kind label (`Fields`, `Settings`,
  `Definition`, `Documents`), the title as its heading, `why`, a list headed `Evidence` (each fact's text, a link when
  it has `href`), `Expected effect: <expected_effect>`, and the buttons. An `open` card has a 2 px amber left rule
  (person acts) and two buttons: the action's `label` (primary, amber `--warn`) and `Dismiss` (secondary). Pressing the action sends
  the action's request; on 2xx the page sends PATCH `applied` and the card shows `Applied by <state_by>`; on an error
  the card shows the endpoint's `detail` in a `role="alert"` line and stays open. A `LINK` action sends PATCH `applied`,
  then navigates (also when the PATCH fails). `Dismiss` sends PATCH `dismissed` and the card shows `Dismissed by <state_by>`. Applied and
  dismissed cards lose the amber rule and the buttons. An applied `settings` card shows a link `Open Settings`
  (`#/argus/settings`). A viewer sees cards without buttons.
- Both sections below show in every status (counts and costs as GET returns them; counts 0 before a review).
- **What I looked at**: a section with that heading listing the six `looked_at` rows as `<label>  <count>`.
- **Cost by stage**: a section `Cost by stage` with one horizontal bar split into the five stages, each segment's
  width proportional to its `cost_usd`, segments in neutral ink tints (no amber, no blue), and below it one row per
  stage `<label>  $<cost>  <calls> calls  <seconds> s`, then `Total $<sum>`. When the sum is 0: `No model cost
  recorded for this run.` instead of the bar.
- Widths: 1440 px two columns (cards left, the two sections right, 320 px); 390 px one column, no horizontal scroll.

## Non-goals

- Applying anything without a click; changing an existing profile; making a profile the default; releasing a schema
  version; re-running a company (the person does that from the Monitor or the flow).
- Golden-set history and `POST /api/argus/profiles/{id}/test` (plan PR 13), the walkthrough roll-up (PR 11) and the
  new profile keys (PR 12): separate specs. Settings suggestions use whatever `ProfileSettings` keys exist when built.
- Changing `arp/argus/run_review.py`, its routes or `pages/ArgusRunReview.tsx`.
- Running the review automatically after a run; a scheduler; reviewing non-extraction runs.

## Acceptance

Fixtures for holdout rows, seeded by the test through the database and the run folder (the demo pack has no such
run): Postgres test database at head; the app started with `ARP_STANDINS_DIR` set and
`ARP_SECOND_REVIEW_SAMPLE_RATE=0`; the stand-in file `model/RunReviewDrafts.json` is written per test as
`{"output": {"suggestions": [<drafts>]}}` (drafts below are shown bare). Each test saves its own schema `S` with a
fresh `schema_id`, at version 1, fields `Scope 1` (`f1`) and `Scope 2` (`f2`), neither `high_risk`. A finished
extraction run `R` (status `completed`) of schema `S` is the current `run_id` of Argus flow `F` (source `filings`),
companies `Alpha` (`a`) and `Beta` (`b`) in that order; results: `f1` has a value for both companies, `f2` is null for
both; the review queue holds only the two `f1` value items; two review decisions, written with `step` `first` and
`second_required` false: `reject` on `a`/`f1` with comment `wrong year`, then `approve` on `b`/`f1` without comment
(so no item is open). Trace, attempt 1: `read` done for `a` only; `extract` failed for `b` with error `timeout`; model
calls: `extract` 0.10 USD/2 s and 0.20 USD/2 s, `check` 0.10 USD/1 s with `error` set. Params: `settings_profile`
`Standard`, `cost_limit_usd` 25, `run_review` true, `settings` = `run_params(standard_settings(), "Standard")["settings"]`.
`D` = today's date in Europe/Berlin when the test runs (a test started within one minute of Berlin midnight is
retried). "Wait for done" means polling GET until `status` is not `running` (at most 30 s).

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | run `R`, no review yet | `GET /api/runs/R/review-suggestions` | 200; `status` `none`; `suggestions` `[]`; `looked_at` labels in order `Values, Review decisions, Notes from reviewers, Model calls, Failed company stages, Earlier runs with the same schema`, all counts 0 | holdout |
| AC-2 | 1 | run `R` | `GET /api/runs/R/review-suggestions` | `cost_by_stage` stages in order `read, find, extract, check, combine`, labels `Reading, Finding, Extracting, Checking, Combining`; `extract` row `cost_usd` 0.30, `calls` 2, `seconds` 4; `check` row 0.10, 1, 1; the other three 0, 0, 0 | holdout |
| AC-3 | 1 | an unknown run id `X` | `GET` and `POST /api/runs/X/review-suggestions` | both 404 with detail `Run not found` | holdout |
| AC-4 | 1 | a run with status `running` | `POST …/review-suggestions` as analyst | 409, detail `Only a finished extraction run can be reviewed.` | holdout |
| AC-5 | 1 | run `R`, a viewer principal | `POST /api/runs/R/review-suggestions` | 403; stored review unchanged | holdout |
| AC-6 | 1 | run `R`, stand-in returns one settings draft `{"kind":"settings","title":"Look at fewer passages","why":"w","evidence":["stage:check:cost"],"expected_effect":"e","settings":{"passages_per_field":4}}` | `POST` as analyst, wait for done | POST answered 202 with `status` `running`; then `status` `done`, one suggestion `id` `s1`, `kind` `settings`, `state` `open`, `action.method` `POST`, `action.path` `/api/argus/profiles`, `action.body.settings.passages_per_field` 4 and every other key of `action.body.settings` equal to `standard_settings()` | holdout |
| AC-7 | 1 | as AC-6, no profile whose name starts with `Standard · review <D>` exists (the test deletes any first) | wait for done | `action.body.name` `Standard · review <D>`, `action.label` `Create profile Standard · review <D>` | holdout |
| AC-8 | 1 | as AC-6, the test deletes every profile whose name starts with `Standard · review <D>`, then creates exactly `Standard · review <D>` before the POST | wait for done | `action.body.name` `Standard · review <D> 2` | holdout |
| AC-9 | 1 | as AC-6 | wait for done | `GET /api/argus/profiles` lists the same profiles as before the review (nothing created) | holdout |
| AC-10 | 1 | as AC-6 | wait for done | `evidence` is `[{"id":"stage:check:cost","text":"Checking: $0.10 in 1 calls, 1 s, 1 failed calls, 0 fallbacks","href":null}]` | holdout |
| AC-11 | 1 | stand-in: the AC-6 draft with `evidence` `["field:f2:not_reported"]` | wait for done | its evidence text is `Scope 2: not reported for 2 of 2 companies` | holdout |
| AC-12 | 1 | stand-in: the AC-6 draft with `evidence` `["note:1"]` | wait for done | evidence text `Alpha · Scope 1, reject: "wrong year"`; `href` `#/argus/review/R/<item_key of a/f1>` | holdout |
| AC-13 | 1 | stand-in: the AC-6 draft with `evidence` `["company:b:failed","company:b:no_document"]` | wait for done | evidence texts `Beta: extract failed: timeout` and `Beta: no document was read`, both `href` `#/argus/inspector/R/b` | holdout |
| AC-14 | 1 | stand-in drafts: (1) the AC-6 draft with evidence `["nope"]`; (2) the AC-6 draft with evidence `[]`; (3) the AC-6 draft unchanged | wait for done | one suggestion `s1` (the settings draft); `dropped` 2 | holdout |
| AC-15 | 1 | stand-in drafts: two valid settings drafts | wait for done | one suggestion (the first); `dropped` 1 | holdout |
| AC-16 | 1 | stand-in settings draft `{"run_review": false}` | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-17 | 1 | stand-in settings draft `{"passages_per_field": 999}` | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-18 | 1 | stand-in settings draft whose values equal the base settings | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-19 | 1 | stand-in returns 7 valid drafts in this order: settings, fields, definition `f1`, a second fields, definition `f2`, documents `a`, documents `b` | wait for done | 5 suggestions `s1..s5` = settings, fields, definition f1, definition f2, documents a; `dropped` 1 (the second fields draft); documents `b` is neither stored nor counted | holdout |
| AC-20 | 1 | stand-in definition draft `field_id` `f1`, `definition` `{"extraction_instructions":"Use the reporting year only."}` | wait for done | `action.path` `/api/extraction/schemas?base_version=1`; `action.label` `Save schema version 2`; in `action.body.fields` the `f1` entry has that `extraction_instructions`, `version` 2, `status` `draft`; `f2` equals version 1's `f2` | holdout |
| AC-21 | 1 | as AC-20, review done | `POST` the action's request as analyst | 200; the registry's latest version of `S` is 2 and its `f1` has the new instructions; version 1 unchanged | holdout |
| AC-22 | 1 | stand-in definition draft for an unknown `field_id` `zz` | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-23 | 1 | stand-in fields draft `remove_fields` `["f2"]`, `add_fields` `[{"name":"Scope 3","description":"d","data_type":"number","unit":"tCO2e","extraction_instructions":"i","seed_keywords":["scope 3"]}]` | wait for done | `action.body.fields` names are `Scope 1, Scope 3` in that order; the new field has a `field_id` other than `f1`/`f2`, `version` 1, `status` `draft` | holdout |
| AC-24 | 1 | stand-in fields draft `remove_fields` `["f1","f2"]` | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-25 | 1 | stand-in fields draft adding a field named `scope 1` | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-26 | 1 | stand-in documents draft `company_key` `b` | wait for done | `action` `{"label":"Search documents for Beta","method":"POST","path":"/api/argus/flows/F/documents/find","body":{"company_id":"b"}}` | holdout |
| AC-27 | 1 | flow `F` with source `upload`, stand-in documents draft for `b` | wait for done | `action` `{"label":"Open documents of this extraction","method":"LINK","path":"#/argus/F/2","body":null}` | holdout |
| AC-28 | 1 | a finished extraction run that belongs to no flow, stand-in documents draft | wait for done | `suggestions` `[]`; `dropped` 1 | holdout |
| AC-29a | 1 | stand-in: the AC-6 draft with `evidence` `["run:values","run:cost_limit"]` | wait for done | evidence texts `4 values in 2 companies; 2 not reported, 0 waiting for review` and `Cost $0.40 of a $25.00 limit` | holdout |
| AC-29 | 1 | stand-in file `model/RunReviewDrafts.json` holds `{"error":"boom"}` | `POST`, wait for done | `status` `failed`; `error` `The model could not answer: RuntimeError`; `suggestions` `[]` | holdout |
| AC-30 | 1 | stand-in with a 3 s delay | two `POST`s 0.5 s apart, then wait for done | both answered 202; the stand-in log `calls.jsonl` has exactly one `RunReviewDrafts` call | holdout |
| AC-31 | 1 | a stored review document (shape as in "Stored document") with `status` `running` and `started_at` 16 minutes ago | `GET` | `status` `failed`, `error` `The review was interrupted.` | holdout |
| AC-31b | 1 | the AC-31 state, stand-in with one valid draft | `POST` as analyst | 202, `status` `running`, `started_at` within the last minute; wait for done gives `status` `done` | holdout |
| AC-32 | 1 | AC-6 done | `PATCH …/review-suggestions/s1` `{"state":"applied"}` as analyst `Ana` | 200; `state` `applied`, `state_by` `Ana`, `state_at` set; a later GET shows the same | holdout |
| AC-33 | 1 | AC-32 done | `PATCH …/s1` `{"state":"dismissed"}` | 409, detail `This suggestion was already applied.` | holdout |
| AC-34 | 1 | AC-6 done | `PATCH …/s9` `{"state":"dismissed"}` | 404 | holdout |
| AC-35 | 1 | AC-6 done, a viewer | `PATCH …/s1` `{"state":"dismissed"}` | 403; `state` stays `open` | holdout |
| AC-36 | 1 | AC-32 done | `POST` again, stand-in unchanged, wait for done | `s1` `state` `open` again (a new review replaces the old one) | holdout |
| AC-37 | 1 | AC-6 done | the stand-in log's `RunReviewDrafts` prompt | contains the fact ids `run:values`, `run:settings`, `run:cost_limit`, `field:f2:not_reported`, `field:f1:decisions`, `note:1`, `company:b:failed`, `company:b:no_document`, `stage:extract:cost`, `stage:check:cost` and no other fact id | holdout |
| AC-38 | 1 | run `R` plus earlier finished runs `E1`..`E4` of schema `S` created before `R` (`E4` newest), each with `f2` null for its one company | `POST`, wait for done | `looked_at` `Earlier runs with the same schema` 3; the prompt has `earlier:E4:f2`, `earlier:E3:f2`, `earlier:E2:f2` and no `earlier:E1:…` | holdout |
| AC-39 | 1 | AC-6 done | `GET …` | `looked_at` counts in order: 4, 2, 1, 3, 1, 0 | holdout |
| AC-39b | 1 | the fixture run | `GET …` | `cost_by_stage` `extract` `cost_usd` is exactly `0.3` (summed as Decimal, not `0.30000000000000004`) | holdout |
| AC-40 | 1 | a run with 500 fields and 50 companies (facts over 60,000 characters) | `POST`, wait for done | the prompt's fact-lines block is at most 60,000 characters; the whole user prompt at most 160,000; a stand-in draft citing a fact left out is dropped | unit |
| AC-41 | 1 | the app started | `GET /api/agents` | 8 items, ids in order `ask_arp, explore, plan_drafter, present, quant_loop, research_desk, run_review, turn_router`; `run_review` has `name` `Run review`, `routes` `["POST /api/runs/{run_id}/review-suggestions"]`, `output_models` `["RunReviewDrafts"]`, `capabilities` `[]`, `human_gate` `accept` | holdout |
| AC-42 | 1 | none | `python3 .github/scripts/arch_guard.py --strict` on the slice-1 head | exit 0 | unit |
| AC-43 | 1 | RS1: any sequence of review, apply, dismiss | after every step | a suggestion that is `applied` or `dismissed` changes state only when a new review replaces all suggestions | unit |
| AC-44 | 1 | RS2: any sequence | after every step | the stored review has at most 5 suggestions and their ids are `s1..sN` with no gap | unit |
| AC-44b | 1 | RS3: any sequence of POSTs while a review is `running` and not stale | after every step | at most one review task per run has been started since the review went `running` | unit |
| AC-44c | 1 | RS4: any sequence including "15 minutes pass" | after every step | a `running` review older than 15 minutes reads `failed`, and the next POST replaces it with a new `running` review | unit |
| AC-44d | 1 | none | `.github/scripts/arch_guard.py` | `LEGACY_DOMAINS["run_review"]` is `"argus"` | unit |
| AC-45 | 2 | the fixture run `R` seeded, stand-in returning the AC-6 draft with evidence `["run:values"]`, signed in as analyst `<name>`, no profile whose name starts with `Standard · review <D>` (the test deletes any first) | open `#/argus/monitor/R`, open `More`, click `Run review`, click `Suggest changes`, wait for the card, click `Create profile Standard · review <D>`, reload the page | after the reload the card shows `Applied by <name>` and no buttons | holdout |
| AC-45b | 2 | AC-45 done | `GET /api/argus/profiles` | contains a profile `Standard · review <D>` with `passages_per_field` 4 | holdout |
| AC-46 | 2 | as AC-45 (same Given) up to the card | click `Dismiss`, reload | the card shows `Dismissed by <name>`, no buttons; `GET /api/argus/profiles` has no `Standard · review <D>` | holdout |
| AC-46b | 2 | flow `F` with source `upload`, stand-in documents draft for `b`, review done | on the page click `Open documents of this extraction` | the URL hash is `#/argus/F/2`; `GET …/review-suggestions` shows `s1` `state` `applied` | holdout |
| AC-46c | 2 | a review `failed` with error `The model could not answer: RuntimeError`, then a stand-in with the AC-6 draft and `delay_seconds` 3 | open the page, click `Review again` | before the click a `role="alert"` line with that error and the button `Review again`; after the click `Reading the run…` shows and `GET` answers `status` `running` or `done` | holdout |
| AC-46d | 2 | none | `currentHref("#/argus/run-review/R", <the sidebar hrefs>)` (`lib/sidebar.ts`) | returns `#/argus` | unit |
| AC-47 | 2 | a run with status `running` | open `#/argus/monitor/<run>` | no `Run review` link in the head | holdout |
| AC-48 | 2 | the AC-20 review done, then version 2 of `S` saved with different content | click `Save schema version 2` | a `role="alert"` line `<S name> now has version 2. Reload before saving.`; the card stays open with its buttons | holdout |
| AC-48b | 2 | AC-6 done | open `#/argus/run-review/R` | a section headed `What I looked at` shows six rows in order: `Values 4`, `Review decisions 2`, `Notes from reviewers 1`, `Model calls 3`, `Failed company stages 1`, `Earlier runs with the same schema 0` | holdout |
| AC-49 | 2 | a review `done` with no suggestions and `dropped` 2 | open the page | text `No changes to suggest for this run.` and `2 suggestions did not pass the checks.` | holdout |
| AC-50 | 2 | a viewer, a review with one open suggestion | open the page | the card shows without buttons; no `Suggest changes` / `Review again` button | holdout |
| AC-51 | 2 | a review `running` | open the page | `Reading the run…` shown in `--arp-run` blue; the page shows the cards within 4 s after the status turns `done` | evaluator |
| AC-52 | 2 | a run whose stage costs are all 0, no review yet (status `none`) | open the page | `No model cost recorded for this run.` and no bar | holdout |
| AC-53 | 2 | the AC-2 run | open the page | `Cost by stage` rows `Extracting  $0.30  2 calls  4 s` and `Checking  $0.10  1 calls  1 s`; `Total $0.40`; the Extracting segment is 3 times as wide as the Checking segment (±2 px) | holdout |
| AC-54 | 2 | Marine and Schneeweiß, 1440 and 390 px, a review with 3 open cards | look at the page | open cards carry the amber rule and amber primary buttons; no amber elsewhere; stage segments neutral; at 390 px no horizontal scroll; text contrast at least 4.5:1 | evaluator |
| AC-55 | 2 | an applied settings card | look at it | shows `Open Settings` linking to `#/argus/settings` | holdout |

Must not change:

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-56 | 1 | a finished flow run | `POST /api/argus/runs/{run_id}/review`, then `GET` the same | same status codes and response keys as on `main` before this spec (`run_id, status, values, clean, look_at, not_reported, settled, summary, template, look_at_items, clean_items, started_at, error`) | holdout |
| AC-57 | 1 | any review done | `GET /api/argus/profiles`, `GET /api/extraction/schemas/S` | unchanged by the review itself (only a click changes them) | holdout |
| AC-58 | 2 | the Monitor of a run | open it | `Open inspector` and `Stop run` (while running) unchanged | holdout |

Supersedes: `agent-register` AC-1 (now 8 ids, AC-41), AC-15 (now 8 entries) and extends AC-3 by the `run_review` row.
