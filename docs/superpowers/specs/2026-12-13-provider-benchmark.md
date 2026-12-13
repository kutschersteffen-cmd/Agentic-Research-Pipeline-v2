# Provider benchmark: compare ARP's extraction with a data provider's values

Status: Approved 2026-12-13 (self-approved after 5 spec-critic rounds, 59 findings fixed; decision 12 added from the owner's implementation plan; no-document pairing rule added from the slice 1 review; owner instruction 2026-12-13 00:01
Berlin: "implement everything we discussed and merge when all checks are green"; placement from the owner's card
"Definitionen, eigener Tab")
Slug: `provider-benchmark`
Risk: slice 1 `risk:normal` (new API and package, no DDL, provider observations through the existing loader), slices 2
and 3 `risk:low`
Size: `M`, three slices, one PR each, in order 1 → 2 → 3. Slice 3 starts only after schema-from-document slices 2 and 3
(`From a document` in `New schema`) and slice 3 (which makes that dialog openable from another screen with a preset
name and `Kind`) are merged. Each slice PR says `Spec: provider-benchmark` and lists its rows in a
line `Rows: AC-…`.

## Summary

A general benchmarking function. An analyst names a benchmark, uploads a provider's data points (MSCI, ISS, TPI or any
other provider), picks or drafts the extraction schema that matches the provider's methodology, runs Argus over the
same companies, and compares ARP's values with the provider's, field by field, company by company. Every difference
shows ARP's source passage next to the provider's value, so the analyst decides against the document and records why
the two differ. Provider values are stored under the provider's own fields and never replace an ARP value.

One screen, `Benchmarks`, a tab of Definitions next to `Extraction` (the Schema Workbench), with four steps: Source,
Schema, Run, Compare. Everything else is existing
infrastructure: the provider loader (`arp/db/providers.py`), the Schema Workbench (with schema-from-document for the
methodology), Argus flows and profiles, and `field_observations`.

Owner asks (2026-12-13 06:15 and 06:25 Berlin): "wir können die daten genau so nutzen, wie wir es möchten. Ein vergleich
oder benchmark ist immer möglich" and "wir sollten das als grundsätzliche benchmarking functionality in die app
aufnehmen. und einen kleinen extra workflow auf einen screen festlegen, der die existierende infrastruktur nutzt. Input
wäre das methodendokument und die datenpunkte von msci, iss, oder auch tpi, das methodendokument würde dann zb über die
schema workbench in ein extraktionsschema übersetzt, mit relevanten regeln etc".

First use: the data pilot (MSCI, 50 US issuers of the URTH N-PX universe, 15 fields, FY2024 and FY2025). It needs no
code beyond this spec; its own spec covers the data, the field list and the SEC XBRL reference.

## Basis

- Provider loader `arp/db/providers.py`: `ensure_source(slug, name, kind, licence, id_scheme)`, `record_load(payload,
  request, as_of)` (an identical payload for the same `as_of` is `unchanged`), `ingest_rows(load_id, rows)` with
  `ProviderRow(issuer_ids, metric_code, metric_name, unit, data_type, period_end, value)`. Each metric becomes field
  `prov:<slug>:<normalised code>` (`provider_field_id`); rows match companies on known identifiers and never create a
  company (`IngestReport.unmatched_issuers`). Observations are `source_kind = provider` with `load_id`.
- ARP values: `field_observations` rows of an Argus run (`run_id`, `field_id` = the schema field, `period_end`,
  `value_state`, `value`, `canonical_value`, `unit`), citations in `value_citations` (`doc_id`, `page`, `quote`), review
  items linked by `review_item_observations`; review item keys `field_item_key(issuer_key, field_id, period)`.
- Argus flows (`arp/argus/flows.py`, `app_documents` namespace `argus_flows`): `companies`, `reporting_year`,
  `schema_choice`, `settings.profile`, `run_id`, `started_from`; the Research Desk hand-over (`POST
  /api/argus/flows/from-desk`) is the precedent for a flow created by another screen. Flow address `#/argus/<flow_id>/<step>`.
- Schemas: `GET /api/extraction/schemas`, `GET /api/extraction/schemas/{schema_id}` (newest version); field rules
  (`FieldDefinition.rules`) are edited in the Schema Workbench (`#/definitions/extraction/<schema_id>`).
- schema-from-document (spec `2026-12-13-schema-from-document.md`): slice 2 adds `From a document` to `New schema`
  and the `return` parameter (saving navigates to `<return>` with `schema=<schema_id>&draft=<draft_id>` added); slice 3
  uses it from Design Studio. This spec's slice 3 uses it the same way.
- JSON documents: `arp/db/json_document_repo.py`. Definitions page: `frontend/src/features/data_hub/definitions/Definitions.tsx`
  (heading `Definitions`, `StepTabs` with one tab `Extraction`, route `#/definitions/extraction[/<schema_id>]` in
  `App.tsx`); the sidebar reaches it as `Definitions` (Argus, Data group) and `Schema Workbench` (Design Studio).
- Architecture: a new top-level package is mapped in `LEGACY_DOMAINS` (`.github/scripts/arch_guard.py`); code that needs
  both a benchmark and an Argus flow lives in the API router.

## Decisions taken (defaults; the owner follows the recommendations)

1. **Place** (owner's card, 2026-12-13: "Definitionen, eigener Tab"). `Benchmarks` is the second tab of the
   Definitions page, after `Extraction`: `#/definitions/benchmarks` (list) and
   `#/definitions/benchmarks/<benchmark_id>/<step>` (step 1 to 4). The Schema step sits beside the Schema Workbench.
   No new sidebar link: the existing `Definitions` and `Schema Workbench` links lead to the page. Tabs other specs add
   to Definitions keep their own place after these two.
2. **Store.** A benchmark is one JSON document in `app_documents`, namespace `benchmarks`, key `benchmark_id`
   (`bm_` + 12 lowercase hex). No new table, no migration. Provider values live in `field_observations` through the
   loader; ARP values are the Argus run's observations. A comparison is computed on read, never stored; only the
   analyst's classes are stored in the document.
3. **Provider sources.** Provider `msci`, `iss`, `tpi` use source slugs `msci`, `iss`, `tpi`; provider `other` uses
   `bench_<normalised provider name>` (`normalise_metric_code`). `kind = file`, `licence = internal_only` (provider
   values are never published as ARP facts), `id_scheme = null`, so a row matches only a company the register already
   knows by ISIN, CIK or LEI and no identifier is added to the register. ISS vote recommendations stay out of this
   screen (the stewardiq-stewardos Shadow tab reads `prov:iss:*` itself, later).
4. **File format.** CSV (UTF-8, with or without BOM) or XLSX (first sheet only; other sheets are ignored). The first row holds column names, matched
   case-insensitively after trimming. Identifier columns `isin`, `cik`, `lei` (at least one), optional `name`. Period:
   a `period_end` column (ISO date) or a `fiscal_year` column (year `Y` reads as `Y-12-31`), else the form's `Period
   end` applies to every row. Long format when both `metric_code` and `value` columns exist (optional `metric_name`,
   `unit`); otherwise wide format: every other column is one metric, its header is code and name, unit empty. Blank,
   `NA`, `N/A`, `n/a`, `-` read as no value. CSV delimiter: `;` when the header line has more `;` than `,`, then a
   decimal comma (`.` and spaces are thousands separators); else `,` with a decimal point (`,` and spaces are thousands
   separators). XLSX numeric cells are numbers as they are. A metric is `number` when every non-blank value parses as a
   number, else `string`. Two codes of one file that normalise to the same field id are refused (`422`, below); a
   code whose field id is already held by another code of the same source (the loader's `collisions`) is listed in
   `upload.collisions` and left out of `metrics` and the mapping. Rows are counted as file lines, the header being row 1, so the first data row is row 2. A
   template is offered at `GET /api/benchmarks/template.csv`. Both CSV endpoints write `\n` line ends.
5. **Mapping.** Picking a schema fills one mapping row per provider metric with a suggested schema field and
   `confirmed = false`. Suggestion: tokens = lowercase runs of letters and digits, minus `the of a an and in to for
   total value`; score = Jaccard of the tokens of `<code> <name>` and of the schema field's name; the best field with
   score ≥ 0.3 wins, ties go to the field that comes first in the schema (one field may be suggested for several codes); none → `field_id = null`. The analyst changes
   and confirms rows; only confirmed rows with a field take part in a comparison. Defaults per row: `tolerance_pct` 1.0
   for a `number` metric and 0 for a `string` one, `scale` 1 (multiplies the provider's value before comparing, e.g.
   0.01 for a percent stored as 0–100 against a 0–1 ARP share). Picking a different schema replaces every row with fresh
   suggestions; picking the same schema changes nothing.
6. **Run.** `Open in Argus` creates one Argus flow per reporting year: the benchmark's matched companies, the reporting
   year, `schema_choice` = the schema's newest version with `pinned = false`, `started_from = "Benchmark"`, `benchmark =
   {benchmark_id, name}`, step 2. Each company is `CompanyRef(company_id = its UNIVERSE alias if it has one, else the
   company UUID as text; entity_id = the company UUID; name = the register's name; isin, cik, lei from the provider
   row)`, in the file's order; no identity run is started (as the Research Desk hand-over). The
   analyst finds documents and picks a settings profile there as in every Argus run. A new schema version or another
   profile is simply another `Open in Argus`; every run stays listed and comparable. The benchmark document stores its
   flow ids in creation order; a flow deleted or discarded in Argus is skipped wherever runs are read (list count,
   `runs`, comparison).
7. **Pairing.** For a provider value (company, metric, period end P) and a run, the ARP value is the newest
   observation of that run for the company and the mapped field with `basis = ''` whose `period_end` satisfies
   |`period_end` − P| ≤ 92 days: the smallest distance first, then the later `period_end`, then the newest
   `created_at`. When none, the newest observation of that run with `period_end` null counts if the run's reporting
   year equals P's year. (Trial runs are not special: a benchmark's flows start ordinary runs.) A paired observation
   with `value_state` `not_found` counts as no observation (outcome `no_result`, decision 8) when ARP did not read a
   document for it, read from the company's `run_results` row of that run (an `ExtractionRecord`): its `documents`
   list is empty (no document found, or every document held; `held_documents` then says which), or that field's
   `not_found_reason` is `held`, or the run has no `run_results` row for the company. No extraction change is needed: `run_results` already holds both. ARP has a value when that observation's
   `value_state` is `found` or `zero`; the provider has one when the cell was not blank.
8. **Outcomes.** `equal` (both have a value and they agree), `different` (both, they disagree), `arp_only`,
   `provider_only` (provider has a value, ARP's paired observation is `not_found` or `not_applicable`), `no_result`
   (provider has a value, ARP has no paired observation), `both_empty` (neither has a value, with or without an ARP
   observation). Agreement for numbers: ARP = `canonical_value` (a null `canonical_value` means the unit could not be converted, as
   in `arp/checks/rules.py`, and counts as no number, so `different`); provider =
   value × `scale`. Numbers apply when the mapped schema field's `data_type` is `number`, `currency_amount` or
   `percentage`; equal when |ARP − provider| ≤ `tolerance_pct` / 100 × |provider|, and when the provider is 0, when
   |ARP| ≤ 1e-9. A non-numeric ARP value, or a non-numeric provider value, against a number field is `different`. Booleans, only when the mapped
   schema field's `data_type` is `boolean`: `yes`, `true`, `1`, `y` read as true and `no`, `false`, `0`, `n` as false
   (case folded), both sides, read from the provider cell and from the ARP observation's `value` (JSON `true`/`false`
   read as such); a value on either side that is no boolean word is `different`. Strings (every other field type, ARP's `value` as text): equal after case folding, trimming and collapsing
   whitespace. The provider value of a (company, provider field, period end) is the newest observation (`created_at`,
   then `id`) of the benchmark's current `load_id` with `basis = ''`. Agreement rate per field = equal / (equal + different), `null` when both are 0.
9. **Classes.** A `different`, `arp_only`, `provider_only` or `no_result` row can carry one class: `arp_wrong` (`ARP wrong`),
   `provider_wrong` (`Provider wrong`), `definition` (`Definition`), `period_scope` (`Period or scope`). Stored per
   (run, company, provider code, period end); clearing sets none. `arp_wrong` may carry a `stage` (decision 12b),
   shown as `Document`, `Parsing`, `Ranking`, `Extraction`, `Verification`. Classes never change an observation, a review item or
   a company fact.
10. **Provider never overwrites ARP.** Uploading writes only `prov:` observations, their `prov:` company facts (the
    loader's normal behaviour, unchanged), `source_loads` and `data_sources` rows. It creates no company, identifier or
    review item and changes no company fact of a non-`prov:` field. When `record_load` answers `unchanged` (also when
    another benchmark uploaded the same bytes for the same source and `as_of`), `ingest_rows` is not called
    (observations are insert-only) and `upload` is built from the file as on a first upload (`matched` and `unmatched`
    by looking up the register), with `unchanged` true.
11. **Roles.** Viewers read every `GET`; writes need analyst and up (`403` otherwise). Any analyst may edit any
    benchmark (a team tool, as Argus flows are). Viewers see no write controls (`New benchmark`, `Upload`, `Save
    mapping`, `Confirm all suggestions`, `Open in Argus`, the `Class` selects, the draft button); step 1's form controls, the `Schema` select and the mapping table's selects,
    inputs and checkboxes are disabled for them; they see the data.
12. **Owner's plan input (ARP-Umsetzungsplan, 2026-12-13).** Taken in: (a) a missing ARP result is never "not
    disclosed": a provider value with no ARP observation is outcome `no_result` (document missing, read error, failed
    or timed-out company), kept apart from `provider_only` (ARP looked and reported `not_found` or `not_applicable`);
    (b) an `ARP wrong` class carries a stage: `document` (wrong or missing document), `parsing`, `ranking`
    (passage not found), `extraction`, `verification`; (c) per field the report shows coverage = ARP values / provider
    values (issuer count), agreement with a 95 % Wilson interval (one value per issuer, so the interval is grouped by
    issuer), and `pass` = agreement ≥ the benchmark's `pass_agreement` (default
    0.99, set with `PATCH` before the run) and coverage ≥ `pass_coverage` (default 0.98). Left for the data-pilot spec:
    the full field contract (scope, method, rights, freshness, …), the start-field list, the reference set with
    unanswerable questions and restatements, the clean-room provenance check, and coverage by portfolio weight (a
    provider file carries no weights).
13. **No prototype.** The screen copies the Argus step layout (numbered steps, one form per step), so the factory's
    prototype stage is skipped.

## Slice 1: backend

Package `backend/arp/provider_benchmark/` (`LEGACY_DOMAINS` entry `"provider_benchmark": "data_hub"`): `files.py`
(read and parse a provider file, decision 4), `mapping.py` (suggestions, decision 5), `compare.py` (pairing, outcomes,
metrics, CSV, decisions 7–8), `store.py` (`BenchmarkStore` over `JsonDocumentRepo("benchmarks")`). Router
`backend/arp/api/routers/benchmarks.py`, prefix `/api/benchmarks`; it is the only code that touches both a benchmark and
an Argus flow. `ArgusFlow` gets `started_from` value `"Benchmark"` and `benchmark: BenchmarkOrigin | None`
(`benchmark_id`, `name`).

- `POST /api/benchmarks` `{"name"}` → `201` the benchmark. Blank name → `422`, detail `Give the benchmark a name.`
- `GET /api/benchmarks` → `{"benchmarks": [{benchmark_id, name, provider, companies, runs, updated_at}]}`, newest
  `updated_at` first; `companies` = matched issuers of the current upload (0 before one), `runs` = number of flows.
- `GET /api/benchmarks/{id}` → `{benchmark_id, name, created_by, created_at, updated_at, provider, provider_name,
  source_slug, load_id, upload, schema_id, draft_id, mapping, runs, period_ends}`. `upload` = `{file_name, rows, metrics:
  [{code, name, data_type}], issuers, matched, unmatched: [{isin, cik, lei, name}], blank_values, collisions: [code],
  unchanged}` or null;
  `mapping` = `[{provider_code, provider_name, data_type, field_id, field_name, tolerance_pct, scale, confirmed}]`;
  `runs` = `[{flow_id, run_id, reporting_year, schema_id, schema_version, profile, status, step, created_at}]` (`step` = the flow's `step`), oldest flow first, read from each
  flow and its run (`run_id`, `status` and `created_at`, the run's start, stay null until Argus starts it; order and the
  comparison's default use the flow's own creation time); `period_ends` = the distinct provider period ends,
  ascending. Unknown id → `404`, detail `Benchmark not found`.
- `PATCH /api/benchmarks/{id}` `{"name"?, "schema_id"?, "draft_id"?, "pass_agreement"?, "pass_coverage"?}` → `200`
  (both thresholds default 0.99 and 0.98, are returned by `GET`, and outside 0–1 give `422`, detail `Thresholds are
  between 0 and 1.`). A `schema_id` that is not registered →
  `422`, detail `Schema <id> is not registered.`; setting a schema before an upload → `409`, detail `Upload the
  provider's data first.`
- `DELETE /api/benchmarks/{id}` → `204`; removes the document only (observations and loads stay).
- `POST /api/benchmarks/{id}/source` multipart `provider` (`msci`|`iss`|`tpi`|`other`), `provider_name` (needed for
  `other`), `file`, optional `period_end` → `200` the benchmark with `upload` filled. Checks in this order: file over
  `max_upload_bytes` → `413`, detail `File is larger than the <n> MB upload limit.`; extension not `.csv` or `.xlsx` →
  `415`, detail `Upload a CSV or XLSX file.`; `provider` not one of the four → `422`, detail `Pick MSCI, ISS, TPI or
  Other.`; `other` with a blank name → `422`, detail `Give the provider's name.`; no `isin`, `cik` or `lei` column →
  `422`, detail `The file needs an ISIN, CIK or LEI column.`; no period column and no `period_end` → `422`, detail
  `Give the period end or add a period_end column.`; an unreadable date in a row → `422`, detail `Row <n>: <value> is
  not a date (use YYYY-MM-DD).`; no data rows → `422`, detail `The file has no data rows.`; more than 500 metrics →
  `422`, detail `The file has <n> data points; the limit is 500.`; two codes normalising to one field id → `422`,
  detail `<code1> and <code2> become the same field; rename one.` Then `ensure_source`, `record_load` (`as_of` = the
  newest period end, `request` = `{benchmark_id, file_name}`), `ingest_rows`. A later upload replaces `upload` and
  `load_id`; mapping rows whose code is still in the file stay, the others go, new codes get suggestions.
- `PUT /api/benchmarks/{id}/mapping` `{"rows": [{provider_code, field_id, tolerance_pct, scale, confirmed}]}` → `200`.
  No schema yet → `409`, detail `Pick a schema first.`; a code not in the upload → `422`, detail `<code> is not in the provider's file.`; a `field_id` not in the schema's
  newest version → `422`, detail `<field_id> is not a field of <schema_id>.`; `tolerance_pct` outside 0–100 → `422`,
  detail `Tolerance must be between 0 and 100 %.`; `scale` ≤ 0 → `422`, detail `Scale must be above 0.` Codes left out
  keep their row.
- `POST /api/benchmarks/{id}/runs` `{"reporting_year"}` → `201` `{"flow_id"}` (decision 6). Checks in this order (the year is
  checked by the handler, so the detail is the plain string, not a validation list): no upload → `409` `Upload
  the provider's data first.`; no schema → `409` `Pick a schema first.`; no matched company → `409` `No company of the
  file is in the company register.`; year outside 2000–2100 → `422` `Pick a reporting year.`
- `GET /api/benchmarks/{id}/comparison?run_id=&period_end=` → `{run, period_end, fields, rows}`. Defaults: the run with a `run_id` whose
  flow has the newest `created_at`; the period end in `period_ends` whose year equals the run's reporting year, else the newest.
  No run with a `run_id` → `409`, detail `Run the benchmark first.`; a `run_id` not among the benchmark's runs → `404`,
  detail `Run not found`. `fields` = one per confirmed mapped row: `{provider_code, field_id, field_name, counts:
  {equal, different, arp_only, provider_only, no_result, both_empty}, agreement, agreement_low, agreement_high,
  coverage, pass, classes: {arp_wrong, provider_wrong, definition, period_scope}}`. `agreement_low`/`_high` = the 95 %
  Wilson interval (z = 1.96) of equal out of equal + different, null with agreement; `coverage` = (equal + different) /
  (equal + different + provider_only + no_result), null when that is 0; `pass` = agreement ≥ `pass_agreement` and
  coverage ≥ `pass_coverage`, null when either is null. All rounded to 4 decimals. `rows` = one per (company, confirmed mapped row) for which the load holds a provider observation of
  that row's code for the period (a blank cell counts): `{company_id, company_name, provider_code, field_id, outcome, provider_value, provider_unit, arp, class, stage}`,
  `arp` = `{value, unit, value_state, period_end, page, quote, doc_id, item_key}` or null when the run has no
  observation or decision 7 discards it; `arp_reason` = `no_documents` (the result's `documents` is empty and
  `held_documents` too), `documents_held` (`documents` empty, `held_documents` not), `field_held` (`not_found_reason`
  `held`), `no_result_row` (no `run_results` row for the company: failed or not run) or null; `page`/`quote`/`doc_id` from the observation's first `primary` citation, `item_key` from its review
  item. `company_id` is the register's company UUID as text here, in the CSV and in `PUT .../classes`. `run` = that
  run's entry from `runs`. `provider_value` is the stored value before `scale`. Rows sorted by company name, then
  mapping order.
- `GET /api/benchmarks/{id}/comparison.csv` (same parameters) → `text/csv`, file name `benchmark-<id>-<period_end>.csv`,
  header `company_id,company,provider_code,field_id,period_end,outcome,provider_value,provider_unit,arp_value,arp_unit,arp_period_end,arp_page,arp_quote,class,stage`,
  then one line per row in the same order. Written with Python's `csv` module (minimal quoting, `\n` line ends);
  a whole-valued number is written without `.0` (`1100`), other numbers as Python's `repr` of the float (`1000.5`);
  null as an empty field.
- `PUT /api/benchmarks/{id}/classes` `{run_id, company_id, provider_code, period_end, class, stage?}` (`class` one of
  decision 9 or null; `stage` one of `document`, `parsing`, `ranking`, `extraction`, `verification` or null) → `200`.
  A `stage` with a class other than `arp_wrong` → `422`, detail `A stage goes only with ARP wrong.` A `run_id` not among the runs → `404` `Run not found`; no such row → `404` `Row not found`; the
  row's outcome `equal` or `both_empty` → `422`, detail `Only a difference can be classified.`
- `GET /api/benchmarks/template.csv` → header `isin,cik,lei,name,period_end,metric_code,metric_name,unit,value` and no
  rows.
- Typed response models, OpenAPI export, `contract.ts` lines.

## Slice 2: Benchmarks screen

- Definitions' `StepTabs` gets the tab `Benchmarks` after `Extraction`; selecting a tab sets the address
  (`#/definitions/extraction`, `#/definitions/benchmarks`), and the address selects the tab. `App.tsx` routes
  `#/definitions/benchmarks[/…]` to the benchmarks tab. The palette gets `Benchmarks` (hint `Definitions`) →
  `#/definitions/benchmarks`.
- `#/definitions/benchmarks`: sub-heading `Benchmarks`, button `New benchmark` (a name field and `Create`, then opens step 1), table
  `Name`, `Provider` (`MSCI`, `ISS`, `TPI`, or the provider name for Other; empty before an upload), `Companies`,
  `Runs`, `Updated`; empty: `No benchmarks yet. A benchmark compares a data provider's
  values with what ARP extracts.`
- `#/definitions/benchmarks/<id>/<n>`: a link `All benchmarks`, the benchmark's name as heading, the step bar `1 Source`, `2 Schema`, `3 Run`, `4 Compare`
  (links, `aria-current="step"` on the open one). An unknown step number replaces the address with step 1.
- Step 1 `Source`: `Provider` select (`MSCI`, `ISS`, `TPI`, `Other`), `Provider name` text input when `Other`, file
  input (`accept=".csv,.xlsx"`), `Period end (if the file has none)` date input, `Upload`, a link `Download the
  template`, and the note `Provider values are stored under their own fields and never replace ARP values.` After an
  upload: `<rows> rows, <metrics> data points, <matched> of <issuers> companies matched.` (plus ` Same file as before.`
  when `unchanged`), and when any are unmatched a list `Not in the company register (<n>)` with each issuer's ISIN,
  CIK, LEI and name.
- Step 2 `Schema`: `Schema` select listing registered extraction schemas by name; then the mapping table `Provider
  field`, `Schema field` (select, `None` first), `Tolerance %`, `Scale`, `Confirmed` (checkbox); buttons `Confirm all
  suggestions` (ticks every row with a field) and `Save mapping`; a link `Edit fields and rules in Schema Workbench` →
  `#/definitions/extraction/<schema_id>`. Before an upload the step shows `Upload the provider's data first.` and a link
  to step 1.
- Step 3 `Run`: `Reporting year` select (the years of `period_ends`, newest first), `Open in Argus` → `POST .../runs`,
  then the browser goes to `#/argus/<flow_id>/2`; the text `Find the documents and pick a settings profile in Argus.
  The run appears here once it starts.`; a runs table `Reporting year`, `Schema` (`<schema name> v<version>`), `Profile` (`default` when
  none), `Status` and `Started` (each `–` when null), each row linking to `flowHref(flow_id, step)` (`#/argus/<flow_id>/<step>`) like Argus Start does.
- Argus step 2, for a flow with `benchmark`: the line `From benchmark <name>.` with the link `Back to the benchmark` →
  `#/definitions/benchmarks/<benchmark_id>/3`.
- Step 4 `Compare`: selects `Run` (`<reporting year> · <schema name> v<version> · <profile or "default">`) and `Period
  end`; a field table `Field`, `Equal`, `Different`, `ARP only`, `Provider only`, `No result`, `Both empty`, `Agreement`
  (`<n> %`, `–` when null), `95 % interval` (`<low>–<high> %`), `Coverage` (`<n> %`), `Pass` (`Yes`, `No`, `–`), with
  the line `Pass: agreement ≥ <pass_agreement %> and coverage ≥ <pass_coverage %>.`; outcome filter buttons
  `Differences` (default: different, ARP only, provider only, no result), `Equal`, `Both
  empty`, `All`; the rows table `Company`, `Field`, `Provider`, `ARP`, `Source`, `Class`. `ARP` shows the value with
  unit, or `not found`, `not applicable`, or for arp null `no result` followed by ` (no document)`, ` (documents held)`,
  ` (value held)` or ` (company not extracted)` by `arp_reason` (never shown as not found). `Source` shows `p. <page>: "<quote>"` and a link
  `Open in Argus` → `#/argus/review/<encodeURIComponent(run_id)>/<encodeURIComponent(item_key)>` (as `DecisionPanel`) when `item_key` is set. `Class` is a select (`–`, `ARP
  wrong`, `Provider wrong`, `Definition`, `Period or scope`) on difference rows, saved on change; with `ARP wrong` a second select `Stage` (`–`, `Document`, `Parsing`,
  `Ranking`, `Extraction`, `Verification`) appears beside it. `Export CSV` downloads
  `comparison.csv` for the selected run and period. Before any run: `Run the benchmark first.` and a link to step 3.

## Slice 3: Draft the schema from the methodology document

Step 2 gets, under the `Schema` select, a secondary button `Draft from the methodology document`. It opens the
schema-from-document dialog (`From a document` route) with name `<benchmark name> schema` and `Kind` `Disclosure
requirements`; on `Draft` the returned `draft_id` is saved with `PATCH {draft_id}`. While that draft is `running` the
step shows `Drafting…`; when `done`, a link `Review in Schema Workbench` →
`#/definitions/extraction?draft=<draft_id>&return=<#/definitions/benchmarks/<id>/2, encoded>`; when `failed`, `Drafting failed:
<message>`. With `schema=<id>&draft=<draft_id>` in the address, step 2 sends one `PATCH {schema_id}`, then removes both
parameters from the address; the mapping table then shows the suggestions.

## Non-goals

- Fetching provider data from an API; more than one provider file per benchmark at a time; provider breakdowns
  (`basis`).
- Adding unmatched companies to the register from this screen (add them in Argus or the company list, then upload again).
- An SEC XBRL reference column, an analyst sample, the data pilot's field list (the data pilot's own spec).
- ISS vote recommendations and the Shadow tab (stewardiq-stewardos).
- Writing a class back into a review decision; any automatic correction of ARP or provider values; scoring or rating
  from provider values.
- A stored history of comparison results (it is computed on read).

## Acceptance

Fixtures used below. Companies in the register: C1 (name `Alpha Corp`, ISIN `US0000000001`), C2 (`Beta Inc`, CIK
`0000000002`), C3 (`Gamma AG`, ISIN `US0000000003`), C4 (`Delta plc`, ISIN `US0000000004`), C5 (`Epsilon SA`, ISIN
`US0000000005`). Schema S (registered, newest version 1), fields in this order: `scope1_emissions` "Scope 1 emissions"
(number), `net_zero_target` "Net zero target" (boolean), `climate_policy` "Climate policy" (string). Schema T, fields:
`ghg_scope_1` "GHG scope 1 total" (number), `board_size` "Board size" (number). File F1 = long CSV, `\n` line ends:

```
isin,cik,name,period_end,metric_code,metric_name,unit,value
US0000000001,,Alpha Corp,2024-12-31,SCOPE1,Scope 1 emissions,t,1200
US0000000001,,Alpha Corp,2024-12-31,NET_ZERO,Net zero target,,Yes
,0000000002,Beta Inc,2024-12-31,SCOPE1,Scope 1 emissions,t,"1,000.5"
US9999999999,,Unknown Co,2024-12-31,SCOPE1,Scope 1 emissions,t,5
```

Comparison fixture K: benchmark B with F1-style provider values for `SCOPE1` on 2024-12-31 (C1 1200, C2 1000.5, C3
blank, C4 50, C5 blank), mapping `SCOPE1` → `scope1_emissions` confirmed, tolerance 1, scale 1; one flow (reporting
year 2024) whose run R holds `scope1_emissions` observations dated 2024-12-31: C1 `found` 1205, C2 `found` 1100 unit `t`
(citation doc D, page 14, quote `Scope 1: 1,100 t`, role `primary`, linked to a review item), C3 `found` 7, C4
`not_found` (its `run_results` row has one document and that field's `not_found_reason` `passages_silent`), none for C5; every numeric ARP observation in K and its variants has `canonical_value` equal to its
`value` unless a row says otherwise. Runs and their observations may be seeded straight into Postgres (`runs`,
`field_observations`, `value_citations`, `review_items`, `review_item_observations`) with the flow's `run_id` set in
`app_documents`; no model is needed.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | analyst, no benchmarks | `POST /api/benchmarks` `{"name": "MSCI pilot"}` | `201`; `benchmark_id` matches `^bm_[0-9a-f]{12}$`; `GET /api/benchmarks` lists it with `provider` null, `companies` 0, `runs` 0 | holdout |
| AC-2 | analyst | `POST /api/benchmarks` `{"name": "  "}` | `422`, detail `Give the benchmark a name.` | holdout |
| AC-3 | viewer, benchmark B | `POST /api/benchmarks`, `PATCH`, `POST .../source`, `PUT .../mapping`, `POST .../runs`, `PUT .../classes`, `DELETE` on B | each `403` | holdout |
| AC-3b | viewer, benchmark B | `GET /api/benchmarks`, `GET /api/benchmarks/{B}` | both `200` | holdout |
| AC-4 | any user | `GET /api/benchmarks/bm_000000000000` | `404`, detail `Benchmark not found` | holdout |
| AC-5 | benchmark B, C1 and C2 in the register, no earlier `msci` load with F1's bytes and `as_of` 2024-12-31 (fresh database, or F1 with a unique suffix in Alpha Corp's `name` cell) | `POST .../source` provider `msci`, file F1 | `200`; `upload` = `rows` 4, `metrics` `[{"code":"SCOPE1","name":"Scope 1 emissions","data_type":"number"},{"code":"NET_ZERO","name":"Net zero target","data_type":"string"}]`, `issuers` 3, `matched` 2, `unmatched` exactly one entry with isin `US9999999999`, cik null, lei null, name `Unknown Co`, `blank_values` 0, `unchanged` false; `source_slug` `msci` | holdout |
| AC-5b | AC-5 done | read Postgres | `field_observations` has exactly 3 rows with `source_kind` `provider` and B's `load_id`: C1 `prov:msci:scope1` 1200, C1 `prov:msci:net_zero` `Yes`, C2 `prov:msci:scope1` 1000.5, all `period_end` 2024-12-31 | holdout |
| AC-5c | AC-5 done | read `data_sources` | row `msci` with `kind` `file`, `licence` `internal_only`, `id_scheme` null | holdout |
| AC-6 | AC-5 done | upload F1 again | `200`, `upload.unchanged` true, `rows` 4, `matched` 2; `field_observations` row count unchanged | holdout |
| AC-7 | counts of `companies`, `company_identifiers`, `review_items` and of `company_facts` for fields not starting `prov:` noted | AC-5's upload | all four counts unchanged | holdout |
| AC-8 | C1 has an accepted company fact for `scope1_emissions` from run R0 with value 1180 | AC-5's upload | that company fact row is unchanged (same id, value 1180, same observation); no `field_observations` row with field `scope1_emissions` was added | holdout |
| AC-9 | XLSX, sheet 1 columns `ISIN`, `Name`, `Fiscal_Year`, `Scope 1`, `Board Independence %` with rows C1 2024 `1200` `45.5` and C1 2025 `1300` `50`; sheet 2 columns `isin`, `other_metric` with one row | `POST .../source` provider `tpi` | `upload.metrics` codes `Scope 1`, `Board Independence %` (no `other_metric`), both `number`; 4 observations: `prov:tpi:scope_1` 1200 (2024-12-31) and 1300 (2025-12-31), `prov:tpi:board_independence` 45.5 and 50 | holdout |
| AC-10 | wide CSV `isin;value_a` with one row `US0000000001;1.234,5`, form `period_end` 2024-12-31 | `POST .../source` provider `other`, `provider_name` `Acme Data` | one observation `prov:bench_acme_data:value_a` value 1234.5, `period_end` 2024-12-31; `source_slug` `bench_acme_data` | holdout |
| AC-11 | wide CSV `isin,period_end,m1,m2,m3,m4,m5` with one row `US0000000001,2024-12-31,NA,N/A,n/a,-,` | upload | `blank_values` 5; five observations, each `value_state` `not_found` | holdout |
| AC-12 | with `max_upload_bytes` 100000000: a 101 MB CSV; `.pdf`; provider `bloomberg`; `other` without name; a CSV without `isin`/`cik`/`lei`; F1 without its `period_end` column and no form period; F1 with row 2's period `31.12.2024`; F1's header only; a wide CSV with `isin`, `period_end`, 501 metric columns and one data row for C1; a wide CSV `isin,period_end,Scope 1,SCOPE_1` with one row for C1 (2024-12-31) | `POST .../source` each | `413` `File is larger than the 100 MB upload limit.`; `415` `Upload a CSV or XLSX file.`; `422` `Pick MSCI, ISS, TPI or Other.`; `422` `Give the provider's name.`; `422` `The file needs an ISIN, CIK or LEI column.`; `422` `Give the period end or add a period_end column.`; `422` `Row 2: 31.12.2024 is not a date (use YYYY-MM-DD).`; `422` `The file has no data rows.`; `422` `The file has 501 data points; the limit is 500.`; `422` `Scope 1 and SCOPE_1 become the same field; rename one.`; `source_loads` row count unchanged after all of them | holdout |
| AC-12b | source `msci` already holds code `SCOPE1` | upload a long CSV with code `Scope1` for C1 | `200`; `upload.collisions` `["Scope1"]`; `metrics` and `mapping` without `Scope1`; no observation for it | holdout |
| AC-13 | a row with ISIN `US0000000001` (C1) and CIK `0000000002` (C2) | upload | that issuer is in `unmatched`; no observation for it | holdout |
| AC-14 | — | `GET /api/benchmarks/template.csv` | `200`, media type `text/csv` (a `charset` parameter is allowed), body exactly `isin,cik,lei,name,period_end,metric_code,metric_name,unit,value\n` | holdout |
| AC-15 | AC-5 done | `PATCH {"schema_id": "S"}` | `mapping` = `[{provider_code SCOPE1, field_id scope1_emissions, field_name "Scope 1 emissions", tolerance_pct 1.0, scale 1, confirmed false}, {provider_code NET_ZERO, field_id net_zero_target, field_name "Net zero target", tolerance_pct 0, scale 1, confirmed false}]` | holdout |
| AC-16 | B with metric `WATER_USE` "Water withdrawal" and schema S | `PATCH schema_id S` | `WATER_USE` row has `field_id` null | holdout |
| AC-16b | schema U with fields `scope_east` "Scope 1 east", `scope_west` "Scope 1 west", `climate_policy` "Climate policy", in that order; upload with metrics `SCOPE_1` "Scope 1" and `CRX` "Climate exposure score rating" | `PATCH {"schema_id": "U"}` | `SCOPE_1` → `scope_east` (tie at 2/3, first field wins); `CRX` → null (best score 1/6 < 0.3) | holdout |
| AC-17 | AC-15 with `SCOPE1` confirmed | `PATCH {"schema_id": "S"}` again | mapping unchanged (`SCOPE1` still confirmed) | holdout |
| AC-18 | AC-15 | `PATCH {"schema_id": "T"}` | `SCOPE1` → `ghg_scope_1`, confirmed false; `NET_ZERO` → null, confirmed false | holdout |
| AC-19 | benchmark without upload; benchmark with upload | `PATCH {"schema_id": "S"}`; `PATCH {"schema_id": "nope"}` | `409` `Upload the provider's data first.`; `422` `Schema nope is not registered.` | holdout |
| AC-19b | AC-5 done, no schema | `PUT .../mapping` with one row | `409` `Pick a schema first.` | holdout |
| AC-20 | AC-15 | `PUT .../mapping` with code `XYZ`; field `fld_unknown`; tolerance 120; scale 0 | `422` `XYZ is not in the provider's file.`; `422` `fld_unknown is not a field of S.`; `422` `Tolerance must be between 0 and 100 %.`; `422` `Scale must be above 0.` | holdout |
| AC-20b | AC-15 | `PUT .../mapping` with only `{SCOPE1, scope1_emissions, 2, 1, true}` | `SCOPE1` has tolerance 2, confirmed true; `NET_ZERO` row as before | holdout |
| AC-21 | AC-15, `SCOPE1` confirmed | upload a long CSV with `SCOPE1` "Scope 1 emissions" and `WATER_USE` "Water withdrawal" for C1 | mapping = `SCOPE1` (still confirmed) and `WATER_USE` with `field_id` null, `confirmed` false; no `NET_ZERO` row | holdout |
| AC-21b | B | `PATCH {"name": "MSCI pilot 2"}` | `GET` B has that name; `GET /api/benchmarks` lists B first (newest `updated_at`) | holdout |
| AC-22 | AC-15 | `POST .../runs` `{"reporting_year": 2024}` | `201` `{flow_id}`; the flow (`GET /api/argus/flows/{flow_id}`) has companies with `entity_id` C1 and C2 in that order (not the unmatched issuer), `reporting_year` 2024, `schema_choice` `{schema_id S, version 1, pinned false}`, `started_from` `Benchmark`, `benchmark.benchmark_id` B, `step` 2 | holdout |
| AC-22c | AC-22 with C1 holding the UNIVERSE alias `U-ALPHA` | `POST .../runs` | C1's `company_id` `U-ALPHA`, `isin` `US0000000001`; C2's `company_id` C2's UUID as text, `cik` `0000000002` | holdout |
| AC-22b | AC-22 | `GET` B | `runs` has one row with `flow_id`, `reporting_year` 2024, `run_id` null, `status` null, `step` 2 | holdout |
| AC-23 | no upload / upload, no schema / upload with 0 matched issuers and schema S / AC-15 state with year 1990 | `POST .../runs` | `409` `Upload the provider's data first.`; `409` `Pick a schema first.`; `409` `No company of the file is in the company register.`; `422` `Pick a reporting year.` | holdout |
| AC-24 | AC-22's flow with `run_id` R2 and `settings.profile` `fast` set in `app_documents`, a `runs` row R2 with status `completed` | `GET` B | the run row shows `run_id` R2, `profile` `fast`, `schema_version` 1, `status` `completed` | holdout |
| AC-25 | fixture K | `GET .../comparison?run_id=R` | rows in company-name order Alpha (C1) `equal`, Beta (C2) `different`, Delta (C4) `provider_only`, Epsilon (C5) `both_empty`, Gamma (C3) `arp_only`; field counts `{equal 1, different 1, arp_only 1, provider_only 1, no_result 0, both_empty 1}`, `agreement` 0.5, `agreement_low` 0.0945, `agreement_high` 0.9055, `coverage` 0.6667, `pass` false; C5's `arp` null; C4's `arp.value_state` `not_found` | holdout |
| AC-25b | fixture K plus provider `SCOPE1` 80 for C6 (`Zeta NV`, ISIN `US0000000006`), no R observation for C6 | compare | C6 `no_result`, `arp` null; counts `no_result` 1; `coverage` 0.5 (2 / 4) | holdout |
| AC-25c | fixture K, B with `pass_agreement` 0.5 and `pass_coverage` 0.6 (`PATCH`); then `PATCH {"pass_coverage": 1.5}` | compare | `pass` true; `422` `Thresholds are between 0 and 1.` | holdout |
| AC-25d | fixture K plus provider `SCOPE1` values for C6 (as in AC-25b, 60) and C7 (`Eta Oy`, ISIN `US0000000007`, 70) and C8 (`Theta Ltd`, ISIN `US0000000008`, 90); R has `not_found` observations of `scope1_emissions` for C6, C7 and C8; `run_results` rows: C6 `documents` [] and `held_documents` []; C7 `documents` [] and `held_documents` [one]; C8 `documents` [one] with the field's `not_found_reason` `held` | compare | C6, C7, C8 each `no_result` with `arp` null and `arp_reason` `no_documents`, `documents_held`, `field_held`; C4 (a `run_results` row with one document, `not_found_reason` `passages_silent`) stays `provider_only`; step 4 shows C7's ARP cell `no result (documents held)` | holdout |
| AC-26 | K variant: C1 provider 0 and ARP `zero` 0; C2 provider 0 and ARP 0.001 | compare | C1 `equal`; C2 `different` | holdout |
| AC-27 | K variant: scale 0.01, C1 provider 45, ARP `canonical_value` 0.452, tolerance 1 | compare | C1 `equal` | holdout |
| AC-27b | K variant: C1 ARP `found`, `canonical_value` null, `value` `"1203"` | compare | C1 `different` | holdout |
| AC-28a | boolean field `net_zero_target` mapped, ARP `value` JSON `true` in each case: provider `Yes` vs ARP true; provider `n` vs ARP true; provider `maybe` vs ARP true | compare | `equal`; `different`; `different` | holdout |
| AC-28b | string field `climate_policy` mapped, tolerance 0: provider ` Net  Zero 2050 ` vs ARP `net zero 2050`; provider `1` vs ARP `yes` | compare | `equal`; `different` | holdout |
| AC-28c | number field: provider 10 vs ARP value `"ten"`; provider `n/q` (a string metric) vs ARP 10 | compare | `different`; `different` | holdout |
| AC-29 | provider period 2024-12-31; R observations: C1 at 2024-09-30 (10) and 2023-12-31 (20); C2 at 2025-01-31 (30) and 2024-10-31 (40); C3 only `period_end` null (50), R's reporting year 2024; C4 only 2024-06-30 (60); C5 at 2024-11-30 (70) and 2025-01-31 (80) | compare | C1 pairs with 10 (92 days, inclusive); C2 with 30 (31 days); C3 with 50; C4 `arp` null (184 days); C5 with 80 (tie at 31 days, later `period_end`) | holdout |
| AC-30 | R has a `basis = 'segment:Grid'` observation for C5 and run R3 (not in B) has one for C5 | compare with `run_id=R` | C5 `arp` null, outcome `both_empty` | holdout |
| AC-31 | B with flow F1 (2024, run R) created before flow F2 (2025, run R4), while R's `runs.created_at` is later than R4's; period ends 2024-12-31 and 2025-12-31 | `GET .../comparison` with no parameters | `run.run_id` R4, `period_end` 2025-12-31; `GET` B `period_ends` `["2024-12-31","2025-12-31"]` | holdout |
| AC-31b | B with one run R4 (2025) and only period end 2024-12-31 | `GET .../comparison` | `period_end` 2024-12-31 | holdout |
| AC-32 | B with a flow not yet started; B with runs | `GET .../comparison`; `GET .../comparison?run_id=nope` | `409` `Run the benchmark first.`; `404` `Run not found` | holdout |
| AC-33 | fixture K | compare | C2's `arp` has `value` 1100, `unit` `t`, `page` 14, `quote` `Scope 1: 1,100 t`, `doc_id` D, `item_key` that review item's `item_key`, `value_state` `found`, `period_end` 2024-12-31 | holdout |
| AC-34 | fixture K | `GET .../comparison.csv?run_id=R` | media type `text/csv` (a `charset` parameter is allowed); `\n` line ends; first line exactly `company_id,company,provider_code,field_id,period_end,outcome,provider_value,provider_unit,arp_value,arp_unit,arp_period_end,arp_page,arp_quote,class,stage`; 5 data lines in AC-25's order; Beta's line has `outcome` `different`, `provider_value` `1000.5`, `arp_value` `1100`, `arp_page` `14`, `arp_quote` written as `"Scope 1: 1,100 t"` (quoted) | holdout |
| AC-35 | fixture K | `PUT .../classes` C2 `arp_wrong` | `200`; comparison C2 `class` `arp_wrong`, field `classes.arp_wrong` 1 | holdout |
| AC-35b | fixture K | `PUT .../classes` C1 (equal) `definition` | `422` `Only a difference can be classified.` | holdout |
| AC-35d | fixture K | `PUT .../classes` C2 `arp_wrong` stage `ranking`; then C3 `provider_wrong` stage `parsing` | comparison C2 `stage` `ranking`; `422` `A stage goes only with ARP wrong.` | holdout |
| AC-36 | AC-35 | `PUT .../classes` C2 `null` | C2 `class` null; `classes.arp_wrong` 0 | holdout |
| AC-35c | fixture K | `PUT .../classes` with `run_id` `nope`; with a company that has no row | `404` `Run not found`; `404` `Row not found` | holdout |
| AC-36b | AC-35, B also has run R4 whose C2 row is `different` for the same period | `GET .../comparison?run_id=R4` | C2 `class` null | holdout |
| AC-37 | counts of `field_observations`, `review_items` per state and `company_facts` noted | AC-35's and AC-25's calls | unchanged | holdout |
| AC-38 | B with a run | `DELETE /api/benchmarks/{B}` | `204`; `GET` → `404`; the provider observations, the load and the Argus flow still exist | holdout |
| AC-39a | fixture K plus provider `NET_ZERO` `Yes` for C1 only, `NET_ZERO` → `net_zero_target` confirmed | compare | 6 rows: five `SCOPE1` rows and one `NET_ZERO` row for C1; no `NET_ZERO` row for the others | holdout |
| AC-39 | K plus a confirmed row with `field_id` null and an unconfirmed row with a field | compare | neither code appears in `fields` or `rows` | holdout |
| AC-40 | main with this slice | `python3 .github/scripts/arch_guard.py --strict` | exits 0; `LEGACY_DOMAINS["provider_benchmark"]` is `data_hub` | unit |
| AC-41 | e2e stack with the demo pack plus seeded C1, C2 and schema S; analyst; Argus sidebar | click `Definitions`, the `Benchmarks` tab, `New benchmark`, name `Pilot`, `Create`; step 1: provider `MSCI`, file F1, `Upload`; step 2: schema S, `Confirm all suggestions`, `Save mapping`; step 3: year 2024, `Open in Argus`; then reload `#/definitions/benchmarks` | step 1 shows `4 rows, 2 data points, 2 of 3 companies matched.` and `Not in the company register (1)`; step 3 lands on `#/argus/<flow_id>/2` showing Alpha Corp and Beta Inc and the line `From benchmark Pilot.`; the list shows `Pilot` with `MSCI`, `2`, `1` | holdout |
| AC-42 | `#/definitions/benchmarks` with no benchmark | open | `No benchmarks yet. A benchmark compares a data provider's values with what ARP extracts.` | holdout |
| AC-43 | fixture K, run R from Argus profile default | open `#/definitions/benchmarks/<B>/4` | field row `Equal 1`, `Different 1`, `ARP only 1`, `Provider only 1`, `No result 0`, `Both empty 1`, `Agreement 50 %`, `95 % interval` `9–91 %`, `Coverage 67 %`, `Pass` `No`; the default filter `Differences` shows Beta Inc, Delta plc, Gamma AG; Beta's `Source` reads `p. 14: "Scope 1: 1,100 t"` with `Open in Argus` → `#/argus/review/<encodeURIComponent(R)>/<encodeURIComponent(item_key)>`; Delta's ARP cell `not found` | holdout |
| AC-44 | AC-43 | set Beta's `Class` to `ARP wrong`, then its `Stage` to `Ranking`, reload | Beta still shows `ARP wrong` and `Ranking` | holdout |
| AC-45 | B without upload; B with upload and no run | open `#/definitions/benchmarks/<B>/2`; `#/definitions/benchmarks/<B>/4`; `#/definitions/benchmarks/<B>/9` | `Upload the provider's data first.` with a link to step 1; `Run the benchmark first.` with a link to step 3; the address becomes `#/definitions/benchmarks/<B>/1` with `aria-current="step"` on `1 Source` | holdout |
| AC-45b | viewer, fixture K | open steps 1 to 4 and the list | no `New benchmark`, `Upload`, `Save mapping`, `Confirm all suggestions`, `Open in Argus` button and no `Class` select; the `Schema` select is disabled; the comparison table shows | holdout |
| AC-46 | step 1 | pick `Other`, then `MSCI` | a `Provider name` input appears, then is gone | holdout |
| AC-47 | 1440 px and 390 px, light and dark, fixture K | steps 1–4 | no horizontal page overflow at 390 px (tables scroll inside their own box); no text below 12 px; text contrast ≥ 4.5:1; step bar and form controls use the same components as Argus Start | evaluator |
| AC-48 | AC-22's flow at step 2 | click `Back to the benchmark` | lands on `#/definitions/benchmarks/<B>/3` with the run listed | holdout |
| AC-49 | step 4, fixture K | `Export CSV` | a file `benchmark-<B>-2024-12-31.csv` downloads with AC-34's content | evaluator |
| AC-50 | step 2 of B (named `AC-50 <random suffix>`) with F1 uploaded; the stand-in setup that schema-from-document's own holdouts use for a successful draft, and its fixture PDF | `Draft from the methodology document`, pick that PDF, `Draft`; wait | the dialog opens with name `<B name> schema` and `Kind` `Disclosure requirements`; step 2 shows `Drafting…`, then `Review in Schema Workbench` linking to `#/definitions/extraction?draft=<draft_id>&return=%23%2Fdefinitions%2Fbenchmarks%2F<B>%2F2` | holdout |
| AC-51 | AC-50 draft open in the Workbench | save | the browser lands on `#/definitions/benchmarks/<B>/2` without `schema` or `draft` in the address; `GET` B has `schema_id` the saved schema and `draft_id`; the mapping table has rows `SCOPE1` and `NET_ZERO`, each with a `Schema field` select listing the saved schema's fields, preset to the suggestion of decision 5 (`None` when there is none) | holdout |
| AC-52 | AC-50's setup with the stand-in input schema-from-document's holdouts use for a failed draft; M = that draft's `message` from `GET /api/extraction/schema-drafts/{id}` | `Draft`; wait | step 2 shows `Drafting failed: ` followed by M | holdout |
| AC-48b | B with an upload, schema S and one flow for 2024 not yet started | step 1 `Download the template`; step 2 `Edit fields and rules in Schema Workbench`; step 3 runs table | the first requests `GET /api/benchmarks/template.csv`; the second goes to `#/definitions/extraction/S`; the table has one row `2024`, `<S name> v1`, `default`, `–`, `–`, linking to `#/argus/<flow_id>/2` | holdout |
| AC-53 | Argus flows started from a saved universe, an upload, the Research Desk and typed companies | open their step 2 | no `From benchmark` line; the Research Desk flow still opens at step 3 with its line | holdout |
| AC-54 | `#/definitions/extraction` | click the `Benchmarks` tab; then the `Extraction` tab; open `#/definitions/benchmarks` directly | address `#/definitions/benchmarks` with the benchmark list; back to `#/definitions/extraction` with the schema list as before; the direct address opens with `Benchmarks` selected (`aria-selected="true"`) | holdout |
| AC-55 | any page | open the command palette, type `Benchmarks`, choose it | lands on `#/definitions/benchmarks` | holdout |

Must not change: Argus flows not from a benchmark (AC-53); the Extraction tab of Definitions (AC-54); ARP observations,
review items and company facts of non-`prov:` fields on upload or classification (AC-7, AC-8, AC-37). The provider
loader itself is not changed, so STRATA and ESG intake loads behave as before (their existing tests stay green).

Slices: AC-1–40 slice 1 (with AC-3b, 5b, 5c, 12b, 16b, 19b, 20b, 21b, 22b, 22c, 27b, 28a–c, 31b, 35b, 35c, 35d, 36b, 25b, 25c, 25d, 39a); AC-41–49, AC-45b, AC-48b
and AC-53–55 slice 2; AC-50–52 slice 3.
