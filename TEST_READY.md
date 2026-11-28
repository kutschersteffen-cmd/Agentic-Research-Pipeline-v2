# StewardIQ E2E Test Suite Ready (`TEST_READY.md`)

- **Track:** E2E Testing Track (`e2e_orch` — Feature F35)
- **Status:** **READY FOR M6 FINAL MILESTONE EXECUTION** (**Unanimous 5/5 Gate PASS**, Iteration 3 — Wave 3, `2026-11-28T07:40:30Z`)
- **Methodology:** Strictly Requirement-Driven, Opaque-Box (derived solely from `.agents/teamwork/ORIGINAL_REQUEST.md`, `PROJECT.md`, `docs/STEWARDIQ_CONSOLIDATED_PLAN.md`, `docs/STEWARDSHIP_VOICE_UNIFIED_DATA_MODEL.md`, `docs/PORTFOLIO_RISK_EXPOSURE_PLAN.md`, and `docs/TRANSITION_BARRIER_ASSESSMENT.md`)
- **Test Plan & Canonical Contract:** [`TEST_INFRA.md`](./TEST_INFRA.md)
- **Gate Evidence:** [`.agents/teamwork/e2e_orch/GATE_STATUS.md`](./.agents/teamwork/e2e_orch/GATE_STATUS.md)

---

## 1. Suite Inventory (**448 Genuine Opaque-Box E2E Tests**)

### Backend Suite (`backend/tests/e2e_stewardiq/` — **360 tests**, 12 files)
| File | Marker(s) | Coverage | Test Count |
|---|---|---|---|
| `conftest.py` | Local `e2e`, `tier1`–`tier4` registration | Neutralizes parent `_signed_in_approver` for authentic `ARP_AUTH_MODE=local` RBAC/Four-Eyes; auto-applies `@pytest.mark.e2e` | Harness |
| `_helpers.py` | Shared | Canonical 52/53/17 view constants, live SQL seeders (`seed_commitment`, `seed_barrier_fact`, etc.), R5 EUR & R7 zero-leakage assertions, OpenAPI/CLI anchors | Helpers |
| `test_t1_m1_schema_rbac_voice.py` | `e2e`, `tier1` | F02–F16 Tier 1 Happy-Path (`5/feature`) | `75` |
| `test_t2_m1_boundaries.py` | `e2e`, `tier2` | F02–F16 Tier 2 Boundaries & R1–R8 (`5/feature`) | `75` |
| `test_t1_m2_portfolio.py` | `e2e`, `tier1` | F17–F21 Tier 1 Happy-Path (`5/feature`) | `25` |
| `test_t2_m2_boundaries.py` | `e2e`, `tier2` | F17–F21 Tier 2 Boundaries & R2/R5/R8 (`5/feature`) | `25` |
| `test_t1_m3_workspaces.py` | `e2e`, `tier1` | F22–F28 Tier 1 Happy-Path (`5/feature`) | `35` |
| `test_t2_m3_boundaries.py` | `e2e`, `tier2` | F22–F28 Tier 2 Boundaries & R1/R5/R7/R8/E6 (`5/feature`) | `35` |
| `test_t1_m4_m5.py` | `e2e`, `tier1` | F29–F34 Tier 1 Happy-Path (`5/feature`) | `30` |
| `test_t2_m4_m5_boundaries.py` | `e2e`, `tier2` | F29–F34 Tier 2 Boundaries & R1/R4–R7/E8 (`5/feature`) | `30` |
| `test_t3_cross_feature.py` | `e2e`, `tier3` | `T3-01`..`T3-24` Pairwise Cross-Feature Matrix (M1×M2×M3×M4×M5) | `24` |
| `test_t4_real_world_scenarios.py` | `e2e`, `tier4` | `T4-01`..`T4-06` End-to-End Institutional Asset-Manager Workflows | `6` |

- **Backend Tier Breakdown:** `tier1=165` (`33 × 5` for F02–F34) + `tier2=165` (`33 × 5` for F02–F34) + `tier3=24` + `tier4=6` = **`360`**.

### Frontend Pure-Logic & Contract Suite (`frontend/tests/e2e_stewardiq/` — **88 tests** across 21 suites, 5 files)
| File | Coverage | Test Count |
|---|---|---|
| `helpers.ts` | `openapi.json` loader, dynamic `requireLibModule()`, Node-native `@gorules/zen-engine-wasm32-wasi@2.0.2` evaluator, R5/R7/R8/escalation validators | Helpers |
| `t1_feature_coverage.test.ts` | Tier 1 frontend contracts (F21, F23–F31, F34; live WASM `2.0.2` lockstep & evaluation) | `39` |
| `t2_boundary_cases.test.ts` | Tier 2 frontend boundaries (R5 EUR-only, R6 zero duplication, R7 zero-leakage & non-approver external UI rule, R8 polarity guard, E8 blocklist, shortcuts, nav redirects) | `36` |
| `t3_cross_feature.test.ts` | Tier 3 cross-workspace frontend contracts (`T3-FE-01`..`T3-FE-08`) | `8` |
| `t4_real_world_scenarios.test.ts` | Tier 4 institutional multi-workspace workflows (`T4-FE-01`..`T4-FE-05`) | `5` |

### Unified Runner (`scripts/run_stewardiq_e2e.sh`)
Executable runner supporting `--tier 1|2|3|4|all`, `--backend-only`, `--frontend-only`, `--collect-only`, and `--help`, with verified non-zero error propagation and strict exit code `2` on invalid/injection arguments.

---

## 2. How to Execute (For Final Milestone M6 Phase 1)

Ensure `ARP_TEST_POSTGRES_DSN` is exported (and serialize concurrent `arp_test` runs via `flock /tmp/m0_arp_test_pg.lock` per `.agents/teamwork/sub_orch_m0/ENV_READY.md`):

```bash
export ARP_TEST_POSTGRES_DSN="postgresql+psycopg://arp:arp@localhost:5432/arp_test"

# Sequential Tier 1 -> 2 -> 3 -> 4 execution (M6 Phase 1)
flock /tmp/m0_arp_test_pg.lock ./scripts/run_stewardiq_e2e.sh --tier 1
flock /tmp/m0_arp_test_pg.lock ./scripts/run_stewardiq_e2e.sh --tier 2
flock /tmp/m0_arp_test_pg.lock ./scripts/run_stewardiq_e2e.sh --tier 3
flock /tmp/m0_arp_test_pg.lock ./scripts/run_stewardiq_e2e.sh --tier 4

# Full all-tier E2E run (exits 0 iff all 448 tests pass)
flock /tmp/m0_arp_test_pg.lock ./scripts/run_stewardiq_e2e.sh --tier all

# Syntax / lint / collection dry check
./scripts/run_stewardiq_e2e.sh --collect-only
```

---

## 3. Verified Readiness & Isolation Evidence (Unanimous 5/5 Wave 3 Gate PASS)

| Gate | Verifier | Verdict | Independently Verified Evidence |
|---|---|---|---|
| **Forensic Audit** ("intermediate track audit") | `e2e_aud_3_1` | **`CLEAN`** | `0` skips/xfails/todos, `0` tautologies/empty tests, `0` unanchored negative assertions, `0` forbidden path edits |
| **Primary Review** | `e2e_rev_3_1` | **`APPROVE`** | `py_compile` exit `0`; `ruff check tests/e2e_stewardiq/` exit `0`; `pytest --collect-only` `360` tests (`0` marker warnings); `-m "not e2e"` `360` deselected; `oxlint` `0 warnings/0 errors`; `knip` exit `0` (`0` issues in `e2e_stewardiq`); baseline `npm test` `709/709` untouched; live WASM `T1-F27-02` PASS |
| **Spec-Conformance Review** | `e2e_rev_3_2` | **`APPROVE`** | 100% F02–F34 coverage (`>=5` T1 & `>=5` T2/feature), R1–R8/E6/E8 fidelity, unified `TEST_INFRA.md §2.1` canonical HTTP contract, live `zen-engine==2.0.2` Python (`test_t1_f27_02` PASS) & WASM (`T1-F27-01/02` 2/2 PASS) |
| **Backend & Runner Challenge** | `e2e_chal_3_1` (+ Wave 2 `e2e_chal_2_1`) | **`CONFIRMED`** | `assert_zero_l3_leakage` 6/6 positive + 200x fixture fuzz + 91/91 negative leak catches; runner syntax-error propagation exit `1`; 15/15 previously vacuous tests verified genuinely failing on baseline; full `pytest -m "not e2e" tests` collects `0` `e2e_stewardiq` tests |
| **Frontend & WASM Challenge** | `e2e_chal_3_2` (+ Wave 2 `e2e_chal_2_2`) | **`CONFIRMED`** | 23/23 full 52-column external JSON+CSV held-L3/L4/L5 projections PASS + 15/15 negative leak payloads throw; 29/29 / 14/14 bit-for-bit Python↔WASM `2.0.2` parity; `npm test` `709/709` |

---

## 4. Strict File Ownership Verified

Only dedicated E2E track paths were created/edited:
- `TEST_INFRA.md`
- `TEST_READY.md`
- `scripts/run_stewardiq_e2e.sh`
- `backend/tests/e2e_stewardiq/*` (12 files)
- `frontend/tests/e2e_stewardiq/*` (5 files)

Zero edits were made by the E2E track to `backend/arp/`, `frontend/src/`, `backend/pyproject.toml`, `backend/tests/conftest.py`, `frontend/package.json`, `frontend/knip.json`, or `frontend/tests/*.test.ts`.
