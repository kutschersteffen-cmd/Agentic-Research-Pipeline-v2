# Transition Pipeline v2: Hybrid CPU PDF Ingestion, Climate Grounding & Unified Multi-Topic Transition Intel Assessment

Status: Approved 2026-12-12 (Approval A, spec SHA `518e8037`)
Slug: `transition-pipeline-v2`
Base integration branch: `integration/transition-pipeline-v2` (branched off `origin/main` at `2a0193a`)
Risk: `risk:normal` (Slices 1–3), `risk:high` (Slice 4 — scoring calculations, barrier governance, and cross-workspace UI)
Slices: 4 sequential PRs merged into `integration/transition-pipeline-v2` before downstream agent review & merge into `main`

## In two sentences

Research analysts and stewardship reviewers using **Argus**, **Transition Intel**, **Data Hub**, and **StewardIQ** get a page-level hybrid PDF parser (routing prose pages through PyMuPDF4LLM and table/scanned pages through Docling), upgraded financial/ESRS/ontology retrieval, epistemic modality and climate-accounting math checks, and a generalized multi-topic Plan Credibility, 4-Pillar Barrier, Lever Feasibility, and Barrier-Overlay Scoring Engine owned exclusively by `arp.domains.transition`. From any completed Argus run using a Transition Plan schema, an analyst can apply Transition Intel’s scoring and barrier logic to a specific company and inspect every component score, mapped barrier, math audit check, and the barrier-capped overall score on **one canonical cross-workspace screen** (`#/transition/company/<ref>`) linked from every workspace.

## Basis & Source Repositories

- **Target repository:** `kutschersteffen-cmd/Agentic-Research-Pipeline-v2` (`origin/main` `2a0193a`), following `.claude/CLAUDE.md` modular-monolith rules (`arch_guard.py --strict`), `docs/CODE_STYLE.md`, and Linear Marine/Schneeweiß tokens (`--arp-*`, `DESIGN.md`).
- **Source 1 (Slices 1–3 + Barrier Cap & Golden Eval):** `kutschersteffen-cmd/filing-rag-pipeline` (`main` `02e89b0`).
- **Source 2 (Slice 4 Multi-Topic Engine, 4-Pillar Barriers, Feasibility & Linear UI design):** `kutschersteffen-cmd/topic-assessment-engine` (`main`; note `EntityDetailView.tsx` and `ScoringConfigView.tsx` are design sources ported into ARPv2’s existing `CompanyTransition.tsx` and `ScorecardBuilder.tsx`, not existing ARPv2 files).

## Goals

1. **Slice 1 (PR 1 — Hybrid CPU PDF Parser):** Route text-only PDF pages to `pymupdf4llm` (`use_layout(False)`, `table_strategy=None`) and table/scanned pages to `docling` (`TableFormerMode.FAST` on CPU, `ACCURATE` on CUDA) with per-page OCR (`empty`/`scanned`/`table_heavy`/`text_only`), 8-page micro-batching, per-page atomic checkpoints, isolated single-page fallback, and proactive `chart_pages` detection wired into `vision_check.py`.
2. **Slice 2 (PR 2 — Chunking & Financial/Ontology Retrieval):** Reject DAX-40 KPI callouts, long sentence headings, and `#`-prefixed pipe headers in `outline.py`; stitch multi-page Docling tables across bottom-of-page footnotes; bind page footnotes to chunk ranking text; extract statutory ESRS tags for additive RRF boosting; add `financial_tokenize` and bidirectional UK↔US ESG normalization; wire `transition_ontology.yaml` 64-indicator multi-query RRF and caller-supplied `EvidenceRequest.synonyms`; add `minilm-en` English CPU cross-encoder reranker option.
3. **Slice 3 (PR 3 — Epistemic Modality Guard, Climate Math Checks & Golden Eval):** Add Layer-2 boolean epistemic modality/negation checks (`modality.negation_contradiction`, `modality.aspiration_only_walk`); add 5 deterministic climate-accounting cross-reconciliation checks (`MATH_SCOPE_ADD_01`, `MATH_TAX_REV_02`, `MATH_TAX_CAPEX_04`, `MATH_ICP_ETS_07`, `MATH_SCALE_UNIT_08`); add Markdown/XLSX table-cell fallback (`extract_markdown_table_spans`); add the 16-case BASF SE & Heidelberg Materials AG FY2025 golden evaluation suite and CLI command.
4. **Slice 4 (PR 4 — Transition Intel Multi-Topic Engine, Argus Trigger & One Cross-Workspace Screen):**
   - Host all multi-topic Plan Credibility, 4-Pillar Barrier (`Regulation`, `Technology`, `Demand`, `Economics`), Lever × Barrier Feasibility, Assumption-vs-Reality Gap, and deterministic **Barrier Overlay Cap** logic strictly inside `arp.domains.transition` (exposed via `arp.domains.transition.public`), persisted in Postgres `app_documents` (`JsonDocumentRepo`) with four-eyes `approver` RBAC.
   - Hydrate Argus-extracted facts (64 indicators, CapEx, stated actions grouped by `basis`, operating regions, delivery KPIs) directly into Transition Intel via `argus_to_assessment_plan`, fixing the hardcoded `"levers": []` gap in `argus_values.py`.
   - Add per-company **"Apply Transition Intel Assessment"** (plus `Include unreviewed values` toggle) in `ArgusResults.tsx`, bridged via a decoupled API router (`argus_transition_bridge.py`).
   - Evolve `#/transition/company/<ref>` (`CompanyTransition.tsx`) into **one canonical cross-workspace screen** linked from Transition Intel, Argus, Data Hub (`Company.tsx`), and StewardIQ (`#/stewardship/workbench`, `#/issuerWarRoom/<company_uuid>`), showing the overall score waterfall, 3×3 Credibility × Feasibility conclusion, 4-pillar barrier tiles, 5 Credibility dimensions, lever × barrier mapping, assumption gaps, 64 indicators, math audits, and live `ScoringConfig` preview on `#/transition/scorecard`.

## Non-Goals / Exclusions

- **No Alembic DDL migrations:** Zero files added or changed under `backend/migrations/`. New persistent documents use existing Postgres `app_documents` (`JsonDocumentRepo`); parser telemetry uses the existing `parse_report` JSON column in `parsed_content`.
- **No duplicate ingestion/extraction/agent loops or FAISS:** Do not add `faiss*` to `backend/pyproject.toml`; do not port `topic-assessment-engine`’s standalone `ingestion.py`, `retrieval.py`, `agent_loop.py`, `WorkbenchView.tsx`, or in-memory `WorkspaceStore`.
- **No direct commits or merges to `main`:** All PRs merge into `integration/transition-pipeline-v2`; downstream review & merge into `main` is performed separately.
- **No regression of existing ARPv2 capabilities:** Non-PDF parsers (HTML, ESEF, DOCX, TXT, XLSX), `keywords_de.py`, L1–L5 checks, `GET .../barriers/matrix`, `GET .../indicators` (`nature_tnfd` returns `[]`), default `GET .../assessments/{aid}/export.csv`, existing `COMPANY_TABS` `?tab=` deep links, and `ScorecardBuilder`’s `Save draft` / `Reset to template` controls remain intact.

---

## Architecture & Exact Implementation Specification

### Slice 1 (PR 1): Hybrid CPU PDF Parser (`risk:normal`)

- **Dependencies (`backend/pyproject.toml`):** Add `"pymupdf>=1.25,<2.0"` and `"pymupdf4llm>=0.2,<3.0"` strictly to `[project.optional-dependencies].parsing` (never core `[project].dependencies`). Import both lazily; when unavailable, fall back cleanly to pure Docling (or `pypdf` if Docling is unavailable).
- **Settings (`backend/arp/config.py`):**
  - `pdf_hybrid_routing_enabled: bool = True`
  - `pdf_hybrid_preset: Literal["high_recall", "balanced"] = "high_recall"`
    - `high_recall`: `numeric_density_threshold=0.18`, `min_numeric_tokens=8`, `min_aligned_rows=5`, `min_vector_lines=5`
    - `balanced`: `numeric_density_threshold=0.25`, `min_numeric_tokens=12`, `min_aligned_rows=7`, `min_vector_lines=8`
  - `docling_tableformer_mode: Literal["auto", "fast", "accurate"] = "auto"` (`auto` resolves to `"fast"` when active device is `"cpu"`, `"accurate"` when `"cuda"`)
  - `docling_batch_pages: int = Field(default=8, ge=1, le=64)`
  - `docling_page_checkpoint_dir: Path | None = None` (defaults to `document_store_dir / "parse_checkpoints"`)
  - `docling_keep_checkpoints: bool = False` (when `False`, completed per-page checkpoints are removed after full document parse succeeds; when `True`, checkpoints are preserved on disk)
- **Page classification & fast path (`backend/arp/ingestion/pdf_router.py`):**
  - `classify_pdf_page(page, cfg) -> PageRoute` evaluates each 1-indexed page with strict precedence:
    1. `empty`: `char_count < 20` and `image_coverage < 0.05`
    2. `scanned`: `char_count < 20` and `image_coverage >= 0.05`
    3. `table_heavy`: `(numeric_density >= cfg.numeric_density_threshold and numeric_tokens >= cfg.min_numeric_tokens)` or `aligned_rows >= cfg.min_aligned_rows` or `vector_lines >= cfg.min_vector_lines`
    4. `text_only`: otherwise
  - Orthogonal `chart_candidate: bool`: `True` iff `vector_lines >= 25` and `char_count < 300` and text matches `(?i)(bridge|waterfall|chart|pathway|trajectory|emissions|capex|mtco2|ktco2|tco2|%)`.
  - `extract_fast_pages(pdf_path, page_indices) -> dict[int, str]` calls `pymupdf4llm.use_layout(False)` and extracts requested 1-indexed pages with `table_strategy=None, ignore_images=True, ignore_graphics=True`.
- **Parser versioning & compute compatibility (`backend/arp/ingestion/local_files.py`, `backend/arp/compute/server.py`):**
  - Bump `_PARSER_LOGIC_VERSION = 4`.
  - Split version helpers (no argument-less `lru_cache` over settings):
    - `_remote_parser_version() -> str`: `logic=4|docling=...|docling-core=...|trafilatura=...|openpyxl=...` — sent in `X-ARP-Parser-Version` to `compute/server.py` and checked by `compute/server.py` so a CPU backend calling a CUDA `arp-parse` service never fails with HTTP `409`.
    - `parser_version() -> str`: appends `|hybrid=<preset>|tf=<fast|accurate>` when `pdf_hybrid_routing_enabled=True` (and `pymupdf4llm` is available) or `|hybrid=off` when `pdf_hybrid_routing_enabled=False`, plus `|pdf=pypdf` on plain fallback.
- **Micro-batching, checkpoints, single-page fallback & canonical `parse_report` (`local_files.py`, `schemas/common.py`, `retrieval/index.py`, `extraction/vision_check.py`):**
  - When `pdf_hybrid_routing_enabled=True` and `pymupdf`/`pymupdf4llm` are installed, `_extract_pdf_text_local`:
    1. Classifies every page; extracts `text_only` via `extract_fast_pages` and `empty` as `""`.
    2. Converts `table_heavy` pages (`ocr=False`) and `scanned` pages (`ocr=True`) in `docling_batch_pages` micro-batches using `_docling_converter(ocr, tf_mode)` (`TableFormerMode.FAST` or `ACCURATE`).
    3. Writes an atomic JSON checkpoint per completed page at `<checkpoint_dir>/<file_sha256>_<cfg_hash12>_p<page_no>.json` (`cfg_hash12 = sha256(f"{preset}:{tf_mode}:{ocr}")[:12]`); on re-run, loads valid checkpoints and records those 1-indexed pages in `resumed_pages`. Checkpoints remain on disk while a parse is incomplete and are removed after full completion iff `settings.docling_keep_checkpoints` is `False`.
    4. If a multi-page Docling batch raises an exception, retries each page in that batch individually in Docling; falls back to single-page `pymupdf4llm` only for the page(s) that still raise, recording their 1-indexed numbers in `fallback_pages`.
  - Canonical `parse_report["routing"]` (present on hybrid PDF parses; `None` when `pdf_hybrid_routing_enabled=False`):
    `{"preset": str, "tableformer_mode": "fast"|"accurate", "text_only": int, "table_heavy": int, "scanned": int, "empty": int, "scanned_pages": list[int], "empty_pages": list[int], "fallback_pages": list[int], "resumed_pages": list[int], "chart_pages": list[int]}`.
  - Add `chart_pages: list[int] = Field(default_factory=list)` to `SourceDocument` (`schemas/common.py`), hydrated from `parse_report["routing"]["chart_pages"]` in `LocalFileDocumentSource._parse_and_identify` (both cached and uncached paths) and `arp/retrieval/index.py::_load`.
  - Add `chart_candidate_pages(doc: SourceDocument) -> list[int]` and `async def read_chart_pages(company_name: str, field: FieldDefinition, ef: ExtractedField, doc: SourceDocument, pages: list[int], llm: LLMClient) -> tuple[ExtractedField, LLMUsage | None]` in `backend/arp/extraction/vision_check.py`. When `vision_fallback_enabled=True` and a numeric field (`NUMBER`, `CURRENCY_AMOUNT`, `PERCENTAGE`) finishes with `ValueState.NOT_FOUND`, `field_graph.py` iterates PDF documents in `documents_by_id` with non-empty `doc.chart_pages` (sorted by `doc_id`) and calls `read_chart_pages` on `chart_candidate_pages(doc)[:3]`. On the first page where `reading.found` is `True` and `reading.figure_text` parses to a finite float, `read_chart_pages` returns an updated `ExtractedField` with `value=<parsed float>`, `raw_value_text=reading.figure_text`, `value_state=ValueState.FOUND`, an appended `Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=reading.figure_text, page=page, grounded=False)`, `ReasonCode.NOT_GROUNDED` in `review_reasons` (human review required), and `"Read {reading.figure_text!r} from chart page {page} (vision check)."` appended to `verifier_notes`.

### Slice 2 (PR 2): Chunking Hygiene & Financial/Ontology Retrieval (`risk:normal`)

- **Dependencies & package data (`backend/pyproject.toml`):**
  - Add `"pyyaml>=6.0,<7.0"` to `[project].dependencies`.
  - Update `[tool.setuptools.package-data]` to `"arp.presets" = ["data/*.json", "data/*.yaml"]` and `"arp.domains.transition" = ["packs/*.yaml"]`.
- **Heading hygiene (`backend/arp/ingestion/outline.py`):**
  - Before accepting an `_MD_HEADING` match: strip HTML tags (`<[^>]+>`), collapse whitespace, and reject if empty, matches pure KPI/number pattern `^[\d€$£¥.,%+\-–—\s]+$`, contains `|` (pipe running header), or `len(cleaned) >= 80` and ends with `[.!?]`.
- **Multi-page table stitching & footnote binding (`local_files.py`, `retrieval/sections.py`, `retrieval/index_text.py`, `retrieval/index.py`):**
  - In `table_spans_from_docling`, stitch consecutive `TableSpan`s separated by a page break (and at most 3 intervening footnote lines matching `^\s*(?:\d+[.)]|[*†‡])\s+`) when `abs(cols_a - cols_b) <= 1`, keeping table 1’s `caption`, `unit_note`, and column labels while extending `char_end` and `cells`.
  - Add `extract_page_footnotes(page_text: str) -> dict[str, str]` scanning the last 10 non-empty lines of a page for `^\s*(\d+[.)]|[*†‡])\s+(.+)`. Bind a page’s footnotes whose marker appears in `chunk.text` (or all footnotes on the page for a table chunk) into `index_text.py` (when `context_headers_enabled=True`) and `sections.py::embedded_string` (when `index.py` embeds chunks). Never mutate `chunk.text`, `char_start`, or `char_end`.
  - Bump `CHUNKER_VERSION = "2"` in `backend/arp/retrieval/sections.py`.
- **Statutory ESRS tag extraction (`backend/arp/retrieval/sections.py`):**
  - `extract_esrs_refs(text: str) -> list[str]` matches `(?:ESRS\s+)?(E[1-5]|S[1-4]|G1|GOV|SBM|IRO)(?:[-–](\d+))?` (normalizing `E1-6` → `"ESRS E1-6"`, `GOV-3` → `"ESRS GOV-3"`) and `EU\s+Taxonomy` (normalizing to `"EU Taxonomy"`), returning unique tags in first-appearance order.
  - Appended as `Refs: ...` in `index_text.py` and computed at query time in `evidence.py` (no DB DDL).
- **Financial tokenization, UK↔US normalization, synonyms & multi-query RRF (`backend/arp/retrieval/financial_tokens.py`, `index_cache.py`, `evidence.py`, `presets/transition_plan.py`):**
  - `financial_tokenize(text: str) -> list[str]` places hyphenated alphanumeric tokens first (`[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)+` so `10-K` → `"10-k"`, `E1-4` → `"e1-4"`), preserves currencies (`€1,250.5m`), signed/bracketed percentages & figures (`-12.4%`, `(450)`), and temperatures (`1.5°C` → `"1.5°c"`), and applies canonical UK→US normalization (`decarbonisation`→`decarbonization`, `programme`→`program`, `organisation`→`organization`, `analyse`→`analyze`, `labelled`→`labeled`, `net-zero`→`net zero`).
  - `BM25Index` (`index_cache.py`) uses `financial_tokenize` directly.
  - Postgres `evidence.py`: `_tsquery` sanitizes tokens for Postgres `to_tsquery("simple", ...)` (alphanumeric words and hyphen-split phrase expressions, never unescaped punctuation) and expands UK↔US pairs **bidirectionally** (`decarbonisation | decarbonization`) plus any caller-supplied `req.synonyms` so raw Postgres `tsv` matches without DDL; `_bm25` scores fetched rows with `financial_tokenize`.
  - Extend `EvidenceRequest` (`evidence.py`) with `queries: list[str] = []`, `esrs_refs: list[str] = []`, and `synonyms: dict[str, list[str]] = {}` (keeping `arp.retrieval` strictly decoupled from `arp.domains.transition` per `arch_guard.py`). When `queries` is non-empty, retrieve and rank `[req.query, *req.queries]` (deduplicated) and fuse via RRF (`k=60`). When `esrs_refs` is non-empty and `profile != "fulltext"`, add `+0.015` to `scores.rrf` for any chunk whose `extract_esrs_refs(row.text)` intersects `req.esrs_refs`. When `synonyms` is non-empty, any key occurring in `req.query` or `req.keywords` expands its synonym phrases into `_tsquery` and `_term_weights`.
  - Bundle `backend/arp/presets/data/transition_ontology.yaml` (64 indicators × declarative `queries` + `esrs_refs`) and attach `search_queries: list[str] = []` and `esrs_refs: list[str] = []` to `FieldDefinition` (`schemas/datapoints.py`), passed into `EvidenceRequest` by `field_graph.py`.
- **Fast English CPU Cross-Encoder (`backend/arp/config.py`, `backend/arp/models/registry.json`, `backend/arp/models/allowed.txt`, `retrieval/rerank.py`, `retrieval/evidence.py`):**
  - Update `Settings.rerank_model` to `Literal["auto", "cross-encoder", "minilm-en", "colbert"] = "cross-encoder"` (default preserved).
  - Register `"rerank_minilm_en"` (`capability: "rerank"`, `hf_id: "cross-encoder/ms-marco-MiniLM-L-6-v2"`, `revision: "main"`) in `backend/arp/models/registry.json` and add `cross-encoder/ms-marco-MiniLM-L-6-v2` to `backend/arp/models/allowed.txt`.
  - Add public `resolve_rerank_model(model: str, language: str | None = None) -> str` in `rerank.py`: returns `"minilm-en"` when `model == "minilm-en"` or (`model == "auto"` and `not compute_client.models_configured()` and `language == "en"`), else `"cross-encoder"` (or `"colbert"`).
  - Add `language: str | None = None` to `rerank.rerank(...)`, store resolved model key in optional `meta_out: dict | None = None` (`meta_out["model"]`), and route `evidence.py::_rerank` through `rerank.rerank(...)`.

### Slice 3 (PR 3): Epistemic Modality Guard, Climate Math Checks & Golden Eval (`risk:normal`)

- **Epistemic Modality & Negation Check (`backend/arp/checks/modality.py`, registered in Layer 2 of `backend/arp/checks/__init__.py`):**
  - Add optional `indicator_kind: Literal["walk", "talk"] | None = None` to `FieldDefinition` (`schemas/datapoints.py`), populated by `presets/transition_plan.py` from `indicators.json`.
  - `classify_modality(quote: str) -> Literal["COMMITMENT", "HISTORICAL_FACT", "ASPIRATION", "CONDITIONAL", "NEGATION", "NEUTRAL"]`.
  - `check_boolean_modality(spec, field, ctx)` (Layer 2): applies when `spec.data_type == FieldDataType.BOOLEAN`, `field.value is True`, and grounded citations exist:
    - All grounded citations `NEGATION` → `CheckResult(check_id="modality.negation_contradiction", layer=2, outcome=CheckOutcome.FAIL, severity=Severity.BLOCK)`.
    - `spec.indicator_kind == "walk"` and all grounded citations `ASPIRATION` → `CheckResult(check_id="modality.aspiration_only_walk", layer=2, outcome=CheckOutcome.FAIL, severity=Severity.WARN)`.
    - Otherwise `CheckOutcome.PASS` (or `NOT_APPLICABLE` when not `True`/ungrounded).
- **Climate-Accounting Math Checks (`backend/arp/checks/climate_math.py`):**
  - Typed input `ClimateFinancialFacts` and output `MathFinding(rule_id: str, severity: Literal["PASS", "WARN", "CRITICAL"], detail: str, ratio: float | None = None)` (`ratio` rounded to 1 decimal).
  - Rules implemented by `run_climate_math_checks(facts: ClimateFinancialFacts) -> list[MathFinding]`:
    1. `MATH_SCOPE_ADD_01`: `rel_err = abs((scope1_mt + scope2_mt + scope3_mt) - total_ghg_mt) / total_ghg_mt` (`<= 0.02` `PASS`, `<= 0.10` `WARN`, `> 0.10` `CRITICAL`).
    2. `MATH_TAX_REV_02`: `rel_err = abs(taxonomy_turnover_denom_m - fs_revenue_m) / fs_revenue_m` (`<= 0.02` `PASS`, `<= 0.05` `WARN`, `> 0.05` `CRITICAL`).
    3. `MATH_TAX_CAPEX_04`: `ratio = round(mgmt_green_capex_m / taxonomy_aligned_capex_m, 1)` when `taxonomy_aligned_capex_m > 0` (`<= 3.0` `PASS`, `> 3.0` `WARN`).
    4. `MATH_ICP_ETS_07`: `20.0 <= icp_eur <= 300.0` → `PASS`, else `WARN`.
    5. `MATH_SCALE_UNIT_08`: checks numeric pairs `(scope1_summary, scope1_detail)`, `(fs_revenue_m, taxonomy_turnover_denom_m)`, `(fs_capex_m, taxonomy_capex_denom_m)`; if `500.0 <= max(a, b) / min(a, b) <= 2000.0` → `CRITICAL` (1000× unit slip), else `PASS`.
- **Markdown & XLSX Table-Cell Fallback (`backend/arp/ingestion/markdown_tables.py`):**
  - `extract_markdown_table_spans(text: str) -> list[TableSpan]` extracts `TableSpan` + `TableCell` (`row_label`, `col_label`, exact `char_start`/`char_end` in `text`) from both GFM Markdown pipe tables (`| ... |` + `|---|`) and `openpyxl` XLSX blocks (`## Sheet: <name>` followed by `a | b | c` rows with >=2 pipes/row, first data row as column headers). Called in `local_files.py` for HTML, XLSX, and `pymupdf4llm` fallback pages when Docling yields no spans.
- **BASF SE & Heidelberg Materials FY2025 Golden Eval (`backend/tests/golden/transition_plan/`, `backend/arp/cli/golden_set.py`):**
  - Store the 16 verified FY2025 cases at `backend/tests/golden/transition_plan/basf_hm_2025_cases.json` with self-contained page-excerpt fixtures under `backend/tests/golden/transition_plan/corpus/`.
  - Add CLI subcommand `arp golden-set transition-plan --cases <path> --min-accuracy <float> --min-recall3 <float> --min-grounding <float>` exiting `0` iff all three thresholds pass (and `1` otherwise), printing JSON summary metrics.

### Slice 4 (PR 4): Transition Intel Multi-Topic Engine, Argus Trigger & One Cross-Workspace Screen (`risk:high`)

#### 4A. Bounded-Context Engine & Exact Scoring Formulas (`backend/arp/domains/transition/`)
- **Topic Packs (`backend/arp/domains/transition/packs/`):**
  - `climate_transition.yaml` (`16` barrier indicators across `regulation`, `technology`, `demand`, `economics`: `PWR-*`, `STL-*`, `OGU-*`, `FIN-*`; `8` semantic registry metrics),
  - `nature_biodiversity.yaml` (`4` barrier indicators: `NAT-R1`, `NAT-T1`, `NAT-D1`, `NAT-E1`; `7` metrics),
  - `critical_minerals.yaml` (`4` barrier indicators: `MIN-R1`, `MIN-T1`, `MIN-D1`, `MIN-E1`; `6` metrics).
  - Extend `Theme` in `projects.py` to `Literal["climate_transition", "nature_tnfd", "critical_minerals", "custom"]` (`nature_tnfd` maps to `nature_biodiversity.yaml`; `GET .../indicators` on `nature_tnfd` continues returning `[]` per `2026-11-28` AC-4).
- **Pure Engines (`backend/arp/domains/transition/engine/{models,packs,plan_engine,barrier_engine,feasibility}.py`):**
  - **5 Graduated Credibility Dimensions (weights sum to 100):** `ambition` (25), `levers` (25), `resources` (20), `governance` (15), `delivery` (15) → `credibility_raw_score` (`0.0–100.0`, 1 decimal). When an issuer has only the 64 `transition_plan_indicators` preset extracted (no quantified targets/levers/CapEx yet), `raw_score` falls back deterministically to the 64-indicator binary Walk/Talk weighted score (`walk` weight `2.0`, `talk` weight `1.0`, `Yes=1`, `No=0`, expressed `0.0–100.0`).
  - **FX Normalization:** `EUR=1.0, USD=0.92, GBP=1.17, CHF=1.05, CNY=0.13` (unrecognized currency triggers `CON_CURRENCY_01` `WARNING`).
  - **Plan Consistency & Gating Rules:**
    - `CON_ABATEMENT_01` (`WARNING`): quantified lever impact `< 60%` of required near-term primary reduction.
    - `CON_CAPEX_02` (`CRITICAL` in high-emitting sectors, else `WARNING`): misaligned CapEx > aligned CapEx.
    - `CON_LOCKIN_01` (`CRITICAL`): horizon-prorated unmitigated locked-in exposure `> implied_budget` (`((latest_actual + target_end) / 2) * years_left`); `CON_LOCKIN_02` (`WARNING`): full-lifetime exposure `> implied_budget`.
    - `CON_PROG_01` (`WARNING`): base-year recalculated without reason; `CON_PROG_02` (`WARNING`): latest actual `>= baseline` with `<= 5` years left.
    - `CON_CREDIT_01` (`CRITICAL`): offsets counted toward gross target; `CON_CREDIT_02` (`WARNING`): removal permanence `< 50` years.
    - **Maturity Tiers:** `Advanced >= 75.0`, `Intermediate >= 45.0`, `Basic < 45.0`.
    - **Maturity Gates:** `GATE_01` (missing gross near-term primary target caps tier at `Basic`); `GATE_02` (any `CRITICAL` finding caps `Advanced` → `Intermediate`); `GOV_01` (missing board oversight, board approval, or `exec_remuneration_linked_pct < 5.0` caps `Advanced` → `Intermediate`).
  - **4-Pillar Barrier Engine (`barrier_engine.py`):**
    - Three-valued (`pass`/`fail`/`unknown`) over cited facts → `H` (`100.0`), `M` (`55.0`), `L` (`20.0`), `not_rated`, or `conflict` (disagreeing sources).
    - `staleness_days = 548` tracked independently from `confidence` (`high`/`medium`/`low`).
  - **Lever × 4-Pillar Feasibility & Assumption Gaps (`feasibility.py`):**
    - Lever readiness multipliers: `implemented=1.0`, `piloting_funded=0.80`, `piloting_unfunded=0.65`, `planned_funded=0.75`, `planned_unfunded=0.50`, `unverified=0.40`.
    - Pillar environment score: `0.65 * weighted_pillar_mean + 0.35 * min_pillar_score`; `effective_feasibility = env_score * readiness`.
    - Feasibility Tiers: `High >= 70.0`, `Moderate >= 45.0`, `Low < 45.0` (else `Unmapped`).
    - Assumption-vs-Reality Gap tolerance: `±15%` against live verified barrier fact (`optimistic_gap`, `aligned`, `conservative`, `unverified`).
    - **3×3 `conclusion_label` matrix:**
      - `("Advanced","High")`: `"Credible & Feasible"` | `("Advanced","Moderate")`: `"Credible — Execution Constrained"` | `("Advanced","Low")`: `"Credible — Structural Headwinds"`
      - `("Intermediate","High")`: `"Execution-Ready — Plan Gaps Remain"` | `("Intermediate","Moderate")`: `"Developing — Dual Credibility & Barrier Risk"` | `("Intermediate","Low")`: `"High Risk — Weak Plan Meets Hard Barriers"`
      - `("Basic","High")`: `"Laggard in Supportive Environment"` | `("Basic","Moderate")`: `"Early Stage — Unbacked Ambition"` | `("Basic","Low")`: `"Structurally Blocked / Uncredible"`
  - **Flag Penalty, Band Mapping & Deterministic Barrier Overlay Cap (configurable in `ScoringConfig`):**
    - Flag penalty defaults: `critical_flag_penalty: float = 10.0`, `warning_flag_penalty: float = 3.0`, `max_flag_penalty: float = 20.0`.
      - `flag_penalty = round(min(max_flag_penalty, critical_count * critical_flag_penalty + warning_count * warning_flag_penalty), 1)`
      - `post_penalty_score = round(max(0.0, raw_score - flag_penalty), 1)`
    - Barrier overlay cap defaults (`barrier_overlay_cap`): `enabled=True`, `severe_cap=55.0`, `moderate_cap=70.0`, `low_cap=100.0`, `severe_l_count_threshold=3`, `moderate_l_count_threshold=1`, `severe_low_exposure_pct=50.0`.
    - Let `l_count`, `m_count`, `h_count` be counts of distinct mapped lever barrier cells rated `L`, `M`, `H`, and `low_exp = impact_exposed_to_low_barriers_pct`.
    - If `enabled`:
      - If `l_count >= severe_l_count_threshold` or `low_exp >= severe_low_exposure_pct`: `barrier_cap = severe_cap`, `reason = "Severe barrier exposure"`
      - Else if `l_count >= moderate_l_count_threshold` or (`m_count > h_count` and `m_count >= 2`): `barrier_cap = moderate_cap`, `reason = "Moderate barrier exposure"`
      - Else: `barrier_cap = low_cap`, `reason = "Supportive barrier environment"`
      - `final_score = round(min(post_penalty_score, barrier_cap), 1)`; `capped_by_barriers = post_penalty_score > barrier_cap`.
    - If `not enabled`: `barrier_cap = None`, `capped_by_barriers = False`, `final_score = round(post_penalty_score, 1)`.
    - **Letter Rating & StewardIQ Grade:** Computed on `final_score` using the project’s active ratified `ScorecardDefinition` scale, falling back to `SCALES["7_band"]` (`backend/arp/domains/transition/scorecard/definition.py`: `AAA >= 85 -> A`, `AA >= 70 -> B`, `A >= 55 -> B`, `BBB >= 40 -> C`, `BB >= 25 -> D`, `B >= 10 -> E`, `CCC < 10 -> F`).

#### 4B. Persistence, Argus Hydration, Governance & API Contracts
- **Postgres JSONB Persistence (`JsonDocumentRepo` on `app_documents`):**
  - `ti_scoring_config` (key `<project_id>`), `ti_barrier_overlays` (key `<project_id>:<code_region>`), `ti_company_assessments` (key `<project_id>:<issuer_ref>`).
  - Existing `GET /api/transition-projects/{project_id}/barriers/matrix` (`overlays.py`) stays unchanged. The 4-pillar endpoints below use `ti_barrier_overlays` on top of the active Topic Pack, with strict four-eyes RBAC:
    - `GET /api/transition-projects/{project_id}/topic-pack` → active Topic Pack metadata, `semantic_registry`, `synonyms` (also exposed via `arp.domains.transition.public.topic_synonyms(project_id) -> dict[str, list[str]]` for callers to pass into `EvidenceRequest.synonyms`), and `agent_tool_schemas` (`build_topic_tool_schemas`).
    - `GET /api/transition-projects/{project_id}/barriers/four-pillar-matrix` → all 4-pillar cells (`regulation`, `technology`, `demand`, `economics`) with `rating`, `confidence`, `is_stale`, `status`, `proposed_rating`, `audit_count`.
    - `POST /api/transition-projects/{project_id}/barriers/{code}/{region}/propose` (role `analyst`; body `{proposed_rating: "H"|"M"|"L", rationale: str (min_length=3)}`; `200`, `404` unknown cell).
    - `POST /api/transition-projects/{project_id}/barriers/{code}/{region}/ratify` (role `approver`; body `{accept: bool = True}`):
      - Returns `403` if caller lacks `approver` role or `proposed_by == user.user_id`; returns `409` if no open proposal exists.
      - On `accept=True`: returns `200`, sets `rating = proposed_rating`, clears `proposed_rating = None`, sets `status = "ratified"`, appends 1 ratification entry to audit history.
      - On `accept=False`: returns `200`, keeps live `rating` unchanged, clears `proposed_rating = None`, restores `status` to `"ratified"` if a prior ratified override exists else `"bundled"`, and appends 1 rejection entry to audit history.
    - `GET/PUT /api/transition-projects/{project_id}/scoring-config` (`PUT` role `analyst`, `200`), `POST .../scoring-config/preview` (`200`), `POST .../scoring-config/reset` (role `analyst`, `200`).
- **Argus Fact Hydration (`backend/arp/domains/transition/argus_values.py`):**
  - Group `sch_transition_plan_actions` rows by any non-empty `basis` (including `"action:<doc_id>:<page>:<n>"` and plain slugs) into `levers[]` and hydrate all `OPERATES_FIELDS` into `operating_regions[]`.
  - Add `argus_to_assessment_plan(project_id, issuer_ref, *, run_id=None, include_unreviewed=False)` which reads accepted `CompanyFact` rows (and, when `include_unreviewed=True` with `run_id`, overlays pending facts from that run).
- **Single-Company Evaluation, Live Detail, Argus Bridge & Exports:**
  - `overall_score.provisional = bool(used_unreviewed_facts or coverage_pct < 50.0)`.
  - `POST /api/transition-projects/{project_id}/companies/{ref}/apply-assessment` (role `analyst`; body `{run_id: str | None = None, include_unreviewed: bool = False}` → `200`, `404` unknown company/run): runs `evaluate_company`, persists `{run_id, include_unreviewed, applied_at, applied_by, overall_score}` in `ti_company_assessments`, and returns enriched `company_detail`.
  - `GET /api/transition-projects/{project_id}/companies/{ref}/detail`: **always** evaluates `evaluate_company` live against current inputs/facts, ratified barriers, and `ti_scoring_config` (reading `ti_company_assessments` only for `last_applied`, stored `run_id`, and `include_unreviewed`), returning existing fields plus `overall_score` (`raw_score`, `flag_penalty`, `post_penalty_score`, `barrier_cap`, `final_score`, `capped_by_barriers`, `barrier_cap_reason`, `letter_rating`, `stewardiq_grade`, `maturity_tier`, `feasibility_score`, `feasibility_tier`, `binding_pillar`, `conclusion_label`, `conclusion_summary`, `recommended_actions`, `provisional`), `component_scores`, `pillar_feasibility`, `lever_assessments`, `assumption_gaps`, `math_audit_findings`, and `last_applied`.
  - Decoupled bridge router `backend/arp/api/routers/argus_transition_bridge.py` (mounted in `api/main.py`; `arp.argus` never imports `arp.domains.transition`):
    - `POST /api/argus/flows/{flow_id}/companies/{company_ref}/apply-transition-assessment` (role `analyst`; body `{project_id: str = "climate_transition", include_unreviewed: bool = False}`): returns `404` if flow/company missing, `422` if flow’s schema is not in `TRANSITION_PRESETS` or published Transition Intel presets, else `200` with `{issuer_ref, overall_score, canonical_href: "#/transition/company/<issuer_ref>?from=argus:<flow_id>"}`.
  - `GET /api/transition-projects/{project_id}/assessments/{assessment_id}/export.csv`:
    - Default (`?detail=standard`): **unchanged** (preserves `2026-11-28` AC-59 exact header).
    - `?detail=full`: appends exact columns `raw_score,barrier_cap,final_score,capped_by_barriers,feasibility_score,binding_pillar,conclusion_label,walk_pct,talk_pct,math_critical_count,math_warning_count` populated by `run_assessment` calling `evaluate_company`.
- **State Models (`backend/tests/state_models/`):**
  - Add `test_transition_barriers.py` (`TB1`..`TB5`) and `test_transition_apply.py` (`TA1`, `TA2`) with corresponding planted mutants in `backend/scripts/state_model_mutants.py`.

#### 4C. Frontend: Argus Trigger + One Canonical Cross-Workspace Screen (`frontend/src/`)
- **Argus (`frontend/src/pages/ArgusResults.tsx`):**
  - When `flow.schema_choice` is a Transition Plan schema and the flow is at step 5 (`flow.run_id` set):
    - Per company, render button **`Apply Transition Intel Assessment`** (and checkbox `Include unreviewed values` when `g.open > 0`).
    - On success, render inline badge showing `Final <score> · Cap <cap> · <conclusion_label>` and link **`Open full assessment →`** (`#/transition/company/<ref>?from=argus:<flow_id>`).
- **One Canonical Cross-Workspace Screen (`frontend/src/pages/transition/CompanyTransition.tsx`, `#/transition/company/<ref>`):**
  - Keep `ScreenHead` breadcrumbs strictly compliant with `2026-12-07-transition-intel-linear.md` (`Transition Intel / Plan Analysis / <company>`); when `?from=argus:<flow_id>`, `?from=company:<ref>`, or `?from=stewardiq` is present, render a compact return link (`Return to Argus` / `Return to Company` / `Return to StewardIQ`) inside `ScreenHead` `aside` alongside the company selector.
  - **Sticky Executive Header above tabs:** Overall Score waterfall (`Raw` → `Penalties` → `Barrier Cap` → **`Final Overall Score`**), Letter Rating, StewardIQ Grade, 3×3 Conclusion banner, `Provisional` badge (when `provisional=true`), **`Re-apply from latest Argus facts`** button, and 4-Pillar KPI strip (`Regulation`, `Technology`, `Demand`, `Economics` with `H`/`M`/`L` + `Binding` badge).
  - **Tabs (`COMPANY_TABS`):** Prepend `["overview", "Overview & Scoring"]` as default when `?tab=` is omitted, while keeping all 5 existing keys & labels verbatim (`walk-talk` / `Walk / Talk`, `capex` / `Capex & Pathway`, `redlines` / `Redlines, Flags & Barriers`, `actions` / `Actions × Tech Barriers`, `coverage` / `Coverage & Extraction`).
    - `overview`: 5 Plan Credibility dimension bars, Walk/Talk summary, Active Barrier Cap card, Deterministic Findings & Climate Math Audit findings.
    - `actions`: Lever × 4-Pillar Barrier table (clickable barrier buttons → `#/transition/pathways/cell/<code>/<region>`) + Company Assumptions vs. Verified Barrier Reality table.
- **Cross-Workspace Links (all pointing to `#/transition/company/<ref>`):**
  - **Data Hub (`frontend/src/pages/Company.tsx`, `#/companies/<ref>/facts`):** Render a compact Transition Summary card (Final Overall Score, Barrier Cap, Conclusion, 4-Pillar badges) + link **`Open full Transition Assessment →`** (`#/transition/company/<ref>?from=company:<ref>`), keeping the existing `Facts` table untouched.
  - **StewardIQ (`#/stewardship/workbench` and `#/issuerWarRoom/<company_uuid>`):**
    - On `#/stewardship/workbench` (`frontend/src/pages/steward/workbench.tsx`), wrap the existing `row.transition_grade` badge as an anchor linking to `#/transition/company/<issuer_ref>?from=stewardiq`.
    - Extend `GET /api/stewardship/issuers/{company_uuid}/warroom` (`backend/arp/api/routers/stewardship_war_room.py` and `WarRoom` in `backend/arp/schemas/war_room.py`) to include optional `transition_grade: str | None = None` and `transition_issuer_ref: str | None = None` (read via `arp.domains.transition.public.live_grades`), and render that clickable Transition Grade badge on `#/issuerWarRoom/<company_uuid>` (`frontend/src/features/stewardiq/IssuerWarRoom.tsx`) linking to `#/transition/company/<transition_issuer_ref>?from=stewardiq`.
  - **Transition Intel (`PlanAnalysis.tsx`, `ScorecardBuilder.tsx`, `PolicyPathways.tsx`):**
    - `PlanAnalysis.tsx` (`#/transition/plans`) adds `Final Score` and `Conclusion` columns.
    - `ScorecardBuilder.tsx` (`#/transition/scorecard`) keeps existing `Save draft` / `Reset to template` controls on the default tab untouched and adds an `Engine & Barrier Cap` tab hosting live `ScoringConfig` preview + Barrier Cap toggles.
    - `PolicyPathways.tsx` (`#/transition/pathways`) renders the 4-pillar barrier matrix from `GET .../barriers/four-pillar-matrix` with pillar filter pills (`All`, `Regulation`, `Technology`, `Demand`, `Economics`). Clicking any cell opens `CellWorkbench` (`#/transition/pathways/cell/<code>/<region>`), which loads the cell from `four-pillar-matrix` (falling back to legacy `barriers/matrix` if absent) and hosts the `Propose` (`POST .../barriers/{code}/{region}/propose`) and `Ratify` (`POST .../barriers/{code}/{region}/ratify`) controls. `analysis.py::company_detail` overlays ratified `ti_barrier_overlays` ratings onto `d.barrier_exposure` for matching `(code, region)` cells so ratifying a shared cell in `CellWorkbench` immediately updates `d.barrier_exposure` (preserving `2026-11-28` AC-68–70).
- **Design compliance:** Strictly `--arp-*` CSS custom properties; zero hex, `rgb(`, `hsl(`, or `oklch(` literals in added/changed `.tsx`/`.css` lines.

---

## Delivery Slices, Risk & Playbook Verification Controls (V1–V8)

| Slice / PR | Branch | Target | Risk | Acceptance Rows | Forecast Execution Budget |
|---|---|---|---|---|---|
| PR 0 (Spec) | `docs/spec-transition-pipeline-v2` | `integration/transition-pipeline-v2` | `risk:low` | V1 (`spec-critic` 0 findings) | ≤ 5 min |
| PR 1 (Hybrid Parser) | `feat/pr1-hybrid-pdf-parser` | `integration/transition-pipeline-v2` | `risk:normal` | `AC-1a`..`AC-7b`, `AC-25`, `AC-34`, `AC-35`, `AC-36` | ≤ 12 min |
| PR 2 (Chunking & Retrieval) | `feat/pr2-chunking-financial-retrieval` | `integration/transition-pipeline-v2` | `risk:normal` | `AC-8a`..`AC-13b`, `AC-26a`, `AC-26b`, `AC-37`, `AC-38a` | ≤ 12 min |
| PR 3 (Modality, Math & Golden) | `feat/pr3-grounding-climate-math` | `integration/transition-pipeline-v2` | `risk:normal` | `AC-14a`..`AC-17b`, `AC-27`, `AC-39` | ≤ 10 min |
| PR 4 (Transition Intel + Argus + Unified UI) | `feat/pr4-transition-intel-unified-screen` | `integration/transition-pipeline-v2` | `risk:high` | `AC-18a`..`AC-24b`, `AC-28`..`AC-33e`, `AC-38b`, `AC-40a`..`AC-49` | ≤ 14 min |

### V1–V8 Verification Applicability

| Control | Applicability | Oracle & Evidence |
|---|---|---|
| **V1** Spec challenge | Applicable (PR 0) | Independent fresh-subagent `spec-critic` run until `Ready for approval` |
| **V2** Invariant / property & state-model tests | Applicable (PR 1, 2, 3, 4) | Hypothesis invariants (`final <= raw`, `final <= barrier_cap`, page-offset parity) + `state_models` `TB1`..`TB5`, `TA1`..`TA2` with `state_model_mutants.py` |
| **V3** Independent calculation checks | Applicable (PR 3, 4) | Worked BASF & Heidelberg Materials fixtures (cap 55.0 / 70.0, Taxonomy CapEx ratio 27.3, locked-in trapezoid) |
| **V4** Failure injection & recovery | Applicable (PR 1, 4) | Injected Docling single-page `RuntimeError` → isolated fallback + checkpoint resume; concurrent ratify conflict |
| **V5** Acceptance & evidence reconciliation | Applicable (all PRs) | PR matrix matching every `AC-n` to exact command, output, and commit SHA |
| **V6** Production smoke & restore | Not applicable on `integration/transition-pipeline-v2` | Deferred to downstream release packet B before production deployment |
| **V7** Oracle independence | Applicable (PR 3, 4) | FY2025 BASF & Heidelberg Materials filing excerpts independent of code; downstream holdout written by separate `test-writer` |
| **V8** Human task validation | Owed before Approval B (PR 4) | Recorded as owed before production release of unified `#/transition/company/<ref>` screen |

---

## Supersedes

- `docs/superpowers/specs/2026-11-28-transition-intel-workbench.md` **default tab only**: opening `#/transition/company/<ref>` without `?tab=` opens `overview` (`Overview & Scoring`) instead of `walk-talk`. Explicit `?tab=walk-talk`, `?tab=capex`, `?tab=redlines`, `?tab=actions`, `?tab=coverage`, `AC-4` (`nature_tnfd` indicators `[]`), `AC-59` (default `export.csv`), and `AC-67` (the 5 tab keys/labels) are **NOT** superseded and remain valid.
- `docs/superpowers/specs/2026-12-07-transition-intel-linear.md`: **no rows superseded** (`ScreenHead` breadcrumbs, `AC-1`..`AC-45` remain valid; `?from=` return link sits in `aside`, never modifying breadcrumb text).

---

## Acceptance

"e2e stack" is `backend/scripts/e2e_stack.sh up`. Unless stated in `Given`, settings take their defaults in `arp/config.py`. "Dark" = default theme; "light" = `localStorage["arp.theme"] = "light"`. Viewports are `1440 × 960` unless stated.

Must not change: `AC-25`, `AC-26a`, `AC-26b`, `AC-27`, `AC-28`, `AC-29a`, `AC-29b`, `AC-34`, `AC-41`, `AC-42`, `AC-43`, `AC-49`.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1a | `pdf_hybrid_routing_enabled=True`, `pdf_hybrid_preset="high_recall"`, 10-page digital PDF (7 prose, 3 financial tables) | Call `parse_file_with_report(path)` | `report["routing"]["text_only"] == 7`, `report["routing"]["table_heavy"] == 3`, `report["routing"]["scanned"] == 0`, `report["routing"]["empty"] == 0` | unit |
| AC-1b | Same 10-page PDF and settings | Call `parse_file_with_report(path)` | `len(page_breaks) == 10`, `len(table_spans) >= 3`, and every `TableSpan` satisfies `0 <= char_start < char_end <= len(text)` | unit |
| AC-2a | `pdf_hybrid_routing_enabled=True`, `docling_tableformer_mode="auto"`, `model_device="cpu"` (then `"cuda"`) | Call `parser_version()` | Contains `"logic=4"`, `"hybrid=high_recall"`, `"tf=fast"` on `"cpu"`, and `"tf=accurate"` on `"cuda"`; `_remote_parser_version()` omits `"hybrid="` and `"tf="` | unit |
| AC-2b | `pdf_hybrid_routing_enabled=True`, `docling_tableformer_mode="auto"`, `model_device="cpu"` (then `docling_tableformer_mode="accurate"`) | Call `parse_file_with_report(path)` on a PDF | `report["routing"]["tableformer_mode"] == "fast"` on `"auto"`+CPU and `"accurate"` when `docling_tableformer_mode="accurate"` | unit |
| AC-3a | `pdf_hybrid_routing_enabled=True`, 6-page PDF where page 4 is raster scan (`image_coverage >= 0.85`, `< 20` chars) and page 6 is blank (`0` chars, `image_coverage < 0.05`) | Call `parse_file_with_report(path)` | `report["routing"]["scanned_pages"] == [4]` and `report["routing"]["empty_pages"] == [6]` | unit |
| AC-3b | Same 6-page PDF | Inspect returned `text` and `page_breaks` | Non-empty OCR text appears in `text[page_breaks[3]:page_breaks[4]]`, and `text[page_breaks[5]:].strip() == ""` | unit |
| AC-4a | `pdf_hybrid_routing_enabled=True`, `docling_batch_pages=4`, 10-page table PDF where Docling raises `RuntimeError` only for page 7 | Call `parse_file_with_report(path)` | `report["parser"] == "docling"` and `report["routing"]["fallback_pages"] == [7]` | unit |
| AC-4b | Same 10-page PDF with `docling_keep_checkpoints=True` and page 7 failing in Docling | Inspect `table_spans` and `docling_page_checkpoint_dir` | Pages 1–6 and 8–10 retain Docling `table_spans`, and checkpoint JSON files exist for pages 1–6 and 8–10 | unit |
| AC-5a | Same 10-page PDF with valid checkpoints on disk for pages 1–4 matching current `<cfg_hash12>` | Call `parse_file_with_report(path)` | `report["routing"]["resumed_pages"] == [1, 2, 3, 4]` | unit |
| AC-5b | Same resumed run vs. uninterrupted parse of the same 10-page PDF | Compare outputs | `text`, `page_breaks`, and `table_spans` are identical between resumed and uninterrupted runs | unit |
| AC-6a | 4-page PDF where page 3 has `>= 25` vector paths, `< 300` chars, and text `"Emissions bridge (MtCO2e)"` | Call `parse_file_with_report(path)` | `report["routing"]["chart_pages"] == [3]` | unit |
| AC-6b | Same 4-page PDF fetched via `LocalFileDocumentSource.fetch(...)` (uncached, then cached via `DocumentContentStore`) and `retrieval/index.py::_load` | Inspect returned `SourceDocument` | `doc.chart_pages == [3]` in all three paths, and `vision_check.chart_candidate_pages(doc) == [3]` | unit |
| AC-6c | `vision_fallback_enabled=True`, numeric field finishing `ValueState.NOT_FOUND`, `doc.chart_pages == [3]`, stubbed vision LLM returning `PageReading(found=True, figure_text="42.5")` on page 3 | Run `read_chart_pages` / `field_graph` chart fallback | Returns `value == 42.5`, `raw_value_text == "42.5"`, `value_state == ValueState.FOUND`, citation with `page == 3` and `grounded is False`, `ReasonCode.NOT_GROUNDED` in `review_reasons`, and `"chart page 3"` in `verifier_notes` | unit |
| AC-7a | `pdf_hybrid_routing_enabled=False` | Call `parser_version()` | Contains `"logic=4"` and `"hybrid=off"` | unit |
| AC-7b | `pdf_hybrid_routing_enabled=False` | Call `parse_file_with_report(path)` on a PDF | `report["parser"] == "docling"` and `report.get("routing") is None` | unit |
| AC-8a | Markdown text containing `# 37 %`, `# €59.7 bn`, a 95-char `#`-prefixed sentence ending in `.`, `# <u>Sustainability</u> \| <u>E1</u>`, and `## ESRS E1-4 Targets` | Call `outline(doc)` | Returns exactly 1 `OutlineEntry` whose `title == "ESRS E1-4 Targets"` | unit |
| AC-8b | Same Markdown document | Call `sections_of(doc)` | Produces no `Section` with heading `"37 %"`, `"€59.7 bn"`, or `"Sustainability \| E1"`, and includes heading `"ESRS E1-4 Targets"` | unit |
| AC-9a | 2-page PDF export with a 4-column table ending on page 1, followed by `1) Excludes divested assets.`, continuing with 4 columns on page 2 | Run `table_spans_from_docling` | Merges both pages into 1 `TableSpan` retaining page 1’s `caption`, `unit_note`, and column labels | unit |
| AC-9b | Same 2-page document with `context_headers_enabled=True` | Call `index_texts(chunks, doc, settings)` | The page-1 table chunk’s index text contains `"1) Excludes divested assets."` | unit |
| AC-9c | Same 2-page document | Inspect every chunk from `chunk_document` and `chunks_of` | `doc.full_text[c.char_start:c.char_end] == c.text` for 100% of chunks | unit |
| AC-10a | Text `"Under ESRS E1-4 and E1-6 plus EU Taxonomy reporting"` | Call `extract_esrs_refs(text)` | Returns `["ESRS E1-4", "ESRS E1-6", "EU Taxonomy"]` | unit |
| AC-10b | Text `"In 10-K filing, E1-4 dropped -12.4% vs (450) at 1.5°C"` | Call `financial_tokenize(text)` | Output list contains `"10-k"`, `"e1-4"`, `"-12.4%"`, `"(450)"`, and `"1.5°c"` | unit |
| AC-11a | In-memory corpus containing `"decarbonisation programme"` | Call `BM25Index.retrieve("decarbonization program")` | Returns that chunk at rank 1 with `score > 0` | unit |
| AC-11b | Postgres indexed chunk containing `"decarbonisation programme"` (and another containing `"emissions -12.4% (450)"`) | Call `find_evidence` with `query="decarbonization program"` and with `query="emissions -12.4% (450)"` | Both queries execute without SQL error and return their matching chunk at rank 1 | unit |
| AC-12a | Indexed chunks where chunk A matches `"internal carbon price"` and chunk B matches `"shadow carbon pricing EUR"` | Call `find_evidence` (`profile="lean"`) with `query="carbon pricing"`, `queries=["internal carbon price", "shadow carbon pricing EUR"]` | Both chunk A and chunk B appear in top 2 passages with `scores.rrf > 0` | unit |
| AC-12b | Same corpus where chunk C contains `"ESRS E1-8"` | Call `find_evidence` (`profile="lean"`) with `esrs_refs=["ESRS E1-8"]` vs `esrs_refs=[]` | Chunk C’s `scores.rrf` with `esrs_refs=["ESRS E1-8"]` is higher by exactly `0.015` (within `1e-6`) | unit |
| AC-13a | `rerank_enabled=True`, `rerank_model="auto"`, `compute_client.models_configured() == False` | Call `resolve_rerank_model("auto", language="en")` and `resolve_rerank_model("auto", language="de")` | Returns `"minilm-en"` for `"en"` and `"cross-encoder"` for `"de"` | unit |
| AC-13b | Same settings with `"minilm-en"` and 5 English chunks | Call `rerank(query, chunks, top_n=5, scores_out=s, model="auto", language="en", meta_out=m)` | `m["model"] == "minilm-en"` and `len(s) == 5` with finite floats | unit |
| AC-14a | `FieldDefinition(data_type=BOOLEAN, indicator_kind="walk")`, extracted `value=True`, grounded quote `"The company does not currently have a validated net-zero target."` | `out = await check_record(schema, [field], ctx)` | `out[0].checks` contains `CheckResult(check_id="modality.negation_contradiction", layer=2, outcome=FAIL, severity=BLOCK)` | unit |
| AC-14b | Same `check_record` call | Inspect `out[0].review_reasons` | `ReasonCode.CHECK_FAILED` is present in `out[0].review_reasons` | unit |
| AC-15a | `FieldDefinition(data_type=BOOLEAN, indicator_kind="walk")`, extracted `value=True`, grounded quote `"We aim to explore potential electrification pathways."` | `out = await check_record(schema, [field], ctx)` | `out[0].checks` contains `CheckResult(check_id="modality.aspiration_only_walk", layer=2, outcome=FAIL, severity=WARN)` | unit |
| AC-15b | `FieldDefinition(data_type=BOOLEAN, indicator_kind="talk")`, extracted `value=True`, same aspirational quote | `out = await check_record(schema, [field], ctx)` | `modality.aspiration_only_walk` is `PASS` or `NOT_APPLICABLE` (never `FAIL`) | unit |
| AC-16a | `ClimateFinancialFacts(scope1_mt=16.5, scope2_mt=1.8, scope3_mt=92.94, total_ghg_mt=111.24)` and variant `total_ghg_mt=90.0` | Call `run_climate_math_checks(facts)` | Returns `MATH_SCOPE_ADD_01` `PASS` for `111.24` and `CRITICAL` for `90.0` | unit |
| AC-16b | `ClimateFinancialFacts(taxonomy_turnover_denom_m=59657.0, fs_revenue_m=59657.0)` and variant `taxonomy_turnover_denom_m=50000.0` | Call `run_climate_math_checks(facts)` | Returns `MATH_TAX_REV_02` `PASS` for `59657.0` and `CRITICAL` for `50000.0` | unit |
| AC-16c | `ClimateFinancialFacts(taxonomy_aligned_capex_m=22.0, mgmt_green_capex_m=600.0)` | Call `run_climate_math_checks(facts)` | Returns `MATH_TAX_CAPEX_04` with `severity == "WARN"` and `ratio == 27.3` | unit |
| AC-16d | `ClimateFinancialFacts(icp_eur=10.0)` and `ClimateFinancialFacts(icp_eur=85.0)` | Call `run_climate_math_checks(facts)` | Returns `MATH_ICP_ETS_07` `WARN` for `10.0` and `PASS` for `85.0` | unit |
| AC-16e | `ClimateFinancialFacts(fs_revenue_m=59657.0, taxonomy_turnover_denom_m=59657000.0)` | Call `run_climate_math_checks(facts)` | Returns `MATH_SCALE_UNIT_08` with `severity == "CRITICAL"` | unit |
| AC-17a | 16-case BASF SE & Heidelberg Materials FY2025 golden suite + excerpt corpus | Run `arp golden-set transition-plan --cases backend/tests/golden/transition_plan/basf_hm_2025_cases.json --min-accuracy 0.9375 --min-recall3 0.90 --min-grounding 0.90` | Exits `0` with JSON summary showing `accuracy >= 0.9375`, `recall_at_3 >= 0.90`, `grounding >= 0.90` | golden |
| AC-17b | Stand-in LLM returning `True` on Heidelberg Materials p. 121 negation excerpt (`A_ambition_3`) | Run extraction + `check_record` | `modality.negation_contradiction` fires `FAIL` (`BLOCK`) and routes item to review | unit |
| AC-18a | `climate_transition.yaml`, `barrier_overlay_cap.enabled=True` (`moderate_cap=70.0`), entity with `post_penalty_score=74.5` and 1 mapped `L` barrier | Call `arp.domains.transition.public.evaluate_company` | `overall_score.barrier_cap == 70.0`, `overall_score.final_score == 70.0`, `overall_score.capped_by_barriers is True`, `overall_score.letter_rating == "AA"`, `overall_score.stewardiq_grade == "B"` | unit |
| AC-18b | Same config (`severe_cap=55.0`), entity with `post_penalty_score=63.3` and 4 mapped `L` barriers | Call `arp.domains.transition.public.evaluate_company` | `overall_score.barrier_cap == 55.0`, `overall_score.final_score == 55.0`, `overall_score.capped_by_barriers is True`, `overall_score.letter_rating == "A"`, `overall_score.stewardiq_grade == "B"` | unit |
| AC-18c | Hypothesis-generated valid plans & barrier ratings with `barrier_overlay_cap.enabled=True` | Evaluate 100 generated cases | `final_score <= raw_score` and `final_score <= barrier_cap` hold for 100% of cases | unit |
| AC-18d | Same entity as AC-18b with `barrier_overlay_cap.enabled=False` | Call `evaluate_company` | `overall_score.barrier_cap is None`, `overall_score.capped_by_barriers is False`, `overall_score.final_score == 63.3` | unit |
| AC-19a | `CompanyFact` rows for `sch_transition_plan_actions` with `basis="action:doc1:12:1"` and `basis="action:doc1:13:2"` plus `OPERATES_FIELDS` for EU & US | Call `argus_to_assessment_plan("climate_transition", ref)` | Returns `AssessmentPlan` with `len(plan.levers) == 2` and `plan.entity.operating_regions == ["European Union", "United States"]` | unit |
| AC-19b | e2e stack, issuer seeded via API (`PUT .../companies/{ref}/inputs`) with 2 levers (`EU`, `US`) and CapEx/indicators | `GET /api/transition-projects/climate_transition/companies/{ref}/detail` | Returns HTTP `200` with `len(lever_assessments) == 2`, numeric `pillar_feasibility` keys `regulation`, `technology`, `demand`, `economics`, numeric `overall_score.raw_score`, `overall_score.post_penalty_score`, `overall_score.barrier_cap`, `overall_score.final_score`, and non-empty `overall_score.conclusion_label` | holdout |
| AC-20a | **State rule `TB1`:** `backend/tests/state_models/test_transition_barriers.py` (with planted mutant in `state_model_mutants.py`) | Any sequence where `ratify` is called by `proposed_by` or non-`approver` role | Returns HTTP `403` and live ratified rating is unchanged | unit |
| AC-20b | **State rule `TB2`:** Same state model | Call `ratify` on a cell with no open proposal | Returns HTTP `409` and live rating is unchanged | unit |
| AC-20c | **State rule `TB3`:** Same state model | Distinct `approver` calls `ratify(accept=True)` on a `proposed` cell | Returns HTTP `200`, cell status becomes `"ratified"`, rating updates to proposed value, and audit length increments by `1` | unit |
| AC-20d | **State rule `TB4`:** Same state model | `analyst` proposes a new rating on an already-`ratified` cell | Live `rating` stays at the prior ratified value while `proposed_rating` stores the new proposal until ratified | unit |
| AC-20e | **State rule `TB5`:** Same state model (with planted mutant) | Distinct `approver` calls `ratify(accept=False)` on a `proposed` cell | Returns HTTP `200`, live `rating` is unchanged, `proposed_rating is None`, status restores to prior `"ratified"`/`"bundled"`, and audit length increments by `1` | unit |
| AC-21a | **State rule `TA1`:** `backend/tests/state_models/test_transition_apply.py` (with planted mutant) | Repeated `POST .../companies/{ref}/apply-assessment` with unchanged inputs | Returns HTTP `200`, persists 1 row in `app_documents` (`ti_company_assessments`), and returns identical `final_score`, `barrier_cap`, and `conclusion_label` | unit |
| AC-21b | **State rule `TA2`:** Same state model | Apply with `include_unreviewed=True` (pending facts present), then accept facts (coverage `>= 50%`) and apply with `include_unreviewed=False` | First apply sets `overall_score.provisional is True`; second apply sets `overall_score.provisional is False` | unit |
| AC-21c | Completed Argus flow using a non-transition schema (e.g., `sch_green_lowcarbon`) | `POST /api/argus/flows/{flow_id}/companies/{ref}/apply-transition-assessment` | Returns HTTP `422` naming the unsupported schema | unit |
| AC-22 | **Journey (Argus → Apply → Canonical Screen):** e2e stack, completed Argus flow (step 5, `run_id` set) using `transition_plan_indicators` for 1 company with accepted facts | Open `#/argus/<flow_id>`, click `Apply Transition Intel Assessment`, read inline `Final` score, click `Open full assessment →`, then reload | Lands on `#/transition/company/<ref>?from=argus:<flow_id>`; before and after reload, page displays identical `Final Overall Score` matching the inline badge, `Barrier Cap`, 4-pillar tiles (`Regulation`, `Technology`, `Demand`, `Economics`), 5 Credibility bars, and `Return to Argus` link (`#/argus/<flow_id>`) inside `ScreenHead` `aside` | holdout |
| AC-23a | **Journey (Data Hub → Canonical Screen):** e2e stack, assessed company | Open `#/companies/<ref>/facts`, click `Open full Transition Assessment →`, then reload | Navigates to `#/transition/company/<ref>?from=company:<ref>`; displays identical `Final Overall Score` and `Barrier Cap` before and after reload | holdout |
| AC-23b | **Journey (StewardIQ → Canonical Screen):** e2e stack, assessed company with handed-off grade | Open `#/stewardship/workbench` and `#/issuerWarRoom/<company_uuid>`; click the Transition Grade badge in each, then reload | Each navigates to `#/transition/company/<ref>?from=stewardiq` displaying identical `Final Overall Score` and `Barrier Cap` before and after reload | holdout |
| AC-24a | **Journey (Live Scoring Preview & Cap Update):** e2e stack, `#/transition/scorecard` → `Engine & Barrier Cap` tab | Keep `Barrier Overlay Cap` ON, change `severe_cap` from `55` to `60`, verify preview table updates (`POST .../scoring-config/preview` returns `200`), click `Save scoring config`, reload, then open `#/transition/company/<ref>` | Persisted `severe_cap == 60` survives reload and severely constrained company shows `Barrier Cap` `60.0` | holdout |
| AC-24b | **Journey (Disable Cap & Reset):** Same screen | Toggle `Barrier Overlay Cap` OFF, click `Save scoring config`, reload `#/transition/company/<ref>`, then return and click `Reset defaults` (`POST .../scoring-config/reset`) | With cap OFF, company displays `final_score == post_penalty_score` (uncapped); after Reset, `severe_cap` returns to `55` and cap is ON | holdout |
| AC-25 | **Must not change:** HTML, ESEF iXBRL, DOCX, TXT, and XLSX fixtures | Call `parse_file_with_report(path)` | Output `text`, `table_spans` (DOCX), and `report["parser"]` match pre-PR-1 baseline | unit |
| AC-26a | **Must not change:** German chunk with `"Umsatzerlöse"` and `"Treibhausgasemissionen"` | Expand `"revenue emissions"` via `keywords_de.with_german` and call `find_evidence` | German chunk ranks `#1` | unit |
| AC-26b | **Must not change:** Grounded quote from a filing | Call `ground_citations` | `doc.full_text[c.char_start:c.char_end] == c.span_text` | unit |
| AC-27 | **Must not change:** Existing L1–L5 check suite | Run `pytest tests/test_checks*.py` | Exits `0` with 0 weakened or deleted tests | unit |
| AC-28 | **Must not change:** e2e stack, seeded issuer on `#/transition/company/<ref>` | Open `?tab=walk-talk`, `?tab=capex`, `?tab=redlines`, `?tab=actions`, `?tab=coverage` | Each query param sets `aria-selected="true"` on its tab and renders its existing panel text (`Indicators answered`, `Sector pathway`, `Sector redlines`, `Decarbonisation levers`, `overall coverage`) with 0 console errors | holdout |
| AC-29a | **Must not change:** Full repo after each PR | Run `python3 .github/scripts/arch_guard.py --strict` | Exits `0` with 0 violations and `.github/arch_allowlist.json` empty | unit |
| AC-29b | **Must not change:** `backend/arp/argus/` and `backend/arp/domains/argus/` | Inspect imports | Zero imports from `arp.domains.transition` internals | unit |
| AC-30a | Project created with `theme="nature_tnfd"` | Call `GET .../barriers/four-pillar-matrix`, `GET .../topic-pack`, and `GET .../indicators` | `four-pillar-matrix` returns `4` indicators (`NAT-R1`, `NAT-T1`, `NAT-D1`, `NAT-E1`); `topic-pack` returns `7` semantic metrics + `agent_tool_schemas`; `GET .../indicators` returns `[]` | holdout |
| AC-30b | Project created with `theme="critical_minerals"` | Call `GET .../barriers/four-pillar-matrix` and `GET .../topic-pack` | `four-pillar-matrix` returns `4` indicators (`MIN-R1`, `MIN-T1`, `MIN-D1`, `MIN-E1`); `topic-pack` returns `6` semantic metrics + `agent_tool_schemas` | holdout |
| AC-31a | Assessed project with `>= 1` company | `GET .../assessments/{aid}/export.csv` (default `?detail=standard`) | Line 1 equals `2026-11-28` AC-59 exact header (`rank,issuer_ref,company,composite_score,letter_rating,...`) | unit |
| AC-31b | Same assessed project | `GET .../assessments/{aid}/export.csv?detail=full` | Line 1 appends `raw_score,barrier_cap,final_score,capped_by_barriers,feasibility_score,binding_pillar,conclusion_label,walk_pct,talk_pct,math_critical_count,math_warning_count` and row values match JSON | unit |
| AC-32a | e2e stack, `#/transition/company/<ref>` and `#/argus/<flow_id>`, both dark and light, viewports `1440×960`, `1024×960`, `390×844` | Measure `document.documentElement.scrollWidth` | `scrollWidth <= viewport.width` on every combination | holdout |
| AC-32b | Changed `.tsx` and `.css` lines in PR 4 diff | Scan diff for raw colour literals | Zero matches for hex `#...`, `rgb(`, `hsl(`, or `oklch(` | unit |
| AC-32c | Running PR 4 build, `#/transition/company/<ref>` and `#/argus/<flow_id>`, both themes, `1440×960` and `390×844` | Visual & accessibility audit | Consistent with `app-layout-linear` boards, WCAG 2.2 AA contrast on badges/waterfalls, visible `:focus-visible` outlines, no clipping | evaluator |
| AC-33a | Backend after Slice 4 | Run `cd backend && python scripts/export_openapi.py --check` | Exits `0` (zero drift on `frontend/src/api/openapi.json`) | unit |
| AC-33b | Frontend after Slice 4 | Run `cd frontend && npm run gen:api && git diff --exit-code src/api/schema.gen.ts` | Exits `0` | unit |
| AC-33c | Frontend after Slice 4 | Run `cd frontend && npx tsc -b` | Exits `0` | unit |
| AC-33d | Frontend after Slice 4 | Run `cd frontend && npm run lint` (`oxlint`) | Exits `0` | unit |
| AC-33e | Frontend after Slice 4 | Run `cd frontend && npm test` | Exits `0` | unit |
| AC-34 | **Must not change (Non-Goal 1 & deps):** `backend/pyproject.toml` and `backend/migrations/` across all PRs | Inspect `pyproject.toml` and `git diff --name-only origin/main -- backend/migrations/` | `pymupdf` and `pymupdf4llm` exist only under `[project.optional-dependencies].parsing`; no `faiss*` dependency exists; `backend/migrations/` diff is empty | unit |
| AC-35 | `pdf_hybrid_routing_enabled=True`, `pdf_hybrid_preset="balanced"` on a page with `numeric_density=0.20`, `numeric_tokens=9`, `aligned_rows=4`, `vector_lines=4` | Call `classify_pdf_page(page, cfg)` | Routes to `"table_heavy"` under `"high_recall"` and `"text_only"` under `"balanced"` | unit |
| AC-36 | `pdf_hybrid_routing_enabled=True`, `pymupdf4llm` import simulated unavailable (`ImportError`) | Call `parse_file_with_report(path)` on a PDF | Falls back cleanly to pure Docling (`report["parser"] == "docling"`, `report.get("routing") is None`) without raising | unit |
| AC-37 | Bundled `backend/arp/presets/data/transition_ontology.yaml` and `build_transition_plan_schema()` | Inspect `CHUNKER_VERSION` and generated 64 `FieldDefinition`s | `CHUNKER_VERSION == "2"`, all 64 indicators load non-empty `search_queries` and `esrs_refs` | unit |
| AC-38a | Indexed chunk containing `"EU Taxonomy-aligned capital expenditure"` | Call `find_evidence` with `query="green CapEx"` and `synonyms={"green CapEx": ["EU Taxonomy-aligned capital expenditure"]}` | Chunk is retrieved at rank 1 | unit |
| AC-38b | Bundled `climate_transition.yaml` via `arp.domains.transition.public.topic_synonyms("climate_transition")` | Inspect returned synonym map and pass it to `EvidenceRequest.synonyms` | Map includes `"EU Taxonomy-aligned capital expenditure"` under `"green CapEx"` and `find_evidence` retrieves the chunk at rank 1 | unit |
| AC-39 | HTML/fallback GFM Markdown table and `openpyxl` XLSX pipe sheet (`## Sheet: Taxonomy\nActivity \| CapEx\nCement \| 22.0`) | Call `extract_markdown_table_spans(text)` and `ground_citations` on `"22.0"` | Produces `TableSpan` + `TableCell` and `citation.table_ref` resolves `row_label == "Cement"`, `col_label == "CapEx"` | unit |
| AC-40a | Worked `AssessmentPlan` with unmitigated horizon-prorated locked-in emissions exceeding `implied_budget` | Call `plan_engine.assess_plan(plan, pack)` | Emits `AssessmentFinding(rule_id="CON_LOCKIN_01", severity="CRITICAL")` | unit |
| AC-40b | Worked `AssessmentPlan` with `ExternalCreditOrOffset(credit_type="offset", used_for_gross_target=True)` | Call `plan_engine.assess_plan(plan, pack)` | Emits `AssessmentFinding(rule_id="CON_CREDIT_01", severity="CRITICAL")` | unit |
| AC-40c | Worked `AssessmentPlan` with `raw_score >= 75.0` and no gross near-term primary target | Call `plan_engine.assess_plan(plan, pack)` | Emits `GATE_01` (`CRITICAL`) and caps `maturity_tier == "Basic"` (`capped_by_gating is True`) | unit |
| AC-40d | Worked `AssessmentPlan` with `raw_score >= 75.0`, near-term target present, 0 criticals, and `plan_approved_by_board=False` | Call `plan_engine.assess_plan(plan, pack)` | Emits `GOV_01` (`WARNING`) and caps `maturity_tier == "Intermediate"` (`capped_by_gating is True`) | unit |
| AC-40e | Cited `BarrierFactValue` with `confidence="high"` and `verified_at` 549 days before `as_of` (`staleness_days=548`) | Call `barrier_engine.evaluate_barrier_cell(...)` | Returns `is_stale is True` while `confidence == "high"` remains unchanged | unit |
| AC-40f | `DependencyAssumption(metric_key="carbon_price", assumed_value=120.0)` vs. verified barrier fact `68.0` (`±15%` tolerance) | Call `feasibility.compare_assumptions_to_barriers(...)` | Returns `AssumptionRealityGap(assessment="optimistic_gap", gap_value=52.0)` | unit |
| AC-40g | Topic Pack `climate_transition.yaml` | Call `arp.domains.transition.public.build_topic_tool_schemas("climate_transition")` | Returns tool schema whose metric enum equals the exact 8 `semantic_registry` keys of `climate_transition.yaml` | unit |
| AC-41 | **Must not change (Non-Goal 2):** Full repo after Slice 4 | Search for excluded files/symbols | Zero files named `WorkbenchView.tsx` or classes named `WorkspaceStore` exist in `Agentic-Research-Pipeline-v2` | unit |
| AC-42 | **Must not change:** Existing Transition Intel endpoints (`GET .../barriers/matrix`, `POST .../scorecards`, `POST .../assessments`) | Run existing Transition Intel backend test suite | 100% pass unmodified | unit |
| AC-43 | **Must not change:** Data Hub `#/companies/<ref>/facts` | Open `#/companies/<ref>/facts` on e2e stack | Existing `Facts` table renders with all filters intact alongside the new compact Transition Summary card | holdout |
| AC-44 | **Journey (`Include unreviewed` toggle):** e2e stack, Argus flow (step 5) with `open > 0` pending review items for 1 company | Check `Include unreviewed values`, click `Apply Transition Intel Assessment`, open `#/transition/company/<ref>`, reload | `Provisional` pill is visible on `#/transition/company/<ref>` both before and after reload | holdout |
| AC-45 | **Journey (`Re-apply from latest Argus facts`):** e2e stack, assessed company on `#/transition/company/<ref>` after a new fact is accepted | Click `Re-apply from latest Argus facts`, then reload | Calls `POST .../apply-assessment` (`200`), updates displayed score and `last_applied` timestamp, and preserves updated score after reload | holdout |
| AC-46 | **Journey (`Barriers & Actions` cell drilldown):** e2e stack, `#/transition/company/<ref>?tab=actions` | Click the first mapped barrier button (`<code>:<rating>`) | Navigates to `#/transition/pathways/cell/<code>/<region>` showing that 4-pillar cell’s `CellWorkbench` | holdout |
| AC-47 | **Journey (`PolicyPathways` 4-pillar filter & Propose → Ratify):** e2e stack, `#/transition/pathways` | Filter pillar to `Economics`, open the first `Economics` cell in `CellWorkbench`, propose rating `M` with rationale as `analyst`, ratify (`accept=True`) as distinct `approver`, reload | Filtered matrix shows only `Economics` cells; after ratify and reload, cell displays `M` and `Ratified` status | holdout |
| AC-48 | **Plan Analysis columns:** e2e stack, `#/transition/plans` with `>= 1` assessed issuer | Inspect matrix table | Columns `Final Score` and `Conclusion` appear and display values matching `#/transition/company/<ref>` | holdout |
| AC-49 | **Must not change:** e2e stack, `#/transition/scorecard` default tab | Enter a name, click `Save draft`, then click `Reset to template` | Both existing controls work with 0 console errors (`Reset to template` sends 0 HTTP requests) | holdout |
