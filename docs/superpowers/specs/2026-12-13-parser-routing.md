# Parser routing: send only table pages to Docling

Status: Approved. Self-approved by thread "Verbessere Argus-Extraktion auf CPU und GPU" on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved; two critic passes, all findings fixed as suggested).
Slug: `parser-routing`
Risk: `risk:normal` (one routing preset, one report field, one retry; the hybrid switch and its default preset stay as
they are, so no parse result or cache on `main` changes)
Size: `S`, one PR. It builds on spec `transition-pipeline-v2` (PR #464) and spec `argus-bench` slice 1, and starts
after both are merged. The PR says
`Spec: parser-routing`.

## Summary

The hybrid PDF parser of PR #464 reads prose pages with PyMuPDF4LLM (51 to 128 ms per page on 4 CPU cores) and sends
table pages and scans to Docling (about 2 s per page). Measured on the two retrieval golden-set reports on
2026-12-12 (assessment page "Argus-Extraktion: Befunde und Plan", data in project files `extraction-assessment/`):

| Rule | SSAB (197 p, 110 with a table) | Heidelberg Materials (346 p, 169 with a table) |
|------|------|------|
| `high_recall` (branch default) | 160 pages to Docling (81 %), 99 % of table pages | 346 (100 %), 100 % |
| no vector rule | 147 (75 %), 96 % | 210 (61 %), 93 % |
| 3 or more lines with 2 numbers | 132 (67 %), 88 % | 170 (49 %), 80 % |
| 3 or more lines with 2 numbers, or 5 aligned rows | 155 (79 %), 97 % | 223 (64 %), 96 % |

"Table pages" are pages where a whole-document Docling parse found a table. Every rule kept all 60 gold spans exact.
The branch rule "5 or more vector drawings make a table" fires on every page of a designed report (median 177 drawings
per page at Heidelberg), so the hybrid parse was as slow as Docling alone. The last rule keeps 96 to 97 % of table
pages with Docling and sends a fifth to a third of the pages to the fast reader. It becomes a new preset, `tables`.
The default preset stays `high_recall`, so the hidden tests of spec `transition-pipeline-v2` keep their meaning; spec
`argus-profile-keys` makes the hybrid parser a profile choice that uses `tables`.

The switch stays off by default: switching it on changes `parser_version()`, so every cached parse and every index
would be rebuilt. Spec `argus-profile-keys` lets a settings profile choose the parser instead, so the default profile
keeps today's parse and a CPU profile can use the hybrid one.

Two small robustness items come with it: the bench reports how many pages each route took, and the offline model
download retries when Hugging Face answers 429 (seen during the measurement).

## What changes

1. **`numeric_rows`.** `pdf_router._count_numeric_rows(words) -> int`: words grouped into lines by
   `round(y0 / 4.0) * 4` (as `_count_aligned_rows` does); a line counts when at least 2 of its words pass
   `_is_financial_number`. `PageRoute` gets `numeric_rows: int = 0`, set by `classify_pdf_page` for pages that reach
   the table test.
2. **Preset `tables`.** `HybridPresetConfig` gets `min_numeric_rows: int | None = None`, and `min_vector_lines`
   becomes `int | None`. In `classify_pdf_page` a `None` threshold never matches, and the table test becomes:
   density rule (when `numeric_density_threshold` is not `None`), or `aligned_rows >= min_aligned_rows`, or
   `vector_lines >= min_vector_lines` (when not `None`), or `numeric_rows >= min_numeric_rows` (when not `None`).
   `numeric_density_threshold` also becomes `float | None` (and `min_numeric_tokens` is only read with it).
   `PRESET_CONFIGS["tables"] = HybridPresetConfig(numeric_density_threshold=None, min_numeric_tokens=0,
   min_aligned_rows=5, min_vector_lines=None, min_numeric_rows=3)`. `high_recall` and `balanced` keep their values and
   classify every page as before. The empty, decorative-photo, scanned and chart rules do not change.
3. **Setting.** `Settings.pdf_hybrid_preset` accepts `"tables"` as well (`Literal["high_recall", "balanced",
   "tables"]`); its default stays `"high_recall"` and `pdf_hybrid_routing_enabled` stays `False`.
4. **Route counts in the bench.** `parse_report["routing"]` gets `"docling_pages": <table_heavy + scanned>`. The
   `arp argus bench` report (spec `argus-bench`) gets `"routing"`. The bench parses with
   `local_files.parse_file_with_report` (which calls `parse_file_to_text_with_pages` through the module, so the
   argus-bench stand-ins still work unedited) and keeps `report.get("routing")`. If an argus-bench test patches
   `parse_file_to_text_with_pages` inside the bench module, the patch moves to
   `arp.ingestion.local_files.parse_file_to_text_with_pages` with the same stand-in and asserts, listed in the PR; that
   is not a weakened test. `"routing"` is: per profile, the sum over its documents of
   `text_only`, `table_heavy`, `scanned`, `empty` and `docling_pages` from each parse's `routing` report, or `null`
   when no parse had one (switch off, or the parse came from the cache); the stdout line gets
   `, <docling_pages>/<pages> pages to Docling` after `s/page` when it is not `null`.
5. **Model download retries.** `backend/scripts/jupyter_models.py`, command `fetch` only: `main` wraps each
   `load(key, offline=False)` call in a retry. An exception whose `exc.response.status_code` (when it has one) is 429 or
   500 to 599 is retried up to 4 more times, waiting `time.sleep` 2, 4, 8 and 16 seconds; any other exception fails at
   once as today. The line printed for a model that still fails is unchanged
   (`FAIL model cache <key>: <first line of str(exc), at most 200 chars>`).

## Out of scope

- Turning the hybrid parser on by default, and the profile key that picks the parser (spec `argus-profile-keys`).
- Parsing several documents in parallel processes (measured first in spec `argus-profile-keys`).
- GPU parsing: Docling uses a CUDA GPU when present (spec `transition-pipeline-v2`); no change here.

## Acceptance

Fixture: "a generated PDF" is made with PyMuPDF (`pymupdf.open()`, `new_page()`, `insert_text`, `draw_line`), so its
words and drawings are known.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a generated one-page PDF with 3 lines of text, each `Revenue 1,234 5,678` (the two numbers 200 pt apart), and nothing else | `classify_pdf_page(page, preset_config("tables"))` | `route` `table_heavy`, `numeric_rows` 3 | holdout |
| AC-2 | a generated one-page PDF with 2 such lines and 12 lines of prose without numbers | `classify_pdf_page(page, preset_config("tables"))` | `route` `text_only`, `numeric_rows` 2 | holdout |
| AC-3 | a generated one-page PDF with 30 lines of prose without numbers and 40 drawn horizontal lines | `classify_pdf_page` with `preset_config("tables")` and with `preset_config("high_recall")` | `tables`: `text_only`; `high_recall`: `table_heavy` | holdout |
| AC-4 | a generated one-page PDF with 6 lines, each 3 words without digits at 11 pt, each word starting 40 pt after the previous word's right edge (`x0` of next − `x1` of previous = 40) | `classify_pdf_page(page, preset_config("tables"))` | `route` `table_heavy` (aligned-rows rule), `numeric_rows` 0 | holdout |
| AC-5 | the test PDFs of `tests/test_hybrid_pdf_parser.py` | `classify_pdf_page` with `high_recall` and `balanced` | the same `route` per page as on PR #464's head (regression; that file's tests pass unedited) | unit |
| AC-6 | default settings (no `ARP_PDF_HYBRID_*` env) | `Settings().pdf_hybrid_preset`, `Settings().pdf_hybrid_routing_enabled`, `parser_version()` | `"high_recall"`, `False`, and `parser_version()` equal to `_remote_parser_version()` | holdout |
| AC-7 | `ARP_PDF_HYBRID_ROUTING_ENABLED=true`, `ARP_PDF_HYBRID_PRESET=tables`, `pymupdf` and `pymupdf4llm` installed | `parser_version()` | contains `|hybrid=tables|tf=` | holdout |
| AC-8 | `ARP_PDF_HYBRID_ROUTING_ENABLED=true`, `ARP_PDF_HYBRID_PRESET=tables`, `ARP_DOCLING_PAGE_CHECKPOINT_DIR=<tmp>`, a Docling stand-in, a generated 4-page PDF: page 1 the 12 prose lines of AC-2 without the number lines, page 2 the AC-1 table, page 3 empty, page 4 a grayscale PNG covering the page with no text | `parse_file_with_report(path)` | `report["routing"]` has `text_only` 1, `table_heavy` 1, `scanned` 1, `empty` 1, `docling_pages` 2 | holdout |
| AC-9 | the AC-8 setup, a cases file over that PDF, no profiles stored | `arp argus bench --cases <file> --out r.json` with the AC-8 env | `r.json[0].routing` is `{"text_only": 1, "table_heavy": 1, "scanned": 1, "empty": 1, "docling_pages": 2}`; the stdout line contains `, 2/4 pages to Docling` | unit |
| AC-10 | the same, switch off | `arp argus bench --cases <file> --out r.json` | `r.json[0].routing` null; the stdout line has no `pages to Docling` | unit |
| AC-11 | `jupyter_models.load` replaced by a stand-in that raises `requests.HTTPError(response=<Response with status_code 429>)` twice, then returns; `time.sleep` replaced by a recorder; `ARP_LAUNCH_MODELS=embed` | `main("fetch")` | stdout line `ok model cache embed`; recorded waits `[2, 4]`; exit code 0 | unit |
| AC-12 | the same, the stand-in always raises HTTP 404 | `main("fetch")` | no wait recorded; the stand-in was called once; stdout `FAIL model cache embed: <first line of str(exc), at most 200 chars>`; exit code 1 | unit |
| AC-14 | the same, the stand-in always raises HTTP 503 | `main("fetch")` | recorded waits `[2, 4, 8, 16]`; the stand-in was called 5 times; stdout `FAIL model cache embed: ...` as in AC-12; exit code 1 | unit |
| AC-13 | the retrieval golden set (`tests/golden/retrieval`, SSAB and Heidelberg Materials), 4 CPU cores | `ARP_PDF_HYBRID_ROUTING_ENABLED=true ARP_PDF_HYBRID_PRESET=tables arp argus bench --out on.json`, then the same with the switch off and `--out off.json` | `on.json[0].lost_spans` 0; `routing.docling_pages / pages` ≤ 0.80; `recall_at_k` ≥ `off.json[0].recall_at_k − 0.02`; the PR body lists both lines and both parse times | evaluator |
| AC-15 | the AC-8 setup | `parse_file_with_report(path)` | `page_breaks` has exactly 4 entries, the first 0, strictly ascending, and each entry is where that page's text starts in the joined text (one entry per PDF page on every route: fast, Docling, empty, scanned); needed by spec `walkthrough-pages` (PR #480) | holdout |

Must not change: `high_recall` and `balanced` classify as before (AC-5); with default settings nothing about a parse,
its version or its cache changes (AC-6).
