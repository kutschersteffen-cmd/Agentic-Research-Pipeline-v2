# One schema for every extraction

Status: Changed on 2026-12-31 after the independent review of PR 1440 (blocker B1: a schema that only mirrors a list nobody reads from it is not what the owner ordered). The earlier text was approved by the project's coordinator, on the owner's order of 2026-12-30 23:09 and his standing word that recommended options may be taken ("bei decision cards folge ich der empfehlung"); that approval was the coordinator's choice, not a tap of the owner, and it stands for this text once the reviewer confirms B1 is gone. Three spec-critic passes (25, 20 and 12 findings) were worked in before the change; the new parts (Decisions 2, 3, 10, 11, the section "Reading from the schema", AC-41 to AC-48) have had none yet.
Slug: `schema-per-extraction`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model call in any test or in this work. Stored values and stored runs are not touched. **One cost the owner must know (Decision 10): the next run of Argus re-reads up to about 970 of the 1,000 fields of the 17 shipped schemas for every company (less the list fields of segments and plans, which are never reused today), plus the fields of the code-built schemas, because their field versions go up and a field is reused only at the same version. That is paid model work in his corporate environment. The prompts of eight readers change (meaning sentences move into the schema), and this work may not run a model, so no golden set is run here; the owner can run the four existing golden commands by hand (`arp golden-set company-reading`, `arp golden-set links`, `arp voting analysis-golden`, `arp involvement golden`) and the final report says so. Also, a reading whose number breaks a limit costs one more model call (the second call of Decision 11), only for that reading.**
Size: `L`, five slices, one PR each. Each PR says `Spec: schema-per-extraction` and has a line `Rows:` with its ids from "Slices".
Order: after PR 1434 (the template keys, `arp/schemas/schema_template.py`, `open_entries(field)`, `TEMPLATE`) is on `main`. Slice 4 after the release check of the template is on `main` and after slice 5, so that it covers every schema.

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
2. **The schema is the source; the code reads it.** For every reading in this spec the question and its meaning (what the field is, whose number, actual, base year, target or change, measured against, what does not count) come from the schema's fields into the prompt through one function, and the three check levels are calculated on the answer from the schema's fields through one function (section "Reading from the schema"). A schema nobody reads does not meet the owner's order. The sentences of a prompt that define what a field means move into the schema's field (the builder takes them from the same constant) and reach the prompt again through the question lines; the sentences that say what the task is and how to answer (verbatim quotes, JSON shape) stay in code, as do the draft models, the ranking, retrieval, grounding and the choice of models. Where a draft model fixes the allowed choices with a `Literal` or an enum (link type, tags, classification, relevance, ballot answers, involvement answers), it keeps them and a test pins the schema's `allowed_values` to them: there is nothing to calculate for a choice beyond that.
3. **Lists stay the source of the schema's field set; the schema is the source of meaning and rules.** Where a module keeps a list (`standard_rules.json`, `vote_dossier_questions.json`, `LINK_TYPES`, `ACTIVITIES`, `ACTION_FIELDS`), the schema's field ids are built from that list and a test says the two agree. The meaning keys and the limits are the schema's: a reader gets the schema as a required argument, and its caller in the composition root takes it from `arp/runtime/extraction_kinds.py::schema_for(kind)`: the latest released version in the register if there is one, else the schema its module builds. So a version a person releases in the Workbench is the one read from the next run on, and no reader imports its own builder (which would be an import cycle). Involvement runs keep using `newest_rules` for which activities to search and with which words (a version a person saved can differ from the bundled version 1); the meaning and the limits of an activity's fields come from the schema. An activity a person added in a saved rules version has no field in the released schema: it is read with its own definition as today, without question lines and without checks, and the run says so in its `findings` as "no schema field". **As built:** domains and legacy packages may not import `arp.runtime`, so a caller inside a pipeline (company reading and link type of a theme run, and the readers of slice 5) gets the schema through the hook `arp.platform.hooks.get_schema(kind)`, which `wire()` registers as `schema_for(kind, SchemaRegistry())`; involvement gets it through `Tools.schema` and the ballot analysis through `run_job(..., schema)`, both from the job handlers. The readers themselves still take `schema` as a required argument.
4. **Answers, ids and screens do not change.** Field ids that stored results use stay. Stored results of earlier runs stay readable. The hidden rows of `theme-company-reading`, `theme-lab-link-types`, `non-involvement-verdict` and `voting-rules-engine` must pass as before.
5. **New check limits apply to new readings only.** A field that gets its first minimum or maximum may send a new value to review. Nothing stored is re-checked.
6. **Written by Claude, unchecked by a person.** The texts of `does_not_count`, the parts and the limits are Claude's. Each schema this spec changes or adds ends its `description` with "Template keys drafted by ARP, not yet checked by a person.", and the owner's team corrects them in the Workbench like any field.
7. **What is left out, and why.** Left out because it reads no value about a company or a market: the 35 criteria of the transition barrier assessment (`transition_data/data/barrier/criteria_schema.json`: a fixed table of criteria and source addresses, it is the framework, not a reading), the theme building agents (`activity_generator`, authority taxonomy: they make the structure of a theme), the indirect-exposure mapper (`research/indirect_exposure`: it maps sectors to companies), and the agent's own questions. Fields a user adds to the voting catalogue (`own` in `voting_schema`) are not shipped and need no template keys until a person releases them.
   **Not left out, slice 5 (the owner's word that transition and news count):** what the three transition drafting agents read from approved sources (`domains/transition/research.py`), the mention tags of `emerging_themes`, the article classification of `portfolio/news/classifier.py` and the relevance judgement of `rd_exposure/news_scoring.py`. These read values from documents and news, so each becomes a kind in slice 5.
8. **`PRESETS` stays as it is (17).** The builders of B and C live in their own domains and cannot be imported by `presets/registry.py` without a cycle or a cross-domain import. The list of kinds is in the composition root, `arp/runtime/extraction_kinds.py`, which may import every layer, and `arp extract presets install-builtins` installs `PRESETS`, the rule-book mirror (as today) and the twelve builders of the kinds of B, C and E, so 30 schemas are installed by that command. With `theme_activity_values` the list has 31 kinds. Because `PRESETS` is unchanged, the metric list built from presets (`metric_source.py`) is unchanged.
9. **Level 3 only on numbers that are read each year.** A number with `value_kind` actual keeps `prior_change_max` 0.5; a `base_year`, `target` or `change` number has it empty.
10. **Filling the schemas makes the next run read again; it cannot be avoided, and the number is said.** A field is reused from an earlier run only when its version is unchanged (`input_hash` holds `field.version`; `_schedule_field_slots` also compares `provenance.field_version`). A released field version cannot change, so each field that gets a key gets a version one higher, and the keys `whose`, `value_kind`, `measured_against` and `does_not_count` change what the model is asked. So the first run after Slice 2 reads again up to about 970 of the 1,000 fields of the 17 presets for each company it covers (a field that gains no key, such as a derived one, keeps its version), and the first run after Slice 3 reads again the fields of the code-built schemas that gain keys. This spec does not change the reuse rule, because that would reuse answers read under a different question. The first PR of Slice 2 states the exact counts from the code, and the final report to the owner states them again.
11. **What "reads the schema" means, so it can be tested.** (a) The prompt of the reading contains, for each field the call asks for, the field's `model_instructions`, its `whose`/`part`, `value_kind`, `measured_against` and `does_not_count` where set. (b) Where a model answer holds a number, it goes through `check_answers`; a broken level 1 or level 2 rule goes back to the model once with the rule's sentence, and if it is still broken the row is marked in the way the table says; a broken level 3 rule is a note only. (c) The limits are the schema's: the same answer passes or fails by the schema it is given, not by a number in the reader. (d) Fields that hold no number (yes/no, text, choice) have level 1 only (the type and `allowed_values`), which for a choice is the pin of Decision 2; the schema says no more, because there is nothing more to calculate, and the final report to the owner says which readers have no number. (e) Each call gets the question lines of the fields it asks for (`field_ids`), not of the whole schema.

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
| Involvement activities | `sch_involvement_activities` | `domains/argus/involvement/data/standard_rules.json`: 22 activities with definition, search words, related NACE codes | per activity `inv_<id>` (choice `stated`, `denied`, `possible`, `unlikely` = the fit answer of `reading.py`, `whose` part) and `inv_<id>_share_pct` (percentage, `whose` part, the activity; computed in code from published segment revenue, not read by a model; the `description` says so; limits 0 to 100; the check runs on the share the verdict uses, `verdict._share`: the high share, else the low one) = 44 fields built from the file, plus three fields shared by all activities: `inv_passage_sort` (choice `sells`, `own_use`, `mention`, `denied`, the sort of a search passage), `inv_segment_text` (string, what a segment does and sells) and `inv_other_amount` (amount, `unit_as_printed`, `whose` part, an "other" amount inside a segment) = 47 fields |
| Company reading for a theme | `sch_company_reading` | `research/company_reading.py`, `CompanyReadingDraft` | 13 fields, all `whose` part unless noted, `group` "Share of revenue" (the two shares, `cr_fossil_power_pct`, `cr_calculation`), "Businesses" (the three `cr_business_` fields), "Risks" or "Opportunities" (the three fields of each): `cr_share_low_pct`, `cr_share_high_pct` (percentage, `part` "the businesses that match the theme", `value_kind` actual, `measured_against` "total revenue", 0 to 100; "what counts" says the latest full year in the report, no outlook); `cr_fossil_power_pct` (percentage, "coal and gas generation", power producers only, 0 to 100, same period); `cr_business_name` (string), `cr_business_revenue` (string, as printed with its unit, latest full year), `cr_business_match` (enum `fully`, `partly`, `no`; one row per revenue line) for `Business`; `cr_calculation` (string, `whose` part: about the matching businesses); `cr_risk_title`, `cr_risk`, `cr_risk_management`, `cr_opportunity_title`, `cr_opportunity`, `cr_opportunity_management` (string; at most three rows each) = 13. The shipped `part_words` are general: the reader prints the theme's own names and search words beside the question lines, as `_theme_text` does today. |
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

One piece of code, in `arp/checks/schema_answers.py` (the `checks` package belongs to the `argus` domain for `arch_guard.py`, so readers of other domains import it only through `arp.domains.argus.public`, which slice 1 extends with the names below; no new top-level package and no baseline entry). One division into levels, one calculator:

- `rule_level(key, field)` in `arp/checks/field_rules.py`, next to `schema_rules`. Keys are those of `rule_keys()`: `range` and `non_negative` are level 1; `le_of:<id>`, `sum_of`, `part_of`, `ratio_of`, `sum_target` and `rule:<id>` are level 2, except a typed rule whose `if_broken` is "note", which is level 3. Three more keys that `rule_keys()` does not have are added by `schema_answers.py`: `data_type` and `allowed_values` (level 1, the check `check_format` in `runner.py` makes) and `prior_change_max` (level 3). `cross_source_tolerance` is level 3 and is not run by these readers, because each reads one source; the PRs say so.
- `Row(key, values)`: one row is one thing the model answered about (a business, a block and activity pair, a mention, a search result, a ballot question); `values` maps field ids to values. A reading with one answer per company has one row.
- `question_lines(schema, field_ids=None) -> str`: for each field a block with the field id, name and `model_instructions`, the words for `whose` (and `part`), `value_kind`, `measured_against` and the `does_not_count` text. A key that is not set adds no words.
- `check_answers(schema, rows, previous=None) -> list[Finding]`: returns only broken rules as `Finding(row, field_id, rule, level, sentence)`. Each row becomes plain `ExtractedField` rows with `grounded` true and a found `value_state` (typed rules answer "not applicable" otherwise), and level 1 and 2 rules run through `rule_outcome`. The sentences are those of `schema_rules`, and for the three added keys: "<name> is a <type>", "<name> is one of <values>", "<name> changed by more than <limit>% since the last run". `previous` maps a row key to its values in the last run, or is None; level 3 `prior_change_max` runs only where it has the row and the field.
- `read_checked(schema, ask, previous=None) -> Checked`: `ask(sentences)` is an async function the reader gives, and returns rows; the first call has no sentences. If a level 1 or 2 finding exists it calls `ask` once more with the sentences of the broken rules, each as `"<row key>: <sentence>"`, and the answer of the last call counts. `Checked` has `rows`, `findings` (level 1 to 3 after the last call), `asked_again` and `review` (the `(row, field_id)` pairs still broken at level 1 or 2). Level 3 never causes a second call.

**Where each reader stands.** "Number" means a value a model reads; levels 1 and 2 are live on it, and only the fields named in the column Numbers are put into the rows that `check_answers` sees (a text such as `cr_business_revenue` is not checked). Level 3 is live only where the table names a source of `previous`; elsewhere it is not run and the PR says so. Findings are stored in a new optional `findings` list (default empty) on the result model named in the table, in the JSON that is stored today; no new column.

| Reader (call) | One row is | Numbers | Second call | `previous` | Findings stored on; broken shows as |
|---|---|---|---|---|---|
| Involvement fits (`reading.py::read_fits`, one call for all block and activity pairs) | a block and activity pair | none (choice `inv_<id>`, pinned) | none | none | no findings |
| Involvement passage sort (`sort_passages`, one call per activity) | a passage | none (choice `inv_passage_sort`, pinned) | none | none | no findings |
| Involvement segments (`read_segments`, one call per company) | a segment text or an "other" amount | `inv_other_amount` | yes: the call is made again with the sentences | none (level 3 not run) | `Evidence.findings`; a still-broken amount stays as a block with its text and `amount` null (a block with no known amount keeps the verdict `limited`) and is named there |
| Involvement shares (`items.py`, computed from published revenue, no model) | an item | `inv_<id>_share_pct` | none (code made it) | none (level 3 not run) | `Evidence.findings` only; the item's `effect` and the verdict stay as they are |
| Company reading (`company_reading.py::read_passages`: draft, then verifier) | the company, or one business | `cr_share_low_pct`, `cr_share_high_pct`, `cr_fossil_power_pct` | yes: the draft call again with the sentences, then the verifier once on the last draft | none (level 3 not run) | `StoredReading.findings`; a still-broken `cr_share_low_pct` or `cr_share_high_pct` makes the level `Unclear`, as shares in two bands do; a still-broken `cr_fossil_power_pct` is only in `findings`. `cr_share_low_pct` holds `le_of` `cr_share_high_pct` (level 2); the reader's own `share_range` (cuts to 0 to 100, orders low and high) stays and also covers the verifier's shares, so only a draft share that is still broken after the second call leads to `Unclear` |
| Type of link (`company_links.py`, one call) | a type and activity pair | none (choice `cl_link_type`, pinned) | none | none | no findings |
| Ballot questions (`stewardiq/vote_analysis.py::answer_question`, one call per question; it gets the question id as a new argument, because 40 questions have only 34 different texts, and the cases of `tests/golden/vote_analysis/cases.json` get a `question_id` each) | a question | none (yes, no, not_found; `not_found` is no answer, not a broken one) | none | none | no findings |
| Transition research (`transition/research.py::draft`, one call per target) | a target | `tr_benchmark_low_carbon_capex_pct` | yes: the call again with the sentences | none (`tr_benchmark_low_carbon_capex_pct` is a `target`: the prompt asks for the share that must be low-carbon; level 3 not run) | the result of `draft` gets `findings`; a still-broken value is left out and named in the "left out" line of the pane |
| Mention tags (`emerging_themes/extraction.py::tag_mention`) | a tag | none (three choices, pinned) | none | none | no findings |
| Article classification (`portfolio/news/classifier.py`) | an article | none (two choices, pinned) | none | none | no findings |
| News relevance (`rd_exposure/news_scoring.py`, one call per company and activity) | a search result | none (`nr_relevant` boolean) | none | none | no findings |
| Segment revenue and plan actions (`extraction/segment_extraction.py`, `plan_extraction.py`) | an extracted row of the pipeline | amounts, years, shares | as today: rows go through `check_record` in `pipeline.py` | as today | as today |

So rules 1, 2 and 3 are calculated from the schema on the numbers each reader reads (four readers plus the two pipeline readers and the computed shares); for the other readers the schema supplies the meaning and the pinned choices, because they read no number. The readers that read no number take the question lines like the others.

**What leaves the prompts and enters the schema** (the builder copies the sentence from the constant into the schema and removes it from the constant; the question lines bring it back; `question_lines(schema, field_ids, header=True)` prints the schema's `description` once at the top): involvement: the four answer definitions of `_FIT` go into the schema `description`, printed once, not 22 times, and the activity's own definition stays in each `inv_<id>`'s `extraction_instructions`; the sort definitions of `_SORT` go into the `extraction_instructions` of `inv_passage_sort`; the definition of an "other" amount in `_SEGMENTS` goes into `inv_other_amount`; company reading: the meaning of `share_low_pct`, `share_high_pct` in `_READ` goes into the `extraction_instructions` of `cr_share_low_pct` and `cr_share_high_pct`, and the in-scope text per activity (`_theme_text`) stays as the theme's; link type `_TABLE` and the meaning rules of `_SYSTEM`; ballot questions: nothing (the question text is the schema's description already); transition research the "Fields:" definitions of rating and classification in `_context` (the per-criterion rubric, `crit.rating_rubric`, stays in code); mention tags the enum definitions of `_SYSTEM_PROMPT`; classification the sentence on what is relevant; news relevance the sentences on what counts as momentum. What stays: the task sentences, the "exact verbatim substring" lines, the JSON shape. Each slice PR names the moved sentences, and `reader_prompts_ca522b5f.json` (AC-34) lists the ones that stay.

## Slice 2: fill the 17 shipped schemas

Each preset gets the template keys in the module that builds it, field by field, and the check levels: level 1 for every number, level 2 where fields of the schema depend on each other, level 3 as decision 9 says. Existing rules stay. New level-2 rules are made only for a pair the schema's own definitions already imply: a part is not larger than its whole (`le_of`), a share is the ratio of two fields (`ratio_of`), the parts add up to a total (`sum_of`). Schemas from 10 fields on get a `group` per field (at most 60 characters). Each changed field's `version` goes up by one so that installing over a released schema works. A field that several presets share (`tp_h_scope1_emissions`, `tp_h_scope2_emissions`, `tp_h_scope3_emissions`, `tc_alt_fuel_share_pct`, `tc_fleet_lc_share_pct`, `tc_saf_share_pct`, `tc_ship_lc_fuel_share_pct`) has identical content and version in every preset, `group` included, because a released field version is immutable across schemas. `sch_transition_delivery_kpis` has 9 fields and needs no `group`. The same bump holds for the three already released code-built schemas of B. The schema's `description` gets the sentence of decision 6.

`arp extract presets install-builtins` installs the new versions as before. This spec's PRs do not run it.

The segment revenue and transition plan action readers take the question lines of their fields in this slice (see "Reading from the schema"); the PR also states the exact number of fields whose version went up (Decision 10).

### Read against reports (31 December 2026)

Three models read all fields and compared them with values read from real reports; two of them then criticised the changed texts. The decisions stand in `backend/scripts/template_decisions.py`, which `template_fill.py` applies; a changed field is one version higher.

- A field that holds a plan or a fact, such as the saving of an action or the amount of a risk, has `value_kind` `either`. Before, it was `actual` and its own text refused the plan it asks for. The entry says which it is: a status field beside it, or, for the amounts of climate risks and nature topics and the effects of green bonds, the answer `timing`. Only a person chooses `either`; a drafted field never has it.
- A share or a yes-or-no field no longer asks for a currency.
- Decided by the owner: what is green follows the criteria table, whatever the company or the EU Taxonomy calls it; an activity marked transitional is green when the table names it; for green bonds only the part the bonds financed counts; the near-term target is the one for Scope 1 and 2, also when it is an intensity.
- Level 1: every field in a known unit has an upper limit no company reaches, so a value scaled twice stands out. Eliminations may be negative.
- Level 2: formulas between fields, also for the object schemas of cement, pay and green bonds, which had none. A formula sits on the field that is most likely wrong when it breaks. Each was run on stored values; one that mainly hit right values was left out.
- Level 3 is unchanged (AC-15).

## Slice 3: the schemas that sit in code

For the five of B and the four new of C the schema is built by a function in the package of the module that owns the list: `domains/argus/involvement/schema.py`, `domains/stewardiq/vote_dossier_schema.py` (ballot questions, next to `vote_analysis.py`), `research/reading_schemas.py` (company reading and link type, next to `company_reading.py` and `company_links.py`), and the existing builders of B. Each is filled as in slice 2 and installed by `install-builtins` through `EXTRACTION_KINDS`. No reader imports its builder; the caller passes the schema (Decision 3). `python3 .github/scripts/arch_guard.py --strict` passes.

- Each reader of the table in "Reading from the schema" takes its schema as a required argument and builds its prompt with the question lines of the fields it asks; the readers with a number and a second call (involvement segments, company reading; transition research in slice 5) run `read_checked`, the computed involvement shares `check_answers`. The `ask` function of each is its existing model call; on the second call the broken rules' sentences are added to its user text.
- Involvement, ballot questions and the risk themes are built from their data files; a test pins one field per entry.
- The type of link: a test pins the allowed values of `cl_link_type` to `LINK_TYPES`.
- The company reading and the type of link go to the owner thread of Theme Lab as drafts before the PR is opened.

## Slice 4: the release check applies

After the template's release check is on `main`: a test installs every shipped schema, releases it and expects no refusal.

## Slice 5: transition drafting and news

The four schemas of E are built next to their modules, filled as in slice 2, and installed through `EXTRACTION_KINDS`. Their four readers take the question lines; transition research also runs `read_checked` (table in "Reading from the schema"). Draft models and models stay. A test pins each schema's ids to the model it mirrors (the `FIELDS` and `_TYPES` of the transition agents, the fields of `_TagDraft`, `_ClassificationOutput` and `_ResultAssessment`, the enums to the enum classes).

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
| 1 | `extraction_kinds.py` (`EXTRACTION_KINDS` with `build` None until the kind's slice, which `install-builtins` skips; `schema_for`), API, CLI, `READERS`; the shared reading code (`rule_level`, `question_lines`, `check_answers`, `read_checked`) | AC-2, AC-3, AC-4, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-52 |
| 2 | the 17 presets, the segment and plan readers | AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-47 and AC-54 for these two readers |
| 3 | the five code-built and four new schemas and their readers (may be two PRs: B, and the new schemas of C with their readers) | AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-47, AC-48, AC-49, AC-50, AC-51, AC-56, AC-57, AC-58, AC-59 |
| 5 | the four of E and their readers (before slice 4) | AC-1, AC-37, AC-38, AC-39, AC-40, AC-47, AC-50, AC-53, AC-55 |
| 4 | release check over all installed schemas, after slice 5 | AC-31 |

The rows AC-32 to AC-36 hold in every slice; each PR runs the ones its change can touch.


## Acceptance

"Installed" means a fresh stack on which `arp extract presets install-builtins` has run. Template keys are read from `GET /api/extraction/schemas/{schema_id}` (the latest released version); `open_entries` per kind from `GET /api/extraction/kinds`. "The 30" are the schemas that command installs.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Installed, after slice 5 | `GET /api/extraction/kinds` | status 200; 31 entries in the order of the spec; the last is `{"kind":"theme_activity_values","schema_id":null,"schema_name":null,"owner":"theme-lab","version":null,"fields":null,"open_entries":null,"template_complete":null}`; the other 30 have a non-null `version`, `fields` and `schema_name` | holdout |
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
| AC-18 | a register that holds the 17 presets and the three released code-built schemas of B as they were at ca522b5f | `arp extract presets install-builtins` | exit code 0; each field that gained a key is one version higher than at ca522b5f, an amount that learned what "m" means (AC-60) one more, every other field has the same version | unit |
| AC-19 | Installed | `GET /api/extraction/kinds` | the five of B and the four new of C have `open_entries` 0 and `template_complete` true | holdout |
| AC-20 | Installed | `GET …/sch_involvement_activities` | 47 fields: `inv_<id>` and `inv_<id>_share_pct` for each of the 22 ids of `standard_rules.json`, and `inv_passage_sort`, `inv_segment_text`, `inv_other_amount`; `seed_keywords` of `inv_<id>` equal that activity's `search_words`; `inv_<id>` has `allowed_values` `["stated","denied","possible","unlikely"]` | holdout |
| AC-21 | the file `standard_rules.json` with an activity added in a test copy | the schema function reads the copy | the built schema has the two new fields for it (one source) | unit |
| AC-22 | Installed | `GET …/sch_ballot_questions` | 40 fields; their ids equal the 40 question ids of `vote_dossier_questions.json`; each `description` is its question; `seed_keywords` has the words of the id, the kind's name and "proxy statement" (at least 3) | holdout |
| AC-23 | Installed | `GET …/sch_company_link_type`, field `cl_link_type` | `allowed_values` are `["makes","supplies","uses","holds","develops"]` in this order | holdout |
| AC-24 | the code | `LINK_TYPES` and the allowed values of `cl_link_type` | equal | unit |
| AC-25 | Installed | `GET …/sch_company_reading` | the 13 field ids named in C, each with a `group`; `cr_share_low_pct` has `whose` part, `value_kind` actual, `measured_against` "total revenue", limits 0 to 100; `cr_business_match` has `allowed_values` `["fully","partly","no"]` | holdout |
| AC-26 | a stand-in draft of `plan_extraction.py` with every key of `ActionDraft`, `TargetDraft` and `PhaseoutDraft` set | the draft is turned into rows | one row for each of the 8, 6 and 4 field ids of `ACTION_FIELDS`, `TARGET_FIELDS` and `PHASEOUT_FIELDS` | unit |
| AC-27 | Installed | `GET …` of the eight schemas of slice 3 (the other four of B and the four new of C, not the rule-book mirror, whose description stays `Read-only mirror of rule_book.json v<n>`) | each `description` ends with "Template keys drafted by ARP, not yet checked by a person." | holdout |
| AC-28 | `voting_schema('DEF 14A')` and `voting_schema('10-K')` | `open_entries` over every field of each | empty for both | unit |
| AC-29 | Installed | `GET …/sch_proxy_governance_facts` | 232 fields, each with a `group` | holdout |
| AC-30 | a stored value of 120 for a percentage field of `sch_eu_taxonomy` that has no limit today (test fixture) | the row is read through the extraction store after the change | its state is the one it had before | unit |
| AC-31 | the release check of the template is on `main`; a draft copy of each installed schema except the rule-book mirror (29 once slice 5 is on `main`) | `POST /api/extraction/schemas/{id}/versions/{version}/release` as `approver` | status 200 for each | unit |
| AC-37 | Installed | `GET …/sch_transition_research` | the field ids equal `FIELDS` of the three agents with the prefixes `tr_barrier_`, `tr_benchmark_` and `tr_indicator_`; `tr_barrier_rating` has `allowed_values` `["H","M","L"]` | holdout |
| AC-38 | Installed | `GET …/sch_news_topic_tags` | six fields `nt_label`, `nt_claim`, `nt_entity_names`, `nt_action_type`, `nt_materiality`, `nt_contradiction`; the three enum fields have the values of `ActionType`, `MaterialityCategory`, `ContradictionType` in their order | holdout |
| AC-39 | Installed | `GET …/sch_news_controversy` and `…/sch_news_relevance` | the first has `nc_relevant`, `nc_category` (allowed `["climate_controversy","regulatory","litigation","other"]`), `nc_severity` (`["low","medium","high"]`), `nc_rationale`; the second has `nr_relevant` and `nr_rationale` | holdout |
| AC-40 | Installed | `GET /api/extraction/kinds` | the four of E have `open_entries` 0, `template_complete` true, and a `description` ending with "Template keys drafted by ARP, not yet checked by a person." in `GET …` | holdout |
| AC-41 | a test schema with one field whose `model_instructions` is "Y1", `whose` part, `part` "one segment", `value_kind` target, `measured_against` "total revenue", `does_not_count` "X1" | `question_lines(schema)` | the text contains the field id, "Y1", "one segment", "target", "total revenue" and "X1"; for a field with none of those keys set it contains the field id and its `model_instructions` and no other key's words | unit |
| AC-42 | a test schema: `a` (number, `max_value` 100, `non_negative` true), `b` (number, `le_of` `["a"]`), `c` (number, `prior_change_max` 0.5, a typed rule with `if_broken` "note"), `d` (choice with `allowed_values` ["x","y"]), `e` (number) | `check_answers` with one row `r1`: `a` 120, `b` 130, `c` breaking its typed rule and 3.0 against `previous` 1.0, `d` "z", `e` "abc" | the findings are exactly `(r1, a, range, 1)`, `(r1, b, le_of:a, 2)`, `(r1, c, rule:<id>, 3)`, `(r1, c, prior_change_max, 3)`, `(r1, d, allowed_values, 1)`, `(r1, e, data_type, 1)`; the sentences of the first three equal those of `schema_rules`; `rule_level` of each key is the level shown | unit |
| AC-43 | the schema of AC-42; a stand-in `ask` whose first answer is `a` 120 and whose second is `a` 80 | `read_checked` | `ask` is called twice; the second call receives `"r1: "` followed by the sentence of the broken `range` rule; the result has `asked_again` true, `review` empty and no level 1 finding | unit |
| AC-44 | the same, but the second answer is `a` 120 again | `read_checked` | `ask` is called twice, not three times; `review` is `[("r1","a")]` | unit |
| AC-45 | the same, but the only broken rules are level 3 | `read_checked` | `ask` is called once; `asked_again` false; `review` empty; the level 3 findings are in `findings` | unit |
| AC-46 | two rows `r1` (`a` 80) and `r2` (`a` 120) in the first answer; the second answer fixes `r2` | `read_checked` | the sentences sent in the second call are exactly one, starting `"r2: "`; `review` is empty | unit |
| AC-47 | each reader row of the table that makes a model call, its schema a test copy whose first asked field has `does_not_count` "ZZ-TEST-TEXT" | the reader runs with a stand-in model | the system or user text the stand-in receives contains "ZZ-TEST-TEXT"; with the copy's text changed to "YY-TEST-TEXT" it contains that instead and not the first | unit |
| AC-48 | company reading, a stand-in model answering `cr_share_high_pct` 120 (schema `max_value` 100) | the reader runs | the draft call is made twice and the verifier call once, on the last draft; `StoredReading.findings` has `(cr_share_high_pct, range, 1)`; the level is `Unclear` | unit |
| AC-49 | the same with a test copy of the schema whose `max_value` of `cr_share_high_pct` is 200 | the reader runs | the draft call is made once; `findings` is empty | unit |
| AC-53 | transition research (benchmark), a stand-in model answering `tr_benchmark_low_carbon_capex_pct` 120 | the reader runs | the call is made twice; the value is not stored and the result's `findings` and its "left out" line name the field | unit |
| AC-55 | the same with a test copy whose `max_value` is 200 | the reader runs | the call is made once; `findings` is empty | unit |
| AC-56 | involvement segments, a stand-in model answering an "other" amount of -5 (`inv_other_amount` has `non_negative`) | `read_segments` runs inside `collect` | the call is made twice; the block stays with its text and `amount` null; `Evidence.findings` has `(inv_other_amount, range or non_negative, 1)`; the verdict of the company is `limited` and not `not_involved_derived` | unit |
| AC-57 | an involvement item whose computed share is 120 | the item is built | no model call is made; `Evidence.findings` names `inv_<id>_share_pct`; the item's `effect` and the verdict are those without this spec | unit |
| AC-58 | Installed, after slice 3 | `GET /api/extraction/kinds` | the 26 entries of A, B and C have `open_entries` 0 and a non-null `version`; the four of E and `theme_activity_values` have `version` null | holdout |
| AC-50 | the choice fields of the readers without a number | the test reads the draft models | the `allowed_values` of `cl_link_type`, `inv_<id>`, `inv_passage_sort`, `nt_action_type`, `nt_materiality`, `nt_contradiction`, `nc_category`, `nc_severity` equal the `Literal` or enum values of the model that reads them, in order | unit |
| AC-51 | stored `Evidence` and `StoredReading` documents without a `findings` key (fixtures copied from the existing tests) | they are loaded | they load and `findings` is an empty list | unit |
| AC-59 | a stored `company_reading` and a stored `company_links` result of a theme run, and the register holding `sch_company_reading` v1 and `sch_company_link_type` v1 | the theme run's reading is loaded and the run is planned again | no company is counted as missing a reading and no model call is planned for it; the stored reading is unchanged | unit |
| AC-52 | a register with a released `sch_company_link_type` version 2 whose `does_not_count` differs from the built version 1, and one without a release | `schema_for("company_link_type")` | the first returns version 2, the second the built schema | unit |
| AC-60 | `PRESETS` | every amount of money a model reads (no `derived_rule`, no `computed_from`) | `check_config.unit_texts` is `{"m": "million"}` and the field is one version higher | unit |
| AC-61 | `green_revenue_total`, a value 8.8 | the unit is printed as "€m", "m€", "m €", "USDm" or "SEK m"; then as "$M" | 8,800,000 in the currency of the sign; then no comparable value and the reason `check_failed` | unit |
| AC-62 | `gbf_avoided_co2`, `gbf_generation` and `gbf_energy_savings`, a value 2523 | the unit is printed as "tCO2/year", "metric tons CO2e p.a.", "MWh/year" or "MWh per year" | 2523 in tCO2e or MWh, no reason for a review | unit |
| AC-63 | `PRESETS` | every number whose `value_kind` is `either` or `target` | its `does_not_count` does not name a plan or a forecast | unit |
| AC-64 | `PRESETS` | every percentage, yes-or-no and choice field | `extraction_instructions` does not name ISO 4217 | unit |
| AC-65 | `PRESETS` | every formula of `template_fill.json` | it reads fields of its schema and has one example that keeps it and one that breaks it, and both give that result | unit |
| AC-66 | `PRESETS` | the limits of `rm_recycled_t`, `es_s1_t`, `revenue_total` and `ta_action_year` | at most 2e10, 2e10 and 1e15; a year from 1900 to 2100 | unit |
| AC-67 | `PRESETS` | `seg_revenue_other`, `seg_revenue_internal`, `cx_net_of_disposals` | a negative value is inside the limits | unit |
| AC-68 | `PRESETS` | every `ratio_of` | both ids are number fields | unit |
| AC-69 | `PRESETS` | the revenue fields of a segment | external and internal revenue ask for one reportable segment, only the third for consolidation and elimination | unit |
| AC-70 | `PRESETS` | the green totals, the green bond uses and the eight near-term target fields | each states the owner's decision in `extraction_instructions` | unit |
| AC-71 | `PRESETS` | every number whose `value_kind` is `either` | the entry says which it is, in a status field of the same group or by the distinction `timing`; the 23 rules, assumptions and dates that need none are pinned by name | unit |

Must not change:

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-32 | the existing test suites of `theme-company-reading`, `theme-lab-link-types`, `non-involvement-verdict`, `voting-rules-engine` | they run in CI | they pass; only the prompt-text assertions listed in the PR differ, and every assertion on an answer, a verdict or a stored result is unchanged | unit |
| AC-33 | the stored company reading and link rows in `backend/tests/fixtures/theme_reading_stored.json` (the slice 3 PR copies them from the existing tests) | read by `arp/domains/rd_lab/theme_builder/reading.py` | the output equals `theme_reading_expected.json`, made on `main` before the change | unit |
| AC-34 | the readers of the table in "Reading from the schema" | each is run with a stand-in model | every sentence listed for that reader in `backend/tests/fixtures/reader_prompts_ca522b5f.json` (its task and answer-format sentences, taken from `main` at ca522b5f by the slice that first changes the reader) appears in the system text the stand-in model receives | unit |
| AC-35 | `PRESETS` | its keys | the 17 ids of A, no other | unit |
| AC-36 | a saved involvement rule version that adds an activity with no field in the released schema | an involvement run starts | the activities searched and their words are those of `newest_rules`, the added activity is read without question lines, and `Evidence.findings` names it as "no schema field" | unit |
| AC-54 | the segment and plan rows of a test company on the pipeline | read before and after this spec with the same stand-in model | their `checks` equal `backend/tests/fixtures/segment_plan_checks_ca522b5f.json`, made on `main` before the change (the shape of `checks` on the row is unchanged) | unit |
