# Evidence chain pilot: from an Argus answer to the published value by fixed ids

Spec: `evidence-chain-pilot` · Date: 2026-12-28 · Status: approved by the owner on 2026-12-28 · Risk: slice 1 `risk:high` (new table and column), slice 2 `risk:normal`

The owner chose this pilot on 2026-12-28 ("Nachweiskette in einem Bereich"). Prototype of the panel: https://claude.ai/artifact/3SeWMziDaVjdJ2xJq1WQmX

## Goal

A user who opens the source of a value on a company page sees every step that made it: the passage, the model calls, the review decision and the release. The steps are joined by stored ids, not found again by matching names.

Today two links are missing. A value does not say which model calls made it: the audit package looks for calls of the same run, company and field, so it also lists calls whose reading was thrown away, and it misses the calls of a value taken over from an earlier run. A published value does not say which stored value it came from.

## Decisions

1. **The area is Argus extraction runs** (`run_type` `extraction`), read on the company page. Other sources (financials, themes, votes, provider files, analyst entries, green bond figures) keep their trail as it is.
2. **The call id is handed on, not looked up.** The recorder returns the id when it stores a call; the id travels with the answer's usage into the value's `provenance` and from there into the database with the value.
3. **What is listed.** Every call that returned an answer in the reading that stands: evidence gate, extractor, verifier, adjudicator and page check, also when the adjudicator overruled the extractor. Not listed: calls that failed, and calls of a reading that was replaced (a group reading that left the field out, a second reading that was not kept). When one reading gives values for several periods, its calls are listed for every period; a page check is listed only for the value it checked.
4. **The link outlives the prompt.** Model calls are deleted after `trace_retention_days` (365). The link row keeps the role, the model, the prompt version and the time, so the step stays visible when the prompt is gone.
5. **Old values are not repaired.** Values stored before this change get no links by guessing. The panel says so.
6. **A trace that cannot be written never fails a run.** This is so today and stays: the value is stored without that link.

## Slice 1: store the ids (`risk:high`, AC-1 to AC-22)

- `LLMUsage.call_ids: list[int] = []`. `TraceRecorder.record_call` returns the new row's id and `RecordingClient.complete_structured` returns a copy of the usage that holds it. Every place that merges usages joins their lists (`vision_check._merge_usage`, `combine_usage`).
- `ProvenanceInfo.call_ids: list[int] = []`, ascending, each once, by decision 3. `summary` calls belong to a document, not to a value, and are left out. A value whose draft came from a group call lists that call; a field the group answer left out lists only its own calls. Every value of an object type lists all calls of that type's reading that stands. A value restored from a checkpoint or taken over (`reused_from_run`) keeps the ids it had.
- The calls of the transition plan and segment readings (`extract_plan`, `extract_segments`) are not recorded today, because they run outside a field scope. They get a scope over the fields they read, so they are recorded and listed like the others.
- New table `observation_calls`: `observation_id` (foreign key to `field_observations`), `call_id` (bigint, no foreign key, see decision 4), `role`, `model`, `prompt_version`, `called_at`; primary key (`observation_id`, `call_id`), index on `call_id`. It is written in the same transaction as the observation. For an id that is no longer in `model_calls` the four values are copied from an existing `observation_calls` row with that `call_id`; without one the id is left out.
- New nullable column `published_facts.observation_id`, foreign key to `field_observations`, with an index. `publish_run` sets it on each row it inserts: the run's newest observation of the company, field, period and basis as they stood in the run's result, before a reviewer's correction. If the run has none, the observation of the current company fact, only when that fact has the published value. Otherwise null. A version restored by a withdrawal copies it from the version it restores. The answers of `/api/publish/*` do not change.
- One Alembic revision, the next free number after `main`'s head, idempotent, no stored data changed.
- `arp/db/audit_package.py`: an observation with rows in `observation_calls` lists exactly these calls in `model_call_ids`; one without them lists the calls it lists today. Each observation entry gets `calls_linked_by`: `id` or `match`. `model_calls` also holds linked calls of other runs; they do not count towards the limit of 5,000 calls. A linked call that was deleted stays in `model_call_ids`, is missing in `model_calls`, and `index.html` writes "Call <id>: prompt and answer were deleted after the retention period". `model_diversity` is read from the linked rows when there are any. `package_version` goes up by one.

## Slice 2: show the chain (`risk:normal`, AC-23 to AC-39)

- `GET /api/facts/{fact_id}/trail`: each version gets
  - `calls`: `call_id`, `role`, `model`, `prompt_version`, `called_at`, `available` (false once the call was deleted), ordered by `call_id`;
  - `calls_state`: `linked`; `not_recorded` (an observation of an extraction run, not from a tagged file, without linked calls); `same_as_newer` (a later version of this fact has the same observation and shows the calls; `calls` is empty here); `none` for every other value;
  - `published`: `fact_id`, `version`, `release_id`, `valid_from`, `restored`, `withdrawn_at`, ordered by `version`. A published row stands under the newest version that has its `observation_id`, its value and its `period_end`; a row that fits no version of the fact is left out.
- `FactTrailPanel`, in this order for each version: citations, Model steps, decisions, Published.
  - **Model steps** (`linked` only), one line per call: role, model and time, for example "Extractor · <model> · 14 Dec 2026, 10:42", the time written by the shared `when()`. The words for the roles are Evidence gate, Extractor, Verifier, Adjudicator, Page check. A click opens the call's prompt and answer below the line, with the content of the Step tab of an Argus run (`StepDetail`, moved to a shared component); a second click closes it. A deleted call's line is no button and has "Prompt and answer were deleted after the retention period" below it.
  - `not_recorded`: the heading Model steps and "No model steps recorded for this value". `none` and `same_as_newer`: no heading.
  - **Published**, one line per published version: "Version 2 · 15 Dec 2026" with the date of `valid_from`, followed by ", restored" for a restored version and ", withdrawn 16 Dec 2026" for a withdrawn one. Nothing published: no heading.
- `openapi.json` and the generated types are regenerated.

## Not included

Backfill of old values, the green bond figures (`impact_figures` has neither run nor step; the next area if the pilot proves useful), a graph view of the chain, a new screen, changes to retention.

## After the merge

The building thread reads three numbers once from the first extraction run on `main`, with SQL that it posts in the pull request of slice 2, and reports them to the owner: the share of values with at least one linked call, the share of published values with an observation, and for how many values the matching of today would list other calls than the linked ones. No screen and no script is built for this.

## Acceptance

Setting for every row unless it says otherwise: Postgres, `trace_retention_days` 365, `extraction_group_size` 0, a scripted model client. "Linked calls" are rows in `observation_calls`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | An extraction run, one company, one field that is not high risk; extractor and verifier answer once each | the run ends | the observation has 2 linked calls, roles `extractor` and `verifier`, with `call_id`, `model` and `prompt_version` equal to the two `model_calls` rows | holdout |
| AC-2 | `extraction_group_size` 2, two fields that are not high risk, without XBRL tags and excluded keywords; the group call raises and each field is then read alone | the run ends | the failed call has a row in `model_calls` with an `error`, and no linked call has its `call_id` | holdout |
| AC-3 | The setting of AC-2; the group call answers both fields | the run ends | both observations link the same `call_id` with role `extractor` | holdout |
| AC-4 | The setting of AC-2; the group answer leaves the second field out, which is then read alone | the run ends | the second field's observation does not link the group call and links its own extractor call | holdout |
| AC-5 | A field with a rule that causes a second reading, and that reading is not kept | the run ends | the calls of the second reading are in `model_calls` and in no linked call | unit |
| AC-6 | An object type read in two calls whose objects both stand | the run ends | every value of these objects links both `call_id`s | unit |
| AC-7 | A company with a transition plan field and a segment field | the run ends | the observations of both fields have at least one linked call with role `extractor` | unit |
| AC-8 | A run stopped after field A was checkpointed in attempt 1 | it is resumed and ends in attempt 2 | all linked calls of field A's observation have `attempt_no` 1 in `model_calls` | holdout |
| AC-9 | A value of a first run that still waits for review; a second run with the same documents and settings takes it over (`reused_from_run` is the first run) | the second run ends | its observation links the same `call_id`s as the first run's observation | holdout |
| AC-10 | As AC-9, but the first run's calls were deleted from `model_calls` before the second run | the second run ends | its observation links the same `call_id`s with the same `role`, `model`, `prompt_version` and `called_at` | unit |
| AC-11 | A recorder that raises on every call | the run ends | the run's status is `completed`, its observation is stored and has no linked call | unit |
| AC-12 | Two linked calls whose `created_at` is 366 days ago | the nightly deletion of model calls runs | both are gone from `model_calls` and the 2 rows in `observation_calls` are unchanged | unit |
| AC-13 | A finished run with one approved value | the run is published | `published_facts.observation_id` is the id of the run's observation | holdout |
| AC-14 | A value decided with `correct`, a changed `period_end` and a grounded `correction_citation` | the run is published | `published_facts.period_end` is the corrected one and `observation_id` is the id of the run's observation | holdout |
| AC-15 | An accepted fact, and a second run that finds the same value and therefore stores no observation; the field is audited, so the second run's value has route `auto_accept`; nothing published before | the second run is published | `observation_id` is that of the current company fact | holdout |
| AC-16 | As AC-15, but the current company fact was changed to another value before publishing | the second run is published | `observation_id` is null | unit |
| AC-17 | Versions 1 and 2 published, each with an `observation_id` | the release of version 2 is withdrawn, which restores version 1 as a new row | the new row has the `observation_id` of version 1 | holdout |
| AC-18 | A database at the revision before, with published facts and observations | `arp db upgrade` runs twice | exit code 0 both times, the row counts of `published_facts` and `field_observations` are unchanged, every `published_facts.observation_id` is null | unit |
| AC-19 | Three observations: one with 2 linked calls beside a third call of the same run, company and field; one without linked calls beside 3 such calls; one with 2 linked calls of an earlier run, of which one was deleted | their audit packages are downloaded | `model_call_ids` has the 2 linked ids, `id`; the 3 matching ids, `match`; the 2 linked ids, `id`, while `model_calls` has only the one that exists (`calls_linked_by` in quotes) | holdout |
| AC-20 | The scripted run of AC-1 on `main` before this change and on this change | both end | value, route, number of model calls and `cost_usd` of the run are equal | unit |
| AC-21 | The answer of `GET /api/publish/facts` on `main` before this change | the same request on this change | its fields are the same | holdout |
| AC-22 | One reading that gives a field's values for 2 periods, with a page check for the first period's value | the run ends | the page check is a linked call of the first value only; the extractor call is linked to both | unit |
| AC-23 | A fact with 2 linked calls, one of them deleted | `GET /api/facts/{id}/trail` | `calls_state` is `linked`, `calls` has 2 entries ordered by `call_id`, `available` is false for the deleted one and true for the other | holdout |
| AC-24 | A fact with a pending version and an approved version of the same observation, published once | `GET /api/facts/{id}/trail` | the approved version has 1 entry in `published`; the pending one has `calls_state` `same_as_newer`, empty `calls` and empty `published` | holdout |
| AC-25 | A value approved at 100 and published, then its decision reopened and the value edited to 110, not published again | `GET /api/facts/{id}/trail` | the version with 110 has an empty `published`; the version with 100 has 1 entry, `version` 1 | holdout |
| AC-26 | The state after AC-17 | `GET /api/facts/{id}/trail` of the fact whose observation is version 1's | `published` has versions 1 and 3; `restored` is false and true | holdout |
| AC-27 | A published value whose release was withdrawn | `GET /api/facts/{id}/trail` | its entry in `published` has a `withdrawn_at` that is not null | holdout |
| AC-28 | A fact from a provider file, and a theme value | `GET /api/facts/{id}/trail` | `calls_state` is `none`, `calls` and `published` are empty, every field the answer has today is unchanged | holdout |
| AC-29 | A stored value of an extraction run from before this change | `GET /api/facts/{id}/trail` | `calls_state` is `not_recorded` and `calls` is empty | holdout |
| AC-30 | The company page with the fact of AC-23, signed in as `analyst` | the user opens the value's source and clicks the line of the call that exists | its prompt and its answer appear below the line | holdout |
| AC-31 | The state after AC-30 | the user clicks the line again | prompt and answer are gone | holdout |
| AC-32 | The company page with the fact of AC-23 | the user opens the value's source | the deleted call's line is no button and "Prompt and answer were deleted after the retention period" stands below it | holdout |
| AC-33 | As AC-30, signed in as `viewer` | the user clicks the line of the call that exists | "Hidden for your role" appears | holdout |
| AC-34 | The company page with the fact of AC-29 | the user opens the value's source | "No model steps recorded for this value" is shown | holdout |
| AC-35 | The company page with the fact from a provider file of AC-28 | the user opens the value's source | the panel has neither a heading "Model steps" nor "Published" | holdout |
| AC-36 | The company page with the fact of AC-27, withdrawn on 16 Dec 2026 | the user opens the value's source | the line in Published ends with ", withdrawn 16 Dec 2026" | holdout |
| AC-37 | The company page with a value read by one extractor and one verifier call, approved by a reviewer and published once | the user clicks the value, reloads the page and clicks the value again | both times the panel shows, in this order: the citation, one line starting "Extractor", one starting "Verifier", the decision "approve", one line starting "Version 1" | holdout |
| AC-38 | The panel with 5 model steps, 1440 px and 390 px wide, both themes | an evaluator looks at it | nothing overlaps or is cut off, colours, type and spacing follow `DESIGN.md`, and nothing scrolls sideways except a long prompt | evaluator |
| AC-39 | The Inspector of a run (`#/argus/inspector/<run>`), a call with at least one chunk, signed in as `analyst` | the user opens a call in the Step tab | it shows the line with model, seconds and tokens, the buttons "Prompt & Answer" and "Chunks (n/m)" and the headings System, Prompt and Answer | holdout |

Must not change: what a run extracts, its routing and its cost (AC-11, AC-20), the trail of values that do not come from an extraction run (AC-28), the Step tab (AC-39), the publishing answers (AC-21).
