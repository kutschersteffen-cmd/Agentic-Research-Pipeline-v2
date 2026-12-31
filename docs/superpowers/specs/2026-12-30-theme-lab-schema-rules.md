# Theme Lab: its schemas follow the template, with check rules in three levels

Status: Approved on 2026-12-31 by the project's coordinator, on the owner's order of 00:09 and the owner's standing word that recommended options may be taken; the owner can still change it. The five values of 00:18 were added after that
Slug: `theme-lab-schema-rules`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency. No change under `arp/extraction`, `arp/llm`, `arp/checks`, `arp/golden_set` or in `arp/config.py`.
Size: `M`, three slices, one PR each: 1 the values filled to the template (backend, small, first), 2 rules between values, checking again and warnings (backend), 3 what Theme Lab adds to the shared schema screen. Each PR says `Spec: theme-lab-schema-rules` and has a line `Rows:` with its ids from "Slices".
Order: slice 1 as soon as the template keys are in main, and before the release check of the template goes on, which would block the approval of a theme otherwise; slice 2 after it, its rows with "Read" and those about read values after slice 1 of `theme-lab-values`, those with the classification or `clear` after its slice 2; slice 3 after the shared schema screen, with slice 2 of `theme-lab-draft-schema`, whose view "Rules" it replaces, and its rows about Review and Values after slices 3 and 4 of `theme-lab-values`.

## Summary

The owner on 2026-12-30: "bisher habe ich keine möglichkeit gehabt regeln in theme lab schemas einzugeben" (23:39), after "ok. das gleiiche muss aber für die schemas in theme lab gelten" (23:38) about the three levels of checks in Argus. Today a rule of a theme's schema can only be entered in the Schema Workbench, and a schema made from the theme graph brings nearly none.

On 2026-12-31 at 00:09 he asked for one central template that every process has to use, with the check levels 1, 2 and 3 in it, for a schema of that form for every kind of extraction with fitting rules, and for one look in Argus and Theme Lab. The template, its release check and the shared screen are a spec of their own. This one is Theme Lab's part.

After this change every value of a theme's schema says whose number it is and whether it is an actual value, a target or a change. A new schema starts with rules in all three levels, and an analyst can add, change and delete rules in the window "Draft Schema", own formulas included, for one activity, for all, or across activities. A changed rule is applied to the values that were read already, without a model call.

## Decisions

1. **Same template, same screen, same calculation as in Argus.** Nothing is calculated in Theme Lab's own code.
2. **Three levels**: 1 "Each value", 2 "Values against each other", 3 "Plausibility".
3. **Levels 1 and 2 are errors, level 3 is a warning.** An error sends the value back to the model first and then to a person, as the shared reading does it; until that reading is in the app, straight to a person. A warning is shown and stops nothing.
4. **The standard rules are a start.** They are ordinary rules, every one can be changed or deleted. A schema from before this change keeps its content until someone adds them.
   A changed rule costs nothing: values that were read are checked again by code, not read again.
5. **A missing value breaks no standard rule.** Values are compared only for the same period; a value without a period counts for every one.

## Non-goals

- The template keys, the release check and the shared screen (spec of the central schema template).
- The company reading (revenue range, risks, opportunities) and the type of link as schemas: own item.
- A comparison with another source. Theme values have none to compare with yet, so the window does not show that limit.
- The limits of the classification (50 % and 10 %). They judge a company, not a value that was read.

## Slice 1: the values filled to the template

**The values in the form of the template.** `generated_field` sets these keys, so every newly built schema has them, on whichever way it is made (window, `ensure_schema`, catalogue, `POST /api/taxonomies/…/schema`, command line):

| Key | Content |
|---|---|
| `whose`, `part` | `part`, "<activity>, or the segment that is mainly this activity" |
| `part_words` | the search words of the activity |
| `does_not_count` | what does not count for the activity, from the theme; if it says nothing: "The company as a whole, and other businesses." |
| `seed_keywords` | at least three; the words of the activity and of the value, as today; `revenue_pct`, `capex_pct` and `opex_pct` get two more words each |
| `unit` | "%" for percentages; `unit_as_printed` for `capacity`, `capacity_planned`, `volume` and `margin_change`, whose instruction names percentage points |
| `group` | the name of the activity, cut at 60 characters, so its values are read together |
| `value_kind` | `target` for `revenue_target`, `capacity_planned` and `capex_planned`; `change` for `margin_change` and the five values that end in `_change_pct`; `actual` for every other number, amount and percentage |
| `measured_against` | "total revenue" for `revenue_pct` and `rd_pct`, "total capital expenditure" for `capex_pct`, "total operating expenditure" for `opex_pct`, "the year before" for the changes |
| limits | `non_negative` for `revenue_amount`, `rd_amount`, `backlog`, `order_intake`, `capacity`, `capacity_planned`, `volume`, `capex_amount`, `capex_planned` and `revenue_target`; 0 to 100 for the shares; from -100 for the five changes in per cent, three of them as today; -100 to 100 for `margin_change` |
| `prior_change_max` | 0.5 for every `actual` number, amount and share, null for the others |

- `open_entries` of the template is empty for every generated field.
- **The list of values** is also a template that can be picked for any activity in the Schema Workbench ("How a company is involved in an activity", thread "Create schemas for every extraction"). It calls `generated_field`, so there is one list. The owner on 2026-12-31, 00:18: "revenue, revenue change, capex, capex changes, programs, order book, etc...davon spreche ich". Missing for that are five values, all in "Recommended":

| Group, after | Key | Name | Type, kind | ARP is told |
|---|---|---|---|---|
| business, `revenue_amount` | `revenue_target` | Revenue target | amount, `target` | The revenue the company aims at with this activity, with currency and target year. |
| early, `rd_programme` | `programmes` | Named programmes and initiatives | text | Name and purpose of each strategy, investment or growth programme tied to this activity, without R&D programmes. |
| growth, `backlog` | `backlog_change_pct` | Change of order book | percentage, `change` | The stated change of the order book for this activity against the year before, negative when it fell. |
| growth, `capex_amount` | `capex_change_pct` | Change of CapEx | percentage, `change` | The stated change of the capital expenditure for this activity against the year before, negative when it fell. |
| growth, `capex_change_pct` | `capex_planned` | Planned CapEx | amount, `target` | The investment that is announced or approved but not spent yet for this activity, with currency and years. |

- Also new is the value `capacity_planned`, group `growth`, after `capacity`, in "Recommended": "Planned capacity", "The capacity that is planned or under construction, with its unit and the year it starts." `capacity` becomes "Installed capacity" and asks only for what is installed. So "Recommended" has 29 values for M and 27 for P, 32 are there in all, the classification of `theme-lab-values` uses it (slice 2): "Investing now" also fits with a `capacity_planned` above 0, and the column "Capacity change" shows it as "500 MW planned". The rule that looks for "planned" in the text of the capacity stays.
- `capex_amount` counts what was spent, not what is planned; `rd_pct` counts R&D for this activity only, no company-wide figure. Their instructions say so.
- "As today" keeps its 16 values, with these instructions.

A stored schema keeps its fields as they are. The KPIs of a theme, which come in as "Other values", are filled by a person. `GET …/schema-draft` has `template_missing`: the names of the values with an open entry.

## Slice 2: rules between values, checking again, warnings

**Standard rules.** Level 1 and level 3 are the limits of slice 1. The rules of level 2 are made by one separate function, called when the first draft from the theme graph is made and by the endpoint below.

| Level | Values of an activity | Rule |
|---|---|---|
| 2 | `revenue_pct` and `revenue_amount`, each with `stage_commercial` | broken if it is above 0 and "On the market" was answered "no" |
| 2 | `milestone` with `stage_commercial` | broken if it is first commercial or series production and "On the market" was answered "no" |
| 2 | `revenue_pct` of all activities; `capex_pct` of all activities | those found (`sum_found`) add up to at most 101, one point for rounding; only with two activities or more; the rule stands at the value of every activity |

- The rules of level 2 are formula rules with a fixed id from rule and activity, one example that is kept and one that is broken, so the schema can be approved. 
- A rule is made when all its values are on. When a value is switched off, a standard rule that names it and was not changed leaves with it, without the 409 for other rules; a changed one gives the 409 as any rule of a person. The rule for the shares is written anew for the activities that are left, and leaves below two. Rules that left do not come back by themselves.
- `POST …/schema-draft/standard-rules` (role analyst) fills the keys and limits of slice 1 on every generated field that has no `whose` yet, brings `capacity`, `capex_amount` and `rd_pct` to the new instruction there if a person did not change it, and adds every standard rule of level 2 that is missing for the values that are on, also one that a person had deleted. It writes an unchanged share rule for the activities there are now. A limit that a person set or emptied and a rule that a person changed stay. It answers with the draft and `added` (counted as `standard_missing`), and stores nothing if `standard_missing` is 0 and every generated field is filled. It is for schemas from before, after switching values on, and for a new version of the theme with a new activity. `GET …/schema-draft` has the number of missing rules as `standard_missing`, counting the same rule in several activities once. Values copied from another schema: `standard_missing` 0 and 409 "The values come from another schema. It has its own rules."
- `rebuild` ("New version from the theme") calls the same function for the new draft. The window says before it: "Rules and limits you changed are lost."

**Checking without reading.** This changes `theme-lab-values`:

- A value is missing only if what is asked has changed since it was read: type, unit, allowed values, instruction, search words, document type, and the keys of the template that the model gets to see (`whose`, `part`, `part_words`, `value_kind`, `measured_against`, `does_not_count`). A version of the field that differs only in limits, rules, group or other settings does not make it missing. So filling the template on a schema from before makes its values be read again once, because whose number it is was not asked before.
- "Fields that hang together" are no longer read again. After a reading, and when a schema with other rules or limits is released, `check_record` checks all stored rows of the company again with the released schema, without a model call. Checks that need the document keep their stored result. Each check starts from the row as it was read: a `CHECK_FAILED` that came from a check is taken off first, one from converting the value stays. For each field only the rows of its newest reading take part; those of older reports serve only the comparison with the report before. `status` and `reasons` follow. A decision on a value stays.
- So that last year's value is there, all periods of a reading are stored; the newest is shown.

**Warnings.** This changes `theme-lab-values`:

- The checks `prior.*` set no `CHECK_FAILED` and do not make a row `doubtful`. The row stays `clear` and gets `warnings`, a list of sentences that Theme Lab writes from the two values: "70 % more than the year before (100 to 170)." or "41 % less than the year before (170 to 100)." All other failed checks count as before.
- New is a comparison with the reading before: if last year's value does not stand in the same reading, and the field has a row from an older report with an earlier period, the row gets "70 % more than in the report before (100 to 170)." above the same limit. A rejected value is not compared, a corrected one as corrected.
- Both only with the same unit after conversion (`canonical_unit`), and only for values that are `actual`.
- `GET …/values` has `warnings` per row, and `values.csv` a column Warnings at the end. The group `values` of `GET …/clear` has `warnings` per item and lists those with one first.

## Slice 3: what Theme Lab adds to the shared screen

The view "Rules" of the window is the shared screen for rules, with its three levels "Each value", "Values against each other" and "Plausibility". Theme Lab adds:

- **"Show"** with "All activities" and each activity. A value or rule that is the same in several activities is one row; otherwise the row says "2 activities differ" and opens to one row each. The head counts such a row once: level 1 values with a limit of their own, level 2 rules, level 3 values with a limit.
- **"Applies to"** in the form of a new rule: "All activities", "Across activities" and each activity. With "All activities" the form offers the values once, without the activity in the name; the formula is checked with the names of the first activity that has all of them and written into each that does ("Added to 3 of 4 activities. One lacks a value."). "Across activities" offers the values of all activities. With "All activities" shown, change, "Delete" and "Undo" act on all, else on the one shown.
- A line with "Add them" for a schema with something missing: "5 standard rules are not in this schema." or "12 values do not say yet whose number they are.", or both. If values were read already, it asks first: "The values of 96 companies will be read again with the next reading." Then "5 rules added."
- The view "Fields" shows the keys of the template and the rules at each value.
- **Review** and the tabs **Run** and **Values** of `theme-lab-values`: a warning stands as a grey line under the value, not amber. The line of clear values says "214 values, 6 with a warning".
- A viewer reads and changes nothing. A change of an approved schema starts the draft of the next version, as everywhere in the window.

## Tests that change

- AC-4 of `theme-lab-draft-schema` ("As today" is version 1 field by field) changes to: the same 16 ids and names in the same order, apart from "Installed capacity".
- Rows of `theme-lab-draft-schema` and `theme-lab-values` that count the values of "Recommended" change from 23, 21, 44 and 26 to 29, 27, 56 and 33 (four calls for 29 values and one check for each). AC-18 of `theme-lab-values` has 29 fields, at most 4 reading calls and 29 checks.
- Tests of slice 1 of `theme-lab-draft-schema` that compare whole fields of a fresh schema, or its number of rules, get the standard rules. The unit row of `theme-lab-values` about a rule that names `revenue_amount` changes to: it is not read again, and the rule is checked with the stored value. AC-55 and AC-56 of `theme-lab-draft-schema` stay as they are there, except that the list has the standard rules too.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6
- Slice 2: AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29
- Slice 3: AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41

Must not change: the ids of the fields, and every name, instruction and search word that is not named above; a schema from before without a click (AC-14); the checks of Argus.

## Acceptance

Fixture "Fresh" as in `theme-lab-draft-schema`: a theme with the activities M ("Electrolyser manufacturing") and P, a schema made after this change with "Recommended". "Old": the same theme with a schema released before this change. "Read" as in `theme-lab-values`.

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-1 | Fresh | `GET …/schema-draft` | `open_entries` is empty for every value; each has `whose` `part` and its activity as `group`, every number a `value_kind` and a limit; `template_missing` is empty | holdout |
| AC-2 | Fresh | `GET …/schema-draft` | M has 29 values and P 27; `capacity_planned`, `capex_planned` and `revenue_target` have the `value_kind` `target`, `capex_change_pct` and `backlog_change_pct` `change`, `capacity` `actual` | holdout |
| AC-3 | Fresh | `GET …/schema-draft` | `revenue_amount`, `backlog`, `order_intake`, `capacity`, `capacity_planned`, `volume`, `capex_amount`, `capex_planned` and `revenue_target` of M and P have `non_negative`; `revenue_pct` has 0 to 100 | holdout |
| AC-4 | An activity whose only search word is its name | its schema is made by `ensure_schema` | `open_entries` is empty for every value; the schema can be released | unit |
| AC-5 | Fresh, released; the model says 2.5 percentage points for `margin_change` | the values are read | the row is `clear` | unit |
| AC-6 | A schema released before this change | it is loaded and used by a run | its fields and content hash are as before | unit |
| AC-7 | Read; the model says `capacity_planned` 500 for A, and its `revenue_pct` is rejected | `GET …/classification` | A is `investing`, decided by `capacity` | holdout |
| AC-8 | Fresh | `GET …/schema-draft` | the five rules of level 2 are there (three in each activity, two for the shares of all) and `standard_missing` is 0 | holdout |
| AC-9 | Fresh | the schema is released without any other change | it works: every formula has a kept and a broken example, and all come out as said | holdout |
| AC-10 | Fresh, released; the model says 30 % and 80 % for `revenue_pct` of M and P of one company, both for 2025 with a quote that is in the report | the values are read | both rows are `doubtful` with "A rule is broken: …"; with 30 % and 60 % both are `clear` | holdout |
| AC-11 | Fresh, released; the model says `revenue_amount` 40 and `stage_commercial` "no" for M, both for 2025 with a quote that is in the report | the values are read | `revenue_amount` of M is `doubtful`; with no answer for `stage_commercial` it is `clear` | holdout |
| AC-12 | Fresh, released; the model says `volume` -5 | the values are read | the row is `doubtful` | holdout |
| AC-13 | Fresh, released; A matches only M | the values are read | A has rows for the values of M only; the share rule breaks nothing | holdout |
| AC-14 | Old | `GET …/schema-draft`, a value is switched on, and a new run | no field has a rule it did not have; `standard_missing` is above 0 | holdout |
| AC-15 | Old | `POST …/schema-draft/standard-rules`, then again | a draft of version 2 has the standard rules and all keys of the template, and can be approved, with `template_missing` empty; `added` is what `standard_missing` was; the second time `added` is 0 and nothing is stored | holdout |
| AC-16 | Fresh | `stage_commercial` is switched off for all, then on, then `POST …/schema-draft/standard-rules` | no 409; the rules that name it leave in both activities, `standard_missing` is 3 after it is on again, then they are back | holdout |
| AC-17 | Fresh; a rule that names `stage_commercial` was changed by a person | `stage_commercial` is switched off | 409 that names this rule; nothing has changed | holdout |
| AC-18 | Fresh; the highest value of `revenue_pct` of M is set to 90 | `POST …/schema-draft/standard-rules`, and a new version of the theme with a third activity, then the same call there | `max_value` stays 90; the third activity gets its rules and stands in the share rule | holdout |
| AC-19 | Read; the highest value of `revenue_pct` of M is set to 50 and the schema released | `GET …/values`, then `POST …/values/run` | A `revenue_pct` (62) is `doubtful` without a model call; the run is refused with "Every value is read."; set back to 100 and released, the row is `clear` again | holdout |
| AC-20 | Old, its values are read | the standard rules are added and the schema approved; `GET …/values` | `missing` is the number of its companies | unit |
| AC-21 | Read; a new value of M with a rule that names `revenue_amount` is released | the values are read | only the new value is read; its rule is checked with the stored `revenue_amount` | unit |
| AC-22 | Read; `volume` of A is 170 for 2025 and 100 for 2024 in the same report, same unit | `GET …/values` | one row, 170, `clear`, with the warning "70 % more than the year before (100 to 170)." | holdout |
| AC-23 | `volume` of A was 100 for 2024 in the report before; a new report says 170 for 2025 and no year before | the values are read again | the row is `clear` with "70 % more than in the report before (100 to 170)."; with 120 there is no warning | holdout |
| AC-24 | `capacity` of A was 1,200 MW for 2024; a new report says 1.2 GW for 2025 | the values are read again | no warning | unit |
| AC-25 | `volume` fell from 170 to 100; `revenue_change_pct` went from 5 to 25 | `GET …/values` | "41 % less than the year before (170 to 100)."; no warning at the change | unit |
| AC-26 | A row with a warning | `GET …/clear`, and the group is approved | it stands first with its warning; the approval counts for it too | holdout |
| AC-27 | A row with a warning and a broken rule of level 2 | `GET …/values` | it is `doubtful`, with the reason and the warning | unit |
| AC-28 | A schema copied from another one | `POST …/schema-draft/standard-rules` | 409 "The values come from another schema. It has its own rules." | unit |
| AC-29 | A user with the role viewer | `POST …/schema-draft/standard-rules` | 403 | unit |
| AC-30 | Fresh | the view "Rules" is opened | three sections "Each value", "Values against each other" and "Plausibility" with the numbers 17, 5 and 8 | holdout |
| AC-31 | The view "Rules", "All activities" | the highest value of "Revenue share" is set to 90 | both activities have `max_value` 90; after a reload it stands there | holdout |
| AC-32 | The view "Rules", M is shown | the lowest value of "Capacity" is set to 5 | only M has it; with "All activities" the row says that activities differ | holdout |
| AC-33 | The view "Rules" | "New rule", Formula, "All activities", "CapEx / investment amount is not larger than Revenue amount" is written as a formula with two examples and saved | the rule is in M and in P, each with the values of its own activity | holdout |
| AC-34 | The view "Rules" | a rule "Across activities" is made with "Backlog" of M and of P | it is stored once and "Applies to" says "Across activities" | holdout |
| AC-35 | The view "Rules" | "All activities" is shown; the rule of the milestone is changed, then deleted, then "Undo" is clicked | each time in both activities: the change is stored; the rule is gone; it is back as changed | holdout |
| AC-36 | Old | the view "Rules" is opened and "Add them" clicked | the number of added rules is said, and the sections show them | holdout |
| AC-37 | A schema with rules changed in the window | it is opened in the Schema Workbench | the same rules and limits stand there | holdout |
| AC-38 | A viewer | the view "Rules" is open | every rule can be read; no input, "New rule" or "Delete" is there | holdout |
| AC-39 | Read, a value with a warning | Review and the tab Values are open | the warning stands in grey under the value; it is not in "Needs you" | holdout |
| AC-40 | The view "Rules" with 12 activities at 390, 1024 and 1440 px, dark and light | it is used with the mouse and with the keyboard alone | nothing scrolls sideways, every control can be reached, amber is only what waits for a person | evaluator |
| AC-41 | The view "Rules" | it is read by someone who has not seen it | it is clear what the three levels mean, what only warns, and for which activities a rule counts | evaluator |
