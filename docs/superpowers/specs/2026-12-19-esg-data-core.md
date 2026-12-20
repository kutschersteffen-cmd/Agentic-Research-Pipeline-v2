# ESG data core: PAI package, own estimates, controversies, involvement screens

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic rounds 1-4, ready for approval)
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
  `climate_revenue_eur_m`, `climate_green_revenue_pct`); PCAF metric `financed_emissions_pcaf` (aggregation `EVIC_WEIGHTED`) in `arp/platform/semantic/metrics.py`, served by
  `POST /api/semantic/query/aggregate-holdings`.
- Facts: `company_facts` (`arp/db/models.py::CompanyFact`, one current row per company, field, period, basis;
  `status` in `auto_accepted|approved|edited|pending_review|held`).
- **Reported value** (used everywhere below): a current `company_facts` row (`valid_to IS NULL`) with status
  `auto_accepted`, `approved` or `edited`, any `company_facts.basis`. `pending_review` and `held` rows do not count.
- Company ledger `#/companies/<ref>?tab=<id>` (`features/data_hub/companies/CompanyLedgerView.tsx`, tabs in
  `ledgerFormat.ts::LEDGER_TABS`, PAI values go in the `transition` tab "Transition").
- Provider benchmark: `arp/api/routers/benchmarks.py` (`POST /api/benchmarks/{id}/runs`,
  `GET /api/benchmarks/{id}/comparison`) and `settings.esg_api_base_url` stay as they are (parity only).

## Decisions taken (defaults)

1. **Preset `sch_pai_core`** in `arp/presets/pai_core.py`, registered in `PRESETS`. 16 issuer-level fields, in this
   order: `pai_1_scope1`, `pai_1_scope2_location`, `pai_1_scope2_market`, `pai_1_scope3`, `pai_3_ghg_intensity`,
   `pai_4_fossil_exposure`, `pai_5_nonrenewable_share`, `pai_6_energy_intensity`, `pai_7_biodiversity`,
   `pai_8_water_emissions`, `pai_9_hazardous_waste`, `pai_10_ungc_violations`, `pai_11_ungc_processes`,
   `pai_12_gender_pay_gap`, `pai_13_board_gender`, `pai_14_controversial_weapons`. PAI 1 total and PAI 2 (carbon
   footprint) are portfolio-level and computed by decision 4, not stored per issuer. Scope 2 location and market are
   two fields; neither is derived from the other. Types, units and portfolio formula (decision 4) per field:

   | field_id | type | unit | portfolio formula |
   |---|---|---|---|
   | pai_1_scope1, pai_1_scope2_location, pai_1_scope2_market, pai_1_scope3 | number | tCO2e | A attribution |
   | pai_3_ghg_intensity | number | tCO2e/€m revenue | W weighted average |
   | pai_4_fossil_exposure | boolean | — | S share of investments |
   | pai_5_nonrenewable_share | percentage | % | W |
   | pai_6_energy_intensity | number | GWh/€m revenue | W |
   | pai_7_biodiversity | boolean | — | S |
   | pai_8_water_emissions | number | t | R attributed per €m invested |
   | pai_9_hazardous_waste | number | t | R |
   | pai_10_ungc_violations, pai_11_ungc_processes | boolean | — | S |
   | pai_12_gender_pay_gap, pai_13_board_gender | percentage | % | W |
   | pai_14_controversial_weapons | boolean | — | S |
2. **Separate from `sch_climate_core_v1`.** `pai_1_scope*` are new fields beside `climate_scope*`; the climate schema is
   unchanged. EVIC is read from `climate_evic_eur_m`, revenue from `climate_revenue_eur_m`.
3. **XBRL tags** (ESRS set 1 taxonomy, `esrs:` prefix): `pai_1_scope1` → `esrs:GrossScope1GreenhouseGasEmissions`,
   `pai_1_scope2_location` → `esrs:GrossLocationBasedScope2GreenhouseGasEmissions`, `pai_1_scope2_market` →
   `esrs:GrossMarketBasedScope2GreenhouseGasEmissions`, `pai_1_scope3` → `esrs:GrossScope3GreenhouseGasEmissions`.
   Other fields have no tags.
4. **Portfolio aggregation** `GET /api/esg/pai?portfolio=<id>&as_of=<YYYY-MM-DD>&known_at=<YYYY-MM-DD>` (latest holdings
   snapshot on or before `as_of`, default today), formula per SFDR RTS Annex I:
   - A attribution: Σ over holdings with a value of (holding value in €m / EVIC in €m × issuer value). `pai_1_total` =
     A(scope1) + A(scope2_market) + A(scope3); a missing scope counts 0 for that holding.
   - PAI 2 `pai_2_carbon_footprint` = `pai_1_total` / portfolio value in €m.
   - W weighted average: Σ (holding value × issuer value) / Σ holding value of holdings with a value.
   - S share of investments: Σ holding value where the flag is true / portfolio value × 100.
   - R attributed per €m invested: Σ (holding value in €m / EVIC in €m × issuer value) / portfolio value in €m.
   Portfolio value = Σ `market_value_eur` of all holdings in the snapshot. Issuer values are taken for the latest
   `period_end` ≤ `as_of` (reported first, else estimated for the four emission fields). Values: rounded to 4 dp.
   Holding value is `market_value_eur`; holding value in €m = `market_value_eur` / 1,000,000, and portfolio value in €m
   likewise; EVIC is already in €m (`climate_evic_eur_m`). W and S use holding values in euros (the unit cancels). Each indicator returns `value`, `coverage_reported_pct`,
   `coverage_estimated_pct`, both **value-weighted** over the whole portfolio (holdings with no value count in the
   denominator). `GET /api/esg/pai.csv` takes the same query and returns header
   `indicator,value,coverage_reported_pct,coverage_estimated_pct`, one line per indicator in decision 1 order with
   `pai_1_total` and `pai_2_carbon_footprint` after `pai_1_scope3`.
5. **Estimates** live in table `esg_estimates(id, company_id, field_id, period_end, value, unit, model_id, peer_count,
   input_fact_ids JSONB, created_at)`, never in `company_facts`. Code in `arp/domains/data_hub/esg/`. Model v1
   `sector_median_v1`: median of reported peer intensities per €m revenue in the issuer's NACE 2-digit sector (read from
   `company_classifications`, current row (`valid_to IS NULL`), scheme `NACE2.1`, else `NACE2`, first 2 digits of `code`;
   an issuer without either gets no estimate) for the
   same `period_end` (for an even count, the mean of the two middle values), times the issuer's revenue; needs ≥ 5
   reported peers. `arp esg estimate --field <id> [--period 2025-12-31]` (without `--period`: every `period_end` that has at least one
   reported value of the field, in any company) accepts only `pai_1_scope1`,
   `pai_1_scope2_location`, `pai_1_scope2_market`, `pai_1_scope3`; any other field exits 2 with `field <id> has no
   estimate model`. A re-run replaces the issuer's estimate row (one row per company, field, period). A peer counts
   when it has a reported value of the field and a reported `climate_revenue_eur_m` for that period;
   `input_fact_ids` holds exactly those 2 × peers fact ids (the issuer's own revenue fact is not in it). When the
   issuer has a reported value, no estimate is written and an existing estimate for it is deleted **at that run**
   (no hook on publishing; between runs the read in decision 6 still prefers the reported value). Output lines use
   the company id: `skipped <company_id>: <n> peers (need 5)`, `skipped <company_id>: reported`. Exit code 0 when it
   ran. The CLI writes `estimated <company_id> <field_id> <value>` for each row written.
6. **Reads with basis.** `GET /api/esg/issuers/{ref}/pai?period_end=<date>` (`period_end` optional; without it each field is read at its
   latest `period_end` that has a reported value or an estimate; the `pai_10` controversy overlay of decision 8
   ignores `period_end`) returns every decision 1 field as `{value, unit, basis}` (`value` and `basis` null when there is none),
   `basis` `reported` (from `company_facts`) or `estimated` (from `esg_estimates`, with `model_id` and `peer_count`).
   Reported always wins.
7. **Involvement fields** in the same preset module, schema `sch_business_involvement`: `thermal_coal_revenue_pct`,
   `oil_gas_revenue_pct`, `tobacco_revenue_pct` (percentage, 0–100), `controversial_weapons` (boolean). Screen
   `GET /api/esg/screens?portfolio=<id>` reads the latest holdings snapshot and each issuer's latest reported period.
   Thresholds are fixed defaults in this spec: thermal coal 5, oil and gas 10, tobacco 5; `controversial_weapons`
   true always breaches (`threshold` null). Per-portfolio thresholds are a non-goal. It returns `[{company_id, field_id, value, threshold,
   status: "breach"}]`; a value equal to the threshold is not a breach.
8. **Controversy notes** in table `esg_controversies(id, company_id, occurred_on, source_url, severity 1..5,
   ungc_principle 1..10, status open|closed, created_by, created_at, closed_at)`. API (analyst role; viewer `403`):
   `POST /api/esg/issuers/{ref}/controversies` with body `{occurred_on: YYYY-MM-DD, source_url, severity,
   ungc_principle}` (all required, else `422`) → `201` `{id, company_id, occurred_on, source_url, severity,
   ungc_principle, status: "open"}`; `PATCH /api/esg/issuers/{ref}/controversies/{id}` with
   `{"status": "closed"}`. `pai_10_ungc_violations` in decision 6 reads `true` (basis `reported`) when the company has
   an open note with severity ≥ 4, else the reported fact, else `false`. A closed note never reopens: PATCH to `open`
   answers `409` detail `controversy <id> is closed`.

## Slices

1. `sch_pai_core` preset with the decision 3 tags. 2. `sch_business_involvement`, screens, controversy notes API.
3. `esg_estimates`, `esg_controversies` tables (one Alembic revision on the current head), `arp esg estimate`, issuer
read (decision 6) and the "Estimate" label on the company page. 4. Portfolio PAI endpoint and CSV.

## Non-goals

- Vendor-style ESG ratings, temperature scores (later); data from FTSE/ECLASS/EPO/ISO (no licence).
- A news agent proposing controversies (later spec); a UI to enter controversy notes (API only in this spec).
- Estimate models for non-emission indicators. Per-portfolio screen thresholds.

## Test setup (holdout rows)

Holdout rows seed their Given in one way only: rows inserted directly into Postgres through `ARP_POSTGRES_DSN`
(`companies`, `company_identifiers`, `company_classifications` (scheme `NACE2.1`), `fields`, `field_observations`, `company_facts` with status `approved`,
`documents`, `holdings` with `kind` `portfolio`, `esg_estimates`, `esg_controversies`), each test with its own
company ids and a portfolio id. Each estimate row (AC-4, AC-5, AC-5b, AC-6, AC-14, AC-30) seeds its issuer and
peers in a NACE 2-digit sector that no other row and no demo-pack company uses (AC-4 and AC-30 share NACE 90;
AC-5 and AC-5b NACE 91; AC-6 NACE 92; AC-14 NACE 93) and deletes its seeded rows afterwards. Money in a Given is
stored as `market_value_eur` in euros (€10m = 10000000); EVIC and revenue as €m (`climate_evic_eur_m` 100 = €100m), then the API or CLI named in "When". Holdings snapshots use `as_of_date`
2026-12-31; facts use `period_end` 2025-12-31. No demo-pack data is assumed unless the row says "demo pack".

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | app running; `POST /api/extraction/presets/sch_pai_core/install` returned 200 | `GET /api/extraction/schemas/sch_pai_core` | `200`; `fields[].field_id` equals exactly the 16 ids of decision 1, in that order | holdout |
| AC-2 | report stand-in states Scope 2 location 120 t and market 80 t | extraction of `sch_pai_core` (stand-in model) | `pai_1_scope2_location` value 120, `pai_1_scope2_market` value 80 | unit |
| AC-2b | facts from AC-2 published | `GET /api/esg/issuers/{ref}/pai` | both fields `basis` `reported` | unit |
| AC-3 | report stand-in states only Scope 2 market | extraction (stand-in model) | `pai_1_scope2_location` has status `not_found`; no fact row for it | unit |
| AC-4 | issuer NACE 90, reported `climate_revenue_eur_m` 2, no reported Scope 1; 6 NACE 90 peers each with reported `pai_1_scope1` and `climate_revenue_eur_m` for period 2025-12-31, intensities 10, 20, 30, 40, 50, 60 t/€m | `arp esg estimate --field pai_1_scope1` | `esg_estimates` row for the issuer: `value` 70.0, `unit` `tCO2e`, `model_id` `sector_median_v1`, `peer_count` 6, `input_fact_ids` = exactly the 12 peer fact ids | holdout |
| AC-5 | same, only 4 reported peers | same | no `esg_estimates` row for the issuer | holdout |
| AC-5b | same as AC-5 | same | stdout contains `skipped <company_id>: 4 peers (need 5)`; exit 0 | holdout |
| AC-6 | issuer has a reported `pai_1_scope1` | same | no estimate row; stdout contains `skipped <company_id>: reported` | holdout |
| AC-7 | snapshot 2026-12-31, facts period 2025-12-31; portfolio P: €10m in A (EVIC €100m, Scope 1 1,000 t reported), €10m in B (EVIC €50m, estimated 500 t), €20m in C (no Scope 1, no estimate) | `GET /api/esg/pai?portfolio=P&as_of=2026-12-31` | `pai_1_scope1.value == 200.0` | holdout |
| AC-7b | same | same | `pai_1_scope1.coverage_reported_pct == 25.0` | holdout |
| AC-7c | same | same | `pai_1_scope1.coverage_estimated_pct == 25.0` | holdout |
| AC-8 | open controversy severity 4 for issuer A | `GET /api/esg/issuers/A/pai` | `pai_10_ungc_violations.value` true, `basis` `reported` | holdout |
| AC-9 | same note | `PATCH /api/esg/issuers/A/controversies/<id>` `{"status":"closed"}`, then `GET /api/esg/issuers/A/pai` | `pai_10_ungc_violations.value` false | holdout |
| AC-10 | demo pack plus one seeded `esg_estimates` row (`pai_1_scope1`, 70, `sector_median_v1`, peer_count 6) for Nucor | open `#/companies/<Nucor ref>/data?tab=transition` | next to the `pai_1_scope1` value the label reads exactly `Estimate · sector_median_v1 (6 peers)` | evaluator |
| AC-11 | must not change | `GET /api/extraction/presets/{id}` for each of the six schema ids in Basis | each body equals the body on main `c729b26` | holdout |
| AC-11b | after this change | `GET /api/extraction/presets` | 8 entries for bundled presets: the six of Basis, then `sch_pai_core`, `sch_business_involvement` | holdout |
| AC-12 | app running, preset installed | `GET /api/extraction/schemas/sch_pai_core` | field `pai_1_scope1` has `xbrl_tags == ["esrs:GrossScope1GreenhouseGasEmissions"]` | holdout |
| AC-13 | issuer with reported `pai_1_scope1` and an older estimate row | `GET /api/esg/issuers/{ref}/pai` | `pai_1_scope1.basis == "reported"` | holdout |
| AC-14 | estimate exists for issuer X | `arp esg estimate --field pai_1_scope1` again with one more peer | still exactly 1 row for X, field, period; value recomputed | unit |
| AC-15 | — | `arp esg estimate --field pai_13_board_gender` | exit 2; stderr `field pai_13_board_gender has no estimate model` | unit |
| AC-16 | snapshot 2026-12-31; portfolio P: €10m in A (open controversy severity 4), €30m in B (none) | `GET /api/esg/pai?portfolio=P&as_of=2026-12-31` | `pai_10_ungc_violations.value == 25.0` | holdout |
| AC-17 | same holdings; `pai_13_board_gender` A 40, B 20 (reported) | same | `pai_13_board_gender.value == 25.0` | holdout |
| AC-18 | portfolio P of AC-7 | `GET /api/esg/pai.csv?portfolio=P&as_of=2026-12-31` | `200`; `Content-Type` starts with `text/csv`; first line `indicator,value,coverage_reported_pct,coverage_estimated_pct`; 18 data lines | holdout |
| AC-19 | open note severity 3 for issuer A, no reported fact | `GET /api/esg/issuers/A/pai` | `pai_10_ungc_violations.value` false | holdout |
| AC-20 | involvement stand-in report states thermal coal revenue 12 % | extraction of `sch_business_involvement` (stand-in model) | `thermal_coal_revenue_pct` value 12 | unit |
| AC-21 | portfolio P holds A (`thermal_coal_revenue_pct` 12) and B (5); default thresholds | `GET /api/esg/screens?portfolio=P` | exactly one entry: A, `thermal_coal_revenue_pct`, value 12, threshold 5, `breach` | holdout |
| AC-22 | must not change: demo-pack portfolio | `POST /api/semantic/query/aggregate-holdings` for metric `financed_emissions_pcaf` | same body as on main `c729b26` for the same data | holdout |
| AC-23 | portfolio P of AC-7; A's Scope 1 document published 2027-04-01 | `GET /api/esg/pai?portfolio=P&as_of=2026-12-31&known_at=2027-03-31` | A counts as not covered: `pai_1_scope1.coverage_reported_pct == 0.0` | holdout |
| AC-24 | must not change: a provider benchmark with the template CSV uploaded | `POST /api/benchmarks/{id}/runs`, then `GET /api/benchmarks/{id}/comparison` | body equals the one on main `c729b26` for the same data | unit |
| AC-25 | DB on the previous head | `arp db upgrade` twice | tables `esg_estimates`, `esg_controversies` exist; second run exits 0 and `arp db current` is unchanged | unit |
| AC-26 | C1: a closed controversy never counts for `pai_10` and never returns to `open` | any sequence of create, close, PATCH `{"status":"open"}` | state model `backend/tests/state_models/test_esg_controversy.py` rule C1 holds | unit |
| AC-27 | E1: after `arp esg estimate --field F [--period P]`, no estimate for field F and the periods that run covered exists beside a reported value for the same company and period | any sequence of estimate runs and reported facts arriving | state model `test_esg_estimates.py` after each `arp esg estimate` run, rule E1 holds (between runs a reported value may sit beside an older estimate; decision 6 reads the reported one) | unit |
| AC-28 | closed note for issuer A | `PATCH /api/esg/issuers/A/controversies/<id>` `{"status":"open"}`, then `GET` of the A issuer PAI | `409`, detail `controversy <id> is closed`; `pai_10_ungc_violations.value` false | holdout |
| AC-29 | must not change | `GET /api/extraction/schemas/sch_climate_core_v1` | body equals main `c729b26` | holdout |
| AC-30 | issuer of AC-4 after the estimate run | `GET /api/esg/issuers/{ref}/pai?period_end=2025-12-31` | `pai_1_scope1 == {value: 70.0, unit: "tCO2e", basis: "estimated", model_id: "sector_median_v1", peer_count: 6}` | holdout |
| AC-31 | portfolio P of AC-7; A also reports Scope 2 market 500 t and Scope 3 2,000 t | `GET /api/esg/pai?portfolio=P&as_of=2026-12-31` | `pai_1_total.value == 450.0` (A 100 + 50 + 200, B 100) | holdout |
| AC-32 | same as AC-31 | same | `pai_2_carbon_footprint.value == 11.25` (450 t / €40m) | holdout |
| AC-33 | portfolio: €10m in A (EVIC €100m, `pai_8_water_emissions` 50 t), €10m in B (no value) | same | `pai_8_water_emissions.value == 0.25` (5 t / €20m) | holdout |
| AC-34 | portfolio: €10m in A (`pai_7_biodiversity` true), €30m in B (false) | same | `pai_7_biodiversity.value == 25.0` | holdout |
| AC-35 | portfolio holds A with `controversial_weapons` true | `GET /api/esg/screens?portfolio=P` | one entry: A, `controversial_weapons`, value true, threshold null, `breach` | holdout |
| AC-36 | app running, preset installed | `GET /api/extraction/schemas/sch_pai_core` | the four `pai_1_scope*` fields carry exactly the decision 3 tags; no other field has `xbrl_tags` | holdout |
| AC-37 | viewer role | `POST /api/esg/issuers/A/controversies` | `403` | holdout |
| AC-38 | analyst role | `POST /api/esg/issuers/A/controversies` with `{"occurred_on":"2026-11-01","source_url":"https://example.org/x","severity":4,"ungc_principle":10}` | `201`; body has an `id` and `status` `open` | holdout |
| AC-39 | issuer with a `pending_review` Scope 1 fact only | `GET /api/esg/issuers/{ref}/pai` | `pai_1_scope1 == {value: null, unit: "tCO2e", basis: null}` | holdout |
| AC-40 | AC-4 data plus the same issuer and peers again for period 2024-12-31 (same intensities) | `arp esg estimate --field pai_1_scope1` (no `--period`) | two `esg_estimates` rows for the issuer, `period_end` 2024-12-31 and 2025-12-31, both `value` 70.0 | holdout |
| AC-41 | issuer with reported `pai_1_scope1` 100 for 2024-12-31 and 120 for 2025-12-31 | `GET /api/esg/issuers/{ref}/pai` (no `period_end`) | `pai_1_scope1.value == 120.0`, `basis` `reported` | holdout |
