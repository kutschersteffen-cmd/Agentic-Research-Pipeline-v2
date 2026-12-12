# Spec: General Pipeline Self-Improvement Cycle — Phase 1 (Telemetry Signals, Deterministic Diagnostics & Golden-Set Flywheel)

- **Date (UTC):** 2026-12-12
- **Target Integration Branch:** `integration/transition-pipeline-v2` (leaves `main` untouched)
- **Feature Branch:** `feat/pr6-self-improvement-phase1`
- **Status:** Approved by user for spec + immediate implementation
- **Scope:** Phase 1 foundation only (structured signal capture, Postgres `JsonDocumentRepo` persistence, 5 pipeline hooks, `arp diagnose-runs` CLI, and `arp golden-set promote-overrides` CLI with `tune`/`holdout` split enforcement). Phase 2 (autonomous coding-agent skill, shadow replay diff CI, rubric-approval labeler) is explicitly out of scope here.

---

## 1. Problem & Goal

Running real multi-company FY2025 filings (BASF, Heidelberg Materials, Holcim, Air Liquide, Enel, Repsol) uncovered systemic failure modes across ingestion, retrieval, epistemic checks, climate math, and barrier scoring. Diagnosing them manually required ad-hoc scripts and inspection of raw outputs.

**Goal:** Give ARP v2 a permanent, zero-LLM, zero-migration feedback backbone across all extraction and scoring pipelines so every production run emits structured diagnostic signals and every ratified human review override can be promoted into versioned `tune`/`holdout` golden regression cases.

---

## 2. Architectural Invariants (Non-Negotiable)

1. **Strict `arch_guard.py --strict` compliance (0 layer violations, 0 cross-domain edges, 0 cycles):**
   - Pure signal models, `SignalSink` protocol, in-process `emit_signal()` / `capture_signals()`, and deterministic failure clustering live in **`backend/arp/platform/signals.py`** (`platform` layer — imports only stdlib + `pydantic`).
   - Postgres persistence lives in **`backend/arp/db/signal_store.py`** (`SHARED` legacy layer — imports `arp.db.json_document_repo` + `arp.platform.signals`).
   - Runtime registration happens in **`backend/arp/runtime/container.py`** (`wire()`), matching the exact `PostgresTraceRecorder` / `arp.platform.trace` composition-root pattern.
   - Without a registered Postgres sink (unit tests, offline tools), `emit_signal()` is a zero-overhead no-op unless wrapped in `capture_signals()`.
2. **Zero Alembic DDL migrations (`backend/migrations/` untouched):**
   - Signals are persisted in existing `app_documents` via `JsonDocumentRepo(dsn, namespace="pipeline_signals")`, keyed by `run_id` (or `"adhoc:<date>"` when no `run_id` is supplied) with atomic `update()` append and bounded per-doc capping (`max_signals_per_doc = 5000`).
3. **Zero PII / zero raw document dumps in signals:**
   - Signal `payload` stores only compact structured diagnostic metadata (page numbers, numeric scores, rule IDs, field keys, short reason codes, value deltas — never full filing text or raw user credentials).
4. **Never fail a production pipeline on telemetry errors:**
   - `emit_signal()` swallows sink I/O errors with a `logger.debug` / `logger.warning` fallback so telemetry can never abort PDF parsing, retrieval, checks, barrier scoring, or human review decisions.
5. **Strict `tune` / `holdout` isolation:**
   - `arp golden-set promote-overrides` assigns deterministic 70% `tune` / 30% `holdout` splits for newly added cases and **never** mutates the split of an existing case (preventing `holdout` leakage into `tune`).

---

## 3. Component Design & Atomic Acceptance Criteria

### 3.1 Platform Signal Protocol & Clustering (`backend/arp/platform/signals.py`)
- **`PipelineSignal` (Pydantic `BaseModel`, frozen):**
  - `stage: Literal["ingestion", "retrieval", "check", "domain", "review"]`
  - `signal_type: str` (canonical machine-readable token, e.g. `ocr_empty_page`, `decorative_photo_skipped`, `docling_fallback`, `low_rerank_score`, `zero_evidence_field`, `query_decomposed`, `modality_block_triggered`, `climate_math_warn`, `climate_math_critical`, `sector_fallback_used`, `unmapped_action_lever`, `unweighted_region_fallback`, `hitl_override`)
  - `severity: Literal["info", "warn", "error"] = "warn"`
  - `run_id: str = ""`
  - `company_id: str = ""`
  - `document_id: str = ""`
  - `field_key: str = ""`
  - `rule_id: str = ""`
  - `page: int | None = None`
  - `payload: dict[str, Any] = Field(default_factory=dict)`
  - `created_at: str` (UTC ISO-8601)
- **`SignalSink` (`Protocol`):** `record(signal: PipelineSignal) -> None`
- **Registry & Context:**
  - `register_signal_sink(sink: SignalSink) -> None`, `get_signal_sink() -> SignalSink`
  - `emit_signal(...) -> PipelineSignal` (dispatches to active context capture list if active AND registered sink; exceptions swallowed safely).
  - `capture_signals() -> Iterator[list[PipelineSignal]]` context manager for deterministic tests and batch inspection.
  - `signal_context(run_id=..., company_id=..., document_id=...)` `ContextVar`-backed context manager so deep pipeline calls (e.g. `classify_pdf_page`, `find_evidence`, `check_boolean_modality`) inherit active `run_id` / `company_id` / `document_id` without changing existing public function signatures.
- **Deterministic Diagnostic Clustering:**
  - `FailureCluster` & `DiagnosticReport` Pydantic models.
  - `diagnose_signals(signals: Sequence[PipelineSignal], *, min_companies: int = 3, min_occurrences: int = 3, min_override_rate: float = 0.15) -> DiagnosticReport`
  - Groups actionable signals (excluding purely informational `severity == "info"` unless specifically matched) by `(stage, signal_type, field_key or rule_id)`.
  - Computes `occurrences`, `unique_companies`, `unique_runs`, `override_rate` (when `hitl_override` pairs with field runs or total signals for that field), `recommended_fix_layer` (`"parser" | "retrieval" | "check" | "domain_pack" | "prompt"`), and compact `sample_traces` (up to 5 `(run_id, company_id, document_id, page, rule_id)` tuples).
  - Flags a cluster as `systemic = True` when `unique_companies >= min_companies`, OR `occurrences >= min_occurrences` (for single-document high-waste anomalies like 23 empty OCR pages), OR (`signal_type == "hitl_override"` and `override_rate >= min_override_rate`).
  - Ranks systemic clusters first by `(severity_weight, unique_companies, occurrences)` descending.
  - `format_diagnostic_markdown(report: DiagnosticReport) -> str` renders a clean Markdown triage table.

**Acceptance Criteria:**
- `AC-SI-1`: `emit_signal()` is a zero-error no-op when no sink is registered and records signals when inside `capture_signals()`.
- `AC-SI-2`: A failing sink never raises out of `emit_signal()`.
- `AC-SI-3`: `signal_context(...)` propagates `run_id`, `company_id`, `document_id` into nested calls and restores prior context cleanly on exit.
- `AC-SI-4`: `diagnose_signals()` deterministically clusters signals, filters noise below thresholds, assigns the correct `recommended_fix_layer`, and ranks systemic failure modes reproducibly.

### 3.2 Postgres Signal Store (`backend/arp/db/signal_store.py`) & Runtime Wiring (`backend/arp/runtime/container.py`)
- `PostgresSignalStore`:
  - Backed by `JsonDocumentRepo(dsn, namespace="pipeline_signals")` (lazy DSN resolution from `get_settings()` when `dsn=None`, returning cleanly as no-op if DSN is unset).
  - `record(signal: PipelineSignal)`: atomically appends `signal.model_dump(mode="json")` to `doc_key = signal.run_id or f"adhoc:{signal.created_at[:10]}"`, keeping `updated_at` and enforcing a cap of `5000` signals per document key.
  - `list_signals(*, run_id: str | None = None, last_runs: int = 20) -> list[PipelineSignal]`: loads signals for a specific `run_id` or the most recent `last_runs` document keys ordered by `updated_at` descending.
- `arp.runtime.container.wire()` calls `register_signal_sink(PostgresSignalStore())`.

**Acceptance Criteria:**
- `AC-SI-5`: `PostgresSignalStore` round-trips `PipelineSignal` records through Postgres `app_documents` (`namespace="pipeline_signals"`) with zero schema migrations.
- `AC-SI-6`: `list_signals(last_runs=N)` returns only the `N` most recently updated run buckets; `list_signals(run_id=X)` returns only run `X`.
- `AC-SI-7`: `wire()` registers `PostgresSignalStore` idempotently alongside `PostgresTraceRecorder`.

### 3.3 Five Non-Invasive Pipeline Hooks
1. **Ingestion** (`backend/arp/ingestion/local_files.py`):
   - In `_extract_pdf_text_hybrid`:
     - Emit `decorative_photo_skipped` (`severity="info"`) when decorative full-bleed photos are skipped (batched per doc with count & pages).
     - Emit `ocr_empty_page` (`severity="warn"`) for every `scanned` page whose post-OCR text has `< 20` non-whitespace chars.
     - Emit `docling_fallback` (`severity="warn"`) for pages in `fallback_pages`.
2. **Retrieval** (`backend/arp/retrieval/evidence.py`):
   - In `find_evidence`:
     - Emit `zero_evidence_field` (`severity="warn"`) when `len(passages) == 0`.
     - Emit `low_rerank_score` (`severity="warn"`) when `"rerank"` ran and the top passage has `scores.rerank is not None and scores.rerank < 0.0`.
   - In `_dedup_queries`:
     - Emit `query_decomposed` (`severity="info"`) when `decompose_long_query` expands a long query into `> 1` atomic sub-queries.
3. **Checks & Climate Math** (`backend/arp/checks/modality.py`, `backend/arp/checks/climate_math.py`):
   - In `check_boolean_modality`: emit `modality_block_triggered` (`severity="warn"`, `rule_id="modality.negation_contradiction"`) when `all_negation` fails (`BLOCK`).
   - In `run_climate_math_checks`: emit `climate_math_warn` (`severity="warn"`) or `climate_math_critical` (`severity="error"`) for each non-`PASS` `MathFinding` (`rule_id=finding.rule_id`).
4. **Transition Barrier Engine** (`backend/arp/domains/transition/engine/feasibility.py`):
   - In `normalize_sector_for_pack`: emit `sector_fallback_used` (`severity="warn"`) when an input sector does not match a native pack sector or alias and falls back, or when a lever falls back to the first pack sector.
   - In `_map_single_lever`: emit `unmapped_action_lever` (`severity="warn"`) when `not scored_pillars`.
   - In `_material_regions_and_weights`: emit `unweighted_region_fallback` (`severity="info"`) when `len(regions) > 1` and `not entity_weights`.
5. **Human Review Overrides** (`backend/arp/review/decide.py`):
   - In `_run_post_decision_hooks`: whenever `req.decision` (or `after.effective["decision"]`) is `"correct"` or `"reject"`, emit `hitl_override` (`severity="warn"`, `run_id=run_id`, `field_key=field_id`, payload containing `decision`, `reason_code`, `step`, `is_final`, `old_value`, `new_value`, `citation_doc_id`, `citation_page`).

**Acceptance Criteria:**
- `AC-SI-8`: Each of the 5 pipeline boundaries emits its expected typed `PipelineSignal` under realistic trigger inputs without breaking any existing test or signature.

### 3.4 Diagnostic CLI (`backend/arp/cli/diagnose.py` registered in `backend/arp/cli/__init__.py`)
- Command: **`arp diagnose-runs`**
  - `--last INT` (default `20`): number of most recent runs to analyze.
  - `--run-id STR` (optional): restrict analysis to a single run.
  - `--min-companies INT` (default `3`): minimum unique companies for systemic clustering.
  - `--min-occurrences INT` (default `3`): minimum occurrences for systemic clustering.
  - `--min-override-rate FLOAT` (default `0.15`): minimum HITL override rate for systemic clustering.
  - `--format [md|json]` (default `md`): output format.
  - `--out PATH` (optional): write report to file in addition to stdout.

**Acceptance Criteria:**
- `AC-SI-9`: `arp diagnose-runs` reads from `PostgresSignalStore`, runs `diagnose_signals()`, and outputs valid JSON (`--format json`) or Markdown (`--format md`), optionally writing `--out`.

### 3.5 Golden-Set Override Promoter (`backend/arp/golden_set/promote.py` + `arp golden-set promote-overrides`)
- Pure promoter function `promote_overrides(...)` + `PromotedGoldenCase` / `PromotedGoldenDataset` Pydantic models in `backend/arp/golden_set/promote.py`:
  - Extracts ratified final decisions (`FINAL_STATES`) from a run using `arp.golden_set.export.final_decisions`.
  - By default includes overrides (`DecisionKind.CORRECT`, or `DecisionKind.REJECT` with `DecisionReason.NOT_DISCLOSED`); optional `include_approved=True` also exports ratified `APPROVE` items.
  - Preserves grounded citation metadata (`doc_id`, `page`, `span_text`) from `correction_citation` or the underlying extracted field when available.
  - Merges into an existing golden-set JSON file (if present), deduplicating by `(company_id, field_id, period_end)`:
    - If a key already exists, updates expected value/citation/source_run_id **while preserving its existing `split` (`"tune"` or `"holdout"`) unchanged**.
    - If a key is new, assigns deterministic split via SHA-256 of `(company_id, field_id, period_end)` using `holdout_ratio = 0.30` (70% `tune` / 30% `holdout`).
- CLI command in `backend/arp/cli/golden_set.py`:
  - **`arp golden-set promote-overrides`** (`--run-id`, `--out`, `--holdout-ratio` default `0.30`, `--include-approved` flag).

**Acceptance Criteria:**
- `AC-SI-10`: Only final (`FINAL_STATES`) decisions are promoted; pending first-reviews and escalations are excluded.
- `AC-SI-11`: Re-running promotion deduplicates by `(company_id, field_id, period_end)` and **never** changes an existing case's `split` (holdout immutability).
- `AC-SI-12`: Newly promoted cases deterministically achieve ~70/30 `tune`/`holdout` split across company/field keys.

---

## 4. Verification Plan

| Gate | Command | Pass Criterion |
|---|---|---|
| Phase 1 unit + Postgres integration tests | `pytest -q tests/test_self_improvement_phase1.py` | 100% pass (covers `AC-SI-1`..`AC-SI-12`) |
| PR 1–5 combined regression | `pytest -q tests/test_hybrid_pdf_parser.py tests/test_chunking_financial_retrieval.py tests/test_grounding_climate_math.py tests/test_transition_pipeline_v2_engine.py tests/test_pr5_empirical_hardening.py` | 47/47 pass |
| Review & golden-set regression | `pytest -q tests/test_golden_set*.py tests/test_review_decide*.py` (all matching existing tests) | 100% pass |
| Golden eval CLI | `arp golden-set transition-plan --cases backend/tests/golden/transition_plan/basf_hm_2025_cases.json` | `accuracy=1.0, recall_at_3=1.0, grounding=1.0, passed=true` |
| Static & architecture gates | `ruff check`, `vulture --min-confidence 80`, `python3 .github/scripts/arch_guard.py --strict`, `export_openapi.py --check`, `state_model_mutants.py --stale` | 0 errors, 0 dead code, 0 layer violations/cycles, 0 drift, all state models `in sync` |
| Zero migrations | `git diff --name-only origin/main -- backend/migrations/` | Empty |
