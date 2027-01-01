# One schema for the transition of a company

Status: Draft
Slug: `one-transition-schema`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call, no code that changes or deletes stored values.
Size: `L`, two slices, one PR each. Both say `Spec: one-transition-schema`; see "Slices". Slice 1 changes the code that reads the values, slice 2 brings the schema and takes the five out. After slice 1 the app works with the five old schemas.

## Summary

For the analysts who judge transition plans. Today ARP asks about the transition of a company in five shipped schemas with 147 fields, several of them twice. After this change one schema, `sch_transition`, asks 62 fields and calculates 4 more. The five old schemas are no longer shipped or offered. Values that were read with them stay and keep counting.

The owner decided on 2027-01-01: one schema for transition, 60 fields, nothing on the just transition; the same day he asked for climate governance and oversight, which adds 6 fields. This is the first of three changes that reduce the 17 shipped schemas to nine; the AI schema with the removal of four others, and the move of the Green Bonds page, each get a spec of their own.

## Basis (v2 `main` 7e4e3e9f)

- The five schemas: `transition_plan_indicators` (72 fields), `sch_transition_capex` (15), `sch_transition_plan_actions` (23), `sch_transition_delivery_kpis` (9), `sch_transition_numbers` (28). Three emission fields stand in two of them.
- `extraction/pipeline.py` sends a field to the plan reader when the schema has the id `sch_transition_plan_actions`. That reader opens only documents of the type transition plan.
- `domains/transition/argus_values.py::argus_companies` gives the plan assessments and the ratings their values, by field id.
- The share of "says" and "does" is the share of Yes among the answered questions of `transition_data/data/indicators.json` (64 questions).
- `backend/arp/schemas/data/template_fill.json` is written by `backend/scripts/template_fill.py`, never by hand.

## The schema

`sch_transition`, name `Transition`. Fields in this order. A field without a mark keeps its id, type, unit, choices, texts and rules from today; only rules that name a removed field go.

| Group | Fields |
|---|---|
| Targets (9) | `tn_near_kind`, `tn_near_target_year`, `tn_near_base_year`, `tn_near_reduction_pct`, `tn_near_scopes`, `tn_near_base_emissions`, `tn_near_set_year` (new), `tn_near_sbti` (new), `tn_netzero_year` |
| Emissions (5) | `tp_h_scope1_emissions`, `tp_h_scope2_emissions`, `tp_h_scope3_emissions`, `tn_assurance`, `tn_framework_aligned` |
| Capex (6) | `tc_capex_total`, `tc_lowcarbon_capex`, `tc_lowcarbon_capex_share_pct`, `tc_capex_total_planned`, `tc_lowcarbon_capex_planned`, `tc_lowcarbon_capex_share_pct_planned` |
| Research (4) | `tc_rnd_total`, `tc_lowcarbon_rnd`, `tc_lowcarbon_rnd_share_pct`, `tc_lowcarbon_rnd_early` |
| New fossil plants (3) | `tc_new_unabated_coal`, `tc_new_blast_furnace`, `tc_new_oil_gas_project` |
| Actions (13) | `ta_action_text`, `ta_action_id`, `ta_action_status`, `ta_action_year`, `ta_action_region`, `ta_action_ghg_saving`, `ta_action_capex_needed`, `ta_action_capex_allocated`, `ta_operates_eu`, `ta_operates_us`, `ta_operates_cn`, `ta_assumed_carbon_price`, `ta_assumed_h2_cost` |
| Phase-out (4) | `ta_phaseout_activity`, `ta_phaseout_share_pct`, `ta_phaseout_year`, `ta_phaseout_method` |
| Sector progress (9) | `tc_alt_fuel_share_pct`, `tc_nh3_electrolytic_pct`, `tc_meoh_electrolytic_pct`, `tc_electrolysis_lc_power_pct`, `tc_ccs_capex_share_pct`, `tc_zev_sales_share_pct`, `tc_fleet_lc_share_pct`, `tc_saf_share_pct`, `tc_ship_lc_fuel_share_pct` |
| Governance (7) | `tp_a_accountability_21`, `tn_gov_board_body` (new), `tn_gov_board_updates` (new), `tn_gov_reviews_targets` (new), `tn_gov_approves_plan` (new), `tp_a_skills_17`, `tn_gov_management_role` (new) |
| Questions (2) | `tp_a_offsetting_13`, `tp_a_engagement_86` |
| Calculated (4) | `tn_netzero_target`, `tn_interim_target`, `tn_scope12_disclosed`, `tn_scope3_disclosed` |

New fields:

| Field | Type | Meaning |
|---|---|---|
| `tn_near_set_year` | number, year, 1990 to 2035 | The calendar year the near-term target was set or published. Empty when the report does not state it. |
| `tn_near_sbti` | choice: `validated`, `committed`, `expired_or_removed`, `not_submitted` | Where the near-term target stands with the SBTi, as `ct_sbti` of `sch_facts_esg_general` defines the four choices. |
| `tn_gov_board_body` | choice: `full_board`, `sustainability_committee`, `other_committee` | The highest body of the supervisory board or board of directors that the report names as responsible for climate. Empty when none is named. |
| `tn_gov_board_updates` | number, count, 0 to 52 | How often a year that body is informed about climate; quarterly is 4. Empty when the report only says "regularly". |
| `tn_gov_reviews_targets` | choice: `yes`, `general_only`, `no` | Whether the board or its committee monitors progress against the climate targets, as `gb_reviews_targets` of `sch_facts_esg_general` defines the choices. |
| `tn_gov_approves_plan` | choice: `yes`, `general_only`, `no` | Whether the board approved the climate transition plan, as `gb_approves_plan` defines the choices. |
| `tn_gov_management_role` | choice: `ceo`, `other_executive`, `below_executive` | The highest position in management that the report names as responsible for climate. Empty when none is named. |

Climate in executive pay is part of governance too; it is read by the pay schema and not asked twice.

Who is asked what:

| Fields | Companies (ISIC prefix) |
|---|---|
| Research | Steel `241`, Cement `2394`, Aviation `511`, Shipping `501`, `502` |
| `tc_new_unabated_coal` | Power & Utilities `351` |
| `tc_new_blast_furnace` | Steel `241` |
| `tc_new_oil_gas_project` | Oil & Gas Upstream `061`, `062` |
| Actions, Phase-out | every transition-barrier sector, as today |
| Sector progress | the sectors of each field, as today |
| all others, Capex included | every company |

## Decisions taken

Slice 1:

1. **28 plan questions remain**: 4 are asked, 22 are answered from figures, 2 come from other schemas (table below). The other 36 go, both on the just transition among them. `indicators.json` keeps its 64 rows and marks the 28; `overlays` uses only those. So old runs in Ask and the wording of stored answers stay as they are. A project's stored edit of one of the 36 is kept but neither shown nor counted; an edit of a question answered from figures changes its wording only. Until slice 2 the schema composed in Transition Intel asks the 36 in their original wording.
2. **A missing answer is not a No.** An answer from figures is Yes or No only by the table below, else open. Open questions are in neither part of the share, as today.
3. **Who wins:** an analyst's input; else, of the stored old answer and the answer from figures, the later one. Later means `CompanyFact.valid_from`; of several figures the latest counts, and for "searched" the `created_at` of the not-found reading. So a stored answer is replaced only by a later figure. A criterion that was open may now be answered from figures or from a copy, so a rating can change.
4. **Plan assessments, ratings and the company page use the same answers**, made in one function that `argus_companies` and the company page call. It always loads the same fixed set of figure fields and applies `_pick` and `_fresh` to that set, whoever calls it. The page's two notes on net zero use it too; they read `tp_a_ambition_3` today. A rating that uses one of the 36 reads its stored value; no new one is read.
5. **Values from a project's copy count.** A copy gives every field a new id and keeps the old one as `source_field_id`. Plan assessments, ratings and the company page read both: `copies_of()` widens their queries. For one company and period the newest value counts. For actions, assumptions and phase-outs, which are lists, only the rows of the schema that read the document last count, so two copies never list an action twice.

Slice 2:

6. **One near-term target, from any report.** The list `ta_target_*` is not scored any more, because it came only from transition plan documents. `score_targets` scores the one target of the `tn_near_*` fields, all from the newest period that has a counted `tn_near_reduction_pct`. Target and progress no longer need a plan document; phase-outs still do. Scopes `1+2` are scored as `S1+2` was, and the formulas stay. Without `tn_near_set_year` the target counts as set in the year of that period; if that leaves it neither past nor running, the reason is `The report does not say when the target was set`. No score, with this reason: kind not `absolute`: `Intensity target: progress not computed`; scopes `1+2+3`: `Scope 3 target: progress not computed`; scopes `1` or `3`: `Only Scope 1 and 2 targets are scored`. Stored `ta_target_*` values stay.
7. **The plan reader is chosen by field, not by schema.** A field goes to it when its own id or its `source_field_id` is one of `plan_actions.py`, without `ta_operates_*`; its rows are stored under its own id. The page that shows how a value was read recognises such rows the same way. So `sch_transition` may be copied into a project, which the two old plan schemas may not.
8. **Corrections** (R1 to R4) run on `sch_transition`, but leave the plan reader's rows alone.
9. **The old ids are replaced, not reused.** `REPLACED_PRESETS` in `presets/registry.py` names the five. `GET /api/extraction/schemas` leaves them out, and so do `GET /api/extraction/schemas/overview` and the schema cards, so no select offers them; a stored version still opens by its id. They are not installed, and publishing under one of them is refused as for a shipped id.
10. **Starting a transition plan run uses `sch_transition`**: the start page `#/argus/new/transition_plan`, `POST /api/extraction/start` with the profile `transition_plan`, a stored schedule with that profile, the gap "Transition values" and the schema composed in Transition Intel.
11. **The old builder functions stay in the code** and `sch_transition` picks its fields from them. Three other presets and the golden sets use them too; the golden sets (`golden_set/retrieval.py`, `golden_set/transition_plan.py` and the lookups in `cli/golden_set.py`) call `filled()` on the old builder and keep their cases and thresholds, and `scripts/template_fill.py` still fills the old builders. They go when nothing uses them.
12. **18 fields get a new version**, because a released version cannot be changed: the 13 capex, research and new-plant fields, since who is asked changes, and five sector-progress fields that get a `group` in a schema of this size (`tc_nh3_electrolytic_pct`, `tc_meoh_electrolytic_pct`, `tc_electrolysis_lc_power_pct`, `tc_ccs_capex_share_pct`, `tc_zev_sales_share_pct`). The groups of the table above are headings, they do not change `group`.

## Answers from figures

"Found" means a counted value (approved, accepted by rule or edited), from the newest period as `_pick` and `_fresh` choose it today. "Searched" means: no counted value, and the newest stored reading, trial runs left out, says not found. A figure that waits for a person is neither. Only `tp_a_progress_66` to `_69` count the different years of all counted values.

| Question | Yes | No |
|---|---|---|
| `tp_a_headline_1` | `tn_near_kind` is `absolute` | it is `intensity`, or searched |
| `tp_a_ambition_3` | `tn_netzero_year` found | searched |
| `tp_a_ambition_4` | `tn_netzero_year` is 2050 or earlier | it is later, or searched |
| `tp_a_ambition_5` | `tn_near_kind` `absolute`, `tn_near_reduction_pct` 50 or more, `tn_near_target_year` 2030 or earlier | all three found and one misses, or one of them searched |
| `tp_a_coverage_6`, `_7`, `_8` | `tn_near_kind` `absolute` and `tn_near_scopes` names scope 1, 2 or 3 | both found and one misses, or one of them searched |
| `tp_a_pathway_11` | `tn_near_target_year` found | searched |
| `tp_a_structure_15` | `tn_gov_management_role` found | searched |
| `tp_a_accountability_22` | `tn_gov_board_updates` is 4 or more | it is lower, or searched |
| `tp_a_management_33` | a `ta_action_ghg_saving` found | never |
| `tp_a_production_40` | `tc_lowcarbon_capex` or `tc_lowcarbon_capex_planned` above 0 | both searched or 0 |
| `tp_a_planning_42` | `tc_lowcarbon_capex_planned` or `tc_lowcarbon_capex_share_pct_planned` found | both searched |
| `tp_a_fossil_fuels_52` | a `ta_phaseout_activity` found | never |
| `tp_a_emissions_59`, `_60`, `_61` | emissions of scope 1, 2 or 3 found | searched |
| `tp_a_progress_66` | `tp_h_scope1_emissions` found for 2 years or more | found for 1 year, or searched |
| `tp_a_progress_67`, `_68`, `_69` | emissions of scope 1, 2 or 3 found for 5 years or more | found for 1 to 4 years, or searched |
| `tp_a_capex_75` | `tc_lowcarbon_capex` found | searched |
| `tp_a_incentives_26` | `fp_gov_climate_in_pay` of the pay schema is yes | it is no |
| `tp_a_revenues_81` | `green_revenue_total` found | searched |

An answer from figures carries the status and the citation of the first figure it uses; a No because of "searched" carries none. Its wording is a little narrower than the old question: `tp_a_incentives_26` now says that climate counts in pay, not how much. Two answers never become No, because the plan reader may not have had a plan to read.

## What people see

- Setup offers `Transition` once, and none of the five old schemas.
- Plan Assessments show 28 questions. The share of "says" counts 14 questions, the share of "does" 14 (today 30 and 34). The new shares are not comparable with older ones.
- "How complete the data is" shows one bar, `Transition`, instead of four. It counts the read fields the company is asked; without an ISIC code only those every company is asked.
- The company page in Data Hub, section "Plan alignment", shows one target. The link from actions to the barriers works as today.
- Ask keeps answering about the newest finished run on the old plan schema. It does not know runs on `Transition` yet; that is a follow-up.

## Non-goals

No model run and no measurement of how well the schema is read; paid runs need the owner's yes. No migration or deletion of stored values or versions, no change to Ask, to Transition Barriers, to the rule book, to voting rules or to the other 12 shipped schemas. `openwiki/` is regenerated by its weekly run.

## Slices

Slice 1, the readers. Its PR carries this line:

`Rows: AC-15, AC-16a, AC-16b, AC-16c, AC-16d, AC-17, AC-18, AC-19, AC-20, AC-24, AC-25, AC-33, AC-34, AC-35`

Slice 2, the schema, the target and the removal of the five. Its PR has no `Rows:` line, so every row is checked.

## Rows of earlier specs this replaces

The builder lists them in the PR by searching the hidden-test report for the five ids; the test-writer retires or rewrites them in the holdout repo. Known: `sector-schemas` AC-59 and the rows on `sch_transition_numbers`; `executive-pay-schema` AC-4, AC-7 for `sch_transition_numbers`, and AC-19 (17 ids); `schema-per-extraction` AC-12 for the five; the rows of `transition-plan-alignment` and its delivery spec that build a target from `ta_target_*`; the rows that count 64 indicators.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | signed in | `GET /api/extraction/presets/sch_transition` | 200; name `Transition`; the 66 `fields` have the ids of "The schema", in order; the last four have `computed_from` | holdout |
| AC-2 | signed in | `GET /api/extraction/presets/<id>` for each of the five old ids | 404 | holdout |
| AC-3 | the app | `arp extract presets list` | 13 ids: the earlier 17 without the five, and `sch_transition` where `transition_plan_indicators` stood; the order of the others is unchanged | holdout |
| AC-4 | AC-1 | the seven new fields are read | type, limits and choices are those of "New fields" | holdout |
| AC-5 | must not change: the 59 other fields | each is compared with the field of the same id on `main` 7e4e3e9f | same data type, unit, allowed values, limits and description | unit |
| AC-6 | companies with ISIC code 5510, 2410, 2394, 3510 and 0610 | the rules for who is asked are applied | each is asked exactly the fields of "Who is asked what"; the one with 5510 exactly 29, without the calculated ones | unit |
| AC-7 | the 13 shipped schemas | they are searched for `just transition`, in any case | no field id, name, description or instruction contains it | holdout |
| AC-8 | a project's copy of `sch_transition`, made with "Copy schema"; a steel company with one transition plan and one annual report; a stand-in model | a run | the copies of `ta_action_*`, `ta_assumed_*` and `ta_phaseout_*` are asked once, with the plan, and stored under the copy's ids; all other fields are asked as single fields | unit |
| AC-9 | the same company without a plan document | a run | the run completes; it has no row of `ta_action_*`; the other fields are read | unit |
| AC-10 | a steel company (ISIC 2410) without a plan document; counted values for 2025: `absolute`, `1+2`, 50 %, target year 2030, base year 2019, base emissions 100 tCO2e; Scope 1 60 and Scope 2 25 tCO2e in 2025, and no set year | `GET /api/companies/{ref}/transition` | one target with kind null and no score, reason `The report does not say when the target was set` | holdout |
| AC-11 | as AC-10, the target's values are for 2023 | as AC-10 | kind `running`, score 100 | holdout |
| AC-12 | as AC-10 with `tn_near_set_year` 2020 | as AC-10 | kind `running`, score 60 | holdout |
| AC-13a | as AC-11 with kind `intensity` | as AC-10 | no score, reason `Intensity target: progress not computed` | holdout |
| AC-13b | as AC-11 with scopes `1+2+3` | as AC-10 | no score, reason `Scope 3 target: progress not computed` | holdout |
| AC-13c | as AC-11 with scopes `1` | as AC-10 | no score, reason `Only Scope 1 and 2 targets are scored` | holdout |
| AC-14 | only stored `ta_target_*` values | as AC-10 | `targets` is empty; the values are still listed in the company's Data Hub facts | holdout |
| AC-15 | each row of "Answers from figures" | the figures for Yes, for No, and a figure that waits for a person are stored in turn | the answer is Yes, No and open; for the two rows with "never" the second case is open | unit |
| AC-16a | a stored old answer No to `tp_a_ambition_3`, and a counted `tn_netzero_year` 2045 read after it | the company's plan assessment is read | the answer is Yes, with the citation of the net-zero year | holdout |
| AC-16b | as AC-16a, the old answer was read after the year | as AC-16a | the answer is No | holdout |
| AC-16c | as AC-16a with an analyst's input No | as AC-16a | the answer is No | holdout |
| AC-16d | as AC-16a, the net-zero year was read with a project's copy of the schema | as AC-16a | the answer is Yes | holdout |
| AC-17 | a company with stored old answers only, one of them No to `tp_a_just_transition_53` | its plan assessment is read | the shares count only the 28 questions; this No is in neither | holdout |
| AC-18 | a company with a counted capex total and no answer to any question | its plan assessment is read | both shares are empty, not 0 % | holdout |
| AC-19 | signed in, a climate transition project, also one with a stored edit of `tp_a_biosphere_55` | its plan indicators are listed | 28 questions, 14 `talk` and 14 `walk` | holdout |
| AC-20 | must not change: a rating with two criteria, `tp_a_ambition_3` and `tp_a_management_34`, both answered Yes by the old schema, no figures stored | the rating is calculated | the full score; both criteria have their value | holdout |
| AC-21 | a database in which the old schemas were released; the built-in schemas are installed again | `GET /api/extraction/schemas` | `sch_transition` is in the list with a released version; none of the five old ids is | holdout |
| AC-22a | a project that uses a copy of `sch_transition_capex` | the project is opened | it shows its fields and values as before | holdout |
| AC-22b | a finished run on `transition_plan_indicators` | the run is opened, and Ask is asked for the newest transition plan assessment | both answer with the figures they gave before this change | holdout |
| AC-23 | an empty database | the built-in schemas are installed | `sch_transition` is there; none of the five old ids is | holdout |
| AC-24 | must not change: voting facts | the net-zero year, target year, emissions and framework answer are counted for a company | the five facts `net_zero_target`, `interim_target`, `scope1_2_disclosed`, `scope3_disclosed`, `framework_aligned` are found as before | holdout |
| AC-25 | must not change: the link to the barriers; a steel company whose newest plan has a counted `steel.h2_dri` action without a region, `ta_operates_eu` is yes | as AC-10 | the action lists STL-T1, STL-R1, STL-R2 and STL-D1 for the European Union | holdout |
| AC-26 | the demo pack | a person opens Plan Assessments and a company | it shows 28 questions, one bar `Transition`, and nowhere the number 64 | evaluator |
| AC-27 | must not change: the other 12 shipped schemas | their pinned hashes and field lists are checked | as before | unit |
| AC-28 | a person in a project without a schema | picks `Transition` in Setup, copies it and reloads | the project shows its copy, version 1, with 66 fields | holdout |
| AC-29 | a company with ISIC code 5510 and 10 of its 29 fields filled | its plan assessment is read | data completeness 34.5 % | holdout |
| AC-30 | signed in, one company | `POST /api/extraction/start` with the profile `transition_plan` | a run is created; its schema is `sch_transition` | holdout |
| AC-31 | a schedule with that profile, stored before this change | it is due | a run is created; its schema is `sch_transition` | unit |
| AC-32 | a run with two actions from one plan | each action's link is opened | each opens its own row | unit |
| AC-33 | a steel company (ISIC 2410) with a counted `tn_netzero_year`, no phase-out and no old answer | as AC-10 | the flag `net_zero_no_phaseout` is `raised` with the text `Net-zero target reported, but no phase-out commitment disclosed.` | holdout |

| AC-34 | a counted net-zero year read for 2023 and capex read for 2025 | the answer to `tp_a_ambition_3` is read by a rating, the plan assessment and the company page | all three give the same answer | unit |
| AC-35 | two project copies of the schema that read the same plan | as AC-10 | each action is listed once | unit |

Must not change: stored values and versions (AC-14, AC-20, AC-22a, AC-22b), voting facts (AC-24), the link to the barriers (AC-25), the other shipped schemas (AC-27).
