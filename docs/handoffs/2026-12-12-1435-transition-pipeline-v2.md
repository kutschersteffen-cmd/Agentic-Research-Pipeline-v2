# Handoff: `transition-pipeline-v2` Integration Branch Review & Merge to `main`

- **Date (UTC):** 2026-12-12 14:35
- **Target Integration Branch:** `integration/transition-pipeline-v2` (branched from `origin/main` at `2a0193a`)
- **Status of `main`:** Completely untouched at `2a0193a96541f40aab76037dc834c4c588148cad`
- **Canonical Spec (do not duplicate — read directly):** [`docs/superpowers/specs/2026-12-12-transition-pipeline-v2.md`](../superpowers/specs/2026-12-12-transition-pipeline-v2.md) (Approval A granted; 3 independent `spec-critic` rounds, 0 open findings)

## 1. Purpose of the Next Session

Pick up `integration/transition-pipeline-v2`, perform an independent review against the spec and ARP v2 factory controls (V1–V8), run the remaining browser E2E / holdout / visual-accessibility / live-model gates that were intentionally left for the downstream review session, and—once green—open and merge the final PR into `main`.

## 2. Merged PRs on `integration/transition-pipeline-v2`

All seven slices (spec + PRs 1–6) were implemented sequentially as separate PRs merged into `integration/transition-pipeline-v2`:

| Slice | PR | Merge Commit | Scope |
|---|---|---|---|
| **PR 0 — Spec** | [#438](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/438) | `0d44bed` | Formal spec `docs/superpowers/specs/2026-12-12-transition-pipeline-v2.md` (67 atomic ACs `AC-1a`..`AC-49`, V1–V8 controls) |
| **PR 1 — Hybrid PDF Parser** | [#439](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/439) | `d89a8b5` | Hybrid CPU PDF ingestion (`pymupdf4llm` fast lane + selective `docling` complex-page routing + OCR fallback) |
| **PR 2 — Chunking & Financial Retrieval** | [#440](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/440) | `e0d89e5` | Table-aware chunking hygiene, financial/ESRS/ontology query expansion, hybrid retrieval & MiniLM reranker |
| **PR 3 — Grounding, Climate Math & Golden Eval** | [#442](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/442) | `cc65e18` | Epistemic modality guard, climate math consistency checks, Markdown/XLSX table fallback, FY2025 golden set & `arp golden-set transition-plan` CLI |
| **PR 4 — Transition Intel Engine, Argus Bridge & Canonical Screen** | [#445](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/445) | `9ab0827` | 3 YAML topic packs, deterministic Tier 5 / 4-pillar barrier / lever feasibility / assumption gap / Barrier Overlay Cap engine (`arp.domains.transition.engine`), `JsonDocumentRepo` persistence (zero DDL migrations), decoupled Argus bridge router, canonical `#/transition/company/<ref>` screen & cross-workspace links (Transition Intel, Argus, Data Hub, StewardIQ), OpenAPI/TS schema sync |
| **PR 5 — Empirical Pipeline Hardening** | [#448](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/448) | `11669ea` | Empirical takeaways from 6-company FY2025 cohort (BASF, Heidelberg Materials, Holcim, Air Liquide, Enel, Repsol): full-bleed color JPEG pre-OCR gate, sentence-scoped subject-bound negation guard, atomic multi-clause query decomposition, Rule 6 Scope 1/2 vs 3 restatement asymmetry + deterministic table-to-facts normalizer, native 4-pillar Cement & Chemicals packs (removing Steel alias), and materiality-weighted regional barrier scoring (`region_weights` + `region_materiality_threshold`) |
| **PR 6 — Self-Improvement Cycle Phase 1** | [#451](https://github.com/kutschersteffen-cmd/Agentic-Research-Pipeline-v2/pull/451) | `a12073b` | Formal spec `docs/superpowers/specs/2026-12-12-self-improvement-phase1.md` (`AC-SI-1`..`AC-SI-12`): platform signal emitter & deterministic failure clustering (`arp.platform.signals`), Postgres `JsonDocumentRepo` signal store (`pipeline_signals`, zero DDL migrations) wired in `container.wire()`, 5 non-invasive pipeline hooks (ingestion, retrieval, checks/math, feasibility, HITL review), `arp diagnose-runs` CLI, and `arp golden-set promote-overrides` with deduplication & immutable 70/30 `tune`/`holdout` splits |

## 3. Architectural Invariants Enforced

- **Domain isolation (`AC-29a`, `AC-29b`):** All Tier 5 credibility, 4-pillar barrier, feasibility, assumption gap, and Barrier Overlay Cap logic lives strictly in `arp.domains.transition` (exposed via `arp.domains.transition.public`), never inside `arp.argus` or `arp.domains.argus`. Argus calls Transition Intel only via `backend/arp/api/routers/argus_transition_bridge.py`.
- **Zero Alembic DDL migrations (`AC-34`):** `git diff --name-only origin/main -- backend/migrations/` is empty. Persistence uses Postgres `app_documents` (`JsonDocumentRepo`) namespaces `ti_scoring_config`, `ti_barrier_overlays`, `ti_company_assessments`, and `pipeline_signals`.
- **Forbidden additions avoided:** No `faiss*` dependency in `backend/pyproject.toml`, no `WorkbenchView.tsx`, no `WorkspaceStore`.
- **Superseded legacy UI behavior (explicitly approved in spec):** Default tab on `CompanyTransition.tsx` changed from `walk-talk` to `overview` (`Overview & Scoring`) while preserving all 5 legacy tabs verbatim (`walk-talk`, `capex`, `redlines`, `actions`, `coverage`). Legacy `TransitionWorkbench.test.tsx` and `TransitionWorkbenchScreens.test.tsx` were updated accordingly.
- **API shape detail (`AC-19b`):** `pillar_feasibility` holds strictly numeric pillar scores (`{"regulation": float|None, ...}`); categorical `"H"|"M"|"L"` ratings are exposed alongside it under `pillar_ratings`.

## 4. Verification Reconciliation (Verified vs. Owed Before `main`)

### Verified in This Session

| Control / Gate | Command / Suite | Result |
|---|---|---|
| PR 1 parser unit tests | `pytest -q tests/test_hybrid_pdf_parser.py` | 15/15 passed |
| PR 2 retrieval unit + regression tests | `pytest -q tests/test_chunking_financial_retrieval.py` + existing retrieval suite | 8/8 + 100/100 passed |
| PR 3 grounding, climate math & golden eval | `pytest -q tests/test_grounding_climate_math.py tests/test_checks*.py tests/test_presets_transition_plan.py` + `arp golden-set transition-plan` | 11/11 + 123/123 passed; golden `accuracy=1.0, recall_at_3=1.0, grounding=1.0` |
| PR 4 engine & state-model tests (`AC-18a`..`AC-21c`, `AC-30a`..`AC-31b`, `AC-38b`, `AC-40a`..`AC-41`) | `pytest -q tests/test_transition_pipeline_v2_engine.py tests/state_models/test_transition_barriers.py tests/state_models/test_transition_apply.py` (against local Postgres) | 10/10 passed |
| PR 5 empirical hardening + combined PR 1–5 regression | `pytest -q tests/test_pr5_empirical_hardening.py tests/test_hybrid_pdf_parser.py tests/test_chunking_financial_retrieval.py tests/test_grounding_climate_math.py tests/test_transition_pipeline_v2_engine.py` + `arp golden-set transition-plan` | 47/47 passed; golden `accuracy=1.0, recall_at_3=1.0, grounding=1.0` |
| PR 6 Self-Improvement Phase 1 + review/golden regression | `pytest -q tests/test_self_improvement_phase1.py` (+ PR 1–5) + `tests/test_golden_export.py tests/test_review_decide.py tests/test_review_export_correctness.py tests/test_argus_run_review.py` + `arp golden-set transition-plan` | 52/52 + 91/91 passed; golden `accuracy=1.0, recall_at_3=1.0, grounding=1.0` |
| V2 state-model mutants & sync | `python scripts/state_model_mutants.py --only TB1..TB5,TA1,TA2` + `--stale` | 8/8 mutants caught (`TB1-1`, `TB1-2`, `TB2-1`, `TB3-1`, `TB4-1`, `TB5-1`, `TA1-1`, `TA2-1`); all 5 state models `in sync` |
| Existing Transition Intel API regression (`AC-42`) | `pytest -q tests/test_transition_projects_api_pg.py tests/test_transition_plan_analysis_pg.py tests/test_transition_assessments_api_pg.py` | 38/38 passed unmodified |
| Static analysis & dead code | `ruff check` + `vulture` | 0 errors / 0 dead code |
| Layer & domain isolation (`AC-29a`, `AC-29b`) | `python3 .github/scripts/arch_guard.py --strict` | 0 layer violations, 0 cycles |
| API & TS contract parity (`AC-33a`, `AC-33b`) | `python backend/scripts/export_openapi.py --check` + `npm run gen:api` idempotency | 0 drift |
| Zero migrations (`AC-34`) | `git diff --name-only origin/main -- backend/migrations/` | Empty |
| Design token discipline (`AC-32b`) | Raw colour diff scan on PR 4 `.tsx`/`.css` + `nightDeskTokens.test.ts` | 0 raw colours |
| Frontend lint, typecheck, node tests (`AC-33c`, `AC-33d`) | `npm run lint`, `npx tsc -b`, `node --test --experimental-strip-types tests/*.test.ts` | 0 errors; 805/805 passed |
| Frontend Vitest (`AC-33e`) | `npx vitest run` (74 files) + standalone re-run of `tests/TransitionWorkbenchScreens.test.tsx` | 74/74 files, 672/672 tests passed (1 timeout in parallel run under mutant CPU load passed 12/12 standalone) |

### Owed by Downstream Review Agent Before Merging into `main`

None of the following were executed in this session and **must** be verified before merging `integration/transition-pipeline-v2` into `main`:

1. **Holdout / browser E2E journeys:** Author and run end-to-end tests covering `AC-19b`, `AC-22`, `AC-23a`, `AC-23b`, `AC-24a`, `AC-24b`, `AC-28`, `AC-30a`, `AC-30b`, `AC-32a`, and `AC-43`–`AC-49` against a running backend + frontend stack.
2. **Visual & accessibility evaluator (`AC-32c`):** Run Playwright + axe-core WCAG 2.1 AA checks across `CompanyTransition`, `ArgusResults`, `Company`, `PolicyPathways`, `ScorecardBuilder`, `PlanAnalysis`, and StewardIQ links at desktop and narrow viewports.
3. **Full backend test suite:** Run the complete `backend/` pytest suite (not only the targeted suites above) to rule out any unexpected cross-domain regression.
4. **Optional heavy ML stack tests:** Verify live `docling`, `torch`, and `sentence-transformers` cross-encoder reranking paths in an environment where those optional extras are installed.
5. **V6 (production smoke / backup-restore) & V8 (human task validation):** Validate real BASF / Heidelberg Materials FY2025 filings end-to-end from Argus extraction through `Apply Transition Intel Assessment` to `#/transition/company/<ref>` and confirm barrier overlay capping behaves as expected.

## 5. Suggested Skills

When picking up this handoff, invoke these repo skills via the Skill tool:

- **`spec-review`** — audit the combined `origin/main..integration/transition-pipeline-v2` diff against `docs/superpowers/specs/2026-12-12-transition-pipeline-v2.md` for AC completeness and scope discipline.
- **`verify`** — run the full backend + frontend verification suite, `arch_guard`, OpenAPI parity, and state-model mutant checks cleanly on `integration/transition-pipeline-v2`.
- **`test-writer`** — build and run independent holdout / Playwright E2E tests for the unverified UI and cross-workspace journeys listed in §4.
- **`evaluator`** — run visual and WCAG 2.1 AA accessibility checks (`AC-32c`) on the new/evolved Transition Intel, Argus, Data Hub, and StewardIQ screens.
- **`ponytail-review`** — perform final high-risk PR review before opening/merging the integration PR into `main`.

## 6. Commands to Resume & Open the Final PR to `main`

```bash
git fetch origin
git checkout integration/transition-pipeline-v2
git pull --ff-only origin integration/transition-pipeline-v2

# Inspect full diff against untouched main (2a0193a)
git log --oneline --first-parent origin/main..HEAD
git diff --stat origin/main..HEAD

# Confirm zero Alembic migrations
git diff --name-only origin/main..HEAD -- backend/migrations/

# Once all §4 downstream gates pass, open the final PR into main:
gh pr create \
  --base main \
  --head integration/transition-pipeline-v2 \
  --title "feat(transition): transition pipeline v2 — hybrid parser, financial retrieval, climate math & canonical company screen"
```
