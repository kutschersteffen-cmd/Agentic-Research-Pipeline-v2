# Calculation workbench

Status: approved by Steffen on 2026-12-29 (decision card); five details of slice 1 added after its review (AC-11e to AC-11h), chosen by the coordinator under Steffen's standing rule for decision cards. Slice 6 (values per object) added the same day, its direction and text approved by the coordinator under the same rule. On 2026-12-30 the coordinator chose, under the same rule, that a case can accept several checks (slice 6, AC-121 to AC-131), and that the agent's proposals and runs are connected to the chat (slice 7, AC-132 to AC-160); Steffen tapped neither. Slice 8 (AC-161 to AC-181) is Steffen's own requirement of 2026-12-30: the chat must also recognise and translate formulas that a person describes in words. Its details were written under the same rule, not tapped by him. Steffen chose the direction on 2026-12-29 (three decision cards): formulas only, Argus projects first, write this spec.

Builds on `2026-12-23-rule-formulas.md` ("the formula spec") and `2026-12-21-argus-projects.md`, both on `main`.

An Argus project gets a tab `Calculations`. An analyst writes a formula over the values the extraction read, for example
`[Renewable energy] / [Total energy use] * 100`, sees the result for every company while typing, and works on a single company where the
report differs. ARP calculates in a step of its own after the extraction, without a model. A calculated value fills a gap and never replaces a
printed one. The agent uses the same functions, but can only propose.

Prototype: https://claude.ai/artifact/CZx2jM9RTLHhhLtwegdTLq. Plan (German): https://claude.ai/artifact/YHZLAPba5CFZu6NZWQmmQM.
Where this spec differs from them, this spec wins; the differences are listed before the acceptance table.

## Goals

1. An analyst can define a calculated value for a project with a formula, without a code change.
2. Calculating is a step after the extraction. It repeats when an input changes and needs no model.
3. Every calculated value shows its inputs, each with run, page and value, and the formula version that made it.
4. A printed value always wins. Where both exist, the gap is shown.
5. An analyst can treat one company differently, with a reason and a second person's approval. The extracted value stays as it is.
6. A missing result says why.
7. The agent can read, run, explain and propose. It never releases or approves.
8. The extraction can be asked for an input the schema lacks.

## Non-goals

- Python or other code written by users for stored values.
- Calculations outside Argus projects, and calculated values of this step on the company page, in the company ledger, in company facts, in publishing or in what the Data Hub takes over. That is a later spec.
- Changing the eight computed fields of schemas (`ComputedFrom`), derived yes/no fields, the 20 key figures, or the Green Bonds calculation.
- A calculation that reads the result of another calculation. Steps and ways cover the known cases.
- `total`, `shares` or any sum over objects, and one result per object (see "Values per object"): a calculation gives one result per company and year.
- Estimates, currency conversion, values from outside the reports.
- Entering the ESG formulas into the ESG project (its field list is not decided yet) and any paid extraction run.
- The tab on a phone: like Setup and Workbench it says that it needs a computer screen.

## Words

- **Calculation**: belongs to one project and fills one **result field** of the project's main schema or of one add-on. It has the result field's name.
- **Way**: one formula of a calculation. A calculation has 1 to 5, in order.
- **Step**: a named line of a formula.
- **Cell**: the value a project shows for a company, field and year, as `cells_keeping_decided` in `arp/argus/ledger_grid.py` picks it. It is **settled** with status `approved`, `calculated` or `not_disclosed`, else **open**. A value that ARP accepted by itself and nobody decided is open too.
- **Printed value**: the cell of the result field, when it has a value.
- **Case**: what one company does differently in one year, for one calculation.
- **Result**: what a calculation gives for one company and year.

## The formula

The language is that of the formula spec, with the same parser, field names in brackets, units, limits (2,000 characters for one way, 50 deep) and tree. New:

| Part | Meaning |
|---|---|
| `Name = …` | a step. Every line but the last is one; the last line has no name and gives the result. Later lines read it as `[Name]` |
| `value_in([F], y)` | the value of F in the year y; y is any formula part that gives a number, such as `[Base year]` or `2019` |
| `shares([Parts], [Group], [Total])` | the share of each group in the total; only as the whole last line |

- Lines end with a line break; empty lines are skipped. A step name has 1 to 60 characters, without brackets, `=`, and quotes, and matches without regard to case. It must differ from the names of the fields and of the other steps.
- A calculation may read fields of the project's main schema and of its add-ons. A name found in both means the one in the result field's schema. Fields with `computed_from` can be read; date, text and yes/no fields cannot.
- Allowed functions: `year_before`, `sum_found`, `total`, `abs`, `value_in`, `shares`.
- `* 100` is written by the analyst: percentage fields hold 0 to 100, and ARP does not guess.
- Rules do not get the new parts. In a rule `value_in`, `shares` and a second line give the messages they give today.

Messages, besides those of the formula spec:

| Case | Message |
|---|---|
| empty | `Write a formula.` |
| comparison, `and`, `or`, `not`, `yes`, `about`, `falls`, `rises`, `found` | `A calculation needs a number, not yes or no.` |
| `answer` | `A calculation cannot ask the report.` |
| line before the last without a name | `Give every line but the last a name, for example Total = …` |
| last line with a name | `The last line gives the result. Write it without a name.` |
| name of a step taken | `“<X>” is already used. Choose another name.` |
| yes/no or text field | `<F> is not a number.` |
| the result field itself, in the result's own year | `A calculation cannot read its own result.` (`year_before` and `value_in` of it are refused too) |
| wrong use of the new functions | `Write value_in([Field], [Base year]).`, `Write shares([Parts], [Group], [Total]).` |
| `shares` elsewhere than as the whole last line | `shares(…) must be the whole last line.` |
| the result field is not a text field but the formula is `shares`, or the reverse | `Shares need a text field.`, `A number needs a number field.` |
| units of the result | `The result is in <u1>, not in <u2>.` with `%` and `no unit` as in the formula spec |

## How a result is made

The years are those in which any company of the project has a cell for at least one field the ways read. Every company gets a result for each of them:

1. **Values.** Each field read gives its cell of the year (or of the year asked with `value_in` and `year_before`). A cell without a value is missing. Only a whole number from 1900 to 2100 is a year; else the result is refused with `<n> is not a year.` A field with rows for segments is read with `total` or `shares` only; else `Several values for <F>.` Both read the same rows: those with a `segment:` basis for the company and year, from one run, the newest that has a settled row, else the newest; rejected rows are left out. One open row makes the input open.
2. **Units.** A value is converted with `base_unit` (`arp/normalise/value.py`); a unit it does not know stays as written and equals only itself. A cell with a value but no unit, whose field has a unit, refuses the result: `<F>: the value has no unit.` (not for percentage fields). The result is converted to the result field's unit. Without a unit on the result field, the result keeps the unit it has. A cell with `hidden_scale` refuses the result: `<F>: the report states a scale that its unit lacks.`
3. **Ways.** The first way that can be calculated without a missing input gives the result; a missing part of `sum_found` does not count as long as another part has a value (point 5 says when the result then waits). The next way is tried when an input is missing, also when the same way has a refused input. A way that is refused and lacks nothing ends the search. When no way works, the first refusal among them is shown. Without one, the reason names the inputs of the way that lacks the fewest, the first on a tie.
4. **Scope.** Two inputs whose `basis` is set and differs, or an input whose `basis` differs from the calculation's **scope** when that is set, need a look: `Check scope: <F1> is <basis1>, <F2> is <basis2>.` or `Check scope: <F> is <basis>, not <scope>.` Empty bases fit everything.
5. **Settled.** A result with an open input waits. An empty cell nobody confirmed, or a cell that does not exist, is open when it is a part of `sum_found`, since it could change the number. An input that only made an earlier way unusable does not count: it does not touch the number of the way used.

`shares`: a part's name is its basis without `segment:` and without a ` nace:…` at the end. `[Group]` is the calculation's own **group list**: a name and 2 to 60 choices, kept with the calculation and not in the schema.
Which part belongs to which choice is stored in the case. The denominator is the larger of the total and the sum of the parts. When the parts are more than 0.1 % of the total short of it, the rest is `Not in a segment`. When they differ from it by more than 1 %, the result needs a look:
`The parts add up to <n> % of <Total>.` A part without an answer needs a look too: `<n> parts have no <group>.` (`1 part has no <group>.`). A negative part refuses the result: `<part> is negative.` The value is a text, largest share first, ties by name, one decimal: `Energy trading 67.9 %, Power generation 32.1 %`.

Five states; the first that applies, from the top:

| State | Shown as | Value |
|---|---|---|
| `refused` | the message | none |
| `missing` | `Missing: <names>`, in formula order; other years as `<name> 2005` | none |
| `check` | the message of the first check: changed input (see "The single case"), scope, sum of the parts, unanswered parts | yes |
| `waiting` | `Waits for review of <names>` | yes |
| `calculated` | `Calculated`, or `Calculated, way <n>` when there are several ways | yes |

Only `calculated` counts as a value of the project. Division by zero and infinite numbers refuse with the messages of the formula spec.

## The step

A job kind `project_calculations` (params `project_id`) runs in the worker, calls no model and writes the results of all released calculations of the project. It starts:

- when an extraction run of the project (one with `project_id`, not a workbench run) ends as completed, also with failed companies;
- when a value of such a run gets its final review decision;
- when a calculation is released or removed, and when a case is approved or ended;
- with `Run calculations`.

The job is queued before the request that causes it answers. While one of the project waits, no second one is queued (partial unique index on `jobs` by `params->>'project_id'` for this kind and status `queued`); while one runs, one more may wait. The handler holds a Postgres advisory lock of the project, so two never write at once. A failed start of the job never fails the run or the decision.
`running` in the API is true while a job of the project is queued or running; `last_run_at` is the end of the last finished one.
The step writes a result only when it differs from the current one; the old row gets `replaced_at` and stays readable.

A stored result is **current** while every cell it read, the missing ones too, still has the same value, unit, basis, `hidden_scale` and settled or open status, and for `total` and `shares` the same rows with the same values from the same run. Results, CSV and data sets use only current results, so a changed input takes the value out at once, before the step has run again.

Removing a calculation ends its results. Its versions, cases and old results stay stored.

## Where calculated values appear

In `results`, `matrix`, `results.csv` and data sets a current result in state `calculated` stands where the result field's cell is absent or has no value, with status `calculated`. The rules for the year shown do not change: a year needs a printed value to be the default year (one exception from slice 6 on, see "Values per object").
In `matrix` and data sets such a value has `run_id` and `item_key` null and the new key `calculation` `{calculation_id, version, case_id}`; every other cell has `calculation` null. `ResultCell` gets the same key. In a data set `calculation` also has `inputs` (as in `Result` below), and its CSV gets a last column `calculation` only when it holds such a value: `version <n>` for a calculated value, empty for the others.
The project's standard report reads the same results and so shows calculated values. What the Data Hub takes over from a data set leaves out the values whose `calculation` is not null; values of `ComputedFrom` fields still arrive, as today.
In the panel of a calculated value, `Open the calculation` leads to the company's page in the tab.

## Versions and rights

- One draft per calculation. Saving a draft changes nothing else. `Release` makes it version 1, 2, …; a released version never changes. An analyst releases alone, as with the project's rules.
- Saving a draft, releasing and answering a suggestion send the calculation's `rev`, and each raises it by 1; the other writes send none. An old one is refused with 409 `Someone else changed this calculation. Load it again.`
- A draft with an error can be saved, not released: 422 with the first message.
- Stored formulas are trees that name fields by id, so renaming a field changes nothing. When a released formula reads a field its schema no longer has, every result is refused: `<name> is no longer in the schema.`
- Reading needs any signed-in role, every write `analyst`.

## The single case

A case holds, for one calculation, company and year:

- `values`: per input read (`<field id>`, or `<field id>@<year>` for another year) one of: another stored value (`{pick: {run_id, item_key}}`, one of the company's values for that field and year), an own value (`{own: number, source: text}` in the field's unit; `source`, 1 to 300 characters, says where it comes from), or `{leave_out: true}`, which makes the input missing;
- `parts`: part name -> a choice of the group list, `Not assigned`, or `Leave out`;
- `formula`: a formula for this company only, in place of all ways;
- `accepted`: the text of the check the analyst accepts (`Use it with this note`); a check with another text needs a look again. From slice 6 on it is a list, see "Several checks";
- `reason`: 1 to 500 characters, always required.

Own, picked and left-out inputs count as settled. Each `values` entry also stores what the cell showed when the case was saved. When that cell changes later, the result needs a look: `<F> changed after the case was approved.`

`parts` of a company count for its other years too, as long as such a year has no approved case with `parts`: the nearest earlier year with one, else the nearest later year.

States: `suggested` (by the agent), `proposed`, `approved`, `rejected`, `withdrawn`, `ended`. Saving gives `proposed`. Taking a suggestion makes it `proposed` with that person as author and withdraws an existing proposed one; discarding it makes it `rejected`. Until the approval the general result stays; the case shows its own result beside it. A second person approves or rejects (409 `Someone else has to decide this case.`); without sign-in, where one person approves everything (`approves_own`), the same person may.
The author withdraws. Approving ends the approved case before it. `Return to the general formula` ends an approved one; any analyst may. A company, year and calculation has at most one `proposed` (saving again withdraws the old one) and at most one `approved` case.

## Values per object

Slice 6. A field with an `object_type` (`arp/schemas/object_types.py`) has one row per object and year, such as each climate target, and one per
answer in its `distinguish`, such as Scope 2 by location and by market. Its rows have the basis `object:<type_id>:<slug>[:<key>=<answer>…]`. Up to slice 5 a formula
finds no value for such a field. From slice 6 on it reads exactly one row per field and year, or says why not.

Two settings of the calculation, new optional keys of `Body`:

- `figures`: `{key: answer}` for the keys of `DISTINGUISH` except `per`. Without an entry `level` is `group` and `net` is `gross`; the other keys have no default. An unknown key or answer: 422. An entry or default counts only for a field whose `distinguish` allows that answer; for any other field the key has no entry.
- `objects`: `{type_id: name}`, the object to read for every company, such as `CapEx` for the type `eu_taxonomy`. An unknown `type_id`: 422. When two schemas of the project have the same `type_id`, the name counts for both, and each is read on its own.

Rows with the same slug in their basis are one object. It is shown under the `object_name` of its newest run. A name means the object with a row whose `object_name` gives the same `slug_of(name, None, [])`, whatever slug its basis has.

A formula reads an object field in this order:

1. **Rows.** The object rows of the field for the company and year, without rejected ones. For one type and year they come from one run: the newest with a settled row of a field of that type the way reads, else the newest. An undated type (`dated` false) stands in the run's reporting year, as its rows do today. When no run has an object row of the field for the year, the field's cell counts, as for other fields: it says that nothing was found.
2. **Answers.** For each key the field distinguishes and that has an entry or a default, only rows with that answer stay. A row without an answer to the key stays only when no row of the same object, field and year has one. For `net` such a row counts as gross, and the result shows that assumption (`assumed` below). For every other key the field distinguishes, `timing` excepted and also without an entry, the result needs a look when that row is read: `<F>: the report does not say <key>.`
3. **Object.** All fields of one type are read from one object, also for `year_before` and `value_in`. It is the one the approved case names, else the one of `objects`, else the only one left after step 2 that has a value for every field of the type the way reads in the result's year. Several such objects refuse the result: `Several objects of <type name>: <names, sorted, with commas>. Choose one.` When no object has them all, the one that lacks the fewest counts, the first by name on a tie, and what it lacks is missing; if the way would still give a value (`sum_found`), a tie is refused with the same message. A case or `objects` naming an object the company lacks in that year makes the fields of the type missing; no other object is taken. A way that reads the type only in other years counts those years instead.
4. **One value.** When rows of the object still differ in a key without an entry, the result is refused: `<F> has values for <answers>. Choose one.` It names the answers of the first differing key in the order of `DISTINGUISH`, in that order, joined with commas and a last `and`; for `per` by name. A row without an answer to that key counts as another answer, named last as `not stated`. `per` can only be settled with `pick` in a case.

Ways, units, settled and open inputs then work as for any cell; only the row read counts as an input. The check `Check scope` ignores object rows.
The checks have this order: changed input, scope, unanswered key, sum of the parts, unanswered parts. For "current", a stored result watches all object rows of the fields it read, with run, basis, value, unit, `hidden_scale` and settled or open status.

- A field with an `object_type` cannot be a result field: 422 `<F> has one value per object. Choose a field with one value per company.` A printed value per object is used as the first way, for example way 1 `[Renewable share of energy]`, way 2 the formula over the amounts.
- `total([F])` and `shares` with an object field: `<F> has values per object. total and shares read segments only.`
- A case gets the key `objects` (`{type_id: name}`), which wins over the calculation's. Like `parts` it counts for the company's other years without an approved case that has `objects`. `pick` may name any stored row of the field for the company and year; it stands for the read whatever its object and answers. Reads that a case replaces with `values` take no part in steps 1 to 4. For such a read the entry stores all object rows of the field for the company and year, as for "current"; any change among them gives `<F> changed after the case was approved.`
- `Input` gets `object` (the name as printed, else null), `answers` (`{key: answer}` as the row states them, else `{}`) and `assumed` (`{"net": "gross"}` when a row without an answer was read as gross, else `{}`). `Result` gets `objects`: for each object type the way reads `{type_id, name, options: [names], chosen: name or null}`, else `[]`. In every state `options` has all objects with a row left after step 2, by name; `chosen` is the object read, null when none was. Stored results leave the new keys out when they are empty; the API fills them in.
- When today's rule gives the shown schema (main or add-on) no year, its default year is the newest year with a current `calculated` result for a field of that schema; a schema with object fields only would else show nothing. The same holds for `matrix` (`default_year` and `years`) and data sets.
- `companies_with_value` counts companies with a row that fits `figures`, in any year.
- Editor: under the scope `Which figures`, one choice per key the read fields distinguish, and `Which object`, a text field per object type with the names found in the project as suggestions. Both stand there only when the formula reads an object field.
- Case panel: an input shows object and answers in small text (`Alpha SE, group`), and an assumption as `Counted as gross: the report does not say.` In the company table the state then reads `Calculated, counted as gross`; the state itself and `reason` do not change. `Which object` lists the options of `objects`; the choice belongs to the case and needs a reason and an approval like every other.
- The agent's capabilities take and show the new keys.

### Several checks

Also slice 6, for every calculation, with or without object fields. A result can have several checks at once; until slice 5 a case accepts one, so a result with two stays in `check`.

- `accepted` is a list of up to 20 texts of up to 500 characters; more or longer: 422. Equal texts are merged, an empty list counts as nothing accepted. A request may still send a single text, which counts as a list of one; a stored case with a single text is read the same way, and the API always answers with the list.
- A result shows its first check that is not accepted, in the order above. When all are accepted, the next state counts: `waiting`, else `calculated`.
- So that no check hides behind another one, `Check scope` and `the report does not say <key>` give more than one check: the latter one per input and key, inputs in formula order, keys in the order of `DISTINGUISH`; the former one per input: with a scope, one for each input whose basis differs from it; without one, one for each input whose basis differs from that of the first input with a basis, `Check scope: <first> is <basis>, <F> is <basis>.` The texts and the first check shown stay as they are. A case approved before slice 6 that hid a further check goes to `check` at the next step, so its value leaves Results until someone accepts that check.
- `<F> changed after the case was approved.` is settled by saving the case again, since saving stores what the cells show then; it cannot be accepted: such a text in `accepted` is stored and answered, but never settles the check. The panel shows no `Use it with this note` for it; `Save for <company> only` is then enabled with the case unchanged, once a reason is given.
- Panel: `Use it with this note` accepts the check shown; the next one then stands there with its own button. Once something is changed, the check shown is that of the preview, and while the preview loads there is no button. Who can edit sees each accepted check as `Accepted: <text>` with an `Undo` of its own.
- The notice of a case keeps `The check “<text>” is accepted.`, one line per text, for proposed and approved cases.

### What stays

Extraction, rules, Review, Results and the storage of rows do not change. One object is the same thing here and in the check rules of the ESG preset (spec `esg-general-facts`): same type and slug. The two differ on purpose in an answer the report does not state: a check rule only looks for contradictions, so it compares such a row with every answer and has no defaults; a calculation gives a value, so it has to settle on one reading and shows it (`assumed`, or the state `check`).

## The agent

The same service functions, registered in the capability catalog as domain `argus`:

| Capability | Effect | Does |
|---|---|---|
| `list_calculations` | read | a project's calculations with formulas, counts and state |
| `explain_calculation` | read | one company's result: value, worked formula, inputs with page, or why there is none |
| `run_calculations` | run | starts the step |
| `propose_calculation` | propose | stores a formula as a suggestion for a new or an existing calculation; a formula with an error is refused with its message |
| `propose_calculation_case` | propose | stores a case in state `suggested` |

A suggestion never touches a person's draft and never counts. The tab shows it in a blue `Proposed` box with `Use it` and `Discard`: a formula becomes the draft at once (the button reads `Replace my draft` when there is one), a case becomes `proposed` with that person as its author.
`Write the formula` turns a sentence into a formula with the model step of `extraction/formula_draft.py`, extended by the new parts; its refusals keep their texts.

### In the chat

Slice 7. Until slice 5 nothing in the app calls the two proposals and the run: Ask ARP and MCP take only reads. Slice 7 connects them to Ask ARP, on the route `act` that prepares a change today (spec `agent-layer-parity`, "Changes in the chat"). As there, ARP only prepares: nothing is stored or started before the person presses the button. MCP stays read-only.

**Which project.** `TurnContext` gets the optional keys `project_id`, `calculation_id` and `year`. The Ask tab sends them on the pages of a project: `project_id` on each of them (not on the list of projects and `New project`), `calculation_id`, `company_id` and `year` as far as the address of the tab `Calculations` holds them. The label is the project's title once it is loaded, before that `Argus`; the kind is `Project`; its two suggestions are `Which calculations are still open?` and `Run the calculations`. ARP calculates within the project of the page: `list_calculations` and `explain_calculation` get `project_id` from the context, whatever the model wrote; `calculation`, `company` and `year` come from it when the model left them out. Without a project in the context the three changes and the two reads fail with `Open the project in Argus and ask there. ARP calculates within one project.`

**What the router model fills in** for `route` `act`, besides `commitment` and `next_step`:

| `capability` | `args` |
|---|---|
| `propose_calculation` | `calculation` (its name or the name of the field it fills), `text` (the formula as typed, or what to calculate in the person's words) |
| `propose_calculation_case` | `calculation`, `company`, `year`, `values` (list of `{field, year, number, unit, source, leave_out}`; `number` a JSON number, `unit` as typed with its scale word, such as `million MWh`; `year` only for another year), `formula`, `reason` |
| `run_calculations` | none |

The names are those of the capabilities, and the change runs through the same service functions. The prompt tells the model to take reason, source and numbers only from the person's words and to leave out what the person did not say.

- **Formula.** A `text` with a `[` is a formula; exactly this text stands on the card and is stored. Any other `text` goes to `Write the formula`, the same model step as in the editor (from slice 8 on to the step of "Described in words"). An error in the formula or a refusal of that step ends the turn with its message.
- **Case.** It starts from the company's approved case of that year, as the panel does, and adds what was asked; an input the approved case changes and a new formula no longer reads is dropped. In the chat a case can take an own value, leave an input out, or use a formula for this company only (typed with field names in brackets; from slice 8 on also in words). Another stored value, the parts and accepting a check stay in the panel.
- An own value is converted into the field's unit with the units the formulas know; without a unit it is in the field's unit. `number` has to equal a number in the question, read in English or in German notation (`12,000` or `12.000`), else ARP would store a number the person never gave.
- What is missing is asked for, one thing at a time, in this order; the turn ends `failed` with the text, and the person asks again:

| Missing or wrong | Text |
|---|---|
| the calculation (from slice 8 on only for a typed formula or a case) | `Say which calculation you mean.` |
| `calculation` names no calculation and no field; no such company; a case without a released formula | the texts of the capabilities |
| the company | `Say which company you mean.` |
| the year | the default year of the tab is taken and shown |
| neither a value nor a formula | `Say what is different for <company>: a value of its own, an input to leave out, or a formula.` |
| a `field` in `values` that is unknown or that the case's formula (its own, else the released one) does not read | `<calculation> does not read “<field as given>”.` |
| neither a `number` nor `leave_out`, or the number is not in the question | `Write the value of <F> as a number, for example 12,000.` |
| the unit does not fit | `<unit> does not fit <F>, which is in <field's unit>.` |
| the source of an own value | `Say where the value of <F> comes from, for example the report and its page.` |
| the reason | `Say why <company> is different.` |
| run: no calculation has a released formula | `This project has no released formula to run yet.` |
| anything else asked for, such as releasing or approving, with a project in the context | `ARP can suggest a formula or a case and run the calculations. Release and approve in the tab Calculations.` |

A viewer gets the text of today: `Your role can read but not change records.`

**The card** is that of a prepared change (`proposal` of the turn), with `kind` `approval` for today's changes and `suggestion` or `run` for these:

| | Formula | Case | Run |
|---|---|---|---|
| Title | `Suggest a formula` | `Suggest a case` | `Run the calculations` |
| Subject | `<project>: <calculation>` | `<project>: <calculation>, <company>, <year>` | `<project>` |
| Rows (`changes`) | `Formula`: now the released ways, one per line, or none; new the formula | one row per thing the case holds, named by the field (with ` <year>` for another year) or `Formula for <company>`: now the cell's value or the released ways; new the own value, `Left out`, or for a picked value that value; a row `Source of <field>` after each own value; one row per part the approved case assigns, with its choice; a row `Accepted check` with the text of a check it accepts; then `Result`: now the company's stored current result, or `No result yet`, new the one with the case; then `Reason` | `Released calculations`: their number |
| Question | `Save this suggestion?` and `Nothing is saved yet. It changes no result until a person takes it in the tab Calculations.` | the same | `Run them now?` and `Nothing has started yet.` |
| Button | `Save suggestion` | `Save suggestion` | `Run calculations` |
| Afterwards | `Saved as a suggestion.` with the link `Open in Calculations` to the calculation | the same, to the company's page and year | `The calculations are running.`, or `A run is already waiting.` when none was queued, both with the link to the list |

Values stand as in the table of the tab; a result that is not `calculated` shows its state's reason in place of the value.

- The button calls `POST /api/agent/turns/{turn_id}/propose`, as today. It checks the role again and works once per turn: a second call answers the same turn and stores or starts nothing. `state` is then `SAVED` for a suggestion, `STARTED` for a run that was queued and `ALREADY_WAITING` for one that was not, and `link` holds the address of the link; before that both are null. When the project has changed so that the suggestion no longer fits, the call answers with the error of the calculation's API, and the card keeps its button.
- The Steps of the turn read `Prepared a suggestion` or `Prepared a run`, with `Nothing is saved yet` or `Nothing has started yet`, and after the button the text of the row "Afterwards".
- A formula for a field without a calculation creates the calculation only with the button.
- A new suggestion replaces the calculation's stored one, as the capability does today.
- The Ask tab of the panel shows the short form of today with `Review the change`; it reads `Nothing is changed yet.` before, and the text of the row "Afterwards" after.
- A chat with such a card waits for its asker (`waiting` in the list of chats) until the button was pressed. Such a change never appears in the Inbox: a formula is taken in the tab, a case is taken there and then approved as before.
- The audit trail of such a turn lists the rows of the card. In place of today's sentence and state (`not sent for approval`) it says one of these; the name of the person who pressed is stored with the proposal:

| | English | German |
|---|---|---|
| before | `ARP prepared this. Nothing was stored or started.` | `ARP hat das vorbereitet. Es wurde nichts gespeichert oder gestartet.` |
| `SAVED` | `ARP prepared this. It was stored as a suggestion when <name> pressed the button.` | `ARP hat das vorbereitet. Es wurde als Vorschlag gespeichert, als <name> den Knopf drückte.` |
| `STARTED` | `ARP prepared this. The run was started when <name> pressed the button.` | `ARP hat das vorbereitet. Der Lauf wurde gestartet, als <name> den Knopf drückte.` |
| `ALREADY_WAITING` | `ARP prepared this. A run was already waiting when <name> pressed the button.` | `ARP hat das vorbereitet. Ein Lauf wartete schon, als <name> den Knopf drückte.` |

#### Described in words

Slice 8. A person can describe what they want to know without a formula, without exact names and without naming a calculation, in German or English: `How green is the energy Beta uses?`, `Wie viel des Umsatzes kommt aus erneuerbarer Energie?`. ARP recognises that as a calculation, translates it into a formula of the project's inputs and says how it understood the words; the person checks that on the card before saving. Slice 7 does this only for a sentence about a calculation the person names.

**Recognising.** With a project in the context the router's user prompt also gets the line `Number fields of the open project:` with up to 100 names. Its system prompt says for a project:

- a measure that a calculation of the project gives (`What is the renewable share of Beta?`, also in other words) is the read `explain_calculation`;
- a measure of companies that no calculation gives and that number fields of the project could give, or a message that says how something is to be calculated, is `act` with `propose_calculation`, not `code` and not `query_companies`, also when it is a question. `text` is the person's words, `calculation` only what the person named;
- a message that corrects the last card (`use revenue instead`) is `propose_calculation` too, with the whole description, put together from the chat, as `text`.

**Translating.** A `text` without `[` goes to a new model step instead of `Write the formula` (which stays as it is for the editor), and so does the `formula` of a case without `[`. Its output model is `CalculationWords`:

| Key | Type | Holds |
|---|---|---|
| `target` | text or null | name of the calculation or number field the result belongs to; null when none fits |
| `new_field` | `{name, unit, description}` or null; `unit` may be null | the field to add when `target` is null |
| `formula` | text, default empty | the formula, field names in `[ ]` |
| `reading` | list of `{words, meaning}`, default empty | the person's words, and what they stand for: the bare name of one input, or arithmetic such as `divided by 2` |
| `unclear` | `{words, fields}` or null | words that fit 2 to 4 inputs equally well, with the names of these |
| `missing` | list of texts, default empty | the person's words that no input stands for, such as `per year` when no field holds the target year |
| `left_out` | list of texts, default empty | the person's words that are no part of a number, such as the comparison `more than 20 %` |

It gets the person's words, the project's calculations by name, every number field with unit, description and `<n> of <companies>` with a value, and the released formula of the calculation meant. A calculation the person named, or that of a case, is the target, whatever the model answers; the calculation of the page is only a hint in the prompt. A name that no calculation and no number field of the project has is no error when the formula is in words (`Add a value called Pay gap: …`): it goes into the prompt as the name the person wants, and a `new_field` gets this name.

ARP checks the answer without a model, in this order; the first failure runs the step once more with its text, and the first failure of the second answer ends the turn with it. So there are at most two calls. "The chat" means the person's own messages of this chat, compared without regard to case and white space; numbers are read in English or German notation, as for a case's own value.

| Check | Text |
|---|---|
| each text in `missing` and `left_out`, and `unclear.words`, stands in the chat; `unclear.fields` are number fields of the project; without `missing` and `unclear` there is a `formula`, and a `target` that names a calculation of the project or a field that can get one, or a complete `new_field` | `ARP could not translate this. Describe it differently, or type the formula.` |
| with `missing` or `unclear` the checks end here | |
| the formula has no error | the parser's message |
| each number in the formula is 1 or 100, or stands in the chat (years too), or is one of 2 to 12, 0.25, 0.5, 0.75, 1,000, 1,000,000, 1,000,000,000 and stands in the `meaning` of a `reading` entry whose `words` stand in the chat, such as `“average” = divided by 2` or `“tausend” = times 1,000` | `Name the number for this calculation. ARP does not choose one.` |
| no `reading` entry names an input that the formula does not read | `ARP could not translate this. Describe it differently, or type the formula.` |

Then `reading` entries whose `words` do not stand in the chat are left out, and each input the formula reads without an entry gets the line `<input>, added by ARP`.

What the person sees: `missing` ends the turn with `This project has no input for “<words>”. Add it in the tab Calculations, then ask again.` (several: `“<a>”, “<b>”`); ARP never takes a similar input in silence. Else `unclear` gives the choice of today (`choice` of the turn, `error` `Which one do you mean by “<words>”? <names, with commas>`); picking a name asks again with it. The Ask tab shows that text with the link `Choose in the chat`. Else the card.

**The card** is that of `Suggest a formula` with these rows, in this order:

- `Formula`;
- `Understood as`: one line per entry, `“<words>” = <meaning>`, then the lines of inputs added by ARP;
- `Not in the formula`, only with `left_out`: `“<words>”`, one per line;
- `Gives`: `<n> of <companies> companies in <default year>`, counted as in `Works for`, and when a company has a `calculated` result, `, for example <company> <value>` for the first by name. Without a default year: `No values yet`.

When `target` is null the card has the `kind` `new_field`: title `Suggest a new calculated value`, subject `<project>: <name>`, a first row `New field` with `<name>, <unit>` or `<name>, no unit`, the question `Add the field and save this suggestion?` with `Nothing is saved yet. The next extraction also looks for this value in the reports.`, and the button `Add field and save`. The button adds the field to the project's main schema as the dialog `Add a field` does, as a percentage for the unit `%`, else as a number, then creates the calculation with the suggestion. `state` is `SAVED`, and the text afterwards, in the chat, the Ask tab and the Steps, is `Field added, saved as a suggestion.` The audit trail then says `ARP prepared this. The field was added and the formula stored as a suggestion when <name> pressed the button.`, German `ARP hat das vorbereitet. Das Feld wurde angelegt und die Formel als Vorschlag gespeichert, als <name> den Knopf drückte.` A `new_field` whose name the schema has, already or by the time of the button, is that field; so pressing again after an error halfway adds no second field.

In a case the row `Understood as` stands under `Formula for <company>`, with `Not in the formula` below it; a case never adds a field and has no `Gives`. Everything else is as in slice 7.

**Quality.** `backend/tests/golden/calculation_words.jsonl` has 24 descriptions with the expected formula or outcome, for a fixture project in which each number field has values for at least two companies: at least 10 in German; 4 with a missing input, 3 unclear, 2 that need a number nobody gave, 3 corrections, 2 for a stored result, 2 for one company's own formula. A formula is right when it gives the same result as the expected one for every company, and the expected one is `calculated` for at least two. `arp agent calculation-words --cases <file> --min-pass 21` runs them through `POST /api/agent/turns`, prints which passed and exits 1 below the minimum, or when a case with a missing input or a number nobody gave got a card. It is not part of CI. While there is no model budget, Claude answers these calls in the exact role of the model: from the system prompt and prompt of each call alone, without the expected outcome; the answers enter as stand-in lists for `TurnRouting` and `CalculationWords` and go through the app's whole process. The PR then says `answered by Claude`: that shows that prompts and process work, not how the Gemini model behaves.

## The tab

`Calculations` stands between `Review` and `Results`. Addresses: `#/argus/projects/<id>/calculations[/<calculation id>[/<company id>]][?year=<y>]`. Look and texts follow the prototype and `DESIGN.md`.

- **List**: `Calculated value`, `Calculated` (`<n> of <companies>`), `Open`, `Version`; the line `Run after the extraction and again whenever an input changes. No model is used.`; the time of the last step; `Run calculations` and `New calculation`. `Open` counts for the default year: `<n> to check`, else `<n> wait for review`, else `<n> without inputs`, else `None`. The default year is that of Results; without one, the newest year with a result.
- **New calculation**: choose a result field that is a number or text field without a calculation, or `Add a field`.
- **Editor**: `Say it in your own words`, the ways (`Formula`, or `Way 1`, `Way 2, used when way 1 lacks an input`), `Add another way`, `Insert a field`, `What a formula can do`, scope and group list, the inputs with coverage (`<name> (<n> of <companies>)`), `Save draft`, `Discard changes`, `Release`. Under each way its error or `Works for <n> of <companies> companies.`
- **Companies**: `Company`, `Calculated`, `Printed`, `Gap`, `State`, for the chosen year. While a draft differs from the release, `was <value>` stands under a value that changes. The table follows the typing after a pause of 400 ms and stores nothing. The gap is calculated minus printed in the field's unit, 2 decimals; not for texts. Values show one decimal, amounts of 1,000 and more none.
- **Case panel** (right, 340 px): the value, the worked formula, the inputs with document, page, `Change` (another stored value, own value, leave out) and `Undo`, the parts with their choice, `Another formula for this company only`, `Without your change: <value>`, the reason and `Save for <company> only`. A proposed case shows `Approve`, `Reject` or, for its author, `Take back`.
- An open input reads `Not reviewed yet` with a link `Review` to `#/argus/review/<run id>/<item key>`. Today that page knows only the list of open reviews and opens its first row for any other key. Slice 3 changes that: an item that is not in the list, such as a value ARP accepted by itself, is loaded by its key (`get_item` already serves it), and another value never opens in its place.
- An unknown field name offers `Add it to the extraction`. The dialog `Add a field` asks for name, type (number, amount, percentage, text), unit, a description for the model, and the main schema or an add-on. It releases the next version of the project's own schema, as saving rules does. The extraction reads the field from the next run on, and only what is printed.
- A viewer sees everything without the buttons that write.

## API

Under `/api/argus/projects/{project_id}`. Errors as in the projects API: 404, 409, 422 with `detail`.

| Call | Body and answer |
|---|---|
| `GET /calculations` | `{year, last_run_at, running, calculations: [{calculation_id, field_id, addon_id, name, unit, released_version, has_draft, has_suggestion, counts}]}`; `counts` has a number for each of the five states |
| `POST /calculations` | `{field_id, addon_id}` -> 201 the calculation; a second one for the field: 409 `<F> already has a calculation.`; a computed field: 422 `<F> is already calculated in the extraction.` |
| `GET /calculations/{id}` | `{calculation_id, rev, name, unit, released: Body or null, draft: Body or null, suggestion: Body or null, versions: [{version, body, released_by, released_at}], years: [number], inputs: [{field_id, name, companies_with_value}]}`, `inputs` for the draft, else the release; `Body` is `{ways: [text], scope, group: {name, choices} or null}`. `POST /calculations`, `PUT …/draft`, `release` and `suggestion` answer the same |
| `PUT /calculations/{id}/draft` | `{rev, body}`; `body` null discards the draft |
| `POST /calculations/{id}/try` | `{body, year, case: {company_id, body} or null}` -> `{errors: [message and span, or null, per way], works_for: [n per way], rows: [Result]}`; stores nothing |
| `POST /calculations/{id}/release` | `{rev}` -> the calculation; without a draft 409 `There is no draft to release.` |
| `DELETE /calculations/{id}` | 204 |
| `POST /calculations/{id}/suggestion` | `{rev, take: true or false}` |
| `POST /calculations/{id}/formula-draft` | `{text}` -> `{ways: [text]}` |
| `GET /calculations/{id}/results?year=` | `{year, rows: [Result]}`, the stored current results |
| `POST /calculations/{id}/cases` | `{company_id, year, body, reason}` -> 201 `Case` |
| `GET /calculations/{id}/cases?company_id=&year=` | `{cases: [Case]}`, newest first |
| `POST /calculations/{id}/cases/{case_id}/decision` | `{decision: approve, reject, withdraw, end, take or discard, note}` -> `Case` |
| `POST /calculations/run` | 202 `{queued: true or false}`; false when one already waits |
| `POST /schema/fields` | `{addon_id, name, data_type, unit, description}` -> 201 `{field_id, schema_ref}`; a name the schema has: 409 `The schema already has a field “<name>”.` |

`Result`: `{company_id, year, state, value, unit, parts, reason, way, worked, inputs, printed, gap, case_id, open_case, released_value}`. `parts` is a list of `{name, share}` for `shares`, else null. `inputs` is a list of `{field_id, name, year, part, value, unit, status, origin, run_id, item_key}` with `origin` `read`, `pick`, `own` or `left_out`; the document and page come from the run and item, as for any cell.
`Case`: `{case_id, company_id, year, state, author, reason, body, note, decided_by, result}`; `result` is the `Result` the case gives by itself, and `body` is `{values, parts, formula, accepted}` as in "The single case", unused keys left out.
`worked` is the formula with the base-unit numbers in place of the names, commas for thousands, at most 4 decimals, `×` and `÷`; typed numbers stay as typed. The last line ends with ` = <result>` in base units. When the result field's unit has another scale, both units are named and the field's value follows: `3,000,000 × 2 = 6,000,000 EUR = 6 EUR million`; for `shares` it is null.

## Code and storage

- `arp/core/rule_formula/` gets the steps, `value_in`, `shares` and a numeric evaluation beside `run_rule`. It keeps knowing nothing about schemas or projects, so other areas can use it later.
- `arp/domains/argus/calculations/`: `model.py`, `store.py`, `solve.py` (cells and cases to results; pure), `step.py` (the job), `cases.py`, `agent.py`. Router `arp/api/routers/argus_calculations.py`.
- The job is started through a hook in `arp/platform/hooks.py`, registered in `wire()`, so extraction and review do not import the domain.
- Migration `0054_calculations.py` (or the next free number), idempotent, with `arp_count_changes` for each new table and the index on `jobs`: `calculations` (`rev`, `draft`, `suggestion`, `released_version`, `removed_at`; one per project and field while not removed), `calculation_versions` (insert-only), `calculation_cases` (partial unique indexes for one `proposed` and one `approved`), `calculation_results` (inputs as JSON; partial unique index for the current row per calculation, company and year).
- Slice 7: reading the model's `args`, the card and the button's action live in `arp/domains/argus/calculations/` behind `arp.domains.argus.public`; the router `arp/api/routers/agent.py` calls them, so `arp.agent` does not import the domain.
- Settings: none.

## Slices

| Slice | Content | Risk |
|---|---|---|
| 1 | Language: steps, `value_in`, `shares`, numeric evaluation, `solve.py`, check against the hand-read trial values | normal |
| 2 | Tables, API without cases, step, triggers, values in Results, CSV and data sets | high (migration) |
| 3 | Tab: list, editor, table, `Write the formula`, `Add a field` | normal |
| 4 | Cases: API and panel, `parts` | normal |
| 5 | Agent capabilities and suggestions | normal |
| 6 | Values per object: `figures`, `objects`, in the engine, API, editor, case panel and capabilities; several accepted checks in a case | normal |
| 7 | The agent's proposals and runs in Ask ARP, see "In the chat" | normal |
| 8 | Calculations described in words, see "Described in words" | normal |

One PR per slice, in the order 1 to 5, 7, 8, 6: the chat is small and needs nothing of slice 6. What slice 6 adds to a case (`figures`, `objects`, several checks) is set in the tab, not in the chat; a case suggested in the chat keeps it from the approved case. After slice 4 an analyst can do everything. Slice 2 creates all four tables, so slices 4 to 8 need no migration.

## Differences from the prototype and the plan

1. The plan moved the eight fixed formulas of schemas into the new language. They stay where they are: existing schemas depend on them, and the new language can express most of them (AC-10). `actual_reduction_pct` and `path_gap_pct` need the year of the result, which must be typed as a number; `all_found` gives yes or no and cannot be written.
2. The plan stored results as company observations with a new source kind. Here they stay in the project (non-goals), which is what "Argus projects first" needs.
3. The plan's sixth step is split: adding fields is in slice 3, the check against the trial values in slice 1, entering the ESG formulas waits for the field list.
4. The prototype calculates in the browser, has no saved drafts, no years, no other stored value, no leaving out, and approves with one person. It fills industries in advance; the app asks for each part.

## Acceptance

Unless a row says otherwise: the app as `backend/scripts/e2e_stack.sh up` starts it, with model stand-ins, role `approver` without sign-in (one person approves everything), 1440 × 960.
`P` is a project added for the test with companies `Alpha`, `Beta`, `Gamma` and an own schema with the numbers `Renewable energy`, `Fossil energy`, `Nuclear energy`, `Unverified grid power`, `Total energy use`, `Grid power` (MWh), `Target emissions` (t), `Base year` (no unit),
the amounts `Total revenue`, `Segment revenue` (EUR), the percentages `Renewable share`, `Emissions change`, and the text `Revenue by industry`. Its runs are stored by the test and every value is approved unless said otherwise. Values, all for 2025 unless a year is given:

- Alpha: Renewable 2,073,773; Fossil 2,622,126; Nuclear 8,044; Unverified 17,270; no Total energy use; printed `Renewable share` 43.9.
- Beta: Renewable 1,260,860; Total energy use 5,263,457; Total revenue 17,628 EUR million; Segment revenue: Offshore 1,083, Onshore 2,638, Flexible 1,185, Phaseout 754, Trading 11,965 EUR million.
- Gamma: Target emissions 145,868,723 (2005) and 45,935,629 (2025); no Base year; no energy values.

`W1` is `[Renewable energy] / [Total energy use] * 100`. `W2` is two lines: `All energy = [Renewable energy] + [Fossil energy] + [Nuclear energy] + [Unverified grid power]` and `[Renewable energy] / [All energy] * 100`.
`E` is `([Target emissions] / value_in([Target emissions], [Base year]) - 1) * 100` for `Emissions change`. `S` is `shares([Segment revenue], [Industry], [Total revenue])` for `Revenue by industry`, group list `Industry` with `Energy trading`, `Power generation`.
"Try" is `POST …/try` for 2025. Numbers match within 0.001. "After the step" means: once `GET /calculations` says `running` false after the action.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 2 | calculation for `Renewable share` | try `W1` | Beta: `state` `calculated`, `value` 23.955, `way` 1, `worked` `1,260,860 ÷ 5,263,457 × 100 = 23.955` | holdout |
| AC-2 | 2 | as AC-1 | try `W1` | Alpha: `state` `missing`, `reason` `Missing: Total energy use`, `value` null | holdout |
| AC-3 | 2 | as AC-1 | try `W1`, `W2` | Alpha: `value` 43.9246, `way` 2, `printed` 43.9, `gap` 0.02; Beta: `way` 1 | holdout |
| AC-4 | 2 | as AC-1 | try `W1`, `W2` | `works_for` is `[1, 1]`; Gamma's `reason` is `Missing: Renewable energy, Total energy use` | holdout |
| AC-5 | 2 | calculation for `Emissions change` | try `E` with `2005` in place of `[Base year]`, then `E` | Gamma: `value` -68.509; then `missing`, `Missing: Base year` | holdout |
| AC-6 | 2 | as AC-5 | try `value_in([Target emissions], 20.5)` / `[Target emissions]` as one formula | Gamma: `refused`, `20.5 is not a year.` | holdout |
| AC-7 | 2 | as AC-1 | try each text of the section "The formula" that the table of messages names: empty; `[Renewable energy] > 1`; `answer("x?")`; `W2` with a first line without a name; one line `A = 1`; two steps named `A`; `value_in([Base year])`; `1 + shares([Segment revenue], [Industry], [Total revenue])`; `[Revenue by industry] * 2`; `year_before([Renewable share])` | the message of that table for each | holdout |
| AC-8 | 2 | as AC-1 | try `[Renewable energy]` | `errors[0].message` is `The result is in MWh, not in %.` | holdout |
| AC-9 | 2 | Beta's Total energy use stored as 5,263.457 GWh | try `W1` | Beta: `value` 23.955 | holdout |
| AC-10 | 1 | the numeric examples of the seven number formulas of `ComputedFrom` in the tests on `main` | each formula written in the language, for `actual_reduction_pct` and `path_gap_pct` with the year typed in, and evaluated | the same number as `arp/extraction/computed.py`, within 1e-9 of it | unit |
| AC-11 | 1 | `backend/tests/fixtures/calculation_trial.json`, which the builder of slice 1 makes from `eingaben.csv`, `zuordnung.csv` and `ergebnisse.csv` in the project files (`esg-data/berechnung/`): company, field, part, value, unit, year, expected result; no report texts | each of the 28 calculations is made with a formula of the language | the 26 values of the trial within 0.05; the 2 refused ones (`segro 55`, `aep 14`) give no value | unit |
| AC-11b | 1 | the 7 check calculations of the same fixture (`Kontrolle`) | each is made with a formula | 43.9, 24.0, 15.9, 92.3, 48.2, -11.2 and 55.5, each within 0.05 | unit |
| AC-11c | 2 | as AC-1 | try `total([Segment revenue]) / [Total revenue] * 100` | Beta: 99.983 | holdout |
| AC-11d | 2 | as AC-1, no other row of Fossil energy than Alpha's | try `sum_found([Renewable energy], [Fossil energy]) / [Total energy use] * 100`, then a second way `1` | Beta: 23.955 with `way` 1; `state` `waiting`, `Waits for review of Fossil energy`, since nobody has read it | holdout |
| AC-11e | 1 | a value 5 without a unit for a field in MWh | `[F] * 1` is calculated | `refused`, `<F>: the value has no unit.` | unit |
| AC-11f | 1 | way 1 has a refused and a missing input; way 2 can be calculated, then lacks an input too | the ways are calculated | way 2's value; then `refused` with way 1's message | unit |
| AC-11g | 1 | `sum_found([A], [B])` with an approved A, and B empty and undecided, then without any cell, then confirmed as not disclosed | it is calculated | the value of A each time; `waiting`, `Waits for review of B`; the same; `calculated` | unit |
| AC-11h | 1 | a result field in EUR million, `[F]` 3 EUR million | `[F] * 2`, then `[F] * 0.00025` | `worked` `3,000,000 × 2 = 6,000,000 EUR = 6 EUR million`; then it contains `× 0.00025` | unit |
| AC-12 | 2 | calculation for `Revenue by industry` with `S`; no case | try | Beta: `state` `check`, `reason` `5 parts have no Industry.`, `value` `Not assigned 100.0 %` | holdout |
| AC-13 | 4 | as AC-12, released | approve a case with Trading as `Energy trading` and the other four as `Power generation`; after the step | Beta's stored result: `calculated`, `Energy trading 67.9 %, Power generation 32.1 %` | holdout |
| AC-14 | 4 | as AC-13 with Total revenue 21,460 and exactly four parts: Offshore 11,194, Onshore 5,250, Flexible 5,652, Trading 2,700, all assigned | the step runs | `state` `check`, `The parts add up to 115.5 % of Total revenue.`; the shares add up to 100 | holdout |
| AC-15 | 4 | as AC-13 with Total revenue 20,000 | the step runs | `parts` contains `Not in a segment` with 11.875; `state` `check` | holdout |
| AC-16 | 2 | a segment value -5 | try `S` | `refused`, `<part> is negative.` with the part's name | holdout |
| AC-17 | 2 | Beta's Renewable energy has the basis `location-based`, Total energy use `market-based` | try `W1` | `state` `check`, `Check scope: Renewable energy is location-based, Total energy use is market-based.` | holdout |
| AC-18 | 2 | Beta's Total energy use is 0 | try `W1` | `refused`, `Division by zero.` | holdout |
| AC-19 | 2 | Beta's Total energy use is not decided | release `W1`; after the step | stored result `waiting`, `Waits for review of Total energy use`, `value` 23.955; Results shows no value for Beta | holdout |
| AC-19b | 2 | as AC-19, but ARP accepted Total energy use by itself and nobody decided it | release `W1`; after the step | the same as AC-19 | holdout |
| AC-19c | 3 | as AC-19b, with another value of the same run still open | open Beta in the tab, `Review` at Total energy use, approve it there; after the step reload Results | the page shows Beta's Total energy use; afterwards Results shows Beta's calculated value | holdout |
| AC-20 | 2 | as AC-19 | approve that value in Review; no other action | after the step the result is `calculated`, and `GET …/results` has 23.955 with status `calculated` for Beta | holdout |
| AC-21 | 2 | `W1`, `W2` released | `GET …/results` | Alpha's `Renewable share` is the printed 43.9 with status `approved` | holdout |
| AC-22 | 2 | `W1` released, Beta calculated | store a newer run with a printed, approved `Renewable share` 24 for Beta | `GET …/results` shows 24, `approved`; the calculation shows `printed` 24, `gap` -0.05 | holdout |
| AC-23 | 2 | `W1` released, Beta calculated, the worker stopped | correct Beta's Total energy use to 5,000,000 | `GET …/results` has no value for Beta | unit |
| AC-23b | 4 | AC-13's result, the worker stopped | correct the value of the part Trading | `GET …/results` has no value for Beta | unit |
| AC-24 | 2 | as AC-23 with the worker | the step has run | Beta has 25.2172, `calculated`; the old row has `replaced_at` set | holdout |
| AC-25 | 2 | `W1` released, nothing changed | `POST /calculations/run` twice in a row; after the step | 202 both times; the number of rows in `calculation_results` is the same as before | holdout |
| AC-26 | 2 | `W1` released | an extraction run of `P` (stand-in model) ends | after the step `last_run_at` is later than the end of the run | holdout |
| AC-27 | 2 | as AC-26 | the step's model calls in the trace tables | none | unit |
| AC-28 | 2 | Beta calculated | `GET …/results.csv` | Beta's row holds 23.95… and `%` in the columns of `Renewable share` | holdout |
| AC-29 | 2 | Beta calculated | create a data set for 2025, read it and its CSV | Beta's value has `status` `calculated`, `run_id` null, `calculation.version` 1 and two entries in `calculation.inputs`; the CSV's last column is `calculation` with `version 1` in Beta's row | holdout |
| AC-29b | 2 | the data set of AC-29, with a value of a `ComputedFrom` field too | hand it to the Data Hub | the approved values and that computed value arrive, Beta's value from the calculation does not | unit |
| AC-29c | 2 | Beta calculated | make the project's standard report | it shows Beta's value as calculated | unit |
| AC-30 | 2 | a data set exists with Beta's calculated value | release another formula; after the step | the data set is unchanged | holdout |
| AC-31 | 2 | version 1 released | save a draft, then release it | after saving, Results is unchanged; after the release `released_version` is 2, and `versions` still holds version 1 with its formula | holdout |
| AC-32 | 2 | two people loaded rev 1 | both save a draft | the second gets 409 `Someone else changed this calculation. Load it again.` | holdout |
| AC-33 | 2 | a draft with `[Total enrgy]` | save, then release | 200; then 422 `No field “Total enrgy” in this schema.` | holdout |
| AC-34 | 2 | a calculation for `Renewable share` | create another for the same field | 409 `Renewable share already has a calculation.` | holdout |
| AC-35 | 2 | `W1` released | rename `Total energy use` to `Energy used` in the project's schema | the formula reads `[Renewable energy] / [Energy used] * 100`; Beta's value stays | unit |
| AC-36 | 2 | `W1` released, Beta calculated | `DELETE` the calculation; after the step | 204; Results shows no value for Beta; a new calculation for the field can be created | holdout |
| AC-37 | 2 | role `viewer` | `GET /calculations`; `POST /calculations` | 200; 403 | unit |
| AC-38 | 2 | `W1` released in `P` and a second project with the same schema and companies | the step has run for `P` | the second project's results have no calculated value | holdout |
| AC-39 | 4 | `E` released | save a case for Gamma with own value 2005 for `Base year`, source and reason | the case is `proposed` with its own result -68.509; Gamma's stored result stays `missing` | holdout |
| AC-40 | 4 | as AC-39 | approve it; after the step | Gamma's result is `calculated`, -68.509, with `case_id`; the cell of `Base year` in `matrix` is unchanged | holdout |
| AC-41 | 4 | as AC-39 | save the case without a reason; with an own value without a source | 422 both times | holdout |
| AC-42 | 4 | sign-in on; the case was saved by analyst 1 | analyst 1 approves; analyst 2 approves | 409 `Someone else has to decide this case.`; 200 | unit |
| AC-43 | 4 | as AC-40 | end the case; after the step | Gamma's result is `missing` again | holdout |
| AC-44 | 4 | an approved case for Beta with an own value for Total energy use | a newer run stores another approved Total energy use; after the step | `check`, `Total energy use changed after the case was approved.` | holdout |
| AC-45 | 4 | Alpha, `sum_found([Renewable energy], [Nuclear energy]) / [Fossil energy] * 100` | an approved case leaves out Nuclear energy; after the step | `value` 79.0875; the input has `origin` `left_out` | holdout |
| AC-46 | 4 | for Beta's Total energy use an older run with 5,000,000 and a newer one with 5,263,457, both approved | an approved case picks the older run's value; after the step | `value` 25.2172; the input has `origin` `pick` and the older run's `run_id` | holdout |
| AC-47 | 4 | AC-17's inputs, released | an approved case accepts that check; then the basis of an input changes to `gross` in a newer approved run | `calculated`; then `check` with the new text | holdout |
| AC-48 | 4 | AC-13's case for 2025; the same parts and total stored for 2024 | the step runs | 2024 is `calculated` with the same shares | holdout |
| AC-49 | 4 | an approved case for Beta with its own formula `[Renewable energy] / ([Renewable energy] + [Total energy use]) * 100` | the step runs | 19.3255, whatever the released ways are | holdout |
| AC-50 | 3 | `P` without calculations, open Results | `Calculations`, `New calculation`, `Renewable share`, type `W1`, `Release`; wait; open `Results`; reload | while typing, Beta shows `24.0 %` and Alpha `Missing: Total energy use`; after the release `Released, version 1`; Results shows Beta 23.95… marked as calculated, also after the reload | holdout |
| AC-51 | 3 | the editor of AC-50 | type `[Hydro power]`, choose `Add it to the extraction`, fill in a unit and a description, confirm, `Save draft`; reload | the error `No field “Hydro power” in this schema.` is gone, the input reads `Hydro power (0 of 3)`, both also after the reload; the project's schema has the field, its version rose by 1 | holdout |
| AC-52 | 3 | a released `W1` | add `W2` as `Way 2`, do not save | Alpha shows `43.9 %` with `was empty`; after a reload the draft is gone | holdout |
| AC-53 | 3 | the stand-in model answers with a valid formula | write a sentence, `Write the formula`, `Use it` | the formula stands in a blue `Proposed` box first and in the way after `Use it`; nothing is released | holdout |
| AC-54 | 4 | `E` released, the page of Gamma | enter 2005 with a source, a reason, `Save for Gamma only`, `Approve`; reload | `Own case, waits for approval`, then `Own case, approved` and `-68.5 %`, also after the reload | holdout |
| AC-54b | 4 | AC-12's calculation released, the page of Beta | choose `Energy trading` for Trading and `Power generation` for the other four, a reason, save, `Approve`; reload | `Energy trading 67.9 %`, `Power generation 32.1 %` and `Own case, approved` | holdout |
| AC-54c | 4 | AC-17's inputs, `W1` released, the page of Beta | `Use it with this note`, a reason, save, `Approve`; reload | `24.0 %`, `Own case, approved`; the amber note is gone | holdout |
| AC-54d | 4 | AC-46's runs, the page of Beta | `Change` at Total energy use, choose 5,000,000, a reason, save, `Approve`; reload | `24.0 %` before, `25.2 %` after | holdout |
| AC-55 | 3 | list, editor and company table with 50 companies with long names, dark and light | look at them at 1440 × 960 | as `DESIGN.md`: nothing overlaps or is cut, no sideways scroll of the page, long tables scroll inside; amber only where a person must act | evaluator |
| AC-56 | 4 | case panel with 12 parts, an own value and a check, dark and light | look at it at 1440 × 960 | as AC-55; the panel is 340 px wide | evaluator |
| AC-57 | 3 | a phone, 390 × 844 | open the tab's address | `Calculations needs a computer screen.` with a link to the overview | holdout |
| AC-58 | 5 | `W1` released | `explain_calculation` for Alpha and Beta through `POST /api/mcp` | Alpha: `Missing: Total energy use`; Beta: 23.955, the worked formula and two inputs with page | holdout |
| AC-59 | 5 | a person's draft exists | the agent calls `propose_calculation` for the same field | the draft and the released version are unchanged; `has_suggestion` is true | unit |
| AC-60 | 5 | as AC-59 | the agent proposes `[Hydro power] * 2` | refused with `No field “Hydro power” in this schema.`; nothing is stored | unit |
| AC-61 | 5 | the agent proposed a case for Gamma | the step runs; then a person takes it and a person approves it | the result stays `missing`; then `calculated` | unit |
| AC-61b | 5 | `W1` released, no draft, a formula suggested with `propose_calculation` (not through MCP, which only reads) | open the calculation, `Use it`; reload | the blue `Proposed` box is gone, the formula stands in the way, `Draft of version 2`; the released version is unchanged | unit |
| AC-62 | 5 | the capability catalog | list the capabilities of domain `argus` that contain `calculation` | exactly the five of the table, with their effects; none releases or approves | unit |

Slice 6. `Q` is a project added for the test with the companies `Alpha`, `Beta`, `Gamma` and an own schema. Object types: `Energy use` (`energy`, dated) with `Energy total` and `Energy renewable` (MWh, `level` group or segment);
`Emissions` (`emissions`, dated) with `Scope 2` (t, `level` group or segment, `s2` location or market); `Climate target` (`target`, undated) with `Base level` and `Current level` (t, `net` gross or net); `Taxonomy figure` (`taxonomy`, dated) with `Aligned amount` and `Total amount` (EUR).
Fields with one value per company: `Green share`, `Target change`, `Aligned share` (percentages), `Scope 2 used` (t). All rows are approved and for 2025, the reporting year of the run, unless said otherwise:

- Alpha: object `Alpha SE`, `level` group: Energy total 400, Energy renewable 100; Scope 2 location 50, market 20. Object `Power`, `level` segment: Energy total 300, Energy renewable 90. Taxonomy: `Turnover` 10 of 100, `CapEx` 30 of 120.
- Beta: targets `Scope 1 and 2 target 2030` with Base level 200, Current level 160, and `Scope 3 target 2030` with 1,000 and 900.
- Gamma: target `A` with only Base level 100, target `B` with only Current level 50.

`G` is `[Energy renewable] / [Energy total] * 100` for `Green share`, `T` is `([Current level] / [Base level] - 1) * 100` for `Target change`, `X` is `[Aligned amount] / [Total amount] * 100` for `Aligned share`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-90 | 6 | `Q` | try `G` | Alpha: `calculated`, `value` 25; both inputs have `object` `Alpha SE` and `answers` `{"level": "group"}` | holdout |
| AC-91 | 6 | `Q` | try `G` with `figures` `{"level": "segment"}` | Alpha: 30, both inputs with `object` `Power` | holdout |
| AC-92 | 6 | `Q`, calculation for `Scope 2 used` | try `[Scope 2]`; then with `figures` `{"s2": "market"}` | Alpha: `refused`, `Scope 2 has values for location and market. Choose one.`; then `calculated`, 20 | holdout |
| AC-93 | 6 | Alpha's group row of Energy total has no answer for `level` | try `G` | Alpha: 25, `check`, `Energy total: the report does not say level.` | holdout |
| AC-94 | 6 | the rows of Beta's `Scope 1 and 2 target 2030` have no answer for `net`; `Scope 3 target 2030` is left out | try `T` | Beta: `calculated`, -20; both inputs have `answers` `{}` and `assumed` `{"net": "gross"}` | holdout |
| AC-94b | 6 | as AC-94, `T` released | open Beta in the tab | both inputs show `Counted as gross: the report does not say.`; the table shows `Calculated, counted as gross` | holdout |
| AC-95 | 6 | `Q` | try `T` | Beta: `refused`, `Several objects of Climate target: Scope 1 and 2 target 2030, Scope 3 target 2030. Choose one.`; `objects[0].options` has both names, `chosen` null | holdout |
| AC-96 | 6 | `Q` | try `T` | Gamma: `missing`, `Missing: Current level`; `objects[0]` has `options` `["A", "B"]` and `chosen` `A` | holdout |
| AC-97 | 6 | `Q` | try `X`; then with `objects` `{"taxonomy": "CapEx"}` | Alpha: `refused`, `Several objects of Taxonomy figure: CapEx, Turnover. Choose one.`; then 25 | holdout |
| AC-98 | 6 | `T` released | approve a case for Beta with `objects` `{"target": "Scope 1 and 2 target 2030"}` and a reason; after the step | the stored result for 2025 is `calculated`, -20, with `case_id`; before the approval it was `refused` | holdout |
| AC-99 | 6 | a 2024 run with Alpha SE, group: Energy total 500, and `Power`, segment: 350 | try `([Energy total] / year_before([Energy total]) - 1) * 100` for `Green share` | Alpha, 2025: -20 | holdout |
| AC-100 | 6 | a newer run with Alpha SE, group: only Energy total 800, approved | try `G` | Alpha: `missing`, `Missing: Energy renewable`; values of two runs are never combined in one year | holdout |
| AC-101 | 6 | `G` released, Alpha calculated, the worker stopped | correct Alpha SE's Energy total to 200 in Review | `GET …/results` has no value for Alpha; after a start of the worker and the step 50 | unit |
| AC-102 | 6 | Alpha's group row of Energy total is not decided | try `G` | Alpha: `waiting`, `Waits for review of Energy total`; the open or settled state of the row of `Power` changes nothing | holdout |
| AC-103 | 6 | `Q` | `POST /calculations` for `Energy total` | 422 `Energy total has one value per object. Choose a field with one value per company.`; `New calculation` does not offer it | holdout |
| AC-104 | 6 | `Q` | try `total([Energy total])` | the error `Energy total has values per object. total and shares read segments only.` | holdout |
| AC-105 | 6 | `Q` | try with `figures` `{"level": "planet"}` | 422; nothing is stored | holdout |
| AC-106 | 6 | the editor for `Scope 2 used` | type `[Scope 2]`, choose `market` under `Which figures`, `Release`; wait; open `Results`; reload | Alpha shows the message of AC-92, then `20.0 t`; Results shows Alpha's 20 as calculated, also after the reload | holdout |
| AC-107 | 6 | `T` released, the page of Beta | choose `Scope 1 and 2 target 2030` under `Which object`, a reason, save, `Approve`; reload | `-20.0 %` and `Own case, approved` | holdout |
| AC-108 | 6 | editor with `Which figures` and `Which object`, case panel with 8 objects with long names, dark and light | look at them at 1440 × 960 | as AC-55 | evaluator |
| AC-109 | 6 | project `P` with stored results, made before slice 6 | the step runs with slice 6 | no row in `calculation_results` is written or replaced; Results is unchanged | unit |
| AC-110 | 6 | the basis of Beta's `Scope 1 and 2 target 2030` has the slug `ghg-target`, its `object_name` stays | try `T` with `objects` `{"target": "Scope 1 and 2 target 2030"}` | Beta: `calculated`, -20 | holdout |
| AC-111 | 6 | a field `Bond amount` (EUR) whose `level` allows only `bond` and `portfolio`, with one row, `level` bond, 7, for Alpha | try `[Bond amount]` for a field in EUR | Alpha: `calculated`, 7 | holdout |
| AC-112 | 6 | Alpha has no object `CapEx`, only `Turnover` | try `X` with `objects` `{"taxonomy": "CapEx"}` | `missing`, `Missing: Aligned amount, Total amount` | holdout |
| AC-113 | 6 | Alpha has one group row of Scope 2, 50, without an answer for `s2` | try `[Scope 2]` for `Scope 2 used` | 50, `check`, `Scope 2: the report does not say s2.` | holdout |
| AC-113b | 6 | Alpha has two group rows of Scope 2: `s2` location 50, and 20 without an answer | try `[Scope 2]` for `Scope 2 used` | `refused`, `Scope 2 has values for location and not stated. Choose one.` | holdout |
| AC-114 | 6 | `Q` | try `T` for Beta with a case whose `values` pick 200 and 160 of `Scope 1 and 2 target 2030`, without `objects` | `calculated`, -20, both inputs with `origin` `pick` | holdout |
| AC-114b | 6 | AC-114's case approved | a newer run stores another approved Current level for one of Beta's targets; after the step | `check`, `Current level changed after the case was approved.` | holdout |
| AC-115 | 6 | `Q` | try `sum_found([Base level], [Current level])` for `Scope 2 used` | Gamma: `refused`, `Several objects of Climate target: A, B. Choose one.` | holdout |
| AC-116 | 6 | AC-98's approved case; a run for 2024 with the same two targets and values | the step runs | Beta's result for 2024 is `calculated`, -20 | holdout |
| AC-117 | 6 | `Q` has no row or cell of a field with one value per company; `G` released | after the step `GET …/results` without a year | `year` 2025, Alpha's `Green share` 25 | holdout |
| AC-118 | 6 | `Q` | try with `objects` `{"planet": "X"}` | 422 | holdout |
| AC-119 | 6 | `Q`, a draft `G`; then the draft with `figures` `{"level": "segment"}`; Gamma has one group row of Energy total | `GET /calculations/{id}` | `companies_with_value` of Energy total is 2, then 1 | holdout |
| AC-120 | 6 | `T` with AC-98's `objects` as a case | the agent calls `propose_calculation_case`; `explain_calculation` after a person took and approved it | the case is `suggested` with `objects`; the explanation names the object of both inputs | unit |
| AC-121 | 6 | AC-14's inputs, all four parts assigned, the calculation's scope `statutory`, Total revenue with the basis `proportionate` | the approved case accepts `Check scope: Total revenue is proportionate, not statutory.`; the step runs | `check`, `The parts add up to 115.5 % of Total revenue.` | holdout |
| AC-122 | 6 | as AC-121 | a new approved case with Trading as `Energy trading`, the other three as `Power generation` accepts both texts as a list; the step runs | `calculated`, `Power generation 89.1 %, Energy trading 10.9 %`; `body.accepted` in `GET …/cases` is the list of both | holdout |
| AC-123 | 6 | as AC-121 | save a case with `accepted` as a single text, not a list | 201; `body.accepted` is a list of that text | holdout |
| AC-124 | 6 | a case approved before slice 6, stored with a single text; its result has only that check | the step runs with slice 6 | its result is `calculated` as before, and no row in `calculation_results` is written | unit |
| AC-124b | 6 | a case approved before slice 6 that accepts the first text of AC-125, with AC-125's formula and inputs | the step runs with slice 6 | `check` with the second text of AC-125 | unit |
| AC-125 | 6 | Beta: Renewable energy with the basis `location-based`, Total energy use `market-based`, Total revenue `gross` | try `[Renewable energy] / [Total energy use] * 100 + 0 * [Total revenue] / [Total revenue]` with a case that accepts `Check scope: Renewable energy is location-based, Total energy use is market-based.` | `check`, `Check scope: Renewable energy is location-based, Total revenue is gross.` | holdout |
| AC-126 | 6 | AC-14's values, scope and basis as in AC-121, released, no case, the page of Beta | assign the four parts as in AC-122, `Use it with this note` twice, a reason, save, `Approve`; after the step reload | after the first click the panel shows the sum's check; after the reload the panel has both `Accepted: …` lines, `Own case, approved` and no amber note | holdout |
| AC-127 | 6 | AC-126 after its two clicks, before saving | `Undo` at the scope's check | the scope's check stands there again with its button; the other `Accepted: …` line stays | holdout |
| AC-128 | 6 | AC-44's result, the page of Beta | the panel; a reason, save, `Approve`; after the step reload | first `Total energy use changed after the case was approved.` without `Use it with this note`; then `Own case, approved` and no amber note | holdout |
| AC-129 | 6 | AC-44's result | approve a new case with the same own value whose `accepted` holds that text; then another approved Total energy use in a newer run; after the step | 201; then `check` with that text | holdout |
| AC-130 | 6 | an object field that lacks an answer for `level` and `s2` | a case accepts `<F>: the report does not say level.` | `check`, `<F>: the report does not say s2.` | unit |
| AC-131 | 6 | as AC-121 | save a case with 21 different texts in `accepted` | 422 | holdout |
| AC-132 | 7 | `W1` released; the tab `Calculations` of P open, Ask tab | ask; the router model answers `act`, `propose_calculation`, `calculation` `Renewable share`, `text` `[Renewable energy] / [Total energy use] * 50`; open the chat | the card `Suggest a formula`, `P: Renewable share`, now `[Renewable energy] / [Total energy use] * 100`, new with `* 50`, `Save suggestion`; `has_suggestion` is false | holdout |
| AC-133 | 7 | AC-132's card | `Save suggestion`, then `Open in Calculations` | `Saved as a suggestion.`; the calculation opens with the blue `Proposed` box and the new formula; `released_version` is still 1 | holdout |
| AC-134 | 7 | AC-132's turn | `POST …/propose` twice, with `Discard` of the suggestion in between | both answer 200 with `state` `SAVED` and the same `link`; after the second `has_suggestion` is false | holdout |
| AC-135 | 7 | context with `project_id` P | the model answers `propose_calculation` with `calculation` `Renewable share` and `text` `[Hydro power] * 2` | `failed`, `No field “Hydro power” in this schema.`, no `proposal` | holdout |
| AC-136 | 7 | as AC-135; superseded by AC-161 once slice 8 is built | the same with `text` `the renewable part of all energy`, and the model step of `Write the formula` answers `W1` | the card's new formula is `W1`; the step was called once; for AC-132's `text` it is not called | unit |
| AC-137 | 7 | `W1` released, after the step; question `For Gamma use 100 MWh renewable and 400 MWh total energy use for 2025, both from the annual report, page 12, because the table was not read` | the model answers `propose_calculation_case` with both values, sources and the reason | the card `Suggest a case`, `P: Renewable share, Gamma, 2025`; `Renewable energy` new `100.0 MWh`, `Total energy use` new `400.0 MWh`, each with its source; `Result` now `Missing: Renewable energy, Total energy use`, new `25.0 %`; the reason; `GET …/cases` is empty | holdout |
| AC-138 | 7 | AC-137's card | `Save suggestion`; `Open in Calculations`; `Use it`; `Approve`; the step runs | after the save the case is `suggested` and Gamma's result `missing`; after the step `calculated`, 25 | holdout |
| AC-139 | 7 | as AC-137, but the question names no number for total energy use while the model gives `number` 400 | ask | `failed`, `Write the value of Total energy use as a number, for example 12,000.` | holdout |
| AC-140 | 7 | as AC-137 | the question says `0,4 GWh` and the model gives `number` 0.4, `unit` `GWh`; then `unit` `EUR` | first the card shows `400.0 MWh`; then `failed`, `EUR does not fit Total energy use, which is in MWh.` | holdout |
| AC-141 | 7 | as AC-137 | the model leaves out the source of total energy use; then the reason; then the company, with none in the context | `failed` with `Say where the value of Total energy use comes from, for example the report and its page.`; `Say why Gamma is different.`; `Say which company you mean.` | holdout |
| AC-142 | 7 | Beta has an approved case that leaves out Renewable energy in 2025 | the model proposes 6,000,000 MWh for Total energy use, typed in the question | the card has a row for both inputs; the saved case holds both | unit |
| AC-143 | 7 | `W1` released, a changed input, no step waiting | the model answers `run_calculations`; then the button | first the card `Run the calculations` with `Released calculations` 1 and an unchanged `last_run_at`; then `state` `STARTED`, and after the step a newer `last_run_at` | holdout |
| AC-144 | 7 | P without a released formula; context without a project | the model answers `run_calculations` in both | `This project has no released formula to run yet.`; `Open the project in Argus and ask there. ARP calculates within one project.` | holdout |
| AC-145 | 7 | a second project Q; context `project_id` P | the model answers `read`, `list_calculations` with `project_id` Q | the result holds P's calculations | holdout |
| AC-146 | 7 | the addresses of P's Overview, of the tab with a calculation, a company and `?year=2024`, of the list of projects | the Ask tab sends a question | the context holds `project_id`; `project_id`, `calculation_id`, `company_id`, `year` 2024; no `project_id` | unit |
| AC-147 | 7 | role viewer; then AC-132's turn of an analyst who has become viewer | ask as in AC-132; `POST …/propose` | `failed`, `Your role can read but not change records.`; 403, nothing stored | unit |
| AC-148 | 7 | AC-132's turn, before and after its button | the list of chats, the Inbox, the audit trail | `waiting`, then `done`; no entry in the Inbox; `ARP prepared this. Nothing was stored or started.`, then `ARP prepared this. It was stored as a suggestion when <name> pressed the button.` | unit |
| AC-152 | 7 | each case of the table of missing or wrong things that no other row names; `W1` released, Beta, context with `project_id` P | ask | `failed` with exactly its text, no `proposal`; nothing stored | unit |
| AC-153 | 7 | as AC-137, the model leaves out `year`, no year in the context | ask | the card names the tab's default year, 2025 | unit |
| AC-154 | 7 | a card for a formula that reads `Fossil energy`; then the field is removed from the schema | the button | 422 with `No field “Fossil energy” in this schema.`; nothing stored; the card shows the text and keeps its button | unit |
| AC-155 | 7 | `Emissions change` has no calculation | the model proposes `E` for it; then the button | after the card `GET …/calculations` does not list it; after the button it does, with `has_suggestion` true and no released version | holdout |
| AC-156 | 7 | AC-143's card; a run of the project waits | the button; reload the chat | `state` `ALREADY_WAITING`; `A run is already waiting.`, also after the reload; no second job waits | unit |
| AC-157 | 7 | the Steps of AC-132's and AC-143's turns | before and after the button | the texts of "In the chat"; no empty step | unit |
| AC-158 | 7 | Beta's approved case has a picked value and accepts a check | propose an own value for the other input | the card has a row for the picked value and `Accepted check`; `Result` now is Beta's stored result with that case | unit |
| AC-160 | 7 | Beta's approved case leaves out Renewable energy | propose the formula `[Total energy use] / [Total energy use] * 100` for Beta, with a reason | no row for Renewable energy on the card; the saved case holds only the formula | unit |
| AC-149 | 7 | the three cards before and after the button, a formula of three lines, a company name of 50 characters, in the chat and in the Ask tab, dark and light | look at them at 1440 × 960 | as AC-55 | evaluator |
| AC-161 | 8 | context with `project_id` P, no `calculation_id`; `Renewable share` has no calculation | ask `How green is the energy Beta uses?`; the router model answers `propose_calculation` with this `text`; `CalculationWords` is `target` `Renewable share`, `formula` `W1`, `reading` `green` = `Renewable energy`, `the energy Beta uses` = `Total energy use` | the card `Suggest a formula`, `P: Renewable share`; `Formula` new `W1`; `Understood as` `“green” = Renewable energy` and `“the energy Beta uses” = Total energy use`; `Gives` `1 of 3 companies in 2025, for example Beta 24.0 %`; `GET …/calculations` is empty | holdout |
| AC-162 | 8 | AC-161's card | `Save suggestion`, `Open in Calculations` | the calculation `Renewable share` with the blue `Proposed` box and `W1` | holdout |
| AC-163 | 8 | as AC-161, question `How much water per head does Beta use?` | the step answers `missing` `["water per head"]` and also `W1` with its `target` | one call; `failed`, `This project has no input for “water per head”. Add it in the tab Calculations, then ask again.`, no `proposal` | holdout |
| AC-164 | 8 | as AC-161, question `What share of the energy is renewable?` | the step answers `unclear` `the energy` with `Total energy use`, `Grid power`; pick `Grid power` in the chat | `failed`, `error` `Which one do you mean by “the energy”? Total energy use, Grid power`, `choice` `{typed: "the energy", names: ["Total energy use", "Grid power"]}`; the next question is `What share of Grid power is renewable?` | holdout |
| AC-165 | 8 | as AC-161 | the step always answers `[Renewable energy] / [Total energy use] * 80`; the same with `Take 80 as the factor.` added to the question | two calls, `failed`, `Name the number for this calculation. ARP does not choose one.`; then the card after one call | holdout |
| AC-166 | 8 | as AC-161 | the step always answers `[Hydro power] * 2`; then first that, next AC-161's answer | `failed`, `No field “Hydro power” in this schema.`; then the card with `W1`; two calls each time | holdout |
| AC-167 | 8 | as AC-161 | the step's `reading` is `green` = `Renewable energy` and `solar roofs` = `on top` | `Understood as` is `“green” = Renewable energy` and `Total energy use, added by ARP` | holdout |
| AC-168 | 8 | as AC-161, question `Which part of the energy is fossil?`; the step answers `target` null, `new_field` `{name: "Fossil share", unit: "%", description: "Fossil energy as a share of total energy use."}`, `formula` `[Fossil energy] / [Total energy use] * 100` | the card; its button; reload the chat | `Suggest a new calculated value`, `P: Fossil share`, `New field` `Fossil share, %`, `Gives` `0 of 3 companies in 2025`, schema unchanged; then `state` `SAVED`, the main schema has the percentage field, `GET …/calculations` lists it with `has_suggestion` true; after the reload `Field added, saved as a suggestion.` | holdout |
| AC-169 | 8 | AC-168's card; storing the suggestion fails once after the field was added | the button twice | first an error and the card with its button; then `SAVED`, one field `Fossil share`, one calculation | unit |
| AC-170 | 8 | AC-165's second turn, then `use fossil energy instead` in the same chat | the router answers with the whole description, the step with a formula that holds 80 | a second card with 80; the first one stays as it was | unit |
| AC-171 | 8 | `W1` released, question `For Beta calculate renewable as a share of grid power for 2025, because it buys only from the grid`; the router answers a case with `formula` `renewable as a share of grid power` and `reason` `it buys only from the grid`; the step answers `[Renewable energy] / [Grid power] * 100` with a `reading` for both words and `target` `Emissions change` | ask | the card `Suggest a case` for `Renewable share`; the row `Formula for Beta`, under it `Understood as` with `“renewable” = Renewable energy` and `“grid power” = Grid power`; the step's prompt holds `W1` | unit |
| AC-172 | 8 | a typed formula without a calculation in args and context; then the page of `Emissions change` and AC-161's question and answers | ask | `Say which calculation you mean.`; then the card for `Renewable share` | unit |
| AC-173 | 8 | `W1` released for `Renewable share`; context with and without a project | build the user prompt of the router; the prompt of the step for P | with: the lines `Calculations of the open project:` and `Number fields of the open project:`; without: neither; the step's prompt has each number field of P with unit, description and coverage | unit |
| AC-174 | 8 | as AC-161, `target` `Renewable share`, question `average of renewable energy and fossil energy, per cent of the total`; `formula` `([Renewable energy] + [Fossil energy]) / 2 / [Total energy use] * 100`, `reading` with `average` = `divided by 2`; then the same without this entry | ask | the card with the line `“average” = divided by 2`; then two calls and `Name the number for this calculation. ARP does not choose one.` | unit |
| AC-175 | 8 | an answer without `target`, `new_field`, `missing` and `unclear`; one whose `missing` words are not in the chat; one whose `reading` names `Grid power`, which `W1` does not read | ask, the step always answers the same | each time two calls and `ARP could not translate this. Describe it differently, or type the formula.` | unit |
| AC-176 | 8 | question `Does more than 20 % of Beta's energy come from renewables?`, `W1` with `left_out` `["more than 20 %"]` | ask | the card with the row `Not in the formula`, `“more than 20 %”` | unit |
| AC-177 | 8 | the 24 descriptions | `arp agent calculation-words --cases tests/golden/calculation_words.jsonl --min-pass 21` | exits 0; the PR names who answered the calls | golden |
| AC-180 | 8 | question `Add a value called Fossil share: which part of the energy is fossil?`; the router answers `calculation` `Fossil share` and the words as `text`; the step answers AC-168's formula with `new_field` `Fossil part` | ask | the card `Suggest a new calculated value` with `New field` `Fossil share, %`; the step's prompt holds `Fossil share` | unit |
| AC-181 | 8 | as AC-161, question ends with `mal tausend`; `W1` with `* 1000` and `reading` `tausend` = `times 1,000`; then the same without this entry | ask | the card with the line `“tausend” = times 1,000`; then `Name the number for this calculation. ARP does not choose one.` | unit |
| AC-178 | 8 | the cards of AC-161 and AC-168 before and after the button, AC-164's choice, four lines of 100 characters in `Understood as`, in the chat and in the Ask tab, dark and light | look at them at 1440 × 960 | as AC-55; in the Ask tab the short forms, and `Choose in the chat` for the choice | evaluator |

State rules, in the new model `backend/tests/state_models/test_calculations.py`:

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-70 | 2 | any | any sequence of actions | `C1: a printed value of the result field is never replaced by a calculated one` | unit |
| AC-71 | 2 | any | any sequence | `C2: Results never shows a calculated value of this step whose inputs differ from the project's cells, or whose inputs are open and not replaced by the approved case` | unit |
| AC-72 | 2 | any | any sequence | `C3: a released version never changes, and version numbers rise by 1` | unit |
| AC-73 | 2 | any | any sequence | `C4: a project has at most one waiting calculation job, and two never write at once` | unit |
| AC-74 | 4 | any | any sequence | `C5: a case that is not approved never changes a stored result` | unit |
| AC-75 | 4 | any | any sequence | `C6: a company, year and calculation has at most one proposed and one approved case` | unit |
| AC-76 | 4 | any | any sequence | `C7: a rejected, withdrawn or ended case never changes its state again` | unit |
| AC-77 | 4 | sign-in on | any sequence | `C8: nobody approves a case of their own` | unit |
| AC-159 | 7 | the model `backend/tests/state_models/test_agent_turns.py`, with asking and pressing the button as new actions | any sequence | `T3: a prepared suggestion or run is stored or started at most once, and never before its button` | unit |

Must not change:

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-80 | 1 | the shared fixture `backend/tests/fixtures/rule_formulas.json` | the tests of both twins | pass with the fixture unchanged | unit |
| AC-81 | 1 | a rule | check `[Scope 1] + 2`, `value_in([Scope 1], 2020) > 1`, `shares([Scope 1], [Scope 1], [Scope 1]) > 1` | the first gives `This gives a number. Compare it with something, for example <= 100.`, the others `“value_in” is not a function. Field names stand in [ ].` and the same for `shares` | holdout |
| AC-82 | 2 | a project without calculations | `results`, `results.csv`, a data set's CSV | the CSV files are the same bytes as before; the JSON differs only by `calculation` null | holdout |
| AC-83 | 2 | a schema with a `ComputedFrom` field | an extraction run, then a corrected input | the value is computed in the run; after the correction Results shows the old value with status `unreviewed`, and a new data set leaves it out, as today | holdout |
| AC-84 | 2 | the hook raises an error | a run ends; a review decision is saved | both succeed | unit |
| AC-85 | 3 | the other tabs of a project | open each | their order and addresses are unchanged apart from the new tab | holdout |
| AC-150 | 7 | an open engagement with a company | a commitment and a next step asked for in the chat, sent and approved | card, Inbox and audit trail as before slice 7 | unit |
| AC-151 | 7 | the MCP tools | list them | the calculations' two reads, neither proposal nor the run | unit |
| AC-179 | 8 | the editor's `Say it in your own words`; a typed formula in the chat | use them | the calls and answers are those of slice 7; no call for `CalculationWords` | unit |
