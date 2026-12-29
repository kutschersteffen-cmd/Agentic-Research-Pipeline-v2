# General ESG facts: reading instructions and check rules per object

Status: Approved 2026-12-29 (by the coordinator under the owner's standing approval, at 489ce18)
Slug: `esg-general-facts`
Risk: both slices `risk:normal` (no migration, no change to stored data).
Size: `M`, two slices, one PR each, in order 1 → 2. Each PR says `Spec: esg-general-facts` and lists its rows in a
line `Rows: AC-…`.

## Summary

For the ESG analysts who collect climate, nature, pay, capital spending and AI data from company reports. ARP gets one
schema for the data every company is asked for: 39 object types with 246 fields. Each field says what counts and what
does not. 54 check rules compare the values of one object with each other, for example Scope 1 plus Scope 2 with
the printed total. Today a field of an object type can hold no rule at all; slice 1 allows formula rules there and makes
them read only the values of the same object.

## Basis (v2 `main` a324d34)

- `DataPointSchema._not_for_objects` refuses any rule on a field with an `object_type`.
- `checks/rules.py::facts_for` picks the rows a formula reads by period. When several are left it prefers the one row
  with an equal `basis`; otherwise all stay. So values of two climate targets would be compared with each other, and a
  row `…:level=group` never meets its partner `…:level=group:s2=market`.
- An object row's basis is `object:<type_id>:<slug>` plus `:<key>=<answer>` per answered distinction
  (spec `page-reading-fact-vocabulary`, slice 4).
- `presets/fact_vocabulary.py::_schema` builds a preset from a data file. `sector_codes` stands once per file and holds
  for all its object types.
- A formula with more than one value for a field it reads is not checked (reason `several_values`), one with none is
  not checked (reason `missing`). Inside `found(…)` a missing value just means "no", and `sum_found(…)` skips it;
  an `and` or `or` that another part already settles gives a result.

**Tried before this spec, without a model:** a throwaway change of three files let all 53 rules load and pass their own
examples, and 461 existing tests of the touched areas passed. On 829 values read by hand from the reports of 20
companies, the search queries of the content file put the right page among the shown pages for 716 (86 %; 84 % for
the ten companies that were not used for tuning). On 61 sets of hand-read values the rules raised no false alarm; a
value entered a thousand times too large was noticed in 240 of 364 cases. How well a model reads with these
instructions is **not** measured.

## Decisions taken

By the owner on 2026-12-29: the extraction schemas get instructions, reading rules and check rules. Earlier: climate and
nature are asked only where clearly material; no model runs for now.

Defaults, open to change before approval:

1. **Only formula rules.** The older rule kinds (`requires`, `threshold`, `series`, `label`, `computed`) stay refused on
   object fields. A formula covers what they do.
2. **A rule stays inside one object.** It reads only fields of its own object type and only rows of the same object. A
   comparison between objects (all segments against the group) is not possible.
3. **Rules stand in the data file as text**, next to the field that holds them, in the language of the rule editor.
   The file stays readable for a person who checks it.
4. **Who is asked is set per object type** with ISIC prefixes, because climate, water, land and waste are material for
   different industries.
5. **Existing presets stay.** Nothing is replaced, no company is read again.
6. **Segments stay in `sch_segment_revenue`.** The new `revenue_split` holds only the breakdowns that schema lacks.
7. **The preset is released like all others** by `install-builtins` and the demo-pack import, before a sample run. Its
   values go to review until a field's first audit.

## Slice 1: formula rules on object fields

**Schema.** A field with an `object_type` may hold rules of kind `formula`. The schema is refused, with the field's id
in front, when

- such a field holds a rule of another kind: `a field of an object type has no rules except formulas`;
- the formula or its condition names a field that is not of the same object type:
  `rule <rule_id>: reads <field_id>, which is not a field of the object type <type_id>`;
- it uses `total(…)`: `rule <rule_id>: total(…) does not work in an object type`;
- it asks the report a question (`answer("…")`):
  `rule <rule_id>: a question to the report does not work in an object type`.

Several problems in one schema: any one of the messages is enough. The other settings that `_not_for_objects` refuses
stay refused with today's message.

**Same object.** When the checked row belongs to a field with an object type, a formula reads only rows that

- have the same object: equal `<type_id>` and `<slug>` in the basis; and
- agree in every distinction that both rows answer. A distinction that only one of the two rows answers does not
  separate them.

Period, `year_before(…)` and "the field that holds the rule is the row itself" work as today, on the rows that are
left. Today's preference stays too: of several rows, the one with an equal basis is taken. When several are still left,
the rule is not checked, with today's reason; `found(…)` is true when at least one row is left.

Example for the rule `[Total] = [Scope 1] + [Scope 2]`, checked on the row Total `level=group:s2=market`: it reads
Scope 1 `level=group` and Scope 2 `level=group:s2=market`, not Scope 2 `level=group:s2=location` and nothing of
`level=site`.

A rule on a field **without** an object type picks its rows exactly as today, whatever it reads.

Everything else about a formula rule stays. The outcome is stored as the check `rule.<rule_id>`. A broken rule with
`if_broken: "review"` sends the row to review with `check:rule.<rule_id>` in `route_reasons`; `"note"` only notes it. A
schema version is released only when each rule has a kept and a broken example that come out as stated. A rule marked
`during_extraction` is named in the prompt, as `range` is for object fields today, and starts no new reading.

`arp/core/rule_formula` does not change.

## Slice 2: the preset `sch_facts_esg_general`

**Content.** `backend/arp/presets/data/facts_esg_general.json` is copied unchanged from the project file
`esg-schema/facts_esg_general.json`, sha256
`782e54add51da516d37ef61f733a5b2e7a66a018cbd27520284e6766cd4c1949`.
The builder does not rewrite definitions, queries or rules. A problem found in the content is reported to the thread
that wrote this spec, which delivers a new file and changes the hash here.

**Changed after the first run with a model (2026-12-29).** Two annual reports were read with this preset. The content was corrected
where the reading showed a fault: eight new fields (capital spending net of disposals, renewable share of electricity, share of waste kept out of landfill, both ends of
a planned capital spending range, weights of the single ESG measures, shares of the bonus and the long-term plan in target pay), one
new rule for that range, two rules that raised false alarms (`esg_r33`, `esg_r71`), and clearer instructions on what an object is and
how it is named. Changed fields have a higher field version.

**Data file format.** Two new optional keys; the three existing data files stay as they are.

- `sector_codes` on an object type: ISIC prefixes for the fields of this type. It wins over the file's `sector_codes`.
  Without it, the file's list holds as today.
- `rules` on a feature: a list of `{"rule_id", "formula", "only_if"?, "if_broken"?, "examples"}`. `formula` and
  `only_if` are text as in the rule editor, with field names in brackets, read against the fields of the same object
  type. `if_broken` is `review` when it is left out. `examples` are `FormulaExample`s. A formula that does not parse
  stops the build of the preset with an error that names the rule id.

**Registration.** `build_esg_general_facts_schema()` in `presets/fact_vocabulary.py`, entered in `PRESETS` after
`sch_facts_green_bonds`. It is installed like every preset: `arp extract presets install sch_facts_esg_general`,
its install endpoint, or `presets install-builtins`, which the demo-pack import calls and which also releases it.
Its fields appear in the metric list at once, as those of every preset. No run starts by itself.

**Who is asked.** A company without an ISIC code is asked everything, as today. With a code, an object type is asked
when a code starts with one of its prefixes. Governance, pay plans, total capital spending, the four AI types and the
revenue split have no prefixes and are asked of every company.

Expected test changes: the set of preset ids in `tests/test_presets_transition_capex.py`; the last entries of `PRESETS`
in `tests/test_fact_vocabulary.py`; the counts in `tests/test_sector_kpis.py` (15 → 16 presets) and
`tests/test_builtin_schemas.py` (16 → 17 schemas); and the search term in `test_overlay_adds_synonyms…` of
`tests/test_semantic_layer.py`, because "capital spend" now also finds two fields of this preset: use a synonym no
preset contains and keep the exact list.

## Limits

- The definitions, queries, rules and ISIC prefixes were written by an agent. No person has checked them one by one.
- Accuracy with a real model is open. Before the schema is used for more than a trial, a sample run has to be approved
  by the owner and measured (`golden-set facts`, `golden-set fact-sample`).
- Rules find contradictions inside one object. A wrong value without a partner value or a value of the year before is
  not found.
- Slugs carry the comparison. When the model names one object in two ways, its values are not compared and the rule is
  not checked. Rules with `found(…)` or `sum_found(…)` can then raise a false alarm, which a person clears in review.
- Rows are matched against the checked row only, not against each other. If the checked row leaves a distinction open, two partners
  that contradict each other on it can be read together; the worst case is a needless review.
- The rule editor's own check (`/api/extraction/rules/formula/check`) does not know the limits for object types; saving
  the schema refuses the rule.
- As for every new schema, values go to review until a field's first audit.

## Non-goals

- No sector items (about 205, for example generated electricity or cement clinker). They follow in the same format.
- No calculated values from object rows here. Slice 6 of the spec `calculation-workbench` (PR 1318) adds them. It counts an
  unstated `net` as gross; the check rules treat an unstated answer as compatible with every answer.
- No rule that compares objects, no total over objects.
- No new screen and no editor for object types.
- No model run, no run for stored companies, no change to stored facts.

## The object types

`Rules` counts the check rules, `Asked` says for which companies: `all`, or the number of ISIC prefixes.

| Object type | One object is | Fields | Rules | Asked |
|---|---|---|---|---|
| `ghg_emissions` | One object is the group, or one named part of it (segment, region, country, site, product line), for which the report states greenhouse gas emissions | 24 | 8 | 34 |
| `ghg_intensity` | One object is one intensity measure the report prints: emissions divided by revenue, by a product, by floor area or by another unit of activity | 3 | 0 | 34 |
| `assurance` | One object is one external assurance engagement on sustainability data | 5 | 0 | 34 |
| `energy` | One object is the group, or one named part of it, for which the report states energy use | 7 | 3 | 34 |
| `climate_target` | One object is one target to cut greenhouse gas emissions, or the net-zero goal | 18 | 6 | 34 |
| `transition_plan` | One object is a document or chapter that the company itself calls a transition plan, climate action plan or decarbonisation plan | 3 | 0 | 34 |
| `lever` | One object is one named measure or project that cuts emissions, for example a fuel switch, a new plant or a capture project | 6 | 1 | 34 |
| `plan_assumption` | One object is one assumption or outside condition the plan or the targets depend on | 3 | 0 | 34 |
| `carbon_credits` | One object is the company's use of carbon credits as a whole, or one named programme or standard | 7 | 1 | 34 |
| `climate_risk` | One object is one climate risk or climate opportunity the company names for itself | 9 | 2 | 34 |
| `climate_scenario` | One object is one scenario the company used to look at climate risks or test its plan | 5 | 0 | 34 |
| `climate_risk_process` | One object is the company's risk management | 2 | 0 | 34 |
| `governance_body` | One object is one board, committee, executive function or named position that the report gives a task on climate, nature or AI | 14 | 2 | all |
| `climate_lobbying` | One object is the company's own climate policy work, or one published review of its industry associations | 5 | 1 | 34 |
| `climate_report` | One object is one framework for climate reporting the company names | 2 | 0 | 34 |
| `nature_assessment` | One object is one assessment of nature topics the company has done | 8 | 0 | 39 |
| `nature_topic` | One object is one dependency on nature, impact on nature, nature risk or nature opportunity the company names for itself | 10 | 0 | 39 |
| `sensitive_site` | One object is one named site, or area of operation, in or near an ecologically sensitive area, or one the company calls a priority place for nature | 5 | 0 | 28 |
| `site_count` | One object is one group of own sites the report counts because of nature: sites in or near protected or other sensitive areas, in areas of water stress, or with a plan for biodiversity or water | 4 | 1 | 28 |
| `water` | One object is the group, or one named part of it, for which the report states water figures | 6 | 7 | 33 |
| `waste` | One object is the group, or one named part of it, or one named type of waste, for which the report states amounts | 4 | 2 | 22 |
| `environmental_cost` | One object is one fine, settlement, clean-up cost or provision for damage to the environment, or the year's total of one kind | 4 | 1 | 39 |
| `nature_target` | One object is one target for water, land, biodiversity, waste, chemicals, packaging, raw materials or another nature topic | 9 | 2 | 39 |
| `nature_commitment` | One object is one commitment on nature without a figure of its own, for example against deforestation | 4 | 0 | 39 |
| `nature_action` | One object is one named measure for nature: water, land, species, waste or pollution | 2 | 0 | 39 |
| `indigenous_rights` | One object is the company's position on the rights of indigenous peoples | 3 | 0 | 28 |
| `supplier_requirement` | One object is one requirement on suppliers about a nature topic | 3 | 0 | 39 |
| `pay_plan` | One object is one incentive plan of the managing board or executives, for example 'Annual bonus' or 'Performance share plan' | 14 | 4 | all |
| `pay_total` | One object is one person or group whose total pay the report states | 7 | 2 | 34 |
| `capital_spend` | One object is the group, or one named segment, for which the report states capital spending | 5 | 2 | all |
| `transition_spend` | One object is one amount the company spends or plans to spend on cutting emissions or on climate protection | 9 | 3 | 34 |
| `eu_taxonomy` | One object is one of the three key figures: Turnover, CapEx or OpEx of the group | 7 | 4 | 49 |
| `investment_rule` | One object is one rule by which the company limits new carbon-intensive investments | 3 | 0 | 34 |
| `nature_spend` | One object is one amount spent or planned on water, land, species, waste or pollution | 4 | 0 | 39 |
| `ai_use` | One object is one AI system or area of use the company names, or its business with AI | 6 | 1 | all |
| `ai_topic` | One object is one risk or one opportunity from AI the company names for itself | 4 | 1 | all |
| `ai_rules` | One object is one policy, principle, banned use, framework, certificate or risk process for AI | 6 | 0 | all |
| `ai_training` | One object is one training offer on AI | 3 | 0 | all |
| `revenue_split` | One object is one region, country or product line with its revenue, as the note prints it, or the group total | 3 | 0 | all |

## Acceptance

Rows AC-1 to AC-16 use this test schema `T`, sent as schema JSON. Object type `emissions`: number fields `s1` "Scope 1"
(`level`), `s2` "Scope 2" (`level`, `s2`) and `s12` "Scope 1 and 2" (`level`, `s2`), all in tCO2e; `level` allows `group`,
`segment`, `site`, and `s2` allows `location`, `market`. Object type `target` (`dated: false`): number fields `base_year`
"Base year" and `target_year` "Target year" without a unit. A number field `flat` "Flat" in tCO2e has no object type. `s12`
holds the rule `sum`: `[Scope 1 and 2] = [Scope 1] + [Scope 2]`; `target_year` holds the rule `order`: `[Target year] >
[Base year]`; each has one kept and one broken example. Where a row changes a formula, that rule has no examples.

In AC-1 to AC-7 "saved" means `POST /api/extraction/schemas` as an analyst. In AC-8 to AC-16 "outcome" is the outcome of
the check `rule.<rule_id>` on the named row, and all values are for the fiscal year 2025, of the object `group` with
`level=group`, unless the row says otherwise.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | `T` | it is saved, then an approver calls `POST /api/extraction/schemas/{id}/versions/{version}/release` | 200 and 200; the released version has `release_flag` true | holdout |
| AC-2 | `T`, but `s1` holds the `threshold` rule "`s2` at least 0" | it is saved | 422; the detail contains `s1: a field of an object type has no rules except formulas` | holdout |
| AC-3 | `T`, but `sum` is `[Scope 1 and 2] = [Scope 1] + [Base year]` and no field has a unit | it is saved | 422; the detail contains `s12: rule sum: reads base_year, which is not a field of the object type emissions` | holdout |
| AC-4 | `T`, but `sum` has the condition `found([Flat])` | it is saved | 422; the detail contains `s12: rule sum: reads flat, which is not a field of the object type emissions` | holdout |
| AC-5 | `T`, but `sum` is `[Scope 1 and 2] >= total([Scope 1])` | it is saved | 422; the detail contains `s12: rule sum: total(…) does not work in an object type` | holdout |
| AC-6 | `T`, but `sum` has the condition `answer("Does the report include all sites?")` | it is saved | 422; the detail contains `s12: rule sum: a question to the report does not work in an object type` | holdout |
| AC-7 | `T`, but `s1` has one entry in `xbrl_tags` | it is saved | 422; the detail contains `s1: a field of an object type has no xbrl_tags` | holdout |
| AC-8 | `s1` 100; `s2` 10 with `s2=market`; `s2` 90 with `s2=location`; `s12` 110 with `s2=market` | the checks run | `sum` on the `s12` row is `pass` | unit |
| AC-9 | as AC-8, but `s12` is 190 | the checks run and the row is routed | `sum` is `fail`, `route` is `review`, `route_reasons` contains `check:rule.sum` | unit |
| AC-10 | as AC-8, but the `s12` row has no `s2` answer | the checks run | `sum` is `not_applicable` with the reason `several_values` | unit |
| AC-11 | as AC-8, plus `s1` 999 of the object `plant-a` with `level=site` and `s1` 999 of the object `group` with `level=segment` | the checks run | `sum` on the `s12` row is `pass` | unit |
| AC-12 | target `a`: base year 2020, target year 2030; target `b`: base year 2045, target year 2040 | the checks run | `order` is `pass` on the target year of `a` and `fail` on that of `b` | unit |
| AC-13 | target `a`: target year 2030, no base year; target `b`: base year 2045 only | the checks run | `order` on the target year of `a` is `not_applicable` with the reason `missing` | unit |
| AC-14 | as AC-13, but `target_year` holds only the rule `has_base`: `found([Base year])` | the checks run | `has_base` on the target year of `a` is `fail` | unit |
| AC-15 | `T` with the rule `jump` on `s1`: `[Scope 1] <= 5 * year_before([Scope 1])`; `s1` of `group` is 100 for 2025, with no value for 2024; `s1` of `plant-a` is 1 for 2024, `level=site` | the checks run | `jump` on the 2025 row of `group` is `not_applicable` with the reason `missing` | unit |
| AC-16 | `T`, but `flat` holds the rule `cross`: `[Flat] >= [Scope 1]`; `flat` is 5; `s1` of `group` is 1 and `s1` of `plant-a` is 2 | the checks run | `cross` on the `flat` row is `not_applicable` with the reason `several_values`, as before the change | unit |
| AC-17 | a schema without object types whose field `total` holds the formula `[Total] = [Part A] + [Part B]`; for 2025 `Total` 30 with basis `reported`, `Part A` 10 with basis `reported` and 99 with basis `restated`, `Part B` 20 with basis `reported` | the checks run | that rule on `Total` is `pass`, as before the change | unit |
| AC-18 | the app with slice 2 | `GET /api/extraction/presets/sch_facts_esg_general` | 200; 39 `object_types`, 246 `fields`, 54 rules over all fields, all of kind `formula`, with 54 different rule ids | holdout |
| AC-19 | the app with slice 2 | `arp extract presets list` runs | prints all earlier presets in their order, and `sch_facts_esg_general` directly after `sch_facts_green_bonds` | holdout |
| AC-20 | the app with slice 2 | an analyst calls `POST /api/extraction/presets/sch_facts_esg_general/install`, then an approver releases that version as in AC-1 | 200 and 200; the released version has `release_flag` true | holdout |
| AC-21 | a company with ISIC code 2394 | the applicability rules of the preset's fields are applied | all 246 fields of the 39 types apply | unit |
| AC-22 | a company with ISIC code 5510 | as AC-21 | exactly the 55 fields of `governance_body`, `pay_plan`, `capital_spend`, `ai_use`, `ai_topic`, `ai_rules`, `ai_training` and `revenue_split` apply | unit |
| AC-23 | a company without any ISIC code | as AC-21 | all 246 fields apply | unit |
| AC-24 | the preset | each rule is tried on its own examples | every example comes out as it states; each rule has at least one `kept` and one `broken` | unit |
| AC-25 | the data file in the repo | its sha256 is computed | it equals the hash in this spec | unit |
| AC-26 | a data file whose feature has a rule `r1` with the formula `[Scope 1] = [No such field]` | the preset is built | an error that contains `r1` | unit |
| AC-27 | the presets `sch_facts_cement`, `sch_facts_pay` and `sch_facts_green_bonds` | they are built | their JSON without `created_at` equals that built from `main` a324d34 | unit |
| AC-28 | the preset installed and released; a company with ISIC code 2394; different models for `llm_model` and `llm_verifier_model`, both answered by a stand-in. Both readings state for the object `Group`, 2025, `level=group`, each with its quote on the page: Scope 1 100 tCO2e (`net=gross`, `gas=co2e`), Scope 2 10 tCO2e (`s2=market`), Scope 2 90 tCO2e (`s2=location`), Scope 1 and 2 together 190 tCO2e (`s2=market`, `net=gross`) | a run for this company ends | the row Scope 1 and 2 has the check `rule.esg_r01` with the outcome `fail`, its `route` is `review` and `route_reasons` contains `check:rule.esg_r01`; no other row has that reason | holdout |
| AC-29 | as AC-28, but Scope 1 and 2 together is 110 tCO2e | a run for this company ends | `rule.esg_r01` on that row is `pass`, and no row has the reason `check:rule.esg_r01` | holdout |

Must not change: what an object field refuses besides rules (AC-7), rules on fields without an object type (AC-16,
AC-17), the existing fact presets (AC-27).
