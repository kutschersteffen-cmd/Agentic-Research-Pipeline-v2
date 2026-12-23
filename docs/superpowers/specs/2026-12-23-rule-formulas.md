# Rule formulas

Status: approved on 2026-12-23. Steffen chose the direction himself (decision card, `Ja, so bauen`); the coordinator answered the card for this text with the recommendation, as Steffen allowed on 2026-12-22.

Builds on `2026-12-22-schema-workbench-a.md` ("the workbench spec", all four slices on `main`) and on
`2026-12-23-schema-workbench-more-settings.md` (PR 1004, on `main`).

The Schema Workbench gets a fifth kind of rule: a formula that an analyst writes as one line, for example
`about([Total emissions], [Scope 1] + [Scope 2] + [Scope 3], 2 %)`. ARP shows it back as a sentence, tries it on examples,
and checks every value of a run with it. The formula is stored as data and never run as code. The four forms stay for the simple rules.

Prototype: https://claude.ai/artifact/E2JoBCrf7LZC6cGoXRqqsN. Its schema, companies and numbers are made up. Where this spec and the
prototype differ, this spec wins; the differences are listed before the acceptance table.
Why a formula and not another tool: https://claude.ai/artifact/713pAkic45yVzcRJYR7mGT (German).

## Goals

1. An analyst can write a rule that the four forms cannot express, without a code change.
2. All formulas go through one parser and one evaluator, which later serve other areas too.
3. A rule says why it could not be checked. A missing value is never silently "kept" or "broken".
4. No formula rule is released without one example it keeps and one it breaks.
5. A rule can ask the report a yes-or-no question. The answer needs a quote; the comparison stays code.

## Non-goals

- Moving voting rules, transition criteria, exclusions, alerts or ratings to the formula. Each moves with its own spec when that area is
  rebuilt; limits per mandate come with them.
- Changing existing rule kinds, the four forms, or `Suggest rules`.
- Deleting the six checks that the app never runs (`run_climate_math_checks` in `arp/checks/climate_math.py`). A cleanup PR removes them after slice 2; `ghg_values_by_year` in the same file stays, the pipeline uses it.
- Python or any other code written by users, loops, own functions, dates in formulas.
- Rules that read computed or derived fields, as for the other kinds today.

## Words

- **Holding field**: the field whose `rules` list holds the rule. The rule is checked once per found row of it.
- **Kept, Broken, Not checked, Does not apply**: the four results of a rule for one row.
- **Found row**: a row with state `found` or `zero` that is grounded, as `_found` in `arp/checks/rules.py`.
- **Number field**: type `number`, `currency_amount` or `percentage`. A percentage holds 0 to 100, so 5 % is `5`.

## The formula

Field names stand in square brackets and match without regard to case. `[<field id>]` works too; a name wins over an id. When two fields share a name, or a name holds `[` or `]`,
the id is the only way to write the field, and ARP writes it that way.

| Part | Meaning |
|---|---|
| `+ - * / ^ ( )` | arithmetic; `^` binds tightest, `2 ^ 3 ^ 2` is `2 ^ 9`. Both sides of `^` must have no unit |
| `<= < >= > = !=` | comparison; a chain `20 <= [X] <= 300` of at most two comparisons means both. Yes/no and texts allow only `=` and `!=`; texts are compared without regard to case |
| `and`, `or`, `not` | `not` binds tighter than `and`, `and` tighter than `or` |
| `yes`, `no`, `"text"`, `12.5` | values; the decimal sign is a point, there is no thousands sign |
| `about(a, b, 2 %)`, `about(a, b, 0.5)` | the gap between a and b is at most 2 % of the size of b, or at most 0.5. The limit itself is kept |
| `year_before([F])` | the found row of F whose period ends in the year before |
| `sum_found(a, b, …)` | the sum of those parts that have a value; no part has one: missing |
| `total([F])` | the sum of all found rows of F with the row's `period_end`, whatever their `basis`, for fields with several rows such as segments; no such row: missing |
| `falls([F], n)`, `rises([F], n)` | F has a found row in each of the n years up to the row's year (n from 2 to 10), and the last is lower (higher) than the first |
| `found([F])` | F has a found row for the period; never missing itself |
| `abs(a)` | a without its sign |
| `answer("question")` | slice 3: the report's answer, yes or no |

`≤ ≥ ≠ × ÷ −` are read as `<= >= != * / -`. `and`, `or`, `not`, the whole formula and `Only if` take a comparison, one of the functions `about`, `falls`, `rises`, `found`, `answer`, or a yes/no field. A yes/no field alone, such as
`[Claims progress]`, is stored and written back as `[Claims progress] = yes`.

A formula has at most 2,000 characters. Parentheses, functions, `not`, the minus sign and `^` nest at most 50 deep; a
long sum or a long `and` counts once.

Two numbers whose gap is at most a billionth of the larger one count as equal in every comparison and in `about`, so rounding inside the computer never breaks a rule.

An error carries a message and the characters it means. ARP reports one: first the spelling and structure of the whole text, then unknown names from left to right, then kinds and units,
inner parts first. Messages:

| Case | Message |
|---|---|
| empty | `Write a formula, or pick a ready-made rule.` |
| unknown field | `No field “<X>” in this schema.` |
| shared name | `Two fields are called “<X>”. Choose one.` |
| any word that is not a function, `yes`, `no`, `and`, `or`, `not` | `“<x>” is not a function. Field names stand in [ ].` |
| ends too early | `The formula is not finished.` |
| missing `)` | `A closing ) is missing.` |
| result is a number | `This gives a number. Compare it with something, for example <= 100.` |
| number against yes/no or text | `Both sides must be of the same kind.` |
| `<` and the like between yes/no or texts | `Yes, no and texts can only be compared with = or !=.` |
| a text beside `and`, `or`, `not` or alone | `“<x>” does not fit here.` |
| wrong number or kind of values in a function | `Write about(a, b, 2 %) or about(a, b, 0.5).`, `Write year_before([Field]).`, `Write sum_found(a, b).`, `Write total([Field]).`, `Write falls([Field], 5), with 2 to 10 years.`, `Write rises([Field], 5), with 2 to 10 years.`, `Write found([Field]).`, `Write abs(a).`, `Write answer("question").` |
| a unit at `^` | `<A> is in <u>. Only numbers without a unit can stand at ^.` |
| units that cannot match | `<A> is in <u1>, <B> is in <u2>. ARP cannot compare them.` |
| `%` outside `about` | `Write % only as the last part of about(…). Percent fields hold 0 to 100.` |
| text that is no choice of a Choice field | `“<x>” is not a choice of <F>.` |
| date field | `<F> is a date. A formula cannot use dates.` |
| computed or derived field | `<F> is made from other fields. A rule cannot use it.` |
| too long or too deep | `The formula is too long. Split it into two rules.` |
| anything else | `“<x>” does not fit here.` |

## What is stored

`FieldDefinition.rules` accepts a new kind. Its key in `during_extraction` is `rule:<rule id>`, as for the other kinds there.

```json
{"kind": "formula", "rule_id": "r7",
 "test": {"left": {"field": "green"}, "op": "<=", "right": {"calc": "*", "args": [{"value": 3}, {"field": "tax_capex"}]}},
 "only_if": null, "sectors": [], "if_missing": "not_checked", "if_broken": "review",
 "examples": [{"values": {"green": 2400000000, "tax_capex": 1900000000}, "expect": "kept"}]}
```

- Nodes: `{field}`, `{value}`, `{calc, args}` (`+ - * / ^ neg`), `{left, op, right}`, `{all: […]}`, `{any: […]}`, `{not}`, `{call, …}` with `args`,
  `field`, `years`, `question`, and `pct` or `abs` for `about`. Unknown keys are refused. Fields are stored by id, so renaming a field
  keeps the rule.
- A chain is an `all` of its own with two comparisons that share the middle part, also inside a longer `and`. Every such `all` reads and is written back as a chain.
- The typed text is not stored. ARP writes it again from the tree, on one line, so spacing, needless parentheses and the forms named above may change.
- `only_if` is a tree like `test`. `sectors` are ISIC Rev. 4 prefixes as in `ApplicabilityRules.sector_codes`. `if_missing` is `not_checked` or `review`, `if_broken`
  is `review` or `note`. The rule base's `when` is refused for this kind; `only_if` does its job.
- Example keys: `<field id>`, `<field id>@-<n>` for n years earlier, `<field id>@all` for `total` (a list of numbers), `?<question>` (yes or no). Values are in the field's unit; a missing key is a missing value. `expect` is `kept`, `broken` or `not_checked`.
- Values that are at their default (`only_if` null, `sectors` and `examples` empty, `not_checked`, `review`) are left out of the dump.
- Three places give a schema new field ids and must remap the trees and the example keys: `remap_rule` (`extraction/schema_builder.py`), `_rename_rule` (`domains/argus/projects/schema_copy.py`) and
  `renameRule` (`definitions/schemaEdit.ts`, or where the workbench keeps it).
- The model behind `Suggest rules` is never offered a formula: `RuleSuggestions` allows only today's five kinds, in `rules` and in the `rules` of `helper_fields`.
- A run with its own rules (`RunFieldRules` in `extraction/run_rules.py`) and the rules of an Argus project accept the kind too. `RulesList.tsx`, which those screens use, shows a formula rule with its sentence and `Drop`; in place of `Edit`
  it says `This rule can be read and dropped here, not changed.`
- `rule_inputs` returns the other fields a formula reads, so the
  delete guard of the workbench works for formulas too. The holding field may appear in its own rule.

## How a rule is checked

Code: parser, sentence and evaluator in `backend/arp/core/rule_formula.py`, which knows trees and a small "give me this value" interface, not schemas.
`arp/checks/rules.py` provides the values. There is no `eval` and no new dependency.

1. **Applies?** A company of which neither the ISIC code nor an activity code starts with one of `sectors`: `Does not apply`, `Other sector.` Without any code the rule applies (as `planning/applicability.py`). Then `only_if`: false means `Does not apply`,
   `The condition is not met.`; undecided means `Not checked`.
2. **Values.** For the holding field: the row itself. For another field: its found row with the same `period_end`; without one, its found row that has no
   `period_end`. That stand-in is not allowed for a field of which the same formula also reads an earlier year (`year_before`, `falls`, `rises`), since the undated row can be of any year: its value of the row's year is then missing, `Not found: <F>.`
   The formula and `Only if` count separately here. A value of another year is never used. With several rows left: the one with the row's `basis`, else `Not checked`, `Several values for <F>.`
   Numbers are `canonical_value`. A row with state `zero` and no `canonical_value` is 0 and fits any unit, as `_num` in `arp/checks/rules.py` reads it today; any other row without it counts as missing.
3. **Units.** Adding, comparing and `about` need equal units. Multiplying and dividing combine them, so `EUR / tCO2e` equals `EUR/tCO2e`. A typed number and a value with an empty unit fit any unit, and as a factor they change nothing. A percentage, and a quotient whose units cancel, have no unit: they
   fit each other, typed numbers and empty units, not EUR. A message then says `is in %` or `has no unit`; in `Units differ:` they read `%` and `no unit`, for example `Units differ: no unit and EUR.` The check endpoint and saving use
   the units of the field definitions, a run uses each row's `canonical_unit`. A value with a unit at `^` in a run: `Not checked`, units, `<A> is in <u>. Only numbers without a unit can stand at ^.` Otherwise `Not checked`, `Units differ: <u1> and <u2>.`
4. **Missing values.** `or` is true when one side is true, `and` is false when one side is false, even when the other side cannot be decided, for whatever reason. In every other case a missing value
   makes the rule `Not checked`, `Not found: <names>.`, with the names in the order the formula names them; earlier years read `<name> a year earlier` and `<name> 2 years earlier`, a missing `total` reads `<name>, all rows`. For a row without
   `period_end` all earlier years are missing.
5. **No result.** Division by zero: `Division by zero.` An infinite or undefined number: `The calculation has no result.` Both are `Not checked`.
6. **Several reasons at once:** the first of missing, several values, units, no result.

| Result | Stored check `rule.<id>` | Goes to Review |
|---|---|---|
| Kept | `pass` | no |
| Broken, `if_broken` review | `fail`, `warn` | yes, as rules do today |
| Broken, `if_broken` note | `fail`, `info` | no, the note stands at the value |
| Not checked, `if_missing` not_checked | `not_applicable` with `reason` | no |
| Not checked, `if_missing` review | `fail`, `warn`, with `reason` | yes |
| Does not apply | `not_applicable` without `reason` | no |

`CheckResult.reason` is new and optional: `missing`, `several_values`, `units_differ` or `no_result`; empty is left out of the dump. The stored detail of a broken rule is
`<sentence>. Failed. Found <name> = <value> <unit> (p. <n>), …` with every value that was read, in the order of the formula, as `canonical_value` and its unit (`Segment revenue, all rows = …` for `total`, without a page). Values of `only_if` come first, the years of `falls` and `rises` run from oldest to newest, also in `Not found:`. Each value stands once.
Yes/no reads `yes` or `no`, a text as stored. Missing values are left out; without any value the part from `Found` on is left out. The answer of a question reads `“<question>” = no (p. <n>)`. Of an unchecked rule
it is `Not checked. ` and the text above. Of a kept rule or one that does not apply it is empty. The check endpoint and the test give the text without `Not checked. `, and for a broken rule only the part from `Found` on. A broken rule never changes or removes the value.
A broken rule with `note` shows as one line `Note: <sentence>.`, in quiet text, not in the colour of a failed check, in two places: on the Argus results page (`#/argus/run/<run id>`) in the panel that a click on the value opens, between the facts and the source
(`ValueDetails` in `pages/ArgusRunPage.tsx`), and in the Data Library in the details of the value (`FieldDetail` in `components/ExtractionResults.tsx`). In both, the rule is then left out of the failed checks, so it does not stand there twice. The sentence is the stored detail up to ` Failed.`.

**During extraction** works as for the other kinds in `rules`: the rule belongs to its holding field. Only `Broken` causes the second reading. `Not checked` never does, also not with `if_missing` `review`, although its stored check says `fail`.

**In a test** (`extraction/trial_answers.py`), an outcome keeps the key `no_answer` for both unchecked cases, also when the stored check says `fail` because of `if_missing` `review`. It gains `reason`: the values above or `does_not_apply`, and `detail`, the text; both are null for other rules.
`values` holds what the rule read: the row of the holding field, then the others in the order of the formula, earlier years as `Scope 1 a year earlier`, `total` as one entry `Segment revenue, all rows`. The companies of a test get the ISIC code and the activity codes of the registry, as an Argus run
gives them (`company_refs` in `extraction/schema_trials.py` leaves them out today). So sectors count in a test, and a test also skips a field that does not apply to the company, as the run does. The table
shows `Not checked` or `Does not apply` instead of `No answer`, for formula rules only. Without a found row of the holding field, `reason` is `does_not_apply` with `Other sector.` for a company outside `sectors`, else `missing` with `detail` `Not found: <holding field>.`; with several unchecked periods the latest one speaks. The right side shows `detail` under `Why` for these two in place of today's text.
With `if_broken` `note`, `What happens in a real run` reads `The value is kept with a note. It does not go to Review.`, and so does `If it is broken` in the rule's own view.

## The sentence

ARP writes the sentence in the backend and in the browser from the same tree. Both are tested on one fixture file: from
the ready-made rules below the 13 without `answer`, each with text, tree, sentence and examples, plus one case per line of this table except `answer`. Slice 3 adds the other two rules and the case for `answer`.

| Node | Sentence |
|---|---|
| `<=`, `<`, `>=`, `>`, `=`, `!=` | `<A> is not larger than <B>`, `is smaller than`, `is not smaller than`, `is larger than`, `is`, `is not` |
| `x <= A <= y` | `<A> is between <x> and <y>`, without parentheses anywhere; every other chain reads as its two comparisons joined by ` and `, with the parentheses of an `and` |
| `about` | `<A> equals <B>, give or take 2 %` or `give or take 0.5` |
| `+ - * / ^`, minus sign | `<A> + <B>`, `−`, `×`, `÷`, `^`, `−<A>`, with parentheses where the order needs them |
| `and`, `or`, `not` | joined by ` and `, joined by `, or `, `it is not so that <…>`; an `and` or `or` inside another one or inside `not` stands in parentheses |
| `year_before`, `sum_found`, `total` | `<F> a year earlier`, `the sum of the reported parts (<A>, <B>)`, `the total of all <F> rows` |
| `falls`, `rises`, `found` | `<F> falls over 5 years`, `<F> rises over 5 years`, `<F> is reported` |
| `abs` | `the gap between <A> and <B>` for `abs(A - B)`, else `the size of <A>` |
| `answer` | `the report says yes to “<question>”` |
| values | `yes`, `no`, the text, numbers without a thousands sign and with at most 15 digits |

`only_if` leads: `If <…>: <…>`. Sectors end it: ` (only sectors 351, 352)`. The first letter is a capital.

## Endpoints

- `POST /api/extraction/rules/formula/check`, role `analyst`. Body `{schema, field_id | null, formula, only_if, sectors, examples}`, or `rule` (a stored rule, with its own condition, sectors and examples) in place of the last four.
  Always `200` for a readable body: `{test, only_if, formula, only_if_text, sentence, reads: [{key, field_id, years_back, list, question}], error: {part: "formula"|"only_if", message, start, end, unknown} | null,
  results: [{outcome: "kept"|"broken"|"not_checked"|"does_not_apply", reason, detail}]}`. With an error the trees and the sentence are null and `reads` and `results` empty. It stores nothing and calls no model. In its examples `expect` is optional and a value the formula does not read is ignored.
- `POST /api/extraction/rules/formula/draft` (slice 2), role `analyst`. Body `{schema, text}`, text at most 1,000 characters. The model answers as `FormulaDraft {formula, only_if, sectors}`. One call gets the names, types and units of the fields and the table "The formula"; when
  the parser refuses its answer, one more call gets the error. `200` `{formula, only_if, sectors}`; else `422` `ARP could not write a formula for this. Write it yourself or describe it differently.`
  Empty text: `422` `Write a sentence first.` Longer text: `422` `The sentence is limited to 1000 characters.`
- Saving a schema refuses every tree that the parser would refuse, `422` with the same message, an example without `expect`, and example keys the rule does not read: `422` `Example <n> has a value the rule does not read: <key>.`
- **Release.** `SchemaRegistry.release` (`db/fields.py`) refuses, for every caller, a version with a formula rule that lacks one example with `expect` `kept` and one with `broken`, or whose example gives another result:
  `422`, `Rule “<sentence>” needs one example that is kept and one that is broken.` or `Rule “<sentence>”: example <n> gives <result>, not <expected>.`

## The editor (slice 2)

`New rule` gets the fifth tab `Formula`. The browser does not parse: it sends the text 300 ms after the last key and ignores answers that a newer text has overtaken. From top to bottom:

- `Say it in your own words` with `Write the formula`; `Or start from a ready-made rule` with the 15 rules of the table below, among them the six climate checks that the app has never run (the two rules that ask the report come with slice 3). A ready-made rule replaces the formula, the condition, the sectors, `If a value is missing` and the
  examples, and sets `Checked at field` to the field the table names there. Its fields are found by name. A name the schema lacks stays in the text and gives `No field …`; choosing a field for it also moves its example values, unless the chosen field already has some; those stay. While the formula holds text the user typed, ARP asks first: `Replace your formula?`, `Replace`, `Keep it`.
- `Formula. Type [ to choose a field.` Typing `[` opens a list of the fields whose name contains the typed text, names that start with it first, then schema order, each with its unit, the first one chosen; it is moved with the arrow keys, chosen with Enter or Tab, closed with Escape. The mistake is underlined and its message stands below. For an unknown or shared
  name the message has a choice `Replace with …`. `What a formula can do` lists the functions; a click inserts one.
- `The rule reads` shows the sentence.
- `Try it`: one row per value the rule reads, one column per example, then `You expect` and `ARP says` with the reason. `Add example`, `Remove the last one`. Several rows for `total` are typed as `10 + 20`. Saving leaves out example values that the formula no longer reads.
- `Checked at field` offers the fields the formula reads, first the one it names first. A formula that reads no field offers all fields that can hold a rule, with `Choose a field` until one is chosen; `Add rule` waits for it. Then `Only for sectors`; `Only if`; `If a value is missing`: `Say “Not checked” and what is missing` (default) or `The same, and send it to Review`; `If the rule is broken`: `Send the value to Review` (default)
  or `Only show a note at the value`; `When does the rule apply?` as for the other tabs, `After extraction` by default. A rule that needs `answer(…)` can only apply after extraction.
- `Add rule`, or `Save` for an existing rule, is disabled while there is an error. `Edit rule` on a formula rule opens this tab's inputs, without the row of tabs. A rule without fitting examples can be saved: `You can save now. The release waits for one example that is kept and one that is broken.`
- The release page lists each rule that blocks the release, with `Add examples`, which opens the rule and returns to the release page after `Save`. `Release` is disabled.

## Questions to the report (slice 3)

`answer("Is the coal exit a firm commitment?")`. Until slice 3 the parser says `Questions to the report are not available yet.`

- ARP first checks the rule without the answers and asks only when the result depends on one. One question per company, period and wording in a run, however many rules use it.
- Passages come from `find_evidence` over those documents of the company in the run whose `period_plan` names the row's `period_end`, as the current or a comparative period; for a row without `period_end`, or when no document names it, over all documents of the company in the run. The model answers as `RuleAnswer {answer: "yes"|"no"|"unclear", quote}`. The quote must have at least two words and stand in the passage word for word. Only line breaks and spaces, hyphenation at a line end, dashes, quotation marks and upper or lower case may differ. The approximate match of `is_grounded` is not enough: it can accept a quote that leaves out a `not` near its start or end.
  `unclear`, no passage, a quote that is not there and a failed call all count as missing: `Not checked`, `Not found: an answer to “<question>”.`
- The check result stores `answers: [{question, answer, quote, page, document}]`. `Rules in this test` and the Review item show question, answer, quote and page.
- `arp golden-set rule-questions --cases <file> --min-correct 0.9` checks the real model. `golden-set.yml` runs it when `arp/core/rule_formula.py`, the question code or the cases change.
- At most 3 questions in one rule: `A rule can ask at most 3 questions.` A question has at most 300 characters.

## The 15 ready-made rules

Everything not named is the default. Names are the titles in the choice; the six climate checks are 1, 5, 12, 13, 14 and 15, with the first limit of each and, for 5, the pair revenue and taxonomy turnover. Rules 2 and 10 come with slice 3. A field without a type below is a number.

| # | Name | Checked at | Formula | The rule reads |
|---|---|---|---|---|
| 1 | `Emissions add up` | Total emissions | `about([Total emissions], [Scope 1] + [Scope 2] + [Scope 3], 2 %)`  | Total emissions equals Scope 1 + Scope 2 + Scope 3, give or take 2 % |
| 2 | `Jump against last year, unless explained` | Scope 1 | `abs([Scope 1] - year_before([Scope 1])) <= 0.5 * year_before([Scope 1]) or answer("Does the report explain the change by a restatement or an acquisition?")`  | The gap between Scope 1 and Scope 1 a year earlier is not larger than 0.5 × Scope 1 a year earlier, or the report says yes to “Does the report explain the change by a restatement or an acquisition?” |
| 3 | `Parts do not exceed the total, even if one is missing` | Total capacity | `sum_found([Coal capacity], [Gas capacity], [Wind capacity]) <= [Total capacity] * 1.02`  | The sum of the reported parts (Coal capacity, Gas capacity, Wind capacity) is not larger than Total capacity × 1.02 |
| 4 | `Land follows from last year` | Disturbed land | `about([Disturbed land], year_before([Disturbed land]) + [Newly disturbed land] - [Restored land], 5 %)`  | Disturbed land equals Disturbed land a year earlier + Newly disturbed land − Restored land, give or take 5 % |
| 5 | `Wrong by a factor of 1,000` | Revenue | `not 500 <= [Revenue] / [Taxonomy turnover] <= 2000 and not 500 <= [Taxonomy turnover] / [Revenue] <= 2000`  | It is not so that Revenue ÷ Taxonomy turnover is between 500 and 2000 and it is not so that Taxonomy turnover ÷ Revenue is between 500 and 2000 |
| 6 | `Emissions per MWh fit, utilities only` | Emissions per MWh | `about([Emissions per MWh], [Scope 1] / [Power generation], 5 %)` Sectors 351. | Emissions per MWh equals Scope 1 ÷ Power generation, give or take 5 % (only sectors 351) |
| 7 | `Stated yearly cut fits the target` | Stated yearly cut | `about([Stated yearly cut], (1 - (1 - [Target reduction] / 100) ^ (1 / ([Target year] - [Base year]))) * 100, 0.5)`  | Stated yearly cut equals (1 − (1 − Target reduction ÷ 100) ^ (1 ÷ (Target year − Base year))) × 100, give or take 0.5 |
| 8 | `Claimed progress is visible in the numbers` | Emissions per MWh | `falls([Emissions per MWh], 5)` Only if `[Claims progress] = yes`. Missing: Review. | If Claims progress is yes: Emissions per MWh falls over 5 years |
| 9 | `Segments add up to the group` | Revenue | `about(total([Segment revenue]), [Revenue], 1 %)`  | The total of all Segment revenue rows equals Revenue, give or take 1 % |
| 10 | `Coal exit is promised, not only an aim` | Coal exit year | `[Coal exit year] <= 2030 and answer("Is the coal exit a firm commitment, not an ambition?")` Only if `[Claims a coal exit] = yes`. | If Claims a coal exit is yes: Coal exit year is not larger than 2030 and the report says yes to “Is the coal exit a firm commitment, not an ambition?” |
| 11 | `Coal share below 5 %, or an approved plan` | Coal revenue | `[Coal revenue] / [Revenue] * 100 < 5 or [Plan approved] = yes`  | Coal revenue ÷ Revenue × 100 is smaller than 5, or Plan approved is yes |
| 12 | `Green capex at most three times the taxonomy figure` | Green capex | `[Green capex] <= 3 * [Taxonomy-aligned capex]`  | Green capex is not larger than 3 × Taxonomy-aligned capex |
| 13 | `Taxonomy turnover fits revenue` | Taxonomy turnover | `about([Taxonomy turnover], [Revenue], 2 %)`  | Taxonomy turnover equals Revenue, give or take 2 % |
| 14 | `Carbon price in a plausible band` | Internal carbon price | `20 <= [Internal carbon price] <= 300`  | Internal carbon price is between 20 and 300 |
| 15 | `Scope 3 restated together with Scope 1 and 2` | Scope 3 restated | `[Scope 3 restated] = yes` Only if `[Scope 1 and 2 restated] = yes`. | If Scope 1 and 2 restated is yes: Scope 3 restated is yes |

Examples, in the order they stand in the editor:

1. **kept**: Total emissions 111200000, Scope 1 16500000, Scope 2 1800000, Scope 3 92900000; **broken**: Total emissions 90000000, Scope 1 16500000, Scope 2 1800000, Scope 3 92900000
2. **broken**: Scope 1 25000000, Scope 1 a year earlier 10000000, answer no; **kept**: Scope 1 25000000, Scope 1 a year earlier 10000000, answer yes; **kept**: Scope 1 11000000, Scope 1 a year earlier 10000000
3. **kept**: Coal capacity 3000, Total capacity 10000; **broken**: Coal capacity 3000, Gas capacity 8000, Total capacity 10000
4. **kept**: Disturbed land 11200, Disturbed land a year earlier 10000, Newly disturbed land 1500, Restored land 400; **broken**: Disturbed land 16000, Disturbed land a year earlier 10000, Newly disturbed land 1500, Restored land 400
5. **kept**: Revenue 59700000000, Taxonomy turnover 59600000000; **broken**: Revenue 59700000000, Taxonomy turnover 59700000000000
6. **kept**: Emissions per MWh 0.4, Scope 1 40000000, Power generation 100000000; **broken**: Emissions per MWh 0.4, Scope 1 60000000, Power generation 100000000
7. **kept**: Stated yearly cut 6.1, Target reduction 50, Target year 2030, Base year 2019; **broken**: Stated yearly cut 9, Target reduction 50, Target year 2030, Base year 2019
8. **kept**: Claims progress yes, Emissions per MWh 4 years earlier 0.52, Emissions per MWh 3 years earlier 0.5, Emissions per MWh 2 years earlier 0.47, Emissions per MWh a year earlier 0.44, Emissions per MWh 0.4; **broken**: Claims progress yes, Emissions per MWh 4 years earlier 0.4, Emissions per MWh 3 years earlier 0.41, Emissions per MWh 2 years earlier 0.4, Emissions per MWh a year earlier 0.42, Emissions per MWh 0.43
9. **kept**: Segment revenue 60000000000 + 40500000000, Revenue 100000000000; **broken**: Segment revenue 60000000000, Revenue 100000000000
10. **kept**: Claims a coal exit yes, Coal exit year 2030, answer yes; **broken**: Claims a coal exit yes, Coal exit year 2030, answer no; **broken**: Claims a coal exit yes, Coal exit year 2038
11. **kept**: Coal revenue 2000000000, Revenue 100000000000; **broken**: Coal revenue 8000000000, Revenue 100000000000, Plan approved no; **kept**: Coal revenue 8000000000, Revenue 100000000000, Plan approved yes
12. **kept**: Green capex 2400000000, Taxonomy-aligned capex 1900000000; **broken**: Green capex 4200000000, Taxonomy-aligned capex 1100000000
13. **kept**: Taxonomy turnover 59600000000, Revenue 59700000000; **broken**: Taxonomy turnover 52000000000, Revenue 59700000000
14. **kept**: Internal carbon price 85; **broken**: Internal carbon price 4
15. **kept**: Scope 1 and 2 restated yes, Scope 3 restated yes; **broken**: Scope 1 and 2 restated yes, Scope 3 restated no

Fields of the fixture schema: numbers in tCO2e: Total emissions, Scope 1, Scope 2, Scope 3; numbers in tCO2e/MWh: Emissions per MWh; numbers in MWh: Power generation; amounts in EUR: Total capex, Green capex, Taxonomy-aligned capex, Revenue, Taxonomy turnover, Segment revenue, Coal revenue; numbers in MW: Coal capacity, Gas capacity, Wind capacity, Total capacity; numbers in ha: Disturbed land, Newly disturbed land, Restored land; percentages: Target reduction, Stated yearly cut; numbers without a unit: Target year, Base year, Coal exit year; yes or no: Claims a coal exit, Claims progress, Plan approved, Scope 1 and 2 restated, Scope 3 restated; numbers in EUR/tCO2e: Internal carbon price.

## Slices

| Slice | Content | Needs |
|---|---|---|
| 1 | Kind `formula`, parser, evaluator, sentence, check endpoint, release refusal, `reason` in checks and tests; formula rules can be read and deleted on every rules screen | workbench slice 4 |
| 2 | Tab `Formula`, ready-made rules, `Write the formula`, release page | slice 1 |
| 3 | Questions to the report | slice 2 |
| 4 | An undated row no longer stands in for the last year of a series ("Values", step 2); a small follow-up | slice 3 |

No database change. Each slice is one PR, `risk:normal`.

## Differences from the prototype and the overview

1. The prototype parses in the browser and knows only the offered sentences in `Say it in your own words`. The app parses on the server and asks a model.
2. The prototype shows the questions of slice 3 from the start, writes earlier years as `Scope 1 2023`, reports an unknown name before a mistake further right, and reads `total` as `Segment revenue, all rows added up,`.
3. The overview named a third consequence, "stop the run". It is left out: today a blocking check also only sends the value to Review.
4. The overview named a function for a value from another source. It is left out: `cross_source.py` already compares every value with the other sources.

## Acceptance

Unless a row says otherwise: the app as `backend/scripts/e2e_stack.sh up` starts it, with model stand-ins, role `analyst`, 1440 × 960, schema ids with a random suffix. `F` is a draft schema with the amounts `A` `Total capex`, `B` `Green capex`,
`T` `Taxonomy-aligned capex` (EUR), the numbers `S1` `Scope 1`, `S2` `Scope 2`, `S3` `Scope 3`, `G` `Total emissions` (tCO2e), `N` `Power generation` (MWh), and the yes-or-no field `C` `Claims progress`. "Check" is `POST /api/extraction/rules/formula/check` with `F`, the formula and examples given.
`unit` rows that need rows of a run build an `ExtractedField` list and call the rule checks, as `backend/tests/test_rules_evaluation.py` does.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | `F` | check `[Green capex] <= 3 * [Taxonomy-aligned capex]` with B 2.4e9, T 1.9e9 | `error` null, `sentence` `Green capex is not larger than 3 × Taxonomy-aligned capex`, result `kept` | holdout |
| AC-2 | 1 | `F` | as AC-1 with B 6e9, T 1.9e9 | result `broken` | holdout |
| AC-3 | 1 | `F` | check `about([Total emissions], [Scope 1] + [Scope 2] + [Scope 3], 2 %)` with S1 60, S2 20, S3 20 and G 102, then 98, then 102.1 | `kept`, `kept`, `broken`; the third `detail` is `Found Total emissions = 102.1 tCO2e, Scope 1 = 60 tCO2e, Scope 2 = 20 tCO2e, Scope 3 = 20 tCO2e.` | holdout |
| AC-3b | 1 | `F` | check `about([Scope 1], 1, 2 %)` with 1.02; `[Scope 1] + 0.2 = 0.3` with 0.1; `[Scope 1] + 0.2 > 0.3` with 0.1 | `kept`, `kept`, `broken` | holdout |
| AC-4 | 1 | `F` | AC-3's formula with S1 60, S2 20, G 100 and no S3 | `not_checked`, `reason` `missing`, `detail` `Not found: Scope 3.` | holdout |
| AC-5 | 1 | `F` | check `[Claims progress] = yes or [Scope 1] > 5` with C yes and no S1 | `kept` | holdout |
| AC-5b | 1 | `F` | check `not [Claims progress]` with C no | `kept`, `formula` `not [Claims progress] = yes`, `sentence` `It is not so that Claims progress is yes` | holdout |
| AC-6 | 1 | `F` | check `[Claims progress] = yes and [Scope 1] > 5` with C no and no S1 | `broken`, `detail` `Found Claims progress = no.` | holdout |
| AC-7 | 1 | `F` | AC-5's formula with C no and no S1 | `not_checked`, `Not found: Scope 1.` | holdout |
| AC-7b | 1 | `F` | check `[Claims progress] = yes or [Scope 1] / 0 > 1` with C yes and S1 5, then C no and S1 5 | `kept`; `not_checked`, `Division by zero.` | holdout |
| AC-8 | 1 | `F` | check `abs([Scope 1] - year_before([Scope 1])) <= 0.5 * year_before([Scope 1])` with S1 15 and `S1@-1` 10, then S1 16 | `kept`, `broken`; `reads` has the keys `<S1>` and `<S1>@-1` | holdout |
| AC-9 | 1 | `F` | check `sum_found([Scope 1], [Scope 2]) <= [Total emissions]` with S1 5, G 10 and no S2, then with neither S1 nor S2 | `kept`; `not_checked`, `Not found: Scope 1, Scope 2.` | holdout |
| AC-10 | 1 | `F` | check `falls([Scope 1], 3)` with 9, 12, 8 (oldest first), then 9, 7, 9, then without the middle year | `kept`; `broken`; `not_checked`, `Not found: Scope 1 a year earlier.` | holdout |
| AC-11 | 1 | `F` | check `total([Scope 1]) = 30` with `<S1>@all` 10, 20 | `kept`; `reads` has the key `<S1>@all` with `list` true | holdout |
| AC-12 | 1 | `F` | check `found([Scope 1])` with no S1, then S1 0 | `broken` with an empty `detail`; `kept` | holdout |
| AC-13 | 1 | `F` | check `[Scope 1] / [Scope 2] < 1` with S1 5 and S2 0 | `not_checked`, `reason` `no_result`, `Division by zero.` | holdout |
| AC-14 | 1 | `F` | check `9 ^ 9 ^ 9 ^ 9 > [Scope 1]` with S1 1 | answered within 2 s: `not_checked`, `The calculation has no result.` | holdout |
| AC-15 | 1 | `F` | check `2 + 3 * 2 ^ 2 = 14 and not [Scope 1] > 5 or [Scope 1] = 9` with S1 9, then 6 | `kept`, `broken` | holdout |
| AC-16 | 1 | `F` | check `20 <= [Scope 1] <= 300` with 20, 300, 301 | `kept`, `kept`, `broken`; `sentence` `Scope 1 is between 20 and 300`, `formula` as typed | holdout |
| AC-16b | 1 | `F` | check `[Claims progress] = yes and not 20 <= [Scope 1] <= 300`, then `20 < [Scope 1] < 300` | `sentence` `Claims progress is yes and it is not so that Scope 1 is between 20 and 300`; `20 is smaller than Scope 1 and Scope 1 is smaller than 300` | holdout |
| AC-17 | 1 | `F` | check `[Scope 9] > 1` | `200`, `error` `{part: "formula", message: "No field “Scope 9” in this schema.", start: 0, end: 9, unknown: "Scope 9"}`, `sentence` null | holdout |
| AC-17b | 1 | `F` | check `[Scope 9] >`, then `Scope 1 > 5` | `The formula is not finished.`; `“Scope” is not a function. Field names stand in [ ].` | holdout |
| AC-18 | 1 | `F` | check `[Scope 1] <= [Green capex]` | `Scope 1 is in tCO2e, Green capex is in EUR. ARP cannot compare them.` | holdout |
| AC-18b | 1 | `F` plus a percentage `P` `Target reduction` | check `[Target reduction] <= [Green capex]`, then `[Green capex] / [Total capex] <= [Green capex]`, then `[Green capex] / [Total capex] * 100 <= [Target reduction]` | `Target reduction is in %, Green capex is in EUR. ARP cannot compare them.`; `Green capex ÷ Total capex has no unit, Green capex is in EUR. ARP cannot compare them.`; `error` null | holdout |
| AC-19 | 1 | `F` plus a number field `Emissions per MWh` in `tCO2e/MWh` | check `about([Emissions per MWh], [Scope 1] / [Power generation], 5 %)` with 0.4, 40, 100 | `error` null, `kept` | holdout |
| AC-20 | 1 | `F` | check each of `[Scope 1] + 2`, `[Scope 1] <= 5 %`, `([Scope 1] > 1`, `[Scope 1] >`, `foo(1)`, `[Claims progress] > 1`, an empty text | the message of the table for: a number, `%` outside `about`, missing `)`, ends too early, unknown function, same kind, empty | holdout |
| AC-20b | 1 | `F` | check `[Claims progress] > yes`, then `[Scope 1] ^ 2 > 1` | `Yes, no and texts can only be compared with = or !=.`; `Scope 1 is in tCO2e. Only numbers without a unit can stand at ^.` | holdout |
| AC-20c | 1 | `F` | check `falls([Scope 1], 11)`, then `about([Scope 1], 2)` | `Write falls([Field], 5), with 2 to 10 years.`; `Write about(a, b, 2 %) or about(a, b, 0.5).` | holdout |
| AC-20d | 1 | slice 3 is not built | check `answer("Is it firm?")` | `Questions to the report are not available yet.` | unit |
| AC-21 | 1 | `F` | check `__import__("os").system("id")` | the message for an unknown function | holdout |
| AC-22 | 1 | `F` | check a formula of 2,001 characters, then one with 51 nested parentheses | both `The formula is too long. Split it into two rules.` | holdout |
| AC-22b | 1 | `F` | check a sum of 60 times `[Scope 1]` `> 1` with S1 1 | `error` null, `kept` | holdout |
| AC-23 | 1 | `F` with a second field named `Scope 1`, id `x2` | check `[Scope 1] > 1`, then `[x2] > 1` | first `Two fields are called “Scope 1”. Choose one.`; then `error` null, `reads` has the key `x2`, `formula` `[x2] > 1` | holdout |
| AC-24 | 1 | `F` | save it with a formula rule on `B`, read it back, send that rule as `rule` to check | `formula` `[Green capex] <= 3 * [Taxonomy-aligned capex]` | holdout |
| AC-25 | 1 | `F` with AC-24's rule | rename `Green capex` to `Green investment`, save, send the rule to check | `formula` starts with `[Green investment]` | holdout |
| AC-26 | 1 | `F` | save a formula rule whose tree has the extra key `code` | `422`, nothing stored | holdout |
| AC-26b | 1 | `F` plus a date field `D` `Report date` | save a rule whose tree is `D` > 1; then one with 51 nested `not` | both `422`: `Report date is a date. A formula cannot use dates.`; `The formula is too long. Split it into two rules.` | holdout |
| AC-27 | 1 | `F` with AC-24's rule | save `F` without `T` | `422`; `GET` still has `T` | holdout |
| AC-28 | 1 | `F` with AC-24's rule without examples, role `approver` | release | `422`, `Rule “Green capex is not larger than 3 × Taxonomy-aligned capex” needs one example that is kept and one that is broken.`; still a draft | holdout |
| AC-29 | 1 | as AC-28 with a kept and a broken example whose second value makes the rule kept | release | `422`, `Rule “…”: example 2 gives Kept, not Broken.` | holdout |
| AC-30 | 1 | as AC-28 with two fitting examples | release | `200`, the version is released | holdout |
| AC-30b | 1 | a schema with a formula rule | any order of save, edit, copy, project copy and release | `F1: a released version never holds a formula rule without a fitting kept and a fitting broken example` (state model `test_rule_formulas.py`) | unit |
| AC-30c | 1 | `F` released with a formula rule with fitting examples | copy it into an Argus project | the copy succeeds; its tree and example keys name the project's field ids | unit |
| AC-30d | 1 | an Argus project whose schema holds a formula rule | open its rules | the sentence, `This rule can be read and dropped here, not changed.`, `Drop`, no `Edit` | holdout |
| AC-31 | 1 | the rule of AC-1 on `B`, rows B 6e9 and T 1.9e9 of 2024-12-31 | the row is checked and routed | check `rule.<id>`: `fail`, `warn`, detail `Green capex is not larger than 3 × Taxonomy-aligned capex. Failed. Found Green capex = 6000000000 EUR (p. 88), Taxonomy-aligned capex = 1900000000 EUR (p. 230).`; the row's value is unchanged and it goes to review | unit |
| AC-32 | 1 | as AC-31 with `if_broken` `note` | same | `fail`, `info`; the row does not go to review because of it | unit |
| AC-33 | 1 | as AC-31 without a row for `T` | same | `not_applicable`, `reason` `missing`, detail `Not checked. Not found: Taxonomy-aligned capex.`; no review | unit |
| AC-34 | 1 | as AC-33 with `if_missing` `review` | same | `fail`, `warn`, `reason` `missing`; goes to review | unit |
| AC-35 | 1 | as AC-31 but `T` only has a row of 2023-12-31 | same | as AC-33 | unit |
| AC-36 | 1 | as AC-31 but `T` only has a row without `period_end` | same | as AC-31 | unit |
| AC-36b | 4 | `falls([Scope 1], 3)` on `G`, whose row ends 2024-12-31; Scope 1 has rows of 2022 with 9 and of 2023 with 8, and one row without `period_end` with 7 | the row is checked | `not_applicable`, `reason` `missing`, `Not checked. Not found: Scope 1.` | unit |
| AC-36c | 4 | as AC-36b with `[Scope 1] <= year_before([Scope 1])` | same | as AC-36b | unit |
| AC-37 | 1 | as AC-31 but `T` has two rows of the period with bases `x` and `y`, `B` has none | same | `not_applicable`, `reason` `several_values`, `Not checked. Several values for Taxonomy-aligned capex.` | unit |
| AC-38 | 1 | as AC-31 but `T` is in USD | same | `not_applicable`, `reason` `units_differ`, `Not checked. Units differ: EUR and USD.` | unit |
| AC-38b | 1 | `total([Scope 1]) = 30` on `G`; S1 rows of the period with bases `x` 10 and `y` 20, one of the year before with 5 | the row is checked | `pass` | unit |
| AC-38c | 1 | `sum_found([Scope 1], [Scope 2]) <= [Total emissions]` on `G` 10; the S1 row has state `zero`, no unit and no `canonical_value`; no S2 row | the row is checked | `pass` | unit |
| AC-39 | 1 | the rule of AC-1 with `sectors` [`351`]; companies with ISIC `3510`; `2410`; `2410` and activity code `3510`; no code | rows as AC-31 are checked | `fail`; `not_applicable` without `reason`; `fail`; `fail` | unit |
| AC-40 | 1 | the rule of AC-1 with `only_if` `[Claims progress] = yes`; C yes, C no, no C | same | `fail`; `not_applicable` without `reason`; `not_applicable` with `reason` `missing` | unit |
| AC-41 | 1 | AC-31's rule in `during_extraction`; once broken, once with `T` missing, once with `T` missing and `if_missing` `review` | a run with stand-ins | `B` is read twice; once; once | unit |
| AC-42 | 1 | a test of `F` with AC-24's rule on 2 companies; stand-ins give B 6e9 and T 1.9e9 for the first, B 6e9 and no `T` for the second | `GET …/trial-answers` | outcomes `broken` with `reason` null and `no_answer` with `reason` `missing`, `detail` `Not found: Taxonomy-aligned capex.` | holdout |
| AC-43 | 1 | as AC-42 | open `Rules in this test` | cells `Broken` and `Not checked`; a click on the second shows `Not found: Taxonomy-aligned capex.` | holdout |
| AC-43b | 1 | a test of `F` with AC-24's rule: no `B` for one company; for another B 6e9 for 2023 and 2024, no T for 2023, two values of T for 2024 | `GET …/trial-answers` | `missing`, `Not found: Green capex.`; `several_values`, `Several values for Taxonomy-aligned capex.` | unit |
| AC-43c | 1 | a test of `F` with AC-24's rule with `sectors` [`351`]; a company with ISIC `2410` in the registry, B 6e9, T 1.9e9 | `GET …/trial-answers`, then `Rules in this test` | `no_answer`, `reason` `does_not_apply`, `detail` `Other sector.`; the cell reads `Does not apply` | holdout |
| AC-44 | 1 | `F` with AC-24's rule and one example | copy it with `Copy a schema` | the copy's rule and example keys name the copy's field ids; none of `F`'s ids are left in them | holdout |
| AC-45 | 1 | `F` with AC-24's rule | open `F`, `Taxonomy-aligned capex`, `Delete field` | `Green capex uses this field in a rule. Change that rule first.` | holdout |
| AC-46 | 1 | the fixture file of "The sentence", with one field named `Scope 2 [market-based]` | backend parses each text, writes sentence and text again and runs the examples; the browser writes the sentence from the tree | the tree, both sentences and every result are as in the file; writing and parsing again gives the same tree | unit |
| AC-47 | 1 | role `viewer` | check | `403` | holdout |
| AC-48 | 2 | `F` | `Rules`, `New rule`, `Formula`, type `[gre`, Enter, ` <= 3 * [tax`, Enter, add a kept and a broken example, `Add rule`, reload | the list has `Green capex is not larger than 3 × Taxonomy-aligned capex`, `After extraction`; `GET` has the rule on `B` with 2 examples (journey: write a formula) | holdout |
| AC-48b | 2 | as AC-48 before `Add rule` | set `Checked at field` to `Taxonomy-aligned capex`, sectors `351, 352`, `Only if` `[Claims progress] = yes`, missing: Review, broken: only a note; `Add rule`, reload | `GET` has the rule on `T` with `sectors` [`351`, `352`], `only_if`, `if_missing` `review`, `if_broken` `note`; the list shows the sentence with `If Claims progress is yes:` and `(only sectors 351, 352)` | holdout |
| AC-49 | 2 | as AC-48 before `Add rule` | type `[Scope 9] > 1` instead | `No field “Scope 9” in this schema.` with `Replace with …`; `Add rule` disabled | holdout |
| AC-50 | 2 | as AC-49 | choose `Scope 1` in `Replace with …` | the formula is `[Scope 1] > 1`; `Add rule` enabled | holdout |
| AC-51 | 2 | AC-1's formula, one example with B 2.4e9, T 1.9e9 | change B to 6e9 | `ARP says` changes from `Kept` to `Broken` without another click | holdout |
| AC-52 | 2 | as AC-51 | empty T | `Not checked` and `Not found: Taxonomy-aligned capex.` | holdout |
| AC-53 | 2 | `F` | choose the ready-made rule `Emissions add up` | the formula of AC-3, two examples, `Kept` and `Broken` as expected | holdout |
| AC-53b | 2 | `F` without `S3`, with a number field `Value chain` (tCO2e) | choose `Emissions add up`, then `Value chain` in `Replace with …` | first `No field “Scope 3” in this schema.`; then no error, `Value chain` shows 92900000 in both examples, `ARP says` `Kept` and `Broken` | holdout |
| AC-53c | 2 | a schema with the amounts `Segment revenue` and `Revenue` | choose `Segments add up to the group` | `Checked at field` is `Revenue`; the first example shows `60000000000 + 40500000000` | holdout |
| AC-54 | 2 | `F`, formula typed by hand | choose a ready-made rule, then `Keep it` | `Replace your formula?` appeared; the typed formula is unchanged | holdout |
| AC-55 | 2 | stand-in `FormulaDraft` answers `[Green capex] <= 3 * [Taxonomy-aligned capex]` | type a sentence, `Write the formula` | the formula field holds it and the sentence stands under `The rule reads` | holdout |
| AC-56 | 2 | stand-in `FormulaDraft` answers `[Nope] > 1` twice | `POST …/formula/draft` | `422` with the text under "Endpoints"; the stand-in was called exactly twice | unit |
| AC-57 | 2 | as AC-56 | `Write the formula` in the editor | that text under the button; the formula field is unchanged | holdout |
| AC-58 | 2 | `F` with a formula rule without examples, role `approver` | open the release page | the rule is named with `Add examples`, `Release` is disabled | holdout |
| AC-59 | 2 | as AC-58 | `Add examples`, add a kept and a broken one, `Save`, `Release`, reload | `v1 · released` (journey: release a formula rule) | holdout |
| AC-59b | 2 | an Argus run with stand-ins whose row breaks a rule with `if_broken` `note` | open `#/argus/run/<run id>` and click the value | the panel that opens has the line `Note: Green capex is not larger than 3 × Taxonomy-aligned capex.`; the value is not in Review because of it | holdout |
| AC-59c | 2 | a field with a failed check `rule.<id>` of severity `info` from a formula rule, and one failed check of severity `warn` | render `FieldDetail` and the panel of the Argus results page | the first stands once, as `Note: <sentence>.`; only the second stands among the failed checks | unit |
| AC-60 | 2 | 390 × 844 | open the tab `Formula` | the page does not scroll sideways (`scrollWidth` 390); formula, sentence and `Add rule` can be reached | holdout |
| AC-61 | 3 | stand-in `RuleAnswer` says yes with a quote that is in the passage; rule `answer("Is it firm?")` on `B` | the row is checked | `pass`; the check has one entry in `answers` with question, `yes`, quote, page and document | unit |
| AC-62 | 3 | as AC-61 with `no` | same | `fail`, `warn`; the value is unchanged | unit |
| AC-63 | 3 | as AC-61 with a quote that is not in the passage | same | `not_applicable`, `reason` `missing`, `Not checked. Not found: an answer to “Is it firm?”.` | unit |
| AC-63b | 3 | as AC-61; the passage says `We have not committed to phase out coal-fired power generation in all our markets by the end of 2030 under current policies.`, which `is_grounded` accepts without the `not` today; the quote is that sentence without `not`; then the quote is only `policies` | same | both times as AC-63 | unit |
| AC-64 | 3 | rule `[Green capex] > 1 or answer("Is it firm?")` with B 5 | same | `pass`; the model was not called | unit |
| AC-65 | 3 | two rules with the same question on one company and period | a run | the model was called once for it | unit |
| AC-66 | 3 | a formula with `answer(…)` in the editor | look at `When does the rule apply?` | `During extraction` is disabled | holdout |
| AC-67 | 3 | `F` with such a rule | save it with its key in `during_extraction` | `422`, `A rule with a question to the report applies after extraction.` | holdout |
| AC-67b | 3 | `F`, company `c1` of the workbench spec, stand-ins for `B` and `RuleAnswer` `no` with a quote from its document | `Formula`, type `answer("Is it firm?")`, checked at `Green capex`, `Add rule`, `Test` on `c1`, `Rules in this test`, click `Broken`; reload, `Rules in this test`, click `Broken` again | both times the question, `No`, the quote and its page (journey: ask the report) | holdout |
| AC-67c | 3 | an Argus run with the same stand-ins | open the item in Review | the same question, answer, quote and page | holdout |
| AC-68 | 3 | `tests/golden/rule_questions/cases.jsonl`, at least 20 questions on the golden documents labelled yes, no or unclear | `arp golden-set rule-questions --cases <that file> --min-correct 0.9` with the real model | exits 0; it exits 1 when under 90 % match or any `no` is answered `yes` | golden |
| AC-69 | 1 | a database where the code before this change ran `arp extract presets install-builtins` | the new code runs it again | every preset is reported as `unchanged` | unit |
| AC-70 | 1 | the existing tests of the five rule kinds | run | they pass without a change to them | unit |
| AC-71 | 1 | a schema without "during" rules | the question to the model about each field | byte for byte as before | unit |
| AC-71b | 1 | the JSON schema of `RuleSuggestions` | read | it names the kinds `requires`, `threshold`, `series`, `label`, `computed` and not `formula` | unit |
| AC-72 | 2 | the workbench's own tests of the four forms | run | they pass without a change to them | unit |

Must not change: bundled presets (AC-69), existing rule kinds (AC-70), prompts without "during" rules (AC-71), `Suggest rules` (AC-71b), the four forms (AC-72).
