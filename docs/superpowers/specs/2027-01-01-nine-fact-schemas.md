# Nine schemas that ask only for facts

Status: Approved by the owner, 2027-01-01
Slug: `nine-fact-schemas`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, nothing stored is changed or deleted.
Size: `L`, six slices, one PR each. Slices 1, 2, 4 and 5 can start at the same time; slice 3 starts on slice 2's first commit; slice 6 comes last.

## Summary

For the analysts who read company reports with Argus. A schema asks only for what is printed in the document. Calculations and assessments are not asked. After this change Argus Setup offers nine schemas: AI, Green revenue CapEx and OpEx, EU Taxonomy, Nature, Executive pay, Green bonds, Proxy statement, Company profile and Transition. For controversial activities Argus also records which documents were searched, and keeps earlier collections.

The owner decided on 2027-01-01: nine schemas; only facts in a schema; calculations, derivations and assessments strictly apart; everything that goes on calculating with the facts is tomorrow's work. This spec replaces the draft `one-transition-schema`.

**The one rule that keeps today's app working:** nothing that calculates with values today is touched. The vote rules, the ratings, the alignment score, the Green Bonds page, the company page and the controversial activities keep their present inputs and the present schemas behind them. `sch_ai`, `sch_transition` and `sch_proxy` are new and stand beside the old ones until tomorrow's part switches the calculations over. `sch_transition` shares 18 field ids with the old transition schemas (`tp_h_scope1_emissions`, `tp_h_scope3_emissions`, `tc_capex_total_planned`, `tc_rnd_total`, the five `ta_*`, the nine sector fields). They are the same fields: a counted value read with it counts in Plan Assessments, ratings, the alignment score and the company page like any other reading. The new ids `tr_*`, `cg_*`, `act_*` and `po_*` are read by no calculation.

## Basis (v2 `main` 909ff863)

- Shipped schemas: `backend/arp/presets/registry.py::BUILDERS` (17). `presets/fact_vocabulary.py` builds a schema with lists from a JSON file in `presets/data/`.
- The model sees the texts of `backend/arp/schemas/data/template_fill.json`, written by `backend/scripts/template_fill.py` from `template_decisions.py`, never by hand.
- A released field version cannot be changed: a field with a new text gets the next version.
- `extraction/pipeline.py` reads segment rows (`schemas/segment_fields.py`) in their own step, whatever the schema, and turns the corrections off for a schema that holds one.
- `domains/argus/involvement/search.py` stores how many documents it searched, not which; a new collection replaces the earlier one (`collect.py`, one document per company and year).
- `normalise/locale.py::detect_language` tells the language of a text.

## What each schema asks

"List" means one row per object; the printed name of the object is the row's name and is not counted as a field.

| Schema | Id | Fields | What changes |
|---|---|---|---|
| AI | `sch_ai` (new) | 14 | 4 single fields, 4 lists |
| Green | `sch_green_lowcarbon` | 17 | the core of 12 and the list `green_activity` (5). The category, transition, framework and definition fields leave, and the nine `green_*_eu_*` fields |
| EU Taxonomy | `sch_eu_taxonomy` | 37 | `eut_reporting_year` leaves; every value has its year. The rule `aligned + not eligible <= 101` moves from the three `eut_*_aligned_pct` to the three `eut_*_not_eligible_pct`, because the core holds only the first; texts stay |
| Nature | `sch_nature_numbers` | 31 | the three fields on "the main target" become a list of all targets (4). One of the 31, `na_water_stress_share_pct`, is calculated by code as today |
| Executive pay | `sch_facts_pay` | 87 | leave: `fp_metric_class`, `fp_metric_esg_topic`, `fp_metric_quantified`, `fp_metric_result_before_adjustment`, `fp_exec_climate_share_total_pct`, `fp_exec_climate_share_variable_pct`, `fp_exec_esg_share_variable_pct`; the rest as in "Field texts" |
| Green bonds | `sch_facts_green_bonds` | 33 | as in "Field texts" |
| Proxy statement | `sch_proxy` (new) | 97 | the company facts of today's proxy reading with their ids and texts, without the 22 named below; 36 new ones; the list `director` (11) instead of 20 copies |
| Company profile | `sch_company_profile` | 24 | `cp_business_description`, `cp_employees`, 3 new fields, the 7 segment fields, the core of 12 |
| Transition | `sch_transition` (new) | 67 | see "The transition schema" |

The core of 12: `<m>_total`, `green_<m>_total`, `green_<m>_share_pct` for revenue, CapEx and OpEx, and `eut_turnover_aligned_pct`, `eut_capex_aligned_pct`, `eut_opex_aligned_pct`. It stands in Green, Company profile and Transition as the same field versions; the three `eut_*` also in EU Taxonomy. The duplication is intended. `green_*_total` lose `sum_of`, and no category rule or sentence on the criteria table stays in `template_decisions.py` for the core. `part_of` and `ratio_of` stay only when the field they name is in the core. Slice 2 makes the core; the moved taxonomy rule belongs to slice 2 too.

Leave in the proxy schema: `non_audit_to_audit_fee_ratio`, `women_on_board_pct`, `ceo_pay_peer_percentile`, `auditor_tenure_years`, `min_vesting_years`, `severance_multiple`, `single_trigger`, `targets_disclosed`, `undisclosed_discretion`, `dissent_addressed`, `majority_proposal_ignored`, `supermajority_required`, `key_committees_exist`, `incentive_caps_in_place`, `individual_pay_disclosed`, `bonus_exceeds_long_term`, `ownership_guideline_in_place`, `nonexec_supplement_share_pct`, `auditor_retention_explained`, `audit_fees_itemised`, `auditor_change_unexplained`, `lead_partner_disclosed`.

### The transition schema

In this order: the core of 12; `tp_h_scope1_emissions`, `tr_scope2_market`, `tr_scope2_location`, `tp_h_scope3_emissions`, `tn_assurance`, `tr_framework`; `tc_capex_total_planned`, `tr_green_capex_planned`, `tr_green_capex_share_planned`, `tc_rnd_total`, `tr_green_rnd`, `tr_green_rnd_share`; `tr_new_coal_plant`, `tr_new_blast_furnace`, `tr_new_oil_gas`, `tr_new_oil_gas_year`; `ta_operates_eu`, `ta_operates_us`, `ta_operates_cn`, `ta_assumed_carbon_price`, `ta_assumed_h2_cost`; the nine sector fields `tc_alt_fuel_share_pct`, `tc_nh3_electrolytic_pct`, `tc_meoh_electrolytic_pct`, `tc_electrolysis_lc_power_pct`, `tc_ccs_capex_share_pct`, `tc_zev_sales_share_pct`, `tc_fleet_lc_share_pct`, `tc_saf_share_pct`, `tc_ship_lc_fuel_share_pct`; `tr_board_body`, `tr_board_updates`, `tr_board_reviews_targets`, `tr_board_approved_plan`, `tr_board_climate_member`, `tr_management_role`; `tr_offsets`, `tr_lobbying_report`; the lists `climate_goal` (8), `transition_action` (6) and `phase_out` (3).

Fields that keep their id keep their present version, text and sector rules. `tr_new_coal_plant` is asked of companies with ISIC prefix `351`, `tr_new_blast_furnace` of `241`, `tr_new_oil_gas` and `tr_new_oil_gas_year` of `061` and `062`, `tr_green_rnd` and `tr_green_rnd_share` of the companies `tc_rnd_total` is asked of today; all other new fields of every company.

## Field texts

These are all new fields and all fields whose text changes. Each new field gets search words in English, German and French. Words of two fields that were one field before must not be the same list. `template_decisions.py` may add the usual sentences on level, unit and period; it may not change what a field means, and its old additions to a changed field are rewritten to match. The version `PRESETS` returns is higher than on `main` 909ff863 for every field whose text, type, choices or checks change, and equal for every other. A yes/no field is empty when the document says nothing.

The lists: `dated` is true for `green_activity` and false for all other new lists. `doc_types` is empty (all documents), for `director` the proxy statement. Each list has four to eight search queries in English, German and French, and a description that says what one row is, as its heading below. The new bond amounts and `gbf_taxonomy_aligned_portfolio_share` ask for `level` like the field they were split from; `gbf_heat_generation` asks for what `gbf_generation` asks and joins `YEARLY` in `schemas/template_fill.py`.

### Green, list `green_activity`: one row per activity and measure the report calls green and prints with a figure; row name = the activity as printed and the measure in brackets, for example Wind turbines (capex)

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `ga_measure` | Measure | enum | revenue, capex, opex | Which of the three figures the row prints. | EBITDA, order intake, financing volume. |
| `ga_amount` | Amount | currency_amount | - | The amount printed for this activity. | An amount for the whole group or for several activities together. |
| `ga_share_pct` | Share | percentage | % | The share printed for this activity, of the group total of the same measure. | A share the report does not print; never calculate one. |
| `ga_framework` | Framework named | string | - | The framework or definition the report names for calling the activity green, as printed. | A framework named for another figure. |
| `ga_definition` | Definition as printed | string | - | The sentence in which the report says what it counts as green here, as printed. | Your own summary. |

### Core of 12, word for word the same in Green, Company profile and Transition (9 rows here; the other 3 are `eut_turnover_aligned_pct`, `eut_capex_aligned_pct`, `eut_opex_aligned_pct`, unchanged from the EU Taxonomy schema)

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `revenue_total` | Total Revenue | currency_amount | - | Total revenue (turnover) of the group for the year. | A segment, a country, a single project. |
| `green_revenue_total` | Green Revenue | currency_amount | - | The group total of revenue (turnover) that the report itself calls green, sustainable, low-carbon or climate-friendly, as one printed figure. | One activity or product line only. A sum the report does not print. Taxonomy-eligible or -aligned amounts, unless the report calls them its green total. |
| `green_revenue_share_pct` | Green share of Revenue | percentage | % | The printed share of total revenue (turnover) that the report itself calls green, sustainable, low-carbon or climate-friendly. | A Taxonomy share, unless the report calls it its green share. A share you would have to calculate. |
| `capex_total` | Total CapEx | currency_amount | - | Total capital expenditure of the group for the year. | A segment, a country, a single project. |
| `green_capex_total` | Green CapEx | currency_amount | - | The group total of capital expenditure that the report itself calls green, sustainable, low-carbon or climate-friendly, as one printed figure. | One activity or product line only. A sum the report does not print. Taxonomy-eligible or -aligned amounts, unless the report calls them its green total. |
| `green_capex_share_pct` | Green share of CapEx | percentage | % | The printed share of total capital expenditure that the report itself calls green, sustainable, low-carbon or climate-friendly. | A Taxonomy share, unless the report calls it its green share. A share you would have to calculate. |
| `opex_total` | Total OpEx | currency_amount | - | Total operating expenditure of the group for the year. | A segment, a country, a single project. The narrow OpEx figure of the EU Taxonomy table. |
| `green_opex_total` | Green OpEx | currency_amount | - | The group total of operating expenditure that the report itself calls green, sustainable, low-carbon or climate-friendly, as one printed figure. | One activity or product line only. A sum the report does not print. Taxonomy-eligible or -aligned amounts, unless the report calls them its green total. |
| `green_opex_share_pct` | Green share of OpEx | percentage | % | The printed share of total operating expenditure that the report itself calls green, sustainable, low-carbon or climate-friendly. | A Taxonomy share, unless the report calls it its green share. A share you would have to calculate. |

### AI, single fields

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `ai_own_models` | Develops own AI models | boolean | - | The report says that the company itself develops AI models. No only when it says that it does not. | Use of AI bought from others. |
| `ai_products` | Sells products with AI | boolean | - | The report says that the company sells products or services that contain AI. No only when it says that it does not. | AI used only inside the company. |
| `ai_revenue` | Revenue with AI products | currency_amount | - | Printed revenue from products or services the report calls AI. | Revenue of a whole segment that is not called AI. Expected market size. |
| `ai_spending` | Spending on AI | currency_amount | - | Printed amount the company spent or invested in AI in the year. | Spending on IT or digitalisation in general. |

### AI, list `ai_application`: one row per use of AI the report names; row name = the use as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `aiu_status` | Status of the use | enum | planned, pilot, in_use | How far the use is, as the report says. | A guess from the tense of the sentence. |

### AI, list `ai_supplier`: one row per supplier named for AI models, chips or cloud; row name = the supplier

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `ais_supplies` | What it supplies | string | - | What the supplier delivers to the company, as printed. | What the supplier sells in general. |

### AI, list `ai_risk`: one row per risk from AI the report names; row name = the risk as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `air_text` | Risk as printed | string | - | The sentence that describes the risk, as printed. | Your own summary. |
| `air_material` | Called material | boolean | - | The company itself calls this risk material, significant or a principal risk. No only when it says that it is not. | Its place in the risk section alone. |
| `air_effect` | Financial effect | string | - | The effect on revenue, cost, assets or financing the report names for this risk, as printed. | A general warning without an effect. |
| `air_own_business` | Own product or business named | string | - | The own product, service or business the report names together with this risk, as printed. | The industry in general. |

### AI, list `ai_measure`: one row per measure on AI the report names, such as a policy, training, a committee or a check; row name = the measure as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `aim_text` | Measure as printed | string | - | The sentence that describes the measure, as printed. | Your own summary. |
| `aim_status` | Status | enum | planned, in_place | Whether the report says that the measure is planned or in place. | A guess from the tense of the sentence. |
| `aim_year` | Year | number | year, 2000 to 2050 | The year the measure started or is due, as printed. | The year of the report when no year is printed for the measure. |
| `aim_evidence` | Figure, date or audit | string | - | The figure, date or audit the report prints for this measure. | A statement without a figure, date or audit. |

### Nature, list `nature_goal`: one row per nature target the report prints; row name = the target as printed. Replaces `na_target_metric`, `na_target_base_year`, `na_target_year`

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `nt_measure` | What is measured | string | - | What the target measures, as printed, for example water withdrawal per tonne. | A climate target for greenhouse gases. |
| `nt_value` | Target value | number | unit as printed | The printed value to be reached, with its unit. | The value reached so far. |
| `nt_base_year` | Base year | number | year, 1990 to 2050 | The base year of this target. | The base year of another target. |
| `nt_target_year` | Target year | number | year, 2000 to 2100 | The year in which this target is to be reached. | The base year. |

### Nature, changed texts (same ids, next version)

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `na_water_withdrawal_stress` | unchanged name | unchanged | - | Water withdrawn in areas the report calls areas of high or extremely high water stress. | Areas of medium stress. Total withdrawal. |
| `na_revenue` | unchanged name | unchanged | - | Total revenue (turnover) of the group for the year. | A segment, a country, a single project. |
| `na_capex_nature` | unchanged name | unchanged | - | Capital expenditure the report prints for the protection or restoration of nature. | Water, waste or climate investment that is not called nature. |
| `na_dcf_pct` | unchanged name | unchanged | - | The printed deforestation-free share for all forest-risk commodities together. | A share for one commodity only. |

### Pay, changed or split (list in brackets)

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `fp_component_max_pct_of_base` | unchanged name (pay_component) | unchanged | - | The highest possible payout in percent of base salary. 2.5 times salary is 250. | The highest award at grant when the payout can be higher. |
| `fp_metric_group_target` | Called a group target (pay_metric), replaces `fp_metric_target_level` | boolean | - | The report itself says that this goal is a published target of the group. No only when it says that it is not. | A goal that only looks like a group target. |
| `fp_metric_formula` | Formula printed (pay_metric), replaces `fp_metric_method_published` | string | - | The formula or rule by which the report calculates the measure, as printed. | A reference to another place without the formula. |
| `fp_metric_result_source` | Source of the result (pay_metric), replaces `fp_metric_outside_check` | enum | own_report, external_rating | Where the report says that the result comes from. Empty when it names no source. | Your own view whether the result can be checked. |
| `fp_metric_result_adjusted` | Result adjusted (pay_metric), with the next replaces `fp_metric_adjusted` | boolean | - | The report says that the result was adjusted for the payout. No only when it says that it was not. | A change of the goal. |
| `fp_metric_goal_adjusted` | Goal adjusted (pay_metric) | boolean | - | The report says that the goal was changed for the payout. No only when it says that it was not. | An adjustment of the result. |
| `fp_exec_severance` | unchanged name (executive) | unchanged | - | Severance, notice pay and compensation for a non-compete clause agreed in the year. | Amounts paid in the year for an earlier agreement. |
| `fp_safeguard_kind` | unchanged name (pay_safeguard) | enum | malus, clawback, severance_cap, ownership_guideline, change_in_control, post_employment_holding, max_total_pay, hedging_ban, pledging_ban | As today; the ban on hedging and the ban on pledging are two rows. | - |
| `fp_safeguard_reach_years` | How far back (pay_safeguard), with the next two replaces `fp_safeguard_limit_years` | number | years | How many years back a clawback or malus reaches. | Other periods of the same rule. |
| `fp_safeguard_build_up_years` | Time to build up shares (pay_safeguard) | number | years | How many years executives have to reach the ownership guideline. | The holding period after leaving. |
| `fp_safeguard_after_leaving_years` | Holding after leaving (pay_safeguard) | number | years | How many years shares must be held after leaving the company. | The time to reach the guideline. |
| `fp_safeguard_limit_multiple` | unchanged name (pay_safeguard) | unchanged | - | The printed multiple that limits severance or total pay. 250 % of salary is 2.5. | The multiple of the share ownership guideline, which is `fp_exec_ownership_required`. |
| `fp_gov_esg_in_pay` | unchanged name (pay_governance) | unchanged | - | The report says that a climate or ESG goal counts in variable pay. No only when it says that none does. | A conclusion from the list of measures. |
| `fp_gov_climate_in_pay` | unchanged name (pay_governance) | unchanged | - | The report says that a climate goal counts in variable pay. No only when it says that none does. | A conclusion from the list of measures. |
| `fp_gov_changes_planned` | Changes planned (pay_governance), replaces `fp_gov_planned_changes` | boolean | - | The report says that executive pay changes in a later year. No only when it says that nothing changes. | Changes already made. |

### Green bonds, changed or split (list in brackets); `level`, `share` and `timing` stay as today

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `gbf_net_proceeds` | unchanged name (issue) | unchanged | - | Net proceeds after costs, when the report calls them so. | The amount issued. |
| `gbf_issued_amount` | Amount issued (issue) | currency_amount | - | The nominal amount issued. | Net proceeds. |
| `gbf_taxonomy_aligned_share` | Aligned share of the proceeds (issue) | percentage | % | Share of the bond proceeds the report calls aligned with the EU Taxonomy. | The share of the whole green portfolio. |
| `gbf_taxonomy_aligned_portfolio_share` | Aligned share of the portfolio (issue) | percentage | % | Share of the green portfolio the report calls aligned with the EU Taxonomy. | The share of the bond proceeds. |
| `gbf_external_review` | Reviewer (issue) | string | - | Name of the firm that checked the report. | The provider of the opinion on the framework. |
| `gbf_review_depth` | Depth of the review (issue) | enum | limited, reasonable, other | The depth of assurance the report names. | A review of the framework. |
| `gbf_impact_method` | Baseline of avoided emissions (issue) | string | - | The baseline or grid factor behind the avoided emissions, as printed. | A general description of the method. |
| `gbf_use_amount` | unchanged name (use) | unchanged | - | Amount allocated to this purpose. | The eligible amount. |
| `gbf_use_eligible_amount` | Eligible amount (use) | currency_amount | - | Amount of the eligible portfolio for this purpose. | The allocated amount. |
| `gbf_region_amount` | unchanged name (region) | unchanged | - | Amount allocated in this country or region. | The eligible amount. |
| `gbf_region_eligible_amount` | Eligible amount (region) | currency_amount | - | Amount of the eligible portfolio in this country or region. | The allocated amount. |
| `gbf_generation` | Electricity generated (impact) | number | MWh | Electricity from renewable sources generated in one year. | Heat. Capacity. |
| `gbf_heat_generation` | Heat generated (impact) | number | MWh | Heat from renewable sources generated in one year. | Electricity. |
| `gbf_standard` | Standard named (framework), replaces the four `gbf_pillar_*` | string | - | The standard the report says the framework follows, as printed, for example ICMA Green Bond Principles. | A standard for the whole company. |

### Company profile: three new fields, and the segment fields join the schema

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `cp_products` | Products and services | string | - | The main products and services the report names for the company, as printed. | Your own summary. |
| `cp_customers` | Customers | string | - | Who buys them, as the report says. | Customers of one segment only, when the report describes the group. |
| `cp_structure` | Structure | string | - | How the report says the company is organised, such as its divisions. | Board and committees. |

### Transition, list `climate_goal`: one row per greenhouse gas target the report prints, also net zero; row name = the target as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `cg_kind` | Kind | enum | absolute, intensity, net_zero | What the target is, as printed. | A renewable energy or efficiency target. |
| `cg_target_year` | Target year | number | year, 2000 to 2100 | The year in which the target is to be reached. | The base year. |
| `cg_base_year` | Base year | number | year, 1990 to 2050 | The base year of this target; the restated one when restated. | The base year of another target. |
| `cg_reduction_pct` | Reduction | percentage | % | The printed reduction against the base year. | The reduction reached so far. |
| `cg_scopes` | Scopes | enum | 1, 2, 3, 1+2, 1+2+3 | The scopes the target covers. | The scopes of another target. |
| `cg_base_emissions` | Base emissions | number | tCO2e | Emissions of the base year in the scopes of this target. | Emissions of another boundary. |
| `cg_set_year` | Year set | number | year, 1990 to 2050 | The year the target was set or published. | The year of the report when no year is printed. |
| `cg_sbti` | SBTi status | enum | validated, committed, expired_or_removed, not_submitted | The status with the Science Based Targets initiative the report names for this target. | A status of another target. |

### Transition, list `transition_action`: one row per action of the transition plan; row name = the action as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `act_status` | Status | enum | implemented, planned | As the report says. | A guess from the tense. |
| `act_year` | Year | number | year, 1990 to 2100 | The year the action is or was completed. | The year of the report. |
| `act_region` | Region | string | - | Where the action takes place, as printed. | The head office. |
| `act_saving` | Saving | number | tCO2e | Greenhouse gases saved in one year by this action. | A percentage. A saving over several years. |
| `act_capex_needed` | CapEx needed | currency_amount | - | The investment the report says this action needs. | The approved amount. |
| `act_capex_approved` | CapEx approved | currency_amount | - | The investment the report says is approved for this action. | The amount needed. |

### Transition, list `phase_out`: one row per fossil or high-emission activity the report says it ends; row name = the activity as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `po_share_pct` | Share | percentage | % | The share that is phased out. | The share that remains. |
| `po_year` | Year | number | year, 2000 to 2100 | The year by which it ends. | The year of the decision. |
| `po_method` | Way | enum | closure, conversion, sale | How the activity ends, as the report says. | A guess. |

### Transition, single fields that are new or split

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `tr_scope2_market` | Scope 2, market-based | number | tCO2e | Scope 2 emissions the report calls market-based. | Location-based or unmarked emissions. |
| `tr_scope2_location` | Scope 2, location-based | number | tCO2e | Scope 2 emissions the report calls location-based. | Market-based or unmarked emissions. |
| `tr_framework` | Framework named | string | - | The reporting framework the report says its climate reporting follows, as printed, such as TCFD, IFRS S2, ESRS E1. | A framework for other topics. |
| `tr_green_capex_planned` | Green CapEx planned | currency_amount | - | Planned CapEx of a later year that the report itself calls green, sustainable, low-carbon or climate-friendly. | Green CapEx of the reporting year. |
| `tr_green_capex_share_planned` | Planned green share | percentage | % | Planned share of CapEx the report itself calls green, sustainable, low-carbon or climate-friendly. | The share of the reporting year. |
| `tr_green_rnd` | Green R&D | currency_amount | - | R&D spending the report itself calls green, sustainable, low-carbon or climate-friendly. | Total R&D. |
| `tr_green_rnd_share` | Green share of R&D | percentage | % | The printed share of R&D the report itself calls green, sustainable, low-carbon or climate-friendly. | A share you would have to calculate. |
| `tr_new_coal_plant` | New coal power plant | enum | under_construction, approved, planned, no | What the report says about a new coal power plant; the most advanced one. `no` only when it says that none is built or planned. | The extension of an existing plant's life. |
| `tr_new_blast_furnace` | New blast furnace | enum | under_construction, approved, planned, no | What the report says about new blast furnace capacity; the most advanced one. `no` only when it says that none is built or planned. | The relining of an existing furnace. |
| `tr_new_oil_gas` | New oil or gas project approved | boolean | - | The report says that a new oil or gas field or project was approved. No only when the report says so. | Exploration without a decision. |
| `tr_new_oil_gas_year` | Year of approval | number | year, 1990 to 2050 | The year of that approval; of several the latest. | The year production starts. |
| `tr_board_body` | Responsible board body | string | - | The body of the supervisory board or board of directors the report names as responsible for climate, as printed. | A management committee. |
| `tr_board_updates` | Updates per year | number | count, 0 to 52 | How often a year the report says this body is informed about climate; quarterly is 4. | "Regularly" without a number. |
| `tr_board_reviews_targets` | Board reviews climate targets | boolean | - | The report says that the board or its committee monitors progress against the climate targets. No only when the report says so. | General oversight of sustainability. |
| `tr_board_approved_plan` | Board approved the plan | boolean | - | The report says that the board approved the climate transition plan. No only when the report says so. | Approval of the annual report. |
| `tr_board_climate_member` | Board member with climate expertise | boolean | - | The report names climate expertise of at least one board member. No only when the report says so. | Training for the whole board. |
| `tr_management_role` | Responsible in management | string | - | The highest position in management the report names as responsible for climate, as printed. | A board body. |
| `tr_offsets` | Use of carbon credits | enum | none, residual_only, counts_to_targets | What the report says: no credits, only for residual emissions, or counted towards the targets. | Credits sold to customers. |
| `tr_lobbying_report` | Report on climate lobbying | boolean | - | The report says that the company publishes a report on its climate lobbying. No only when the report says so. | Membership of associations alone. |

### Proxy, single fields that are new or split

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `px_women_pct` | Women on the board, share | percentage | % | The printed share of women among the directors up for election. | A share you would have to count. |
| `px_women_count` | Women on the board, number | number | count | The printed number of women among the directors up for election. | A count from names or photos. |
| `px_auditor_since` | Auditor since | number | year, 1800 to 2100 | The year since which the auditor has served, as printed. | The year of the lead partner. |
| `px_severance_termination` | Severance on termination | number | multiple | Multiple of salary plus bonus paid in cash on termination without cause. | The multiple after a change in control. |
| `px_severance_control` | Severance after change in control | number | multiple | Multiple of salary plus bonus paid in cash after a change in control. | The multiple without one. |
| `px_awards_vest_control` | Awards vest on change in control alone | boolean | - | Equity awards vest on a change in control without a second event. | Cash severance. |
| `px_cash_on_control` | Cash paid on change in control alone | boolean | - | Cash severance is paid on a change in control without a second event. | Equity awards. |
| `px_goals_printed` | Goals printed | boolean | - | The goal values of the last completed incentive plans are printed. | Goals of the coming year. |
| `px_results_printed` | Results printed | boolean | - | The results against those goals are printed. | The payout without the result. |
| `px_discretion_used` | Discretion used | boolean | - | The committee changed a payout by its own decision. | The right to do so. |
| `px_discretion_reason` | Reason for the discretion | string | - | The reason printed for that change. | - |
| `px_holder_talks` | Talks with shareholders after the vote | boolean | - | The statement describes talks with shareholders about the last say-on-pay vote. | Talks on other topics. |
| `px_changes_after_vote` | Changes after the vote | boolean | - | The statement names changes to pay made after the last say-on-pay vote. | Changes for other reasons. |
| `px_majority_proposal` | Shareholder proposal with a majority | boolean | - | The statement says that a shareholder proposal won a majority at the previous meeting. | Proposals of this meeting. |
| `px_proposal_done` | Majority proposal carried out | boolean | - | The statement says that this proposal was carried out. | A plan to look at it. |
| `px_supermajority_charter` | Supermajority for charter or bylaws | boolean | - | A supermajority is needed to change the charter or bylaws. | Mergers. |
| `px_supermajority_merger` | Supermajority for a merger | boolean | - | A supermajority is needed for a merger. | Charter or bylaws. |
| `px_audit_committee` | Audit committee | boolean | - | The board has an audit committee, also under another name or combined. | - |
| `px_pay_committee` | Compensation committee | boolean | - | The board has a compensation or remuneration committee, also under another name or combined. | - |
| `px_nomination_committee` | Nomination committee | boolean | - | The board has a nomination committee, also under another name or combined. | - |
| `px_bonus_cap` | Cap on the annual bonus | boolean | - | The annual bonus has a printed maximum payout. | The long-term plan. |
| `px_long_term_cap` | Cap on the long-term plan | boolean | - | The long-term incentive plan has a printed maximum payout. | The annual bonus. |
| `px_exec_pay_by_name` | Executive pay by name | boolean | - | The pay of every named executive is shown by component. | Totals only. |
| `px_director_pay_by_name` | Director pay by name | boolean | - | The pay of every non-executive director is shown by component. | Totals only. |
| `px_target_bonus` | Target annual bonus of the CEO | currency_amount | - | The CEO's target annual bonus as an amount. | The bonus paid. |
| `px_target_long_term` | Target long-term award of the CEO | currency_amount | - | The CEO's target long-term incentive award as an amount. | The value realised. |
| `px_ownership_guideline` | Share ownership required | boolean | - | Executives must hold a minimum of company shares. | A holding period only. |
| `px_unvested_count` | Unvested awards count | boolean | - | Unvested or unearned awards count towards that minimum. | - |
| `px_top_supplement` | Highest committee or chair fee | currency_amount | - | The highest committee or chair fee paid to one non-executive director. | The sum of all directors. |
| `px_top_supplement_total` | Total pay of that director | currency_amount | - | The total pay of that same director. | The pay of another director. |
| `px_auditor_reason` | Reason to keep the auditor | string | - | The reason printed for reappointing the auditor. | The recommendation alone. |
| `px_auditor_changed` | Auditor changed | boolean | - | The statement says that the auditor changed since the last annual meeting. | A change of the lead partner. |
| `px_auditor_change_reason` | Reason for the change | string | - | The reason printed for the change of auditor. | - |
| `px_peer_percentile` | Pay against peers, percentile | number | 0 to 100 | The CEO's total pay as a percentile of the peer group, as printed. | Target pay. |
| `px_min_vesting_years` | Shortest vesting period | number | years | Shortest time until the CEO's long-term awards vest. | The performance period. |
| `px_lead_partner_named` | Lead partner named | boolean | - | The lead audit partner is named. | The year, which is `lead_partner_years`. |

### Proxy, list `director`: one row per person up for election; row name = the name as printed

| Field | Name | Type | Unit or choices | Definition | Do not use |
|---|---|---|---|---|---|
| `pxd_independent` | Independent | boolean | - | The statement calls this person independent. No only when it says not independent. | Your own view. |
| `pxd_executive` | Executive | boolean | - | The person is an employee or executive of the company. | Former executives. |
| `pxd_mandates` | Board seats | number | count | As `mandates` of the catalogue today. | - |
| `pxd_attendance_pct` | Attendance | percentage | % | The printed share of meetings this person attended. | "At least 75 %". |
| `pxd_attended_75` | Attended at least 75 % | boolean | - | The statement says that this person attended at least 75 % of the meetings. No only when it says less. | - |
| `pxd_absence_reason` | Reason for absence | string | - | The reason printed for low attendance. | - |
| `pxd_since` | Director since | number | year, 1900 to 2100 | The year the person joined the board. | The year of a committee seat. |
| `pxd_board_chair` | Chairs the board | boolean | - | The person chairs the board. | A committee chair. The lead director. |
| `pxd_nomination_chair` | Chairs the nomination committee | boolean | - | The person chairs the nomination committee. | A plain member. |
| `pxd_pay_chair` | Chairs the compensation committee | boolean | - | The person chairs the compensation committee. | A plain member. |
| `pxd_audit_member` | Sits on the audit committee | boolean | - | The person is a member or the chair of the audit committee. | - |

## The search record of controversial activities (slice 5)

Today "nothing found" cannot be shown to anybody: the record does not say where was searched. Collecting evidence stores in addition:

- **The documents:** every document of the company with id, title, financial year, searched yes or no (a stored document that is not indexed is not searched), number of pages, the pages without readable text (no letter and no digit), and the language from `detect_language`. Pages are empty when the stored document has no page breaks. The list is stored once per collection, because every activity searches the same documents.
- **Whether the words fit the language:** yes when the language is English or German, no for another one, unknown when it was not recognised.
- **The earlier collections:** before a new collection replaces one, the earlier one is kept whole, in the same transaction, in a namespace of its own: `involvement_evidence_kept`, key `<company>:<year>:<version>`. `newest_year` and the rules preview never read it. `GET /api/companies/{ref}/involvement/collections?year=` lists the current collection and the kept ones of that year (default: the newest), newest first, each with `version`, `collected_at` and `current`; `version` is the stored version at the moment of the replacement. `GET /api/companies/{ref}/involvement/collections/{version}?year=` returns one; an unknown version is 404.

The step "Word search" of the trail lists the documents; a document that was not searched, a page without text and a language without search words are named there in amber. The Excel file gets a sheet `Searched documents`. For evidence collected earlier the step says `This search did not record its documents. Collect again.`

The verdicts do not change. The statements "no involvement", "none found" and "not sufficiently checked" follow tomorrow.

## What people see

- Argus Setup offers the nine schemas first, under `Standard`, in the order of the summary, and then the person's own schemas. Only the newest released version of each is offered. `presets/registry.py::SETUP_SCHEMAS` holds the nine ids in order, and each row of `GET /api/extraction/schemas` gets `setup`: `standard` for the nine, `own` for a schema that is no kind of extraction, no Theme Lab schema and no project copy, else null. `ReleasedSelect` shows the two groups `Standard` and `Own`; "Add schema" uses the same list. The other shipped schemas are not offered there; a project, a schedule and a run that use one keep working, and the Workbench still shows all of them.
- The names: `AI`, `Green revenue, CapEx and OpEx`, `EU Taxonomy`, `Nature`, `Executive pay`, `Green bonds`, `Proxy statement`, `Company profile`, `Transition`.

## Decisions taken (defaults; any can be changed before approval)

1. **Fields a calculation still needs stay for now**, although they are no facts: `gbf_use_category` (Green Bonds page), `seg_nace_share_pct` (segment checks, controversial activities), `cp_business_description` (company page, controversial activities). They leave with tomorrow's part.
2. **The controversial activities stay a step of their own** after the company profile; they need released segment revenue and search all documents.
3. **Old schemas are not removed.** Removal needs a dry run and the owner's yes.
4. **Stored values stay.** A field that leaves a schema keeps its values and its versions.
5. **The lists are read as the other list schemas are read**, one question per list. The new transition lists do not use the plan reader, and no alignment score reads them yet.
6. **Corrections** (R1 to R4) run on the company profile too, but leave the segment rows alone.
7. **Slices 1 to 4 merge one after the other, slice 2 before slice 3.** They share `registry.py`, `template_decisions.py`, `template_fill.py`, `template_fill.json`, `fact_vocabulary.py` and two test fixtures. Before its merge each takes in `origin/main`, runs `python scripts/template_fill.py` again and makes the fixtures anew; none is merged by hand.
8. **The gaps on the company page stay as they are.** "Company profile" is closed when `cp_business_description` and `cp_employees` are published, and its "in review" looks at these two only. When "Company profile" and "Revenue by segment" are both open and both asked for, only the profile run starts; it fills both. For "Revenue by segment" the newest run on `sch_segment_revenue` or `sch_company_profile` counts: while the profile run is going, both gaps are `running` with its run id, and the start answer gives that id for both. "Revenue by segment" alone still runs `sch_segment_revenue`.
9. **`sch_proxy` is its own file**, `presets/data/facts_proxy.json`; it imports nothing from StewardIQ. The 50 fields it shares with `voting_schema()` are equal to those, which a test checks.
10. **After the update an admin runs `arp extract presets install-builtins` once.** Without it Setup offers the old versions. The PR of slice 6 adds this to `docs/INSTALLATION.md` and `docs/CORP_AGENT_INSTRUCTIONS.md`.
11. **Stored names.** The list types of AI and Nature are called `ai_application` and `nature_goal`, because `sch_facts_esg_general` already has `ai_use` and `nature_target` and its stored names would steer the new lists.

## Non-goals

Assigning green categories, pay topics, uses of bonds or actions of the rule book; choosing one target of several; putting old yes/no answers together from the new facts; using `sch_proxy` in the Proxy Desk; feeding the new fields and lists of `sch_transition` into ratings or the alignment score (the 18 shared ids count as said above); the statements on controversial activities; the risk level of AI. All of this is tomorrow's list. No measurement: whether the texts read well is checked after the build in a run the owner approves. CI's usual golden runs stay, among them the company profile's.

## Slices

| Slice | Content | Rows |
|---|---|---|
| 1 | Executive pay, Green bonds, Nature, EU Taxonomy | AC-1, AC-2, AC-3, AC-4, AC-5, AC-6 |
| 2 | Green with the core, Company profile | AC-7, AC-8, AC-9, AC-10, AC-11, AC-33, AC-34, AC-39 |
| 3 | Transition | AC-13, AC-14, AC-15, AC-16 |
| 4 | AI and Proxy statement | AC-12, AC-17, AC-18, AC-19, AC-35 |
| 5 | Search record | AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-38 |
| 6 | Setup, names and the check over all nine | AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-36, AC-37 |

Each PR of slices 1 to 5 carries a `Rows:` line with its rows. Slice 6 has none, so every row is checked.

Slice 2 puts the core in its first commit, as `presets/green_core.py::core_fields()`, which Green, Company profile and Transition use. `sch_transition` is built on that branch or after its merge.

## Rows of earlier specs this replaces

The builder lists them in the PR by searching the hidden-test report for the ids that leave; the test-writer retires or rewrites them in the holdout repo. Known: rows on the 57 green fields and the green categories in the schema, `executive-pay-schema` rows on 91 fields and on the seven fields that leave, rows that count 30 green bond, 30 nature, 38 taxonomy and 2 company profile fields, and rows that count 17 shipped schemas.

## Tests this changes

These pin today's state and are updated to the new counts, ids and texts, each named in the PR: `test_ac12`, `test_ac16`, `test_ac70` and `test_ac71` on the schemas with their two fixtures, `len(PRESETS)` in `test_sector_kpis.py`, the exact set and the green snapshot in `test_presets_transition_capex.py`, and the preset tests of pay, green bonds, green, nature, taxonomy and company profile. Also `test_extraction_kinds.py`, `test_schema_cards.py`, `test_fact_vocabulary.py`, `test_esg_sector_facts.py`, and for Setup `ArgusProjectRules.test.tsx` and `ArgusProjectAddons.test.tsx`. Another existing test may change only where it pins a count, id, order, text or hash of one of the nine schemas, or the number of shipped schemas. Each is named in the PR with its reason; no test is deleted or loosened.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | signed in | `GET /api/extraction/presets/sch_facts_pay` | 87 fields; none of the seven ids that leave; the ids of "Pay, changed or split" are there, the ids they replace are not | holdout |
| AC-2 | signed in | `GET /api/extraction/presets/sch_facts_green_bonds` | 33 fields; `gbf_use_category` is there, no id starts with `gbf_pillar_` | holdout |
| AC-3 | signed in | `GET /api/extraction/presets/sch_nature_numbers` | 31 fields; the list `nature_goal` has the four ids of "Field texts"; `na_target_metric`, `na_target_base_year`, `na_target_year` are gone | holdout |
| AC-4 | signed in | `GET /api/extraction/presets/sch_eu_taxonomy` | 37 fields, without `eut_reporting_year`; the texts are those of `main` 909ff863 | holdout |
| AC-5 | must not change: the Green Bonds page; a bond report with counted values for `gbf_use_amount`, `gbf_use_category` and `gbf_avoided_co2` | its figures are calculated | the same pools and figures as on `main` 909ff863 | unit |
| AC-6 | must not change: a run on `sch_facts_pay` finished before this change | the run is opened | it shows its 91 fields and its values | holdout |
| AC-7 | signed in | `GET /api/extraction/presets/sch_green_lowcarbon` | 17 fields: the core of 12 and the five of `green_activity`; no instruction contains `green_categories_v1` | holdout |
| AC-8 | signed in | `GET /api/extraction/presets/sch_company_profile` | 24 fields: 5 `cp_*`, the 7 of `sch_segment_revenue`, the core of 12 | holdout |
| AC-9 | a company with an annual report, a stand-in model | a run on `sch_company_profile` | segment rows have the basis `segment:<name>`, and the single fields have their values, all in one run | unit |
| AC-10 | the run of AC-9; the model gives `capex_total` and one segment row without a period, and the quote of `capex_total` names only 2025 | the run ends | `capex_total` has the period 2025 and a `period_fill` correction; the segment row has no correction | unit |
| AC-11 | must not change: a run on `sch_segment_revenue` | it is started | the same seven fields and rows as on `main` 909ff863 | unit |
| AC-12 | signed in | `GET /api/extraction/presets/sch_ai` | name `AI`; 14 fields; the lists `ai_application`, `ai_supplier`, `ai_risk`, `ai_measure` with 1, 1, 4 and 4 | holdout |
| AC-13 | signed in | `GET /api/extraction/presets/sch_transition` | name `Transition`; 67 fields with the ids of "The transition schema"; the lists have 8, 6 and 3 | holdout |
| AC-14 | a steel company (ISIC 2410) and a hotel company (ISIC 5510) | the rules for who is asked are applied to `sch_transition` | the steel company is asked `tr_new_blast_furnace` and not `tr_new_coal_plant`; the hotel company none of the four `tr_new_*` and none of the three R&D fields | unit |
| AC-15 | a stand-in model that finds two targets and one net-zero pledge in a report | a run on `sch_transition` | three rows of `climate_goal`, each with its own target year; no row is chosen or left out | unit |
| AC-16 | must not change: a company with counted values of the old transition schemas and a finished run on `sch_transition` with counted values only in `tr_*`, `climate_goal`, `transition_action` and `phase_out` | `GET /api/companies/{ref}/transition` | the same answer as without that run | holdout |
| AC-17 | signed in | `GET /api/extraction/presets/sch_proxy` | name `Proxy statement`; 97 fields; the list `director` has 11; none of the 22 ids that leave, no id `director_<n>_*` | holdout |
| AC-18 | must not change: the Proxy Desk; a proxy statement and a stand-in model | its facts are read and the vote proposals made | the same facts, keys and proposals as on `main` 909ff863 | unit |
| AC-19 | a proxy statement with 12 persons, a stand-in model | a run on `sch_proxy` | 12 objects of `director`, named as printed | unit |
| AC-20 | a company with two indexed reports, one in French, one in English with the pages 3 and 7 empty, and a third document that is not indexed; `backend/scripts/` gets a seed for it | evidence is collected with a stand-in model | the overview names all three; the third as not searched; the two others with title, year, number of pages and language; the English one with the empty pages 3 and 7; the words fit the language for the English one only | holdout |
| AC-21 | as AC-20, the evidence is collected twice | `GET /api/companies/{ref}/involvement/collections` | two entries, newest first; the older one opens with its documents, items and answers | holdout |
| AC-22 | the seeded company `Involvement Demo Motors`, whose evidence has no such list | the trail of an activity is opened | the step says `This search did not record its documents. Collect again.` and the verdict is unchanged | holdout |
| AC-23 | as AC-20 | the Excel file is exported | sheet `Searched documents` has one row per document with the facts of AC-20 | holdout |
| AC-24 | as AC-20 | a person opens an activity and its step "Word search" | the documents are listed; the two empty pages, the French report and the document that was not searched are marked in amber with words, not by colour alone | evaluator |
| AC-25 | must not change: verdicts, for the seeded company `Involvement Demo Motors` | its overview is read | 1 involved, 1 limited, 1 stated, 19 derived | holdout |
| AC-26 | signed in, a new project | the schema choice in Setup is opened | the nine names of "What people see" in that order; none of `Sector KPIs`, `Transition capex` or another shipped schema | holdout |
| AC-27 | must not change: a project that uses a copy of `sch_transition_capex` | it is opened and run again | it works as before | holdout |
| AC-28 | a person in a new project | picks each of `AI`, `Transition` and `Proxy statement`, copies it and reloads | the project shows its copy with 14, 67 and 97 fields | holdout |
| AC-29 | the nine schemas | the core ids are compared | each of the 12 has the same version, text, type and unit in every schema that holds it | unit |
| AC-30 | the new fields | name, definition and "do not use" are searched | none contains `green_categories_v1`, `NACE` or `estimate`; `calculate` stands only in "do not use" and in `fp_metric_formula` | unit |
| AC-31 | an empty database, and one with the old versions | `arp extract presets install-builtins` is run | exit 0; in `GET /api/extraction/schemas/overview` the nine have the same latest and latest released version; the other shipped schemas are still there | holdout |
| AC-32 | the demo pack | a person opens Setup, Plan Assessments, the Green Bonds page, the Proxy Desk and a company page | Setup shows the nine; the other pages show the same figures as before | evaluator |
| AC-33 | must not change: a company with published `cp_business_description` and `cp_employees` and nothing else of the profile | its gaps are read | there is no gap "Company profile" | holdout |
| AC-34 | a company where "Company profile" and "Revenue by segment" are open | both are started together, then "Revenue by segment" again | one run, on `sch_company_profile`; both gaps are `running` with its id; the second start answers 409 `This extraction is already running.` | unit |
| AC-35 | `sch_proxy` and `voting_schema()` | the 50 shared ids are compared | same version, text, type and unit | unit |
| AC-36 | the changed schemas | each field is compared with `main` 909ff863 | the version is higher where text, type, choices or checks differ, and equal elsewhere; `open_entries` is empty for every field of the nine | unit |
| AC-37 | the new fields | their search words are read | at least one word each in English, German and French; two fields that were one before have different lists | unit |
| AC-38 | the workflow of `tests/state_models/test_involvement.py`; rule "a replaced collection stays readable" under the next free rule id | any order of collect, correct, reject and confirm | every replaced collection is still there and equals what it was when it was replaced | unit |
| AC-39 | a stand-in model reads one activity with revenue 10 and CapEx 5 for 2025 | a run on `sch_green_lowcarbon` | two objects of `green_activity`, each with its own `ga_measure` and `ga_amount`; no value has a conflict | unit |

Must not change: the Green Bonds page (AC-5), stored runs (AC-6), segment revenue (AC-11), transition figures (AC-16), the Proxy Desk (AC-18), verdicts (AC-25), gaps (AC-33), projects on old schemas (AC-27).
