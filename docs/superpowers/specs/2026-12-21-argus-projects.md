# Argus projects: four projects on the standard Argus process, each with its own schema, rules and workbench

Status: Approved 2026-12-21 (self-approved after spec-critic rounds 1 and 2, 40 findings fixed)
Slug: `argus-projects`
Risk: slice 1 is `risk:high` (one Alembic revision, the table `projects`): the owner merges it himself. Slices 2 to 6 are
`risk:normal`. No new dependency, no change to auth.
Size: `L`, six slices, one PR each. Each PR says `Spec: argus-projects` and a `Rows:` line with the rows of its slice and
of every slice already on `main`.
Basis: the owner's minimal plan of 2026-12-21 (thread "Plan company-wide Argus rollout"), v2 `main` 249f4a66. Deadline for
the core (slices 1 to 6): Tue 2026-12-22 12:00 Berlin.

## Summary

Argus today runs one process for everything: Companies, Documents, What to extract, Settings, Runs, Review. The company-wide
rollout needs four teams to run that same process with their own universe, schema, settings and rules: **Proxy USA**,
**ESG**, **Green Bonds** and **Themes**. A *project* is configuration on top of the standard process, not a new process.
It says which companies, which document kinds, which settings differ from the default profile, **its own copy of a schema
with its own rules**, and which review rules apply. Every run started from a project carries the project id. Argus gets a
**Projects** group in its list pane with, per project, an overview, one results table, settings, rules, runs, review and a
workbench. The workbench dry-runs a changed setup (settings, rules, review rules) against the current one on 3 to 5
companies, side by side, and "adopt" makes the candidate the project's.

What is cut (later specs): re-checking stored values when a rule changes, add-ons (a project's extra schema, document kind or
export), the calibration agent, a per-project schedule, own work objects per project (meetings, bond pages), cross-document
rules, a project create or delete, a severity floor per check (no check fails below `warn` today).

## Decisions taken

The four design cards were answered by the owner on 2026-12-21 (22:41 to 22:43 Berlin). Decisions 1 to 4 are his.

1. **Storage: an own Postgres table `projects`.** One Alembic revision after the head on `main` (`0037_fk_indexes` today; the
   builder takes the head at the time, one head only), idempotent (`if_not_exists`, existence guards), with the four rows
   inserted by `INSERT ... ON CONFLICT (project_id) DO NOTHING`. Columns: `project_id` text primary key, `name` text not
   null, `universe` jsonb not null default `[]`, `document_kinds` jsonb not null default `[]`, `settings` jsonb not null
   default `{}`, `schema_ref` jsonb null, `source_schema_ref` jsonb null, `review` jsonb not null default
   `{"sample_pct": 0, "always_review_fields": []}`, `rev` integer not null default 1, `updated_at` timestamptz not null,
   `updated_by` text. The ORM class goes into `arp/db/postgres_models.py`; the ORM-versus-migration drift test stays green. A
   change reads the row `FOR UPDATE`, validates, writes and raises `rev` in one transaction.
2. **Page 2 of a project is one shared results table**: companies of the universe by fields of the project's schema.
3. **Every project owns a copy of its schema.** There is no shared schema with project overrides. The project's rules are the
   rules inside its own schema, which is versioned in the schema registry like any other and edited on the project's Rules
   page. Fields of the same meaning may drift apart between projects; that is accepted.
4. **A rule change applies to new runs only.** Stored values are not re-checked; each keeps the schema version it was
   extracted and checked under, and the results table shows it (`schema_version`). The rule hit counts per rule (for the
   later calibration agent) are not part of this spec.
5. **A project is a deviation from the default profile** (today `Standard`, cost limit 25), using the existing
   `ProfileOverrides`. `settings` is stored whole: a `PATCH` with `settings` replaces the stored object and keys that are
   missing become null. The Settings page heads the comparison column with the default profile's name.
6. **Dry runs are two ordinary trial runs** (a real run with `trial=True`, started like `schema_trials` does with
   `company_refs`), one per variant. The "3 to 5 documents" of the plan are the indexed documents of 3 to 5 universe
   companies; a company without any indexed document is a 422 `<name> has no indexed documents.`. A dry run is stored in
   `app_documents`, namespace `argus_workbench`, key = `workbench_id`; `store_trial` is not used. Because a trial run sends
   every value to review, the dry run's rows show the route the value would have in a released run: the routing step
   (`route()` and the derived-field step) is re-run on the stored rows as for a released run (`trial=False`, field status
   treated as released), then the variant's review rules. A row is the field's latest `period_end` for the company.
   `partially_completed` counts as `done` (the failures are in `counts.failed`); a run in which every company errored, or a
   cancelled run, makes the dry run `failed`. Dry runs are excluded from a project's `runs` and `open_review` counts and from
   `GET /api/review/items?project=`, but listed by `GET /api/argus/runs?project=` with `workbench_id` set.
7. **A candidate with changed rules is a draft version.** Variant B with `rules` saves the candidate as the next version of
   the project's schema, unreleased and not used by the project; the trial runs of A and B use `schema_ref` to the two
   versions. The draft is saved with the changed fields in status `draft` (their `version` = previous + 1) and their first
   audits already carried over; the registry's conflict check ignores draft fields, so an abandoned draft never blocks a later
   save. The new version number is the latest + 1 and may skip numbers. Adopting releases that version (like slice 2's rules
   save) and sets the project's `schema_ref` to it. A dry run that is never adopted leaves its draft in the registry.
8. **Adopt** is refused with 409 `The project changed since this dry run.` when the project's `rev` differs from the `rev` it
   had when the dry run started, unless the project already equals variant B (then 200 and `rev` unchanged). Adopting
   variant B replaces `settings` and `review`, moves `schema_ref` to B's version when B has rules, and raises `rev` by 1.
9. **Roles:** reading needs a signed-in user, every write needs `analyst`, as in the rest of Argus. This includes releasing a
   project's schema and carrying first audits over: an analyst can therefore loosen a check of the project's own schema and
   have values auto-accepted. That is deliberate (the rules are the project's); the owner can require `approver` for the rules
   save and adopt by one word.
10. **New code** goes in `backend/arp/domains/argus/projects/` (models, store, schema copy, review rules, workbench) with its
    API router in `backend/arp/api/routers/argus_projects.py`. No legacy package imports `arp.domains.argus.projects`; the
    review post-step lives in `arp/extraction/project_review.py` and takes plain values. `arch_guard.py --strict` stays green.
11. **Schemas the code binds by id** (the plan preset, the transition plan schema and the rule-book schema; the builder lists
    them from the constants in `projects/schema_copy.py`) cannot be copied: 422 `This schema cannot be copied.`; the picker
    leaves them out. A source field id with a colon cannot be prefixed and is the same 422.
12. **Order of work:** slice 1 pushes `projects/model.py`, `projects/store.py` and the migration as its first commit within
    about 45 minutes, so slices 2, 3 and 5 can start from that branch. Slice 1 is `risk:high`: no agent merges it, and slices
    2, 3 and 5 wait on `main` for it; the owner is asked to merge it first.

Slice 1 also rewords the line "Projects" in the "Removed in v2" list of `AGENTS.md` to "the old Projects page", so a reviewer
does not read this spec as bringing it back.

## The Project (a row of `projects`)

```text
Project
  project_id: str                       # proxy-usa | esg | green-bonds | themes
  name: str                             # 1..60 characters
  universe: list[str]                   # registry company ids (companies.id); [] at first
  document_kinds: list[DocType]         # which document kinds the project fetches; [] at first
  settings: ProfileOverrides            # deviations from the default profile; every key null at first
  schema_ref: SchemaRef | null          # the project's own schema and the version runs use; null until copied
  source_schema_ref: SchemaRef | null   # what it was copied from
  review: ReviewRules                   # {"sample_pct": 0, "always_review_fields": []} at first
  rev: int                              # starts at 1; +1 whenever settings, schema_ref or review change

ReviewRules
  sample_pct: float                     # 0..100: share of would-be auto-accepted values sent to review anyway
  always_review_fields: list[field_id]  # these fields are never auto-accepted (must be fields of the project's schema)
```

**The schema copy** (`POST /api/argus/projects/{id}/schema`, body `{"from": SchemaRef}`; the source is a stored, released
version). The copy is a new schema in the registry: `schema_id` = `<project_id>__<source schema_id>`, version 1, name
`<project name>: <source name>`. Every field gets a new `field_id` = `<project_id with - as _>__<old field_id>`, version 1,
and every reference to a field id inside the schema is rewritten to the new ids (rules, `check_config` `part_of`, `sum_of`,
`le_of`, `sum_target_field`, `ratio_of`, `derived_rule`, `planned_field_id`). Everything else is copied unchanged, so the copy
behaves like the source. The copy is released at once (`release_flag` true, fields `released`, `released_by` the caller), and
a field's first audit is carried over from the source field's version when that passed (`audited_by` = `copied from
<source schema_id>`), so copied values are not all sent to review. A project that already has a `schema_ref` answers 409
`This project already has its schema.`. Source not stored → 422; source not released → 422 `Release this version first.`.

**Rules save** (`PUT /api/argus/projects/{id}/schema/rules`, slice 2). Body `{"fields": {field_id: {"check_config":
CheckConfig | null, "auto_accept_min": float | null, "rules": list[FieldRule] | null}}}`; a `null` key keeps the field's
value; the given keys of `check_config` are merged over the stored ones, and an explicit null clears a key. A save that
changes nothing answers 200 and changes neither `schema_ref` nor `rev`. Otherwise it creates the next version of the project's schema with those changes (changed fields get `version` +1), validated by
the schema's own validators (`rule_id` unique across the schema, rule inputs exist; the router answers 422 for them), releases it, carries every changed
field's first audit over from its previous version (`audited_by` `<user id> (rules edit)`), sets `schema_ref` to the new
version and raises `rev` by 1. Only these three keys can change here; field names, definitions and extraction instructions
are edited in the existing schema editor, which is not part of this spec.

**What a project flow records.** `ArgusFlow` gets `project_id: str | None = None` and `doc_types: list[DocType] = []` (from the
project's `document_kinds`; `POST /api/argus/flows/{id}/documents/find` passes `flow.doc_types or None` to
`create_discovery_run`). `POST /api/argus/projects/{id}/flows` fills a flow from the project: every universe company, indexed or not (keyed by
`universe_key`; `company_refs` is for dry runs only), `schema_choice` = the project's `schema_ref` pinned, `settings.profile`
= the default profile's name, `settings.overrides` = the project's `settings`, and `ArgusFlow.project_rev` and
`ArgusFlow.project_review` = the project's `rev` and `review` at that moment. `RunParams` (`arp/argus/profiles.py`) gets an optional `project: ProjectParams`, flattened by
`api/routers/extraction.py` into the manifest `params` as `project_id`, `project_rev`, `project_review` (the `ReviewRules`),
`workbench_id` and `variant`, each omitted when null. The router adds it from the flow's `project_id`, `project_rev` and
`project_review`. A later change of the project never changes an existing
run's `params`.

**Review rules at routing.** `route()` itself is unchanged. `_extract_company` (`extraction/pipeline.py`) gets optional `project_review` and `run_id`,
passed by `_worker` in `execute_extraction_run` from the manifest `params` (other callers pass nothing). The post-step runs once
over all rows after `_route_and_derive`, so sampling an input never changes a derived field; `company_id` is the run's
`CompanyRef.company_id`. Rows routed `auto_accept` with reason `not_applicable_by_rule` are never sampled. The post-step
keeps the route unless it is `auto_accept` and the run has `project_review`: then a field in `always_review_fields` becomes
`review` with reason `project_always_review`, and otherwise a value whose hash
`int(sha256(f"{run_id}:{company_id}:{field_id}").hexdigest()[:8], 16) % 10000` is below `sample_pct * 100` becomes `review`
with reason `project_sample`. Held values and values that were already `review` are not touched.

## API (all under `/api/argus/projects`; reading needs a signed-in user)

| Method and path | Role | Does |
|---|---|---|
| `GET /api/argus/projects` | user | `{"projects": [ProjectSummary]}` in the order proxy-usa, esg, green-bonds, themes. `ProjectSummary`: `project_id`, `name`, `runs`, `open_review`, `companies`, `covered`, `rev`. |
| `GET /api/argus/projects/{id}` | user | the `Project`; 404 for an unknown id |
| `PATCH /api/argus/projects/{id}` | analyst | any of `name`, `universe`, `document_kinds`, `settings`; validated; `rev` +1 only when `settings` changed |
| `POST /api/argus/projects/{id}/schema` | analyst | the schema copy above; returns the `Project` |
| `PUT /api/argus/projects/{id}/schema/rules` | analyst | rules save above (slice 2); returns the `Project` |
| `PUT /api/argus/projects/{id}/review-rules` | analyst | replaces `review` (validated); `rev` +1; returns the `Project` (slice 2) |
| `GET /api/argus/projects/{id}/results` | user | `{"year", "fields": [{field_id, name, unit}], "rows": [{company_id, name, values: {field_id: {value, unit, status, needs_review, schema_version}}}]}` for the universe and the fields of the project's schema. Built on `arp/argus/ledger_grid.py`: `year` is the grid's default year, `status` the grid's cell status, `needs_review` is `status == "needs_you"`, `schema_version` the integer version of the schema of the run in the cell's `run_id` (also for a reused value; the manifest holds it as `<id>:v<n>`); registry ids map to the grid's keys through `universe_key`; the grid is built with the project's fields and universe and no company cap, and `year` is the default year of that grid. Values from any non-trial run count |
| `POST /api/argus/projects/{id}/flows` | analyst | 201: an `ArgusFlow` prefilled from the project |
| `POST /api/argus/projects/{id}/workbench` | analyst | body `{"companies": [registry ids, 3 to 5, all in the universe], "variant": {"settings": ProfileOverrides \| null, "rules": {"fields": ...} \| null, "review": ReviewRules \| null}}`. Variant A is the project as stored; variant B is the project with `settings` keys merged over the stored ones, `review` replaced when given, and `rules` (the body of the rules save) saved as a draft version (decision 7). 202 `{"workbench_id", "status": "running"}` (slice 5) |
| `GET /api/argus/projects/{id}/workbench/{wid}` | user | the dry run: `status` `running` \| `done` \| `failed` (a run failed, was cancelled or did not start), `variants`, `rows` (slice 5) |
| `POST /api/argus/projects/{id}/workbench/{wid}/adopt` | analyst | body `{"variant": "B"}` (slice 5) |

`ProjectSummary.runs` counts the rows of `GET /api/argus/runs?project={id}` without dry runs (a batch counts once).
`open_review` is the number of items of `GET /api/review/items?project={id}`, dry runs excluded. `covered` is the number of
universe companies with at least one non-null stored value (from any non-trial run) for a field of the project's schema.

Existing endpoints that change: `GET /api/argus/runs` gets `?project=<id>`; every run row gets `project_id` and `workbench_id`
(both `null` when absent); `GET /api/review/items` gets `?project=<id>`; `ArgusFlow` gets `project_id` and `doc_types`. Both
generated API files are regenerated in every slice that changes a model.

## Slices

| # | Slice | Needs | Builder files |
|---|---|---|---|
| 1 | **Backend core (P1).** Table and migration, store, seeding, GET, PATCH, schema copy, flows endpoint, `project_id` and `doc_types` on flows, `project` in `RunParams` and the manifest params, run and review filters, summary, results. | none | `migrations/versions/`, `db/postgres_models.py`, `arp/domains/argus/projects/`, `api/routers/argus_projects.py`, `argus/flows.py`, `argus/profiles.py`, `argus/run_list.py`, `api/routers/argus.py`, `api/routers/extraction.py`, `api/routers/review.py` |
| 2 | **Backend rules (R1, R2).** Rules save, review-rules endpoint, review post-step in routing, params snapshot. | 1 | `projects/`, `extraction/project_review.py`, `extraction/pipeline.py`, `api/routers/argus_projects.py` |
| 3 | **Frontend project shell (P2).** List pane group, overview, results, settings, project Runs and Review. | 1 | `features/argus`, `App.tsx`, `components/argus_workbench/ArgusMeridianLeftPane.tsx`, `ArgusMeridianShell.tsx`, `pages/ArgusProject*.tsx`, `lib/argusProjects.ts`, `lib/sidebar.ts` |
| 4 | **Frontend rules page (R1, R2 UI).** | 2, 3 | `pages/ArgusProjectRules.tsx`, `components/RuleEditor.tsx` reused |
| 5 | **Backend workbench (W1).** Dry run of two variants, rows, adopt. | 1, 2 | `projects/workbench.py`, the router |
| 6 | **Frontend workbench (W2).** | 3, 5 | `pages/ArgusProjectWorkbench.tsx` |

## Screens (slices 3, 4 and 6)

Built from the look of the current Argus pages: `ScreenHead`, `plain-table`, `wb-chips`, dot stepper, the context panel for
details, Marine dark and Schneeweiß light (`DESIGN.md`); amber only for "needs a person". No framed cards.

- **Routes.** `projects` joins `ARGUS_SCREENS` (`lib/sidebar.ts`). `#/argus/projects/<id>` overview, and `/results`,
  `/settings`, `/rules`, `/runs`, `/review`, `/workbench` below it. `#/argus/projects` opens the first project.
- **List pane.** Argus' left pane gets a group `Projects` (aria-label `Projects`) above the existing screen links, with one
  link per project in the fixed order; a project with open review items shows an amber count. Existing links stay.
- **Project head.** Name as the screen head, then a row of links `Overview Results Settings Rules Runs Review Workbench`.
- **Overview.** Key figures `Runs`, `Needs you`, `Coverage` (`covered of companies`); a `Start extraction` button; the five
  newest runs of the project; a `Needs you` link to the project's Review.
- **Results.** The table of `GET .../results`; a cell that needs review is amber; the cell's schema version is its tooltip
  and shows in the context panel. Empty: `No values yet. Start an extraction.`
- **Settings.** Sections `Companies` (picker over the registry, saved as `universe`), `Document kinds`, `Extraction
  settings`. The last is a table `Setting | <default profile name> | This project`: the profile value is dimmed, a deviating
  value is marked `Deviates`, each row has `Reset to standard`; `Save` calls PATCH. The project's schema has its own step on
  the Rules page.
- **Rules.** Without a schema: `Copy a schema` with a picker over released schema versions (`POST .../schema`). With one:
  the schema name and `Rules version <schema version>`; per field of the project's schema a row with its `check_config`
  keys (min, max, non-negative, prior-change, cross-source tolerance, sum tolerance), `auto_accept_min` and its rules
  (existing rule editor); `Save rules` calls the rules save. Below: `Review rules` with `Sample of automatically accepted
  values` (percent) and `Fields that are always reviewed`. Head: `Own schema`.
- **Runs and Review.** The existing Runs and Review pages with the project filter fixed; the head shows the project name.
- **Workbench.** Pick 3 to 5 universe companies; set the candidate (settings and review rules as on Settings and Rules, and
  field changes as on Rules); `Run dry run`; a progress line; then a table `Company | Field | Current | Candidate` with
  differing rows marked `differs`, cost and counts per variant, and `Adopt candidate`.

## Acceptance

Slice column: the slice that makes the row pass; it must hold on every later slice. "Standard run" means a run started
without a project, as today. Backend `holdout` rows use a stand-in extractor (no model call), a released schema whose fields
passed their first audit, grounded answers with confidence 0.99 and one uploaded, kept file per company, so a value that
passes every check is `auto_accept`. "Source schema" is a stored, released schema version with at least the field `f1`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | a database migrated with `arp db upgrade` | `GET /api/argus/projects` | 200; `projects` has exactly 4 entries with `project_id` `proxy-usa`, `esg`, `green-bonds`, `themes` in this order and `name` `Proxy USA`, `ESG`, `Green Bonds`, `Themes`; each has `runs` 0, `open_review` 0, `companies` 0, `covered` 0, `rev` 1 | holdout |
| AC-2 | 1 | a migrated database | `GET /api/argus/projects/esg` | 200; `universe` `[]`, `document_kinds` `[]`, every key of `settings` null, `schema_ref` null, `source_schema_ref` null, `review` `{"sample_pct": 0, "always_review_fields": []}`, `rev` 1 | holdout |
| AC-3 | 1 | any state | `GET /api/argus/projects/nope` | 404 | holdout |
| AC-4 | 1 | an analyst; two registry company ids; `document_kinds` `["10-K", "DEF-14A"]` | `PATCH /api/argus/projects/esg` with `universe` and `document_kinds` | 200; a following GET returns both values; `rev` is still 1 | holdout |
| AC-5 | 1 | an analyst | `PATCH` with `settings` `{"cost_limit_usd": 10}` | 200; GET shows `settings.cost_limit_usd` 10 and `rev` 2 | holdout |
| AC-6 | 1 | `esg` with `settings` `{"cost_limit_usd": 10}` | `PATCH` with `settings` `{"mode": "max"}` | `settings.mode` is `max` and `settings.cost_limit_usd` is null | holdout |
| AC-7 | 1 | a signed-in viewer (below analyst) | any `PATCH`, `PUT` or `POST` on a project | 403 and the project is unchanged | holdout |
| AC-8 | 1 | an analyst | `PATCH` with a `document_kinds` value that is not a `DocType`; with a `universe` id that is not in the registry | 422 for each of the two calls; the project is unchanged | holdout |
| AC-9 | 1 | an analyst | `PATCH` with `settings` `{"cost_limit_usd": 0}` | 422; the project is unchanged | unit |
| AC-10 | 1 | a source schema; `esg` without a schema | `POST /api/argus/projects/esg/schema` with `{"from": <source>}` | 200; `schema_ref` has `schema_id` `esg__<source schema_id>` and `version` 1; `source_schema_ref` is the source; `rev` 2; `GET /api/extraction/schemas/{schema_id}` returns a released schema (`release_flag` true) whose field ids are all `esg__` followed by the source field ids and whose field count equals the source's | holdout |
| AC-11 | 1 | the copy of AC-10 of a source whose field `f2` has `check_config.sum_of` `["f1"]` and a rule reading `f1` | read the copy | `f2`'s `sum_of` is `["esg__f1"]` and the rule reads `esg__f1`; the source schema version is unchanged | unit |
| AC-12 | 1 | the copy of AC-10 | `SchemaRegistry.quality("esg__f1", 1)` | `first_audit_passed` true and `audited_by` `copied from <source schema_id>` | unit |
| AC-13 | 1 | `esg` already has a schema | `POST .../schema` again | 409 with detail `This project already has its schema.` | holdout |
| AC-14 | 1 | an unreleased stored version; a schema id that is not stored | `POST .../schema` with each | 422 with detail `Release this version first.`; 422 | holdout |
| AC-80 | 1 | the transition plan schema, released | `POST .../schema` with it | 422 with detail `This schema cannot be copied.` | holdout |
| AC-15 | 1 | `esg` without a schema | `POST /api/argus/projects/esg/flows` | 409 with detail `Copy a schema first.` | holdout |
| AC-16 | 1 | `esg` with a schema and `universe` `[]` | `POST .../flows` | 409 with detail `Choose companies first.` | holdout |
| AC-17 | 1 | `esg` with 2 universe companies (one without an indexed document), a copied schema, `document_kinds` `["10-K"]` and `settings` `{"cost_limit_usd": 10}` | `POST .../flows` | 201; the flow has `project_id` `esg`, the 2 companies, `schema_choice` with the project's `schema_id` and `version` and `pinned` true, `settings.profile` equal to the default profile's name (`Standard`), `settings.overrides.cost_limit_usd` 10, `doc_types` `["10-K"]`, `started_from` `Saved universe` | holdout |
| AC-18 | 1 | the flow of AC-17, files kept in step 2 | the flow is started (`POST /api/argus/flows/{id}/start`) | the run's manifest `params.project_id` is `esg`, `params.project_rev` equals the project's `rev` when the flow was created, `params.cost_limit_usd` is 10 and `params.schema_version` is the project's schema at its version | holdout |
| AC-19 | 1 | a flow without a project | it is started | the run starts as on `main` (a pinned choice by reference, any other by body) and `params` has no key that starts with `project_` | holdout |
| AC-20 | 1 | one project run and one standard run | `GET /api/argus/runs?project=esg` | only the project run is listed; every row has `project_id`; without `?project` both are listed and the standard run has `project_id` null | holdout |
| AC-21 | 1 | a batch whose runs carry `project_id` `esg` | `GET /api/argus/runs?project=esg`, then `?project=themes` | the batch appears once, as one row; the second list does not contain it | unit |
| AC-22 | 1 | open review items in an `esg` run and in a standard run | `GET /api/review/items?project=esg` | only the `esg` run's items; without `?project` all items | holdout |
| AC-23 | 1 | `esg` with 3 universe companies, values from a non-trial run stored for 2 of them in a field of its schema, one `esg` run, one open review item | `GET /api/argus/projects` | the `esg` entry has `runs` 1, `open_review` 1, `companies` 3, `covered` 2 | holdout |
| AC-24 | 1 | `esg` with three universe companies and a copied schema, values stored for the first two | `GET /api/argus/projects/esg/results` | `year` is the grid's default year; `fields` lists the project's schema fields in schema order; `rows` has the three companies in universe order; each value cell has `value`, `unit`, `status`, `needs_review` (true exactly when `status` is `needs_you`) and `schema_version` (the version of the run it came from); the third company has `values` `{}` | holdout |
| AC-25 | 1 | any sequence of `PATCH`, `POST schema`, `PUT` and adopt calls | after each call | `rev` never decreases, rises by exactly 1 when `settings`, `schema_ref` or `review` changed, and does not change otherwise | unit (state model `P1: a project's rev only rises, by one per change of settings, schema or review`) |
| AC-26 | 1 | a database at head | `arp db upgrade` is run a second time, then `arp db current` | no error; table `projects` still has exactly 4 rows; `arp db current` prints one head | unit |
| AC-27 | 1 | an old stored flow without `project_id` | `GET /api/argus/flows/{id}` | 200 and `project_id` null | unit |
| AC-28 | 2 | `esg` with a copied schema whose field `esg__f1` has `check_config.min_value` 0 and `max_value` 100 | `PUT .../schema/rules` with `{"fields": {"esg__f1": {"check_config": {"max_value": 80}}}}` | 200; `schema_ref.version` is 2; `rev` +1; `GET /api/extraction/schemas/{schema_id}` version 2 is released, its `esg__f1` has `check_config.max_value` 80, `min_value` 0 and `version` 2, and version 1 still has 100 | holdout |
| AC-81 | 2 | the same | the same call twice | the second answers 200, `schema_ref.version` stays 2 and `rev` is unchanged | holdout |
| AC-82 | 2 | a draft version 3 with `esg__f1` max 70 saved by a dry run and not adopted | `PUT .../schema/rules` with `esg__f1` max 60, then with a change to `esg__f2` only | 200 for both; `schema_ref.version` is 4, then 5 | unit |
| AC-29 | 2 | the same | the same call with a field id the schema does not have; with a rule whose `rule_id` repeats; with a rule reading a field id the schema does not have | 422 for each; `schema_ref.version` is still 1 | holdout |
| AC-30 | 2 | `esg` without a schema | `PUT .../schema/rules` | 409 with detail `Copy a schema first.` | holdout |
| AC-31 | 2 | the rules save of AC-28 | `SchemaRegistry.quality("esg__f1", 2)` | `first_audit_passed` true and `audited_by` ends with `(rules edit)` | unit |
| AC-32 | 2 | `esg` at schema version 2 (max 80) and a stand-in extractor that returns 90 for `esg__f1`; a standard run on the source schema (max 100) with the same answer | both runs finish | in the project run the value's route is `review` and its `route_reasons` contain `check:plausibility.range`; in the standard run it is `auto_accept` | holdout |
| AC-33 | 2 | a run started at project schema version 1; the project then saved rules (version 2) | read the run's `params.schema_version` and the project's results | the run keeps version 1 and its values show `schema_version` 1 in the results table; a run started afterwards has version 2 | holdout |
| AC-34 | 2 | `sample_pct` 100 | the project's run finishes | every found value that would be `auto_accept` has route `review` and `route_reasons` `["project_sample"]`; a row auto-accepted as `not_applicable_by_rule` is unchanged | holdout |
| AC-35 | 2 | `sample_pct` 0 and `always_review_fields` `[]` | the same run | no value has reason `project_sample` or `project_always_review` | holdout |
| AC-36 | 2 | `sample_pct` 50 and 200 would-be auto-accepted values | the run is routed twice | both times the same values are sampled, and between 70 and 130 of the 200 | unit |
| AC-37 | 2 | `always_review_fields` `["esg__f1"]`, `sample_pct` 0, a derived field computed from `esg__f1` | a run whose `esg__f1` value passes every check | `esg__f1` has route `review` and `route_reasons` `["project_always_review"]`; the other fields, the derived one included, stay `auto_accept` | holdout |
| AC-38 | 2 | any review rules | a value routed `hold`, and one routed `review` for another reason | route and reasons are exactly as without project review rules | unit |
| AC-39 | 2 | `PUT .../review-rules` with `sample_pct` 101, or -1, or an `always_review_fields` id not in the project's schema | | 422 each; the project is unchanged | unit |
| AC-40 | 2 | a run started at `rev` 3 | the project's review rules are changed afterwards | the run's `params.project_rev` is still 3 and `params.project_review` is what it was at start | holdout |
| AC-41 | 2 | a standard run | every value is routed | results equal those on `main` before this spec (the existing routing tests pass unchanged) | unit |
| AC-42 | 3 | any state; the Argus list pane (`ArgusMeridianLeftPane`) | open `#/argus` | the list pane has a group with `aria-label` `Projects` and four links named `Proxy USA`, `ESG`, `Green Bonds`, `Themes` in that order; the existing Argus links are still there | holdout |
| AC-43 | 3 | `esg` has open review items | open `#/argus` | the `ESG` link shows the count of `open_review` | holdout |
| AC-44 | 3 | demo pack; `esg` with two companies, a copied schema and one run | open `#/argus/projects/esg` | the head reads `ESG`; the key figures read `Runs` 1, `Needs you` with the open count, `Coverage` `<covered> of 2`; a `Start extraction` button; the run is listed | holdout |
| AC-45 | 3 | the same project | click `Start extraction` | the address becomes `#/argus/<flow id>/1` and step 1 lists the project's two companies | holdout |
| AC-46 | 3 | a project without a schema | open its overview | `Start extraction` is disabled and the text `Copy a schema first.` is shown | holdout |
| AC-47 | 3 | the project settings page, default profile `Standard` | set `Cost limit` to 10, click `Save`, reload | the row `Cost limit` in the column headed `Standard` shows `25`, and in the column `This project` `10` and `Deviates` | holdout |
| AC-48 | 3 | the same page with that deviation | click `Reset to standard` on the row, `Save`, reload | the row shows no deviation | holdout |
| AC-49 | 3 | the project settings page | pick two companies and the document kind `10-K`, click `Save`, reload | the same companies and kind are shown | holdout |
| AC-50 | 3 | `esg` has stored values | open `#/argus/projects/esg/results` | the table has one column per field of the project's schema and one row per universe company; a value that needs review is amber | holdout |
| AC-51 | 3 | `esg` has a universe and a schema but no stored value | open `#/argus/projects/esg/results` | the text `No values yet. Start an extraction.` shows | holdout |
| AC-52 | 3 | one `esg` run and one standard run | open `#/argus/projects/esg/runs`, then `#/argus/projects/esg/review` | Runs lists only the `esg` run; Review lists only `esg` items; the head names the project | holdout |
| AC-53 | 3 | demo pack, stand-in extractor, project `esg` with 2 companies and a copied schema, one uploaded file per company | on `#/argus/projects/esg/settings` set `Cost limit` 10 and `Save`; on the overview click `Start extraction`; keep the files; start; wait for the run; reload `#/argus/projects/esg/results` | the table shows a value for each company; `#/argus/projects/esg/runs` lists the run | holdout |
| AC-54 | 3 | the existing addresses `#/argus`, `#/argus/new`, `#/argus/runs`, `#/argus/review`, `#/argus/settings`, `#/argus/<flow>/1` | open each | each opens the same screen as before | holdout |
| AC-55 | 3 | the pages of slices 3, 4 and 6 at 390 px width, dark and light | open each | no horizontal page scroll; tables scroll inside their own region; nothing is cut off | evaluator |
| AC-56 | 3 | the pages of slices 3, 4 and 6 | compare them with `DESIGN.md` and the current Argus pages | same tokens, no framed cards, amber only on "needs a person" | evaluator |
| AC-57 | 4 | `esg` without a schema | open `#/argus/projects/esg/rules`, pick a released schema version, click `Copy schema`, reload | the page shows `Rules version 1` and one row per field of the copy | holdout |
| AC-58 | 4 | `esg` with a copied schema whose field has maximum 100 | set the field's maximum 80, click `Save rules`, reload | the page shows 80 and `Rules version 2` | holdout |
| AC-59 | 4 | the same page | add an extra rule with the rule editor, click `Save rules`, reload | the rule is shown; `Rules version 3` | holdout |
| AC-60 | 4 | the same page | an invalid rule (a rule input that is not a field) is entered and saved | the page shows the server's message and `Rules version` stays | holdout |
| AC-61 | 4 | the same page | set `Sample of automatically accepted values` 5 and pick one field under `Fields that are always reviewed`, save, reload | the same values are shown | holdout |
| AC-62 | 5 | `esg` with 4 universe companies, one of them without an indexed document | `POST .../workbench` with 2 companies; with 6 ids; with an id not in the universe; with 3 companies including the one without a document | 422 for each of the four calls (the last with detail `<name> has no indexed documents.`); no run is started | holdout |
| AC-63 | 5 | `esg` with 4 universe companies, each with an indexed document, and a copied schema | `POST .../workbench` with `{"companies": [3 ids], "variant": {"settings": {"mode": "max"}}}` | 202; `{"workbench_id", "status": "running"}`; exactly two trial runs exist with `params.workbench_id` set, `params.project_id` `esg`, `params.variant` `A` and `B`; A uses the project's stored settings, B those with `mode` `max`; both use the project's schema version | holdout |
| AC-64 | 5 | the same, with `variant.rules` changing `esg__f1`'s maximum to 80 | `POST .../workbench` | B's run uses schema version 2 (a draft, `release_flag` false) and A's version 1; the project's `schema_ref` is still version 1 | holdout |
| AC-65 | 5 | the dry run's two runs have not finished | `GET .../workbench/{wid}` | `status` `running`, `rows` `[]` | holdout |
| AC-66 | 5 | both runs finished (each company has one period) | `GET .../workbench/{wid}` | `status` `done`; `variants` has `A` and `B` each with `run_id`, `cost_usd`, `counts` `{values, review, failed}`; `rows` has one entry per company and field with `a` and `b` `{value, route, failed_checks}` and `differs` true exactly when value or route differ; a value that passes every check, in a field whose rule B changed, shows `auto_accept` although the run was a trial | holdout |
| AC-83 | 5 | a trial run with a derived field and a field skipped by applicability rule | the dry run rows are computed | the derived field shows the route a released run gives it, and the skipped field shows `auto_accept` | unit |
| AC-67 | 5 | `variant.review` `sample_pct` 100 for B (A is 0), values that pass every check | `GET .../workbench/{wid}` when done | every row has `a.route` `auto_accept` and `b.route` `review` and `differs` true | holdout |
| AC-68 | 5 | the schema has a reference case for company C and field F | `GET .../workbench/{wid}` | the row of C and F has `reference` with the reference value and `a_matches` and `b_matches` booleans; every other row has `reference` null | unit |
| AC-69 | 5 | one of the two trial runs is cancelled | `GET .../workbench/{wid}`, then adopt | `status` `failed` and `rows` `[]`; adopt returns 409 | holdout |
| AC-70 | 5 | a dry run whose B changed settings and rules | `POST .../adopt` with `{"variant": "B"}` | 200; the project's `settings` are B's, `schema_ref.version` is B's version and that version is released, `rev` +1 | holdout |
| AC-71 | 5 | a running dry run | adopt `B` | 409 | holdout |
| AC-72 | 5 | a finished dry run | adopt `{"variant": "A"}` | 422 | holdout |
| AC-73 | 5 | a finished dry run, adopted once | adopt `B` again | 200 and `rev` is unchanged | holdout |
| AC-74 | 5 | a finished dry run; the project's `settings` changed afterwards | adopt `B` | 409 with detail `The project changed since this dry run.`; the project is unchanged | holdout |
| AC-75 | 5 | a dry run's two runs | `GET /api/argus/runs?project=esg`, `GET /api/argus/projects` and `GET /api/review/items?project=esg` | the runs are listed with `workbench_id` set; the `esg` summary's `runs` and `open_review` do not count them; the review items do not include theirs | holdout |
| AC-76 | 5 | any sequence of workbench calls | after each | a dry run that is `running` or `failed` is never adopted; adopting raises `rev` by exactly 1 the first time and by 0 afterwards | unit (state model `W1: only a finished dry run of an unchanged project can be adopted; adopting twice changes nothing the second time`) |
| AC-77 | 6 | `esg` with 4 universe companies | open `#/argus/projects/esg/workbench` with 2 companies chosen | `Run dry run` is disabled and the text `Choose 3 to 5 companies.` shows | holdout |
| AC-78 | 6 | project `esg` with 4 universe companies and a copied schema, stand-in extractor | on `#/argus/projects/esg/workbench` choose 3 companies, set the candidate `Cost limit` 10, click `Run dry run`, wait, click `Adopt candidate`, reload `#/argus/projects/esg/settings` | the row `Cost limit` shows `Deviates` and 10 | holdout |
| AC-79 | 6 | a finished dry run | read the result table | differing rows carry the text `differs`; cost and counts show for both variants | evaluator |

Must not change: the Standard profile and its test; runs started without a project (AC-19, AC-41); the existing Argus
addresses (AC-54); stored flows (AC-27); the schema registry for schemas that are not a project's (AC-11 leaves the source
unchanged); the `arch_guard.py --strict` result (new code in a domain, no cycle).
