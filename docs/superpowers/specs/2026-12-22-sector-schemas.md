# Sector schemas: figures per sector, revenue by segment, transition and nature figures, with recomputed checks

Status: Draft 2026-12-22, spec-critic rounds 1 and 2 worked in, waiting for the owner's approval
Slug: `sector-schemas`
Risk: slices 1 to 5 `risk:normal`. No new table or column, no Alembic revision, no new dependency.
Size: `L`, five slices, one PR each, in the order 1 → 2 → 3 → 4 → 5. Each PR says `Spec: sector-schemas` and lists its
rows in a line `Rows: AC-…`. Depends: nothing open. Slice 4 delivers a constant that `voting-rules-engine` slice 4
reads (`published_field_ids`); the later of the two PRs wires it.

## Summary

For ESG analysts and portfolio managers who today buy company figures from a vendor. ARP extracts the figures that
matter in each of 16 sectors, revenue by segment and by critical activity, the numbers behind a transition plan and the
TNFD figures, from the companies' own reports. Every figure has a unit, a period and a quote, and is recomputed against
other figures of the same report, so that a wrong unit or a mixed-up column goes to a person instead of into the data. A
field is accepted without review only after people have confirmed it often enough.

## Basis (v2 `main` fc1dde81)

- The unit table `arp/normalise/tables/units_v1.csv` knows four dimensions: currency, mass, emissions and energy (MWh).
  Megawatts, barrels, cubic metres, hectares, square metres, tonne kilometres and all "x per y" units are unknown, so
  such a value gets no `canonical_value` and every numeric check on it is skipped.
- Typed rules (`arp/schemas/rules.py`) compute only `ratio_pct` and `sum`. `CheckConfig` has `part_of`, `sum_of`,
  `sum_target`, `ratio_of`, `le_of`. `check_sum_identity` is skipped when one part is missing.
- Derived fields (`arp/extraction/derived.py`) are yes/no only.
- `ApplicabilityRules.sector_codes` (ISIC Rev. 4 prefixes) are compared with one code per company,
  `CompanyRef.isic_code`; a company without a code gets every field.
- Sector figures exist only as nine percentages in `sch_transition_delivery_kpis`. The TNFD catalogue
  (`arp/domains/transition/data/reference_catalog.json`) has 30 indicators, 22 of them yes/no.
- Segment revenue comes only from XBRL (`arp/xbrl_pipeline/segments.py`, SEC and ESEF) with its own sum check. Other
  companies have none. Facts can already carry a breakdown in `company_facts.basis` (`segment:Grid`), and the company
  page reads it (`db/company_ledger.py::_segments`).
- One row per list item with a `basis` is an existing pattern (`arp/extraction/plan_extraction.py`).
- An Argus project owns a copy of one schema plus up to three add-on copies.
- `arp/core/nace.py` converts between NACE Rev. 2 and ISIC Rev. 4 (`nace2_to_isic4`, `isic_to_nace2`).

## Decisions taken (defaults; any can be changed before approval)

1. **One schema for all sectors**, `sch_sector_kpis`, not 16. Each field names its sector through
   `applicability_rules.sector_codes`, so a company is only asked for its own sectors and a project needs one copy.
2. **A company can belong to several sectors.** Its codes are its own `isic_code` plus the ISIC codes of every activity
   with at least 10 % of group revenue in the latest published segment data (slice 3).
3. **No sector, no sector figures.** No field of this schema is asked for a company without any code. All other schemas
   keep today's behaviour.
4. **Existing fields are reused, not duplicated.** `tc_alt_fuel_share_pct`, `tc_saf_share_pct`,
   `tc_fleet_lc_share_pct`, `tc_ship_lc_fuel_share_pct` and `tp_h_scope1_emissions` appear in the new schemas with
   exactly the definition of their preset.
5. **A computed figure is never extracted and never replaces a reported one.** It is a field of its own.
6. **A failed check never changes a value.** It sends the row to review with the calculation in the text.
7. **Ranges stay ranges.** Revenue of a critical activity is stored as low and high; nothing takes the middle.
8. **Physical limits only.** Bundled minimum and maximum values are limits that cannot be broken (for example capacity
   use above 100 %) or fuel chemistry. Statistical ranges come later from the calibration of a project.
9. **ESRS wording.** Definitions follow ESRS set 1 and TNFD v1.0. The simplified ESRS (from financial year 2027) are a
   later change.
10. **A project may have up to 5 add-on schemas** (today 3), so that the ESG project can hold sector figures, segments,
    transition figures and nature figures and still has room.
11. **Real-model runs happen in the working thread, not in CI** (owner, 2026-12-22). CI uses the stand-in model.

## Slice 1: units and formulas

**Units.** `units_v1.csv` gets the dimensions below (canonical unit first). A spelling is matched as today; rows that
exist keep their factor. Because matching ignores case, `_CASE_GUARDED` also gets `ml`, `mt co2`, `mtco2` and `mt
co2e`: another case than the table's (`ML`, `Mt CO2`, `Mt CO2e`) is `ambiguous`.

Before a lookup `₂`, `²` and `³` become `2`, `2` and `3`. Scale words are never part of a table
spelling: `million m3` is the scale word `million` and the unit `m3`.

| Dimension | Canonical | Also accepted (factor) |
|---|---|---|
| power | MW | kW 0.001, GW 1000 |
| energy | MWh | kWh 0.001, GWh 1000, TWh 1000000, GJ 0.277778, TJ 277.778, PJ 277777.8 (added where missing) |
| oil_equivalent | boe | bbl 1, barrel 1, kboe 1000, mboe 1000 (ambiguous), mmboe 1000000 |
| oil_rate | boe/d | bbl/d, b/d, barrels per day, boe per day 1; kb/d, kbbl/d 1000, kboe/d 1000, mboe/d 1000 (ambiguous), mmboe/d 1000000 |
| volume | m3 | litre 0.001, ML 1000, megalitre 1000, US gallon 0.003785412 |
| area | m2 | sq ft 0.09290304, ha 10000, km2 1000000, acre 4046.856 |
| passenger_distance | pkm | passenger mile 1.609344 |
| freight_distance | tkm | tonne nautical mile 1.852, ton mile 1.459972 (ambiguous) |
| distance | km | mile 1.609344 |
| emissions | tCO2e | tCO2, t CO2, tonnes CO2, tonnes of CO2: 1; kg CO2, kg CO2e 0.001; g CO2, g CO2e 0.000001; kt CO2, kt CO2e, ktCO2, ktCO2e 1000; Mt CO2, Mt CO2e, MtCO2 1000000 (added where missing) |
| count | 1 | vehicles, cars, trucks, units, aircraft, ships, sites, facilities, people, employees, suppliers, trials, recalls: 1 |

**Units per unit.** `convert` also accepts `<a>/<b>` and `<a> per <b>`. Both sides are converted on their own and
divided. In the denominator only, words after a known unit are ignored (`kg CO2/t of cementitious material` is
emissions per mass). If a side is unknown or has another dimension than the target, the result is `dimension_mismatch`
or `unknown_unit`, as today. `typed_value` and `unit_from_raw` read the same units. A currency on either side with
another currency in the target is `needs_fx` without a value; `typed_value` then gives no canonical value and the
reason `check_failed`, and looks up no rate. A unit that already is in the table (`boe/d`) is looked up first.

**Counts.** For a field with the unit `1`, a missing or unknown unit counts as factor 1 ("42 tailings facilities");
scale words still apply. A unit of another known dimension is `dimension_mismatch`.

**Formulas.** One module `arp/checks/formulas.py`, one function per formula, used by typed rules and by computed fields:

| Formula | Inputs | Result |
|---|---|---|
| `sum` (exists) | a, b, … | a + b + … |
| `ratio_pct` (exists) | a, b | a ÷ b × 100 |
| `difference` | a, b | a − b |
| `quotient` | a, b | a ÷ b × `factor` (`factor` default 1) |
| `roll_forward` | added, removed | this field's own value one year earlier + added − removed |
| `annual_reduction_pct` | reduction %, base year, target year | (1 − (1 − reduction ÷ 100)^(1 ÷ (target year − base year))) × 100 |
| `actual_reduction_pct` | base value, current value, base year | (1 − (current ÷ base)^(1 ÷ (row year − base year))) × 100 |
| `path_gap_pct` | base value, reduction %, base year, target year, current value | (current ÷ path − 1) × 100; path = base × (1 − reduction ÷ 100 × (row year − base year) ÷ (target year − base year)) |
| `all_found` | a, … | yes/no, see below |

- "Row year" is the year of the `period_end` that is being computed. "One year earlier" is the row of the same field
  whose `period_end` year is one less.
- `sum`, `difference`, `roll_forward` need the same canonical unit on all inputs. `actual_reduction_pct` and
  `path_gap_pct` need it on base and current. `quotient` checks no units: its schema fixes them.
- Division by zero, a year difference below 1, a reduction outside 0 to 100, a base or path of 0 or less, a row year
  after the target year in `path_gap_pct`: no result.

**Typed rule `computed`** takes the formulas above except `all_found`, plus three new keys: `factor` (only with
`quotient`), `tolerance_pct` (relative to the expected value; the allowed difference is the larger of `tolerance`
and `tolerance_pct`) and `skip_missing: bool = false`. By default an input that is missing fails the rule, as today;
with `skip_missing` the rule is `not_applicable`, and only an input row with exactly
the checked row's `period_end` counts. Every rule in the field lists of this spec sets it, because many
companies report the result without both inputs.

**Computed fields.** `FieldDefinition.computed_from: {formula, inputs, factor} | null`. Such a field is never sent to
the model. After the checks and routes of the other fields, rows are made per period:

- **Plan inputs** are `base value`, `reduction %`, `base year` and `target year` of the three target formulas: of
  each, the row with the row's period, else the latest one, counts. **Yearly inputs** are all others.
- One row is made for each `period_end` on which every yearly input has a found, numeric value with exactly that
  `period_end`. A formula without yearly inputs (`annual_reduction_pct`) gives one row with the period of the latest
  reduction input. If all yearly inputs have a single row without a period, one row without a period is made. A period
  without a result gets no row; only when no period has one does the field have a single `not_found` row.
- An input that is found but not grounded counts as missing. When a person approves it later, the computed value appears only after a new run.
- The row is `grounded`, `value` and `canonical_value` are the result, `unit` and `canonical_unit` the field's unit,
  `value_state` `found` (`zero` for 0), confidence 1, `verifier_notes` `Computed from <input ids>.`, with the inputs'
  citations. Its own range, sign, percentage and `le_of` checks run on it.
- **Route.** The rules on audits, confidence and high-risk fields do not apply. The row is `auto_accept` unless the run
  is a trial, the field is not released, an input it used is not auto-accepted, or its own check fails. If its check
  fails, the inputs it used also go to review, with the reason `check:computed.<field id>`. A `not_found` row is
  `auto_accept`. A held document holds it as it holds other rows.
- **Order:** route the extracted rows, apply the project's review rules to them, make the computed rows, then apply
  always review and sample to computed rows. Derived yes/no rows keep today's order.
- **An input changes later.** A computed row is not recomputed. While the final value of an input differs from the value
  used (edited or rejected), approving the row is refused with 409 `An input was changed. Run again.`, and publishing
  leaves the row out, also when it was accepted before.
- A computed field cannot have typed rules or a `derived_rule`, and no other field's computed inputs, rules,
  `derived_rule` or check references may name it. Its inputs must exist and be numeric (any type for `all_found`).
  Violations are refused when the schema is saved, with `<field id>: <problem>`.

**`all_found`** is for boolean fields only and gives one row per company: `true` when every input has a found, grounded
row in any period; `false` when no input failed or was held back, and at least one is `not_found`; else `not_found`. A
`false` always goes to review with the reason `absence_needs_confirmation`, because "not disclosed" can also mean
"not found by us".

**Parts that are not all there.** `CheckConfig.sum_partial: bool = false`. When true and a part of `sum_of` is missing,
the check fails if the parts found exceed the total by more than `sum_tolerance`, and is otherwise not applicable.

**Origin of a copied field.** A project copy renames every field (`esg__a1__seg_revenue_external`), and its facts are
published under the new id. `FieldDefinition.source_field_id` keeps the id the field had in the schema first copied,
bundled or not; a copy of a copy keeps it. Readers of published facts in this spec match a fact when its field id, or
the `source_field_id` of its field, is the id they look for; of several current facts for one company, period and
basis the one with the newest `valid_from` counts. Helper: `origin_facts(field_ids, company_ids)` in
`arp/db/origin_facts.py`, re-exported by `data_hub.public`; `db/company_ledger.py` imports the `arp/db` module. Copies
made before this change have no origin and are found only after a new copy.

New keys (`computed_from`, `source_field_id`, `sum_partial`, `factor`, `tolerance_pct`, `skip_missing`, and those of the
later slices) are left out of the stored definition while unset, so existing definitions keep their content hash.
Project copies rewrite the field ids in `computed_from` like all other references.

## Slice 2: `sch_sector_kpis`

Built in `arp/presets/sector_kpis.py` from the data file `arp/presets/data/sector_kpis.json` (one entry per field:
id, name, type, unit, sector, definition, what not to use, keywords, checks), registered in `PRESETS` after the six
existing ones. The table at the end of this spec ("Field list") is the content; the definition texts are written by the
builder from the named reporting standard and reviewed in the PR.

- For every field: report each financial year stated, achieved figures only (except a field whose definition asks for a
  stated plan, target or order, such as a coal exit year), the unit as the report prints it (the code converts), group
  level as consolidated in the report; a figure for a part of the group is not a value for the group.
- `DataPointSchema.default_applicability: ApplicabilityRules | null`, checked in `plan_fields` before a field's own
  rules, and `ApplicabilityRules.unknown_sector: "include" | "exclude"`, default `include`. This schema's default has
  all sector codes below and `exclude`: a company without a code gets `not_applicable` with the note `no sector code`.
  A project copy keeps the default, and it counts as schema content when the registry compares versions.
- **A field's sector** comes from `sector_kpis.json`, looked up by the field's id or `source_field_id`.
  `tp_h_scope1_emissions` has no sector.
- `CompanyRef.activity_codes: list[str]` (ISIC Rev. 4, default empty). A field applies when the company's `isic_code` or
  one of its `activity_codes` starts with one of the field's `sector_codes`. Until slice 3 it is always empty.
- `MAX_ADDONS` becomes 5.
- The project results (`GET …/results`, `…/results.csv`) take an optional `sector=<sector id>`, also together with
  `addon`: only the fields of that sector and only universe companies for which at least one of them applies. A sector
  the schema has no field for → 422 `Unknown sector <id>.` The Results page shows a "Sector" select ("All sectors"
  first) when the schema has sector fields; the choice is in the address, so a reload keeps it.
  `ProjectResults` gets `sectors: [{"id", "name"}]`: all sectors of the schema in list order, whatever the filter.

## Slice 3: revenue by segment and by activity

Schema `sch_segment_revenue` (`arp/presets/segment_revenue.py`). Its fields are list fields: one row per item, with the
item in `basis`. `LIST_ITEM_BASES` gets `segment:` and `activity:`, so every item is reviewed on its own; as with other
list items, the rows are not in the project's Results table but in the review and on the company page. In a segment name
`/`, `:` and `|` become a space. The path runs for every schema that has these fields, also as a project copy (by
`source_field_id`), and its rows carry the schema's own field ids.

| Field | Type | `basis` | Content |
|---|---|---|---|
| `seg_revenue_external` | currency | `segment:<name>` | revenue with third parties, name as printed |
| `seg_revenue_internal` | currency | `segment:<name>` | revenue with other segments |
| `seg_revenue_other` | currency | empty | consolidation and "other", signed |
| `seg_revenue_group` | currency | empty | group revenue |
| `seg_nace_share_pct` | % | `segment:<name> nace:<class>` | share of the segment's external revenue in this NACE Rev. 2 class |
| `act_revenue_low`, `act_revenue_high` | currency | `activity:<id>` | revenue of a critical activity; equal when the report states one figure |

Activities: `thermal_coal_mining`, `coal_power`, `oil_gas_production`, `unconventional_oil_gas`, `nuclear_power`,
`tobacco`, `controversial_weapons`, `conventional_weapons`, `palm_oil`, `gambling`. Only an activity the report states
an amount or a share for gets a row; a stated share is multiplied by group revenue.

- **Source order.** Latest financial year of the XBRL store with `sum_matches_total` true (rows with metric `revenue`
  and axis kind `segment`): segment, group and reconciling amounts come from there, `method` `tagged`, no model call
  for them. When `reconciling` is not 0, the external rows get the qualifier `may_include_internal`. Otherwise one
  model call reads the segment note of the annual report (`arp/extraction/segment_extraction.py`, built like
  `plan_extraction.py`).
- **Review.** Every row read by a model has the reason `unverified_list_item` and goes to review; a person confirms
  segments. `tagged` rows are accepted when their checks pass. The fields of this schema are left out of readiness.
- **NACE classes** always come from one model call that sees the segment names and their descriptions. The model may
  only use four-digit classes known in Rev. 2, after `normalise_nace` (`35.11`); others are dropped. When the report
  does not split a segment between classes, the shares are the model's estimate and the row has the qualifier
  `estimated`.
- **Checks** (layer 3, warning): `segments.sum` on the external, other and group rows, `segments.nace_shares` on the
  share rows of one segment, `segments.activity` on the low and high row of one activity:
  `segments.sum`: |external over all segments + other − group| ÷ group ≤ 1 %. When `seg_revenue_other` was not found it
  counts as 0;
  `segments.nace_shares`: shares per segment add up to 100 ± 0.5;
  `segments.activity`: low ≤ high ≤ group revenue. Rows in different currencies: not applicable.
- **One run per year.** For these fields all facts of one company and period come from one run, that of the newest
  published `seg_revenue_external`; facts of other runs are ignored, so an old segment name is never counted twice.
- **Sector codes.** `activity_codes(company_ids) -> {company id: [ISIC codes]}`, next to `origin_facts`: from the
  current published facts of the latest financial year, revenue per NACE class = Σ external × share ÷ 100; classes
  with at least 10 % of published group revenue (setting `sector_activity_min_pct`, default 10), converted with
  `nace2_to_isic4`, sorted, own-project copies included (`origin_facts`). Published = `auto_accepted`, `approved` or
  `edited`. Project runs fill `CompanyRef.activity_codes` from it.
- **Company page.** The "Segments" tab reads published `seg_revenue_external` when there is any, else today's data.

## Slice 4: transition figures, nature figures, voting facts

Two presets, `sch_transition_numbers` and `sch_nature_numbers`, fields in the lists at the end. The 64 yes/no
indicators and the TNFD catalogue stay as they are.

- **Near-term target**: the company's group-wide emission target with the target year nearest to 2030 and not after
  2035; an absolute target goes before an intensity target. A net-zero pledge is never a reduction target.
- Base and current emissions are only filled for an absolute target, in the target's own scope boundary. If the report
  restates the base year, the restated value counts.
- Offsets and removals are separate fields and never enter a rate or a gap.
- **Voting facts.** `VOTE_FACT_FIELD_IDS` in `arp/presets/transition_numbers.py`, read through `origin_facts` by the
  vote fact catalogue of `voting-rules-engine`: `net_zero_target` → `tn_netzero_target`, `interim_target` →
  `tn_interim_target`, `scope1_2_disclosed` → `tn_scope12_disclosed`, `scope3_disclosed` → `tn_scope3_disclosed`,
  `framework_aligned` → `tn_framework_aligned`, `tnfd_aligned` → `na_tnfd_aligned`.

## Slice 5: readiness per field

A project shows for each field whether its values may be accepted without a person.

- `GET /api/argus/projects/{id}/readiness?addon=` (signed in): `{"min_decided": 20, "min_right_pct": 95, "fields":
  [{"field_id", "name", "sector", "decided", "right", "right_pct", "status"}]}` in schema order. Computed fields,
  fields with a `derived_rule` and the fields of `sch_segment_revenue` are left out and are never `field_not_ready`.
  Read from the final decisions on values (`found` or `zero`) of the project's runs, with `addon` those whose
  `project_addon` is that id, else those without one. Dry runs and trials do not count. `right` = approved; edited and
  rejected values are wrong. `right_pct` one decimal, null when nothing is decided. `status`: `needs_checks` below 20
  decided values, else `ready` at 95 % or more, else `below_target`. `sector` is null outside `sch_sector_kpis`. No
  schema yet → 409 `Copy a schema first.`
- `ReviewRules.require_ready: bool = false`, part of `PUT …/review-rules`. When true, every `found` or `zero` value of
  a field that was not `ready` when the run started goes to review with the reason `field_not_ready`. It never takes a
  value out of review. The list of not-ready fields is fixed at the start and stored with the run. Order of reasons:
  `field_not_ready`, always review, sample. Computed rows follow their inputs.
- Calibration proposals and workbench variants keep `require_ready` as it is stored; the workbench does not change it.
- The project's rules page shows a "Readiness" panel: per sector (or "All fields") the number of ready fields of all
  fields, the field list with decided, right share and status, and the switch "Review every value until a field is
  ready". Loading, empty (`No decided values yet`) and error states exist.
- **Calibration before the wide run** (work in the thread, not code): at least 7 companies per sector (three years
  give about 20 values per field) from the owner's universe with FY 2024 to 2026 reports, a real model,
  `require_ready` on. A sector goes into the wide run when at least 80 % of its extracted fields are `ready`. The
  result goes to the owner as a table per sector.

## Non-goals

- Estimates for figures a company does not report, vendor comparison, portfolio PAI figures (`esg-data-core`).
- Matching sites with protected-area maps (needs a licence check first). Scoring of transition plans or nature risk.
- New screens apart from the sector select and the readiness panel. Changing the XBRL segment pipeline.
- Statistical outlier ranges per sector; the simplified ESRS of 2027; weighted averages over plants.
- FTSE Green Revenues, ECLASS, EPO and ISO content (no licence).

## Test setup

Unit rows use the stand-in model and Postgres test database of the existing tests. Holdout rows seed `companies`,
`fields`, `field_observations`, `company_facts` (status `approved`) and run results through `ARP_POSTGRES_DSN`, each
with its own company ids, or save a schema through `POST /api/extraction/schemas`. No row needs a real model. "Found X
= v" means: a grounded row for field X with that canonical value, period 2025-12-31 unless said otherwise.

## Field list

Shortened input names in a sector table stand for the full id with the sector's prefix. "Sum of the …" is `sum_of` on
the total (tolerance 2 %), "partial" sets `sum_partial`, "part of" is `part_of`, "not above" is `le_of`, "rule" is a
typed `computed` rule, a range is `min_value` and `max_value`. Every number without a range has `non_negative`, except
`tn_near_actual_rate_pct` and `tn_near_path_gap_pct`. Year fields are numbers without a unit. Count fields have the
unit `1`. Currency fields have no fixed unit; checks compare them only in the same currency. All new fields are
`required: false`, `high_risk: true`; reused fields stay as they are. Areas are stored in m2.

`sch_sector_kpis` has 151 fields: `tp_h_scope1_emissions` first, then the 150 below in this order. Its
`default_applicability` has all codes below.

**`power`: Power utilities** (ISIC 351; 18 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_power_cap_coal` | Capacity coal | MW |  |
| `sk_power_cap_gas` | Capacity gas | MW |  |
| `sk_power_cap_nuclear` | Capacity nuclear | MW |  |
| `sk_power_cap_renewable` | Capacity renewable, hydro included | MW |  |
| `sk_power_cap_other` | Capacity of all other sources, storage included | MW |  |
| `sk_power_cap_total` | Total capacity | MW | sum of the five, partial |
| `sk_power_gen_coal` | Generation coal | MWh |  |
| `sk_power_gen_gas` | Generation gas | MWh |  |
| `sk_power_gen_nuclear` | Generation nuclear | MWh |  |
| `sk_power_gen_renewable` | Generation renewable, hydro included | MWh |  |
| `sk_power_gen_other` | Generation of all other sources, storage included | MWh |  |
| `sk_power_gen_total` | Total generation | MWh | sum of the five, partial |
| `sk_power_co2_intensity` | CO2 intensity of generation | tCO2e/MWh | 0 to 1.5 |
| `sk_power_coal_exit_year` | Year of coal exit | year | 2000 to 2060 |
| `sk_power_capex_grid` | Grid capex | currency |  |
| `sk_power_util_pct` | Capacity use | %, computed | quotient(gen_total, cap_total), factor 100/8784; 0 to 100 |
| `sk_power_coal_share_pct` | Coal share of generation | %, computed | ratio_pct(gen_coal, gen_total); 0 to 100 |
| `sk_power_scope1_per_mwh` | Scope 1 per MWh generated | tCO2e/MWh, computed | quotient(tp_h_scope1_emissions, gen_total); 0 to 1.5 |

**`oilgas`: Oil and gas** (ISIC 06, 192; 11 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_oilgas_prod_oil` | Oil and liquids production | boe/d |  |
| `sk_oilgas_prod_gas` | Gas production | boe/d |  |
| `sk_oilgas_prod_total` | Total production | boe/d | sum of both, partial |
| `sk_oilgas_reserves` | Proved reserves | boe |  |
| `sk_oilgas_methane_t` | Methane emissions | t |  |
| `sk_oilgas_methane_intensity_pct` | Methane intensity | % | 0 to 100 |
| `sk_oilgas_flaring_m3` | Gas flared | m3 |  |
| `sk_oilgas_capex_total` | Total capex | currency |  |
| `sk_oilgas_capex_low_carbon` | Low-carbon capex | currency | part of capex_total |
| `sk_oilgas_capex_exploration` | Exploration and new fields capex | currency | part of capex_total |
| `sk_oilgas_reserve_life` | Reserve life in years | number, computed | quotient(reserves, prod_total), factor 1/365; 0 to 100 |

**`steel`: Steel** (ISIC 241; 9 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_steel_prod_bof` | Crude steel, blast furnace route | t |  |
| `sk_steel_prod_eaf` | Crude steel, electric arc furnace | t |  |
| `sk_steel_prod_total` | Total crude steel | t | sum of both, partial |
| `sk_steel_prod_dri` | Direct reduced iron made | t |  |
| `sk_steel_scrap_share_pct` | Scrap share of metallic input | % | 0 to 100 |
| `sk_steel_co2_intensity` | CO2 intensity of crude steel | tCO2e/t | 0 to 5 |
| `sk_steel_hydrogen_capacity_t` | Hydrogen-ready DRI capacity, decided projects | t |  |
| `sk_steel_eaf_share_pct` | Electric arc share | %, computed | ratio_pct(prod_eaf, prod_total); 0 to 100 |
| `sk_steel_scope1_per_t` | Scope 1 per tonne of steel | tCO2e/t, computed | quotient(tp_h_scope1_emissions, prod_total); 0 to 5 |

**`cement`: Cement** (ISIC 2394; 7 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_cement_clinker_t` | Clinker produced | t |  |
| `sk_cement_cementitious_t` | Cementitious material produced | t |  |
| `sk_cement_clinker_factor_pct` | Clinker factor | % | 0 to 100; rule: ratio_pct(clinker_t, cementitious_t), tolerance 3 |
| `sk_cement_gross_intensity` | Gross CO2 per tonne cementitious | tCO2e/t | 0 to 1.2 |
| `sk_cement_net_intensity` | Net CO2 per tonne cementitious | tCO2e/t | 0 to 1.2; not above gross_intensity |
| `sk_cement_captured_t` | CO2 captured and stored | tCO2e |  |
| `tc_alt_fuel_share_pct` | Alternative-fuel share of kiln heat | existing field |  |

**`chem`: Chemicals** (ISIC 201, 2021, 2022, 2029; 10 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_chem_ammonia_t` | Ammonia produced | t |  |
| `sk_chem_methanol_t` | Methanol produced | t |  |
| `sk_chem_ethylene_t` | Ethylene produced | t |  |
| `sk_chem_energy_mwh` | Energy use | MWh |  |
| `sk_chem_energy_emissions` | Direct emissions from energy | tCO2e |  |
| `sk_chem_process_emissions` | Direct process emissions | tCO2e |  |
| `sk_chem_hazardous_revenue` | Revenue with substances of very high concern | currency | part of revenue |
| `sk_chem_revenue` | Group revenue | currency |  |
| `sk_chem_hydrogen_lc_pct` | Low-carbon share of hydrogen used | % | 0 to 100 |
| `sk_chem_direct_sum` | Energy and process emissions | tCO2e, computed | sum(energy_emissions, process_emissions); not above tp_h_scope1_emissions |

**`mining`: Mining and metals** (ISIC 05, 07, 08, 242; 11 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_mining_iron_ore_t` | Iron ore produced | t |  |
| `sk_mining_copper_t` | Copper produced | t |  |
| `sk_mining_coal_thermal_t` | Thermal coal produced | t |  |
| `sk_mining_coal_met_t` | Metallurgical coal produced | t |  |
| `sk_mining_aluminium_t` | Aluminium produced | t |  |
| `sk_mining_tailings_sites` | Tailings facilities | count |  |
| `sk_mining_tailings_high_risk` | Tailings facilities with extreme or very high consequence | count | part of tailings_sites |
| `sk_mining_land_disturbed` | Land disturbed, not rehabilitated, year end | m2 | rule: roll_forward(land_added, land_rehabilitated), tolerance 5 % |
| `sk_mining_land_added` | Land newly disturbed in the year | m2 |  |
| `sk_mining_land_rehabilitated` | Land rehabilitated in the year | m2 |  |
| `sk_mining_fatalities` | Fatalities, contractors included | count |  |

**`air`: Aviation** (ISIC 51; 9 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_air_rpk` | Revenue passenger kilometres | pkm | not above ask |
| `sk_air_ask` | Available seat kilometres | pkm |  |
| `sk_air_ftk` | Freight tonne kilometres | tkm |  |
| `sk_air_fuel_t` | Jet fuel used | t |  |
| `sk_air_fleet` | Aircraft in the fleet | count |  |
| `sk_air_fleet_age` | Average fleet age in years | number | 0 to 40 |
| `sk_air_load_factor_pct` | Passenger load factor | % | 0 to 100; rule: ratio_pct(rpk, ask), tolerance 1.5 |
| `sk_air_co2_per_fuel` | Scope 1 per tonne of fuel | tCO2e/t, computed | quotient(tp_h_scope1_emissions, fuel_t); 2.8 to 3.6 |
| `tc_saf_share_pct` | Sustainable fuel share | existing field |  |

**`ship`: Shipping** (ISIC 501, 502; 10 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_ship_transport_work` | Transport work | tkm |  |
| `sk_ship_fuel_oil_t` | Fuel oil and gas oil used | t |  |
| `sk_ship_fuel_lng_t` | LNG used | t |  |
| `sk_ship_fuel_other_t` | Other fuels used | t |  |
| `sk_ship_fuel_total_t` | Total fuel used | t | sum of the three, partial |
| `sk_ship_fleet` | Ships operated | count |  |
| `sk_ship_cii_de` | Ships rated D or E (CII) | count | part of fleet |
| `sk_ship_dual_fuel_orders` | Ships on order with alternative drive | count |  |
| `sk_ship_co2_per_fuel` | Scope 1 per tonne of fuel | tCO2e/t, computed | quotient(tp_h_scope1_emissions, fuel_total_t); 1.3 to 3.4 |
| `tc_ship_lc_fuel_share_pct` | Low-emission share of ship energy | existing field |  |

**`auto`: Automobiles** (ISIC 2910; 8 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_auto_sales_bev` | Battery-electric cars sold | count |  |
| `sk_auto_sales_phev` | Plug-in hybrids sold | count |  |
| `sk_auto_sales_other` | Other cars sold | count |  |
| `sk_auto_sales_total` | Total cars sold | count | sum of the three, partial |
| `sk_auto_fleet_co2_eu` | EU fleet emissions, WLTP, per km | tCO2e/km | 0 to 0.0004 |
| `sk_auto_capex_ev` | Capex for electric vehicles and batteries | currency |  |
| `sk_auto_battery_recycled_pct` | Recycled content of battery metals | % | 0 to 100 |
| `sk_auto_bev_share_pct` | Battery-electric share of sales | %, computed | ratio_pct(sales_bev, sales_total); 0 to 100 |

**`road`: Road transport** (ISIC 492; 7 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_road_fleet_total` | Trucks and vans | count |  |
| `sk_road_fleet_zero` | Zero-emission trucks and vans | count | part of fleet_total |
| `sk_road_distance_km` | Distance driven | km |  |
| `sk_road_transport_work` | Transport work | tkm |  |
| `sk_road_diesel_m3` | Diesel used | m3 |  |
| `sk_road_co2_per_m3` | Scope 1 per cubic metre of diesel | tCO2e/m3, computed | quotient(tp_h_scope1_emissions, diesel_m3); 2.3 to 4 |
| `tc_fleet_lc_share_pct` | Low-carbon share of truck fleet | existing field |  |

**`realestate`: Real estate** (ISIC 68; 7 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_realestate_floor_area` | Floor area of the portfolio | m2 |  |
| `sk_realestate_energy_mwh` | Energy use of the portfolio | MWh |  |
| `sk_realestate_energy_intensity` | Energy use per square metre | MWh/m2 | 0 to 1.5; rule: quotient(energy_mwh, floor_area), tolerance 15 % |
| `sk_realestate_epc_ab_pct` | Area with energy class A or B | % | 0 to 100 |
| `sk_realestate_certified_pct` | Area with a green building certificate | % | 0 to 100 |
| `sk_realestate_capex_retrofit` | Capex for energy retrofits | currency |  |
| `sk_realestate_tenant_data_pct` | Area with tenant energy data | % | 0 to 100 |

**`food`: Agriculture and food** (ISIC 01, 10, 11; 9 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_food_palm_t` | Palm oil used | t |  |
| `sk_food_soy_t` | Soy used | t |  |
| `sk_food_cocoa_t` | Cocoa used | t |  |
| `sk_food_palm_certified_pct` | Certified palm oil | % | 0 to 100 |
| `sk_food_soy_dcf_pct` | Soy verified free of deforestation and conversion | % | 0 to 100 |
| `sk_food_cocoa_traceable_pct` | Cocoa traceable to farm | % | 0 to 100 |
| `sk_food_flag_emissions` | Land-use emissions (FLAG) | tCO2e |  |
| `sk_food_deforestation_cutoff_year` | Cut-off year of the deforestation pledge | year | 2000 to 2030 |
| `sk_food_regen_area` | Area under regenerative practice | m2 |  |

**`fin`: Banks and insurers** (ISIC 64, 65; 10 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_fin_financed_total` | Financed emissions, scopes 1 and 2 of clients | tCO2e | sum of the four, partial |
| `sk_fin_financed_loans` | of which corporate loans | tCO2e |  |
| `sk_fin_financed_mortgages` | of which mortgages | tCO2e |  |
| `sk_fin_financed_equity_bonds` | of which listed equity and bonds | tCO2e |  |
| `sk_fin_financed_other` | of which other asset classes | tCO2e |  |
| `sk_fin_coverage_pct` | Share of the portfolio covered | % | 0 to 100 |
| `sk_fin_data_quality` | PCAF data quality score | number | 1 to 5 |
| `sk_fin_fossil_exposure` | Exposure to fossil fuel companies | currency |  |
| `sk_fin_sector_targets` | Sectors with a 2030 target | count | 0 to 30 |
| `sk_fin_coal_exit_year` | Year of thermal coal exit | year | 2000 to 2050 |

**`tech`: Technology and data centres** (ISIC 61, 62, 631; 8 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_tech_electricity_mwh` | Electricity used | MWh |  |
| `sk_tech_renewable_mwh` | Renewable electricity used, all instruments | MWh | part of electricity_mwh |
| `sk_tech_ppa_mwh` | of which own plants and PPAs | MWh | part of renewable_mwh |
| `sk_tech_pue` | Power usage effectiveness | number | 1 to 3 |
| `sk_tech_water_m3` | Water withdrawn | m3 |  |
| `sk_tech_dc_capacity_mw` | Data-centre capacity | MW |  |
| `sk_tech_ewaste_recycled_pct` | E-waste reused or recycled | % | 0 to 100 |
| `sk_tech_renewable_share_pct` | Renewable share of electricity | %, computed | ratio_pct(renewable_mwh, electricity_mwh); 0 to 100 |

**`health`: Pharma and health** (ISIC 21, 86; 7 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_health_solvent_t` | Solvents used | t |  |
| `sk_health_solvent_recovered_t` | Solvents recovered | t | part of solvent_t |
| `sk_health_api_sites_ok_pct` | Sites within safe discharge limits for active ingredients | % | 0 to 100 |
| `sk_health_recalls` | Product recalls | count |  |
| `sk_health_trials` | Clinical trials running | count |  |
| `sk_health_trials_reported_pct` | Finished trials with published results | % | 0 to 100 |
| `sk_health_access_people` | People reached by access programmes | count |  |

**`consumer`: Consumer goods and retail** (ISIC 13, 14, 15, 2023, 47; 9 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `sk_consumer_packaging_total_t` | Packaging used | t | sum of the three, partial |
| `sk_consumer_packaging_plastic_t` | of which plastic | t |  |
| `sk_consumer_packaging_paper_t` | of which paper and board | t |  |
| `sk_consumer_packaging_other_t` | of which other | t |  |
| `sk_consumer_plastic_recycled_pct` | Recycled content of plastic packaging | % | 0 to 100 |
| `sk_consumer_suppliers` | Direct suppliers | count |  |
| `sk_consumer_suppliers_audited` | Suppliers with a social audit in the year | count | part of suppliers |
| `sk_consumer_food_waste_t` | Food waste | t |  |
| `sk_consumer_audit_pct` | Audited share of suppliers | %, computed | ratio_pct(suppliers_audited, suppliers); 0 to 100 |

**`sch_transition_numbers`** (29 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `tn_near_kind` | Kind of near-term target | absolute, intensity |  |
| `tn_near_target_year` | Target year | year | 2025 to 2035 |
| `tn_near_base_year` | Base year | year | 1990 to 2030 |
| `tn_near_reduction_pct` | Reduction against the base year | % | 0 to 100 |
| `tn_near_scopes` | Scopes covered | 1, 1+2, 3, 1+2+3 |  |
| `tn_near_coverage_pct` | Share of these scopes covered | % | 0 to 100 |
| `tn_near_base_emissions` | Base-year emissions in the target boundary | tCO2e |  |
| `tn_near_current_emissions` | Emissions of the row year in the target boundary | tCO2e |  |
| `tn_near_annual_rate_pct` | Reduction needed per year | %, computed | annual_reduction_pct(tn_near_reduction_pct, tn_near_base_year, tn_near_target_year) |
| `tn_near_actual_rate_pct` | Reduction reached per year | number, computed | actual_reduction_pct(tn_near_base_emissions, tn_near_current_emissions, tn_near_base_year) |
| `tn_near_path_gap_pct` | Distance to a straight path | number, computed | path_gap_pct(tn_near_base_emissions, tn_near_reduction_pct, tn_near_base_year, tn_near_target_year, tn_near_current_emissions) |
| `tn_netzero_year` | Net-zero year | year | 2025 to 2070 |
| `tn_levers_reduction` | Reduction the named measures add up to | tCO2e |  |
| `tn_capex_transition_planned` | Transition capex planned | currency |  |
| `tn_capex_transition_invested` | Transition capex invested in the year | currency | part of tn_capex_total |
| `tn_capex_total` | Total capex | currency |  |
| `tn_capex_share_pct` | Transition share of capex | %, computed | ratio_pct(tn_capex_transition_invested, tn_capex_total); 0 to 100 |
| `tn_offsets_used` | Carbon credits used | tCO2e |  |
| `tn_removals` | Own removals | tCO2e |  |
| `tn_pay_climate_weight_pct` | Weight of climate goals in executive pay | % | 0 to 100 |
| `tn_assurance` | Assurance of the emissions figures | none, limited, reasonable |  |
| `tn_framework_aligned` | Reports in line with TCFD, ISSB or ESRS E1 | yes/no |  |
| `tp_h_scope1_emissions` | Scope 1 emissions | existing field |  |
| `tp_h_scope2_emissions` | Scope 2 emissions | existing field |  |
| `tp_h_scope3_emissions` | Scope 3 emissions | existing field |  |
| `tn_netzero_target` | Has a net-zero year | yes/no, computed | all_found(tn_netzero_year) |
| `tn_interim_target` | Has a near-term target | yes/no, computed | all_found(tn_near_target_year) |
| `tn_scope12_disclosed` | Discloses Scope 1 and 2 | yes/no, computed | all_found(tp_h_scope1_emissions, tp_h_scope2_emissions) |
| `tn_scope3_disclosed` | Discloses Scope 3 | yes/no, computed | all_found(tp_h_scope3_emissions) |

**`sch_nature_numbers`** (30 fields)

| Field | Meaning | Unit | Checks |
|---|---|---|---|
| `na_sites_total` | Own sites | count |  |
| `na_sites_sensitive` | Sites in or near sensitive areas | count | part of na_sites_total |
| `na_sensitive_distance_km` | Distance the company counts as near | km |  |
| `na_area_total` | Area of own sites | m2 |  |
| `na_area_sensitive` | Area in or near sensitive areas | m2 | part of na_area_total |
| `na_land_converted` | Natural land converted in the year | m2 |  |
| `na_land_restored` | Land restored in the year | m2 |  |
| `na_water_withdrawal` | Water withdrawn | m3 |  |
| `na_water_discharge` | Water discharged | m3 |  |
| `na_water_consumption` | Water consumed | m3 | rule: difference(na_water_withdrawal, na_water_discharge), tolerance 5 % |
| `na_water_withdrawal_stress` | Withdrawn in areas of water stress | m3 | part of na_water_withdrawal |
| `na_water_stress_share_pct` | Share withdrawn in water stress | %, computed | ratio_pct(na_water_withdrawal_stress, na_water_withdrawal); 0 to 100 |
| `na_nox_t` | Nitrogen oxides to air | t |  |
| `na_sox_t` | Sulphur oxides to air | t |  |
| `na_pm_t` | Particulate matter to air | t |  |
| `na_nitrogen_water_t` | Nitrogen to water | t |  |
| `na_phosphorus_water_t` | Phosphorus to water | t |  |
| `na_waste_total_t` | Waste | t | sum of recovered and disposed, partial |
| `na_waste_recovered_t` | Waste recovered or recycled | t |  |
| `na_waste_disposed_t` | Waste disposed of | t |  |
| `na_waste_hazardous_t` | Hazardous waste | t | part of na_waste_total_t |
| `na_revenue_at_risk` | Revenue exposed to nature risks | currency | part of na_revenue |
| `na_revenue` | Group revenue | currency |  |
| `na_capex_nature` | Capex for nature | currency |  |
| `na_fines` | Fines for environmental breaches | currency |  |
| `na_target_metric` | Metric of the main nature target | text |  |
| `na_target_base_year` | Base year of that target | year | 2000 to 2030 |
| `na_target_year` | Target year of that target | year | 2025 to 2050 |
| `na_dcf_pct` | Deforestation-free share of risk commodities | % | 0 to 100 |
| `na_tnfd_aligned` | Reports in line with TNFD | yes/no |  |

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | the values 2 `GW`, 3 `TWh`, 1.5 `ML`, 2 `km2`, 500 `kboe/d`, 100 `million tkm`, 4 `ships` | `convert` to `MW`, `MWh`, `m3`, `m2`, `boe/d`, `tkm`, `1` | 2000, 3000000, 1500, 2000000, 500000, 100000000, 4; `reason` null each (`ML` is spelled as in the table) | unit |
| AC-2 | 1 | 620 `kg CO2/t of cementitious material` | `convert` to `tCO2e/t` | 0.62 (±1e-9) | unit |
| AC-3 | 1 | 95 `g CO2 per km` | `convert` to `tCO2e/km` | 0.000095 (±1e-12) | unit |
| AC-4 | 1 | 5 `MWh/t` | `convert` to `tCO2e/t` | value null, reason `dimension_mismatch` | unit |
| AC-5 | 1 | 5 `mboe` | `convert` to `boe` | 5000, `ambiguous` true | unit |
| AC-6 | 1 | must not change: every spelling in `units_v1.csv` on `fc1dde81` | `convert` to its canonical unit | same value, `ambiguous` and `reason` as on `fc1dde81` | unit |
| AC-7 | 1 | reduction 50, base year 2020, target year 2030 | formula `annual_reduction_pct` | 6.70 (±0.005) | unit |
| AC-8 | 1 | base 100, current 80, base year 2020, row year 2025 | formula `actual_reduction_pct` | 4.36 (±0.005) | unit |
| AC-9 | 1 | base 100, reduction 50, base year 2020, target year 2030, current 80, row year 2025 | formula `path_gap_pct` | 6.67 (±0.005) | unit |
| AC-10 | 1 | target year equal to base year | formulas `annual_reduction_pct` and `path_gap_pct` | no result | unit |
| AC-11 | 1 | found withdrawal 100, discharge 60, consumption 41; rule `difference` with `tolerance_pct` 5 on consumption | the checks run | the rule result is `pass` | unit |
| AC-12 | 1 | same with consumption 50 | the checks run | the rule result is `fail`; its detail contains `Expected 40.` | unit |
| AC-13 | 1 | land 2024-12-31 = 100, 2025-12-31 = 118; added 30, rehabilitated 10 for 2025; rule `roll_forward`, `tolerance_pct` 5 | the checks run | the result for 2025 is `pass` | unit |
| AC-14 | 1 | same data | the checks run | the result for 2024 is `fail`; its detail contains `Not found:` | unit |
| AC-15 | 1 | computed field C = `quotient(A, B)` with factor 100/8784, unit `%`; found A 4392000 and B 1000 | an extraction with the stand-in model | one row C, 2025-12-31, `value` and `canonical_value` 50.0, `canonical_unit` `%`, `grounded` true, note `Computed from A, B.`, with the citations of A and B, route `auto_accept` | unit |
| AC-16 | 1 | same | same | no model call asked for C | unit |
| AC-17 | 1 | same, `max_value` 100 on C and found A 43920000 | same | rows A, B and C are in review; A's reasons contain `check:computed.C` | unit |
| AC-18 | 1 | same as AC-15, B not found | same | one row C with state `not_found`, route `auto_accept` | unit |
| AC-19 | 1 | found A for 2024 and 2025, found B for 2024 and 2025 | same | two rows C, periods 2024-12-31 and 2025-12-31 | unit |
| AC-20 | 1 | boolean field D = `all_found(A, B)`; A and B found and grounded | same | D is `true` | unit |
| AC-21 | 1 | same, B `not_found` with reason `passages_silent` | same | D is `false`, in review, reasons contain `absence_needs_confirmation` | unit |
| AC-22 | 1 | same, B `not_found` with reason `extraction_failed` | same | D is `not_found` | unit |
| AC-23 | 1 | total 100 with `sum_of` [A, B, C], `sum_partial` true; found A 80, B 30, C missing | the checks run | `plausibility.sum_identity` is `fail` | unit |
| AC-24 | 1 | same with found A 60 | the checks run | `plausibility.sum_identity` is `not_applicable` | unit |
| AC-25 | 1 | must not change: the six presets | build each and dump its fields | the content hash of every field equals the one on `fc1dde81` | unit |
| AC-26 | 1 | analyst; a schema with a computed field C that has the computed field E as input | `POST /api/extraction/schemas` | `422`; the detail contains `C:` | holdout |
| AC-27 | 1 | analyst; a released schema with a computed field, `computed_from.inputs` [A, B] | `POST /api/argus/projects/esg/schema` with it, then read the copy | `computed_from.inputs` equals `["esg__A", "esg__B"]` | holdout |
| AC-28 | 2 | signed in | `GET /api/extraction/presets/sch_sector_kpis` | `200`; 151 fields; the ids equal the field list in its order | holdout |
| AC-29 | 2 | signed in | `GET /api/extraction/presets` | the six presets of `fc1dde81` in their order, then `sch_sector_kpis` | holdout |
| AC-30 | 2 | the preset | validate and `install_preset` | saved without an error; every named input, part and whole exists in the schema | unit |
| AC-31 | 2 | the five reused fields | compare with their presets | equal definitions, versions included | unit |
| AC-32 | 2 | company with `isic_code` `3510` | `plan_fields` | exactly the 18 `sk_power_` fields and `tp_h_scope1_emissions` are to extract or compute; all others `not_applicable` | unit |
| AC-33 | 2 | company with `isic_code` `3510` and `activity_codes` [`0610`] | `plan_fields` | the 18 power and 11 oil and gas fields and `tp_h_scope1_emissions` | unit |
| AC-34 | 2 | company without any code | `plan_fields` on `sch_sector_kpis` | no field to extract; every note is `no sector code` | unit |
| AC-35 | 2 | must not change: the same company | `plan_fields` on `sch_transition_delivery_kpis` | all 9 fields to extract | unit |
| AC-36 | 2 | cement case: clinker 700 t, cementitious 1000 t, clinker factor 70 %, stand-in model | extraction | the rule on `sk_cement_clinker_factor_pct` is `pass` | unit |
| AC-37 | 2 | same with clinker factor 80 % | extraction | the rule is `fail` and the row is in review | unit |
| AC-38 | 2 | aviation case: Scope 1 3160 tCO2e, fuel 1000 t | extraction | `sk_air_co2_per_fuel` is 3.16 and its range check is `pass` | unit |
| AC-39 | 2 | same with fuel 1000000 t (a scale mistake) | extraction | `sk_air_co2_per_fuel` fails its range and `sk_air_fuel_t` is in review | unit |
| AC-40 | 2 | one passing and one failing case per sector for one check of each of the 16 sectors | the checks run | 16 times `pass`, 16 times `fail` | unit |
| AC-41 | 2 | ESG project with the sector schema; run results for one power company and one cement company | `GET /api/argus/projects/esg/results?sector=cement` | only the cement company; `fields` are the 7 cement fields in list order; `sectors` has 16 entries | holdout |
| AC-42 | 2 | same | `GET …/results?sector=space` | `422`, detail `Unknown sector space.` | holdout |
| AC-43 | 2 | same data | open the project's Results, choose "Cement" in "Sector" | the table shows the cement company and no power company, also after a reload | evaluator |
| AC-44 | 2 | analyst; ESG project with 5 add-ons | add a sixth | `409`, detail `A project can have at most 5 add-on schemas.` | holdout |
| AC-45 | 3 | XBRL store: company X, FY2025, segments Grid 60 and Generation 50, reconciling −10, group 100, `sum_matches_total` true | extraction of `sch_segment_revenue`, stand-in model | `seg_revenue_external` rows `segment:Grid` 60 and `segment:Generation` 50, `method` `tagged` | unit |
| AC-46 | 3 | same | same | the stand-in was asked for NACE classes and activities only, not for amounts | unit |
| AC-47 | 3 | company without XBRL; the stand-in returns Grid 60, Generation 50, other −10, group 100 with quotes | same | four grounded rows; `segments.sum` is `pass` on each | unit |
| AC-48 | 3 | same with group 120 | same | `segments.sum` is `fail` on the four rows; each has the route reason `check:segments.sum` | unit |
| AC-49 | 3 | same as AC-47, the stand-in gives Grid `35.13` 100 %, Generation `35.11` 70 % and `35.21` 20 % | same | `segments.nace_shares` is `fail` on both Generation share rows and `pass` on the Grid share row | unit |
| AC-50 | 3 | the stand-in answers the class `99.98` | same | no row has a `basis` that contains `nace:99.98` | unit |
| AC-51 | 3 | a share marked as the model's estimate | same | the row has the qualifier `estimated` and the reason `unverified_list_item` | unit |
| AC-52 | 3 | the report states "coal between 5 % and 8 % of revenue"; group 1000 | same | `act_revenue_low` 50 and `act_revenue_high` 80, both `activity:thermal_coal_mining` | unit |
| AC-53 | 3 | published facts, latest year: group 1000, segment A 950 with class `35.11` at 100 %, segment B 50 with class `23.51` at 100 % | `activity_codes` | contains a code starting with `351`, none starting with `2394` | unit |
| AC-54 | 3 | same with A 880 and B 120 | `activity_codes` | contains a code starting with `351` and one starting with `2394` | unit |
| AC-55 | 3 | same as AC-54 but B's share row is `pending_review` | `activity_codes` | none starting with `2394` | unit |
| AC-56 | 3 | the company of AC-54 in the ESG project, `isic_code` `3510` | `POST /api/argus/projects/esg/flows` and read the flow | the company's `activity_codes` contains a code starting with `2394` | holdout |
| AC-57 | 3 | published `seg_revenue_external` 60 and 50 for the latest year, group revenue 100 | the company ledger's segments tab over the API | two items on axis `segment` with values 60 and 50 | holdout |
| AC-58 | 3 | must not change: a demo-pack company without these facts | same | same body as on `fc1dde81` | unit |
| AC-59 | 4 | signed in | `GET /api/extraction/presets/sch_transition_numbers` and `…/sch_nature_numbers` | 29 and 30 fields, ids as in the lists, in order | holdout |
| AC-60 | 4 | stand-in: base year 2020, base 100, current 80 for 2025, reduction 50 %, target year 2030 | extraction | needed rate 6.70, reached rate 4.36, path gap 6.67 (each ±0.005) | unit |
| AC-61 | 4 | stand-in: net-zero year 2045 found, no near-term target | extraction | `tn_netzero_target` true, `tn_interim_target` false and in review | unit |
| AC-62 | 4 | stand-in: withdrawal 1000, in water stress 1200 | extraction | the part-of-whole check on `na_water_withdrawal_stress` is `fail` | unit |
| AC-63 | 4 | `VOTE_FACT_FIELD_IDS` | read it | exactly the six pairs of slice 4; every id is a field of one of the two presets | unit |
| AC-64 | 4 | golden set `backend/tests/golden/transition_numbers`, the two reports in `backend/tests/golden/transition_plan/corpus` (BASF and Heidelberg Materials, FY2025), every expected number with its page, checked by a person | `arp golden-set precision` on it with the real model and `--min-precision 0.97`, run in the thread | exit code 0; the result is in the PR description | golden |
| AC-64a | 4 | same set | same run | the PR description lists right ÷ expected numbers (not found counts as wrong), and it is at least 85 % | golden |
| AC-65 | 5 | 20 final decisions on field F, 19 approved, 1 edited | `GET /api/argus/projects/esg/readiness` | F: `decided` 20, `right` 19, `right_pct` 95.0, `status` `ready` | holdout |
| AC-66 | 5 | 19 approved | same | `status` `needs_checks` | holdout |
| AC-67 | 5 | 20 decisions, 18 approved, 2 rejected | same | `right_pct` 90.0, `status` `below_target` | holdout |
| AC-68 | 5 | the decisions of AC-65 belong to a dry run | same | `decided` 0, `right_pct` null | unit |
| AC-69 | 5 | `require_ready` true; field F `ready`, field G `needs_checks`; both values would be auto-accepted | a project run ends | F `auto_accept`; G `review` with the reason `field_not_ready` | unit |
| AC-70 | 5 | G becomes `ready` after the run started | the run ends | G still has the reason `field_not_ready` | unit |
| AC-71 | 5 | must not change: `require_ready` never set | same run | same routes and reasons as on `fc1dde81`; the stored review rules have no key `require_ready` | unit |
| AC-72 | 5 | viewer | `PUT /api/argus/projects/esg/review-rules` with `require_ready` true | `403` | holdout |
| AC-73 | 5 | project without decided values | open the rules page | the panel shows `No decided values yet` | evaluator |
| AC-74 | 5 | the data of AC-65 | open the rules page at 1440 and 390 px, turn the switch on, reload | the panel shows F with 20 decided, 95.0 % and "Ready"; the switch is still on; no horizontal page scroll | evaluator |
| AC-75 | 5 | state rule R1: with `require_ready`, a `found` or `zero` value of an extracted field on the run's stored not-ready list is never `auto_accept` | any mix of fields, routes, sample shares and always-review fields | rule R1 in `backend/tests/state_models/test_project_readiness.py` holds | unit |
| AC-76 | 2 | the whole path: ESG project, one power company, stored document, stand-in model | copy the sector schema, start the run, approve one value, open Results with `sector=power` over the API | the approved value is in the table with status `approved` | holdout |
| AC-77 | 1 | 5 `mt CO2`; 5 `ml` | `convert` to `tCO2e`; to `m3` | `ambiguous` true for both | unit |
| AC-78 | 1 | a count field; raw values `42` without a unit, `42 tailings facilities`, `12 million people` | `typed_value` | canonical 42, 42 and 12000000; no review reason | unit |
| AC-79 | 1 | a count field; raw value `42 MW` | `typed_value` | no canonical value; reason `check_failed` | unit |
| AC-80 | 1 | 10 `EUR/t`; 10 `foo/t` | `convert` to `USD/t` | value null, reason `needs_fx`; value null, reason `unknown_unit` | unit |
| AC-81 | 1 | same as AC-15 with found A for 2024 and 2025 and found B only for 2025 | same | exactly one row C, 2025-12-31 | unit |
| AC-82 | 1 | target row dated 2030-12-31, base row dated 2020-12-31, current value for 2025-12-31 | a `path_gap_pct` field is computed | exactly one row, 2025-12-31 | unit |
| AC-83 | 1 | AC-11 without discharge, `skip_missing` true | the checks run | the rule result is `not_applicable` | unit |
| AC-84 | 1 | a rule of field A that names the computed field C | save the schema | refused; the message contains `A:` | unit |
| AC-85 | 1 | the copy of AC-27, copied again as an add-on | read the add-on's fields | `source_field_id` equals the id in the first schema | unit |
| AC-86 | 3 | the published facts of AC-57 under the field ids of an ESG add-on copy | the company ledger's segments tab over the API | the same two items as in AC-57 | holdout |
| AC-87 | 3 | the extraction of AC-47 with the ESG project's copy of the schema | same | the same four rows under the copy's field ids | unit |
| AC-88 | 3 | the rows of AC-48 | approve the row of segment Grid | the item of segment Generation is still open | unit |
| AC-89 | 5 | 20 approved decisions on field F in runs of add-on `a1`, none in main runs | `GET …/readiness?addon=a1`, then without `addon` on the main schema | F has `decided` 20 in the first; no field has a `decided` above 0 in the second | holdout |
| AC-90 | 5 | `require_ready` true, computed field C with inputs F (`ready`) and G (`needs_checks`) | a project run ends | G and C are in review; C's reasons do not contain `field_not_ready` | unit |
| AC-91 | 5 | `require_ready` true | adopt a workbench variant that changes `sample_pct` to 10 | stored review rules: `sample_pct` 10, `require_ready` true | unit |
| AC-92 | 5 | analyst, ESG project with a schema | in the browser: open the rules page, turn on "Review every value until a field is ready", reload | the switch is on and `GET /api/argus/projects/esg` has `review.require_ready` true | holdout |
| AC-93 | 1 | field unit `m3`; raw `1.5 million m3`, once with the unit text `million m3`, once without | `typed_value` | canonical 1500000 both times | unit |
| AC-94 | 1 | field unit `tCO2e/t`; raw `620 kg CO₂/t of cementitious material`, no unit text | `typed_value` | canonical 0.62 | unit |
| AC-95 | 1 | field unit `USD/t`; raw `10 EUR/t` | `typed_value` | no canonical value; reason `check_failed` | unit |
| AC-96 | 1 | 5 `m²`; 5 `kt CO₂e`; 5 `bbl/d` | `convert` to `m2`; `tCO2e`; `boe/d` | 5; 5000; 5 | unit |
| AC-97 | 1 | AC-15 in a project run with A in `always_review_fields` | the run ends | A and C are in review | unit |
| AC-98 | 1 | C and its input A in review; A edited to another value | approve C over the API | `409`, detail `An input was changed. Run again.` | holdout |
| AC-99 | 1 | state rule C1: no computed fact is published while an input's final value differs from the value used | any order of approve, edit, reject and publish on A, B and C | rule C1 in `backend/tests/state_models/test_computed_fields.py` holds | unit |
| AC-100 | 1 | AC-83 with one discharge row, dated 2024-12-31 | the checks run | the rule result is `not_applicable` | unit |
| AC-101 | 3 | published first Grid 60 and Generation 50, then from a later run of a project copy Power Grid 60 and Generation 50, same year | the company ledger's segments tab over the API | exactly two items: Power Grid 60, Generation 50 | holdout |
| AC-102 | 2 | a registered schema; only its `default_applicability` changes | save it again | a new schema version | unit |
