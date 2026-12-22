# Schema Workbench, variant A

Status: approved by Steffen on 2026-12-22 (decision card)

Design Studio gets one screen for extraction schemas. An analyst finds a schema, reads and edits its fields and rules,
starts a new one in four ways, tests it on a few reports and an approver releases it. It replaces the pages `Definitions`,
`Extraction Schemas` and `Plan Indicators`.

Prototype: https://claude.ai/artifact/6naWgGBN9F59YvDTcHhf67, boards `A-*` (37). Every board is a state to build. The
company names' answers and the schema `Green capex plan` on the boards are examples, not data. Where this spec and a board
differ, this spec wins; the main differences are listed at the end.

## Goals

1. Find a schema in a fixed window with five visible rows, never an endless list.
2. Read and edit fields, with released versions never changing.
3. Start a schema from a description, a document, the Reference Library or a copy.
4. Write rules in four kinds. Each rule applies during or after extraction.
5. Test a draft on a few companies and see each answer and each rule, then release it.
6. One workbench. Old addresses lead to it.

## Non-goals

- Removing `Frameworks` or `Rules & Scoring`, the old Barriers and Plan pages, and any change to the Reference Library page except its links to the workbench.
- Deleting data or endpoints. The screens `Extraction Schemas` and `Plan Indicators` go; their API and stored data stay.
- Real model runs. All tests use model stand-ins.
- A page head or scrollbar style of its own: `components/ScreenHead.tsx`, `.page-sub` and `styles/scroll.css` (PR 908).

## Words

- **Draft / released / read-only**: as `state` in `GET /api/extraction/schemas/overview`. A schema is a draft when its latest
  version is not released. Read-only is only `sch_transition_rulebook`.
- **Used version**: a version that at least one run names in `params.schema_version` (a test is a run too).
- **Type names** shown: `number` Number, `currency_amount` Amount, `percentage` Percent, `boolean` Yes or no, `string` Text,
  `enum` Choice, `date` Date. An empty unit shows `—`.
- **Workspace names** shown: `Argus` is Argus View, `R&D Lab` is Theme Lab, `Transition` is Design Studio.

## Screen

Route `#/transition/workbench`, with `/new`, `/<schema id>`, and `/<schema id>/rules`, `/test`, `/release`, `/versions` below it.
Schema ids are URL-encoded. An unknown id shows `No schema <id>.` and a link `Show all schemas`. The page head shows only
`Schema Workbench`.

- **Look.** No boxes around content: no border, no shadow and no filled background around the schema window, the fields, the
  details, the rules or the results. Only hairlines, spacing and the highlight of the chosen row. Inputs, buttons and keyword
  tags keep their frames.
- **Top row.** Search `Find a schema`, button `New schema` (analysts and approvers).
- **Schema window.** Full width, columns `Schema`, `Used in`, `Fields`, `State`. Exactly five rows are visible; more scroll
  inside with a fixed table head. Fewer than five rows leave the space empty, so nothing below moves. Order as the overview
  endpoint. The chosen row is highlighted and scrolled into view. Below 760 px wide, `Used in` and `Fields` are hidden.
- **Search** keeps the rows whose schema name or one of whose field names contains the text, ignoring case. For this each row of the overview endpoint gains `field_names: [str]`. No match:
  `No schema named “<text>”`, `Check the spelling, or build a new schema.`, buttons `New schema` and `Show all schemas`.
- **Below the window.** The chosen schema on the left, details on the right; under 1000 px one below the other. Without a
  schema in the address the first schema is chosen, never the row of an unopened draft. Choosing a row sets the address, so Back and reload work.
- **Schema head.** Name, then `v<n> · <state> · <k> fields · used in <workspaces>` for a released or read-only schema and
  `v<n> · draft · <k> fields` for a draft (`1 field`). Buttons: released `Edit`, `Rules`, `Test`, `Versions and use`; draft `Add field`,
  `Rules`, `Test`, `Release`, `Versions and use`; read-only `Rules`, `Versions and use`. Viewers see no `Edit`, `Add field`, `Test` or
  `Release`. Then the description.
- **Field table** `Field`, `Type`, `Unit`, scrolling in its place. Clicking a field shows on the right: Type, Unit, What it
  asks, Extraction instructions, Seed keywords, Section headings, Document type, Technical id; for a field drafted from a
  document also `Source` with page and quote. Empty values show `—`.

### Editing (slice 1)

- The editor has Field name, Type, Unit, What it asks, Extraction instructions, Seed keywords, Section headings, Document
  type, and `Choices` for the type Choice. Document type has one entry per document type and `All documents`. All other settings of a field
  (checks, rules, routing order, risk flag) are kept as they are. `Preview hits` stays as a link under Seed keywords.
- **Document type** is a list of checkboxes, all off meaning `All documents`. **Section headings** are keywords. Reading: the types of `document_routing`
  when it has any, else `source_doc_types`; the headings of `document_routing.sections`. Writing: without headings the types go to `source_doc_types` and an
  existing routing gets the same types; with headings both go to `document_routing` with the types in the order they had, new ones last, and `fallback` as it
  was or true. A field whose types and headings are not touched keeps both attributes as they are.
- **Draft.** `Save` stores the field at once and says `Saved.` From v2 on a field carries `changed` or `new` when it differs from the version before it, also after a
  reload, and the message is `Saved. Changed fields are marked.` v1 shows no marks. `Add field` opens an empty editor and `The new field is added at the end of the
  list.`; a new field's id is `<schema id without sch_>_<name in lower case, other characters as _>`, with `_2`, `_3`, … when
  taken. Wherever this spec builds field ids from a schema's name and that part does not start with a letter, `f_` stands in front. Name, type, what it asks and instructions are needed; otherwise `Fill in <first missing label>.` at that input.
- **Delete field** asks `Delete this field?` with `Delete field` and `Keep it`. A field that a rule or a computed field reads is not deleted:
  `<other field> uses this field in a rule. Change that rule first.` The last field cannot be deleted: `A schema needs at least one field.`
- **Released.** `Edit` shows `Draft v<n+1>. Runs keep using v<n> until you release v<n+1>.`, with `Add field`, `Save draft` and
  `Cancel`. Changes stay in the browser until `Save draft`. Leaving with unsaved changes asks `Discard your changes?`.
- **Saving a draft.** New `PUT /api/extraction/schemas/{id}/draft` `{base, schema}` (analyst): `base` is the latest version as the page loaded it, `schema` the
  new content. When the stored latest version differs from `base` in number or content: `409`, `<name> was changed since you opened it. Reload before saving.`
  When it is a draft and not a used version, its content is replaced and it keeps its number. Otherwise the next version is made. Equal content changes nothing.
  Unknown id: `404`, `Schema not found`; an id in `schema` other than the address: `422`; the rule book: today's `409`. The answer is the stored schema.
  `POST /api/extraction/schemas` stays as it is.
- **Field versions** are set by this endpoint, not by the browser: a field equal to the one in the previous schema version keeps its version and status; a changed one gets that
  version plus 1 and status draft, once per schema version however often the draft is saved; a new one keeps the version it already has in the stored draft of the same schema version, else it gets 1, or one more than the
  highest stored version of that id.
- **Conflict.** The page shows the 409 text; the input stays in the form.

### Versions and use (slice 1)

- `GET /api/extraction/schemas/{id}/versions` (new): newest first, `{versions: [{version, state: "released"|"draft", current, field_count, added, removed,
  changed, released_at, released_by}]}`. `current` is true for the latest released version. The counts compare with the version before
  it by field id; `changed` compares the field without `version`, `status` and `effective_from`. v1 has 0 for all three.
  Unknown id: `404`, `Schema not found`.
- The table shows `Version`, `State`, `Changes`, `Fields`. Changes reads `<a> added, <r> removed, <c> changed`, without
  the zero parts, `First version` for v1 and `No field changes` otherwise; the current version adds `Current version`. Clicking a version shows its fields read-only.
- `Runs that used it`: `Version`, `Kind` (`Run` or `Test`), `State`, from today's `GET …/schemas/{id}/runs`. Empty: `No runs yet.`
- `Edit as a new version` starts editing with the shown version's content; `Back` returns to the schema.
- For a schema generated from a theme, `New version from the theme` also stands here: today's `POST /api/taxonomies/{id}/versions/{v}/schema?graph_terms=true`.

### New schema (slice 2)

One screen `New schema`, `Choose how to start. The result is always a draft that you can read and change.` Four choices with
their form below (`What happens next` as on the boards), `Schema name`, `Create draft`, `Cancel`. A name whose id
`sch_<name>` exists: `A schema with id <id> exists. Choose another name.`

1. **Describe it.** `What do you want to know from the reports?` (needed, at most 4,000 characters). New
   `POST /api/extraction/schemas/draft-from-text` `{name, text, framework_id?}` → `202` `{draft_id, run_id, schema_id}`. It uses today's draft job with
   `kind` `description`: same store, list, statuses and 30 days. Its record has `document` null. Its model call is the one
   `POST /api/extraction/schemas/draft` makes; that endpoint stays. Errors: empty name `422` `Give the schema a name.`, empty
   text `422` `Describe what you want to know.`, longer text `422` `The description is limited to 4000 characters.`, id taken `409` as for documents.
2. **Upload a document.** Today's `POST …/draft-from-document` with its limits. `Kind of document`: `Regulation or standard`
   (`disclosures`) and `Technical criteria` (`criteria`); `Focus (optional)`; `PDF, Word or HTML.`; the licence note stays.
3. **Reference Library.** `Standard`: the seven frameworks of the library by their `short` name in the library's order, then `EU Taxonomy activities`. A list with checkboxes, seven rows visible,
   and `Search`. `<n> indicators picked. They become <n> fields.` New
   `POST /api/design-studio/reference-library/schema-draft` `{name, indicator_keys[1..100]}` → `200` an unregistered `DataPointSchema`: one field
   per key in the given order; id `<schema id without sch_>_<key>`; name; type `boolean` → `boolean`, `enum` → `enum` with its values,
   `number` with `%` → `percentage`, other `number` → `number`; unit except `bool`, `level` and `pathway`; description from `assessmentQuestion`;
   instructions from `formula`, then `Where to look: <evidenceSources>`, then `Watch out: <edgeCases>`, one per line, without empty ones; min and
   max of the indicator as the range check. Unknown key: `404` `Unknown indicator: <key>.` Empty name and taken id: as for a description. For `EU Taxonomy activities` exactly one
   activity is picked: the line reads `1 activity picked. It becomes <k> fields.`; today's `eu-taxonomy/{id}/schema-draft` gives the fields, and the page turns them into the new schema as `Copy a schema`
   does: id `sch_<name>`, the typed name, field ids and references with the new prefix, unreleased.
4. **Copy a schema.** `Schema to copy`, `Version`, `All <k> fields are copied. The original stays as it is.` Fields, rules and their
   "during" setting are copied under new ids, as today's `Copy a schema`.

Copy and Library register v1 and open it. Describe and Upload open the **progress** screen: `ARP is writing the draft. You can leave
this page; the draft appears in the list.`, the steps `Read the text`, `Find what is asked`, `Write the fields`, `Check for doubles` with `Done`,
`Working`, `Waiting`. Upload counts parts as `Working, <windows_done> of <windows_total>`; Describe shows `Working` without a count.
`Stop` ends it: new `POST /api/extraction/schema-drafts/{id}/cancel` moves a running draft to `failed` with message `Stopped.`, cancels its run, and answers
`409` `Only a running draft can be stopped.` otherwise. When the draft is ready, `Open the draft` appears; it saves the draft as v1, marks it saved and opens it.
The progress screen has its own address `#/transition/workbench/new?draft=<draft_id>`.

**Failed:** `The draft could not be written`, the document's name or `Your description`, the message, `Nothing was saved. Upload a version with selectable
text, or describe what you want to know.`, buttons `Upload another file` and `Describe it instead`, with name and text kept.

The caller's open drafts are rows at the top of the schema window with `Used in` and `Fields` `—` and state `Writing…`, `Ready to open` or `Failed`;
clicking one opens its progress screen. They also match the search by name.

Links with `?draft=`, `?theme=` and `&return=` keep working. After opening a draft that came from a framework or benchmark (`return`), the browser goes back there with `schema` and `draft` in the
address, as today. `new?theme=<id>` opens `Describe it` with the theme's name as schema name; the finished schema then shows the link `Use this schema` back to the theme, as today.

Roles: starting, stopping and saving drafts and the library endpoint need `analyst` (`403` for a viewer); any analyst may stop any draft; an unknown draft id is `404` `Draft not found.`

### Rules (slice 3)

`Rules` shows `v<n> · draft · <r> rules on <k> fields` (`no rules yet` for none), `Rule` and `Applies` (`During extraction` or `After extraction`),
and on the right the chosen rule: `The rule reads`, `Applies`, `If it is broken`, `Edit rule`. In the button row `Fields` stands in place of `Rules` and leads back. Released: read-only, with `Edit` instead of `New rule`; after `Edit` the same buttons as in a draft appear, and the first saved
rule makes the next version, a draft. The rule book is always read-only.

| Kind | Stored as | Sentence |
|---|---|---|
| Compare two fields | `check_config.le_of` of the first field, one rule per entry | `<A> is not larger than <B>` |
| Parts add up | `check_config.sum_of` and `sum_tolerance` of the total | `<P1> + <P2> add up to <T>` |
| Value in a range | `check_config.min_value`, `max_value` | `<F> is between <min> and <max> <unit>`, `<F> is at least <min> <unit>`, `<F> is at most <max> <unit>` |
| Needs another field | `RequiresRule` without `equals` | `<A> needs <B>` |

- `RequiresRule.equals` becomes optional; empty means any found answer. Its stored form for existing rules does not change.
- `Must be` offers `not larger than` and `not smaller than`; the second stores the first with the fields swapped.
- One `Parts add up` and one `Value in a range` rule per field; a second one: `<field> already has such a rule. Change that one.`
- Other checks a schema can hold are listed too, can be deleted and get the `Applies` choice, but have no form: `This rule can be read and deleted here, not changed.` Their sentences:
  `non_negative` `<F> is not negative`; `part_of` `<F> is not larger than <W>`; `ratio_of` `<F> is <A> as a share of <B>`; a sum to a target `<P1>, <P2> and <F> add up to <target> <unit>` (or the target field's name); every
  kind in `rules` as today's `rule_sentence`. `computed_from`, `derived_rule`, `prior_change_max`, `cross_source_tolerance` and the built-in 0 to 100 check of percentages are not rules and are not listed.
- Order of the list: schema order of the field that holds the rule, then `le_of`, `sum_of`, `range`, `non_negative`, `part_of`, `ratio_of`, `sum_target`, `rules`.
- The sentences exist in the backend (prompt, test) and in the browser (list, live preview); both are tested on one shared fixture file, as `rule_sentences.json` today.
- **Same unit.** Compare and Parts take number, amount and percent fields only, of one type and unit. The picker shows each field's unit, `other unit` or
  `chosen above`; those two cannot be chosen. If the field is changed afterwards: `<A> is an amount, <B> is a percentage. Choose two fields with the
  same unit.` and `Add rule` is disabled. Two fields of one type with units both set and different: `<A> is in <u1>, <B> is in <u2>. Choose two fields with the same unit.` An unset unit fits any unit of its type.
- **Computed fields** (`computed_from`) cannot be chosen as the other field, a part or the needed field, and derived fields not as the needed field; `Needs another field` cannot be set on computed or derived fields. The picker lists them
  as `made from other fields`, disabled. With a computed field as the first field `Must be` offers only `not larger than`; with `not smaller than` chosen, computed fields are disabled in the first picker too.
- `Allowed difference` is a percentage from 0 to 100, default 1. `Lowest value` and `Highest value`: at least one is needed and lowest ≤ highest.
- Default for a new rule: `After extraction`. Saving works as for fields: `Saved. The rule applies from the next test.`
- **Delete:** `Delete this rule?`, `The draft then has <r-1> rules. Released versions keep their rules.`, `Delete rule`, `Keep it`; then `Rule deleted.` with `Undo`.
- `Suggest rules` stays as a second button, with today's endpoint: each suggestion stands under the list with its sentence, `Add` and `Drop`. `Add` stores the rule (After extraction) and the helper fields it names, at the end of
  the field list; `Drop` hides it until the page is left.

**During extraction.** `FieldDefinition.during_extraction: list[str]` holds the keys of the field's rules that apply during extraction: `le_of:<field id>`, `sum_of`,
`range`, `non_negative`, `part_of`, `ratio_of`, `sum_target`, `rule:<rule id>`. Empty is left out of the stored form, so existing schemas keep their content hash. A key without its
rule is refused on save: `422`, `during_extraction names no rule: <key>`. Changing it is a content change of the field.

At run time, for a company, a "during" rule belongs to the field that holds it. Only a `Needs another field` rule belongs to the field that is needed.

1. The question to the model about a field contains the sentences of the "during" rules that belong to it, headed `Rules this answer must keep:`. Without such rules
   the prompt is byte for byte as today.
2. After all fields are read, corrected and checked, each field with a broken "during" rule that belongs to it is read once more, with all its broken rules in one question: the first
   answer and the sentence of each broken rule. The second reading takes the same steps as the first (verify, adjudicate, ground, correct).
3. Readings are matched by `period_end`; when a field had no answer at all, every row of the second reading counts. Only rows with a broken rule can be replaced. A row is replaced when the second reading found a value for it
   and, with that value in place, every broken rule was checked and is kept and no other rule that belongs to the field breaks newly. Otherwise the first row stays, is marked and goes to Review as an "after" rule does today.
   A second reading without a value never replaces a found one.
4. At most one second reading per field and company, however many rules are broken. Fields are re-read in schema order, each
   against the values that stand then; afterwards all checks of the company run again. No second reading for values from tagged filings (XBRL), computed, derived, reused or corrected values, for fields that are read together in one
   shared table call (segment revenue, transition plan lists), and none when the company has no document for the field.
5. Each row that had a broken rule stores `second_reading`: `{used, value, unit, page, rules}`, the reading that was not kept as the value (`value` null when it found nothing), `used` true when the second one
   was kept, `rules` the keys that caused it, a needs rule as `<field id>/rule:<rule id>`. Rows without a second reading have no such key.

A rule that applies after extraction behaves as today. A failed second model call counts as "not replaced"; the run goes on.

### Test (slice 4)

- **Pick:** `Test on reports`, chips and the table `Company`, `Report` (the document types ARP will read, by name, from `doc_types` of today's trial sample).
  Three companies are chosen at first (the first three of today's trial sample). `Add a company` searches; at most 25. `Run test` uses today's
  `POST …/trials`. No indexed company: `No company has reports yet.` and `Run test` is disabled.
- **Running:** `Company`, `State`: `Waiting`, `Reading, <n> of <k>`, `Done, <k> of <k>`, `Failed`. `Show results` opens what is there; `Stop` cancels the test's runs.
- **Answers:** new `GET …/versions/{v}/trial-answers` for the latest test of the version, `404` `No trial run for this version yet.` without one, readable by every role like the check report:
  `{trial_id, run_id, state: "running"|"done"|"failed"|"stopped", companies: [{company_id, name, state: "waiting"|"reading"|"done"|"failed", fields_done, fields_total}], found, total,
  fields: [{field_id, name, answers: [{company_id, state: "found"|"not_found"|"pending", value, unit, period_end, page, document, reason}]}],
  rules: [{key, field_id, sentence, applies: "during"|"after", outcomes: [{company_id, outcome: "kept"|"broken"|"no_answer"|"pending", read_twice, first, second}]}]}`.
  One answer per field and company: the found row with the latest period, else the not-found row. `found` counts `found`, `total` is fields × companies. `document` is the
  document's title. `reason` for not found is one of `No passage in the reports matches this field.` (`no_passage`), `The passages found do not give an answer.` (`passages_silent`),
  `The reports are held back, because they may belong to another company.` (`held`), `Reading failed.` (`extraction_failed`), `Not asked for this company.` (not applicable), `The fields it is made from were not found.` (computed and derived fields), else `No answer found.` A row
  with state `zero` counts as found.
  An outcome is `broken` when any period breaks the rule, else `kept` when any period was checked, else `no_answer`. `first` and `second` are `{value, unit, page}` of the readings when `read_twice`, else null.
- The table is fields × companies with `Found` / `Not found`, and `<found> of <total> found`. More companies scroll sideways with the field column fixed. A cell
  shows right: Answer, Page or Searched (document types and section headings), Why, What you can do. Buttons `Change the field`, `Rules in this test`, `Run again`, `Release`.
- **Rules in this test:** `No rule broken.` or `<b> rules broken.` (rule and company pairs; `1 rule broken.`), rules × companies with `Kept`, `Broken`, `No answer`,
  `Kept, read twice`. The right side shows the values with pages and, when read twice, both readings. Button `Change the rule`.
- A test never writes to the company data, as today.

### Release (slice 4)

- `Release <name> v<n>?`, `After the release, Argus runs can use this version. A released version never changes.`, a table: Fields; Rules (`<r>, all kept in the last test` or
  `<r>, <b> broken in the last test` or `<r>`); Last test (`<f> of <t> answers found` or `No test yet`); Not found in any report (field names or `None`); Reference cases (`<m> of <c> match`, only when there are any); Used by (`<n> runs` of all versions, from today's `…/runs`, tests not counted; when that endpoint returns its limit of 50 entries `<n> or more runs`, or `No run among the last 50` when all are tests; else `No run yet`).
  Below, when it applies: `<m> answers were not found in the test. You can still release.`, `No test for this version. You can still release.` or `A test is still running.`
- `Release` for approvers acts at once with today's endpoint, which gains the optional body `{expected}` (the version as the page shows it): when the stored content differs, `409`, `<name> was changed since you opened it. Reload before releasing.` Then the page shows the schema with `Released. You can now choose it in Argus View.` Analysts see `An approver releases schemas.` and no button. `Back to the draft` returns.

### One workbench (slice 4)

- The Design Studio menu shows `Schema Workbench` (`#/transition/workbench`) instead of `Schemas & Indicators`, and `Benchmarks` (`#/transition/benchmarks`) as its own entry. The other entries stay.
- Redirects, each keeping query parameters: `#/definitions/extraction[/<id>]` → `#/transition/workbench[/<id>]`, `#/definitions/benchmarks[/…]` → `#/transition/benchmarks[/…]`, `#/transition/schemas` and
  `#/transition/indicators[/…]` → `#/transition/workbench`. `?draft=` goes to `/new?draft=`, `?theme=` to `/new?theme=`.
- Every link in the app points to the new address. Argus View's `Extraction Profile` has a link `New schema` to `#/transition/workbench/new` beside its schema choice, and its link to the chosen schema opens that schema.
- `SchemaStudio.tsx`, `PlanIndicators.tsx`, `Definitions.tsx`, `SchemaWorkbench.tsx` and what only they use are deleted. Theme Lab's proposal
  registers its draft and opens the workbench.
- The schema line of a theme (`TaxonomySchemaLine.tsx`) keeps its state, `Generate schema`, `Release schema` and `Use in Argus` / `Try in Argus`; instead of the embedded workbench it has the link `Open in Schema Workbench`.

Until slice 4, the old pages and menu entries stay, the new screen is reached by its address and a menu entry `Schema Workbench (new)`, and buttons whose screen does not exist yet
lead to the matching old page.

## Slices

Slice 1 starts on PR 908 and merges after it. Each slice is one or two PRs with an independent review.

| Slice | Content | Boards |
|---|---|---|
| 1 | Read, search, edit, versions | `A-Read`, `A-Read-Field`, `A-Search`, `A-Search-None`, `A-Draft`, `A-Draft-EU`, `A-Edit`, `A-Edit-Draft`, `A-Add`, `A-History` |
| 2 | New schema | `A-New-Describe`, `A-New-Upload`, `A-New-Library`, `A-New-Copy`, `A-Progress`, `A-Failed` |
| 3 | Rules, "during" at run time | `A-Rules`, `A-Rules-None`, `A-Rules-Read`, `A-Rules-Deleted`, `A-Rule-New-Compare`, `-Pick`, `-Invalid`, `-Sum`, `-Range`, `-Needs`, `-During`, `A-Rule-Edit`, `A-Rule-Edit-During`, `A-Rule-Delete` |
| 4 | Test, release, one workbench | `A-Test-Pick`, `A-Test-Run`, `A-Test-Results`, `A-Test-Rules`, `A-Test-Rules-During`, `A-Release`, `A-Released` |

## Differences from the prototype

1. The version number goes up when a draft that was already tested is changed, so a test always belongs to one content.
2. A described schema shows no "4 of 7" while it is written, since ARP writes it in one step.
3. `Suggest rules`, `Preview hits`, the document source of a field and reference cases stay, although no board shows them.
4. Rules of other kinds, which existing schemas have, can be read and deleted but not changed.
5. The menu keeps `Frameworks` and `Rules & Scoring` until that is decided.
6. The `Plan Indicators` step "propose and ratify" and `Extraction Schemas`' "compose and publish" have no successor screen. Data and API stay.
7. `From a preset` goes: the installed presets are schemas in the window and can be copied. The list of a test's warnings per field goes too; the answers table replaces it.
8. The test's `Report` column names the document types, not the year.
9. The link `The same test with the rule during/after extraction` is not built; one changes the rule and runs the test again.

## Acceptance

Unless a row says otherwise: the app as `backend/scripts/e2e_stack.sh up` starts it, with model stand-ins, role `analyst`, 1440 × 960, and schema ids made unique by a random
suffix. `S` is a schema with fields `A` (name `Total capex`, amount, EUR) and `B` (name `Green capex`, amount, EUR). "Open S" is `#/transition/workbench/<S>`.
`c1`, `c2`, `c3` are registry companies with one stored, indexed document each.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | 9 or more schemas registered | open `#/transition/workbench` | the schema window's scroll area shows exactly 5 data rows (row height × 5 = visible height without head, ± 1 px) and scrolls | holdout |
| AC-2 | 1 | as AC-1 | scroll the schema window to its end | the text `Schema` of its table head keeps its position on screen (± 1 px) | holdout |
| AC-3 | 1 | as AC-1 | choose the last row, then reload | the address ends in that schema's id, its row has `aria-selected="true"` and lies inside the visible part of the window | holdout |
| AC-4 | 1 | `S` | type `green CAP` in `Find a schema` | `S` is listed, though its schema name does not contain the text | holdout |
| AC-5 | 1 | no schema or field name contains `zzqx` | type `zzqx` | `No schema named “zzqx”`, buttons `New schema` and `Show all schemas`; the top of the area below the window has the same y as before (± 1 px) | holdout |
| AC-6 | 1 | as AC-5 | click `Show all schemas` | the search is empty and all schemas are listed | holdout |
| AC-7 | 1 | `S` v1 released | open S, click `Green capex` | right side: `Type` `Amount`, `Unit` `EUR`, its description, instructions, keywords, `Technical id` with its field id | holdout |
| AC-8 | 1 | — | open `#/transition/workbench/sch_none` | `No schema sch_none.` and the link `Show all schemas` | holdout |
| AC-9 | 1 | dark and light, 1440 px | read computed styles of the schema window, field list, detail area and all their wrappers up to the page | border-left, border-right and border-top-left-radius are 0 and box-shadow is `none` | holdout |
| AC-10 | 1 | `S` v1 draft, unused | open S, click `Green capex`, change the instructions to `Use table 4.`, `Save`, change them to `Use table 5.`, `Save`, reload | `v1 · draft · 2 fields`; `GET /api/extraction/schemas/<S>` has `version` 1, the last instructions and field `version` 1 for both fields (journey: edit a draft) | holdout |
| AC-11 | 1 | `S` v1 released | `Edit`, change `Green capex`'s instructions, `Save` in the editor, `Save draft`, reload | `v2 · draft · 2 fields`, `Green capex` marked `changed`, `Total capex` not; `GET …/<S>?version=1` has the old text (journey: edit a released schema) | holdout |
| AC-12 | 1 | `S` v1 released | `Edit`, change a field, `Cancel`, `Discard` | `v1 · released`; no version 2 exists | holdout |
| AC-13 | 1 | `S` v1 released, v2 draft | `Add field` with name `Plan end year`, type Number, both texts, then `Add field`, reload | it is the third row, marked `new`, with id `<S without sch_>_plan_end_year` | holdout |
| AC-13b | 1 | `S` v1 draft, unused | change `Green capex` and save | `Saved.`; no field is marked | holdout |
| AC-14 | 1 | `S` v1 draft | `Add field`, leave the name empty, submit | `Fill in Field name.`; nothing is saved | holdout |
| AC-15 | 1 | `S` v1 draft with `B.check_config.le_of` = [`A`] | open `Total capex`, `Delete field` | `Green capex uses this field in a rule. Change that rule first.`; `GET` still has 2 fields | holdout |
| AC-16 | 1 | `S` v1 draft | delete `Green capex` and confirm, then try to delete `Total capex` | 1 field remains; `A schema needs at least one field.` | holdout |
| AC-17 | 1 | `S` v1 unreleased, no run | `PUT …/schemas/<S>/draft` with `base` = stored v1 and a changed name | `200`, `version` 1; `GET …/<S>/versions` lists 1 version | holdout |
| AC-18 | 1 | `S` v1 released | the same request | `200`, `version` 2; v1 unchanged | holdout |
| AC-19 | 1 | `S` v1 unreleased with one trial run | the same request | `200`, `version` 2; v1 unchanged | holdout |
| AC-20 | 1 | `S` v1 unreleased, changed by another `PUT` after `base` was read | the same request with the old `base` | `409`, `detail` `<stored name> was changed since you opened it. Reload before saving.`; the first change is still stored | holdout |
| AC-21 | 1 | role `viewer`; unknown id; `schema` with another id | `PUT …/draft` | `403`; `404` `Schema not found`; `422` | holdout |
| AC-21b | 1 | `S` v1 released with field `B` at version 1 | `PUT` twice, each with other instructions for `B` | after both `version` 2, `B` has field `version` 2 and `A` 1 | holdout |
| AC-22 | 1 | `S` v1 unreleased, no run | `POST …/schemas?base_version=1` with a changed name | `200`, `version` 2 (must not change) | holdout |
| AC-23 | 1 | any sequence of `POST` save, `PUT` draft, start of a run and release | after each step | SV1: the content of a released version equals its content at release | unit |
| AC-24 | 1 | as AC-23 | after each step | SV2: the content of a used version equals its content when its first run started | unit |
| AC-25 | 1 | `S` v1 released; v2 adds one field, changes one, removes none | `GET …/<S>/versions` | 2 rows, v2 first: `state` `draft`, `current` false, `added` 1, `removed` 0, `changed` 1; v1: `released`, `current` true, 0, 0, 0 | holdout |
| AC-26 | 1 | as AC-25 | open `…/<S>/versions` | rows `v2`, `Draft`, `1 added, 1 changed`, `3` and `v1`, `Released`, `First version`, `Current version`, `2` | holdout |
| AC-27 | 1 | `S` v1 with one trial run | open `…/<S>/versions` | under `Runs that used it` one row `v1`, `Test` and the run's state | holdout |
| AC-28 | 1 | `arp extract presets install-builtins` was run | open `sch_transition_rulebook` | `Read-only` in the window; no `Edit`, `Add field`, `Test` or `Release` | holdout |
| AC-29 | 1 | role `viewer`, `S` draft | open S | no `New schema`, `Add field`, `Test`, `Release`; fields are readable | holdout |
| AC-30 | 1 | 390 × 844, `S` | open S | `document.documentElement.scrollWidth` ≤ 390; field details stand below the field list | holdout |
| AC-31 | 1 | two tabs on `S` v1 draft, unused | save a change in tab 1, then another in tab 2 | tab 2 shows `<name> was changed since you opened it. Reload before saving.` and keeps the typed text; tab 1's change is stored | holdout |
| AC-31b | 1 | `S` `B` with `source_doc_types` [`10-K`, `sustainability_report`], no routing | open the editor of `B`, add the section heading `Investments`, `Save` | two document types were ticked; stored `document_routing` = `{doc_types: [10-K, sustainability_report], sections: [Investments], fallback: true}` | holdout |
| AC-31c | 1 | `S` v1 and v2 released, v2 renamed `B` | on v1 in `Versions and use`, `Edit as a new version`, `Save draft` | `v3 · draft` with v1's name of `B` | holdout |
| AC-31d | 1 | `S` draft, indexed companies whose text contains `green capex` | in the editor of `B` click `Preview hits` | `<chunks> passages in <companies_with_hits> of <n> companies` with the numbers of the `POST /api/extraction/preview-hits` answer | holdout |
| AC-31e | 1 | a schema generated from a ratified theme without graph terms | `Versions and use`, `New version from the theme` | the next version opens as draft with the graph terms among the seed keywords | holdout |
| AC-32 | 2 | — | `New schema`, `Copy a schema`, `S` v1, name `<N>`, `Create draft`, reload | the new schema opens as `v1 · draft · 2 fields` and is in the window; `GET` shows S's names and instructions (journey: copy) | holdout |
| AC-33 | 2 | `S` with `B.le_of` [`A`] and `B.during_extraction` [`le_of:<A>`] | copy it as in AC-32 | the copy's `le_of` and `during_extraction` name the copy's field ids | holdout |
| AC-34 | 2 | — | `New schema`, `Reference Library`, `TCFD`, tick the first two, name, `Create draft` | before: `2 indicators picked. They become 2 fields.`; after: `v1 · draft · 2 fields` with the names of `TCFD Gov-a` and `TCFD Gov-b` (journey: library) | holdout |
| AC-35 | 2 | — | `POST …/reference-library/schema-draft` with key `tcfd_gov_a_board_oversight` and name `X1` | `200`; one field: id `x1_tcfd_gov_a_board_oversight`, `data_type` `boolean`, `unit` null, `description` = the indicator's `assessmentQuestion`; `GET …/schemas/sch_x1` is `404` | holdout |
| AC-35b | 2 | — | Library, `TCFD`, first indicator, name `2030 targets <random>`, `Create draft` | `v1 · draft · 1 field`; the field id starts with `f_2030_targets_` | holdout |
| AC-36 | 2 | — | the same with key `nope` | `404`, `Unknown indicator: nope.` | holdout |
| AC-37 | 2 | all 127 indicators | build each alone | each result is a valid `DataPointSchema`; the 24 with unit `%` are `percentage` | unit |
| AC-38 | 2 | — | Library, `EU Taxonomy activities`, pick one, name `<N>`, `Create draft` | a draft with id `sch_<n>`, name `<N>`; field names equal those of `POST …/eu-taxonomy/{id}/schema-draft`; every field id starts with `<n>_` | holdout |
| AC-39 | 2 | stand-in for the draft call with 2 fields | `Describe it`, name, text, `Create draft`, wait ≤ 60 s, `Open the draft`, reload | the progress screen, then `v1 · draft · 2 fields`; `GET /schema-drafts` no longer lists it (journey: describe) | holdout |
| AC-40 | 2 | the stand-in delayed by 10 s | as AC-39, leave to `#/transition/workbench` while it is written | the window's first row is the draft's name with `Writing…`; after ≤ 60 s it reads `Ready to open` | holdout |
| AC-41 | 2 | as AC-40 | `Stop` on the progress screen | the failed screen with `Stopped.`; `GET /schema-drafts/<id>` has `status` `failed`, `message` `Stopped.`; the run is `cancelled` | holdout |
| AC-42 | 2 | a draft that is `done` | `POST …/schema-drafts/<id>/cancel` | `409`, `Only a running draft can be stopped.`; status still `done` | holdout |
| AC-43 | 2 | any sequence of finish, fail, stop, save, restart | after each step | SD3: a stopped draft stays `failed`, also when its model call ends later | unit |
| AC-44 | 2 | — | `POST …/schemas/draft-from-text` with empty name; empty text; 4,001 characters; a name whose id exists | `422` `Give the schema a name.`; `422` `Describe what you want to know.`; `422` `The description is limited to 4000 characters.`; `409` `A schema with id <id> exists. Choose another name.` | holdout |
| AC-45 | 2 | a PDF without text | `Upload a document`, `Create draft` | `The draft could not be written`, the file name, `No text could be read from this file.`; `Describe it instead` opens that choice with the name kept | holdout |
| AC-46 | 2 | the fixture PDF of schema-from-document | upload, wait, `Open the draft` | the draft opens; its field's right side shows `Source` with `p. 2` and the quote (journey: upload) | holdout |
| AC-47 | 2 | a framework with empty `standards` and a ready draft started from its step 2 | open `#/transition/workbench/new?draft=<id>&return=<address of the framework's step 2, encoded>`, `Open the draft` | the browser is on the framework's step 2; `GET` of the framework has the new `schema_id` and the document's title in `standards` | holdout |
| AC-47b | 2 | theme `t` with a ratified version | open `#/transition/workbench/new?theme=<t>` | `Describe it` is chosen and `Schema name` holds the theme's name | holdout |
| AC-47c | 2 | role `viewer` | `POST …/draft-from-text`; `POST …/schema-drafts/<id>/cancel`; `POST …/reference-library/schema-draft` | `403` each | holdout |
| AC-48 | 3 | `S` draft | `Rules`, `New rule`, Compare, `Green capex` not larger than `Total capex`, `During extraction`, `Add rule`, reload | one row `Green capex is not larger than Total capex`, `During extraction`; stored: `le_of` [`A`], `during_extraction` [`le_of:<A>`] on `B` (journey: rule) | holdout |
| AC-49 | 3 | `S` draft plus fields C and D (amounts, EUR) | Parts add up: C and D to `Total capex`, 1 % | `A.sum_of` [C, D], `sum_tolerance` 0.01, no `during_extraction` key | holdout |
| AC-50 | 3 | `S` draft plus `Share` (percent) | range 0 to 100 on `Share` | row `Share is between 0 and 100 %`; `min_value` 0, `max_value` 100 | holdout |
| AC-51 | 3 | `S` draft | `Green capex` needs `Total capex` | row `Green capex needs Total capex`; stored rule of kind `requires` without a value for `equals` | holdout |
| AC-52 | 3 | as AC-50 without the rule | Compare, first field `Green capex`, open the second picker | `Total capex` `EUR`; `Green capex` `chosen above` and `Share` `other unit`, both disabled | holdout |
| AC-53 | 3 | as AC-52 with `Total capex` chosen second | change the first field to `Share` | `Share is a percentage, Total capex is an amount. Choose two fields with the same unit.`; `Add rule` disabled | holdout |
| AC-54 | 3 | `S` with one rule | `Delete rule`, confirm, then `Undo` | first the heading `No rules yet` and `Rule deleted.`, then the rule is back; `GET` shows it | holdout |
| AC-54b | 3 | stand-in `RuleSuggestions` with one threshold rule on `B` and one helper field `H` | `Suggest rules`, `Add`, reload | the rule's sentence is in the list, `After extraction`; `H` is the last field | holdout |
| AC-54c | 3 | `S` v1 released | `Rules`, `Edit`, add a range rule on `B` | `v2 · draft`; v1 has no such rule | holdout |
| AC-55 | 3 | `S` whose `B` has `non_negative` true | open its rules, click the rule | `Green capex is not negative`, `This rule can be read and deleted here, not changed.` | holdout |
| AC-56 | 3 | every bundled preset | list its rules | every check and rule named in "Rules" gives exactly one row with a sentence that has no field id; backend and browser give the same list on the shared fixture | unit |
| AC-57 | 3 | `arp extract presets install-builtins` was run, so `sch_eu_taxonomy` is released | open its rules | `30 rules on 38 fields`, no `New rule` | holdout |
| AC-57b | 3 | `S` draft plus a field `K` computed from `A` and `B` (amount, EUR) | Compare, first field `Green capex`, open the second picker | `K` is disabled and reads `made from other fields` | holdout |
| AC-58 | 3 | — | `POST …/schemas` with `during_extraction` [`range`] on a field without min and max | `422`, detail contains `during_extraction names no rule: range` | holdout |
| AC-59 | 3 | `arp extract presets install-builtins` was run once | run it again | exit 0; every line ends with `unchanged`; no schema has a new version (must not change) | holdout |
| AC-60 | 3 | `B` "during" ≤ `A`; the stand-in answers 3.9 for A, first 4.2 then 2.4 for B | extract one company | B is 2.4, its rule check passes, `second_reading` `{used: true, value: 4.2, …, rules: ["le_of:<A>"]}`; exactly 2 extract calls for B, 1 for A | unit |
| AC-61 | 3 | as AC-60, both answers for B 4.2 | extract | B is 4.2, the check fails, the row's route is `review`, `second_reading.used` false; exactly 2 extract calls for B | unit |
| AC-61b | 3 | as AC-60, second answer for B empty | extract | B is 4.2, route `review`, `second_reading` `{used: false, value: null, …}` | unit |
| AC-61c | 3 | A and B each with 2023 and 2024; B breaks the rule only in 2024; the second reading gives both years new values | extract | B 2024 is the second value with `second_reading`; B 2023 is the first value without it | unit |
| AC-62 | 3 | as AC-60 with the rule after extraction | extract | B is 4.2, one extract call for B, no `second_reading` key (must not change) | unit |
| AC-63 | 3 | `B` needs `A` "during"; A not found first, then 3.9 | extract | A is 3.9, its `second_reading` is `{used: true, value: null, …, rules: ["<B>/rule:<rule id>"]}`; B has one extract call; the needs rule passes | unit |
| AC-63b | 3 | `B` and `C` both need `A` "during", A stays not found | extract | exactly 2 extract calls for A; B and C are marked and go to Review | unit |
| AC-64 | 3 | `B` with two broken "during" rules | extract | exactly 2 extract calls for B | unit |
| AC-65 | 3 | a broken "during" rule on an XBRL value; on a computed value | extract | no second reading | unit |
| AC-66 | 3 | the second call raises an error | extract | the first value stays, route `review`, the company is not failed | unit |
| AC-67 | 3 | a schema without "during" rules | build the extract prompt | equal to the prompt on `main` before this change (stored fixture) | unit |
| AC-68 | 3 | `B` "during" ≤ `A` | build the extract prompt for B | it contains `Rules this answer must keep:` and `Green capex is not larger than Total capex` | unit |
| AC-69 | 4 | `S` draft; c1, c2, c3 | `Test`, `Run test`, wait, reload | the answer table with one column per company and `<f> of 6 found`; both equal `GET …/trial-answers` (journey: test) | holdout |
| AC-70 | 4 | more than 3 indexed companies | open `Test` | exactly 3 companies are chosen, the first 3 of `GET …/trial-sample` | holdout |
| AC-71 | 4 | `S` v1 never tested | `GET …/versions/1/trial-answers` | `404`, `No trial run for this version yet.` | holdout |
| AC-72 | 4 | one company; stand-ins: A found, no passage for B | `GET …/trial-answers` after the test | A `found` with value, unit and page; B `not_found`, `reason` `No passage in the reports matches this field.`; `found` 1, `total` 2 | holdout |
| AC-73 | 4 | `B` ≤ `A` after extraction, one company, stand-in values that break it | the test, then `Rules in this test` | outcome `broken`; the page says `1 rule broken.` and shows both values with pages | holdout |
| AC-73b | 4 | stored rows of 3 companies: kept, broken in one of two periods, not found | build the answers | outcomes `kept`, `broken`, `no_answer` | unit |
| AC-74 | 4 | rows with `second_reading.used` true | build the answers | `outcome` `kept`, `read_twice` true, `first` and `second` with value and page | unit |
| AC-75 | 4 | a running test with delayed stand-in | `Stop` | the test's run is `cancelled`; `state` `stopped`; the page offers `Run again` | holdout |
| AC-76 | 4 | a finished test | compare company facts and ledger before and after | no new or changed value (must not change) | holdout |
| AC-77 | 4 | role `approver`, `S` v1 draft, tested | `Release`, `Release`, reload | on the release screen `Used by` `No run yet`; then `v1 · released`; before the reload `Released. You can now choose it in Argus View.`; the overview `state` is `released` (journey: release) | holdout |
| AC-78 | 4 | role `analyst` | open `…/<S>/release` | `An approver releases schemas.`; no button `Release` | holdout |
| AC-79 | 4 | role `approver`, `S` without a test | open `…/<S>/release`, `Release` | before: `No test yet` and `No test for this version. You can still release.`; after: overview `state` `released` | holdout |
| AC-79b | 4 | role `approver`, the draft is changed by another session while `…/release` is open | `Release` | `<name> was changed since you opened it. Reload before releasing.`; still a draft | holdout |
| AC-79c | 4 | a tested draft with one matching reference case | open `…/<S>/release` | row `Reference cases` `1 of 1 match` | holdout |
| AC-80 | 4 | a tested draft | change a field and save | the head shows `v2 · draft`; `…/release` says `No test yet` | holdout |
| AC-81 | 4 | — | open each old address of "One workbench", with `?theme=t1` once | the address becomes the new one, with the parameter; no error | holdout |
| AC-82 | 4 | — | read the Design Studio menu | `Schema Workbench` → `#/transition/workbench`, `Benchmarks` → `#/transition/benchmarks`; no `Schemas & Indicators` or `Schema Workbench (new)`; `Frameworks` and `Rules & Scoring` still there | holdout |
| AC-83 | 4 | the frontend sources | search for `#/definitions/`, `#/transition/schemas` and `#/transition/indicators` | only the redirect table names them | unit |
| AC-84 | 4 | Argus View, `Extraction Profile` | click `New schema` | `#/transition/workbench/new` | holdout |
| AC-84b | 4 | a ratified theme with a generated draft schema, role `approver` | open its schema line | `Release schema`, `Try in Argus` and the link `Open in Schema Workbench` to that schema; no embedded editor | holdout |
| AC-85 | 4 | Theme Lab, activity with graph terms | prepare the proposal and open it | the workbench shows a `v1 · draft` with the chosen metrics as fields and the graph terms as keywords | holdout |
| AC-86 | 1–4 | each board of the slice table, dark and light, 1440, 1680 and 390 px | compare the screen with it | same order, texts and columns, except example data, the app menu and what this spec's text says otherwise; nothing overlaps, no cut-off label without a full-text title; no box around content | evaluator |
| AC-87 | 1 | `S` plus five more fields, a field chosen | click each other field | the y of the schema window, the schema name and the button row does not change (± 1 px) | holdout |
| AC-87b | 3 | as AC-87 | switch `Rules`, `Fields`, `Rules` | as AC-87 | holdout |

Must not change: AC-22, AC-59, AC-62, AC-67, AC-76, and the check report, trials, release and schema-draft endpoints as their specs describe them.

### Earlier rows this spec replaces

Their hidden tests go when the slice named here merges; the behaviour lives on in the rows on the right.

| Spec | Rows | Slice | Now |
|---|---|---|---|
| schema-workbench | AC-25, 26, 42, 43, 57, 59 to 71, 88, 98, 102, 106, 107, 113 to 119, 121 to 124, 126, 128, 135, 136 | 4 | AC-1 to AC-31e, AC-32, AC-69 to AC-80, AC-84b |
| schema-from-document | AC-30 to AC-35b, AC-36, AC-39, AC-39c | 4 | AC-39 to AC-47c |
| provider-benchmark | AC-41 to AC-55: address and menu only | 4 | AC-81, AC-82; the benchmark pages do not change |
| design-studio-redesign | AC-4 | 4 | AC-82 |
| design-studio-linear | AC-15; its route rows R9, R10, R11, R24 | 4 | AC-9, AC-81 |
| transition-intel-linear | AC-16, AC-44; `#/transition/schemas` and `#/transition/indicators` in AC-3 | 4 | AC-81 |
| research-workbench | AC-52 (address), AC-67 | 4 | AC-7, AC-47b, AC-81 |
| theme-lab-workbench | AC-8 (address) | 4 | AC-85 |
| transition-intel-workbench | AC-72, AC-78, AC-79 | 4 | none: the screens go (difference 6) |
