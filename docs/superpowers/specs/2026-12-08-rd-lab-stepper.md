# R&D Lab stepper: one page per theme from activities to schema, and one Overview

Status: Approved, 2026-12-08 (self-approved under the owner's standing spec rule of 2026-11-28 23:37 Berlin; spec-critic rounds 1–3 resolved).
Slug: `rd-lab-stepper`
Risk: `risk:normal` for every slice. No table and no Alembic revision. Slice 1 adds one API rule: ratify refuses while graph proposals are open.
Size: M as a feature, three slices of size S.
Basis:
- Owner decisions of 2026-12-08 in the thread "Setze R&D-Lab-Mockup um":
  - Cards "Ein Taxonomie-Stepper" and "Zu Overview zusammenlegen".
  - 10:37 Berlin: "Wir sollten den rd lab mock up umsetzen und die schema Workbench wenn noch nicht getan".
- Mockup (impeccable audit 20/20): https://claude.ai/artifact/1AALp72mnm6U8QuT6i3aDh
- Screen tour of main fd1c0bf: https://claude.ai/artifact/Nk2kkE9Fzp6J51uZFbrUhC
- Phase-2 trial run on the graph: https://claude.ai/artifact/LMjjF7xzFy6XCnjq1UnT4Q
- Agreed with the thread "Entwirf zentrale Schema Workbench" (spec `schema-workbench`). That thread owns the workbench component, `lib/sidebar.ts`, and the "Definitions" entry under DATA. This spec owns the R&D Lab entries in `lib/processes.ts`, the stepper, and the Overview.

## Decisions for the owner

The owner chose 1 and 2 on the cards. Defaults 3 to 9 were taken here, and the owner may change any of them at approval.

1. **One page per theme with four steps.**
   - The steps are Activities → Graph → Ratify → Schema, then Theme Builder.
   - Today, Graph is a link in a version row and Schema is a toggle in the same row. Nothing on the page says that a graph only starts on a draft, or that a schema only comes after ratifying.
2. **One Overview.**
   - `#/rdLab` keeps the radar, the process band and Needs you.
   - It gains the "Themes in progress" list and the universe counts.
   - The sidebar loses "Themes" and "Build a thematic universe".
3. **Old routes stay reachable, unlisted.**
   - `#/themes`, `#/themes/<id>` and `#/designStrategy` keep working as on `main`, but no sidebar link or More menu entry points to them.
   - Reason: about 40 holdout rows of earlier specs (`process-flow-viewer`, `ui-trim-workspaces`, `rd-lab-rename`) open `#/designStrategy`. A redirect would retire them all for no user gain.
   - A dossier's own page `#/themes/<id>` is still where its research lives.
4. **Ratify is blocked while the graph has open proposals.**
   - This applies in the API, not only in the page: `POST /api/taxonomies/{id}/ratify` answers 409 (AC-30).
   - A version with no graph can still be ratified. The graph is optional.
5. **Schema step reuses today's schema line.**
   - Step 4 shows the existing `TaxonomySchemaLine` for the newest ratified version, inside one component `TaxonomyStepSchema`.
   - The `schema-workbench` spec replaces that one line with its `SchemaWorkbench` component when it lands. This spec builds no schema editor.
6. **UI language is English.** The mockup's German labels were for review only. The new names are "Define theme", "Themes in progress", and so on.
7. **Editing a draft's activities still saves a new version**, as on `main`. The mockup's "edit in place while draft" needs a store change. That is out of scope here.
8. **One count function for a theme run.**
   - The Overview and `#/designStrategy` show a run's counts from `resultCounts` (`lib/themeSteps.ts`), which is the function the Theme Builder uses.
   - Today they disagree on the demo pack: the Builder shows 17 excluded and 3 uncertain, the board shows 20 and 8.
9. **"Themes in progress" lists dossiers and taxonomies.** Rows are every dossier as on `#/themes`, plus every taxonomy that no dossier links to. With the demo pack, which has no dossiers, the list shows the two ratified taxonomies instead of being empty.

Next step up, not in this spec:
- Edit-in-place for draft activities.
- A whole-graph overview in step 2.
- Moving dossier research into the stepper as a fifth step.

## Why

The R&D Lab has eleven screens, and their order is hidden in the code. The owner asked on 2026-12-08: "die reihenfolge ist nicht ganz klar, insbesondere taxonomies dann schema dann graph".

The real order is strict:
1. A taxonomy draft.
2. A graph, which `init` allows only on a draft.
3. Ratify.
4. Schema, which `generate` allows only after ratify (`TaxonomySchemaLine.tsx`).

Today a user meets these steps in a different order, on three surfaces:
- the Library row,
- the version line,
- the graph page.

The graph's review queue is a counter, not a list (`ThemeGraph.tsx`, `TabRow`). Three pages show process state: Overview, "Build a thematic universe" and "Themes". Their numbers disagree.

## What the user can do afterwards

1. **One page per theme.** Open a theme from "Define theme" and see one page with four numbered steps. Each step shows its state in one line.
2. **Order on the page.** The page shows what comes next, and a locked step says what it waits for.
3. **Graph review in one list.** Start the graph on a draft, then work through every open proposal in one "Review queue" list, without hunting through the canvas.
4. **Clear ratify gate.** Ratify only when the queue is empty. The page and the API say why when it is not.
5. **Schema and hand-off.** Generate, edit and release the schema in step 4, then go on to the Theme Builder with that taxonomy.
6. **One Overview.** See every theme in progress on the R&D Lab Overview, with its step and what it waits on, next to the radar and the process band. The universe counts match the Theme Builder.

## Design

### Routes (`App.tsx`)

| Hash | Shows |
|---|---|
| `#/taxonomy` | The library, page title `Define theme` (was `Taxonomies`). Clicking a row's name navigates to the stepper; rows no longer expand. |
| `#/taxonomy/new` | The library with the `New taxonomy` sub-tab selected (new route; today a sub-tab without a URL). |
| `#/taxonomy/theme/<id>` | The stepper for taxonomy `<id>`, on its current step (see `taxonomySteps`). |
| `#/taxonomy/theme/<id>/<step>` | The stepper on step `<step>`, one of `activities`, `graph`, `ratify`, `schema`. Any other value acts as no step. |
| `#/taxonomy/open/<id>` | Replaced by `#/taxonomy/theme/<id>` (hash is rewritten with `location.replace`). |
| `#/taxonomy/graph/<id>/<v>[/<node>]` | Unchanged: the full graph page. |

### Sidebar and workspace (`lib/processes.ts`, workspace `rdLab` only)

- `screens` (in this order):
  1. `["#/emergingThemes", "1 · Theme Radar"]`
  2. `["#/taxonomy", "2 · Define theme"]`
  3. `["#/theme", "3 · Theme Builder"]`
  4. `["#/argus/desk", "Research Desk"]`
  5. `["#/valueChain", "Value Chain Explorer"]`
- `row`: `["#/emergingThemes", "#/taxonomy", "#/theme", "#/argus/desk"]`
- `more`: `["#/valueChain"]`
- `processes`: only `thematic` stays. The process `theme` ("Research a theme") is removed: its four steps all pointed at `#/themes` and are now the "Themes in progress" list. The `thematic` step `Define` keeps `tab: "taxonomy"` and its `does` text becomes `"The theme's activities, its graph, ratify, then the schema."`
- `sidebarGroups(rdLab)` therefore returns:
  - `R&D Lab: [#/rdLab Overview]`
  - `Build a thematic universe: [#/emergingThemes 1 · Theme Radar, #/taxonomy 2 · Define theme, #/theme 3 · Theme Builder]`
  - `More: [#/argus/desk Research Desk, #/valueChain Value Chain Explorer]`
- `lib/sidebar.ts` is not changed.
- The Overview's head buttons become `New theme →` → `#/taxonomy/new` and `Open Theme Radar` → `#/emergingThemes` (`HEAD_BUTTONS.rdLab` in `WorkspacePage.tsx`).

### The step model (`frontend/src/lib/taxonomySteps.ts`, new, pure)

```ts
export type StepId = "activities" | "graph" | "ratify" | "schema";
export type StepState = "done" | "open" | "locked";
export interface Step { id: StepId; number: 1 | 2 | 3 | 4; title: string; line: string; state: StepState }
export interface StepsInput {
  versions: Taxonomy[];                  // every version of one taxonomy, any order
  graph: { nodes: { status: string }[]; edges: { status: string }[]; entries?: { status: string }[] } | null; // of the latest version; null = no graph
  schema: { release_flag: boolean } | null | undefined; // of the newest ratified version; null = not generated; undefined = no ratified version or not loaded
}
export function taxonomySteps(input: StepsInput): { steps: Step[]; current: StepId };
```

Terms:
- **latest** is the version with the highest `version`.
- **ratified** is the ratified version with the highest `version`, or none.
- **open** is the number of items with `status === "proposed"` across `nodes`, `edges` and `entries`, or 0 when `graph` is null.
- A date is the first 10 characters of `ratified_at`.

| # | title | line | state |
|---|---|---|---|
| 1 | `Activities` | `` `${n} activities · v${latest.version} ${latest.status}` `` with n = latest's activity count, `1 activity` when n is 1 | `done` if n ≥ 1, else `open` |
| 2 | `Graph` | latest draft, graph null: `No graph yet`; latest ratified, graph null: `No graph`; otherwise `` `${nodes} nodes · ${open} open` `` | latest ratified: `done`. Latest draft: `done` if graph is not null and open is 0, else `open` |
| 3 | `Ratify` | latest ratified: `` `Ratified by ${ratified_by} on ${date}` ``; latest draft and open > 0: `Waiting for step 2`; latest draft and open = 0: `Ready to ratify` | latest ratified: `done`; draft with open > 0: `locked`; draft with open = 0: `open` |
| 4 | `Schema` | no ratified version: `After ratifying`; otherwise `` `v${ratified.version} · ` `` followed by `Not generated` (schema null), `Not released` (release_flag false), or `Released` (release_flag true); schema undefined with a ratified version: `` `v${ratified.version} · …` `` | no ratified version: `locked`; `Released`: `done`; otherwise `open` |

`current` is the id of the first step whose state is not `done`. When all four steps are `done`, `current` is `schema`.

### The stepper page (`pages/TaxonomyStepper.tsx`, new)

**Head and breadcrumb**
- Breadcrumb: `R&D Lab / Define theme / <taxonomy name>`. "Define theme" links to `#/taxonomy`.
- `h1`: the taxonomy name.
- Pills:
  - one for the latest version: `` `v${n} · draft` `` or `` `v${n} · ratified` ``;
  - when a ratified version exists and it is not the latest, a second pill for the ratified version: `` `v${n} · ratified` ``, plus ` · schema released` when its schema is released.

**Tab strip**
- A `role="tablist"` labelled `Steps` holds four `role="tab"` buttons, numbered `Step 1`…`Step 4`.
- Each tab shows its title and its `line`, and has `data-state` set to its state.
- The selected tab has `aria-selected="true"`. Only the selected tab has `tabindex="0"`.
- Keyboard (automatic activation: moving the focus also selects the tab):
  - Arrow Left and Arrow Right move between tabs and wrap around.
  - Home and End jump to the first and last tab.
- A locked tab can still be selected. Its panel says what it waits for.
- Selecting a tab sets the hash to `#/taxonomy/theme/<id>/<step>`.
- After the tabs, outside the tablist, a link `Next: Theme Builder →` points to the Theme Builder with this taxonomy (today's `onUseInTheme`). It is shown only when a ratified version exists.
- The panel below has `role="tabpanel"`.

**Panels**

1. **Activities**
   - Today's activity editor table, version notes and `Save as new version`.
   - `Map to NACE / NAICS / SIC / GICS` with its two sample checkboxes and the CSV export.
   - All moved unchanged from the Library's expanded row.
   - When the latest version is ratified, the editor's save button reads `Start version <n+1>`. It calls the same `newTaxonomyVersion`.
2. **Graph**
   - Latest version is a draft:
     - No graph: today's `NoGraph` box with its start button.
     - Otherwise: today's graph body (canvas, filters, side panel) and the tabs `Graph`, `Schema preview` and `Review queue · <open>`, now three real tabs.
   - Latest version is ratified:
     - No graph: the text `Version <n> is ratified without a graph. Start version <n+1> in step 1 to add one.`
     - Otherwise: the graph read-only.
   - A link `Open full graph` → `#/taxonomy/graph/<id>/<latest>`.
3. **Ratify**
   - A checklist of three items, each shown as met or not met:
     - `Every activity has an in-scope text and seed keywords`
     - `Mapped to an industry classification` (met when any activity has a `sector_codes` entry; informative only, never blocks)
     - `No open graph proposals` (with the count when not met)
   - Latest version is a draft: the button `Ratify version <n>…` opens today's confirm dialog. The button is disabled while open > 0. Below it the text reads `Decide the <open> open graph proposals first.`
   - Latest version is ratified: the line `Ratified by <name> on <date>` and no button.
4. **Schema**
   - `TaxonomyStepSchema`, which renders exactly `<TaxonomySchemaLine taxonomy={ratified} />` for the newest ratified version.
   - `TaxonomySchemaLine` reads and writes its schema through one TanStack query, key `["taxonomy-schema", taxonomy_id, version]`, instead of its own `useState`. The stepper reads the same key for step 4's line, so generate and release update the tab without a reload. What the line shows and does is unchanged.
   - Ratifying already generates the schema (`ratify_taxonomy` saves it), so right after a ratify step 4 reads `Not released`; `Not generated` only appears when that save failed.
   - With no ratified version it renders the text `The schema is generated from a ratified version. Ratify in step 3 first.`

The Library's row expansion is removed. Its content now lives in panels 1 to 3. The version list, with each version's `Graph` link and schema line, moves to the end of panel 1 as today's `ul` with `aria-label="Versions"` under an `h3` `Versions`.

### Review queue tab (in `ThemeGraph`, used by the stepper and by `#/taxonomy/graph/...`)

- `Review queue · <open>` becomes a `role="tab"` button. Its panel lists every proposed item, built on the client from the graph response the page already loads (the `/review-queue` endpoint is not used): nodes first, then edges, then entries, each group oldest `proposed_at` first.
- One row per item:
  - **kind:** `Node`, `Link` or `Entry`;
  - **label:** for a node, its name and kind label; for an edge, `` `${from name} ${relation} ${to name}` ``; for an entry, `` `${kind} on ${node name}` ``;
  - **source:** the first source's title and quote;
  - **review box:** for role `approver`, today's `ReviewBox` (reason required, `Approve`, `Reject`).
- After a decision the item leaves the list, and the tab count and step 2's line update without a reload.
- With no open items the panel reads `Nothing waits for a review.`

### Ratify guard (`backend/arp/api/routers/taxonomies.py`, `ratify_taxonomy`)

Before `store.ratify`, the router counts proposed nodes, edges and entries of that version's theme graph. It uses the theme-graph read through `arp.domains.rd_lab.public`; no new table.

If the count is above 0, the router answers 409 with `detail` exactly `` `<n> graph proposals are still open on <id> v<version>; decide them before ratifying.` ``.

A version with no graph, or with only approved and rejected items, ratifies as today.

### Overview (`#/rdLab`, `WorkspacePage` with `RdLabOverview`)

Order on the page:
1. the head;
2. the radar card (unchanged);
3. the new section `Themes in progress`;
4. the pills;
5. the process band `Build a thematic universe`, now the only band, with a universe line under it;
6. Needs you (unchanged).

**Themes in progress** (`lib/themesInProgress.ts`, new, pure)

```ts
export interface ProgressRow { name: string; href: string; step: string; waitingOn: string }
export function themesInProgress(dossiers: Dossier[], taxonomies: Taxonomy[], graphs: Record<string, StepsInput["graph"]>): ProgressRow[];
```

`dossiers` are the full `DossierView`s (`Dossier` in `types.ts`, which carries `taxonomy_id` and `steps`) of every active dossier: the page lists them with `listDossiers` and fetches each with `getDossier`, as `#/themes` does today. Shelved dossiers are left out. No API change.

`taxonomies` is what `GET /api/taxonomies` returns: the latest version of each taxonomy. `graphs` maps a taxonomy id to the graph of that latest version (`GET /api/theme-graph/{id}/{version}`; a 404 is `null`). The page fetches only the graphs of taxonomies that get a row.

- One row per active dossier, in the order `listDossiers` returns them:
  - `href` is `#/themes/<id>`;
  - `step` is the dossier's current step title (today's `stepSegments(...).current`);
  - `waitingOn` is today's `waitingOn` text.
- Then one row per taxonomy (latest version only) whose `taxonomy_id` no dossier references, sorted by name:
  - `href` is `#/taxonomy/theme/<id>`;
  - `step` is `` `2 · Define theme · ${step title}` `` of its `taxonomySteps(...).current` step;
  - `waitingOn` is that step's `line`.
- A taxonomy row calls `taxonomySteps({ versions: [latest], graph: graphs[id] ?? null, schema: undefined })`. Only the latest version is known, so a draft whose earlier version was ratified reads its schema step as `After ratifying`; that is accepted. For a taxonomy whose latest version is ratified, the row reads `step` `2 · Define theme · Schema` and `waitingOn` `` `v${n} · …` ``.
- The section is a table with columns `Theme`, `Step`, `Waiting on`, and a `New theme →` link to `#/taxonomy/new`.
- Empty state: `No themes in progress. Start one with New theme, or promote a Theme Radar candidate.`

**Universe line**
- Shown under the band when a finished theme run exists (`latestThemeRun`).
- Text: `` `${screened} screened · ${exposed} exposed · ${excluded} excluded · ${uncertain} uncertain` ``, then `` ` · ${no_evidence} no evidence` `` when that number is above 0, then a link `Open the review`.
- The numbers come from `resultCounts` over the run's results, the same rows and function the Theme Builder uses.
- `#/designStrategy`'s card `What the last step produced` switches to the same function and text.

## Glossary and decisions

- GLOSSARY: **Define theme**. The R&D Lab step and page where a theme's taxonomy is written, its graph built and reviewed, a version ratified and its extraction schema generated. Shown as "Taxonomies" before 2026-12-08.
- No ADR. The ratify guard is a rule on an existing endpoint.

## Slices

1. **Stepper and ratify guard.**
   - `lib/taxonomySteps.ts`, `pages/TaxonomyStepper.tsx`, `TaxonomyStepSchema`.
   - The routes `#/taxonomy/theme/...`, `#/taxonomy/new` and `#/taxonomy/open` rewrite.
   - The Library row now navigates instead of expanding. The ratify guard.
   - Rows AC-1 to AC-33.
2. **Review queue tab.** The real `Review queue` tab in `ThemeGraph`. Rows AC-34 and AC-40 to AC-46.
3. **Sidebar and Overview.**
   - The `lib/processes.ts` changes and `HEAD_BUTTONS.rdLab`.
   - `lib/themesInProgress.ts` and the section on `#/rdLab`.
   - The universe line and `#/designStrategy`'s card switched to `resultCounts`.
   - Rows AC-50 to AC-66.

Each slice is its own PR. Slice 2 starts after slice 1 merged, because both edit the graph panel. Slice 3 can run beside slice 2.

## Acceptance

**Fixtures.** Everything is created through the API as role `approver` unless a row says otherwise. Activities are `human_approved` with a citation, so `init` approves their nodes.

- **T1:** a draft taxonomy `Stepper test` with two activities `Stack making` and `Membrane making`, each with a 20-word in-scope text and the seed keywords `["stack"]` and `["membrane"]`. Then:
  1. `POST .../init` on v1;
  2. node `Bipolar plate` (ProductTechnology, one source with quote `q1`), approved;
  3. node `Iridium` (InputMaterial, quote `q2`), left proposed;
  4. node `Ruthenium` (InputMaterial, quote `q3`), rejected with reason `r`.

  The graph has 6 nodes (Theme, two activities, Bipolar plate, Iridium, Ruthenium) and 1 open item.
- **T2:** T1 after `Iridium` is approved.
- **T3:** T2 ratified by `approver1`.
- **Demo:** the demo pack (arp-demo-data 6e8baaf). `tax_electrolyser_makers` v1 is ratified by `approver1` on `2026-11-29`, has 1 activity, no graph, and schema `sch_tax_electrolyser_makers_v1` v1 released. `tax_8456b34426f3` (`Electrification value chain`) v1 is ratified with 38 activities and a released schema. There are no dossiers.

`V(n, status, acts)` in a unit row is a `Taxonomy` with that version, status and activity count; `ratified_by` is `a` and `ratified_at` is `2026-12-01T10:00:00Z` when ratified. `<today>` in a row is the UTC date of the run, `YYYY-MM-DD`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `versions [V(1,draft,2)]`, `graph null`, `schema undefined` | `taxonomySteps` | lines `2 activities · v1 draft`, `No graph yet`, `Ready to ratify`, `After ratifying`; states `done`, `open`, `open`, `locked`; `current` `graph` | holdout |
| AC-2 | `versions [V(1,draft,1)]`, graph with nodes `[approved, approved, proposed]`, edges `[proposed]`, entries `[]` | `taxonomySteps` | step 1 line `1 activity · v1 draft`; step 2 line `3 nodes · 2 open`, state `open`; step 3 line `Waiting for step 2`, state `locked`; `current` `graph` | holdout |
| AC-3 | `versions [V(1,draft,2)]`, graph nodes `[approved, rejected]`, edges `[]`, no `entries` key | `taxonomySteps` | step 2 `2 nodes · 0 open`, `done`; step 3 `Ready to ratify`, `open`; `current` `ratify` | holdout |
| AC-4 | `versions [V(1,ratified,2)]`, `graph null`, `schema null` | `taxonomySteps` | step 2 `No graph`, `done`; step 3 `Ratified by a on 2026-12-01`, `done`; step 4 `v1 · Not generated`, `open`; `current` `schema` | holdout |
| AC-5 | as AC-4 with `schema {release_flag: false}` | `taxonomySteps` | step 4 `v1 · Not released`, `open` | holdout |
| AC-6 | as AC-4 with `schema {release_flag: true}` | `taxonomySteps` | step 4 `v1 · Released`, `done`; all four `done`; `current` `schema` | holdout |
| AC-7 | `versions [V(2,draft,3), V(1,ratified,2)]` (that order), `graph null`, `schema {release_flag: true}` | `taxonomySteps` | step 1 `3 activities · v2 draft`; step 2 `No graph yet`, `open`; step 3 `Ready to ratify`; step 4 `v1 · Released`, `done`; `current` `graph` | holdout |
| AC-8 | `versions [V(1,ratified,2)]`, `graph null`, `schema undefined` | `taxonomySteps` | step 4 line `v1 · …`, state `open` | holdout |
| AC-9 | `versions [V(1,draft,0)]`, `graph null` | `taxonomySteps` | step 1 `0 activities · v1 draft`, `open`; `current` `activities` | holdout |
| AC-10 | graph with entries `[proposed]` and no other proposed item, latest draft | `taxonomySteps` | step 2 line ends with `· 1 open`, state `open` | holdout |
| AC-11 | e2e stack, T1 | open `#/taxonomy/theme/<T1 id>` | `h1` `Stepper test`; the tablist `Steps` has 4 tabs; the tab with `aria-selected="true"` is the one whose text contains `Graph` and `6 nodes · 1 open`; the hash stays `#/taxonomy/theme/<T1 id>` | holdout |
| AC-12 | e2e stack, T1 | read the four tabs' `data-state` in order | `done`, `open`, `locked`, `locked` | holdout |
| AC-13 | e2e stack, T1 | open `#/taxonomy/theme/<T1 id>/ratify` | the Ratify tab is selected; the button `Ratify version 1…` is disabled; the text `Decide the 1 open graph proposals first.` is visible | holdout |
| AC-14 | e2e stack, T1, Graph tab focused | press ArrowRight, then End, then ArrowRight, then Home | the selected tab is Ratify, Schema, Activities, Activities; the hash after the last key ends with `/activities` | holdout |
| AC-15 | e2e stack, T1 | read `tabindex` of the 4 tabs | exactly one is `0` (the selected one), three are `-1` | holdout |
| AC-16 | e2e stack, T1 | open `#/taxonomy/theme/<T1 id>/bogus` | the Graph tab is selected (current step) | holdout |
| AC-17 | e2e stack, T1 | open `#/taxonomy/theme/<T1 id>/schema` | panel text `The schema is generated from a ratified version. Ratify in step 3 first.` | holdout |
| AC-18 | e2e stack, T2 | open `#/taxonomy/theme/<T2 id>` | Ratify tab selected; its text contains `Ready to ratify`; the button `Ratify version 1…` is enabled | holdout |
| AC-19 | e2e stack, T2 | press `Ratify version 1…`, confirm | the Ratify tab's text contains `Ratified by approver1 on <today>`; the Schema tab's text contains `v1 · Not released`; the link `Next: Theme Builder →` is present; no reload happened | holdout |
| AC-20 | e2e stack, T3 | open the Schema step, press `Release schema`, confirm | without a reload, the Schema tab's text contains `v1 · Released` and the panel shows `Schema: Released by approver1 on <today>` | holdout |
| AC-21 | running app with the demo pack | open `#/taxonomy/theme/tax_electrolyser_makers` | tab texts contain `1 activity · v1 ratified`, `No graph`, `Ratified by approver1 on 2026-11-29`, `v1 · Released`; Schema tab selected | evaluator |
| AC-22 | running app with the demo pack | open the Graph step of `tax_electrolyser_makers` | text `Version 1 is ratified without a graph. Start version 2 in step 1 to add one.`; no button `Start the graph` | evaluator |
| AC-23 | running app with the demo pack | open the Activities step of `tax_electrolyser_makers` | a button `Start version 2` and a button `Map to NACE / NAICS / SIC / GICS` are present; the `ul` with `aria-label="Versions"` has one `li` containing `v1 · ratified` and a link `Graph` | evaluator |
| AC-24 | e2e stack, T3 | open `#/taxonomy`, click the row name `Stepper test` | the hash becomes `#/taxonomy/theme/<T3 id>`; no row expands on the library page before navigation | holdout |
| AC-25 | e2e stack, T3 | open `#/taxonomy/open/<T3 id>` | the hash becomes `#/taxonomy/theme/<T3 id>` and `history.length` did not grow | holdout |
| AC-26 | e2e stack | open `#/taxonomy/new` | the sub-tab `New taxonomy` has `aria-pressed="true"` and the heading `1. Method & theme` is visible | holdout |
| AC-27 | e2e stack | open `#/taxonomy` | `h1` `Define theme` | holdout |
| AC-28 | e2e stack, T3 | open `#/taxonomy/theme/<T3 id>` | breadcrumb text `R&D Lab / Define theme / Stepper test`, the middle part links to `#/taxonomy`; a pill `v1 · ratified` | holdout |
| AC-29 | e2e stack, T3, then `Start version 2` (v2 draft, no graph) | open `#/taxonomy/theme/<id>` | pills `v2 · draft` and `v1 · ratified`; the Schema tab still refers to v1 (`v1 · Not released`) | holdout |
| AC-30 | T1 (1 open item) | `POST /api/taxonomies/<T1 id>/ratify` `{"version": 1}` | 409; `detail` `1 graph proposals are still open on <T1 id> v1; decide them before ratifying.`; `GET` of v1 still `status` `draft` | holdout |
| AC-31 | T2 (0 open, 1 rejected) | the same POST | 200, `status` `ratified`, `ratified_by` `approver1` | holdout |
| AC-32 | a draft taxonomy with no graph | the same POST | 200, `status` `ratified` (must not change) | holdout |
| AC-33 | T1 | in turn: `POST .../ratify` v1; approve `Iridium`; add node `Nickel` (quote `q6`, proposed); `POST .../ratify` v1; reject `Nickel` with reason `r`; `POST .../ratify` v1 | the three ratify answers are 409, 409, 200; after the first two `GET` v1 has `status` `draft` | holdout |
| AC-34 | e2e stack, T1, signed in as approver | open `#/taxonomy`, click `Stepper test`, open `Review queue · 1`, approve `Iridium` with reason `ok`, open the Ratify step and ratify, open the Schema step and release, then reload the page | before and after the reload the four tabs' `data-state` read `done`, `done`, `done`, `done`; after the reload the pills read `v1 · ratified` and the Schema tab contains `v1 · Released` | holdout |
| AC-40 | e2e stack, T1, role approver | open the Graph step, then the tab `Review queue · 1` | the panel lists exactly one row; it contains `Node`, `Iridium`, `Material` and `q2`; a reason input and buttons `Approve`, `Reject` are present | holdout |
| AC-41 | AC-40 | type reason `ok`, press `Approve` | the panel reads `Nothing waits for a review.`; the tab reads `Review queue · 0`; the Graph step tab's text contains `6 nodes · 0 open`; no page reload happened | holdout |
| AC-42 | e2e stack, T2 (Iridium approved), then edge `Iridium INPUT_TO Bipolar plate` (quote `q4`, proposed) added, then entry `boundary_case` on `Bipolar plate` (quote `q5`, proposed) added | open the Review queue tab | rows in order: the edge row (text contains `Link`, `Iridium INPUT_TO Bipolar plate`, `q4`), then the entry row (contains `Entry`, `boundary_case on Bipolar plate`, `q5`); the tab reads `Review queue · 2` | holdout |
| AC-43 | AC-42 | reject the edge with an empty reason | `Reject` is disabled while the reason is empty | holdout |
| AC-44 | e2e stack, T1, role analyst | open the Review queue tab | the row for `Iridium` is listed; no `Approve` or `Reject` button exists | holdout |
| AC-45 | e2e stack, T1 | open `#/taxonomy/graph/<T1 id>/1` and its Review queue tab | the same one row as AC-40 (the tab works on the full graph page too) | holdout |
| AC-46 | e2e stack, T1 | read the tab strip of the graph | three elements with `role="tab"`: `Graph`, `Schema preview`, `Review queue · 1` | holdout |
| AC-50 | `WORKSPACES` of the slice-3 head | `sidebarGroups(rdLab)` | exactly the three groups of the Design section, with hrefs and labels as written there | holdout |
| AC-51 | e2e stack, 1440 | open `#/rdLab` and read the sidebar links between `Needs you` and `Argus` | in order: `Overview`, `1 · Theme Radar`, `2 · Define theme`, `3 · Theme Builder`, `Research Desk`, `Value Chain Explorer`; none links to `#/themes` or `#/designStrategy` | holdout |
| AC-52 | e2e stack, T3 | open `#/taxonomy/theme/<T3 id>` | the sidebar link `2 · Define theme` has `aria-current="page"` | holdout |
| AC-53 | e2e stack | open `#/themes`, `#/designStrategy` | each still renders its `h1` as on `main` (`Theme dossiers`, `Build a thematic universe`) (must not change) | holdout |
| AC-54 | `themesInProgress([], [E, F], {})` where E is `Electrolyser makers` and F is `Electrification value chain`, each `V(1,ratified,1)` with that name | call | two rows, `Electrification value chain` then `Electrolyser makers`; each `step` `2 · Define theme · Schema`, `waitingOn` `v1 · …`, `href` `#/taxonomy/theme/<id>` | holdout |
| AC-55 | one active dossier `D` linked to taxonomy `X`, taxonomies `[X, Y]`, graphs `{}` | `themesInProgress` | two rows: `D` first with `href` `#/themes/<D id>`, then `Y`; no row for `X` | holdout |
| AC-56 | `themesInProgress([], [], {})` | call | `[]` | holdout |
| AC-57 | running app with the demo pack | open `#/rdLab` | a section headed `Themes in progress` with a table whose header cells are `Theme`, `Step`, `Waiting on`, and two body rows `Electrification value chain`, `Electrolyser makers`; a link `New theme →` to `#/taxonomy/new` in that section | evaluator |
| AC-58 | the Overview rendered in vitest with `listDossiers` and `GET /api/taxonomies` mocked empty |  render | the section shows `No themes in progress. Start one with New theme, or promote a Theme Radar candidate.` | unit |
| AC-59 | e2e stack | open `#/rdLab` | the head's first button reads `New theme →` with `href` `#/taxonomy/new`; exactly one process band, titled `Build a thematic universe`; no element with text `Research a theme` | holdout |
| AC-60 | running app with the demo pack | open `#/rdLab`, then `#/theme/theme_8990bf15d12a` | the universe line on `#/rdLab` equals the Theme Builder's `.theme-counts` text for that run, followed by `Open the review` | evaluator |
| AC-61 | running app with the demo pack | open `#/designStrategy` | the card `What the last step produced` shows the same counts text as AC-60 | evaluator |
| AC-62 | the Overview and `#/designStrategy` rendered in vitest with `GET /api/runs` mocked to no finished theme run | render | no universe line and no `Open the review` link on the Overview; no card `What the last step produced` on `#/designStrategy` (must not change) | unit |
| AC-63 | running app with the demo pack, 1440 | open `#/rdLab` | the radar card is above `Themes in progress`, which is above the process band | evaluator |
| AC-64 | running app, Demo, 390 px | open `#/rdLab`, `#/taxonomy/theme/tax_electrolyser_makers` and its Graph and Ratify steps | `document.documentElement.scrollWidth` ≤ 390 on each | evaluator |
| AC-65 | running app, T1, light and dark | look at the stepper and the Overview | the four tabs read as one ordered strip, the locked tab is visibly quieter but its text meets 4.5:1 contrast, focus rings are visible on tabs and buttons, nothing overlaps at 1440 and 390 | evaluator |
| AC-66 | running app, T1 | work through: open the theme from Define theme, decide the open proposal in the Review queue, ratify, release the schema, press `Next: Theme Builder →` | each step's line changes as AC-1 to AC-6 say without a reload; the Theme Builder opens with `Stepper test` selected | evaluator |

Must not change:
- `#/taxonomy/graph/<id>/<v>` keeps its tabs and canvas (AC-45, AC-46).
- `#/themes` and `#/designStrategy` keep rendering (AC-53).
- Ratify without a graph works as before (AC-32).
- `TaxonomySchemaLine` shows and does what it does on `main` inside step 4 (AC-20, AC-21).

### Rows of earlier specs this spec supersedes

The test writer retires these holdout rows in the same change:
- `rd-lab-target-state` AC-2 (More menu lists Themes, Build a thematic universe), AC-3 (`row`/`more` values), AC-5 (More is current on `#/themes`), AC-60 (compares with the Overview tiles; replaced by AC-60 here), AC-65 (only where it counts sidebar or More entries for `#/themes` and `#/designStrategy`).
- `theme-graph-view` AC-32 (the `Graph` link on the Library row; now in the stepper's `Versions` list, AC-23).
- `rd-lab-target-state` AC-11, only its `Ask about Taxonomies` label: the label follows the page title and becomes `Ask about Define theme`.
- Any holdout row that expands a Taxonomy Library row by clicking it, or that reads the "Research a theme" band on `#/rdLab`. The test writer lists the rows found in the holdout PR.
