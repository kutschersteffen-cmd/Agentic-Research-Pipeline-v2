# StewardIQ Consolidated Master Plan

> Merges the proven foundations of `Agentic-Research-Pipeline-v2` (GoRules ZEN `2.0.2` Python/WASM parity, Postgres + pgvector, Argus schema extraction, Transition Intel `H/M/L` barriers, SEC EDGAR Form N-PX loader, commitment-loop watchdog, `arp/portfolio` EUR analytics, `vl-convert-python`, `auth.py` RBAC) with the **ARP Stewardship Studio** architecture and [`STEWARDSHIP_VOICE_UNIFIED_DATA_MODEL.md`](STEWARDSHIP_VOICE_UNIFIED_DATA_MODEL.md).

---

## 1. Non-Negotiable Architecture Rules (Enforced Across Every Milestone)

| # | Architecture Rule | Enforcement Mechanism |
|---|---|---|
| **R1** | **Agents propose · People ratify** | Every external action, L3+ VOICE claim, Bilateral Inclusion, Termination, Step 2+ Escalation, Ballot Override, and GoRules Policy publish requires explicit human ratification (`decided_by` from authenticated `Principal`, never client-supplied; `'model'` reserved in `backend/arp/api/auth.py`). |
| **R2** | **LLM plans · Deterministic code computes** | All EUR exposures, WACI, financed emissions, expectation gaps, GoRules recommendations, VOICE categories, and CLI/Chat charts are computed deterministically in SQL/Python/ZEN `2.0.2`. Citations are programmatically grounded (`doc_id`, `page`, verbatim quote / XBRL tag). |
| **R3** | **Postgres is the single system of record** | Zero new `.jsonl` or local-disk stores. All 5 remaining JSONL stewardship logs (`programmes`, `tiers`, `policies`, `notes`, `triggers`) migrate into Postgres via idempotent import steps. |
| **R4** | **One canonical company identity (`companies.id` UUID)** | Every stewardship, voting, portfolio, and expectation-assessment table references canonical `companies.id` (UUID from `backend/arp/db/models.py`) with `(source, external_id)` idempotency preserved. |
| **R5** | **EUR single reporting currency** | All cross-portfolio rollups, hot-spot thresholds, and `ChartSpec` metrics compute in EUR per [`PORTFOLIO_RISK_EXPOSURE_PLAN.md`](PORTFOLIO_RISK_EXPOSURE_PLAN.md). |
| **R6** | **House Truth + Client Overlay (Zero Duplication)** | Core stewardship data is captured once as House Truth; client-specific divergences live solely in `stw_client_exceptions` + holdings-derived mandate attribution. |
| **R7** | **Zero-Leakage FIR VOICE & Zero Survivorship Bias** | Held `L3+` scores are masked as `NULL` in external views, CSVs, and derivation formulas; Routine Dialogues (`voice_eligible = FALSE`) are excluded from VOICE KPIs; Terminated programmes require a structured Exit Code and are archived, never hard-deleted. |
| **R8** | **Transition Barrier Polarity** | Preserves [`TRANSITION_BARRIER_ASSESSMENT.md`](TRANSITION_BARRIER_ASSESSMENT.md): `H` = High feasibility (low barrier), `M` = Moderate, `L` = Low feasibility (high structural barrier) across `Technology`, `Regulation`, `Demand & Economics` × `EU / US / China`. |

---

## 2. Consolidated Architectural Decisions

1. **Frontend Consolidation (7 StewardIQ Workspaces):** Consolidate StewardIQ into the 7 Stewardship Studio workspaces (`Triage Inbox`, `Portfolio Monitor`, `Selection Workbench`, `Issuer War-Room`, `Policy Simulator`, `Client Overlay`, `Reporting`); retire/redirect the 10-stage `StewardWorkflow` tabs, `EngagementDashboard`, and overlapping `Risk Monitoring` sub-tabs (`HoldingsIntake` stays in `Data Hub`; `Proxy Voting` runs & `RFP Answers` remain linked via `frontend/src/lib/processes.ts` + `redirectHash`).
2. **Full Postgres Cutover on Canonical `companies.id` UUID:** Extend existing `stw_*` tables in place, add FIR VOICE / Preset Expectations / Selection Lifecycle / Client Overlay tables, and migrate all 5 JSONL stewardship stores (`programmes`, `tiers`, `policies`, `notes`, `triggers`) into Postgres via an idempotent import step.
3. **Multi-Source Preset Programme Expectations:** All 6 programmes (`Climate`, `Nature`, `Governance`, `AI`, `Supply Chain`, `Norm Violations`) map preset expectations to Argus `field_id`/schemas with on-demand filing search & extraction on `No Data`, while preserving explicit options to select/populate from internal ESG Provider Feeds (`SourceKind.PROVIDER`) and Manual Analyst Assessment (`SourceKind.MANUAL`), plus live `barrier_facts` (`EU/US/China` `H/M/L`) from Transition Intel.
4. **Portfolio Risk Monitor & Unified `ChartSpec` Engine:** Single EUR deterministic engine (`arp/portfolio` + `v_portfolio_issuer_risk_hotspots`) emitting a shared `ChartSpec` JSON from both ARP Chat (`qa_agent.py`) and a new `arp portfolio chart` CLI command (`vl-convert-python` SVG/PNG in CLI; interactive SVG + Canvas Pinning in React).
5. **Tiered Four-Eyes RBAC:** Maps onto existing `auth.py` (`viewer` / `analyst` / `approver`): Analysts ratify `Letter` / `Routine` continuations & informational outreach directly; Approver Four-Eyes (`validator != actor`) is mandatory for FIR VOICE `L3+` claims, Bilateral Inclusions, all Terminations (mandatory structured Exit Code), Step 2+ Escalations, Ballot Overrides, E6 advocacy outreach, and GoRules Policy publications (which immediately refresh Selection Workbench proposals).
6. **Phased Vertical Rollout (`M1`–`M4` + `M5` Platform Hardening):**
   - **M1:** Postgres Cutover + FIR VOICE & Programme Expectations Schema + `stewardship.py` Router Decomposition & `engagement/` Consolidation
   - **M2:** Cross-Portfolio Risk Monitor + Unified `ChartSpec` Engine + `arp portfolio chart` CLI (`vl-convert-python`)
   - **M3:** Selection Workbench + 360° Issuer War-Room + Triage Inbox + Policy Simulator (with live GoRules ↔ Selection Workbench sync)
   - **M4:** Client Overlay + Dual-Layer Full-Derivation FIR VOICE Reporting (50/51-col CSV + Layer B 5-part Brief with E8 Style Gate)
   - **M5 (Platform Hardening Track):** Extract 7 in-process schedulers + `plan_worker` into `arp worker`, fix hot-path `# shortcut:` scans, and add `ARP_AUTH_MODE=oidc`.

---

## 3. Milestone Execution Specifications

### Milestone 1 — Postgres Cutover, FIR VOICE & Expectations Schema, and Router Decomposition
- Extend `stw_engagements` and `stw_objectives` in `backend/arp/storage/postgres_models.py` + `postgres_schema.py` with `company_uuid`, `interaction_class`, generated `voice_eligible`, coalition role cap (`max_allowed_influence`), `coverage_tier`, `library_code`, `ambition_level`, `house_expectation`, `current_performance`, `milestone_progress_pct`.
- Add normalized Postgres tables: `stw_programmes` (6 built-ins: `climate`, `nature`, `governance`, `ai`, `supply_chain`, `norm_violations`), `stw_programme_expectations`, `stw_programme_assessments` (`source_kind`: `EXTRACTION | XBRL | PROVIDER | MANUAL`), `stw_sector_material_risks`, `stw_evidence_assessments` (3-part Triad + mandatory `external_confounders` + role-cap `CHECK`), `stw_validation_events`, `stw_objective_vote_links`, `stw_selection_reviews`, `stw_programme_lifecycle_events` (`exit_reason_code` `CHECK` on `TERMINATE`), `stw_tier_assignments`, `stw_policy_versions`, `stw_notes`, `stw_triggers`, `stw_client_exceptions`.
- Create deterministic SQL views: `v_voice_layer_a_external` (50 cols, zero-leakage L3+ masking + masked derivation formula), `v_voice_layer_a_internal_audit` (51 cols), `v_portfolio_issuer_risk_hotspots` (EUR).
- Implement idempotent `arp db import-stewardship` migration from existing JSONL logs (`programmes`, `tiers`, `policies`, `notes`, `triggers`) to Postgres and retire file-store fallbacks.
- Split `backend/arp/api/routers/stewardship.py` (52 routes) into domain routers (`stewardship_cases.py`, `stewardship_programmes.py`, `stewardship_lifecycle.py`, `stewardship_voice.py`, `stewardship_policies.py`, `stewardship_reporting.py`), fold `backend/arp/engagement/` under `backend/arp/stewardship/agents/` with compatibility re-exports, and enforce Tiered Four-Eyes RBAC.
- **Verification Gate:** `pytest` covering schema steps, DB constraints (`role_cap`, `exit_reason_code`, `L3+` external masking), JSONL import idempotency, and RBAC four-eyes enforcement.

### Milestone 2 — Cross-Portfolio Risk Monitor & Unified `ChartSpec` + CLI Engine
- Add `ChartSpec` Pydantic schema (`bar | stacked | bubble | heatmap | pareto | donut | trend`) + deterministic renderer (`vl-convert-python` Vega-Lite → SVG/PNG).
- Add `arp portfolio chart` CLI command in `backend/arp/cli/portfolio.py` supporting `--metric exposure_eur | financed_emissions | waci | norm_severity | gap_climate | gap_nature | gap_ai | gap_supply_chain | gap_governance`, `--top N`, `--filter`, `--export svg|png|json`.
- Upgrade `backend/arp/portfolio/qa_agent.py` + `POST /api/portfolio/ask` to return deterministic EUR answers + `ChartSpec` + reproducible CLI command.
- Add `GET /api/portfolio/monitor` backed by `v_portfolio_issuer_risk_hotspots` (Exposure Anatomy, Financed Emissions attribution by sector & top emitters, 6-programme expectation gaps / norm severity `1–5`, 2D hot-spot bubble data, 4-mode heatmaps, WACI glidepath).
- Build `frontend/src/pages/steward/PortfolioMonitor.tsx` (absorbing `MonitoringAlerts`, `CompanyProfiles`, `AskThePortfolio`; keeping `HoldingsIntake` in `Data Hub`; adding hash redirects).
- **Verification Gate:** SQL vs. Python EUR parity tests, CLI SVG generation tests, `qa_agent` deterministic tests, frontend tests.

### Milestone 3 — Selection Workbench, 360° Issuer War-Room, Triage Inbox & Policy Simulator
- Implement `SelectionWorkbench.tsx` + `/api/stewardship/lifecycle` (6-step Inclusion/Continuation/Termination workflow, live capacity & emissions deltas, multi-source Argus/ESG/Manual expectation assessment, Client Overlay conflict alerts, mandatory Exit Codes, Four-Eyes batch commit).
- Implement `IssuerWarRoom.tsx` (multi-programme chips + Preset Expectations drawer with Argus extraction / ESG feed / Manual source selector, Selection Rationale & Objectives, Sector Material Risks + live Transition Intel `EU/US/China` `H/M/L` barriers, clickable compact timeline → full Historical Record drawer, 5-tab workbench including 3-Part Watchdog + VOICE Influence & Gate + AGM Conflict Shield + Red-Team Sparring + PM 90s Brief, Analyst Briefing & Company Email composers, Zero-Form Capture).
- Implement `TriageInbox.tsx` (unified Needs You queue + keyboard shortcuts + citation drawer) and `PolicySimulator.tsx` (GoRules ZEN `2.0.2` WASM preview + Approver publish refreshing Selection Workbench proposals).
- Update `frontend/src/lib/processes.ts`, `frontend/src/App.tsx`, and `redirectHash` to consolidate StewardIQ to the 7 workspaces and retire/redirect legacy routes.
- **Verification Gate:** End-to-end backend + frontend tests covering Argus extraction → Selection Inclusion → War-Room sync → Termination archiving; Policy publish → Selection drift recomputation; `knip` dead-code check clean.

### Milestone 4 — Client Overlay & Dual-Layer Full-Derivation FIR VOICE Reporting
- Implement `ClientOverlay.tsx` + global Mandate Switcher (`stw_client_exceptions` + holdings-derived attribution + counterfactual impact + Client Mandate Packet).
- Implement `StewardshipReporting.tsx` + `/api/stewardship/reporting`:
  - **Layer A:** Backed by `v_voice_layer_a_external` (50 cols) / `v_voice_layer_a_internal_audit` (51 cols), inline underlying derivation columns, expandable row-level 4-block Derivation Proofs, External vs. Internal masking toggle, downloadable CSV/PDF.
  - **Layer B:** FIR VOICE 5-part narrative brief with optional Engagement, Verified SEC N-PX Voting, Escalation, Evidence Triad, Peer Benchmark, and Anonymise toggles, deterministic E8 Style Check gate, and Markdown/PDF/PPTX export.
- **Verification Gate:** Zero-leakage test suite (no unapproved L3+ numbers or Routine Dialogues in external Layer A CSV/JSON/formulas) + E8 style-gate tests.

### Milestone 5 — Platform Hardening Track
- Extract the 7 in-process schedulers + `plan_worker` from `backend/arp/api/main.py` into `arp worker run` and switch `reap_stale_turns()` to heartbeat/age + `worker_id`.
- Add `ARP_AUTH_MODE=oidc` behind `Principal` in `backend/arp/api/auth.py`.
- Resolve high-frequency `# shortcut:` hotspots (`waiting.py` caching, `argus/documents.py` mtime+size hash cache, `review/decide.py` bulk-approve Ratings hoisting) and complete `legacy_companies` retirement.
- **Verification Gate:** Multi-worker (`--workers 2`) concurrency tests, OIDC auth tests, latency benchmarks.
