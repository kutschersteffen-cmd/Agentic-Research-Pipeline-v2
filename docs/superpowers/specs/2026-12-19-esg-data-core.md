# ESG data core: PAI package, own estimates, controversies, involvement screens

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic round 1 findings fixed)
Slug: `esg-data-core`
Risk: slices 1–2 `risk:normal`, slice 3 `risk:high` (new tables, Alembic), slice 4 `risk:normal`
Size: `L`, four slices, in order 1 → 2 → 3 → 4. PRs say `Spec: esg-data-core` and list `Rows: AC-…`.
Plan: stream 2 of https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j.
Depends on: `docs/superpowers/specs/2026-12-19-wave1-foundation.md` slice 3 (`known_at`) only for AC-23. Until that
merges, slice 4 accepts `known_at` and ignores it (AC-23 is then owed).

## Summary

For portfolio managers and ESG analysts who today buy MSCI and other vendor ESG data (decision Q4 2027): ARP
produces the SFDR principal adverse impact (PAI) indicators and business-involvement flags per issuer from reported
data, fills emission gaps with its own sector models (owner card 2026-12-19 23:31: own estimates, clearly flagged),
derives the UNGC flag from analyst controversy notes, and aggregates all of it per portfolio as the SFDR PAI
statement needs it.

## Basis

- Presets: `arp/presets/registry.py::PRESETS`, keyed by schema id (`sch_green_lowcarbon`, `sch_eu_taxonomy`,
  `transition_plan_indicators`, `sch_transition_capex`, `sch_transition_plan_actions`, `sch_transition_delivery_kpis`).
  API `GET /api/extraction/presets`, `GET /api/extraction/presets/{id}`, `POST /api/extraction/presets/{id}/install`
  (`arp/api/routers/extraction.py`).
- Existing climate fields: `arp/portfolio/climate/schemas.py` (`sch_climate_core_v1`: `climate_scope1_tco2e`,
  `climate_scope2_tco2e`, `climate_scope3_tco2e`, `climate_carbon_intensity`, `climate_evic_eur_m`,
  `climate_revenue_eur_m`, `climate_green_revenue_pct`); PCAF metric `evic_weighted` in `arp/platform/semantic/metrics.py`.
- Facts: `company_facts` (`arp/db/models.py::CompanyFact`, one current row per company, field, period, basis).
- Company page `#/companies/<ref>/data` ("Data and documents" tab, `features/data_hub/companies`).
- Provider benchmark (#519/#521/#533/#576) and `settings.esg_api_base_url` stay as they are (parity only).

## Decisions taken (defaults)

1. **Preset `sch_pai_core`** in `arp/presets/pai_core.py`, registered in `PRESETS`. 16 issuer-level fields, in this
   order: `pai_1_scope1`, `pai_1_scope2_location`, `pai_1_scope2_market`, `pai_1_scope3`, `pai_3_ghg_intensity`,
   `pai_4_fossil_exposure`, `pai_5_nonrenewable_share`, `pai_6_energy_intensity`, `pai_7_biodiversity`,
   `pai_8_water_emissions`, `pai_9_hazardous_waste`, `pai_10_ungc_violations`, `pai_11_ungc_processes`,
   `pai_12_gender_pay_gap`, `pai_13_board_gender`, `pai_14_controversial_weapons`. PAI 1 total and PAI 2 (carbon
   footprint) are portfolio-level and computed by decision 4, not stored per issuer. Scope 2 location and market are
   two fields; neither is derived from the other.
2. **Separate from `sch_climate_core_v1`.** `pai_1_scope*` are new fields beside `climate_scope*`; the climate schema is
   unchanged. EVIC is read from `climate_evic_eur_m`, revenue from `climate_revenue_eur_m`.
3. **XBRL tags** (ESRS set 1 taxonomy, `esrs:` prefix): `pai_1_scope1` → `esrs:GrossScope1GreenhouseGasEmissions`,
   `pai_1_scope2_location` → `esrs:GrossLocationBasedScope2GreenhouseGasEmissions`, `pai_1_scope2_market` →
   `esrs:GrossMarketBasedScope2GreenhouseGasEmissions`, `pai_1_scope3` → `esrs:GrossScope3GreenhouseGasEmissions`.
   Other fields have no tags.
4. **Portfolio aggregation** `GET /api/esg/pai?portfolio=<id>&as_of=<YYYY-MM-DD>&known_at=<YYYY-MM-DD>` (latest holdings
   snapshot on or before `as_of`, default today), formula per SFDR RTS Annex I:
   - attribution, Σ (holding value / EVIC × issuer value): PAI 1 (each scope and the total `pai_1_total`);
   - PAI 2 = `pai_1_total` / portfolio value in €m;
   - weighted average by holding value: PAI 3, 5, 6, 12, 13;
   - share of investments (Σ holding value where the flag is true / portfolio value × 100): PAI 4, 10, 11, 14;
   - weighted average per €m invested of the issuer value / revenue: PAI 7, 8, 9 (reported only).
   Holding value is `market_value_eur`. Each indicator returns `value`, `coverage_reported_pct`,
   `coverage_estimated_pct`, both **value-weighted** over the whole portfolio (holdings with no value count in the
   denominator). `GET /api/esg/pai.csv` takes the same query and returns header
   `indicator,value,coverage_reported_pct,coverage_estimated_pct`, one line per indicator in decision 1 order with
   `pai_1_total` and `pai_2_carbon_footprint` after `pai_1_scope3`.
5. **Estimates** live in table `esg_estimates(id, company_id, field_id, period_end, value, unit, model_id, peer_count,
   input_fact_ids JSONB, created_at)`, never in `company_facts`. Code in `arp/domains/data_hub/esg/`. Model v1
   `sector_median_v1`: median of reported peer intensities per €m revenue in the issuer's NACE 2-digit sector for the
   same `period_end` (for an even count, the mean of the two middle values), times the issuer's revenue; needs ≥ 5
   reported peers. `arp esg estimate --field <id> [--period 2025-12-31]` accepts only `pai_1_scope1`,
   `pai_1_scope2_location`, `pai_1_scope2_market`, `pai_1_scope3`; any other field exits 2 with `field <id> has no
   estimate model`. A re-run replaces the issuer's estimate row (one row per company, field, period). When a reported
   fact exists, no estimate is written and an existing estimate is deleted. Exit code 0 when it ran.
6. **Reads with basis.** `GET /api/esg/issuers/{ref}/pai?period_end=<date>` returns per field `{value, unit, basis}`,
   `basis` `reported` (from `company_facts`) or `estimated` (from `esg_estimates`, with `model_id` and `peer_count`).
   Reported always wins.
7. **Involvement fields** in the same preset module, schema `sch_business_involvement`: `thermal_coal_revenue_pct`,
   `oil_gas_revenue_pct`, `tobacco_revenue_pct` (percent, 0–100), `controversial_weapons` (bool). Screen
   `GET /api/esg/screens?portfolio=<id>` with thresholds from the portfolio's settings document
   (`app_documents`, keys `thermal_coal_revenue_pct_max`, `oil_gas_revenue_pct_max`, `tobacco_revenue_pct_max`,
   defaults 5, 10, 5; `controversial_weapons` always breaches). It returns `[{company_id, field_id, value, threshold,
   status: "breach"}]`; a value equal to the threshold is not a breach.
8. **Controversy notes** in table `esg_controversies(id, company_id, occurred_on, source_url, severity 1..5,
   ungc_principle 1..10, status open|closed, created_by, created_at, closed_at)`. API (analyst role):
   `POST /api/esg/issuers/{ref}/controversies`, `PATCH /api/esg/issuers/{ref}/controversies/{id}` with
   `{"status": "closed"}`. `pai_10_ungc_violations` in decision 6 reads `true` (basis `reported`) when the company has
   an open note with severity ≥ 4, else the reported fact, else `false`. A closed note never reopens.

## Slices

1. `sch_pai_core` preset with the decision 3 tags. 2. `sch_business_involvement`, screens, controversy notes API.
3. `esg_estimates`, `esg_controversies` tables (one Alembic revision on the current head), `arp esg estimate`, issuer
read (decision 6) and the "Estimate" label on the company page. 4. Portfolio PAI endpoint and CSV.

## Non-goals

- Vendor-style ESG ratings, temperature scores (later); data from FTSE/ECLASS/EPO/ISO (no licence).
- A news agent proposing controversies (later spec); a UI to enter controversy notes (API only in this spec).
- Estimate models for non-emission indicators.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | app running; `POST /api/extraction/presets/sch_pai_core/install` returned 200 | `GET /api/extraction/schemas/sch_pai_core` | `200`; `fields[].field_id` equals exactly the 16 ids of decision 1, in that order | holdout |
| AC-2 | report stand-in states Scope 2 location 120 t and market 80 t | extraction of `sch_pai_core` (stand-in model) | `pai_1_scope2_location` value 120, `pai_1_scope2_market` value 80 | unit |
| AC-2b | facts from AC-2 published | `GET /api/esg/issuers/{ref}/pai` | both fields `basis` `reported` | unit |
| AC-3 | report stand-in states only Scope 2 market | extraction (stand-in model) | `pai_1_scope2_location` has status `not_found`; no fact row for it | unit |
| AC-4 | issuer NACE 24, revenue €2m, no reported Scope 1; 6 reported NACE 24 peers for the same period with Scope 1 intensities 10, 20, 30, 40, 50, 60 t/€m | `arp esg estimate --field pai_1_scope1` | `esg_estimates` row for the issuer: `value` 70.0, `unit` `tCO2e`, `model_id` `sector_median_v1`, `peer_count` 6, 12 ids in `input_fact_ids` | holdout |
| AC-5 | same, only 4 reported peers | same | no `esg_estimates` row for the issuer | holdout |
| AC-5b | same as AC-5 | same | stdout contains `skipped <issuer>: 4 peers (need 5)`; exit 0 | holdout |
| AC-6 | issuer has a reported `pai_1_scope1` | same | no estimate row; stdout contains `skipped <issuer>: reported` | holdout |
| AC-7 | portfolio P: €10m in A (EVIC €100m, Scope 1 1,000 t reported), €10m in B (EVIC €50m, estimated 500 t), €20m in C (no Scope 1, no estimate) | `GET /api/esg/pai?portfolio=P&as_of=2026-12-31` | `pai_1_scope1.value == 200.0` | holdout |
| AC-7b | same | same | `pai_1_scope1.coverage_reported_pct == 25.0` | holdout |
| AC-7c | same | same | `pai_1_scope1.coverage_estimated_pct == 25.0` | holdout |
| AC-8 | open controversy severity 4 for issuer A | `GET /api/esg/issuers/A/pai` | `pai_10_ungc_violations.value` true, `basis` `reported` | holdout |
| AC-9 | same note | `PATCH /api/esg/issuers/A/controversies/<id>` `{"status":"closed"}`, then `GET /api/esg/issuers/A/pai` | `pai_10_ungc_violations.value` false | holdout |
| AC-10 | demo pack; issuer with an estimated `pai_1_scope1` | open `#/companies/<ref>/data` | next to the value the label reads exactly `Estimate · sector_median_v1 (6 peers)` | evaluator |
| AC-11 | must not change | `GET /api/extraction/presets/{id}` for each of the six schema ids in Basis | each body equals the body on main `c729b26` | holdout |
| AC-11b | after this change | `GET /api/extraction/presets` | 8 entries for bundled presets: the six of Basis, then `sch_pai_core`, `sch_business_involvement` | holdout |
| AC-12 | app running, preset installed | `GET /api/extraction/schemas/sch_pai_core` | field `pai_1_scope1` has `xbrl_tags == ["esrs:GrossScope1GreenhouseGasEmissions"]` | holdout |
| AC-13 | issuer with reported `pai_1_scope1` and an older estimate row | `GET /api/esg/issuers/{ref}/pai` | `pai_1_scope1.basis == "reported"` | holdout |
| AC-14 | estimate exists for issuer X | `arp esg estimate --field pai_1_scope1` again with one more peer | still exactly 1 row for X, field, period; value recomputed | unit |
| AC-15 | — | `arp esg estimate --field pai_13_board_gender` | exit 2; stderr `field pai_13_board_gender has no estimate model` | unit |
| AC-16 | portfolio P: €10m in A (open controversy severity 4), €30m in B (none) | `GET /api/esg/pai?portfolio=P` | `pai_10_ungc_violations.value == 25.0` | holdout |
| AC-17 | same holdings; `pai_13_board_gender` A 40, B 20 (reported) | same | `pai_13_board_gender.value == 25.0` | holdout |
| AC-18 | portfolio P of AC-7 | `GET /api/esg/pai.csv?portfolio=P&as_of=2026-12-31` | `200`; `Content-Type` starts with `text/csv`; first line `indicator,value,coverage_reported_pct,coverage_estimated_pct`; 18 data lines | holdout |
| AC-19 | open note severity 3 for issuer A, no reported fact | `GET /api/esg/issuers/A/pai` | `pai_10_ungc_violations.value` false | holdout |
| AC-20 | involvement stand-in report states thermal coal revenue 12 % | extraction of `sch_business_involvement` (stand-in model) | `thermal_coal_revenue_pct` value 12 | unit |
| AC-21 | portfolio P holds A (`thermal_coal_revenue_pct` 12) and B (5); default thresholds | `GET /api/esg/screens?portfolio=P` | exactly one entry: A, `thermal_coal_revenue_pct`, value 12, threshold 5, `breach` | holdout |
| AC-22 | must not change: demo-pack portfolio | the existing climate metric `evic_weighted` for Scope 1 | same value as on main `c729b26` for the same data | holdout |
| AC-23 | portfolio P of AC-7; A's Scope 1 document published 2027-04-01 | `GET /api/esg/pai?portfolio=P&known_at=2027-03-31` | A counts as not covered: `pai_1_scope1.coverage_reported_pct == 0.0` | holdout |
| AC-24 | must not change: provider-benchmark demo file | `arp` provider-benchmark run as on main | same output as on main `c729b26` | unit |
| AC-25 | DB on the previous head | `arp db upgrade` twice | tables `esg_estimates`, `esg_controversies` exist; second run exits 0 and `arp db current` is unchanged | unit |
| AC-26 | C1: a closed controversy never counts for `pai_10` and never returns to `open` | any sequence of create, close, PATCH `{"status":"open"}` | state model `backend/tests/state_models/test_esg_controversy.py` rule C1 holds; PATCH to `open` on a closed note answers `409` | unit |
| AC-27 | E1: an estimate never exists beside a reported value for the same company, field and period | any sequence of estimate runs and reported facts arriving | state model `test_esg_estimates.py` rule E1 holds | unit |
