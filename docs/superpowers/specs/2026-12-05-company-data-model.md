# Company data model and Company Ledger

Status: Approved (self-approved after spec-critic, per the owner's rule of 2026-11-28), 2026-12-05. Amendment 1
(2026-12-06, slice 3 step 1: ISIN/CIK duplicate pairs are merged; owner decision 05:49 UTC) approved the same way.
Slug: `company-data-model`
Risk: `risk:high` for slices 1, 2a and 2b (Alembic revisions); `risk:normal` for the others.
Size: L as a feature, delivered as eight slices of size S or M (see `## Slices`). Slices 1 and 3 are specified to
build. Slices 2a, 2b and 4 to 7 carry a design sketch; each gets its acceptance rows in an amendment to this spec,
with its own spec-critic pass, before its builder starts.
Basis: the owner's point (3) of 2026-12-05 21:33 Berlin ("eine weitere Ausarbeitung des Datenmodells, Befüllung mit
Daten, und Definition eines Company Ledgers der alle Company-Daten visibel macht"), the proposal doc
https://claude.ai/artifact/Npd99txh8iLK9uuTq5tNgD, and the owner's answers of 21:44 Berlin ("Ich bestätige deinen
Plan. Starte", "MSCI World mit 1200 Firmen anpeilen und die entsprechenden Dokumente finden", "Wir verwenden keine
Kurse") and 21:48 Berlin (the STRATA filings app "hat eine sinnvolle Gestaltung hinsichtlich der Unternehmensdaten":
its company view is the layout basis for the ledger page).

## Summary

ARP gets one company registry that holds everything known about a company (classifications, financials, relations,
documents, research and stewardship data), filled for the 1,200 MSCI World companies, and one Company Ledger page
that shows all of it with a source on every value. Analysts in Argus, R&D Lab, StewardIQ and Transition Intel use it
to look a company up instead of four separate pages.

This version builds slice 1 (classification and relation tables, supply edges moved from Neo4j to Postgres) and
slice 3 (STRATA import of the MSCI World companies and their financials). The one company key (goal 1), finding the
filings (second half of goal 4) and the Company Ledger itself (goal 5) are sketched only; they get acceptance rows in
amendments before they are built.

## Decisions for the owner

1. **Valuations.** Taken: none. No price, market value, EV/EBIT, P/E or return anywhere in this spec (owner, 21:44).
2. **STRATA financials have no page citation.** Default taken: imported as provider values (sources
   `strata_sec_xbrl`, `strata_esef_xbrl`, `strata_jrc`), shown with the source name and the XBRL concept instead of a
   page; never as approved extraction facts.
3. **STRATA supply-chain edges.** Default taken: only `CUSTOMER_LINK`, `SUPPLIER_FOUNDRY` and `PPA_CUSTOMER`, and only
   when the snippet is found again in a stored filing (slice 5). Co-mentions, partners and competitors are not imported.
4. **Governance (DEF 14A, 13G, Form 4)** is not in this spec.
5. **Fiscal period dates.** STRATA gives a fiscal year, not a period end, except for deep companies. Default taken:
   `period_end` is the company's `fiscal_year_end` (registry, `MM-DD`) in that year when set, else December 31 of that
   year. Some facts get an approximate date (e.g. Japanese March year ends); the ledger shows them by fiscal year.
6. **Constituents sharing a CIK or ticker.** STRATA has six CIKs and some tickers on two constituents (e.g. SoftBank
   Group and SoftBank Corp, EQT Corp and EQT AB, Alphabet A and C). Default taken: a CIK is used for matching only when
   it occurs once in the file, and a ticker is added only when no other company holds it; a shared CIK's financials are
   imported for neither constituent (STRATA copied one company's values to both).
7. **ISIN/CIK duplicate pairs (amendment 1).** Taken by the owner on 2026-12-06 05:49 UTC: when a constituent's ISIN and
   CIK name two existing registry companies (19 pairs in the demo registry), `import-strata` merges the CIK company into
   the ISIN company and then imports. A merge the database refuses is skipped and reported (AC-60); once slice 2a makes
   `merge` handle the new tables, AC-60's Given needs another refusal cause.

## Why

v2 has a sound fact chain (`field_observations` → `value_citations` → `company_facts`, with review and a trail), but
it is barely used. Measured on the demo database (arp-demo-data, imported on v2 main `8d7982e`):

- 2,577 companies in the registry, 35 with any `company_facts` row. 1,192 of STRATA's 1,200 MSCI World ISINs are
  already registry companies; 1,191 are in the demo portfolio `portfolio_msci_world`.
- Five company keys in the code: the registry UUID, the universe string (`legacy_companies`, `securities.company_id`,
  e.g. `isin_DE0007236101`), the ticker (Argus ledger), the StewardIQ string (`stw_companies.company_id`, e.g.
  `wrdemo_rwe`) and `issuer_ref` (Transition Intel, e.g. `isin_US6703461052`).
- 4,131 N-PX vote meetings, none linked to a registry company.
- ISIC set on 10 companies; no NACE, GICS or HS on any registry company.
- No financials. No company-to-company relations: the supply graph lives in Neo4j, which needs its own service and
  is empty.
- Two company pages: `#/companies/<ref>` reads `company_facts`; `#/argus/ledger/<ticker>` computes from `run_results`.

## What exists today (`origin/main` `8d7982e`)

- `backend/arp/db/models.py`: `Company` (`country` holds the English country name, e.g. `United States`),
  `CompanyIdentifier` (schemes LEI, ISIN, CIK, TICKER, UNIVERSE, INTERNAL, MERGED_INTO, USER), `DataSource`,
  `SourceLoad`, `Field`, `FieldDefinition`, `FieldObservation` and `CompanyFact` (both with a `basis` text column),
  `Document`.
- `backend/arp/db/observations.py::record`: the only writer of `company_facts`.
- `backend/arp/db/providers.py`: `ensure_source(session, slug, *, name, kind, licence, id_scheme)`,
  `record_load(session, source_id, payload, *, request, as_of)` (returns `unchanged` when the payload equals the
  latest load for that `as_of`), `ProviderRow(issuer_ids, metric_code, metric_name, unit, data_type, period_end,
  value)`, `_ingest` (field ids `prov:<slug>:<code>`; never creates companies).
- `backend/arp/db/companies.py::resolve(session, ids, *, name, allow_create, attrs)` (ignores `TICKER` ids);
  `backend/arp/db/company_view.py::resolve_ref` (a UUID or `SCHEME:value`).
- `backend/arp/cli/db.py`: the group `arp db companies` (command `merge`). New company commands go into this group.
- `backend/arp/company_graph.py`: supply edges in Neo4j (`parse_edge_csv`, `import_edges`, `edges_at`), loaded by
  `arp theme edges import --csv` (`backend/arp/cli/theme.py`), read by `backend/arp/research/exposure_layers.py`
  (`GET /api/themes/runs/{run_id}/layers`) and `backend/arp/domains/rd_lab/semantic.py`.
- `backend/arp/platform/semantic/ontology.py::build_ontology(*, neo4j_configured, value_chain_built)`: relation kind
  `SUPPLIES_TO` is unavailable (`neo4j_not_configured`) without Neo4j; `POST /api/semantic/query/describe-ontology`
  reports it.
- `backend/arp/research/standards_mapping/sample_data/gics_reference_sample.csv` (`code,label,level`): GICS 2018
  labels; 8 of STRATA's 72 industry names are GICS 2023 names it lacks.
- `arp discover run --universe <file>`: finds and registers filings via EDGAR and ESEF.
- Alembic head `0008_theme_graph`. `0009` and `0010` are reserved for this spec, `0011` for the extraction pipeline
  (`0011_document_index`); slice 2b takes `0012`. Each revision chains onto main's head at merge time (one head).
- STRATA snapshot (`kutschersteffen-cmd/global-filings-intelligence`, `output/dataset.json`, generated
  2026-12-05T08:24:49Z): `msci_world.constituents` (1,200 rows: `isin`, `name`, `country`, `weight_pct`, `sector`,
  `industry` (GICS industry name), `nace21`, `sec_cik`, `ticker`, `live_company_id`, `fin`), `fin` on 822 rows
  (`fin_tier`: 555 `tier2_sec_xbrl`, 224 `tier2_ec_jrc_audited`, 43 `tier1_deep`; keys `fy`, `rev_m`, `op_m`,
  `capex_m`, `rnd_m`, `fcf_m`, `net_debt_m`, `rev_tag`, `history[]` with `fy` and the same `*_m` keys, plus valuation
  keys), `companies[]` (47 deep companies; `company_id` matches a constituent's `live_company_id`; `totals.period_end`;
  `breakdowns[{metric, axis_kind, items[{name, value_usd}]}]`, `value_usd` in USD).

## Goals

1. One company key: `companies.id`. Every table that names a company references it. (Slices 2a, 2b.) **Deferred:**
   no acceptance rows in this version; rows come in the slice 2a and 2b amendments.
2. Classifications with share and basis, in one table. (Slice 1.)
3. Company-to-company relations in Postgres, replacing the Neo4j supply graph. (Slice 1.)
4. The 1,200 MSCI World companies in the registry with identifiers, GICS and NACE, and financials where STRATA has
   them (slice 3); their latest annual filings found where EDGAR or ESEF has them (slice 4). **Deferred:** the
   filings half has no rows in this version; they come in the slice 4 amendment.
5. One Company Ledger (API and page) that shows all of a company's data and replaces the Argus ledger page.
   (Slices 6, 7.) **Deferred:** no acceptance rows in this version; rows come in the slice 6 and 7 amendments.

## Non-goals

- Prices, market data, valuations.
- Silence-risk audit, 10-Q drift, 8-K alerts.
- Governance and ownership data.
- Searching filing sections (the extraction-pipeline thread builds `document_sections`).
- Moving simulated ESG values out of the PortfolioStore (follows the architecture thread's PortfolioStore move).
- Removing the `neo4j` service and its settings (the architecture thread's, once slice 1 is on main).
- A new MSCI World portfolio: the demo portfolio `portfolio_msci_world` already holds 1,191 of the 1,200.

## Anti-goals (must stay true)

- `backend/arp/db/observations.py::record` stays the only writer of `company_facts`.
- Provider rows never create companies (`import-strata` creates them through `companies.resolve` first).
- Existing company page tabs keep their data until slice 7 replaces the page with the ledger.
- `python3 .github/scripts/arch_guard.py --strict` exits 0; Alembic has one head.

## Design

### Slice 1: tables, classify and show, supply edges in Postgres (Alembic `0009_company_class_relations`)

`company_classifications`:

| Column | Type | Rule |
|---|---|---|
| `id` | bigint identity | PK |
| `company_id` | uuid | FK `companies.id`, not null |
| `scheme` | text | CHECK in `NACE2`, `NACE2.1`, `ISIC4`, `ISIC5`, `NAICS2022`, `SIC`, `GICS`, `HS2022`, `CPA2.1` |
| `code` | text | not null |
| `share_pct` | numeric | null, or CHECK `> 0` and `<= 100` |
| `basis` | text | CHECK in `reported`, `mapped`, `inferred` |
| `source` | text | not null; a label such as `csv`, `strata_msci_world`, `sec_sic` |
| `valid_from` | date | not null, default `current_date` |
| `valid_to` | date | null = current |

Unique index on (`company_id`, `scheme`, `code`) where `valid_to` is null.

`company_relations`:

| Column | Type | Rule |
|---|---|---|
| `id` | bigint identity | PK |
| `subject_id`, `object_id` | uuid | FK `companies.id`, not null; CHECK `subject_id <> object_id` |
| `kind` | text | CHECK in `parent_of`, `supplier_of`, `ppa_supplier_of` |
| `share_pct` | numeric | null, or CHECK `> 0` and `<= 100` (percent, not fraction) |
| `source` | text | not null |
| `source_doc` | text | null; a `documents.doc_id` or a free reference |
| `quote` | text | null |
| `grounded` | boolean | not null, default false |
| `effective_date`, `published_at` | date | not null |

Unique on (`subject_id`, `object_id`, `kind`, `effective_date`, `published_at`). `supplier_of` reads "subject
supplies object". The migration uses existence guards, so running it on a database that already has the tables is
harmless.

Commands in the existing group `arp db companies` (`backend/arp/cli/db.py`):

- `arp db companies classify --csv <file>`. Header `ref,scheme,code,share_pct,basis,source`; `share_pct` may be empty.
  `ref` is anything `resolve_ref` accepts. Rows are checked in order and the first bad one fails the whole file
  (exit 1, nothing written) with one of: `row <n>: unknown company <ref>`, `row <n>: unknown scheme <scheme>`,
  `row <n>: unknown basis <basis>`, `row <n>: share_pct must be greater than 0 and at most 100` (`<n>` counts data
  rows from 1), `row <n>: code is required`, `row <n>: source is required`, or `row <n>: duplicate <scheme> <code>`
  (the same company, scheme and code as an earlier row of the file). For a valid file, each row is compared with the current row for (company, `scheme`, `code`): equal
  `share_pct`, `basis` and `source` → skipped; different → the current row gets `valid_to` = today and a new row is
  inserted; none → inserted. Prints `<rows> rows, <new> new, <changed> changed`.
- `arp db companies show <ref>`. Prints the company name on the first line; then one line per current
  classification, ordered by scheme then code: `<scheme> <code> <share>% <basis> (<source>)`, where `<share>` is the
  number without trailing zeros (`60`, `12.5`) or `-` when null; then one line per current relation where the company
  is the subject: `<kind> <object name> (<source>)`; then one line per relation where it is the object:
  `<- <kind> <subject name> (<source>)`. For both, per (subject, object, kind) only the version in force today is
  shown (the latest `effective_date`, then the latest `published_at`, both `<= today`). Relations are ordered by
  kind, then name. An unknown ref: exit 1,
  `unknown company <ref>`.

`arp theme edges import --csv` keeps its columns, its row checks and messages and its output `<n> rows, <new> new`,
and no longer needs `ARP_NEO4J_URI`. It writes `company_relations`: `kind` `supplier_of`, `share_pct` =
`revenue_share` × 100, `source` `csv`, `source_doc`, `quote` = `source_passage`, `grounded` false. A key is resolved
in this order: `resolve_ref(key)`; else, for a 20-character alphanumeric key, `LEI:<key>`; else `UNIVERSE:<key>`.
An unresolved key fails the file (exit 1, nothing written) with `row <n>: unknown company <key>`; two keys that
resolve to the same company fail it with `row <n>: a company cannot supply itself`. A row whose version
(subject, object, effective date, published date) is stored with other values fails the file with the existing
conflict message. `edges_at(session, as_of)` reads `company_relations` of kind `supplier_of` with today's version rule
(per pair, the latest `effective_date`, then the latest `published_at`, both `<= as_of`) and returns `Edge` with
`supplier_key` and `customer_key` = `str(company_id)` and `revenue_share` = `share_pct / 100`, plus the names.
`exposure_layers.load_run_layers` and `RdLabRelationSource` take a database session instead of a Neo4j driver, and
`run_company_l1` keys a run company by `str(company_id)` when `entity_id` is set or `companies.company_for(session,
isin=..., universe_id=...)` (LEI via `lookup`) finds it, else by today's `issuer_key(ref)`. This is read-only: the
layers request never creates or changes registry companies or aliases.

Tests that assert Neo4j behaviour are replaced, not weakened, and the PR lists each one: `tests/test_company_graph.py`
(Neo4j import and `edges_at` → the same cases against `company_relations`), `tests/test_theme_layers_api.py` (503
`company graph not configured` and unreachable-graph cases → the layers answer with an empty edge set when
`company_relations` has no edges), `tests/test_cli_theme_layers.py` (missing `ARP_NEO4J_URI` → none needed),
`tests/test_theme_graph_pg.py`, `tests/test_semantic_layer.py` and `tests/test_semantic_layer_rd_lab.py`
(`neo4j_not_configured` / `neo4j_unavailable` → `SUPPLIES_TO` available), and the `neo4j_graph` fixture in
`tests/conftest.py` and `tests/theme_layers_helpers.py`. The
Neo4j driver code in `company_graph.py` is removed. `build_ontology` loses its `neo4j_configured` argument, and
`SUPPLIES_TO` is always available.

### Slice 2a (sketch): one company key, portfolio side (Alembic `0010_company_key_portfolio`)

Every `legacy_companies` row is matched to a registry company (by `UNIVERSE` alias, created when missing); its ticker
and CIK become identifiers and its `nace_code`, `isic_code`, `gics_code` become classifications (`basis` `reported`,
`source` `legacy`). `securities.company_id` and `security_resolutions.company_id` (strings) are dropped and
`company_uuid` is renamed `company_id`. `legacy_companies` is dropped; `postgres_portfolio_store.py` reads companies
from the registry and `list_companies()` keeps its fields. The migration refuses (exit 1) rather than drop a row it
cannot match. Rows come in an amendment; one of them: the demo pack imported on `0009` upgrades and the app starts.

### Slice 2b (sketch): one company key, StewardIQ, votes, Transition (Alembic `0012`)

`stw_companies`, `stw_engagements`, `stw_contacts`, `stw_events`, `stw_evidence_suggestions`, `vote_meetings`,
`vote_items`, `vote_decisions`, `stw_programme_assessments`, `stw_selection_reviews`,
`stw_programme_lifecycle_events`, `stw_client_exceptions`, `company_inputs` and `assessment_issuer_scores` reference
`companies.id` in one `company_id uuid` column; string keys and duplicate `company_uuid` columns go, and old string
keys become `INTERNAL` identifiers so old links resolve. Vote meetings without a company are linked by ISIN. The
views `v_portfolio_issuer_risk_hotspots`, `v_voice_layer_a_external`, `v_voice_layer_a_internal_audit` are recreated.
`PUT /api/transition-projects/{pid}/companies/{ref}/inputs` keeps accepting `isin_<ISIN>` refs.

### Slice 3: MSCI World companies and financials from STRATA (no DDL)

**Extract.** `python backend/scripts/strata_extract.py <dataset.json> --out <file>` writes a JSON file in the same
shape as `dataset.json` holding only `generated_at`, `msci_world.constituents` (keys `isin`, `name`, `country`,
`weight_pct`, `sector`, `industry`, `nace21`, `sec_cik`, `ticker`, `live_company_id`, and `fin` without the valuation
keys `ev_b`, `ev_ebit`, `mkt_cap_b`, `pe_ratio`, `price_usd`, `chg_1y_pct`) and `companies[]` (keys `company_id`,
`totals.period_end`, `breakdowns`). The extract of the 2026-12-05 snapshot is committed to arp-demo-data as
`company-data/strata-msci-world.json`, so the bank needs no access to the STRATA repository. The slice 3 builder
runs the script and opens that arp-demo-data PR, linked from the v2 PR; it merges before the evaluator stage.

**Import.** `arp db companies import-strata --dataset <file>` reads an extract or a full `dataset.json` (valuation
keys are ignored either way) and, in one transaction:

1. Per constituent: without an `isin`, it counts as unmatched and is skipped. Else
   `companies.resolve(ids=[ISIN, and CIK when sec_cik occurs on only this constituent], name=name,
   allow_create=True, attrs={country, sector})`. When the ISIN and the (unshared) CIK name two different existing
   companies, the CIK company is merged into the ISIN company with `arp.db.companies.merge(session, keep=<ISIN
   company>, drop=<CIK company>)` inside a savepoint, the command prints `merged <drop id> into <keep id>
   (<isin>)`, and the constituent is imported into the ISIN company. If the merge raises a database error, the
   savepoint is rolled back, the command prints `could not merge <drop id> into <keep id> (<isin>); skipped`, and the
   constituent counts as unmatched and imports nothing. Any other resolution that names two existing companies counts
   as unmatched and imports nothing. (Amendment 1: the owner decided on 2026-12-06 that the 19 ISIN/CIK duplicate
   pairs in the demo registry are merged.) A new company gets `name`, `country` (as given, e.g.
   `United States`) and `sector`; an existing company's name, country and sector are not changed. A `TICKER`
   identifier is added when the constituent has a ticker, the company has no `TICKER` identifier yet, and no other
   company holds `TICKER:<ticker>`. Two constituents may resolve to the same company (share classes such as Alphabet A
   and C); the first in file order supplies its data, the later one is counted as matched and adds nothing.
2. Classifications, written with the slice 1 classify rules, `source` `strata_msci_world`; in addition, a current
   `strata_msci_world` row of the same company and scheme with a different code gets `valid_to` = today (an industry
   that changed in a newer snapshot replaces the old one): `GICS` = the 6-digit
   industry code whose label matches `industry` after normalising both (lower case; `&` and the word `and` removed;
   everything but letters and digits removed), `basis` `reported`; `NACE2.1` = `nace21`, `basis` `mapped`. An
   `industry` without a match counts as an unmapped GICS industry. The labels come from the reference CSV (unchanged:
   it holds these codes under their 2018 labels and its tests require unique codes) plus a new alias file
   `backend/arp/research/standards_mapping/sample_data/gics_2023_aliases.csv` (`code,label`), read only by
   `import-strata`, with the 8 GICS 2023 names STRATA uses: `203020 Passenger Airlines`, `203030 Marine Transportation`, `203040 Ground Transportation`,
   `251010 Automobile Components`, `255030 Broadline Retail`, `301010 Consumer Staples Distribution & Retail`,
   `303020 Personal Care Products`, `402010 Financial Services`.
3. Financials through the provider path. Three sources, created with `ensure_source(kind="file",
   licence="internal_only", id_scheme="ISIN")`: `strata_sec_xbrl` (name `STRATA SEC XBRL`) for `fin_tier`
   `tier2_sec_xbrl`, and `tier1_deep` with a `sec_cik`; `strata_esef_xbrl` (`STRATA ESEF XBRL`) for `tier1_deep`
   without a `sec_cik`; `strata_jrc` (`EU JRC R&D Scoreboard (via STRATA)`) for `tier2_ec_jrc_audited`. One
   `record_load` per source with `as_of` = the date of `generated_at` and `request` =
   `{"dataset_generated_at": ...}`, plus `"xbrl_concepts": {<isin>: <rev_tag>}` for the two XBRL sources (JRC tags are
   not XBRL concepts and are not recorded). The payload is `json.dumps([...], sort_keys=True)` of the source's
   constituent objects (valuation keys dropped) followed by their matching `companies[]` entries, in file order.
   Constituents whose `fin` is not imported (unmatched, shared CIK, later duplicate) are left out of the payload.
   Metrics (`metric_code`, `metric_name`; unit `USD million`, data type `number`): `revenue` `Revenue` (`rev_m`),
   `operating_income` `Operating income` (`op_m`), `capex` `Capex` (`capex_m`), `rnd` `R&D` (`rnd_m`),
   `free_cash_flow` `Free cash flow` (`fcf_m`), `net_debt` `Net debt` (`net_debt_m`), for `fin.fy` and each
   `history[].fy`; a `history` entry whose `fy` equals `fin.fy` is skipped, and a null or missing key gives no row.
   `period_end`: for a constituent whose `live_company_id` matches a deep company, `totals.period_end` for `fin.fy`
   and the same month and day in history years; otherwise as in Decision 5. `ingest_rows` and `_ingest` gain
   `field_definition: dict | None = None`, passed to `register_provider_field`, which gains `definition: dict | None =
   None` merged into the definition it writes; `import-strata` passes `{"group": "financials"}`.
4. Segments (deep companies only): each `breakdowns[]` entry with `metric` `revenue`, each item as a `revenue`
   observation of the constituent's source with `period_end` = `totals.period_end`, value = `value_usd` / 1,000,000,
   and `basis` = `<axis_kind>:<item name>`. `ProviderRow` gains `basis: str = ""`, passed through to the observation.

Prints `<c> companies (<new> new), <k> classifications, <o> observations, <u> unmatched, <g> unmapped gics`, where
`<c>` counts distinct registry companies matched or created, `<k>` classifications inserted or changed and `<o>` observations recorded. A
repeat run with the same file prints `0 new`, `0 classifications` and `0 observations` (every load is unchanged).

The provider metrics appear in the semantic layer as metrics `prov:strata_*:<code>` through the existing
`PostgresMetricSource`; nothing new is registered.

## Slices

| Slice | Content | Rows | Risk | Alembic |
|---|---|---|---|---|
| 1 | Two tables, `classify`, `show`, supply edges in Postgres | AC-1..AC-27, AC-51, AC-52 | high | 0009 |
| 2a | One key, portfolio side | amendment | high | 0010 |
| 2b | One key, StewardIQ, votes, Transition | amendment | high | 0012 |
| 3 | `strata_extract.py`, `import-strata` | AC-28..AC-50, AC-53..AC-61 | normal | – |
| 4 | Universe export, filings found for MSCI World, coverage report | amendment | normal | – |
| 5 | `enrich`: SIC, mapped codes, GLEIF parents, grounded STRATA edges | amendment | normal | – |
| 6 | Ledger API, Argus ledger on `company_facts` | amendment | normal | – |
| 7 | Ledger page (STRATA layout) | amendment | normal | – |

Order: 1 → 2a → 2b; 3 after 1; 4 and 5 after 3; 6 after 2b and 3; 7 after 6.

### Slices 4 to 7 (sketch)

- **4.** `arp db companies export-universe` writes the universe CSV that `arp discover run --universe` reads for the
  companies in a portfolio; the data prep runs discovery for `portfolio_msci_world` and the found documents go into
  the demo pack; `arp db companies filings-coverage` reports per country how many companies have an annual filing from
  the last 18 months and lists the rest.
- **5.** `arp db companies enrich`: SIC from SEC submissions for CIK holders; ISIC, NAICS and CPA mapped from NACE
  with the correspondence tables in arp-demo-data; GLEIF parents as `parent_of`; STRATA edges of the three accepted
  kinds whose snippet occurs (case- and whitespace-insensitive) in a stored filing of the source company, with the
  original-case passage as `quote` and `grounded` true.
- **6.** `GET /api/companies` gains filters (`q`, `nace`, `country`, `portfolio`) and the list columns of the STRATA
  company list (latest filing, revenue, top segment, capex and R&D with ratio). `GET
  /api/companies/{ref}/ledger?tab=<tab>` returns a head (name, ticker, sector, country, identifiers, classifications,
  parent, latest filing, latest revenue, capex, R&D with ratios) and one tab: `profile`, `activities`, `trends`,
  `finances`, `segments`, `relations`, `transition`, `stewardship`, `holdings`, `sources`. Every value carries its
  fiscal year, its source and the marks `mapped`, `simulated` or `pending_review`. `GET /api/argus/ledger/{company_id}`
  reads `company_facts` and returns the same rows as today.
- **7.** Page layout from the STRATA filings app's Company Explorer (screenshots in
  `docs/superpowers/specs/assets/company-ledger/`), in the graphite design: `#/companies` a filterable list with the
  company opening on the right at widths ≥ 1100 px; `#/companies/<ref>` a fixed head (name; ticker · sector · country
  · filing type and year; `Filing ↗`; revenue, capex, R&D with ratio) and the tabs `Profile & risks`,
  `Activities & themes`, `Trends`, `Finances`, `Segments`, `Group & supply chain`, `Transition`, `Stewardship`,
  `Holdings`, `Sources`. Every value opens the fact trail. `#/argus/ledger/<ticker>` redirects to the company's
  `Trends` tab. Differences to STRATA: no prices or valuations, no governance tab, no silence audit, a source on every
  value, the fiscal year on every value.

## Acceptance

Fixtures. "Company A": a registry company named `Alpha Supply Inc` with identifiers `ISIN:US0000000001` and
`TICKER:AAA`. "Company B": `Beta Parts GmbH` with `ISIN:DE0000000002` and `TICKER:BBB`. "The STRATA fixture": a JSON
file in `dataset.json` shape with `generated_at` `2026-12-05T08:24:49Z` and four constituents:

- `Alpha Supply Inc`: ISIN `US0000000001`, `sec_cik` `0000000001`, ticker `AAA`, country `United States`, sector
  `Materials`, industry `Chemicals`, nace21 `20.11`, `fin`: `fin_tier` `tier2_sec_xbrl`, `fy` 2025, `rev_m` 1000,
  `capex_m` 100, `rnd_m` 50, `rev_tag` `us-gaap:Revenues`, `ev_ebit` 12, `mkt_cap_b` 5, `price_usd` 40, `history`
  `[{"fy": 2024, "rev_m": 900}]`; no `op_m`, `fcf_m`, `net_debt_m`.
- `Delta Werke AG`: ISIN `DE0000000004`, no `sec_cik`, ticker `DLT`, country `Germany`, sector `Industrials`, industry
  `Electrical Equipment`, nace21 `27.11`, `live_company_id` `ESEF:DLT`, `fin`: `fin_tier` `tier1_deep`, `fy` 2025,
  `rev_m` 400, no other keys, no history. `companies[]` holds `ESEF:DLT` with `totals.period_end` `2025-09-30` and one
  breakdown `{metric: revenue, axis_kind: segment, items: [{name: Grid, value_usd: 300000000}, {name: Drives,
  value_usd: 100000000}]}`.
- `Epsilon SE`: ISIN `FR0000000005`, no `sec_cik` or ticker, country `France`, sector `Industrials`, industry
  `Widget Making` (no GICS match), no nace21, `fin`: `fin_tier` `tier2_ec_jrc_audited`, `fy` 2024, `rev_m` 500.
- `Zeta Ltd`: no ISIN, `fin`: `fin_tier` `tier2_ec_jrc_audited`, `fy` 2024, `rev_m` 70.

"The shared-CIK fixture": the STRATA fixture plus a fifth constituent `Alpha Twin Corp`: ISIN `US0000000009`,
`sec_cik` `0000000001`, ticker `AAA`, country `United States`, sector `Materials`, industry `Chemicals`, nace21
`20.11`, `fin`: `fin_tier` `tier2_sec_xbrl`, `fy` 2025, `rev_m` 1000.

Expected import counts: companies Alpha, Delta, Epsilon (Zeta unmatched); classifications GICS and NACE for Alpha and
Delta (4); observations Alpha 4 (revenue 2025, revenue 2024, capex, rnd), Delta 3 (revenue, Grid, Drives), Epsilon 1.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | a database at `0008_theme_graph` | `arp db upgrade` | exit 0; `arp db current` prints `0009_company_class_relations` | holdout |
| AC-2 | AC-1 done | list tables in `information_schema.tables` | `company_classifications` and `company_relations` exist | holdout |
| AC-3 | company A | `arp db companies classify --csv` with rows `TICKER:AAA,NACE2.1,20.11,60,reported,csv` and `ISIN:US0000000001,GICS,151010,,reported,csv` | exit 0, prints `2 rows, 2 new, 0 changed` | holdout |
| AC-4 | AC-3 done | `arp db companies show TICKER:AAA` | prints exactly three lines: `Alpha Supply Inc`, `GICS 151010 -% reported (csv)`, `NACE2.1 20.11 60% reported (csv)` | holdout |
| AC-5 | AC-3 done | the same CSV again | prints `2 rows, 0 new, 0 changed` | holdout |
| AC-6 | AC-3 done | CSV with one row `TICKER:AAA,NACE2.1,20.11,40,reported,csv` | prints `1 rows, 0 new, 1 changed` | holdout |
| AC-7 | AC-6 done | `arp db companies show TICKER:AAA` | contains the line `NACE2.1 20.11 40% reported (csv)` and no line containing `60%` | holdout |
| AC-8 | AC-6 done | read `company_classifications` for A, scheme `NACE2.1` | two rows: share 60 with `valid_to` = today, share 40 with `valid_to` null | holdout |
| AC-9 | company A, no classifications | CSV: row 1 `TICKER:AAA,GICS,151010,,reported,csv`, row 2 `TICKER:AAA,XYZ,1,,reported,csv` | exit 1, prints `row 2: unknown scheme XYZ` | holdout |
| AC-10 | AC-9 done | read `company_classifications` for A | no rows | holdout |
| AC-11 | company A | CSV row `TICKER:ZZZ,GICS,151010,,reported,csv` | exit 1, prints `row 1: unknown company TICKER:ZZZ` | holdout |
| AC-12 | company A | CSV row `TICKER:AAA,GICS,151010,120,reported,csv` | exit 1, prints `row 1: share_pct must be greater than 0 and at most 100` | holdout |
| AC-13 | company A | CSV row `TICKER:AAA,GICS,151010,,guessed,csv` | exit 1, prints `row 1: unknown basis guessed` | holdout |
| AC-14 | company A | CSV rows `TICKER:AAA,GICS,151010,,reported,csv` and `ISIN:US0000000001,GICS,151010,,reported,csv` | exit 1, prints `row 2: duplicate GICS 151010` | holdout |
| AC-15 | companies A and B, the CLI run with `ARP_NEO4J_URI` set to empty | `arp theme edges import --csv` with one row: supplier_key `TICKER:AAA`, customer_key `TICKER:BBB`, revenue_share `0.25`, source_doc `doc1`, source_passage `We supply B.`, effective_date `2025-01-01`, published_at `2025-03-01` | exit 0, prints `1 rows, 1 new` | holdout |
| AC-16 | AC-15 done | `arp db companies show TICKER:AAA` | contains the line `supplier_of Beta Parts GmbH (csv)` | holdout |
| AC-17 | AC-15 done | `arp db companies show TICKER:BBB` | contains the line `<- supplier_of Alpha Supply Inc (csv)` | holdout |
| AC-18 | AC-15 done | the same file again | prints `1 rows, 0 new` | holdout |
| AC-19 | AC-15 done | the same file with revenue_share `0.3` | exit 1, prints `row 1: an edge with this supplier, customer, effective_date and published_at is already stored with different values` | holdout |
| AC-20 | companies A and B | edge file as AC-15 but customer_key `TICKER:QQQ` | exit 1, prints `row 1: unknown company TICKER:QQQ` | holdout |
| AC-21 | AC-20 done | count rows in `company_relations` | 0 | holdout |
| AC-22 | companies A and B | edge file as AC-15 but revenue_share `1.5` | exit 1, prints `row 1: revenue_share must be greater than 0 and at most 1` | holdout |
| AC-23 | company A | edge file as AC-15 but customer_key `ISIN:US0000000001` | exit 1, prints `row 1: a company cannot supply itself` | holdout |
| AC-24 | AC-15 done; a finished theme run whose companies are A and B, given by ISIN only (no `entity_id`), with theme matches of verdict `include`: A revenue share 0, B revenue share 0.8 (revenue source `reported`); default layer settings (decay 0.85) | `GET /api/themes/runs/{run_id}/layers?as_of=2025-06-01` | HTTP 200; A's row has `l2` 0.17 and `l2_via` `[<A's id>, <B's id>]` | holdout |
| AC-25 | as AC-24 | `GET /api/themes/runs/{run_id}/layers?as_of=2025-02-01` | HTTP 200; A's row has `l2` null (the edge is not yet published) | holdout |
| AC-26 | settings with `neo4j_uri` empty, the app built in-process with the app factory | `POST /api/semantic/query/describe-ontology` with body `{}` | HTTP 200; the relation kind `SUPPLIES_TO` has `unavailable_reason` null | unit |
| AC-27 | AC-15 done, the holdout app as started (its Neo4j graph, if any, holds no edges) | `POST /api/semantic/query/traverse-relations` with `{"start_ids": ["<A's id>"], "relations": ["SUPPLIES_TO"], "as_of": "2025-06-01"}` | HTTP 200; `relations.SUPPLIES_TO.available` true and exactly one edge, `source` A's id, `target` B's id, `attributes.revenue_share` 0.25 | holdout |
| AC-28 | empty registry, the STRATA fixture | `arp db companies import-strata --dataset <fixture>` | exit 0, prints `3 companies (3 new), 4 classifications, 8 observations, 1 unmatched, 1 unmapped gics` | holdout |
| AC-29 | AC-28 done | the same command again | prints `3 companies (0 new), 0 classifications, 0 observations, 1 unmatched, 1 unmapped gics` | holdout |
| AC-30 | AC-28 done | `arp db companies show ISIN:US0000000001` | prints exactly three lines: `Alpha Supply Inc`, `GICS 151010 -% reported (strata_msci_world)`, `NACE2.1 20.11 -% mapped (strata_msci_world)` | holdout |
| AC-31 | AC-28 done | `arp db companies show ISIN:DE0000000004` | contains the line `GICS 201040 -% reported (strata_msci_world)` | holdout |
| AC-32 | AC-28 done | `GET /api/companies/ISIN:US0000000001/facts` | HTTP 200; exactly 4 facts: `prov:strata_sec_xbrl:revenue` 1000 period_end 2025-12-31, `prov:strata_sec_xbrl:revenue` 900 period_end 2024-12-31, `prov:strata_sec_xbrl:capex` 100 period_end 2025-12-31, `prov:strata_sec_xbrl:rnd` 50 period_end 2025-12-31; all with `source_kind` `provider` | holdout |
| AC-33 | AC-28 done | `GET /api/companies/ISIN:DE0000000004/facts` | exactly 3 facts, all `prov:strata_esef_xbrl:revenue` with period_end 2025-09-30: 400 with basis empty, 300 with basis `segment:Grid`, 100 with basis `segment:Drives` | holdout |
| AC-34 | AC-28 done | `GET /api/companies/ISIN:FR0000000005/facts` | exactly 1 fact: `prov:strata_jrc:revenue` 500, period_end 2024-12-31 | holdout |
| AC-35 | AC-28 done | read `data_sources` | rows `strata_sec_xbrl` (`STRATA SEC XBRL`), `strata_esef_xbrl` (`STRATA ESEF XBRL`), `strata_jrc` (`EU JRC R&D Scoreboard (via STRATA)`), each with kind `file` and licence `internal_only` | holdout |
| AC-36 | AC-28 done | read the latest `source_loads` row of `strata_sec_xbrl` | `as_of` 2026-12-05; `request.xbrl_concepts` equals `{"US0000000001": "us-gaap:Revenues"}` | holdout |
| AC-37 | AC-28 done | list every `field_id` in `fields` starting with `prov:strata_` | none ends with `ev_b`, `ev_ebit`, `mkt_cap_b`, `pe_ratio`, `price_usd` or `chg_1y_pct` | holdout |
| AC-38 | AC-28 done | read company Alpha's row in `companies` | `name` `Alpha Supply Inc`, `country` `United States`, `sector` `Materials` | holdout |
| AC-39 | AC-28 done | `arp db companies show TICKER:AAA`, then `show CIK:0000000001` | both print `Alpha Supply Inc` on line 1 | holdout |
| AC-40 | company A registered with country `USA` and sector `Chemicals` before the import | `import-strata` with the fixture | prints `3 companies (2 new), 4 classifications, 8 observations, 1 unmatched, 1 unmapped gics` | holdout |
| AC-41 | AC-40 done | read company A's row in `companies` | country `USA`, sector `Chemicals` | holdout |
| AC-42 | company X `Alpha X Corp` with `ISIN:US0000000001` and another company Y `Alpha Y Corp` with `CIK:0000000001`, both registered before the import | `import-strata` with the fixture | prints exactly two lines: `merged <Y's id> into <X's id> (US0000000001)`, then `3 companies (2 new), 4 classifications, 8 observations, 1 unmatched, 1 unmapped gics` | holdout |
| AC-43 | AC-42 done | `GET /api/companies/ISIN:US0000000001/facts` | exactly the 4 `prov:strata_sec_xbrl` facts listed in AC-32 | holdout |
| AC-59 | AC-42 done | `arp db companies show CIK:0000000001` | prints `Alpha X Corp` on line 1 | holdout |
| AC-60 | X and Y as in AC-42, plus a current relation `X supplier_of Y` (so the merge would make it self-referencing) | `import-strata` with the fixture | prints exactly two lines: `could not merge <Y's id> into <X's id> (US0000000001); skipped`, then `2 companies (2 new), 2 classifications, 4 observations, 2 unmatched, 1 unmapped gics` | holdout |
| AC-61 | AC-60 done | `GET /api/companies/ISIN:US0000000001/facts` | no fact whose `field_id` starts with `prov:strata_` | holdout |
| AC-44 | company A with one approved extraction fact on a field F that is not a `prov:` field | `import-strata` with the fixture, then `GET /api/companies/TICKER:AAA/facts?field_id=<F>` | the same `fact_id` and value as before the import | holdout |
| AC-45 | the STRATA repository's `output/dataset.json` of 2026-12-05 at the path in env `ARP_STRATA_DATASET` (the test is skipped with that message when unset) | `python backend/scripts/strata_extract.py $ARP_STRATA_DATASET --out x.json` | exit 0; `x.json` has 1,200 constituents and no constituent's `fin` has a key `ev_b`, `ev_ebit`, `mkt_cap_b`, `pe_ratio`, `price_usd` or `chg_1y_pct` | unit |
| AC-46 | the GICS reference CSV and the alias file | match the 72 industry names listed in the test (copied from the snapshot) with the step 2 rule | every name gets a 6-digit code | unit |
| AC-47 | the e2e stack with the demo pack imported (`scripts/demo_pack.py import`), then `arp-demo-data/company-data/strata-msci-world.json` | `arp db companies import-strata --dataset` that file | exit 0 and the first number printed (companies) is at least 1,190 | evaluator |
| AC-48 | AC-47 done | read the output line of AC-47 | it ends with `0 unmapped gics` | evaluator |
| AC-49 | AC-47 done | `GET /api/companies/ISIN:US0378331005/facts?field_id=prov:strata_sec_xbrl:revenue` | facts for at least 3 different `period_end` years | evaluator |
| AC-50 | the code after slices 1 and 3 | a test searches `backend/arp/**/*.py` for `CompanyFact(`, `insert(CompanyFact`, `update(CompanyFact`, `insert(m.CompanyFact` and `update(m.CompanyFact` | ignoring the class definition `class CompanyFact(` in `backend/arp/db/models.py`, the only matching file is `backend/arp/db/observations.py` | unit |
| AC-51 | the code after slice 1 | `python3 .github/scripts/arch_guard.py --strict` | exit 0 | unit |
| AC-52 | the code after slice 1 | `alembic heads` in `backend/` | prints exactly one line, `0009_company_class_relations (head)` | unit |
| AC-53 | AC-28 done | read the latest `field_definitions` row of `prov:strata_sec_xbrl:revenue` | its `definition.group` is `financials` | holdout |
| AC-54 | empty registry, the shared-CIK fixture | `arp db companies import-strata --dataset <fixture>` | exit 0, prints `4 companies (4 new), 6 classifications, 4 observations, 1 unmatched, 1 unmapped gics` | holdout |
| AC-55 | AC-54 done | `arp db companies show CIK:0000000001` | exit 1, prints `unknown company CIK:0000000001` | holdout |
| AC-56 | AC-54 done | `GET /api/companies/ISIN:US0000000001/facts`, then the same for `ISIN:US0000000009` | both return no fact whose `field_id` starts with `prov:strata_` | holdout |
| AC-57 | AC-54 done | `arp db companies show TICKER:AAA` | prints `Alpha Supply Inc` on line 1 (the twin did not take the ticker, and the import did not fail) | holdout |
| AC-58 | AC-28 done; the fixture changed only in Alpha's industry, now `Construction Materials` | `import-strata` with the changed fixture, then `arp db companies show ISIN:US0000000001` | the output contains `GICS 151020 -% reported (strata_msci_world)` and no line containing `151010` | holdout |

Must not change: AC-19 and AC-22 (edge import checks and messages), AC-24 and AC-27 (exposure layers and R&D Lab
traversal give what they gave with Neo4j), AC-41 and AC-44 (existing company data), AC-50 (single writer). Slices 2a, 2b and 4 to 7 add their own rows in amendments.
