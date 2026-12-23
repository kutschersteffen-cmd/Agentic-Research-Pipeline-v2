# Schema Workbench: one place to create, check and release extraction schemas

Status: Approved, 2026-12-06 (owner tap 12:09 UTC on head 0ee578b; spec-critic rounds 1–3 resolved). Amendment 1
(slices 3 to 6): Approved, 2026-12-08 (owner tap 11:30 UTC on head 9d9bb31; spec-critic rounds 1–4 resolved).
Slug: `schema-workbench`
Risk: every slice `risk:normal` (no table, no Alembic revision; slice 2 writes registry rows through a CLI, not a migration).
Size: L as a feature, six slices of size S or M. Slices 1 and 2 are built (#315, #336); amendment 1 specifies
slices 3 to 6 in full.
Basis: the owner's decisions of 2026-12-06 in the thread "Entwirf zentrale Schema Workbench": proposal doc
https://claude.ai/artifact/NfBxtjgrEnsT9XJF7EAce5, mockup https://claude.ai/artifact/G5pFtHhPUL48QNP3kq5Rx8.
Builds on spec `central-evidence-pipeline` (stored document index, `find_evidence`), whose slice 4 waits for slice 1 here.

## In two sentences

Every extraction schema that Argus and R&D Lab use, the six bundled presets and a mirror of the Transition rule book
included, lives in the one versioned register (`data_schemas`, `field_definitions`) and is released there. A new page
"Definitions" (sidebar group DATA, tab Extraction) lets an analyst start a version, edit its fields, run a trial on a
proposed sample of 10 companies and read a per-field check report, and lets an approver release it.

## Decisions (owner, 2026-12-06)

1. **Scope.** The workbench creates and verifies extraction schemas for Argus and R&D Lab; the Transition presets and
   the rule book count as extraction (09:24 Berlin). Provider imports, auto-created fields, agent semantics and ratings
   are not in this spec.
2. **All presets in a schema.** "Grundsätzlich müssen alle Presets in ein schema, inklusive transition etc." (09:17):
   the six bundled presets and the rule book are registered and released (slice 2).
3. **Area.** One sidebar entry "Definitions" in group DATA with tabs Extraction, Semantics, Vendor fields, Ratings,
   Skills (09:49). This spec builds the Extraction tab only; the other tabs get their own specs.
4. **The six open questions**, all adopted as recommended ("Alle übernehmen", 11:47 UTC):
   - the Codex branch `codex/schema-workbench` (commit `7301904`) is merged now as slice 1, after rebase, review and
     holdouts;
   - ARP proposes the trial sample of 10 companies, mixed by sector and document type; the analyst can change it;
   - release needs a check report, then the approver decides; a threshold only warns, it never blocks;
   - only role `approver` releases (as today); analysts save drafts and start trial runs;
   - a value confirmed by a second reviewer in a regular run becomes a reference case of its field version on its own;
   - the page is the entry "Definitions" in sidebar group DATA, reachable from Argus and R&D Lab.

Defaults taken in this spec (the owner may change them at approval):

5. **The rule book stays the source of truth.** `rule_book.json` keeps its own signing (`sign_rule_book`). The register
   holds a read-only mirror, schema `sch_transition_rulebook`, refreshed by slice 2's command. `field_for` is not
   changed and does not read the register. Editing rule-book facts in the workbench is out of scope; a later spec may
   make the register the source.
6. **Mirror grain.** One mirror field per measured fact occurrence (a fact with a `type`, per criterion): 96 at rule
   book v3. Computed facts (with `formula`) are left out. Field id `tb_<criterion code, lower case, "-" as "_">_<fact
   id>`, for example `tb_pwr_t1_re_lcoe`, in rule-book criterion order, then fact order within each criterion. A
   mirror field is first registered at the rule book's `version`. Later it keeps its version while its content is
   unchanged; when its content changes (a signed fact, an edit of `fact_keywords.json`, a `field_for` code change), it
   gets `max(rule book version, its last version + 1)`. So keyword edits need no new signature.
7. **Who releases built-ins.** The command releases with `released_by = "system:builtin"`; no approver tap is needed for
   code-shipped schemas.
8. **Built-ins and analyst drafts.** The command compares what the code builds with the latest *released* version.
   Equal: the schema is `unchanged`, and a newer analyst draft stays as it is. Different (or never released): the code
   build is saved as a new version and released; an analyst draft stays in the register as an older version. A preset
   code change that alters a released field without a higher field version stops the command (see AC-31).
9. **Theme runs with the funnel off keep today's evidence keywords.** The Codex branch passes the schema's funnel
   query to every activity; with the funnel off, `match_graph` would then pick evidence by the funnel keywords instead
   of the activity's seed keywords. Slice 1 uses the schema's query only where the funnel is on.

## Why

On `origin/main` `5cfa769`:

- `SchemaRegistry.release` checks nothing: an approver can release a version no run has ever tried. There is no per-field
  report, no comparison with the previous version and no reference case per field version.
- The six presets build their fields as `draft` and `install_preset` saves them unreleased, so a non-trial run of a
  preset is refused until someone releases it by hand. The rule book's 96 measured fact occurrences are not in the
  register at all; their fields are built at run time by `field_for`.
- Two editors exist (Argus schema step, taxonomy schema line) and neither can save safely when someone else saved in
  between: the last save silently wins.
- The Codex branch `codex/schema-workbench` fixes the last point and adds pinned schema versions for Argus and theme
  runs, but it is 110 commits behind `main` and has no PR.

## Goals

- G1: a schema editor that opened version n cannot overwrite a newer version m by accident (slice 1).
- G2: an Argus run and a theme run can name an exact released schema version, even when a newer draft exists (slice 1).
- G3: every bundled preset and the rule book are released schemas in the register after one command (slice 2).
- G4: one page lists every extraction schema by workspace, starts a version from four routes and edits fields (slice 3).
- G5: a trial run on a proposed sample produces a per-field check report, and the approver releases from it (slices 4, 5).
- G6: R&D Lab analysts see how many indexed chunks a field's search terms hit before a run (slice 6).

## Non-goals

- Semantics, vendor fields, ratings and agent skills tabs (own specs; mockup page 2 shows Semantics).
- Making the register the source of the rule book (decision 5).
- New tables or Alembic revisions. If slice 4 or 5 needs one, its amendment takes the next free revision number from the
  architecture thread.

## Slice 1: merge the Codex branch (risk:normal)

Rebase `codex/schema-workbench` (`7301904`) onto `main`, resolve conflicts, keep its behaviour, regenerate the API
contract. What it brings:

- `POST /api/extraction/schemas?base_version=n` (n ≥ 1; since PR 969 also 0 = must not exist yet): saves only when the latest version is still n. Otherwise
  409 (`SchemaVersionConflict`), unless the body's content equals the latest version, which is then returned unchanged
  (200). Without `base_version` the save works as today.
- `SchemaRef {schema_id, version}`: `POST /api/extraction/start` (profile `custom`) and `POST /api/extraction/runs`
  accept `schema_ref` instead of `datapoint_schema`; the run uses that stored version as its snapshot and registers no
  new version.
- Argus flows: `schema_choice.pinned = true` starts the chosen version by reference, even when a newer version exists.
- `SchemaRegistry.latest_released(schema_id)`; `GET /api/taxonomies/{id}/versions/{v}/schema?released=true`.
- Theme runs accept `schema_version` (exact released revision); with the funnel on, the funnel takes its search terms
  and field names from that version's activity fields (`schema_fields_for_activity`); with the funnel off, nothing
  changes (decision 9).
- `route_documents`: a routing with sections but no document types keeps every document for the section filter.
- Frontend: the taxonomy schema line gets a "Schema Workbench" toggle that opens a small workbench (field picker,
  "Edit fields", "Save new draft version", "Try in Argus" / "Use in Argus", "Release schema" for approvers); "Use in
  Argus" opens a new Argus extraction at step 1 with that schema version pinned.

Slice 1 changes `arp/extraction`, so CI runs the golden set.

## Slice 2: built-in schemas in the register (risk:normal)

- New command `arp extract presets install-builtins`, in `arp/cli/extraction.py` (an entrypoint, so it may import
  both domains). For each bundled preset in `PRESETS` order, then the rule-book mirror: compare the code build with the
  schema's latest *released* version (content as `_content` in `arp/db/fields.py` defines it). Equal: print
  `<schema_id> v<n> unchanged` (n = that released version). Different or never released: `save`, then
  `release(..., released_by="system:builtin")` the saved version, and print `<schema_id> v<n> released`.
- The mirror `sch_transition_rulebook` (name `Transition rule book`, description `Read-only mirror of rule_book.json
  v<version>`) is built by a new pure function in `arp/transition_barrier/register_mirror.py` from `rule_book.json`,
  `fact_keywords.json` and the latest released mirror (or none), passed in as an argument (decision 6); it and the constant `RULEBOOK_SCHEMA_ID = "sch_transition_rulebook"` are
  re-exported from `arp.domains.transition.public`, which the CLI and the API routers import. Each field:
  `name` = fact label, `description` = `<label> (<criterion code>)`, `data_type` and `unit` and `allowed_values` from the
  fact, `seed_keywords` = `seed_keywords(fact, code)`, `extraction_instructions` = what `field_for` builds for that
  occurrence without the sentence that starts `The current year is`. `version`: a field not in the released mirror
  gets the rule book version; a field whose content (everything but `status`, `version`, `effective_from`) equals its
  released version keeps that version; any other field gets `max(rule book version, released field version + 1)`.
- The command processes the schemas in order and stops at the first error: the error goes to stderr, the exit code is
  1, the schemas before it keep their result.
- The mirror is read-only for users: `POST /api/extraction/schemas`, and `POST /api/extraction/start` or
  `POST /api/extraction/runs` with a `datapoint_schema` whose `schema_id` is `sch_transition_rulebook`, changed or
  not, answer 409 `The rule book schema is read-only; change rule_book.json and sign it.` Starting it by `schema_ref`
  is allowed. An Argus flow that chooses the mirror always starts it by `schema_ref`, pinned or not: the Argus router
  decides by-reference (pinned, or `schema_id == RULEBOOK_SCHEMA_ID`) and passes that to `start_request`; `arp.argus`
  does not import the transition facade.
- `scripts/demo_pack.py import` runs the command after its table-count checks, so a fresh demo database has the
  built-ins released. It prints `ok builtins: 7 schemas` or `FAIL builtins: <last stderr line>`, and a failure makes
  the import exit 1.

## Amendment 1 (2026-12-08): slices 3 to 6 in full

The owner asked on 2026-12-08 (09:37 UTC, project chat) to build the rest of the workbench together with the R&D Lab
stepper (spec `rd-lab-stepper`, `docs/superpowers/specs/2026-12-08-rd-lab-stepper.md`). Agreed with that thread: the
stepper's step 4 "Schema" mounts this spec's `SchemaWorkbench` component and builds no schema editor of its own; until
slice 3 is on `main` it shows today's `TaxonomySchemaLine`. Clickable prototype of the agreed screens:
https://claude.ai/artifact/9pPkwpgLGRhEGrgroa32Ae (paths 2 and 3). No slice adds a table or an Alembic revision: trial
records and analyst reference cases are JSON documents in `app_documents` (`arp/db/json_document_repo.py`).

Words used below:

- **Workspace of a schema**: `Transition` for `sch_transition_rulebook`, `transition_plan_indicators`,
  `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis`; `R&D Lab` for an id equal to
  `schema_id_for(taxonomy_id, version)` of a stored taxonomy version; `Argus` for every other id.
- **Baseline of version v**: the highest released version of the same schema below v, or none.
- **Indexed company**: a registry company (`companies` row) with at least one `document_chunks` row of the current
  `CHUNKER_VERSION` where `document_chunks.company_id` = `companies.id::text`; name and sector come from `companies`.
  Every endpoint below takes and returns this registry id (UUID as text) as `company_id`. A trial run gets, per company,
  `CompanyRef(company_id=<its universe key, as `_key` in `arp/argus/companies.py` gives it>, entity_id=<registry id>,
  name=<companies.name>)`, so it reads the same stored documents as an Argus run; result rows and reference cases are
  matched on `entity_id` (the registry id).
- **Doc types of a field**: `document_routing.doc_types` when `document_routing` is set, else `source_doc_types`; an
  empty list means every type. The doc types of a version: every type when any of its fields has an empty list, else
  the union of its fields' lists.

## Slice 3: page "Definitions", tab Extraction (risk:normal)

Backend:

- `GET /api/extraction/schemas/overview` (any signed-in role): one row per schema id with a body, as
  `{schema_id, name, workspace, latest_version, latest_released_version, state, field_count, read_only}`. `name` and
  `field_count` are the latest version's. `state` is `read-only` for `sch_transition_rulebook`, else `draft` when the
  latest version is not released, else `released`. `read_only` is true only for `sch_transition_rulebook`. Order:
  workspace (Argus, R&D Lab, Transition), then `name` case-insensitively, then `schema_id`. Slice 5 adds no theme runs
  anywhere: `In use` and reference cases read extraction runs only (theme runs store `extraction_schema_version`; listing
  them is a later spec).
- `FieldDefinition` gains `graph_keywords: list[str] = []`: the search terms a field took from the theme graph; each
  of them is also in `seed_keywords` (a convention the endpoint and the editor keep; a save does not validate it). A
  stored body without it reads as `[]`, so `_content` and slice 2's comparison are unchanged for every existing schema.
- `POST /api/taxonomies/{taxonomy_id}/versions/{version}/schema?graph_terms=true`: before `build_taxonomy_schema`, each
  activity's `seed_keywords` get the words that `preview_schema` (`arp/domains/rd_lab/theme_graph_schema.py`, reached
  through `arp.domains.rd_lab.public`) gives the approved `BusinessActivity` node of that activity (the graph node whose
  `activity_id`, or else `node_id`, equals the activity's id; `preview_schema` reports `node_id`, so the builder maps
  it through the graph), in preview order, skipping a word that equals (case-insensitively) a keyword already there.
  The words added are also stored as `graph_keywords` on each of that activity's fields. No approved node, or no theme
  graph for that version at all: nothing is added. A field whose content changes this way gets `version` = its last
  stored version + 1 (released field versions never change); the others keep theirs. The result is saved as a new
  schema version, or the latest is returned when nothing changed. Without `graph_terms` (or `false`) the endpoint
  behaves as on `main`.

Frontend:

- Route `#/definitions/extraction` and `#/definitions/extraction/<schema_id>`, page component `Definitions` in
  `frontend/src/features/data_hub/definitions/`, exported from the `data_hub` barrel with `SchemaWorkbench`. Sidebar:
  `ARGUS_GROUPS`' group `Data` (`frontend/src/lib/sidebar.ts`) gets `["#/definitions/extraction", "Definitions"]` after
  `Ratings`; `#/definitions` routes show the Argus sidebar. The page head: h1 `Definitions`, one tab `Extraction` (the
  other tabs of decision 3 come with their own specs and are not shown).
- Left column: a search box (matches name or schema id, case-insensitive), filter pills `All`, `Argus`, `R&D Lab`,
  `Transition` with their counts, then one group per workspace with a heading; a row shows the name and
  `v<latest_version> · <state>`. Button `New schema` above the list.
- Right column: `SchemaWorkbench` (props `schemaId`, optional `version`, default the latest). Header
  `<name> · schema v<n> · <draft|released>` (as slice 1's workbench), the schema id under it, then the step chain
  `Start version`, `Edit`, `Verify`, `Release`, `In use`; slice 3 makes `Start version`, `Edit` and `Release` work,
  `Verify` shows `Trial runs come with the next release.` and `In use` shows `Not yet available.` until slices 4 and
  5.
- `Edit`: the field list (name, field id, type), each field tagged `new` (field id not in the previous version) or
  `changed` (in the previous version with different content); clicking a field opens `SchemaFieldsEditor` for it.
  Below the list, `Changes vs v<n-1>` names each added, removed or changed field and, for a changed one, the attribute
  names that differ, ignoring `status`, `version` and `effective_from`. Version 1 shows no tags and no `Changes vs`
  block. Buttons `Edit fields`, `Save new draft version`, `Cancel`; a save sends `base_version` = the latest version at
  the moment the draft was opened; a 409 shows its `detail` above the list and keeps the edits. Field versions on save:
  a field whose content differs from the same field in the latest version gets `version` = that field's version in the
  latest + 1 (a new field gets 1); an unchanged field keeps the latest's version.
- Graph terms: on a field with `graph_keywords`, each such keyword is a chip marked `from graph`; clicking it marks it
  left out (struck through, `aria-pressed=false`), clicking again takes it back. `Save new draft version` removes the
  left-out terms from both `seed_keywords` and `graph_keywords`; `Preview hits` (slice 6) does not send them.
- `Start version` on an existing schema: `From v<n>` for each version (opens it in `Edit` as a draft to save over the
  latest); on an R&D Lab schema also `From the ratified taxonomy with graph terms` (calls the endpoint above with
  `graph_terms=true`, which saves the new version, and opens that saved version in `Edit`).
- `New schema` dialog: a name box and three routes. The new schema's id is `sch_` + the name lower-cased with every run
  of characters other than `a-z0-9` replaced by one `_`, trimmed of `_`; its `name` is the name typed. A name whose id
  already exists shows `A schema with id <id> exists. Choose another name.` and saves nothing. Routes: `From text`
  (textarea, `POST /api/extraction/schemas/draft`, the draft gets the id and name above and opens unsaved in `Edit`;
  saving registers it as v1), `From a preset` (`GET /api/extraction/presets` list; saved at once as v1), `Copy a
  schema` (pick schema and version; saved at once as v1). A copy (preset or schema) gets new field ids, `<new id
  without "sch_">_<source field id>`; every field id named in `rules`, `derived_rule` (`all_of`, `any_of`),
  `check_config` (`part_of`, `sum_of`, `le_of`, `sum_target_field`, `ratio_of`) and `planned_field_id` is rewritten the
  same way; every field starts at `version` 1, `status` `draft`; so a copy never shares a field row with its source.
- `Release` (slice 3 form): approvers see `Release schema`, which calls the existing release endpoint after a confirm
  dialog; analysts see `Approvers release schemas.` A released version shows `Released by <released_by> on <date>`.
- Read-only: `sch_transition_rulebook` shows the badge `Read-only` and the text `The rule book schema is read-only;
  change rule_book.json and sign it.`, and no `Edit fields`, `Start version` routes or `Release schema`.
- One editor for taxonomies: `TaxonomySchemaLine`'s `Schema Workbench` toggle renders `SchemaWorkbench` for that
  schema (keeping `Use in Argus` / `Try in Argus` in its header row) plus a link `Open in Definitions` to
  `#/definitions/extraction/<schema_id>`. The line keeps its own toolbar button `Release schema` (approvers, draft
  versions) beside the component, and slice 1's labels stay, so AC-25, AC-42 and AC-43 still hold.
- `SchemaWorkbench` takes an optional `onChange()` called after every save or release; for a schema id with no stored
  version it shows `No version of <schema_id> yet.` and nothing else. It always opens on the step `Edit`.
- Argus schema step (`frontend/src/pages/ArgusSchema.tsx`): when a registered schema is chosen, a link
  `Edit in Definitions` to `#/definitions/extraction/<schema_id>`. Its own editor stays (removing it is a later spec).
- R&D Lab stepper step 4: spec `rd-lab-stepper` (on its own branch until merged) provides `TaxonomyStepSchema`; this
  slice replaces its `TaxonomySchemaLine` there by `<SchemaWorkbench schemaId=… onChange=…/>` if that spec is on `main`
  when this slice is built; otherwise the stepper's own slice does the swap. Either way the stepper keeps its own
  `Not generated` / `Generate schema` state, its `Schema: Released by …` line and a `Release schema` button (approvers,
  draft versions, confirm dialog, as `TaxonomySchemaLine` has) beside the component, and `onChange`
  invalidates its query key `["taxonomy-schema", taxonomy_id, version]`, so that spec's step-4 rows (its AC-19, AC-20,
  AC-21, AC-34) keep holding.

## Slice 4: trial run and check report (risk:normal)

- `GET /api/extraction/schemas/{schema_id}/versions/{version}/trial-sample`: up to 10 indexed companies, as
  `{companies: [{company_id, name, sector, doc_types}]}` (`doc_types` = the company's distinct candidate doc types,
  sorted). Candidates: indexed companies with a chunk whose `doc_type` is among the doc types of the version's fields
  (the version's doc types, as defined above). Sector = `companies.sector`, empty counted as `Other`. Order: sectors sorted by name, within a sector
  companies by number of distinct candidate doc types (more first), then name, then id; then take one company per
  sector in sector order, round after round, until 10 or none are left. With `?q=<text>` it returns instead the
  candidates whose name contains the text (case-insensitive), by name, at most 10 (the add-a-company search). 404
  `Schema version not found.` for an unknown version.
- `POST /api/extraction/schemas/{schema_id}/versions/{version}/trials` (role analyst or approver), body
  `{companies: [company_id, …]}`, 1 to 25 strings (role viewer: 403): starts an extraction run of that version by `schema_ref`, `trial`
  true, on those companies; when the version has a baseline, a second run of the baseline the same way on the same
  companies. Stores `{trial_id, schema_id, version, run_id, baseline_version, baseline_run_id, companies, started_by,
  started_at}` in `app_documents` namespace `schema_trials` and returns it (200). Any string that is no indexed company's
  id, UUID-shaped or not: 400 `Unknown company: <id>.`, nothing started. Unknown version: 404 `Schema version not found.`
- Check report, a pure function `check_report(rows, fields)` in `backend/arp/extraction/check_report.py`, over a
  run's result rows: per field of the version, in schema order, `sample` = companies with a result row, and counted
  once per company: `found` = some row of the field with `value_state` `found` or `zero`; `cited` = some found row with a
  citation that is `grounded` and has a `page` or `sheet`; `rule_broken` = some row with a check whose `outcome` is
  `fail`; `uncertain` = some row with `route` `review` and a `route_reasons` entry other than `unreleased_version` and
  `first_audit_pending` (a trial of a new version routes every row to review with those reasons, which say nothing about
  the field). Warnings per field, never blocking: `Found in <found> of
  <sample> companies (fewer than 5).` when found < 5; `Only <cited> of <found> found values are cited with a page.` when
  found > 0 and cited < 0.8 × found. `sample` is per field: the companies with at least one row of that field.
- `GET /api/extraction/schemas/{schema_id}/versions/{version}/check-report`: the latest trial of that version (by
  `started_at`). 404 `No trial run for this version yet.` without one. Body `{trial_id, state, run_id, baseline_version,
  companies, totals, fields}`; `state` is `running` while either run is `pending` or `running`, `failed` when either is
  `failed` or `cancelled`, else `done`; `fields` (only when `done`) holds per field `{field_id, name, sample, found,
  cited, rule_broken, uncertain, warnings, baseline}` with `baseline` the same four counts from the baseline run, null
  without a baseline and null for a field the baseline version does not have; `totals` sums the four counts over the
  fields.
- `Verify` step: the proposed sample as removable chips plus a company search (`trial-sample?q=`) to add one,
  `Run trial`, then the report: four totals (`Found`, `Cited`, `Rule broken`, `Uncertain`), one row per field with
  `<found>/<sample>` and a ten-cell bar, the baseline numbers as `v<b> <found>/<sample>`, warnings in amber; `Run again`
  starts a new trial on the same companies. While running: `Trial running on <n> companies.` and a refresh every 10 s.

**Changed 2026-12-23: a trial runs its version only.** The second run of the released version ("baseline") is gone, because no screen has
shown it since the Verify step was replaced (spec schema-workbench-a, slice 4) and it doubled the model cost of every test. A trial has no
`baseline_version` and `baseline_run_id`, the check report no `baseline_version` and its fields no `baseline`; `state` follows the one run.
`reference.matched_baseline` and `baseline_value` are always null here (`compare_reference` still compares two runs for Argus projects).
This replaces what this slice and slice 5 say about the baseline, and AC-76, AC-77, AC-86, AC-87 and AC-109 as far as they name it.
Stored results stay.

## Slice 5: reference cases, release from the report, in use (risk:normal)

- Reference cases of a schema, `GET /api/extraction/schemas/{schema_id}/reference-cases`: (a) every field item of an
  extraction run whose `params.schema_version` starts with `<schema_id>:`, whose `params.trial` is not true and whose
  review state is `second_done`, as `{company_id, field_id, period_end, value, source: "second_review", run_id}` with
  `value` the effective decision's corrected or edited value, else the extracted row's value, and `schema_version` the
  run's version (a field id keeps its meaning across the versions of one schema, so cases are matched by field id);
  an item whose effective decision is `reject` is no case; (b) the analyst cases stored in `app_documents` namespace
  `schema_reference_cases` (key = schema id), `source: "analyst"`. Order: (a) by the run's `created_at`, then item key,
  then (b) in the order added.
- `POST /api/extraction/schemas/{schema_id}/reference-cases` (analyst or approver), body `{company_id, field_id, value,
  period_end?, note?}`: 400 `Field <field_id> is not in schema <schema_id>.` when the latest version has no such field;
  else stored and returned (200).
- Comparison, a pure function `compare_reference(cases, companies, version_rows, baseline_rows)` in `check_report.py`:
  for each case whose company is in `companies` (the trial's), the value of the matching row (same company and field,
  and same `period_end` when the case has one; first such row) in each run; equal by `same_value`
  (`arp/core/review_state.py`). The check report gains `reference: {cases, matched_version, matched_baseline,
  differences: [{company_id, field_id, expected, version_value, baseline_value}]}`; a case is listed in `differences`
  when the version's value is missing or differs from `expected`, or, when there is a baseline, the baseline's value is
  missing or differs; `baseline_value` and `matched_baseline` are null
  without a baseline; a missing row counts as not matched and shows `null`.
- `GET /api/extraction/schemas/{schema_id}/runs`: extraction runs whose `params.schema_version` is `<schema_id>:v<n>`,
  newest first by `created_at`, at most 50, as `{run_id, version, trial, status, created_at}`.
- `Verify` shows `Reference cases: <cases>. v<version> matches <matched_version>, v<b> matches <matched_baseline>.`
  (without a baseline only `Reference cases: <cases>. v<version> matches <matched_version>.`) and lists the
  differences. This spec has no screen to add an analyst reference case; the POST is API only. Every case has the
  shape `{company_id, field_id, period_end, value, source, run_id, schema_version, note}`; `run_id` and
  `schema_version` are null for `analyst`, `note` null for `second_review`, `period_end` null when not given.
- `Release` while the latest trial is `running` shows `Trial running on <n> companies.`, after a `failed` one `The last
  trial failed. You can still release.`, each above the button. `Release` lists the report's warnings first (or `No trial run for this version. You can still
  release.`), then the button. `In use` lists the runs (version, trial or not, status, date).
- Release through the API keeps working without a report (decision 4: a threshold only warns).

## Slice 6: search-term preview (risk:normal)

- `POST /api/extraction/preview-hits` (any signed-in role), body `{keywords: [..] (1 to 40), company_ids: [..] (1 to
  25), doc_types: [..] = []}`: counts the current-`CHUNKER_VERSION` chunks of those companies (and doc types) that
  match the keywords the way `find_evidence`'s full-text stage does (`_tsquery`: a multi-word keyword is a phrase).
  Returns `{chunks, companies_with_hits, companies_without_hits, samples}`; `samples` = at most 3 matching chunks, by
  company in `company_ids` order, then `doc_id`, then `page`, then `char_start`, each `{company_id, doc_id, page,
  text}` with `text` the chunk's first 300 characters. Keywords with no searchable word: 400 `Give at least one search
  term.` An id that is no indexed company is counted in `companies_without_hits`.
- In the field editor, `Preview hits` next to the search terms runs it with the field's current (unsaved) keywords, its
  doc types and the version's proposed trial sample, and shows `<chunks> passages in <with> of <n> companies`,
  the companies without hits and the samples. When the proposed sample is empty, the button is disabled with the text
  `No indexed companies to preview.` Needs evidence slices 2 and 3 (on `main`).

## Order

1 → 2 → 3 → 4 → 5; 6 after 4 (it uses slice 4's `trial-sample`; evidence slices 2 and 3 are on `main`). Slice 1
also unblocked evidence slice 4. Slices 5 and 6 may be built in parallel once 4 is on `main`.

## Acceptance

Rows AC-1 to AC-47 for slices 1 and 2; amendment 1 adds AC-48 to AC-136 (and AC-95b, AC-115b) for slices 3 to 6. In amendment 1's
rows, `e1`, `u1`, … are companies named so, and in request and response bodies the name stands for that company's
registry id; a `{…}` in Then checks only the keys it lists. "Given" assumes the app as
`backend/scripts/e2e_stack.sh up` starts it (Postgres with `arp db upgrade` applied, model stand-ins via
`ARP_STANDINS_DIR`, no model key) and an empty register unless stated. "One company" is a company with one stored
document; requests that start runs send it in `companies`. Run parameters are read with `GET /api/runs/{run_id}`
(`params`).

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | Schema `S` saved once (latest v1) | an analyst posts `S` with a changed name to `POST /api/extraction/schemas?base_version=1` | 200, body `version` = 2; the register has versions 1 and 2 of `S` | holdout |
| AC-2 | AC-1 done (latest v2) | the analyst posts the same body again with `?base_version=1` | 200, body `version` = 2; no version 3 exists | holdout |
| AC-3 | AC-1 done (latest v2, name `N2`) | the analyst posts `S` with another changed name with `?base_version=1` | 409, `detail` = `N2 now has version 2. Reload before saving.`; no version 3 exists | holdout |
| AC-4 | No schema with id `X` | an analyst posts a schema with id `X` and `?base_version=1` | 409, `detail` = `This schema was removed. Reload the workbench.`; no row for `X` | holdout |
| AC-5 | Schema `S` latest v1 | an analyst posts `S` with `?base_version=0` (since PR 969: "must not exist yet") | 409; latest is still v1 | holdout |
| AC-6 | Schema `S` latest v1 | an analyst posts `S` with a changed name and no `base_version` | 200, `version` = 2 (save works as before slice 1) | holdout |
| AC-7 | `S` v1 released, v2 a newer draft | `POST /api/extraction/start` with `profile` `custom`, `schema_ref` `{S, 1}`, one company, `trial` false | 200; the run's `params.schema_version` = `S:v1` and `params.trial` = false; the register's latest `S` is still v2 | holdout |
| AC-8 | `S` v1 released | `POST /api/extraction/start` with `profile` `custom`, one company, both `datapoint_schema` and `schema_ref` | 400, `detail` = `Provide one of datapoint_schema or schema_ref.`; no run created | holdout |
| AC-9 | — | `POST /api/extraction/start` with `profile` `custom`, one company, neither `datapoint_schema` nor `schema_ref` | 400, `detail` = ``The custom profile needs `datapoint_schema`.`` | holdout |
| AC-10 | `S` has versions 1 and 2 only | `POST /api/extraction/start` with `profile` `custom`, one company, `schema_ref` `{S, 7}` | 404, `detail` = `Schema version not found.` | holdout |
| AC-11 | `S` v1 saved, never released | `POST /api/extraction/start` with `profile` `custom`, one company, `schema_ref` `{S, 1}`, `trial` false | 400, `detail` starts with `Schema S v1 is not released` and ends with `. Release it, or start a trial run.`; no run created | holdout |
| AC-12 | `S` v1 saved, never released | same as AC-11 with `trial` true | 200; the run's manifest params have `trial` true and `schema_version` = `S:v1` | holdout |
| AC-13 | — | `POST /api/extraction/start` with `profile` `transition_plan`, one company and a `schema_ref` | 400, `detail` = `schema_ref is for the custom profile.` | holdout |
| AC-14 | An Argus flow whose `schema_choice` is `{kind: schema, schema_id: S, pinned: true}` without `version` | `POST /api/argus/flows/{id}/start` | 400, `detail` = `A pinned selection needs a schema ID and version.` | holdout |
| AC-15 | `S` v1 released, v2 a newer draft; an Argus flow with one company and one kept file in step 2, `schema_choice` `{kind: schema, schema_id: S, version: 1, pinned: true}` | `POST /api/argus/flows/{id}/start` | 200; the started run's `params.schema_version` = `S:v1` and `params.trial` = false; the register's latest `S` is still v2 | holdout |
| AC-16 | as AC-15 but `pinned` false | `POST /api/argus/flows/{id}/start` | 400, `detail` = `Pick the newest version of <name of S v1>.` (unchanged) | holdout |
| AC-17 | Ratified taxonomy `T` v1 with schema `sch_T_v1` versions 1 (released) and 2 (draft) | `GET /api/taxonomies/T/versions/1/schema?released=true`, then the same without `released` | first body `version` = 1, second body `version` = 2 | holdout |
| AC-18 | Ratified taxonomy `T` v1 whose schema has no released version | `GET /api/taxonomies/T/versions/1/schema?released=true` | 404, `detail` = `No schema for T v1` | holdout |
| AC-19 | As AC-17 | `POST /api/themes/runs` with `taxonomy_id` T, `taxonomy_version` 1, `schema_version` 2, one company | 409, `detail` = `Schema sch_T_v1 v2 is not released; release it first.` | holdout |
| AC-20 | As AC-17 | `POST /api/themes/runs` with `taxonomy_id` T, `taxonomy_version` 1, `schema_version` 1, one company | 200; the run's `params.extraction_schema_version` = 1 | holdout |
| AC-21 | `sch_T_v1` v1's first activity field has seed keyword `line-current sales`, v2's has `new draft keyword` instead | `funnel_query(theme, activity, <sch_T_v1 v1>)` | its `keywords` contain `line-current sales` and not `new draft keyword` | unit |
| AC-22 | A field whose `document_routing` has `sections` `["business"]`, empty `doc_types`, `fallback` false; documents of types 10-K and sustainability report | `route_documents(field, docs)` | returns both documents, in input order | unit |
| AC-23 | A field whose routing has `doc_types` `[annual_report_10k]`, `fallback` false; one document of another type | `route_documents(field, docs)` | returns `[]` (unchanged) | unit |
| AC-24 | Role `analyst` | `POST /api/extraction/schemas/S/versions/1/release` | 403; `S` v1 stays unreleased (unchanged: only approvers release) | holdout |
| AC-25 | A ratified taxonomy with a generated schema (v1), user role `approver`, app running | in the taxonomy library open the version, click "Schema Workbench", then "Edit fields", change one field's search terms, click "Save new draft version" | the workbench header reads `<schema name> · schema v2 · draft` | evaluator |
| AC-26 | AC-25's draft released by the approver | click "Use in Argus" | a new Argus extraction opens at step 1 with schema `<id>` v2 chosen; after adding one company with a kept file and pressing Start, the run's `params.schema_version` = `<id>:v2` and `params.trial` = false | evaluator |
| AC-27 | Empty register | `arp extract presets install-builtins` | exit 0; stdout is exactly 7 lines, `<id> v1 released` for `sch_green_lowcarbon`, `sch_eu_taxonomy`, `transition_plan_indicators`, `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis`, `sch_transition_rulebook`, in that order | holdout |
| AC-28 | AC-27 done | each of the 7 schemas is read with `GET /api/extraction/schemas/{id}` | `version` 1, `release_flag` true, `released_by` `system:builtin`, every field `status` `released` | holdout |
| AC-29 | AC-27 done | `arp extract presets install-builtins` again | exit 0; stdout is 7 lines `<id> v1 unchanged` in the same order; no version 2 of any of them | holdout |
| AC-30 | `sch_green_lowcarbon` v1 saved unreleased (old `arp extract presets install`) | `arp extract presets install-builtins` | its line is `sch_green_lowcarbon v1 released`; no version 2 | holdout |
| AC-31 | AC-27 done; then an SQL update of `data_schemas.body` of `sch_eu_taxonomy` v1 changes one field's `description` (`field_definitions` untouched) | `arp extract presets install-builtins` | exit 1; stdout is exactly 1 line, `sch_green_lowcarbon v1 unchanged`; stderr contains `is released at v2; changing it needs version > 2.`; no version 2 of `sch_eu_taxonomy` | holdout |
| AC-32 | AC-27 done, `rule_book.json` v3 | read `sch_transition_rulebook` v1 | 96 fields, in rule-book criterion order then fact order; ids `tb_<code lower, "-"→"_">_<fact id>`; no field for a fact with a `formula`; field `tb_pwr_t1_re_lcoe` has name `Renewable LCOE`, description `Renewable LCOE (PWR-T1)`, `data_type` `number`, unit `USD/MWh`, `version` 3 | holdout |
| AC-33 | AC-27 done | read field `tb_pwr_t1_re_lcoe` of `sch_transition_rulebook` v1 | `extraction_instructions` = `field_for`'s instructions for that occurrence without the sentence starting `The current year is` (for v3: the fact definition, then `Give unit_text in the source's own unit, written like USD/MWh; code converts CNY, EUR (for example CNY/MWh, EUR/MWh).`, then `Give the as-of date of the value in period_text when the source states one.`); `seed_keywords` = `seed_keywords(fact, "PWR-T1")` | holdout |
| AC-34 | AC-27 done; then a copy of `arp/transition_barrier/data` with the definition of `re_lcoe` changed, signed with `sign_rule_book` to v4, and `ARP_TRANSITION_BARRIER_DATA_DIR` pointing at it | `arp extract presets install-builtins` | the rule-book line is `sch_transition_rulebook v2 released`; in v2 `tb_pwr_t1_re_lcoe` has `version` 4 and every unchanged field keeps `version` 3; description `Read-only mirror of rule_book.json v4` | holdout |
| AC-35 | AC-27 done | an analyst posts the stored `sch_transition_rulebook` v1 body with a changed name to `POST /api/extraction/schemas` | 409, `detail` = `The rule book schema is read-only; change rule_book.json and sign it.`; no version 2 | holdout |
| AC-36 | AC-27 done | `POST /api/extraction/start` with `profile` `transition_plan`, one company, `trial` false | 200 (the installed preset is released, so the run is not refused) | holdout |
| AC-37 | Any `rule_book.json` fact occurrence and cell | `field_for(fact, cell, conversions)` | returns the same `FieldDefinition` as on `main` `5cfa769` (unchanged) | unit |
| AC-38 | A demo pack exported from a database without built-ins | `python scripts/demo_pack.py import <pack>` into a new empty database | exit 0; its output contains the line `ok builtins: 7 schemas` after the table-count lines | unit |
| AC-39 | `S` v1 released, v2 a newer draft | `POST /api/extraction/runs` with `schema_ref` `{S, 1}` and one company | 200; the run's `params.schema_version` = `S:v1`; the register's latest `S` is still v2 | holdout |
| AC-40 | As AC-17 | `POST /api/themes/runs` with `taxonomy_id` T, `taxonomy_version` 1, no `schema_version`, one company | 409, `detail` = `Schema sch_T_v1 is not released; release it first.` (unchanged) | holdout |
| AC-41 | A theme run with the funnel off on a released schema version | an activity is matched | the evidence search uses `activity.seed_keywords`, as on `main` `5cfa769` (unchanged) | unit |
| AC-42 | As AC-25 | after "Save new draft version" | the button "Release schema" is shown | evaluator |
| AC-43 | As AC-25 with user role `analyst` | after "Save new draft version" | no "Release schema" button is shown | evaluator |
| AC-44 | AC-27 done; `sch_green_lowcarbon` v2 saved by an analyst with one field name changed (field version raised) | `arp extract presets install-builtins` | the green line is `sch_green_lowcarbon v1 unchanged`; the latest `sch_green_lowcarbon` is still v2, unreleased | holdout |
| AC-45 | AC-27 done | `POST /api/extraction/start` with `profile` `custom`, one company and a `datapoint_schema` equal to the stored `sch_transition_rulebook` v1 body | 409, `detail` = `The rule book schema is read-only; change rule_book.json and sign it.`; no run created | holdout |
| AC-46 | AC-27 done; a data-dir copy as in AC-34, but rule book still v3 and `fact_keywords.json` gains one keyword for `re_lcoe` under `PWR-T1` | `arp extract presets install-builtins` | rule-book line `sch_transition_rulebook v2 released`; `tb_pwr_t1_re_lcoe` has `version` 4 and the new keyword; every other field keeps `version` 3 | holdout |
| AC-47 | AC-27 done; an Argus flow with one company and one kept file, `schema_choice` `{kind: schema, schema_id: sch_transition_rulebook, version: 1, pinned: false}` | `POST /api/argus/flows/{id}/start` | 200; the started run's `params.schema_version` = `sch_transition_rulebook:v1` and `params.trial` = false | holdout |
| AC-48 | AC-27 done; schema `sch_a` (name `Alpha`) saved once, unreleased; ratified taxonomy `tax_t` v1 whose generated schema `sch_tax_t_v1` v1 is released | `GET /api/extraction/schemas/overview` | 200; 9 rows; the row of `sch_transition_rulebook` has `workspace` `Transition`, `state` `read-only`, `read_only` true; `sch_a` has `workspace` `Argus`, `state` `draft`, `latest_version` 1, `latest_released_version` null; `sch_tax_t_v1` has `workspace` `R&D Lab`, `state` `released`, `latest_released_version` 1 | holdout |
| AC-49 | As AC-48 | `GET /api/extraction/schemas/overview` | the `workspace` values in row order are 3 × `Argus`, 1 × `R&D Lab`, 5 × `Transition`; within each workspace the names are in case-insensitive ascending order | holdout |
| AC-50 | `sch_a` v1 released, then v2 saved | `GET /api/extraction/schemas/overview` | `sch_a`: `latest_version` 2, `latest_released_version` 1, `state` `draft` | holdout |
| AC-51 | AC-27 done | each built-in is read with `GET /api/extraction/schemas/{id}` | every field has `graph_keywords` `[]` | holdout |
| AC-52 | AC-27 done | `arp extract presets install-builtins` again | stdout 7 lines `<id> v1 unchanged` (the new attribute changes no built-in's content) | holdout |
| AC-53 | Ratified taxonomy `tax_g` v1, one activity `act_e` with `seed_keywords` `["electrolyser"]`; its frozen graph has an approved `BusinessActivity` node (`activity_id` `act_e`, name `Electrolyser manufacturing`) with an approved `PRODUCES` edge to an approved node `PEM stack` (synonym `proton exchange membrane stack`) | `POST /api/taxonomies/tax_g/versions/1/schema?graph_terms=true` | 200; every field of `act_e` has `graph_keywords` = `["Electrolyser manufacturing", "PEM stack", "proton exchange membrane stack"]` and `seed_keywords` starting with `["electrolyser", "Electrolyser manufacturing", "PEM stack", "proton exchange membrane stack"]` | holdout |
| AC-54 | As AC-53, but the approved node `PEM stack` also has the synonym `Electrolyser` | the same request | `Electrolyser` is in neither `graph_keywords` nor (a second time) `seed_keywords` of any `act_e` field | holdout |
| AC-55 | As AC-53, but `PEM stack` is `proposed`, not approved | the same request | every `act_e` field has `graph_keywords` = `["Electrolyser manufacturing"]` | holdout |
| AC-56 | As AC-53 | `POST /api/taxonomies/tax_g/versions/1/schema` (no `graph_terms`) | 200; body `version` 1 (the version ratify saved); every field has `graph_keywords` `[]`; no version 2 of `sch_tax_g_v1` exists | holdout |
| AC-57 | — | `ARGUS_GROUPS` (`frontend/src/lib/sidebar.ts`) | group `Data` links are `#/argus/ledger`, `#/argus/ratings`, `#/definitions/extraction`, labelled `Company ledger`, `Ratings`, `Definitions` | unit |
| AC-58 | `sidebarWorkspace("#/definitions/extraction/sch_a")` | called | returns the `argus` workspace | unit |
| AC-59 | As AC-48, app running, role `approver` | open `#/definitions/extraction` | h1 `Definitions`, tab `Extraction` selected, group headings `Argus`, `R&D Lab`, `Transition` in that order; pill `Transition` reads `Transition 5` | evaluator |
| AC-60 | As AC-59 | click pill `Transition` | exactly 5 rows are listed, all under `Transition` | evaluator |
| AC-61 | As AC-59 | type `alp` in the search box | exactly 1 row is listed: `Alpha` | evaluator |
| AC-62 | As AC-59 | open `Transition rule book` | badge `Read-only` and the text `The rule book schema is read-only; change rule_book.json and sign it.`; no button `Edit fields` or `Release schema` | evaluator |
| AC-63 | As AC-59 | open `Alpha`, `Edit fields`, change one field's instruction to `Use table 4.`, `Save new draft version`, reload `#/definitions/extraction/sch_a` | header `Alpha · schema v2 · draft`; that field carries the tag `changed`; `Changes vs v1` names only that field, with exactly the attribute `extraction_instructions`; `GET /api/extraction/schemas/sch_a` has that field's instruction `Use table 4.` | holdout |
| AC-64 | As AC-59; `Alpha` open in two browser tabs at v1 | save a change in tab 1, then a different change in tab 2 | tab 2 shows `Alpha now has version 2. Reload before saving.`; its edits stay in the form; no version 3 exists | evaluator |
| AC-65 | As AC-59 | `New schema` → `From a preset` `sch_green_lowcarbon`, name `Green copy`, save | `sch_green_copy` v1 opens with header `Green copy · schema v1 · draft`; its field ids are the preset's prefixed with `green_copy_`, in the same order, each at `version` 1 | evaluator |
| AC-66 | AC-65 done | `New schema` → `From a preset` `sch_green_lowcarbon`, name `Green  Copy!` | `A schema with id sch_green_copy exists. Choose another name.`; no new version of `sch_green_copy` | evaluator |
| AC-67 | As AC-59 with model stand-ins (the stand-in answers the draft call with any valid schema) | `New schema`, name `Water use`, `From text`, enter a criteria text, then save the shown draft | the list gains the row `Water use` with `v1 · draft`; `GET /api/extraction/schemas/sch_water_use` answers 200 | evaluator |
| AC-68 | AC-53's schema saved, role `analyst` | open it, `Edit fields`, click the chip `PEM stack` (marked `from graph`) on one field, `Save new draft version` | v3 saved (v2 holds the graph terms); in v3 that field has `PEM stack` in neither `seed_keywords` nor `graph_keywords`; the other fields keep it | evaluator |
| AC-69 | As AC-59 with role `analyst`, `Alpha` v2 draft | open `Release` | text `Approvers release schemas.`; no `Release schema` button | evaluator |
| AC-70 | As AC-59; taxonomy `tax_t` open in the taxonomy library | click `Schema Workbench` | the step chain `Start version`, `Edit`, `Verify`, `Release`, `In use` is shown, with a link `Open in Definitions` to `#/definitions/extraction/sch_tax_t_v1` | evaluator |
| AC-71 | An Argus flow at the schema step with registered schema `sch_a` chosen | look at the step | a link `Edit in Definitions` to `#/definitions/extraction/sch_a` | evaluator |
| AC-72 | Indexed companies: Energy `e1` (2 doc types), `e2` (1), `e3` (1); Materials `m1` (1); Utilities `u1`..`u6` (1 each); no sector `x1` (1); `sch_a` v1 with no routing doc types | `GET /api/extraction/schemas/sch_a/versions/1/trial-sample` | `company_id`s in order `e1`, `m1`, `x1`, `u1`, `e2`, `u2`, `e3`, `u3`, `u4`, `u5` (within a sector, ties by name: `e2` < `e3`, `u1` < … < `u6`) | holdout |
| AC-73 | As AC-72, but every field of `sch_a` v1 routes only to `sustainability_report`, and only `e1` and `u1` have a chunk of that type | the same request | exactly `e1`, `u1`; each has `doc_types` `["sustainability_report"]` | holdout |
| AC-74 | As AC-72 | `GET …/trial-sample?q=U` | exactly `u1` to `u6` in that order | holdout |
| AC-75 | `sch_a` v1 only | `GET /api/extraction/schemas/sch_a/versions/9/trial-sample` | 404, `detail` = `Schema version not found.` | holdout |
| AC-76 | `sch_a` v1 released, v2 draft differing from v1 only in one field's `extraction_instructions`; `e1` and `u1` each have one stored document, indexed with `arp documents index --company <id> --no-embed` | `POST /api/extraction/schemas/sch_a/versions/2/trials` with `{companies: ["e1", "u1"]}` | 200; body `version` 2, `baseline_version` 1, both run ids set; run `run_id` has `params.schema_version` `sch_a:v2`, `params.trial` true; run `baseline_run_id` has `sch_a:v1`, `params.trial` true; both runs' companies are `e1`, `u1` | holdout |
| AC-77 | `sch_a` v1 unreleased only; `e1` indexed | `POST …/versions/1/trials` with `{companies: ["e1"]}` | 200; `baseline_version` null, `baseline_run_id` null; one run created | holdout |
| AC-78 | As AC-76 | `POST …/versions/2/trials` with `{companies: ["e1", "nope"]}` | 400, `detail` = `Unknown company: nope.`; no run created | holdout |
| AC-79 | As AC-76 | `POST …/versions/2/trials` with `{companies: []}`, then with 26 ids | 422 both times | holdout |
| AC-80 | `sch_a` v1, no trial | `GET /api/extraction/schemas/sch_a/versions/1/check-report` | 404, `detail` = `No trial run for this version yet.` | holdout |
| AC-81 | Result rows of 3 companies for field `f`: `c1` found with a grounded citation on page 4; `c2` found, citation not grounded, `route` `review`, `route_reasons` `["below_auto_accept_min"]`; `c3` `not_found` | `check_report(rows, [f])` | `f`: `sample` 3, `found` 2, `cited` 1, `rule_broken` 0, `uncertain` 1 | unit |
| AC-82 | Company `c1` has two rows of `f`, each with a check of outcome `fail` | `check_report` | `f.rule_broken` = 1 | unit |
| AC-83 | Field `f` found in 4 of 10 companies, all cited | `check_report` | `f.warnings` = `["Found in 4 of 10 companies (fewer than 5)."]` | unit |
| AC-84 | Field `f` found in 10 of 10, 7 cited | `check_report` | `f.warnings` = `["Only 7 of 10 found values are cited with a page."]` | unit |
| AC-85 | Field `f` found in 0 of 10 | `check_report` | `f.warnings` = `["Found in 0 of 10 companies (fewer than 5)."]` (no citation warning) | unit |
| AC-86 | AC-76 done and both runs `completed` (model stand-ins) | `GET …/versions/2/check-report` | 200; `state` `done`; `fields` has one entry per field of `sch_a` v2 in schema order, each with `sample` 2 and a non-null `baseline`; `totals.found` = the sum of the fields' `found` | holdout |
| AC-87 | A trial whose baseline run is `failed` | `GET …/check-report` | `state` `failed`; no `fields` key | unit |
| AC-88 | As AC-59 with `Alpha` v1 released and v2 a draft, indexed companies, model stand-ins | `Verify` → remove one proposed company → `Run trial`, wait | the four totals `Found`, `Cited`, `Rule broken`, `Uncertain` and one row per field showing `<found>/<sample>` and `v1 <found>/<sample>` | evaluator |
| AC-89 | `sch_a` v1 released, field `f` `high_risk` true; a non-trial run of `sch_a` v1, item `f` for `e1`: the first reviewer decides `correct` with 41, a second reviewer decides `correct` with 41 (`second_done`) | `GET /api/extraction/schemas/sch_a/reference-cases` | one case `{company_id: e1, field_id: f, period_end: null, value: 41, source: second_review, run_id: <that run>, schema_version: 1, note: null}` | holdout |
| AC-90 | As AC-89 but the run has `params.trial` true | the same request | `[]` | holdout |
| AC-91 | As AC-89 but only the first decision exists (`first_done`) | the same request | `[]` | holdout |
| AC-92 | AC-89 done | `POST …/reference-cases` `{company_id: u1, field_id: f, value: 7}` as analyst, then GET | POST 200; GET lists 2 cases, the `second_review` one first, then `{company_id: u1, field_id: f, value: 7, source: analyst}` | holdout |
| AC-93 | `sch_a` latest version has no field `zz` | `POST …/reference-cases` `{company_id: e1, field_id: zz, value: 1}` | 400, `detail` = `Field zz is not in schema sch_a.`; nothing stored | holdout |
| AC-94 | Cases `(e1, f, 41)`, `(u1, f, 5)` and `(u9, f, 3)`; trial companies `e1`, `u1`; version rows `e1 f 38`; baseline rows `e1 f 41.0` | `compare_reference(cases, ["e1", "u1"], version_rows, baseline_rows)` | `cases` 2, `matched_version` 0, `matched_baseline` 1, `differences` = `[{company_id: e1, field_id: f, expected: 41, version_value: 38, baseline_value: 41.0}, {company_id: u1, field_id: f, expected: 5, version_value: null, baseline_value: null}]` | unit |
| AC-95 | As AC-94 without baseline rows | `compare_reference(cases, ["e1", "u1"], version_rows, None)` | `matched_baseline` null; `differences` has 2 entries (`e1`, `u1`), each with `baseline_value` null | unit |
| AC-95b | Case `(e1, f, 41)`; trial company `e1`; version row `e1 f 41`; no baseline | `compare_reference(cases, ["e1"], version_rows, None)` | `matched_version` 1; `differences` `[]` | unit |
| AC-96 | `sch_a` v1 and v2 released, `sch_ab` v1 released; runs of `sch_a` v1 (trial), `sch_a` v2 (not trial), `sch_ab` v1 | `GET /api/extraction/schemas/sch_a/runs` | exactly the two `sch_a` runs, newest first, with `version` 2 then 1 and `trial` false then true | holdout |
| AC-97 | `sch_a` v2 draft, no trial, role `approver` | `POST /api/extraction/schemas/sch_a/versions/2/release` | 200, `release_flag` true (release needs no report) | holdout |
| AC-98 | As AC-59 with `Alpha` v2 draft and no trial | open `Release` | `No trial run for this version. You can still release.` above the button `Release schema` | evaluator |
| AC-99 | Indexed `e1` with 2 chunks of doc type `10-K` containing `PEM stack` (pages 3 and 9) and 1 chunk containing `stack of PEM cells`; `u1` with none | `POST /api/extraction/preview-hits` `{keywords: ["PEM stack"], company_ids: ["e1", "u1"]}` | 200; `chunks` 2, `companies_with_hits` 1, `companies_without_hits` `["u1"]`; `samples` 2, pages 3 then 9, each `text` at most 300 characters | holdout |
| AC-100 | — | `POST /api/extraction/preview-hits` `{keywords: ["the", "&"], company_ids: ["e1"]}` | 400, `detail` = `Give at least one search term.` | holdout |
| AC-101 | As AC-99 | `POST /api/extraction/preview-hits` with 26 `company_ids` | 422 | holdout |
| AC-102 | AC-53's schema saved; `e1` and `u1` indexed as in AC-99 and the only candidates of its proposed sample; the opened field's search terms are only `PEM stack` (others removed in the editor) and it has no routing doc types | in the field editor click `Preview hits` | `2 passages in 1 of 2 companies`, `u1` listed without hits, 2 samples shown | evaluator |
| AC-103 | Schema `sch_tax_ghost_v1` saved; no taxonomy `tax_ghost` exists | `GET /api/extraction/schemas/overview` | its row has `workspace` `Argus` | holdout |
| AC-104 | As AC-53, but `sch_tax_g_v1` v1 was generated without graph terms and released | `POST /api/taxonomies/tax_g/versions/1/schema?graph_terms=true` | 200, body `version` 2; every `act_e` field has field `version` 2 and the graph keywords; v1 is unchanged | holdout |
| AC-105 | Ratified taxonomy `tax_n` v1 with no theme graph | `POST /api/taxonomies/tax_n/versions/1/schema?graph_terms=true` | 200; every field has `graph_keywords` `[]`; the body equals the request without `graph_terms` | holdout |
| AC-106 | AC-104's v1 state (released, no graph terms), app running, role `analyst` | open `sch_tax_g_v1` in Definitions, `Start version` → `From the ratified taxonomy with graph terms`, then reload `#/definitions/extraction/sch_tax_g_v1` | header `<name> · schema v2 · draft` and chips marked `from graph` on the `act_e` fields; `GET /api/extraction/schemas/sch_tax_g_v1` has `version` 2 and non-empty `graph_keywords` on the `act_e` fields | holdout |
| AC-107 | As AC-59 with `Alpha` v1 and v2 released (v2 renamed field `f1` to `F1 new`, field version 2) | `Start version` → `From v1`, change field `f2`'s instruction, `Save new draft version` | header `Alpha · schema v3 · draft`; in v3 `f1` has its v1 name at field `version` 3 and `f2` the new instruction | evaluator |
| AC-108 | A trial result row of field `f` for `c1`: `route` `review`, `route_reasons` `["unreleased_version"]` | `check_report` | `f.uncertain` = 0 | unit |
| AC-109 | `sch_a` v1 released with fields `f1`; v2 adds `f2`; a finished trial of v2 with baseline v1 | `GET …/versions/2/check-report` | `f2`'s `baseline` is null; `f1`'s is an object | holdout |
| AC-110 | Case `(e1, f, 41)`; trial company `e1`; version row `e1 f 41`; baseline row `e1 f 40` | `compare_reference` | `matched_version` 1, `matched_baseline` 0; `differences` holds the one case | unit |
| AC-111 | `sch_a` v1 released, field `f` `high_risk` true; a non-trial run with item `f` for `e1` (extracted value 12): both reviewers decide `approve` | `GET /api/extraction/schemas/sch_a/reference-cases` | one case `{company_id: e1, field_id: f, value: 12, source: second_review, schema_version: 1}` | holdout |
| AC-112 | As AC-111 but both reviewers decide `reject` | the same request | `[]` | holdout |
| AC-113 | As AC-59; a version whose fields route only to a doc type no company has a chunk of | open a field, look at `Preview hits` | the button is disabled with `No indexed companies to preview.` | evaluator |
| AC-114 | AC-88 done | click `Run again` | `Trial running on <n> companies.` shows; after the runs end the report refreshes on its own within 10 s with a newer trial | evaluator |
| AC-115 | AC-88 done with one analyst reference case for a sample company | look at `Verify` | the line reads `Reference cases: 1. v2 matches <m>, v1 matches <k>.` with numbers 0 or 1 | evaluator |
| AC-115b | `Alpha` v1 and v2 both unreleased, one analyst reference case for a sample company, a finished trial of v2 | look at `Verify` | the line reads `Reference cases: 1. v2 matches <m>.` | evaluator |
| AC-116 | AC-88 done with at least one warning | open `Release` as approver | the warnings are listed above `Release schema` | evaluator |
| AC-117 | AC-88 done | open `In use` | the two trial runs are listed with version, `trial`, status and date, newest first | evaluator |
| AC-118 | As AC-48, app running, role `analyst` | open `#/definitions/extraction`, `New schema`, name `Green copy`, `From a preset` `sch_green_lowcarbon`, save, reload the page | the list shows `Green copy` with `v1 · draft`; `GET /api/extraction/schemas/overview` has a row `sch_green_copy` | holdout |
| AC-119 | As AC-48 with `sch_a` v1 released, v2 draft, `e1` and `u1` as in AC-76, model stand-ins, role `analyst` | open `#/definitions/extraction/sch_a`, `Verify`, `Run trial`, wait for `done`, reload | the report shows the totals and one row per field of v2; `GET …/versions/2/check-report` has `state` `done` and the same `trial_id` | holdout |
| AC-120 | As AC-72, but `sch_a` v1's only field has no `document_routing` and `source_doc_types` `["sustainability_report"]`; only `e1` and `u1` have a chunk of that type | `GET …/trial-sample` | exactly `e1`, `u1` | holdout |
| AC-121 | AC-65 done | open `Green copy`, `Edit fields`, change one field's instruction, `Save new draft version` | header `Green copy · schema v2 · draft`; `sch_green_lowcarbon` v1 is unchanged (`GET` shows its old instruction) | evaluator |
| AC-122 | As AC-59 | `New schema`, name `Beta`, `Copy a schema` `Alpha` v1 | `sch_beta` v1 opens; its fields are `Alpha` v1's with ids prefixed `beta_`, same names and instructions | evaluator |
| AC-123 | As AC-59 | open `Alpha` at v1 | no field carries a `new` or `changed` tag and there is no `Changes vs` block | evaluator |
| AC-124 | As AC-59 | type `sch_tr` in the search box | only rows under `Transition` are listed | evaluator |
| AC-125 | As AC-76, role `viewer` | `POST …/versions/2/trials` with `{companies: ["e1"]}` | 403; no run created | holdout |
| AC-126 | `sch_a` v1 released, v2 draft, app running, role `approver` | open `#/definitions/extraction/sch_a`, `Release`, `Release schema`, confirm, reload | header `Alpha · schema v2 · released` and `Released by approver1 on <today>`; `GET /api/extraction/schemas/overview` row `sch_a` has `state` `released` | holdout |
| AC-127 | `check_report` rows: `c1` has a row of `f1` only, `c2` rows of `f1` and `f2` | `check_report(rows, [f1, f2])` | `f1.sample` 2, `f2.sample` 1 | unit |
| AC-128 | `SchemaWorkbench` mounted with a schema id that has no stored version | render | the text `No version of <schema_id> yet.` | unit |
| AC-129 | As AC-72, but `sch_a` v1 field 1 routes to `sustainability_report` and field 2 has no doc types | `GET …/trial-sample` | the AC-72 list | holdout |
| AC-130 | A trial row of `f` for `c1`: `route` `review`, `route_reasons` `["unreleased_version", "first_audit_pending"]` | `check_report` | `f.uncertain` = 0 | unit |
| AC-131 | AC-65 done | read `sch_green_copy` v1 | every non-null `check_config.part_of` starts with `green_copy_` | holdout |
| AC-132 | As AC-76 | `POST …/versions/2/trials` with `{companies: ["00000000-0000-0000-0000-000000000000"]}` | 400, `detail` = `Unknown company: 00000000-0000-0000-0000-000000000000.` | holdout |
| AC-133 | As AC-99 | `POST /api/extraction/preview-hits` `{keywords: ["PEM stack"], company_ids: ["e1", "nope"]}` | 200; `companies_without_hits` `["nope"]` | holdout |
| AC-134 | AC-89 done, role `viewer` | `POST /api/extraction/schemas/sch_a/reference-cases` `{company_id: e1, field_id: f, value: 1}` | 403; GET still lists one case | holdout |
| AC-135 | As AC-88 while the trial runs | open `Release` | `Trial running on <n> companies.` above `Release schema` | evaluator |
| AC-136 | Stepper step 4 after the swap, approver, schema version a draft | look at step 4 | a `Release schema` button is visible without opening another step | evaluator |

Must not change: save without `base_version` (AC-6), the not-released refusal (AC-11), the Argus newest-version rule for
unpinned choices (AC-16), routing with document types (AC-23), approver-only release (AC-24), `field_for` (AC-37), the
theme-run gate without `schema_version` (AC-40), evidence keywords with the funnel off (AC-41). Amendment 1: built-ins
stay unchanged by `graph_keywords` (AC-52), the taxonomy schema endpoint without `graph_terms` (AC-56), release without
a report (AC-97), slice 1's workbench rows AC-25, AC-42, AC-43 keep holding inside `SchemaWorkbench`, and spec
`rd-lab-stepper`'s step-4 rows AC-19, AC-20, AC-21, AC-34 keep holding after the swap to `SchemaWorkbench`.

Earlier rows superseded: none. The Holdout rows of specs that start Argus or theme runs with `datapoint_schema` stay
valid: `datapoint_schema` still works.
