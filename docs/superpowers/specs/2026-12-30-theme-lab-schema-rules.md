# Theme Lab: its schemas follow the template, with check rules in three levels

Status: Draft, waits for the owner's approval
Slug: `theme-lab-schema-rules`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency. No change under `arp/extraction`, `arp/llm`, `arp/checks`, `arp/golden_set` or in `arp/config.py`.
Size: `M`, two slices, one PR each: 1 values and rules (backend), 2 what Theme Lab adds to the shared schema screen. Each PR says `Spec: theme-lab-schema-rules` and has a line `Rows:` with its ids from "Slices".
Order: slice 1 after the template keys are in main (spec of the central schema template) and after slice 1 of `theme-lab-draft-schema`; its rows with "Read" and those about read values need slice 1 of `theme-lab-values`. Slice 2 after the shared schema screen of that spec, with slice 2 of `theme-lab-draft-schema`, whose view "Rules" it replaces.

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

## Slice 1: values, rules and warnings

**The values in the form of the template.** Every value the code makes for an activity gets, when a first draft is made from the theme graph:

| Key | Content |
|---|---|
| schema: `template` | `business_activity` |
| `whose`, `part` | `part`, "<activity>, or the segment that is mainly this activity" |
| `part_words` | the search words of the activity |
| `does_not_count` | what does not count for the activity, from the theme |
| `group` | the name of the activity, cut at 60 characters, so its values are read together |
| `value_kind` | `target` for `capacity_planned`; `change` for `revenue_change_pct`, `capacity_change_pct`, `volume_change_pct`, `margin_change`; `actual` for every other number, amount and percentage |
| `measured_against` | "total revenue" for `revenue_pct` and `rd_pct`, "total capital expenditure" for `capex_pct`, "total operating expenditure" for `opex_pct`, "the year before" for the four changes |

- New is the value `capacity_planned`, group `growth`, after `capacity`, in "Recommended": "Planned capacity", "The capacity that is planned or under construction, with its unit and the year it starts." `capacity` becomes "Installed capacity" and asks only for what is installed. So "Recommended" has 24 values for M and 22 for P, "Investing now" of the classification also fits with a `capacity_planned` above 0, and the column "Capacity change" shows it as "500 MW planned".
- `capex_amount` counts what was spent, not what is planned; `rd_pct` counts R&D for this activity only, no company-wide figure. Their instructions say so.
- "As today" keeps its 16 values, with these instructions.

**Standard rules.** One separate function makes them, called when the first draft from the theme graph is made and by the endpoint below. `build_taxonomy_schema` and `generated_field` return what they return today.

| Level | Values of an activity | Rule |
|---|---|---|
| 1 | `revenue_amount`, `rd_amount`, `backlog`, `order_intake`, `capacity`, `capacity_planned`, `volume`, `capex_amount` | never negative (`non_negative`) |
| 1 | shares; changes in per cent | 0 to 100, built in as today, can be narrowed but not removed; from -100, as today |
| 2 | `revenue_pct` and `revenue_amount`, each with `stage_commercial` | broken if it is above 0 and "On the market" was answered "no" |
| 2 | `milestone` with `stage_commercial` | broken if it is first commercial or series production and "On the market" was answered "no" |
| 2 | `revenue_pct` of all activities; `capex_pct` of all activities | those found (`sum_found`) add up to at most 101, one point for rounding; only with two activities or more; the rule stands at the value of every activity |
| 3 | every number, amount and share that is `actual` | a warning above 50 % change from last year, the standard of today (`prior_change_max` 0.5) |

- The rules of level 2 are formula rules with a fixed id from rule and activity, one example that is kept and one that is broken, so the schema can be approved. 
- A rule is made when all its values are on. When a value is switched off, a standard rule that names it and was not changed leaves with it, without the 409 for other rules; a changed one gives the 409 as any rule of a person. The rule for the shares is written anew for the activities that are left, and leaves below two. Rules that left do not come back by themselves.
- `POST …/schema-draft/standard-rules` (role analyst) fills every key of the template that is empty, brings `capacity`, `capex_amount` and `rd_pct` to the new instruction if a person did not change it, and adds every standard rule that is missing for the values that are on, also one that a person had deleted, writes an unchanged share rule for the activities there are now, and changes no rule or limit a person set. It answers with the draft and `added`, and stores nothing if none is missing. It is for schemas from before, after switching values on, and for a new version of the theme with a new activity. `GET …/schema-draft` has the number of missing rules as `standard_missing`, and `template_missing` for the values with an empty key. Values copied from another schema: `standard_missing` 0 and 409 "The values come from another schema. It has its own rules."

**Checking without reading.** This changes `theme-lab-values`:

- A value is missing only if what is asked has changed since it was read: type, unit, allowed values, instruction, search words, document type, or whose value, its part or its kind is asked for. A version of the field that differs only in limits, rules, group or other settings does not make it missing.
- "Fields that hang together" are no longer read again. After a reading, and when a schema with other rules or limits is released, `check_record` checks all stored rows of the company again with the released schema, without a model call. Checks that need the document keep their stored result. `status` and `reasons` follow. A decision on a value stays.
- So that last year's value is there, all periods of a reading are stored; the newest is shown.

**Warnings.** This changes `theme-lab-values`:

- The checks `prior.*` do not make a row `doubtful`. The row stays `clear` and gets `warnings`, a list of sentences that Theme Lab writes from the two values: "70 % more than the year before (100 to 170)." or "41 % less than the year before (170 to 100)." All other failed checks count as before.
- New is a comparison with the reading before: if last year's value does not stand in the same reading, and the field has a row from an older report with an earlier period, the row gets "70 % more than in the report before (100 to 170)." above the same limit. A rejected value is not compared, a corrected one as corrected.
- Both only with the same unit after conversion (`canonical_unit`), and only for values that are `actual`.
- `GET …/values` has `warnings` per row, and `values.csv` a column Warnings at the end. The group `values` of `GET …/clear` has `warnings` per item and lists those with one first.

## Slice 2: what Theme Lab adds to the shared screen

The view "Rules" of the window is the shared screen for rules, with its three levels "Each value", "Values against each other" and "Plausibility". Theme Lab adds:

- **"Show"** with "All activities" and each activity. A value or rule that is the same in several activities is one row; otherwise the row says "2 activities differ" and opens to one row each. The head counts such a row once: level 1 values with a limit of their own, level 2 rules, level 3 values with a limit.
- **"Applies to"** in the form of a new rule: "All activities", "Across activities" and each activity. With "All activities" the form offers the values once, without the activity in the name; the formula is checked with the names of the first activity that has all of them and written into each that does ("Added to 3 of 4 activities. One lacks a value."). "Across activities" offers the values of all activities. With "All activities" shown, change, "Delete" and "Undo" act on all, else on the one shown.
- **"11 standard rules are not in this schema."** with "Add them" if `standard_missing` or `template_missing` is above 0; then "11 rules added."
- The view "Fields" shows the keys of the template and the rules at each value.
- **Review** and the tabs **Run** and **Values** of `theme-lab-values`: a warning stands as a grey line under the value, not amber. The line of clear values says "214 values, 6 with a warning".
- A viewer reads and changes nothing. A change of an approved schema starts the draft of the next version, as everywhere in the window.

## Tests that change

- Rows of `theme-lab-draft-schema` and `theme-lab-values` that count the values of "Recommended" change from 23, 21, 44 and 26 to 24, 22, 46 and 27.
- Tests of slice 1 of `theme-lab-draft-schema` that compare whole fields of a fresh schema, or its number of rules, get the standard rules. The unit row of `theme-lab-values` about a rule that names `revenue_amount` changes to: it is not read again, and the rule is checked with the stored value. AC-55 and AC-56 of that spec stay as they are, except that the list has the standard rules too.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24
- Slice 2: AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36

Must not change: the ids and search words of the fields, and every name and instruction that is not named above; a schema from before without a click (AC-10); the checks of Argus.

## Acceptance

Fixture "Fresh" as in `theme-lab-draft-schema`: a theme with the activities M ("Electrolyser manufacturing") and P, a schema made after this change with "Recommended". "Old": the same theme with a schema released before this change. "Read" as in `theme-lab-values`.

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-1 | Fresh | `GET …/schema-draft` | the template is `business_activity`; every value has `whose`, `part` and `group`, every number `value_kind`, every percentage and change `measured_against`; `template_missing` is 0 | holdout |
| AC-2 | Fresh | `GET …/schema-draft` | M has 24 values, one of them `capacity_planned` with `value_kind` `target`; `capacity` is `actual` | holdout |
| AC-3 | Read; the model says `capacity_planned` 500 for A, and its `revenue_pct` is rejected | `GET …/classification` | A is `investing`, decided by `capacity` | holdout |
| AC-4 | Fresh | `GET …/schema-draft` | `revenue_amount`, `backlog`, `order_intake`, `capacity`, `capacity_planned`, `volume` and `capex_amount` of M and P have `non_negative`; `standard_missing` is 0 | holdout |
| AC-5 | Fresh | the schema is released without any other change | it works: every formula has a kept and a broken example, and all come out as said | holdout |
| AC-6 | Fresh, released; the model says 30 % and 80 % for `revenue_pct` of M and P of one company, both for 2025 with a quote that is in the report | the values are read | both rows are `doubtful` with "A rule is broken: …"; with 30 % and 60 % both are `clear` | holdout |
| AC-7 | Fresh, released; the model says `revenue_amount` 40 and `stage_commercial` "no" for M, both for 2025 with a quote that is in the report | the values are read | `revenue_amount` of M is `doubtful`; with no answer for `stage_commercial` it is `clear` | holdout |
| AC-8 | Fresh, released; the model says `volume` -5 | the values are read | the row is `doubtful` | holdout |
| AC-9 | Fresh, released; A matches only M | the values are read | A has rows for the values of M only; the share rule breaks nothing | holdout |
| AC-10 | Old | `GET …/schema-draft`, a value is switched on, and a new run | no field has a rule it did not have; `standard_missing` is above 0 | holdout |
| AC-11 | Old | `POST …/schema-draft/standard-rules`, then again | a draft of version 2 has the standard rules and all keys of the template, and can be approved; `added` is what `standard_missing` was; the second time `added` is 0 and nothing is stored | holdout |
| AC-12 | Fresh | `stage_commercial` is switched off for all, then on, then `POST …/schema-draft/standard-rules` | no 409; the three rules that name it leave, `standard_missing` is 3 after it is on again, then they are back | holdout |
| AC-13 | Fresh; a rule that names `stage_commercial` was changed by a person | `stage_commercial` is switched off | 409 that names this rule; nothing has changed | holdout |
| AC-14 | Fresh; the highest value of `revenue_pct` of M is set to 90 | `POST …/schema-draft/standard-rules`, and a new version of the theme with a third activity, then the same call there | `max_value` stays 90; the third activity gets its rules and stands in the share rule | holdout |
| AC-15 | Read; the highest value of `revenue_pct` of M is set to 50 and the schema released | `GET …/values`, then `POST …/values/run` | A `revenue_pct` (62) is `doubtful` without a model call; the run is refused with "Every value is read." | holdout |
| AC-16 | Read; a new value of M with a rule that names `revenue_amount` is released | the values are read | only the new value is read; its rule is checked with the stored `revenue_amount` | unit |
| AC-17 | Read; `volume` of A is 170 for 2025 and 100 for 2024 in the same report, same unit | `GET …/values` | one row, 170, `clear`, with the warning "70 % more than the year before (100 to 170)." | holdout |
| AC-18 | `volume` of A was 100 for 2024 in the report before; a new report says 170 for 2025 and no year before | the values are read again | the row is `clear` with "70 % more than in the report before (100 to 170)."; with 120 there is no warning | holdout |
| AC-19 | `capacity` of A was 1,200 MW for 2024; a new report says 1.2 GW for 2025 | the values are read again | no warning | unit |
| AC-20 | `volume` fell from 170 to 100; `revenue_change_pct` went from 5 to 25 | `GET …/values` | "41 % less than the year before (170 to 100)."; no warning at the change | unit |
| AC-21 | A row with a warning | `GET …/clear`, and the group is approved | it stands first with its warning; the approval counts for it too | holdout |
| AC-22 | A row with a warning and a broken rule of level 2 | `GET …/values` | it is `doubtful`, with the reason and the warning | unit |
| AC-23 | A schema copied from another one | `POST …/schema-draft/standard-rules` | 409 "The values come from another schema. It has its own rules." | unit |
| AC-24 | A user with the role viewer | `POST …/schema-draft/standard-rules` | 403 | unit |
| AC-25 | Fresh | the view "Rules" is opened | three sections "Each value", "Values against each other" and "Plausibility" with the numbers 10, 5 and 8 | holdout |
| AC-26 | The view "Rules", "All activities" | the highest value of "Revenue share" is set to 90 | both activities have `max_value` 90; after a reload it stands there | holdout |
| AC-27 | The view "Rules", M is shown | the lowest value of "Capacity" is set to 5 | only M has it; with "All activities" the row says that activities differ | holdout |
| AC-28 | The view "Rules" | "New rule", Formula, "All activities", "CapEx / investment amount is not larger than Revenue amount" is written as a formula with two examples and saved | the rule is in M and in P, each with the values of its own activity | holdout |
| AC-29 | The view "Rules" | a rule "Across activities" is made with "Backlog" of M and of P | it is stored once and "Applies to" says "Across activities" | holdout |
| AC-30 | The view "Rules" | "All activities" is shown; the rule of the milestone is changed, then deleted, then "Undo" is clicked | each time in both activities: the change is stored; the rule is gone; it is back as changed | holdout |
| AC-31 | Old | the view "Rules" is opened and "Add them" clicked | the number of added rules is said, and the sections show them | holdout |
| AC-32 | A schema with rules changed in the window | it is opened in the Schema Workbench | the same rules and limits stand there | holdout |
| AC-33 | A viewer | the view "Rules" is open | every rule can be read; no input, "New rule" or "Delete" is there | holdout |
| AC-34 | Read, a value with a warning | Review and the tab Values are open | the warning stands in grey under the value; it is not in "Needs you" | holdout |
| AC-35 | The view "Rules" with 12 activities at 390, 1024 and 1440 px, dark and light | it is used with the mouse and with the keyboard alone | nothing scrolls sideways, every control can be reached, amber is only what waits for a person | evaluator |
| AC-36 | The view "Rules" | it is read by someone who has not seen it | it is clear what the three levels mean, what only warns, and for which activities a rule counts | evaluator |
