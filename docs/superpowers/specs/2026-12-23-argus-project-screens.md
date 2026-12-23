# The four Argus projects as agreed in the prototype

Status: Approved 2026-12-23 (after two spec-critic rounds, 38 findings fixed; approved under the owner's "Ja, so bauen" on the prototype and "entscheidungskarten darfst du für mich beantworten, ich folge grundsätzlich der empfehlung")
Slug: `argus-project-screens`
Risk: slice 1 is `risk:high` (one Alembic revision: a column on `projects`); slices 2 to 6 are `risk:normal`.
Size: `L`, six slices, one PR each. Each PR says `Spec: argus-project-screens` and a `Rows:` line with the rows of its slice and
of every slice already on `main`. Slice 2 needs 1; slices 3 to 6 need 2 and are independent of each other.
Builds on: `argus-projects`, `argus-projects-extras` and `proxy-desk` (all on `main`).
Prototype: `assets/2026-12-23-argus-project-screens-prototype.html` (open it in a browser), approved by the owner on 2026-12-23
("Ja, so bauen"). Where this spec is silent on the look of a screen, `DESIGN.md` and then the prototype decide; its figures are examples
and never go into the app. Its screens per slice: "Gemeinsame Schritte" 2, "ESG" 3, "Proxy USA" 4, "Themes" 5, "Green Bonds" 6, "Telefon" with each.

## Summary

Analysts work in four projects (Proxy USA, ESG, Green Bonds, Themes) and in ones they add. Today every project shows the same
generic pages. This spec gives each project the pages of the prototype: an overview that says what needs a person, one Setup
page instead of Settings and Rules, runs that start from the project, results that compare years, sectors, meetings, bonds or
themes, and fixed dataset versions to hand over.

**The one hard rule: ARP never shows an invented value.** Figures of the prototype that ARP has no data for (green bond master
data, the provider's recommendation before a file is loaded, revenue shares without a field) stay empty and the page says why.

## Non-goals

- Reading datasets in Companies, Portfolios or Theme Lab: that is the Data Hub's work, built after this. Until then a dataset
  version can be opened and exported, and the page does not say that another screen shows it.
- Voting. ARP gives a recommendation and never votes.
- Changing voting guidelines: only in Proxy Desk.
- New maturity, coupon, issue size or green label data for bonds; searching issuer websites for bond reports.
- Real-model quality of extraction: this spec adds one schema preset and changes no extraction code. No model run is part of it.
- `Search again now`, `Start an engagement` with a prefilled form, and a run that starts by itself for proxy filings.
- Undo of an adopted workbench candidate, and moving a calibration correction into a policy draft automatically.

## Decisions taken

### Slice 1, backend base

1. **Setup.** `projects` gets a column `setup` jsonb not null default `{}`. `Project.setup` is:
   `sources: Source[]` (default `[]`), `auto_run: bool` (default false), `prior_years: 1..4` (default 2),
   `report_due_months: 1..24` (default 9), `evidence_months: 1..60` (default 12), `revenue_share_fields: {taxonomy_id: field_id}` (default `{}`, one per theme),
   `bonds: str[]` (security ids, default `[]`), `themes_taken: str[]` (ids of theme sources, default `[]`, decision 24) and
   `reports_accepted: {security_id: fiscal year}` (default `{}`, decision 27). A change of `setup` does not raise `rev`.
   `Source` is `{"kind": "list" | "theme" | "companies", "id": str | null, "label": str, "company_ids": str[], "ratings": ThemeRating[]}`:
   - `list`: an entry of `GET /api/argus/company-lists` (`id` is its id); its companies are looked up, `company_ids` is ignored
     and stored as `[]`.
   - `theme`: a theme handed over by Theme Lab (`id` is `<taxonomy_id>:<version>`); its companies are the stored `company_ids`.
     A `PUT` may only use a theme that is a source of the project `themes`, and copies ids and ratings from there. `ratings` holds
     `{"company_id", "rating", "rated_at", "source"}` of the approved list as it was sent; a later run in Theme Lab does not change it.
   - `companies`: single companies, at most one source of this kind.
2. **Members.** `universe` stays the list everything reads: the companies of all sources in source order, then the issuers of the picked
   `bonds` (decision 25), each once. In the project `themes` only the taken theme sources count (decision 24); in
   any other project a theme source counts as soon as it is saved, and the taken themes of the project `themes` are on offer. It is written on every setup change, again before each run start, and once an hour by the worker for projects with a `list`
   source, so new holdings join and sold ones leave by themselves. `PATCH` with `universe` still works and replaces all sources
   by one `companies` source; `bonds` stays. A project whose setup was never written (`{}` in the database) but whose `universe` is not empty reads as one `companies`
   source labelled `Own list`; the first setup change stores it. A list that no longer exists contributes no company and stays visible with 0 companies.
3. **API.** `PUT /api/argus/projects/{id}/setup` (analyst) changes only the given keys, except `themes_taken` and `reports_accepted`
   (422; they have their own routes in decisions 24 and 27), and returns the project; an unknown list or
   theme is 422 `Unknown company list: <id>.` / `Unknown theme: <id>.`; a new entry of `revenue_share_fields` that is no field of the main schema
   or an add-on is 422 `Unknown field.`; a `bonds` id that is no security is 422 `Unknown bond.`.
   `POST .../setup/preview` (analyst) with `{"sources": [...]}` returns `{"companies", "duplicates", "without_report",
   "sources": [{"label", "companies"}]}` and stores nothing. `duplicates` = the sum over the sources minus `companies`.
   `without_report` counts companies with no row in `documents` of one of the project's `document_kinds` (any kind when empty).
   `POST .../setup/resolve` (analyst, multipart `file`) reads a CSV with a header through the existing `parse_rows`; a `.txt` file, or a CSV whose
   first line has no column name it knows, is one entry per line. It matches each row by registry id,
   ISIN, CIK, ticker or exact name (case ignored): `{"found": [{"company_id","name"}], "not_found": str[], "unclear": str[]}`; a row matching
   several companies is `unclear`. It stores nothing. The page reads the themes on offer from the project `themes`.
4. **Theme Lab hand-over.** `argus.public.add_to_project` gets theme id, label, companies and ratings and stores a `theme` source instead of changing
   `universe` directly. In slices 1 to 4 a sent theme is taken at once and replaces earlier versions, as today: the project's `universe` holds its
   companies right after the send. Slice 5 changes that (decision 24). Sending the same version again replaces its companies and ratings at once.
5. **Run plan.** `GET .../run-plan?addon=` (signed in) returns `{"blocked": str[], "schema_ref", "cost_limit_usd", "cost_per_company_usd",
   "scopes": {"new"|"all"|"failed": {"companies": [{"company_id","name"}], "documents": int, "expected_cost_usd"}}}`.
   - `blocked` holds, in this order, `Choose companies first.`, `Copy a schema first.`; empty means a run can start. An empty
     `document_kinds` keeps its meaning, every kind.
   - A company *has a document* when `documents` holds a row of the project's kinds for it. So that an upload counts at once, `POST .../documents`
     (analyst, multipart `company_id`, `doc_type`, `file`) stores the file as `POST /api/documents/upload` does and registers its row; the project's pages use it.
   - `all`: every company of the universe that has a document. `new`: those of `all` with a
     document whose `first_seen_at` is later than the start of the newest project run that completed the company (same schema or add-on; no
     trial, no dry run), or without such a run. `failed`: the companies of the newest finished run's own list without a completed record.
   - `documents` counts documents of the project's kinds of the listed companies.
   - `cost_per_company_usd` is `estimated_cost_usd / completed_count` summed over the project's five newest completed runs with
     cost above 0; null without one. `expected_cost_usd` is that times the number of companies, else null.
   - `cost_limit_usd` is the effective one (project override, else default profile).
6. **Run start.** `POST .../runs` (analyst) with `{"scope": "new"|"all"|"failed", "addon_id"?: str, "company_ids"?: str[]}` starts one
   run through the function behind `POST /api/extraction/start` (the worker, which may not import the API, through the one in
   `arp.argus.scheduled_start`, given a project instead of a schedule) and returns 201 `{"run_id"}`. `company_ids` narrows the scope
   `all` and must lie in it. A blocked project is 409 with the first reason; no company left is 409 `No company to run.`;
   an active run of the same project and schema is 409 `A run of this project is still going.`; the check and the
   start share one advisory lock per project, so two starts at once give one run. The run carries `params.project_id`,
   `project_rev`, `project_review` and `project_addon` as a flow's run does, the project's settings, and only its document kinds.
   The flow start (`POST .../flows`) stays.
7. **Automatic runs.** With `auto_run` true the worker's hourly pass runs the companies of `new` that have a document first seen after the start of
   the newest project run that included them, completed or failed: a failed company is run again by hand, never by itself every hour. It starts
   only when there is such a company, the project is not blocked and no run is going. It uses the main schema only. The default is off, because a run costs money. The run is listed as started by `New report`.
8. **Approved values stay.** In project results a value a person decided is never replaced by a later value nobody decided.
   The open value stays in Review; once a person decides it, the newer decision wins. Applies to `results`, `results.csv`,
   `matrix` and datasets; the global ledger keeps its rule.
9. **Matrix.** `GET .../matrix?years=N&addon=` (N 1 to 5, default 3) returns `{"years": int[], "default_year": int | null, "companies": [{"company_id","name","sector"}],
   "fields": [{"field_id","source_field_id","name","unit","data_type"}], "cells": [{"company_id","field_id","year","value","unit","status","run_id","item_key","schema_version","hidden_scale"}],
   "units": {"<unit>": {"base","factor"}}}` (`units` and `hidden_scale`: the comparison rules of decision 21):
   N years with a value back from `default_year`, and every later (planned) year with one, newest first (`default_year` is the year of `results`: the one with the most cells, the newer on a tie); companies in universe order, fields in schema order; `status` as in the
   ledger grid (`approved`, `calculated`, `not_disclosed`, `needs_you`, `unreviewed`), with one difference: a computed value is `calculated` only when every
   input it was computed from is `approved` or `calculated` for the same company and year; otherwise it is `unreviewed`.
10. **Schema comparison.** `GET .../schema/compare` returns `{"source_schema_id", "taken_version", "newest_version", "same": int, "fields":
    [{"source_field_id","name","change": "changed"|"added"|"removed","project_text","source_text"}]}` against the newest released
    version of the schema the copy came from. A field is `changed` when name, description, extraction instructions, seed keywords,
    excluded keywords, unit or data type differ; its texts are `extraction_instructions` or, when these are equal, the first differing part.
    `POST .../schema/take` (analyst) with `{"version": int, "source_field_ids": str[]}` writes the chosen changes as the next released
    version of the project's schema: a changed field takes those parts and keeps the project's checks, rules and thresholds; an
    added one comes with its checks; a removed one leaves. `source_schema_ref.version` becomes `version`. A `version` that is not
    the newest is 409 `Design Studio has a newer version.`; an id that is not in the comparison is 422 `Unknown field.`; a result in
    which a check, rule or computed field names a field that is not in the schema is 422 `Take <field> too.` (or, for a removed one, `<field> is still used
    by <other field>.`). A removed field also leaves `review.always_review_fields`.
11. **Datasets.** `POST .../datasets` (analyst) with `{"addon_id"?: str, "year"?: int}` freezes the project's results of one year (default: `default_year`) as the next version (1, 2, … per project) and returns it, 201. It holds `version`, `created_at`, `created_by`, `year`,
    `schema_ref`, `addon_id`, `counts {"approved","not_disclosed","open"}` (`approved` includes `calculated`) and `values`: per `approved`, `calculated` or
    `not_disclosed` cell of the matrix the value, unit, status, run id, item key, page, quote and reviewer (null when unknown). `open` is
    companies times fields minus the values. No value to hand over → 409 `No approved value to hand over.`. Versions never change
    and cannot be deleted. `GET .../datasets` lists them newest first without `values`; `GET .../datasets/{version}` returns one;
    `GET .../datasets/{version}.csv` exports it (columns `company_id,company,field,value,unit,status,page,quote,reviewer`, written
    through `csv_row`). They are stored through `JsonDocumentRepo` under `argus_datasets`, key `<project_id>:<version>`; two people at
    once get two versions.

### Slice 2, the shell of every project

12. **Tabs**, in this order: Overview, Setup, Workbench, Runs, Review, Results, Calibration. Review carries the open count. The addresses
    `/settings` and `/rules` lead to `/setup`. Below 600 px only Overview, Runs, Review and Results show; Setup, Workbench and
    Calibration still open by address and say `<page> needs a computer screen.` with a link back to the overview.
13. **Setup** is one page with sections separated by lines, in this order: Companies, Documents, Schema, (project-specific), Checks,
    Review, Settings. One bar on top: `Changes apply to new runs only.`, `Discard`, `Save` (disabled without changes). `Save`
    stores every changed part; when one part is refused, its message shows in its section and the unsaved parts stay as edited.
    Companies lists the sources with their company count and `Remove`; `Add companies` opens the page `/setup/companies` with three
    searchable lists of fixed height (portfolio or index, theme, single companies) and `Upload a list` (a CSV or text file, one
    name, ticker, ISIN or registry id per line; lines not found or not clear are listed and nothing is added for them). Its foot shows
    `<n> companies`, the duplicates removed and how many have no report. Documents: a row per kind and one choice `Start a run`:
    `By hand` or `When a new report arrives`. Schema: name, version, field count, `Compare with Design Studio` (page `/setup/schema`)
    and the add-ons. Checks and Review are the content of today's Rules page, Settings of today's Settings page. Missing
    companies or a missing schema show amber in their section, and on top `A run cannot start yet.`.
14. **Overview** without any value shows `Get started`: `Set up` (`Done` when `blocked` is empty, else `Next`), `Test on 3 to 5 companies` (opens
    the Workbench; `Done` after a finished dry run) and `Run all companies` (opens the run dialog; `Done` after a finished run). The first step not done reads
    `Next`, those after it `Later`. With values it shows the project's own content (slices 3 to 6); a project people added gets the one of ESG.
15. **Start a run** is a dialog on Overview and Runs: the three scopes with their counts (`Companies with a new report: 3`), documents,
    schema version, expected cost (`Not known yet, no run has finished` when null), cost limit, and `Approved values stay until a person
    decides a new one.`. `Start` opens the run on the Runs page. It replaces the button `Start extraction`. With add-ons the dialog
    asks for the schema first.
16. **Runs** shows the project's runs; the chosen run's companies with status and, for a run with failures, `Run <n> again` (n = the failed companies), which
    posts scope `all` with their `company_ids`. The right panel shows the steps of the chosen company.
17. **Review** with nothing open shows `Nothing left to review`, the decisions by kind with counts and a link to Results.
18. **Results** has `Hand over dataset`. The page `/results/handover` shows approved, confirmed not disclosed and still open counts, a choice
    of the year (default `default_year`), the schema version and the next version number; `Hand over` creates it and lists the versions with `Export CSV` each. No receiver
    is named (see Non-goals), except for Proxy USA, whose release already reaches Proxy Desk.
19. **Calibration** needs 20 reviewed values (final decisions as `calibration.read_values` counts them over `project_runs` of the main schema).
    Below that and without a finished analysis it shows `Not enough decisions yet`, `<n> of 20 reviewed values` and no button.
    `GET .../calibration/status` returns `{"reviewed": int, "needed": 20, "runs": [{"run_id","created_at","values","review","share_pct"}]}`,
    the page draws the share sent to review per run from it. The existing analysis and its `Try in workbench` stay.
20. **Lists.** Every list or table that can hold more than 12 rows scrolls inside its own region of fixed height, and one of companies, fields,
    bonds, meetings or themes has a search field above it. A viewer sees every page without the buttons that change something, and the line `You can view this project.`.

### Slice 3, ESG

21. **Overview:** companies read, fields decided, fields needing you, last dataset version; a bar per company or per indicator
    (switch) with approved, not disclosed, needs you and not reviewed; next steps. A year choice starts at `default_year`.
    **Results** has three views in the address (`view=prior|sector|all`, `prior` without one), and
    `Export report` and `Export CSV` in the head of each, exporting the same as today: *Prior year*: one indicator, a row per company with the
    newest years (as many as `prior_years` + 1), the change in percent (points for `%`), a bar for the change. *Sector*: one
    indicator and year, per sector the companies' values and the median. *All values*:
    today's results table (one column per field, one row per company, coloured by status) with its choice of add-on and sector; it stays the only view of projects people added.
    A row opens the company: all its indicators with prior year, sector median, status, and the source in the right panel.
    **Rules of the comparison:** only `approved` and `calculated` values count; a change needs both years, units that compare and a prior value
    above 0, else `–`; a sector median needs at least three companies with counted values that compare, else the text
    `Needs 3 companies with an approved value`; values that do not compare with the field's unit are listed but not counted; changes read `+10.0 %` or, for `%` fields, `+2.0 points`; a company without a sector is grouped under `No sector`. Open values show amber and do not count.
    **Units:** units with the same meaning compare and count together (`€ million`, `EUR million`, `EUR bn`); nothing is exchanged between
    currencies, and a unit ARP cannot place for certain (a bare `$`, a ratio, a count, an unknown one) compares only with the same text. A median
    is shown in the unit of its middle value. A value whose scale only the report's text states (stored `1.2 €`, printed `€1.2 billion`), or
    states differently, is listed but never compared, until a correction names another unit. Stored values and the unit a cell shows stay as they are.

### Slice 4, Proxy USA

22. **Meetings** come from the stored voting data of the project's companies. `GET /api/argus/projects/proxy-usa/meetings?until=<date>` (signed
    in) returns meetings from today to `until` (default today + 90 days; with `past=true` the last 365 days), by cut-off date, those without one
    by meeting date. One of source `vds` is left out when a filed meeting of the same ISIN and UTC day exists. Each has `meeting_id, company, meeting_date, cutoff_at, items, for, against, abstain, open, facts_missing, differs, reasons_missing,
    provider_received, steps {filing, facts, recommendation, compared, released}` with each step `done | needs_you | waiting`, and `released_at`.
    An item is *open* while it has no recommendation or its `final_direction` is `refer`; a person's override closes it at once, without a second
    person (the proxy team checks the released research independently in Proxy Desk). A *deviation* is a provider direction that is present and differs
    after `withhold` counts as `against`; with several providers one reason per item covers all of them. For a released meeting the directions are those of its freeze snapshot.
    - *filing* is done when the meeting has a fact read from a document. *facts* `needs_you` while a rule misses a fact
      (`facts_missing`, distinct fact and director). *recommendation* `needs_you` while an item is `refer`. *compared* is done when a provider
      covers at least one item and every deviation has a reason, `needs_you` when a reason is missing, `waiting` without provider data.
      *released* is done when the meeting is frozen. A step after one that is not done is `waiting`; *released* does not wait for *compared* when no
      provider data exists.
    The route is in the API router; the voting side is one function in `arp.domains.stewardiq.public`. For any other project the route is 404.
23. **Pages:** overview (counts, the meetings with five dots, `Needs you`); results with one row per meeting; the meeting with its items (ARP's
    recommendation, because, provider, compared) and the item's rule, value, limit and source in the right panel. Provider cells read
    `Not received` until a file covers the item; Setup has `Voting provider` with the existing file upload, and `Guidelines` shows the active
    policy's name, version and rules read-only with a link to Proxy Desk (`This version has no rules yet.` for one without).
    **Deciding:** a missing fact is entered on the Review tab with value, page and quote from the meeting's document through the existing fact route, then the
    meeting is evaluated again. The rules read only facts whose quote is in the document, so a quote that is not found is not saved and the page says
    `This passage is not in the filing.` (the review route checks it first: `POST .../meetings/{meeting_id}/facts`, 422). What the filing does not say is
    decided on the item. An item no rule can decide gets a direction and a reason (at least 20 characters, the existing override).
    A deviation from the provider needs a reason of at least 10 characters: `PUT .../meetings/{meeting_id}/reasons/{item_id}` with
    `{"reason"}` (analyst), stored under `vote_deviation_reasons` with author, time and the directions of ARP and of each provider; it counts only while
    they are the ones it was written for. A shorter one is 422 `Write a reason of at least 10 characters`. The field is prefilled with a sentence made from rule, value and limit.
    **Release:** `POST .../meetings/{meeting_id}/release` (analyst) checks that no item is open (409 `Decide every item first.`), no missing
    reason (409 `Give a reason for every deviation.`), then freezes with the existing function. `Reopen` uses the existing route. The old freeze
    route stays as it is for its other callers.
    Corrections by the proxy team (`/corrections`) of the project's meetings show on Calibration with a link to the policy in Proxy Desk.
    `Read the filing` starts the existing SEC reading of one meeting; nothing starts it by itself in this spec.

### Slice 5, Themes

24. **Overview:** per theme its version, companies, High / Medium / Low, last run and open values, all from the stored source. From this slice on a theme
    that Theme Lab sends is not taken: it shows on top as `New from Theme Lab`, its companies are not in `universe`, and an earlier version stays;
    the send stores only the source with its schema reference and leaves the project's schemas as they are.
    `POST .../themes/{theme_id}/take` (analyst) takes it, copies its schema (as main schema when there is none, else as an add-on) and
    drops earlier versions of the same theme and their add-on; `POST .../themes/{theme_id}/drop`
    (`Keep version <n>`) removes the new one and changes no schema. Both are 404 for an unknown theme and 409 `This theme is taken already.` for a taken one. Two tests in
    `test_theme_builder_api.py` that expect the direct entry change with this slice.
    **Results:** per theme a row per company: rating, revenue share for up to three years with a small bar chart, evidence date (`rated_at`), status.
    The revenue share is the value of the theme's field in `setup.revenue_share_fields`; Setup has a choice per taken theme. A new version keeps the
    same field of its own schema, and a removed theme takes its choice along.
    Without a chosen field the column reads
    `No field chosen`, with a field but no value `Not stated`. Evidence older than `evidence_months` shows `Evidence too old`.
    A field of another theme's schema never counts as a theme's revenue share; Setup offers none when the theme's own schema is not in the project.
    **Automatic runs** read the schemas of the taken themes and the main schema. While themes are taken, a main schema that Theme Lab made is left
    out unless its version is one of them, so a removed theme costs nothing.

### Slice 6, Green Bonds

25. **Bonds.** ARP does not know which held bonds are green, so a person picks them: Setup → Bonds lists the positions of all portfolios
    whose `asset_class` is `corporate_bond` or `government_bond` (search, filter by portfolio, fixed height) and stores the picked ids in `setup.bonds`. The line
    `ARP has no green label for bonds yet. Pick the ones to follow.` stands there. The issuers of the picked bonds join
    `universe` (decision 2); no portfolio has to be added for that, and no other company comes with them.
    `GET .../bonds` returns per picked bond `security_id, name, isin, currency, company_id, issuer, held_eur, portfolios: [{"id","name","held_eur"}], last_report:
    {"title","published_at"} | null, report_due, report_overdue`. `held_eur` is the newest snapshot's market value, null when the holdings
    have none. A bond without a linked company shows `Issuer not in the register`.
    `report_due` is the issuer's latest fiscal year end before today plus `report_due_months`; null without a known year end. Overdue: due
    before today and no document of the project's kinds published after that year end (`first_seen_at` counts
    for one without a publication date).
26. **Schema preset** `sch_green_bond_report` (installed on demand like the others), 12 fields: `gb_issue_size`, `gb_allocated_amount`,
    `gb_use_renewable_energy`, `gb_use_power_grids`, `gb_use_green_buildings`, `gb_use_clean_transport`, `gb_use_other`, `gb_unallocated_amount`
    (amounts, not negative), `gb_refinancing_share` (0 to 100 %), `gb_avoided_co2` (t per year, not negative), `gb_installed_capacity` (MW, not
    negative), `gb_impact_method` (text). Checks: allocated amount not above issue size; the five uses sum to the allocated amount, tolerance 1 %. Its fields start as
    drafts: it was never run with a model, and an approver releases it once in Design Studio as every schema. Until then the project page
    says `The schema Green bond report is not released yet.` with a link to Design Studio.
27. **Pages:** overview with a bar per bond (share allocated by use, from fields copied from the preset, found by `source_field_id`); results by
    bond and by portfolio; a bond's page; a page for a missing report with upload (`POST .../documents` of
    decision 5, kind annual or sustainability report), a link to StewardIQ's engagements and `Accept for this year` (`PUT .../bonds/{security_id}/accepted` with
    `{"fiscal_year": int}`, the calendar year of the year end; the bond then is not overdue for that year). ARP stores values per company, not per bond, so
    with more than one picked bond of an issuer the page says `The report covers all bonds of <issuer>.`. Coupon, maturity, nominal and our
    share of capacity do not appear. A project schema without these fields shows `Copy the schema Green bond report to see the use of proceeds.`.

## Retired rows of earlier specs

Their hidden tests retire with slice 2: `argus-projects` AC-44, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50, AC-51, AC-53, AC-57, AC-58, AC-59, AC-60, AC-61, AC-78;
`argus-projects-extras` AC-14, AC-15, AC-16, AC-30, AC-38, AC-44; `sector-schemas` AC-43, AC-73, AC-74, AC-92; `argus-annual-report` AC-8. The behaviour behind them stays and is covered by the rows below.

## Acceptance

"Demo stack" is the app of `backend/scripts/e2e_stack.sh up` with rows seeded through the database or API. "Values stored" means finished
project runs with results and decisions. Browser rows run at 1440 px unless they say otherwise.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | a migrated database | `GET /api/argus/projects/esg` | `setup` is `{"sources": [], "auto_run": false, "prior_years": 2, "report_due_months": 9, "evidence_months": 12, "revenue_share_fields": {}, "bonds": [], "themes_taken": [], "reports_accepted": {}}` | holdout |
| AC-2 | 1 | a database at head | `arp db upgrade`, then `arp db current` | no error; one head | unit |
| AC-3 | 1 | portfolio P holds companies A and B; analyst | `PUT .../esg/setup` with a `list` source for P and a `companies` source with B and C | 200; `universe` is `[A, B, C]` (P's companies by name, then C); `rev` unchanged | holdout |
| AC-4 | 1 | the same sources, C without a document | `POST .../esg/setup/preview` | `companies` 3, `duplicates` 1, `without_report` counts C; `GET .../esg` unchanged | holdout |
| AC-5 | 1 | `esg` with a `list` source for P; a new snapshot of P adds company D and drops A | `POST .../esg/runs` with scope `all` | afterwards `universe` holds D and not A | holdout |
| AC-6 | 1 | the same change of P | the worker's hourly pass runs | `universe` holds D and not A | unit |
| AC-7 | 1 | a project with sources | `PATCH` with `universe` `[A]` | `setup.sources` is one source of kind `companies` with `company_ids` `[A]` | holdout |
| AC-8 | 1 | analyst | `PUT .../setup` with a list id `portfolio:nope` | 422, detail `Unknown company list: portfolio:nope.`; project unchanged | holdout |
| AC-9 | 1 | viewer | `PUT .../setup`; `POST .../runs`; `POST .../datasets`; `POST .../schema/take` | 403 each | holdout |
| AC-10 | 1 | `esg` empty; then with companies | `GET .../run-plan` | `blocked` is `["Choose companies first.", "Copy a schema first."]`, then `["Copy a schema first."]` | holdout |
| AC-11 | 1 | A and B with an annual report, C without a document; A read by a finished project run after its report arrived, B never | `GET .../run-plan` | `scopes.all.companies` is A, B; `scopes.new.companies` is B | holdout |
| AC-12 | 1 | universe A, B, C; the newest finished run had A (completed) and B (failed) | `GET .../run-plan` | `scopes.failed.companies` is B only | holdout |
| AC-13 | 1 | one completed project run, 2 completed companies, cost 1.00 USD | `GET .../run-plan` | `cost_per_company_usd` 0.5 and `scopes.all.expected_cost_usd` 0.5 times its number of companies | holdout |
| AC-14 | 1 | no finished run | `GET .../run-plan` | `cost_per_company_usd` and each `expected_cost_usd` are null | holdout |
| AC-15 | 1 | a ready project with A and B | `POST .../runs` `{"scope": "all"}` | 201 with `run_id`; the run's manifest has 2 companies, `params.project_id` `esg`, `params.project_rev` the project's `rev` and `params.schema_version` the project's version | holdout |
| AC-16 | 1 | that run is still going | `POST .../runs` again | 409, detail `A run of this project is still going.` | holdout |
| AC-17 | 1 | `auto_run` true and B new; then `auto_run` false | the worker's hourly pass | one run with B only, started by `New report`; with false no run | unit |
| AC-18 | 1 | value 10 approved for A, field F, 2025; a later run finds 12, routed to review | `GET .../results` for F | value 10, status `approved`; after 12 is approved: 12 | holdout |
| AC-19 | 1 | values for 2025, 2024 and 2023 | `GET .../matrix?years=2` | `years` `[2025, 2024]`; no cell of 2023; companies in universe order with `sector` | holdout |
| AC-20 | 1 | the source schema got a released version 2 with one changed instruction and one added field | `GET .../schema/compare` | `taken_version` 1, `newest_version` 2; two entries with `change` `changed` and `added`; `same` is the number of other fields | holdout |
| AC-21 | 1 | the same; the project's copy of the changed field has `max_value` 80 | `POST .../schema/take` with both ids and version 2 | the project's schema is one version higher and released; the field has the new instruction and still `max_value` 80; the added field exists; `source_schema_ref.version` 2 | holdout |
| AC-22 | 1 | the same with only the added id | the same | the changed field keeps the project's instruction | holdout |
| AC-23 | 1 | 2 companies, 3 fields; 2 cells approved, 1 confirmed not disclosed, 1 open, 2 never read | `POST .../datasets` | 201; `version` 1; `counts` `{"approved": 2, "not_disclosed": 1, "open": 3}`; 3 values | holdout |
| AC-24 | 1 | version 1 exists; then an approved value is corrected | `POST .../datasets`, then read versions 1 and 2 | version 2 has the corrected value, version 1 the old one | holdout |
| AC-25 | 1 | no decided value | `POST .../datasets` | 409, detail `No approved value to hand over.` | holdout |
| AC-26 | 1 | two parallel `POST .../datasets` | | versions 1 and 2 both exist | unit |
| AC-27 | 1 | a version with a value text `=1+1` | `GET .../datasets/1.csv` | header `company_id,company,field,value,unit,status,page,quote,reviewer`; the cell reads `'=1+1` | holdout |
| AC-28 | 1 | any sequence of setup, schema, rules, run and dataset calls | after each | a stored dataset version never changes and version numbers have no gap | unit (state model `D1: a dataset version never changes`) |
| AC-29 | 1 | approved ratings of a theme in Theme Lab, slices 1 to 4 | `POST .../send`, then `GET /api/argus/projects/themes` | `setup.sources` has a `theme` source `<taxonomy_id>:<version>` with its companies and ratings; `universe` holds them (from slice 5 on AC-66 replaces the second half) | unit |
| AC-30 | 2 | demo stack | open `#/argus/projects/esg` | the tabs read Overview, Setup, Workbench, Runs, Review, Results, Calibration in this order | holdout |
| AC-31 | 2 | | open `#/argus/projects/esg/settings` and `/rules` | the address becomes `#/argus/projects/esg/setup` each | holdout |
| AC-32 | 2 | `esg` empty, a portfolio with companies and a released schema exist | on Setup click `Add companies`, tick the portfolio, click `Add <n> companies`; choose the schema and copy it; set `Cost limit` 10; `Save`; reload | the portfolio is listed with its company count; the schema shows version 1; `Cost limit` reads 10 | holdout |
| AC-33 | 2 | `esg` without schema | open Setup | the text `A run cannot start yet.`; `Start a run` on the overview is disabled | holdout |
| AC-34 | 2 | a copied schema whose field has maximum 100 | on Setup set the maximum 80, `Save`, reload | 80; the schema version is 2 | holdout |
| AC-35 | 2 | `Add companies` | upload a text file with one known ISIN and the line `Nobody Inc 99` | the known company is added to the choice; `Nobody Inc 99` is listed as not found | holdout |
| AC-36 | 2 | a portfolio with 200 companies on `Add companies` | open the page | each of the three lists has a search field and scrolls inside its own region; the page itself does not grow with the list | evaluator |
| AC-37 | 2 | `esg` set up, no run yet | open the overview | `Get started`: `Set up` `Done`, `Test on 3 to 5 companies` `Next`, `Run all companies` `Later` | holdout |
| AC-38 | 2 | a ready project, stand-in extractor, 2 companies with reports | click `Start a run`, choose `All companies`, `Start`; wait; reload Runs | the run is listed as completed with 2 companies | holdout |
| AC-39 | 2 | no finished run | open the dialog | expected cost reads `Not known yet, no run has finished` | holdout |
| AC-40 | 2 | a run with one completed and two failed companies | on Runs choose it, click `Run 2 again` | a new run with only the two failed companies | holdout |
| AC-41 | 2 | no open review item, 3 decided values | open Review | `Nothing left to review` and the counts per decision | holdout |
| AC-42 | 2 | approved values | Results → `Hand over dataset` → `Hand over`, reload | `Version 1` is listed with its number of values and `Export CSV` | holdout |
| AC-43 | 2 | 12 reviewed values, no analysis yet | open Calibration | `Not enough decisions yet` and `12 of 20 reviewed values`; no `Run analysis` button | holdout |
| AC-44 | 2 | a newer schema version in Design Studio | Setup → `Compare with Design Studio`, tick one change, `Take 1 change`, reload Setup | the schema shows the next version | holdout |
| AC-45 | 2 | a viewer | open every tab | no `Save`, `Start a run`, `Hand over` or `Run analysis`; `You can view this project.` shows | holdout |
| AC-46 | 2 | 390 px, dark and light | open Overview, Runs, Review, Results | only these four tabs; no horizontal page scroll; nothing cut off | evaluator |
| AC-47 | 2 | a project added by a person | open each tab | the same shell as `esg` | evaluator |
| AC-48 | 3 | `esg` with 2 companies, 3 fields and the cells of AC-23, all of one year | open the overview | `Fields decided` `3 of 6`; a bar per company; the switch `By indicator` shows one bar per field | holdout |
| AC-49 | 3 | F approved 2025: 110, 2024: 100, same unit | open Results, view Prior year, F | the row shows 110, 100 and `+10.0 %` | holdout |
| AC-50 | 3 | F approved 2025, 2024 open; and one with units `EUR` and `USD` | the same | the change reads `–` for both | holdout |
| AC-51 | 3 | sector S with approved values 10, 20, 60, an open one 90 and an approved one in another unit; sector T with two values | view Sector | S median 20; T reads `Needs 3 companies with an approved value` | holdout |
| AC-52 | 3 | the same | view All values, click a cell, reload | the right panel shows value, status and source; after the reload the view is still All values | holdout |
| AC-53 | 3 | a company in Results | click it | its page lists every field of the schema with newest year, prior year and status; `All companies` leads back | holdout |
| AC-54 | 3 | ESG pages, 1440 and 390 px, dark and light, against the prototype | open each | same structure, no overlap, no invented value | evaluator |
| AC-55 | 4 | company A of `proxy-usa` with an upcoming filed meeting and its `vds` twin (same ISIN and day), B outside the project with one | `GET .../proxy-usa/meetings` | exactly one meeting, A's filed one; for project `esg` 404 | holdout |
| AC-56 | 4 | active guidelines with rules; a meeting with one fact read from a document and 2 items, one `refer` missing one fact, the other decided; no provider file | the same | `facts_missing` 1, `open` 1, `provider_received` false, `steps` filing `done`, facts `needs_you`, recommendation, compared and released `waiting` | holdout |
| AC-57 | 4 | no provider file | open the meeting | each provider cell reads `Not received`; no provider direction appears | holdout |
| AC-58 | 4 | the meeting of AC-56 with its document | on Review enter the missing fact with a quote from the document and save; open the meeting. First try a quote that is not in it | the wrong quote shows `This passage is not in the filing.` and stores nothing; then the item has a recommendation and `facts_missing` is 0 | holdout |
| AC-59 | 4 | no item open, provider says For, ARP Against on one item | `POST .../release`; `PUT` a reason of 10 characters; release again | 409 `Give a reason for every deviation.`; 200; 200 and the meeting has a freeze version 1 | holdout |
| AC-60 | 4 | that reason, then the item's recommendation changes to Abstain | `GET .../meetings` | `reasons_missing` is 1 | holdout |
| AC-61 | 4 | an item still `refer` | release | 409 `Decide every item first.` | holdout |
| AC-62 | 4 | journey: the meeting of AC-56 | from the overview open the missing fact, decide it, open the meeting, `Release to Proxy Desk`, reload; then `Reopen` with a reason, reload | `Released` with date and version 1, dots 1, 2, 3 and 5 done and the fourth grey; after the second reload the button `Release to Proxy Desk` is back | holdout |
| AC-63 | 4 | Setup of `proxy-usa`, active guidelines with rules | open it | `Guidelines` lists the rules without an input; `Voting provider` has the upload | holdout |
| AC-64 | 4 | a correction by the proxy team on A's meeting | open Calibration | it is listed with old and new direction and reason | holdout |
| AC-65 | 4 | Proxy pages, both widths and themes, against the prototype | open each | same structure, no overlap, no invented value | evaluator |
| AC-66 | 5 | a theme with approved ratings just sent from Theme Lab | open `#/argus/projects/themes` | `New from Theme Lab` with its name and number of companies; `universe` does not hold them; `schema_ref` and `addons` are unchanged | holdout |
| AC-67 | 5 | the same | `Take over`, reload | the theme is in the list with High / Medium / Low counts equal to Theme Lab's; `universe` holds its companies | holdout |
| AC-68 | 5 | version 1 taken, version 2 sent | open the overview; `Take version 2` | version 2 alone is in the list; companies only in version 1 leave `universe` | holdout |
| AC-69 | 5 | no entry in `revenue_share_fields` | open Results | the revenue share column reads `No field chosen` for every company | holdout |
| AC-70 | 5 | the field chosen, values 22, 25, 31 for A and none for B | the same | A shows 31 % and three bars; B `Not stated` | holdout |
| AC-71 | 5 | `evidence_months` 12, a rating 14 months old | the same | `Evidence too old` in that row only | holdout |
| AC-72 | 5 | Themes pages, both widths and themes, against the prototype | open each | same structure, no overlap, no invented value | evaluator |
| AC-73 | 6 | a portfolio with an equity, an ETF, a corporate and a government bond | open Setup → Bonds | the two bonds are offered, not the others; the line `ARP has no green label for bonds yet. Pick the ones to follow.` | holdout |
| AC-74 | 6 | no source; pick one bond of issuer A, `Save`, reload | | the bond is listed; `universe` is exactly `[A]` and `setup.sources` `[]`; after `Remove` on the bond and `Save` `universe` is `[]` | holdout |
| AC-75 | 6 | the bond, held in two portfolios at 10 and 15 million EUR | `GET .../bonds` | `held_eur` 25000000 with two portfolios | holdout |
| AC-76 | 6 | today fixed at 2026-12-23, fiscal year end `12-31`, `report_due_months` 9, no document published after 2025-12-31 | `GET .../bonds`; then accept 2025 | `report_due` 2026-09-30 and `report_overdue` true; then false | unit |
| AC-77 | 6 | the preset installed, released by an approver and copied; approved: allocated 100, renewable energy 60, green buildings 40 | open Results | allocated 100, main use `Renewable energy`; the overview bar shows 60 % and 40 % | holdout |
| AC-78 | 6 | a project schema without the preset's fields | open the overview | `Copy the schema Green bond report to see the use of proceeds.`; no bar | holdout |
| AC-79 | 6 | any state | open a bond's page | no coupon, maturity or nominal appears | holdout |
| AC-80 | 6 | the preset | build it | 12 fields with the ids of decision 26, all draft; uses of 60 and 30 against 100 allocated fail the sum check | unit |
| AC-81 | 6 | Green Bonds pages, both widths and themes, against the prototype | open each | same structure, no overlap, no invented value | evaluator |
| AC-82 | 1 | the rows of `argus-projects`, `argus-projects-extras`, `sector-schemas` and `argus-annual-report` that are not retired above | their tests run | they pass unchanged | holdout |
| AC-83 | 1 | an extraction without a project, and the global ledger | run it and read the ledger | as before this spec (existing tests pass unchanged) | unit |
| AC-84 | 1 | a computed value whose one input is approved and the other open | `GET .../matrix`; `POST .../datasets` | its status is `unreviewed` and it is not in the dataset; after the second input is approved it is `calculated` and in the next version | holdout |
| AC-85 | 1 | the added field's check names a second added field that is not chosen | `POST .../schema/take` with the first only | 422, detail `Take <second field> too.`; project unchanged | holdout |
| AC-86 | 1 | a manual and an automatic start at the same moment | | one run; the other start is refused (state rule `R1: never two active runs of one project and schema`) | unit |
| AC-87 | 1 | 2025 has 2 cells, 2024 has 5 | `GET .../matrix`; `POST .../datasets` without a year | `default_year` 2024, the dataset's `year` 2024 | holdout |
| AC-88 | 2 | `esg` with a copied schema | on Setup click `Add schema`, pick a version, label `Allocation`, confirm, reload; open `Start a run` | `Allocation` is listed on Setup with version 1; the dialog offers `Main schema` and `Allocation` | holdout |
| AC-89 | 2 | `esg` | on Setup choose `When a new report arrives`, `Save`, reload | the choice is kept; `setup.auto_run` is true | holdout |
| AC-90 | 2 | an analysis with two proposals and 6 reviewed values | open Calibration | both proposals show with `Try in workbench` | holdout |
| AC-91 | 2 | 200 companies in the project and 60 fields | open every tab of slices 2 to 6 | each long list has a search field and scrolls in its own region; the headline stays in place | evaluator |
| AC-92 | 3 | a `%` field approved 2025: 12, 2024: 10 | Results, Prior year | `+2.0 points` | holdout |
| AC-93 | 4 | a `refer` item | open it, choose `For`, write a reason of 20 characters, `Save`, reload | the item reads `For` and `By hand`; `open` falls by 1; release is possible without a second person | holdout |
| AC-94 | 4 | the provider says `withhold` on an item where ARP says `against`; a second item is not in the file | open the meeting | the first reads `Same`, the second `Not received`; no reason is asked for | holdout |
| AC-95 | 4 | a viewer; then an analyst with a reason of 9 characters | `PUT .../reasons/{item_id}`; `POST .../release` | 403 for both as viewer; 422 `Write a reason of at least 10 characters` | holdout |
| AC-96 | 4 | a deviation without a reason | open the item, change the prefilled text, `Save reason`, reload | the text is kept; `Reasons missing` falls by 1 | holdout |
| AC-97 | 4 | a released meeting; an override changes the live recommendation afterwards | open the meeting | it still shows the released direction (state rules `M1: a release never holds an open item or a deviation without a reason`, `M2: a released meeting's directions do not change until it is reopened`) | unit |
| AC-98 | 5 | version 1 taken, version 2 sent | `Keep version 1`, reload | version 1 stays, version 2 is gone; at most one taken version per theme after any sequence of send, take and drop (state rule `T1`) | unit |
| AC-99 | 5 | a taken theme; then a Setup page opened before the take is saved | read the project | the theme is still taken | holdout |
| AC-100 | 5 | a taken theme; a new run in Theme Lab reopens its ratings | open Results | the ratings are those that were sent | unit |
| AC-101 | 6 | an overdue bond | on its page upload a PDF as annual report; for another click `Accept for this year`; reload | the first lists the document as its last report; neither reads `Report missing` | holdout |
| AC-102 | 6 | the preset not released | open Green Bonds | `The schema Green bond report is not released yet.` with a link to Design Studio | holdout |
| AC-103 | 1 | `auto_run` true; B failed in the newest run and has no newer document | the worker's hourly pass | no run | unit |
| AC-104 | 1 | company C of the universe without a document | `POST .../documents` with an annual report for C, then `GET .../run-plan` | 201; C is in `scopes.all` and `scopes.new` | holdout |
| AC-105 | 1 | a taken theme with A and B in the project `themes` | `PUT .../esg/setup` with it as a `theme` source | `esg`'s `universe` is `[A, B]` | holdout |

Must not change: extraction routing, the global ledger, Proxy Desk pages, Theme Lab pages, the other Argus addresses (AC-82, AC-83).
