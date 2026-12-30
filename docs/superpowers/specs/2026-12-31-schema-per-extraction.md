# One schema for every extraction

Status: Draft, waits for spec-critic and approval
Slug: `schema-per-extraction`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model call. Stored values and stored runs are not touched.
Size: `L`, four slices, one PR each. Each PR says `Spec: schema-per-extraction` and has a line `Rows:` with its ids from "Slices".
Order: after the template keys of the thread "Align Schema Workbench with Theme Lab and Argus" are on `main` (`arp/schemas/schema_template.py`, `open_entries(field)`). Slice 4 after that thread's release check is on `main`.

## Summary

For everyone who relies on a value ARP extracted. Today 17 schemas ship with ARP, and five more are built in code beside them; the rest of what ARP reads from a report sits in
fixed questions inside Python modules (segments, transition plan actions, involvement, company reading, type of link, ballot questions, news tags). Nobody can see in one place what ARP extracts, what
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

1. **The border with Theme Lab.** The values per activity of a theme (`arp/research/taxonomy_schema.py`, the electrolyser theme) are filled by the Theme Lab thread (spec `theme-lab-schema-rules`). This spec lists them as kind `theme_activity_values` and does not touch them.
   The company reading and the type of link are Theme Lab readings in code and are part of this spec; the owner thread of Theme Lab checks the two schemas before the PR is opened.
2. **Code moves into the schema only what the schema can say.** A question, its meaning, its unit, its words and its limits move. How the answer is found (ranking, retrieval, grounding, the models) stays in code.
3. **One source.** Where a module reads a list from a data file today (`standard_rules.json`, `vote_dossier_questions.json`, `categories.py`), the schema is built from that file, and a test says the two agree. Nobody keeps two lists by hand.
4. **Answers, ids and screens do not change.** Field ids that stored results use stay. Stored results of earlier runs stay readable. The hidden rows of `theme-company-reading`, `theme-lab-link-types`, `argus-involvement` and `voting-rules-engine` must pass as before.
5. **Check limits that are new apply to new readings only.** A field that gets its first minimum or maximum may send a new value to review. Nothing stored is re-checked.
6. **Written by Claude, unchecked by a person.** The texts of `does_not_count`, the parts and the limits are Claude's; the spec says so on the schema pages ("Drafted by ARP, not yet checked by a person") and the owner's team corrects them in the Workbench like any field. They are not a statement of fact about any company.
7. **Not an extraction from a company document, so not in this spec:** the 35 criteria of the transition barrier assessment and the agents that draft them (`domains/transition/research.py`), the theme building agents (`activity_generator`, authority taxonomy), news scoring and
   the agent's own questions. They read sources an analyst approved, not a company's report; the owner can ask for them later.

## Inventory: what is extracted today and where it goes

Counts from `main` at ca522b5f. "Fields" are fields of the shipped schema; "numbers" are number, amount and percentage fields.

**A. In a shipped preset (17 schemas, 1,096 fields).** Slice 2 fills the template keys and the check levels; no field is added or removed.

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

**B. A schema built in code, not in the presets (8 rows, 5 kinds of this spec).** Slice 3 puts the five first on the template. The rest are made per theme, per person or per project, and the release check covers them.

| Kind | Schema id | Where built | Note |
|---|---|---|---|
| Proxy governance facts | `sch_proxy_governance_facts` | `domains/stewardiq/vote_facts.py` | built per form from the voting catalogue; template keys come from the catalogue entries |
| 10-K risk factors | `sch_risk_factors_v1` | `risk_view/facts_import.py` | three fields, imported by `arp risk-view`, not read by the extraction pipeline |
| Climate core metrics | `sch_climate_core_v1` | `portfolio/climate/schemas.py` | portfolio analytics |
| Transition rule book | `sch_transition_rulebook` | `domains/transition/barrier/register_mirror.py` | read-only mirror of `rule_book.json`; keys are filled when the mirror is built |
| Simulated ESG showcase | `simulated_esg` | `schemas/showcase.py` | simulated data; only the template keys that apply |
| Activity values of a theme | `sch_<theme>_v<n>` | `research/taxonomy_schema.py` | **Theme Lab thread, not this spec** |
| Schemas made from a document | `sch_<…>` | `extraction/schema_from_document.py`, `schema_builder.py` | a draft is filled by the person who releases it; the release check of the template covers it |
| Transition Intel projects, reference library | `sch_ti_<project>` | `domains/transition/handoffs.py`, `reference_library.py` | made per project; the release check covers them |

**C. In code, with no schema (5 new schemas, 2 more filled in A).** Slice 3 writes them. `Questions now` says where the questions sit today.

| Kind | New schema id | Questions now | What the schema holds |
|---|---|---|---|
| Segment amounts, NACE shares, critical activities | `sch_segment_revenue` (filled) | `extraction/segment_extraction.py`: the model prompts and the ten `ACTIVITIES` | the seven fields get `whose` part, `part_words` "segment", the meaning of external, internal, other and group from the prompt, the ten activities as `allowed_values` of one field |
| Transition plan actions, assumed prices, targets, phase-outs | `sch_transition_plan_actions` (filled) | `extraction/plan_extraction.py`: `ActionDraft`, `AssumptionDraft`, `TargetDraft`, `PhaseoutDraft` | every key of the four drafts is a field of the schema; the draft models stay |
| Involvement activities | `sch_involvement_activities` | `domains/argus/involvement/data/standard_rules.json`: 22 activities with definition, search words, related NACE codes | per activity one yes/no field and one share field (part of revenue), built from the file |
| Company reading for a theme | `sch_company_reading` | `research/company_reading.py` | share of revenue as range, the businesses that match, up to three risks, up to three opportunities, what management says |
| Type of link to a theme | `sch_company_link_type` | `research/company_links.py` | one enum field with the five types `makes`, `supplies`, `uses`, `holds`, `develops` and their names |
| Ballot questions | `sch_ballot_questions` | `stewardship/data/vote_dossier_questions.json`: 9 kinds, 40 questions | one yes/no field per question with `distinguish` none, built from the file |
| News topic tags | `sch_news_topic_tags` | `emerging_themes/extraction.py` | label, claim, entities, action type, materiality |

**D. The list.** `arp/extraction/kinds.py` names every kind above with its schema id; the API shows it. A test fails if a module in `arp/` calls a structured model read for a kind that is not in the list.

## Slice 1: the list of kinds

`arp/extraction/kinds.py` holds `EXTRACTION_KINDS`, a tuple of `{kind, schema_id, owner, built_in}` for every row of A, B and C and one row `theme_activity_values` with `owner` "theme-lab". The kind is the schema id without `sch_`.

`GET /api/extraction/kinds` returns the list in the order of the tables above, each entry with `kind`, `schema_id`, `schema_name`, `template_complete` (true when `open_entries` is empty for every field of the latest released version of the schema; null while the schema is not installed),
`fields` and `open_entries` (the number of missing entries over all fields). A kind whose schema is not installed has `fields` null. Access as for the schema overview.

`arp extract kinds` prints the same as a table.

## Slice 2: fill the 17 shipped schemas

Each preset gets the template keys in the same module that builds it, field by field, and the three check levels (level 1 for every number, level 2 where fields depend on each other, level 3 on numbers that repeat every year). Where fields of one schema depend on each other the existing rules stay and
new ones are added only for a pair the schema's own definitions already imply (a part is not larger than its whole; a share is the ratio of two fields; a planned value is a `target` of its actual sibling). Each field's `version` goes up by one, so installing over a released schema works.

`arp extract presets install-builtins` installs the new versions as before. This spec's PRs do not run it.

## Slice 3: the schemas that sit in code

For each of the five kinds of B and C: the schema is built from the source named there. The module that asks the question reads the question, the unit and the allowed values from the schema it names (through a function in the same module that returns the installed or built-in definition; no database needed for the built-in one). The prompts keep their wording; the schema holds the meaning.

- Involvement, ballot questions and 10-K risk themes are built from their data files; a test checks that the schema has one field per entry.
- The company reading and the type of link are given to the owner thread of Theme Lab as drafts before the PR is opened.

## Slice 4: the release check applies

After the template's release check is on `main`: a test installs every shipped schema, releases it and expects no refusal.

## Non-goals

- Changing a prompt, a model, a retrieval step or what a screen shows.
- Reading anything again, re-checking or deleting stored values.
- The values per activity of a theme (Theme Lab thread) and the template itself (Workbench thread).
- The five agents and criteria listed in decision 7.

## Slices

| Slice | Content | Rows |
|---|---|---|
| 1 | `kinds.py`, API, CLI | AC-1, AC-2, AC-3 |
| 2 | fill of the 17 presets | AC-4, AC-5, AC-6, AC-7, AC-8 |
| 3 | the five new schemas and the code-built ones | AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15 |
| 4 | release check over all | AC-16 |

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | the app with the 17 presets installed | `GET /api/extraction/kinds` | the list has 28 entries: the 17 presets, the five kinds of B (`sch_proxy_governance_facts`, `sch_risk_factors_v1`, `sch_climate_core_v1`, `sch_transition_rulebook`, `simulated_esg`), `theme_activity_values`, and the five of C in the order of the spec; every entry has `kind`, `schema_id`, `schema_name`, `template_complete`, `fields`, `open_entries` | holdout |
| AC-2 | no schema installed | the same call | every `fields` is null and every `template_complete` is null; status 200 | holdout |
| AC-3 | the list | `arp extract kinds` | prints one line per kind with its schema id, exit code 0 | unit |
| AC-4 | any of the 17 presets | `open_entries(field)` for every field | returns an empty list for every field | holdout |
| AC-5 | `sch_transition_capex` | the field `tc_lowcarbon_capex_share_pct` is read | `whose` is company, `value_kind` actual, `measured_against` "total capex", `check_config.min_value` 0 and `max_value` 100 | holdout |
| AC-6 | `sch_segment_revenue` | its fields are read | `seg_revenue_external`, `seg_revenue_internal` and `seg_nace_share_pct` have `whose` part with `part_words` containing "segment"; `seg_revenue_group` has `whose` company | holdout |
| AC-7 | a preset number field with a unit that contains "/" or "per" | `open_entries` | it names no missing `measured_against` | unit |
| AC-8 | the 17 presets before and after the change | the field ids of each | the set of field ids is the same; no field was added or removed | holdout |
| AC-9 | the schema `sch_involvement_activities` | its fields are counted | 44 fields, two for each of the 22 activities of `standard_rules.json`, with the `search_words` of the file as `seed_keywords` | holdout |
| AC-10 | `sch_ballot_questions` | its fields are counted | 40 fields, one for each question of `vote_dossier_questions.json`, with the question as `description` | holdout |
| AC-11 | `sch_company_link_type` | the allowed values of its type field | exactly `makes`, `supplies`, `uses`, `holds`, `develops`, in this order | holdout |
| AC-12 | `sch_company_reading` | its fields are listed | fields for the share of revenue low and high, the matching businesses, risks, opportunities and management's response; each `open_entries` is empty | holdout |
| AC-13 | `sch_segment_revenue` | the allowed values of the critical-activity field | the ten activities of `ACTIVITIES` | unit |
| AC-14 | the five schemas of B | `open_entries` over all their fields | empty, except for fields that are made from others | holdout |
| AC-15 | the module list of `arp/` that makes a structured model read | a test lists them | each is named in `EXTRACTION_KINDS`; a new one that is not fails the test | unit |
| AC-16 | the release check of the template is on `main` | every shipped schema is saved and released | no refusal | holdout |

Must not change:

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-17 | the hidden rows of `theme-company-reading`, `theme-lab-link-types`, `argus-involvement`, `voting-rules-engine` | they run | they pass as before | holdout |
| AC-18 | a stored run of an earlier version | its result is opened in Theme Lab | the reading, the quotes and the type of link are the same as before | holdout |
| AC-19 | the prompts of segment, plan, company reading and link extraction | the text sent to the model | unchanged | unit |
