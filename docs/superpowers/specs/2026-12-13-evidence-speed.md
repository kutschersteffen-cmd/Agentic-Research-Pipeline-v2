# Evidence speed: no repeated work per field, and a chunker bump that costs minutes, not hours

Status: Approved. Self-approved by thread "Spezifiziere schnellere Evidenzsuche" on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved): five critic passes (14, 6, 7, 8 findings, all fixed; the fifth found one, fixed with its suggested wording). The rerank decision is the owner's card tap.
Slug: `evidence-speed`
Risk: `risk:normal` (no schema change, no Alembic revision, no response model change, no frontend change; ranking
results stay byte-identical)
Size: `M`, three PRs. Slices 2 and 3 can start at once; slice 1 starts after PR #545 (extraction-precision slice 1) has
merged or been closed. Each PR says `Spec: evidence-speed`.

## Summary

The performance review of v2 main on 2026-12-13 (thread "Prüfe Performance von ARPv2", page
https://claude.ai/artifact/4qQf2uCaXxivXrzhZYfhVE, scripts and raw numbers in project files
`perf-review-2026-12-13/`) measured the evidence service (`arp/retrieval/evidence.py::find_evidence`) on the RWE
report of the demo pack with the 72 fields of the demo run `extraction_ab475b6f3b99`, in a cloud container with 4 vCPU.
Docling was not installed there, so RWE was re-parsed with pypdf (one section, 2,116 chunks); the pack's own parse of
RWE is docling (801 sections, 2,911 chunker-1 chunks). The numbers below are that pypdf run; the acceptance rows
compare PR and merge base on the pack's docling parse, relative to each other:

| What | Measured | Cause |
|------|---------:|-------|
| `find_evidence`, profile `lean`, median per field | 266 ms | about half is `_bm25` / `_row_tokens`: the same ~650 candidate chunks are tokenized again for every field |
| Query vectors per field | 71 ms | `_vector_and_fuse` embeds the field's queries on every call; the 72 field questions are the same for every company |
| 24 fields serially / 4 threads / 8 threads | 6.5 s / 4.2 s / 4.5 s | the Python work holds the GIL |
| Rerank (profile `rerank`), median per field | 2.19 s | the bge cross-encoder on CPU; threads do not help |
| First run on a demo-pack report | 6 min 45 s (RWE, 2,116 chunks) | all 53,132 chunks of the pack have chunker version 1; main has `CHUNKER_VERSION = "2"` since 2026-12-12 (`46a2bed`), so `find_evidence` finds nothing and `field_evidence` re-indexes the report, embedding every chunk again with MiniLM (~190 ms per chunk on this CPU) |

Chunker 2 changed only the embedded string: a chunk whose page has footnotes it refers to now has them appended
(`sections.py::embedded_string`). `chunks_of` did not change in that commit, so where the outline (`sections_of`,
`arp/ingestion/outline.py`) still cuts a document the same way, a re-index puts its chunks at the same offsets with
the same text and heading path. Measured on the demo pack's parsed texts with today's code (every parse in its
`content.db`, 75,276 chunks): **1,309 chunks (1.7 %) get footnotes**; for the others the chunker-2 embedded string is
the chunker-1 string whenever offsets, text and heading path are unchanged, so their stored vector is still right.
How many of the pack's chunks meet that condition is only known on import (`outline.py` changed after the pack was
indexed); the import line reports it.

This spec removes the repeated work and makes a chunker bump cheap:

1. **Slice 1:** per-chunk token data and query vectors are computed once per process and reused.
2. **Slice 2:** re-indexing reuses stored vectors where the embedded string has not changed; the demo-pack import
   brings a stale index up to the current chunker itself.
3. **Slice 3:** the CI retrieval job writes per-field timings to `perf-report/evidence.json`, report-only.

Recall must not drop: the "Retrieval recall" CI job (gold set `tests/golden/retrieval/cases.json`, floor
`--min-recall 0.701`, main at 75.0 % recall@12 on 2026-12-13) must print the same recall@5 and recall@12 on every
slice's PR as on its merge base. Slices 1 and 2 change no ranking, so equal numbers are the expected result.

## Decisions taken while writing

- **Rerank stays as it is** (owner's card tap "Measure only, GPU later", 2026-12-13 12:35 Berlin): 30 candidates
  (`evidence_rerank_top`), bge cross-encoder. Fewer candidates or the small English reranker trade precision, which
  extraction-precision (PR #545, Max mode reranks on the Argus field path) is tuning now; moving the reranker to a GPU
  or arp-models belongs to the separate CPU/GPU assessment. This spec only reports rerank time (slice 3, with
  `ARP_EVIDENCE_PROFILE=rerank`).
- **No process pool.** With slice 1 the Python share per field falls to roughly a quarter. Parallel evidence across
  companies comes from several worker processes once the job engine (spec `postgres-job-engine`) runs more than one;
  a pool inside one process would duplicate that.
- **Tokens are cached in memory, not stored in Postgres.** A token column would need an Alembic revision
  (`risk:high`) and a backfill of every chunk; the in-process cache pays the tokenizing once per chunk per process,
  and a company's 72 fields hit the same chunks.
- **The demo pack is not rebuilt.** The import re-indexes stale documents itself in minutes (slice 2), and every
  rebuild adds ~360 MB to the history of `arp-demo-data`. A corporate environment that already imported the pack runs
  one command (see "Corporate environment").
- **Old chunks stay.** Chunker-1 rows are not deleted after a re-index: the audit package
  (`arp/db/audit_package.py`) joins a value's citation to its chunk to show parser and chunker version.

## What changes

### Slice 1: caches in the evidence service (`arp/retrieval/evidence.py`)

Starts from `main` after PR #545 merged (it adds `_Hits`, a per-chunk prefix lookup built from `_row_tokens`, and
stem terms to `_tsquery`); if #545 is closed unmerged, from `main` as it is then.

- **Per-chunk token data.** Everything `_bm25` and `_subquery_fulltext_order` derive from a chunk's text alone (the
  token counts of `_row_tokens`, their sum, and with #545 the `_Hits` lookup) is computed at most once per chunk per
  process and kept in a cache keyed by `chunk_id`. An entry is used only when the chunk's text equals the text it was
  computed from; otherwise it is computed again and replaced. The cache holds at most `TOKEN_CACHE_CHUNKS = 8192`
  chunks (a module constant), dropping the least recently used. What depends on the request (weights, document
  frequencies, the average length over the candidates) is computed per call as now.
- **Query vectors.** `_vector_and_fuse` takes the vector of each query text from a cache keyed by the text and the
  registry entry of the embed model (`arp.core.model_registry.entry("embed")`: key and revision). Texts not in the
  cache are embedded in one `embeddings.embed_texts` call, in query order, as now. The cache holds at most
  `QUERY_VECTOR_CACHE = 2048` texts (module constant), least recently used dropped. A failed or empty embed call
  caches nothing. `ARP_EVIDENCE_FAIL=vector` still makes the stage fall back (`vector_unavailable`) even when every
  vector is cached.
- Both caches are safe to use from several threads at once (Argus runs fields in parallel); a race may compute an
  entry twice, never return a wrong one or raise.
- An autouse fixture in `backend/tests/conftest.py` clears both caches before every test, so a vector or token entry
  of one test (many tests replace `embeddings.embed_texts` with their own fake vectors) never reaches the next.
- Nothing else changes: candidates, scores, order, near misses, stages and fallbacks of every package stay exactly
  as they are without the caches.

### Slice 2: vectors survive a re-index (`arp/retrieval/sections.py`, `arp/retrieval/index.py`, `arp/cli/documents.py`, `backend/scripts/demo_pack.py`, `docs/CORP_AGENT_INSTRUCTIONS.md`)

- `sections.py` gets `VECTOR_REUSE_FROM = ("1",)` beside `CHUNKER_VERSION`, with a comment: the chunker versions
  whose stored MiniLM vector a chunk may reuse when its embedded string has no footnotes; a chunker bump that changes
  `embedded_string` for a chunk without footnotes must set it to `()`.
- When `index_documents` indexes a document with `embed=True`, each new chunk gets its vector from the first source
  that has one:
  1. a `chunk_embeddings` row (model `minilm`) for the chunk's own `chunk_id` (for example vectors restored from a
     cache before the chunk rows exist);
  2. the `chunk_embeddings` row (model `minilm`) of a chunk with a `chunker_version` in `VECTOR_REUSE_FROM` and the
     same `doc_id`, `parser_version`, `char_start`, `char_end` and `text`, whose `document_sections` row's
     `heading_path` equals the heading path of the new chunk's section as `sections_of` cuts it now, when the new
     chunk's footnote list (`footnotes_for_chunk`, as `_vectors` computes it now) is empty;
  3. `embeddings.embed_texts`, in batches of `_EMBED_BATCH` as now, for the rest only.

  The lookups are reads before any write, so a failing embedder still leaves nothing half-indexed. `IndexCounts`
  gets `vectors_reused` (sources 1 and 2) and `vectors_embedded` (source 3); `summary()` stays as it is.
  `_embed_missing` (an indexed document without vectors) is unchanged. `embed=False` is unchanged: no vector is
  written or copied.
- `arp documents index` gets `--stale`: it selects only the registry documents (of the `--company` ones when named,
  else all) whose `doc_id` has `document_chunks` rows but none with the current `CHUNKER_VERSION`. Documents never
  indexed are left alone (`--all` alone still indexes them). `--stale` alone is a valid scope, like `--all`;
  `--stale --all` selects the same as `--stale` alone.
- `arp documents index`: when the run indexed at least one document with `--embed`, it prints
  `vectors: <reused> reused, <embedded> embedded` on the line before the summary line, which stays as it is.
- `demo_pack.py import`: directly before the table counts (so after `upgrade`, the folder moves, the theme-exposure
  sync and the documents-from-blobs copy), it indexes (with embedding) every `documents` row whose `doc_id` has
  `document_chunks` rows but none with the current `CHUNKER_VERSION` (the selection of `--stale`), with
  `index_rows(settings, content_store_for(settings), rows, embed=True)` on the `settings` the import was given (not
  the CLI's `get_settings()` store), and prints one line on stdout:
  - `ok document index: <n> documents brought to chunker <CHUNKER_VERSION> (<reused> vectors reused, <embedded> embedded)`
    when there were such documents; `<n>` counts the documents indexed. When `index_rows` counted some as
    unreadable, the line ends with `; <u> unreadable` after the closing parenthesis (still `ok`, exit code
    unaffected: those documents keep their old chunks and `field_evidence` re-indexes them when a run reads them);
  - `ok document index: current (chunker <CHUNKER_VERSION>)` when there were none;
  - `FAIL document index: <error>; run python -m arp documents index --stale once the MiniLM model is available` when
    indexing raised (`<error>` is the exception's message). The import still runs the table counts and builtins,
    then returns exit code 1.

  Documents with no chunks at all are not indexed here (the pack never indexed them). Run and desk documents outside
  the `documents` registry are not touched; `field_evidence` re-indexes them when a run uses them, as now.
- `docs/CORP_AGENT_INSTRUCTIONS.md`: the import step says the import may take a few minutes longer when it brings the
  document index up to a new chunker, and the corporate-environment paragraph below is added.

### Slice 3: per-field timings in CI, report-only (`arp/cli/golden_set.py`, `arp/golden_set/retrieval.py`, `.github/workflows/ci.yml`)

- `arp golden-set retrieval` gets `--timings-out PATH`. With it, after the recall pass, the command runs
  `field_evidence` a second time for every field it ranked, in the same order, and writes `PATH` (parent folders
  created) as JSON with exactly these keys:
  `{"profile": <settings.evidence_profile>, "fields": <fields_ranked>, "pass1_median_ms": <int>, "pass2_median_ms": <int>, "pass2_p90_ms": <int>, "budget_pass2_median_ms": 150, "within_budget": <pass2_median_ms <= 150>}`
  for profile `lean`; for any other profile `budget_pass2_median_ms` and `within_budget` are `null`.
  Pass 1 is the recall pass's `seconds` list; pass 2 the second run's; milliseconds rounded to whole numbers; p90 is
  the value at index `floor(0.9 * (n - 1))` of the sorted list. Recall, its printed line and the exit code do not
  depend on the timings. Without `--timings-out` nothing changes. When `--embed-model`/`--rerank-model` select more
  than one combination, `--timings-out` makes the command print `--timings-out takes one combination` to stderr and
  exit 2 before any work.
- The "Retrieval recall" job passes `--timings-out ../perf-report/evidence.json`, appends
  `Evidence timing: pass 2 median <pass2_median_ms> ms per field (budget 150 ms)` to `$GITHUB_STEP_SUMMARY`, and
  uploads `perf-report/evidence.json` as artifact `perf-report-evidence` (pinned `actions/upload-artifact` as
  elsewhere in `ci.yml`). The budget never fails the job (report-only until 2026-12-28, the owner's two-week rule for
  time budgets); the perf-harness nightly reads `perf-report/*.json` (thread "Prüfe Performance von ARPv2").
- Slice 3 runs only `lean` in CI. Rerank time is measured by running the same command with
  `ARP_EVIDENCE_PROFILE=rerank` (by hand, or as a step the perf-harness nightly may add); no PR job downloads the
  reranker.

## Corporate environment

- **New install:** the usual `demo_pack.py import` brings the document index to chunker 2 on its own (slice 2): chunks
  whose embedded string did not change reuse their vectors (98.3 % of the pack's chunks by today's cut, if the outline
  is unchanged), the rest are embedded. Its `ok document index` line says how many.
- **Already imported:** after pulling a `main` that has slice 2, run once from `backend/`:
  `python -m arp documents index --stale`. It re-indexes only the documents the pack had indexed (19 of its 61
  registry rows), prints `vectors: <r> reused, <e> embedded`, then the summary line. A second run prints
  `indexed 0 documents, 0 sections, 0 chunks (0 unchanged, 0 unreadable)`.
- Both need the MiniLM model the lean profile already uses; no new download, no new package.

## Budgets (for the perf-harness report)

| Budget | Value | Measured by | Gate |
|--------|-------|-------------|------|
| Evidence per field, `lean`, warm (pass 2 median), retrieval gold set on the CI runner | ≤ 150 ms | slice 3, `perf-report/evidence.json` | report-only until 2026-12-28 |
| Evidence per field, `rerank`, 30 candidates, CPU | reported, no budget until the CPU/GPU assessment | slice 3 with `ARP_EVIDENCE_PROFILE=rerank` | report-only |
| SQL statements per `find_evidence` call | the same for a document of 40 and of 400 chunks | AC-9 | unit test on every PR |
| First cited evidence on an indexed report, fresh process | ≤ 3 s | procedure P's first call (Acceptance setup), reported by the evaluator in its notes | report-only |
| Batch: 1,000 issuers × 72 fields, `lean`, 4 cores | < 1 h | not in this spec (needs several job-engine workers) | none |

## Non-goals

- Reranker speed, candidate count or model (see Decisions), Docling and other parsing speed (CPU/GPU assessment),
  the stemming and Max-mode changes of extraction-precision.
- A process pool, and any change to how many fields or companies run in parallel.
- A new table, column, index or Alembic revision; deleting chunker-1 chunks; rebuilding the demo pack.
- Any change to ranking: which chunks are candidates, their scores and their order.

## Acceptance

**Setup of the `unit` rows.** As `backend/tests/test_evidence_service.py` and `tests/test_document_index_pg.py`:
the `pg` fixture, `Settings(postgres_dsn=pg, evidence_profile="lean", rerank_enabled=False)`, documents built with
`source(...)` and indexed with `index_documents(..., embed=True)`, the embedder replaced by a stand-in whose vector
depends on the text (distinct texts get distinct vectors, as the conftest `BagOfWordsEmbedder`) and that counts the
texts it receives. "Fresh caches" means both slice-1 caches emptied (a test
helper may clear them). "Dump" means `EvidencePackage.model_dump()`.

**Setup of the `evaluator` rows.** An empty database with `create extension vector`; from `backend/`,
`python scripts/demo_pack.py import <arp-demo-data checkout>/arpv2-demo-pack.tar.gz` (arp-demo-data `main` at
`1e0e57c` or later, after `python reassemble.py`), with the code of the PR under test unless the row says otherwise.
**Procedure P** (one fresh Python process from `backend/`): settings `get_settings()` with `evidence_profile` `lean`
and `rerank_enabled` false; the document is registry row `doc_e0ae54333a39f04b` (RWE) loaded as
`arp.retrieval.index._load(row, store)` with the document content store `arp documents index` uses; the fields are
the 72 of `<runs_dir>/extraction_ab475b6f3b99/schema.json` in file order. Call
`arp.extraction.field_graph.field_evidence(field, [doc], settings)` for each field in order (pass 1), then again for
each (pass 2), timing each call with `time.perf_counter()`. Report: the first call's seconds, the median of pass 1
without the first call, the median of pass 2. A comparison with the merge base runs P on both commits against the
same database (index current under both: run P once on the PR first, since its import step or `documents index`
brings the index to chunker 2; on a commit without slice 2, that first run re-indexes the document itself and is
discarded), alternating three runs each. For each commit take the median of its three per-run medians; AC-11 and
AC-12 compare those two numbers.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | An indexed document of 3 sections and 40 chunks; request R with query, 2 `queries` and 3 `keywords`, `field_id` set, `spread` true | `find_evidence(R)` twice in one process, the first with fresh caches | The two dumps are equal | unit |
| AC-2 | The document of AC-1; request R2 with other keywords than R | `find_evidence(R)` then `find_evidence(R2)` in one process, starting with fresh caches; separately `find_evidence(R2)` with fresh caches | The dump of the second call equals the dump of the separate call | unit |
| AC-3 | The document of AC-1, 5 requests with different keywords whose candidates overlap | the 5 `find_evidence` calls in one process with fresh caches, the module's `financial_tokenize` wrapped to record its arguments | `financial_tokenize` is called at most once per `chunk_id` over the 5 calls (every chunk text of the document is distinct) | unit |
| AC-4 | AC-1 run once (caches warm); then the `document_chunks.text` of one candidate chunk is updated to a different text that still matches R's keywords (same `chunk_id`) | `find_evidence(R)`; separately `find_evidence(R)` with fresh caches | The two dumps are equal | unit |
| AC-5 | An indexed document of 8,300 chunks that all match one keyword, profile `fulltext` | `find_evidence` with that keyword | The token cache holds 8,192 entries afterwards | unit |
| AC-6 | The document of AC-1, request R (3 distinct query texts after `_dedup_queries`) | `find_evidence(R)` twice with fresh caches before the first | The stand-in embedder received 3 texts in the first call and 0 in the second | unit |
| AC-7 | AC-6 done; request R3 whose query texts are 1 of R's and 2 new ones | `find_evidence(R3)` | The stand-in embedder received exactly the 2 new texts, in R3's query order, in one call; the dump equals `find_evidence(R3)` with fresh caches | unit |
| AC-8 | AC-6 done; `ARP_EVIDENCE_FAIL=vector` set | `find_evidence(R)` | `fallbacks` is `["vector_unavailable"]` and `stages` contains neither `vector` nor `fuse` | unit |
| AC-8b | Fresh caches; the stand-in embedder raises on its first call and works after | `find_evidence(R)` twice | The first package has `fallbacks` `["vector_unavailable"]`; in the second call the embedder received all 3 texts, and its dump equals a fresh-cache run with a working embedder | unit |
| AC-8d | `TOKEN_CACHE_CHUNKS` and `QUERY_VECTOR_CACHE` patched to 10; the 5 requests of AC-3 | 8 threads each run the 5 requests 20 times | No call raises; every dump equals the dump of the same request run serially with fresh caches; afterwards the token cache holds at most 10 entries and the query-vector cache at most 10 | unit |
| AC-8e | Both caches patched to size 2 | token data (or query vectors) for A and B computed, A used again, then C computed; then A and B used once more | B is computed again (tokenized or embedded) and A is not | unit |
| AC-8f | AC-6 done; `arp.core.model_registry.entry("embed")` patched to return the same entry with another revision | `find_evidence(R)` | The stand-in embedder received all 3 texts again | unit |
| AC-8c | 2,100 distinct query texts embedded through `find_evidence` calls | after the last call | The query vector cache holds 2,048 entries | unit |
| AC-9 | Two indexed documents of 40 and 400 chunks, the same request (query, 2 `queries`, keywords matching chunks in both) | `find_evidence` on each, with fresh caches, counting SQLAlchemy `before_cursor_execute` events on the engine | The two statement counts are equal and greater than 0 | unit |
| AC-10 | Slice 1's PR | its "Retrieval recall" CI job and the same job on its merge base | Both print the same `recall@5` and `recall@12` values | evaluator |
| AC-11 | The demo pack, procedure P | P on the slice-1 PR and on its merge base | Median of pass 2 on the PR at most 0.5 times the merge base's | evaluator |
| AC-12 | The demo pack, procedure P | P on the slice-1 PR and on its merge base | Median of pass 1 (without the first call) on the PR at most 0.75 times the merge base's | evaluator |
| AC-13 | The demo pack, procedure P | P on the slice-1 PR and on its merge base | For every field, the chunk ids of the passages `field_evidence` returns in pass 2 on the PR equal those of the merge base, in the same order | evaluator |
| ~~AC-14~~ | | | Retired before approval: a report-only number has no pass/fail; it is in Budgets | |
| AC-15 | A document indexed under chunker `"1"` only (indexed with `CHUNKER_VERSION` patched to `"1"` in `sections` and `index`), every chunk with a vector; one of its pages is short enough to be a single chunk and holds a sentence ending `Scope 3 emissions 1)` and, as the page's last line, `1) Scope 3 only`; no other chunk of the document contains `1)`, `(1)`, `[1]` or `¹` | `index_documents([doc], embed=True)` with chunker `"2"` | The stand-in embedder received exactly 1 text, the embedded string of that chunk | unit |
| AC-16 | AC-15 done | read `chunk_embeddings` | Every chunker-2 chunk except the footnoted one has a `minilm` vector equal to the chunker-1 chunk's at the same `char_start`/`char_end`; the returned `IndexCounts` has `vectors_reused` = chunk count − 1 and `vectors_embedded` = 1 | unit |
| AC-17b | As AC-15, but before re-indexing the `heading_path` of the `document_sections` row of one non-footnoted chunker-1 chunk is changed to `["Other"]` | `index_documents([doc], embed=True)` with chunker `"2"` | The stand-in embedder received the embedded strings of the footnoted chunk and of every chunker-2 chunk in that section, each once, and no other text | unit |
| AC-17 | As AC-15, but before re-indexing the `text` of one chunker-1 chunk (no footnote) is updated to other text | `index_documents([doc], embed=True)` with chunker `"2"` | The stand-in embedder received exactly 2 texts: the embedded string of the footnoted chunk and the embedded string of the chunker-2 chunk at the changed chunk's `char_start`/`char_end` | unit |
| AC-18 | As AC-15, but the old chunks were written with chunker version `"0"` (not in `VECTOR_REUSE_FROM`) | `index_documents([doc], embed=True)` with chunker `"2"` | The stand-in embedder received every chunk's embedded string (chunk count texts) | unit |
| AC-19 | `chunk_embeddings` rows (model `minilm`) exist for every `chunk_id` the document will get, and no `document_chunks` rows | `index_documents([doc], embed=True)` | The stand-in embedder received 0 texts; the stored vectors are unchanged; `vectors_reused` equals the chunk count | unit |
| AC-20 | A document indexed under chunker `"1"` with vectors | `index_documents([doc], embed=False)` with chunker `"2"` | No `chunk_embeddings` row exists for any chunker-2 chunk of it | unit |
| AC-21 | A failing stand-in embedder, a document as in AC-15 | `index_documents([doc], embed=True)` with chunker `"2"` | It raises; the document has no `document_chunks` row with `chunker_version` `'2'`, and no `chunk_embeddings` row exists for a chunk id of the document that contains `_2_` | unit |
| AC-22 | A registered document with n chunker-`"1"` chunks and vectors (the footnote set-up of AC-15), its parsed text in the content store; `CHUNKER_VERSION` `"2"` | `arp documents index --stale` | Output is `vectors: <n-1> reused, 1 embedded` then `indexed 1 documents, 0 sections, <n> chunks (0 unchanged, 0 unreadable)` (n chunks, the footnote set-up of AC-15; the sections exist from chunker 1, so none is new) | unit |
| AC-23 | AC-22 done | `arp documents index --stale` again | Output is exactly `indexed 0 documents, 0 sections, 0 chunks (0 unchanged, 0 unreadable)` (no `vectors:` line) | unit |
| AC-23b | The registry holds the stale document of AC-22 and a second registered document with parsed text and no chunks | `arp documents index --stale` | `indexed 1 documents, ...`; the second document still has no `document_chunks` row | unit |
| AC-24 | `demo_pack.py import` of a package (built as in `tests/test_demo_pack_pg.py`) whose database has one registered document with n chunker-1 chunks and vectors, the footnote set-up of AC-15, and its parsed text in the package's `document_store_dir` folder | the import | It prints `ok document index: 1 documents brought to chunker 2 (<n-1> vectors reused, 1 embedded)` and exits 0 | unit |
| AC-23c | Two registered companies A and B, each with one document set up as in AC-22 | `arp documents index --stale --company <A>` | Prints `indexed 1 documents, ...`; B's document still has only chunker-`'1'` chunks | unit |
| AC-24b | The package of AC-24 plus a second registered document with chunker-1 chunks, a `source_url`, no `local_path` and no parsed text in `document_store_dir` | the import | It prints `ok document index: 1 documents brought to chunker 2 (<n-1> vectors reused, 1 embedded); 1 unreadable` and exits 0 | unit |
| AC-25 | The same import, the document already at chunker 2 | the import | It prints `ok document index: current (chunker 2)` | unit |
| AC-26 | The import of AC-24 with a stand-in embedder that raises `RuntimeError("no model")` | the import | It prints `FAIL document index: no model; run python -m arp documents index --stale once the MiniLM model is available`, then the table-count lines, and exits 1 | unit |
| AC-27 | An empty database, the slice-2 PR | `demo_pack.py import` of arp-demo-data `main` | Exit code 0; every stdout line starts with `ok `; the `ok document index:` line names more than 0 documents, and has no `unreadable` part; the AC matrix reports the share `<embedded> / (<reused> + <embedded>)` and the import's wall time (no threshold on either) | evaluator |
| AC-28 | AC-27 done | `SELECT count(DISTINCT doc_id) FROM document_chunks WHERE chunker_version = '2' AND doc_id IN (SELECT doc_id FROM documents)` and the same for `'1'` | The two counts are equal | evaluator |
| AC-29 | AC-27 done | `python -m arp documents index --company <company_id of documents row doc_e0ae54333a39f04b>` | Prints `indexed 0 documents, 0 sections, 0 chunks (<m> unchanged, 0 unreadable)`, m = that company's `documents` row count | evaluator |
| AC-30 | AC-27 done, procedure P on the slice-2 PR | the first call of P | Takes at most 60 s (a stale index made the first field re-embed the whole report: 6 min 45 s for the pypdf parse of RWE) | evaluator |
| AC-31 | Slice 2's PR | its "Retrieval recall" CI job and the same job on its merge base | Both print the same `recall@5` and `recall@12` values | evaluator |
| AC-32 | The set-up of `tests/test_retrieval_cases.py::test_cases_mode_reports_recall_stale_spans_and_min_recall` (local cases file, stand-in document, `--no-hybrid --no-rerank`), profile `lean` | `arp golden-set retrieval --cases <file> --timings-out <tmp>/x/evidence.json` | The file exists; its keys are exactly `profile`, `fields`, `pass1_median_ms`, `pass2_median_ms`, `pass2_p90_ms`, `budget_pass2_median_ms`, `within_budget`; `fields` equals the report's `fields_ranked`; `budget_pass2_median_ms` is 150; `within_budget` equals `pass2_median_ms <= 150`; `profile` is `lean` | unit |
| AC-32c | The set-up of AC-32 with a cases file of 10 fields (all ranked), and the clock the timing code reads replaced by a stand-in, so the 10 pass-2 calls take 10, 20, …, 100 ms | the command with `--timings-out` | `pass2_median_ms` is 55, `pass2_p90_ms` is 90, and `pass1_median_ms` equals `round(1000 × median_seconds_per_field)` of the `--out` report from the same command (the report itself gains no new key) | unit |
| AC-32b | The set-up of AC-32 with `ARP_EVIDENCE_PROFILE=fulltext` | the same command | `profile` is `fulltext`; `budget_pass2_median_ms` and `within_budget` are `null` | unit |
| AC-33 | The set-up of AC-32, field evidence slowed by a stand-in to 200 ms per call, recall above `--min-recall` | the command with `--timings-out` | Exit code 0; `within_budget` is false | unit |
| AC-34 | The set-up of AC-32 | the command without `--timings-out`, and again with it | Without it no file is written and `field_evidence` is called exactly `fields_ranked` times; the two stdouts are equal except the two seconds values of the recall line; same exit code | unit |
| AC-34b | The set-up of AC-32 | the command with `--embed-model minilm,e5-large --timings-out <tmp>/evidence.json` | stderr contains `--timings-out takes one combination`, exit code 2, no file written | unit |
| AC-35 | Slice 3's PR | its "Retrieval recall" CI job | The step summary contains a line matching `Evidence timing: pass 2 median \d+ ms per field \(budget 150 ms\)`, and the run has an artifact `perf-report-evidence` holding `evidence.json` with the keys of AC-32 | evaluator |
| AC-37 | Slice 2's PR | read `docs/CORP_AGENT_INSTRUCTIONS.md` | The import step says the import may take a few minutes longer when it brings the document index to a new chunker, and the file contains the already-imported step `python -m arp documents index --stale` | evaluator |
| AC-36 | Slice 3's PR | its "Retrieval recall" CI job and the same job on its merge base | Both print the same `recall@5` and `recall@12` values | evaluator |

Must not change: ranking (AC-1, AC-2, AC-4, AC-8d, AC-10, AC-13, AC-31, AC-36), the vector fallback (AC-8, AC-8b), a failing
embedder leaving nothing half-indexed (AC-21), `--no-embed` (AC-20), the `arp documents index` summary line (AC-22,
AC-23, AC-29), the golden-set retrieval output without `--timings-out` (AC-34).

No `holdout` rows: every behaviour here is inside the backend (cache hits, embedder calls, CLI and import output,
timings) and no HTTP route exposes it; the holdout tests drive the running app only. The independent checks are the
`evaluator` rows, run by a separate agent on the demo pack and the PR's CI.
