# Argus annual report document kind

Status: Approved 2026-12-22. Steffen tapped "Jetzt als kleine Erweiterung" on the question how ESG and Green Bonds get annual reports (scope). The spec is self-approved under his standing rule that threads approve specs after resolving every spec-critic finding (2026-11-28, re-confirmed 2026-11-29).
Slug: `argus-annual-report`
Risk: `risk:high`, because it adds one data revision (Alembic `0041_argus_default_kinds`, after head `0040_vote_meeting_country`). AGENTS.md says agents never merge `risk:high`; Steffen's explicit 21 Dec 22:38 ask ("wenn CI grün, dann mergen"), passed on by the coordinator, covers this PR. Merge only on green CI and an independent review without blockers.
Size: `S`, one slice, one PR. The PR says `Spec: argus-annual-report`.
Basis: v2 `main` 9cb9d530; test thread on `main` 527f399, which found "DocType has no annual-report kind".

## Summary

A project can select the document kinds it wants (`projects.document_kinds`, a list of `DocType` values). Today the only annual
report kind is `10-K`, a US filing name that the crawler, EDGAR and the ESEF reader all use for any annual report. ESG and Green
Bonds need annual reports of non-US companies too, and the product asks for them by name. This adds the kind `annual_report`:
`Annual report` in the Argus lists (project Settings chips, the Documents step's Type dropdown and cell). Kinds are stored in a jsonb column, so no schema change. One data revision gives the ESG and
Green Bonds rows their default.

## Non-goals

No new crawler, source or register. No renaming of documents already stored as `10-K`. No change to the Schema Studio lists
(`transitionScorecard.ts` `DOC_TYPES`, `SchemaFieldsEditor.tsx`), which keep their own wording; they only gain the new value
where the generated `DocType` type forces it. No change to the Theme Lab filing cell, which keeps attaching `10-K` (only its
stale comment is corrected). No per-kind fetch settings.

## Decisions

1. **`annual_report` is a new `DocType` value; `10-K` stays.** `10-K` is the SEC filing and is relabelled `Annual report (SEC 10-K)`.
   Documents already stored as `10-K` keep that type. The ledger already counts `annual_report` as an annual filing
   (`ANNUAL_DOC_TYPES`), so nothing there changes.
2. **Defaults.** ESG and Green Bonds start with `["annual_report", "sustainability_report"]`; Proxy USA and Themes with `[]`
   (an empty list means every kind, as today). The revision sets the default only on a row that is still `[]` and was never
   edited (`updated_by IS NULL`), so a choice a person made stays. A database that is emptied and refilled by
   `_ensure_rows` gets the same defaults.
3. **Fetch reuses discovery; no new source, register or crawler.** At the top of `_discover_for_company`
   (`backend/arp/discovery/pipeline.py`), a non-empty `doc_types` that holds `annual_report` and not `10-K` gets `10-K` added.
   That widened list is the one used for EDGAR, ESEF, the report search and the candidate filter, because the crawler, EDGAR
   and ESEF label every annual report `10-K`. Found documents keep the type they were found as.
4. **Upload is the existing upload.** `POST /api/documents/upload` takes any `DocType`, so `annual_report` works once the enum has it.
5. **Routing treats the two as one kind, on both paths** of `backend/arp/planning/doc_routing.py::route_documents`:
   `source_doc_types`, and `document_routing.doc_types` (where the two count as one entry, so a hit on either returns every
   document of either type). A field naming `10-K` also reads an `annual_report` document, and the other way round.
   Otherwise a project that fetches only `annual_report` documents would feed no field.
6. **Coverage.** The Documents step's per-company kinds show `annual` for both (`backend/arp/argus/rows.py::DOC_TYPE_WORDS`);
   the Type dropdown and cell (`frontend/src/lib/argusFlow.ts` `DOC_TYPES`) and the Settings chips
   (`frontend/src/lib/argusProjects.ts` `DOC_KINDS`) list `Annual report` for `annual_report` and `Annual report (SEC 10-K)`
   for `10-K`.
7. **API contract.** The enum grows by one value, so the PR regenerates `openapi.json` and `schema.gen.ts`
   (`export_openapi.py`, `npm run gen:api`) and commits both.

## Spec-critic (22 Dec)

| # | Row or part | Flagged | Fix |
|---|---|---|---|
| 1 | Decision 3 | A request for only `annual_report` would drop EDGAR 10-K filings, so US ESG companies lose their annual report | The request is widened to `10-K` |
| 2 | Decision 5 | Fetching `annual_report` is useless if schema routing matches `10-K` only | Routing treats both as one kind (AC-6) |
| 3 | Decision 2 | Setting defaults on every `[]` row overrides a person who cleared the list on purpose | Only rows never edited |
| 4 | AC-2 | "Fresh database" is not the state the e2e app starts in | Given is the e2e app after `arp db upgrade` |
| 5 | Goals without rows | Label change of `10-K`; settings chips | AC-8, AC-9 |
| 6 | Must not change | Existing `10-K` selection, empty list = all kinds | AC-10 |
| 7 | Decision 3, AC-5 | Where the widening sits was open; AC-5 "types asked of EDGAR" is an internal call | Function named; AC-5 split into 5a (homepage PDF) and 5b (stubbed EDGAR filing) with observable results |
| 8 | Decision 5, AC-6 | Routing has two paths; the `document_routing.doc_types` loop returns only the first type that hits | Both paths; AC-6b |
| 9 | AC-1, 2, 8, 10 | Order dependence in one e2e app | AC-2 and AC-8 say "before any PATCH"; AC-10 states its starting value |
| 10 | AC-10, AC-7 | AC-10 joins three outcomes; AC-7's flow creation unnamed | AC-10a/b/c; AC-7 names `POST /api/argus/flows` and the documents call |
| 11 | Supersedes, contract, non-goals | Row id of the label assertion, OpenAPI regeneration and Non-goals missing | Added |

No stateful workflow is added, so no state-rule rows. No new user path, so no journey row.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | The e2e app, analyst role | `PATCH /api/argus/projects/themes` with `{"document_kinds": ["annual_report"]}`, then `GET /api/argus/projects/themes` | The PATCH returns 200 and the GET's `document_kinds` equals `["annual_report"]` | holdout |
| AC-2 | The e2e app after `arp db upgrade`, before any PATCH to a project | `GET /api/argus/projects` | `esg` and `green-bonds` have `document_kinds` equal to `["annual_report", "sustainability_report"]`; `proxy-usa` and `themes` have `[]` | holdout |
| AC-3 | A database at revision `0040_vote_meeting_country` where `esg` has `document_kinds = []` and `updated_by = 'someone'`, and `green-bonds` has `[]` and `updated_by IS NULL` | `arp db upgrade` | `esg` still has `[]`; `green-bonds` has `["annual_report", "sustainability_report"]`; a second `arp db upgrade` changes nothing | unit |
| AC-4 | The e2e app, analyst role, a company id `acme` | `POST /api/documents/upload` with form `company_id=acme`, `doc_type=annual_report` and a PDF named `r.pdf` | Status 200 and the file exists at `<documents_dir>/acme/annual_report/r.pdf` | holdout |
| AC-5a | `_discover_for_company` for a company whose homepage (transport stubbed) links `Annual report 2025.pdf`, `doc_types=[annual_report]`, no EDGAR source | It runs | `documents_found` holds one document whose title or file is `Annual report 2025.pdf` and whose `doc_type` is `10-K` | unit |
| AC-5b | The same call with `doc_types=[annual_report]` and a stubbed EDGAR source that returns one `10-K` filing | It runs | `documents_found` holds that filing | unit |
| AC-6a | A field with `source_doc_types=["10-K"]`, one with `["annual_report"]`, one with `["sustainability_report"]`; documents of type `annual_report` and `10-K` | `route_documents` runs for each field | The first two fields get both documents; the third gets neither | unit |
| AC-6b | A field with `document_routing.doc_types=["10-K"]` (no `fallback`) and the same two documents | `route_documents` runs | It returns both documents | unit |
| AC-7 | The e2e app; company `acme` with an uploaded `annual_report` PDF (AC-4); a flow created by `POST /api/argus/flows` and holding `acme` | `GET /api/argus/flows/<id>` | The `acme` row's `document_types` equals `["annual"]` | holdout |
| AC-8 | The Argus project Settings page of ESG, 1440 px, before any PATCH | The page loads | The group "Document kinds" has a pressed chip `Annual report` and a pressed chip `Sustainability report`; the chip `Annual report (SEC 10-K)` is not pressed | evaluator |
| AC-9 | The Documents step of an extraction with one company | The Type dropdown of the upload form opens | It lists `Annual report (SEC 10-K)` and `Annual report` as two separate options with values `10-K` and `annual_report` | evaluator |
| AC-10a | The e2e app, `themes` holds `["annual_report"]` | `PATCH .../themes` with `{"document_kinds": ["10-K", "nope"]}` | Status 422 and a GET shows `["annual_report"]` | holdout |
| AC-10b | The same state | `PATCH .../themes` with `{"document_kinds": ["10-K"]}` | Status 200 and the GET shows `["10-K"]` | holdout |
| AC-10c | The same state | `PATCH .../themes` with `{"document_kinds": []}` | Status 200 and the GET shows `[]` | holdout |

Must not change: `10-K` stays a valid kind and keeps its stored value (AC-10b); an empty `document_kinds` still means every kind
(AC-10c); documents already stored as `10-K` are not renamed (AC-3 touches project rows only).

Supersedes: AC-85 of `showcase-argus-fixes` (`docTypeLabel("10-K")` was `Annual report`, becomes `Annual report (SEC 10-K)`).
The builder updates that assertion in `frontend/tests/argusShowcaseFixes.test.ts` and lists it in the PR; the test-writer
retires or rewrites any holdout row that pins the old label.
