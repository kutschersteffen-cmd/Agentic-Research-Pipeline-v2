# Pages per passage, walkthrough roll-up filters and the PDF page view

Status: Approved. Self-approved by the spec thread on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved; seven critic passes, the last two findings fixed as suggested). The owner asked on 2026-12-12 to build the plan's open items and merge when green.
Slug: `walkthrough-pages`
Risk: `risk:normal` (no migration, no new table; one response model grows, `arp/extraction/field_graph.py` is on the
golden-set path so slice 1 runs the golden set)
Size: `M`, three slices, one PR each. Each slice's PR body carries `Spec: walkthrough-pages` and one `Rows:` line,
IDs written out (the holdout job reads no ranges), each slice listing the earlier slices' rows too:

- Slice 1: `Rows: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6a, AC-6b, AC-7, AC-8, AC-9, AC-9b, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-15b, AC-16, AC-17, AC-18, AC-19a, AC-19b, AC-20, AC-21, AC-43, AC-44, AC-45, AC-46, AC-47, AC-48, AC-49`
- Slice 2: slice 1's line plus `AC-22a, AC-22b, AC-22c, AC-23, AC-24a, AC-24b, AC-24c, AC-25, AC-25b, AC-26, AC-27, AC-27b, AC-28, AC-29a, AC-29b, AC-30, AC-31, AC-32, AC-33a, AC-33b, AC-34`
- Slice 3: slice 2's line plus `AC-35, AC-35b, AC-36, AC-37, AC-38, AC-38b, AC-38c, AC-38d, AC-39, AC-40a, AC-40b, AC-41, AC-42`

## Summary

Open items B10, B11, F11 and F12 of the plan "Argus and Research Desk: implementation plan"
(https://claude.ai/artifact/HEt7XAniY3yB5Gnj5JyMRM, plan PRs 9, 10 and 11), checked against v2 `main` `bc51aac` on
2026-12-12. A reviewer who opens a walkthrough today sees each passage's text and scores but not the page it sits on,
the whole-run walkthrough cannot be narrowed to one company, field, status or cost, and the Source page shows page
text only, never the PDF page. This spec gives every passage its page span, lets the roll-up filter and show the
passages of a value, adds one PDF page viewer (page image, highlight boxes, page arrows, zoom, thumbnails) used on the
Source page and in the walkthrough, and moves the walkthrough under `#/argus/walkthrough`.

Goal (owner, 2026-12-12): robustness, scale, efficiency and precision. Here that means: a page number is computed
from character offsets in code, never reported by a model; the roll-up filters on the server and caps what it sends;
thumbnails are small images the browser caches.

### Already on `main` (left out)

- Parsers already fill `SourceDocument.page_breaks` (pypdf and Docling paths, `arp/ingestion/local_files.py`), HTML
  filings get text pages (`text_page_breaks`), and the stored index (`document_chunks.page`,
  `document_sections.page_start/page_end`) already carries pages.
- Per-passage retrieval scores are already in the trace (`arp/job_runtime/trace.py::passage(..., scores)`) and the
  per-value walkthrough shows them (`frontend/src/lib/walkthrough.ts::scoreText`: BM25, vector rank, RRF, rerank).
- `GET /api/documents/{company_id}/{doc_type}/{filename}/pages/{page}` (PNG) and `.../pages/{page}/boxes?q=` exist;
  `components/SourcePanel.tsx::PageView` draws one page with boxes.
- `ArgusSource` already has page arrows, zoom and document search over page text.

### Goals

- G1. Every passage a run keeps in its trace knows its first and last page.
- G2. A walkthrough shows the page (or page range) of every passage, also for runs traced before this change.
- G3. The whole-run walkthrough filters by company, field, status and minimum cost, on the server, and shows the
  passages of the picked value with page and scores.
- G4. One full PDF page viewer (`PdfPageView`) for the Source page and the walkthrough: page image, boxes around the
  passage or the search text, previous/next page, zoom, thumbnails of the pages with passages. The small cited-page
  view inside `components/SourcePanel.tsx` (`PageView`) stays as it is.
- G5. The walkthrough lives at `#/argus/walkthrough/...`; every old `#/argusWalkthrough/...` link the app ever built
  still opens the same view. One exception: `#/argusWalkthrough/<run>` (one segment other than `run`, which the app
  never built) used to open the picker with that run chosen and now opens that run's whole-run view (AC-24c).

### Non-goals

- No change to how pages are counted for a PDF (the parsers' `page_breaks` stay as they are), and no new parser. The
  hybrid parser of PR #464 is owned by its own thread; it must keep filling `page_breaks` (see Coordination).
- No database migration: `document_chunks.page` stays the only stored chunk page.
- No change to retrieval, ranking, extraction or the scores themselves; the score labels stay as `scoreText` prints them.
- No page images for documents that are not PDFs (HTML, text, xlsx): those keep the text view.
- No run review agent, no ledger across companies, no profile keys (other plan items, other specs).

## What changes

### Slice 1: backend

1. **`DocumentChunk.page_start` / `page_end`** (`arp/schemas/common.py`): two new optional fields, `int | None`,
   default `None`, 1-indexed. `page` stays as it is.
2. **One helper** in `arp/ingestion/outline.py`: `pages_of(doc: SourceDocument, char_start: int, char_end: int) ->
   tuple[int | None, int | None]` = `(page_at(starts, char_start), page_at(starts, max(char_start, char_end - 1)))`
   with `starts = page_starts(doc)`; `(None, None)` when `doc.page_breaks` is empty.
3. **Filled where a chunk is built from a `SourceDocument`:** `arp/ingestion/parsing.py` (`chunk_document`, both the
   span chunks and the whole-table chunks, and `_chunk`, which `small_pieces` uses) and
   `arp/extraction/field_graph.py::_prompt_chunk` (from the passage's context window). The other `DocumentChunk(...)`
   call sites (publish gate, funnel, StewardIQ research agent, RFP draft, Research Desk turn) are left as they are and
   keep `None`.
4. **Trace** (`arp/job_runtime/trace.py::passage`): adds `page_start` and `page_end` to the passage dict when the chunk
   has them (keys absent when `None`, as older traces have none).
5. **Per-value walkthrough** (`arp/walkthrough/view.py::_passages`, so `passages`, `gate_dropped` and `near_misses`):
   each passage gets
   - `page_start`, `page_end`: from the trace passage when present; else, when the document text is loaded, computed
     from the passage's `char_start`/`char_end` with the `pages_of` rule over its `page_breaks`, or over
     `text_page_breaks(full_text)` when those are empty and the document is HTML (the same rule as
     `arp/retrieval/index.py` line ~220: `local_path`, else `source_url`, lower-cased and cut at `?`, ends in `.htm`,
     `.html` or `.xhtml`) (the fallback for runs traced before this change); else `null`.
   - `pdf`: `{"company_id", "doc_type", "filename", "pages"}` when the passage's document resolves
     (`content_store.resolve_document(doc_id)`) to a ref with a `local_path` whose name ends in `.pdf`
     (case-insensitive), with `company_id` = `ref.company_id`, `doc_type` = `ref.doc_type`, `filename` =
     `Path(ref.local_path).name`, and only when `settings.documents_dir / company_id / doc_type / filename` is an
     existing file strictly under `documents_dir` (`resolve().is_relative_to(documents_dir.resolve())`, `is_file()`),
     checked in `view.py` with no import from `arp.api` (arch_guard), so the page URL answers; `pages` = `len(page_starts(doc)) + 1` of its
     stored text when that text is loaded and its `page_breaks` is non-empty, else `null`. `pdf` itself depends only
     on the file check: else `null` (also for a PDF registered outside `documents_dir`).
6. **Page image size and caching** (`arp/api/routers/documents.py::get_document_page`): new query parameter
   `size`, `full` (default, today's scale 2.0) or `thumb` (scale 0.25); any other value answers 422. Both answer with
   the header `Cache-Control: private, max-age=86400`. A missing page still answers 404.

### Slice 1 also: whole-run roll-up (backend)

7. **`GET /api/argus/runs/{run_id}/walkthrough`** gains optional query parameters `company` (a `company_id`), `field`
   (a `field_id`), `status` (one of `accepted`, `needs_you`, `rejected`, `not_found`; anything else answers 422) and
   `min_cost` (float ≥ 0, USD; negative answers 422). Filters combine with AND. The tiles (`values`, `seconds`,
   `tokens`, `cost_usd`, `disagreed`) and `reads` stay whole-run figures, unfiltered.
8. **Each cell gains:**
   - `status`, from the stored row and the run's review state, first match wins:
     1. `rejected`: the item's effective decision (`effective_decisions`) is `reject`;
     2. `not_found`: the row's `value` is `null` and no `correct` or `edit` decision in a final state
        (`effective_decisions`) gave it one;
     3. `accepted`: the row is accepted under the ledger's rule (`arp/argus/ledger.py::_accepted_field` returns a row:
        it never needed review, or a person approved, edited or corrected it in a final state);
     4. `needs_you`: everything else (routed to review or hold, or queued, with no final decision; this includes an
        item that still waits for a second signature or whose two reviewers disagreed).
   - `cost_usd`: the sum of the `cost_usd` values in the field's trace entry under `extractor`, `gate`, `verifier`,
     `adjudicator` and `vision`, rounded to 6 decimals; `null` when none of the five has `cost_usd` (no trace, or a
     trace older than step costs). `min_cost` drops cells whose `cost_usd` is `null` or below it.
   - `grouped`: the trace entry's `grouped` flag (`false` without a trace), so the UI can say that a grouped field's
     cost is the shared call.
9. **Totals, filter options and cap:** the response gains `matching` (cells that pass the filters), `truncated`
   (bool), `companies` (`[{company_id, company}]`, every company of the run in results order, unfiltered) and `fields`
   (`[{field_id, field}]`, every field of the run in first-seen order, unfiltered). `cells`
   holds at most 2,000 matching cells, in today's order (results order, then field order); `truncated` is `true`
   when `matching` > 2,000.

### Slice 2: route and PDF page view (frontend)

10. **Route.** The walkthrough moves under Argus:
    - `#/argus/walkthrough` = the one-value picker (today `#/argusWalkthrough`);
    - `#/argus/walkthrough/run` = the run list (today `#/argusWalkthrough/run`);
    - `#/argus/walkthrough/<run>` = the whole run (today `#/argusWalkthrough/run/<run>`);
    - `#/argus/walkthrough/<run>/<company>[/<item>[/<period>]][?basis=...]` = one value (today the same after
      `#/argusWalkthrough/`).
    `walkthrough` joins `ARGUS_SCREENS` (`lib/sidebar.ts`), `walkthroughHref` and every in-app link
    (`lib/argusNav.ts`, `lib/processes.ts`, the Whole run / One value switch, the run list) build the new form, and
    `argusTab("argus", ["walkthrough", …])` returns `walkthrough`. The sidebar gets no new link: on
    `#/argus/walkthrough/...` its current link is `#/argus` (Overview). `argusWalkthrough` is removed from `TABS` in `App.tsx`;
    `lib/processes.ts` links `#/argus/walkthrough`.
11. **Redirect.** The mapping lives in `lib/nav.ts::redirectHash`, the existing pre-parse redirect that `App.tsx`
    applies with `replace: true` (no history entry, so Back does not return to the old hash). It takes the full hash
    including `?…`, and App passes `location.pathname + location.search` to it, so path segments and `?basis=` are
    kept byte for byte.
12. **`components/PdfPageView.tsx`**, one component, props: the document's raw URL (`api.documentRawUrl`), `page`,
    `pages` (count or `null`), `onPage(n)`, `zoom`, `onZoom(z)`, `mark` (text to box, optional) and `thumbs` (page
    numbers, optional). The whole viewer is one `<section tabIndex={0} aria-label="Page viewer">`. It shows:
    - the page image (`api.documentPageUrl`, `size=full`) with `alt="Page N"`, its CSS width = zoom % of the
      viewer's content width (100 % = fit width), and boxes from `.../boxes?q=<mark>` drawn over it once the image
      has loaded, as `SourcePanel`'s `PageView` does today (same `.source-page-box` look). Boxes are requested 300 ms
      after `mark` or `page` last changed; a response for an older mark or page is ignored;
    - a bar: a button labelled "Previous page" (`‹`, disabled on page 1), the text `p. N / M` (`p. N` when `pages`
      is `null`), a button labelled "Next page" (`›`, disabled on the last page), buttons labelled "Zoom out" (`−`)
      and "Zoom in" (`+`), 50 % to 200 % in steps of 10, start 110 %, the percentage (`110 %`) shown between them,
      each disabled at its limit;
    - a thumbnail strip of `thumbs` (at most 20, ascending, duplicates removed): each a button labelled `Page N`
      holding an image with `alt="Page N"` from `size=thumb` and `loading="lazy"`; the current page's button has
      `aria-current="page"`; clicking one calls `onPage(N)`. At 390 px the strip scrolls sideways inside the viewer;
    - ArrowLeft / ArrowRight move one page (not past the first or last page) only while focus is on the Page viewer
      section or inside it and not in an `input`; no document-level key handler;
    - when the boxes request answers no boxes, the line "The text could not be located on this page image." under the bar.
13. **`ArgusSource`** (`#/argus/<flow>/5/<item>/source`). Amendment 1 (2026-12-13): on main `749658b` that page is
    unreachable, because `lib/argusFlow.ts::setupTarget` sends every step-5 hash to `#/argus/review/<run>/<item>`.
    Slice 2 makes `#/argus/<flow>/5/<item>/source` (exactly that form) render `ArgusSource` again, with its
    "← Value" link pointing at `#/argus/review/<run>/<item>`; every other step-5 hash keeps redirecting to Review as
    today. The Review screen's item panel (`components/review/ItemPanel.tsx`) gets a link "Open full document" to that
    hash, shown when the item has a cited document and a flow whose `run_id` is the item's run exists
    (`api.listArgusFlows`); `ArgusDetail` stays unrouted. On that page: when `found.source_filename` ends in `.pdf`, the viewer
    shows `PdfPageView` by default, with `thumbs` = the pages in "Passages found", `mark` = the search text when the
    search box is not empty, else the picked passage's `quote`, else the `used` passage's `quote`. A toggle button
    "Show text" / "Show page" switches to today's page-text view (search marks stay in the text view). In page view,
    `PdfPageView`'s bar replaces the text view's page and zoom controls (so each label exists once on the screen);
    the search box and its "n of m" count stay above the viewer. `page` and `zoom` are one state shared by both
    views, so toggling keeps both. Not a PDF: the text view only, no toggle, the controls as today. The raw URL is
    `api.documentRawUrl(found.company_id, found.doc_type, found.source_filename)`.

### Slice 3: walkthrough screens (frontend)

14. **One value** (`ArgusWalkthrough`, one-value view): each passage line in "Find evidence", "Dropped by the gate"
    and "Near misses" reads `p. N · <today's line unchanged>` (`pp. N–M · …` when `page_end` > `page_start`; today's
    line alone when `page_start` is `null`). Today's line is `rank · title · section · characters a–b · scores`. The
    "Show page" button below sits after the line's `<p class="wt-line">`, not inside it. A passage with `pdf` gets a button "Show page" that opens `PdfPageView` under
    that line (one open at a time) at `page_start`, `pages` = `pdf.pages`, `thumbs` = the distinct `page_start` values
    of that document's passages across all three lists, ascending, at most 20, `mark` = the row's first citation quote when the passage text contains it,
    else the first 120 characters of the passage text cut back to the last space.
15. **Whole run** (`ArgusRunWalkthrough`): a filter bar above the table: "Company" (select, "All companies" + the
    run's companies), "Field" (select, "All fields" + the run's fields), "Status" (select: "Any status", "Needs you",
    "Accepted", "Rejected", "Not found"), "Cost at least" (number input, USD, step 0.01, empty = no filter). Changing
    one reloads the cells from the server with the matching query parameters and writes them into the hash query
    with `history.replaceState` (no new history entry; `#/argus/walkthrough/<run>?company=..&field=..&status=..&min_cost=..`,
    empty ones left out), so a reload keeps them. The select options come from the response's `companies` and
    `fields`, so they do not shrink when a filter is set. The page is not remounted by a filter change. The selects
    request at once; "Cost at least" requests 300 ms after the last keystroke or on Enter. An answer for older filter
    values than the current ones is ignored. The table's rows and columns are the fields and companies of the
    returned `cells` only; when no cell matches, the line "No value matches these filters." shows instead of the table. A line under the bar: "Showing N of M values" (N = cells shown, M = `values`); when `truncated`, it reads
    "Showing the first 2,000 of N matching values. Narrow the filters." (N = `matching`).
16. **Status in the table:** each cell shows a dot before its seconds, with the status as text for screen readers
    (`visually-hidden`): `needs_you` a filled `var(--warn)` dot, `accepted` a filled `var(--muted)` dot, `rejected`
    and `not_found` a 1 px `var(--muted)` ring with a transparent fill. No other colour; no side bars. A table cell
    holding several periods shows the first status present in the order `needs_you`, `rejected`, `not_found`,
    `accepted`.
17. **Picked value panel:** besides today's steps and links, the panel shows "Cost" (the first non-null `cost_usd`
    among its periods, since all periods of a field share one trace entry and carry the same figure, as `$0.0123`, 4
    decimals; "—" when all are `null`; " shared call" after it when any period is
    `grouped`), "Status" in words (one period: `Needs you`; several: `2024: Accepted · 2025: Needs you`, period
    order), and "Passages": the `passages` list only
    (not `gate_dropped` or `near_misses`), in rank order, of
    `GET /api/walkthrough/runs/{run}/companies/{company}?item=..&period_end=..` for the cell's first period
    (`period_end` = the cell's `period_end`, or `unspecified` when it is null, as `walkthroughHref` does), one line each: rank, `p. N` /
    `pp. N–M`, document title, `scoreText`; at most 12 lines; when the value has more, a link "and K more" (K = the
    rest) to the one-value view of that value. The panel's links use the new route.

### Design rules

Marine (dark) and Schneeweiß (light) tokens only; amber means a person must act (the `needs_you` dot), blue is
reserved for an agent at work (nothing here); no thick one-sided bars or inset side shadows anywhere (the current page
thumbnail is marked by a full thin outline); UI text in English; Geist / Geist Mono.

### Coordination

PR #464 (hybrid PDF parser port, thread "transition pipeline port") changes which parser reads a PDF page. Its parse
results must keep `page_breaks` with one entry per PDF page, `page_breaks[0] == 0`, ascending, so `pages_of` stays
right; AC-3 checks the default route, and the #464 thread is asked to keep the same check for the hybrid route.

## Acceptance

**Fixture E** (browser rows): the e2e stack (`backend/scripts/e2e_stack.sh up`), data made by the test the way
`tests/e2e/test_argus_showcase_pr3.py` does (no LLM, no stand-ins): a flow created via `/api/argus/flows` with
companies A and B; for each, a PDF uploaded through `/api/argus/flows/{fid}/documents/upload`, made with
`tests/pdf_fixtures.make_pdf(path, ["<name> Annual Report 2025\n" + FILLER, FILLER + "\nCapex 120", FILLER +
"\nCapex 120 continued"], n_pages=3)` with `FILLER` = `tests.pdf_fixtures.FILLER` (so the text layer is used, no OCR);
for A also an `.html` document uploaded the same way, body `<p>A Annual Report 2025</p><p>Capex 120</p>`. Every
upload uses `company_id` = the company and `doc_type` = `sustainability_report`, and registration below uses the same two. A run of type `extraction` with one period
(`2025-12-31`) is then written straight into the stack's store with `RunStore` and `write_trace`: A F1 route `review`,
no decision, citation quote "Capex 120", trace passages only on pages 2 and 3 (`char_start`/`char_end` inside those
pages of the stored text): exactly three, in rank order: one inside page 2 holding its `Capex 120` line, one inside
page 3 holding its `Capex 120` line, and one from page 2's `Capex 120` line across the 2/3 break); A F2 route `auto_accept`; A F3 route `review`, read
from the `.html` document, with one trace passage. B F1 and B F2 route `auto_accept`. Every row has a non-null value.

To make the screens work, as `_flow()` in `test_argus_showcase_pr3.py` does: the flow's `run_id` is set to the run and
its `step` to 5 with `FlowStore.update`; review items are appended with `RunStore.append_review_item` for A F1 and A F3
(`item_key` = `<issuer_key>:<field_id>:2025-12-31`). Each uploaded file is registered with
`DocumentContentStore.register_document(doc_id=<id>, company_id=…, doc_type=…, content_key=…, title=…,
local_path=<stored path>, source_url=None)` and its text from `parse_file_to_text_with_pages` stored with
`content_store.store(content_key, key_kind=…, parser_version=parser_version(), source_suffix=…, byte_size=…, text=…,
page_breaks=…)`; each result record lists its
documents (`doc_id`, `title`, `content_key`, `parser_version`, `doc_type`, `company_id`, `source_filename`). A F1's citation: `doc_id` = A's PDF, `quote`
"Capex 120", `grounded: true`, `page: 2`, `company_id` = A, `doc_type` = `sustainability_report`, `char_start`/`char_end` =
the span of `Capex 120` on page 2 of the stored text, `source_filename` = the PDF's name, `content_key`/`parser_version`
= the stored text's. A F3's citation has the same keys: `doc_id` = the `.html` document, `page: 1`,
`char_start`/`char_end` = the span of `Capex 120` in its stored text, `source_filename` = its name. Every trace passage has `scores: {bm25: 3.2, vector_rank: 1, rrf: 0.03, rerank: 0.9}`.

"The run" below is that run, `<flow>` its flow and `<item>` A F1's review item.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | A `SourceDocument` with `doc_type="other"`, `full_text = "word " * 60` (300 chars, no `.`, newline or heading), `page_breaks=[0, 100, 200]`, `section_chunking_enabled=false` | `chunk_document(doc, chunk_chars=120, overlap_chars=0)` | every chunk has `page_start == bisect_right([100,200], char_start) + 1` and `page_end == bisect_right([100,200], char_end - 1) + 1`; at least one chunk has `page_end > page_start` | holdout |
| AC-2 | 1 | The AC-1 document with `page_breaks=[]` | `chunk_document(doc)` | every chunk has `page_start is None` and `page_end is None` | holdout |
| AC-3 | 1 | A 3-page text PDF from `make_pdf(path, ["one\n" + FILLER, "two\n" + FILLER, "three\n" + FILLER], n_pages=3)` (`FILLER` = `tests.pdf_fixtures.FILLER`, so the text layer is used, no OCR), default settings | `parse_file_to_text_with_pages(path)` | the second element of the returned tuple has 3 entries, the first is `0`, strictly ascending | holdout |
| AC-4 | 1 | The AC-1 document (`section_chunking_enabled=false`) plus `table_spans=[TableSpan(table_id="t1", char_start=150, char_end=250)]` | `chunk_document(doc)` | the chunk with `table_id == "t1"` has `page_start == 2` and `page_end == 3` | holdout |
| AC-5 | 1 | The AC-1 document | `small_pieces(doc, settings)` | every piece has `page_start` and `page_end` by the AC-1 rule | unit |
| AC-6a | 1 | A chunk with `page_start=4, page_end=5` | `trace.passage(chunk)` | the dict has `"page_start": 4, "page_end": 5` | holdout |
| AC-6b | 1 | A chunk with `page_start=None, page_end=None` | `trace.passage(chunk)` | the dict has neither key | holdout |
| AC-7 | 1 | A stored run whose trace passage for a field has `page_start=7, page_end=8`; its document a PDF registered with `local_path` = `documents_dir/<co>/<type>/r.pdf`, a PDF file existing at that path (`<type>` a `DocType` value, e.g. `sustainability_report`), whose stored text has `page_breaks` = 12 ascending offsets, the first `0` | `GET /api/walkthrough/runs/{run}/companies/{co}?item=<field>&period_end=<p>` | the passage has `page_start: 7`, `page_end: 8`, `pdf: {"company_id": "<co>", "doc_type": "<type>", "filename": "r.pdf", "pages": 12}` | holdout |
| AC-8 | 1 | The AC-7 run, but the trace passage has no `page_start`/`page_end`, and its `char_start` and `char_end - 1` both lie on page 3 of the stored text | same request | the passage has `page_start: 3`, `page_end: 3` | holdout |
| AC-9 | 1 | A trace passage (no pages) with `char_start=6100`, `char_end=6300` whose document is registered with `local_path` ending in `.html` and whose stored text is 9,000 characters with no line break and `page_breaks: []` | same request | the passage has `pdf: null`, `page_start: 3`, `page_end: 3` | holdout |
| AC-9b | 1 | The AC-7 run, but the PDF's `local_path` is outside `documents_dir` | same request | the passage has `pdf: null` | holdout |
| AC-10 | 1 | A stored 5-page PDF | `GET /api/documents/{co}/{type}/{file}/pages/2?size=thumb` | 200, `image/png`, image width ≤ 0.15 × the width of the same page with `size=full`; header `Cache-Control: private, max-age=86400` | holdout |
| AC-11 | 1 | The same PDF | `.../pages/2` (no `size`) | 200, the same bytes as `?size=full`, header `Cache-Control: private, max-age=86400` | holdout |
| AC-12 | 1 | The same PDF | `.../pages/2?size=huge` | 422 | holdout |
| AC-13 | 1 | The same PDF | `.../pages/9?size=thumb` | 404 | holdout |
| AC-14 | 1 | A stored run of type `extraction` (results written directly, no LLM; every decision row has `step: "first"`, only B F4's has `second_required: true` and there is no `step: "second"` row; every row other than A F3 and A F4 has a non-null `value`, e.g. `1`) with companies A, B and fields F1..F4: A F1 routed `review`, no decision; A F2 `auto_accept`; A F3 `value: null`, no decision; A F4 `value: null`, routed `review`, an `edit` decision giving `"42"`; B F1 decision `reject`; B F2 routed `review`, decision `approve`; B F3 routed `hold`, a `correct` decision giving a value; B F4 a cosign-required item with one `approve` and no second | `GET /api/argus/runs/{run}/walkthrough` | cell statuses: A F1 `needs_you`, A F2 `accepted`, A F3 `not_found`, A F4 `accepted`, B F1 `rejected`, B F2 `accepted`, B F3 `accepted`, B F4 `needs_you`; `matching: 8`, `truncated: false` | holdout |
| AC-15 | 1 | The AC-14 run | `?status=needs_you` | `cells` is exactly [A F1, B F4]; `values` still 8; `matching: 2` | holdout |
| AC-15b | 1 | The AC-14 run | `?status=needs_you` | `companies` lists A and B, `fields` lists F1, F2, F3, F4 | holdout |
| AC-16 | 1 | The AC-14 run | `?company=<B>&field=F2` | `cells` is exactly [B F2] | holdout |
| AC-17 | 1 | The AC-14 run; A F1's trace entry has `extractor.cost_usd=0.002`, `gate.cost_usd=0.0005`, `verifier.cost_usd=0.001`, no adjudicator, no vision; A F2's entry has no `cost_usd` anywhere | `GET .../walkthrough` | A F1 `cost_usd: 0.0035`; A F2 `cost_usd: null` | holdout |
| AC-18 | 1 | The AC-17 run | `?min_cost=0.003` | `cells` is exactly [A F1] | holdout |
| AC-19a | 1 | Any run | `?status=open` | 422 | holdout |
| AC-19b | 1 | Any run | `?min_cost=-1` | 422 | holdout |
| AC-20 | 1 | A stored run with 2,001 cells (no LLM) | `GET .../walkthrough` | `len(cells) == 2000`, `matching: 2001`, `truncated: true`, `cells[0]` is the first field row of the first result record | holdout |
| AC-21 | 1 | A traced field with `grouped: true`, and a field with no trace | `GET .../walkthrough` | the first cell has `grouped: true`, the second `grouped: false` | unit |
| AC-22a | 2 | Fixture E | open `#/argusWalkthrough/run/<run>` | the hash becomes `#/argus/walkthrough/<run>` | holdout |
| AC-22b | 2 | Fixture E | open `#/argusWalkthrough/run/<run>` | the table labelled "Seconds per value" shows | holdout |
| AC-22c | 2 | Fixture E; the browser first opened `#/home`, then `#/argusWalkthrough/run/<run>` | `page.go_back()` | the hash is `#/home` | holdout |
| AC-23 | 2 | Fixture E | open `#/argusWalkthrough/<run>/<A>/<field>/<period>?basis=action:3` | the hash becomes `#/argus/walkthrough/<run>/<A>/<field>/<period>?basis=action:3` | holdout |
| AC-24a | 2 | The app | open `#/argusWalkthrough` | the hash becomes `#/argus/walkthrough` | holdout |
| AC-24b | 2 | The app | open `#/argusWalkthrough/run` | the hash becomes `#/argus/walkthrough/run` | holdout |
| AC-24c | 2 | Fixture E | open `#/argusWalkthrough/<run>` (one segment) | the hash becomes `#/argus/walkthrough/<run>` and the table labelled "Seconds per value" shows | holdout |
| AC-25 | 2 | — | `walkthroughHref("r1","c1","f1","2024-12-31","action:3")` | returns `#/argus/walkthrough/r1/c1/f1/2024-12-31?basis=action:3` | holdout |
| AC-25b | 2 | The app | look at the Argus process card's "Walkthrough" link (`lib/processes.ts`) | its href is `#/argus/walkthrough` | holdout |
| AC-26 | 2 | Fixture E on `#/argus/walkthrough/<run>` | look at the sidebar and the main area | the sidebar's `a[aria-current="page"]` has href `#/argus`; no region "Add companies" and no flow step page renders | holdout |
| AC-27 | 2 | Journey, Fixture E, on `#/argus/review/<run>/<item>` | click "Open full document", then reload | the hash is `#/argus/<flow>/5/<item>/source`; before and after the reload: an `<img alt="Page N">` inside the region "Page viewer" shows; at least one `.source-page-box` is drawn over it; the strip holds exactly the buttons "Page 2" and "Page 3"; the bar reads `p. 2 / 3` | holdout |
| AC-27b | 2 | Fixture E | open `#/argus/<flow>/5/<item>` (no `/source`) | the hash becomes `#/argus/review/<run>/<item>` as on main | holdout |
| AC-28 | 2 | The AC-27 Source page, focus on the region "Page viewer", on page 2 of 3 | press ArrowRight, then click "Previous page", then click the button "Page 3" | the bar reads `p. 3 / 3`, then `p. 2 / 3`, then `p. 3 / 3`; the "Page 3" button has `aria-current="page"` | holdout |
| AC-29a | 2 | The AC-27 Source page, zoom 110 % | click "Zoom in" 9 times | the shown zoom is `200 %` and "Zoom in" is disabled | holdout |
| AC-29b | 2 | The AC-27 Source page, zoom 110 % | click "Zoom out" 6 times | the shown zoom is `50 %` and "Zoom out" is disabled | holdout |
| AC-30 | 2 | The AC-27 Source page, page view | type a word that is on the current page into the search box | after 300 ms the boxes are redrawn around that word (at least one box) | evaluator |
| AC-31 | 2 | The AC-27 Source page on page 2, zoom 120 % | click "Show text" | `pre[aria-label="Page 2"]` is shown, the bar reads `p. 2 / 3`, the zoom reads `120 %`, and the toggle button reads "Show page" | holdout |
| AC-32 | 2 | Fixture E | open the Source page of A F3 (read from the `.html` document) | no `<img alt="Page N">`, no "Show page"/"Show text" button; the page-text view as today | holdout |
| AC-33a | 2 | The AC-27 Source page on page 2, focus in the search box | press ArrowRight | the bar still reads `p. 2 / 3` | holdout |
| AC-33b | 2 | The AC-27 Source page on page 2, focus on a button in "Passages found" | press ArrowRight | the bar still reads `p. 2 / 3` | holdout |
| AC-34 | 2 | Page view in Marine and Schneeweiß at 1440 px and 390 px | screenshot | boxes, thumbnails and the bar use theme tokens only; no element has a one-sided border or inset side shadow thicker than 1 px; at 390 px the thumbnail strip scrolls sideways inside the viewer and the page has no horizontal scroll | evaluator |
| AC-35 | 3 | Journey, Fixture E, on `#/argus/walkthrough/<run>` | pick "Needs you" in Status, pick "F1" in Field, then A in Company, then reload | the table has one row (F1) and one company column (A), holding one button, with its `--warn` dot; the hash query holds `status=needs_you` and `company=<A>`; after the reload both selects keep their values and the same cell shows | holdout |
| AC-35b | 3 | Fixture E, `#/argus/walkthrough/<run>` opened from `#/home` | pick "Needs you" in Status, then `page.go_back()` | the hash is `#/home` (filter changes add no history entry) | holdout |
| AC-36 | 3 | Fixture E, the whole-run view, no filter | look under the filter bar | the line reads "Showing V of V values" with V = the VALUES tile | holdout |
| AC-37 | 3 | A server answer with `truncated: true`, `matching: 2400` | open the whole run | the line reads "Showing the first 2,000 of 2,400 matching values. Narrow the filters." | unit |
| AC-38 | 3 | Fixture E, the whole-run view | click A F1's seconds | the panel shows "Cost", "Status" with "Needs you", and "Passages" with one line per passage holding `p. 2`, `p. 3` or `pp. 2–3`, the document title and the score text; no "and K more" link | holdout |
| AC-38c | 3 | A stubbed run answer with three cells: `cost_usd 0.0035, grouped false`; `cost_usd null`; `cost_usd 0.01, grouped true` | click each cell | the panel's Cost reads `$0.0035`, then `—`, then `$0.0100 shared call` | unit |
| AC-38d | 3 | A stubbed run answer with one field and company holding two periods, both `cost_usd 0.0035` | click the cell | the panel's Cost reads `$0.0035` | unit |
| AC-38b | 3 | A value with 15 passages (stubbed API answer) | click its cell | 12 passage lines, then a link "and 3 more" whose href is that value's `#/argus/walkthrough/...` route | unit |
| AC-39 | 3 | Cells of each status | look at the table | `needs_you` a filled `--warn` dot; `accepted` a filled `--muted` dot; `rejected` and `not_found` a 1 px `--muted` ring; each has visually hidden text naming the status | evaluator |
| AC-40a | 3 | Journey, Fixture E, the one-value view of A F1 | click "Show page" on passage 1 | the region "Page viewer" opens under that line, the bar reads `p. <passage 1's page_start> / 3` | holdout |
| AC-40b | 3 | AC-40a done | click "Show page" on passage 2 | exactly one region "Page viewer" is on the page, under passage 2 | holdout |
| AC-41 | 3 | Fixture E, the one-value view of A F1 | click "Show the other 1 passages", then look at the first `p.wt-line` of each `li` in Find evidence's passage list (`ol.wt-passages > li > p.wt-line`, not inside "Dropped by the gate" or the near misses) | there are exactly 3 such lines; each matches `^pp?\. [23](–3)? · [1-3] · ` and ends with ` · BM25 3.20 · vector #1 · RRF 0.030 · rerank 0.90` | holdout |
| AC-42 | 3 | Fixture E, the one-value view of A F3 (passage `pdf: null`) | look at its line | no "Show page" button | holdout |
| AC-43 | all | Must not change: `GET /api/argus/runs/{run}/walkthrough` without query parameters | — | returns every key it returned before (`run_id`, `values`, `seconds`, `tokens`, `cost_usd`, `disagreed`, `cells`, `reads`) with the same values; each cell keeps `field`, `field_id`, `company_id`, `company`, `period_end`, `seconds`, `steps` | holdout |
| AC-44 | all | Must not change: `scoreText` | given `{bm25: 3.214, vector_rank: 2, rrf: 0.0321, rerank: 0.881}` | returns `BM25 3.21 · vector #2 · RRF 0.032 · rerank 0.88` | holdout |
| AC-45 | all | Must not change: `GET /api/documents/cache/{row_id}/passages` | — | same response as on `main` | unit |
| AC-46 | all | Must not change: the per-value walkthrough's passage keys | `GET /api/walkthrough/runs/{run}/companies/{co}?...` on the AC-7 run | each passage still has `rank`, `doc_id`, `char_start`, `char_end`, `section`, `scores`, `doc_title`, `text` with the same values as on `main` | holdout |
| AC-47 | all | Must not change: `.../pages/{page}/boxes?q=` | on the AC-10 PDF | the same `boxes` as on `main` | unit |
| AC-48 | all | Must not change: the cited-page view in `SourcePanel` (`PageView`) wherever main renders it (e.g. the Data Library / review-queue source pane) | Fixture E | it shows the page image with the cited span boxed, as on `main` | evaluator |
| AC-49 | all | Must not change: extraction output | `arp golden-set run` in CI | every case passes as on `main` | golden |

Must not change: AC-43 to AC-49.

Superseded (each `#/argusWalkthrough…` href they pin becomes the AC-22a..AC-25b form; the behaviour is otherwise
unchanged, and the test-writer updates those hidden tests in the same holdout PR):
`2026-11-12-showcase-argus-fixes.md` AC-80; `2026-11-15-app-wide-top-bar-design.md` AC-11;
`2026-11-22-ui-trim-workspaces.md` AC-17, AC-20; `2026-11-25-argus-screens.md` AC-5, AC-6;
`2026-11-30-argus-target-state.md` AC-1, AC-44, AC-46; `2026-12-06-app-layout-linear.md` AC-88 (still holds: the
sidebar gets no walkthrough link).

Visible repo tests updated to the new form in the slice 2 PR (listed in its body; the behaviour they guard is kept):
`frontend/tests/nav.test.ts` line 21 now expects `#/argus/walkthrough`; the `#/argusWalkthrough` hrefs in
`tests/walkthrough.test.ts`, `tests/argusShowcaseFixesPr3.test.ts` line 73 and `tests/stewardiqNav.test.ts` line 84;
`tests/argusStart.test.ts` line 163 becomes `argusTab("argus", ["walkthrough", "run", "r1"])`.
