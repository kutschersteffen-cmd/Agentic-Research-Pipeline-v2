# Schema Workbench: More settings, search by technical id, a draft's file

Status: approved on 2026-12-23 (decision card; the coordinator answered it with the recommendation, as Steffen allowed on 2026-12-22)

An analyst can set everything ARP keeps about a field, without a longer form: a closed part `More settings` at the end of the field
editor of the Schema Workbench. Two small helps come with it: the search also finds a schema by its technical id, and a schema that
was read from an uploaded file links to that file. Adds to `2026-12-22-schema-workbench-a.md`.

Prototype, chosen by Steffen on 2026-12-23 (`Build all of it`): https://claude.ai/artifact/6VNPvRvsHE7T9PonYKYKh7, 13 boards. Every
board is a state to build. Its names and values are examples. Where this spec and a board differ, this spec wins; the differences are listed below.

## Goals

1. Set XBRL tags, document order, sectors, countries, reporting regimes, limits, high risk and "made from other fields" in the workbench.
2. The editor stays as short as today until a person opens `More settings`; the closed line says what is set.
3. A person who only reads a field sees the settings that differ from the standard.
4. Find a schema by its technical id. Open the file a schema was read from.

## Non-goals

- Settings with no input on a board (formula fields, planned sibling, search queries, `required`, walk or talk, ESRS tags). They stay as stored.
- Changing how a run reads documents, checks values or routes answers, except the one line under "Backend".
- The schema's own `default_applicability`.
- Real model runs. Tests use model stand-ins.

## More settings

A button `More settings` with `aria-expanded` under `Document type`, closed whenever the editor opens. On its right the closed and the open line say what
is set, else `Standard`: the first two of the following, then `<n> more`, joined with ` · `. No boxes, only hairlines between the groups.

1. `From <n> other fields` (`From 1 other field`) 2. `High risk` 3. `<n> XBRL tags` (`1 XBRL tag`) 4. `<n> sectors` (`1 sector`) 5. `<n> countries` (`1 country`) 6. the regimes, joined with `, `
7. `Only these sources` (`fallback` is off and a type is ticked or a heading set) 8. `Own limits` (a limit differs from its standard).
XBRL tags and 7 are left out for a field made from other fields; the two number limits count only for Number, Amount and Percent.

Opening and closing changes nothing. An untouched setting keeps its stored value exactly, also one the form cannot show.

### Where the answer comes from (type `Yes or no` only)

- `Read it in the documents` or `Work it out from other yes or no fields, without the model`. The second shows `Yes when` with `all of these are yes`,
  `one of these is yes`, `at least … are yes` (with a number), and a checkbox for each other yes or no field of the schema that is not itself made from other fields, in schema order.
- `<n>` in the closed line counts the different fields the rule names.
- Stored as `derived_rule`: `{all_of: ids}`, `{any_of: ids}`, `{any_of: ids, min_true: n}`. Ids stand in schema order. A stored `min_true` with only one of the two lists reads as `at least`. Any other stored
  mix shows `This field has a rule that this form cannot show. It is kept.` instead of the inputs, until `Read it in the documents` is chosen.
- `Read it in the documents` removes the rule. Another type than `Yes or no` removes it too.
- The second choice is disabled, with the first reason that holds: `This schema has no other yes or no field.`; `<name> is made from this field.` (another field's `derived_rule` or formula names it);
  `This field has rules. Delete them first.` (its own `rules`); `<name> uses this field in a rule.` (another field's `rules` name it).
- While another field's `derived_rule` names a field, that field's type cannot be changed: saving says `<name> is made from this field. Change that field first.` and stores nothing.
- A field made by a formula (`computed_from`) shows neither this group nor `Reading`. Its formula is not shown, as today.
- On save: `Tick at least one field.`; `Enter a number from 1 to <ticked fields>.`

### Reading (not for a field made from other fields, by this rule or by a formula)

- `Read the documents in this order`: the ticked document types each with an arrow up and an arrow down. None ticked: `Any order. Tick document types above to set one.` With two or more, one line below says what happens:
  - no order set (types in `source_doc_types`, no routing): `All of these are read. Move one to set an order.`
  - order set (`document_routing`): `Only the first of these that a company has is read.`
- `Read other documents and sections when these are missing` is `document_routing.fallback`. It is about the ticked types and the section headings: off, a company without such a document or heading gives no answer.
  It is disabled only when no type is ticked and there is no heading, and it is off as long as no order is set and there is no heading.
- While an order is set and there is no section heading, `Read all of these` below the line takes the order away: `source_doc_types` = the ticked types, no routing.
- Moving a type or changing this checkbox sets the order: `document_routing` = `{doc_types: the list as shown, sections, fallback}`; the first move sets `fallback` true. A section heading sets it as today.
  Everything else about where types are stored stays as in the spec of version A: without headings `source_doc_types` holds the same list, with headings it stays as it was.
- A type ticked later stands at the end. Unticking removes it.
- `XBRL tags`: entries in the order they are tried, added with Enter, no doubles. `Tried first, in this order. A hit needs no model.`

### Applies to

- `Sectors`: `All sectors`, or the chosen ones by name. `+ Choose` opens a list with `Find a sector`, five rows visible, and `Done`. The list has the 88 divisions of ISIC Rev. 4 and the finer entries
  of `lib/isicNames.ts`, by code; the names there win, the missing divisions are added to that file in the same short style. `Find a sector` looks at names and codes. A stored code without a name reads `ISIC <code>` and stays. Stored as code prefixes in `applicability_rules.sector_codes`.
- With at least one sector: `Also companies whose sector is not known`, on by default (`unknown_sector`). Removing the last sector turns it on again.
- `Countries`: `All countries`, or the chosen ones by name. Typing an English name or a two-letter code and Enter adds one; names are suggested. Unknown: `No country named “<text>”.` Stored as two-letter codes.
- `Companies that report under`: `CSRD`, `SEC`, `ISSB`; other stored regimes stand there too. `None ticked means all companies. Companies whose country or regime is not known are always asked.`
- Everything empty and unknown sectors on: `applicability_rules` is null, unless the untouched field stored it otherwise.

### Checks (Number, Amount and Percent only)

`A value is sent to review when it differs by more than` … `% from last year’s value` (`prior_change_max`, standard 50, empty means never) and `% from another source` (`cross_source_tolerance`, standard 1).

### Review

`High risk: read twice, and a second person confirms each review` (`high_risk`) and `Accept without a person from a confidence of` … `%` (`auto_accept_min`, standard 90), which counts for high risk fields too.

### Numbers

Typed in percent, stored as a fraction. A comma counts as the decimal point. Not a number, below 0, or above 100 for the last two: `Enter a number from 0 to 100.`; for last year's value, which may exceed 100: `Enter a number of 0 or more.`
On save with a wrong input in `More settings`, nothing is stored, the part opens and the first wrong input gets the focus. Inputs that do not show (another type) are not checked and keep their stored value.

### Names of the controls (as a screen reader says them)

- Groups with a heading: `Where the answer comes from`, `Reading`, `Applies to`, `Checks`, `Review`. The two answers of the first are radio buttons named by their text; `Yes when` is a select with the three texts as options; the number beside it is `How many`;
  the fields to tick are checkboxes named by the field.
- Number inputs: `from last year’s value`, `from another source`, `Accept without a person from a confidence of`.
- Document order: buttons `Move <type> up` and `Move <type> down`, for example `Move Sustainability report up`; the visible sign is an arrow.
- Text inputs: `Add a tag`, `Add a country`, `Find a sector`. A chosen tag, sector or country has a button `Remove <name>`, for example `Remove Germany`. The button `+ Choose` stands in a group named `Sectors`; the sectors in the list are checkboxes named by the sector.
- Everything else is a checkbox or button named by its text above.

## Reading a field

Under the existing details, a heading `More settings` and only what differs from the standard; without a difference no heading:
`Made from` (`Yes when all of these are yes: <names>`, `Yes when one of these is yes: …`, `Yes when at least <n> of these are yes: …`, for a rule the form cannot show `A rule over <names>`), `XBRL tags`, `Other documents and sections` (`Not read`, when 7 above holds),
`Sectors` (names, then `; also companies whose sector is not known` when that is on), `Countries`, `Reports under`, `Change from last year` (`Sent to review above <n> %` or `Never sent to review`),
`Difference from another source` (`Sent to review above <n> %`), `Review` (`High risk: read twice, and a second person confirms each review` and, on its own line, `Accepted without a person from a confidence of <n> %`).
`Document type` joins the types with `, then ` when an order is set. A field made from other fields by such a rule shows no document type, XBRL tags or other documents.

## Search by technical id

`Find a schema` also keeps the schemas whose id contains the text, ignoring case. A row found only by its id shows `Technical id <id>` on a second line under its name and is higher than the others; the window keeps its height.
Open drafts are not found by id. The help text beside `No schema named` reads `The search looks at schema names, field names and technical ids.`

## A draft's file

The line under a schema's name ends with ` · read from <file name>` when the schema was saved from a draft of an uploaded document. The name is a link (`FileLink` with `open`): a PDF opens in a new tab, Word and HTML files are saved. It stays for later versions and after the release.
A schema from a description, the library or a copy has no such text.
New `GET /api/extraction/schemas/{id}/source` for every signed-in role: `{draft_id, file_name}` of the newest saved draft with a document for this schema, else `null`; an unknown schema is `404`, `Schema not found`. The file comes from today's
`GET /api/extraction/schema-drafts/{draft_id}/document`, which for saved drafts no longer ends after 30 days.

## Backend

`applicability_rules.unknown_sector` = `exclude` of a **field** is stored today but not used; only the schema's default is. From now on such a field is not asked for a company without a sector code. No shipped schema sets it on a field.
No migration and no new column.

## Differences from the prototype

1. `High risk: read twice, and a second person confirms each review` replaces `High risk: read twice, always checked by a person`, and the confidence stays open for such a field. ARP accepts a high risk value without a person when both
   readings agree and every check passes; sending all of them to review would send most values of the shipped schemas there.
2. `Read other documents and sections when these are missing` replaces `Search the other documents when these give no answer`. ARP does not look further after an empty answer.
3. The order list says whether all ticked types or only the first available one is read, since ARP does both, depending on the field.
4. The list of sectors is the official one with names, not the eleven examples.
5. Excluded keywords, which came after the prototype, stay where they are.

## Slices

One pull request.

## Acceptance

Unless a row says otherwise: the app as `backend/scripts/e2e_stack.sh up` starts it, role `analyst`, 1440 × 960, schema ids made unique by a random suffix. `S` is an unreleased, unused schema v1 with `A` (`Total capex`, amount, EUR),
`B` (`Green capex`, amount, EUR), `Y1` (`Target is set`), `Y2` (`Year is named`) and `Y3` (`Plan exists`), the last three yes or no; no settings beyond the needed ones. "Edit B" is: open `#/transition/workbench/<S>`, choose the field, `Edit field`. "Stored" is the field in `GET /api/extraction/schemas/<S>`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `S` | edit B | button `More settings` with `aria-expanded="false"` and the text `Standard`; no input named `XBRL tags` is visible | holdout |
| AC-2 | `S` | edit B, open `More settings`, close it, change the instructions, `Save` | the stored B differs from before only in `extraction_instructions` | holdout |
| AC-3 | `S` | edit B, open, add the tags `ifrs-full:CapitalExpenditure` and `esrs:GreenCapex`, choose the sector `Iron and steel`, add the country `Germany`, tick `CSRD`, set last year's value to `30`, tick high risk, `Save`, reload | stored: `xbrl_tags` both in this order; `applicability_rules` `sector_codes` [`241`], `countries` [`DE`], `regimes` [`CSRD`]; `check_config.prior_change_max` 0.3; `high_risk` true (journey: set) | holdout |
| AC-4 | B as after AC-3 | edit B | the closed line reads `High risk · 2 XBRL tags · 4 more` | holdout |
| AC-5 | B as after AC-3 | choose B, not in the editor | heading `More settings`; `Sectors` `Iron and steel; also companies whose sector is not known`; `Countries` `Germany`; `Change from last year` `Sent to review above 30 %` | holdout |
| AC-6 | `S` | choose A | no heading `More settings` | holdout |
| AC-7 | B with `source_doc_types` [`annual_report`, `sustainability_report`], no routing | edit B, open, `Move Sustainability report up`, `Save` | before the click `All of these are read. Move one to set an order.`, after it `Only the first of these that a company has is read.`; stored `document_routing` `{doc_types: [sustainability_report, annual_report], sections: [], fallback: true}` and `source_doc_types` [`sustainability_report`, `annual_report`] | holdout |
| AC-8 | B as after AC-7 | edit B, open, untick `Read other documents and sections when these are missing`, `Save` | stored `fallback` false and the same `doc_types`; the closed line of the editor reads `Only these sources` | holdout |
| AC-9 | B with `source_doc_types` as in AC-7 | edit B, change only the name, `Save` | stored `source_doc_types` unchanged, `document_routing` null (must not change) | holdout |
| AC-10 | `S` | edit B, open, set the confidence to `150`, close `More settings`, `Save` | the part is open, `Enter a number from 0 to 100.` stands at the input, which has the focus; stored B is unchanged | holdout |
| AC-11 | `S` | edit B, open, set the confidence to `92,5`, `Save` | stored `auto_accept_min` 0.925 | holdout |
| AC-12 | `S` | edit B, open, empty last year's value, `Save` | stored `prior_change_max` null; reading B shows `Change from last year` `Never sent to review` | holdout |
| AC-13 | `S` | edit B, open, tick high risk, set the confidence to `95`, `Save` | stored `high_risk` true, `auto_accept_min` 0.95; reading B shows both texts under `Review` | holdout |
| AC-14 | `S` | edit Y3, open, `Work it out from other yes or no fields, without the model`, `at least … are yes` with `2`, tick both fields, `Save`, reload, choose Y3 | stored `derived_rule` has `any_of` [Y1, Y2] and `min_true` 2; reading shows `Made from` `Yes when at least 2 of these are yes: Target is set, Year is named` (journey: made from fields) | holdout |
| AC-15 | Y3 as after AC-14 | edit Y3, open, `Read it in the documents`, `Save` | stored `derived_rule` null | holdout |
| AC-16 | Y3 as after AC-14 | edit Y1, open | the second choice is disabled; `Plan exists is made from this field.` | holdout |
| AC-17 | `S` | edit Y3, open, the second choice, tick nothing, `Save` | `Tick at least one field.`; stored Y3 is unchanged | holdout |
| AC-18 | Y3 stored with `derived_rule` `{all_of: [Y1], any_of: [Y2]}` | edit Y3, open, change the instructions, `Save` | `This field has a rule that this form cannot show. It is kept.`; stored `derived_rule` unchanged | holdout |
| AC-19 | `S` | edit Y3, open; edit B, open | Y3: no heading `Checks`; B: heading `Checks`, no heading `Where the answer comes from` | holdout |
| AC-20 | `S` | edit B, open, type `Atlantis` in `Countries`, Enter | `No country named “Atlantis”.`; no country is added | holdout |
| AC-21 | B stored with `sector_codes` [`9999`] and `regimes` [`NFRD`] | edit B, open, tick `SEC`, `Save` | `ISIC 9999` and a ticked `NFRD` show; stored `sector_codes` [`9999`], `regimes` [`NFRD`, `SEC`] | holdout |
| AC-22 | a field with `sector_codes` [`35`], `unknown_sector` `exclude`; companies without a code, with `3510`, with `2410` | plan the fields of each company | not applicable, asked, not applicable; with `unknown_sector` `include` the first is asked | unit |
| AC-23 | `S` whose name does not contain its id | type the id without its first four characters, in upper case, in `Find a schema` | `S` is listed with `Technical id <id>`; typing its name lists it without that text | holdout |
| AC-24 | the fixture PDF of schema-from-document, uploaded as `Green guide.pdf` | open the finished draft, click the file name | the line under the name ends with `read from Green guide.pdf`; the click opens a second tab; the address in the link's `href` answers `200` with `application/pdf` (journey: file) | holdout |
| AC-25 | `S` | open S; `GET …/schemas/<S>/source` | no `read from`; `200` with `null` | holdout |
| AC-26 | a saved draft with a document, 31 days old | `GET …/schemas/<id>/source`, then its document | `200` each; `GET …/schema-drafts/<draft_id>` stays `404` | unit |
| AC-27 | 390 × 844, B as after AC-3 | edit B, open | `document.documentElement.scrollWidth` ≤ 390 | holdout |
| AC-28 | dark and light, 1440 px | compare with the 13 boards | same groups, order and texts, apart from the listed differences; no boxes around content | evaluator |
| AC-29 | B as after AC-3, v1 released, role `viewer` | choose B | no `Edit field`; the texts of AC-5 | holdout |
| AC-30 | `S`; Y3 with `all of these are yes`, then `one of these is yes`, both fields ticked | save each | stored `derived_rule` `all_of` [Y1, Y2], `any_of` [], `min_true` null; then `all_of` [], `any_of` [Y1, Y2], `min_true` null | holdout |
| AC-31 | as AC-14 | `at least … are yes` with `3`, both ticked, `Save` | `Enter a number from 1 to 2.`; stored Y3 is unchanged | holdout |
| AC-32 | Y3 as after AC-14 | edit Y3, choose the type `Text`, `Save` | stored `data_type` `string`, `derived_rule` null | holdout |
| AC-33 | Y3 as after AC-14 | edit Y1, choose the type `Text`, `Save` | `Plan exists is made from this field. Change that field first.`; stored Y1 is unchanged | holdout |
| AC-34 | `S` whose A has the rule `Total capex needs Plan exists` | edit Y3, open | the second choice is disabled; `Total capex uses this field in a rule.` | holdout |
| AC-35 | `S` | edit B, open, choose the sector `Iron and steel`, untick `Also companies whose sector is not known`, `Save`; edit B again, remove the sector, `Save` | first stored `sector_codes` [`241`], `unknown_sector` `exclude`, and the closed line reads `1 sector`; then stored `applicability_rules` null | holdout |
| AC-36 | — | open `+ Choose` | the list has all 88 two-digit codes of `arp/emerging_themes/reference/isic4_divisions.csv`, each once | unit |
| AC-37 | `S` | edit B, open, set the value from another source to `2`, `Save` | stored `cross_source_tolerance` 0.02; reading shows `Difference from another source` `Sent to review above 2 %` | holdout |
| AC-38 | the schema of AC-24, v1 released, v2 saved with a changed field | open it | the line under the name still ends with `read from Green guide.pdf` | holdout |
| AC-39 | B with the heading `Investments` and no document type | edit B, open, untick `Read other documents and sections when these are missing`, `Save` | stored `document_routing` `{doc_types: [], sections: [Investments], fallback: false}`; the closed line of the editor reads `Only these sources` | holdout |
| AC-40 | B with two ticked types and an order | edit B, open, `Read all of these`, `Save` | the line reads `All of these are read. Move one to set an order.`; stored `source_doc_types` both, `document_routing` null | unit |
| AC-41 | `S` | edit B, open, type `Atlantis` in `Countries`, click `Save` at once | the form stays open with `No country named “Atlantis”.` and the focus in the input; nothing is stored | unit |

Must not change: AC-2, AC-9 and all rows of `2026-12-22-schema-workbench-a.md`.
