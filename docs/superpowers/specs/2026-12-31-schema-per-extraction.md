# One schema for every extraction

Status: Changed on 2026-12-31 after the independent review of PR 1440 (blocker B1: a schema that only mirrors a list nobody reads from it is not what the owner ordered). The earlier text was approved by the project's coordinator, on the owner's order of 2026-12-30 23:09 and his standing word that recommended options may be taken ("bei decision cards folge ich der empfehlung"); that approval was the coordinator's choice, not a tap of the owner, and it stands for this text once the reviewer confirms B1 is gone. Three spec-critic passes (25, 20 and 12 findings) were worked in before the change; the new parts (Decisions 2, 3, 10, 11, the section "Reading from the schema", AC-41 to AC-48) have had none yet.
Slug: `schema-per-extraction`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model call in any test or in this work. Stored values and stored runs are not touched. **One cost the owner must know (Decision 10): the next run of Argus re-reads about 970 of the 1,000 fields of the 17 shipped schemas for every company, plus the fields of the code-built schemas, because their field versions go up and a field is reused only at the same version. That is paid model work in his corporate environment.**
Size: `L`, five slices, one PR each. Each PR says `Spec: schema-per-extraction` and has a line `Rows:` with its ids from "Slices".
Order: after PR 1434 (the template keys, `arp/schemas/schema_template.py`, `open_entries(field)`, `TEMPLATE`) is on `main`. Slice 4 after the release check of the template is on `main`.

## Summary

For everyone who relies on a value ARP extracted. Today 17 schemas ship with ARP and five more are built in code beside them. Nothing describes what the transition drafting agents and the news readings extract. Some of what ARP reads from a report sits only in fixed questions inside Python modules (involvement activities, company reading, type of link, ballot questions), and for segments and transition plan actions the schema is thin and the meaning sits in the prompt. Nobody can see in one place what ARP extracts, what
exactly a number means, or which checks run on it.

After this change every kind of extraction has one schema in the shared template: the fields say whose number it is (company or a part of it), whether it is an actual, a base year, a target or a
change, what it is measured against, what does not count, and the three check levels. The code that reads a value takes what the value means from the schema (the question lines of the fields reach the model) and runs the check levels 1 to 3 of the schema on the answer, for every reading in this list, the ones that sit in code included. Where a module keeps a list of its own, the schema is built from that list and a test keeps the two equal. A list of all kinds shows which schema each one uses.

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

1. **The border with Theme Lab.** The values per activity of a theme (`arp/research/taxonomy_schema.py`, `VALUES`, `SCHEMA_ORDER`, `generated_field`: 32 values in four groups, the electrolyser theme included) are specified by `theme-lab-draft-schema` and `theme-lab-schema-rules` (on `main`) and built by the Theme Lab thread. The Workbench thread offers them as "Ready-made values" in a new schema through the same code. This spec writes no second copy. It lists them as the kind `theme_activity_values`.
   The company reading and the type of link are Theme Lab readings in code and are part of this spec; the owner thread of Theme Lab checks the two schemas before the PR is opened. Risks and opportunities are read only in the company reading, not as values of an activity.
2. **The schema is the source; the code reads it.** For every reading in this spec the question and its meaning (what the field is, whose number, actual, base year, target or change, measured against, what does not count) come from the schema's fields into the prompt through one function, and the three check levels are calculated on the answer from the schema's fields through one function (section "Reading from the schema"). A schema nobody reads does not meet the owner's order. What stays in code: the task and answer-format sentences of each prompt, the draft models, the ranking, retrieval, grounding and the choice of models.
3. **Lists stay the source of the schema's field set; the schema is the source of meaning and rules.** Where a module keeps a list (`standard_rules.json`, `vote_dossier_questions.json`, `LINK_TYPES`, `ACTIVITIES`, `ACTION_FIELDS`), the schema's field ids are built from that list and a test says the two agree. The meaning keys and the limits are the schema's: a reader gets the schema as a parameter (default: the one its module builds), and the composition root passes the latest released version in the register, so a version a person releases in the Workbench is the one read from the next run on. Involvement runs keep using `newest_rules` for which activities to search and with which words (a version a person saved can differ from the bundled version 1); the meaning and the limits of an activity's fields come from the schema.
4. **Answers, ids and screens do not change.** Field ids that stored results use stay. Stored results of earlier runs stay readable. The hidden rows of `theme-company-reading`, `theme-lab-link-types`, `non-involvement-verdict` and `voting-rules-engine` must pass as before.
5. **New check limits apply to new readings only.** A field that gets its first minimum or maximum may send a new value to review. Nothing stored is re-checked.
6. **Written by Claude, unchecked by a person.** The texts of `does_not_count`, the parts and the limits are Claude's. Each schema this spec changes or adds ends its `description` with "Template keys drafted by ARP, not yet checked by a person.", and the owner's team corrects them in the Workbench like any field.
7. **What is left out, and why.** Left out because it reads no value about a company or a market: the 35 criteria of the transition barrier assessment (`transition_data/data/barrier/criteria_schema.json`: a fixed table of criteria and source addresses, it is the framework, not a reading), the theme building agents (`activity_generator`, authority taxonomy: they make the structure of a theme), the indirect-exposure mapper (`research/indirect_exposure`: it maps sectors to companies), and the agent's own questions. Fields a user adds to the voting catalogue (`own` in `voting_schema`) are not shipped and need no template keys until a person releases them.
   **Not left out, slice 5 (the owner's word that transition and news count):** what the three transition drafting agents read from approved sources (`domains/transition/research.py`), the mention tags of `emerging_themes`, the article classification of `portfolio/news/classifier.py` and the relevance judgement of `rd_exposure/news_scoring.py`. These read values from documents and news, so each becomes a kind in slice 5.
8. **`PRESETS` stays as it is (17).** The builders of B and C live in their own domains and cannot be imported by `presets/registry.py` without a cycle or a cross-domain import. The list of kinds is in the composition root, `arp/runtime/extraction_kinds.py`, which may import every layer, and `arp extract presets install-builtins` installs `PRESETS`, the rule-book mirror (as today) and the twelve builders of the kinds of B, C and E, so 30 schemas are installed by that command. With `theme_activity_values` the list has 31 kinds. Because `PRESETS` is unchanged, the metric list built from presets (`metric_source.py`) is unchanged.
9. **Level 3 only on numbers that are read each year.** A number with `value_kind` actual keeps `prior_change_max` 0.5; a `base_year`, `target` or `change` number has it empty.
10. **Filling the schemas makes the next run read again; it cannot be avoided, and the number is said.** A field is reused from an earlier run only when its version is unchanged (`input_hash` holds `field.version`; `_schedule_field_slots` also compares `provenance.field_version`). A released field version cannot change, so each field that gets a key gets a version one higher, and the keys `whose`, `value_kind`, `measured_against` and `does_not_count` change what the model is asked. So the first run after Slice 2 reads again about 970 of the 1,000 fields of the 17 presets for each company it covers (a field that gains no key, such as a derived one, keeps its version), and the first run after Slice 3 reads again the fields of the code-built schemas that gain keys. This spec does not change the reuse rule, because that would reuse answers read under a different question. The first PR of Slice 2 states the exact counts from the code, and the final report to the owner states them again.
11. **What "reads the schema" means, so it can be tested.** (a) The prompt of the reading contains, for each field of the kind, the field's `model_instructions`, its `whose`/`part`, `value_kind`, `measured_against` and `does_not_count` where set. (b) After the model answers, the answers go through `check_answers`; a broken level 1 or level 2 rule goes back to the model once with the rule's sentence, and if it is still broken the field is marked for review; a broken level 3 rule is a note only. (c) The limits are the schema's: the same answer passes or fails by the schema it is given, not by a number in the reader. Fields that hold no number (yes/no, text, choice) have level 1 only (the type and `allowed_values`) and the schema says no more, because there is nothing more to calculate.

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

**B. Built in code, not in the presets (5 kinds).** Slice 3 puts them on the template; `install-builtins` installs them (decision 8).

| Kind | Schema id | Where built | Note |
|---|---|---|---|
| Proxy governance facts | `sch_proxy_governance_facts` | `domains/stewardiq/vote_facts.py` | one schema per form (DEF 14A: 232 fields; the 10-K form 4); the preset is the DEF 14A one; the template keys come from the voting catalogue entries |
| 10-K risk factors | `sch_risk_factors_v1` | `risk_view/facts_import.py` | three fields, imported by `arp risk-view` |
| Climate core metrics | `sch_climate_core_v1` | `portfolio/climate/schemas.py` | portfolio analytics |
| Transition rule book | `sch_transition_rulebook` | `domains/transition/barrier/register_mirror.py` | read-only mirror of `rule_book.json`; keys are filled when the mirror is built; installed by `install-builtins` as today |
| Simulated ESG showcase | `simulated_esg` | `schemas/showcase.py` | simulated data; only the keys that apply |

Not kinds of this spec, because each is made per theme, per document, per person or per project: the activity values of a theme (the Theme Lab thread), schemas made from a document (`extraction/schema_from_document.py`, `schema_builder.py`), Transition Intel project schemas (`domains/transition/handoffs.py`, `reference_library.py`). The template's own release check applies to a person's release of each of them.

**C. In code only (4 new schemas) and thin in the schema (2 filled in A).**

| Kind | Schema id | Questions now | What the schema holds |
|---|---|---|---|
| Segment amounts, NACE shares, critical activities | `sch_segment_revenue` (A) | `extraction/segment_extraction.py`, prompts `_AMOUNTS` and the classify prompt, and the ten `ACTIVITIES` | the seven fields keep their ids; `whose` part with `part_words` "segment" for the amounts and shares; `ACT_LOW` and `ACT_HIGH` have `part` "one critical activity" and the ten activity names as `part_words`; the meaning of external, internal, other and group is in `description` |
| Transition plan actions, assumed prices, targets, phase-outs | `sch_transition_plan_actions` (A) | `extraction/plan_extraction.py`: `ActionDraft`, `AssumptionDraft`, `TargetDraft`, `PhaseoutDraft` | every key of `ActionDraft`, `TargetDraft` and `PhaseoutDraft` is already a field (`ACTION_FIELDS`, `TARGET_FIELDS`, `PHASEOUT_FIELDS`); an assumption is `ta_assumed_carbon_price` or `ta_assumed_h2_cost`, its region and year sit in the row's `basis`. No field is added |
| Involvement activities | `sch_involvement_activities` | `domains/argus/involvement/data/standard_rules.json`: 22 activities with definition, search words, related NACE codes | per activity `inv_<id>` (yes/no, `whose` company) and `inv_<id>_share_pct` (percentage, `whose` part, the activity) = 44 fields, built from the file |
| Company reading for a theme | `sch_company_reading` | `research/company_reading.py`, `CompanyReadingDraft` | 12 fields, all `whose` part unless noted: `cr_share_low_pct`, `cr_share_high_pct` (percentage, "the businesses that match the theme", `value_kind` actual, `measured_against` "total revenue", 0 to 100); `cr_fossil_power_pct` (percentage, "coal and gas generation", power producers only, 0 to 100); `cr_business_name` (string), `cr_business_revenue` (string, as printed with its unit), `cr_business_match` (enum `fully`, `partly`, `no`; one row per revenue line) for `Business`; `cr_calculation` (string, `whose` company); `cr_risk`, `cr_risk_management`, `cr_opportunity`, `cr_opportunity_management` (string; at most three rows each) |
| Type of link to a theme | `sch_company_link_type` | `research/company_links.py`, `LINK_TYPES` | `cl_link_type`, an enum with `makes`, `supplies`, `uses`, `holds`, `develops` in this order and their names in `description` |
| Ballot questions | `sch_ballot_questions` | `stewardship/data/vote_dossier_questions.json`: 9 kinds, 40 questions | one yes/no field per question, field id = the question's `id`, `description` = the question; `seed_keywords` = the words of the id, the name of the kind and "proxy statement" |

**E. Slice 5: transition drafting, news (4 new schemas).** Last in the order of work.

| Kind | New schema id | Where it sits now | What the schema holds |
|---|---|---|---|
| Transition research drafts | `sch_transition_research` | `domains/transition/research.py`: `FIELDS` of the agents barrier, benchmark and indicator | 4 barrier fields (`tr_barrier_rating` enum H, M, L; `tr_barrier_confidence` enum high, medium, low; `tr_barrier_evidence`, `tr_barrier_rationale` string), `tr_benchmark_low_carbon_capex_pct` (percentage, `whose` company) and the four list fields of the benchmark agent as string fields (`tr_benchmark_rd_tests`, `_redlines`, `_delivery_kpis`, `_scenario_prices`), the six fields of the indicator agent (`tr_indicator_category` enum, `_classification` enum walk, talk, `_data_type` enum, `_question`, `_guideline`, `_rules`); built from `FIELDS` and the types in `_TYPES`, a test pins the ids |
| Mention tags | `sch_news_topic_tags` | `emerging_themes/extraction.py`, `_TagDraft` | `nt_label`, `nt_claim`, `nt_entity_names` (string), `nt_action_type` (enum of `ActionType`), `nt_materiality` (enum of `MaterialityCategory`), `nt_contradiction` (enum of `ContradictionType`); `whose` is part ("one topic of the item") |
| Article classification | `sch_news_controversy` | `portfolio/news/classifier.py`, `_ClassificationOutput` | `nc_relevant` (boolean), `nc_category` (enum climate_controversy, regulatory, litigation, other), `nc_severity` (enum low, medium, high), `nc_rationale` (string) |
| News relevance for an activity | `sch_news_relevance` | `research/rd_exposure/news_scoring.py`, `_ResultAssessment` | `nr_relevant` (boolean), `nr_rationale` (string) |

**D. The list.** `arp/runtime/extraction_kinds.py` names the 31 kinds. The API shows them.

## Slice 1: the list of kinds

`arp/runtime/extraction_kinds.py` holds `EXTRACTION_KINDS`, a tuple of 31 `{kind, schema_id, owner, build}` in the order of the tables above: the 17 of A (their `build` is the entry of `PRESETS`), the five of B, the four new of C, the four of E, and last `theme_activity_values` with `schema_id` and `build` null and `owner` "theme-lab" (the others "arp"). `kind` is the schema id without a leading `sch_`, except `transition_plan_indicators`, `simulated_esg` and `theme_activity_values`, which keep their id.

It also holds `READERS`, a dict from the path of every module that reads a company document or a report with a structured model to `(kind, reason)`: a kind name and an empty reason, or `None` and the reason it is not a kind of this spec (decision 7). A module "reads with a structured model" if it calls `complete_structured(` and lies under `arp/` outside `arp/llm/`, `arp/platform/` and `arp/api/routers/`; a test finds them by that text search. The slice 1 PR lists every module found with its entry.

`GET /api/extraction/kinds` (same access as `GET /api/extraction/schemas/overview`) returns the 31 entries with `kind`, `schema_id`, `schema_name`, `owner`, `version` (the latest released version, null if none), `fields` (their number in that version), `open_entries` (the sum of `len(open_entries(field))` over those fields) and `template_complete` (`open_entries` is 0). A kind with no released version has `version`, `fields`, `open_entries`, `template_complete` and `schema_name` all null. `theme_activity_values` always has them null.

`arp extract kinds` prints a header line `KIND  SCHEMA  VERSION  FIELDS  OPEN` and one line per kind, 32 lines in all; a null prints as `-`.

Slice 1 also holds the shared reading code described in "Reading from the schema" (`question_lines`, `check_answers`, `read_checked`, `rule_level`), with its tests; no reader uses it yet.

## Reading from the schema

One piece of code in `arp/checks/`, used by every reader of this spec, so there is one division into the levels and one calculator:

- `rule_level(key, field)` in `arp/checks/field_rules.py`, next to `schema_rules`: 1 for `range`, `non_negative`, the data type and `allowed_values`; 2 for `le_of`, `sum_of`, `part_of`, `ratio_of`, `sum_target` and a typed rule whose `if_broken` is not "note"; 3 for `prior_change_max`, `cross_source_tolerance` and a typed rule whose `if_broken` is "note". The specs `schema-template` and `argus-checked-reading` name this function for the levels.
- `question_lines(schema, field_ids=None) -> str` in `arp/checks/schema_answers.py`: for each field a block with the field id, name and `model_instructions`, the words for `whose` (and `part`), `value_kind`, `measured_against`, and the `does_not_count` text. A key that is not set adds no words.
- `check_answers(schema, answers, previous=None) -> list[Finding]`: `answers` maps a field id to its value; `previous` maps a field id to the value of the last run for the same company, or is None. It returns only broken rules as `Finding(field_id, rule, level, sentence)`. Level 1 and 2 rules run through `rule_outcome` in `field_rules.py` on a plain `ExtractedField`; the sentence is the one `schema_rules` gives. Level 3: `prior_change_max` compares with `previous` (a relative change above the limit is a finding; no `previous` means not run); `cross_source_tolerance` is not run, because these readings have one source each, and it is listed as such in the PR.
- `read_checked(schema, ask, previous=None) -> Checked`: `ask(sentences)` is an async function the reader gives; the first call has no sentences. If a level 1 or 2 finding exists, it calls `ask` once more with the sentences of the broken rules; the checked answers are those of the last call. `Checked` has `answers`, `findings` (level 1 to 3, after the last call), `asked_again` (bool) and `review` (the field ids still broken at level 1 or 2). Level 3 never causes a second call.

The readers and what each one changes:

| Reader | Kind | Numbers (levels 1 to 3 all live) | Without numbers (level 1 only) |
|---|---|---|---|
| Involvement verdict and share (`domains/argus/involvement`) | `involvement_activities` | `inv_<id>_share_pct` | `inv_<id>` |
| Company reading (`research/company_reading.py`) | `company_reading` | the shares and `cr_fossil_power_pct` | the rest |
| Type of link (`research/company_links.py`) | `company_link_type` | none | `cl_link_type` |
| Ballot questions (`stewardship/vote_dossier`) | `ballot_questions` | the questions answered with a number, if any | the rest |
| Transition drafting agents (`domains/transition/research.py`) | `transition_research` | the numeric fields of `FIELDS` | the rest |
| Mention tags (`emerging_themes/extraction.py`) | `news_topic_tags` | none | all six |
| Article classification (`portfolio/news/classifier.py`) | `news_controversy` | none | all four |
| News relevance (`rd_exposure/news_scoring.py`) | `news_relevance` | none | both |
| Segment revenue (`extraction/segment_extraction.py`) | `segment_revenue` | the amounts and shares | none |
| Transition plan actions (`extraction/plan_extraction.py`) | `transition_plan_actions` | the amounts, years and shares | the rest |

The last two already run their rows through `check_record` in `pipeline.py`, so levels 1 to 3 are calculated for them today; they get the question lines (their fixed questions stay as the task text) and nothing else changes. Each reader's result gets an optional `checks` list (default empty) that holds the findings, where its result is stored today (JSON documents or the existing result columns' JSON; no new column), so a stored result without it loads unchanged. A reader whose `review` is not empty marks those fields in the way its screen already shows an answer that needs a person (each reader's PR names where).

## Slice 2: fill the 17 shipped schemas

Each preset gets the template keys in the module that builds it, field by field, and the check levels: level 1 for every number, level 2 where fields of the schema depend on each other, level 3 as decision 9 says. Existing rules stay. New level-2 rules are made only for a pair the schema's own definitions already imply: a part is not larger than its whole (`le_of`), a share is the ratio of two fields (`ratio_of`), the parts add up to a total (`sum_of`). Schemas from 10 fields on get a `group` per field (at most 60 characters). Each changed field's `version` goes up by one so that installing over a released schema works. A field that several presets share (`tp_h_scope1_emissions`, `tp_h_scope2_emissions`, `tp_h_scope3_emissions`, `tc_alt_fuel_share_pct`, `tc_fleet_lc_share_pct`, `tc_saf_share_pct`, `tc_ship_lc_fuel_share_pct`) has identical content and version in every preset, `group` included, because a released field version is immutable across schemas. `sch_transition_delivery_kpis` has 9 fields and needs no `group`. The same bump holds for the three already released code-built schemas of B. The schema's `description` gets the sentence of decision 6.

`arp extract presets install-builtins` installs the new versions as before. This spec's PRs do not run it.

The segment revenue and transition plan action readers take the question lines of their fields in this slice (see "Reading from the schema"); the PR also states the exact number of fields whose version went up (Decision 10).

## Slice 3: the schemas that sit in code

For the five of B and the four new of C the schema is built by a function next to the module that owns the list: `domains/argus/involvement/schema.py`, `domains/stewardiq/` (ballot questions, next to `vote_analysis.py`), `domains/rd_lab/` (company reading and link type, next to `theme_builder/reading.py`; they read `arp/research/company_reading.py` and `company_links.py` only through their public names), and the existing builders of B. Each is filled as in slice 2 and installed by `install-builtins` through `EXTRACTION_KINDS`. `arp.argus`, `arp.research` and `arp.domains` import rules stay as they are; `python3 .github/scripts/arch_guard.py --strict` passes.

- Each reader of the table in "Reading from the schema" takes the question lines from its schema and runs `read_checked` on its answers; the schema is a parameter of the reader (default: the one the module builds) and the entrypoint or job handler passes the latest released version of the register. The `ask` function of each reader is its existing model call; on the second call the broken rules' sentences are added to its user text. Prompts keep their task and answer-format sentences.
- Involvement, ballot questions and the risk themes are built from their data files; a test pins one field per entry.
- The type of link: a test pins the allowed values of `cl_link_type` to `LINK_TYPES`.
- The company reading and the type of link go to the owner thread of Theme Lab as drafts before the PR is opened.

## Slice 4: the release check applies

After the template's release check is on `main`: a test installs every shipped schema, releases it and expects no refusal.

## Slice 5: transition drafting and news

The four schemas of E are built next to their modules, filled as in slice 2, and installed through `EXTRACTION_KINDS`. Their four readers take the question lines and run `read_checked` as in slice 3. Draft models and models stay. A test pins each schema's ids to the model it mirrors (the `FIELDS` and `_TYPES` of the transition agents, the fields of `_TagDraft`, `_ClassificationOutput` and `_ResultAssessment`, the enums to the enum classes).

## Tests that change

- `backend/tests/test_builtin_schemas.py`: `install-builtins` prints the 17 presets, then the rule-book mirror, then the twelve schemas of B, C and E in the order of `EXTRACTION_KINDS`; the assertions that compare the output with `IDS` and expect the mirror on the last line change to this order. No row is weakened.
- Existing tests that pin a prompt's text exactly (segment, plan, company reading, link type, involvement, news) change where the schema now supplies the question lines; each change is listed in the PR and the sentences they pinned stay pinned (AC-34).
- `schema-workbench` rows that pin the output of that command or the mirror's description exactly (AC-27, AC-29, AC-34) are superseded in part: the mirror's `description` keeps its text (AC-27 of this spec exempts it) and only the list of installed schemas grows. The slice 1 PR names each assertion it changes.
- Tests that pin a preset's whole field list (`_shape` in `test_presets_transition_capex.py`, and the preset tests of sector KPIs, fact vocabulary and ESG) change where a field gets new keys; each change is listed in the PR.

## Non-goals

- Changing a model, a retrieval step, the task and answer-format sentences of a prompt, or what a screen shows (a result that needs review shows as an answer needing a person already does).
- Reading anything again, re-checking or deleting stored values.
- The values per activity of a theme (Theme Lab thread) and the template itself and its release check (Workbench thread).
- The criteria table, the theme building agents, the indirect-exposure mapper and the agent's own questions (decision 7).

## Slices

| Slice | Content | Rows |
|---|---|---|
| 1 | `extraction_kinds.py`, API, CLI, `READERS`; the shared reading code (`rule_level`, `question_lines`, `check_answers`, `read_checked`) | AC-2, AC-3, AC-4, AC-41, AC-42, AC-43 |
| 2 | the 17 presets, the segment and plan readers | AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-44 and AC-45 for these two readers |
| 3 | the five code-built and four new schemas and their readers (may be two PRs: B and the new schemas of C with their readers) | AC-1, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-44 to AC-48 for these readers |
| 4 | release check over all | AC-31 |
| 5 | the four of E and their readers | AC-37, AC-38, AC-39, AC-40, AC-44 to AC-48 for these readers |

The rows AC-32 to AC-36 hold in every slice; each PR runs the ones its change can touch.


## Acceptance

"Installed" means a fresh stack on which `arp extract presets install-builtins` has run. Template keys are read from `GET /api/extraction/schemas/{schema_id}` (the latest released version); `open_entries` per kind from `GET /api/extraction/kinds`. "The 30" are the schemas that command installs.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Installed, after slice 3 | `GET /api/extraction/kinds` | status 200; 31 entries in the order of the spec; the last is `{"kind":"theme_activity_values","schema_id":null,"schema_name":null,"owner":"theme-lab","version":null,"fields":null,"open_entries":null,"template_complete":null}`; the other 30 have a non-null `version`, `fields` and `schema_name` | holdout |
| AC-2 | the kinds route called with an empty register (test database, no install) | `GET /api/extraction/kinds` | status 200; 31 entries; every `version`, `fields`, `open_entries`, `template_complete` and `schema_name` is null | unit |
| AC-3 | the kinds list | `arp extract kinds` | exit code 0; the first line is `KIND  SCHEMA  VERSION  FIELDS  OPEN`; then 31 lines in the order of the API; `theme_activity_values` prints `-` in the last four columns | unit |
| AC-4 | the modules under `arp/` found by the text search of slice 1 | the test runs | every module is a key of `READERS`; each value is `(kind, "")` with a kind of `EXTRACTION_KINDS`, or `(None, reason)` with a non-empty reason; a module without an entry fails the test | unit |
| AC-5 | Installed | `GET /api/extraction/kinds` | the 17 entries of A each have `open_entries` 0 and `template_complete` true | holdout |
| AC-6 | Installed | `GET …/sch_transition_capex`, field `tc_lowcarbon_capex_share_pct` | `whose` company, `value_kind` actual, `measured_against` "total capex", `check_config.min_value` 0, `max_value` 100 | holdout |
| AC-7 | Installed | `GET …/sch_transition_capex`, field `tc_lowcarbon_capex` | `check_config.le_of` is `["tc_capex_total"]` | holdout |
| AC-8 | Installed | `GET …/sch_transition_capex`, fields `tc_capex_total` and `tc_capex_total_planned` | `prior_change_max` is 0.5 on the first and null on the second (`value_kind` target) | holdout |
| AC-9 | Installed | `GET …/sch_segment_revenue`, fields `seg_revenue_external`, `seg_revenue_internal`, `seg_nace_share_pct` | each has `whose` part and `part_words` containing "segment" | holdout |
| AC-10 | Installed | `GET …/sch_segment_revenue`, field `seg_revenue_group` | `whose` company, `value_kind` actual | holdout |
| AC-11 | Installed | `GET …/sch_segment_revenue`, fields `act_revenue_low` and `act_revenue_high` | `whose` part, `part` "one critical activity", and `part_words` exactly `["thermal coal mining","coal power","oil gas production","unconventional oil gas","nuclear power","tobacco","controversial weapons","conventional weapons","palm oil","gambling"]` (the ids of `ACTIVITIES` with `_` replaced by a space, in their order) | holdout |
| AC-12 | the 17 presets built from the code at this PR | their field ids, per schema | equal to the lists in `backend/tests/fixtures/schema_field_ids_ca522b5f.json`, which the slice 2 PR creates from `main` at ca522b5f before it changes a preset; no field added or removed | unit |
| AC-13 | Installed; the schemas of A with 10 fields or more | `GET …` of each | every field has a non-empty `group` of at most 60 characters | holdout |
| AC-14 | Installed; the 17 of A (the other thirteen are in AC-19, AC-27 and AC-37 to AC-40) | `GET …` of each, every field that is not `derived_rule` or `computed_from` and has number, amount or percentage as type | `check_config` has `min_value` or `max_value` or `non_negative` true | holdout |
| AC-15 | Installed; the 17 of A | every number, amount or percentage field that is not derived | `prior_change_max` is 0.5 where `value_kind` is actual and null where it is `base_year`, `target` or `change` | holdout |
| AC-16 | Installed | `GET …/sch_transition_capex` and `…/sch_eu_taxonomy`, every field with a `rules` entry or a `sum_of`, `le_of`, `ratio_of` or `sum_target` | the field ids that carry a level-2 entry equal the lists in `backend/tests/fixtures/level2_ca522b5f_plus.json`, which the slice 2 PR writes: the entries `main` has, plus the new ones named in the PR description | unit |
| AC-17 | Installed | `GET …` of each of the 17 of A | the `description` ends with "Template keys drafted by ARP, not yet checked by a person." | holdout |
| AC-18 | a register that holds the 17 presets and the three released code-built schemas of B as they were at ca522b5f | `arp extract presets install-builtins` | exit code 0; each field that gained a key is one version higher than at ca522b5f, every other field has the same version | unit |
| AC-19 | Installed | `GET /api/extraction/kinds` | the five of B and the four new of C have `open_entries` 0 and `template_complete` true | holdout |
| AC-20 | Installed | `GET …/sch_involvement_activities` | 44 fields, `inv_<id>` and `inv_<id>_share_pct` for each of the 22 ids of `standard_rules.json`; `seed_keywords` of `inv_<id>` equal that activity's `search_words` | holdout |
| AC-21 | the file `standard_rules.json` with an activity added in a test copy | the schema function reads the copy | the built schema has the two new fields for it (one source) | unit |
| AC-22 | Installed | `GET …/sch_ballot_questions` | 40 fields; their ids equal the 40 question ids of `vote_dossier_questions.json`; each `description` is its question; `seed_keywords` has the words of the id, the kind's name and "proxy statement" (at least 3) | holdout |
| AC-23 | Installed | `GET …/sch_company_link_type`, field `cl_link_type` | `allowed_values` are `["makes","supplies","uses","holds","develops"]` in this order | holdout |
| AC-24 | the code | `LINK_TYPES` and the allowed values of `cl_link_type` | equal | unit |
| AC-25 | Installed | `GET …/sch_company_reading` | the field ids are the twelve named in C; `cr_share_low_pct` has `whose` part, `value_kind` actual, `measured_against` "total revenue", limits 0 to 100; `cr_business_match` has `allowed_values` `["fully","partly","no"]` | holdout |
| AC-26 | a stand-in draft of `plan_extraction.py` with every key of `ActionDraft`, `TargetDraft` and `PhaseoutDraft` set | the draft is turned into rows | one row for each of the 8, 6 and 4 field ids of `ACTION_FIELDS`, `TARGET_FIELDS` and `PHASEOUT_FIELDS` | unit |
| AC-27 | Installed | `GET …` of the nine schemas of slice 3 (not the rule-book mirror, whose description stays `Read-only mirror of rule_book.json v<n>`) | each `description` ends with "Template keys drafted by ARP, not yet checked by a person." | holdout |
| AC-28 | `voting_schema('DEF 14A')` and `voting_schema('10-K')` | `open_entries` over every field of each | empty for both | unit |
| AC-29 | Installed | `GET …/sch_proxy_governance_facts` | 232 fields, each with a `group` | holdout |
| AC-30 | a stored value of 120 for a percentage field of `sch_eu_taxonomy` that has no limit today (test fixture) | the row is read through the extraction store after the change | its state is the one it had before | unit |
| AC-31 | the release check of the template is on `main`; a draft copy of each of the 29 installed schemas except the rule-book mirror | `POST /api/extraction/schemas/{id}/versions/{version}/release` as `approver` | status 200 for each of the 29 | unit |
| AC-37 | Installed | `GET …/sch_transition_research` | the field ids equal `FIELDS` of the three agents with the prefixes `tr_barrier_`, `tr_benchmark_` and `tr_indicator_`; `tr_barrier_rating` has `allowed_values` `["H","M","L"]` | holdout |
| AC-38 | Installed | `GET …/sch_news_topic_tags` | six fields `nt_label`, `nt_claim`, `nt_entity_names`, `nt_action_type`, `nt_materiality`, `nt_contradiction`; the three enum fields have the values of `ActionType`, `MaterialityCategory`, `ContradictionType` in their order | holdout |
| AC-39 | Installed | `GET …/sch_news_controversy` and `…/sch_news_relevance` | the first has `nc_relevant`, `nc_category` (allowed `["climate_controversy","regulatory","litigation","other"]`), `nc_severity` (`["low","medium","high"]`), `nc_rationale`; the second has `nr_relevant` and `nr_rationale` | holdout |
| AC-40 | Installed | `GET /api/extraction/kinds` | the four of E have `open_entries` 0, `template_complete` true, and a `description` ending with "Template keys drafted by ARP, not yet checked by a person." in `GET …` | holdout |

| AC-41 | a test schema with one field whose `model_instructions` is "Y1", `whose` part, `part` "one segment", `value_kind` target, `measured_against` "total revenue", `does_not_count` "X1" | `question_lines(schema)` | the text contains the field id, "Y1", "one segment", "target", "total revenue" and "X1"; for a field with none of those keys set it contains the field id and its `model_instructions` and no other key's words | unit |
| AC-42 | a test schema: `a` (number, `max_value` 100, `non_negative` true), `b` (number, `le_of` `["a"]`), `c` (number, `prior_change_max` 0.5, a typed rule with `if_broken` "note"), `d` (choice with `allowed_values` ["x","y"]) | `check_answers` with answers `a`=120, `b`=130, `c` breaking its typed rule and 3.0 against a previous 1.0, `d`="z" | the findings are exactly: `a` range level 1, `b` le_of level 2, `c` rule level 3, `c` prior_change level 3, `d` allowed_values level 1; each `sentence` equals the one `schema_rules` gives for that key; `rule_level` of each key is the level shown | unit |
| AC-43 | a stand-in `ask` that returns the answer `a`=120 first (schema of AC-42, `max_value` 100) | `read_checked` | `ask` is called twice; the second call receives the sentence of the broken rule; with `a`=80 on the second call the result has `asked_again` true, `review` empty and no level 1 finding; with `a`=120 again it has `review` `["a"]`; with only a level 3 finding it calls `ask` once, `asked_again` false, `review` empty | unit |
| AC-44 | each of the ten readers of the table, its schema a test copy whose first field has `does_not_count` "ZZ-TEST-TEXT" | the reader runs with a stand-in model | the system text the stand-in receives contains "ZZ-TEST-TEXT"; with the copy's text changed to "YY-TEST-TEXT" it contains that instead (the meaning comes from the schema given) | unit |
| AC-45 | each reader of the table that has numbers, a stand-in model answering a value above the schema's `max_value` | the reader runs; then again with a test copy whose `max_value` is raised above that value | the first run calls the stand-in twice and lists the field in `checks` and for review; the second run calls it once and lists nothing (the limit is the schema's) | unit |
| AC-46 | each reader of the table that has only level 1 (link type, ballot questions without numbers, the three news readers), a stand-in model answering a value outside `allowed_values` | the reader runs | the stand-in is called twice; the field is listed for review with the rule `allowed_values` | unit |
| AC-47 | a stored result of each reader without a `checks` key (fixtures copied from the existing tests) | it is loaded | it loads without error and `checks` is an empty list | unit |
| AC-48 | the stand-in model of AC-45 for the readers of Segment revenue and Transition plan actions | the pipeline reads a test company | the rows carry the `checks` the schema gives and a value above `max_value` is flagged as before this spec (no row about segments or plan that passed before fails now, no row that failed passes) | unit |

Must not change:

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-32 | the existing test suites of `theme-company-reading`, `theme-lab-link-types`, `non-involvement-verdict`, `voting-rules-engine` | they run in CI | they pass unchanged | unit |
| AC-33 | the stored company reading and link rows in `backend/tests/fixtures/theme_reading_stored.json` (the slice 3 PR copies them from the existing tests) | read by `arp/domains/rd_lab/theme_builder/reading.py` | the output equals `theme_reading_expected.json`, made on `main` before the change | unit |
| AC-34 | the readers of the table in "Reading from the schema" | each is run with a stand-in model | every sentence listed for that reader in `backend/tests/fixtures/reader_prompts_ca522b5f.json` (its task and answer-format sentences, taken from `main` at ca522b5f by the slice that first changes the reader) appears in the system text the stand-in model receives | unit |
| AC-35 | `PRESETS` | its keys | the 17 ids of A, no other | unit |
| AC-36 | a saved involvement rule version | an involvement run starts | it uses `newest_rules`, not the schema | unit |
