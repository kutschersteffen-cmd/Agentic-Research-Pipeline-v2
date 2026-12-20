# Green bonds: bond register, framework and impact report extraction, assessment, portfolio impact report

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic round 1 findings fixed)
Slug: `green-bonds`
Risk: slice 1 `risk:high` (new tables, Alembic), slices 2–4 `risk:normal`
Size: `L`, four slices, one PR each, in order 1 → 2 → 3 → 4. PRs say `Spec: green-bonds` and list `Rows: AC-…`.
Plan: stream 3 of https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j (MVP from March 2027).
Domain: `data_hub`. Backend code under `backend/arp/domains/data_hub/bonds/` (no new top-level package), CLI
`arp bonds …` in `arp/cli/bonds.py`, router `arp/api/routers/bonds.py`, frontend in `frontend/src/features/data_hub/`.

## Summary

For portfolio managers and ESG analysts who today buy green bond impact data and assessments from vendors. ARP has no
bond entity yet. This spec adds labelled bonds under registry issuers, extracts the use-of-proceeds and impact figures
from the issuer's framework, second-party opinion (SPO), allocation and impact reports, grades each green bond against
the four ICMA Green Bond Principles pillars, and produces a pro-rata impact report per portfolio. The company page
shows an issuer's bonds; `GET /api/bonds/impact` and its CSV feed the portfolio report.

## Basis

- Registry issuers: `companies` (UUID `id`, `arp/db/models.py::Company`) with `company_identifiers` (`scheme`, `value`,
  `valid_to`; unique active `(scheme, value)`). Not `legacy_companies`.
- Instruments: `securities` (`security_id`, `isin`, `currency`, `company_uuid`) and `holdings` (`portfolio_id`,
  `as_of_date`, `isin`, `market_value_eur`, …) in `arp/db/postgres_models.py`. A holding is linked to a bond by
  `holdings.isin = bonds.isin`; `bonds` does not reference `securities` (a bond can exist before any portfolio holds it).
- Document types: `arp/schemas/common.py::DocType` (9 values). Existing green preset `arp/presets/green.py`
  (`sch_green_lowcarbon`, `FRAMEWORKS` incl. `icma_gbp`, `climate_bonds`).
- Company page: `#/companies/<ref>` (`frontend/src/features/data_hub/companies/CompanyPage.tsx`, tabs Overview,
  Data and documents, Transition, Stewardship).
- The publish layer is not used in this spec: bond figures stay in the bond tables (publishing them is a later spec).

## Decisions taken (defaults)

1. **Table `bonds`**: `isin` TEXT primary key, `issuer_company_id` UUID NOT NULL FK → `companies.id`, `label`
   (`green` | `social` | `sustainability` | `sustainability_linked`), `issue_date` DATE, `maturity` DATE,
   `amount` NUMERIC, `currency` TEXT (ISO 4217), `framework_doc_id` TEXT NULL, `created_at`.
2. **CSV load** `arp bonds load <file>`: header exactly `isin,issuer_isin,label,issue_date,maturity,amount,currency`.
   The issuer is the company with an active `company_identifiers` row `scheme='ISIN'`, `value=issuer_isin`. Rows with
   an unknown issuer are skipped with the stdout line `skipped <isin>: unknown issuer`; a row whose `isin` already
   exists is left unchanged. The last stdout line is `<n> added, <m> skipped`. Exit 0 unless the header is wrong
   (exit 2, stderr `bad header: expected isin,issuer_isin,label,issue_date,maturity,amount,currency`).
3. **Document types**: `DocType` gains `GREEN_BOND_FRAMEWORK = "green_bond_framework"`,
   `SECOND_PARTY_OPINION = "second_party_opinion"`, `ALLOCATION_REPORT = "allocation_report"`,
   `IMPACT_REPORT = "impact_report"`. Documents link to bonds through table `bond_documents` (`isin`, `doc_id`,
   `doc_type`), set by `POST /api/bonds/{isin}/documents {"doc_id": …}` (analyst role). Linking a
   `green_bond_framework` document also sets `bonds.framework_doc_id`.
4. **Preset `sch_green_bond_impact`** in `arp/domains/data_hub/bonds/preset.py`, registered in
   `arp/presets/registry.py::PRESETS`. Fields (all `required=False`):

   | field_id | data type | unit |
   |---|---|---|
   | ghg_avoided_tco2e | number | tCO2e |
   | renewable_capacity_mw | number | MW |
   | renewable_generation_mwh | number | MWh |
   | energy_saved_mwh | number | MWh |
   | allocated_amount | currency_amount | bond currency |
   | unallocated_amount | currency_amount | bond currency |
   | eligible_categories | list of text | — |
   | reporting_period_end | date | — |

   Extracted figures of an impact or allocation report are stored per bond and report in table `bond_impact`
   (`isin`, `doc_id`, `field_id`, `value`, `unit`, `page`, `reporting_period_end`). The latest report for a bond is the
   one with the greatest `reporting_period_end`.
5. **Assessment** applies to `label = green` only. `POST /api/bonds/{isin}/assess` (analyst role) runs one LLM call
   per ICMA pillar (`use_of_proceeds`, `evaluation_and_selection`, `management_of_proceeds`, `reporting`) over the
   linked framework, SPO and reports, and stores each verdict in `bond_assessments` (`isin`, `pillar`, `verdict` in
   `aligned` | `partly` | `not_aligned`, `reason` TEXT, `doc_id`, `page`, `assessed_at`). A re-assessment replaces the
   four rows of that bond; there is no status column and no history in this spec.
   **Grade** is computed on read from the stored verdicts, counting only `aligned` (`partly` counts as not aligned):
   4 → `A`, 3 → `B`, ≤ 2 → `C`. A bond without four stored verdicts, or with a label other than `green`, has grade
   `–`. `GET /api/bonds/{isin}/assessment` returns `{"grade": …, "pillars": [{"pillar", "verdict", "reason",
   "citation": {"doc_id", "page"}}]}`.
6. **Portfolio impact** `GET /api/bonds/impact?portfolio=<id>`: holdings of the portfolio's latest `as_of_date` whose
   `isin` is a bond. Per indicator (the four number fields of decision 4): Σ (`market_value_eur` / bond amount in EUR ×
   indicator of the bond's latest impact report). Bond amount in EUR = `amount` × the holding row's `fx_rate_to_eur`
   when the bond currency differs from EUR, else `amount`. Response `{"as_of_date", "indicators": {<field_id>: float},
   "bonds": [{"isin", "holding_value_eur", "share", "grade"}], "missing": [<isin>, …]}`; a held bond with no impact
   report is in `missing` and adds 0. Unknown portfolio → `404`.
7. **Impact export** `GET /api/bonds/impact.csv?portfolio=<id>`: `text/csv`, header exactly
   `isin,holding_value_eur,share,ghg_avoided_tco2e,renewable_capacity_mw,renewable_generation_mwh,energy_saved_mwh,grade,missing`,
   one row per held bond (`share` = holding value / bond amount, 6 dp; indicators are the attributed values;
   `missing` = `true` | `false`).
8. **Report status** per bond in `GET /api/bonds?issuer=<company ref>` (`[{isin, label, amount, currency, grade,
   report_status}]`): `report overdue` when the latest impact report's `reporting_period_end` is more than 15 months
   before today; `ok` when 15 months or fewer; `no report` when the bond has no impact report.
9. **Company page**: the Overview tab gains a "Bonds" section, shown only when the company has bonds, with columns
   ISIN, Label, Amount (with currency), Grade, Report.

## Slices

1. Tables `bonds`, `bond_documents`, `bond_impact`, `bond_assessments` (one Alembic revision) + `arp bonds load` +
   `GET /api/bonds?issuer=` + Bonds section on the company page (decisions 1, 2, 8, 9).
2. Document types, document link, preset and impact storage (decisions 3, 4).
3. Assessment (decision 5).
4. Portfolio impact endpoint and CSV (decisions 6, 7).

## Non-goals

- Bond pricing, EU Green Bond Standard verification (later).
- KPIs and assessment for social, sustainability and sustainability-linked bonds: they load and list, grade `–`.
- Publishing bond figures to the publish layer, assessment history.

Must not change: the nine existing `DocType` values and `sch_green_lowcarbon` (rows AC-20, AC-21).

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | registry company with active identifier ISIN `DE0007037129`; CSV with the decision 2 header and 2 bonds of issuer_isin `DE0007037129` | `arp bonds load f.csv` | exit 0; `SELECT count(*) FROM bonds` = 2; last stdout line `2 added, 0 skipped` | holdout |
| AC-1b | after AC-1 | `arp bonds load f.csv` again | exit 0; count still 2; last stdout line `0 added, 0 skipped` | holdout |
| AC-2 | CSV with one bond of a known issuer and one bond `XS0000000001` with issuer_isin `XX0000000000` (unknown) | `arp bonds load` | exit 0; 1 row in `bonds`; stdout contains `skipped XS0000000001: unknown issuer` | holdout |
| AC-3 | DB on the previous head | `arp db upgrade` | tables `bonds`, `bond_documents`, `bond_impact`, `bond_assessments` exist; `bonds.isin` is the primary key | unit |
| AC-3b | after AC-3 | `arp db upgrade` again | exit 0; `arp db current` prints the same revision | unit |
| AC-4 | stand-in impact report whose page 3 states 12,000 tCO2e avoided, linked to bond B | extraction with `sch_green_bond_impact` (stand-in model) | `bond_impact` row for B: `field_id` `ghg_avoided_tco2e`, value 12000, unit `tCO2e`, page 3 | unit |
| AC-5 | bond B (label green) with stored verdicts `aligned` × 4 | `GET /api/bonds/B/assessment` | `grade == "A"` | holdout |
| AC-6 | verdicts `aligned` × 2, `not_aligned` × 2 | same | `grade == "C"` | holdout |
| AC-7 | portfolio P, latest `as_of_date`, holding `isin` = bond B with `market_value_eur` 10,000,000; B amount 500,000,000 EUR; B's latest impact report has `ghg_avoided_tco2e` 50000 | `GET /api/bonds/impact?portfolio=P` | `200`; `indicators.ghg_avoided_tco2e == 1000.0` | holdout |
| AC-8 | as AC-7 plus a held bond C with no impact report | same | `missing == ["C"]`; `indicators.ghg_avoided_tco2e == 1000.0` | holdout |
| AC-9 | bond B whose latest impact report has `reporting_period_end` = today − 16 months | `GET /api/bonds?issuer=<issuer ref>` | B's `report_status == "report overdue"` | holdout |
| AC-10 | as AC-1, company page `#/companies/<ref>` | open the Overview tab | a "Bonds" section lists 2 rows with ISIN, Label, Amount with currency, Grade `–`, Report `no report` | evaluator |
| AC-11 | bond B (label green) with stored verdicts `aligned` × 3, `not_aligned` × 1 | `GET /api/bonds/B/assessment` | `grade == "B"` | holdout |
| AC-12 | verdicts `aligned` × 3, `partly` × 1 | same | `grade == "B"` | holdout |
| AC-13 | bond B with only 3 stored verdicts | same | `grade == "–"` | holdout |
| AC-14 | bond S with label `sustainability_linked` | `POST /api/bonds/S/assess` | `409`, detail `assessment covers green bonds only`; `GET /api/bonds/S/assessment` gives `grade == "–"` | holdout |
| AC-15 | bond B, framework, SPO and impact report linked; stand-in model answers a verdict per pillar | `POST /api/bonds/B/assess` then `GET /api/bonds/B/assessment` | 4 pillars, each with a non-empty `reason` and a `citation` with `doc_id` and `page` | unit |
| AC-16 | the golden set for green bond pillars and impact fields | `arp golden-set precision --schema sch_green_bond_impact --cases tests/golden/green_bonds/cases.json --documents-dir tests/golden/green_bonds/docs --min-precision 0.9` | exit 0 | golden |
| AC-17 | a document `D` stored with `doc_type` `green_bond_framework` | `POST /api/bonds/B/documents {"doc_id": "D"}` | `201`; `bonds.framework_doc_id` of B = `D` | holdout |
| AC-17b | a stored document of each new type | `GET` of the document | `doc_type` is exactly `green_bond_framework`, `second_party_opinion`, `allocation_report` or `impact_report` | holdout |
| AC-18 | as AC-8 | `GET /api/bonds/impact.csv?portfolio=P` | `200`; `Content-Type` starts with `text/csv`; first line exactly the decision 7 header; row for B with `share` `0.020000`, `ghg_avoided_tco2e` `1000.0`, `missing` `false`; row for C with `missing` `true` | holdout |
| AC-19 | latest impact report `reporting_period_end` = today − 14 months | `GET /api/bonds?issuer=<ref>` | `report_status == "ok"` | holdout |
| AC-19b | bond without impact report | same | `report_status == "no report"` | holdout |
| AC-20 | must not change | `[d.value for d in DocType]` | starts with the nine values of main `c729b26` in their order: `10-K`, `DEF-14A`, `sustainability_report`, `earnings_transcript`, `investor_presentation`, `product_page`, `research_paper`, `transition_plan`, `other` | unit |
| AC-21 | must not change | `GET /api/extraction/presets/sch_green_lowcarbon` | same field ids in the same order as on main `c729b26` | holdout |
| AC-22 | registry company with active ISIN `DE0007037129` and 2 loaded bonds, the e2e app | open `#/companies/<ref>`, read the Bonds section, reload the page | before and after the reload the Bonds section shows the 2 ISINs | holdout |
| AC-23 | unknown portfolio `nope` | `GET /api/bonds/impact?portfolio=nope` | `404` | holdout |
| AC-24 | CSV with header `isin,label` | `arp bonds load` | exit 2; stderr `bad header: expected isin,issuer_isin,label,issue_date,maturity,amount,currency` | unit |
