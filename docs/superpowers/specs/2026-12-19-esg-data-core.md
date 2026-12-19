# ESG data core: PAI package, climate fields, own estimates, controversies, involvement screens

Status: Draft 2026-12-19 (owner go 2026-12-19 23:54 Berlin, feature branch only, not reviewed by spec-critic yet: owner token limit 2026-12-19)
Slug: `esg-data-core`
Risk: slices 1–2 `risk:normal`, slice 3 `risk:high` (new estimates table, Alembic), slice 4 `risk:normal`
Size: `L`, four slices. PRs say `Spec: esg-data-core`.
Plan: stream 2 of https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j. Builds on `wave1-foundation` (publish feed, known_at).

## Summary

Replace the ESG data vendors (MSCI and others, decision Q4 2027): ARP produces the SFDR PAI indicators, climate
fields and business-involvement flags per issuer from reported data, fills gaps with its own sector models (owner card
2026-12-19 23:31: own estimates, clearly flagged), and aggregates them per portfolio.

## Basis

- Presets `arp/presets/registry.py` (green, eu_taxonomy, transition_*), field rules `arp/schemas/rules.py`,
  publish layer `arp/publish`, company ledger, `settings.esg_api_base_url` (current vendor, used for parity only).
- Provider benchmark (#519/#521/#533/#576) compares ARP values with a vendor file.

## Decisions taken (defaults)

1. Preset `sch_pai_core`: the 14 mandatory PAI indicators of SFDR RTS Annex I table 1, field ids `pai_1_scope1`,
   `pai_1_scope2_location`, `pai_1_scope2_market`, `pai_1_scope3`, `pai_3_ghg_intensity`, `pai_4_fossil_exposure`,
   `pai_5_nonrenewable_share`, `pai_6_energy_intensity`, `pai_7_biodiversity`, `pai_8_water_emissions`,
   `pai_9_hazardous_waste`, `pai_10_ungc_violations`, `pai_11_ungc_processes`, `pai_12_gender_pay_gap`,
   `pai_13_board_gender`, `pai_14_controversial_weapons`. Scope 2 is two fields; neither is derived from the other.
2. Every value carries `basis`: `reported` | `estimated`. Estimates never overwrite a reported value.
3. Estimate model v1: sector (NACE 2-digit) median intensity per revenue from reported peers in the publish layer,
   times the issuer's revenue; needs ≥ 5 reported peers, else no estimate. Stored with model id `sector_median_v1`,
   peer count, and input fact ids.
4. Portfolio aggregation `GET /api/esg/pai?portfolio=<id>&as_of=&known_at=`: SFDR formula (value / EVIC × holding
   value, summed); returns per indicator value, coverage % reported, coverage % estimated.
5. Business involvement flags from extraction: `thermal_coal_revenue_pct`, `oil_gas_revenue_pct`,
   `controversial_weapons` (bool), `tobacco_revenue_pct`; screen thresholds are portfolio settings.
6. Controversies: an issuer note `controversy` (date, source URL, severity 1–5, UNGC principle) entered by analysts or
   proposed by the news agent; `pai_10_ungc_violations` is true when an open note has severity ≥ 4.

## Slices

1. `sch_pai_core` preset with ESRS/GHG XBRL tags where they exist. 2. Involvement fields and controversy notes.
3. Estimates table + `arp esg estimate --field <id>`. 4. Portfolio PAI endpoint and CSV.

## Non-goals

Vendor-style ESG ratings, temperature scores (later), data from FTSE/ECLASS/EPO/ISO (no licence).

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | app running | `GET /api/extraction/schemas/sch_pai_core` after install | `200`; 16 fields in decision 1 order | holdout |
| AC-2 | report states Scope 2 location 120 t and market 80 t | extraction (stand-in) | `pai_1_scope2_location` 120, `pai_1_scope2_market` 80, both `basis` `reported` | unit |
| AC-3 | report states only Scope 2 market | extraction | `pai_1_scope2_location` not found (no derived value) | unit |
| AC-4 | 6 reported peers in NACE 24 with Scope 1 intensities 10,20,30,40,50,60 t/€m; issuer revenue €2m, no reported Scope 1 | `arp esg estimate --field pai_1_scope1` | issuer gets 70 t, `basis` `estimated`, model `sector_median_v1`, peers 6 | holdout |
| AC-5 | only 4 reported peers | same | no estimate stored; output line `skipped <issuer>: 4 peers (need 5)` | holdout |
| AC-6 | issuer has a reported value | same | the reported value stays; no estimate row | holdout |
| AC-7 | portfolio: holding €10m in issuer A (EVIC €100m, Scope 1 1,000 t reported) and €10m in B (EVIC €50m, estimated 500 t) | `GET /api/esg/pai?portfolio=P` | `pai_1_scope1.value == 200.0`; `coverage_reported_pct == 50.0`; `coverage_estimated_pct == 50.0` | holdout |
| AC-8 | open controversy severity 4 for issuer A | read facts for A | `pai_10_ungc_violations` true | holdout |
| AC-9 | same note closed | read facts | `pai_10_ungc_violations` false | holdout |
| AC-10 | estimated value | issuer page in the company ledger | value shows the label "Estimate" and the model name | evaluator |
| AC-11 | must not change: existing presets | `GET /api/extraction/schemas` | the six presets of main `c729b26` unchanged | holdout |
