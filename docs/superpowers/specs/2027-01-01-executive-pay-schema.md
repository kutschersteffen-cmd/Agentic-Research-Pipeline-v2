# One schema for executive pay, its climate and ESG goals included

Status: Approved on 2027-01-01 by the coordinator. The owner agreed the same day to one pay schema that takes over the existing pay fields, drops the duplicates and fills the gaps; he had not yet gone through the single fields.
Slug: `executive-pay-schema`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call, no change to stored values or stored runs.
Size: `M`, one slice, one PR. It says `Spec: executive-pay-schema`.

## Summary

For the analysts who judge executive pay, also from a climate and ESG view. Today pay is asked in three schemas: `sch_facts_pay` (22 fields), two object types of `sch_facts_esg_general` (21 fields) and one field of `sch_transition_numbers`. None asks for the bonus, share awards or pension of each executive. After this change `sch_facts_pay` asks for all of it, with 79 fields in 5 object types, and the other two no longer ask about pay. Their descriptions say where pay is now, and the description is shown when a person picks a schema for a project.

## Basis (v2 `main` 018990a2)

- `backend/arp/presets/data/facts_pay.json` and `facts_esg_general.json` hold the object types and fields; `arp/presets/transition_numbers.py` builds the third schema.
- `backend/arp/schemas/data/template_fill.json` is written by `backend/scripts/template_fill.py`, never by hand.
- A rule reads only the values of one object. A rule marked `if_broken: "note"` shows a note and asks no question.
- `GET /api/extraction/schemas` lists every stored version without its description.
- Simplified ESRS (Delegated Regulation (EU) 2026/1563) asks about sustainability in incentive schemes in GOV-2, paragraph 14.

Tried without a model: the rules were tried on figures read by hand from seven reports. They raised no false question, left one note and noticed 8 of 8 planted misreadings. The search queries found 24 of 26 wanted pages in six reports; the queries were tuned on the same reports. How well a model reads the new fields is **not** measured.

## Decisions taken

1. **Every pay field lives in `sch_facts_pay`.** `pay_plan` and `pay_total` leave `sch_facts_esg_general`; `tn_pay_climate_weight_pct` leaves `sch_transition_numbers`.
2. **Nothing those fields asked is lost**; the table "Where the removed fields went" names the successor of each.
3. **Stored values stay.** Older versions of the schemas, the copies projects made of them and their values are untouched. A project reads by its version until a person takes the newer one.
4. **A measure is its own object.** The climate goal of a plan is one `pay_metric` with the topic `climate`, so the list of ESG weights becomes one object per measure.
5. **Totals may be printed with or without pension.** The sum rule accepts both.
6. **The words of the word list move to the new ids.** Copies of older versions lose their German and French words in the checked reading, which is off by default.
7. **The description is shown under the select** "Released schema version" once a version is picked. Nothing is shown for a schema without a description.

## The pay schema

| Object type | Fields, in order |
|---|---|
| `pay_component` (12) | `fp_component_`: `kind`, `instrument`, `target_pct_of_base`, `cap_pct_of_target`, `performance_years`, `vesting_years`, `payout_pct_of_target`, `max_pct_of_base`, `deferred_pct`, `holding_years`, `recipients`, `esg_weight_pct` |
| `pay_metric` (23) | `fp_metric_`: `class`, `integration`, `weight_pct`, `multiplier_min`, `multiplier_max`, `target_level`, `quantified`, `method_published`, `term`, `esg_topic`, `scopes`, `group_weight_pct`, `weight_in_group_pct`, `group_measures`, `goal_text`, `threshold_value`, `target_value`, `maximum_value`, `result_value`, `result_before_adjustment`, `adjusted`, `achievement_pct`, `goal_year` |
| `executive` (26) | `fp_exec_`: `role`, `total_pay`, `base_salary`, `ownership_multiple`, `pay_basis`, `benefits`, `pension`, `fixed_total`, `short_term`, `long_term`, `share_awards`, `option_awards`, `one_off`, `variable_total`, `severance`, `target_total`, `target_short_term`, `target_long_term`, `target_short_term_share_pct`, `target_long_term_share_pct`, `maximum_total`, `actually_paid`, `ownership_required`, `climate_share_total_pct`, `climate_share_variable_pct`, `esg_share_variable_pct` |
| `pay_safeguard` (7) | `fp_safeguard_`: `kind`, `applies`, `limit_years`, `limit_multiple`, `limit_base`, `trigger`, `used` |
| `pay_governance` (11) | `fp_gov_`: `esg_in_pay`, `climate_in_pay`, `pay_ratio`, `median_pay`, `vote_support_pct`, `vote_year`, `changes_after_vote`, `discretion_used`, `discretion_reason`, `policy_deviation`, `peers_named` |

Choices that grew: `fp_metric_integration` gains `discretionary`, `fp_exec_role` gains `board`, `fp_safeguard_kind` gains `change_in_control`, `post_employment_holding`, `max_total_pay` and `hedging_pledging_ban`. No choice is removed.

The texts, units, limits and rules are those of `facts_pay.json` in the PR.

## Where the removed fields went

| Removed | Now |
|---|---|
| `pp_type`, `pp_recipients` | `fp_metric_term` and `fp_component_kind`, `fp_component_recipients` |
| `pp_climate_link` | `fp_metric_integration` with `fp_metric_group_weight_pct` |
| `pp_climate_weight_pct`, `tn_pay_climate_weight_pct` | `fp_metric_weight_pct` of a measure with `fp_metric_esg_topic` = `climate`; per executive `fp_exec_climate_share_variable_pct` |
| `pp_group_weight_pct`, `pp_group_measures` | `fp_metric_group_weight_pct`, `fp_metric_group_measures` |
| `pp_esg_weight_pct`, `pp_esg_weight_list` | `fp_component_esg_weight_pct`, one `pay_metric` per measure |
| `pp_metric`, `pp_metric_scopes`, `pp_reference` | name of the `pay_metric`, `fp_metric_scopes`, `fp_metric_target_level` |
| `pp_target_value`, `pp_achieved_value`, `pp_goal_year` | `fp_metric_target_value`, `fp_metric_result_value`, `fp_metric_goal_year` |
| `pt_climate_share_total_pct`, `pt_climate_share_variable_pct` | `fp_exec_climate_share_total_pct`, `fp_exec_climate_share_variable_pct` |
| `pt_target_total`, `pt_target_short_term`, `pt_target_long_term` | `fp_exec_target_total`, `fp_exec_target_short_term`, `fp_exec_target_long_term` |
| `pt_short_term_share_pct`, `pt_long_term_share_pct` | `fp_exec_target_short_term_share_pct`, `fp_exec_target_long_term_share_pct` |

## Non-goals

No model run, no golden case, no screen for pay, no change to the US vote questions, no migration of stored values, no reading of printed tables row by row.

## Rows of earlier specs this replaces

- `page-reading-fact-vocabulary` AC-49, the part on `sch_facts_pay` (4 object types, 22 fields): now AC-1. Its part on `sch_facts_cement` stays.
- `esg-general-facts` AC-18, AC-21, AC-22, AC-23 (39 types, 246 fields, 54 rules, 55 fields for a hotel) and AC-25 (hash): now AC-3, AC-5, AC-6. AC-27 no longer holds for `sch_facts_pay`.
- `sector-schemas` AC-59, the part on `sch_transition_numbers` (29 fields): now AC-4.
- `esg-sector-facts` AC-9 for `sch_facts_pay`, `sch_facts_esg_general` and `sch_transition_numbers`: these three are compared with this change instead of the earlier build.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | signed in | `GET /api/extraction/presets/sch_facts_pay` | 200; `object_types` are `pay_component`, `pay_metric`, `executive`, `pay_safeguard`, `pay_governance` in this order; the 79 `fields` have the ids of "The pay schema", in order | holdout |
| AC-2 | as AC-1 | as AC-1 | the `allowed_values` of `fp_metric_integration`, `fp_exec_role` and `fp_safeguard_kind` contain every value they had on `main` 018990a2 and the added ones named above | holdout |
| AC-3 | signed in | `GET /api/extraction/presets/sch_facts_esg_general` | 200; 37 `object_types` without `pay_plan` and `pay_total`; 225 `fields`, none with an id that starts with `pp_`, none of the seven `pt_` ids of the table above | holdout |
| AC-4 | signed in | `GET /api/extraction/presets/sch_transition_numbers` | 200; 28 `fields`: the list of `sector-schemas` without `tn_pay_climate_weight_pct`, in the same order | holdout |
| AC-5 | a company with ISIC code 5510 | the applicability rules of `sch_facts_esg_general` are applied | exactly 41 fields apply | unit |
| AC-6 | a company with ISIC code 2394, and one without a code | as AC-5 | all 225 fields apply to each | unit |
| AC-7 | signed in | the descriptions of `sch_facts_esg_general` and `sch_transition_numbers` are read from their presets | each contains `Executive pay facts` | holdout |
| AC-8 | the pay preset | the pay tables of six companies and the climate goals of three, as in `tests/test_pay_schema.py`, are checked by its rules | no rule is broken, except the note `pay_r17` for Mercedes-Benz | unit |
| AC-9 | the same figures with one misreading each, as in that test | as AC-8 | at least one rule is broken for each | unit |
| AC-10 | `Share of the bonus in target pay` 60 % and `Share of the long-term award in target pay` 50 % for one executive | the rules are checked | `pay_r18` is broken; with 20 % and 70 % it is kept | unit |
| AC-11 | every rule of the pay preset | it is tried on its own examples | each example comes out as it states; each rule has one `kept` and one `broken` | unit |
| AC-12 | a stored schema with a description | `GET /api/extraction/schemas` | its row has `description` with that text | holdout |
| AC-13 | a project without a schema; `sch_facts_esg_general` is released | in Setup a person picks it under "Released schema version" | the page shows its description, which names `Executive pay facts`; before the pick it does not show it | holdout |
| AC-14 | every number field of the pay preset | the word list `field_words.json` is read | each has at least one English, one German and one French phrase | unit |
| AC-15 | `sch_facts_esg_general` as released on `main` 018990a2 with a stored value of `pp_target_value` | `arp extract presets install-builtins` runs | the earlier version still has its 246 fields and the stored value is unchanged | holdout |
| AC-16 | must not change: the 37 object types left in `sch_facts_esg_general` | their entries in the data file are compared with `main` 018990a2 | they are equal | unit |

Must not change: the other 14 shipped schemas, the order of the preset list, stored values and project copies (AC-15, AC-16).
