# Schema from a document: draft an extraction schema from a whole standard

Status: Approved 2026-12-13 (self-approved after 3 spec-critic rounds, 57 findings fixed; owner instruction 2026-12-13 00:01 Berlin: "implement everything we discussed and merge when all checks are green")
Slug: `schema-from-document`
Risk: slice 1 `risk:normal` (new run type, no DDL; touches `arp/extraction`, so the golden-set CI job runs), slices 2
and 3 `risk:low`
Size: `M`, three slices, one PR each, in order 1 → 2 → 3. Slice 3 starts only after design-studio-redesign slice 2
(frameworks registry and builder) is merged. Each slice PR says `Spec: schema-from-document` and lists
its rows in a line `Rows: AC-…`.

## Summary

An analyst uploads a whole standard (for example the EU Taxonomy Climate Delegated Act, a transition plan framework
such as TPT, the TNFD recommendations or ESRS E1) and gets a **draft extraction schema**: one field per requirement or
disclosure a company report can answer, each field citing where in the standard it comes from (page, quote). The draft
opens in the Schema Workbench editor for review; nothing is registered or released without a person. The same entry
sits in Design Studio's framework builder (step 2, Schema), so a new theme framework can start from its standard.

Owner ask (2026-12-12 23:57 Berlin): "ich möchte die Option haben, z. B. eine EU Taxonomy vollständig ins Design Studio
zu geben (als Input in die Schema Workbench z. B.), um einen Draft für ein Schema zu erhalten. Ähnliches gilt für
Transition-Plan-Definitionen, TNFD oder Ähnliches."

## Basis

- `New schema` (`frontend/src/features/data_hub/definitions/NewSchemaDialog.tsx`) has the routes `From text`
  (`POST /api/extraction/schemas/draft` → `draft_schema` in `arp/extraction/schema_builder.py`, one model call),
  `From a preset`, `Copy a schema`; the schema id comes from `newSchemaId(name)` (`schemaEdit.ts`); a draft from text
  opens unregistered in the editor and saving registers v1.
- Parsing: `arp.ingestion.local_files.parse_file_to_text_with_pages` (PDF with page offsets; DOCX through Docling, the
  `parsing` extra; HTML). Blob storage: `arp.platform.storage.document_blob_store`. Runs: `RunStore` / `JobManager`.
  Model client: `get_llm_client` (raises `NotConfigured` without a key); test stand-ins: `ARP_STANDINS_DIR`
  (`arp/standins.py`, answers by output model name from `model/<Name>.json`, logs to `calls.jsonl`).
- `FieldDefinition` (`arp/schemas/datapoints.py`), stored as JSONB per field version; its `model_serializer` already
  leaves an empty `ratio_of` out. `merge_key` in `arp/schemas/authority_taxonomy.py`.
- Golden precedent: `arp golden-set authority-taxonomy --case …` with `tests/golden/authority_taxonomy/` and a step in
  `.github/workflows/golden-set.yml`.
- Design Studio part 1: framework builder step 2 `Schema`, `PUT /api/design-studio/frameworks/{id}/versions/{v}`.
- Licences (owner, 2026-12-03): ISO norm texts are not licensed and must not be used; EU law (Taxonomy delegated acts,
  ESRS) may be reused with attribution.

## Decisions taken (defaults; the owner follows the recommendations, 2026-12-13 00:01 Berlin)

1. **Start, in this order, synchronously** in `POST /api/extraction/schemas/draft-from-document` (analyst and up, else
   `403`): file over `max_upload_bytes` → `413`, detail `File is larger than the <n> MB upload limit.` (as `read_capped`);
   extension not `.pdf`, `.docx`, `.html`, `.htm` → `415`, detail `Upload a PDF, DOCX or HTML file.`; blank `name` →
   `422`, detail `Give the schema a name.`; `kind` not `criteria` or `disclosures` → `422`, detail `Kind must be criteria
   or disclosures.`; `focus` over 500 characters → `422`, detail `Focus is limited to 500 characters.`; the schema id
   (`newSchemaId(name)` logic, ported to the server) already registered or held by an open draft (status `running` or `done`, under 30 days old) → `409`, detail `A
   schema with id <id> exists. Choose another name.`; a PDF (page count read with pypdf, no full parse) over 800 pages →
   `422`, detail `This PDF has <n> pages; the limit is 800. Split it or use Focus.`; a PDF pypdf cannot open → `422`,
   detail `This PDF cannot be read.` Then the file is stored and the draft and a run of type `schema_draft` are created;
   `202`. Everything after this runs in the background (it does not use `schedule_llm_run`, which resolves the model
   first and answers `503`).
   On API startup every `running` draft becomes `failed`, message `Drafting was interrupted. Start it again.` (its
   background task died with the old process).
2. **Background, in this order:** resolve the model client (`NotConfigured` → the run ends `failed` with `str(exc)` as
   `message`); parse with `parse_file_to_text_with_pages` (a DOCX without the `parsing` extra → `failed`, message
   `Reading DOCX needs the parsing extra: pip install 'arp[parsing]'.`; a PDF without the extra is read with pypdf and no
   OCR; no text → `failed`, message `No text could be read from this file.`); cut windows; call the model per window;
   check quotes; merge; cap; `done`.
3. **Kind** picks the instruction sentence, which goes in the `prompt` argument of the model call (the `system`
   argument is one fixed text for both kinds): `criteria` → `Propose one field per technical screening
   criterion or threshold a company report can show it meets.`; `disclosures` → `Propose one field per disclosure
   requirement a company report can answer.` Labels in the UI: `Technical criteria`, `Disclosure requirements`.
4. **Focus** (optional) is added to every prompt as `Only cover: <focus>`.
5. **Windows**: size is counted in estimated tokens, `len(text) // 4` (no tokenizer, no extra). A window holds at most
   6,000 estimated tokens, counted as the sum of its pages' (or paragraphs') own sizes, separators not counted. The
   shared page or paragraph is left out of the next window when it would push that window over the limit. For a PDF
   windows are cut at page boundaries and consecutive windows share one page; a page over the limit is cut at paragraph
   breaks (`\n\n`), and a paragraph over the limit at the limit. DOCX and HTML are cut at paragraph breaks with one
   shared paragraph. Windows run in document order, at most 4 model calls at a time, output model `WindowFields`
   (`{"fields": [{name, description, data_type, unit, allowed_values, extraction_instructions, seed_keywords,
   quote}]}`).
6. **Quote check** (exact, not `arp.grounding`'s fuzzy match): a field is kept only if its `quote` is at most 300
   characters and occurs in its window's text after collapsing whitespace and case folding; else it is dropped and
   counted in `dropped_unverified`. Its `page` is the PDF page whose offset range holds the quote's start (null for DOCX
   and HTML).
7. **Merge**: fields whose `merge_key(name)` is equal become one; the first (document order) keeps its attributes, the
   others add their sources, at most 5 per field; counted in `merged`.
8. **Cap**: at most 300 fields, in document order of their first source; the rest counted in `cut`, `truncated` true.
9. **Sources on fields**: `FieldDefinition` gets `source_refs: list[{document_id, title, page, quote}]`, default empty,
   left out of the stored definition when empty (like `ratio_of`), so every existing field stores and compares unchanged.
   A non-empty `source_refs` is content like any other key: changing it on a released field needs a higher field
   version.
10. **Document**: stored in blob storage under its SHA-256; `document_id` = `srcdoc_<first 12 hex of the SHA-256>`
    (the same bytes uploaded twice share it); `title` = the file name without its extension; `pages` = the PDF page
    count, null for DOCX and HTML.
11. **Draft record**: `app_documents` namespace `schema_drafts`, key `draft_id` = `sdr_<12 hex>`, fields `name`,
    `schema_id`, `kind`, `focus`, `author`, `created_at`, `framework_id` (optional), `status`, `saved_schema_id`. Status
    moves `running` → `done` or `failed`, and `done` → `saved` when the editor saves it; never back. A draft is listed and
    readable for 30 days after `created_at`; after that `GET` answers `404` and the list leaves it out (lazy check on
    read; the record and the blob are not deleted by this spec).
12. **Who**: analyst and up start and save; every signed-in user can read a draft and its document; the list shows the
    caller's own drafts.
13. **Rules**: the existing `Suggest rules` works on the draft as on a draft from text.

## Slice 1: backend

- `POST /api/extraction/schemas/draft-from-document` (multipart `file`, `name`, `kind`, optional `focus`, optional
  `framework_id`) → `202` `{"draft_id", "run_id", "schema_id"}` (decision 1).
- `GET /api/extraction/schema-drafts` → `{"drafts": [{draft_id, name, schema_id, status, message, created_at,
  framework_id}]}`, the caller's drafts with status `running`, `done` or `failed`, newest first.
- `GET /api/extraction/schema-drafts/{draft_id}` → `{"draft_id", "run_id", "name", "schema_id", "status", "message",
  "progress": {"windows_done", "windows_total"} | null (null until the windows are cut; the dialog then
  shows `Reading <title>…`), "document": {"document_id", "title", "pages"}, "kind", "focus",
  "framework_id", "report": {"windows", "proposed", "dropped_unverified", "merged", "cut", "truncated", "fields"} |
  null, "schema": DataPointSchema | null}`; `report` and `schema` from `done` on. Unknown or expired → `404`.
- `GET /api/extraction/schema-drafts/{draft_id}/document` → the stored bytes, content type by extension
  (`application/pdf`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document`, `text/html`).
- `POST /api/extraction/schema-drafts/{draft_id}/saved` `{"schema_id"}` (analyst and up) → `200`, status `saved`; not
  `done` → `409`, detail `Only a finished draft can be saved.`; `schema_id` not registered → `422`, detail `Schema <id> is
  not registered.`
- Pure functions in `arp/extraction/schema_from_document.py`: `windows(text, page_offsets, kind_of_file)`,
  `verify(field, window, page_offsets)` → `{page, quote}` or `None` (the run adds `document_id` and `title`), `merge(fields)`, `cap(fields, limit)`; the prompt builder `prompt(kind, focus,
  window)`. Typed response models, OpenAPI export, `contract.ts` lines.
- The `schema_draft` run moves `running` → `completed` when the draft is `done` and → `failed` when the draft fails,
  the startup sweep included.
- State model `backend/tests/state_models/test_schema_draft.py`, rules SD1 (`done`, `failed` and `saved` never return
  to `running`), SD2 (`saved` is reached only from `done`), with new `BUGS` entries `SD1-1` and `SD2-1` in `scripts/state_model_mutants.py`.
- Golden: `arp golden-set schema-from-document --case <id>` and the folder `backend/tests/golden/schema_from_document/`
  with two cases, each an excerpt PDF, a `SOURCE.md` (attribution) and `expected.json` `{"kind", "fields": [{"name",
  "match_all": [str]}], "min_recall": 0.8, "excluded_pages": [int]}`. A reference field is matched when a draft field's
  `merge_key(name)` equals `merge_key(<reference name>)` or every string of its `match_all` list occurs (case folded)
  in the draft field's name plus description. Cases: `eu_taxonomy_4_1_4_3` (Climate Delegated Act Annex I, activities
  4.1 and 4.3, `criteria`) and `esrs_e1_1_to_4` (ESRS E1 disclosure requirements E1-1 to E1-4, `disclosures`;
  `excluded_pages` = its definitions pages). In `.github/workflows/golden-set.yml`: add `backend/tests/golden/schema_from_document/**` to
  `on.pull_request.paths`, `tests/golden/schema_from_document` to the `other=` list of the scope step (`arp/extraction`
  is already there), and a step `Run the schema-from-document golden cases` (`if: ${{ !cancelled() &&
  steps.key.outputs.present == 'true' }}`, like the authority-taxonomy step) running both `--case` commands.

## Slice 2: Schema Workbench route

`New schema` gets a fourth route `From a document`, second in the list: a file input (`accept=".pdf,.docx,.html,.htm"`),
`Kind` (a `<select>` labelled `Kind`, options `Technical criteria`, `Disclosure requirements`, default `Disclosure
requirements`), `Focus` (a text input labelled `Focus (optional)`, `maxlength` 500), the note
`Use standards you may share, such as EU law, TPT or TNFD. ISO texts are not licensed.`, and `Draft`. While the run
works the dialog shows `Reading <title>: <windows_done> of <windows_total> parts` and may be closed. Above the schema
list a `Drafts` section lists `GET /schema-drafts`: `<name>, drafting` / `<name>, ready to review` / `<name>, failed:
<message>`; a ready one opens `#/definitions/extraction?draft=<draft_id>`. The editor opens the draft unregistered with
the line `<fields> fields from <windows> parts; <merged> merged, <dropped_unverified> dropped without a matching quote`
(plus `; cut at 300 fields` when truncated); each field shows its sources as `p. <page>: "<quote>"` (no `p.` part when
the page is null) and one link `Open document`, which opens the stored file in a new tab through the authenticated
`FileLink` (`frontend/src/components/FileLink.tsx`, `open`). Saving registers v1 as today, then calls `POST .../saved`; with a
`return` parameter in the address, saving then navigates to `<return>` with `schema=<schema_id>&draft=<draft_id>` added
to its query.

## Slice 3: Design Studio entry

Framework builder step 2 (`Schema`, part 1 slice 2), for the draft's author: a secondary button `Draft from a
document` opens the same dialog with `Kind` `Disclosure requirements`, name `<framework name> schema`, and the
framework's id as `framework_id`. Under the button, while the caller's newest draft for this framework (from `GET
/schema-drafts`) is `done`, a link `Review in Schema Workbench` → `#/definitions/extraction?draft=<draft_id>&return=<the
builder address, encoded>`; while it is `running`, the text `Drafting…`. With `schema=<id>&draft=<draft_id>` in the
address the builder opens on step 2 (`aria-current="step"` on `2 Schema`), reads `document.title` from `GET
/schema-drafts/<draft_id>`, sends one `PUT` with `schema_id` `<id>` and, when `standards` is empty, `standards`
`[<document title>]`, then removes both parameters from the address.

## Non-goals

- Importing a standard's structure as a Theme Lab taxonomy (Theme Lab's `build_taxonomy_schema` path); barrier
  criteria from a document; drafting from a URL; more than one file per draft; deleting expired drafts or their files.
- Rules, scoring or framework fields other than `schema_id` and `standards` drawn from the document.
- Any automatic release; any use of ISO norm texts.
- Resuming an interrupted draft (it fails, decision 1, and is started again).

## Acceptance

Users and app as in the Design Studio specs (`t_analyst1`, `t_viewer1`). Holdout CI always sets `ARP_STANDINS_DIR`, so
every holdout row runs on the **Stand-in stack** = `e2e_stack.sh up` with `ARP_STANDINS_DIR` set to a folder whose
`model/WindowFields.json` is `{"error": "Model unavailable.", "error_when_prompt_contains": "Only cover: fail", "output": {"fields": [{"name": "Transition plan adopted", "description": "Whether the undertaking has adopted a
transition plan.", "data_type": "boolean", "unit": null, "allowed_values": null, "extraction_instructions": "Answer yes
if the report states an adopted plan.", "seed_keywords": ["transition plan"], "quote": "The undertaking shall disclose
its transition plan"}]}}` (so a draft with `focus` `fail` fails, any other finishes), whose
`model/_SchemaDraft.json` answers `From text` with one field named `AC-36 text field`, and a 3-page fixture PDF `fixture.pdf` whose page 2 contains `The undertaking shall disclose
its transition plan for climate change mitigation.` (one window). Rows that read `calls.jsonl` empty it first and run alone; rows that rewrite a stand-in file run alone and restore it afterwards (AC-35a). Unit rows with a stub replace the model client
by a function; the `NotConfigured` case is a unit row.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | Stand-in stack, `t_analyst1`, `fixture.pdf` | `POST /api/extraction/schemas/draft-from-document` with `name` `AC-1 <random>`, `kind` `disclosures` | `202`; `draft_id` matches `^sdr_[0-9a-f]{12}$`; `schema_id` `sch_ac_1_<random>` | holdout |
| AC-2 | 1 | as AC-1 | `GET /api/extraction/schema-drafts/<draft_id>` | `200`; `document.pages` 3; `document.title` `fixture`; `kind` `disclosures` | holdout |
| AC-2b | 1 | as AC-1 | read `document.document_id` | Equals `srcdoc_` + the first 12 hex characters of the file's SHA-256 | holdout |
| AC-3 | 1 | Stand-in stack, `t_analyst1` | Upload `fixture.pdf` as `AC-3 <random>`, `focus` `fail`; poll until `status` is not `running` (≤ 60 s) | `status` `failed`; `message` `Model unavailable.` | holdout |
| AC-3b | 1 | `get_llm_client` raising `NotConfigured("ARP_ANTHROPIC_API_KEY is not set")` | Run the draft | `failed`, message `ARP_ANTHROPIC_API_KEY is not set` | unit |
| AC-3c | 1 | A draft record in `running`, then the API restarts (startup hook called) | `GET` the draft | `failed`, message `Drafting was interrupted. Start it again.` | unit |
| AC-3d | 1 | as AC-3c | read its run | `status` `failed` | unit |
| AC-4 | 1 | as AC-1 | `GET .../schema-drafts/<id>/document` | `200`; `content-type` starts `application/pdf`; body equals the uploaded bytes | holdout |
| AC-4b | 1 | as AC-1 | `GET /api/runs` | Lists `run_id` with `run_type` `schema_draft` | holdout |
| AC-5 | 1 | Stand-in stack, `t_analyst1` | Upload `notes.txt` | `415`, detail `Upload a PDF, DOCX or HTML file.` | holdout |
| AC-5b | 1 | Stand-in stack, `t_analyst1` | Upload `fixture.pdf` with `name` `  `; then `kind` `rules`; then `focus` of 501 characters | `422` each, details `Give the schema a name.`, `Kind must be criteria or disclosures.`, `Focus is limited to 500 characters.` | holdout |
| AC-5c | 1 | Stand-in stack, `t_analyst1`, a schema `sch_ac_5c_<random>` registered by `POST /api/extraction/schemas` | Upload with `name` `AC-5c <random>` | `409`, detail `A schema with id sch_ac_5c_<random> exists. Choose another name.` | holdout |
| AC-6 | 1 | Stand-in stack, `t_analyst1`, an 801-page PDF | Upload it | `422`, detail `This PDF has 801 pages; the limit is 800. Split it or use Focus.` | holdout |
| AC-6a | 1 | Stand-in stack, `t_analyst1`, `bad.pdf` whose bytes are `not a pdf` | Upload it | `422`, detail `This PDF cannot be read.` | holdout |
| AC-6b | 1 | settings with `max_upload_bytes` 1,000 | Upload a 2,000-byte PDF | `413`, detail `File is larger than the 0 MB upload limit.` | unit |
| AC-7 | 1 | a PDF whose parse yields no text, model stub set | Run the draft | `failed`, message `No text could be read from this file.` | unit |
| AC-7b | 1 | `parsing` extra missing (import of Docling fails), a DOCX, model stub set | Run the draft | `failed`, message `Reading DOCX needs the parsing extra: pip install 'arp[parsing]'.` | unit |
| AC-8 | 1 | Stand-in stack, `t_viewer1` | Upload as AC-1 | `403` | holdout |
| AC-8b | 1 | Stand-in stack, AC-1's draft, `t_viewer1` | `GET .../schema-drafts/<id>` | `200` | holdout |
| AC-8d | 1 | as AC-8b | `GET .../schema-drafts/<id>/document` | `200`; body equals the uploaded bytes | holdout |
| AC-8e | 1 | Stand-in stack, `t_analyst1`, `fixture.html` | Upload it as `AC-8e <random>`; `GET` the draft and its document | `document.pages` null; the document's `content-type` starts `text/html` | holdout |
| AC-8c | 1 | Stand-in stack, AC-1's draft, `t_viewer1` | `GET /api/extraction/schema-drafts` | `200`; AC-1's `draft_id` is not listed | holdout |
| AC-9 | 1 | Stand-in stack | `GET .../schema-drafts/sdr_000000000000` | `404` | holdout |
| AC-10 | 1 | `windows` on a PDF of 10 pages of 8,000 characters each | call | 5 windows with pages 1–3, 3–5, 5–7, 7–9, 9–10 | unit |
| AC-11 | 1 | `windows` on one page of 36,000 characters in paragraphs of 4,000 | call | 2 windows: window 1 = paragraphs 1–6, window 2 = paragraphs 6–9; each window's text, not counting `\n\n` separators, ≤ 24,000 characters | unit |
| AC-11b | 1 | `windows` on one page with a single 30,000-character paragraph | call | 2 windows: the first the first 24,000 characters, the second exactly the last 6,000 | unit |
| AC-12 | 1 | `verify`, window pages 4–6, the quote `the undertaking shall disclose its transition plan` starting on page 5 where the text reads `The undertaking shall disclose its  transition plan.` | call | `{page: 5, quote: <that quote>}` | unit |
| AC-12b | 1 | `verify` on an HTML window (no page offsets) whose text holds the quote | call | `{page: null, quote: <the quote>}` | unit |
| AC-12c | 1 | a draft still parsing (stub parser blocked) | `GET` it | `progress` null | unit |
| AC-13 | 1 | `verify`, quote `shall publish its transition plan` not in the window | call | `None` | unit |
| AC-13b | 1 | `verify`, a 301-character quote that occurs in the window | call | `None` (counted as dropped) | unit |
| AC-14 | 1 | `merge` with fields named `Scope 1 emissions`, `scope-1 emissions`, `Scope 2 emissions` | call | Two fields; the first holds both sources | unit |
| AC-15 | 1 | `merge`, seven fields of the same name | call | One field with 5 sources | unit |
| AC-16 | 1 | `cap` with 320 fields | call | 300 fields in document order; `cut` 20; `truncated` true | unit |
| AC-17 | 1 | stub model returning, per window, two fields of which one quote is not in the window; a 3-window text | run the draft | `status` `done`; `report.windows` 3, `proposed` 6, `dropped_unverified` 3; every kept `source_refs[*].quote` occurs in the text | unit |
| AC-18a | 1 | stub model that blocks every call until released, a 6-window text | start the run, release nothing | Exactly 4 calls in flight | unit |
| AC-18 | 1 | stub model that blocks each call until released, a 3-window text | release calls one by one | After k releases `progress` is `{"windows_done": k, "windows_total": 3}` (k = 1, 2, 3) | unit |
| AC-19 | 1 | every field registered on `main` (built-in presets and rule book) | load and store through `FieldDefinition` with `source_refs` | `test_presets_transition_plan_rules.py` and `test_stage_evidence_schema.py` pass unchanged; no stored `definition` gains a `source_refs` key | unit |
| AC-20 | 1 | a released field with one `source_refs` entry | save it with a changed quote and the same field version | `FieldVersionError`, message `Field <field_id> (<name>) is released at v<n>; changing it needs version > <n>.` | unit |
| AC-21 | 1 | `prompt("criteria", "Activity 4.1 only", w)`, then `prompt("disclosures", None, w)` | call | The first contains `Propose one field per technical screening criterion or threshold a company report can show it meets.` and `Only cover: Activity 4.1 only`; the second `Propose one field per disclosure requirement a company report can answer.` and no `Only cover:` | unit |
| AC-22 | 1 | SD1: a `done`, `failed` or `saved` draft never returns to `running`; `ARP_TEST_POSTGRES_DSN` set | `cd backend && python scripts/state_model_mutants.py --only SD1` | Prints `SD1-1: caught`; exit 0 | unit |
| AC-22b | 1 | SD2: `saved` is reached only from `done`; `ARP_TEST_POSTGRES_DSN` set | `cd backend && python scripts/state_model_mutants.py --only SD2` | Prints `SD2-1: caught`; exit 0 | unit |
| AC-23 | 1 | Stand-in stack, `t_analyst1` | Upload `fixture.pdf` as `AC-23 <random>`, `disclosures`; poll to the end | `done`; `schema.fields` has one field `Transition plan adopted` with `source_refs[0].page` 2; `report.dropped_unverified` 0 | holdout |
| AC-24 | 1 | Stand-in stack, `calls.jsonl` emptied just before AC-23's upload | read `calls.jsonl` after AC-23 | Exactly 1 `WindowFields` entry; its `prompt` (not `system`) contains `Propose one field per disclosure requirement a company report can answer.` | holdout |
| AC-25 | 1 | AC-23's draft, `t_analyst1` | `POST .../saved` with a `schema_id` not registered; then register `sch_ac_23_<random>` and `POST .../saved` with it | `422`, detail `Schema sch_unknown_<random> is not registered.` (the first id used); then `200` with `status` `saved`; `GET /schema-drafts` no longer lists it | holdout |
| AC-26 | 1 | AC-3's draft (`failed`) | `POST .../saved` | `409`, detail `Only a finished draft can be saved.` | holdout |
| AC-27 | 1 | a draft whose `created_at` is 31 days before an injected clock | `GET` it and the list | `404`; not listed | unit |
| AC-27b | 1 | Stand-in stack, `t_analyst1`, AC-23's draft `done` | Upload `fixture.pdf` again with `name` `AC-23 <random>` | `409`, detail `A schema with id sch_ac_23_<random> exists. Choose another name.` | holdout |
| AC-28 | 1 | slice 1 PR | `python3 .github/scripts/arch_guard.py --strict` | Exit 0 | unit |
| AC-30 | 2 | Stand-in stack, `t_analyst1`, `#/definitions/extraction` | `New schema` | Routes `From text`, `From a document`, `From a preset`, `Copy a schema`, in this order | holdout |
| AC-31 | 2 | as AC-30 | Choose `From a document` | A file input with `accept` `.pdf,.docx,.html,.htm`; `Kind` options `Technical criteria`, `Disclosure requirements`; `Focus`; the licence note of slice 2 | holdout |
| AC-32 | 2 | Stand-in stack, `t_analyst1` | `From a document`, `fixture.pdf`, name `AC-32 <random>`, `Draft`; close the dialog; wait ≤ 60 s | The `Drafts` section shows `AC-32 <random>, ready to review` | holdout |
| AC-33 | 2 | as AC-32 | Open it | The editor shows `1 fields from 1 parts; 0 merged, 0 dropped without a matching quote` and under `Transition plan adopted` the text `p. 2: "The undertaking shall disclose its transition plan"` and a link `Open document` | holdout |
| AC-33b | 2 | as AC-33 | Click `Open document` | A new tab opens a blob URL with a 3-page PDF | holdout |
| AC-33d | 2 | a draft from `fixture.html` (AC-8e) opened in the editor | look at a source line | `"<quote>"` with no `p.` part | evaluator |
| AC-33c | 1–2 | as AC-33, `model/RuleSuggestions.json` answering `{"rules": [], "helper_fields": []}` | `POST /api/extraction/schemas/suggest-rules` with the `schema` of `GET /api/extraction/schema-drafts/<id>` as the body (`Suggest rules` is on the Argus schema screen, not in the Workbench) | `200`; the body has the arrays `rules` and `helper_fields`; the fields' `source_refs` do not make it `422` | evaluator |
| AC-34 | 2 | as AC-33 | Save, then reload `#/definitions/extraction` | `sch_ac_32_<random>` is listed as v1; the `Drafts` section has no `AC-32 <random>` | holdout |
| AC-35 | 2 | both themes, 1440 and 390 | Look at the dialog, the `Drafts` section and the editor sources | No horizontal page scroll at 390 px; no clipped labels in the dialog, the `Drafts` section or the source lines | evaluator |
| AC-35a | 2 | Stand-in stack, `t_analyst1`, `model/WindowFields.json` given `"delay_seconds": 10` (row runs alone, file restored after) | `From a document`, `fixture.pdf`, name `AC-35a <random>`, `Draft` | The dialog shows `Reading fixture: 0 of 1 parts`; after closing it the `Drafts` section shows `AC-35a <random>, drafting` | holdout |
| AC-35b | 2 | Stand-in stack, `t_analyst1` | As AC-32 with name `AC-35b <random>` and `Focus` `fail`; wait ≤ 60 s | The `Drafts` section shows `AC-35b <random>, failed: Model unavailable.` | holdout |
| AC-36 | 2 | Stand-in stack, `t_analyst1` | `From text` with `x`; `From a preset` with `transition_plan_indicators` as `AC-36p <random>`; `Copy a schema` of it as `AC-36c <random>` | The editor opens with the field `AC-36 text field`; `sch_ac_36p_<random>` v1 is registered; `sch_ac_36c_<random>` v1 is registered with the same field names (must not change) | holdout |
| AC-37 | 2 | slice 2 PR | design-studio-redesign AC-131's colour check | No output | unit |
| AC-38 | 3 | Stand-in stack, `t_analyst1`, a framework draft `AC-38 <random>` created with `theme.source` `blank` (empty `standards`) | Builder step 2, `Draft from a document` | The dialog opens with `Kind` `Disclosure requirements` and name `AC-38 <random> schema` | holdout |
| AC-39 | 3 | Stand-in stack, as AC-38, a draft started there, ready | `Review in Schema Workbench`, Save | The builder shows step 2 (`aria-current="step"` on `2 Schema`) and the address has no `schema=` or `draft=`; `GET` of the framework shows `schema_id` `sch_ac_38_<random>_schema` and `standards` `["fixture"]` | holdout |
| AC-39c | 3 | Stand-in stack, a framework with `standards` `["ESRS E1"]`, a ready draft started from its step 2 | `Review in Schema Workbench`, Save | `GET` of the framework shows `standards` `["ESRS E1"]` | holdout |
| AC-39b | 3 | Stand-in stack, `t_viewer1` | Builder step 2 of a framework | No `Draft from a document` button | holdout |
| AC-40 | 1 | case `eu_taxonomy_4_1_4_3`, real model | `arp golden-set schema-from-document --case eu_taxonomy_4_1_4_3` | Exit 0: recall ≥ 0.8 as defined in slice 1; every kept quote verifies | golden |
| AC-41 | 1 | case `esrs_e1_1_to_4`, real model | `arp golden-set schema-from-document --case esrs_e1_1_to_4` | Exit 0: recall ≥ 0.8; no kept field whose every source page is in `excluded_pages` | golden |

Must not change: the three existing `New schema` routes (AC-36); every registered field's stored definition (AC-19).
