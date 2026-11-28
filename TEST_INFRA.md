# StewardIQ Consolidated Master Plan — E2E Test Infrastructure (`TEST_INFRA.md`)

- **Track:** E2E Testing Track (`e2e_orch` — Feature F35)
- **Methodology:** Strictly Requirement-Driven, Opaque-Box Testing
- **Authoritative Sources:**
  - `.agents/teamwork/ORIGINAL_REQUEST.md`
  - `PROJECT.md` (`## Architecture`, `## Feature Inventory` F02–F34, `## Interface Contracts` §1–§7)
  - `docs/STEWARDIQ_CONSOLIDATED_PLAN.md`
  - `docs/STEWARDSHIP_VOICE_UNIFIED_DATA_MODEL.md`
  - `docs/PORTFOLIO_RISK_EXPOSURE_PLAN.md` & `docs/TRANSITION_BARRIER_ASSESSMENT.md`
- **Status:** Infrastructure & Suite Specification Locked (Parallel with Implementation Track M0–M5)

---

## 1. Architecture & Isolation Contract

### 1.1 Strict File Ownership (Zero Collisions with Implementation Track)
All E2E infrastructure and tests live exclusively in dedicated paths:
- **Backend E2E Suite:** `backend/tests/e2e_stewardiq/`
  - `conftest.py` — Local marker registration (`e2e`, `tier1`, `tier2`, `tier3`, `tier4`) via `pytest_configure`, automatic `@pytest.mark.e2e` attachment via `pytest_collection_modifyitems`, local override neutralizing parent `conftest.py`'s autouse `_signed_in_approver` so real RBAC/Four-Eyes auth is exercised, multi-role `TestClient(app)` factory (`viewer`, `analyst`, `analyst_2`, `approver_1`, `approver_2`), Postgres DB helper over inherited `pg` fixture, and Typer `CliRunner` helper.
  - `_helpers.py` — Shared opaque-box SQL/API/CLI/EUR/VOICE/R8/ZEN helpers (`C901 <= 15` compliant).
  - `test_t1_m1_schema_rbac_voice.py` — Tier 1 happy-path tests for F02–F16 (≥5/feature = ≥75 tests).
  - `test_t2_m1_boundaries.py` — Tier 2 boundary/corner tests for F02–F16 (≥5/feature = ≥75 tests).
  - `test_t1_m2_portfolio.py` — Tier 1 happy-path tests for F17–F21 (≥5/feature = ≥25 tests).
  - `test_t2_m2_boundaries.py` — Tier 2 boundary/corner tests for F17–F21 (≥5/feature = ≥25 tests).
  - `test_t1_m3_workspaces.py` — Tier 1 happy-path tests for F22–F28 (≥5/feature = ≥35 tests).
  - `test_t2_m3_boundaries.py` — Tier 2 boundary/corner tests for F22–F28 (≥5/feature = ≥35 tests).
  - `test_t1_m4_m5.py` — Tier 1 happy-path tests for F29–F34 (≥5/feature = ≥30 tests).
  - `test_t2_m4_m5_boundaries.py` — Tier 2 boundary/corner tests for F29–F34 (≥5/feature = ≥30 tests).
  - `test_t3_cross_feature.py` — Tier 3 cross-feature pairwise tests across M1×M2×M3×M4×M5 (≥24 tests).
  - `test_t4_real_world_scenarios.py` — Tier 4 realistic end-to-end institutional asset-manager workflows (6 comprehensive workflows).
- **Frontend Opaque-Box Pure-Logic & Contract E2E Suite:** `frontend/tests/e2e_stewardiq/`
  - `helpers.ts` — Shared `openapi.json` loader, dynamic `requireLibModule()` runtime prober (avoids top-level module-not-found crashes while genuinely failing assertions until M2–M5 modules exist), Node-native `@gorules/zen-engine-wasm32-wasi@2.0.2` loader (bypassing Vite `?url` in `zenEngine.ts`), EUR/R8/VOICE contract validators.
  - `t1_feature_coverage.test.ts` — Tier 1 frontend feature coverage (F21, F23–F31, F34).
  - `t2_boundary_cases.test.ts` — Tier 2 frontend boundary/corner invariants (R5 EUR-only, R6 zero duplication, R7 zero-leakage UI/CSV masking & non-approver external UI rule, R8 `H/M/L` barrier polarity, E8 blocklist gate, `zen-engine` `2.0.2` WASM lockstep parity, legacy route redirect safety).
  - `t3_cross_feature.test.ts` — Tier 3 cross-workspace frontend contract combinations.
  - `t4_real_world_scenarios.test.ts` — Tier 4 multi-workspace institutional frontend workflows.
- **Dedicated E2E Runner Script:** `scripts/run_stewardiq_e2e.sh`
  - Supports `--tier 1|2|3|4|all` (and optional `--backend-only` / `--frontend-only` / `--collect-only`).
  - Exits `0` if and only if all selected backend and frontend E2E tests pass.

### 1.2 Baseline Isolation & Linting Compliance
- `backend/pyproject.toml` is **NEVER modified**. Because `backend/tests/e2e_stewardiq/conftest.py` registers `e2e`, `tier1`–`tier4` locally and attaches `@pytest.mark.e2e` to all items in `e2e_stewardiq/`, the existing CI command `pytest -q -m "not e2e and not slow"` remains 100% untouched.
- `frontend/package.json` is **NEVER modified**. Its baseline `"test": "node --test --experimental-strip-types tests/*.test.ts"` matches only top-level files and remains 100% untouched.
- **Knip Note:** `frontend/knip.json` globs `"project": ["src/**/*.{ts,tsx}", "tests/**/*.ts"]` while `"entry"` lists only `"tests/*.test.ts"`. Our 5 files in `frontend/tests/e2e_stewardiq/` add +5 to `knip` (well within `--max-issues 200`); M3/M5 knip ratchets may add `"tests/e2e_stewardiq/*.test.ts"` to `knip.json`'s `entry` array.
- **Ruff & Oxlint:** All backend test files pass `ruff check backend/tests/e2e_stewardiq/` (`C901 <= 15`, `line-length <= 130`, `I`, `UP`, `B`, `SIM`). All frontend test files use Node v22 erasable TS syntax (`import type`, explicit `.ts` extensions, no `enum`/`namespace`) and pass `oxlint`.

---

## 2. Reconciled Canonical Contracts Enforced by All E2E Assertions

Where prose or mockup prototypes drifted, E2E assertions enforce the reconciled contracts locked in `PROJECT.md § Interface Contracts`:
1. **R1 — Agents propose · People ratify:** Tiered Four-Eyes RBAC (`viewer` / `analyst` / `approver`). Actor/validator identity derived strictly from normalized `Principal.user_id.strip().lower()`, never request body. Reserved user ID `'model'` rejected at startup and runtime (including `ARP_AUTH_MODE=oidc`).
2. **R2 — LLM plans · Deterministic code computes:** All EUR rollups, WACI, financed emissions, expectation gaps, GoRules scores (`zen-engine==2.0.2` Python ↔ WASM lockstep), VOICE categories, and `ChartSpec` visuals (`vl-convert-python`) computed deterministically.
3. **R3 — Postgres Single System of Record:** Zero new `.jsonl` stores; idempotent `arp db import-stewardship` migrates all 6 legacy JSONL logs (`programmes`, `tiers`/`bilateral_picks`, `policies`, `notes`, `triggers`, `worklist` selection logs); file-store fallbacks retired.
4. **R4 — Canonical `companies.id` UUID:** All `stw_*` and `vote_*` tables reference `companies.id` (`company_uuid`), preserving `(source, external_id)` idempotency; `len(STEWARDSHIP_TABLES) == 11` preserved while new `stw_*` tables live in `STEWARDIQ_TABLES`; `legacy_companies` reads retired in M5.
5. **R5 — EUR Single Reporting Currency:** Strictly EUR (`€`) everywhere (hot-spot default `>= EUR 105M`, `ChartSpec`, Monitor, Selection, Client Overlay, Reporting) — zero `$` or `£` drift.
6. **R6 — House Truth + Client Overlay (Zero Duplication):** Core stewardship cases stored once; client divergences exclusively in `stw_client_exceptions` + holdings-derived attribution (`holdings.as_of_date`).
7. **R7 — Zero-Leakage FIR VOICE & Zero Survivorship Bias:**
   - `v_voice_layer_a_external`: exact **52 columns**, `WHERE voice_eligible = TRUE` (Routine Dialogues excluded), anti-Cartesian CTEs, and held `L3+` (`influence_level >= 3 AND validation_status <> 'Approved'`) masked across `reportable_influence_level = NULL`, `reporting_gate_status` (`HELD - PENDING VALIDATION` / `REVISION REQUESTED`), `derived_voice_category = 'Pending Assessment'`, `voice_derivation_formula = 'voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)'`, AND `influence_rationale = 'Held pending four-eyes validation'`.
   - `v_voice_layer_a_internal_audit`: exact **53 columns** (adds `proposed_influence_level`, unmasked `influence_rationale`, includes Dialogues), restricted to `analyst`/`approver` (`viewer` → `403`).
   - Canonical 5-value `coalition_role`: `'N/A (Individual)'` (≤L5), `'Lead Engager'` (≤L5), `'Co-Lead'` (≤L5), `'Active Participant'` (≤L4), `'Passive Signatory'` (≤L2) enforced by generated `max_allowed_influence` + `BEFORE INSERT OR UPDATE` trigger.
   - Mandatory 5-value `exit_reason_code` on `TERMINATE` (`objectives_met | below_threshold_divested | unresponsive_exhausted | exclusion_referral | consolidated`), archived in append-only `stw_programme_lifecycle_events` (never hard-deleted).
   - E6 `advocacy_pressure` `CHECK` requiring `approved_by IS NOT NULL` to leave `draft`; E8 deterministic style blocklist (`arp/stewardship/style.py`) hard-blocking Layer B ratification until cleared.
8. **R8 — Transition Barrier Polarity:** `H` = High feasibility (low structural barrier), `M` = Moderate, `L` = Low feasibility (high structural barrier) across `Technology`, `Regulation`, `Demand & Economics` × `EU`, `US`, `China`. Never inverted.

### 2.1 Unified Canonical E2E API Request Contract (Single Schema Across All Tiers)
All backend E2E suites (T1–T4) enforce one consistent public HTTP contract:
- **Selection Lifecycle:** `PUT /api/stewardship/lifecycle/{company_uuid}/stage` (`"actions": [...]`), `POST /api/stewardship/lifecycle/{company_uuid}/ratify` (`"actions": [...]` or `{}` when committing staged review), `POST /api/stewardship/lifecycle/batch-ratify` (`{"company_uuids": [...]}`).
- **Programme Expectation Assessments:** `POST /api/stewardship/issuers/{company_uuid}/programmes/{programme_id}/assessments` (`"expectation_id"` in request body, canonical uppercase `source_kind`).
- **FIR VOICE:** `POST /api/stewardship/voice/assessments` (`"case_id"`, `"objective_id"`, `"assessment_date"`, 3-Part Triad, `"external_confounders"`, `"influence_level"`, `"influence_rationale"`, `"supporting_artifact_ref"`); `POST /api/stewardship/voice/{assessment_id}/validate` (`"decision"`, `"validator_comment"`).
- **Zero-Form Capture Commit:** `POST /api/stewardship/capture/commit` (`"case_id"`, `"interaction_class"`, `"e6_interaction_type"`, `"channel"`, `"company_counterparty_level"`, `"company_receptiveness"`, `"commitment_text"`, `"external_confounders"`).
- **Ballot Override:** `POST /api/stewardship/issuers/{company_uuid}/ballots/{item_id}/override` (`"vote"`, `"vote_rationale"`).
- **Policy Simulate:** `POST /api/stewardship/policies/simulate` (`"bilateral_aum_threshold_eur"`, `"stalled_sla_days"`, `"walk_talk_gap_trigger"`, `"auto_flag_chair_vote_step_3"`, `"hard_capex_alignment_gate"`).
- **Authenticated Principal:** `GET /api/me` returning normalized `Principal` (`user_id`, `role`, `roles`).

---

## 3. Runner Commands

```bash
# Run full E2E suite (all 4 tiers, backend + frontend)
./scripts/run_stewardiq_e2e.sh --tier all

# Run individual tiers sequentially (for M6 Final Milestone Phase 1)
./scripts/run_stewardiq_e2e.sh --tier 1
./scripts/run_stewardiq_e2e.sh --tier 2
./scripts/run_stewardiq_e2e.sh --tier 3
./scripts/run_stewardiq_e2e.sh --tier 4

# Syntax / collection / lint check (safe before M1-M5 are implemented)
./scripts/run_stewardiq_e2e.sh --collect-only
```

Direct underlying invocations:
- **Backend collection:** `(cd backend && .venv/bin/pytest --collect-only -q tests/e2e_stewardiq)`
- **Backend tier run:** `(cd backend && .venv/bin/pytest -q tests/e2e_stewardiq -m tier1)` (`tier2`, `tier3`, `tier4`)
- **Backend lint:** `(cd backend && .venv/bin/ruff check tests/e2e_stewardiq)`
- **Frontend tier run:** `(cd frontend && node --test --experimental-strip-types tests/e2e_stewardiq/t1_feature_coverage.test.ts)` (or `tests/e2e_stewardiq/*.test.ts`)
- **Frontend lint:** `(cd frontend && npm run lint)`

---

## 4. Systematic Feature-to-Tier Traceability Matrix (F02–F34)

Every feature F02–F34 has **≥5 Tier 1 (happy-path)** and **≥5 Tier 2 (boundary/corner)** tests, plus **Tier 3 pairwise** and **Tier 4 end-to-end** coverage.

| Feature | Milestone | Tier 1 (≥5 Happy-Path) | Tier 2 (≥5 Boundary/Corner) | Target File(s) | Key Rules |
|---|---|---|---|---|---|
| **F02** Tiered Four-Eyes RBAC & `'model'` Guard | M1 | `T1-F02-01..05` (viewer read, analyst L1-L2/Step1/draft, analyst internal audit, distinct approver L3+/Bilateral/Terminate/Step2+/E6/Policy, Principal normalization) | `T2-F02-01..05` (viewer write/internal 403, analyst approver-gated 403, same-person Four-Eyes case/space trick, `'model'`/`'MODEL'`/`' Model '` reject, body spoofing ignored) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R1 |
| **F03** Canonical `companies.id` UUID Cutover | M1 | `T1-F03-01..05` (`stw_engagements` UUID FK, `vote_*` UUID + `(source,external_id)`, `company_identifiers` active LEI/ISIN, cross-domain join, API UUID resolution) | `T2-F03-01..05` (unknown UUID FK error, duplicate `(source,external_id)` idempotency, expired `valid_to` ignored, malformed UUID 422, multi-identifier anti-Cartesian) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R4 |
| **F04** Idempotent JSONL → Postgres (`arp db import-stewardship`) | M1 | `T1-F04-01..05` (all 6 JSONL stores imported, 2×/3× idempotency, incremental append import, API reads after JSONL deleted, new mutations write 0 `.jsonl` files) | `T2-F04-01..05` (empty dir exit 0, malformed JSONL line handling, duplicate lines dedup, unknown issuer quarantine/error, file-store fallback retired) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R3 |
| **F05** Additive Schema Evolution & Constraints | M1 | `T1-F05-01..05` (fresh `ensure_schema`, 2× idempotency, `len(STEWARDSHIP_TABLES)==11` + `STEWARDIQ_TABLES`, `extension_metadata` JSONB, catalog presence of generated cols/trigger/3 views) | `T2-F05-01..05` (write to generated col fails, FK cascade/retention semantics, invalid JSONB fails, preserves pre-existing M0 rows, duplicate PK fails) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R3, R4 |
| **F06** 6 Built-in Programmes & M:N Case Assignments | M1 | `T1-F06-01..05` (6 built-ins seeded, multi-programme case M:N, 7th custom programme row-extensibility, shared programme across cases, `/api/stewardship/programmes`) | `T2-F06-01..05` (duplicate `(case_id,programme_id)` PK, unknown `programme_id` FK, idempotent re-seed preserves custom row, `active=FALSE` keeps history, delete referenced FK error) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R3 |
| **F07** Versioned Objective Library & Expectation Tracking | M1 | `T1-F07-01..05` (`stw_objective_library` insert, linked `stw_objectives`, 4 pillars & 3 ambitions, 7 objective statuses, `milestone_progress_pct` 0.00/50.25/100.00) | `T2-F07-01..05` (`milestone_progress_pct` -0.01/100.01, invalid pillar/ambition, invalid status, unknown `library_code` FK, NULL `house_expectation`) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R2 |
| **F08** Multi-Source Preset Expectations Schema | M1 | `T1-F08-01..05` (`stw_programme_expectations` FKs, 4 `source_kind`s, 5 `status`es, append-only history, API lowercase→uppercase `source_kind` normalization) | `T2-F08-01..05` (invalid `status`, raw lowercase/unknown `source_kind` SQL CHECK, invalid `linked_field_id` FK, invalid `source_document_id` FK, composite `data_schemas` PK safety) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R2, R4 |
| **F09** Sector Material Risks & Transition Barrier Link | M1 | `T1-F09-01..05` (6 `risk_pillar` × 3 `materiality_level`, join to live `barrier_facts` 3×3 matrix, R8 `H`=high feasibility/`L`=low feasibility, 9 sectors/35 criteria/105 cells, separate confidence vs staleness) | `T2-F09-01..05` (invalid pillar/materiality CHECK, unmapped sector graceful empty, stale>548d keeps high confidence, no auto-commit rating change, EU/US/China `H/M/L` polarity lock) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R1, R8 |
| **F10** FIR VOICE Eligibility Gate & Coalition Role Caps | M1 | `T1-F10-01..05` (`voice_eligible` generated col, `max_allowed_influence` 2/4/5, Passive Signatory L1-L2 ok, Active Participant L4 ok, API alias normalization `Solo/Lead/Supporting`) | `T2-F10-01..05` (Passive Signatory L3+ INSERT trigger block, L2→L3 UPDATE trigger block, Active Participant L5 trigger block, mode↔role mismatch CHECK, invalid/unnormalized SQL enum) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R7 |
| **F11** Append-Only 3-Part Evidence Triad & L3+ Gate | M1 | `T1-F11-01..05` (L1-L2 `validation_required=FALSE`, L3-L5 `validation_required=TRUE` + confounders, distinct Approver validation + `stw_validation_events`, append-only 2nd assessment, full Triad round-trip) | `T2-F11-01..05` (L3+ `Not Required` CHECK, L3+ blank/whitespace confounders CHECK, self-validator case/space CHECK, `influence_level` 0/6 CHECK, invalid `validation_status` CHECK) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R1, R7 |
| **F12** Activities E6 Gate, Watchdog & Escalation Ladder | M1 | `T1-F12-01..05` (`informational` sent w/o approver, `advocacy_pressure` draft w/o approver, `advocacy_pressure` approved/sent with human approver, `stw_commitments` statuses + Watchdog cols, ordered `stw_escalation_changes`) | `T2-F12-01..05` (`advocacy_pressure` sent/approved w/ NULL `approved_by` CHECK, invalid E6/channel/counterparty/receptiveness, escalation step bounds 0..7, duplicate `(case_id,seq)` UNIQUE, invalid commitment status/doc FK) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R1, E6 |
| **F13** First-Class Voting & Objective-Vote Links | M1 | `T1-F13-01..05` (4 `link_type`s, M:N cardinality, Layer A vote rollup, `AGAINST` vs `FOR` counting, deterministic sorted `sec_npx_accessions`) | `T2-F13-01..05` (duplicate `(objective_id,vote_item_id)` PK, invalid `link_type` CHECK, bad FK, 0 votes yields 0/NULL not dropped row, 3 votes×4 acts×2 assessments anti-Cartesian) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R2, R4 |
| **F14** Selection Reviews, Lifecycle Events & Client Exceptions | M1 | `T1-F14-01..05` (4 `review_type` × 5 `review_status`, non-TERMINATE NULL exit code, TERMINATE × all 5 `exit_reason_code`s, archive retention zero hard-delete, `stw_client_exceptions` + `stw_report_runs`) | `T2-F14-01..05` (TERMINATE w/ NULL exit code CHECK, TERMINATE invalid exit code, invalid action/status, unnormalized `coalition_role` CHECK, invalid exception kind/status) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R6, R7 |
| **F15** Deterministic SQL Views (Layer A & EUR Hot-Spots) | M1 | `T1-F15-01..05` (52 ext / 53 int column counts, approved L4→Transformation, L3→Contributory & L1-L2→Signal, unscored→Pending, `v_portfolio_issuer_risk_hotspots` EUR math) | `T2-F15-01..05` (held L3+ `Pending Review` full masking incl. `influence_rationale` & formula, `Revision Requested` masking, Dialogue 0 rows ext / 1 row int, L4/L5 `Transparency`→Contributory, hotspot thresholds 72/105M & walk_talk_gap≥0 & latest `as_of_date`) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | R2, R5, R7 |
| **F16** `stewardship.py` Router Split & `engagement/` Fold | M1 | `T1-F16-01..05` (52 preserved routes across 6 routers, representative calls per router, `arp.stewardship.agents.*` imports, `arp.engagement.*` shim imports, `export_openapi.py --check`) | `T2-F16-01..05` (zero duplicate `(method,path)`, 401 unauthenticated across all 6 routers, 404 unknown route, 405 wrong method, shim symbol identity `is`) | `test_t1_m1_schema_rbac_voice.py`, `test_t2_m1_boundaries.py` | Contract |
| **F17** Unified `ChartSpec` & `vl-convert-python` Renderer | M2 | `T1-F17-01..05` (all 7 chart types valid, SVG XML rendering for all 7, PNG magic header, byte-deterministic SVG, JSON round-trip & EUR currency) | `T2-F17-01..05` (invalid `chart_type`, USD/GBP currency rejected, empty data safe, XML special chars escaped, extreme values/no NaN) | `test_t1_m2_portfolio.py`, `test_t2_m2_boundaries.py` | R2, R5 |
| **F18** `arp portfolio chart` CLI Command | M2 | `T1-F18-01..05` (`--type bar --export svg`, all 9 `--metric` values `--export json`, `--export png`, `--type pareto` cumulative 100%, `--filter` + `--top`) | `T2-F18-01..05` (unknown `--metric`, unknown `--type`/`--export`, `--top <= 0`, zero-match filter safe, SQL-injection filter rejected) | `test_t1_m2_portfolio.py`, `test_t2_m2_boundaries.py` | R2, R5 |
| **F19** Upgraded ARP Chat (`POST /api/portfolio/ask`) | M2 | `T1-F19-01..05` (top-5 EUR positions, financed emissions by sector, programme gap / norm severity, CLI command parity with `chart_spec`, `as_of_date` + `coverage_pct` in EUR) | `T2-F19-01..05` (unknown company `resolvable=False`, unsupported dimension `resolvable=False`, empty prompt 422, partial `coverage_pct` no silent 0, `/cli-chart` shell injection blocked) | `test_t1_m2_portfolio.py`, `test_t2_m2_boundaries.py` | R2, R5 |
| **F20** `GET /api/portfolio/monitor` & EUR Rollup API | M2 | `T1-F20-01..05` (full payload SQL parity, single-fund filter, equity vs fixed_income sum, `hotspots_only=true`, `ledger.csv` RFC-4180 EUR export) | `T2-F20-01..05` (empty holdings no div-by-0, unknown `portfolio_id`, invalid query params 422, CSV comma/quote escaping, `regionBarrier` R8 polarity) | `test_t1_m2_portfolio.py`, `test_t2_m2_boundaries.py` | R2, R5, R8 |
| **F21** Workspace 2: `PortfolioMonitor.tsx` | M2 | `T1-F21-01..05` (5 EUR KPIs, slice/cross-filter composition, 6 programme gap/norm radar, 4 heatmaps + 5 ledger sorts, legacy hash redirects) | `T2-F21-01..05` (empty list no NaN, Hot-Spot/Watch/Aligned boundaries 105M/28M/72/15, R5 zero `$`/`£`, Pinned Canvas state, regex-safe search + CSV escaping) | `test_t1_m2_portfolio.py`, `test_t2_m2_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R5, R8 |
| **F22** Backend Selection Lifecycle & Preset Expectations API | M3 | `T1-F22-01..05` (candidates queue/EUR/gap filter, 6-step dossier, multi-source `EXTRACTION`/`PROVIDER`/`MANUAL`, analyst Letter CONTINUE ratify, Approver Four-Eyes batch-ratify) | `T2-F22-01..05` (TERMINATE missing/bad exit code 422, analyst Bilateral INCLUDE/TERMINATE blocked/Pending, self-ratification case/space blocked, overlay conflict flags, alias normalization & `'model'` blocked) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py` | R1, R5, R7 |
| **F23** Workspace 3: `SelectionWorkbench.tsx` | M3 | `T1-F23-01..05` (6 queues + EUR/gap sliders, live capacity & emissions delta, `applyGoRulesProposal`, Four-Eyes classifier, batch commit & SMART promotion) | `T2-F23-01..05` (zero-action guard, bilateral slot overflow warning, `memoDirty` preservation & regenerate, overlay conflict threshold `severity>=4`, missing exitReason / empty batch) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R1, R5, R7 |
| **F24** Workspace 4: `IssuerWarRoom.tsx` (Header, Barriers, Drawers) | M3 | `T1-F24-01..05` (warroom 360° UUID payload, sector-barriers `EU/US/China` R8, candidate `discover-filings`→`extract`→enroll, 4-tab History Drawer, FE header/ladder/R8 formatter) | `T2-F24-01..05` (remove last active programme 422, unknown UUID 404 / bad region 422, FE R8 polarity inversion guard, idempotent re-enroll, stale barrier >548d preserves confidence) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R4, R8 |
| **F25** Issuer War-Room 5-Tab Workbench & Composers | M3 | `T1-F25-01..05` (3-Part Watchdog + verified commitments, VOICE Triad + Approver L4 validation, AGM Conflict Shield ballot override, Briefing/E6 Email/Sparring, Zero-Form Capture Engagement) | `T2-F25-01..05` (role-cap L3 on Passive / L5 on Active blocked, blank confounders/Not Required/self-approval blocked, E6 `advocacy_pressure` without approver blocked, non-approver ballot override 403, Dialogue capture creates 0 commitments) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R1, R7, E6 |
| **F26** Workspace 1: `TriageInbox.tsx` & Global Shell Overlays | M3 | `T1-F26-01..05` (all 6 checkpoint categories, primary ratify Step 2→3 & VOICE L3+, `proxy_only=true` + mandate overlay, `/api/evidence/{id}` grounding, FE `J`/`K`/`A`/`Esc` & Inbox Zero) | `T2-F26-01..05` (self-ratification blocked, double-submit 409/idempotent, FE shortcuts suppressed in INPUT/TEXTAREA/SELECT, `A` disabled on ratified tab, viewer/`'model'` 403 & 404 evidence) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R1, R2 |
| **F27** Workspace 5: `PolicySimulator.tsx` & Live Policy Sync | M3 | `T1-F27-01..05` (`simulate` 4 KPIs in EUR, **ZEN `2.0.2` Python↔WASM parity**, `stage-draft` immutable rc, Approver `activate` refreshes Selection drift, FE 5 controls + reset) | `T2-F27-01..05` (retired tier keys rejected 422, self-activation blocked, analyst/viewer activate 403, FE slider extreme bounds no NaN, unstaged/unactivated draft never mutates live Selection) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R1, R2, ZEN 2.0.2 |
| **F28** 7-Workspace Navigation Consolidation & Redirects | M3 | `T1-F28-01..05` (exact 7 StewardIQ workspaces, retired `StewardWorkflow` redirects, retired `EngagementDashboard`/Risk sub-tab redirects, preserved `HoldingsIntake`/Proxy Voting/RFP, canonical hashes identity) | `T2-F28-01..05` (query params preserved, unknown/malformed hash safe, zero redirect cycles, zero retired tabs in StewardIQ nav, OpenAPI/route contract clean) | `test_t1_m3_workspaces.py`, `test_t2_m3_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | Consolidation |
| **F29** Workspace 6: `ClientOverlay.tsx` & Mandate Switcher | M4 | `T1-F29-01..05` (portal KPIs + counterfactual alpha in EUR, R6 zero House Truth duplication, `as_of` divestment attribution, `uksc`/`srd2`/`sfdr` packets, FE Global Mandate Switcher) | `T2-F29-01..05` (unknown `client_id` 404, 0 holdings/exceptions no div-by-0, unsupported `packet_type` 422, viewer exception write 403, FE zero `$`/`£` currency audit) | `test_t1_m4_m5.py`, `test_t2_m4_m5_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R5, R6 |
| **F30** Workspace 7A: Reporting Layer A (Zero-Leakage) | M4 | `T1-F30-01..05` (external 52-col JSON/CSV, internal 53-col JSON/CSV, held L3+ full masking incl. `influence_rationale` & formula, anti-Cartesian CTE counts, 5 zero-LLM KPIs + PDF + FE 4-block proof) | `T2-F30-01..05` (viewer internal_audit 403, external `include_dialogues=true` still 0 Dialogues, approved L4 `Transparency`→Contributory, `Revision Requested` masking, FE external non-approver zero approve btn) | `test_t1_m4_m5.py`, `test_t2_m4_m5_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R1, R7 |
| **F31** Workspace 7B: Reporting Layer B & E8 Style Gate | M4 | `T1-F31-01..05` (4 narrative frameworks, 6 toggles independently, `style-check` flags w/o silent rewrite, clear E8 → Approver ratify `stw_report_runs`, export `.md`/`.pdf`/`.pptx`) | `T2-F31-01..05` (ratify hard-blocked 422 across all 5 E8 categories, `anonymise=true` zero name/ticker/LEI/ISIN leakage, held L4 masked in Layer B `.md`, inline edit re-introducing risky phrase blocked server-side, FE `canRatifyLayerB`) | `test_t1_m4_m5.py`, `test_t2_m4_m5_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R1, R7, E8 |
| **F32** Standalone Worker (`arp worker run`) & Safe Turn Reaping | M5 | `T1-F32-01..05` (`arp worker --help`/`run --once` 7 schedulers + `plan_worker`, API lifespan omits in-process schedulers, stale turn reaped, peer worker fresh turn untouched under `--workers 2`, graceful SIGTERM) | `T2-F32-01..05` (heartbeat boundary `timeout-5s` vs `timeout+5s`, concurrent worker advisory lock single execution, refreshed heartbeat extends beyond `started_at+timeout`, legacy `worker_id=NULL` reaped safely, missing Postgres DSN fails fast) | `test_t1_m4_m5.py`, `test_t2_m4_m5_boundaries.py` | R3, Concurrency |
| **F33** Enterprise OIDC Auth (`ARP_AUTH_MODE=oidc`) | M5 | `T1-F33-01..05` (valid signed JWT → `Principal` approver+grants, analyst role enforcement, viewer external ok / internal 403, OIDC Four-Eyes `validator != actor`, JWKS `kid` rotation) | `T2-F33-01..05` (expired/future-nbf/bad-aud/bad-iss/tampered 401 w/ no token leak, `'model'`/`'Model'` OIDC `sub` rejected, missing OIDC config `NotConfigured`, `alg:none` & unknown role rejected/no escalation, `dev`+`*` CORS guard preserved) | `test_t1_m4_m5.py`, `test_t2_m4_m5_boundaries.py` | R1, Security |
| **F34** Hot-Path `# shortcut:` Fixes & `legacy_companies` Retirement | M5 | `T1-F34-01..05` (`waiting.py` cache hit, `waiting.py` invalidation on ratify, `argus/documents.py` `(mtime,size)` hash cache hit, `review/decide.py` hoisted single Ratings pass on bulk N=5, empty `legacy_companies` full API pass + FE query dedupe) | `T2-F34-01..05` (`documents.py` invalidates on size/mtime change, deleted file evicted cleanly, `waiting.py` invalidates on reject/escalate/create, bulk-approve N=0/N=1/partial-failure rollback, zero `SELECT ... FROM legacy_companies` on read paths) | `test_t1_m4_m5.py`, `test_t2_m4_m5_boundaries.py`, `frontend/tests/e2e_stewardiq/t1_*.ts`, `t2_*.ts` | R4, Perf |

---

## 5. Tier 3 — Cross-Feature Pairwise Matrix (24 Combinations)

Implemented across `backend/tests/e2e_stewardiq/test_t3_cross_feature.py` and `frontend/tests/e2e_stewardiq/t3_cross_feature.test.ts`:
- `T3-01`: Four-Eyes RBAC (F02) × VOICE L3+ (F11) × External Layer A Zero-Leakage (F30)
- `T3-02`: Coalition Role Cap (F10) × War-Room VOICE (F25) × Layer A (F30)
- `T3-03`: Dialogue Eligibility (F10) × Zero-Form Capture (F25) × Layer A External/Internal (F30)
- `T3-04`: Multi-Source Expectations (F08) × Selection Extraction (F22) × War-Room Drawer (F24)
- `T3-05`: Portfolio Monitor Hot-Spots (F20) × Lifecycle API (F22) × Selection Workbench (F23)
- `T3-06`: Selection Termination (F22) × War-Room Archive (F24) × Zero Survivorship Bias (F14)
- `T3-07`: Policy Simulator Publish (F27) × Selection Drift Recomputation (F22) × Selection Workbench (F23)
- `T3-08`: GoRules ZEN `2.0.2` Python/WASM Parity (F27) × Four-Eyes Policy Activation (F02)
- `T3-09`: E6 Advocacy Gate (F12) × War-Room Email Composer (F25) × Triage Inbox (F26)
- `T3-10`: SEC N-PX Voting Links (F13) × AGM Conflict Shield (F25) × Triage Proxy Mode (F26)
- `T3-11`: Escalation Ladder (F12) × Triage Broken Commitment (F26) × War-Room Header/History (F24)
- `T3-12`: Transition Barriers R8 Polarity (F09) × War-Room Sector Box (F24) × Analyst Briefing (F25)
- `T3-13`: Canonical `companies.id` UUID (F03) × Client Overlay Holdings (F29) × Client-Scoped Layer A (F30)
- `T3-14`: Global Mandate Switcher (F29) × Triage Overlay Banner (F26) × Selection Conflict Guard (F22)
- `T3-15`: Client Overlay (F29) × Layer B Reporting & UKSC/SRD II Packets (F31)
- `T3-16`: Layer A Zero-Leakage (F30) × Layer B E8 Style Gate & Anonymisation (F31)
- `T3-17`: `ChartSpec` (F17) × `arp portfolio chart` CLI (F18) × ARP Chat `/api/portfolio/ask` (F19)
- `T3-18`: Portfolio Monitor API (F20) × `PortfolioMonitor.tsx` (F21) × Legacy Hash Redirects (F28)
- `T3-19`: JSONL Import `arp db import-stewardship` (F04) × Selection Lifecycle (F22) × Layer A (F30)
- `T3-20`: Enterprise OIDC Auth (F33) × Tiered Four-Eyes RBAC (F02) × Triage Ratification (F26)
- `T3-21`: Enterprise OIDC Auth (F33) × Layer A Internal Audit RBAC Gate (F30)
- `T3-22`: Multi-Worker `arp worker run` (F32) × `waiting.py` Cache Invalidation (F34)
- `T3-23`: Canonical `companies.id` UUID (F03) × `legacy_companies` Read Retirement (F34)
- `T3-24`: War-Room 3-Part Evidence Triad (F25) × Layer B 5-Part Markdown Export (F31)

---

## 6. Tier 4 — Real-World Institutional Application Scenarios (6 Workflows)

Implemented in `backend/tests/e2e_stewardiq/test_t4_real_world_scenarios.py` and mirrored in `frontend/tests/e2e_stewardiq/t4_real_world_scenarios.test.ts`:
1. **`T4-01` — Full Quarterly Stewardship Cycle (Critical Climate Hot-Spot → Argus Extraction → Bilateral Inclusion → Broken Commitment Escalation → Proxy Conflict Shield → Four-Eyes VOICE L4 → Dual-Layer Reporting & E8 Clearance)**
2. **`T4-02` — Multi-Mandate House Truth + Client Overlay (R6 Zero Duplication: Nordic Sovereign & UK DB) & UKSC/SRD II/SFDR Regulatory Packets**
3. **`T4-03` — GoRules Policy `v2.5-rc1` Simulation (Python/WASM `2.0.2` Parity) → Four-Eyes Publish → Live Selection Drift → Batch Ratification & Zero-Survivorship Termination**
4. **`T4-04` — Routine Dialogue Exclusion, Coalition Role Cap (`Passive Signatory`), Zero-Form PM Voice Capture & Promotion to Formal Engagement**
5. **`T4-05` — Peak Proxy Season Focus Mode Across 4 Verified SEC EDGAR Form N-PX Spotlight Issuers (RWE, TotalEnergies, Heidelberg Materials, Siemens Energy) + Triage Inbox Zero + Anonymised Layer B**
6. **`T4-06` — Enterprise Production Hardening Rollout: `ARP_AUTH_MODE=oidc` + Multi-Worker (`--workers 2`) + `arp worker run` + Hot-Path Caching + `legacy_companies` Retirement**

---

## 7. Verification & Integrity Standards

- **No Faking / No Skipping:** Tests targeting upcoming M1–M5 endpoints, SQL tables/views, CLI commands, or frontend `src/lib/*.ts` modules MUST NOT skip, `xfail`, stub, or weaken assertions to pass against the baseline repo. They must collect cleanly (`pytest --collect-only`, `node --test` module load), pass all linters (`ruff check`, `oxlint`), and execute genuine opaque-box assertions that fail cleanly until Implementation Track M1–M5 completes.
- **Forensic Audit Gate:** Verified by 2 independent Reviewers + 2 independent Challengers + 1 Forensic Auditor ("intermediate track audit" scoped to `TEST_INFRA.md`, `backend/tests/e2e_stewardiq/`, `frontend/tests/e2e_stewardiq/`, `scripts/run_stewardiq_e2e.sh`) prior to publishing `TEST_READY.md`.
