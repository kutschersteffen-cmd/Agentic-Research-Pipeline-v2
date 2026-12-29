# ESG facts by industry: the preset for sector items

Status: Approved 2026-12-29 (by the coordinator under the owner's standing approval, at 62b0317)
Slug: `esg-sector-facts`
Risk: `risk:normal` (no migration, no change to stored data).
Size: `S`, one PR. It says `Spec: esg-sector-facts` and lists its rows in a line `Rows: AC-…`.
Depends: both slices of the spec `esg-general-facts` are merged.

## Summary

For the ESG analysts who collect company data. The spec `esg-general-facts` covers what every company is asked. This one
adds what matters only in certain industries, for example power generation by source, steel by production route, methane
or certified raw materials: 56 object types with 237 fields and 90 check rules. A company is asked only for the types of
its industry.

## Basis

- `esg-general-facts` slice 2 brings the data file format this file uses: `sector_codes` per object type and `rules`
  per feature.
- `CompanyRef.is_in` counts a company without any ISIC code as part of every industry.

**Tried before this spec, without a model:** the file loads, and all 90 rules pass their own examples. For 119 of 133
values read by hand from the reports of 20 companies (89 %), the search puts the right page among the shown pages. The
queries were improved after a look at the misses of all 20 companies, so a new company will do somewhat worse; the first
version reached 80 %. On 35 sets of hand-read values the rules raised no false alarm, and two sets with a planted
mistake were caught. But only 16 of the 90 rules met real values; the others are tested on invented examples only. How
well a model reads with these instructions is **not** measured.

## Decisions taken

By the owner: which items are asked in which industry (list of 2026-12-28 and 29, 89 required items, 7 of them later
dropped from every industry); no model runs for now.

Defaults, open to change before approval:

1. **A preset of its own**, `sch_facts_esg_sector`, so that the general one can run without it.
2. **Every object type has ISIC prefixes.** None is asked of all companies that have a code.
3. **Existing presets stay**, also where they ask similar things (`sch_facts_cement`, the sector KPIs).

## What is built

- `backend/arp/presets/data/facts_esg_sector.json`, copied unchanged from the project file
  `esg-schema/facts_esg_sector.json`, sha256
  `6674e9b102c87f029f07c9318b60f2110241bfedafa072474c2c2a1e82a65c47`.
  A problem in the content goes to the thread that wrote this spec, which delivers a new file and changes the hash here.
- `build_esg_sector_facts_schema()` in `presets/fact_vocabulary.py`, entered in `PRESETS` directly after
  `sch_facts_esg_general`.
- `check_percentage` in `checks/plausibility.py`: a field whose range starts below 0 may hold a negative value down to that
  start. Today every value below 0 is blocked, whatever the range says. This hits `bd_lfl_pct` and
  `hc_guidance_change_pct` here and `ct_achieved_pct` in `sch_facts_esg_general`. For a field without a range below 0
  nothing changes.
- Expected test changes: the same preset lists and counts that `esg-general-facts` slice 2 changes, one higher each, and
  a search term in `tests/test_semantic_layer.py` if a field name of this preset now matches it (keep the exact list,
  choose a term no preset contains).

## Limits

- The definitions, queries, rules and ISIC prefixes were written by an agent. No person has checked them one by one.
- `presets install-builtins`, which the demo-pack import calls, installs and releases this preset like every other. No
  run starts by itself, and values go to review until a field's first audit.
- Software companies (ISIC 58 and 62) are asked nothing here, as agreed. A software company that runs large data centres
  or builds large AI models needs the activity code 63 to be asked for those two types.
- **A company without an ISIC code is asked all 56 types.** Give the companies a code before a run.
- ISIC does not separate everything the agreed list does: makers of alternative fuels share a code with refineries, so
  they are asked as refineries and not for farming items, unless the company also has a farming code.
- The formula language cannot compare power generated (MWh) with capacity (MW), so that check is missing.

## Non-goals

- No useful-but-not-required items of the agreed list, no new screen, no model run, no change to stored facts.

## The object types

| Object type | Name | Fields | Rules | ISIC prefixes |
|---|---|---|---|---|
| `sector_intensity` | Emission intensity of the sector | 3 | 1 | 29 |
| `product_output` | Production volume | 3 | 1 | 39 |
| `commodity` | Raw material linked to nature | 9 | 3 | 12 |
| `land_use` | Land the company uses | 3 | 2 | 25 |
| `land_conversion` | Nature converted to another use | 3 | 1 | 21 |
| `pollutant` | Pollutants released | 3 | 2 | 26 |
| `incident` | Spills and environmental incidents | 4 | 1 | 24 |
| `water_stress_measure` | Water stress and what is done | 3 | 0 | 36 |
| `substance` | Hazardous substance | 6 | 2 | 20 |
| `recycled_material` | Recycled material used | 5 | 2 | 25 |
| `packaging` | Packaging | 3 | 1 | 13 |
| `take_back` | Products taken back | 4 | 1 | 9 |
| `ccus` | Carbon capture unit | 5 | 2 | 6 |
| `fossil_capex` | Spending on fossil or carbon-intensive assets | 5 | 1 | 17 |
| `fossil_revenue` | Revenue from fossil fuels | 4 | 1 | 13 |
| `capex_plan` | Planned capital spending | 5 | 2 | 13 |
| `methane` | Methane and flaring | 9 | 4 | 12 |
| `nutrient` | Fertiliser and nutrients | 4 | 1 | 8 |
| `pesticide` | Pesticides used on land | 4 | 1 | 8 |
| `managed_land` | Land under sustainable management | 4 | 1 | 11 |
| `transport_fuel` | Fuel used in transport | 3 | 1 | 4 |
| `fleet` | Low-emission fleet | 4 | 2 | 3 |
| `transport_activity` | Transport work | 2 | 1 | 4 |
| `saf` | Sustainable aviation fuel | 6 | 2 | 1 |
| `wildlife_harm` | Animals killed or injured | 2 | 0 | 2 |
| `vehicle_sales` | Vehicles sold by drive | 9 | 4 | 1 |
| `power_generation` | Power generation by source | 6 | 3 | 1 |
| `power_target` | Target for new power capacity | 6 | 2 | 1 |
| `fossil_exit` | Exit from coal, oil or gas | 4 | 1 | 17 |
| `gas_network` | Gas delivered | 2 | 2 | 3 |
| `hydrocarbon` | Oil and gas reserves, sales and outlook | 6 | 4 | 3 |
| `expansion_stop` | No new fields or mines | 3 | 1 | 9 |
| `energy_sold` | Emissions of energy sold | 3 | 2 | 3 |
| `mineral` | Mineral reserves and sales | 6 | 3 | 6 |
| `tailings` | Tailings facility | 5 | 1 | 6 |
| `steel_route` | Steel by production route | 6 | 4 | 2 |
| `kiln_fuel` | Alternative fuels | 2 | 1 | 2 |
| `low_carbon_product` | Low-carbon building products | 3 | 0 | 2 |
| `chemical_route` | Low-carbon basic chemicals | 4 | 0 | 1 |
| `animal_medicine` | Medicines for animals | 4 | 1 | 10 |
| `plant_based` | Plant-based products | 2 | 1 | 5 |
| `seafood` | Fish and seafood | 4 | 1 | 5 |
| `forest` | Wood harvest and forest stock | 3 | 2 | 3 |
| `fibre` | Wood fibre bought | 3 | 1 | 3 |
| `carbon_stored` | Carbon stored in forests and products | 3 | 1 | 3 |
| `biofuel` | Biofuel made | 6 | 2 | 4 |
| `equipment` | Clean energy equipment delivered | 3 | 2 | 7 |
| `machine_efficiency` | Fuel use of machines sold | 2 | 1 | 6 |
| `building` | Energy and emissions of buildings | 10 | 4 | 4 |
| `flood_property` | Property in flood areas | 4 | 1 | 1 |
| `construction` | Certified building projects | 3 | 0 | 3 |
| `material_water` | Water used for a raw material | 2 | 0 | 3 |
| `waste_operation` | Waste handled for customers | 4 | 3 | 2 |
| `water_network` | Water supply and sewage | 6 | 2 | 2 |
| `data_centre_water` | Water and cooling of data centres | 4 | 3 | 5 |
| `ai_safety` | Safety framework for large AI models | 3 | 1 | 5 |

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | the app with this change | `GET /api/extraction/presets/sch_facts_esg_sector` | 200; 56 `object_types`, 237 `fields`, 90 rules over all fields, all of kind `formula`, with 90 different rule ids | holdout |
| AC-2 | the app with this change | `arp extract presets list` runs | prints all earlier presets in their order, and `sch_facts_esg_sector` directly after `sch_facts_esg_general` | holdout |
| AC-3 | the app with this change | an analyst calls `POST /api/extraction/presets/sch_facts_esg_sector/install`, then an approver calls `POST /api/extraction/schemas/sch_facts_esg_sector/versions/{version}/release` | 200 and 200; the released version has `release_flag` true | holdout |
| AC-4 | a company with ISIC code 2394 | the applicability rules of the preset's fields are applied | exactly the 36 fields of `sector_intensity`, `product_output`, `land_use`, `land_conversion`, `recycled_material`, `ccus`, `fossil_capex`, `fossil_exit`, `kiln_fuel` and `low_carbon_product` apply | unit |
| AC-5 | a company with ISIC code 6201 | as AC-4 | no field applies | unit |
| AC-6 | the sector preset and every other preset | their ids are compared | no field id, object type id or rule id is shared | unit |
| AC-7 | the preset | each rule is tried on its own examples | every example comes out as it states; each rule has at least one `kept` and one `broken` | unit |
| AC-8 | the data file in the repo | its sha256 is computed | it equals the hash in this spec | unit |
| AC-9 | all other presets, except `rv_amount` of the general one | they are built | their JSON without `created_at` equals that built from the PR's base commit | unit |

| AC-10 | the field `bd_lfl_pct` of the preset (range -100 to 1000) with the value -10 | the checks run | `plausibility.percentage` is `pass` | unit |
| AC-11 | the same field with the value -150 | the checks run | `plausibility.percentage` is `fail` | unit |
| AC-12 | a percentage field without a range, with the value -10 | the checks run | `plausibility.percentage` is `fail`, as before the change | unit |

Must not change: the existing presets (AC-2, AC-9), percentages without a range below 0 (AC-12).
