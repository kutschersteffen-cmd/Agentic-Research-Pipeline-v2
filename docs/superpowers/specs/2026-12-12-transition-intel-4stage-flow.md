# Transition Intel 4-stage workflow, 2D feasibility triage & topic pack switcher

Status: Spec-critic verified; ready for review on feature integration branch `feat/transition-intel-redesign` (`main` untouched)
Slug: `transition-intel-4stage-flow`
Risk: `risk:normal` (frontend-only; no backend, database migration, OpenAPI schema, or `package.json` dependency change)
Size: `M` (2 slices of size `S`, each a separate PR targeting `feat/transition-intel-redesign`)

## Intake

- **Verdict:** `GO`
- **Scope (in):** Consolidate the analyst journey across the existing Transition Intel workbench (`#/transition/*`) into a 4-stage workflow strip with a live Topic Pack / Project switcher (`GET /api/transition-projects`), add an interactive 2D Credibility × Feasibility quadrant plot on Plan Analysis (`#/transition/plans`), add an inline `Evidence & Audit` tab and Feasibility & Headroom summary strip inside the Company Dossier (`#/transition/company/<ref>?tab=evidence`), add 4-pillar filtering (`Regulation`, `Technology`, `Demand`, `Economics`) and an `Only awaiting ratification` filter on Policies & Pathways (`#/transition/pathways`), add a live 4-pillar feasibility simulator tab on Scorecard (`#/transition/scorecard?view=feasibility`), and add a unified Stage 4 mode switch between `Plan Indicators` and `Extraction Schemas`.
- **Scope (out):** Backend API or Postgres schema changes; altering `main` or opening PRs against `main`; retiring or breaking any existing `#/transition/*`, `#/portfolio-monitoring`, or `#/transitionBarrier` route, breadcrumb, or sidebar entry; modifying `frontend/package.json` dependencies or devDependencies.
- **Proposed risk:** `risk:normal`
- **Proposed size:** `M` → split into 2 `S`-sized slices (`Slice 1` and `Slice 2`).

## In two sentences

Analysts using Transition Intel today jump across ten disconnected routes and can only inspect one hardcoded project (`climate_transition`), with no portfolio-level view separating credible plans in supportive markets from credible plans blocked by external barriers. This spec layers a 4-stage workflow strip, a live Topic Pack / Project switcher, a linked 2D Credibility × Feasibility quadrant plot, an inline dossier evidence tab, 4-pillar barrier filtering, and a live feasibility weight simulator onto the existing Transition Intel screens while keeping every legacy route, breadcrumb, and API contract intact.

## Visual mockup boards

Reference boards (Marine dark and Schneeweiß light) live beside this spec in `docs/superpowers/specs/assets/transition-intel-4stage-flow/`:

- `01_portfolio_verdicts_dark.png` & `01b_portfolio_verdicts_light.png` — Stage 1: Portfolio & Verdicts with linked 2D Credibility × Feasibility quadrant plot
- `02_company_dossier.png` — Unified Company Dossier drill-down
- `03_barriers_pathways.png` — Stage 2: 4-Pillar Barriers & Pathways with pending-ratification queue
- `04_scoring_studio.png` — Stage 3: Live 4-Pillar Feasibility Simulator
- `05_topic_pack_argus.png` — Stage 4: Topic Pack & Argus hub

Where this text and a board differ, this text wins.

## Decisions for the owner (defaults taken)

1. **Feature integration branch only (`main` untouched).** All PRs for this feature target `feat/transition-intel-redesign` (branched from `main` at `2a0193a`), never `main`, so another coding agent or owner can inspect, iterate, and evaluate the stacked PRs safely before any promotion to `main`.
2. **Zero breaking route or sidebar changes.** Existing `ScreenHead` breadcrumbs, `sidebar.ts` links, `processes.ts` entries, and all ten legacy routes stay intact so existing bookmarks and `transition-intel-linear` tests remain green without weakening any test.
3. **Active project persistence via URL query parameter (`?project=<id>`).**
   - Default project is `climate_transition`; selecting `climate_transition` omits `?project=` from the URL hash so legacy URLs stay clean.
   - Selecting any other project sets `?project=<id>` in the URL hash and preserves it across all stage-bar links, SVG issuer markers, company tabs, and Stage 4 mode tabs.
   - `workbench.*` (`frontend/src/lib/transitionWorkbench.ts`) and `slice6.*` (`frontend/src/lib/transitionScorecard.ts`) accept an optional trailing `projectId: string = PROJECT` argument so every existing caller and test continues working unchanged.
   - If `?project=<id>` names an id not yet in the fetched list (while loading or unknown), the `[role="group"][aria-label="Topic pack"]` synthesizes a fallback pill button `<button data-project-id={id} aria-pressed="true">` so the active topic pack stays visible.
   - If `GET /api/transition-projects` fails or returns empty, the switcher falls back to `[{ project_id: "climate_transition", name: "Climate Transition (ACT / IEA)", theme: "climate_transition" }]`.
4. **Exact pure frontend 4-pillar feasibility formula (`frontend/src/lib/transitionFeasibility.ts`).**
   - Uses **live `cell.rating` only** (`cell.proposed` is ignored until ratified).
   - Rating numeric map defaults (`DEFAULT_FEASIBILITY_CONFIG`): `H = 100`, `M = 55`, `L = 15`.
   - 4 pillar weights defaults: `regulation = 25`, `technology = 25`, `demand = 25`, `economics = 25` (normalised by sum of weights across present pillars; equal weights fallback if that sum is `0`).
   - Binding-constraint penalty default: `bindingBlend = 40` (`b = clamp(bindingBlend, 0, 100) / 100`).
   - Per-company pillar aggregation (`companyFeasibility(row, matrix, config)`):
     - If `row.region == null` or `row.sector == null` or `matrix == null`, fall back to `round1(100 - (row.abatement_on_l_or_m_tech_pct ?? 0))` with `bindingPillar: null`.
     - For each of the 4 pillars (`regulation`, `technology`, `demand`, `economics`), collect all matrix criteria with `c.sector === row.sector` that match that pillar (using Decision 5 below, so a `Demand & Economics` criterion contributes to both `demand` and `economics`) and have a live cell `matrix.cells[c.code]?.[row.region]` with `rating` in `{"H","M","L"}`.
     - Average the numeric rating scores (`H/M/L`) across matching cells in each pillar (`pillarScore[p]`).
     - If 0 pillars have matching cells, fall back to `round1(100 - (row.abatement_on_l_or_m_tech_pct ?? 0))` with `bindingPillar: null`.
     - Otherwise compute `weightedMean` over present pillars, `minPillar = min(present pillar scores)`, and `score = round1((1 - b) * weightedMean + b * minPillar)`.
     - Deterministic `bindingPillar` tie-break order: first pillar in `["regulation", "technology", "demand", "economics"]` attaining `minPillar` (or `null` when all present pillars equal the `H` score).
   - `CompanyTransition` computes its Feasibility & Headroom summary using `workbench.matrix(projectId)` via the exact same `companyFeasibility` helper so Plan Analysis, Company Dossier, and Scoring Studio always show identical numbers.
5. **Exact 4-pillar criterion matcher (`matchPillars(c)` in `frontend/src/lib/transitionFeasibility.ts`).**
   - Reads `raw = (c.pillar ?? c.category ?? "").trim().toLowerCase()` (extending `Criterion` in `transitionWorkbench.ts` with optional `pillar?: string | null`).
   - `regulation`: `raw === "regulation" || raw === "regulatory"`.
   - `technology`: `raw === "technology" || raw === "tech"`.
   - `demand`: `raw === "demand" || raw === "demand & economics"`.
   - `economics`: `raw === "economics" || raw === "demand & economics" || c.code.toUpperCase().includes("-E") || /\b(cost|parity|capex|price|econom)/i.test(c.criterion)`.
   - Sector `<tbody>` groups with 0 matching criteria are omitted from the matrix table.
6. **Design tokens only.** Every new CSS rule lives in `frontend/src/styles/transitionRedesign.css` and uses only `var(--arp-*)` tokens (zero hex, `rgb(`, `hsl(`, or `oklch(` literals in any added/changed `.tsx` or `.css` line; zero `frontend/package.json` `dependencies` or `devDependencies` changes).

## What changes

### 1. 4-Stage Workflow Strip & Topic Pack Switcher (`frontend/src/pages/transition/TransitionStageBar.tsx`, `frontend/src/lib/transitionProject.ts`)

Rendered at the top of `TransitionWorkbench.tsx` above the active screen:
- `<nav aria-label="Transition workflow stages">` with 4 stage links preserving `?project=<id>` when non-default:
  1. `1. Portfolio & Verdicts` → `#/transition/plans` (`aria-current="step"` when screen is `plans`, `company`, `assessments`, or `evidence`)
  2. `2. Barriers & Pathways` → `#/transition/pathways` (`aria-current="step"` when screen is `pathways`)
  3. `3. Scoring Studio` → `#/transition/scorecard` (`aria-current="step"` when screen is `scorecard`)
  4. `4. Topic Pack & Argus` → `#/transition/indicators` (`aria-current="step"` when screen is `indicators` or `schemas`)
  On an unknown screen (`Not found`), no stage link has `aria-current="step"`.
- `[role="group"][aria-label="Topic pack"]` pill buttons (`aria-pressed="true"` on the active project, `data-project-id`) populated from `GET /api/transition-projects` with fallback per Decision 3.
- When screen is `plans` or `assessments`, renders a compact 2-link switch (`role="group"`, `aria-label="Portfolio views"`): `Plan Analysis` (`#/transition/plans`) and `Assessments & Rankings` (`#/transition/assessments`) preserving `?project=<id>`.

### 2. Linked 2D Credibility × Feasibility Quadrant Plot (`frontend/src/pages/transition/PortfolioQuadrant.tsx`, `frontend/src/pages/transition/PlanAnalysis.tsx`)

Rendered inside `PlanAnalysis` (`#/transition/plans`) between the KPI strip and the issuer matrix whenever `companies.length > 0`:
- Computes for each issuer:
  - `credibility` (X-axis, 0–100): `walk_talk.walk_pct ?? 0`
  - `feasibility` (Y-axis, 0–100): `companyFeasibility(row, matrix, DEFAULT_FEASIBILITY_CONFIG).score`
  - `quadrant` (cutoffs `50` / `50`):
    - `credible_feasible`: `credibility >= 50 && feasibility >= 50`
    - `structural_headwinds`: `credibility >= 50 && feasibility < 50`
    - `laggard_supportive`: `credibility < 50 && feasibility >= 50`
    - `plan_gaps`: `credibility < 50 && feasibility < 50`
- Renders an accessible SVG scatter plot (`role="img"`, `aria-label="Credibility versus feasibility quadrant map"`) with four labelled quadrants (`Credible & feasible`, `Credible — structural headwinds`, `Laggard in supportive market`, `Structurally blocked / uncredible`) and one SVG `<a href="#/transition/company/<ref>" aria-label="<company>">` marker per visible issuer (preserving `?project=<id>` when non-default).
- Four quadrant filter buttons (`role="group"`, `aria-label="Quadrant filter"`), synced to `?quadrant=<key>` in the hash (omitted for `all`):
  - `All issuers` (`all`) — shows all issuers
  - `Credible & feasible` (`credible_feasible`) — `credibility >= 50 && feasibility >= 50`
  - `Structural headwinds` (`structural_headwinds`) — `credibility >= 50 && feasibility < 50`
  - `Plan gaps` (`plan_gaps`) — `credibility < 50` (both `laggard_supportive` and `plan_gaps`)
  Active button has `aria-pressed="true"`; clicking filters both SVG markers and issuer table rows synchronously.

### 3. Unified Company Dossier Evidence Tab (`frontend/src/pages/transition/CompanyTransition.tsx`)

- Adds a 6th tab to `COMPANY_TABS` in `frontend/src/lib/transitionWorkbench.ts`: `["evidence", "Evidence & Audit"]`.
- Selecting `Evidence & Audit` updates the hash to `#/transition/company/<ref>?tab=evidence` (preserving `?project=<id>` when non-default) and loads `workbench.evidenceAudit(companyRef, projectId)` inline:
  - Shows lever verdicts (`VERDICT_LABEL`), indicator values & review statuses (`REVIEW_LABEL`), and clickable citation buttons that open `DocViewer` beside the table without leaving `#/transition/company/<ref>?tab=evidence`.
- Renders a **Feasibility & Headroom** summary strip (`section[aria-label="Feasibility and headroom summary"]`) at the top of the loaded dossier showing four tiles: `Walk`, `Talk`, `4-pillar feasibility`, and `L/M tech exposure`.
- Existing 5 tabs (`walk-talk`, `capex`, `redlines`, `actions`, `coverage`) and standalone `#/transition/evidence` remain unchanged.

### 4. 4-Pillar Barrier Filter & Pending-Ratification Queue (`frontend/src/pages/transition/PolicyPathways.tsx`)

- On `#/transition/pathways` (Feasibility Matrix view), adds:
  - A 4-pillar filter pill group (`role="group"`, `aria-label="Barrier pillar filter"`): `All pillars`, `Regulation`, `Technology`, `Demand`, `Economics`, each displaying its live criterion count in parentheses (e.g. `Technology (2)`) and `aria-pressed="true"` on the active pill, synced to `?pillar=<key>` in the hash (omitted for `all`).
  - An `Only awaiting ratification` checkbox synced to `?pending=1` in the hash. When checked, only criteria having at least one regional cell with `cell.proposed != null` are shown; sector `<tbody>` groups with 0 matching criteria are omitted; when 0 criteria match overall, a single `tbody` renders one row reading `No barrier criteria match the active filters.`

### 5. Live 4-Pillar Feasibility Simulator in Scoring Studio (`frontend/src/pages/transition/ScorecardBuilder.tsx`, `frontend/src/pages/transition/FeasibilitySimulator.tsx`)

- Adds a 2-tab mode switch (`role="tablist"`, `aria-label="Scoring mode"`) at the top of `#/transition/scorecard`, synced to `?view=feasibility` (default `scorecard` omits `?view=`):
  - `Credibility scorecard` — renders the existing Scorecard Builder unchanged
  - `4-pillar feasibility` — renders `FeasibilitySimulator`
- `FeasibilitySimulator` provides:
  - Range slider `Binding-constraint penalty` (`min=0`, `max=100`, default `40`)
  - Four range sliders `Regulation weight`, `Technology weight`, `Demand weight`, `Economics weight` (`min=0`, `max=100`, default `25` each)
  - Three numeric inputs `H score` (`min=0`, `max=100`, default `100`), `M score` (`min=0`, `max=100`, default `55`), `L score` (`min=0`, `max=100`, default `15`)
  - `Reset defaults` button restoring all defaults with 0 HTTP requests
  - Live `Portfolio feasibility impact` table listing every issuer from `workbench.analysis(projectId)` with `Baseline` (default config), `Simulated` (current slider config), and `Delta` (`+X.X` / `-X.X` / `0.0`), updating synchronously on every input change; when `companies.length === 0`, renders `No issuers in scope yet to simulate.`

### 6. Unified Stage 4 Topic Pack & Argus Mode Switch (`frontend/src/pages/transition/PlanIndicators.tsx`, `frontend/src/pages/transition/SchemaStudio.tsx`)

- Adds a 2-link tab bar (`role="tablist"`, `aria-label="Topic pack sections"`) on both `#/transition/indicators` (overview) and `#/transition/schemas`:
  - `Plan Indicators` → `#/transition/indicators` (`aria-selected="true"` on indicators)
  - `Extraction Schemas` → `#/transition/schemas` (`aria-selected="true"` on schemas)
  Preserves `?project=<id>` when non-default.

## Slices

| Slice | Branch (base: `feat/transition-intel-redesign`) | Scope | Acceptance rows |
|---|---|---|---|
| Slice 1 | `feat/ti-redesign-slice-1` | `TransitionStageBar` + `transitionProject.ts` + `transitionFeasibility.ts` + `PortfolioQuadrant` in `PlanAnalysis` + inline `Evidence & Audit` tab & Feasibility strip in `CompanyTransition` + `transitionRedesign.css` | AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-19, AC-20, AC-21, AC-22, AC-23, AC-26 |
| Slice 2 | `feat/ti-redesign-slice-2` | 4-pillar & pending-ratification filters in `PolicyPathways` + `FeasibilitySimulator` tab in `ScorecardBuilder` + Stage 4 mode switch in `PlanIndicators` & `SchemaStudio` | AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-24, AC-25, AC-27 |

## Supersedes

No existing acceptance rows are retired. All existing routes, breadcrumbs, sidebar links, and `transition-intel-linear` / `transition-intel-workbench` tests remain intact and passing.

## Not in this spec

- Persisting custom 4-pillar feasibility weights to Postgres (follow-up spec if owner approves the interactive formula)
- Changing `sidebar.ts` or `processes.ts` navigation structure
- Modifying `main` or opening PRs targeting `main`
- Adding third-party charting or UI libraries to `frontend/package.json`

## Acceptance

"Unit harness" is `cd frontend && npm test` (Vitest + Testing Library) with mocked `/api/transition-projects` responses. "e2e stack" is `backend/scripts/e2e_stack.sh up` with seeded transition issuers (at least 2 issuers, one with `walk_pct = 80` and `abatement_on_l_or_m_tech_pct = 0`, one with `walk_pct = 75` and `abatement_on_l_or_m_tech_pct = 65`, and at least 1 barrier cell with `proposed != null`). `holdout` journey rows (`AC-26`, `AC-27`) are listed as owed until `HOLDOUT_TOKEN` runs in CI and are additionally verified in the running app by the evaluator.

Must not change: AC-9, AC-10, AC-17.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Unit harness at `#/transition/plans` | Inspect `nav[aria-label="Transition workflow stages"]` | Exactly 4 links exist with labels `1. Portfolio & Verdicts`, `2. Barriers & Pathways`, `3. Scoring Studio`, `4. Topic Pack & Argus`, and only `1. Portfolio & Verdicts` has `aria-current="step"` | unit |
| AC-2 | Unit harness with `GET /api/transition-projects` returning `climate_transition` and `prj_nature` (`Nature & Biodiversity`) at `#/transition/plans` | Click `Nature & Biodiversity` in `[role="group"][aria-label="Topic pack"]` | The hash search parameter contains `project=prj_nature` and a `GET /api/transition-projects/prj_nature/analysis` request is issued | unit |
| AC-3 | Unit harness with `GET /api/transition-projects` returning `climate_transition` and `prj_nature` at `#/transition/plans?project=prj_nature` | Mount at that URL | `Nature & Biodiversity` inside `[role="group"][aria-label="Topic pack"]` has `aria-pressed="true"` and issues `GET /api/transition-projects/prj_nature/analysis` | unit |
| AC-4 | Unit harness at `#/transition/plans` with an empty barrier matrix and 2 seeded issuers (`Alpha` walk 80% / L-M tech 0%; `Beta` walk 75% / L-M tech 65%) | Click `Structural headwinds` in `[role="group"][aria-label="Quadrant filter"]` | `Structural headwinds` has `aria-pressed="true"`, the hash includes `quadrant=structural_headwinds`, the table shows 1 company row (`Beta`), and the SVG quadrant plot shows 1 `<a>` marker (`Beta`) | unit |
| AC-5 | Unit harness at `#/transition/plans` with issuer `iss_volt` (`Volt Power AG`) | Click the SVG `<a>` marker `aria-label="Volt Power AG"` | Hash navigation moves to `#/transition/company/iss_volt` | unit |
| AC-6 | Unit harness at `#/transition/company/iss_volt` where `evidence-audit` returns 1 lever with verdict `tech_barrier_dependent` and 1 indicator with `review_status: "pending_review"` | Click tab `Evidence & Audit` | Hash updates to `#/transition/company/iss_volt?tab=evidence`, only `Evidence & Audit` has `aria-selected="true"`, and the panel displays `Tech-barrier dependent` and `✎ Review Queue` | unit |
| AC-7 | Unit harness at `#/transition/company/iss_volt?tab=evidence` | Mount at that URL and wait for company detail load | `Evidence & Audit` tab has `aria-selected="true"` without any click | unit |
| AC-8 | Pure function `computeFeasibilityScore` with ratings `{ regulation: "H", technology: "M", demand: "M", economics: "L" }` and default config (`H=100, M=55, L=15`, equal weights `25`, `bindingBlend=40`) | Evaluate `computeFeasibilityScore` | Returns `score: 39.8` and `bindingPillar: "economics"` | unit |
| AC-9 | Must not change: existing Transition Intel unit test suites (`TransitionWorkbench.test.tsx`, `TransitionWorkbenchScreens.test.tsx`, `TransitionWorkbenchSlice5.test.tsx`, `TransitionWorkbenchSlice6.test.tsx`, `sidebar.test.ts`, `processes.test.ts`) | Run `cd frontend && npm test` | Every pre-existing test passes with 0 tests deleted or weakened | unit |
| AC-10 | Must not change: design token and package hygiene on Slice 1 and Slice 2 diffs | Inspect added/changed lines in `.tsx` and `.css` files and `frontend/package.json` | 0 hex (`#xxx`), `rgb(`, `hsl(`, or `oklch(` colour literals appear; `frontend/package.json` `dependencies` and `devDependencies` are unchanged | unit |
| AC-11 | Unit harness at `#/transition/pathways` with 3 criteria (`REG-1` Regulation, `TECH-1` Technology, `DEM-1` Demand & Economics) | Click `Technology (1)` in `[role="group"][aria-label="Barrier pillar filter"]` | `Technology (1)` has `aria-pressed="true"`, hash includes `pillar=technology`, and exactly 1 criterion row (`tr:not(.ti-group)`) renders in `tbody` (`TECH-1`) | unit |
| AC-12 | Unit harness at `#/transition/pathways` with 1 criterion having a `proposed` cell and 2 criteria with no `proposed` cells | Check `Only awaiting ratification` | Hash includes `pending=1` and exactly 1 criterion row (`tr:not(.ti-group)`) renders in `tbody` | unit |
| AC-13 | Unit harness at `#/transition/pathways` with 0 criteria having `proposed` cells | Check `Only awaiting ratification` | Table body renders a single row containing `No barrier criteria match the active filters.` | unit |
| AC-14 | Unit harness at `#/transition/scorecard` | Click tab `4-pillar feasibility` | Hash includes `view=feasibility`, `4-pillar feasibility` has `aria-selected="true"`, and sliders `Binding-constraint penalty`, `Regulation weight`, `Technology weight`, `Demand weight`, `Economics weight` plus numeric inputs `H score`, `M score`, `L score` are visible | unit |
| AC-15 | Unit harness at `#/transition/scorecard?view=feasibility` with 1 issuer whose live sector/region barriers are `{ regulation: "H", technology: "M", demand: "M", economics: "L" }` | Change `Binding-constraint penalty` from `40` to `80` | The issuer row shows `Baseline` `39.8`, `Simulated` `23.3`, and `Delta` `-16.5` | unit |
| AC-16 | Unit harness at `#/transition/indicators` | Inspect `[role="tablist"][aria-label="Topic pack sections"]` and open `#/transition/schemas` | On indicators, `Plan Indicators` has `aria-selected="true"` and `Extraction Schemas` links to `#/transition/schemas`; on schemas, `Extraction Schemas` has `aria-selected="true"` | unit |
| AC-17 | Must not change: `#/transition/scorecard` default load (no `?view=`) | Open `#/transition/scorecard` | `Credibility scorecard` tab has `aria-selected="true"`, `Save draft`, textbox `Name`, and region `Group G1` are visible, and `Binding-constraint penalty` is absent | unit |
| AC-18 | Running app in Marine dark and Schneeweiß light at 1440×900 and 390×844 | Visit `#/transition/plans`, `#/transition/company/<ref>?tab=evidence`, `#/transition/pathways`, `#/transition/scorecard?view=feasibility`, `#/transition/indicators` | `document.documentElement.scrollWidth <= window.innerWidth`, no text overlaps or clips, all colours follow `--arp-*` tokens, and amber appears only on pending/proposed items | evaluator |
| AC-19 | Pure function `companyFeasibility` with 2 `Technology` cells (`H` and `L`) in the issuer's sector/region and an empty-matrix call for an issuer with `abatement_on_l_or_m_tech_pct = 35` | Evaluate both cases with default config | Multi-cell case averages Technology to `57.5` (`(100 + 15) / 2`) and returns `score: 57.5`; empty-matrix case returns fallback `score: 65` (`100 - 35`) and `bindingPillar: null` | unit |
| AC-20 | Unit harness at `#/transition/plans` when `GET /api/transition-projects` returns HTTP 500 | Mount at `#/transition/plans` | `[role="group"][aria-label="Topic pack"]` renders 1 button `Climate Transition (ACT / IEA)` with `data-project-id="climate_transition"` and `aria-pressed="true"` | unit |
| AC-21 | Unit harness at `#/transition/plans?project=prj_nature` | Inspect `[role="group"][aria-label="Portfolio views"]` and stage-bar links | `Assessments & Rankings` links to `#/transition/assessments?project=prj_nature`, and `3. Scoring Studio` links to `#/transition/scorecard?project=prj_nature` | unit |
| AC-22 | Unit harness at `#/transition/company/iss_volt` with `walk_pct = 40`, `talk_pct = 60`, `abatement_on_l_or_m_tech_pct = 60`, and empty matrix | Wait for company detail load and inspect `section[aria-label="Feasibility and headroom summary"]` | Displays exact values `40%` (`Walk`), `60%` (`Talk`), `40.0` (`4-pillar feasibility`), and `60%` (`L/M tech exposure`) | unit |
| AC-23 | Unit harness at `#/transition/company/iss_volt?tab=evidence` where an indicator has a `FactEvidence` citation (`title: "Annual Report 2025"`, `page: 14`, `quote: "Capex 55%"`, `filename: "ar.pdf"`) | Click the citation button `p. 14` beside `"Capex 55%"` | `DocViewer` opens beside the table displaying `Annual Report 2025` and `p. 14` while the hash stays `#/transition/company/iss_volt?tab=evidence` | unit |
| AC-24 | Unit harness at `#/transition/pathways` with criteria `REG-1` (`Regulation`), `STL-E1` (`Economics`, `"Delivered H2 cost parity"`), and `DEM-1` (`Demand & Economics`) | Click `Economics (2)` in `[role="group"][aria-label="Barrier pillar filter"]` | `Economics (2)` has `aria-pressed="true"`, hash includes `pillar=economics`, and exactly 2 criterion rows (`STL-E1`, `DEM-1`) render in `tbody` | unit |
| AC-25 | Unit harness at `#/transition/scorecard?view=feasibility` after changing `Binding-constraint penalty` from `40` to `80` (same fixture as AC-15) | Click `Reset defaults` | Penalty returns to `40`, issuer row shows `Simulated` `39.8` and `Delta` `0.0`, and 0 HTTP requests are issued by the click | unit |
| AC-26 | e2e stack (or unit harness router) starting at `#/transition/plans` with 2 seeded issuers (`Alpha` feasible, `Beta` structural headwinds) | Filter `Structural headwinds`, click `Beta` SVG marker, click `Evidence & Audit`, then reload at the resulting hash | Post-reload URL stays `#/transition/company/<Beta>?tab=evidence` with `Evidence & Audit` selected (`aria-selected="true"`) and inline lever verdicts visible | holdout |
| AC-27 | e2e stack (or unit harness router) starting at `#/transition/pathways` with a proposed `Technology` barrier cell | Filter `Technology`, check `Only awaiting ratification`, reload; then click `3. Scoring Studio`, click `4-pillar feasibility`, reload | First reload preserves `?pillar=technology&pending=1` and the filtered row; second reload preserves `?view=feasibility` with `Binding-constraint penalty` slider visible | holdout |
