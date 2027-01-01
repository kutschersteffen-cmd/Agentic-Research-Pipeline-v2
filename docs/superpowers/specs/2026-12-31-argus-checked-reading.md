# Argus: read what code found and checked, one field or up to 30 in one call

Status: Ordered by the owner on 2026-12-31 (00:09 Berlin); approved flow of 2026-12-30
Slug: `argus-checked-reading`
Risk: `risk:normal`. No new table, no Alembic revision, no new dependency. The new reading was off by default until slice 9 made it the default; slice 2 changes when a broken schema rule is asked about again, in every reading.
Size: `L`, three slices, one PR each. Each PR says `Spec: argus-checked-reading` and has a line `Rows:` with its ids from "Slices".

## Summary

For analysts who read many values from annual reports with Argus. Today the model gets the 12 best passages per field and a second
model checks every answer. With the new reading, code first finds every printed number, checks and ranks it; the model reads the
best ones, one field at a time or up to 30 fields in one call; code then confirms each answer, and only an answer code cannot
confirm goes back to the model, with the reason. What still stays open goes to a person. An analyst chooses it per extraction
profile. The checks an answer has to pass come from the schema.

The owner's words of 2026-12-30 and 2026-12-31:

- 23:45: "wieso kann das llm nicht die besten stellen für 30 werte lesen?"
- 23:54: "erlaube die steuerung des gebündelten lesens durch gruppen im schema zu bilden und im profile/setting das zu steuern."
- 00:09: "Baue die Argus Extraktion wie im Zielprozess dargestellt mit der Möglichkeit jedes Feld einzeln zu lesen oder aber bis zu
  30 Werte auf einmal aufzurufen. Dies kann entweder durch sinnvolle inhaltliche Gruppierung in den Schemas ermöglicht werden oder
  einfach durch abzählen."
- 00:13: "Extraction Profile muss dann alle anderen einstellungen beinhalten die nicht direkt im schema definiert sind, und muss
  dann auch im theme lab erreichbar sein."
- A broken rule always goes back to the model first, then to a person; the choice "When does the rule apply?" goes away.

## Settings and keys

| Where | Key | Values | Default |
|---|---|---|---|
| Step settings (`step_settings` of a start request; environment `ARP_…`) | `evidence_reading` | `passages`, `pages`, new: `checked` | `passages` |
| | `checked_read_together` | `groups`, `all`, `single` | `groups` |
| | `checked_fields_per_call` | 2 to 40 | 30 |
| | `checked_ask_again` | `true`, `false` | `true` |
| Step settings | `second_model` | `true`, `false`, `open`, unset | unset: off with `checked`, on otherwise. `open`: see "The second model"; with another reading it counts as `true` |
| Extraction profile (`settings` of `/api/argus/profiles`) | `reading` | as `evidence_reading` | unset: the app's setting |
| | `read_together`, `fields_per_call` | as the two above | unset: the app's setting |
| | `ask_again` | `true`, `false` | unset: as `checked_ask_again` |
| | `second_model` | `true`, `false`, `open` | unset: as the step setting |
| | `quote_match` (how closely a quote must match the report; step setting `grounding_fuzzy_threshold`) | 0.5 to 1 | unset: 0.92 |
| | `tagged_first` (values tagged in SEC filings come before the model; `xbrl_facts_enabled`) | `true`, `false` | unset: `true` |
| | `vision_model` (reads page images; `vision_model`) | a fixed model version | unset: the verifier's model |
| Schema field | `group` | text of 1 to 60 characters | unset, then the key is not in the stored schema |

So the profile holds every extraction setting an analyst can choose that is not in the schema. The Settings screen shows them in one
form (`ProfileFields` in `components/argus/FlowSetup.tsx`) that needs no Argus extraction, so that Theme Lab can show it in a window; Theme
Lab's own spec does that. The adjudicator model is shown, and the verifier model must differ from the extractor, only while a second model checks.

`groups`: the fields with the same `group` share a call, the fields without one share another. `all`: calls are filled up in schema
order. `single`: one call per field. In the first two a set larger than `checked_fields_per_call` is split in schema order. Only
fields the model has to read count: a value taken from a tagged filing and a computed value are in no call. Fields of an object
type are read as today, with one difference: a list of objects that comes back empty is asked for once more, with the pages named
first. Gemini Flash ended such a list at once for whole object types of green bond reports that hold them.

## How a field is read with `checked`

1. The first package: up to 20 rows of the report with the best ranked numbers and 3 passages; for a text field the best sentences.
   A report without pages (an SEC or ESEF filing kept as text) gives its rows from the lines of its text, and its best sentences in
   place of the 3 passages; so does a field whose sources mix such a filing with a PDF. On 218 tagged numbers of nine such filings, read alone, the first package then holds the number in 96 % instead of
   90 %, both packages together in 98 % instead of 95 %, with 16,800 instead of 9,300 characters in the first.
2. Code confirms the answer if a quote stands word for word in the evidence, a quote prints the number, a percentage is inside
   `min_value`/`max_value`, no quote holds an exclusion keyword of the field, and nothing beside the number on its PDF page speaks
   against it (row, year of its column, unit, whole or part, actual or target).
3. If code cannot confirm it, or the first answer is "no value", the model reads again with the reasons and the second package (the
   other numbers and 12 passages). At most two more readings. A row that only names the field in other words is no reason to read
   again, and another number replaces the first one only when code finds less against it. When the other number is no better founded, the reading ends there.
   With `checked_ask_again` off there is no further reading: the first answer stands with its doubts, and only a shared call that
   found no value at all is repeated. On 475 fields of seven reports, asking again took 2.64 of 3.86 USD and brought 7 of about 215
   right values. It stayed on by default until the checked reading itself became the default (slice 9).
4. An answer that is still not confirmed is kept, carries the reason code `check_failed` and the open reasons in `verifier_notes`,
   and goes to review. When a further reading gives no value for a value that code doubted, the reading ends and the doubted value is
   kept in the same way.

In a shared call each question names its own evidence blocks (`B1`, `B2`, …); a passage two fields need is sent once. Each answer is
confirmed on its own, and the next call asks only for the open fields. A field the first call leaves out, or answers with a value
of the wrong type, gets its own call; if the first call fails, every field does. Another reading of a shared call stays a `GroupDraft`,
even for one field; only a set that has one field from the start is an `ExtractionDraft`. Further readings with more than 400,000
characters of evidence are split into several calls. If a later call fails, the answers so far stay,
with their reasons. High-risk fields share the call too.

How a test sees the calls: with `ARP_STANDINS_DIR` set, every model call is one line in `calls.jsonl` (`name`, `prompt`). A shared
call has the name `GroupDraft` (answer file `model/GroupDraft.json`), a single one `ExtractionDraft`, and the second model of today's reading
`VerifierOutput`. The prompt of a shared call has one line `### field_id: <id>` and one line `Evidence blocks for this field: …` per
field. The prompt of another reading has the sentence `This is another reading.` and one line per reason. A run is started with
`POST /api/extraction/start` (`profile` `custom`, `datapoint_schema`, `companies`, `step_settings`), its rows are in `GET /api/extraction/runs/{run_id}/results`.

## Slice 2: the checks come from the schema

**Three levels.** Level 1 is about one value: `min_value`, `max_value`, `non_negative`. Level 2 is about several values: `le_of`,
`sum_of`, `part_of`, `ratio_of`, `sum_target`, `sum_target_field`, and the entries of `rules`. Level 3 only warns: `prior_change_max`,
`cross_source_tolerance`, and a formula with `if_broken` `note`.

- When every field has its answer (with `checked`: when its readings above are over), a broken rule of level 1 or 2 is asked about once
  more, whatever `during_extraction` says, in every reading: one further reading per field with broken rules, however many rules it
  breaks. This is today's second reading of a "during extraction" rule: it asks one field on its own, finds its evidence as a single
  field does, and with `checked` it may itself read up to three times. The better answer stays, by today's rules; a rule that is still
  broken sends the value to review as today.
- `min_value` and `max_value` are checked only here, on the converted value: from slice 2 on a percentage outside them is no reason in
  "How a field is read" any more, so one broken limit does not cost further readings in both places.
- Who is asked stays as today: the field that holds the rule, or the needed field for "A needs B". A tagged, computed, reused or corrected
  value is not read again; a value whose period code filled in is. A formula that asks a question of its own to the report stays after the reading.
- The values compared are the converted ones, so 5 million is 5,000,000.
- A broken rule of level 3 causes no further model call.
- The first question names the rules in words only where `during_extraction` lists them, as today. The stored key stays, so stored
  schemas keep their hash.

This replaces AC-62 of `schema-workbench-a` (a rule after extraction causes no second reading); its unit test is changed to expect one.
Its AC-60, 61, 63 to 68 stay.

**What the schema says about the value.** The spec of the schema template adds the keys; here they are read. If a key is unset, the
wording of the field decides, as in slice 1.

| Key | Effect with `checked` |
|---|---|
| `whose` `company` | a number beside a word for a part ("of which", "segment") and no word for the whole is not confirmed |
| `whose` `part` | a number beside "total" or "group" and none of `part_words` in its row, headings or quote is not confirmed; numbers with one of `part_words` rank first |
| `whose` `either` | neither is a reason |
| `value_kind` `actual` | a number beside a word for a target or a base year is not confirmed |
| `value_kind` `target`, `base_year` | that is no reason |
| `value_kind` `change` | a percentage may be negative or above 100 unless `min_value`/`max_value` say otherwise |
| `unit_as_printed` true | another unit is no reason |

## The second model

The owner on 2026-12-31 (11:52): the second model only for open and doubted values, as a setting of the profile, off by default.

The owner on 2027-01-01 (08:31 Berlin): "Der neue Ablauf soll der Standard werden in arpv2." The app's own settings change: `evidence_reading`
`checked`, `checked_read_together` `all`, `checked_ask_again` off. So `Standard`, the two starting points "Fast (CPU)" and "Accurate (GPU)", every
quality and every saved template that leaves these settings empty read this way, in Argus, in projects and in themes. A template that names
another reading keeps it, and the earlier reading stays one choice away in the Extraction Profile. Stored runs, values and decisions stay as they
are; a run that is resumed reads on as it began. Values read the earlier way are read anew when their company runs again, because the way of
reading is part of what makes a stored value reusable. The plan cells of the Transition Barrier tool set their own reading (`passages`) and do not
change.

Lists of a schema (`object_types`), the owner on 2027-01-01 (10:23 and 10:35 Berlin): one model for all lists, and code releases a row when all its
checks pass. Without a second model the verifier model reads each list alone, with one question; the extractor model skips whole tables. The
figures it left out are written down and not asked about. A row is then open only for a reason of its own: its place, unit, distinctions, another
value, a special case, or that it is a total beside its parts. `second_model` `true` and the earlier readings keep two models, and there a row still needs both.

A report's year comes from its title, else from its text. Where the text names several years, its first one counts only if the report names it most
often as its own (`Annual Report 2025`, `year ended`, `31 December 2025`) or,
where it names none that way, if more than half of all years in it are that one. Otherwise no period is planned and a row printed without a year has none:
no year is better than a wrong one.

With `second_model` `open` and the checked reading, code first confirms what it can. The fields that then have no value, or one with
a doubt, go to the verifier model: in one call with their evidence, both packages, without the first answer and without the reasons.
Code confirms its answer like any other.

- The first model had no value: the second one's answer is shown, in review with "Only the second model found this value."
- The first model had a doubted value, the second one gives the same one (it may give further years) and code confirms it: it counts.
- Anything else: the first value stays, in review, with "The second model read ..." or "The second model found no value."
- A failed call, or a field it leaves out, changes nothing. No call when it would be the extractor's own model.

Object types, segments and plan actions have their own reader and no second model with `open`.

## Non-goals

- Taking the choice "When does the rule apply?" off the Schema Workbench (`schema-workbench-a` AC-48), entering groups, `whose` and `value_kind` on the Schema Workbench, and filling the shipped schemas (the template's spec).
- Accepting a value without any model call.
- Showing and applying the profile in Theme Lab (its own spec).
- Reading segments, transition plans and involvement from schemas.

## Slices

- Slice 1, the reading: AC-1 to AC-17, AC-30 to AC-32, AC-34 to AC-41
- Slice 2, the checks from the schema: AC-18 to AC-29, AC-33, AC-42 to AC-44
- Slice 3, the second model for open values: AC-46 to AC-51
- Slice 4, what the first Gemini runs showed: AC-52 to AC-56
- Slice 5, a currency printed on another page only: AC-57 to AC-59
- Slice 6, what the model is told when it is asked again: AC-60 to AC-63
- Slice 7, reports without pages: AC-72 to AC-74
- Slice 8, asking again is a setting of the profile, and the default template counts for every new extraction: AC-75, AC-76
- Slice 9, the checked reading is the default: AC-77 to AC-89

## Acceptance

"Checked run": a run with stand-ins, one company, a one-page text report "Spills: 7 incidents. Fines: 3 penalties. Water: 42 m3." and
the number fields `spills`, `fines`, `water` (keywords Spills, Fines, Water), step settings `evidence_reading` `checked`, unless a row says otherwise. "Right answers" are 7, 3 and
42, each with the matching sentence as quote. "Row" is the row of the field in the results.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | checked run, `GroupDraft` with the right answers | the run ends | the model lines of `calls.jsonl` are exactly one `GroupDraft` | holdout |
| AC-2 | as AC-1 | the run ends | the rows have the values 7, 3 and 42 with `grounded` true | holdout |
| AC-3 | as AC-1 | the prompt is read | it has `### field_id: spills`, `fines` and `water` once each, and every `B<n>` named after "Evidence blocks for this field:" stands once at the start of an evidence block | holdout |
| AC-4 | `spills` and `fines` have `group` "Safety", `water` none | the run ends | one `GroupDraft` prompt with `spills` and `fines`, and one `ExtractionDraft` for `water` (a set of one field is a single call) | holdout |
| AC-5 | as AC-4, `checked_read_together` `all` | the run ends | one `GroupDraft` prompt with all three fields | holdout |
| AC-6 | `checked_read_together` `single` | the run ends | three `ExtractionDraft` calls and no `GroupDraft` | holdout |
| AC-7 | five number fields, `checked_read_together` `all`, `checked_fields_per_call` 2 | the run ends | two `GroupDraft` calls with two fields each in schema order, and one `ExtractionDraft` | holdout |
| AC-8 | the first `GroupDraft` answers 9 for `spills` with the quote "Spills: 7 incidents", the second one 7 | the run ends | the second `GroupDraft` prompt asks only for `spills` and has "The quote does not contain the number 9" | holdout |
| AC-9 | every `GroupDraft` answers 9 for `spills` with that quote | the run ends | three `GroupDraft` calls | holdout |
| AC-10 | as AC-9 | the run ends | the row of `spills` has the value 9, `check_failed` in `review_reasons`, and "does not contain the number" in `verifier_notes` | holdout |
| AC-11 | `GroupDraft` leaves `water` out | the run ends | one `ExtractionDraft` asks for `water` | holdout |
| AC-12 | `GroupDraft` returns an error | the run ends | three `ExtractionDraft` calls, and the rows have the values 7, 3 and 42 | unit |
| AC-13 | `spills` is `high_risk` | the run ends | one `GroupDraft` with all three fields and no `VerifierOutput` line | holdout |
| AC-14 | as AC-1, `second_model` true | the run ends | there is a `VerifierOutput` line for each of the three fields | holdout |
| AC-15 | start request with `checked_fields_per_call` 41 | it is sent | HTTP 422, no run | holdout |
| AC-16 | a schema field without `group` | the schema is saved and read | the field has no key `group` | holdout |
| AC-17 | the Settings of an Argus extraction, demo pack | the analyst sets "What the model reads" to "Checked numbers and sentences", "Fields read together" to "As many as fit" and "Fields per call, at most" to 20, then reloads | the three choices are shown again | holdout |
| AC-18 | `non_negative` on `spills`, `during_extraction` empty; first answer -7, second 7 | the run ends | the row has the value 7, and there is exactly one further reading of `spills` and none of the others | unit |
| AC-19 | `max_value` 5,000,000 on a money field; the answer is "6 million", then "4 million" | the run ends | the row has the canonical value 4,000,000 | unit |
| AC-20 | `le_of` `fines` on `spills`, `during_extraction` empty, answers 7 and 3 both times | the run ends | exactly one further reading of `spills`, and its row keeps 7 and is in review | unit |
| AC-21 | as AC-20 with `evidence_reading` `passages` | the run ends | the same: exactly one further reading of `spills` | unit |
| AC-22 | a formula with `if_broken` `note` that is broken | the run ends | no call beyond the first readings | unit |
| AC-23 | `prior_change_max` broken against an earlier run | the run ends | no call beyond the first readings | unit |
| AC-24 | `whose` `company`, a field whose name and description name neither the whole nor a part, a PDF whose cited row reads "of which Segment A 7" | the answer is 7 | the row has "may be a part and not the whole" in `verifier_notes` | unit |
| AC-25 | as AC-24 with a description that says "total", `whose` `part` and `part_words` "Segment A" | the answer is 7 | no such reason, and no second reading | unit |
| AC-26 | `whose` `part`, `part_words` "Segment A", the cited row reads "Total group 42" | the answer is 42 | the row has "may be the whole and not the part" in `verifier_notes` | unit |
| AC-27 | `value_kind` `target`, a field name without the word target, the cited row reads "Target 2030 50" | the answer is 50 | no reason about a target | unit |
| AC-28 | `value_kind` `actual`, same row, a field name with the word target | the answer is 50 | the row has "may be a target or a base year" in `verifier_notes` | unit |
| AC-29 | `unit_as_printed` true, field unit t, the row prints 7 MWh | the answer is 7 | no reason about another unit | unit |
| AC-30 | no setting changed | `GET /api/argus/profiles/app-settings` | in the object of each mode `reading` is `checked`, `read_together` `all`, `fields_per_call` 30, `ask_again` false (until slice 9: `passages`, `groups`, true) | holdout |
| AC-31 | `evidence_reading` `passages`, otherwise as AC-1 | the run ends | no prompt has "Evidence blocks for this field:", and there is a `VerifierOutput` line for each field | holdout |
| AC-32 | settings as before this change | the input hash of a field is computed | it is the one stored before this change | unit |
| AC-33 | a stored released schema with `during_extraction` | it is loaded and saved | its content hash is the same as before | unit |
| AC-34 | a profile is stored with `second_model` false, `quote_match` 0.8, `tagged_first` false and `vision_model` "gemini-4-neon" | `GET /api/argus/profiles` | the profile has these four values | holdout |
| AC-35 | a profile stored before this change, without the new keys | `GET /api/argus/profiles` | it is listed, and `read_together`, `fields_per_call`, `second_model`, `quote_match`, `tagged_first` and `vision_model` are null | unit |
| AC-36 | `quote_match` 0.4 | the profile is sent | HTTP 422 | holdout |
| AC-37 | the Settings of an Argus extraction | the analyst sets "What the model reads" to "Checked numbers and sentences" | "Second model checks" shows "Off (default)", "Verifier model" is on the screen with the note "Lists in a schema are read by the verifier model alone.", and "Adjudicator model" is not (until slice 9 neither was) | holdout |
| AC-38 | `GroupDraft` answers `spills` with no value twice | the run ends | exactly two `GroupDraft` calls, the second only for `spills`, whose row has no value | holdout |
| AC-39 | the first `GroupDraft` answers 9 for `spills` as in AC-9, the second returns an error | the run ends | the row of `spills` has the value 9 and `check_failed` | unit |
| AC-40 | an extraction whose profile has `reading` `checked` and `read_together` `single` | the run ends | the calls of AC-6 | holdout |
| AC-41 | a flow with the checked reading and the answers of AC-9 | the analyst starts it in the app, opens its results and reloads | `spills` is among the values that need review, with "does not contain the number" | evaluator |
| AC-42 | `value_kind` `change`, a percentage field without limits, the answer -12 is printed in the report | the run ends | no reason and no further reading | unit |
| AC-43 | `whose` `either`, the cited row reads "of which Segment A 7" | the answer is 7 | no reason about a part | unit |
| AC-44 | `whose` `part`, `part_words` "Segment A", two numbers with the same label, one beside "Segment A", one beside "Total" | the numbers are ranked | the one beside "Segment A" is first | unit |
| AC-45 | the first answer 999 is not in its quote, the second reading gives no value | the reading ends | two readings, the row keeps 999 with both reasons and is in review | unit |
| AC-46 | `second_model` `open`, the first model gives no value for `spills`, the second one 7 with its sentence | the run ends | the second model got one `GroupDraft` that asks only for `spills` and does not name an answer before; the row has 7, grounded, in review with "Only the second model found this value." | unit |
| AC-47 | as AC-46, the first model answers 9 for `spills` with the quote "Spills: 7 incidents" three times | the run ends | the row keeps 9 and is in review, `verifier_notes` has "does not contain the number" and "The second model read 7." | unit |
| AC-48 | as AC-46, the first model answers 7 with a quote that is not in the report, the second one 7 with its sentence | the run ends | the row has 7, grounded, without a doubt | unit |
| AC-49 | as AC-47, the call of the second model fails | the run ends | the row keeps 9 with its doubt | unit |
| AC-50 | `second_model` `open`, extractor and verifier are the same model | the run ends | no call of the second model; a profile with this setting is refused | unit |
| AC-51 | the Settings of an Argus extraction with the checked reading | the analyst sets "Second model checks" to "Only values still open" and reloads | the choice is shown again, "Verifier model" is on the screen, "Adjudicator model" is not | evaluator |
| AC-52 | a schema with an object type, `evidence_reading` `checked`, the first answer lists no object | the reading runs | the same passages are read once more with the pages named first, and what that answer lists is taken over | unit |
| AC-53 | as AC-52, the second answer lists nothing either | the reading ends | two calls, the fields have no value | unit |
| AC-54 | as AC-52, the first answer lists an object | the reading ends | no further call for the list | unit |
| AC-55 | as AC-52, `evidence_reading` `passages` | the reading runs | the list is not asked for again | unit |
| AC-56 | the segment reader, with any reading | the answer format a model receives | every amount asks for its whole printed line as a required quote; an answer without one is still taken, unconfirmed | unit |
| AC-57 | an amount of money a list reader read without a unit; its page names no currency or scale but in whole amounts such as "EUR 500m", and one of its labels of three words or more stands on another page with one, "Total allocated proceeds (USDm)" | the value is typed | it takes that unit, its note names the unit and the label, and it waits for a person (`check_failed`) | unit |
| AC-58 | as AC-57, but no such label, or the report prints two different units of money in brackets | the value is typed | no comparable amount, reason `check_failed`, as before | unit |
| AC-59 | an amount read with its own currency | the value is typed | the currency of another page is not used | unit |
| AC-60 | a yes/no field in the checked reading, answered no with quotes that hold no word of denial | the first answer is looked at | the field is read once more with that reason; an answer given twice stands without a doubt | unit |
| AC-61 | as AC-60, the quote denies ("does not report"), or the answer is yes | the answer is looked at | no further reading for this reason | unit |
| AC-62 | a number the code doubts, from a row whose column adds up to a printed total below it | the model is asked again | the reason also names the total and its row | unit |
| AC-63 | the rows add up to no printed number, or the number raises no doubt of its own | the answer is looked at | no total is named, and being a row of a total is no doubt | unit |
| AC-64 | a number whose only doubt is that its row and headings do not name the field | the first answer is looked at | no further reading; the doubt stays with the value | unit |
| AC-65 | a doubted number, the next reading gives another one | code compares the two | the other one replaces it only with fewer doubts, a number missing from its quote counting most and the doubt of AC-64 not at all; else the first stays, a doubt names the other one, and no further reading follows | unit |
| AC-66 | the answer says that the number covers a part of the company, the schema asks for the whole company, or the field belongs to no object and names no part | the answer is looked at | the doubt "covers a part of the company" | unit |
| AC-67 | the shared call, a number field | the answer format a model receives | every value asks for `row` and for `covers` ("company", "part", "not stated"); neither is stored; a field read on its own is not asked for them | unit |
| AC-68 | a quote says 70 %, the answer is 70,000 | the answer is looked at | the quote does not contain the number; 70 and 0.7 it does | unit |
| AC-69 | `checked_ask_again` off, a shared call answers one field with a doubt, one with no value, one well | the run ends | one model call; the doubted value stays with its doubt and is in review, the empty field stays empty | unit |
| AC-70 | as AC-69, the first shared call finds no value at all | the run ends | the call is repeated; once it finds a value there is no further one | unit |
| AC-71 | `checked_ask_again` off, a field read on its own, a doubted answer | the run ends | one model call, the value stays with its doubt | unit |
| AC-72 | `checked`, a number field, a report without pages whose table has the lines "Emissions \| 2025 \| 2024" and "Scope 1 (tCO2e) \| 1,200 \| 1,350" | the evidence is built | the first block names number 1,200, its row, its column and the year 2025, its text is the report's own; the best sentences follow | unit |
| AC-73 | the rows of such a table have cells for "$" and ")" that its header leaves out | its numbers are read | each stands in the year of its column; a dash, or an empty cell in a row with as many cells as the header, keeps its column | unit |
| AC-74 | a line of bare numbers below a line that is only a label | its numbers are read | they carry that label; a line with numbers or with more than 16 words is none | unit |
| AC-75 | a profile with `reading` `checked` and `ask_again` false | a run starts with it, then one that overrides `ask_again` with true | the first records `checked_ask_again` false, the second true; a profile without the key records none | unit |
| AC-76 | a template with `reading` `checked` was made the default; an extraction whose settings nobody touched, so its step 3 shows that template | it starts | the run reads with `checked` and records the template's name; while the default is the untouched `Standard`, the run starts as before | unit |
| AC-77 | nobody changed a setting | each quality and each starting point of a profile is applied to the app's settings | the reading is `checked`, the calls are filled up (`all`), nothing is asked again and no second model runs | test |
| AC-78 | the profile `Standard` | an extraction overrides the reading with `passages` | it reads passages and the second model checks every answer | test |
| AC-79 | two saved templates, one with `reading` `passages`, one with `reading` empty | each is made the default and an extraction starts that names no template | the first reads passages, the second what code checked | test |
| AC-80 | the settings that go into a value's input hash | they are taken with `passages` and with the app's default | with `passages` they name neither the reading nor how it bundles, so stored hashes stay; the default names `checked`, `all` and no asking again | test |
| AC-81 | runs that stored no reading, `passages`, `checked` without a word about asking again, and `checked` without asking again | each is resumed | they read passages, passages, checked with asking again, and checked without | test |
| AC-82 | the profile `Standard` with the verifier's model as extractor | it is saved as it is, and with the second model on | it is accepted, and refused | test |
| AC-83 | 28 values of one activity in Theme Lab | the model calls are estimated | 1 call; 29 with the second model on; 3 with at most 10 fields per call; 32 when passages are read, 8 values per call, each checked | test |
| AC-84 | a schema with a list, `evidence_reading` `checked` | it is read with `second_model` unset, on, off and `open` | on: both models read the list; else the verifier model alone, and a row that passes every check has no reason for a person | test |
| AC-85 | as AC-84, `second_model` unset; the quote lacks the value, a distinction has no answer, or the unit is unknown | the list is read | the row waits for a person for that reason | test |
| AC-86 | a list whose rows have no year of their own; the title names no year and the first year in the text is not the one the report names | the list is read | the row has no year; with the year in the title it has that one | test |
| AC-87 | `second_model` unset; the reader gives one name two numbers of one unit, from two lines or from the same line | the list is read | two rows of that name for two lines, each with the other number beside it, and both wait for a person, except one that the table on the page prints in the row of this name while it prints none of the others; one row for the same line, or for two currencies | test |
| AC-88 | a list prints shares of the whole portfolio that add up to clearly more than 100 %, for one field and year | it is read with one model | each of these rows waits for a person with the reason that the shares add up to that much; shares up to 100 % and rounding pass | test |
| AC-89 | a list prints a total or subtotal beside its parts, for one field, page and year | it is read with one model | the row that is named so, or that is the sum of two or more rows right before or after it, waits for a person with the reason that it would count twice; its parts do not | test |

Must not change: the earlier reading where it is chosen (AC-30, AC-31), reuse of values from earlier runs (AC-32), stored schemas (AC-16, AC-33).
