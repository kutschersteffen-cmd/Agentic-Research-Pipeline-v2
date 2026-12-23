# Audit package: one ZIP that shows where a value came from

Status: Approved (self-approved 2026-12-13 after four spec-critic passes, all findings fixed as suggested, under the
owner's standing rule)
Slug: `audit-package`
Risk: `risk:normal` (two read-only endpoints and two download links; no migration, no change to any stored row or
existing response)
Size: `S`–`M`, two slices, one PR each (about 2–3 factory days). Each PR says `Spec: audit-package`; slice 2's PR runs
the rows of both slices.

## Summary

An auditor, a model-risk reviewer or a client asks: "where does this number come from, which model read it, who
signed it off?" Today the answer is spread over four screens (fact trail, run review, model-call inspector, document
viewer) and cannot be handed over. This spec adds an **audit package**: on a button press the app returns a ZIP for
one value (a `field_observations` row, which is what every Company Ledger fact points to) or for a whole run. The ZIP
holds a machine-readable `package.json`, a readable `index.html` that prints cleanly (the browser's "Save as PDF" makes
the PDF), and a `SHA256SUMS` file. Everything is read from rows that exist on `main`; the package is built at read
time and nothing new is stored.

Decided in thread "Bewerte ARP-Roadmap" (review page "Zielbild-Briefing: Abgleich mit main", 2026-12-13): small spec
now, no replay, no DDL.

## What exists on `main` (checked on `0e533f5`)

| Piece | Where |
|-------|-------|
| The value: `field_observations` (`id`, `company_id`, `field_id`, `field_version`, `source_kind`, `run_id`, `load_id`, `period_start`, `period_end`, `basis`, `value`, `value_state`, `unit`, `canonical_value`, `canonical_unit`, `scale_applied`, `fx_rate`, `fx_rate_ref`, `qualifiers`, `confidence`, `checks`, `route`, `method`, `created_at`) | `arp/db/models.py::FieldObservation` |
| The facts built on it: `company_facts` (`id`, `status`, `valid_from`, `valid_to`, `superseded_by`, `decision_id`, `observation_id`) | `arp/db/models.py::CompanyFact` |
| Evidence: `value_citations` (`doc_id`, `content_key`, `page`, `sheet`, `location`, `quote`, `span_text`, `char_start`, `char_end`, `table_ref`, `passage_id`, `grounded`, `match_method`, `match_score`, `role`) | `arp/db/models.py::ValueCitation` |
| The chunk a citation's `passage_id` names (`chunk_id` = `passage_id`): `parser_version`, `chunker_version`, `page`, `char_start`, `char_end` | `arp/db/postgres_models.py::DocumentChunkModel` |
| Documents: `doc_id`, `title`, `doc_type`, `published_at`, `source_url`, `content_key`, `storage_uri`, `local_path` | `arp/db/models.py::Document` |
| Model calls: `model_calls` (`call_id`, `run_id`, `attempt_no`, `company_key`, `company_id`, `field_id`, `field_ids`, `stage`, `role`, `provider`, `model`, `model_revision`, `configured_model`, `prompt_version`, `system`, `prompt`, `answer`, tokens, `cost_usd`, `seconds`, `error`, `fallback_from`, `retry_no`, `created_at`) and `model_call_chunks` (`chunk_id`, `rank`, `sent`) | `arp/db/trace_models.py` |
| Roles of a call: `summary`, `gate`, `extractor`, `verifier`, `adjudicator`, `vision` | `arp/platform/trace.py::ROLE_STAGE` |
| Check results, model diversity among them (`check_id` `model_diversity`) | `field_observations.checks`; `arp/checks/model_diversity.py` |
| Human review: `review_decisions` (`decision`, `reviewer`, `user_id`, `role`, `edited_value`, `comment`, `decided_at`), linked through `review_item_observations`; `review_cosigns` | `arp/db/models.py` |
| Run: `runs` (`run_id`, `run_type`, `status`, `model`, `verifier_model`, `created_at`), `run_attempts` (`attempt_no`, `started_at`, `ended_at`, `status`, `principal`) | `arp/db/models.py::Run`, `arp/db/trace_models.py::RunAttempt` |
| Existing read paths to reuse: fact trail `arp/db/company_view.py::trail`, call detail `arp/api/routers/run_trace.py::read_call` (redacts prompts below `analyst`) | |

There is no stored prompt hash; the package computes one. `documents.content_key` is the sha256 of the bytes for most
sources but hashes the accession for EDGAR filings (`arp/ingestion/edgar.py`), so the package computes the bytes hash
itself where it can read the bytes.

## What changes

### Slice 1: the package (backend)

1. **Endpoints**, in a new router `arp/api/routers/audit_package.py`, both with
   `dependencies=[Depends(require_role("analyst"))]` (prompts are hidden below `analyst` today, see `read_call`):
   - `GET /api/observations/{observation_id}/audit-package.zip`: one observation. Unknown id: `404` with detail
     `Observation not found`.
   - `GET /api/runs/{run_id}/audit-package.zip`: every observation whose `run_id` is the run. Unknown run (no `runs`
     row): `404` with detail `Run not found`. A run with more than 5000 `model_calls` rows: `413` with detail
     `Run too large for one audit package: <n> model calls (limit 5000)`.
   - Response: `200`, `media_type="application/zip"`, header
     `Content-Disposition: attachment; filename="audit-observation-<id>.zip"` or
     `attachment; filename="audit-run-<run_id>.zip"`.
   The package is built in one module `arp/db/audit_package.py` (reads, `package.json` dict, HTML, ZIP); the router
   only resolves the principal and returns the bytes. The ZIP is built in memory with `zipfile.ZIP_DEFLATED`. The
   5000-call limit is the only size bound: at a typical 20–40 KB of prompt text per call that is at most about 200 MB
   of text before compression, accepted for now; streaming is a follow-up if real runs come near it.
2. **ZIP entries**, exactly these three, in this order: `package.json`, `index.html`, `SHA256SUMS`. `SHA256SUMS` has two
   lines in `sha256sum` format, `<64 hex>  package.json` and `<64 hex>  index.html`, each ending in `\n`.
3. **`package.json`** (UTF-8, `json.dumps(..., indent=2, ensure_ascii=False, sort_keys=True, default=str)`):
   - `package_version`: `1`; `generated_at`: UTC time of the request, ISO 8601 ending in `Z`; `generated_by`:
     `{"user_id", "name", "role"}` of the principal; `scope`: `{"kind": "observation", "observation_id": <id>}` or
     `{"kind": "run", "run_id": "<id>"}`.
   - `run`: `null` when the observation has no `run_id`; else `run_id`, `run_type`, `status`, `model`,
     `verifier_model`, `created_at` and `attempts` (every `run_attempts` row: `attempt_no`, `started_at`, `ended_at`,
     `status`, `principal`, ordered by `attempt_no`).
   - `observations`: list ordered by `id`, each with every `field_observations` column named above (`checks` as
     stored), plus:
     - `company`: `{"id", "name"}` from `companies`.
     - `facts`: every `company_facts` row with this `observation_id` (`id`, `status`, `valid_from`, `valid_to`,
       `superseded_by`, `decision_id`), ordered by `id`.
     - `citations`: every `value_citations` row of the observation, ordered by `id`, with all its columns named above
       plus `parser_version` and `chunker_version` from the `document_chunks` row whose `chunk_id` equals
       `passage_id` (both `null` when `passage_id` is null or no such chunk exists).
     - `model_call_ids`: the `call_id`s of the observation's calls, ascending. A call belongs to an observation when
       its `run_id` equals the observation's `run_id`, its company is the observation's `company_id` (the call's
       `company_id`; when that is null, the `company_id` of the `run_companies` row with `run_id` = the call's `run_id`
       and `ref->>'company_id'` = the call's `company_key`), and its `field_id` equals the observation's `field_id` or its `field_ids` list contains it.
       Empty when the observation has no `run_id`.
     - `model_diversity`: `{"extractor_models": [...], "verifier_models": [...], "check": <entry or null>}`. The two
       lists are the sorted distinct `model` values of the observation's calls with `role` `extractor`
       (respectively `verifier`) and `error` null; `check` is the entry of `checks` whose `check_id` is
       `model_diversity`, or `null`.
     - `approvals`: the `review_decisions` reached through `review_item_observations` for this observation, plus the
       decision each of its `facts` names in `decision_id`, deduplicated by `id`, ordered by `decided_at` then `id`;
       each with `id`, `decision`, `reviewer`, `user_id`, `role`, `comment`, `edited_value`, `decided_at`.
     - `cosigns`: the `review_cosigns` whose `review_item_id` is one of the review items linked to this observation
       in `review_item_observations` (`id`, `reviewer`, `user_id`, `role`, `decided_at`),
       ordered by `decided_at` then `id`.
     - `load`: for an observation with `load_id`, `{"source_name", "fetched_at"}` (as the fact trail shows it, without
       `payload_uri`); else `null`.
   - `model_calls`: the calls in scope, ordered by `call_id`: for an observation package the union of its
     `model_call_ids`; for a run package every `model_calls` row of the run (gate and summary calls included). Each
     with `call_id`, `run_id`, `attempt_no`, `company_key`, `company_id`, `field_id`, `field_ids`, `stage`, `role`,
     `provider`, `model`, `model_revision`, `configured_model`, `prompt_version`, `system`, `prompt`, `answer`,
     `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `cost_usd`, `seconds`, `error`,
     `fallback_from`, `retry_no`, `created_at`, plus:
     - `system_sha256` = `sha256(system.encode("utf-8")).hexdigest()`, `prompt_sha256` =
       `sha256(prompt.encode("utf-8")).hexdigest()`;
     - `chunks`: its `model_call_chunks` rows (`chunk_id`, `rank`, `sent`), ordered by `rank`.
   - `documents`: every document a citation of the package names, ordered by `doc_id`, each with `doc_id`, `title`,
     `doc_type`, `published_at`, `source_url`, `content_key`, and:
     - `bytes_source`: one of `"storage_uri"`, `"blob_store"`, `"local_path"` or `null`: where the original bytes were
       read, the first that is a readable file of: `storage_uri` (a `file://` URI), the file
       `<settings.blob_store_dir>/<content_key[:2]>/<content_key>`, `local_path`; `null` when none is.
     - `document_sha256`: sha256 of those bytes, or `null`; `matches_content_key`: `document_sha256 == content_key`,
       or `null` when `document_sha256` is `null`.
     Each document is hashed once per package. `storage_uri` and `local_path` themselves never appear in the package
     (server paths).
4. **`index.html`**: one self-contained page, no `<script>`, no `<link>`, no `<img>`, no external URL other than the
   documents' `source_url` links; inline CSS with an `@media print` block (A4, no fixed heights). Every text from the
   database is HTML-escaped. A `source_url` becomes an `<a href>` only when it starts with `http://` or `https://`;
   otherwise it is shown as escaped text. Content:
   - `<title>` and `<h1>`: `Audit package · observation <id>` or `Audit package · run <run_id>`.
   - One `<section>` per observation, `<h2>` `<field_id> · <company name> · <period_end or "no period">`, with `<h3>`
     sections in this order: `Value` (value with unit, `value_state`, `source_kind`, `route`, `confidence`, run id,
     facts with status), `Evidence` (per citation: document title, page, quote, char range, parser version,
     grounded), `Model calls` (per call: role, provider, model, model revision, configured model, prompt version,
     `system_sha256`, `prompt_sha256`, prompt length in characters, error), `Checks` (per `checks` entry:
     `check_id`, outcome, detail; then the model diversity line), `Human review` (per approval: decision, reviewer,
     time, comment; or the text `No human decision recorded.`).
   - `<h2>Documents</h2>`: per document title, `doc_type`, `published_at`, `source_url` as a link, `content_key`,
     `document_sha256` (or `not available`).
   - `<h2>About this package</h2>`: generated at, generated by, package version, and the sentence
     `Full system and prompt texts and model answers are in package.json.`
   - A run package's HTML has a run block under the `<h1>`: run type, status, models, attempts, then
     `<h3>Run-level model calls</h3>` listing every call of the run that is in no observation's `model_call_ids`
     (same fields as an observation's `Model calls`).

### Slice 2: the buttons (frontend)

5. **Fact trail** (`frontend/src/pages/company/FactTrailPanel.tsx`, shown on the Company Ledger and on `#/companies/<ref>/facts`): each version in the trail gets a
   `FileLink` with class `link-button` (as the panel's `Close`) and text `Audit package` to `/api/observations/<observation.id>/audit-package.zip`, file name
   `audit-observation-<id>.zip`. `FileLink` already shows the server's error text (a viewer sees the `403` detail).
6. **Argus Monitor** (`frontend/src/pages/ArgusMonitor.tsx`, `#/argus/monitor/<run_id>`; amended 2026-12-13: the
   earlier target `pages/ArgusResults.tsx` is imported by no route on `main`): in the `ScreenHead`, directly
   after `Open inspector` (so before `Run review` and `Stop run` when those show), a `FileLink` with text `Download audit package` to
   `/api/runs/<run_id>/audit-package.zip`, file name `audit-run-<run_id>.zip`, class `button-link secondary`, shown
   for every run status.
7. Both URLs go into `frontend/src/api/client.ts` next to `exportRunCsvUrl` (`auditPackageObservationUrl`,
   `auditPackageRunUrl`). After the backend endpoints, `scripts/export_openapi.py` and `npm run gen:api` are re-run.

No prototype stage: two links on existing screens, no new screen.

## Out of scope

- Replaying a value without a model (zero-LLM replay), table-cell coordinates, regulator-specific formats.
- A server-rendered PDF (the browser prints `index.html`; the `reporting` extra stays optional).
- Putting the documents themselves into the ZIP (size and licences); the package names them and their hashes.
- Packages for values that are not `field_observations` rows (Argus `/ledger` run results without an observation,
  R&D Lab records, StewardIQ notes).
- Any new table, column or stored hash.

## Acceptance

Fixture ("the fixture"): one company `Acme AG`; one `runs` row `run_a` (`run_type` `extraction`, `status` `completed`, `model`
`model-x`, `verifier_model` `model-y`) with one `run_attempts` row (attempt 1, principal `dev`) and its
`run_companies` row (ref `company_id` `acme`); one document `doc_1` whose `storage_uri` is a `file://` path to a file
with the bytes `b"hello"` and whose `content_key` is `sha256(b"hello")`, `local_path` null, and no file under `blob_store_dir` for that key; one `document_chunks` row `ch_1` of `doc_1`
(`parser_version` `p1`, `chunker_version` `c1`); observation `O1` (field `scope1_emissions`, `run_id` `run_a`, value
`1234`, unit `tCO2e`, `checks` holding one entry with `check_id` `model_diversity`, outcome `pass`) with one
citation (`passage_id` `ch_1`, page 7, quote `Scope 1: 1,234 t`, `char_start` 100, `char_end` 116); four `model_calls`
of `run_a`, each with `company_key` `acme` and `company_id` = Acme AG's `companies.id`: C1 `extractor` `model-x` field `scope1_emissions`, C2 `verifier` `model-y` field
`scope1_emissions`, C3 `extractor` `model-x` field null with `field_ids` `["scope1_emissions", "revenue"]`, C4 `gate`
`model-x` field `revenue`; C1–C4 are inserted in that order, so their `call_id`s ascend, and each has a distinct
`system` and `prompt` (`sys-C<n>`, `prompt-C<n>`); C1 has one `model_call_chunks` row (`ch_1`, rank 1, sent true); a review item for `O1`
(via `review_item_observations`) with one `review_decisions` row (`approve`, reviewer `Steffen`, comment `checked
p. 7`) and one `review_cosigns` row for the same item (reviewer `Anna`); a current `company_facts` row for `O1`
whose `decision_id` is that `approve` decision. Observation `O2` (field `revenue`, no `run_id`, `source_kind`
`provider`, a `load_id`). Users: an `analyst` and a `viewer`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | the fixture, analyst | `GET /api/observations/<O1>/audit-package.zip` | `200`, `content-type` `application/zip`, `Content-Disposition` `attachment; filename="audit-observation-<O1>.zip"`; the ZIP's entry names are exactly `["package.json", "index.html", "SHA256SUMS"]` in that order | holdout |
| AC-2 | AC-1's ZIP | read `SHA256SUMS` | two lines, `<sha256 of package.json>  package.json` and `<sha256 of index.html>  index.html`, each ending in `\n` | holdout |
| AC-3 | AC-1's ZIP | read `package.json` | `package_version` 1; `scope` `{"kind": "observation", "observation_id": <O1>}`; `generated_by.role` `analyst`; `generated_at` ends in `Z` | holdout |
| AC-4 | AC-1's ZIP | `package.json` `observations` | one entry, `id` O1, `field_id` `scope1_emissions`, `value` 1234, `unit` `tCO2e`, `run_id` `run_a`, `company.name` `Acme AG`; `facts` has one row with `valid_to` null | holdout |
| AC-5 | AC-1's ZIP | `observations[0].citations[0]` | `doc_id` `doc_1`, `page` 7, `quote` `Scope 1: 1,234 t`, `char_start` 100, `char_end` 116, `passage_id` `ch_1`, `parser_version` `p1`, `chunker_version` `c1` | holdout |
| AC-6 | the fixture plus a second citation of O1 with `passage_id` null | AC-1's request | that citation's `parser_version` and `chunker_version` are `null` | holdout |
| AC-7 | AC-1's ZIP | `observations[0].model_call_ids` and top-level `model_calls[*].call_id` | both `[C1, C2, C3]` (C3 through `field_ids`; C4 is another field) | holdout |
| AC-8 | AC-1's ZIP | the `model_calls` entry of C1 | `role` `extractor`, `model` `model-x`, `system_sha256` = sha256 of C1's `system`, `prompt_sha256` = sha256 of C1's `prompt` (UTF-8 hex), `system` and `prompt` equal the stored texts, `chunks` `[{"chunk_id": "ch_1", "rank": 1, "sent": true}]` | holdout |
| AC-9 | the fixture with C1's `company_id` set to null (company only through `company_key` `acme`) | AC-1's request | `model_call_ids` still contains C1 | holdout |
| AC-10 | AC-1's ZIP | `observations[0].model_diversity` | `{"extractor_models": ["model-x"], "verifier_models": ["model-y"], "check": <the stored model_diversity entry>}` | holdout |
| AC-11 | AC-1's ZIP | `observations[0].approvals` | one entry (reached both through `review_item_observations` and the fact's `decision_id`), `decision` `approve`, `reviewer` `Steffen`, `comment` `checked p. 7`, `decided_at` set | holdout |
| AC-12 | AC-1's ZIP | `documents` | one entry `doc_1`, `bytes_source` `storage_uri`, `document_sha256` = sha256(`b"hello"`), `matches_content_key` true; the keys `storage_uri` and `local_path` appear nowhere in `package.json` | unit |
| AC-13 | the fixture with `doc_1`'s `storage_uri` file deleted, no file at `<blob_store_dir>/<key[:2]>/<key>` for its `content_key`, and `local_path` null | AC-1's request | `200`; `doc_1` has `bytes_source` null, `document_sha256` null, `matches_content_key` null | unit |
| AC-14 | the fixture, analyst | `GET /api/observations/<O2>/audit-package.zip` | `200`; `run` null; `observations[0].model_call_ids` `[]`; `model_calls` `[]`; `observations[0].load` has exactly the keys `["fetched_at", "source_name"]`; `approvals` `[]`; the key `payload_uri` appears nowhere in `package.json` | holdout |
| AC-15 | the fixture, analyst | `GET /api/runs/run_a/audit-package.zip` | `200`, filename `audit-run-run_a.zip`; `scope` `{"kind": "run", "run_id": "run_a"}`; `observations` ids `[O1]`; `model_calls` ids `[C1, C2, C3, C4]`; `run.attempts` one entry with `principal` `dev` | holdout |
| AC-16 | analyst | `GET /api/observations/999999999/audit-package.zip` | `404`, detail `Observation not found` | holdout |
| AC-28 | analyst | `GET /api/runs/no_such_run/audit-package.zip` | `404`, detail `Run not found` | holdout |
| AC-17 | the fixture, viewer | both endpoints | `403`, detail `Requires role 'analyst' or higher` | holdout |
| AC-18 | a run with 5001 `model_calls` rows | `GET /api/runs/<run>/audit-package.zip` | `413`, detail `Run too large for one audit package: 5001 model calls (limit 5000)` | unit |
| AC-19 | AC-1's ZIP | `index.html` | contains `<h1>Audit package · observation <O1></h1>`; `<h3>` texts in order `Value`, `Evidence`, `Model calls`, `Checks`, `Human review`; `<h2>Documents</h2>` and `<h2>About this package</h2>`; C1's `prompt_sha256`; the text `checked p. 7`; no `<script`, `<link`, `<img` | holdout |
| AC-20 | the fixture with O1's citation quote `<script>alert(1)</script>` | AC-1's request | `index.html` contains `&lt;script&gt;alert(1)&lt;/script&gt;` and no `<script` | holdout |
| AC-21 | the fixture without the review item, its decision and its cosign, and O1's fact with `decision_id` null | AC-1's request | `index.html` contains `No human decision recorded.` | holdout |
| AC-22 | the fixture, analyst | AC-1's request twice | the two `package.json` documents are equal after removing `generated_at` | holdout |
| AC-23 | the fixture, analyst | read the rows of `field_observations`, `value_citations`, `model_calls`, `review_decisions` and `company_facts`, then AC-1's request, then read them again | both reads equal (count and content) (regression: read-only) | holdout |
| AC-29 | the fixture, analyst | `GET /api/facts/<O1's fact>/trail` and `GET /api/model-calls/<C1>`, then AC-1's request, then both GETs again | each GET returns an equal body before and after (regression) | holdout |
| AC-24 | the fixture seeded into the e2e stack's Postgres, analyst, the facts page of `Acme AG` (`#/companies/<Acme id>/facts`, which opens `FactTrailPanel` on a click) | click the `scope1_emissions` fact, then `Audit package` in the trail's current version | a file `audit-observation-<id>.zip` downloads; it holds `package.json` whose `observations[0].id` equals that version's observation id; after a reload and a click on the same fact, the trail's current version again shows `Audit package` | holdout |
| AC-25 | `run_a` with `status` `completed`, seeded into the e2e stack's Postgres through `RunStore.save_manifest` as in `backend/tests/e2e/test_argus_showcase_pr3.py` plus the fixture rows; analyst; `#/argus/monitor/run_a` | click `Download audit package` in the page head next to `Open inspector` | a file `audit-run-run_a.zip` downloads with the three entries of AC-1; after a reload the link is still in the head next to `Open inspector` | holdout |
| AC-30 | the AC-25 setup; Run history (`#/history`) | click the `CSV` link in `run_a`'s row | a file `run_a.csv` downloads (regression: the run CSV export still works) | holdout |
| AC-26 | the AC-24 setup, viewer | click `Audit package` | next to the link the trail shows `Requires role 'analyst' or higher`; no file downloads | holdout |
| AC-27 | the Company Ledger trail and Argus Monitor at 390 px and 1440 px, light and dark | look at the new links | each fits its row without horizontal scrolling; on Argus Monitor the link looks like `Open inspector` (`button-link secondary`), in the trail like its `Close` link (`link-button`) | evaluator |
| AC-31 | AC-15's ZIP | `index.html` | contains `<h1>Audit package · run run_a</h1>`, the text `extraction`, `model-x` and `model-y` in the run block before the first observation's `<h2>` | holdout |
| AC-32 | AC-1's ZIP | `observations[0].cosigns` | one entry, `reviewer` `Anna` | holdout |
| AC-33 | the fixture with `doc_1`'s `content_key` `edgar-accession-x` and its `storage_uri` file holding `b"hello"` | AC-1's request | `doc_1` has `document_sha256` = sha256(`b"hello"`), `matches_content_key` false | unit |
| AC-35 | the fixture with `doc_1`'s `storage_uri` file deleted and `b"hello"` written to `<blob_store_dir>/<key[:2]>/<key>` | AC-1's request | `bytes_source` `blob_store`, `document_sha256` = sha256(`b"hello"`) | unit |
| AC-36 | the fixture with `doc_1`'s `storage_uri` file deleted, no blob file, `local_path` a file holding `b"hello"` | AC-1's request | `bytes_source` `local_path`, `document_sha256` = sha256(`b"hello"`) | unit |
| AC-37 | the fixture plus a blob file holding `b"other"` at `<blob_store_dir>/<key[:2]>/<key>` (the `storage_uri` file still holds `b"hello"`) | AC-1's request | `bytes_source` `storage_uri`, `document_sha256` = sha256(`b"hello"`) | unit |
| AC-38 | the fixture with `doc_1`'s `source_url` `javascript:alert(1)` | AC-1's request | `index.html` has no `href="javascript:`; the text `javascript:alert(1)` appears in it | holdout |
| AC-39 | AC-15's ZIP | `index.html` | contains `<h3>Run-level model calls</h3>` and C4's `prompt_sha256` before the first observation's `<h2>`; C1's `prompt_sha256` does not appear before that `<h2>` | holdout |
| AC-34 | AC-1's `index.html` opened in Chromium | print preview, A4 portrait | every section is printed in full: no clipped text, no section cut off by a fixed height or overflow | evaluator |

Must not change: existing rows and the trail and call-detail responses (AC-23, AC-29); the run CSV export on Run
history (AC-30); call detail stays redacted below `analyst` (AC-17 keeps the package to the same roles).

Amended 2026-12-13 (PR after #523): slice 2's run link moved from the dead `ArgusResults.tsx` to Argus Monitor (item 6,
AC-25, AC-27); AC-30 moved to Run history. No holdout rows were written against the old wording.

Slices: slice 1 = items 1–4, rows AC-1 to AC-23, AC-28, AC-29, AC-31 to AC-39. Slice 2 = items 5–7, rows AC-24 to
AC-27 and AC-30.
