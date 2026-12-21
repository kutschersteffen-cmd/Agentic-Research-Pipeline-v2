# Argus projects, extras: add-on schemas, results export and the calibration agent

Status: Approved 2026-12-22 (self-approved after spec-critic; the owner asked for "all parts" on 2026-12-21 22:38 UTC)
Slug: `argus-projects-extras`
Risk: slice 7 is `risk:high` (one Alembic revision: a column on `projects`); slices 8 to 10 are `risk:normal`.
Size: `M`, four slices, one PR each. Each PR says `Spec: argus-projects-extras` and a `Rows:` line with the rows of its slice
and of every slice already on `main`.
Builds on: spec `argus-projects` (slices 1 to 6 on `main`). It reuses `projects/`, the workbench and `arp/checks/effectiveness.py`.

## Summary

The core gives every project one schema copy, review rules and a workbench. This spec adds what the owner's plan left for
after the core: (a) **add-ons**: a project can own up to three more schema copies (for example the allocation fields of
Green Bonds) next to its main schema and can export its results as a CSV file; (b) the **calibration agent**: it reads
the corrections and check results of a project's reviewed runs, groups them by field and check, and **proposes** rule
changes with their evidence. It never changes anything by itself: a proposal is tried in the workbench and a person adopts
it.

Cut (later): re-check of stored values, a per-project schedule, calibration by a model call (proposals here are rule
based, so they are repeatable and testable), rule versioning beyond the schema versions, monitoring jobs and budget sweeps.

## Decisions taken

1. **Add-on schemas are copies like the main one.** `projects` gets a column `addons` jsonb not null default `[]`: a list of
   `{"addon_id", "label", "schema_ref", "source_schema_ref"}`; at most 3 entries; `addon_id` is `a1`, `a2`, `a3`.
   `POST /api/argus/projects/{id}/addons` with `{"label", "from": SchemaRef}` makes the copy exactly as the schema copy of
   `argus-projects` does (same ids rule, with `addon_id` after the project id: `<project_id>__<addon_id>__<old field_id>`),
   `rev` +1. `PUT /api/argus/projects/{id}/addons/{addon_id}/rules` is the rules save for that schema, `rev` +1.
   `DELETE .../addons/{addon_id}` removes the entry (the registry keeps the schema), `rev` +1. All three need `analyst`.
2. **A project flow can start on an add-on schema.** `POST /api/argus/projects/{id}/flows` takes an optional body
   `{"addon_id": "a1"}`; without it the main schema is used as before. The run records `params.project_addon` (`a1` or absent).
   `GET /api/argus/projects/{id}/results?addon=a1` returns the grid of that add-on's schema.
3. **Export** is `GET /api/argus/projects/{id}/results.csv?addon=` (UTF-8, comma separated, quoted as RFC 4180). Line 1:
   `# project: <name>; schema: <schema_id> v<version>; year: <year>`. Line 2: the column header `company_id`, `company`, then
   one column per field (header = the field name). Then one row per universe company in universe order; a cell with no value
   is empty. Needs a signed-in user.
4. **Calibration proposals are rule based.** A *proposal* is `{"proposal_id", "kind", "field_id", "evidence", "change"}`.
   `change` has the body of the rules save (`{"fields": {...}}`) or of the review-rules endpoint (`{"review": {...}}`), so a
   proposal can go straight into the workbench as variant B. Three kinds, each only for values of runs of this project that are
   not dry runs and not trials:
   - `widen_check`: for a field and a check id, at least 5 values failed that check and at least 80 % of those were
     approved (decision `approve`, no `correct`, no `reject`). `change` loosens the check's key to the most extreme approved
     value rounded outward to 3 significant digits (`max_value` up for a failed `plausibility.range` above the maximum,
     `min_value` down for one below the minimum). Evidence: the counts and the item keys.
   - `always_review`: for a field, at least 5 decided values and at least 30 % of them corrected or rejected. `change` adds
     the field to `review.always_review_fields`.
   - `verifier_disagrees`: for a field, at least 5 values with the reason `verifier_disagrees` and at least 30 % of them
     corrected. `change` adds the field to `review.always_review_fields` (the same change as `always_review`, a different
     evidence line; when both apply, one proposal of kind `always_review` lists both).
   A proposal never repeats a change the project already has.
5. **Calibration runs as a job** (`jobs` table kind `project_calibration`, handler in `arp/runtime/job_kinds.py`), because it
   reads many runs: `POST /api/argus/projects/{id}/calibration` (analyst) answers 202 `{"calibration_id", "status":
   "running"}`; `GET .../calibration/{cid}` (user) answers `status` `running` or `done` with `proposals` and `runs_read`. The
   result is stored in `app_documents`, namespace `argus_calibration`, key = `calibration_id`; the newest per project is
   `GET .../calibration/latest`. It uses no model call and no cost.
6. **Nothing is applied by the agent.** The only write path from a proposal is the existing workbench and its adopt.
   `POST /api/argus/projects/{id}/workbench` accepts `"from_proposal": "<proposal_id>"` of the latest calibration instead of
   `variant`; the server then builds `variant` from the proposal's `change`.
7. **Code places:** `arp/domains/argus/projects/addons.py`, `calibration.py`; routers in `argus_projects.py`; no legacy package
   imports them.

## Slices

| # | Slice | Needs |
|---|---|---|
| 7 | **Backend add-ons (P3).** Column and migration, add-on endpoints, `addon_id` in the flow body and run params, results `?addon=`, CSV export. | `argus-projects` slices 1 and 2 on `main` |
| 8 | **Frontend add-ons.** Add-ons section on the Rules page, a schema switch on Results and on `Start extraction`, an `Export CSV` button. | 7 |
| 9 | **Backend calibration (K1).** The job, the three proposal kinds, the endpoints, `from_proposal` in the workbench. | `argus-projects` slice 5 on `main` |
| 10 | **Frontend calibration (K2).** A `Calibration` page per project: `Run analysis`, the proposals with evidence, `Try in workbench`. | 9 |

## Screens

Same look as the core pages. `#/argus/projects/<id>/calibration` is the new route; the project head gets the link
`Calibration` after `Workbench`. On Rules, a section `Add-on schemas` lists the add-ons (label, schema name, `Rules version`)
with `Add schema` (a picker over released versions and a label), `Remove` and, per add-on, the same field table as the main
schema. On Results a switch `Main schema | <label> ...` above the table. On the overview `Start extraction` becomes a menu
`Main schema | <label> ...` when add-ons exist. A proposal row reads `<field name>: <kind sentence>`, its evidence counts and
one button `Try in workbench` (opens `#/argus/projects/<id>/workbench?proposal=<proposal_id>`, which pre-fills the candidate
from the proposal) and nothing else.

## Acceptance

Backend rows use the stand-in setup of `argus-projects`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 7 | a migrated database; `esg` with a main schema | `GET /api/argus/projects/esg` | `addons` is `[]` | holdout |
| AC-2 | 7 | an analyst; a released source schema | `POST .../addons` with `{"label": "Allocation", "from": <source>}` | 200; `addons` has one entry with `addon_id` `a1`, `label` `Allocation`, `schema_ref.schema_id` `esg__a1__<source schema_id>` and version 1; every field id of that schema starts with `esg__a1__`; `rev` +1 | holdout |
| AC-3 | 7 | `esg` with three add-ons | `POST .../addons` again | 409 with detail `A project can have at most 3 add-on schemas.` | holdout |
| AC-4 | 7 | `esg` with add-on `a1` | `PUT .../addons/a1/rules` changing one field's `max_value` | 200; `addons[0].schema_ref.version` is 2; the main schema's version is unchanged; `rev` +1 | holdout |
| AC-5 | 7 | the same | `PUT .../addons/a9/rules`; `DELETE .../addons/a9` | 404 for each | holdout |
| AC-6 | 7 | `esg` with add-on `a1` | `DELETE .../addons/a1` | 200; `addons` is `[]`; `GET /api/extraction/schemas/<add-on schema_id>` still returns the schema; `rev` +1 | holdout |
| AC-7 | 7 | a viewer | `POST`, `PUT`, `DELETE` on add-ons | 403 each | holdout |
| AC-8 | 7 | `esg` with add-on `a1`, universe and files | `POST .../flows` with `{"addon_id": "a1"}`, then start | the flow's `schema_choice` is the add-on's schema and version; the run's `params.project_addon` is `a1` and `params.project_id` `esg`; without a body the main schema is used and `params` has no `project_addon` | holdout |
| AC-9 | 7 | `POST .../flows` with `{"addon_id": "a9"}` | | 422 with detail `Unknown add-on.` | holdout |
| AC-10 | 7 | values stored for the add-on schema | `GET .../results?addon=a1` | the same shape as the main results; `fields` are the add-on schema's fields | holdout |
| AC-11 | 7 | `esg` with 2 universe companies, values stored for the first | `GET .../results.csv` | status 200, `content-type` `text/csv; charset=utf-8`; line 1 is `# project: ESG; schema: <schema_id> v<version>; year: <year>`; line 2 is `company_id,company,` followed by the field names; 2 data lines in universe order; the second company's cells are empty | holdout |
| AC-12 | 7 | a field value containing a comma and a quote | `GET .../results.csv` | the cell is quoted and the quote doubled (`"a ""b"", c"`) | unit |
| AC-13 | 7 | a database at head | `arp db upgrade` twice, then `arp db current` | no error; one head | unit |
| AC-14 | 8 | `esg` with an add-on | open `#/argus/projects/esg/rules`, click `Add schema`, pick a version, enter the label `Allocation`, confirm, reload | the section `Add-on schemas` lists `Allocation` with `Rules version 1` | holdout |
| AC-15 | 8 | `esg` with an add-on and values for it | open `#/argus/projects/esg/results`, choose `Allocation` | the table shows the add-on schema's fields | holdout |
| AC-16 | 8 | the same | click `Start extraction` | a menu offers `Main schema` and `Allocation`; choosing `Allocation` opens `#/argus/<flow id>/1` | holdout |
| AC-17 | 8 | the results page | click `Export CSV` | a file `esg-results.csv` is downloaded whose first line starts with `# project: ESG` | holdout |
| AC-18 | 9 | project `esg` with 6 reviewed values of `esg__f1` that failed `plausibility.range` above max 100, 5 of them approved with values up to 130 and 1 corrected | `POST .../calibration`, wait | `status` `done`; one proposal `widen_check` for `esg__f1` with `evidence` counts `failed` 6 and `approved` 5 and `change.fields.esg__f1.check_config.max_value` 130 | holdout |
| AC-19 | 9 | the same, but only 3 approved of 6 | the same | no `widen_check` proposal | holdout |
| AC-20 | 9 | 10 decided values of `esg__f2`, 4 of them corrected | the same | one proposal `always_review` for `esg__f2` with `change.review.always_review_fields` containing `esg__f2` | holdout |
| AC-21 | 9 | `esg__f2` is already in `review.always_review_fields` | the same | no proposal for `esg__f2` | holdout |
| AC-22 | 9 | a field with 10 values, 4 with reason `verifier_disagrees`, 2 of those corrected, 4 of the 10 corrected overall | the same | one proposal `always_review` listing both evidence lines | unit |
| AC-23 | 9 | dry runs and trial runs of the project with failed and corrected values | the same | their values are not counted (`runs_read` excludes them) | holdout |
| AC-24 | 9 | a done calibration with a proposal | `POST .../workbench` with `{"companies": [3 ids], "from_proposal": "<proposal_id>"}` | 202; the dry run's variant B equals the proposal's `change`; the project is unchanged until adopt | holdout |
| AC-25 | 9 | an unknown `proposal_id` | the same | 422 with detail `Unknown proposal.` | holdout |
| AC-26 | 9 | a viewer | `POST .../calibration` | 403 | holdout |
| AC-27 | 9 | any calibration | read the project before and after | `rev`, `schema_ref`, `review`, `settings` are unchanged (the agent applies nothing) | holdout |
| AC-28 | 10 | a done calibration with two proposals | open `#/argus/projects/esg/calibration` | two rows; each shows the field name, the kind sentence, the evidence counts and a button `Try in workbench`; no button changes the project | holdout |
| AC-29 | 10 | the same | click `Try in workbench` on the first proposal | the address is `#/argus/projects/esg/workbench?proposal=<id>` and the candidate shows the proposal's change | holdout |
| AC-30 | 10 | no calibration yet | open the page | the text `No analysis yet.` and a button `Run analysis` | holdout |
| AC-31 | 10 | the pages of slices 8 and 10 at 390 px, dark and light | open each | no horizontal page scroll; tables scroll inside their own region | evaluator |
| AC-32 | 9 | any sequence of calibration and workbench calls | after each | a project's `rev` changes only through the adopt, the rules save, the review-rules save, the settings patch and the add-on endpoints | unit (state model `K1: calibration never changes a project`) |

Must not change: the core rows of `argus-projects` (slices 1 to 6), runs without a project, the existing Argus addresses.
