# One schema for executive pay, its climate and ESG goals included

Status: Approved on 2027-01-01 by the coordinator under the owner's standing rule that decision cards follow the recommendation. The owner agreed the same day to one pay schema that takes over the existing pay fields, drops the duplicates and fills the gaps; he had the list of fields but had not gone through each.
Slug: `executive-pay-schema`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call, no change to stored values or stored runs.
Size: `M`, one slice, one PR. It says `Spec: executive-pay-schema`.

## Summary

For the analysts who judge executive pay, also from a climate and ESG view. Today pay is asked in three schemas: `sch_facts_pay` (22 fields), two object types of `sch_facts_esg_general` (21 fields) and one field of `sch_transition_numbers`. (A yes/no indicator of `transition_plan_indicators`, `tp_a_incentives_26`, also touches pay and stays.) None asks for the bonus, share awards or pension of each executive. After this change `sch_facts_pay` asks for all of it, with 91 fields in 5 object types, and the other two no longer ask about pay. Their descriptions say where pay is now, and the description is shown when a person picks a schema for a project.

## Basis (v2 `main` 018990a2)

- `backend/arp/presets/data/facts_pay.json` and `facts_esg_general.json` hold the object types and fields; `arp/presets/transition_numbers.py` builds the third schema.
- `backend/arp/schemas/data/template_fill.json` is written by `backend/scripts/template_fill.py`, never by hand.
- A rule reads only the values of one object. A rule marked `if_broken: "note"` shows a note and asks no question.
- `GET /api/extraction/schemas` lists every stored version without its description.
- Simplified ESRS (Delegated Regulation (EU) 2026/1563) asks about sustainability in incentive schemes in GOV-2, paragraph 14.

Tried without a model: the rules were tried on figures read by hand from seven reports. They raised no false question, left one note and noticed 8 of 8 planted misreadings. The search queries found 24 of 26 wanted pages in six reports; the queries were tuned on the same reports. How well a model reads the new fields is **not** measured.

## Decisions taken

1. **Every pay field lives in `sch_facts_pay`.** `pay_plan` and `pay_total` leave `sch_facts_esg_general`; `tn_pay_climate_weight_pct` leaves `sch_transition_numbers`.
2. **Every removed field has a successor**, named in "Where the removed fields went". These choices have none of their own: `other` of `pp_type`; `interim_step` and `other` of `pp_reference`, which are read as `group_target` and `operational`.
3. **Stored values stay** (decision 6 names the one effect on copies). Older versions of the schemas, the copies projects made of them and their values are untouched. A project reads by its version until a person takes the newer one.
4. **A measure is its own object.** The climate goal of a plan is one `pay_metric` with `fp_metric_class` = `climate`, so the list of ESG weights becomes one object per measure.
5. **Totals may be printed with or without pension.** `pay_r11` and `pay_r17` accept both, within 1 %; `pay_r11` also accepts one-off payments printed beside the two sums. A weight may be rounded: `pay_r03` allows half a percentage point.
6. **The words of the word list move to the new ids.** Copies of older versions lose their German and French words in the checked reading, which is off by default.
7. **A reader sees whether a measure can be checked from outside** (`fp_metric_outside_check`), at the owner's question of 2027-01-01: `published_figure`, `external_rating` or `internal_only`. Weight and multiplier stay apart: `fp_metric_integration` says which one a measure is, and `fp_metric_multiplier_applied` holds the factor of the year.
8. **Earlier design, realised value and planned design are never mixed** (owner, 2027-01-01). What was granted for a plan and what a tranche paid are separate fields. `fp_component_state` and `fp_metric_state` say whether terms applied or are planned, and whether a goal has ended, is running or is planned; each state is an object of its own. Amounts announced for the next year have their own fields, `fp_exec_planned_…`. A result, factor or payout on a goal that has not ended, or a payout on planned terms, becomes a question (`pay_r20` to `pay_r23`).
9. **The description is shown under the select** "Released schema version" once a version is picked. Nothing is shown for a schema without a description.

## The pay schema

| Object type | Field | Type, unit | Limits | Choices |
|---|---|---|---|---|
| `pay_component` | `fp_component_kind` | choice |  | `base`, `short_term`, `long_term`, `pension`, `other` |
| `pay_component` | `fp_component_state` | choice |  | `earlier`, `reporting_year`, `planned` |
| `pay_component` | `fp_component_terms_year` | number, year | 1900 to 2100 |  |
| `pay_component` | `fp_component_instrument` | choice |  | `cash`, `shares`, `options`, `mixed` |
| `pay_component` | `fp_component_target_pct_of_base` | % | 0 to 5000 |  |
| `pay_component` | `fp_component_cap_pct_of_target` | % | 100 to 1000 |  |
| `pay_component` | `fp_component_performance_years` | number, years | 0 to 20 |  |
| `pay_component` | `fp_component_vesting_years` | number, years | 0 to 20 |  |
| `pay_component` | `fp_component_payout_pct_of_target` | % | 0 to 1000 |  |
| `pay_component` | `fp_component_max_pct_of_base` | % | 0 to 10000 |  |
| `pay_component` | `fp_component_deferred_pct` | % | 0 to 100 |  |
| `pay_component` | `fp_component_holding_years` | number, years | 0 to 20 |  |
| `pay_component` | `fp_component_recipients` | choice |  | `managing_board`, `senior_management`, `wider_workforce` |
| `pay_component` | `fp_component_esg_weight_pct` | % | 0 to 100 |  |
| `pay_metric` | `fp_metric_class` | choice |  | `financial`, `share_price`, `climate`, `other_esg`, `strategic` |
| `pay_metric` | `fp_metric_state` | choice |  | `ended`, `running`, `planned` |
| `pay_metric` | `fp_metric_integration` | choice |  | `weight`, `multiplier`, `underpin`, `discretionary` |
| `pay_metric` | `fp_metric_weight_pct` | % | 0 to 100 |  |
| `pay_metric` | `fp_metric_multiplier_min` | number | 0 or more |  |
| `pay_metric` | `fp_metric_multiplier_max` | number | 0 or more |  |
| `pay_metric` | `fp_metric_target_level` | choice |  | `group_target`, `milestone`, `operational` |
| `pay_metric` | `fp_metric_quantified` | yes/no |  |  |
| `pay_metric` | `fp_metric_method_published` | yes/no |  |  |
| `pay_metric` | `fp_metric_outside_check` | choice |  | `published_figure`, `external_rating`, `internal_only` |
| `pay_metric` | `fp_metric_term` | choice |  | `short_term`, `long_term` |
| `pay_metric` | `fp_metric_esg_topic` | choice |  | `emissions`, `energy`, `low_carbon_business`, `nature`, `safety`, `workforce`, `customers`, `governance`, `mixed` |
| `pay_metric` | `fp_metric_scopes` | choice |  | `s1`, `s2`, `s1_2`, `s3`, `s1_2_3`, `other` |
| `pay_metric` | `fp_metric_group_weight_pct` | % | 0 to 100 |  |
| `pay_metric` | `fp_metric_weight_in_group_pct` | % | 0 to 100 |  |
| `pay_metric` | `fp_metric_group_measures` | number, count | 1 to 50 |  |
| `pay_metric` | `fp_metric_goal_text` | text |  |  |
| `pay_metric` | `fp_metric_threshold_value` | number | -1e+12 to 1e+12 |  |
| `pay_metric` | `fp_metric_target_value` | number | -1e+12 to 1e+12 |  |
| `pay_metric` | `fp_metric_maximum_value` | number | -1e+12 to 1e+12 |  |
| `pay_metric` | `fp_metric_result_value` | number | -1e+12 to 1e+12 |  |
| `pay_metric` | `fp_metric_result_before_adjustment` | number | -1e+12 to 1e+12 |  |
| `pay_metric` | `fp_metric_multiplier_applied` | number | 0 or more |  |
| `pay_metric` | `fp_metric_adjusted` | yes/no |  |  |
| `pay_metric` | `fp_metric_achievement_pct` | % | 0 to 1000 |  |
| `pay_metric` | `fp_metric_goal_year` | number, year | 1900 to 2100 |  |
| `executive` | `fp_exec_role` | choice |  | `ceo`, `cfo`, `other`, `board` |
| `executive` | `fp_exec_total_pay` | amount | 0 or more |  |
| `executive` | `fp_exec_base_salary` | amount | 0 or more |  |
| `executive` | `fp_exec_ownership_multiple` | number | 0 or more |  |
| `executive` | `fp_exec_pay_basis` | choice |  | `granted`, `earned`, `mixed` |
| `executive` | `fp_exec_benefits` | amount | 0 or more |  |
| `executive` | `fp_exec_pension` | amount | 0 or more |  |
| `executive` | `fp_exec_fixed_total` | amount | 0 or more |  |
| `executive` | `fp_exec_short_term` | amount | 0 or more |  |
| `executive` | `fp_exec_long_term` | amount | 0 or more |  |
| `executive` | `fp_exec_share_awards` | amount | 0 or more |  |
| `executive` | `fp_exec_option_awards` | amount | 0 or more |  |
| `executive` | `fp_exec_long_term_granted` | amount | 0 or more |  |
| `executive` | `fp_exec_long_term_realised` | amount | 0 or more |  |
| `executive` | `fp_exec_one_off` | amount | -1e+15 to 1e+15 |  |
| `executive` | `fp_exec_variable_total` | amount | 0 or more |  |
| `executive` | `fp_exec_severance` | amount | 0 or more |  |
| `executive` | `fp_exec_target_total` | amount | 0 or more |  |
| `executive` | `fp_exec_target_short_term` | amount | 0 or more |  |
| `executive` | `fp_exec_target_long_term` | amount | 0 or more |  |
| `executive` | `fp_exec_target_short_term_share_pct` | % | 0 to 100 |  |
| `executive` | `fp_exec_target_long_term_share_pct` | % | 0 to 100 |  |
| `executive` | `fp_exec_maximum_total` | amount | 0 or more |  |
| `executive` | `fp_exec_planned_base_salary` | amount | 0 or more |  |
| `executive` | `fp_exec_planned_target_total` | amount | 0 or more |  |
| `executive` | `fp_exec_planned_short_term` | amount | 0 or more |  |
| `executive` | `fp_exec_planned_long_term` | amount | 0 or more |  |
| `executive` | `fp_exec_actually_paid` | amount | -1e+15 to 1e+15 |  |
| `executive` | `fp_exec_ownership_required` | number, x | 0 to 100 |  |
| `executive` | `fp_exec_climate_share_total_pct` | % | 0 to 100 |  |
| `executive` | `fp_exec_climate_share_variable_pct` | % | 0 to 100 |  |
| `executive` | `fp_exec_esg_share_variable_pct` | % | 0 to 100 |  |
| `pay_safeguard` | `fp_safeguard_kind` | choice |  | `malus`, `clawback`, `severance_cap`, `ownership_guideline`, `change_in_control`, `post_employment_holding`, `max_total_pay`, `hedging_pledging_ban` |
| `pay_safeguard` | `fp_safeguard_applies` | yes/no |  |  |
| `pay_safeguard` | `fp_safeguard_limit_years` | number, years | 0 to 20 |  |
| `pay_safeguard` | `fp_safeguard_limit_multiple` | number, x | 0 to 100 |  |
| `pay_safeguard` | `fp_safeguard_limit_base` | choice |  | `salary`, `salary_and_bonus`, `total_pay` |
| `pay_safeguard` | `fp_safeguard_trigger` | choice |  | `single`, `double` |
| `pay_safeguard` | `fp_safeguard_used` | yes/no |  |  |
| `pay_governance` | `fp_gov_esg_in_pay` | yes/no |  |  |
| `pay_governance` | `fp_gov_climate_in_pay` | yes/no |  |  |
| `pay_governance` | `fp_gov_pay_ratio` | number, x | 0 to 20000 |  |
| `pay_governance` | `fp_gov_median_pay` | amount | 0 or more |  |
| `pay_governance` | `fp_gov_vote_support_pct` | % | 0 to 100 |  |
| `pay_governance` | `fp_gov_vote_year` | number, year | 1900 to 2100 |  |
| `pay_governance` | `fp_gov_changes_after_vote` | yes/no |  |  |
| `pay_governance` | `fp_gov_discretion_used` | yes/no |  |  |
| `pay_governance` | `fp_gov_discretion_reason` | text |  |  |
| `pay_governance` | `fp_gov_policy_deviation` | yes/no |  |  |
| `pay_governance` | `fp_gov_planned_changes` | text |  |  |
| `pay_governance` | `fp_gov_peers_named` | yes/no |  |  |

The definitions, search queries and search words are those of the data files; they are reading texts and may be reworded.

### Its rules

| Rule | On | Formula | When broken |
|---|---|---|---|
| `pay_r01` | `fp_component_max_pct_of_base` | `[fp_component_target_pct_of_base] <= [fp_component_max_pct_of_base]` | question for a person |
| `pay_r02` | `fp_metric_group_weight_pct` | `[fp_metric_weight_pct] <= [fp_metric_group_weight_pct]` | question for a person |
| `pay_r03` | `fp_metric_weight_in_group_pct` | `[fp_metric_group_weight_pct] * [fp_metric_weight_in_group_pct] / 100 - 0.5 <= [fp_metric_weight_pct] and [fp_metric_weight_pct] <= [fp_metric_group_weight_pct] * [fp_metric_weight_in_group_pct] / 100 + 0.5` | question for a person |
| `pay_r04` | `fp_metric_target_value` | `[fp_metric_threshold_value] <= [fp_metric_target_value] and [fp_metric_target_value] <= [fp_metric_maximum_value] or [fp_metric_maximum_value] <= [fp_metric_target_value] and [fp_metric_target_value] <= [fp_metric_threshold_value]` | question for a person |
| `pay_r05` | `fp_metric_result_value` | `0.2 * [fp_metric_target_value] <= [fp_metric_result_value] and [fp_metric_result_value] <= 5 * [fp_metric_target_value]` | note |
| `pay_r10` | `fp_exec_fixed_total` | `[fp_exec_base_salary] <= [fp_exec_fixed_total]` | question for a person |
| `pay_r11` | `fp_exec_variable_total` | `about([fp_exec_total_pay], [fp_exec_fixed_total] + [fp_exec_variable_total], 1 %) or about([fp_exec_total_pay], [fp_exec_fixed_total] + [fp_exec_variable_total] + [fp_exec_pension], 1 %) or about([fp_exec_total_pay], sum_found([fp_exec_fixed_total], [fp_exec_variable_total], [fp_exec_one_off]), 1 %) or about([fp_exec_total_pay], sum_found([fp_exec_fixed_total], [fp_exec_variable_total], [fp_exec_one_off], [fp_exec_pension]), 1 %)` | question for a person |
| `pay_r12` | `fp_exec_target_total` | `sum_found([fp_exec_target_short_term], [fp_exec_target_long_term]) < [fp_exec_target_total]` | question for a person |
| `pay_r13` | `fp_exec_maximum_total` | `[fp_exec_target_total] <= [fp_exec_maximum_total]` | question for a person |
| `pay_r14` | `fp_exec_climate_share_total_pct` | `[fp_exec_climate_share_total_pct] <= [fp_exec_climate_share_variable_pct]` | question for a person |
| `pay_r15` | `fp_exec_climate_share_variable_pct` | `[fp_exec_climate_share_variable_pct] <= [fp_exec_esg_share_variable_pct]` | question for a person |
| `pay_r16` | `fp_exec_total_pay` | `sum_found([fp_exec_base_salary], [fp_exec_benefits], [fp_exec_short_term], [fp_exec_long_term], [fp_exec_share_awards], [fp_exec_option_awards], [fp_exec_one_off]) <= 1.01 * [fp_exec_total_pay]` | question for a person |
| `pay_r17` | `fp_exec_total_pay` | `about(sum_found([fp_exec_base_salary], [fp_exec_benefits], [fp_exec_short_term], [fp_exec_long_term], [fp_exec_share_awards], [fp_exec_option_awards], [fp_exec_one_off]), [fp_exec_total_pay], 1 %) or about(sum_found([fp_exec_base_salary], [fp_exec_benefits], [fp_exec_short_term], [fp_exec_long_term], [fp_exec_share_awards], [fp_exec_option_awards], [fp_exec_one_off], [fp_exec_pension]), [fp_exec_total_pay], 1 %)` | note |
| `pay_r18` | `fp_exec_target_long_term_share_pct` | `[fp_exec_target_short_term_share_pct] + [fp_exec_target_long_term_share_pct] <= 100` | question for a person |
| `pay_r19` | `fp_metric_multiplier_applied` | `[fp_metric_multiplier_min] <= [fp_metric_multiplier_applied] and [fp_metric_multiplier_applied] <= [fp_metric_multiplier_max]` | question for a person |
| `pay_r20` | `fp_metric_result_value` | `[fp_metric_state] = "ended"` | question for a person |
| `pay_r21` | `fp_metric_multiplier_applied` | `[fp_metric_state] = "ended"` | question for a person |
| `pay_r22` | `fp_metric_achievement_pct` | `[fp_metric_state] = "ended"` | question for a person |
| `pay_r23` | `fp_component_payout_pct_of_target` | `[fp_component_state] = "earlier" or [fp_component_state] = "reporting_year"` | question for a person |
| `pay_r24` | `fp_exec_planned_target_total` | `sum_found([fp_exec_planned_base_salary], [fp_exec_planned_short_term], [fp_exec_planned_long_term]) <= 1.01 * [fp_exec_planned_target_total]` | question for a person |

## Where the removed fields went

| Removed | Now |
|---|---|
| `pp_type`, `pp_recipients` | `fp_metric_term` and `fp_component_kind`, `fp_component_recipients` |
| `pp_climate_link` | `own_weight`: `weight` with `fp_metric_weight_pct`; `part_of_group`: `weight` with `fp_metric_group_weight_pct`; `multiplier`; `gate`: `underpin`; `discretionary` (all in `fp_metric_integration`); `none`: no climate `pay_metric` in that plan, and `fp_gov_climate_in_pay` for the company |
| `pp_climate_weight_pct`, `tn_pay_climate_weight_pct` | `fp_metric_weight_pct` of a measure with `fp_metric_class` = `climate`; per executive `fp_exec_climate_share_variable_pct` |
| `pp_group_weight_pct`, `pp_group_measures` | `fp_metric_group_weight_pct`, `fp_metric_group_measures` |
| `pp_esg_weight_pct`, `pp_esg_weight_list` | `fp_component_esg_weight_pct`, one `pay_metric` per measure |
| `pp_metric`, `pp_metric_scopes`, `pp_reference` | name of the `pay_metric`, `fp_metric_scopes`, `fp_metric_target_level` |
| `pp_target_value`, `pp_achieved_value`, `pp_goal_year` | `fp_metric_target_value`, `fp_metric_result_value`, `fp_metric_goal_year` |
| `pt_climate_share_total_pct`, `pt_climate_share_variable_pct` | `fp_exec_climate_share_total_pct`, `fp_exec_climate_share_variable_pct` |
| `pt_target_total`, `pt_target_short_term`, `pt_target_long_term` | `fp_exec_target_total`, `fp_exec_target_short_term`, `fp_exec_target_long_term` |
| `pt_short_term_share_pct`, `pt_long_term_share_pct` | `fp_exec_target_short_term_share_pct`, `fp_exec_target_long_term_share_pct` |

## Non-goals

No model run, no golden case, no screen for pay, no change to the US vote questions or to `tp_a_incentives_26`, no migration of stored values, no reading of printed tables row by row.

## Rows of earlier specs this replaces

- `schema-per-extraction` AC-12 for the three schemas changed here: now AC-1, AC-3, AC-4; its list of field ids is updated for these three only. AC-71, the list of fields that are a plan or a fact: updated for the pay fields.
- `page-reading-fact-vocabulary` AC-53 (golden run on 20 pay facts) is not run again in this PR: paid model runs need the owner's yes. Its 20 facts ask only fields that stay.
- `page-reading-fact-vocabulary` AC-49, the part on `sch_facts_pay` (4 object types, 22 fields): now AC-1. Its part on `sch_facts_cement` stays.
- `esg-general-facts` AC-18, AC-21, AC-22, AC-23 (39 types, 246 fields, 54 rules, 55 fields for a hotel) and AC-25 (hash): now AC-3, AC-5, AC-6 and, for the hash, AC-16. The rules `esg_r60` to `esg_r65` and the one on `pt_short_term_share_pct` leave with their fields: the app served 62 rules and now serves 55 (48 of them in the data file). AC-27 no longer holds for `sch_facts_pay`.
- `sector-schemas` AC-59, the part on `sch_transition_numbers` (29 fields): now AC-4.
- `esg-sector-facts` AC-9 for `sch_facts_pay`, `sch_facts_esg_general` and `sch_transition_numbers`: these three are compared with this change instead of the earlier build.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | signed in | `GET /api/extraction/presets/sch_facts_pay` | 200; `object_types` are `pay_component`, `pay_metric`, `executive`, `pay_safeguard`, `pay_governance` in this order; the 91 `fields` have the ids of "The pay schema", in order | holdout |
| AC-2 | as AC-1 | as AC-1 | each field has the data type, unit and, in order, the `allowed_values` of the table in "The pay schema" | holdout |
| AC-3 | signed in | `GET /api/extraction/presets/sch_facts_esg_general` | 200; 37 `object_types` without `pay_plan` and `pay_total`; 225 `fields`, none with an id that starts with `pp_`, none of the seven `pt_` ids of the table above; 55 rules over all fields, with 55 different ids | holdout |
| AC-4 | signed in | `GET /api/extraction/presets/sch_transition_numbers` | 200; 28 `fields`: the list of `sector-schemas` without `tn_pay_climate_weight_pct`, in the same order | holdout |
| AC-5 | a company with ISIC code 5510 | the applicability rules of `sch_facts_esg_general` are applied | exactly 41 fields apply | unit |
| AC-6 | a company with ISIC code 2394, and one without a code | as AC-5 | all 225 fields apply to each | unit |
| AC-7 | signed in | the descriptions of `sch_facts_esg_general` and `sch_transition_numbers` are read from their presets | each contains `Executive pay facts` | holdout |
| AC-8 | the pay preset | the pay tables of six companies and the climate goals of three, as in `tests/test_pay_schema.py`, are checked by its rules | no rule is broken, except the note `pay_r17` for Mercedes-Benz | unit |
| AC-9 | the same figures with one misreading each, as in that test (seven of pay, one of a climate goal) | as AC-8 | at least one rule is broken for each of the eight | unit |
| AC-10 | `Share of the bonus in target pay` 60 % and `Share of the long-term award in target pay` 50 % for one executive | the rules are checked | `pay_r18` is broken; with 20 % and 70 % it is kept | unit |
| AC-11 | every rule of the pay preset | it is tried on its own examples | each example comes out as it states; each rule has one `kept` and one `broken` | unit |
| AC-12 | a stored schema with a description, and one with an empty description | `GET /api/extraction/schemas` | the row of the first has `description` with that text, the row of the second has `""` | holdout |
| AC-13 | a project without a schema; `sch_facts_esg_general` is released | in Setup a person picks it under "Released schema version", presses "Copy schema" and reloads | before the pick no description is shown; after it the page shows the text that names `Executive pay facts`; after the reload the project shows its copy, version 1, with 225 fields | holdout |
| AC-13a | a project with a schema | a person presses "Add schema" and picks a version | the description of that version is shown | unit |
| AC-14 | each field of the pay preset of type `number`, `percentage` or `currency_amount` | the word list `field_words.json` is read | each has at least one English, one German and one French phrase; no entry names a removed id | unit |
| AC-15 | `sch_facts_esg_general` version 1 is released and holds `pp_target_value` besides the 225 fields | the preset of this change is released as built-in | version 2 has 225 fields; version 1 still holds `pp_target_value` | unit |
| AC-16 | must not change: the 37 object types left in `sch_facts_esg_general` | their entries in the data file are compared with `main` 018990a2 | they are equal; checked once by the builder, kept by the hash in `tests/test_esg_general_facts.py` | unit |
| AC-17 | fixed pay 100, variable pay 200, pension 50 | the total is 300, 350 and 400 | `pay_r11` is kept, kept and broken | unit |
| AC-17c | fixed pay 100, variable pay 200, one-off payments 40, pension 50 | the total is 340, 390 and 440 | `pay_r11` is kept, kept and broken | unit |
| AC-17d | group weight 20 %, weight inside the group 33.33 % | the weight is 7, 6.67 and 9 % | `pay_r03` is kept, kept and broken | unit |
| AC-17a | a goal with a result, a factor or a payout in percent, one at a time | its state is `ended`, `running`, `planned` | `pay_r20`, `pay_r21` and `pay_r22` are kept for `ended` and broken for the other two | unit |
| AC-17b | terms with a payout in percent of target | their state is `earlier`, `reporting_year`, `planned` | `pay_r23` is kept, kept and broken | unit |
| AC-18 | must not change: the other 14 shipped schemas | `tests/test_esg_sector_facts.py` and the pinned field lists run | their hashes and field lists are as before | unit |
| AC-19 | must not change: the app with this change | `arp extract presets list` runs | it prints the same 17 ids in the same order as on `main` 018990a2 | holdout |

Must not change: the other 14 shipped schemas, the order of the preset list, stored versions, and therefore the copies projects made of them (AC-15, AC-16, AC-18, AC-19). The change holds no code that writes values.
