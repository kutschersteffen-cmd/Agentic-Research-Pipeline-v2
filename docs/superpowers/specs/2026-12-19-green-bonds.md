# Green bonds: bond register, framework and impact report extraction, assessment, portfolio impact report

Status: Draft 2026-12-19 (owner go 2026-12-19 23:54 Berlin, feature branch only, not reviewed by spec-critic yet: owner token limit 2026-12-19)
Slug: `green-bonds`
Risk: slice 1 `risk:high` (new tables), slices 2–4 `risk:normal`
Size: `L`, four slices. PRs say `Spec: green-bonds`.
Plan: stream 3 of https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j (MVP from March 2027).

## Summary

ARP has no bond entity today. This spec adds bonds under issuers, reads green bond frameworks, second-party opinions,
allocation and impact reports, rates each bond against ICMA GBP, and produces a pro-rata impact report per portfolio.

## Basis

Company register and identifiers (ISIN), `arp/presets/green.py` (`FRAMEWORKS` incl. `icma_gbp`, `climate_bonds`),
document store with `doc_type`, publish layer.

## Decisions taken (defaults)

1. Table `bonds`: `isin` (unique), `issuer_company_id`, `label` (`green` | `social` | `sustainability` |
   `sustainability_linked`), `issue_date`, `maturity`, `amount`, `currency`, `framework_doc_id`.
2. New `DocType` values `green_bond_framework`, `second_party_opinion`, `allocation_report`, `impact_report`.
3. Preset `sch_green_bond_impact`: ICMA core indicators `ghg_avoided_tco2e`, `renewable_capacity_mw`,
   `renewable_generation_mwh`, `energy_saved_mwh`, `allocated_amount`, `unallocated_amount`,
   `eligible_categories` (list), `reporting_period_end`.
4. Assessment: four ICMA pillars (use of proceeds, evaluation and selection, management of proceeds, reporting), each
   `aligned` | `partly` | `not_aligned` with a cited reason; overall grade A (4 aligned), B (3), C (≤ 2).
5. Portfolio impact: per indicator Σ (holding value / bond amount × bond indicator); bonds without an impact report
   are listed under `missing`.
6. Due reminder: a bond whose last impact report period ends more than 15 months ago shows `report overdue`.

## Slices

1. Bond table + `arp bonds load <csv>` + bond list on the issuer page. 2. Doc types and impact preset.
3. Assessment. 4. Portfolio impact endpoint, report export, overdue flag.

## Non-goals

Bond pricing, EU GBS verification (later), social bond KPIs beyond the four listed.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | CSV with 2 bonds of issuer RWE | `arp bonds load` | 2 rows; exit 0; second load adds none | holdout |
| AC-2 | CSV row with unknown issuer ISIN | same | row skipped, line `skipped <isin>: unknown issuer` | holdout |
| AC-3 | DB on previous head | `arp db upgrade` twice | second run no-op; table `bonds` exists | unit |
| AC-4 | impact report stand-in states 12,000 tCO2e avoided | extraction `sch_green_bond_impact` | `ghg_avoided_tco2e` 12000 with citation page | unit |
| AC-5 | four pillars aligned | assessment | grade `A` | holdout |
| AC-6 | two pillars aligned | assessment | grade `C` | holdout |
| AC-7 | portfolio holds €10m of a €500m bond with 50,000 tCO2e | `GET /api/bonds/impact?portfolio=P` | `ghg_avoided_tco2e == 1000.0` | holdout |
| AC-8 | a held bond with no impact report | same | bond ISIN in `missing` | holdout |
| AC-9 | last impact report period ended 16 months ago | bond list | status `report overdue` | holdout |
| AC-10 | issuer page of RWE with loaded bonds | open it | a "Bonds" section lists ISIN, label, amount, grade | evaluator |
