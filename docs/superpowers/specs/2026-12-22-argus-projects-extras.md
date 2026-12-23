# Argus projects, extras: add-on schemas, results export and the calibration agent

Status: Approved 2026-12-22 (self-approved after spec-critic, 12 findings fixed; owner: "Ich approve jede empfohlene Vorgehensweise", 2026-12-21 22:41 UTC)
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

1. **Add-on schemas are copies like the main one.** `projects` gets a column `addons` jsonb not null default `[]` (a revision
   after `0038_argus_projects`): a list of `{"addon_id", "label", "schema_ref", "source_schema_ref", "removed"}`. `addon_id`
   is `a<n>`, n one above the highest number ever used in this project; a removed entry stays with `removed: true`, the API
   hides it, and it does not count towards the limit of 3. `POST /api/argus/projects/{id}/addons` with `{"label", "from":
   SchemaRef}` makes the copy as the schema copy of `argus-projects` does (same source rules and errors as its AC-14 and
   AC-80; no main schema → 409 `Copy a schema first.`; label 1 to 60 characters and unique in the project, else 422), with
   field ids `<project_id with - as _>__<addon_id>__<old field_id>` and `schema_id` `<project_id>__<addon_id>__<source schema_id>`.
   `PUT .../addons/{addon_id}/rules` is the rules save for that schema (a save that changes nothing makes no new version).
   `DELETE .../addons/{addon_id}` marks the entry removed (the registry keeps the schema). All three need `analyst`; an
   unknown or removed `addon_id` is 404. **Add-on changes do not raise `rev`** (parent AC-25 stays true); an add-on does not
   change what the main schema or a pending dry run does.
2. **A project flow can start on an add-on schema.** `POST /api/argus/projects/{id}/flows` takes an optional body
   `{"addon_id": "a1"}`; without it the main schema is used as before; an unknown or removed id is 422 `Unknown add-on.`. The run
   records `params.project_addon` (`a1` or absent). `GET /api/argus/projects/{id}/results?addon=a1` returns the grid of that
   add-on's schema (unknown add-on → 404).
3. **Export** is `GET /api/argus/projects/{id}/results.csv?addon=` (UTF-8, comma separated, quoted as RFC 4180, lines end with
   CRLF; unknown add-on → 404; no schema → 409 `Copy a schema first.`). Line 1: `# project: <name>; schema: <schema_id>
   v<version>; year: <year>`, written as is with line breaks in the name replaced by a space, `year` empty when there are no
   values. Line 2: the column header `company_id`, `company`, then two columns per field: the value (header = the field name) and
   its unit as stored with the value (header = the field name + ` unit`; empty without a unit). Then one
   row per universe company in universe order; a cell with no value is empty. Text cells go through `arp.core.csv_safe.csv_row`
   (a text that starts with `=`, `+`, `-` or `@` gets a leading `'`). The file name is `<project_id>-results.csv`, or
   `<project_id>-<addon_id>-results.csv`. Needs a signed-in user.
4. **Calibration proposals are rule based.** A *proposal* is `{"proposal_id", "kind", "field_id", "sentence", "evidence", "change"}`.
   `change` is a workbench `variant` (parent spec): `{"rules": {"fields": {...}}}` or `{"review": {"sample_pct": <the project's
   current value>, "always_review_fields": [<current ones>..., <field_id>]}}`. **Which values count:** runs of this project that
   are not trials and not dry runs (`RunStore.extraction_runs()` drops trials) and have no `params.project_addon`; only fields
   of the project's current main schema are analysed. A value counts once per run and item key, and only when its review item is
   final (`FINAL_STATES`, read with `effective_decisions`, so a correction that still waits for its second reviewer counts
   nowhere). "Decided" means final; every count and share below is over decided values; the evidence of a value is `run_id` and
   `item_key`. The data comes from `RunStore.read_results(run_id)` (`fields[].checks[]`, `fields[].review_reasons`) and the
   decisions. Three kinds:
   - `widen_check`: only for the check `plausibility.range`, counted separately per bound (which bound comes from the failed
     check's `threshold_ref`). For a field and bound: at least 5 decided values failed the check and at least 80 % of those were
     approved (decision `approve`). `change` sets that bound (`max_value` up, or `min_value` down) to the most extreme approved
     value, `canonical_value` else the numeric `value`, rounded outward to 3 significant digits. No proposal when that bound is
     not looser than the bound in the project's current schema version. `sentence`: `Raise the maximum from <old> to <new>` or
     `Lower the minimum from <old> to <new>`. Evidence: `<n> failed, <m> approved`.
   - `always_review`: for a field, at least 5 decided values and at least 30 % of them corrected or rejected (decision
     `correct` or `reject`). `sentence`: `Always send this field to review`. Evidence: `<n> decided, <m> corrected or rejected`.
   - `verifier_disagrees`: for a field, at least 5 decided values with the review reason `verifier_disagrees` and at least 30 %
     of those corrected. Same `change` and `sentence` as `always_review`; when both apply, one proposal of kind `always_review`
     carries both evidence lines.
   A proposal never repeats a change the project already has.
5. **Calibration runs as a job** (`jobs` table kind `project_calibration`, handler in `arp/runtime/job_handlers.py`, registered
   in `arp/runtime/job_kinds.py` with `on_fail` and a sweep), because it reads many runs: `POST /api/argus/projects/{id}/calibration`
   (analyst; no schema → 409 `Copy a schema first.`) answers 202 `{"calibration_id", "status": "running"}`;
   `GET .../calibration/{cid}` (user) answers `status` `running`, `done` or `failed` (the job failed or was swept), with `proposals`
   and `runs_read` (an integer). The result is stored in `app_documents`, namespace `argus_calibration`, key = `calibration_id`.
   `GET .../calibration/latest` is the newest **done** one, 404 when there is none. It uses no model call and no cost.
6. **Nothing is applied by the agent.** The only write path from a proposal is the existing workbench and its adopt.
   `POST /api/argus/projects/{id}/workbench` accepts `"from_proposal": "<proposal_id>"` of the latest done calibration instead
   of `variant`; exactly one of the two must be given (both or neither → 422), and an unknown proposal is 422 `Unknown proposal.`.
   The server then uses the proposal's `change` as `variant`.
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
| AC-2 | 7 | an analyst; a released source schema | `POST .../addons` with `{"label": "Allocation", "from": <source>}` | 200; `addons` has one entry with `addon_id` `a1`, `label` `Allocation`, `schema_ref.schema_id` `esg__a1__<source schema_id>` and version 1; every field id of that schema starts with `esg__a1__`; `rev` unchanged | holdout |
| AC-3 | 7 | `esg` with three add-ons | `POST .../addons` again | 409 with detail `A project can have at most 3 add-on schemas.` | holdout |
| AC-4 | 7 | `esg` with add-on `a1` | `PUT .../addons/a1/rules` changing one field's `max_value` | 200; `addons[0].schema_ref.version` is 2; the main schema's version is unchanged; `rev` unchanged | holdout |
| AC-5 | 7 | the same | `PUT .../addons/a9/rules`; `DELETE .../addons/a9` | 404 for each | holdout |
| AC-6 | 7 | `esg` with add-on `a1` | `DELETE .../addons/a1` | 200; `addons` is `[]`; `GET /api/extraction/schemas/<add-on schema_id>` still returns the schema; `rev` unchanged | holdout |
| AC-33 | 7 | `esg` where `a1` had its rules edited (version 2) and was deleted | `POST .../addons` with the same source | 200; the new entry has `addon_id` `a2` and version 1; `GET .../projects/esg` lists one add-on | holdout |
| AC-34 | 7 | `proxy-usa` with a main schema | `POST .../addons` | every field id of the add-on schema starts with `proxy_usa__a1__` | holdout |
| AC-35 | 7 | a project with a main schema | `POST .../addons` with an empty label, with a label already used | 422 for each | holdout |
| AC-36 | 7 | `esg` with add-on `a1` | `GET .../results?addon=a9` and `GET .../results.csv?addon=a9`; `POST .../flows` with `{"addon_id": "a9"}` | 404, 404; 422 `Unknown add-on.` | holdout |
| AC-37 | 7 | a field value `=1+1` | `GET .../results.csv` | the cell reads `'=1+1` and the lines end with CRLF | unit |
| AC-7 | 7 | a viewer | `POST`, `PUT`, `DELETE` on add-ons | 403 each | holdout |
| AC-8 | 7 | `esg` with add-on `a1`, universe and files | `POST .../flows` with `{"addon_id": "a1"}`, then start | the flow's `schema_choice` is the add-on's schema and version; the run's `params.project_addon` is `a1` and `params.project_id` `esg`; without a body the main schema is used and `params` has no `project_addon` | holdout |
| AC-10 | 7 | values stored for the add-on schema | `GET .../results?addon=a1` | the same shape as the main results; `fields` are the add-on schema's fields | holdout |
| AC-11 | 7 | `esg` with 2 universe companies, values stored for the first | `GET .../results.csv` | status 200, `content-type` `text/csv; charset=utf-8`; `content-disposition` names `esg-results.csv`; line 1 is `# project: ESG; schema: <schema_id> v<version>; year: <year>`; line 2 is `company_id,company,` followed by `<field name>,<field name> unit` per field; 2 data lines in universe order; the second company's cells are empty | holdout |
| AC-12 | 7 | a field value containing a comma and a quote | `GET .../results.csv` | the cell is quoted and the quote doubled (`"a ""b"", c"`) | unit |
| AC-13 | 7 | a database at head | `arp db upgrade` twice, then `arp db current` | no error; one head | unit |
| AC-14 | 8 | `esg` with an add-on | open `#/argus/projects/esg/rules`, click `Add schema`, pick a version, enter the label `Allocation`, confirm, reload | the section `Add-on schemas` lists `Allocation` with `Rules version 1` | holdout |
| AC-15 | 8 | `esg` with an add-on and values for it | open `#/argus/projects/esg/results`, choose `Allocation` | the table shows the add-on schema's fields | holdout |
| AC-16 | 8 | the same | click `Start extraction` | a menu offers `Main schema` and `Allocation`; choosing `Allocation` opens `#/argus/<flow id>/1` | holdout |
| AC-17 | 8 | the results page | click `Export CSV` | a file `esg-results.csv` is downloaded whose first line starts with `# project: ESG` | holdout |
| AC-38 | 8 | `esg` with add-on `a1` | on Rules set the add-on's first field maximum to 80, save, reload; then click `Remove` on the add-on, reload | after the first reload the add-on shows `Rules version 2` and 80; after the second the section lists no add-on | holdout |
| AC-18 | 9 | project `esg` with max 100 for `esg__f1` and 6 finally decided values of it that failed `plausibility.range` above 100, 5 approved with values up to 130 and 1 corrected | `POST .../calibration`, wait | `status` `done`, `runs_read` at least 1; one proposal `widen_check` for `esg__f1` with `sentence` `Raise the maximum from 100 to 130`, evidence `6 failed, 5 approved` and `change.rules.fields.esg__f1.check_config.max_value` 130 | holdout |
| AC-19 | 9 | the same, but only 3 approved of 6; or the project's maximum already 200 | the same | no `widen_check` proposal in either case | holdout |
| AC-20 | 9 | 10 finally decided values of `esg__f2`, 4 of them corrected, `sample_pct` 5 | the same | one proposal `always_review` for `esg__f2` with `sentence` `Always send this field to review`, `change.review.sample_pct` 5 and `change.review.always_review_fields` containing `esg__f2` | holdout |
| AC-21 | 9 | `esg__f2` is already in `review.always_review_fields` | the same | no proposal for `esg__f2` | holdout |
| AC-22 | 9 | a field with 10 decided values, 5 with the review reason `verifier_disagrees`, 2 of those 5 corrected, 4 of the 10 corrected overall | the same | one proposal `always_review` listing both evidence lines | unit |
| AC-23 | 9 | dry runs and trial runs of the project, and runs with `params.project_addon`, each with 6 qualifying values | the same | no proposal comes from them and `runs_read` excludes them | holdout |
| AC-39 | 9 | a correction that waits for its second reviewer (not final) | the same | the value counts nowhere | unit |
| AC-40 | 9 | `esg` without a schema | `POST .../calibration` | 409 with detail `Copy a schema first.` | holdout |
| AC-41 | 9 | no done calibration | `GET .../calibration/latest` | 404 | holdout |
| AC-42 | 9 | a calibration job that fails | `GET .../calibration/{cid}` | `status` `failed` | unit |
| AC-24 | 9 | a done calibration with the `widen_check` proposal of AC-18 | `POST .../workbench` with `{"companies": [3 ids], "from_proposal": "<proposal_id>"}` | 202; run B's `params.schema_version` is the project's next version, that version has `esg__f1` `max_value` 130 and `release_flag` false; the project is unchanged until adopt | holdout |
| AC-43 | 9 | any done calibration | `POST .../workbench` with both `variant` and `from_proposal`; with neither | 422 for each | holdout |
| AC-25 | 9 | an unknown `proposal_id` | the same | 422 with detail `Unknown proposal.` | holdout |
| AC-26 | 9 | a viewer | `POST .../calibration` | 403 | holdout |
| AC-27 | 9 | any calibration | read the project before and after | `rev`, `schema_ref`, `review`, `settings` are unchanged (the agent applies nothing) | holdout |
| AC-28 | 10 | a done calibration with two proposals | open `#/argus/projects/esg/calibration` | two rows; each shows the field name, the proposal's `sentence`, its evidence text and a button `Try in workbench`; no button changes the project | holdout |
| AC-29 | 10 | the same | click `Try in workbench` on the first proposal | the address is `#/argus/projects/esg/workbench?proposal=<id>` and the candidate shows the proposal's change | holdout |
| AC-30 | 10 | no calibration yet | open the page | the text `No analysis yet.` and a button `Run analysis` | holdout |
| AC-44 | 10 | `esg` with the evidence of AC-18 and 3 indexed universe companies | open the Calibration page, click `Run analysis`, wait, click `Try in workbench`, choose 3 companies, click `Run dry run`, wait, click `Adopt candidate`, reload `#/argus/projects/esg/rules` | the maximum of `esg__f1` reads 130 and `Rules version` is the next one | holdout |
| AC-31 | 10 | the pages of slices 8 and 10 at 390 px, dark and light | open each | no horizontal page scroll; tables scroll inside their own region | evaluator |
| AC-32 | 9 | any sequence of calibration and workbench calls | after each | a project's `rev` changes only through the adopt, the schema copy, the rules save, the review-rules save and the settings patch (never through a calibration, a proposal or an add-on change) | unit (state model `K1: calibration never changes a project`); and `K2: a calibration never stays running without a job` |

Must not change: the core rows of `argus-projects` (slices 1 to 6), runs without a project, the existing Argus addresses.
