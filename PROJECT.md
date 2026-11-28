# Project: StewardIQ Consolidated Master Plan

- **Repository:** `/home/antigravity/kutschersteffen-cmd/Agentic-Research-Pipeline-v2`
- **Baseline Commit:** `ff2d944` (`main`)
- **Canonical Specs:**
  - `docs/STEWARDIQ_CONSOLIDATED_PLAN.md` (Milestones M1–M5, Architecture Rules R1–R8, 6 Design Decisions)
  - `docs/STEWARDSHIP_VOICE_UNIFIED_DATA_MODEL.md` (Unified Postgres DDL, SQL Views, SEC N-PX provenance)
  - `/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/258d2932-5030-4b91-a304-f686e970c28a/stewardship_studio_mockup.html` (7-Workspace UI & UX Reference)
  - `/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/258d2932-5030-4b91-a304-f686e970c28a/codebase_review.md` (Grounded Codebase Review)
- **Step 0 Survey Reports:**
  - `.agents/teamwork/teamwork_preview_spec_miner_survey_1/handoff.md`
  - `.agents/teamwork/teamwork_preview_spec_miner_survey_2/handoff.md`
  - `.agents/teamwork/teamwork_preview_explorer_survey_3/handoff.md`

---

## Architecture

### Core Non-Negotiable Rules (R1–R8)
- **R1 — Agents propose · People ratify:** Tiered Four-Eyes RBAC on `backend/arp/api/auth.py` (`viewer` / `analyst` / `approver`). Actor/validator identity MUST come from authenticated `Principal.user_id` (normalized `.strip().lower()`), NEVER client-supplied request bodies. Reserved user ID `'model'` is rejected everywhere.
- **R2 — LLM plans · Deterministic code computes:** All EUR rollups, WACI, financed emissions, expectation gap %, GoRules scores, VOICE categories (`derived_voice_category`), and `ChartSpec` visuals are computed deterministically in SQL / Python / `zen-engine==2.0.2`. All citations are programmatically grounded (`doc_id`, `page`, verbatim quote / XBRL tag).
- **R3 — Postgres is the single system of record:** Zero new `.jsonl` or local-disk stores. All 6 stewardship JSONL logs (`programmes/events.jsonl`, `tier_assignments.jsonl` + `bilateral_picks.jsonl`, `policies` activations/versions, `notes/notes.jsonl`, `triggers/events.jsonl`, plus `selection/<cycle>/<scope>.jsonl` in `worklist.py`) migrate into Postgres via idempotent `arp db import-stewardship`, and file-store fallbacks in `engagement_store_factory.py` are retired.
- **R4 — One canonical company identity (`companies.id` UUID):** Every stewardship, voting, portfolio, and expectation-assessment table references `companies.id` (`UUID`, `company_uuid`), preserving `(source, external_id)` idempotency; `legacy_companies` reads are retired in M5.
- **R5 — EUR single reporting currency:** All cross-portfolio rollups, hot-spot thresholds (default `>= EUR 105M`), `ChartSpec` metrics, and all 7 frontend workspaces compute and display strictly in EUR (`€`) — no `$` or `£` drift.
- **R6 — House Truth + Client Overlay (Zero Duplication):** Core stewardship data lives once as House Truth; per-client divergences live exclusively in `stw_client_exceptions` + holdings-derived mandate attribution (`holdings.as_of_date`).
- **R7 — Zero-Leakage FIR VOICE & Zero Survivorship Bias:** Held `L3+` scores (`influence_level >= 3 AND validation_status <> 'Approved'`) are masked to `NULL` in `v_voice_layer_a_external`, CSV/JSON exports, `voice_derivation_formula`, AND `influence_rationale` prose. Routine Dialogues (`interaction_class = 'Dialogue'`, `voice_eligible = FALSE`) are excluded from external Layer A and VOICE KPIs. Terminations MUST carry a structured `exit_reason_code` (`CHECK` constraint) and are archived in append-only lifecycle events, never hard-deleted.
- **R8 — Transition Barrier Polarity:** `H` = High feasibility (low structural barrier), `M` = Moderate feasibility, `L` = Low feasibility (high structural barrier) across 3 pillars (`Technology`, `Regulation`, `Demand & Economics`) × 3 regions (`EU`, `US`, `China`). Never invert polarity.

### System Layers & Data Flow
1. **Postgres System of Record (`backend/arp/db/models.py`, `backend/arp/storage/postgres_models.py`, `stewardship_models.py`, `postgres_schema.py`, `stewardship_schema.py`):** Canonical `companies` (UUID) joined to `holdings`/`securities`, `field_observations`, `barrier_facts`, `documents`, `vote_*` (SEC N-PX), existing `stw_*` (extended in place), and new `STEWARDIQ_TABLES` + 3 deterministic SQL views (`v_voice_layer_a_external`, `v_voice_layer_a_internal_audit`, `v_portfolio_issuer_risk_hotspots`).
2. **Deterministic Rules & Analytics Layer:**
   - GoRules ZEN Engine in exact lockstep: Python `zen-engine==2.0.2` ↔ Browser `@gorules/zen-engine-wasm32-wasi@2.0.2`.
   - Portfolio EUR aggregation + `ChartSpec` Pydantic schema + `vl-convert-python` SVG/PNG renderer + `arp portfolio chart` CLI + upgraded `qa_agent.py` (LLM plans query spec → deterministic compute + CLI command).
   - Deterministic E8 Compliance Style Check (`arp/stewardship/style.py`).
3. **Domain API Layer (`backend/arp/api/routers/`):** Decomposed 6 stewardship domain routers (`stewardship_cases`, `stewardship_programmes`, `stewardship_lifecycle`, `stewardship_voice`, `stewardship_policies`, `stewardship_reporting`) + upgraded `portfolio.py`, guarded by Tiered Four-Eyes RBAC (`arp/stewardship/rbac.py` over `arp/api/auth.py`). OpenAPI exported via `backend/scripts/export_openapi.py` → `frontend/src/api/openapi.json` → `npm run gen:api`.
4. **7-Workspace Stewardship Studio (`frontend/src/pages/steward/` + `frontend/src/lib/`):** Pure-logic modules tested via native `node --test --experimental-strip-types`, rendering 7 consolidated workspaces (`Triage Inbox`, `Portfolio Monitor`, `Selection Workbench`, `Issuer War-Room`, `Policy Simulator`, `Client Overlay`, `Reporting`) sharing Global Mandate Overlay Switcher, Proxy Season Focus Mode, and 7 global drawers/modals.
5. **Platform Hardening Layer (M5):** Standalone `arp worker run` process for 7 schedulers + `plan_worker`, heartbeat/`worker_id`-based stale turn reaping, `ARP_AUTH_MODE=oidc`, hot-path `# shortcut:` fixes, and `legacy_companies` read retirement.

---

## Feature Inventory

Every feature discovered across all 3 Step 0 Survey reports is assigned to an explicit milestone (0 unassigned).

| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| F01 | Runtime Environment & Baseline Provisioning | Docker Postgres (`pgvector/pgvector:pg16`), `backend/.venv` (`zen-engine==2.0.2`, `vl-convert-python`), `frontend/node_modules` (`@gorules/zen-engine-wasm32-wasi@2.0.2`), baseline `pytest`/`ruff`/`tsc`/`node --test` verification | M0 | survey_3 |
| F02 | Tiered Four-Eyes RBAC & `'model'` Actor Guard | Maps stewardship approvals onto `auth.py` (`viewer`/`analyst`/`approver`), derives actor from normalized `Principal.user_id`, blocks `'model'`, enforces `validator != actor` for L3+ VOICE, Bilateral Inclusion, Termination, Step 2+ Escalation, Ballot Override, E6 advocacy outreach, GoRules Policy publish | M1 | survey_1, survey_2 |
| F03 | Canonical `companies.id` UUID Cutover | Extends `stw_*` and `vote_*` tables with `company_uuid UUID REFERENCES companies(id)` preserving `(source, external_id)` idempotency; resolves LEI/ISIN via `company_identifiers` | M1 | survey_1, survey_2, survey_3 |
| F04 | Idempotent JSONL → Postgres Migration (`arp db import-stewardship`) | Migrates all 6 stewardship JSONL logs (`programmes`, `tiers`/`bilateral_picks`, `policies`, `notes`, `triggers`, `worklist` selection logs) into Postgres idempotently; retires file-store fallbacks in `engagement_store_factory.py` | M1 | survey_1, survey_3 |
| F05 | Additive Schema Evolution & Governance Constraints | Explicit idempotent `SchemaStep`s in `postgres_schema.py`/`stewardship_schema.py` creating `STEWARDIQ_TABLES` (keeping `len(STEWARDSHIP_TABLES) == 11`), generated columns, `CHECK` constraints, role-cap trigger, and indexes | M1 | survey_1, survey_3 |
| F06 | 6 Built-in Programmes & M:N Case Assignments | Seeds 6 built-in programmes (`climate`, `nature`, `governance`, `ai`, `supply_chain`, `norm_violations`) in `stw_programmes` (row-extensible) with `stw_case_programmes` M:N join | M1 | survey_1, survey_2 |
| F07 | Versioned Objective Library & Expectation Tracking | `stw_objective_library` + extended `stw_objectives` (`programme_id`, `library_code`, `esg_pillar`, `ambition_level`, `house_expectation`, `current_performance`, `milestone_progress_pct`) | M1 | survey_1 |
| F08 | Multi-Source Preset Expectations Schema | `stw_programme_expectations` (linked to `fields.field_id` + `extraction_schema_id`) and append-only `stw_programme_assessments` (`status`: `Met\|Partial\|Gap\|Broken\|No Data`; `source_kind`: `EXTRACTION\|XBRL\|PROVIDER\|MANUAL`) | M1 | survey_1, survey_2 |
| F09 | Sector Material Risks Schema & Transition Barrier Link | `stw_sector_material_risks` linked to live `barrier_facts` preserving R8 polarity (`H`=High feasibility / `L`=Low feasibility) | M1 | survey_1, survey_2 |
| F10 | FIR VOICE Eligibility Gate & Coalition Role Caps | `interaction_class` (`Engagement\|Dialogue`), generated `voice_eligible`, `collaboration_mode`, canonical 5-value `coalition_role`, generated `max_allowed_influence` (`2\|4\|5`), and `BEFORE INSERT OR UPDATE` role-cap trigger | M1 | survey_1, survey_2 |
| F11 | Append-Only 3-Part Evidence Triad & L3+ Validation Gate | `stw_evidence_assessments` + `stw_validation_events` enforcing non-empty `external_confounders` for L3+, `validation_status != 'Not Required'` for L3+, `validator != assessor`, and immutable transition audit | M1 | survey_1, survey_2 |
| F12 | Activities E6 Gate, Watchdog Commitments & Escalation Ladder | Extended `stw_activities` (E6 `advocacy_pressure` `CHECK` requiring `approved_by`), extended `stw_commitments` (Watchdog verdict + verified doc/XBRL), and append-only `stw_escalation_changes` (steps 1–6) | M1 | survey_1 |
| F13 | First-Class Voting & Objective-Vote Links | `stw_objective_vote_links` bridging `stw_objectives` to `vote_items` (SEC EDGAR Form N-PX provenance) | M1 | survey_1 |
| F14 | Selection Reviews, Immutable Lifecycle Events & Client Exceptions Schema | `stw_selection_reviews`, `stw_programme_lifecycle_events` (`CHECK` enforcing `exit_reason_code` on `TERMINATE`, zero hard-delete), `stw_tier_assignments`, `stw_policy_versions`, `stw_notes`, `stw_triggers`, `stw_client_exceptions`, `stw_report_runs` | M1 | survey_1, survey_2 |
| F15 | Deterministic SQL Views (VOICE Layer A & EUR Hot-Spots) | `v_voice_layer_a_external` (52 cols, zero-leakage L3+ masking incl. `influence_rationale`, excludes Dialogues, anti-Cartesian CTEs), `v_voice_layer_a_internal_audit` (53 cols), and `v_portfolio_issuer_risk_hotspots` (EUR rollup) | M1 | survey_1 |
| F16 | `stewardship.py` Router Decomposition & `engagement/` Fold | Splits 52-route `stewardship.py` into 6 domain routers (`cases`, `programmes`, `lifecycle`, `voice`, `policies`, `reporting`); folds `arp/engagement/*` under `arp/stewardship/agents/*` with re-export shims | M1 | survey_1, survey_3 |
| F17 | Unified `ChartSpec` Schema & `vl-convert-python` Renderer | Pydantic `ChartSpec` (`bar\|stacked\|bubble\|heatmap\|pareto\|donut\|trend`) + deterministic Vega-Lite → SVG/PNG renderer (`vl-convert-python`) | M2 | survey_1, survey_2 |
| F18 | `arp portfolio chart` CLI Command | Typer CLI supporting `--type`, `--group-by`, `--metric` (9 metrics incl. 6 programme gaps & `norm_severity`), `--top N`, `--filter`, `--export svg\|png\|json` | M2 | survey_1, survey_2 |
| F19 | Upgraded ARP Chat (`qa_agent.py` + `POST /api/portfolio/ask`) | LLM plans query spec → deterministic EUR compute + `ChartSpec` + reproducible `arp portfolio chart ...` CLI command + explicit `resolvable=False` clarifications | M2 | survey_1, survey_2 |
| F20 | `GET /api/portfolio/monitor` & EUR Risk Rollup API | Backed by `v_portfolio_issuer_risk_hotspots` + 6-programme gaps/norm severity + Exposure Anatomy + Financed Emissions attribution + 2D Hot-Spot Bubbles + 4-mode Heatmaps + WACI glidepath + CSV export | M2 | survey_1, survey_2 |
| F21 | Workspace 2: `PortfolioMonitor.tsx` | Multi-dimensional EUR slice & 5 KPIs, Layer 1 donuts/positions, Layer 2A emissions attribution, Layer 2B 6-programme gap/norm-severity radar, 2D Hot-Spot Bubble Matrix, 4-mode Heatmap, WACI glidepath, ARP Chat + CLI Visual Studio + Pinned Visuals Canvas, 10-col Risk Ledger + CSV export; absorbs `MonitoringAlerts`/`CompanyProfiles`/`AskThePortfolio` | M2 | survey_1, survey_2 |
| F22 | Backend Selection Lifecycle & Multi-Source Preset Expectations API | `/api/stewardship/lifecycle` & `/api/stewardship/programmes` supporting 6-step workflow, GoRules recommendation diff, live capacity & emissions delta, Client Overlay conflict check, Argus on-demand extraction (`No Data`) / ESG Provider / Manual assessment, mandatory Exit Codes, Four-Eyes batch commit | M3 | survey_1, survey_2 |
| F23 | Workspace 3: `SelectionWorkbench.tsx` | 6 lifecycle queues, quantitative EUR/Gap sliders, live Bilateral capacity & emissions-covered meter, 6-step dossier, inline preset expectations & extraction, Client Overlay conflict alerts, SMART objective promotion, mandatory Exit Reason, auto-drafted memo, Four-Eyes badge/validator, single & batch ratification, immutable lifecycle history | M3 | survey_1, survey_2 |
| F24 | Workspace 4: `IssuerWarRoom.tsx` (360° Header, Barriers & Drawers) | Issuer header strip, VOICE eligibility & derived category badges, 6 interactive Programme chips → Programme Expectations & On-Demand Schema Extraction Drawer, 6-step Escalation Ladder, Selection Rationale & Objectives, Sector Material Risks + live `EU/US/China` `H/M/L` Transition Barriers (R8 polarity), compact Timeline → 4-tab Historical Engagement & Voting Record Drawer | M3 | survey_1, survey_2 |
| F25 | Issuer War-Room 5-Tab Action Workbench & Composers | (1) 3-Part Watchdog (Risks, Gaps, Calendar), (2) VOICE Influence & Gate (3-Part Triad, Confounders, Role Cap, L3+ Approve/Revision/Reset), (3) AGM Conflict Shield + Ballot Override, (4) Red-Team CFO/IR Sparring, (5) 90s PM Pocket Brief; plus Analyst Briefing Modal (`.docx`/`.pdf`), E6 Company Outreach Email Composer, and Zero-Form Capture Modal (Voice/Email/Transcript → FIR VOICE) | M3 | survey_1, survey_2 |
| F26 | Workspace 1: `TriageInbox.tsx` & Global Shell Overlays | Unified "Needs You" ratification queue (6 checkpoint types), 4 KPI cards, Walk-vs-Talk meter, live append-only Audit Trail, keyboard shortcuts (`J`/`K`/`A`/`Esc`), Proxy Season Focus Mode toggle, Glass-Box Annotated Evidence Paper Drawer (`arp.grounding.ground_citations()` + XBRL) | M3 | survey_1, survey_2 |
| F27 | Workspace 5: `PolicySimulator.tsx` & Live Policy-to-Selection Sync | Browser GoRules JDM "What-If" sandbox (`@gorules/zen-engine-wasm32-wasi@2.0.2` lockstep with Python `2.0.2`), 5 parameter controls, 4 blast-radius KPIs, Base vs Sim tier chart, affected-issuers delta table, immutable `rc` draft staging, Approver Four-Eyes publish immediately refreshing Selection Workbench drift/proposals | M3 | survey_1, survey_2 |
| F28 | 7-Workspace Navigation Consolidation & Legacy Route Redirects | Consolidates `processes.ts`, `App.tsx`, `nav.ts` (`redirectHash`) into 7 StewardIQ workspaces; retires/redirects `StewardWorkflow`, `EngagementDashboard`, overlapping Risk Monitoring tabs; keeps `HoldingsIntake` in Data Hub and `Proxy Voting` / `RFP Answers` links; ratchets `knip` clean | M3 | survey_1, survey_2, survey_3 |
| F29 | Workspace 6: `ClientOverlay.tsx` & Global Mandate Switcher | `MandateContext` + Global Mandate Switcher syncing all workspaces, `stw_client_exceptions` exceptions-only portal (zero House Truth duplication, R6), House Truth reuse %, Counterfactual Outcome Attribution (Engaged vs Matched Peer Control), 1-Click Regulatory Export Modal (`UKSC`/`SRD II`/`SFDR`) | M4 | survey_1, survey_2 |
| F30 | Workspace 7A: `StewardshipReporting.tsx` Layer A (Zero-Leakage Ledger & CSV/PDF) | Backed by `v_voice_layer_a_external` / `v_voice_layer_a_internal_audit`; 5 zero-LLM VOICE KPIs; External (masked L3+, 52-col CSV, excludes Dialogues, no inline approve for non-approvers) vs Internal Audit (53-col CSV, RBAC-gated) toggle; expandable 4-block Derivation Proofs; CSV/PDF download + audit log | M4 | survey_1, survey_2 |
| F31 | Workspace 7B: `StewardshipReporting.tsx` Layer B & E8 Compliance Style Gate | 4 narrative frameworks (FIR VOICE 5-Part, E7 Case Study, UKSC PDCA, Client Quarterly Narrative), 6 optional history/privacy toggles (`Engagement`, `N-PX`, `Escalation`, `Evidence Triad`, `Peer Benchmark`, `Anonymise`), deterministic E8 Style Check (`arp/stewardship/style.py`) hard-blocking ratification until human clears flagged phrases, inline edit, `.md`/`.pdf`/`.pptx` export, compliance-stamped `stw_report_runs` | M4 | survey_1, survey_2 |
| F32 | Standalone Worker Extraction (`arp worker run`) & Safe Turn Reaping | Extracts 7 in-process schedulers + `plan_worker` from `api/main.py` into `arp worker run` CLI; replaces unconditional startup `reap_stale_turns()`/`reap_stale_desk_turns()` with heartbeat/age + `worker_id` reaping safe under `--workers 2` | M5 | survey_1, survey_2, survey_3 |
| F33 | Enterprise OIDC Auth Provider (`ARP_AUTH_MODE=oidc`) | Adds OIDC JWT verification & role/grant claim mapping behind `Principal` in `backend/arp/api/auth.py` + `oidc.py`, preserving `viewer`/`analyst`/`approver`, grants, `'model'` guard, and CORS check | M5 | survey_1, survey_2, survey_3 |
| F34 | Hot-Path `# shortcut:` Fixes & `legacy_companies` Read Retirement | Fixes `waiting.py:15` (waiting counts cache + mutation invalidation), `argus/documents.py:132` (`(mtime, size)` hash cache), `review/decide.py:178` (hoist Ratings outside bulk-approve loop); completes `legacy_companies` read cutover; audits `overlap.py`; adds frontend query deduplication & ratchets `knip` | M5 | survey_1, survey_2, survey_3 |
| F35 | Opaque-Box Requirement-Driven E2E Test Suite (Tiers 1–4) | Independent E2E test infrastructure (`TEST_INFRA.md`) + Tier 1 (Feature Coverage ≥5/feature), Tier 2 (Boundary/Corner ≥5/feature), Tier 3 (Pairwise Cross-Feature), Tier 4 (Real-World Application Scenarios) covering F01–F34, publishing `TEST_READY.md` | E2E Track | Project Pattern |
| F36 | Final Milestone Phase 1 (Tiers 1–4 100% E2E Pass) & Phase 2 (Tier 5 Adversarial Hardening) | Sequential Tiers 1→2→3→4 E2E verification and remediation until 100% pass, followed by white-box Tier 5 adversarial Challenger → Worker → Reviewer coverage hardening | M6 (Final) | Project Pattern |

---

## Milestones

| # | Name | Scope | Dependencies | Status |
|---|------|-------|--------------|--------|
| M0 | Environment Bootstrap & Baseline Verification | Provision Docker `postgres` (`pgvector/pgvector:pg16`), `backend/.venv` (`uv pip install -e ".[dev]"`), `frontend/node_modules` (`npm ci`), verify `zen-engine==2.0.2` Python/WASM lockstep + `vl-convert-python`, verify baseline `ruff`, `pytest`, `tsc`, `oxlint`, `knip`, `node --test`, document exact runtime env in `ENV_READY.md` (in state folder) | none | DONE (`ENV_READY.md`; Postgres `arp`/`arp_test` + `.venv` Py3.11.18 + `@emnapi@1.11.2` WASM lockstep 20/20 + 4/4 trace parity; 5/5 Gate PASS) |
| M1 | Postgres Cutover, FIR VOICE & Expectations Schema, RBAC & Router Decomposition | Features F02–F16: extend `stw_*` in place on `companies.id` UUID, add `STEWARDIQ_TABLES` (keeping `len(STEWARDSHIP_TABLES) == 11`), explicit idempotent `SchemaStep` constraints/triggers/views (`v_voice_layer_a_external`, `v_voice_layer_a_internal_audit`, `v_portfolio_issuer_risk_hotspots`), `arp db import-stewardship` migrating all 6 JSONL logs, retire file-store fallbacks, Tiered Four-Eyes RBAC (`rbac.py`), split `stewardship.py` into 6 domain routers, fold `engagement/` under `stewardship/agents/`, sync OpenAPI | M0 | IN_PROGRESS (`01266b3d5694c683acc017559791e03c`) |
| M2 | Cross-Portfolio Risk Monitor & Unified `ChartSpec` + CLI Engine | Features F17–F21: `ChartSpec` Pydantic schema + `vl-convert-python` renderer, `arp portfolio chart` CLI, upgraded `qa_agent.py` + `POST /api/portfolio/ask`, `GET /api/portfolio/monitor` backed by `v_portfolio_issuer_risk_hotspots`, `PortfolioMonitor.tsx` + pure-logic tests + hash redirects, sync OpenAPI | M1 | PLANNED |
| M3 | Selection Workbench, 360° Issuer War-Room, Triage Inbox, Policy Simulator & 7-Workspace Consolidation | Features F22–F28: `/api/stewardship/lifecycle` + preset expectations/Argus extraction/Provider/Manual APIs, `SelectionWorkbench.tsx`, `IssuerWarRoom.tsx` (all 5 tabs, 6 programme chips + drawer, barriers, timeline/history drawer, briefing/email/capture modals), `TriageInbox.tsx` (keyboard shortcuts, Evidence Drawer, Proxy Mode), `PolicySimulator.tsx` (ZEN 2.0.2 WASM + live Selection refresh), 7-workspace nav consolidation & redirects, `knip` cleanup, sync OpenAPI | M1, M2 | PLANNED |
| M4 | Client Overlay & Dual-Layer Full-Derivation FIR VOICE Reporting | Features F29–F31: `MandateContext` + Global Mandate Switcher, `ClientOverlay.tsx` (exceptions-only R6, counterfactual attribution, UKSC/SRD II/SFDR export), `StewardshipReporting.tsx` Layer A (52/53-col zero-leakage external/internal views + CSV/PDF + expandable proofs) & Layer B (4 frameworks, 6 toggles, E8 Style Check gate, MD/PDF/PPTX export, compliance-stamped `stw_report_runs`), zero-leakage & E8 test suites, sync OpenAPI | M1, M3 | PLANNED |
| M5 | Platform Hardening Track | Features F32–F34: extract 7 schedulers + `plan_worker` into `arp worker run`, heartbeat/`worker_id` stale turn reaping (`--workers 2` safe), `ARP_AUTH_MODE=oidc`, fix `# shortcut:` hot paths (`waiting.py:15`, `argus/documents.py:132`, `review/decide.py:178`), retire `legacy_companies` reads, audit `overlap.py`, frontend query deduplication + `knip` ratchet | M4 | PLANNED |
| E2E | E2E Testing Track (Parallel) | Feature F35: Independent opaque-box E2E test suite (Tiers 1–4) covering F01–F34 from `ORIGINAL_REQUEST.md` + `PROJECT.md § Feature Inventory`, publishing `TEST_INFRA.md` and `TEST_READY.md` | M0 (for test execution; infra design starts immediately) | DONE (`TEST_INFRA.md`, `TEST_READY.md`, `scripts/run_stewardiq_e2e.sh`; 448 genuine opaque-box tests: 360 backend + 88 frontend; unanimous 5/5 Wave 3 Gate PASS) |
| M6 | Final Milestone: E2E Pass (Tiers 1–4) & Adversarial Hardening (Tier 5) | Feature F36: Phase 1 sequential Tiers 1→2→3→4 E2E verification & fixes to 100% pass; Phase 2 white-box Tier 5 Challenger → Worker → Reviewer adversarial hardening; full whole-project Forensic Audit | M1–M5, `TEST_READY.md` | PLANNED |

---

## Interface Contracts

### Reconciled Canonical Contracts (Resolving All Step 0 Survey Discrepancies)
1. **Table Naming & Pinned Test Contract:**
   - Extend existing `stw_engagements`, `stw_objectives`, `stw_activities`, `stw_commitments` in place.
   - Reuse existing `vote_meetings`, `vote_items`, `vote_decisions` (no duplicate `stewardship_meetings`/`resolutions`/`vote_records`).
   - New tables use `stw_*` prefix and live in a new `STEWARDIQ_TABLES` tuple in `backend/arp/storage/stewardship_models.py` (imported by `postgres_models.py`). **NEVER modify `len(STEWARDSHIP_TABLES) == 11`** (`test_stewardship_tables.py:29`).
2. **Live Schema Column Adaptations (Mandatory for All FKs & Views):**
   - `companies`: PK `id UUID`, name `name`, country `country`; join `company_identifiers` (`valid_to IS NULL`) for `lei` and `isin`.
   - `holdings`: table `holdings`, date column `as_of_date`, `securities.asset_class` lowercase (`'equity'` vs `IN ('corporate_bond', 'government_bond', 'fixed_income')`).
   - `field_observations`: `canonical_value` / `value` JSONB and `created_at` / `period_end`.
   - `documents`: PK `doc_id`.
   - `stw_programme_expectations`: `linked_field_id REFERENCES fields(field_id)`; `extraction_schema_id TEXT` (+ optional `extraction_schema_version INT`) because `data_schemas` has composite PK `(schema_id, version)`.
   - All generated columns (`voice_eligible`, `max_allowed_influence`, `validation_required`), `CHECK` constraints, role-cap trigger (`BEFORE INSERT OR UPDATE` on `stw_evidence_assessments`), and the 3 SQL views MUST be explicit idempotent `SchemaStep`s in `postgres_schema.py` / `stewardship_schema.py`.
3. **Unified Canonical Enums & Single Currency (Resolving Mockup Drift):**
   - **Currency (R5):** Strictly **EUR (`€`)** everywhere (no `$` or `£`).
   - **Coalition Role (Canonical 5-Value Enum across `stw_engagements`, `stw_selection_reviews`, War-Room, Selection Workbench, Reporting):**
     - `'N/A (Individual)'` → cap `≤ L5`
     - `'Lead Engager'` → cap `≤ L5`
     - `'Co-Lead'` → cap `≤ L5`
     - `'Active Participant'` → cap `≤ L4`
     - `'Passive Signatory'` → cap `≤ L2`
     - API input normalizer may accept `'Solo'→'N/A (Individual)'`, `'Lead'→'Lead Engager'`, `'Supporting'→'Active Participant'` and persist canonical values.
   - **`source_kind` in `stw_programme_assessments`:** Canonical uppercase `'EXTRACTION' | 'XBRL' | 'PROVIDER' | 'MANUAL'` (normalized from `db/models.py` `SourceKind` lowercase enum in Python).
   - **Single Programme Assessment Store:** Both War-Room Programme Drawer and Selection Workbench read/write `stw_programme_assessments` keyed by `(company_uuid, expectation_id)`.
   - **Actor Identity:** Normalized `Principal.user_id.strip().lower()`; `'model'` rejected at startup and runtime; Four-Eyes enforces `lower(trim(validator)) != lower(trim(actor))` in API AND DB `CHECK`.
4. **FIR VOICE Layer A Columns & Zero-Leakage Masking Contract:**
   - `v_voice_layer_a_external`: **52 columns** matching `STEWARDSHIP_VOICE_UNIFIED_DATA_MODEL.md §4`, `WHERE c.voice_eligible = TRUE` (excludes Routine Dialogues), CTE-aggregated to prevent Cartesian inflation.
   - Held L3+ masking (`influence_level >= 3 AND validation_status <> 'Approved'`):
     - `reportable_influence_level` = `NULL`
     - `reporting_gate_status` = `'HELD - PENDING VALIDATION'` or `'REVISION REQUESTED'`
     - `derived_voice_category` = `'Pending Assessment'`
     - `voice_derivation_formula` = `'voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)'`
     - `influence_rationale` = `'Held pending four-eyes validation'` (masked to prevent prose leakage!)
   - `v_voice_layer_a_internal_audit`: **53 columns** (adds `proposed_influence_level`, unmasked `influence_rationale`, includes Routine Dialogues); restricted to `analyst`/`approver` roles, never exposed in external CSV/JSON.
   - External UI mode MUST NOT render inline approval buttons for non-approvers or external audience exports.
5. **Tiered Four-Eyes RBAC Matrix (`backend/arp/stewardship/rbac.py` over `auth.py`):**
   - `viewer`: read-only endpoints, Portfolio Monitor, External Layer A (masked).
   - `analyst`: `Letter`/`Routine` continuations, `informational` outreach, L1–L2 VOICE assessments, Step 1 logging, saving draft policies, Internal Audit Layer A read.
   - `approver` + Four-Eyes (`validator != actor`): FIR VOICE `L3+` approval, Bilateral Inclusion, any Programme Termination (mandatory `exit_reason_code`), Step 2+ Escalation, Ballot Override, E6 `advocacy_pressure` outreach (`draft` → `approved`/`sent`), GoRules Policy activation/publication.
6. **Backend ↔ Frontend API & OpenAPI Contract:**
   - All 52 existing `/api/stewardship/*` paths preserved across the 6 decomposed routers (`stewardship_cases`, `stewardship_programmes`, `stewardship_lifecycle`, `stewardship_voice`, `stewardship_policies`, `stewardship_reporting`) plus new StewardIQ endpoints:
     - `GET /api/stewardship/studio/summary`, `GET /api/stewardship/mandates`, `GET /api/stewardship/triage`, `POST /api/stewardship/triage/{id}/ratify`, `GET /api/stewardship/audit-log`
     - `POST /api/stewardship/capture/extract`, `POST /api/stewardship/capture/commit`
     - `GET/POST /api/stewardship/lifecycle/*` (candidates, dossier, capacity, stage, ratify, batch-ratify, exit-reason validation)
     - `GET/POST/DELETE /api/stewardship/issuers/{company_uuid}/*` (warroom, history, programmes/expectations/discover/extract, sector-barriers, ballots/override, sparring, outreach-email/ratify, briefing/export)
     - `POST /api/stewardship/voice/assessments`, `POST /api/stewardship/voice/{assessment_id}/validate`
     - `POST /api/stewardship/policies/simulate`, `POST /api/stewardship/policies/stage-draft`, `POST /api/stewardship/policies/{policy_id}/activate` (refreshes Selection Workbench drift)
     - `GET /api/stewardship/clients/{client_id}/portal`, `POST /api/stewardship/clients/{client_id}/export-packet`
     - `GET /api/stewardship/reporting/layer-a` (+ `.csv`/`.pdf`), `GET/POST /api/stewardship/reporting/layer-b` (+ `/style-check`, `/ratify`, `/export`)
     - `GET /api/portfolio/monitor`, `POST /api/portfolio/ask` (upgraded `QAAnswer` with `chart_spec` + `cli_command`), `POST /api/portfolio/cli-chart`, `GET /api/portfolio/ledger.csv`
   - Whenever backend routes/schemas change, MUST run:
     `(cd backend && python scripts/export_openapi.py) && (cd frontend && npm run gen:api)`
7. **GoRules `zen-engine==2.0.2` Lockstep Parity:**
   - Backend `backend/pyproject.toml`: `zen-engine==2.0.2`
   - Frontend `frontend/package.json`: `@gorules/zen-engine-wasm32-wasi: "2.0.2"`
   - Browser `PolicySimulator.tsx` (via `frontend/src/lib/zenEngine.ts` + `zenWorker.ts`) MUST evaluate identical JDM graphs with identical results to Python `zen-engine==2.0.2`.

---

## Code Layout

### Backend (`backend/arp/`)
- `backend/arp/db/models.py` — Canonical `companies` (UUID), `company_identifiers`, `fields`, `documents`, `runs`, `field_observations`, `barrier_facts`
- `backend/arp/storage/postgres_models.py` — Existing `STEWARDSHIP_TABLES` (length 11 preserved), `WATCH_TABLES`, `vote_*`, `holdings`, `securities`, imports `STEWARDIQ_TABLES`
- `backend/arp/storage/stewardship_models.py` — New M1 `STEWARDIQ_TABLES` SQLAlchemy models
- `backend/arp/storage/postgres_schema.py` & `stewardship_schema.py` — Additive migrator + explicit idempotent `SchemaStep`s (constraints, generated columns, role-cap trigger, 3 SQL views)
- `backend/arp/stewardship/` — `rbac.py`, `stores/*` (Postgres repositories), `import_jsonl.py`, `expectations.py`, `lifecycle.py`, `client_overlay.py`, `voice_reporting.py`, `style.py`, `agents/*` (folded from `arp/engagement/*`)
- `backend/arp/api/routers/` — `stewardship_{cases,programmes,lifecycle,voice,policies,reporting}.py`, `portfolio.py`, `waiting.py`, `stewardship.py` (thin compatibility aggregator/shim if needed)
- `backend/arp/schemas/chart_spec.py` & `backend/arp/portfolio/{chart_engine,monitor,qa_agent}.py` — M2 `ChartSpec`, `vl-convert-python` renderer, Monitor service, upgraded `qa_agent`
- `backend/arp/cli/{db,portfolio,worker}.py` — `arp db import-stewardship`, `arp portfolio chart`, `arp worker run`
- `backend/arp/api/{main,auth,oidc}.py` & `backend/arp/worker.py` — M5 multi-worker separation & OIDC

### Frontend (`frontend/src/`)
- `frontend/src/lib/` — Pure-logic testable modules (`portfolioMonitor.ts`, `selectionWorkbench.ts`, `issuerWarRoom.ts`, `triageInbox.ts`, `policySimulator.ts`, `clientOverlay.ts`, `stewardshipReporting.ts`, `processes.ts`, `nav.ts`, `zenEngine.ts`)
- `frontend/src/api/` — `openapi.json`, `schema.gen.ts`, `contract.ts`, `portfolioMonitor.ts`, `stewardship.ts`, `client.ts`
- `frontend/src/context/` — `MandateContext.tsx` (global House/Client overlay state), `PortfolioPaneContext.tsx`
- `frontend/src/components/` — `ChartSpecRenderer.tsx`, global drawers/modals (`EvidenceDrawer.tsx`, `ZeroFormCaptureModal.tsx`, `ProgrammeExpectationsDrawer.tsx`, `HistoricalRecordDrawer.tsx`, `AnalystBriefingModal.tsx`, `OutreachEmailModal.tsx`, `RegulatoryExportModal.tsx`)
- `frontend/src/pages/steward/` — 7 consolidated workspaces: `TriageInbox.tsx`, `PortfolioMonitor.tsx`, `SelectionWorkbench.tsx`, `IssuerWarRoom.tsx` (+ `war-room/*`), `PolicySimulator.tsx`, `ClientOverlay.tsx`, `StewardshipReporting.tsx`
- `frontend/tests/` — Native Node test files (`node --test --experimental-strip-types tests/*.test.ts`)

### Verification Commands (Mandatory Per Milestone)
- **Backend** (from `backend/` with `.venv` active and `ARP_TEST_POSTGRES_DSN` set):
  - `ruff check .` (`C901 <= 15` strictly enforced on new files)
  - `vulture`
  - `python scripts/export_openapi.py --check`
  - `pytest -q -m "not e2e and not slow"` (plus targeted milestone suites)
- **Frontend** (from `frontend/`):
  - `npm run lint` (`oxlint`)
  - `npm run dead-code:check` (`knip --max-issues 200 --reporter compact`, ratcheting down in M3/M5)
  - `npm run gen:api && git diff --exit-code -- src/api/schema.gen.ts`
  - `npm run build` (`tsc -b && vite build`)
  - `npm test` (`node --test --experimental-strip-types tests/*.test.ts`)
