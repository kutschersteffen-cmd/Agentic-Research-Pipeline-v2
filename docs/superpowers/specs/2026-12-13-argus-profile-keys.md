# Argus profile keys: PDF reader, search, reranker and models per profile

Status: Approved. Self-approved by thread "Verbessere Argus-Extraktion auf CPU und GPU" on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved; three critic passes, all findings fixed as suggested).
Slug: `argus-profile-keys`
Risk: `risk:high` (slice 1 changes which settings an Argus run parses and retrieves with, and threads settings through
the PDF parser and the document source; no migration)
Size: `M`, two slices, one PR each. Each PR says `Spec: argus-profile-keys`; a slice's PR runs only the rows of its
slice and the earlier slice. Starts after spec `transition-pipeline-v2` (PR #464), spec `parser-routing` and spec
`argus-bench` slice 2 are merged.

## Summary

The owner wants Argus extraction robust, accurate and fast on CPU and on GPU (thread "Verbessere Argus-Extraktion auf
CPU und GPU", plan "Argus and Research Desk: implementation plan", items B12 and F13). Today a settings profile holds
only quality, extractor model, passages, batch size, review threshold, OCR, cost limit and run review. What decides
speed and recall on a given machine (which PDF reader, whether search uses meaning as well as words, which reranker and
how many passages it sees, which verifier) is app-wide, set in `backend/.env`. So a GPU workspace and a CPU laptop
cannot each run their best set-up, and the bench of spec `argus-bench` cannot compare the choices.

Measured 2026-12-12 on 4 CPU cores: Docling about 2 s per page; PyMuPDF text 1.5 to 4.7 ms per page, and it kept all 60
gold spans of the retrieval golden set (it loses table structure, not text); the hybrid parser with the `tables`
preset sends 64 to 79 % of pages to Docling. The Docling paper reports about 4 times faster on an Nvidia L4 GPU.

How an Argus run finds evidence today (checked on `main`): `field_graph.field_evidence` → `index_documents` +
`find_evidence`, steered by `settings.evidence_profile` (`fulltext` = words only, `lean` = words and MiniLM vectors,
`rerank` = `lean` plus a reranker over the top `RERANK_TOP = 30`, model `rerank_model`). It does not read
`hybrid_retrieval_enabled`, `rerank_enabled`, `rerank_candidates` or `embed_model`, and the index stores MiniLM vectors
only. The keys below therefore map onto `evidence_profile` and `rerank_model`.

This spec:

1. **Slice 1 (backend).** Six optional profile keys, applied to a run's settings the way the existing keys are; the
   PDF reader and the document source read the run's settings instead of the app's; a fast text-only PDF reader; two
   profile templates (`Fast (CPU)`, `Accurate (GPU)`).
2. **Slice 2 (frontend).** The Extraction settings page shows the new keys in its groups, a "Test it" button with the
   last test result next to the default profile's (spec `argus-bench` slice 2), and "New from template".

Server-only settings (service URLs, `model_device`, keys, gateway) stay out of profiles. Grounding has no key: it is
always on.

## What changes

### Slice 1: keys, settings path, text reader, templates

**Profile keys.** `ProfileSettings` and `ProfileOverrides` (`arp/argus/profiles.py`) get six optional keys. Each
defaults to `None`, which means "the app's setting", so every stored profile stays valid and `standard_settings()`
sets none of them:

| Key | Type | Sets on the run's `Settings` |
|-----|------|------------------------------|
| `parser` | `"docling" \| "hybrid" \| "text"` | `pdf_parser` (new setting, below) |
| `search` | `"words" \| "words_and_meaning"` | `evidence_profile` `"fulltext"` / `"lean"` (`"rerank"` when `reranker` is set and not `off`; with `reranker` `None`, `words_and_meaning` keeps the app's `evidence_profile` when that is `"rerank"`) |
| `reranker` | `"off" \| "cross-encoder" \| "minilm-en" \| "colbert"` | not `off`: `evidence_profile="rerank"` and `rerank_model=<value>`; `off`: `evidence_profile` from `search`, or `"lean"` when `search` is `None`; also `rerank_enabled=False` (amendment from spec `extraction-precision`, its row AC-4c) |
| `rerank_candidates` | `int`, 5 to 200 | `evidence_rerank_top` (new setting, below) |
| `verifier_model` | `str`, 1 to 120 chars | `llm_verifier_model` |
| `adjudicator_model` | `str`, 1 to 120 chars | `adjudicator_model` |

- `search: "words"` with a `reranker` other than `off`/`None` is refused: `The reranker needs search by words and
  meaning.` (422 on profile writes). `resolve()` checks the same on the profile with the run's overrides applied, so a
  flow start with that combination answers 400 with the same text.
- `StepSettings` (`arp/extraction/steps.py`) gets `pdf_parser: Literal["docling","hybrid","text"] | None`,
  `evidence_profile: Literal["fulltext","lean","rerank"] | None`, `rerank_model: Literal["auto","cross-encoder",
  "minilm-en","colbert"] | None` and `evidence_rerank_top: int | None` (5 to 200), the types `Settings` has plus `None`; `step_overrides(profile)` maps the keys to them (and to the existing `llm_verifier_model`,
  `adjudicator_model`), so `run_params`, the run manifest and the bench carry them. A key left `None` adds nothing.
  `SETTING_INFO` gets a label and help line for each new field. The mode presets (`MODES`) are not changed.
- New setting `Settings.evidence_rerank_top: int = 30` (5 to 200); `find_evidence`'s rerank stage uses it where it
  used the constant `RERANK_TOP` (which goes), so a run without the key reranks 30 passages as today.

**Extractor and verifier.** `check_extractor`: extractor = `model or MODES[mode].llm_model`, verifier =
`verifier_model or MODES[mode].llm_verifier_model`. When `verifier_model` is set and the two are equal, it refuses with
`The extractor model must differ from the verifier model (<model>).`; when it is not set, today's check and message
are unchanged.

**`pdf_parser` setting.** `Settings.pdf_parser: Literal["docling", "hybrid", "text"] = "docling"`.
- `docling`: today's parse (and the hybrid parse when the existing `pdf_hybrid_routing_enabled` is on, so an `.env`
  that sets it keeps working).
- `hybrid`: the hybrid parse of spec `transition-pipeline-v2` with preset `tables` (spec `parser-routing`), whatever
  `pdf_hybrid_routing_enabled` and `pdf_hybrid_preset` say. Without `hybrid_parser_available()` it is the `docling`
  parse, with the `docling` version.
- `text`: each page's `page.get_text("text")` from PyMuPDF, pages joined with `"\n\n"`, `page_breaks` at each page
  start, no table spans, no OCR (a page without a text layer is `""`), `report["parser"]` `pymupdf-text`,
  `report["text_empty_pages"]` the empty pages (1-based, sorted). Without `pymupdf` it reads the file with pypdf
  (`report["parser"]` `pypdf`).
- `parser_version(settings=None)`: `docling` unchanged; `hybrid` the hybrid version with `hybrid=tables` (or the
  `docling` version without the packages); `text` is `_remote_parser_version()` + `|pdf=text`, or + `|pdf=text-pypdf`
  when it fell back to pypdf. So parses, the content store and the retrieval index (all keyed by `parser_version`)
  never mix two readers' text.

**Every reader takes the run's settings.**
- `parse_file_to_text_with_pages`, `parse_file_with_report` and `parser_version` take an optional
  `settings: Settings | None = None` (`None` = `get_settings()`). With `settings is None` or
  `settings.pdf_parser == get_settings().pdf_parser`, `parse_file_with_report` calls
  `parse_file_to_text_with_pages(path)` and `parser_version()` without settings, so stand-ins with one argument (or
  none) keep working; otherwise it passes `settings=`.
- In `start_extraction` and `start_extraction_batch`, when the run's `pdf_parser` (after `mode` and `step_settings`
  apply) differs from the app's, the registry passed in is replaced by `build_registry(run_settings,
  get_document_content_store())`; a `KeptDocuments` passed in is rebuilt as `KeptDocuments(<new>, registry.only,
  registry.names)`. Otherwise the registry passed in is used unchanged. `LocalFileDocumentSource` takes an optional
  `settings` (`None` = today) and uses `parser_version(settings)` for the content-store key, the plain-parse check and
  the `SourceDocument.parser_version` stamp, and calls `parse_file_with_report(path, settings=settings)`. The run's
  index, evidence and rerank steps already take the run's `Settings`.
- The other run paths read with the run's reader too: a restart from any step builds its registry with
  `build_registry(run_settings, <content store>)`; `start_scheduled_run` builds its registry with the run's settings;
  `resume_run` reads `<run dir>/step_settings.json` when it exists and applies it before `model_settings()`, and when
  the resulting `pdf_parser` differs from `get_settings().pdf_parser` it replaces the registry passed in with
  `build_registry(run_settings, get_document_content_store())` before `for_run(...)`. Step 4 "Retry" and the CLI
  resume go through `resume_run`.
- A run whose `pdf_parser` is `hybrid` or `text` parses locally even when `compute_parse_url` is set; `docling` keeps
  using the service as today.
- The bench (spec `argus-bench`) parses each profile with `parse_file_with_report(path, settings=<profile settings>)`
  and stores under `parser_version(<profile settings>)`.
- **Re-grounding.** `orchestration/reground.reground_runs` reads the reader from each citation's `parser_version`
  (`|pdf=text` or `|pdf=text-pypdf` → `text`, `|hybrid=tables|` → `hybrid`, anything else → `docling`). A citation whose
  reader equals the app's `pdf_parser` works exactly as today (`parser_version()` and
  `parse_file_to_text_with_pages(path)` without settings). Any other reader it compares with `parser_version(<app settings with that pdf_parser>)` and re-parses with those
  settings. A citation parsed by the current version of its own reader is not checked.

**Templates.** `GET /api/argus/profiles/templates` (any signed-in user) returns
`{"templates": [{"name": "Fast (CPU)", "settings": <ProfileSettings>}, {"name": "Accurate (GPU)", "settings": ...}]}`:
- `Fast (CPU)`: `standard_settings()` with `parser` `hybrid`, `search` `words_and_meaning`, `reranker` `off`.
- `Accurate (GPU)`: `standard_settings()` with `parser` `docling`, `search` `words_and_meaning`, `reranker`
  `cross-encoder`, `rerank_candidates` 40.
Templates are not stored and change no profile. OpenAPI and `frontend/src/api/schema.gen.ts` regenerated.

### Slice 2: Extraction settings page

On `#/argus/settings` (`frontend/src/pages/ArgusSettings.tsx`, `frontend/src/lib/argusProfiles.ts`):

- **Groups.** `SECTIONS` becomes: `READING`: `parser`, `ocr`. `FINDING AND EXTRACTING`: `mode`, `model`, `search`,
  `reranker`, `rerank_candidates`, `passages_per_field`, `batch_size`. `CHECKING`: `verifier_model`,
  `adjudicator_model`, `send_below_score`, `run_review`. `LIMITS`: `cost_limit_usd`. Labels: `PDF reader` (options
  `Docling`, `Hybrid (fast pages + Docling tables)`, `Text only (fastest, no tables)`), `Search` (`Words`, `Words and
  meaning`), `Reranker` (`Off`, `Cross-encoder`, `MiniLM (English)`, `ColBERT`), `Passages the reranker sees`,
  `Verifier model`, `Adjudicator model`. On this page a key that is `null` shows `App setting` (selects) or an empty
  input (numbers, models); choosing `App setting` or clearing the input stores `null`.
- **Step 3** (`ArgusSchema`, `#/argus/<flow>/3`, inside `Settings (optional)`) gets the six rows through
  `ArgusProfileFields`, as it shows every key today. **Flow settings** (`ArgusFlowSettings`, `#/argus/<flow>/settings`)
  gets `PDF reader`, `Search`, `Reranker` and `Passages the reranker sees` as `Row`s; its verifier and adjudicator role
  rows stay as they are. `NO_OVERRIDES` gets the six keys as `null`. On both pages `null` means "not overridden", so
  `App setting` is offered only when the profile's own value is `null`.
- **Test it.** Under the settings card's buttons: a `Test it` button, disabled for viewers, while the profile's test is
  `running`, and while the form differs from the saved profile (title `Save first.`). It calls
  `POST /api/argus/profiles/{name}/test`, then polls `GET` every 5 s while `running`. A line under it shows the
  profile's last test, and for a profile that is not the default a second line the default's:
  `Last test: <s/page> s/page, <lost> spans lost, recall@<k> <recall> (<finished_at>)` and
  `<default name>: <s/page> s/page, ...` in the same form; `<s/page>` with 2 decimals or `cached` when `null`, `<lost>`
  = `report.lost_spans`, `<k>` = `report.k`, `<recall>` = `report.recall_at_k` as percent with one decimal or `n/a`,
  `<finished_at>` by `toLocaleString()`. `Testing…` while running; `Not tested yet.` with no test;
  `Test failed: <error>` on `failed`. Saving a changed profile does not clear its last test.
- **New from template.** In the Profiles card: a `New from template` select whose first option is
  `New from template…` (empty value), then the templates; after each pick it returns to that first option; picking one creates
  a profile named like the template (or `copyName(<template>, <existing names>)` when taken) with the template's
  settings, and selects it.
- Template and test responses are typed as `Served<S[...]>` in `types.ts`. After the change: a Playwright screenshot
  of the page in both themes and `/impeccable audit`, as the repo asks.

## Out of scope

- An embedding model per profile: the retrieval index stores MiniLM vectors only (`EMBED_MODEL = "minilm"`); another
  model needs vectors stored per model and the compute models service. A later spec.
- Chunking per profile: the index is shared by all runs and keyed by `CHUNKER_VERSION`.
- Parsing several documents in parallel processes: on 4 cores Docling already uses all of them; the scale path is the
  compute parse service on a GPU (`compute_parse_url`).
- The profile name on step 4 (plan F7, spec `argus-assist-review`).

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | no profiles stored | `GET /api/argus/profiles` | the `Standard` profile's `settings` has `parser`, `search`, `reranker`, `rerank_candidates`, `verifier_model`, `adjudicator_model` all `null` | holdout |
| AC-2 | 1 | a profile stored before this spec (an `argus_profiles` document without the new keys) | `GET /api/argus/profiles` | 200; that profile has the six keys `null` and its other settings unchanged | holdout |
| AC-3 | 1 | analyst | `POST /api/argus/profiles` named `Keys` with `standard_settings()` plus `parser: "text"`, `search: "words_and_meaning"`, `reranker: "colbert"`, `rerank_candidates: 30` | 201; `GET` returns those four values, and `verifier_model`, `adjudicator_model` `null` | holdout |
| AC-4 | 1 | analyst | `POST /api/argus/profiles` with `reranker: "fast"`, and once with `rerank_candidates: 4` | 422 both times | holdout |
| AC-5 | 1 | analyst | `POST /api/argus/profiles` with `model: "m-x"`, `verifier_model: "m-x"`; and once with `mode: "normal"`, `model: null`, `verifier_model: <MODES["normal"].llm_model>` | 422 both times; the details contain `The extractor model must differ from the verifier model (m-x).` and `... (<MODES["normal"].llm_model>).` | holdout |
| AC-6 | 1 | analyst | `POST /api/argus/profiles` with `search: "words"`, `reranker: "cross-encoder"` | 422; detail contains `The reranker needs search by words and meaning.` | holdout |
| AC-7 | 1 | the `Keys` profile of AC-3 | `run_params(<its settings>, "Keys")["settings"]` | contains `pdf_parser` `text`, `evidence_profile` `rerank`, `rerank_model` `colbert`, `evidence_rerank_top` 30 | unit |
| AC-8 | 1 | profiles: `search: "words"` / `search: "words_and_meaning"` / `reranker: "off"` (search null) / `verifier_model: "v-1"`, `adjudicator_model: "a-1"`; app `evidence_profile` `lean` | `run_params(...)["settings"]` of each | `evidence_profile` `fulltext` / `lean` / `lean` with no `rerank_model`; the last has `llm_verifier_model` `v-1` and `adjudicator_model` `a-1` | unit |
| AC-35 | 1 | app `evidence_profile` `rerank`, a profile with `search: "words_and_meaning"` and `reranker` `None` | the run's effective `Settings` | `evidence_profile` `rerank` (kept) | unit |
| AC-36 | 1 | a profile with `search: "words"`, a flow whose overrides set `reranker: "cross-encoder"` | start the flow | 400 with detail `The reranker needs search by words and meaning.`; no run created | unit |
| AC-37 | 1 | a run with profile `parser: "text"` | restart it from the `extract` step; resume it; start a scheduled run of a flow with that profile | each parse is called with settings whose `pdf_parser` is `text` | unit |
| AC-38 | 1 | a reviewed citation stamped with the hybrid version of preset `high_recall` (the env switch) | `reground_runs(...)` with the app version unchanged | handled as a `docling` citation: compared with `parser_version()` as today, not re-parsed with preset `tables` | unit |
| AC-9 | 1 | `standard_settings()` and each mode `cheap`, `normal`, `max` with no new key set | `step_overrides(...)` | none of `pdf_parser`, `evidence_profile`, `rerank_model`, `evidence_rerank_top`, `llm_verifier_model`, `adjudicator_model` is set (regression: today's runs unchanged) | unit |
| AC-10 | 1 | a `find_evidence` call in profile `rerank` with a reranker stand-in that records how many passages it got, 50 candidate passages | default settings; then `evidence_rerank_top=12` | the stand-in got 30 passages; then 12 | unit |
| AC-11 | 1 | a generated 3-page text PDF whose page 2 has no text | `parse_file_with_report(path, settings=<pdf_parser="text">)` | text is the three pages' `get_text("text")` joined by `"\n\n"` (page 2 `""`); `page_breaks` has 3 entries starting with 0; no table spans; `report["parser"]` `pymupdf-text`; `report["text_empty_pages"]` `[2]` | holdout |
| AC-12 | 1 | default settings, pymupdf installed | `parser_version()`, `parser_version(<pdf_parser="text">)`, `parser_version(<pdf_parser="hybrid">)` | the first equals `_remote_parser_version()`; the second ends with `|pdf=text`; the third contains `|hybrid=tables|` | holdout |
| AC-13 | 1 | pymupdf made unimportable (import stand-in) | parse a PDF and read `parser_version` with `pdf_parser="text"` | `report["parser"]` `pypdf`; the version ends with `|pdf=text-pypdf` | unit |
| AC-14 | 1 | no `ARP_PDF_HYBRID_*` env, pymupdf and pymupdf4llm installed, a Docling stand-in, `ARP_DOCLING_PAGE_CHECKPOINT_DIR=<tmp>` | `parse_file_with_report(path, settings=<pdf_parser="hybrid">)` on the parser-routing AC-8 PDF | `report["routing"]["preset"]` `tables` | holdout |
| AC-15 | 1 | the argus-bench small set, profile `Text` = `standard_settings()` with `parser: "text"` | `arp argus bench --profile Text --cases <file> --out r.json` | `r.json[0].settings.pdf_parser` `text`; `r.json[0].lost_spans` 0 | holdout |
| AC-16 | 1 | the same, a Docling stand-in that sleeps 0.2 s per page | `arp argus bench --profile Text --profile Standard ...` | `r.json[0].seconds_per_page` < `r.json[1].seconds_per_page` | unit |
| AC-17 | 1 | an extraction run started from a flow whose profile has `parser: "text"`, model calls by a stand-in, the parse function recorded | the run finishes | the parse was called with settings whose `pdf_parser` is `text`; the documents the run cites have a `parser_version` ending `|pdf=text`; `get_settings().pdf_parser` stayed `docling` | unit |
| AC-18 | 1 | `compute_parse_url` set, runs whose profiles have `parser: "text"` and `parser: "hybrid"`, and one with no `parser` | each run parses a PDF | the compute parse client was not called for the first two; it was called for the third | unit |
| AC-19 | 1 | a reviewed run whose citations carry the current `...|pdf=text` version | `reground_runs(...)` | `report.checked` 0; no new review decision | unit |
| AC-20 | 1 | any signed-in user, viewer included | `GET /api/argus/profiles/templates` | 200; names `["Fast (CPU)", "Accurate (GPU)"]` in that order; `Fast (CPU)` has `parser` `hybrid`, `reranker` `off`; `Accurate (GPU)` has `reranker` `cross-encoder`, `rerank_candidates` 40; `GET /api/argus/profiles` is unchanged by the call | holdout |
| AC-21 | 1 | slice 1's diff | `pytest tests/test_argus_profiles.py tests/test_argus_start.py tests/test_extraction_start.py tests/test_reground_parser.py tests/test_xbrl_publish.py <the argus-bench and parser-routing bench test files> tests/test_hybrid_pdf_parser.py tests/test_parse_report.py tests/test_local_files_cached.py tests/test_capture.py tests/test_doc_identity.py tests/test_risk_view.py tests/test_compute_client.py::test_parser_version_unchanged tests/test_parse_report.py::test_parser_version_unchanged` | all pass; the only edit allowed is adding the six new keys as `None` to the `ALL` and `QUICK` constants of `tests/test_argus_profiles.py` (listed in the PR); no other test edited or removed (regression: profiles, run start, hybrid parse, one-argument parse stand-ins, default parser version) | unit |
| AC-22 | 1 | the PR's generated files | `cd backend && python scripts/export_openapi.py && cd ../frontend && npm run gen:api && git diff --exit-code src/api` | exit 0; `openapi.json` has `/api/argus/profiles/templates` | unit |
| AC-23 | 2 | demo pack, `#/argus/settings` as analyst, no profiles stored | open the page | `READING` shows `PDF reader` with `App setting` selected and `Read scanned pages (OCR)`; `FINDING AND EXTRACTING` shows `Search`, `Reranker`, `Passages the reranker sees`; `CHECKING` shows `Verifier model`, `Adjudicator model` | holdout |
| AC-24 | 2 | AC-23 | choose `Text only (fastest, no tables)` under `PDF reader`, click `Save`, reload | `PDF reader` shows `Text only (fastest, no tables)`; `GET /api/argus/profiles` has `parser` `text` for `Standard` | holdout |
| AC-25 | 2 | AC-24, then `App setting` chosen again and saved | reload; `GET /api/argus/profiles` | `PDF reader` shows `App setting`; `parser` is `null` | holdout |
| AC-26 | 2 | AC-23, the stack restarted with `ARP_ARGUS_BENCH_CASES` = the argus-bench small set and `ARP_ARGUS_BENCH_DOCUMENTS_DIR` = its documents dir | pick `Fast (CPU)` in `New from template`; then pick it again | a profile `Fast (CPU)` is listed and selected, `PDF reader` shows `Hybrid (fast pages + Docling tables)`; the second pick adds `Fast (CPU) copy`; both remain after reload | holdout |
| AC-27 | 2 | AC-26, `Fast (CPU)` selected | click `Test it`, wait up to 180 s | while running the button is disabled and `Testing…` shows; then a line starting `Last test:` containing `s/page`, `spans lost` and `recall@`; a second line `Standard: Not tested yet.` | holdout |
| AC-28 | 2 | AC-27 finished | change `Evidence passages`, without saving | `Test it` is disabled with title `Save first.`; after `Save` it is enabled and the `Last test:` line is still shown | holdout |
| AC-29 | 2 | a test stored with `status` `failed`, `error` `FileNotFoundError: x` | open the profile | the line reads `Test failed: FileNotFoundError: x` | unit |
| AC-30 | 2 | a viewer on `#/argus/settings` | look at the settings card | `Test it` is disabled | holdout |
| AC-31 | 2 | step 3 of a new flow (`#/argus/<flow>/3`), the default profile with no new keys set | open `Settings (optional)` | `PDF reader`, `Search`, `Reranker`, `Passages the reranker sees`, `Verifier model`, `Adjudicator model` are listed | holdout |
| AC-32 | 2 | AC-31 | choose `Text only (fastest, no tables)` under `PDF reader` | `GET /api/argus/flows/<id>` has `settings.overrides.parser` `text`; `GET /api/argus/profiles` is unchanged | holdout |
| AC-39 | 2 | the flow settings page `#/argus/<flow>/settings` of a new flow | look at the rows | `PDF reader`, `Search`, `Reranker` and `Passages the reranker sees` are listed | holdout |
| AC-40 | 2 | AC-39 (default profile, no new keys set) | choose `Text only (fastest, no tables)` under `PDF reader`, then reload | `PDF reader` shows `Text only (fastest, no tables)`; `GET /api/argus/flows/<id>` has `settings.overrides.parser` `text`; `GET /api/argus/profiles` unchanged | holdout |
| AC-33 | 2 | the settings page at 390 px and 1440 px, both themes | screenshot | no element overflows horizontally; the `Test it` lines wrap inside the card | evaluator |
| AC-34 | 2 | slice 2's diff | `cd frontend && npm test -- argusProfiles ArgusSettingsPage ArgusSetup` | pass; no existing test removed (new keys added to fixtures are listed in the PR) | unit |

Must not change: a profile without the new keys runs exactly as before (AC-2, AC-9, AC-10 default, AC-21); the default
`parser_version()` and every cached parse and index (AC-12, AC-21); re-grounding of Docling citations (AC-19 covers
the new readers only).
