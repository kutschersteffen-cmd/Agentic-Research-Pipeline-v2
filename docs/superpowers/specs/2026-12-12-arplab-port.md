# Port from arp-lab: index fixes and local annual-report index

Status: Approved. Self-approved by the dispatcher thread on 2026-12-12 under the owner's standing rule (spec approval after all spec-critic findings are resolved; four critic passes, last findings fixed as suggested). Scope chosen by the owner by card on 2026-12-12, 20:44 UTC.
Slug: `arplab-port`
Risk: `risk:normal` (backend and CLI only; no API model, no schema change, no migration, no golden-set path)
Size: `M`, two slices, one PR each. Each PR says `Spec: arplab-port`; the Acceptance table has a Slice column, and a
slice's PR runs only the rows of its slice and the earlier slice.

## Summary

`kutschersteffen-cmd/arp-lab` started as a copy of v2 (`4d504d5`, same tree as v2 `fd1c0bf`) and gained fixes and tools
while the analyst agent was built there. The owner chose on 2026-12-12 (cards, 20:44 UTC) to bring two parts into v2;
everything else stays in the lab:

1. **Slice 1, general fixes.** The arp-lab diff `4d504d5..bc61189` (arp-lab `main`) limited to these files, which applies
   cleanly on v2 `main` `9144a92`:
   `backend/arp/retrieval/index.py`, `backend/arp/ingestion/outline.py`, `backend/arp/reporting/storyline.py`,
   `backend/arp/cli/taxonomy.py`, `backend/arp/retrieval/evidence.py`, `backend/arp/db/company_universe.py`,
   `backend/tests/test_document_index_pg.py`, `backend/tests/test_taxonomy_schema.py`.
2. **Slice 2, the local annual-report index.** From arp-lab `main`: `backend/arp/retrieval/annual_index.py`,
   `backend/arp/retrieval/local_ingest.py` (with the phantom fix of arp-lab PR #48), the `annual-index`, `ingest-local`
   and `coverage` commands of `backend/arp/cli/documents.py`, and `backend/tests/test_annual_index.py`. It serves the
   corporate workspace, where reports arrive as local files: register them under the ledger company, index the latest
   one per company, count coverage.

The builder ports the code as it is in arp-lab, minus what this spec leaves out, and adapts imports to v2. Where this
text and the arp-lab code differ, this text wins.

## What changes

### Slice 1: general fixes

1. **NUL bytes.** Postgres text cannot hold `\x00`. `index_documents` and the registry loader (`index._load`) replace
   every `\x00` in a document's text with one space before chunking, so every character offset stays the same.
2. **Text pages for HTML filings.** New `arp.ingestion.outline.text_page_breaks(text: str, size: int = 3000) -> list[int]`
   (constant `TEXT_PAGE_CHARS = 3000`): page starts, `0` first; while more than `size` characters remain after the
   current start, the next start is one past the last `\n` in the final fifth of the span (`[start+size-size//5,
   start+size)`), or `start+size` when that window has no `\n`. A registry document counts as HTML when its
   `local_path`, else its `source_url`, lower-cased and cut at `?`, ends in `.htm`, `.html` or `.xhtml`. When such a
   document has no parsed page breaks, `index._load` uses `text_page_breaks(full_text)`, so its chunks and sections
   carry those page numbers. Other documents keep their parsed page breaks (none means page 1).
3. **`index_rows` and `repage_row`.** `index_registry` delegates to new `index_rows(settings, store, rows, *, embed)`,
   which indexes the given registry rows one at a time (same counts as today). New
   `repage_row(settings, store, row) -> int`: for an HTML document whose stored chunks all say page 1, rewrites the
   `page` of each chunk and the `page_start`/`page_end` of each section to the text pages of item 2 and returns how
   many chunks changed; it returns `0` and writes nothing for a non-HTML document, a document with any chunk past
   page 1, or one whose content cannot be loaded.
4. **Storyline field limits.** The deck prompt (`reporting/storyline._DECK`) states the per-item limits the deck
   renderer applies, word for word as in arp-lab: each figure a `value` of at most 8 characters and a `label` of at
   most 4 words; each closing action a `text` of at most 12 words, an `owner` of at most 3 words and a `when` of at
   most 10 characters; and the sentence `An item over its limit is dropped.`
5. **CLI ratify registers the schema.** `arp taxonomy ratify` does what the API's ratify does: after a successful
   ratify it saves `build_taxonomy_schema(ratified)` to the `SchemaRegistry` (not released). If that save raises, the
   ratify still succeeds: stderr gets `Could not register the schema: <error>` and the exit code stays 0.
6. **Helpers made public**, for slice 2: `arp.retrieval.evidence.keyword_tsquery(keywords) -> str | None` (the OR query
   `find_evidence` builds from keywords alone; `None` when nothing is left to search),
   `arp.db.company_universe.recent_annual_filing(as_of)` (the SQL condition "annual-report doc type, published in the
   `ANNUAL_DOC_MAX_AGE_DAYS` window up to and including `as_of`"), and `company_universe._identifiers` renamed to
   `identifiers` (its callers updated; `arp/db/company_view.py` keeps its own, different `_identifiers`). `filings_coverage` uses `recent_annual_filing`; its output does not change.

### Slice 2: local annual-report index

Three `arp documents` commands, ported from arp-lab:

- **`annual-index`** `[--universe msci_world] [--universe-file F] [--as-of YYYY-MM-DD] [--limit N] [--embed/--no-embed]`.
  For each company of the universe it picks the latest registered annual report published in the 548 days up to
  `--as-of` (default today; the window is `ANNUAL_DOC_MAX_AGE_DAYS`), and full-text indexes it with `index_rows`
  (vectors only with `--embed`). A report already indexed is not loaded again; `repage_row` runs on it instead.
  `msci_world` = ledger companies with a current classification of source `strata_msci_world`. `--universe-file`
  reads an index holdings `.xlsx` (header row with `Name` and `ISIN`; only rows whose `Type of Security` is `Aktien`,
  `Depository Receipts` or `Preferred Stock`, or all rows when that column is absent) or a universe `.csv`/`.json`
  (`arp.universe.load_company_universe`), keeps file order, and registers in the ledger the file companies it does
  not know yet. One company failing never stops the others. The port removes arp-lab's fetch path entirely:
  `index_latest_annual_reports` takes no `registry`, and `_fetch`, `_stamp_published`, `_company_refs`, `universe_key`
  and `FETCH_CONCURRENCY` are not ported. Output: progress lines `<done>/<total> companies` every
  50 companies and at the end, then the summary (a universe file is registered whole; `--limit` then keeps the first N of
  it in file order, or of the named universe by name)
  `<i> indexed, <u> unchanged, <r> unreadable, <n> without a recent annual report, <f> failed` (plus
  `, <c> chunks got text pages` when `c > 0`), then one stderr line `  <company name>: <error>` per failure. Exit 0.
- **`ingest-local --manifest M --files DIR`**. Manifest CSV columns: `file` and `published` (both required), `isin`
  and/or `company_id` (the company's universe id, used when there is no ISIN), optional `title`, `url`. Per row: the
  file (which must lie inside `DIR`) is copied to `<ARP_DOCUMENTS_DIR>/<ledger UUID>/10-K/`, the ledger UUID is
  recorded as a `UNIVERSE` identifier of that company if it is not yet, a registry holding only
  `LocalFileDocumentSource` (`arp/ingestion/local_files.py`) registers it (never the full `_registry()`: that would ask
  EDGAR and other network sources), and the
  document's `published_at`, `title` (default: file name) and `source_url` are set from the manifest. Output
  `<n> files registered, <p> problems`, then one stderr line `  <isin or company_id> <file>: <why>` per problem.
  The four row problems are `file not found in the folder`, `published must be YYYY-MM-DD, got '<value>'`,
  `company not in the ledger` (also for a row with neither `isin` nor `company_id`), `the file could not be parsed`,
  plus the phantom message of AC-37. A file that fails to parse stays copied in the target folder. Exit 0 unless the manifest lacks a required column.
- **`coverage --universe X [--universe-file F] [--as-of] [--missing out.csv]`**. Only reads. Prints
  `<X>: <indexed>/<total> companies with their latest annual report in the full-text index`. `--missing` writes a CSV
  with header `name,isin,country,reason`.

Errors on all three: unknown universe, unreadable universe file, bad date -> stderr message and exit 2.

## Non-goals

- No download commands: arp-lab's `fetch-hkex` (`hkex_reports.py`), `fetch-urls` (`url_reports.py`) and
  `resolve-leis` stay in the lab, and `annual-index` has **no `--fetch` option** (downloads do not work in the
  corporate environment; reports come in through `ingest-local`). `annual-index`, `ingest-local` and `coverage` make no HTTP request.
- Not the analyst agent (`arp/analyst`, its routers, `AgentTurnRequest.routes`, Quellen slides, prefilter, rating
  `create_prepared`), the Weltgraph scripts, early warning or the unmerged round-4 branch.
- No new API endpoint, UI, migration or dependency.

## Acceptance

Holdout rows run the CLI in-process (Typer `CliRunner` on `arp.cli` apps) against a Postgres test database, so
rows that patch code (AC-23, AC-44, AC-49) are deterministic. Fixtures: a Postgres test database migrated to head; a ledger with companies `Alpha`, `Beta`, `Gamma` each holding a
current `strata_msci_world` classification and an ISIN; reports registered in the documents registry with a stored
parsed text; `AS_OF = 2026-12-01` passed as `--as-of`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | A `SourceDocument` whose `full_text` is `"One\nTwo\x00Three\n"` | `index_documents([doc], settings, embed=False)` | `counts.documents == 1`; no stored chunk text contains `\x00`; a chunk contains `"Two Three"` | holdout |
| AC-2 | 1 | A registered document whose stored parsed text contains `\x00` | `arp documents index --all` | exit 0; the document has chunks; no chunk text contains `\x00` | holdout |
| AC-3 | 1 | `text = "a" * 10_000` (no line break) | `text_page_breaks(text)` | `[0, 3000, 6000, 9000]` | holdout |
| AC-4 | 1 | `text = "a" * 2_500 + "\n" + "b" * 2_000` | `text_page_breaks(text)` | `[0, 2501]` | holdout |
| AC-5 | 1 | `text = "short text"` | `text_page_breaks(text)` | `[0]` | holdout |
| AC-6 | 1 | A registered annual report with no `local_path`, `source_url` ending `.htm`, no parsed page breaks, text `"a" * 10_000` | `arp documents index --all` | its chunks' distinct `page` values are a subset of `{1,2,3,4}` and include `4` | holdout |
| AC-7 | 1 | Same text as AC-6, registered with no `local_path` and no `source_url` | `arp documents index --all` | every chunk has `page == 1` | holdout |
| AC-8 | 1 | The AC-6 document indexed, then every chunk's `page` set to 1 in the database | `repage_row(settings, store, row)` | returns a number > 0; afterwards the chunks' pages are those of AC-6 | holdout |
| AC-8b | 1 | The AC-8 state after `repage_row` | read the document's sections | the first section has `page_start == 1`; the last section has `page_end == 4` | holdout |
| AC-9 | 1 | The AC-8 state after one `repage_row` call | `repage_row` again | returns `0`; no chunk row changes | holdout |
| AC-10 | 1 | The AC-7 (non-HTML) document indexed | `repage_row(settings, store, row)` | returns `0` | holdout |
| AC-11 | 1 | A stand-in LLM that records the prompt and returns a valid storyline | the storyline step builds a deck | the recorded prompt contains each of: `` `value` of at most 8 characters``, `` `label` of at most 4 words``, `` `text` of at most 12 words``, `` `owner` of at most 3 words``, `` `when` of at most 10 characters``, `An item over its limit is dropped.` | holdout |
| AC-12 | 1 | A created, unratified taxonomy `<id>` (version 1) whose theme has at least one activity | `arp taxonomy ratify <id> --by ana` | exit 0; stdout ends with `Ratified <id> v1 by ana`; `SchemaRegistry.get("sch_<id>_v1", None)` returns a schema with `release_flag == False` and at least one field | holdout |
| AC-13 | 1 | As AC-12, with `SchemaRegistry.save` patched to raise `RuntimeError("down")` | `arp taxonomy ratify <id> --by ana` | exit 0; stderr contains `Could not register the schema: down`; the taxonomy version is ratified | unit |
| AC-14 | 1 | — | `keyword_tsquery([])` | `None` | unit |
| AC-15 | 1 | — | `keyword_tsquery(["grid", "storage"])` | equals the tsquery `find_evidence` builds for an `EvidenceRequest` with those keywords and an empty query | unit |
| AC-16 | 1 | Must not change: the `filings-coverage` holdout rows of spec `company-data-model` (in the holdout repo) | the Holdout acceptance job runs them on the slice 1 PR | they all pass | holdout |
| AC-17 | 1 | Must not change: one PDF document registered and already indexed, nothing else registered | `arp documents index --all` again | stdout `indexed 0 documents, 0 sections, 0 chunks (1 unchanged, 0 unreadable)`; chunk count and pages unchanged | holdout |
| AC-18 | 2 | Alpha has annual reports published `2026-11-01` and `2025-11-01`; Beta has none; Gamma one from `2026-10-01` | `arp documents annual-index --as-of 2026-12-01` | exit 0; only `2026-11-01` of Alpha and Gamma's report have chunks; last stdout line `2 indexed, 0 unchanged, 0 unreadable, 1 without a recent annual report, 0 failed` | holdout |
| AC-19 | 2 | Beta's only report is published `2025-05-01` (more than 548 days before AS_OF); Alpha and Gamma as in AC-18 | `annual-index --as-of 2026-12-01` | that report has no chunks; summary contains `1 without a recent annual report` | holdout |
| AC-20 | 2 | The AC-18 state | `annual-index --as-of 2026-12-01` again | summary `0 indexed, 2 unchanged, 0 unreadable, 1 without a recent annual report, 0 failed`; chunk count unchanged | holdout |
| AC-21 | 2 | The AC-18 fixtures | `annual-index --as-of 2026-12-01` without `--embed` | Alpha's and Gamma's reports have chunks; `chunk_embeddings` has no row whose `chunk_id` belongs to the indexed reports | holdout |
| AC-22 | 2 | The embedder replaced by a stand-in returning fixed vectors | `annual-index --embed` | one embedding row per chunk of each indexed report | unit |
| AC-23 | 2 | The AC-18 fixtures; `DocumentContentStore.latest` patched to raise `RuntimeError("boom")` for the `content_key` of Alpha's `2026-11-01` report | `annual-index --as-of 2026-12-01` | exit 0; Gamma is indexed; summary shows `1 failed`; stderr has the line `  Alpha: RuntimeError('boom')` | holdout |
| AC-24 | 2 | The AC-18 fixtures | `annual-index --as-of 2026-12-01 --limit 2` | Alpha's `2026-11-01` report has chunks; Gamma's report has none; stdout contains `2/2 companies` and not `3/3` | holdout |
| AC-25 | 2 | Alpha's only report, published `2026-11-01`, no `local_path`, `source_url` ending `.htm`, text `"a" * 10_000`, indexed earlier with every chunk on page 1 | `annual-index` | that report counts as unchanged; its chunks get the text pages of AC-6; summary ends `, <c> chunks got text pages` with `c > 0` | holdout |
| AC-26 | 2 | — | `annual-index --universe nope` | exit 2; stderr `unknown universe nope; known: msci_world` | holdout |
| AC-27 | 2 | — | `annual-index --as-of 2026-13-01` | exit 2; stderr `--as-of must be YYYY-MM-DD, got 2026-13-01` | holdout |
| AC-28 | 2 | The AC-18 state | `arp documents coverage --universe msci_world --as-of 2026-12-01` | exit 0; stdout `msci_world: 2/3 companies with their latest annual report in the full-text index` | holdout |
| AC-29 | 2 | The AC-18 state plus Delta and Epsilon, each with a current `strata_msci_world` classification; Delta's only report is from `2024-06-01`; Epsilon's report from `2026-11-01` is registered, not indexed | `coverage --universe msci_world --as-of 2026-12-01 --missing out.csv` | stdout `msci_world: 2/5 companies with their latest annual report in the full-text index`; `out.csv` header `name,isin,country,reason` and exactly 3 data rows, in this order: Beta `no annual report registered`, Delta `latest annual report too old (2024-06-01)`, Epsilon `registered, not indexed` | holdout |
| AC-30 | 2 | An `.xlsx` with header `Name, ISIN, Country, Type of Security` and rows, each with its own ISIN: `Zeta` `Aktien`, `Cash EUR` `Cash`, `Eta` `Depository Receipts`; none of the three is in the ledger | `annual-index --universe em --universe-file f.xlsx` | ledger now holds Zeta and Eta and not `Cash EUR`; progress total is `2` | holdout |
| AC-31 | 2 | The AC-30 file before any `annual-index` run | `coverage --universe em --universe-file f.xlsx --missing out.csv` | ledger company count unchanged; stdout `em: 0/2 companies with their latest annual report in the full-text index`; both rows in `out.csv` with reason `not in the ledger` | holdout |
| AC-32 | 2 | A `--universe-file` `.csv` with header `foo` and one data row `x` | `annual-index --universe-file <it>` | exit 2; stderr `Row 1: company_id is required.` | holdout |
| AC-32b | 2 | A `--universe-file` path `missing.csv` that does not exist | `annual-index --universe-file <it>` | exit 2; stderr contains `No such file` | holdout |
| AC-33 | 2 | A manifest row `isin=<Alpha ISIN>, file=alpha.pdf, published=2026-11-15, title=Alpha AR 2025, url=https://example.com/a.pdf` and `alpha.pdf` (a one-page PDF with a text layer that `pypdf` reads) in `DIR`; no compute parse URL set, the `parsing` extra not installed | `arp documents ingest-local --manifest m.csv --files DIR` | exit 0; stdout `1 files registered, 0 problems`; file exists at `<ARP_DOCUMENTS_DIR>/<Alpha UUID>/10-K/alpha.pdf`; a registry document of Alpha with `published_at 2026-11-15`, title `Alpha AR 2025`, source_url `https://example.com/a.pdf` | holdout |
| AC-34 | 2 | The AC-33 state: Alpha's only report is the one AC-33 ingested; Beta and Gamma with no report | `annual-index --as-of 2026-12-01` then `coverage --universe msci_world --as-of 2026-12-01` | the ingested report has chunks; stdout `msci_world: 1/3 companies with their latest annual report in the full-text index` | holdout |
| AC-35 | 2 | A ledger company with no ISIN and universe id `CALB-1`; manifest row `company_id=CALB-1` | `ingest-local` | the document is registered on that company; `1 files registered, 0 problems` | holdout |
| AC-36 | 2 | After AC-33 | `DocumentSourceRegistry([LocalFileDocumentSource(<ARP_DOCUMENTS_DIR>, content_store=store)]).fetch_all(CompanyRef(company_id=<Alpha UUID>, name="Alpha"), [DocType.ANNUAL_REPORT_10K])` | the ingested report is returned with `company_id` = Alpha's UUID; no new ledger company was created | holdout |
| AC-37 | 2 | A second ledger company `Phantom` already holds Alpha's UUID as an active `UNIVERSE` identifier; manifest has the Alpha row and a valid Gamma row | `ingest-local` | exit 0; `1 files registered, 1 problems`; stderr line contains `UUID already used as universe id by company Phantom (merge the phantom first)`; Gamma's report is registered | holdout |
| AC-38 | 2 | A manifest without the `published` column | `ingest-local` | exit 2; stderr `m.csv: missing column published` | holdout |
| AC-39 | 2 | A row whose `file` is `../outside.pdf` (exists outside `DIR`) | `ingest-local` | problem `file not found in the folder`; nothing copied into `ARP_DOCUMENTS_DIR` | holdout |
| AC-40 | 2 | A row with an ISIN no ledger company holds, `file` an existing PDF in `DIR`, `published=2026-11-15` | `ingest-local` | problem `company not in the ledger` | holdout |
| AC-41 | 2 | A row for Alpha's ISIN, `file` an existing PDF in `DIR`, `published=15.11.2026` | `ingest-local` | problem `published must be YYYY-MM-DD, got '15.11.2026'` | holdout |
| AC-42 | 2 | — | `arp documents --help` | lists `annual-index`, `ingest-local`, `coverage`; does not list `fetch-hkex`, `fetch-urls` or `resolve-leis` | holdout |
| AC-43 | 2 | — | `arp documents annual-index --help` | does not mention `--fetch` | holdout |
| AC-44 | 2 | Outbound HTTP patched to raise (`httpx` client send) | AC-18 then AC-28 run in turn | same results as those rows; no HTTP call attempted | holdout |
| AC-45 | 2 | Must not change: the AC-18 fixtures, before any `annual-index` run | `arp documents index --all` | exit 0; stdout matches `indexed <d> documents, <s> sections, <c> chunks (<u> unchanged, <r> unreadable)` with `d == 3` (all three registered reports, the old one included) | holdout |
| AC-46 | 2 | — | `coverage --universe nope` | exit 2; stderr `unknown universe nope; known: msci_world` | holdout |
| AC-47 | 2 | A manifest row naming a file `broken.pdf` whose bytes are not a PDF, for Alpha | `ingest-local` | exit 0; problem line ends `broken.pdf: the file could not be parsed`; `0 files registered, 1 problems`; `<ARP_DOCUMENTS_DIR>/<Alpha UUID>/10-K/broken.pdf` exists | holdout |
| AC-50 | 2 | A universe `.csv` of 120 companies (unknown to the ledger, no reports) | `annual-index --universe big --universe-file it.csv` | stdout progress lines exactly `50/120 companies`, `100/120 companies`, `120/120 companies` | holdout |
| AC-51 | 2 | An `.xlsx` (header `Name, ISIN, Type of Security`) listing `Zeta` before `Eta`, both `Aktien`, neither in the ledger | `annual-index --universe em --universe-file f.xlsx --limit 1` | stdout contains `1/1 companies`; the ledger holds both Zeta and Eta (the whole file is registered, the limit applies after) | holdout |
| AC-52 | 2 | An `.xlsx` with only the columns `Name, ISIN` and 2 rows, each with its own non-empty ISIN, neither in the ledger | `annual-index --universe em --universe-file f.xlsx` | stdout contains `2/2 companies` | holdout |
| AC-49 | 2 | Outbound HTTP patched to raise (`httpx` client send); a CIK recorded for Alpha; no compute parse URL set; the `parsing` extra not installed (PDFs read with pypdf) | AC-33 | same result as AC-33; no HTTP call attempted | holdout |
| AC-48 | 1, 2 | Each slice's PR | CI | `python scripts/export_openapi.py` output unchanged against `main`; no new file under `backend/migrations/versions/` | unit |

Must not change: `filings-coverage` output (AC-16), re-indexing an indexed document (AC-17), `arp documents index`
(AC-45).
