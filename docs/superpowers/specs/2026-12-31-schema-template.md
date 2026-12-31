# One schema template for every extraction

Status: Approved on 2026-12-31 by the project's coordinator, on the owner's order of 00:09 ("Ein zentrales Schema Template festlegen das von jedem Prozess genutzt werden muss") and the owner's standing word that recommended options may be taken; the owner can still change it
Slug: `schema-template`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency.
Size: `M`, four slices, one PR each. Each PR says `Spec: schema-template` and has a line `Rows:` with its ids from "Slices". Slice 1 is the exception: it goes in before the hidden tests exist, so its rows run with slice 2.
Order: 1, 2, 3, 4. Slice 3 after slice 2 of `theme-lab-draft-schema`. Slice 4 after slice 1 of `theme-lab-schema-rules` and after the shipped schemas are filled (own item, no spec yet).
Prototype: https://claude.ai/artifact/UNkJrhpnASzMepkYqehASe. Where this spec and the prototype differ, this spec wins; the differences are listed at the end.

## Summary

Everything ARP reads out of a report is described by a schema. Until now a schema did not have to say whose number it asks for or which one, and every screen filled it in its own way. From now on there is one template. It says how each field is filled, with the three levels of check rules in it. Argus View, Theme Lab, Design Studio and the drafts ARP writes all use it, the same screen shows and fills a schema everywhere, and a schema with gaps cannot be released.

The border (owner, 2026-12-31 00:13): what is read and its check rules stand in the schema; every other setting stands in the Extraction Profile.

## Decisions

1. **One template, no kinds.** Ready-made sets of values are a start for a schema, not another template.
2. **A draft may have gaps, a release may not.** Saving a field never asks for more than today. A gap is shown as `Missing` until it is filled.
3. **Three levels of check rules**: 1 "Each value", 2 "Values against each other", 3 "Plausibility". Levels 1 and 2: a broken rule is read again first, then a person decides. Level 3 flags the value and is never read again; whether a flag goes to Review is the Argus item's.
4. **When a rule applies is no choice any more.** A new or changed rule of level 1 or 2 is stored with its key in `during_extraction`, except a formula with `answer(…)` and a rule on a field made from others. A rule nobody touches keeps what is stored. The key is not shown.
5. Released versions keep their content and stay usable, also with gaps.

## Non-goals

- Filling the shipped schemas (`extraction schemas`, own item) and the values of Theme Lab (`theme-lab-schema-rules`).
- The reading itself: groups in one call, reading again, the settings of the Extraction Profile (Argus item).
- Changing stored schemas. Nobody's draft or released version is rewritten.

## Slice 1: the template and its keys

`FieldDefinition` gets these keys. An unset key stays out of the stored content, so stored fields keep their content hash.

| Key | Content |
|---|---|
| `whose` | `company`, `part` or `either`; unset on a field of an object type |
| `part`, `part_words` | with `part`: the business, country or site in words, and the words that name it in a report |
| `value_kind` | `actual`, `base_year`, `target`, `change` or `either`; everything planned is a `target`; `either` when a plan and a fact both count and the entry says which it is |
| `measured_against` | the total, the earlier year or the one unit it relates to |
| `does_not_count` | what is easily taken for the value and is not it |
| `group` | 1 to 60 characters; fields with the same group can be read in one call |
| `unit_as_printed` | true: the unit differs from company to company, the value keeps the printed one |

`GET /api/extraction/schema-template` returns the entries in this order, each with `name`, `keys`, `needed`, `how`, `example`, `level`. An entry is a **gap** as follows; a field made from other fields (`derived_rule`, `computed_from`) has none.

| Entry | A gap when | Level |
|---|---|---|
| Field name | empty | |
| What it asks (`description`) | empty | |
| Unit | type `number`, no `unit` and not `unit_as_printed` | |
| Group | never | |
| Whose value | `whose` unset and no `object_type` | |
| Which part | `whose` `part`, `part` empty | |
| Words for the part | `whose` `part`, `part_words` empty | |
| Which value | a number, amount or percentage without `value_kind` | |
| Measured against | empty, and it is a percentage, or a number or amount with `value_kind` `change` or with `/` or the word `per` in its unit | |
| What counts (`extraction_instructions`) | empty | |
| What does not count | empty, for a number, amount, percentage or yes or no | |
| Words for the value (`seed_keywords`) | fewer than 3 | |
| Limits of the value | a number, amount or percentage without `min_value`, `max_value` and `non_negative` | 1 |
| Rules between fields | never | 2 |
| Plausibility | never | 3 |

The text every model call reads for a field (`model_instructions`) gets a line for each filled entry: `Whose value`, `Which value`, `Measured against`, `Does not count`. Without them it is as before, byte for byte.

## Slice 2: the Schema Workbench

**Template.** The switch over the list has a third side, `Template`: one table with the columns `Entry`, `Needed`, `How to fill it`, `Example`, from the API. Address `#/transition/workbench?list=template`.

**The field window** asks in the order of the template. `Extraction instructions` is now called `What counts`, `Seed keywords` `Words for the value`.

- `Group (optional)`, with the groups of the schema as suggestions. Not on a field of an object type.
- `What exactly is meant`: `Whose value` with `The whole company`, `A part of it`, `Either`; for numbers `Which value` with `Actual`, `Base year`, `Target`, `Change`; `Which part` and `Words for the part` when it is a part; `Measured against` when the template needs it. Below it one sentence says what ARP looks for, once everything is chosen.
- `Unit` for a number has the box `As printed in the report`.
- `What does not count`.
- `Check rules`, for numbers: `Lowest value`, `Highest value`, `Never negative` (level 1), `Flag it when it moves by more than … % from the year before` (empty: never, stored null) and `… % from another source` (0 to 100; empty says `Enter a number from 0 to 100.`) (level 3). For every field the rules of level 2 that sit on it, as sentences.
- `High risk` and `Accept without a person from a confidence of` are no longer here: they belong to the Extraction Profile. Their stored values stay as they are, and the closed line of `More settings` no longer names `High risk` or `Own limits`.

An entry with a gap has the word `Missing` at its label. Saving works with gaps. Reading a field shows every filled entry under the names of the template, and `Missing` for a gap.

**The list of fields** has the new columns `Whose value` and `Which value` and stands under the names of the groups, each with its number of fields behind it (`Capex 1`), in the order in which the groups first appear, fields without a group last under `No group`; no group rows when no field has a group. With gaps the line `<n> of <m> fields miss something the template asks for.` stands over it (`1 of <m> fields misses …`), with `All <m>` and `Incomplete <n>`.

**Rules** has three parts, `Each value`, `Values against each other`, `Plausibility`, each with its number of rules. `Plausibility` lists formulas that only note, and a limit only when it is not the standard: `Green capex share moves by at most 30 % from the year before`, `… differs by at most 5 % from another source`; under it stands `Every other number is flagged when it moves by more than 50 % from the year before or differs by more than 1 % from another source.` The line `<r> rules on <k> fields` counts as today, without these limits. All kinds of `New rule` stay. The question `When does the rule apply?` and the column that showed the answer are gone. What happens with a broken rule stands under its form and when it is read: with the key `If a value breaks the rule, ARP reads the report once more. If it still breaks, a person sees it in Review.`, without it `A value that breaks the rule is kept, marked and sent to Review.`, for a formula that only notes `… it is kept with a note.`

**Release** lists the fields with gaps with what is missing and `Fill in`, which opens the field in its form; after `Save` the release screen is there again. A row `Filled as the template asks` says `All <m>` or `<k> of <m>`. Until slice 4 the gaps are a notice and `Release` stays on.

**Ready-made values.** `New schema` has a fifth way, `Ready-made values`: `How a company is involved in one activity.` It asks for `Activity` and `Words for the activity`, then shows the values of Theme Lab in their four groups, each with a tick, the recommended ones ticked, with `Recommended`, `All` and `None`. `Create draft` saves v1 with these fields. Backend: `GET /api/extraction/ready-made/activity` gives the groups with their values (`key`, `name`, `meaning`, `recommended`), read from Theme Lab's own list; values that need the theme graph (`parts`, `materials`) are not offered. `POST /api/extraction/ready-made/activity` (role `analyst`) with `name`, `activity`, `words`, `keys` gives the schema without saving it, made by the same code as Theme Lab's own fields: schema id as for `New schema`, field ids `<schema id without sch_>_<key>`, fields in Theme Lab's order. `422`: `Give the schema a name.`, `Name the activity.`, `Give at least one word for the activity.`, `Choose at least one value.`, `Unknown value: <key>.`

**Drafts ARP writes** (`Describe it`, `Upload a document`) fill the entries of the template. The prompt lists the entries from the template itself. What the answer leaves out stays a gap.

## Slice 3: the same screen in Argus View and Theme Lab

The schema screen (fields, field window, rules, test, release, versions) is one component. In the Workbench it is a page, elsewhere the same screen in a wide window with the schema's name as title. Inside the window its buttons change the content of the window, not the address. Closing it with unsaved input asks first, as on the page. Escape and X act on the top window only.

- **Argus View, New extraction, Schema**: `Open this schema` opens the window. If the chosen version was changed in it, the step shows the new content. If a newer version came out of it, the step keeps its version and shows `v<n> is newer.` with the button `Use v<n>`. The table of the step shows `Whose value` and `Which value` in place of the search queries.
- **Argus View, project**: `Setup`, section `Schema`, has the button `Open this schema` in the row of the project's schema. The project keeps its version; when a newer one is released, the row has the button `Use version <n>` (`POST /api/argus/projects/{id}/schema/version`), which moves the project to it. Green bonds: `Open this schema` in place of `Open Design Studio`; `Add it as a draft` opens the window after saving.
- **Theme Lab, Draft Schema**: its view `Fields` opens the shared field window, its view `Rules` is the shared rules screen. What Theme Lab adds stands in `theme-lab-schema-rules`.
- `Open in Schema Workbench` stays as a link in the window's head.

## Slice 4: a release without gaps

- `POST /api/extraction/schemas/{id}/versions/{version}/release` answers `422` for a version with gaps: `“<field>” is not filled yet: <entries, joined with ", ">.`, with more such fields `<n> more fields have gaps.` (`1 more field has gaps.`). The problem of a formula rule comes first, as today.
- `Release` in the Workbench is off while there are gaps. `Approve schema` of a theme uses the same endpoint and shows the same answer.
- Only this endpoint checks. Every other way a version is released (project copy, compare, rules, calibration, `ensure_schema`, built-in schemas, imports, Research Desk, a value added in a project) works as today, also with gaps.
- A test holds every shipped schema and every generated value of Theme Lab to no gaps.
- A schema from a Research Desk answer and a value added in a project get what is known: `whose` `company`, for a number `value_kind` `actual`, and the name as first word.

## Differences from the prototype

One template instead of four. Saving a field with gaps works. The limits stand in the field window. High risk and the confidence limit left it.

## Earlier rows this replaces

- `schema-workbench-a`: AC-48 and every row that chooses or shows `During extraction` or `After extraction` (the choice is gone); AC-49 (the rule now has its key). Rows that name the inputs `Extraction instructions` or `Seed keywords` use the new names. From slice 4 on, AC-77, AC-79, AC-79c and AC-84b need a schema without gaps.
- `schema-workbench-more-settings`: AC-3, AC-4, AC-5, AC-10, AC-11, AC-12, AC-13, AC-19, AC-28, AC-29, AC-37 where they name high risk, the confidence, or the two limits under `More settings` (the limits stand under `Check rules`, high risk and the confidence are not there).
- `rule-formulas`: AC-48 and AC-66 (no choice any more). From slice 4 on, AC-30 and AC-59 need a schema without gaps.
- `theme-lab-draft-schema`: from slice 3 on, the column `Checked` and the choice `While reading` / `After reading` are gone.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6
- Slice 2: AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27
- Slice 3: AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36
- Slice 4: AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46

Must not change: the content hash of every stored schema (AC-3, AC-6), the text to the model for a field without the new keys (AC-4), saving a field with gaps (AC-11), `high_risk` and the confidence limit as stored (AC-12), releases by the app itself (AC-42).

## Acceptance

`S`: a draft v1 with the amount `Total capex` (EUR) and the percentage `Green capex share`, both with name, description, instructions and three keywords, and none of the new keys. `F`: `S` with both fields filled: `whose` `company`, `value_kind` `actual`, `does_not_count`, `non_negative` on the first, 0 to 100 and `measured_against` `Total capex` on the second.

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-1 | role `viewer` | `GET /api/extraction/schema-template` | `200`, 15 entries with the names and the order of the table in slice 1; `level` 1, 2, 3 on the last three, null on the others | holdout |
| AC-2 | — | `POST /api/extraction/schemas` with a field that has all eight keys, then `GET` | the eight keys come back as sent | holdout |
| AC-3 | `S` stored | `GET` it, then `POST` the same content again | none of the eight keys is in a field; the version stays 1 | holdout |
| AC-4 | a field with and one without the new keys | the text the model reads is built | with them it has the lines `Whose value: …`, `Which value: …`, `Measured against: …`, `Does not count: …`; without them it equals the instructions | unit |
| AC-5 | a field with one gap each, as in the table of slice 1 | its gaps are listed | exactly the named entry; none for a field made from others; no `Whose value` for a field of an object type | unit |
| AC-6 | a stored field from before this change | it is read and written again by the new code | its content is the same, byte for byte | unit |
| AC-7 | — | open `#/transition/workbench?list=template` | a table with 15 rows; the row `Which value` says `For numbers` | holdout |
| AC-8 | `S` | open it | the line `2 of 2 fields miss something the template asks for.`; `Total capex` shows `Missing` under `Whose value` and under `Which value` | holdout |
| AC-9 | `S` | edit `Total capex`, choose `The whole company` and `Actual`, type what does not count, tick `Never negative`, `Save`, reload | stored: `whose` `company`, `value_kind` `actual`, the text, `non_negative` true; the line says `1 of 2 fields misses something the template asks for.`; `Incomplete 1` lists only the other field (journey: fill a field) | holdout |
| AC-10 | `S` | edit `Total capex`, choose `A part of it`, type `the cement business` and the word `cement`, `Save`; edit again, choose `The whole company`, `Save` | first `part` and `part_words` are stored; afterwards neither key is there | holdout |
| AC-11 | `S` | change only `What counts` of `Total capex`, `Save` | it is saved; the stored field differs from before only in `extraction_instructions` | holdout |
| AC-12 | `S` with `high_risk` true and `auto_accept_min` 0.95 on `Total capex` | edit it, change `What counts`, `Save` | the form has no `High risk` and no `Accept without a person from a confidence of`; both keys are stored as before | holdout |
| AC-13 | `S` | edit `Total capex`, then choose `Change` | `Measured against` is not there at first, then it is there and marked `Missing` | holdout |
| AC-14 | `S` | give `Total capex` the group `Capex`, `Save`, reload | the list shows in this order the group row `Capex 1`, `Total capex`, the group row `No group 1`, `Green capex share` | holdout |
| AC-15 | `S` plus the number `Tonnes sold` without unit | edit it, tick `As printed in the report`, `Save` | stored `unit_as_printed` true; `Unit` is not marked `Missing` | holdout |
| AC-16 | `S` | edit `Green capex share`, lowest `0`, highest `100`, year before `30`, `Save`, open `Rules` | stored `min_value` 0, `max_value` 100, `prior_change_max` 0.3; `Green capex share is between 0 and 100 %` under `Each value`, `Green capex share moves by at most 30 % from the year before` under `Plausibility`, each part with the number 1 | holdout |
| AC-17 | `S` plus the amount `Green capex` (EUR) | `Rules`, `New rule`, Compare, `Green capex` not larger than `Total capex`, `Add rule`, reload | `Green capex is not larger than Total capex` stands under `Values against each other`, whose number is 1; stored: `le_of` and `during_extraction` [`le_of:<id of Total capex>`] | holdout |
| AC-18 | as AC-17 | `Rules`, `New rule` | the page and the open form contain neither `During extraction`, `After extraction` nor `When does the rule apply?` | holdout |
| AC-19 | as AC-17 | add a formula rule with `answer(…)` | it is stored without a key in `during_extraction`; its text says `A value that breaks the rule is kept, marked and sent to Review.` | holdout |
| AC-20 | `S`, role `approver` | open `…/release` | a table with both fields and what is missing; `Filled as the template asks` `0 of 2`; `Fill in` opens the field's form, after `Save` the release screen is there | holdout |
| AC-21 | `F`, role `approver` | open `…/release`, hold `Release` | `All 2`; the version is released | holdout |
| AC-22 | — | `GET /api/extraction/ready-made/activity` | four groups; `revenue_pct` is recommended; neither `parts` nor `materials` is there | holdout |
| AC-23 | — | `POST /api/extraction/ready-made/activity` with `keys` [`volume`, `revenue_pct`], `activity` `Heat pumps`, `words` [`heat pump`], a name | `200`, the fields `Heat pumps: revenue share` and `Heat pumps: volume produced or sold` in this order; `GET` of the schema id is `404` | holdout |
| AC-24 | — | the same with an unknown key, with no key, without words, without an activity | `422` with the texts of slice 2; role `viewer` gets `403` | holdout |
| AC-25 | — | `New schema`, `Ready-made values`, a name, `Heat pumps`, the word `heat pump`, `None`, tick `Revenue share`, `Create draft`, reload | the schema opens as `v1 · draft · 1 field` (journey: ready-made values) | holdout |
| AC-26 | a stand-in model that answers `whose`, `value_kind` and `measured_against` for one field and leaves them out for another | `Describe it`, and `Upload a document` | the first field of the draft has the three keys, the second none | unit |
| AC-27 | 390 × 844 | open the screens of AC-7, AC-8 and AC-20 and the form of `Total capex` | `document.documentElement.scrollWidth` is at most 390 on each | holdout |
| AC-28 | New extraction, step Schema with `F` chosen | look at the step | the table has `Whose value` and `Which value` and no `Search queries` | holdout |
| AC-29 | as AC-28 | `Open this schema`, then `Rules`, then back to the fields | a window titled with the schema's name shows the fields, the rules, the fields; it has the link `Open in Schema Workbench`; the address is the same throughout | holdout |
| AC-30 | as AC-28, `F` a draft no run has used | `Open this schema`, change `What counts` of `Total capex`, `Save`, close, reload | the step and `GET` show the new text; the chosen version is unchanged (journey: change a schema in Argus) | holdout |
| AC-31 | as AC-28, `F` released | change a field in the window, `Save draft`, close | the step still shows v1 and `v2 is newer.`; `Use v2` chooses it | holdout |
| AC-32 | as AC-28 | edit `Total capex` in the window, type into `What counts`, Escape, choose to stay | the question about unsaved input came; both windows are open and the text is there | holdout |
| AC-33 | a project with a copied schema | `Setup`, `Schema`, `Open this schema` | the window with the schema's name; the address stays | holdout |
| AC-34 | an approved theme with a draft schema | `Draft Schema`, `Fields`, choose a value, edit | the field window has `Whose value`, `Which value`, `Check rules`, as in the Workbench | holdout |
| AC-35 | as AC-34 | `Rules` | the parts `Each value`, `Values against each other`, `Plausibility`; the choice `Applies to` is in the form of a new rule | holdout |
| AC-36 | 390 × 844 | the window of AC-29 | `document.documentElement.scrollWidth` is at most 390 | holdout |
| AC-37 | `S`, role `approver` | `POST …/release` | `422`, `“Total capex” is not filled yet: Whose value, Which value, What does not count, Limits of the value. 1 more field has gaps.`; still a draft | holdout |
| AC-38 | `F`, role `approver` | `POST …/release` | `200` | holdout |
| AC-39 | `S`, role `approver` | open `…/release` | `Release` is disabled | holdout |
| AC-40 | `S` plus a formula rule without examples | `POST …/release` | the `422` of `rule-formulas` AC-28 | holdout |
| AC-41 | a version with gaps that is stored as released | a run is started with it | it starts; the stored version is unchanged | unit |
| AC-42 | a released schema with gaps | it is copied into an Argus project | the copy is released | unit |
| AC-43 | every shipped schema and every value of Theme Lab | its gaps are listed | none | unit |
| AC-44 | a value is added in an Argus project; a Research Desk answer is handed over | the released schema is read | the field has `whose` `company`, a number `value_kind` `actual` | unit |
| AC-45 | a theme's draft with a gap, role `approver` | `Approve schema` | the text of AC-37 for its first field with a gap; still a draft | holdout |
| AC-46 | any order of save, edit, test, copy and release | after each step | `SV3: the release endpoint never releases a version with gaps` (model `test_schema_versions.py`, with a planted bug) | unit |
