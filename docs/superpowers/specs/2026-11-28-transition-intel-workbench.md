# Transition Intelligence Platform — Research Workbench & Scorecard Specification

Status: Draft, for owner approval
Slug: `transition-intel-workbench`
Base commit: `b9890fe`
Risk: `risk:normal` (new workspace screens, project-scoped persistence, research drafting agents, bottom-up scorecard evaluator, StewardIQ/Argus bridges; no auth bypass or unratified auto-apply paths)
Size: six PR slices (PR 1–PR 6, see `## Phased Implementation Plan`)

---

## 1. Architecture & Workflow Overview

Transition Intel is redesigned into a **7-screen specialist research, assessment, and scorecard workbench** (with **Risk Monitoring** retained under **More ▾**) that ships with **Climate Transition (ACT / IEA)** as its flagship project and generalizes identically to additional **thematic projects** (*Nature & Biodiversity / TNFD*, *Circular Economy*, etc.).

Analysts do not treat feasibility matrices, sector pathways, or plan indicators as read-only reference tables:
- They **search authoritative sources** (IEA, IRENA, EUR-Lex, Federal Register, ACT Initiative, SBTi, IMO, GCCA, SBTN, TNFD, or uploaded PDFs) directly inside the workbench and read them in an integrated **side-panel Doc/PDF Viewer**.
- Dedicated **Research Agents** assist in drafting **Regulatory & Transition Barriers**, **Sector Pathways & Benchmarks**, and **Plan Indicators & Rules** — strictly following ARP's **Propose, never apply** principle (`✎ Proposed` → `Ratified`).
- Analysts can enter **their own assessments** directly, updating the live feasibility matrix and sector pathways with full audit history and immediate propagation downstream.
- Company performance is audited at the **indicator** and **decarbonisation action/lever vs. sector tech barrier** level, scored bottom-up via a composable **Indicator Scorecard Builder**, and handed off as live ratings, StewardIQ engagement programmes, CSV exports, and production **Argus Preset Schemas**.

```mermaid
flowchart LR
    S1["1. Plan Analysis<br/>Overview + Per-Company Pages"] <--> S4["4. Evidence & Action-Barriers<br/>Indicators vs. Argus · Actions × Tech Barriers"]
    S2["2. Policies & Pathways<br/>Full-Window Research Agents + PDF Viewer"] --> S1
    S2 --> S4
    S3["3. Plan Indicators<br/>64 Walk/Talk + Rules + Research Agent"] --> S4
    S3 --> S7["7. Extraction Schemas<br/>Full Argus Preset Schema Studio"]
    S2 -. "Metrics, redlines & policy checks" .-> S7
    S7 -- "Publish Argus Preset & Run" --> S4
    S4 --> S5["5. Scorecard<br/>Indicator Rules → Groups → Normalisation → Rating Scale"]
    S5 --> S6["6. Assessments & Rankings<br/>Letter Ratings · Overrides · StewardIQ & CSV"]
```

### Workspace Row (`frontend/src/lib/processes.ts`)

Inside `#/transitionIntel` and all child routes, the 44px workspace row renders in exact workflow order:

1. **Plan Analysis** (`#/transition/plans` — default opening view; drills into `#/transition/company/<ref>?tab=<dimension>`)
2. **Policies & Pathways** (`#/transition/pathways` — Barriers Matrix & Sector Pathways; clicking any cell or sector opens a **full-window workbench** with side **Doc/PDF Viewer**)
3. **Plan Indicators** (`#/transition/indicators` — Walk/Talk indicators & validation rules + Research Agent + side **Doc/PDF Viewer**)
4. **Evidence & Action-Barriers** (`#/transition/evidence` — Indicators vs. Argus Extractions + Decarbonisation Actions/Levers vs. Sector Tech Barriers + side **Doc/PDF Viewer**)
5. **Scorecard** (`#/transition/scorecard` — bottom-up indicator-level scorecard builder)
6. **Assessments & Rankings** (`#/transition/assessments` — live letter ratings, rankings, four-eyes overrides, CSV & StewardIQ handoffs)
7. **Extraction Schemas** (`#/transition/schemas` — full `DataPointSchema` builder & Argus Preset publisher)
8. **More ▾**: **Risk Monitoring** (`#/portfolio-monitoring`)

### Existing Workspace Quirks Resolved in Scope

1. Move `PortfolioRiskMonitoringTool` export into `frontend/src/features/transition/index.ts` alongside the seven specialist screens.
2. Route step 3 of *Climate transition review* in `frontend/src/lib/processes.ts` to `#/transition/plans` so `ProcessBar` no longer drops on the retired `#/transitionPlan` redirect.
3. Pass `activity` (feeds + `lastMonthlyRun`) into `cardView` and include `transition_barrier_derivation` + `transition_research` in `transitionIntel.runTypes`.

---

## 2. Screen-by-Screen Specification

### Screen 1: Plan Analysis & Dedicated Company Transition Pages (`#/transition/plans` & `#/transition/company/<ref>`)

**Landing Matrix (`#/transition/plans`)**
- Portfolio/sector overview table with live stat tiles (*In-Scope Issuers*, *Avg Walk vs. Talk*, *Active Redline Breaches*, *Avg Preset Coverage*) and filters (Sector, Redline Breached, Talk-Heavy Gap, Search).
- Every issuer row exposes clickable dimension cells:
  - **Walk / Talk** (`Walk % · Talk %` segmented bar)
  - **Capex vs. Ratified Pathway** (actual % vs. live Screen 2 ratified benchmark & gap in pp)
  - **Redlines, Flags & Live Barriers** (redline status, consistency flag count, live Screen 2 barrier rating)
  - **Tech-Barrier Abatement Risk** (% of promised 2030 abatement resting on `L`/`M` tech barriers)
  - **Coverage** (percentage + 4-preset coverage rail: `64-Ind`, `Capex`, `Actions`, `KPIs`)
- **Direct Navigation**: Clicking a company name opens the **Company Transition Detail Page** (`#/transition/company/<ref>`); clicking any specific dimension cell opens that company page **directly on that dimension's tab**.

**Dedicated Company Transition Page (`#/transition/company/<ref>`)**
- Full-page, single-company deep dive with breadcrumb `← Back to Plan Analysis`, company switcher, and **5 Dimension Tabs**:
  1. **Walk / Talk**: Full breakdown across `target`, `governance`, `strategy`, `tracking` indicators showing company answers vs. expert guidelines and walk/talk balance.
  2. **Capex & Pathway**: Company RY / RY+1 low-carbon capex share and R&D tests compared side-by-side against the live ratified sector ACT/IEA pathway benchmark, plus delivery KPI trajectory bars.
  3. **Redlines, Flags & Barriers**: Each applicable sector redline check (`PASS` / `BREACHED`), every raised consistency flag with cited facts, internal carbon price vs. IEA WEO 2024 scenario price, and regional barrier exposure.
  4. **Actions × Tech Barriers**: Complete list of the company's decarbonisation levers/actions matched against regional technology & regulatory barrier ratings, with capex allocation & abatement-at-risk metrics.
  5. **Coverage & Extraction**: Preset-by-preset coverage status (`transition_plan_indicators`, `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis`), missing fields, and 1-click **"Extract Missing in Argus →"**.
- Toggleable **Side-Panel Doc/PDF Viewer** opens the exact company filing page directly beside the analysis whenever a cited figure is clicked.

---

### Screen 2: Policies, Barriers & Sector Pathways (`#/transition/pathways`)

Maintains the two-mode overview (**Regulatory & Transition Barriers** matrix and **Sector Pathways & Benchmarks** table), upgraded with **Full-Window Focus Workbenches + Integrated Doc/PDF Viewer**:

- **Full-Window Focus Mode (No Cramped Bottom Panels)**: Clicking any `(criterion, region)` cell in the Feasibility Matrix OR clicking any **Sector** in Sector Pathways transitions the entire viewport into a dedicated **Full-Window Research & Drafting Workbench** (`← Back to Feasibility Matrix` / `← Back to Sector Pathways`).
- **2-Column Full-Window Layout**:
  - **Main Column (~58%)**:
    1. **Research Agent & Authoritative Sources**: Search authoritative legal/methodology registries (`build_web_search_client`, EUR-Lex/ELI, IEA, IRENA, ACT, SBTi, GCCA, IMO, EUDR, SBTN) or attach local PDFs; rank candidates by `authority_score %`; approve trusted sources; run verbatim-grounded extraction (`extract_one_field`); invoke the dedicated **Barrier Research Agent** or **Pathway Research Agent** to draft a grounded `✎ Proposed` update.
    2. **Interactive Analyst Assessment / Benchmark Editor**: Analyst directly edits feasibility rating (`H`/`M`/`L`), confidence, evidence narrative, quantitative facts, rationale (for Barriers) OR capex %, R&D tests, redlines, delivery KPIs, scenario prices (for Sector Pathways). Saving marks the cell/pathway `✎ Proposed`; **Ratify** commits it to the live matrix/pathways and propagates immediately across Screens 1, 4, 5, and 6.
    3. **Audit History**: Immutable trail (`Bundled` → `Agent Draft` → `Analyst Proposal` → `Ratified`).
  - **Side Panel (~42% — Interactive Doc/PDF Viewer)**:
    - Stays pinned beside the research & drafting pane (collapsible on narrow screens).
    - Lets the analyst switch between any proposed/approved source document or uploaded PDF, step through pages (`Prev / Next`, page jump), view formatted excerpts/tables with highlighted cited passages (`cite-highlight`), search within the document, and click **"Extract Highlighted Passage"** straight into the assessment form.

---

### Screen 3: Plan Indicators & Rules (`#/transition/indicators`)

Dedicated workbench for configuring transition plan assessment indicators (starting with the **64 Colesanti Senni et al. Walk/Talk indicators** for Climate Transition, or theme-specific indicators for Nature/TNFD and custom projects):

- **Overview Table**: Filter by category (`target`, `governance`, `strategy`, `tracking`), classification (`walk` / `talk`), rule presence (`requires`, `numeric/series`), or status (`Bundled` / `✎ Proposed` / `Custom`), plus **+ Add Indicator**.
- **Full-Window Indicator Workbench + Doc/PDF Viewer** (on clicking any indicator or **+ Add Indicator**):
  - **Indicator Definition Editor**: Identifier (e.g., `A_ambition_4`), category, `walk` vs. `talk` classification, data type (`boolean`, `percentage`, `number`, `currency_amount`, `enum`), question wording, and expert-centric extraction guideline.
  - **Additional Rules Editor**:
    - `RequiresRule`: Parent indicator prerequisite (e.g., `tp_a_ambition_4` requires `tp_a_ambition_3 == YES`).
    - `ThresholdRule` / `SeriesRule`: Quantitative verification against numeric helper fields (e.g., 3-year YoY emissions series check for `A_progress_67`).
    - `Cross-Check / Consistency Rule`: Links indicator answer to Capex/Redline facts.
  - **Dedicated Indicator Research Agent + Side Doc/PDF Viewer**: Searches authoritative transition-plan disclosure standards (TPT Disclosure Framework, GFANZ, ACT Core/Sector, CSRD ESRS E1, SBTi, TNFD LEAP) with live document inspection in the right panel to draft new indicator wording, guidelines, seed keywords, or validation rules (`✎ Proposed` → `Ratified`).
  - **Sync to Extraction Schemas**: Ratified indicator edits sync to Screen 7's Argus Preset Schema.

---

### Screen 4: Evidence & Action-Barrier Audit (`#/transition/evidence`)

Dedicated cross-audit screen connecting **Argus extracted data**, **Plan Indicators**, and **Sector Tech & Policy Barriers**:

- **Company & Sector Selector Bar** at top, with toggleable **Side-Panel Doc/PDF Viewer** (renders the company's Transition Plan / Annual Report page alongside sector barrier source documents).
- **Section A · Decarbonisation Actions / Levers vs. Sector Tech Barriers**:
  - Detailed table of every decarbonisation action/lever extracted from the company's transition plan (`sch_transition_plan_actions`), showing:
    - **Action / Lever & ACT Core Code** (e.g., *DRI-H2 blast furnace conversion · ACT B02*, *Brevik CCUS capture hub*, *ReFuelEU 6% SAF uplift*)
    - **Status & Timeframe** (`Completed` / `FID Approved` / `Commissioning` / `Pilot` / `Delayed` · target year)
    - **Operating Region** (`EU` / `US` / `CN`)
    - **Promised Abatement Share** (% of company's 2030 reduction target / MtCO₂e)
    - **Capex Allocated vs. Needed** (funding ratio & gap)
    - **Matched Sector Tech & Policy Barriers** (pulled live from Screen 2, explicitly separating **Tech Barrier** vs. **Regulatory Barrier** vs. **Demand Barrier** with `H`/`M`/`L` ratings)
    - **Tech-Barrier Feasibility Verdict**: Classifies each lever as **Credible / Executable** (`Tech H` + funded), **Tech-Barrier Dependent** (`Tech M` or `L`), or **Unfunded / Delayed**, and computes **% of Promised Abatement Dependent on `L`/`M` Tech Barriers**.
- **Section B · Plan Indicators vs. Argus Extracted Information**:
  - Row-by-row comparison of every active indicator against Argus's extracted answer (`YES` / `NO` / numeric value + unit), Review & Grounding status (`Approved`, `Auto-accepted`, `✎ Review Queue`, `Missing`), Rule Check result, and verbatim Evidence quote with clickable page link opening directly in the **Side-Panel Doc/PDF Viewer**.

---

### Screen 5: Bottom-Up Scorecard Builder (`#/transition/scorecard`)

Builds transparent company scores and letter ratings **bottom-up from individual indicators**:

1. **Layer 1 · Indicator-Level Scoring Rules** (organized inside Scorecard Groups):
   - **`yes_no` (`1 / 0`)**: e.g., `YES → 1.0`, `NO → 0.0`, `N/A → Exclude`
   - **`scale` (Individual Threshold Scale using `< / <= / = / >= / >`)**: Multi-band numeric ladder (e.g., Low-Carbon Capex / Pathway Ratio: `>= 100% → 5`, `>= 80% → 4`, `>= 60% → 3`, `>= 40% → 2`, `>= 20% → 1`, `< 20% → 0`)
   - **`conditional` (`IF ... AND/OR ... THEN ... ELSE ...`)**: Stored as a structured, safe JSON AST (no arbitrary `eval`) combining indicator values, barriers, or funding
   - **`enum` (Category Scale)**: Maps discrete extracted enums (e.g., Action Status `Completed=1.0`, `FID Approved=0.8`, `Pilot=0.4`, `Delayed=0.1`)
   - Per-indicator **Weight** within its group + **Missing-Data Policy** (`Score 0`, `Re-weight group`, `Exclude`).
2. **Layer 2 · Groupings & Within-Group Normalisation**:
   - Named **Scorecard Groups** (e.g., *G1: Targets & Ambition*, *G2: Capex vs. Ratified Pathway*, *G3: Decarb Levers vs. Tech Barriers*, *G4: Delivery & Tracking*, *G5: Governance & Policy*).
   - Per-group **Within-Group Normalisation**: `Pct of Max Possible (0–100)` | `Peer Min-Max (0–100)` | `Raw Weighted Sum`.
   - Per-group **Group Weight (%)** toward composite score (validated to `100%`) + optional **Group Conditional Cap** (e.g., *IF `abatement_on_L_or_M_tech > 50%` THEN cap Group G3 at `45 / 100`*).
3. **Layer 3 · Company-Level Conditional Functions & Rating Scale**:
   - Post-aggregation conditional gates: redline rating cap, consistency flag penalty, walk-vs-talk divergence tag, low-coverage provisional qualifier.
   - **Configurable Rating Scale**: *Asset Manager 7-Band Letter Scale* (`AAA`, `AA`, `A`, `BBB`, `BB`, `B`, `CCC`), *House 5-Band Grade Scale* (`A+`, `A`, `B`, `C`, `D`), or custom editable bands.
4. **Live Bottom-Up Calculation Trace**:
   - Pick any company to inspect **every indicator's raw Argus value → rule output → within-group normalised score → group weighted contribution → conditional adjustments → final score & Letter Rating**, alongside the live universe rating distribution.

---

### Screen 6: Assessments & Rankings (`#/transition/assessments`)

Executes the ratified **Scorecard** across the selected universe/portfolio/sector:
- **Ranked Company Table**: Rank, Company, Composite Score, **Letter Rating**, Group Sub-scores (`G1..G5`), Tech-Barrier Abatement Exposure %, Triggered Conditional Rules, Coverage %, and Override status (`✎ Override Proposed` / `Ratified`).
- **Company Scorecard & Four-Eyes Override Modal**: Full indicator-by-indicator trace + propose/ratify manual rating override with mandatory rationale and evidence link.
- **Downstream Handoffs**:
  - **Publish Live Ratings → StewardIQ Workbench**: Feeds live ratified ratings into `backend/arp/stewardship/worklist.py` (taking precedence over simulated `transition_grade`, with `Live · Ratified` provenance; adds project columns for additional thematic projects).
  - **Push Selected Cohort → StewardIQ Programme**: Creates/appends a StewardIQ programme (`POST /api/stewardship/programmes` + `/members`) with engagement asks derived from specific failed indicators & tech-barrier gaps.
  - **Export CSV / Committee Pack**: Structured CSV export or handoff into `#/reporting`.

---

### Screen 7: Extraction Schemas — Argus Preset Schema Studio (`#/transition/schemas`)

Composes production-ready **`DataPointSchema`** definitions matching every field of `backend/arp/schemas/datapoints.py` so a specialist can hand a complete **Preset Schema** directly to Argus:

- **Schema Header Metadata**: `schema_id`, `name`, `description`, `version`, `release_flag` (Draft vs. Released), **Register as Argus Preset** toggle (surfaces directly in Argus Step 3 `GET /api/extraction/presets`).
- **Auto-Composed Building Blocks** (pulled from Screens 2, 3, and 5): Pathway Capex & R&D, Sector Redlines, Delivery KPIs, Plan Actions/Levers, Policy/Barrier Assumptions, Walk/Talk Indicators, and Scorecard-required inputs — plus **+ Add Custom Field**.
- **Full Per-Field Argus Specification Editor**:
  - Core: `field_id`, `name`, `description`, `data_type` (`number`, `currency_amount`, `percentage`, `boolean`, `enum`, `string`, `date`), `unit`, `allowed_values`, `required`
  - Retrieval & Document Routing: `extraction_instructions`, `seed_keywords`, `source_doc_types`, `document_routing.sections`, `document_routing.fallback`, `xbrl_tags`
  - Applicability Rules: `applicability_rules.sector_codes` (ISIC Rev.4 prefixes), `countries` (ISO-2), `regimes` (`CSRD`, `SEC`, `ISSB`)
  - Validation (`check_config`): `min_value`, `max_value`, `non_negative`, `part_of`, `sum_of`, `ratio_of`, `prior_change_max`, `cross_source_tolerance`
  - Governance & Logic: `auto_accept_min`, `high_risk`, `status` (`draft` / `released`), `effective_from`, `planned_field_id`, `rules` (`RequiresRule`, `ThresholdRule`, `SeriesRule`), and `derived_rule` (`all_of` / `any_of` / `min_true`)
- **Live Schema Validation & Argus Handover**: Validates all `DataPointSchema` Pydantic invariants live; **Save to Schema Registry** (`POST /api/extraction/schemas`), **Publish as Argus Preset**, or **Save & Launch Argus Extraction Flow** (`POST /api/argus/flows`).

---

## 3. Dedicated Research Agent Architecture & Safety Guarantees

All three research agents (**Barrier Research Agent**, **Pathway Research Agent**, **Indicator Research Agent**) share a single grounded pipeline built on existing ARP primitives (`arp/discovery/site_finder.py`, `arp/transition_barrier/refresh/eurlex.py`, `arp/transition_barrier/extraction.py`, `arp/themes/research.py`):

1. **No Unapproved Web Sources**: Drafting agents may only cite sources explicitly approved by the analyst (or already in the ratified registry / uploaded PDFs).
2. **Verbatim Quote Verification**: Every extracted number or legal threshold passes through `transition_barrier/extraction.py`'s quote-grounding check; ungrounded extractions are rejected or flagged.
3. **Propose, Never Apply**: No agent can mutate a ratified rating, benchmark, or indicator directly. Every draft lands in `proposed` status (`✎ Proposed`) until reviewed and ratified.
4. **Full Audit Trail**: Every cell, benchmark, and indicator tracks `origin` (`bundled` | `agent_draft` | `analyst_assessment`), `previous_value`, `approved_sources`, `rationale`, `proposed_by`, and `ratified_by`.

---

## 4. Backend Data Model & API Surface

### Core Persistence (`backend/arp/domains/transition/` — PostgreSQL + JSONB)

1. `assessment_projects` (multi-theme project registry: `climate_transition`, `nature_tnfd`, custom themes)
2. `research_sessions` (source discovery candidates, approved sources, uploaded PDFs, verbatim-grounded extractions, and agent drafts for Barriers, Pathways, and Indicators)
3. `project_barrier_criteria` & `barrier_cell_assessments` (live feasibility matrix overlays & custom criteria)
4. `project_benchmarks` (live sector pathway, redline, KPI & scenario price overlays)
5. `project_indicators` (customized/extended Walk/Talk indicators + `RequiresRule` / numeric / consistency rules)
6. `scorecards` (versioned bottom-up scorecards: `indicator_rules_jsonb`, `groups_jsonb`, `conditional_functions_jsonb`, `rating_scale_jsonb`, `status` = `draft` | `ratified`)
7. `assessment_snapshots`, `assessment_issuer_scores`, `assessment_handoffs`
8. `custom_argus_presets` (bridges Transition Intel published schemas into `GET /api/extraction/presets`)

### Key API Endpoints (`backend/arp/api/routers/transition_projects.py`)

- **Projects & Plan Analysis**: `GET/POST /api/transition-projects`, `GET .../analysis`, `GET .../companies/{ref}/detail`
- **Research Agents & Doc Viewer**:
  - `POST .../research/search`, `POST .../research/upload`, `GET .../research/documents/{doc_id}` (PDF/document stream for side-panel viewer)
  - `POST .../research/extract`, `POST .../research/draft-barrier`, `POST .../research/draft-benchmark`, `POST .../research/draft-indicator`
- **Interactive Barriers, Pathways & Indicators**:
  - `GET .../barriers/matrix`, `POST .../barriers/criteria`, `PUT .../barriers/cells/{code}/{region}`, `POST .../barriers/cells/{code}/{region}/ratify`
  - `GET .../pathways`, `PUT .../pathways/{sector}`, `POST .../pathways/{sector}/ratify`
  - `GET/POST/PUT .../indicators`, `POST .../indicators/{id}/ratify`
- **Evidence & Action-Barrier Audit**: `GET .../companies/{ref}/evidence-audit`
- **Bottom-Up Scorecard Engine**: `GET/POST .../scorecards`, `POST .../scorecards/preview`, `POST .../scorecards/{id}/versions/{v}/ratify`
- **Assessments, Handoffs & Argus Presets**: `POST/GET .../assessments`, `POST .../overrides`, `POST .../ratify`, `GET .../export.csv`, `POST .../handoff/stewardship-grades`, `POST .../handoff/stewardship-programme`, `POST .../schemas/publish-preset`

---

## 5. Design System Compliance (`DESIGN.md`)

- **The One Signal Rule**: Signal amber (`#e0b25a`) marks *only* items awaiting a person (`✎ Proposed` agent drafts, unratified matrix/pathway/indicator edits, draft scorecards, and unratified analyst overrides).
- **Evidence Paper**: Quoted source passages render in `Source Serif 4` on `#f5f2ea` paper with highlighted cited spans (`--paper-mark`).
- **Provenance Is Not Status**: Live ratified ratings, agent drafts, analyst overrides, and simulated/sample figures are always distinctly marked; coverage % is never hidden.
- **Pixel Mark Language & Flat Cards**: Square status dots (`0px`), segmented 8px bars (2px gaps), flat `#0b0c0f` panels with 1px hairlines.

---

## 6. Phased Implementation Plan

| Phase | Scope | Key Verification |
| --- | --- | --- |
| **PR 1 · Domain Store & Bottom-Up Scorecard Engine** | Models & Alembic migration for projects, research sessions, matrix/pathway/indicator overlays, and bottom-up `Scorecard` evaluator (`yes_no`, `scale`, JSON-AST `conditional`, `enum`, within-group normalisations, conditional gates, letter rating scales). | `pytest` property & unit tests covering all rule types, normalisations, missing-data policies, and deterministic replay. |
| **PR 2 · Dedicated Research Agents (Barriers, Pathways, Indicators) & Doc Streaming** | Source discovery wrapper (`build_web_search_client` + EUR-Lex/ELI), verbatim-grounded extraction (`extract_one_field`), 3 drafting agents (Barrier, Pathway, Indicator), and document/PDF viewer streaming endpoint. | Grounding & safety tests verifying unapproved sources and ungrounded quotes are rejected and drafts never auto-ratify. |
| **PR 3 · Evidence-Audit, Assessments, StewardIQ & Argus Preset Bridges** | Company detail & evidence/action-barrier audit endpoints, snapshot/override/CSV export, live StewardIQ `worklist.py` rating feed & programme handoff, and `DataPointSchema` validation + Argus Preset registration. | API integration tests + `DataPointSchema` Pydantic round-trip validation + OpenAPI check. |
| **PR 4 · Workspace Shell, Screen 1 (Plan Analysis + Company Pages) & Screen 2 (Full-Window Policies/Pathways + PDF Viewer)** | `TransitionProjectContext`, updated `processes.ts` (7 screens + Risk Monitoring under `More`), Plan Analysis + per-company 5-tab detail pages, and full-window Barriers & Pathways research views with integrated side-panel Doc/PDF Viewer. | Vitest routing/component tests + E2E test: cell/sector research → analyst edit → ratify → live update on Company Detail page. |
| **PR 5 · Screen 3 (Plan Indicators) & Screen 4 (Evidence & Action-Barrier Audit)** | Indicator editor + Indicator Research Agent + PDF viewer; Evidence & Action-Barrier audit screen comparing Argus extractions and decarbonisation levers vs. sector tech barriers. | Component & E2E verification of action-to-tech-barrier feasibility calculation & citation viewer jump. |
| **PR 6 · Screen 5 (Scorecard Builder), Screen 6 (Assessments & Rankings) & Screen 7 (Argus Preset Schema Studio)** | Bottom-up Scorecard Builder with live indicator-to-letter-rating trace; Assessments & Rankings with overrides/StewardIQ/CSV handoffs; full Argus Preset Schema Studio; Nature/TNFD template & custom project wizard. | End-to-end test: build indicator rules → compute letter ratings → push to StewardIQ → publish Argus Preset Schema & launch flow. |
