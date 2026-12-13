# Design Studio redesign, part 1: theme frameworks, Portfolio analytics and rules

Status: Draft 2026-12-12
Slug: `design-studio-redesign`
Risk: `risk:normal` for every slice (no DDL; slices 2, 3, 5 and 6 store JSON documents in `app_documents`)
Size: `L`, six slices, one PR each. Each slice PR says `Spec: design-studio-redesign` and has a line `Rows: AC-…` in its
description listing the rows of its slice (Slice column). A row of a later slice is skipped until that slice is on `main`.

## Summary

Design Studio (the workspace that was Transition Intel, renamed in PR #449) is where the house identifies a theme and
implements it: it turns a theme into a **theme framework** that ARP can assess companies and portfolios with. Part 1
builds the framework registry and builder, a flexible Portfolio analytics page, and screen rules that filter portfolio
companies into a universe that can be saved and sent on (to a StewardIQ programme, to extraction, or to plan
assessment). It is for the analysts who design themes and watch the house's portfolios.

1. **Slice 1, sidebar and overview.** Fixed sidebar groups `Frameworks`, `Portfolio`, `Schemas`, `Plans and barriers`,
   `Rules and scoring`; placeholder pages for the new screens; a new workspace purpose.
2. **Slice 2, Frameworks.** A versioned framework document (theme, standards, sectors, regions, unit, schema, four
   barrier pillars with criteria, a scoring rule engine of components, ordered when-then rules and grades, screen rules), a list page and a six-step builder, four-eyes ratification.
   `Climate transition` is seeded as the first live framework.
3. **Slice 3, Portfolio analytics.** `#/portfolio-monitoring` becomes `Portfolio analytics`. Its new first tab,
   `Analytics`, shows any metric of the semantic metric catalog for the portfolios picked in the page's pane, grouped by
   company, sector, country, portfolio or asset class, as a table, bars, a scatter or a line over month-ends, with saved
   views and CSV export.
4. **Slice 4, Financed emissions tab.** Today's StewardIQ Portfolio Monitor moves in as the tab `Financed emissions`,
   with a `Share` column; `#/portfolioMonitor` redirects there.
5. **Slice 5, Rules.** `#/transition/rules` lists today's alert rules and new screen rules on catalog metrics. A screen
   rule counts once a second person ratifies it.
6. **Slice 6, filter, save, send.** In `Analytics` grouped by company, ratified screen rules filter the rows; the
   result is saved as a universe and sent to a StewardIQ programme, `Extract data` or `Assess transition plans`.

Part 2 (pages that work inside the chosen framework: plan assessment, actions against barriers, the barrier matrix,
the scoring editor) is described at the end and gets its own amendment.

## Basis

- Mockup: https://claude.ai/artifact/MtXV7qiUqwqoESGXesagVJ (project folder `design-studio-redesign/`), on the approved
  A1+ B prototype with sample data. Reference for layout and wording; this text wins where they differ. Known
  differences: the mockup's analytics page has its own scope and date selects (here: the page's pane) and an alerts
  list (here: the `Alerts` tab); its plan page has a framework switch (part 2).
- Owner decisions, all 2026-12-12 Berlin: no stage bar, stages as sidebar groups, park `feat/transition-intel-redesign`
  (card 22:21); one portfolio page in Design Studio, "flexible monitoring of portfolios and portfolio groups across ESG,
  climate and other metrics and signals, with charts and tables over all information linked to single companies"
  (card); "Engagement screen kann gelöscht werden, Portfolio analytics kann Universen abspeichern und z. B. an StewardIQ
  senden; Funktionalität geht in Portfolio analytics vollständig auf" (22:49–22:50); "die gesamte Idee des Workspaces ist
  es, Themen zu identifizieren und umzusetzen; neue Theme-Frameworks anlegen ist zentral" (22:52); frameworks as the top
  sidebar group, the stage groups stay (card 22:54). Standing design rules: Marine and Schneeweiß tokens only, no thick
  bar on one side of any box or row, boxes only for a decision or a live agent, amber means a person must act.
- Code it builds on: `frontend/src/lib/sidebar.ts` (`sidebarGroupsFor`, `ARGUS_GROUPS`), `frontend/src/lib/processes.ts`
  (`WORKSPACES`), `frontend/src/lib/subTabs.ts`, `frontend/src/pages/PortfolioRiskMonitoringTool.tsx` with
  `PortfolioPaneProvider` and `PersistentSelectionPane` (selected portfolios, local portfolio groups, as-of date, "Send
  these companies to" with `onSendUniverse`), `GET /api/taxonomies` (Theme Lab themes), `GET /api/extraction/schemas/overview`
  (schemas), the semantic layer (`GET /api/semantic/metrics`, `query_engine.aggregate_holdings`, grant
  `holdings_reader`), `GET /api/portfolio/monitor`, `POST /api/universe/from-companies` and `save_universe`,
  `GET /api/outputs?kind=universe`, `GET /api/stewardship/programmes[/<id>]`, `arp.domains.stewardiq.public.ProgrammeLog`,
  `arp.domains.data_hub.public.legacy_keys`, `arp.storage.portfolio_store.portfolio_directories`.

## Decisions taken (defaults; the owner can change them in a word)

1. Sidebar order: Frameworks, Portfolio, Schemas, Plans and barriers, Rules and scoring.
2. Scoring is a rule engine per framework (owner 2026-12-12 22:58 Berlin: "scoring must be designed more flexible, like a
   rule engine"): weighted components, then ordered when-then rules, then grades. A framework references a schema of the Schema Workbench by id; it does not copy indicators. Its barrier pillars are
   fixed to the four the house uses (Regulation, Technology, Demand, Economics); criteria are free text per pillar.
3. Framework versions: one `live` version at most per framework; editing a live framework starts a new `draft` version;
   ratifying a version makes it `live` and the previous live one `retired`. Ratify is four-eyes (role `approver`, not
   the version's author).
4. Part 1 stores and shows frameworks; assessing companies inside a chosen framework is part 2. Today's transition
   screens keep working as the `Climate transition` framework.
5. `Schema Workbench` in the sidebar links the central Definitions page `#/definitions/extraction`, which stays Argus
   View's route (it shows Argus View's sidebar there, with its `Definitions` link unchanged).
6. Analytics takes scope and date from the page's pane, so the page has one picker. No portfolio picked means all.
7. Saved analytics views hold measures, grouping and display, not the scope; every user sees every view; only the
   author deletes one. The built-in view `Financed emissions` comes first and cannot be deleted.
8. Analytics figures need the grant `holdings_reader`, as `aggregate_holdings` does today.
9. Screen rules test one catalog metric each and apply to company rows only. Alert rules stay as they are.
10. Saving a universe and the StewardIQ handoff map each registry company (UUID) to its universe id with `legacy_keys`;
    a company with none is reported as skipped.
11. Old addresses keep working: every `#/transition/*`, `#/transitionBarrier`, `#/portfolio-monitoring/<tab>`, and
    `#/portfolioMonitor` (a redirect from slice 4). There is no `#/transition/screen`.
12. Inner screen labels stay as on `main` (`Plan Analysis`, `Extraction Schemas`, ...); part 2 renames them.
13. Part 2 does not build on the endpoints of branch `integration/transition-pipeline-v2` (review 2026-12-12: untyped
    dicts, duplicates the barrier engine and the Scorecard Builder); its amendment defines its own response models.

## Users, fixtures, run order

- e2e users (`config/users.e2e.json`): `t_analyst1` → user `analyst1`, role `analyst`; `t_approver1` → `approver1`;
  `t_approver2` → `approver2`; `t_viewer1` → `viewer1`. Slice 3 adds `{"token": "t_monitor1", "user_id": "monitor1",
  "name": "monitor1", "role": "analyst", "roles": ["holdings_reader"], "note": "e2e test only # gitleaks:allow"}`.
- **Demo stack**: the app as `backend/scripts/e2e_stack.sh up` leaves it (demo pack seeded).
- **F1 stack**: the same app after loading Fixture F1 of `2026-11-29-stewardiq-portfolio-monitor-design.md` as that spec
  describes. Under F1: Alpha Power (Utilities, DE) holds 120,000,000 EUR (P1 100,000,000 in `A-EQ`, P2 20,000,000 in
  `A-BD`), Beta Steel (Materials, FR) 50,000,000 (P1), Gamma Soft (Information Technology, US) 30,000,000 (P2); P1 "Fund
  One" also has a 2026-06-30 snapshot with Alpha 999,000,000; P2 "Fund Two" has no snapshot before 2026-09-30.
  `GET /api/portfolio/monitor`: financed emissions Alpha 60.0, Beta 50.0, Gamma 0.0 ktCO2e (total 110.0).
- Demo company: the demo pack has no registry company that is held in a portfolio and maps to a universe id. Rows that
  need one create it: a registry company held in a portfolio and mapped to a universe id (the universe id is in the house
  universe where the row sends to StewardIQ).
- Run order: Demo-stack rows run first; F1 rows run after them in one suite that loads F1 at its start. A row's
  Given says which stack.
- Rows that create documents name them `AC-<n> <random>` (random = 8 hex) and create everything they need themselves.
- API rows send `Authorization: Bearer <token>`; UI rows sign in with the named token. A row naming no user uses
  `t_monitor1`.

## Slice 1: sidebar groups and overview

`sidebarGroupsFor(w)` returns, for `w.id === "transitionIntel"`, the fixed `DESIGN_STUDIO_GROUPS` (new constant next to
`ARGUS_GROUPS`):

| Group title | Links in this order (label → address) |
|-------------|----------------------------------------|
| `Design Studio` | `Overview` → `#/transitionIntel` |
| `Frameworks` | `Frameworks` → `#/transition/frameworks`; `New framework` → `#/transition/frameworks/new` |
| `Portfolio` | `Portfolio analytics` → `#/portfolio-monitoring` |
| `Schemas` | `Schema Workbench` → `#/definitions/extraction`; `Extraction Schemas` → `#/transition/schemas`; `Plan Indicators` → `#/transition/indicators` |
| `Plans and barriers` | `Plan Analysis` → `#/transition/plans`; `Transition Barriers` → `#/transitionBarrier`; `Policies & Pathways` → `#/transition/pathways`; `Evidence & Action-Barriers` → `#/transition/evidence` |
| `Rules and scoring` | `Scorecard` → `#/transition/scorecard`; `Rules` → `#/transition/rules`; `Assessments & Rankings` → `#/transition/assessments` |

`WORKSPACES` entry `transitionIntel` in `processes.ts`:

- `purpose`: `Identify themes and turn them into frameworks: what to read, what blocks it, how to score, and which portfolios it touches.`
- `screens`, in this order: `["#/transition/frameworks", "Frameworks"]`, `["#/portfolio-monitoring", "Portfolio analytics"]`,
  `["#/transition/schemas", "Extraction Schemas"]`, `["#/transition/indicators", "Plan Indicators"]`,
  `["#/transition/plans", "Plan Analysis"]`, `["#/transitionBarrier", "Transition Barriers"]`,
  `["#/transition/pathways", "Policies & Pathways"]`, `["#/transition/evidence", "Evidence & Action-Barriers"]`,
  `["#/transition/scorecard", "Scorecard"]`, `["#/transition/rules", "Rules"]`,
  `["#/transition/assessments", "Assessments & Rankings"]`, `["#/argus/new/transition_plan", "Transition Plans"]`.
  (`#/transition/frameworks/new` belongs to Design Studio through the `#/transition/frameworks` prefix.)
- `row`: the first eleven hrefs of `screens`, in that order; `more`: `["#/argus/new/transition_plan"]`.
- `processes`: a new first process and the two existing ones unchanged except two step labels:
  - New, `id` `framework`, `title` `Implement a theme`, `cadence` `When a theme is ready in Theme Lab`, `outcome` `A
    ratified framework that ARP can assess companies with.`, no `run`; steps `{ tab: "transition", sub: "frameworks",
    label: "Frameworks", does: "Pick a Theme Lab theme or start blank, set standards, sectors and unit.", handsOn:
    "Framework draft" }`, `{ tab: "transition", sub: "schemas", label: "Extraction Schemas", does: "Choose or build the
    schema ARP reads reports with.", handsOn: "Schema" }`, `{ tab: "transition", sub: "frameworks", label: "Ratify",
    does: "A second person ratifies the version; it goes live.", handsOn: "Live framework" }`.
  - `monitor`: step `Monitoring & Alerts` becomes `Alerts`. `climate`: step `Risk Monitoring` becomes `Portfolio analytics`.

`#/transition/frameworks`, `#/transition/frameworks/new` and `#/transition/rules` render, until their slice lands, a
`ScreenHead` with crumbs `Design Studio / <title>`, `h1` `Frameworks`, `New framework` or `Rules`, and the paragraph
`This page comes with the next Design Studio update.`

Retired in the slice 1 PR, listed in its description: `app-layout-linear` AC-11 (derives Design Studio's groups from
processes); `transition-intel-linear` AC-1, AC-3 and AC-44 (expect the crumb `Transition Intel`; already failing on
`main` since PR #449).

## Slice 2: Frameworks

### Document

`app_documents` through `JsonDocumentRepo`, namespace `design_studio_frameworks`, one document per framework version,
key `<framework_id>@<version>`:

```json
{"framework_id": "fw_<12 hex>", "version": 1, "name": "Water stress in semiconductors",
 "theme": {"source": "theme_lab", "taxonomy_id": "tax_…", "taxonomy_version": 2},
 "description": "", "standards": ["ESRS E3", "TNFD"], "sectors": ["Semiconductors"], "regions": ["Taiwan"],
 "unit": "m3 withdrawn", "schema_id": "sch_…",
 "pillars": {"regulation": ["Water permits"], "technology": [], "demand": [], "economics": []},
 "scoring": {"components": [{"id": "ambition", "name": "Ambition", "weight": 25, "inputs": ["tp_target_scope"]}],
             "rules": [{"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "blocks",
                        "action": "cap", "amount": 55}],
             "grades": [{"grade": "A", "min": 75}, {"grade": "B", "min": 55}, {"grade": "C", "min": 0}]},
 "rule_ids": [], "status": "draft", "author": "analyst1", "created_at": "<ISO UTC, microseconds>",
 "submitted_at": null, "ratified_by": null, "ratified_at": null}
```

- `theme.source`: `theme_lab` (with `taxonomy_id` and `taxonomy_version` of a Theme Lab taxonomy), `blank`, or `copy`
  (with `framework_id` and `version` of the copied framework).
- `status`: `draft` → `to_ratify` (submit) → `live` (ratify); a `to_ratify` version goes back to `draft` with `return`;
  a `live` version becomes `retired` when a newer version is ratified. Only a `draft` can be edited or deleted.
- `scoring` is a small rule engine. **Components** (each `id`, `name`, `weight`, `inputs` = indicator ids of the
  framework's schema or catalog metric ids) give the base score as their weighted sum. **Rules** then run in list order;
  each reads one thing (`reads`: `indicator` = an indicator id of the schema, `metric` = a catalog metric id, `barrier` =
  a pillar `regulation` | `technology` | `demand` | `economics` or `any_pillar`), tests it (`comparator`: `gt`, `gte`,
  `lt`, `lte`, `eq`, `missing`, `present`; `value` a number, a string, or `null` for `missing`/`present`; barrier values
  are `supports`, `partly`, `blocks`), and acts on the score (`action`: `cap`, `floor`, `add`, `subtract`; `amount` a
  number, the score stays within 0 to 100) or the grade (`set_grade`, `amount` a grade letter of `grades`). **Grades**
  map the final score to a letter: the first entry whose `min` the score reaches, from the top. Running the engine on a
  company is part 2; part 1 stores, validates and shows it.
- New frameworks get the default `scoring`: components (ids `ambition`, `levers`, `resources`, `governance`,
  `delivery`) Ambition 25, Levers 25, Resources 20, Governance 15, Delivery 15
  (empty `inputs`); rules `barrier any_pillar eq blocks → cap 55` and `barrier any_pillar eq partly → cap 70`; grades A
  75, B 55, C 0. Rule ids are screen rule ids (slice 5); before slice 5 the list stays
  empty and is not checked; from slice 5 a `PUT` with an id `GET /screen-rules` does not know → `422`, detail
  `Unknown screen rule: <id>.` (drafts are allowed).
- Seed, so every install has it: `GET /frameworks` and `GET /frameworks/fw_climate_transition` first write the
  document below when it is missing (idempotent, no duplicate on concurrent calls thanks to the fixed key): `fw_climate_transition` version 1, `name` `Climate transition`, `theme.source` `blank`, `standards`
  `["ISSB S2", "ESRS E1", "TPT", "GFANZ"]`, `sectors` `["Power", "Steel", "Cement", "Oil and gas"]`, `regions`
  `["European Union", "United States"]`, `unit` `tCO2e`, `schema_id` `transition_plan_indicators`, empty pillar lists,
  default scoring, `status` `live`, `author` `system`, `ratified_by` `system`.

### API (router `backend/arp/api/routers/design_studio.py`, prefix `/api/design-studio`)

Mounted with the app's `authorize` dependency (GET: viewer and up; POST, PUT, DELETE: analyst and up). Typed request and
response models in the OpenAPI export and a line each in `frontend/src/api/contract.ts`. Checks run in the order listed.

- `GET /frameworks` → `{"frameworks": [...]}`: per framework its newest version, sorted by `name` case-insensitive; each
  entry also carries `live_version` (int or null).
- `GET /frameworks/{framework_id}` → the newest version; `?version=n` → that version; unknown → `404`.
- `POST /frameworks` with `name` (required) and any other editable field → `201`, version 1, `draft`, `author` the caller.
  Blank `name` → `422`; same name as another framework ignoring case → `409`, detail `A framework with this name exists.`;
  `theme.source` `theme_lab` with a taxonomy id `GET /api/taxonomies/{id}` does not know → `422`, detail
  `Unknown Theme Lab theme: <id>.`; `copy` of an unknown framework → `422`; with `copy`, every field not sent is taken
  from the copied version.
- `PUT /frameworks/{framework_id}/versions/{version}` with any of the editable fields; fields not sent stay as they
  are; `scoring`, when sent, is replaced whole and must hold `components`, `rules` and `grades` (else `422`). Fields (`name`, `theme`, `description`,
  `standards`, `sectors`, `regions`, `unit`, `schema_id`, `pillars`, `scoring`, `rule_ids`; eleven in all) → `200`. Unknown → `404`;
  not `draft` → `409`, detail `Only a draft can be edited.`; caller is not the author → `403`, detail `Only the author can
  edit this draft.`; then `422` for: `pillars` keys other than the four; a scoring rule with an unknown `reads`,
  `comparator` or `action`; a `barrier` rule whose `value` is not `supports`, `partly` or `blocks`; a `set_grade` whose
  `amount` is not a grade letter of `grades`; grades whose `min` values do not strictly fall and end at 0 (detail
  `Grades must step down to 0.`).
- `POST /frameworks/{framework_id}/versions` → `201`, a new `draft` (newest version + 1) copied from the newest version,
  `author` the caller. A `draft` or `to_ratify` version already exists → `409`, detail `This framework already has an
  open version.`
- `POST /frameworks/{framework_id}/versions/{version}/submit` → `200`, `to_ratify`, `submitted_at` now. Not a `draft` →
  `409`; caller not the author → `403`; then completeness, `422` with the first failing detail: `Pick at least one
  sector.`, `Pick a schema.`, `Weights must add up to 100.` (component weights), `Unknown schema: <id>.` (not a
  known schema: the `schema_id`s of `GET /api/extraction/schemas/overview` plus the `preset_id`s of
  `GET /api/extraction/presets`, which include `transition_plan_indicators`).
- `POST /frameworks/{framework_id}/versions/{version}/return` (approver) → `200`, back to `draft`. Not `to_ratify` → `409`.
- `POST /frameworks/{framework_id}/versions/{version}/ratify` → `200`: unknown → `404`; role below `approver` → `403`,
  detail `Only an approver can ratify.`; caller is the author → `403`, detail `A second person must ratify this
  framework.`; not `to_ratify` → `409`, detail `Only a submitted version can be ratified.`; else `live`, `ratified_by`,
  `ratified_at`, and the previous `live` version becomes `retired`.
- `DELETE /frameworks/{framework_id}/versions/{version}` → `204`; not `draft` → `409`; not the author → `403`.

### Pages

`#/transition/frameworks`: crumbs `Design Studio / Frameworks`, `h1` `Frameworks`, lead `A framework turns a theme into
something ARP can assess: what to read in a company's reports, which barriers decide feasibility, how to score, and
which rules to watch.` Primary button `New framework` (analyst and up) → `#/transition/frameworks/new`. Table, one row per
framework from `GET /frameworks`, columns `Framework` (name, standards joined by `, ` below), `Sectors` (joined),
`Schema`, `Version` (`v<n>, <status label>`: `Draft`, `To ratify` in amber, `Live`, `Retired`). A row opens
`#/transition/frameworks/<framework_id>`.

`#/transition/frameworks/<framework_id>` opens the builder on the newest version; `#/transition/frameworks/new` opens
it empty. The builder: crumbs `Design Studio / Frameworks / <name or "New framework">`, `h1` the name (or
`New framework`), a step list on the left (`1 Theme`, `2 Schema`, `3 Barriers`, `4 Scoring`, `5 Rules`,
`6 Ratify and publish`, the open step has `aria-current="step"`), the step on the right, and `Back` / `Next: <step>`
buttons. Unless the version is a `draft` and the viewer is its author, every `input`, `select` and `textarea` of the steps is
   `disabled` and the add, move and remove buttons are hidden; a non-draft shows
`Edit as new version` (analyst and up), which calls `POST .../versions`.

1. **Theme**: a switch `From Theme Lab` | `Start blank` | `Copy a framework`. `From Theme Lab` lists `GET /api/taxonomies`
   (name, version, status), one `Use` button each; `Copy a framework` lists `GET /frameworks`. Fields `Name`,
   `Description`, `Reference standards`, `Sectors`, `Regions` (each a comma-separated text field stored as a list,
   trimmed, empty parts dropped), `Main unit`. On `new`, the first `Next` posts the framework and replaces the address
   with `#/transition/frameworks/<id>`; later steps save with `PUT` on `Next` and `Back`.
2. **Schema**: a select of the known schemas (as for submit: overview rows by `name`, then presets by `name`); each
   option's `value` is the schema id and its text the name; an id in both lists appears once, as its overview row and a link
   `Open in Schema Workbench` → `#/definitions/extraction`.
3. **Barriers**: the four pillars as rows (`Regulation`, `Technology`, `Demand`, `Economics`), each with its criteria as
   an editable list (`Add criterion`, remove per item).
4. **Scoring**, three parts. `Components`: a table (`Component`, `Weight`, `Built from` = its inputs) with `Add
   component`, remove per row, and the line `Total <sum>` (amber when not 100). `Rules`: an ordered table (`#`, `Reads`,
   `When`, `Then`) with `Add rule`, move up, move down and remove per row; `When` reads `<field label> <sign> <value>` (`>`, `≥`, `<`, `≤`, `=`), or
   `<field label> is missing` / `is present`; field labels are indicator names, catalog metric `name`s (keyed by
   `field_id`), `Regulation`, `Technology`, `Demand`, `Economics` or `Any pillar`, `Then` reads `Cap the score at <n>`, `Floor the score at <n>`, `Add <n>`,
   `Subtract <n>` or `Set the grade to <letter>`; the form for a rule offers indicators of the chosen schema, catalog
   metrics, or the pillars plus `Any pillar`. `Grades`: letter and minimum per row. (The mockup's `Try it on a company`
   trace is part 2.)
5. **Rules**: the screen rules of `GET /screen-rules` as toggle chips (`aria-pressed` for ids in `rule_ids`); before
   slice 5 the line `Rules come with the next Design Studio update.`
6. **Ratify and publish**: a decision box (the only box on the page) with a one-line summary `<name> v<n>: schema
   <schema name>, <criteria count> barrier criteria, <rule count> rules.` and, by state and viewer:
   `Submit for ratification` (draft, author); `Ratify` and `Return to author` (to_ratify, approver, not the author);
   the line `Waiting for a second person to ratify.` (to_ratify, otherwise); `Live since <YYYY-MM-DD of ratified_at, UTC>, ratified by <user_id>.`
   (live). A `422` or `409` shows its detail in the box.

## Slice 3: Portfolio analytics

### API (same router)

`POST /analytics` — body `{"portfolio_ids": [str] | null, "metric_ids": [str] (1 to 6), "group_by": "company_id" |
"sector" | "country" | "portfolio_id" | "asset_class", "as_of": "YYYY-MM-DD" | null}`. Response:

```json
{"as_of": "the request's as_of, else null", "group_by": "company_id",
 "metrics": [{"metric_id": "market_value_eur", "name": "Market value", "unit": "EUR", "aggregation": "sum",
              "covered_weight_pct": 100.0}],
 "rows": [{"key": "<company uuid>", "label": "Alpha Power", "values": {"market_value_eur": 120000000.0},
           "matched_rule_ids": []}],
 "rows_before_filter": 3}
```

- It calls `aggregate_holdings` once per metric with the same `portfolio_ids`, `group_by` and `as_of`, the caller's
  principal and the default trust floor, and joins the groups by `key`; a key one metric lacks has `null` for it.
- A holding's company is its security's registry company (`securities.company_uuid`) when set, otherwise the company
  its universe id (`UNIVERSE` alias) names; one with neither groups as `(unresolved)`.
- `label`: for `company_id` the registry company's name (`describe_companies`, as `PortfolioHoldingsSource` uses it);
  for `portfolio_id` the portfolio's name; otherwise the key. Key `(unresolved)` has label `Unresolved`.
- `portfolio_weight_pct` is the engine's (code-mode-eval D8): the group's market value over the market value of all
  picked portfolios, so the rows add up to 100 %; grouped by portfolio each row is that portfolio's own weight, 100 %.
  The page, Ask and code mode all get it from `aggregate_holdings`.
- `rows` sort by the first metric's value descending, `null` last, then `label` ascending.
- `covered_weight_pct` is `provenance.covered_weight_pct` of that metric's call (may be `null`).
- Caller without `holdings_reader` → `403`, detail `Requires role 'holdings_reader'`. Unknown metric → `422`, detail
  `unknown field or metric: <id>`. Empty or more than six `metric_ids`, or another `group_by` → `422`.
- The page sends the pane's `selectedPortfolioIds` (loading a saved pane group sets them), duplicates dropped; `null`
  when empty.

`POST /analytics/series` — body `{"portfolio_ids": [str] | null, "metric_id": str, "months": int (2 to 24, default 6),
"end": "YYYY-MM-DD" | null}`. The month-ends are the last day of each of the `months` months up to and including the
month of `end` (default: the server's UTC date minus one month), ascending; for each it calls `aggregate_holdings` with
`group_by` `portfolio_id` and that `as_of`. Response `{"metric_id", "unit", "labels": {portfolio_id: name}, "points":
[{"as_of", "values": {portfolio_id: float | null}}]}`; every portfolio in `labels` has a value in every point, `null`
where it had no holdings then. Same `403` and `422` rules.

`GET /analytics-views` → `{"views": [...]}`: first the built-in `{"view_id": "standard", "name": "Financed emissions",
"metric_ids": ["financed_emissions_pcaf", "waci", "portfolio_weight_pct"], "group_by": "company_id", "show": "table",
"author": null, "created_at": null}`, then saved views by `name` case-insensitive.

`POST /analytics-views` with `name`, `metric_ids`, `group_by`, `show` (`table`, `bars`, `scatter`, `series`) → `201`,
`view_id` `aview_<12 hex>`, `author` the caller, `created_at` now. Namespace `design_studio_analytics_views`. `422` when
`name` is blank, `show` `scatter` without exactly 2 metrics, or `series` without exactly 1. `409`, detail `A view with
this name exists.`, on a name taken ignoring case (the built-in one included).

`DELETE /analytics-views/{view_id}`: `standard` → `409`, detail `The built-in view cannot be deleted.`; unknown → `404`;
not the author → `403`, detail `Only the author can delete this view.`; else `204`.

### Page

`#/portfolio-monitoring`: crumbs `Design Studio / Portfolio analytics`, `h1` `Portfolio analytics`, lead `Pick portfolios
and a date above; every tab uses them.` The pane stays as it is. Shown tabs in order `Analytics`, `Alerts`,
`Company profiles` (`SUB_TABS` gains `{ id: "analytics", label: "Analytics" }` first; `SHOWN_SUB_TABS` =
`["analytics", "monitoring", "profiles"]`; `openingSubTab(undefined)` returns `"analytics"`).
`#/portfolio-monitoring/analytics` opens it; the other sub-addresses open what they open today.

The `Analytics` tab, top to bottom:

1. `Views`: a `role="group"` with `aria-label="Views"` holding a toggle button per view, in API order (the tabs sit
   in the existing `nav.sub-nav`); the built-in view is open first. Opening one sets measures,
   grouping and display.
2. Controls: `Group by` (`Company`, `Sector`, `Country`, `Portfolio`, `Asset class`), `Show` (`Table`, `Bars`, `Scatter`,
   `Over time`), `Measures, <n>`, `Save view`, `Export CSV`, and for the open view's author `Delete view`. `Over time`
   sets `Group by` to `Portfolio` and disables it.
3. The measure picker: every non-retired metric of `GET /api/semantic/metrics` as a toggle chip (`name`), under
   headings by `domain` (sorted, `null` as `Other`); at most six pressed, the rest `disabled` then. `Scatter` needs
   two, `Over time` one; otherwise the output reads `Scatter needs exactly two measures.` or `Over time needs exactly
   one measure.` and no request is sent.
4. Output from `POST /analytics` (`as_of` = the pane's date when its date mode is "as of", else `null`):
   - `Table`: first column the `Group by` label, then `<name> (<unit>)` per measure (name only without unit), values
     right-aligned, `–` for `null`; company labels link to `#/companies/<key>` except `Unresolved`. Below:
     `Coverage: <name> <covered_weight_pct rounded to 0 decimals>%` per measure joined by ` · ` (`n/a` for `null`).
     The table scrolls inside its own box when wider than the page.
   - `Bars`: the first measure, one bar per row, the first 12 rows, value and unit at the bar's end.
   - `Scatter`: x the first measure, y the second, label per point; rows with a `null` are left out and counted below:
     `<n> rows without both values.` (only when n > 0).
   - `Over time`: `POST /analytics/series` with the first measure, `months` 6; one line per portfolio, labelled at its
     last point.
5. `Save view` opens a dialog `Name` + `Save`; after `201` the view's button appears pressed; a `409` shows its detail.
6. `Export CSV` downloads `portfolio-analytics-<as_of or "latest">.csv`: header and rows of the table, raw numbers (empty
   for `null`), comma-separated, UTF-8; in `Over time`, one row per month-end and one column per portfolio name.
7. A `403` shows instead of the output `Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.`

Retired in the slice 3 PR: `transition-intel-linear` AC-23 (old lead) and `stewardiq-portfolio-monitor-design` AC-57
(old tab list).

## Slice 4: Financed emissions tab

- `SUB_TABS` gains `{ id: "emissions", label: "Financed emissions" }`; `SHOWN_SUB_TABS` =
  `["analytics", "emissions", "monitoring", "profiles"]`. The tab renders today's `PortfolioMonitor` content from
  `GET /api/portfolio/monitor`, its `h1` turned into an `h2` `Financed emissions`, its own portfolio filter removed: it
  sends the pane's single selected portfolio as `portfolio_id` when exactly one is selected, none otherwise.
- The issuer table gets a last column `Share`: `financed_emissions_ktco2e / kpis.financed_emissions_ktco2e * 100` with
  `formatPct` (`54.5%`); `–` when the total is 0. Not sortable; the default sort stays as on `main`.
- `#/portfolioMonitor` redirects with `replace` to `#/portfolio-monitoring/emissions`. StewardIQ's `screens` entry
  becomes `["#/portfolio-monitoring/emissions", "Portfolio Monitor"]` (same place in `screens` and `row`), a cross-link.
  `workspaceOfRoute` returns `transitionIntel` for `#/portfolio-monitoring` and every `#/portfolio-monitoring/*`
  before its longest-match rule, so that page shows Design Studio's sidebar.

Retired in the slice 4 PR: `stewardiq-portfolio-monitor-design` AC-41, AC-45 (its own portfolio filter, superseded
by AC-86) and every row of that spec that reads the `h1`
`Portfolio Monitor` (listed by id in the PR). Its other rows keep passing on `#/portfolio-monitoring/emissions`.

## Slice 5: Rules

A screen rule (namespace `design_studio_screen_rules`):

```json
{"rule_id": "srule_<12 hex>", "name": "Market value above 40m", "metric_id": "market_value_eur",
 "comparator": "gt", "threshold": 40000000.0, "status": "draft", "author": "analyst1",
 "created_at": "<ISO UTC, microseconds>", "ratified_by": null, "ratified_at": null}
```

States: `draft` → `ratified`; a `draft` can be deleted; a `ratified` rule cannot change or be deleted. Comparators `gt`,
`gte`, `lt`, `lte`, shown `>`, `≥`, `<`, `≤`. A rule matches a company row when the row's value for `metric_id` is not
`null` and compares true.

API (same router):

- `GET /screen-rules` → `{"rules": [...]}`, `created_at` descending, ties by `rule_id`.
- `POST /screen-rules` with `name`, `metric_id`, `comparator`, `threshold` → `201`. `422` on blank `name`, a `metric_id`
  not in `GET /api/semantic/metrics` (detail `unknown field or metric: <id>`), another comparator, or a non-number
  threshold. `409`, detail `A screen rule with this name exists.`, on a taken name ignoring case.
- `POST /screen-rules/{rule_id}/ratify`: unknown → `404`; role below `approver` → `403`, detail `Only an approver can
  ratify.`; the author → `403`, detail `A second person must ratify this rule.`; ratified → `409`, detail `Rule already
  ratified.`; else `200`, `ratified`, `ratified_by`, `ratified_at`.
- `DELETE /screen-rules/{rule_id}`: unknown → `404`; ratified → `409`, detail `A ratified rule cannot be deleted.`; else `204`.

Page `#/transition/rules`: crumbs `Design Studio / Rules`, `h1` `Rules`, lead `Alert rules watch the portfolio every month;
screen rules filter companies in Portfolio analytics. A screen rule counts once a second person ratifies it.`

- Tabs `All <n>`, `Alerts <n>`, `Screens <n>`. Columns `Rule`, `Kind` (`Alert` | `Screen`), `Condition`, `State`; alert
  rules first in API order (`GET /api/portfolio/monitoring/rules`), then screen rules in API order.
  - Alert rule: `Condition` `<field_id> <sign> <threshold_value>` (`gt` `>`, `gte` `≥`, `lt` `<`, `lte` `≤`, `eq` `=`,
    others as is); `State` `Enabled` | `Off`.
  - Screen rule: `Condition` `<metric name> <sign> <threshold>` (no trailing `.0`); `State` `Draft` (amber text) |
    `Ratified`.
- `New screen rule` (analyst and up): `Name`, `Measure` (catalog metric names), `Comparator` (signs), `Threshold`,
  `Save`; a `409`/`422` shows its detail.
- A row opens a side panel: name, condition, kind; for a screen rule `Author <user_id>` and, if ratified,
  `Ratified by <user_id>`; a draft shows `Ratify` (approver, not the author) and `Delete` (analyst and up); an alert rule
  shows the link `Edit in Alerts` → `#/portfolio-monitoring/monitoring`.

## Slice 6: filter, save as universe, send

API:

- `POST /analytics` gains `rule_ids` (default `[]`) and `match` (`any` | `all`, default `any`). With rules: `group_by`
  must be `company_id`, else `422`, detail `Rules filter company rows only.`; every id must be a ratified rule, else
  `422`, detail `Only ratified screen rules can be used: <rule_id>.` (first such id). The rules' metrics are computed
  too (not added to `metrics`); `rows` keep the rows that match any (or all) rules, never the `(unresolved)` row (it is no company; `rows_before_filter` still counts it); `matched_rule_ids` lists the matching
  ones in `rule_ids` order; `rows_before_filter` counts rows before the filter.
- `POST /universe` with `company_ids` (registry UUIDs, at least 1) and `name` → `201`, `{"path", "company_count",
  "skipped": [company_id]}`. Each UUID maps through `legacy_keys(session, ids)` (one DB session per request) to the universe ids that name it; the first (sorted) that
  is a key of the companies of `portfolio_directories(store)` gives its `CompanyRef`; none → `skipped`. It saves with
  `save_universe(settings, refs, name)` from `arp/api/routers/universe.py`. All skipped → `422`, detail `None of these
  companies has a universe id.`
- `POST /handoff` with `company_ids` (at least 1) and `programme_id` or `programme_name` → `201`, `{"programme_id",
  "programme_name", "added": [issuer_id], "already": [issuer_id], "skipped": [company_id]}`. Checks in order: body
  (`422`), programme (`programme_id` unknown → `404`, detail `unknown programme <id>`; neither field → `422`; else the
  programme named `programme_name` ignoring case, or a new one), mapping. `names` = issuer id → name of
  `stewardiq.load_sample()["issuers"]`; each UUID maps through `legacy_keys` to the first (sorted) universe id in `names`;
  none → `skipped`; all skipped → `422`, detail `None of these companies is in the house universe.` Then
  `ProgrammeLog.change(pid, names, mapped, [], [], None, caller)` on the same `ProgrammeLog` that
  `GET /api/stewardship/programmes` reads, through `arp.domains.stewardiq.public`. `added`: ids that were not members or
  were ended; `already`: ids proposed or confirmed before.

Page, `Analytics` tab with `Group by` `Company`:

- Below the controls: `Filter by rules` with one toggle chip per ratified screen rule (`aria-pressed`, its name), a
  switch `Any rule` | `All rules` (`Any rule` first), and a link `Rules` → `#/transition/rules`. No ratified rule: the
  line `No ratified screen rule yet.` and the link.
- A bar: `<n> companies match` (`1 company matches`) with chips pressed, `<n> companies in scope` (`1 company in
  scope`) without; then
  `Save as universe`, `Send to`, and the buttons `StewardIQ programme` (primary), `Extract data`,
  `Assess transition plans`. The table gains a last column `Matched` (rule names in `matched_rule_ids` order) while
  chips are pressed. With 0 rows the buttons are disabled.
- `Save as universe` opens a dialog `Name` (default `<first pane portfolio name or "All portfolios"> <as_of or
  "latest">`) + `Save`; after `201` the bar shows `Saved <company_count> companies as a universe.` plus ` <k> without a
  universe id.` when `skipped` is not empty.
- `Extract data` and `Assess transition plans` save a universe the same way (name as above) and hand its `path` to
  `onSendUniverse("argus" | "transitionPlan", path, count)`, as the pane's buttons do today.
- `StewardIQ programme` opens a dialog: `Programme` select of `GET /api/stewardship/programmes` by name plus
  `New programme…` with a `Name` field; `Send`. After `201` the bar shows `Sent <added count> to <programme_name> as
  proposed members.` plus ` <k> already there.` and ` <k> not in the house universe.` when not empty. The line stays until
  a chip, the switch, the pane or the grouping changes.

## Part 2 (amendment, not built from this text)

Each page below then works inside one framework, picked by a switch at the top (live frameworks, `Climate transition`
first); its amendment fixes endpoints, typed response models and rows, on the existing barrier engine
(`arp/transition_barrier`, `barrier_matrix`) and the ratified Scorecard Builder (decision 13).

- `Plan Analysis` → `Plan assessment`: credibility (x) against feasibility (y), point size = share of financed
  emissions, quadrant tabs, score with `capped`, R/T/D/E pillar chips, grade, `Export CSV`, hand-off to StewardIQ.
- Dossier tab `Actions × Tech Barriers` → `Actions and barriers`: each plan action against the framework's four pillars
  for the issuer's sector and region, `Supports` / `Partly` / `Blocks` (hollow, half, full dot), feasibility per action,
  assumption gaps, score strip. GHG savings and capex need explicit units before any cap uses them.
- `Transition Barriers` → `Barriers`: the framework's pillar criteria by sector and region, `To ratify`, four-eyes.
- `Scorecard` → `Scoring`: runs the framework's scoring engine on companies, with a per-company trace of which rules
  fired (as the mockup's `Try it on a company`); one score per company in StewardIQ.
- Plan credibility and feasibility become catalog metrics, so screen rules and Analytics can use them.

## Acceptance

Numbers compare to 2 decimals unless the row shows text.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | Demo stack, 1440 px, `t_analyst1` | Open `#/transitionIntel` | The current workspace's sidebar group titles read `Design Studio`, `Frameworks`, `Portfolio`, `Schemas`, `Plans and barriers`, `Rules and scoring`, in this order | holdout |
| AC-2 | 1 | as AC-1 | Read each group's links (text, href) | Exactly the slice 1 table, in order | holdout |
| AC-3 | 1 | Demo stack | Open each of `#/transition/plans`, `#/transition/company/RWE`, `#/transitionBarrier`, `#/portfolio-monitoring`, `#/transition/frameworks`, `#/transition/frameworks/new`, `#/transition/rules`, `#/argus/new/transition_plan` | The sidebar has a group titled `Frameworks` on each | holdout |
| AC-4 | 1 | Demo stack | Open `#/definitions/extraction` | The sidebar has a group `Data` with a link `Definitions`; no group titled `Frameworks` | holdout |
| AC-5 | 1 | Demo stack | Open `#/transition/plans` | Exactly one sidebar link has `aria-current="page"`, text `Plan Analysis` | holdout |
| AC-6 | 1 | `WORKSPACES` | Read entry `transitionIntel` | `screens`, `row`, `more` equal the slice 1 lists; `purpose` equals the slice 1 sentence, final period included | unit |
| AC-7 | 1 | `WORKSPACES` | Read `transitionIntel.processes` | Ids `framework`, `monitor`, `climate` in order; `framework` exactly as in slice 1; the other two equal `main`'s except labels `Alerts` and `Portfolio analytics` | unit |
| AC-8 | 1 | slice 1 without slice 2 and 5 | Render `#/transition/frameworks`, `#/transition/frameworks/new`, `#/transition/rules` | `h1` `Frameworks`, `New framework`, `Rules`; each shows `This page comes with the next Design Studio update.` | unit |
| AC-9 | 1 | Demo stack | Open `#/transitionIntel` | The lead reads the slice 1 `purpose` | holdout |
| AC-10 | 1 | Demo stack, 390 px | Open the phone menu on `#/transition/plans` | It lists the six titles of AC-1; `document.documentElement.scrollWidth` ≤ 390 | evaluator |
| AC-11 | 1 | both themes | Compare Design Studio's group titles with Argus View's | Same font size, weight and colour; no added border, bar or background | evaluator |
| AC-12 | 1 | Demo stack | Open `#/transition/plans`, `#/transition/scorecard`, `#/transitionBarrier` | Each shows the `h1` it shows on `main` | holdout |
| AC-20 | 2 | Demo stack | `GET /api/design-studio/frameworks` as `t_viewer1` | `200`; an entry `framework_id` `fw_climate_transition`, `name` `Climate transition`, `status` `live`, `live_version` 1, `schema_id` `transition_plan_indicators` | holdout |
| AC-21 | 2 | Demo stack, `t_analyst1` | `POST .../frameworks` `{"name":"AC-21 <random>","theme":{"source":"blank"}}` | `201`; `framework_id` matches `^fw_[0-9a-f]{12}$`; `version` 1; `status` `draft`; `author` `analyst1`; `scoring` equals the default of slice 2 (component ids and weights, the two barrier rules, grades A 75, B 55, C 0) | holdout |
| AC-22 | 2 | Demo stack, `t_analyst1` | `POST .../frameworks` with name `climate TRANSITION` | `409`, detail `A framework with this name exists.` | holdout |
| AC-23 | 2 | Demo stack, `t_analyst1` | `POST .../frameworks` with `theme` `{"source":"theme_lab","taxonomy_id":"tax_nope","taxonomy_version":1}` | `422`, detail `Unknown Theme Lab theme: tax_nope.` | holdout |
| AC-24 | 2 | Demo stack, `t_analyst1` | `POST .../frameworks` `{"name":"AC-24 <random>","theme":{"source":"copy","framework_id":"fw_climate_transition","version":1}}` | `201`; `standards`, `sectors`, `regions`, `unit`, `schema_id`, `pillars`, `scoring` equal those of `fw_climate_transition` v1 | holdout |
| AC-25 | 2 | a draft `AC-25 <random>` by `t_analyst1` | `PUT .../versions/1` as `t_approver1` with `{"unit":"t"}` | `403`, detail `Only the author can edit this draft.` | holdout |
| AC-26 | 2 | a draft `AC-26 <random>` by `t_analyst1`, no sector | `POST .../versions/1/submit` as `t_analyst1` | `422`, detail `Pick at least one sector.` | holdout |
| AC-27 | 2 | a draft `AC-27 <random>` by `t_analyst1` with a sector, `schema_id` `transition_plan_indicators`, component weights summing to 90 | `POST .../submit` | `422`, detail `Weights must add up to 100.` | holdout |
| AC-27b | 2 | a draft `AC-27b <random>` by `t_analyst1` | three `PUT .../versions/1`, each with the default `scoring` changed in one place: rules `[{"reads":"barrier","field":"any_pillar","comparator":"eq","value":"red","action":"cap","amount":55}]`; grades `[{"grade":"A","min":50},{"grade":"B","min":60},{"grade":"C","min":0}]`; rules `[{"reads":"metric","field":"waci","comparator":"gt","value":600,"action":"set_grade","amount":"Z"}]` | `422` each time; the second with detail `Grades must step down to 0.` | holdout |
| AC-27c | 2 | a draft `AC-27c <random>` by `t_analyst1` | `PUT .../versions/1` with the default `scoring` whose `rules` are `[{"reads":"indicator","field":"tp_target_scope","comparator":"missing","value":null,"action":"set_grade","amount":"C"},{"reads":"metric","field":"waci","comparator":"gt","value":600,"action":"subtract","amount":10}]`, then `GET` | `200`; `GET` returns both rules in that order, unchanged | holdout |
| AC-28 | 2 | a complete draft `AC-28 <random>` by `t_analyst1` (sector, `schema_id` `transition_plan_indicators`, default scoring) | `POST .../submit`, then `PUT .../versions/1` | `200`, `status` `to_ratify`; then `409`, detail `Only a draft can be edited.` | holdout |
| AC-29 | 2 | `AC-29 <random>` submitted by `t_approver1` (its author) | `POST .../ratify` as `t_approver1`; then as `t_analyst1` | `403` detail `A second person must ratify this framework.`; then `403` detail `Only an approver can ratify.` | holdout |
| AC-30 | 2 | `AC-30 <random>` submitted by `t_analyst1` | `POST .../ratify` as `t_approver1` | `200`; `status` `live`, `ratified_by` `approver1`; `GET /frameworks` lists it with `live_version` 1 | holdout |
| AC-31 | 2 | the live framework of AC-30 (created in this row the same way) | `POST .../versions` as `t_analyst1`, then again | `201`, `version` 2, `status` `draft`, the eleven editable fields equal v1's, `author` `analyst1`, `ratified_by` null; then `409`, detail `This framework already has an open version.` | holdout |
| AC-32 | 2 | as AC-31 after v2 is submitted and ratified by `t_approver1` | `GET .../frameworks/<id>?version=1` | `status` `retired` | holdout |
| AC-33 | 2 | `AC-33 <random>` submitted by `t_analyst1` | `POST .../return` as `t_approver1` | `200`, `status` `draft` | holdout |
| AC-34 | 2 | Demo stack, `t_analyst1` | Open `#/transition/frameworks` | `h1` `Frameworks`; a row `Climate transition` whose `Version` cell reads `v1, Live`; a primary button `New framework` | holdout |
| AC-35 | 2 | Demo stack, `t_analyst1`; the row creates a taxonomy with `POST /api/taxonomies` `{"name":"AC-35 tax <random>","derivation_method":"manual","theme":{"name":"AC-35 tax <random>","description":"test"}}` | Open `#/transition/frameworks/new`, `From Theme Lab`, press `Use` on that taxonomy, set `Name` `AC-35 <random>`, `Sectors` `Power, Steel`, press `Next: Schema` | The address becomes `#/transition/frameworks/fw_…`; `GET` of it shows `theme.source` `theme_lab` with that taxonomy id, `sectors` `["Power","Steel"]` | holdout |
| AC-36 | 2 | the AC-35 draft (created in this row) | Choose the schema option whose value is `transition_plan_indicators`, go to `Ratify and publish`, press `Submit for ratification` | The box reads `Waiting for a second person to ratify.` for `t_analyst1`; signed in as `t_approver1` the box shows `Ratify` and `Return to author` | holdout |
| AC-37 | 2 | as AC-36, `t_approver1` | Press `Ratify` | The box reads `Live since <today's UTC date as YYYY-MM-DD>, ratified by approver1.`; the list shows `v1, Live` for it | holdout |
| AC-38 | 2 | Demo stack, `t_analyst1` | Open `#/transition/frameworks/fw_climate_transition` | Every `input`, `select` and `textarea` in the steps has `disabled`; a button `Edit as new version` shows | holdout |
| AC-39 | 2 | a draft by `t_analyst1`, step `Scoring` | Set `Ambition` to 35 | The line reads `Total 110` in amber text | evaluator |
| AC-39b | 2 | a draft by `t_analyst1`, step `Scoring` | `Add rule`: reads `Metric`, `Weighted average carbon intensity`, `>`, `600`, then `Subtract`, `10`; move it to the top; `Next`; reopen `Scoring` | The rules table's first row reads `When` `Weighted average carbon intensity > 600`, `Then` `Subtract 10` | holdout |
| AC-40 | 2 | both themes, 1440 and 390 | Look at the builder | Only the step 6 box has a border; step list and fields fit with `scrollWidth` ≤ viewport | evaluator |
| AC-41 | 2 | a draft `AC-41 <random>` by `t_analyst1` | `DELETE .../versions/1` as `t_approver1`; as `t_analyst1`; then `GET .../frameworks/<id>` | `403`; `204`; `404` | holdout |
| AC-42 | 2 | `fw_climate_transition` (live) | `DELETE .../versions/1` as `t_analyst1`; `GET .../frameworks/fw_climate_transition?version=9` | `409`; `404` | holdout |
| AC-43 | 2 | Demo stack, `t_analyst1` | `POST .../frameworks` with `theme` `{"source":"copy","framework_id":"fw_000000000000","version":1}` | `422` | holdout |
| AC-44 | 2 | a draft `AC-44 <random>` by `t_analyst1` | `POST .../return` as `t_approver1` | `409` | holdout |
| AC-45 | 2 | a draft by `t_analyst1`, step `Barriers` | `Add criterion` under `Regulation`: `Water permits`; `Next`; `GET` the framework | `pillars.regulation` equals `["Water permits"]` | holdout |
| AC-46 | 5 | a draft by `t_analyst1` | `PUT .../versions/1` with `rule_ids` `["srule_000000000000"]` | `422`, detail `Unknown screen rule: srule_000000000000.` | holdout |
| AC-47 | 2 | state model `backend/tests/state_models/test_frameworks.py` (create, edit, submit, return, ratify, new version, delete by random users) | Run it | FW1: never two `live` versions of one framework; FW2: at most one `draft` or `to_ratify` version; FW3: only a `draft` changes or is deleted; FW4: `ratified_by` never equals `author`. Each rule has a planted bug in `scripts/state_model_mutants.py` that it catches | unit |
| AC-48 | 5 | state model `test_screen_rules.py` (create, ratify, delete by random users) | Run it | SR1: a `ratified` rule never changes or disappears; SR2: `ratified_by` never equals `author`; each with a planted bug that it catches | unit |
| AC-49 | 4 | `workspaceOfRoute` | Call it with `#/portfolio-monitoring/emissions` and `#/portfolio-monitoring` | `transitionIntel` both | unit |
| AC-50 | 3 | F1 stack | `POST /api/design-studio/analytics` `{"metric_ids":["market_value_eur"],"group_by":"company_id"}` | `200`; `rows` labels `Alpha Power`, `Beta Steel`, `Gamma Soft` in order, values 120000000.0, 50000000.0, 30000000.0; `rows_before_filter` 3 | holdout |
| AC-51 | 3 | F1 stack | `POST .../analytics` `{"portfolio_ids":["P1"],"metric_ids":["portfolio_weight_pct","holding_count"],"group_by":"company_id"}` | Alpha Power `portfolio_weight_pct` 66.67, Beta Steel 33.33; both `holding_count` 1 | holdout |
| AC-52 | 3 | F1 stack | `POST .../analytics` `{"metric_ids":["market_value_eur"],"group_by":"portfolio_id","as_of":"2026-07-31"}` | One row: `Fund One`, 999000000.0; response `as_of` `2026-07-31` | holdout |
| AC-53 | 3 | F1 stack | `POST .../analytics` `{"metric_ids":["market_value_eur"],"group_by":"sector"}` | Labels `Utilities`, `Materials`, `Information Technology` in order | holdout |
| AC-54 | 3 | F1 stack | `POST .../analytics` with `metric_ids` `["nope"]` | `422`, detail `unknown field or metric: nope` | holdout |
| AC-55 | 3 | F1 stack | `POST .../analytics` with `metric_ids` `[]`; with seven ids; with `group_by` `"isin"` | `422` each | holdout |
| AC-56 | 3 | F1 stack, `t_analyst1` | `POST .../analytics` as in AC-50 | `403`, detail `Requires role 'holdings_reader'` | holdout |
| AC-57 | 3 | F1 stack | `POST .../analytics/series` `{"metric_id":"market_value_eur","months":3,"end":"2026-09-15"}` | `as_of` `2026-07-31`, `2026-08-31`, `2026-09-30`; P1 999000000.0, 999000000.0, 150000000.0; P2 null, null, 50000000.0; `labels` `{"P1":"Fund One","P2":"Fund Two"}` | holdout |
| AC-58 | 3 | F1 stack | `POST .../analytics/series` with `months` 1; with 25 | `422` each | holdout |
| AC-59 | 3 | Demo stack | `GET .../analytics-views` as `t_viewer1` | `views[0]` equals the built-in view of slice 3 exactly | holdout |
| AC-60 | 3 | Demo stack, `t_analyst1` | `POST .../analytics-views` `{"name":"AC-60 <random>","metric_ids":["waci"],"group_by":"sector","show":"bars"}`, then `GET` | `201`; `view_id` matches `^aview_[0-9a-f]{12}$`; `author` `analyst1`; listed after `standard` | holdout |
| AC-61 | 3 | Demo stack, `t_analyst1` | `POST .../analytics-views` name `financed EMISSIONS`; then `show` `scatter` with one metric; then `series` with two | `409` detail `A view with this name exists.`; `422`; `422` | holdout |
| AC-62 | 3 | a view `AC-62 <random>` by `t_analyst1` | `DELETE` as `t_approver1`; then as `t_analyst1`; then `GET` | `403` detail `Only the author can delete this view.`; `204`; not listed | holdout |
| AC-63 | 3 | Demo stack, `t_analyst1` | `DELETE .../analytics-views/standard`; `DELETE .../analytics-views/aview_000000000000` | `409` detail `The built-in view cannot be deleted.`; `404` | holdout |
| AC-64 | 3 | Demo stack | Open `#/portfolio-monitoring` | `h1` `Portfolio analytics`; lead `Pick portfolios and a date above; every tab uses them.`; tabs `Analytics`, `Alerts`, `Company profiles`; the `Analytics` tab and, inside the `Views` group, the button `Financed emissions` have `aria-pressed="true"` | holdout |
| AC-65 | 3 | Demo stack | Open `#/portfolio-monitoring/monitoring`, then `#/portfolio-monitoring/holdings` | `Alerts` pressed; then Holdings Intake shows, no shown tab pressed | holdout |
| AC-66 | 3 | F1 stack, `#/portfolio-monitoring/analytics`, pane: nothing selected, no date | Leave only `Market value` pressed, `Company`, `Table` | Rows `Alpha Power`, `Beta Steel`, `Gamma Soft`; `Alpha Power` links to `#/companies/<Alpha's uuid>`; the line `Coverage: Market value 100%` | holdout |
| AC-67 | 3 | as AC-66 | Select only `Fund One` in the pane | Rows `Alpha Power`, `Beta Steel` | holdout |
| AC-68 | 3 | as AC-66 | `Export CSV` | `portfolio-analytics-latest.csv` downloads; line 1 `Company,Market value (EUR)`; line 2 `Alpha Power,120000000` or `Alpha Power,120000000.0` | holdout |
| AC-69 | 3 | as AC-66 | `Save view` named `AC-69 <random>`, reload, press it | The button exists after reload; only `Market value` is pressed; `Delete view` shows for `t_monitor1` and not for `t_approver1` | holdout |
| AC-70 | 3 | as AC-66 | `Show` `Scatter` with one measure | `Scatter needs exactly two measures.`; no `POST /api/design-studio/analytics` after the change | holdout |
| AC-71 | 3 | as AC-66 | Press measures until six are pressed | Every other measure chip is `disabled` | holdout |
| AC-72 | 3 | as AC-66 | `Show` `Over time` | `Group by` reads `Portfolio` and is disabled; two lines labelled `Fund One` and `Fund Two` | holdout |
| AC-73 | 3 | Demo stack, `t_analyst1` | Open `#/portfolio-monitoring/analytics` | `Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.` | holdout |
| AC-74 | 3 | F1 stack, both themes, 1440 and 390 | Look at Table, Bars, Scatter, Over time | Theme tokens only; at 390 `scrollWidth` ≤ 390 and wide tables scroll in their own box | evaluator |
| AC-80 | 4 | Demo stack | Open `#/portfolio-monitoring/emissions` | Tab `Financed emissions` pressed; an `h2` `Financed emissions`; one `h1`, `Portfolio analytics` | holdout |
| AC-81 | 4 | Demo stack | Open `#/portfolio-monitoring` | Tabs `Analytics`, `Financed emissions`, `Alerts`, `Company profiles`, in order | holdout |
| AC-82 | 4 | Demo stack, `#/stewardiq` open | Go to `#/portfolioMonitor`, then back in history | Address `#/portfolio-monitoring/emissions`; back returns to `#/stewardiq` | holdout |
| AC-83 | 4 | Demo stack, `#/stewardiq` | Click the sidebar link `Portfolio Monitor` | Address `#/portfolio-monitoring/emissions`; the sidebar has a group `Frameworks` | holdout |
| AC-84 | 4 | F1 stack, `#/portfolio-monitoring/emissions`, pane: nothing selected | Read `Share` for `Alpha Power`, `Beta Steel`, `Gamma Soft` | `54.5%`, `45.5%`, `0.0%` | holdout |
| AC-85 | 4 | as AC-84 | Read the KPI tile `Financed emissions` | `110 ktCO2e` | holdout |
| AC-86 | 4 | F1 stack, pane: only `Fund One` | Read the issuer table | Rows `Alpha Power`, `Beta Steel` only | holdout |
| AC-87 | 4 | `stewardiq-portfolio-monitor-design` UI rows AC-42 to AC-52 not retired in the slice 4 PR | Walk them on `#/portfolio-monitoring/emissions` | All pass | evaluator |
| AC-89 | 6 | `frontend/src/api/openapi.json` | Compare the schemas of every method of `/api/portfolio/monitoring/rules` and of `/api/universe/from-companies` with `main` | Unchanged | unit |
| AC-90b | 6 | Demo stack, `#/portfolio-monitoring` | Use the pane's `Send these companies to` buttons | They do what they do on `main` | evaluator |
| AC-88 | 4 | `frontend/src/api/openapi.json` | Compare the `GET /api/portfolio/monitor` response schema with `main` | Unchanged | unit |
| AC-90 | 5 | Demo stack, `t_analyst1` | `POST /api/design-studio/screen-rules` `{"name":"AC-90 <random>","metric_id":"market_value_eur","comparator":"gt","threshold":40000000}` | `201`; `status` `draft`, `author` `analyst1`, `ratified_by` null, `rule_id` matches `^srule_[0-9a-f]{12}$` | holdout |
| AC-91 | 5 | Demo stack, `t_analyst1` | `POST .../screen-rules` with `metric_id` `"nope"`; `comparator` `"eq"`; `name` `"  "`; `threshold` `"ten"` | `422` each; the first with detail `unknown field or metric: nope` | holdout |
| AC-92 | 5 | a rule `AC-92 <random>` | `POST` again with its name in upper case | `409`, detail `A screen rule with this name exists.` | holdout |
| AC-93 | 5 | a draft `AC-93 <random>` by `t_analyst1` | `POST .../ratify` as `t_analyst1` | `403`, detail `Only an approver can ratify.` | holdout |
| AC-94 | 5 | a draft `AC-94 <random>` by `t_approver1` | `POST .../ratify` as `t_approver1` | `403`, detail `A second person must ratify this rule.` | holdout |
| AC-95 | 5 | a draft `AC-95 <random>` by `t_analyst1` | `POST .../ratify` as `t_approver1`; then as `t_approver2` | `200`, `ratified`, `ratified_by` `approver1`, `ratified_at` ISO 8601; then `409` detail `Rule already ratified.` | holdout |
| AC-96 | 5 | `AC-96 <random>` ratified | `DELETE` as `t_analyst1` | `409`, detail `A ratified rule cannot be deleted.` | holdout |
| AC-97 | 5 | a draft `AC-97 <random>` | `DELETE` as `t_analyst1`, then `GET` | `204`; not listed | holdout |
| AC-98 | 5 | Demo stack | `POST .../screen-rules/srule_000000000000/ratify` as `t_approver1`; `DELETE` it as `t_analyst1` | `404` both | holdout |
| AC-99 | 5 | `AC-99 a <random>`, then at least 1 s later `AC-99 b <random>` | `GET .../screen-rules` | `b` before `a` | holdout |
| AC-100 | 5 | Demo stack; alert rule `AC-100 alert <random>` via `POST /api/portfolio/monitoring/rules`; draft screen rule `AC-100 screen <random>` (`market_value_eur` `gt` 40000000) | Open `#/transition/rules` as `t_analyst1`, press `Screens` | Row `AC-100 screen …`, `Kind` `Screen`, `Condition` `Market value > 40000000`, `State` `Draft`; no `Alert` row | holdout |
| AC-101 | 5 | as AC-100 | Press `Alerts` | Row `AC-100 alert …` with `Kind` `Alert`; no `Screen` row | holdout |
| AC-102 | 5 | as AC-100 | Read the tab labels | Each count equals the rows that tab shows | holdout |
| AC-103 | 5 | `#/transition/rules`, `t_analyst1` | `New screen rule`: `AC-103 <random>`, measure `Market value`, `>`, `40000000`, `Save`, reload | The row with condition `Market value > 40000000`, state `Draft`, after reload | holdout |
| AC-104 | 5 | a draft `AC-104 <random>` by `t_analyst1` | Open it as `t_analyst1`; as `t_approver1` press `Ratify`, reload | No `Ratify` for `t_analyst1`; then state `Ratified` and `Ratified by approver1` | holdout |
| AC-105 | 5 | a draft `AC-105 <random>` | As `t_analyst1` open it, `Delete`, reload | The row is gone | holdout |
| AC-106 | 5 | the AC-100 alert rule | Open its row | Link `Edit in Alerts` → `#/portfolio-monitoring/monitoring` | holdout |
| AC-107 | 5 | both themes, a draft screen rule | Look at `Draft` | Amber text; no bar, border or box | evaluator |
| AC-108 | 5 | a draft framework by `t_analyst1` and a ratified rule `AC-108 <random>` | Builder step `Rules`, press its chip, `Next` | `GET` of the framework shows `rule_ids` containing the rule id | holdout |
| AC-110 | 6 | F1 stack; ratified A = `market_value_eur gt 40000000`, B = `holding_count gt 1` (`AC-110 A <random>`, `AC-110 B <random>`) | `POST .../analytics` `metric_ids` `["market_value_eur"]`, `company_id`, `rule_ids` `[A,B]`, `match` `all`; then `any` | `all`: rows `Alpha Power` only, `matched_rule_ids` `[A,B]`, `rows_before_filter` 3; `any`: `Alpha Power`, `Beta Steel`, Beta's `matched_rule_ids` `[A]` | holdout |
| AC-111 | 6 | F1 stack, ratified A as AC-110 | `POST .../analytics` with `rule_ids` `[A]`, `group_by` `sector` | `422`, detail `Rules filter company rows only.` | holdout |
| AC-112 | 6 | F1 stack, a draft `AC-112 <random>` | `POST .../analytics` with it | `422`, detail `Only ratified screen rules can be used: <id>.` | holdout |
| AC-113 | 6 | Demo stack plus a registry company the row creates, held in a portfolio and mapped to a universe id; `ids` = every non-`(unresolved)` `key` of `POST .../analytics` (`market_value_eur`, `company_id`), which includes the company the row creates | `POST .../universe` `{"company_ids": ids, "name": "AC-113 <random>"}` | `201`; that company's UUID is not in `skipped`; `company_count` + `len(skipped)` = `len(ids)`; `GET /api/outputs?kind=universe` lists `path` | holdout |
| AC-114 | 6 | F1 stack | `POST .../universe` with Gamma's company id | `422`, detail `None of these companies has a universe id.` | holdout |
| AC-115 | 6 | Demo stack plus the company of AC-113, `ids` as AC-113 | `POST .../handoff` with `ids`, `programme_name` `AC-115 <random>` | `201`; that company's UUID is not in `skipped`; `len(added)` + `len(skipped)` = `len(ids)`; `GET /api/stewardship/programmes/<programme_id>` lists every id of `added` with `status` `proposed` | holdout |
| AC-116 | 6 | Demo stack plus a company the row creates (as AC-113), a programme made by a first handoff of its id (in this row) | The same handoff again | `201`; `added` `[]`; `already` equals the first call's `added` | holdout |
| AC-117 | 6 | F1 stack | `POST .../handoff` with Gamma's id and `programme_name` `AC-117 <random>` | `422`, detail `None of these companies is in the house universe.` | holdout |
| AC-118 | 6 | Demo stack plus the company of AC-113, its id | `POST .../handoff` with no programme field; then `programme_id` `nope` | `422`; then `404`, detail `unknown programme nope` | holdout |
| AC-119 | 6 | F1 stack, ratified A of AC-110, `Analytics` with `Market value`, `Company`, `Table` | Press chip A | Bar `2 companies match`; column `Matched` reads A's name in both rows | holdout |
| AC-120 | 6 | as AC-119, plus ratified B | Press B too, then `All rules` | Bar reads `1 company matches`; one row `Alpha Power`, `Matched` `<A name>, <B name>` | holdout |
| AC-121 | 6 | F1 stack, ratified `AC-121 <random>` = `market_value_eur gt 1000000000` | Press it | Bar `0 companies match`; `Save as universe` and the three send buttons are disabled | holdout |
| AC-122 | 6 | Demo stack plus a company the row creates (as AC-113), `Analytics` grouped by `Company`, no chip | `Save as universe`, name `AC-122 <random>`, `Save` | The bar starts with `Saved ` and contains ` companies as a universe.`; `GET /api/outputs?kind=universe` lists a file whose name starts with `AC-122_` | holdout |
| AC-123 | 6 | Demo stack, as AC-122 | `StewardIQ programme`, `New programme…`, `AC-123 <random>`, `Send` | The bar contains ` to AC-123 <random> as proposed members.`; `GET /api/stewardship/programmes` lists it | holdout |
| AC-124 | 6 | Demo stack, a programme `AC-124 <random>` created by `POST /api/stewardship/programmes` | Choose it in the `Programme` select, `Send` | The bar contains `to AC-124 <random> as proposed members.` | holdout |
| AC-125 | 6 | Demo stack, as AC-122 | Press `Extract data` | The address becomes the Argus new-extraction flow with the saved universe as its company list, as the pane's `Extract data` does on `main` | evaluator |
| AC-126 | 6 | both themes, 1440 and 390 | Look at the filter row and the bar | Chips and buttons wrap; `scrollWidth` ≤ viewport; `StewardIQ programme` is the only primary button | evaluator |
| AC-127 | 6 | the programme of AC-123 | Open it in StewardIQ | Members show as proposed with the confirm step as on `main` | evaluator |
| AC-130 | 1–6 | every slice PR | `python3 .github/scripts/arch_guard.py --strict` | Exit 0 | unit |
| AC-131 | 1–6 | every slice PR | Run the colour check below | No output | unit |

Colour check for AC-131:

```sh
git diff origin/main -U0 -- 'frontend/src/**/*.tsx' 'frontend/src/**/*.css' | grep -E '^\+' | grep -v -E '^\+\s*(//|/\*|\*)' \
  | grep -Ei '(:|=|\()\s*["'\'']?#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(|oklch\(|border-(left|right)(-width)?:\s*([2-9]|[1-9][0-9])px'
```

Must not change: the `h1` of every Design Studio inner screen (AC-12); `GET /api/portfolio/monitor`'s response model (AC-88); the StewardIQ programme confirm step
(AC-127); `#/definitions/extraction` stays Argus View's (AC-4); the alert-rule API and `POST /api/universe/from-companies`
(AC-89); the pane's "Send these companies to" buttons (AC-90b).
