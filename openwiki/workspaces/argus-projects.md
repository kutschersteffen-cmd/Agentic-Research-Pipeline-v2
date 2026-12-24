---
type: workspace
title: Argus projects
description: How Argus projects bundle companies, document kinds, an own schema copy, settings and review rules, and run the central extraction on them. Covers the four built-in projects, company sources and setup, run scopes and automatic runs, readiness of fields, results and frozen datasets, rule-based calibration, the workbench's A/B dry run, Theme Lab themes, green bonds and the Proxy USA meetings.
tags: [argus, projects, extraction, calibration, datasets, green-bonds, themes, proxy]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:43:41.614Z
sources:
  - id: openwiki-source-ab100ccddcd4a9d49bd4b637
    resource: repo://backend/arp/domains/argus/projects/addons.py
  - id: openwiki-source-2a9ae115726688d4a997eab2
    resource: repo://backend/arp/domains/argus/projects/bonds.py
  - id: openwiki-source-0c4bb94958c5152b46e5015c
    resource: repo://backend/arp/domains/argus/projects/calibration.py
  - id: openwiki-source-a4770cc963548eaf44121a08
    resource: repo://backend/arp/domains/argus/projects/datasets.py
  - id: openwiki-source-9c2ddf0a43b892f1e38d172a
    resource: repo://backend/arp/domains/argus/projects/model.py
  - id: openwiki-source-8c921cc5acbab083de2ae904
    resource: repo://backend/arp/domains/argus/projects/readiness.py
  - id: openwiki-source-9886595e40b6ee9ec5d696ae
    resource: repo://backend/arp/domains/argus/projects/rules.py
  - id: openwiki-source-21f7efaff6a3ff0b5b7513db
    resource: repo://backend/arp/domains/argus/projects/runs.py
  - id: openwiki-source-ceacbe7f8b8c52404607cf59
    resource: repo://backend/arp/domains/argus/projects/schema_copy.py
  - id: openwiki-source-b6d3315971030a5ff0fae670
    resource: repo://backend/arp/domains/argus/projects/themes.py
  - id: openwiki-source-2d6b2fcf364ac625e35c62c8
    resource: repo://backend/arp/domains/argus/projects/workbench.py
  - id: openwiki-source-9a176e75effccf8863826bbd
    resource: repo://backend/arp/worker/project_runs.py
generated: { by: "claude-code", at: "2026-12-24T21:43:41.614Z" }
---

# Argus projects

An Argus project is a saved set-up over the central extraction: which companies, which document kinds, which schema,
which settings, and which values a person must check. It adds no extraction engine of its own. A project run is a normal
run of the [data-point extraction engine](../pipeline/extraction.md) that carries the project's id and `rev`. The code is in
`backend/arp/domains/argus/projects/`, the routes in `backend/arp/api/routers/argus_projects.py`,
`argus_project_workbench.py` and `argus_project_meetings.py`, the screens in `frontend/src/features/argus/projects/`.

## What a project holds

`PROJECTS` in `model.py` names four built-in projects: `proxy-usa`, `esg`, `green-bonds` and `themes`. More can be created
by name (`store.create_project`). A `Project` has:

| Part | Meaning |
|---|---|
| `universe` | registry company ids, looked up from the setup's sources |
| `document_kinds` | which documents a run may read |
| `settings` | deviations from the default extraction profile |
| `schema_ref`, `source_schema_ref` | the project's own schema copy, and what it was copied from |
| `review` | sample share, fields that always go to a person, `require_ready` |
| `addons` | more schema copies, at most `MAX_ADDONS` = 5 (some docstrings still say three) |
| `setup` | company sources, automatic runs, report due dates, bonds, taken themes |
| `rev` | rises by one when `settings`, `schema_ref` or `review` change; add-ons and setup never change it |

**The schema is a copy.** `schema_copy.copy_schema` registers and releases a copy with field ids of its own, so a change in
a project never touches the source schema or another project. Later rule changes (`rules.save_rules`) release the next
version of that copy, carry the first audits over and move `schema_ref`. A save on an outdated base is refused.

## Companies

`setup.sources` holds sources of three kinds: a saved list (looked up again on every refresh), a theme sent from Theme Lab,
and single companies. Bonds picked in the setup add their issuers.
`setup.save_setup` stores the change and refreshes the universe. `setup.resolve_file` matches an uploaded list by company
id, ISIN, CIK, ticker or name.

## Runs

`runs.run_plan` shows, before a start, what each scope would read and the cost per company taken from earlier runs of the
same schema, next to the profile's cost limit. The scopes are:

- `new`: companies with something not read yet;
- `all`: every company with a document, or the ones a person picks;
- `failed`: those that failed before.

`only_run` allows one run at a time per schema of a project. It holds a Postgres advisory lock from the check to the
started run, so two starts at once give one run.

The worker's `project_runs` loop (`backend/arp/worker/project_runs.py`) visits every project once an hour. It looks saved lists
up again and, only when `setup.auto_run` is on, starts a run for companies with a new report. `auto_run` is off by default
because a run costs money. See [Runtime, worker and the job engine](../architecture/runtime-and-jobs.md).

## Readiness: when a field may accept by itself

`readiness.py` counts, per field, the found values a person decided. A field is `ready` with at least 20 decisions of which
at least 95 % were approved unchanged; with fewer decisions it is `needs_checks`, else `below_target`. Computed fields,
fields with a derived rule and the segment revenue fields follow other values and are not gated. With `review.require_ready`
on, every value of a field that was not ready when the run started goes to review.

## Results and datasets

`results.matrix` joins companies, fields and years into one table; a cell nobody has read is left out, not filled.
`datasets.create_dataset` freezes one year of the settled values (`approved`, `calculated`, `not_disclosed`) with page,
quote and reviewer as the next numbered version. A version is never changed; the next hand-over gets the next free number.
The Data Hub can take a version into its new data state, where it counts only after release
(see [Data Hub](data-hub.md)).

## Calibration and the workbench

- **Calibration** (`calibration.py`, job kind `project_calibration`) reads what reviewers decided and proposes changes, for
  example a wider plausibility range or a field that should always go to a person. It follows fixed rules, needs at least five
  values per field, calls no model and changes nothing by itself.
- **Workbench** (`workbench.py`) tests a change before it counts. `start_dry_run` starts two trial runs over the same 3 to 5
  companies: A with the stored rules, settings and review rules, B with the candidate. `adopt` makes B the project's; it needs
  a finished dry run and refuses when the project changed since.
- **Schema compare** (`schema_compare.py`) compares the copy with the newest released version of its source and takes
  single changes over.

## Per project

- **Themes** (`themes.py`): Theme Lab sends a theme with its companies, ratings and schema. It waits until a person takes it
  (`take_theme`); at most one version of a theme is taken. The first theme's schema becomes the project's main schema, later
  ones become add-ons.
- **Green Bonds** (`bonds.py`): a person picks held bonds; `project_bonds` shows for each the issuer's last report, when the
  next one is due and whether it is overdue. `accept_without_report` records that a year is accepted without one. ARP has no
  field that says a bond is green; the pick is the person's.
- **Proxy USA**: the meetings, missing facts, reasons for deviations and the release to Proxy Desk come from StewardIQ's
  public facade through `backend/arp/api/routers/argus_project_meetings.py`. ARP recommends and never casts a vote. See
  [Stewardship voting](stewardship-voting.md).
- **ESG**: overview by sector, prior years side by side, and the general parts above.

## Tests

`backend/tests/test_argus_projects_*.py` (store, rules, add-ons, sectors, API) and `backend/tests/test_argus_project_*.py`
(setup, screens, bonds, themes, meetings, review run).
