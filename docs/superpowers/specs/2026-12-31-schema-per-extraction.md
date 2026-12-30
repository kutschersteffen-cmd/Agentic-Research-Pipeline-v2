# One schema for every extraction

Status: Draft, waits for spec-critic and approval
Slug: `schema-per-extraction`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model call. Stored values and stored runs are not touched.
Size: `L`, four slices, one PR each. Each PR says `Spec: schema-per-extraction` and has a line `Rows:` with its ids from "Slices".
Order: after the template keys of the thread "Align Schema Workbench with Theme Lab and Argus" are on `main` (`arp/schemas/schema_template.py`, `open_entries(field)`). Slice 4 after that thread's release check is on `main`.

## Summary

For everyone who relies on a value ARP extracted. Today 17 schemas ship with ARP and five more are built in code beside them. Some of what ARP reads from a report sits only in fixed questions inside Python modules (involvement activities, company reading, type of link, ballot questions), and for segments and transition plan actions the schema is thin and the meaning sits in the prompt. Nobody can see in one place what ARP extracts, what
exactly a number means, or which checks run on it.

After this change every kind of extraction has one schema in the shared template: the fields say whose number it is (company or a part of it), whether it is an actual, a base year, a target or a
change, what it is measured against, what does not count, and the three check levels. The Python modules that ask the questions read them from the schema. A list of all kinds shows
which schema each one uses.

## Basis

The owner's words of 2026-12-30 (thread "Create schemas for every extraction", point 2 of his message at 23:09 Berlin): for every kind of extraction that sits in schemas today or in code (transition,
segments; Argus, Theme Lab with the electrolyser, Argus projects with ESG data, green bonds, themes), create a schema that follows the schema template, with the fitting check rules 1, 2, 3.
Earlier the same evening: "Alles was extrahiert wird, muss in ein schema", the schema says "Konzern oder Teil davon, Ist, Zielwert oder Veränderung", the templates give the exact way to fill it (23:29), "das gleiche muss aber für die schemas in theme lab gelten" (23:38).

The template is that of the thread "Align Schema Workbench with Theme Lab and Argus". This spec fills it and does not change it. Its keys, as that thread gave them:

| Key | Needed |
|---|---|
| `whose` company, part or either | every field except fields of an object type |
| `part` + `part_words` | when `whose` is part |
| `value_kind` actual, base_year, target, change | numbers, amounts, percentages (everything planned is `target`) |
| `measured_against` | percentages, changes, units with "/" or "per" |
| `does_not_count` | numbers and yes/no fields |
| `group` (text, at most 60) | schemas from 10 fields on |
| `unit`, or `unit_as_printed` true | data type number |
| at least 3 `seed_keywords`, `description` and `extraction_instructions` not empty | every field |

Check levels, all in the field: **1** `check_config` `min_value`, `max_value`, `non_negative` (every number); **2** `part_of`, `sum_of`, `le_of`, `ratio_of`, `sum_target` and `rules`
(a formula rule needs one kept and one broken example), wherever fields depend on each other; **3** `prior_change_max`, `cross_source_tolerance` and formula rules with `if_broken` "note" (warning only).
Fields made from others (`derived_rule`, `computed_from`) need none of it. A schema is done when `open_entries(field)` is empty for every field it ships.

## Decisions taken (defaults; any can be changed before approval)

1. **The border with Theme Lab.** The values per activity of a theme (`arp/research/taxonomy_schema.py`: 27 values in four groups, the electrolyser theme included) are specified and filled by `theme-lab-draft-schema` and `theme-lab-schema-rules` and built by the Theme Lab thread. This spec lists them as the kind `theme_activity_values` and does not change them.
   The company reading and the type of link are Theme Lab readings in code and are part of this spec; the owner thread of Theme Lab checks the two schemas before the PR is opened.
2. **Code moves into the schema only what the schema can say.** A question, its meaning, its unit, its words and its limits move. How the answer is found (ranking, retrieval, grounding, the models) stays in code.
3. **One source.** Where a module reads a list from a data file today (`standard_rules.json`, `vote_dossier_questions.json`, the risk themes), the schema is built from that file and a test says the two agree. Nobody keeps two lists by hand.
4. **Answers, ids and screens do not change.** Field ids that stored results use stay. Stored results of earlier runs stay readable. The hidden rows of `theme-company-reading`, `theme-lab-link-types`, `non-involvement-verdict` and `voting-rules-engine` must pass as before.
5. **New check limits apply to new readings only.** A field that gets its first minimum or maximum may send a new value to review. Nothing stored is re-checked.
6. **Written by Claude, unchecked by a person.** The texts of `does_not_count`, the parts and the limits are Claude's. Each schema this spec changes or adds ends its `description` with "Template keys drafted by ARP, not yet checked by a person.", and the owner's team corrects them in the Workbench like any field.
7. **Not an extraction from a company document, so not in this spec:** the 35 criteria of the transition barrier assessment and the agents that draft them (`domains/transition/research.py`), the theme building agents (`activity_generator`, authority taxonomy), news and mention tagging (`emerging_themes`, `portfolio/news`, `rd_exposure/news_scoring`) and the agent's own questions. They read sources an analyst approved or news items, not a company's report. The owner can ask for them later.
8. **The new schemas join the presets.** `PRESETS` grows from 17 to 25 (the four new schemas of C and the four code-built schemas of B that need no argument: `sch_proxy_governance_facts` for DEF 14A, `sch_risk_factors_v1`, `sch_climate_core_v1`, `simulated_esg`). `arp extract presets install-builtins` installs these and, as today, the rule-book mirror. So 26 schemas are installed by that command, and with `theme_activity_values` the list has 27 kinds.
9. **Level 3 only on numbers that are read each year.** A number with `value_kind` actual keeps `prior_change_max` 0.5; a `target` or `change` number has it empty.

## Inventory: what is extracted today and where it goes

Counts from `main` at ca522b5f.

**A. A shipped preset (17 schemas, 1,000 fields).** Slice 2 fills the template keys and the check levels. No field is added or removed.

| Kind | Schema id | Where built | Fields / numbers |
|---|---|---|---|
| Low-carbon financials | `sch_green_lowcarbon` | `presets/green.py` | 57 / 51 |
| EU Taxonomy | `sch_eu_taxonomy` | `presets/eu_taxonomy.py` | 38 / 36 |
| Transition plan indicators | `transition_plan_indicators` | `transition_data/presets/plan.py` | 72 / 8 |
| Transition capex | `sch_transition_capex` | `transition_data/presets/capex.py` | 15 / 11 |
| Transition plan actions | `sch_transition_plan_actions` | `transition_data/presets/plan_actions.py` | 23 / 13 |
| Transition delivery KPIs | `sch_transition_delivery_kpis` | `transition_data/presets/delivery_kpis.py` | 9 / 9 |
| Sector KPIs | `sch_sector_kpis` | `presets/sector_kpis.py` | 151 / 151 |
| Segment revenue | `sch_segment_revenue` | `presets/segment_revenue.py` | 7 / 7 |
| Transition numbers | `sch_transition_numbers` | `presets/transition_numbers.py` | 29 / 21 |
| Nature numbers | `sch_nature_numbers` | `presets/nature_numbers.py` | 30 / 28 |
| Company profile | `sch_company_profile` | `presets/company_profile.py` | 2 / 1 |
| Green bond report | `sch_green_bond_report` | `presets/green_bond_report.py` | 12 / 11 |
| Cement facts | `sch_facts_cement` | `presets/fact_vocabulary.py` | 20 / 15 |
| Pay facts | `sch_facts_pay` | `presets/fact_vocabulary.py` | 22 / 12 |
| Green bond facts | `sch_facts_green_bonds` | `presets/fact_vocabulary.py` | 30 / 17 |
| ESG general | `sch_facts_esg_general` | `presets/fact_vocabulary.py` | 246 / 111 |
| ESG by sector | `sch_facts_esg_sector` | `presets/fact_vocabulary.py` | 237 / 148 |

**B. Built in code, not in the presets (5 kinds).** Slice 3 puts them on the template and slice 3 adds four of them to `PRESETS` (decision 8).

| Kind | Schema id | Where built | Note |
|---|---|---|---|
| Proxy governance facts | `sch_proxy_governance_facts` | `domains/stewardiq/vote_facts.py` | one schema per form (DEF 14A: 232 fields; the 10-K form 4); the preset is the DEF 14A one; the template keys come from the voting catalogue entries |
| 10-K risk factors | `sch_risk_factors_v1` | `risk_view/facts_import.py` | three fields, imported by `arp risk-view` |
| Climate core metrics | `sch_climate_core_v1` | `portfolio/climate/schemas.py` | portfolio analytics |
| Transition rule book | `sch_transition_rulebook` | `domains/transition/barrier/register_mirror.py` | read-only mirror of `rule_book.json`; keys are filled when the mirror is built; installed by `install-builtins` as today |
| Simulated ESG showcase | `simulated_esg` | `schemas/showcase.py` | simulated data; only the keys that apply |

Not kinds of this spec, because each is made per theme, per document, per person or per project: the activity values of a theme (the Theme Lab thread), schemas made from a document (`extraction/schema_from_document.py`, `schema_builder.py`), Transition Intel project schemas (`domains/transition/handoffs.py`, `reference_library.py`). The release check of the template covers every one of them when it is released.

**C. In code only (4 new schemas) and thin in the schema (2 filled in A).**

| Kind | Schema id | Questions now | What the schema holds |
|---|---|---|---|
| Segment amounts, NACE shares, critical activities | `sch_segment_revenue` (A) | `extraction/segment_extraction.py`, prompts `_AMOUNTS` and the classify prompt, and the ten `ACTIVITIES` | the seven fields keep their ids; `whose` part with `part_words` "segment" for the amounts and shares; `ACT_LOW` and `ACT_HIGH` have `part` "one critical activity" and the ten activity names as `part_words`; the meaning of external, internal, other and group is in `description` |
| Transition plan actions, assumed prices, targets, phase-outs | `sch_transition_plan_actions` (A) | `extraction/plan_extraction.py`: `ActionDraft`, `AssumptionDraft`, `TargetDraft`, `PhaseoutDraft` | every key of `ActionDraft`, `TargetDraft` and `PhaseoutDraft` is already a field (`ACTION_FIELDS`, `TARGET_FIELDS`, `PHASEOUT_FIELDS`); an assumption is `ta_assumed_carbon_price` or `ta_assumed_h2_cost`, its region and year sit in the row's `basis`. No field is added |
| Involvement activities | `sch_involvement_activities` | `domains/argus/involvement/data/standard_rules.json`: 22 activities with definition, search words, related NACE codes | per activity `inv_<id>` (yes/no, `whose` company) and `inv_<id>_share_pct` (percentage, `whose` part, the activity) = 44 fields, built from the file |
| Company reading for a theme | `sch_company_reading` | `research/company_reading.py`, `CompanyReadingDraft` | `cr_share_low_pct`, `cr_share_high_pct` (percentage, `whose` part "the businesses that match the theme", `measured_against` "total revenue"), `cr_fossil_power_pct` (percentage, `whose` part "coal and gas generation", power producers only), `cr_business_name`, `cr_business_revenue` (list, `whose` part "one revenue line"), `cr_risk`, `cr_risk_management`, `cr_opportunity`, `cr_opportunity_management` (text, at most three each) |
| Type of link to a theme | `sch_company_link_type` | `research/company_links.py`, `LINK_TYPES` | `cl_link_type`, an enum with `makes`, `supplies`, `uses`, `holds`, `develops` in this order and their names in `description` |
| Ballot questions | `sch_ballot_questions` | `stewardship/data/vote_dossier_questions.json`: 9 kinds, 40 questions | one yes/no field per question, field id = the question's `id`, `description` = the question; `seed_keywords` = the words of the id, the name of the kind and "proxy statement" |

**D. The list.** `arp/extraction/kinds.py` names the 27 kinds. The API shows them.

## Slice 1: the list of kinds

`arp/extraction/kinds.py` holds `EXTRACTION_KINDS`, a tuple of 27 `{kind, schema_id, owner}` in the order of the tables above: the 17 of A, the five of B, the four new of C, and last `theme_activity_values` with `schema_id` null and `owner` "theme-lab" (the others "arp"). `kind` is the schema id without a leading `sch_`, except `transition_plan_indicators`, `simulated_esg` and `theme_activity_values`, which keep their id. It also holds `READERS`, a dict from the path of every module under `arp/` that makes a structured model read to a kind, or to `None` with a reason (the exclusions of decision 7).

`GET /api/extraction/kinds` (same access as `GET /api/extraction/schemas/overview`) returns the 27 entries with `kind`, `schema_id`, `schema_name`, `owner`, `version` (the latest released version, null if none), `fields` (their number in that version), `open_entries` (the number of missing template entries over those fields, counting the schema-level entries) and `template_complete` (`open_entries` is 0). A kind with no released version has `version`, `fields`, `open_entries`, `template_complete` and `schema_name` all null. `theme_activity_values` always has them null.

`arp extract kinds` prints a header line `KIND  SCHEMA  VERSION  FIELDS  OPEN` and one line per kind, 28 lines in all.

## Slice 2: fill the 17 shipped schemas

Each preset gets the template keys in the module that builds it, field by field, and the check levels: level 1 for every number, level 2 where fields of the schema depend on each other, level 3 as decision 9 says. Existing rules stay. New level-2 rules are made only for a pair the schema's own definitions already imply: a part is not larger than its whole (`le_of`), a share is the ratio of two fields (`ratio_of`), the parts add up to a total (`sum_of`). Schemas from 10 fields on get a `group` per field (at most 60 characters). Each changed field's `version` goes up by one so that installing over a released schema works. The schema's `description` gets the sentence of decision 6.

`arp extract presets install-builtins` installs the new versions as before. This spec's PRs do not run it.

## Slice 3: the schemas that sit in code

For the five of B and the four new of C: the schema is built from the source named there and filled as in slice 2, and added to `PRESETS` (decision 8). In the modules that ask the questions, each reads its question, unit and allowed values from the schema it names through a function in the same module that returns the built-in definition (no database needed). The prompts keep their wording.

- Involvement, ballot questions and the risk themes are built from their data files.
- The company reading and the type of link go to the owner thread of Theme Lab as drafts before the PR is opened.

## Slice 4: the release check applies

After the template's release check is on `main`: a test installs every shipped schema, releases it and expects no refusal.

## Tests that change

- `backend/tests/test_presets_transition_capex.py`: the assertion `set(PRESETS) == …` gains the eight new ids (17 + 8 = 25). No row of it is weakened.
- Tests that pin a preset's whole field list (`_shape`) change where a field gets new keys; each such change is listed in the PR.

## Non-goals

- Changing a prompt, a model, a retrieval step or what a screen shows.
- Reading anything again, re-checking or deleting stored values.
- The values per activity of a theme (Theme Lab thread) and the template itself and its release check (Workbench thread).
- The agents, criteria and tagging listed in decision 7.

## Slices

| Slice | Content | Rows |
|---|---|---|
| 1 | `kinds.py`, API, CLI | AC-1, AC-2, AC-3, AC-4 |
| 2 | the 17 presets | AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11 |
| 3 | the five code-built and four new schemas | AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-26 |
| 4 | release check over all | AC-21 |

## Acceptance

"Installed" means a fresh stack on which `arp extract presets install-builtins` has run. Values for the template keys are read from `GET /api/extraction/schemas/{schema_id}`; `open_entries` per kind from `GET /api/extraction/kinds`.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Installed | `GET /api/extraction/kinds` | status 200; 27 entries in the order of the spec; the last is `{"kind":"theme_activity_values","schema_id":null,"schema_name":null,"owner":"theme-lab","version":null,"fields":null,"open_entries":null,"template_complete":null}`; the other 26 have a non-null `version` and `fields` | holdout |
| AC-2 | A fresh stack before `install-builtins` | the same call | status 200; 27 entries; every `version`, `fields`, `open_entries`, `template_complete` and `schema_name` is null | holdout |
| AC-3 | the kinds list | `arp extract kinds` | exit code 0; the first line is the header `KIND  SCHEMA  VERSION  FIELDS  OPEN`; then 27 lines, one per kind in the order of the API | unit |
| AC-4 | the modules under `arp/` that make a structured model read | a test lists them | every module is a key of `READERS`; the value is a kind of `EXTRACTION_KINDS` or `None` with a non-empty reason; a new module without an entry fails the test | unit |
| AC-5 | Installed | `GET /api/extraction/kinds` | the 17 entries of A each have `open_entries` 0 and `template_complete` true | holdout |
| AC-6 | Installed | `GET /api/extraction/schemas/sch_transition_capex`, field `tc_lowcarbon_capex_share_pct` | `whose` company, `value_kind` actual, `measured_against` "total capex", `check_config.min_value` 0, `max_value` 100 | holdout |
| AC-7 | Installed | `GET …/sch_transition_capex`, field `tc_lowcarbon_capex` | `check_config.le_of` is `["tc_capex_total"]` | holdout |
| AC-8 | Installed | `GET …/sch_transition_capex`, fields `tc_capex_total` and `tc_capex_total_planned` | `prior_change_max` is 0.5 on the first and null on the second (`value_kind` target) | holdout |
| AC-9 | Installed | `GET …/sch_segment_revenue` | `seg_revenue_external`, `seg_revenue_internal` and `seg_nace_share_pct` have `whose` part and `part_words` containing "segment"; `seg_revenue_group` has `whose` company; `act_revenue_low` and `act_revenue_high` have `part_words` with the ten activity names of `ACTIVITIES`, spelled out in words (e.g. "thermal coal mining") | holdout |
| AC-10 | the 17 presets built from the code at this PR | their field ids, per schema | equal to the lists in `backend/tests/fixtures/schema_field_ids_ca522b5f.json`, which the slice 2 PR creates from `main` at ca522b5f before it changes a preset; no field added or removed | unit |
| AC-11 | Installed; the schemas of A with 10 fields or more | `GET …` of each | every field has a non-empty `group` of at most 60 characters | holdout |
| AC-12 | Installed | `GET /api/extraction/kinds` | the five of B and the four new of C have `open_entries` 0 | holdout |
| AC-13 | Installed | `GET …/sch_involvement_activities` | 44 fields, `inv_<id>` and `inv_<id>_share_pct` for each of the 22 ids of `standard_rules.json`; `seed_keywords` of `inv_<id>` equal that activity's `search_words` | holdout |
| AC-14 | Installed | `GET …/sch_ballot_questions` | 40 fields; the field ids equal the 40 question ids of `vote_dossier_questions.json`; each `description` is its question | holdout |
| AC-15 | Installed | `GET …/sch_company_link_type`, field `cl_link_type` | `allowed_values` are `["makes","supplies","uses","holds","develops"]` in this order | holdout |
| AC-16 | Installed | `GET …/sch_company_reading` | the field ids are the nine of the table in C; `cr_share_low_pct` has `whose` part, `value_kind` actual, `measured_against` "total revenue" and limits 0 to 100 | holdout |
| AC-17 | a stand-in model that returns a fixed answer | `link_passages` and the link extraction read, with `cl_link_type` changed to the allowed values `["makes","supplies"]` in the schema function | the module offers the model exactly those two types | unit |
| AC-18 | the schema function of `plan_extraction.py` | every key of `ActionDraft`, `TargetDraft` and `PhaseoutDraft` | each key has a field id in `ACTION_FIELDS`, `TARGET_FIELDS` or `PHASEOUT_FIELDS` | unit |
| AC-19 | Installed | `GET …` of every schema this spec changes or adds | `description` ends with "Template keys drafted by ARP, not yet checked by a person." | holdout |
| AC-20 | the schema built from `standard_rules.json` | the file gains an activity in a test copy | the built schema has the two new fields (one source) | unit |
| AC-21 | the release check of the template is on `main` | each of the 26 installed schemas is saved and released through the registry | no call raises; the call count is 26 | unit |

Must not change:

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-22 | the hidden rows of `theme-company-reading`, `theme-lab-link-types`, `non-involvement-verdict`, `voting-rules-engine` | they run | they pass as before | holdout |
| AC-23 | the stored company reading and link rows in `backend/tests/fixtures/theme_reading_stored.json` (the slice 3 PR adds them from the existing tests) | read by `arp/domains/rd_lab/theme_builder/reading.py` | the output equals the file `…_expected.json` made on `main` before the change | unit |
| AC-24 | the prompts of segment, plan, company reading and link extraction | the system text sent to a stand-in model | byte-equal to the text on `main` at ca522b5f | unit |
| AC-25 | a stored value of a field that gets a minimum it breaks | its row is read through the API | its state is the one it had before | unit |
| AC-26 | `voting_schema('DEF 14A')` and `voting_schema('10-K')` | `open_entries` over every field of each | empty for both | unit |
