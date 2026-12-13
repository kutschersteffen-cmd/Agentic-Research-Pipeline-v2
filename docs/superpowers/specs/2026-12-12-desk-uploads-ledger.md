# Research Desk uploads, the Argus Overview endpoint and the multi-company ledger

Status: Approved. Self-approved by the spec thread on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved; four critic passes, 40 findings fixed) and the owner's overnight message of 2026-12-12 23:01 UTC ("implement everything we discussed and merge when all checks are green").
Slug: `desk-uploads-ledger`
Risk: slice 1 `risk:high` (file uploads and deletion); slices 2, 3 and 4 `risk:normal`
Size: `L`, four slices, one PR each. Each PR says `Spec: desk-uploads-ledger` and runs the Acceptance rows of its
slice (the table has a Slice column); a row of a later slice is skipped, not failed, until that slice is on `main`.
Base: v2 `main` `bc51aac` (2026-12-12).

## Summary

The owner's review of v2 against the plan "Argus and Research Desk: implementation plan"
(https://claude.ai/artifact/HEt7XAniY3yB5Gnj5JyMRM, checked on 2026-12-12) lists six open points this spec builds:

| Point | What is missing on `main` | Slice |
|---|---|---|
| Backend plan PR 4 | `desk_uploads` table exists, but no upload endpoints, no company detection, no chat-only index, no 30-day deletion | 1 |
| Frontend plan PR 4 | No drop zone and no upload panel on Research Desk | 2 |
| Backend plan PR 5 | No `GET /api/argus/overview` (runs, flows, recent chats, active profile in one call) | 3 |
| Frontend plan PR 5 | The Overview only links to Research Desk; no card with the Orb, a drop zone, an ask box and recent chats | 3 |
| Backend plan PR 6 | The ledger reads one company at a time; no grid of fields by companies with a status per value | 4 |
| Frontend plan PR 6 | No ledger view of fields by companies with status dots, filters and the source in a side panel | 4 |

Two approved specs already described these points: `research-desk-wave1` (slice 4, AC-61 to AC-80 and AC-86) and
`argus-screens` (slices 5 and 6, AC-1 to AC-17 and AC-21 to AC-46). Neither slice was built. Since then `main`
changed under them: the evidence index moved to Postgres (`document_chunks`, spec `central-evidence-pipeline`), the
Argus Overview was rebuilt (spec `app-layout-linear`, slice 3), `GET /api/argus/ledger` became the company search of
the one-company ledger (spec `argus-target-state`, slice 7), settings profiles exist (`arp/argus/profiles.py`), and
the Ask ARP drawer (spec `app-a1b-layout`, slice 2, PR #465) and the drawn Orb (spec `orb-drawn`) are on their way.
This spec restates the open parts against today's `main`, so the builders have one text. Where it differs from the
two older specs, this spec wins (see "Rows this spec supersedes").

No slice changes the database schema: `desk_uploads` (Alembic `0002`) already has every column slice 1 needs, and
the ledger grid and the overview are computed on read. Alembic keeps its single head.

## What the user can do afterwards that they cannot do today

- Drop PDF, Word or Excel reports into a Research Desk chat, see which company ARP found in each, ask about them,
  and save a report to its company so it stays.
- Drop reports on the Argus Overview to start a chat at once, or type a question there and land on Research Desk.
- See one year of extracted values for many companies at once, each value marked Approved, Needs you, Calculated or
  Not disclosed, and open its source beside the grid.

## Goals

1. G1 (slice 1): upload endpoints with type, size and count limits; deterministic company detection on the first
   pages; a quick parse and an index that only the chat can search; save to the company; unsaved uploads deleted
   after 30 days.
2. G2 (slice 2): a file drop zone and an upload list on Research Desk start and in a chat.
3. G3 (slice 3): one overview call for the Argus Overview and a Research Desk card there.
4. G4 (slice 4): a ledger grid API and page, fields by companies for one year, with the latest decision winning.

## Non-goals

- Plan PRs 8 to 14 (step 3 assist, hand-off to full extraction, Review a value, PDF page view, walkthrough filters,
  profile keys, profile test, run review agent): other specs.
- OCR for scanned uploads; a scanned PDF fails with the intake reason.
- A web or model call during upload. Company detection uses identifiers and names already in the registry.
- Deleting a chat or a single upload by hand.
- Editing values in the ledger grid. Decisions stay on the Review pages.

## Anti-goals (must stay true)

- Nobody reads, lists or saves another user's upload, whatever their role (AC-9).
- An unsaved upload is searched only by its own chat's turns (AC-14).
- A saved upload is never deleted by the cleanup (AC-20).
- The one-company ledger (`GET /api/argus/ledger/{company_id}`, `#/argus/ledger/<company>`) and the company search
  (`GET /api/argus/ledger?q=`) answer as today (AC-50, AC-51).
- `arp retention cleanup` output for run files and stored originals does not change (AC-22).

## Design

### Slice 1: uploads in a chat (backend, `risk:high`)

**Settings.** New in `arp/config.py`: `desk_uploads_dir: Path` (`ARP_DESK_UPLOADS_DIR`, default
`<repo root>/data/desk_uploads`) and `retention_desk_uploads_days: int = 30` (`ARP_RETENTION_DESK_UPLOADS_DAYS`,
at least 1).

**Upload.** `POST /api/desk/chats/{chat_id}/uploads`, multipart field `file`, `require_role("analyst")`, owner rule
of the chat (a chat of another user, or no such chat: `404` `Chat not found`; this runs before every check below).
Then checked in this order:

| Case | Answer |
|---|---|
| file name starts with `.` | `400` `File names cannot start with a dot.` |
| suffix (case-insensitive) not `.pdf`, `.docx` or `.xlsx` | `415` `Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded.` |
| more than `max_upload_bytes` bytes | `413` `File is larger than the <N> MB upload limit.` (`N` = `max_upload_bytes // 1_000_000`, as Argus) |
| empty | `400` `The file is empty.` |
| `.pdf` not starting with `%PDF-`, or `.docx`/`.xlsx` not a zip file | `415` `The file content does not match its type.` |
| the chat already has 20 upload rows, `failed` ones included | `409` `A chat holds at most 20 uploads.` |

The count check and the row insert run in one transaction that first locks the chat row (`SELECT … FOR UPDATE`),
so two uploads sent at once cannot pass 20. The size check reads at most `max_upload_bytes + 1` bytes, as Argus does; nothing is written for a refused file.
Accepted: `202` with the `DeskUpload` record:

```json
{"id": 1, "filename": "str", "size_bytes": 0, "status": "reading", "error": null,
 "detected_company_id": null, "detected_company_name": null, "detection": "none",
 "saved_company_id": null, "saved_company_name": null, "saved_at": null, "created_at": "ISO"}
```

The bytes are written to `<desk_uploads_dir>/<chat_id>/<upload_id>/<safe name>`, where the safe name is the last
path part of the file name with every character other than a letter, a digit, `.`, `-` or `_` replaced by `_`.
`sha256` is the bytes' hash. The upload is added to the chat's scope as `{"kind": "upload", "ref": "<upload id>",
"label": "<file name>"}`.

**Reading, in the background.** After the `202`, the API process reads the upload in a background task (as it runs
turns, `keep_task`), at most 2 uploads at a time per process (a module-level `asyncio.Semaphore(2)`; the others wait
in `reading`). Reading is, in order, each step in a worker thread:

1. `check_intake(path, sha256, seen={})`: a `quarantined` or `ocr_needed` result ends the upload `failed` with
   `error` the intake reason (`password protected`, `no text layer`, `truncated`, …).
2. `parse_file_to_text_with_pages(path)`: `full_text` (with every `\x00` replaced by one space) and `page_breaks`
   are stored on the row. An exception ends it `failed` with `error` `The file could not be read.`
3. Company detection (below).
4. The chat-only index (below). An exception ends it `failed` with `error` `The file could not be indexed.`
5. `status` becomes `ready`.

Each step writes to the row only while its `status` is still `reading` (`UPDATE … WHERE status = 'reading'`), so
an upload that was failed meanwhile stays `failed`. `reap_stale_desk_turns(now)` also ends uploads that are still
`reading` as `failed` with `error` `Reading stopped. Upload the file again.`: with `now=None` every `reading` upload
(the same meaning as for turns; this spec adds no new caller with `None`); with a time (the worker's call and the call at turn
start, as for turns) those whose `created_at` is more than 60 minutes before `now` (time waiting for a reading slot counts; 20 uploads read 2 at a
time fit well inside it).

**Company detection** reads `full_text[:page_breaks[3]]` (the first 3 pages; `page_breaks[0]` is `0`) when
`page_breaks` has 4 or more entries, else the first 6000 characters:

1. an LEI (`\b[A-Z0-9]{18}[0-9]{2}\b`) that is an active (`valid_to` null) `LEI` identifier of a `companies` row
   gives that company, `detection` `lei`;
2. else an ISIN (`\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b`) that is an active `ISIN` identifier gives it, `detection` `isin`;
3. else registry names (`companies.name`, at least 4 characters) found as whole words, case-insensitively, give it,
   `detection` `name`. Names are matched longest first, and text already covered by a longer match does not count
   for a shorter name. The company with the most matches wins (the issuer's name repeats in titles and headers, a
   customer or supplier is usually named once); on a tie the longest name wins; two different companies still tied
   mean none;
4. else `detection` `none`.

The first matching identifier in text order wins within steps 1 and 2. `detected_company_id` is the company's key as
Research Desk uses it everywhere (as `company_names()` in `arp/research_desk/turn.py` picks it: the active `UNIVERSE`
identifier's `value`, else the company id) in its stored spelling, not upper-cased. No model or web call.

**Chat-only index.** The upload is indexed with `index_documents` as a `SourceDocument` with `doc_id`
`desk_upload_<id>`, `company_id` `desk_chat_<chat_id>`, `doc_type` `other`, `title` the file name, its `full_text`
and `page_breaks`, `content_key` its `sha256` and the current `parser_version()`, embedded when
`evidence_profile != "fulltext"` (as `_pick_sources` does for reports). `desk_chat_<n>` is never a registry company,
so no company-scoped search finds these chunks. The upload is not written to `documents`, the document store or
`$ARP_DOCUMENTS_DIR` until it is saved.

**Listing.** `GET /api/desk/chats/{chat_id}/uploads` (`require_role("analyst")`, owner rule) lists the chat's
uploads, oldest first, as `DeskUpload` records.

**Scope.** `PUT /api/desk/chats/{id}/scope` (body `{"items": [...]}`, which replaces the whole scope) also accepts
`kind` `upload`; its `ref` must be the id of an upload of this chat, else `422` `Unknown upload: <ref>`. Its label
is the file name; it adds no company (`scope_companies` returns `[]` for it) and does not count toward the 50-item
limit. Removing it from the scope keeps the upload. The frontend sends upload items back unchanged whenever it puts
the scope (adding or removing a company chip keeps them).

**In a turn.** `run_turn` adds the `doc_id` of every `ready` upload in the chat's scope to the documents it searches
(the same `find_evidence` call, the same `k`). An upload source is `{"n", "kind": "upload", "upload_id",
"filename", "company_id", "company_name", "doc_type": "other", "chunk_id", "text", "page", "scores", "used"}`;
`company_*` come from the saved company, else the detected one, else `null`. A scope whose only items are uploads
that are not `ready` answers as a scope with no sources (`NO_SOURCES`).

**Save.** `POST /api/desk/chats/{chat_id}/uploads/{upload_id}/save`, body `{"company_id"?: str, "doc_type"?:
DocType}` (`doc_type` default `other`), `require_role("analyst")`, owner rule (another user's upload, or none:
`404` `Upload not found`). The company is the given key, else the detected one. Refusals in this order: not
`ready`: `409` `The upload is still being read.` (also for `failed`); already saved: `409` `Already saved.`; no
company: `422` `Pick the company to save this report under.`; a key that is no registry company: `422` `Unknown
company: <ref>`. A `company_id` in the body is matched case-insensitively against the
registry keys and stored in the key's own spelling. Saving calls `store_upload(documents_dir, key, doc_type,
<last path part of filename>, data)` (`arp/argus/documents.py`, which never overwrites) from the route in `api/routers/desk.py`: an
entrypoint may import both packages, `arp.research_desk` may not import `arp.argus`. Then the route sets `saved_company_id`, `saved_doc_type`, `saved_at` and answers `200` with the record, also when
`store_upload` finds the same bytes already stored under the company (it writes nothing then). The chat
copy, its file and its chunks stay. From then on the report is one of the company's reports for every chat.

**Retention.** Desk uploads with `saved_at` null and `created_at` at least `retention_desk_uploads_days` days before
now are expired. Expiring one deletes its `document_chunks` rows (`doc_id`
`desk_upload_<id>`) with their vectors, deletes the `document_sections` rows of its `content_key` and
`parser_version` when no other chunk uses them, and deletes its `desk_scope` row and its `desk_uploads` row. The rows go first, in one
transaction; then the file is unlinked and the then-empty folders `<chat_id>/<id>/` and `<chat_id>/` removed (never
`rmtree`, never following a link); a file that is already missing is not an error.

- `arp retention cleanup` lists them: dry run `would delete: desk upload <id>`, with `--apply` `deleted: desk
  upload <id>`; the summary line counts them with the other deletions.
- The worker's daily `trace_retention` loop (`arp/worker/trace_retention.py`) also expires desk uploads, so they
  go without anyone running the command; it logs `desk upload retention deleted <n> uploads` when `n > 0`.
- Saved uploads are never expired. A saved report under `$ARP_DOCUMENTS_DIR` follows that folder's own rules.

**Architecture.** The upload code lives in `arp/research_desk/uploads.py` (store, read, detect, index, expire;
the save's checks and record update, without `store_upload`); `api/routers/desk.py` gains the three routes; `arp/retention.py` and the CLI call
`arp.research_desk.uploads.expire_uploads`; the worker calls it from `trace_retention`. Each new endpoint runs
`scripts/export_openapi.py` and `npm run gen:api` and adds its line to `frontend/src/api/contract.ts`.

### Slice 2: drop zone and upload list (frontend)

**`FileDropZone`** (`frontend/src/components/desk/FileDropZone.tsx`; the name `DropZone` is taken by the rating
board): a `div` with `role="group"` and `aria-label="Upload documents"`, the heading text `Upload documents`, the
line `Drop reports here, from any companies`, and `PDF, Word or Excel · or ` followed by a `button` `browse` that
opens a hidden `input type="file" multiple`. Dropping or browsing calls `onFiles(files)` with every file (no type
filter in the browser; the API refuses). While files are dragged over it, it has class `drag-over`: a 1 px dashed
`--text` outline, no fill colour. Props: `onFiles`, `disabled`, `compact` (compact: one line, used on the Overview
card).

**Starting a chat with files** (`frontend/src/lib/deskUploads.ts`, `startChatWithFiles(files, scope = [])`): `POST
/api/desk/chats`, then `PUT .../scope` with the given scope items when there are any (DeskStart passes the companies
and universes already picked; the Overview card passes none), then one `POST .../uploads` per file in drop order (sequential), then sets the hash to
`#/argus/desk/<id>`. A refused file does not stop the others; its API `detail` is kept in `sessionStorage` key
`arp.desk.refused.<chat id>` (JSON list of `{filename, detail}`) so the chat can show it. If creating the chat
fails, the caller shows `The chat could not be started: <detail>` and stays.

**DeskStart.** The `FileDropZone` sits above `Saved company data`; dropping calls `startChatWithFiles`.

**DeskChat: upload list.** A section `aria-labelledby` its heading `Uploads` above the conversation, shown when the
chat has an upload or a refused file. It polls `GET .../uploads` every 2 s while any upload is `reading`, else not.
One row per upload, oldest first, then one per refused file:

- the file name;
- status: `Reading` (with a dot in `--run`, the running-work colour), `Ready`, or `Failed: <error>` (`--low` text);
- when ready and unsaved: `Company found: <name>` or `Company not found`, then a button `Save to the company`;
- when saved: `Saved to <saved_company_name>` (no button);
- a refused file: the file name and the API `detail`.

`Save to the company` posts `{}`. On `422` `Pick the company to save this report under.` the row shows that text and
a search box `Find the company` that lists up to 8 matches from `GET /api/desk/companies?q=<text>&registry=true`
as buttons; choosing one
posts `{"company_id": <its id>}`. Other errors show the `detail` in the row. After each
upload into the open chat, DeskChat reads the chat again, so its scope holds the new upload item before the next ask. Under the list: `Uploads stay with this
chat for 30 days. Save them to the company to keep them.` The chat page always shows a `FileDropZone`
(below the Uploads section when that is shown); dropping there uploads into this chat.

`GET /api/desk/companies` gains `registry: bool = false` (slice 2 adds it, with its OpenAPI and types): with `true`
it lists every registry company (key as `company_names()` picks it, in its stored spelling, and name) whose name or
key contains `q`, case-insensitively, with the same counts the endpoint gives without `registry` (0 for a company with no data), sorted by name, at most `limit`; so a company with no
report yet can be picked. Without it the endpoint answers as today.

**Colours.** `Company not found` and the `Find the company` box use `--warn` (amber: a person must act). `Reading`
uses `--run` (an agent works). Everything else is `--text`. Upload chips in `ScopeChips` look like the other
chips. No coloured side bars.

### Slice 3: `GET /api/argus/overview` and the Research Desk card

**`GET /api/argus/overview`** (`current_user`, any role) returns `200`:

```json
{"runs": [ListedRun], "flows": [ArgusFlow],
 "recent_chats": [{"chat_id": 1, "title": "str", "updated_at": "ISO", "turns": 0}],
 "profile": {"name": "Standard"}}
```

- `runs`: every row `run_list(run_store.list_runs("extraction"), None)` gives (all of them, the rows `GET
  /api/argus/runs` pages through).
- `flows`: exactly what `GET /api/argus/flows` returns in `flows` for the caller.
- `recent_chats`: the caller's own Research Desk chats, newest `updated_at` first, at most 5, with the turn count;
  `[]` for a role below analyst (Research Desk is analyst-only).
- `profile.name`: `ProfileStore.default().name`; `"Standard"` when no database profile exists.

The route lives in `api/routers/argus.py`, which may read `desk_chats` (entrypoint orchestration); `arp.argus` and
`arp.research_desk` keep importing neither each other.

**ArgusOverview reads it.** `ArgusOverview.tsx` replaces `listEveryRun()` and `listArgusFlows()` in its `load` with
one `api.getArgusOverview()` and keeps its timing (every 3 s while a run is open, pending or running, else every
15 s) and the schedules call. Review items keep the shared `queryKeys.reviewItems` query the sidebar and status line
already hold; the overview does not repeat them, because listing open items reads every run's files and would slow
each 3 s poll.

**Settings profile.** The head gains a link `Profile: <profile.name>` to `#/argus/settings`, after `Open Research
Desk`. The links `New extraction run` and `Open Research Desk` stay as they are.

**Research Desk card.** In `.ov-side`, below the decision panel, a `section` with `aria-label="Research Desk"`:

- heading `h2` `Research Desk` and the line `Ask your reports, or drop new ones.`;
- `OrbChat` with context `Research Desk`, phase `READY`, placeholder `Ask Research Desk`, `ready` true: asking with
  non-blank text stores it in `sessionStorage` key `arp.desk.question` and sets the hash to `#/argus/desk`; blank
  text does nothing. `DeskStart` puts a stored question into its ask box on open and removes the key;
- a compact `FileDropZone`; dropping calls `startChatWithFiles`;
- `Recent` with the first 3 `recent_chats` as links (the chat title, to `#/argus/desk/<chat_id>`), and a link `All
  chats` to `#/argus/desk`; with no recent chats the `Recent` block is not shown.

The card replaces the `Chat with documents` button and its `PinnedAsk` in `.ov-side`: the Ask ARP drawer (spec
`app-a1b-layout`, slice 2) asks about Argus View from every page. This slice starts only after that slice (v2 PR
#465) is on `main`. The Overview page holds exactly one Orb (the card's). The Orb is whatever `main` draws then (spec
`orb-drawn`): no glow, no colour of its own.

### Slice 4: the ledger grid

**`GET /api/argus/ledger-grid?fields=&year=&companies=`** (`current_user`). `GET /api/argus/ledger` stays the
company search (`argus-target-state`), so the grid gets its own path. `fields` and `companies` are comma-separated
field ids and company ids (absent or empty = all; matched case-insensitively); `year` is an integer (else `422`).

Candidates come from the runs `RunStore.extraction_runs()` returns (the runs the one-company ledger reads). Each
results record `r` and field `f` of such a run gives one candidate for the cell `(company_id, field_id, year)`:

- `company_id` = `r.company_id`, compared case-insensitively; companies and cells use the newest run's `company_id`
  spelling.
- `year` = the first 4 digits of `f.period_end`; when `f.period_end` is empty, the `reporting_year` of the flow whose
  `run_id` is this run or the run's batch (`params.batch_id`) when set, else the year of the run's `created_at` minus 1.
- `item_key` = `results_field_key(r, f)` (`arp/schemas/review.py`).
- List-item fields (`f.basis` starting with `action:`, `region:`, `target:` or `phaseout:`, as `period_key`
  treats them) are left out. Within one run, a cell takes the candidate with the latest
  `period_end`, then the first in results order.

**The latest decision wins.** For each cell:

1. Candidates whose effective decision (`effective_decisions`) is `reject` with a `reason_code` other than
   `not_disclosed` are dropped; the rest decide.
2. Each remaining candidate has a time: the `decided_at` of its run's newest decision row for the `item_key`, else
   its run's `created_at`. The candidate with the newest time decides (so a newer run whose value never needed review
   wins over an older decision, as in the one-company ledger). When the deciding candidate has decision rows, its
   item state (`item_states()`) gives the status:
   - final (`second_done` or `final`) with `approve`: `approved`, value `f.value`; a final approve of a field with no
     value (`value_state` `not_found`) gives `not_disclosed` with value `null`;
   - final with `correct` (or a legacy `edit`): `approved`, value from `corrected_value` (or `edited_value`), and
     its `unit` when present;
   - final with `reject` and `reason_code` `not_disclosed`: `not_disclosed`, value `null`;
   - any other state (pending, first_done, escalated, disagreed): `needs_you`, value `f.value`.
3. When the deciding candidate has no decision row, its field gives the status: an open review item of that run for the `item_key` (`f.route` in `review`, `hold`): `needs_you`;
   else `unreviewed`, value `f.value` when `f.value_state` is `found` or `zero`, else `null`. `approved` and
   `not_disclosed` mean a person decided; an auto-accepted answer, found or not found (also `no_passage`), is only
   `unreviewed`.
4. An `approved` cell, or an `unreviewed` one with a value, becomes `calculated` when the deciding run's schema
   (`load_run_schema`) gives that field a `derived_rule` (only boolean fields can have one today).

Except for a final `correct`, `unit` is `f.unit` of the deciding run. Values keep their stored JSON type, in their
own currency and unit (no conversion).

Response `200`:

```json
{"year": 2025, "years": [2025, 2024],
 "companies": [{"company_id": "str", "name": "str"}], "companies_total": 0,
 "fields": [{"field_id": "str", "name": "str"}],
 "cells": [{"company_id": "str", "field_id": "str", "year": 2025, "value": "str|number|bool|null",
            "unit": "str|null", "status": "approved|needs_you|calculated|not_disclosed|unreviewed",
            "run_id": "str", "item_key": "str"}]}
```

- `years`: every year that has a cell after the `fields` and `companies` filters, newest first. `year`: the
  parameter; when `year` is absent, the year with the most cells, the newer on a tie (`null` when there are none). `cells` hold only that year.
- `companies` and `fields`: those with a cell in that year, sorted by `name`, case-insensitive; a company's `name`
  is `r.name` from the newest run holding it, a field's `name` is `f.field_name` from the newest run holding it.
- At most 200 companies: `companies_total` counts them all, `companies` and `cells` keep the first 200 by name.
- `run_id` and `item_key`: those of the deciding run.

**`GET /api/argus/ledger-grid.csv`**, same parameters and cells (all companies, no 200 cap), `text/csv`,
`Content-Disposition: attachment; filename="company-ledger-<year>.csv"`, header
`company,company_id,field,field_id,year,value,unit,status,run_id,item_key`, one line per cell sorted by company
name, then field name (case-insensitive), empty for `null`.

**Page `#/argus/ledger`** (`ArgusLedger.tsx`, no company in the route). The head keeps `Company ledger`, the
`Switch company` search and its link; the `h1` reads `Company ledger` and the help line becomes `One year of
extracted values across companies. Pick a company above for its history.` Below:

- Filters: `What` (`select`: `All fields`, then one option per schema from `GET /api/extraction/schemas/overview`
  (its latest version), by name; choosing one reads `GET /api/extraction/schemas/{schema_id}` and sends `fields=`
  with its `fields[].field_id` in order), `Year` (`select` of `years`),
  `Filter companies` (text, client-side, keeps the columns whose name contains it, case-insensitive), and a checkbox
  `Only what needs me` (client-side: every cell that is not `needs_you` shows empty).
- A legend: `Approved`, `Needs you`, `Calculated`, `Not disclosed`, `Unreviewed`, each with its dot.
- A link `Download CSV` to `/api/argus/ledger-grid.csv?year=<year>` (plus `&fields=<ids>` with a schema chosen).
- The grid: a `table` with caption `Values for <year>`, a header cell `Field`, one column per company (its name, a
  link to `#/argus/ledger/` + `encodeURIComponent(company_id)`), one row per field. A cell shows the value as stored, a space and the unit
  when it has one; `not disclosed` for `not_disclosed`; `not found` for a `needs_you` cell with value `null`; `not found (unreviewed)` for an `unreviewed` cell with value `null`; and a
  dot with the status label as its accessible name (`span.ledger-dot` with `aria-label`). A pair with no cell shows
  `—`. Under the table: `— means this field was not extracted for that company yet.` When `companies_total` > 200:
  `Showing 200 of <n> companies. Filter or pick a schema to see the rest.`
- The table scrolls inside `div.ledger-grid-scroll` (fixed height `min(70vh, 720px)`, both scroll bars); the header
  row and the `Field` column stay in place while it scrolls. At 390 px the page itself does not scroll sideways.

**Dots** are 8 px circles: `approved` filled `--text`, `calculated` a 1 px `--text` outline, no fill, `needs_you`
amber fill (`--warn`), `not_disclosed` muted outline (`--muted`), `unreviewed` muted fill (`--muted`). No blue: no agent works here.

**Source panel.** Clicking a cell with a value or status opens an `aside` with `aria-label="Source"` beside the grid
(over it below 1100 px, closed by `Close` or Escape, focus back on the cell): `<company> · <field>`, the year, the
value with unit and status, and from `GET /api/review/runs/<run_id>/items/<item_key>/context` the first evidence
quote and `<title, else source_filename>, page <page>`; a link `Open in Review` to
`#/argus/review/<run_id>/<item_key>` for a `needs_you` cell, else `Open the run` to `#/argus/inspector/<run_id>`;
both ids pass through `encodeURIComponent`.
When the context call fails the panel shows `The source could not be loaded.` Cells are buttons, reachable by Tab.

The page fetches the grid when a filter that the API takes (`What`, `Year`) changes; it does not poll. The first
request sends no `year`; every later request sends `year=<the Year select's value>` and, with a schema chosen,
`fields=<its ids>`. If the answer's `years` does not hold the sent year, the Year select shows the answer's `year`.

## Defaults taken

1. Company detection stays deterministic (identifiers, then registry names); the plan's "identity matcher" needs a
   model and web search and stays in Argus step 1 (as `research-desk-wave1` default 8).
2. The chat-only index goes into `document_chunks` under `doc_id` `desk_upload_<id>` and the non-company key
   `desk_chat_<id>`, so the first question does not wait for a parse; `research-desk-wave1` chunked in memory per
   turn, written before the Postgres index existed.
3. At most 2 uploads are read at once per API process, so a batch of 20 cannot starve the turns.
4. The worker deletes expired uploads daily; the plan says "deleted after 30 days", which a manual command alone
   would not keep.
5. The grid's path is `GET /api/argus/ledger-grid` because `GET /api/argus/ledger` already answers the company
   search with another shape (`argus-target-state` AC-54).
6. The grid keys on `company_id` like the one-company ledger, so a column header links to it; `argus-screens` keyed
   on `issuer_key`.
7. A candidate rejected for a reason other than "not disclosed" is dropped, so an older approved value can show;
   `argus-screens` showed such a cell as `needs_you`, but a rejected value waits for nobody.
8. The overview endpoint leaves review items out (efficiency, see slice 3); the page counts them from the shared
   query as today.
9. The overview card replaces `Chat with documents`, which the Ask ARP drawer supersedes; it waits for PR #465.
10. Upload chips are not blue: blue means an agent works (owner colour rule of 2026-12-09).
11. The grid shows at most 200 company columns per request; the CSV has all.
12. In the grid a newer run's value that never needed review beats an older decision (its time is its run's
    `created_at`), as the one-company ledger already lets the newer run win a year; `argus-screens` let any decision
    beat an undecided newer run.

## Rows this spec supersedes

- `research-desk-wave1` AC-61 to AC-80 and AC-86: restated here within AC-1 to AC-36. The
  test-writer moves their hidden tests from `specs/research-desk-wave1/` to `specs/desk-uploads-ledger/` under the
  new IDs and changes them where this spec differs (the index, the reap, the worker, the chip colour, the company
  search box).
- `argus-screens` AC-1 to AC-17 (slice 5: tab row, overview, card, step labels) and AC-21 to AC-46 (slice 6: the
  ledger): retired. The tab row and step labels were replaced by `app-layout-linear`; the overview and card rows are
  restated here within AC-37 to AC-46, the ledger rows within AC-47 to AC-62. `specs/argus-screens/` tests of those IDs are
  retired by the test-writer in the holdout PR for this spec.

## Notes for the builder

- Smallest diff that meets the rows; no refactors of the turn pipeline, `local_files.py` or `select_evidence.py`.
- Read `docs/CODE_STYLE.md` first; run `/simplify` on your diff before the PR.
- `arp.argus` and `arp.research_desk` never import each other; `python3 .github/scripts/arch_guard.py --strict`
  passes.
- Each slice that adds or changes an endpoint regenerates `openapi` and the frontend types and adds `contract.ts`
  lines.
- Slices 2, 3 and 4 change UI: Playwright screenshots at 1440 and 390 px in Marine and Schneeweiß, then
  `/impeccable audit`. UI text in English; never the word "product".
- Slice 1 uploads files: run the gitleaks false-positive rule (`# gitleaks:allow`) on id-like fixtures.

## Acceptance

API and CLI rows of all slices (AC-1 to AC-29, AC-33b, AC-37 to AC-38b, AC-47 to AC-54) run on the
`research-desk-wave1` holdout harness: a fresh Postgres database, own
data folders (`ARP_DOCUMENTS_DIR`, `ARP_RUNS_DIR`, `ARP_DESK_UPLOADS_DIR`, …), `ARP_AUTH_MODE=local` with `alice`
and `bob` (analysts), `ada` (approver) and `vic` (viewer), the fake model, `ARP_MAX_UPLOAD_BYTES=1000000`. Company
`Acme Power` (active `UNIVERSE` identifier `acme`, so its key is `acme`; active LEI `5299000ACMEPOWER0012`, active ISIN `DE000ACME001`) is in the registry. Every fixture PDF page holds at least 40 characters of
text, so `check_intake` never finds `no text layer` by accident. Upload rows wait for `status` other than `reading` (at most 30 s). UI rows run headless Chromium on the e2e stack; "routed"
means the row's API answers are stubbed. Slice 4 API rows call as `alice` and write runs and decisions
through the app's `RunStore` into that fresh database.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | Alice's chat C; a valid 2-page text PDF | `POST /api/desk/chats/C/uploads` | `202`, `status` `reading`; within 30 s `GET .../uploads` shows it `ready`; `GET /api/desk/chats/C` scope holds `{"kind": "upload", "ref": "<id>"}` | holdout |
| AC-2 | 1 | Alice (analyst) and Vic (viewer), each with a chat (Vic's made directly in the database) | each uploads a valid PDF | Alice `202`; Vic `403` | holdout |
| AC-3 | 1 | files `a.html`, `a.exe`, `a.txt` | upload each | each `415`, detail `Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded.` | holdout |
| AC-4 | 1 | a 1 000 001-byte `.pdf` | upload | `413`, detail `File is larger than the 1 MB upload limit.`; `$ARP_DESK_UPLOADS_DIR` holds no file | holdout |
| AC-5 | 1 | `x.pdf` holding `hello`; `x.docx` holding `hello` | upload each | each `415`, detail `The file content does not match its type.` | holdout |
| AC-6 | 1 | `.hidden.pdf`; an empty `e.pdf` | upload each | `400` `File names cannot start with a dot.`; `400` `The file is empty.` | holdout |
| AC-7 | 1 | a chat with 20 upload rows (18 `ready`, 2 `failed`) | a 21st valid PDF | `409`, detail `A chat holds at most 20 uploads.` | holdout |
| AC-8 | 1 | a valid PDF named `Q3 report (final).pdf` | upload | the file is at `$ARP_DESK_UPLOADS_DIR/<chat>/<id>/Q3_report__final_.pdf`; the record's `filename` is `Q3 report (final).pdf` | holdout |
| AC-9 | 1 | Alice's chat C with upload U | Bob (analyst) and then Ada (approver) each call `GET /api/desk/chats/C/uploads`, `POST /api/desk/chats/C/uploads` with a valid PDF and `POST .../uploads/U/save` with `{}` | all six answers `404` | holdout |
| AC-10 | 1 | a PDF whose page 1 holds `5299000ACMEPOWER0012` | upload, wait | `detection` `lei`, `detected_company_id` `acme`, `detected_company_name` `Acme Power` | holdout |
| AC-11 | 1 | a PDF whose page 2 holds `DE000ACME001` and no LEI | upload, wait | `detection` `isin`, `detected_company_id` `acme` | holdout |
| AC-12 | 1 | registry companies `Acme Power` (key `acme`) and `Acme` (key `acme-short`); a PDF whose page 1 says `acme power annual report` | upload, wait | `detection` `name`, `detected_company_id` `acme` | holdout |
| AC-12b | 1 | registry companies `Acme Power` (key `acme`) and `Northwind Grid Holdings` (key `northwind`); a PDF whose page 1 says `Acme Power annual report 2025`, page 2 has the header `Acme Power` and the line `our largest customer, Northwind Grid Holdings` | upload, wait | `detection` `name`, `detected_company_id` `acme` | holdout |
| AC-13 | 1 | a 5-page PDF whose only `Acme Power` mention and LEI are on page 4 | upload, wait | `detection` `none`, `detected_company_id` `null` | holdout |
| AC-14 | 1 | AC-10's upload U in Alice's chat A (unsaved, `ready`); Alice's chat B with scope company `acme` and no report files | a Quick turn in B, then one in A | B: no source has `kind` `upload`, the answer's only sentence is `I found no reports or saved data in this chat's scope.`; A: a source has `kind` `upload`, `upload_id` U, `company_name` `Acme Power`; `$ARP_DOCUMENTS_DIR/acme` does not exist | holdout |
| AC-15 | 1 | AC-10's upload U `ready` | read `document_chunks` | every chunk of U has `doc_id` `desk_upload_<U>` and `company_id` `desk_chat_<A>`; no chunk has `company_id` `acme` | holdout |
| AC-16 | 1 | AC-10's upload U `ready` | `POST .../uploads/U/save` `{}` | `200`, `saved_company_id` `acme`, `saved_company_name` `Acme Power`, `saved_at` set; `$ARP_DOCUMENTS_DIR/acme/other/acme-report.pdf` exists with the same bytes (the upload was named `acme-report.pdf`) | holdout |
| AC-16b | 1 | the same bytes already stored as `$ARP_DOCUMENTS_DIR/acme/other/old.pdf`; a second chat's `ready` upload of them | save `{}` | `200`, `saved_company_id` `acme`; no new file under `$ARP_DOCUMENTS_DIR/acme/other/` | holdout |
| AC-17 | 1 | a `ready` upload with `detection` `none` | save `{}`; then `{"company_id": "nope"}`; then `{"company_id": "acme"}`; then `{"company_id": "acme"}` | `422` `Pick the company to save this report under.`; `422` `Unknown company: nope`; `200`; `409` `Already saved.` | holdout |
| AC-18 | 1 | an upload still `reading` (the fake parser waits) | save `{}` | `409` `The upload is still being read.` | unit |
| AC-19 | 1 | unsaved upload U1 created 31 days ago, unsaved U2 created 29 days ago, both indexed | `arp retention cleanup --apply` | output has the line `deleted: desk upload <U1>` and no line ending `desk upload <U2>`; U1's file, folder, `desk_uploads` row, `desk_scope` row and `document_chunks` rows are gone; U2's remain | holdout |
| AC-20 | 1 | upload U3 saved, created 40 days ago | `arp retention cleanup --apply` | no line names U3; its file, row and chunks remain; the saved report under `$ARP_DOCUMENTS_DIR` remains | holdout |
| AC-21 | 1 | as AC-19 | `arp retention cleanup` (no `--apply`) | output has `would delete: desk upload <U1>`; U1's file and row remain | holdout |
| AC-22 | 1 | `$ARP_RUNS_DIR/r9/manifest.json` `{"status": "done"}` and `r9/out.json`, both 3651 days old; one original in `blob_store_dir` 3651 days old; unsaved upload U1 31 days old | `arp retention cleanup` | `would delete:` lines for both r9 files, the original and `desk upload <U1>`; the summary line starts `would delete <n>, held 0,` where n is the number of `would delete:` lines | holdout |
| AC-23 | 1 | an encrypted PDF with a password | upload, wait | `status` `failed`, `error` `password protected` | unit |
| AC-24 | 1 | `reading` upload rows created 61 and 59 minutes ago | `reap_stale_desk_turns(now=<the current time>)` | the 61-minute row is `failed`, `error` `Reading stopped. Upload the file again.`; the 59-minute row stays `reading`; with `now=None` both are `failed` | unit |
| AC-24b | 1 | an upload failed by the reap while its reader is still parsing | the reader finishes | the row stays `failed` with the reap's `error` | unit |
| AC-25 | 1 | unsaved upload 31 days old; `trace_retention` run once with a short interval | the loop's first pass | the upload's row and file are gone | unit |
| AC-26 | 1 | Alice's chat C, upload U of chat D (also Alice's) | `PUT /api/desk/chats/C/scope` with `{"items": [{"kind": "upload", "ref": "<U>"}]}` | `422`, detail `Unknown upload: <U>` | holdout |
| AC-27 | 1 | 4 PDFs uploaded at once into one chat, the fake parser counting concurrent calls | all reach `ready` | at most 2 parses ran at the same time | unit |
| AC-28 | 1 | a turn in a chat whose scope holds companies only (no upload) | `pytest backend/tests/test_desk_api.py backend/tests/test_argus_from_desk.py` | every test that exists on `main` `bc51aac` passes with its body unchanged (regression) | unit |
| AC-29 | 1 | `python3 .github/scripts/arch_guard.py --strict` | on the slice 1 PR | exit 0 | unit |
| AC-30b | 2 | routed: on `#/argus/desk` company `Acme Power` is picked; `POST /api/desk/chats` → 7 | drop a PDF | a `PUT /api/desk/chats/7/scope` with `{"kind": "company", "ref": "acme"}` in `items` is sent before the first `POST /api/desk/chats/7/uploads` | holdout |
| AC-30 | 2 | routed: `#/argus/desk`, `POST /api/desk/chats` → 7, uploads answer `reading`, then the list answers `ready`, one with `detected_company_name` `Acme Power`, one with `detection` `none` | drop 2 PDFs on `Upload documents` | the hash becomes `#/argus/desk/7`; rows show `Ready`, `Company found: Acme Power` and `Company not found`; each has `Save to the company`; the line `Uploads stay with this chat for 30 days. Save them to the company to keep them.` is shown | holdout |
| AC-31 | 2 | on `#/argus/desk/7`, routed upload answering `415` with the type detail | drop `a.txt` on the chat's drop zone | a row shows `a.txt` and `Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded.` | holdout |
| AC-32 | 2 | on `#/argus/desk/7`, routed save answering `200` with `saved_company_name` `Acme Power` | click `Save to the company` | a `POST /api/desk/chats/7/uploads/<id>/save` with body `{}` is sent; the row shows `Saved to Acme Power` and no `Save to the company` button | holdout |
| AC-33b | 2 | registry company `Beta Grid` (key `beta`) with no reports, values, risks or XBRL | `GET /api/desk/companies?q=beta&registry=true`; then `GET /api/desk/companies?q=beta` | the first lists `{"company_id": "beta", "name": "Beta Grid", "reports": 0, …}`; the second has `total` 0 | holdout |
| AC-33 | 2 | on `#/argus/desk/7`, routed save answering `422` `Pick the company to save this report under.` first and `200` after; `GET /api/desk/companies?q=acm&registry=true` answers `Acme Power` (`acme`) | click `Save to the company`, type `acm` in `Find the company`, click `Acme Power` | the row shows the `422` text and the box; the second save's body is `{"company_id": "acme"}`; the row then shows `Saved to Acme Power` | holdout |
| AC-34 | 2 | routed uploads list with one `reading` upload, then `ready` | open `#/argus/desk/7` and wait 5 s | the list was requested at least twice; after it answers `ready` no further list request is sent in the next 5 s | holdout |
| AC-35 | 2 | `#/argus/desk` | press Tab until `browse` has focus, press Enter | a file chooser opens (`filechooser` event) | holdout |
| AC-35b | 2 | routed: `#/argus/desk/7` whose scope holds company `acme` and upload `5`; `GET /api/desk/companies` answers `Beta Grid` (`beta`) | click `+ Saved company`, pick `Beta Grid`, ask `q` | the `PUT /api/desk/chats/7/scope` body's `items` hold `{"kind": "upload", "ref": "5"}` besides both companies | holdout |
| AC-36 | 2 | the e2e stack; registry company `Acme Power` with active `UNIVERSE` identifier `acme` and active LEI `5299000ACMEPOWER0012` added to its database; a text PDF holding that LEI | on `#/argus/desk` drop the PDF, wait for `Ready`, click `Save to the company`, reload | after the reload the row shows `Saved to Acme Power` (journey) | holdout |
| AC-37 | 3 | Alice with chats 1 to 6 (6 newest); 2 runs; a default profile `Deep` | `GET /api/argus/overview` | `200`; `recent_chats` holds 5 chats, ids 6, 5, 4, 3, 2 in this order; `runs` equals all rows of `GET /api/argus/runs?limit=200`; `flows` equals `GET /api/argus/flows`'s `flows`; `profile` `{"name": "Deep"}` | holdout |
| AC-38 | 3 | Vic (viewer), no profiles in the database | `GET /api/argus/overview` | `200`, `recent_chats` `[]`, `profile` `{"name": "Standard"}` | holdout |
| AC-38b | 3 | Alice has chats 1 to 6, Bob has none | Bob calls `GET /api/argus/overview` | `recent_chats` `[]` | holdout |
| AC-39 | 3 | routed overview with `recent_chats` ids 1 to 4 titled `Alpha chat`, `Bravo chat`, `Charlie chat`, `Delta chat` | open `#/argus` | the `Research Desk` region shows `Recent` with exactly 3 links `Alpha chat`, `Bravo chat`, `Charlie chat` to `#/argus/desk/1`, `/2`, `/3`, and a link `All chats` to `#/argus/desk` | holdout |
| AC-40 | 3 | routed overview with `recent_chats: []` | open `#/argus` | the `Research Desk` region holds no `Recent` text and no chat link | holdout |
| AC-41 | 3 | `#/argus` | type `Which utilities name a coal exit year?` in `Ask Research Desk`, press Enter | the hash becomes `#/argus/desk` and its ask box holds that text; `sessionStorage` has no `arp.desk.question` | holdout |
| AC-42 | 3 | `#/argus` | press Enter in `Ask Research Desk` with only spaces | the hash stays `#/argus` | holdout |
| AC-43 | 3 | routed like AC-30 | drop 2 PDFs on the card's drop zone | the hash becomes `#/argus/desk/7` and the two rows show as in AC-30 | holdout |
| AC-44 | 3 | `#/argus` on the e2e stack, no profile in its database | read the head | its links in order have accessible names starting `New extraction run` (→ `#/argus/new`), `Open Research Desk` (→ `#/argus/desk`), `Profile: Standard` (→ `#/argus/settings`) | holdout |
| AC-45 | 3 | `#/argus` on the e2e stack | read `.ov-side` | no button `Chat with documents`; exactly one `.orb` element inside `main#main`, and it is inside the `Research Desk` region | holdout |
| AC-46 | 3 | `#/argus` on the e2e stack; an extraction run manifest with status `running` written to its RunStore | count API requests for 10 s | requests to the path `/api/argus/overview` 3 to 5 times; to the exact paths `/api/argus/runs` and `/api/argus/flows` (any query) 0 times | holdout |
| AC-47 | 4 | company `rwe` (name `RWE`, results records with `issuer_key` `rwe-issuer`) with Total capex, unit `EUR m`: run R1 (12 Oct) value 11 320, 2024, final `approve`; run R2 (29 Nov) value 11 887, 2025, final `approve`; field `Coal exit year` in R2 routed `review`, 2025, no decision | `GET /api/argus/ledger-grid?year=2025` | `cells` holds `{"company_id": "rwe", "field_id": "<capex id>", "year": 2025, "value": 11887, "status": "approved", "run_id": "R2", …}` and the coal exit cell with `status` `needs_you`; `years` `[2025, 2024]` | holdout |
| AC-48 | 4 | company `rwe`, field `capex`, 2025: run R1 value 100 with a final `approve`; newer run R2 value 120 with a final `reject`, reason `not_disclosed`, decided after R1's `approve` | `GET /api/argus/ledger-grid?year=2025` | the cell is `"value": null`, `"status": "not_disclosed"`, `"run_id": "R2"` | holdout |
| AC-48b | 4 | as AC-48, but R2's final `reject` has reason `wrong_value` | `GET /api/argus/ledger-grid?year=2025` | the cell is `"value": 100`, `"status": "approved"`, `"run_id": "R1"` | holdout |
| AC-48c | 4 | R1 2025 capex 100 with a final `approve` decided 2026-01-10; run R3 created 2026-02-01 with capex 110, 2025, `value_state` `found`, never routed, no decision | `GET /api/argus/ledger-grid?year=2025` | the cell is `"value": 110`, `"status": "unreviewed"`, `"run_id": "R3"` | holdout |
| AC-49 | 4 | R2 has a final `correct` (one decision row, `second_required` false) with `corrected_value` `{"value": 12000, "unit": "EUR m"}`; a boolean field with a `derived_rule` found `true` and never routed | `GET /api/argus/ledger-grid?year=2025` | the corrected cell `value` 12000, `unit` `EUR m`, `status` `approved`; the boolean cell `status` `calculated` | holdout |
| AC-50 | 4 | the fixtures of AC-47 | `GET /api/argus/ledger/rwe` and `GET /api/argus/ledger?q=rw` | both answers equal the JSON the test-writer recorded for these fixtures on `main` `bc51aac`, stored with the test (regression) | holdout |
| AC-51 | 4 | the AC-47 fixtures written to the e2e stack's RunStore; `#/argus/ledger/rwe` | the page loads | the one-company page shows as before: `Approved values over time`, the `Runs` tab, `Switch company: name, ticker, LEI` (regression of `argus-target-state` AC-52, AC-54) | holdout |
| AC-52 | 4 | 3 companies `B Co` (id `b-co`), `a Co` (`a-co`), `C Co` (`c-co`), each with 2025 cells for fields `capex` and `coal` | `GET /api/argus/ledger-grid?fields=capex&companies=A-CO,c-co&year=2025` | `200`; `companies` `[{"company_id": "a-co", "name": "a Co"}, {"company_id": "c-co", "name": "C Co"}]`; `fields` only `capex`; 2 cells | holdout |
| AC-52b | 4 | any data | `GET /api/argus/ledger-grid?year=x` | `422` | holdout |
| AC-53 | 4 | 205 companies with a 2025 cell each | `GET /api/argus/ledger-grid?year=2025` and `GET /api/argus/ledger-grid.csv?year=2025` | JSON: `companies_total` 205, 200 `companies`; CSV: header `company,company_id,field,field_id,year,value,unit,status,run_id,item_key` and 205 lines, `Content-Disposition` `attachment; filename="company-ledger-2025.csv"` | holdout |
| AC-54 | 4 | a field without `period_end` in run R3 (created 2026-03-02), no flow | `GET /api/argus/ledger-grid?year=2025` | the cell has `year` 2025 | unit |
| AC-55 | 4 | routed grid of AC-47 (2 fields, 1 company) | open `#/argus/ledger` | caption `Values for 2025`; header `Field`, `RWE` (a link to `#/argus/ledger/rwe`); the capex cell reads `11887 EUR m` with a dot named `Approved`; the coal exit cell holds a dot named `Needs you` with computed background colour equal to `--warn`; legend `Approved`, `Needs you`, `Calculated`, `Not disclosed` | holdout |
| AC-56 | 4 | the same | tick `Only what needs me` | the capex cell shows no text and no dot; the coal exit cell is unchanged; the rows and columns stay | holdout |
| AC-57 | 4 | the same, context routed with quote `Capex rose to EUR 11.9bn` from `Annual report 2025`, page 112 | click the capex cell | an `aside` `Source` shows `RWE · Total capex`, `2025`, `Capex rose to EUR 11.9bn`, `Annual report 2025, page 112` and a link `Open the run` to `#/argus/inspector/R2`; Escape closes it and focus is on the cell | holdout |
| AC-58 | 4 | the same, context routed `500` | click the coal exit cell | the panel shows `The source could not be loaded.` and a link `Open in Review` to `#/argus/review/R2/` + `encodeURIComponent(<item_key>)` | holdout |
| AC-59 | 4 | routed schemas: `Climate` with fields `capex`, `coal`; choose it in `What` | the select changes | a grid request with the query parameters `fields=capex,coal` and `year=2025` (any order) is sent; `Download CSV`'s `href` is `/api/argus/ledger-grid.csv` with those two parameters (any order) | holdout |
| AC-60 | 4 | routed grid with 30 companies, `#/argus/ledger` at 390 × 844 | read the page | `document.documentElement.scrollWidth` ≤ 390; `div.ledger-grid-scroll` has `scrollWidth` > `clientWidth`; after scrolling it 300 px right, the `Field` header cell's left edge has not moved | holdout |
| AC-61 | 4 | routed grid with `companies_total` 205 | open `#/argus/ledger` | the line `Showing 200 of 205 companies. Filter or pick a schema to see the rest.` | holdout |
| AC-62 | 4 | the AC-47 fixtures written to the e2e stack's RunStore, R2's capex citing a quote `Capex rose to EUR 11.9bn` | open `#/argus/ledger`, click the capex cell, then `RWE` in its column header | the panel shows `Capex rose to EUR 11.9bn`; the hash becomes `#/argus/ledger/rwe` and its `h1` reads `RWE` (journey) | holdout |
| AC-63 | 2, 3, 4 | the running app with the demo pack, Marine and Schneeweiß, 1440 and 390 px | the evaluator walks: drop two PDFs on Research Desk, save one; the Overview card (ask, drop, recent); the ledger grid (filters, a cell's source) | each works as described; amber only where a person acts, blue only on `Reading`; no one-sided thick bar; nothing overflows the page at 390 px | evaluator |

Must not change (each also a row): the one-company ledger and the company search (AC-50, AC-51); a desk turn
without uploads (AC-28); retention output for runs and originals (AC-22); the architecture rules (AC-29); the
Overview head links of `app-layout-linear` AC-39 (AC-44 keeps them first).

## Slices

| Slice | Risk | Size | PR contents | Rows | Starts after |
|---|---|---|---|---|---|
| 1 | `risk:high` | M | settings; `arp/research_desk/uploads.py`; three routes and the scope kind in `api/routers/desk.py`; turn sources; reap; retention and worker; OpenAPI + types; tests | AC-1 to AC-29 (with AC-16b, AC-24b) | now |
| 2 | `risk:normal` | M | `FileDropZone`, `lib/deskUploads.ts`, DeskStart drop zone, DeskChat upload list and save with company search; `contract.ts` | AC-30 to AC-36 (with AC-30b, AC-33b, AC-35b) | slice 1 |
| 3 | `risk:normal` | S | `GET /api/argus/overview`; `ArgusOverview` reads it; profile link; Research Desk card; `DeskStart` reads `arp.desk.question`; OpenAPI + types | AC-37 to AC-46 (with AC-38b) | slice 2 and v2 PR #465 on `main` |
| 4 | `risk:normal` | M | `arp/argus/ledger_grid.py`; `GET /api/argus/ledger-grid` and `.csv`; grid, filters, dots and source panel on `#/argus/ledger`; OpenAPI + types | AC-47 to AC-62 (with AC-48b, AC-48c, AC-52b) | now (parallel to slice 1) |

AC-63 runs with the last of slices 2 to 4 to merge.
