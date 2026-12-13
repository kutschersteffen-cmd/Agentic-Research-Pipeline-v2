# Upload and network hardening: zip-bomb check for Office files, offline deck renderer, capped downloads, strict ids, RSS redirect guard, deck HTML with images and template

Status: Approved. Self-approved by thread "Härte Uploads und Netzzugriffe" on 2026-12-13 under the owner's standing rule
(spec approval after all spec-critic findings are resolved; six critic passes, 40 findings, all fixed as suggested). The
owner chose this work on 2026-12-13 ("Beides jetzt per Factory" on the architecture-review card).
Amendment 1 (2026-12-13, from the review of PR #538): benchmark source upload in change 2, JavaScript off in change 3,
change 8 and rows AC-49..AC-51; the missing-image message in change 7 now comes from `load_report_images`.
Slug: `upload-net-hardening`
Risk: `risk:normal` (no table, no Alembic revision, no new dependency; changes 1 to 6 make a bad input fail earlier;
change 7 makes `GET …/deck/html` render images and template fonts as the export does, and adds a 409 and a CSP header)
Size: S, one PR. The PR says `Spec: upload-net-hardening`.
Basis: architecture review of v2 main 3a0a575 on 2026-12-13 (https://claude.ai/artifact/WJjj641gQtgnhoFhV8UFMk),
table "Antigravity-Review", rows B1, B2, B4, B5, B6, B7. Every finding below was checked again on main 558a8ea.

## Why

Uploaded Office files, fetched web pages and the deck renderer each trust input they should not:

| ID | Finding on main 558a8ea | Effect |
|----|------|------|
| B2 | `ingestion/intake.py:70` calls the zip-bomb guard `arp.core.zip_guard._check_zip` only for `.zip`; `.xlsx`, `.xlsm`, `.docx` reach `testzip()`, which inflates every member. `stewardship/intake_excel.py:60`, `reporting/datasets.py:68`, `reporting/style_profile.py:67`, `ingestion/local_files.py` (`_extract_docx_text`, `_extract_xlsx_text`) and the RFP routes (`api/routers/rfp.py` `import_library`, `create_project`) open uploaded Office files with no check | one small upload can inflate to gigabytes in memory |
| B4 | `reporting/browser.py:63` loads deck HTML into Chromium with no request filter | an `<img src="http://…">` in a slide makes the server fetch an internal address |
| B5 | `discovery/downloader.py:135` reads `resp.content` whole | a crawled link can make the worker hold any number of bytes in memory |
| B6 | `core/safe_path.py:15` matches ids with `re.match` and `$`, which accepts one trailing `\n`; `safe_filename` accepts CR, LF and `"` | an id `abc\n` passes; a file name can break a `Content-Disposition` header |
| B7 | `emerging_themes/ingestion/regulatory_rss.py:51` follows redirects with no SSRF guard | a feed host can redirect the worker to an internal address |
| B1 | `api/routers/reporting.py:302` renders the deck HTML without the report's images, cover image and template tokens, and sends no CSP header | a deck with an image slide answers 500; the Refine view shows default fonts instead of the template's |

## What changes

1. **One archive guard.** `arp/core/zip_guard.py` gets a public `check_zip(source: bytes | Path) -> None` that keeps
   today's limits (`MAX_UNZIPPED` 200,000,000 bytes in total; a member over `RATIO_MIN_SIZE` 10,000,000 bytes that is
   more than `MAX_RATIO` 100 times its compressed size). It raises `UnsafeArchiveError`, defined in the same module
   (`from arp.core.zip_guard import UnsafeArchiveError, check_zip`) as a subclass of
   `arp.core.errors.ClientInputError` (itself a `ValueError`), with the message
   `unreadable file: decompressed size too large`. A source that is not a zip archive at all raises nothing: each
   caller keeps its own "bad file" handling. `_check_zip` is renamed; its three callers (`holdings/file_source.py`,
   `ingestion/esef.py`, `ingestion/intake.py`) use `check_zip`.
2. **The guard runs before every open of an uploaded Office file**: `ingestion/intake.py` (every suffix in
   `_ZIP_SUFFIXES`, not only `.zip`), `stewardship/intake_excel.read_workbook`, `reporting/datasets.parse_tabular_upload`
   (`.xlsx`, `.xlsm`), the template upload `POST /api/reports/templates` (`.pptx`), `ingestion/local_files`
   (`.docx`, `.xlsx`, `.xlsm`; this covers Desk uploads, RFP reference documents and schema drafts), and the RFP routes
   `POST /api/rfp/library/import` and `POST /api/rfp/projects` (before anything is stored), and the provider benchmark
   source upload `POST /api/benchmarks/{benchmark_id}/source` (`.xlsx`, in `provider_benchmark/files._cells`; a bomb gets
   that route's existing 422 `The file could not be read.`). `rfp/documents.parse`
   lets `UnsafeArchiveError` through instead of wrapping it into its generic "could not be read" message, so the
   client sees the guard's message.
3. **Offline renderer.** `reporting/browser._page` aborts every network request the page makes (`page.route("**/*")`
   aborting all). `data:` and `about:` URLs are not network requests, so fonts and images (both embedded as `data:`)
   still load. The page also runs with JavaScript disabled (`java_script_enabled=False`), so a `<script>` in deck HTML
   cannot open a popup or a WebSocket, which `page.route` does not see. `measure`, `write_pdf` and `write_pngs` all go
   through `_page`.
4. **Capped downloads.** New setting `max_download_bytes` (env `ARP_MAX_DOWNLOAD_BYTES`, default 200,000,000).
   `download_documents` gets the keyword `max_bytes: int = 200_000_000`; its callers (`discovery/pipeline.py`,
   `extraction/pre_steps.py`) pass `settings.max_download_bytes`. It streams every GET it makes (the first fetch and the full re-fetch after a `304` whose stored
   copy is gone) and stops at the cap: a `Content-Length` over the cap is refused before the body is read, a body
   without one stops after `max_download_bytes + 1` bytes. The candidate is then skipped like a failed download today:
   one `INFO` log line `Failed to download <url>: larger than <cap> bytes`, no blob, no working copy, no
   `DiscoveredDocument`, and no `CaptureRecord` appended to the capture log (as on the HTTP-error path today). A body of
   exactly `max_bytes` bytes is kept.
5. **Strict ids and file names.** `safe_id` matches the whole string (`re.fullmatch`, so no trailing newline).
   `safe_filename` also rejects a name that contains `"` or any control character (U+0000 to U+001F, U+007F). Both raise
   `UnsafeIdentifierError` as today, so routes answer 400 as today.
6. **Guarded RSS redirects.** `RegulatoryRssSource` adds `ssrf_guard_request_hook` to its client. A feed whose first
   request or any redirect hop is refused counts as one failed request (`failed_requests += 1`, a `WARNING` log line), and
   the other feeds are still read. Every existing test that fetches through `RegulatoryRssSource` or `default_sources`
   (in `backend/tests/test_signal_fetchers.py` and `backend/tests/test_signal_store.py`) gets the resolver stub of the
   test fixture below, so it runs offline; the PR lists both files as test changes.

   This supersedes the Given of rows AC-19, AC-19b, AC-20c, AC-21, AC-22, AC-31 and AC-33 (and, as they reuse AC-21's
   setup, AC-23, AC-24 and AC-35) of spec `2026-11-25-theme-radar-signal-store`: their hidden tests get the resolver stub
   in this change, with the same Then.
7. **Deck HTML like the export.** `GET /api/reports/{report_id}/deck/html` renders with the same inputs as
   `house_pipeline.render_house_outputs`: `tokens=house_tokens(request, store)`,
   `images=store.load_report_images(report_id, request)`, `cover_image=request.deck.cover_image`. The route keeps its own
   step that empties a chart slot whose `dataset_id` is no longer in `request.datasets`. When
   `load_report_images` raises `ImageError`, the route answers 409 with `detail` = the exception's message: an image the
   request names was never stored gives `image '<name>' was never stored with report '<id>'`; a stored image whose file
   is gone gives `image '<name>' is missing from report '<id>'` (`load_report_images` raises that as `ImageError`
   itself, never with a server path). The export fails on the same reports.
   The response carries
   `Content-Security-Policy: default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; frame-ancestors 'self'`.
   The Refine and Present views load this HTML through `fetch` into an `iframe srcDoc` whose sandbox has no
   `allow-scripts`; the header protects a direct open of the URL and changes nothing in those views.

8. **Non-Latin file names in `/raw` (amendment, review of PR #538).** `GET /api/documents/{company_id}/{doc_type}/{filename}/raw`
   builds `Content-Disposition` as `inline; filename="<name>"` when the name is ASCII with no `"` or `\`; otherwise as
   `inline; filename="<ASCII fallback, other characters as _>"; filename*=UTF-8''<percent-encoded name>` (RFC 5987), so a
   name such as `Bericht €.pdf` no longer answers 500.

## Decision taken by default

- **Change-detector webhook (B7, second half).** `discovery/change_detector._notify_webhook` posts to
  `discovery_webhook_url`, which only an operator sets in the environment, and httpx does not follow redirects by default.
  In the corporate environment such a webhook usually points at an internal host, which the SSRF guard would block. So the
  webhook gets no private-address block; its client sets `follow_redirects=False` explicitly and AC-29 pins that a redirect
  is not followed. For that test `ChangeDetector` gets the keyword `transport: httpx.AsyncBaseTransport | None = None`,
  used only by the webhook client. If the owner prefers the full guard, AC-29 is replaced by "a webhook URL that resolves to a private
  address is not called" and change 6 applies to the webhook too.

## Out of scope

- B3 (XML expansion in `.pptx` templates), B8, B9 and the other review findings; the Postgres job engine (A1).
- DNS rebinding in `net_safety` (documented known limit).
- `normalise/parsing.py`, `portfolio/constituent_import.py`, `retrieval/annual_index.py` and `showcase/simulate.py`
  open only local operator files, not uploads.

## Test fixture

"Bomb file" in the rows below: a zip that holds the members of a valid minimal file of that type (made with openpyxl,
python-docx or python-pptx) plus one extra member `bomb.bin` of 20,000,000 zero bytes, compressed with `ZIP_DEFLATED`
(about 20 KB, ratio about 1,000). "Valid file": the same minimal file without `bomb.bin`.

"Resolver stub" in the rows below: `arp.net_safety.socket.getaddrinfo` replaced so `localhost` and `127.0.0.1` resolve
to themselves and every other host to `93.184.216.34`, as `_resolver` in `backend/tests/report_finding_fixtures.py`.
Rows that use a mock transport for a fetch that the SSRF hook guards name it in "Given".

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a bomb `.xlsx` as bytes | `check_zip(data)` | raises `UnsafeArchiveError`, which is an instance of `ClientInputError` and of `ValueError`, message `unreadable file: decompressed size too large` | holdout |
| AC-2 | a bomb `.docx` written to a temp file | `check_zip(path)` | raises `UnsafeArchiveError` with the AC-1 message | holdout |
| AC-3 | a valid `.xlsx`, a valid `.docx`, a valid `.pptx`, and the bytes `b"not a zip"` | `check_zip` on each | returns `None` for all four | holdout |
| AC-4 | a bomb `.xlsx` in a documents folder | `check_intake(path, key, seen={})` | `IntakeResult` state `QUARANTINED`, reason `unreadable file: decompressed size too large` | holdout |
| AC-5 | a bomb `.docx` in a documents folder | `check_intake(path, key, seen={})` | state `QUARANTINED`, reason as AC-4 | holdout |
| AC-6 | a valid `.xlsx` and a valid `.docx` | `check_intake` on each | state `ACCEPTED` for both | holdout |
| AC-7 | a bomb engagements `.xlsx` | `read_workbook(data, "engagements")` | returns `({}, [r])` with exactly one rejection `r`: `sheet=""`, `row=0`, `field=""`, `reason="unreadable file: decompressed size too large"` | holdout |
| AC-8 | a bomb engagements `.xlsx`, Postgres up | `POST /api/stewardship/intake/engagements.xlsx` with it | 422; body `rejected` equals a list with exactly the AC-7 rejection; the row count of `stw_engagements` is unchanged | holdout |
| AC-9 | a bomb `.xlsx` | `POST /api/reports/datasets/upload` with it | 400, `detail` = `Could not parse <file name>: unreadable file: decompressed size too large` | holdout |
| AC-10 | a valid two-column `.xlsx` (header `a,b`, one row `1,2`) | `POST /api/reports/datasets/upload` | 200; `[c["name"] for c in columns] == ["a", "b"]`; `len(rows) == 1` | holdout |
| AC-11 | a bomb `.pptx` | `POST /api/reports/templates` with it as `file` | 400, `detail` = `unreadable file: decompressed size too large`; `GET /api/reports/templates` lists no new template | holdout |
| AC-12 | a bomb `.docx` | `parse_file_to_text_with_pages(path)` | raises `UnsafeArchiveError` with the AC-1 message | holdout |
| AC-13 | a bomb `.xlsx` | `parse_file_to_text_with_pages(path)` | raises `UnsafeArchiveError` with the AC-1 message | holdout |
| AC-14 | a bomb `.docx`, Postgres up, `ARP_STANDINS_DIR` set (stand-in LLM), an approver | `POST /api/rfp/library/import` with it | 400, `detail` = `unreadable file: decompressed size too large`; `GET /api/rfp/library` returns the same entries as before | holdout |
| AC-15 | a bomb `.xlsx`, Postgres up | `POST /api/rfp/projects` with it and `investor=X` | 400, `detail` = `unreadable file: decompressed size too large`; `GET /api/rfp/projects` lists no project for investor `X` | holdout |
| AC-16 | a bomb `.docx`, Postgres up, an approver | `POST /api/rfp/documents` with it, `title` and `document_date` set | 400, `detail` = `unreadable file: decompressed size too large`; `GET /api/rfp/documents` returns the same list as before | holdout |
| AC-17 | a bomb `.xlsx` | `arp.holdings.file_source.read_rows(data, "positions.xlsx", Mapping(provider="x", columns={}))` | raises `ValueError` matching `decompressed size too large` (the test in `tests/test_holdings_file_source.py` keeps passing) | unit |
| AC-18 | a local HTTP server on `127.0.0.1` that counts requests; hand-written HTML with two `<section class="slide">` elements that contain `<img src="http://127.0.0.1:<port>/x.png">` and `<link rel="stylesheet" href="http://127.0.0.1:<port>/x.css">` | `write_pngs(html, out_dir)` | the server counts 0 requests; exactly `page-001.png` and `page-002.png` are written | holdout |
| AC-19 | as AC-18 | `measure(html)` | the server counts 0 requests; it returns a list (no exception) | holdout |
| AC-20 | hand-written HTML with one `<section class="slide">` holding one 200×200 px solid-colour image as `data:image/png;base64,…` | `write_pngs` | the image's pixels show in the PNG (the pixel at the image's centre has the image's colour, tolerance 8 per channel) | holdout |
| AC-21 | resolver stub; `download_documents(..., max_bytes=1000, transport=mock)`; the mock answering 200 with `Content-Length: 5000` and 5,000 bytes | `download_documents` for one candidate | returns `[]`; the store holds no blob; `documents_dir/<company>/<doc_type>/` holds no file; the capture log (`documents_dir / CAPTURE_LOG` of `arp.discovery.downloader`) gets no new line; one INFO line contains `larger than 1000 bytes` | holdout |
| AC-22 | resolver stub; `download_documents(..., max_bytes=1000, transport=mock)`; the mock answers 200 with `content=` an async iterator of five 1,000-byte chunks (so the response has no `Content-Length` header; the test asserts it is absent) | `download_documents` for one candidate | returns `[]`; no blob; no working copy | holdout |
| AC-23 | resolver stub; `download_documents(..., transport=mock)` with no `max_bytes`; the mock answering 200 with 1,000 bytes of `%PDF-…` | `download_documents` | returns one `DiscoveredDocument` whose `sha256` is the SHA-256 of the 1,000 bytes | holdout |
| AC-24 | default settings | `Settings().max_download_bytes` | `200000000` | unit |
| AC-25 | — | `safe_id("abc\n")`, `safe_id("abc\r")` | both raise `UnsafeIdentifierError` | holdout |
| AC-26 | — | `safe_id("RWE_2025-v1.2")` | returns `"RWE_2025-v1.2"` | holdout |
| AC-27 | — | `safe_filename` on `'a".pdf'`, `"a\r\n.pdf"`, `"a\x00.pdf"`, `"a\x7f.pdf"` | each raises `UnsafeIdentifierError` | holdout |
| AC-28 | — | `safe_filename` on `"Q3 report (final).pdf"` and `"Geschäftsbericht 2025.pdf"` | each returns its input unchanged | holdout |
| AC-29 | `ChangeDetector(tmp/"state", tmp/"events.jsonl", webhook_url="http://hook.test/x", transport=mock)`, the mock answers `/x` with `302 Location: http://hook.test/y` | `diff_and_record(company, [one new document])` | the transport sees exactly one request, to `/x`; none to `/y` | holdout |
| AC-30 | resolver stub; `RegulatoryRssSource(ua, [feed1, feed2], transport=mock)`; the first answers `302 Location: http://127.0.0.1/feed`; the second is a valid RSS feed with one entry | `RegulatoryRssSource(...).fetch(since)` | returns 1 mention (from the second feed); `failed_requests == 1`; no request reaches `127.0.0.1` | holdout |
| AC-31 | a report whose deck has a slide with `visual=ImageVisual(variant="hero", images=[ImageItem(name="logo")])`; a PNG saved with `store.save_report_image(id, "logo", png)`, and the returned `ReportImage` in the `images` of the request written with `ReportingStore.save_request` | `GET /api/reports/{id}/deck/html` | 200; the body contains `data:image/` | holdout |
| AC-32 | a template made with `tests/fixtures/frame_template.make_frame_pptx(path, major="Georgia")`, uploaded to `POST /api/reports/templates` with the font files `frame_fonts(dir, ("Georgia-400.ttf", "TestaSans-400.ttf"))`, so `GET /api/reports/templates` shows it with a non-null `frame`; a report with a deck whose request (written with `ReportingStore.save_request`) has that `template_id` | `GET /api/reports/{id}/deck/html` | the body contains `Georgia` | holdout |
| AC-33 | any report with a deck | `GET /api/reports/{id}/deck/html` | header `Content-Security-Policy` equals `default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; frame-ancestors 'self'` | holdout |
| AC-34 | report `R` ("Climate review", no images, no template) as seeded by `backend/scripts/seed_refine_e2e.py` | `GET /api/reports/{R}/deck/html` | the body equals `render_deck_html(store.load_deck(R), request.datasets, mode=request.layout.theme)` byte for byte | holdout |
| AC-35 | a report without a deck | `GET /api/reports/{id}/deck/html` | 409, as before | holdout |
| AC-36 | a bomb ESEF `.zip` | `arp.ingestion.esef.parse_package(data)` | raises `ValueError` matching `decompressed size too large` | unit |
| AC-37 | resolver stub; `download_documents(..., max_bytes=1000, transport=mock, known={url: entry with an etag whose blob is gone})`; the mock answers the conditional GET with 304, then the plain GET with 200 and 5,000 bytes | `download_documents` | returns `[]`; no blob; one INFO line contains `larger than 1000 bytes` | holdout |
| AC-38 | resolver stub; `RegulatoryRssSource(ua, [feed], transport=mock)`, the feed a valid RSS feed with one entry | `fetch(since)` | 1 mention; `failed_requests == 0` | holdout |
| AC-39 | a report with a deck whose `request.json`, written with `ReportingStore.save_request`, has `images=[ReportImageIn(image_id="img_x", name="logo")]` | `GET /api/reports/{id}/deck/html` | 409; `detail` = `image 'logo' was never stored with report '<id>'` (with the report id in single quotes) | holdout |
| AC-40 | AC-31's report with the stored file of its image `logo` deleted | `GET /api/reports/{id}/deck/html` | 409; `detail` = `image 'logo' is missing from report '<id>'` | holdout |
| AC-41 | a report whose deck's only slide is `SlideContent(headline="C", visual=Cover(title="Climate review"))`; `request.deck.cover_image="hero"`; `store.save_report_image(id, "hero", png)`, and its `ReportImage` in `request.images` (written with `save_request`) | `GET /api/reports/{id}/deck/html` | 200; the body contains `data:image/` | holdout |
| AC-42 | `ARP_MAX_DOWNLOAD_BYTES=1000`; a discovery run through the `discover` fixture in `backend/tests/report_finding_fixtures.py` (it installs the resolver stub) whose one candidate answers 200 with 5,000 bytes | the run finishes | no `DiscoveredDocument` for that URL; one INFO line contains `larger than 1000 bytes` | unit |
| AC-43 | the engagements template workbook `template("engagements")` from `arp.stewardship.intake_excel` | `read_workbook(data, "engagements")` | the rejection list is empty | holdout |
| AC-44 | a valid `.xlsx` with one sheet `Sheet` whose cell A1 is `x` | `parse_file_to_text_with_pages(path)` | the text contains `## Sheet: Sheet` | holdout |
| AC-45 | a report whose deck has a chart slide naming dataset `ds_deleted`, which is not in `request.datasets` | `GET /api/reports/{id}/deck/html` | 200 | holdout |
| AC-46 | resolver stub; `download_documents(..., max_bytes=1000, transport=mock)`; the mock answering 200 with exactly 1,000 bytes of `%PDF-…` | `download_documents` | returns one `DiscoveredDocument` (a body at the cap is kept) | holdout |
| AC-47 | a bomb `.zip` (holding only `bomb.bin`) in a documents folder | `check_intake(path, key, seen={})` | state `QUARANTINED`, reason `unreadable file: decompressed size too large` | holdout |
| AC-48 | `ARP_MAX_DOWNLOAD_BYTES=1000`; resolver stub; the extraction pre-step `extraction/pre_steps._document_mgmt` run for one company whose one candidate answers 200 with 5,000 bytes (httpx mocked in `arp.discovery.downloader`) | the pre-step finishes | no document is downloaded for that URL; one INFO line contains `larger than 1000 bytes` | unit |
| AC-49 | a bomb `.xlsx` | `arp.provider_benchmark.files.parse_file(data, "b.xlsx", None)` | raises `BenchmarkError` with status 422 and message `The file could not be read.` | unit |
| AC-50 | a local HTTP server on `127.0.0.1` that counts requests; HTML with one `<section class="slide">` holding a `<script>` that calls `window.open("http://127.0.0.1:<port>/popup")` and opens `new WebSocket("ws://127.0.0.1:<port>/ws")` | `write_pngs(html, out_dir)`, then `measure(html)` | the server counts 0 requests; `measure` returns a list | unit |
| AC-51 | a stored document `Bericht €.pdf` under `documents_dir/acme/other/` | `GET /api/documents/acme/other/Bericht €.pdf/raw` | 200; header `content-disposition` = `inline; filename="Bericht _.pdf"; filename*=UTF-8''Bericht%20%E2%82%AC.pdf` | unit |

Must not change: a bomb `.zip` is quarantined as today (AC-47); valid Office files are accepted (AC-6, AC-10, AC-43, AC-44); `data:` images still render in the PNG (AC-20);
ordinary file names pass (AC-28); the holdings and ESEF guards keep
their messages (AC-17, AC-36); a feed that does not redirect is read as before (AC-38); a normal download is stored as before (AC-23); ordinary ids pass (AC-26); a deck with no images and no template renders
the same HTML as today (AC-34); a missing deck stays 409 (AC-35); a chart on a deleted dataset still renders empty (AC-45).
