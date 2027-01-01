# Page reading and fact vocabulary: read whole report pages, measure accuracy, store facts per object

Status: Draft 2026-12-22, waiting for the owner's approval
Slug: `page-reading-fact-vocabulary`
Risk: slices 1, 2, 4 and 5 `risk:normal`; slice 3 `risk:high` (Alembic revision with two new columns).
Size: `L`, five slices, one PR each. Order: 1 → 2 → 4 → 5; 3 at any time before 4. Each PR says
`Spec: page-reading-fact-vocabulary` and lists its rows in a line `Rows: AC-…`.
Depends: slice 4 needs `sector-schemas` slice 1 (units per unit, `source_field_id`; merged, #877), and slices 4 and 5 each merge
after the `sector-schemas` slice that touches the same constants, if one is open.

## Summary

For ESG and proxy voting analysts who today buy company data from a vendor. ARP reads whole report pages, as image and
text, instead of at most 12 passages, and proves with the companies' own XBRL figures which way of reading is more
accurate. On top of that, a topic such as cement or executive pay is described once as object types with a fixed list
of features; ARP then collects every stated fact per object with value, unit, year, page and quote, read twice by two
different models. Scoring stays separate and comes later.

## Basis (v2 `main` 731311d61)

- `field_evidence` (`arp/extraction/field_graph.py`) hands the extractor the best `evidence_max_chunks` passages
  (default 12) with their context window. The extraction roadmap (2026-11-01) found table figures wrong in every
  setup.
- `render_page` (`arp/ingestion/pdf_page.py`) renders a PDF page as PNG, and every model client takes `images`. Today
  a page image is only used to re-check a value whose quote was not found (`vision_check.py`).
- A field with `xbrl_tags` takes the filer's tagged value before any model call (`_try_tagged`). Nothing compares the
  model's reading with the tagged value.
- `ExtractedField.qualifiers` and `fx_rate_ref` exist on the run result, but `field_observations` has no column for
  them. A current fact is unique per company, field, period and `basis`. Two values that differ only in gross and net
  have the same key: one becomes the fact, the other a conflict in review.
- Rows per list item exist for transition plans (`plan_extraction.py`): one model call returns items, `basis` names
  the item (`target:…`), every row goes to review as `unverified_list_item` because nothing reads it twice.
- FX: `arp/normalise/fx.py` crosses Federal Reserve G.5A annual averages through USD (`fx_v1.csv`).
- Outside evidence (owner's doc-eval test, 2026-12-22): Gemini reading PDF pages reached 201 of 201 figures for 30 US
  reports and 99.67 % for 230, against XBRL. Reading facts for a cement topic gave about 760 facts per report at about
  2 USD, all with a quote on the page. Its accuracy per fact was not measured.

## Decisions taken

By the owner on 2026-12-22: proxy voting and further ESG topics run in parallel; after cement come power, steel and
chemicals; a person checks 150 facts per topic; the model version is fixed and changes only after a regression test;
new values use ECB annual averages, stored values keep the Fed rate and show their source.

Defaults, open to change before approval:

1. **Page reading is a setting, off by default.** A project turns it on. The app default changes only in a later PR
   that cites the measurement of slice 2.
2. **Image and text together.** The page's text stays in the prompt, so quotes are checked against text as today. A
   figure that is only in the image has no text to match and goes to review.
3. **The measurement never sees the tagged value.** Tagged facts are off during the run and only used for scoring.
4. **A fact is a normal field value.** A feature is a `FieldDefinition` that belongs to an object type. Units, review,
   publishing and exports work as for any field; there is no second fact store.
5. **What makes two facts different goes into `basis`**, in a fixed order. The unique key of the fact table stays.
6. **Two readings by two models**, not three by one: the model clients cache answers and send no temperature, so a
   repeated call to one model returns the same answer.
7. **The fact schemas add to the sector schemas and replace nothing.** No existing field, rule or vote changes.
8. **Real-model runs happen in the working thread, not in CI** (owner, 2026-12-22). CI uses the stand-in model.

## Slice 1: measuring against tagged facts

`arp golden-set tagged --companies <file> --documents-dir <dir> [--schema-file <file>] [--reading passages|pages]
[--out <file>] [--baseline <file>] [--min-precision <0..1>] [--min-coverage <0..1>]`. `--reading` arrives with slice
2.

- `--companies` is a JSON array of `CompanyRef`; documents lie in `<dir>/<company_id>/` as for `golden-set precision`.
- The default schema is the bundled `arp/golden_set/data/key_financials.json`, id `sch_key_financials`, with seven
  currency fields in USD or EUR as reported, group level: revenue, operating income, net income attributable to the
  parent, cash flow from operating activities, capital expenditure, total assets, total equity attributable to the
  parent. Each has US GAAP and `ifrs-full` tags. It is not a preset. The fields have no target unit, so a value is
  compared in the report's own currency.
- **Expected value:** the tagged fact for the company's latest planned period, from SEC companyfacts (with a CIK) or
  an ESEF filing in the folder (`.xhtml` or `.zip`), the same sources `_load_fact_source` uses. ESEF files are removed
  from the documents that are read. A field without a tagged fact is not scored. A company without any scored field is
  listed as `skipped` with the reason `no tagged facts`; one whose folder holds nothing else to read as `no
  documents`.
- **Run:** `_extract_company` with `xbrl_facts_enabled` off, no history, the settings of the app.
- **Score per field:** `right` (the value for that period, after its scale word, is within 0.5 % of the tagged value
  and the currency is the same; for capital expenditure the sign is ignored), `wrong` (another value), `missed`
  (none). A printed `$` without a country counts as the tagged fact's currency when that is USD, CAD or AUD. This is
  for scoring only; stored values keep today's rule.
- **Report:** `precision` = right ÷ (right + wrong), `coverage` = (right + wrong) ÷ scored, `error_upper_bound` =
  upper end of the two-sided 95 % Wilson interval of wrong ÷ (right + wrong), cost in USD per company, extractor and
  verifier model, reading. Every wrong and missed value is listed with company, field, expected and read value and
  page; the `--out` file also has the result of every scored field.
- `--baseline` names an earlier `--out` file. The command exits 1 when, on the fields scored in both files, fewer are
  right than before. This is the regression test for a model change.
- Exit 1 too when a `--min-…` limit is missed or nothing was scored.

**Fixed model version.** A model name that ends in `-latest` is refused: by `Settings` for every setting that names a
model, by `StepSettings` and by Argus profiles, with the message `Use a fixed model version, not <name>.` The rule
applies when a profile, a project's settings or a run is created or changed. Stored profiles, projects and runs still
load; a new run that would use such a name is refused with the same message.

## Slice 2: page reading

Setting `evidence_reading: "passages" | "pages"` (default `passages`) and `evidence_max_pages: int` (1 to 20, default
6), both in `Settings` and `StepSettings`. An Argus profile and a project's own settings get `reading` and
`pages_per_field`, null for "the app's setting", with the labels "What the model reads" (choices "Best passages",
"Whole pages") and "Pages per field".

With `pages`, for every field that reaches a model, except the list fields of the transition plan preset:

- **Which pages.** The search runs as today but asks for four passages per page wanted (`4 × evidence_max_pages`, at
  most 50), and never for fewer than `evidence_max_chunks`. The passages count in the order of the whole ranking, also
  those from outside the ranked sections; a numeric field's best table counts right after the best passage. Pages are
  taken in the order of their best passage until `evidence_max_pages` are found. A passage across a page break counts
  for the page it starts on. In the prompt the pages stand by document and page number.
- **What a page is.** One evidence block with the page's whole text, passage id `page:<doc_id>:<page>`, and the page
  as PNG (`render_page`, full scale). The block header names its image: `image=<n>`, counted from 1.
- **Without an image.** When the PDF is not on disk or the page does not render, the block has text only.
- **Documents without pages** (HTML, text) keep today's passages: those among the first `evidence_max_chunks` of the
  ranking. Pages and passages can stand in one prompt. A company with only such documents is read as with `passages`.
- **Who sees the images:** extractor, group call, blind reader, verifier and adjudicator, all the same blocks and
  images. A group call sends at most `2 × evidence_max_pages` pages.
- The evidence gate does not run on pages. The page image check (`vision_fallback_enabled`) works as today.
- The barrier rule book and theme runs always read passages, whatever the setting says. `golden-set precision` follows
  the app's settings, as it does for every other setting.
- A quote is checked as today against the pages shown from its document, and the citation gets the page where it was
  found. A value whose quote is on none of them is `not_grounded` and goes to review as today.
- The stored trace of a model call lists, for a page, the ranked passages that stand on it.
- Batch mode with a Claude model splits a flush into batches of at most 240 MB (the API takes 256 MB).
- `input_settings` contains the two values only when `evidence_reading` is `pages`, so existing input hashes stay.

**Measurement.** Before the PR of this slice merges, the working thread runs slice 1's command with `passages` and
with `pages` on the PDF annual reports of 30 US filers, and puts both reports into the PR.

Changed on 2026-12-23: the slice merges without this comparison, because real-model runs are stopped. It is still
owed: nobody sets `evidence_reading` to `pages` for a project or as the default before both reports exist and the
owner has seen them.

## Slice 3: what is stored with a value

One Alembic revision: `field_observations.qualifiers JSONB NOT NULL DEFAULT '[]'` and `field_observations.fx_rate_ref
TEXT NULL`, both with existence guards. No backfill, no other table changes.

- The importer writes the row's `qualifiers` and `fx_rate_ref`. Existing rows keep `[]` and null.
- A null `fx_rate_ref` next to an `fx_rate` means the Federal Reserve table. The value detail on the run page shows
  the source in words: `ECB annual average 2024` or `Federal Reserve annual average 2024`.
- The run's CSV export gets two last columns, `qualifiers` (joined with `; `) and `fx_rate_ref`.
- **ECB rates.** `tables/fx_v2.csv` holds units of the currency per EUR, annual averages of the ECB reference rates
  (series `EXR.A.<currency>.EUR.SP00.A`), for USD and the nine other currencies of `fx_v1` for 2019 to 2025. `rate()`
  crosses through EUR and returns the ref `fx_v2:<from>-><to>:<year>`. Conversions the Data Hub makes when it shows a
  value use the same function and so the ECB rates. `fx_v1.csv` stays in the repo only so an old reference can be
  looked up. A year missing in the table gives no converted value, as today, with the note `no FX rate EUR 2018 in
  fx_v2`.
- A value from an earlier run may be converted with `fx_v1` and the new one with `fx_v2`. The checks that compare them
  (rejected before, changed since the last decision) compare the amounts before conversion when currencies and year
  match, so the new table alone never makes a value look changed.
- Expected test changes: the `fx_v1` references, rates and the missing-rate text in `tests/test_normalise_fx.py` and
  `tests/test_normalise_value.py`.

## Slice 4: object types

**Schema.** `DataPointSchema.object_types: list[ObjectType]`, and on a field `object_type: str | null` and
`distinguish: dict[str, list[str]]`. All are left out of the stored definition while unset, so existing definitions
keep their content hash.

`ObjectType`: `type_id` (`[a-z][a-z0-9_]*`), `name`, `description` (what is one object, how it is named),
`search_queries` (1 to 8), `counter_queries` (0 to 8, how a report says that there is none), `doc_types` (empty: all),
`standard_refs` (for example `ESRS E1-6`), `max_pages` (1 to 20, default 14), `dated` (default true).

`distinguish` names what separates two values of one feature, with the allowed answers. Keys, in this order: `level`
(`group`, `segment`, `region`, `country`, `site`, `product`), `net` (`gross`, `net`), `gas` (`co2`, `co2e`), `per`
(what a rate is divided by, for example `t_cementitious`), `s2` (`location`, `market`). `per` allows any ids of
`[a-z0-9_]+`. The question names the keys of a field in the order the answer format has them, whatever the order in the schema: a
model writes them in that order and leaves out a key it has passed (amended 2027-01-01).

A schema is refused when an object type has no field, a field names an unknown object type, a `distinguish` key or
value is not in the list above, or a field of an object type has typed rules, `xbrl_tags`, `derived_rule`,
`computed_from`, `planned_field_id` or the checks `part_of`, `sum_of`, `le_of`, `ratio_of`. The error names the field
or type. Range and sign checks work. A project copy keeps the object types. The registry counts `object_types` as
content: a changed query gives a new schema version.

**Reading.** Per company and object type with at least one applicable field:

1. **Pages.** The search runs over the queries and the counter queries together and takes `max_pages` pages as in
   slice 2, whatever `evidence_reading` says. In addition, all documents without pages together give at most their
   best 24 passages. No evidence: every field is `not_found` with reason `no_passage`.
2. **First reading** by the extractor model, one call: a list of objects with a `name` as printed, an optional
   `same_as` and facts. A fact has the field, value, unit as printed, the reporting year the figure is for, page,
   quote (at most 30 words) and an answer for each `distinguish` key of its field, or null when the report does not
   say. An answer outside the field's list counts as null; a fact for a field that is not of this object type is
   dropped. The prompt lists the slugs of this object type in the `basis` of the company's current `company_facts`,
   without repeats and sorted, and asks to put one into `same_as` for the same object. For `target` and `project` the
   year stays empty: base, target and start years are features of their own. An object type says so with `dated:
   false` (default true).
3. **Second reading** by the verifier model: the same prompt and pages, without the first answer. When both roles are
   set to the same model there is no second reading and nothing is confirmed.
4. If a call fails or its answer never fits, the evidence is split into two halves and each half is read once. The
   halves are cut from the blocks, pages and passages, in prompt order. The facts of a half that answers are kept.
   When a half of the first reading fails, every field without a fact is `not_found` with `extraction_failed` and in
   review, as today; when both fail, there is no second reading. A failed second reading confirms nothing.

Object types are read again in every run; answer reuse does not apply to them. When a run is resumed, an object type
whose fields all have a checkpoint is not read again.

**One fact, one row.** Per fact of the first reading:

- `basis` = `object:<type_id>:<slug>` followed by `:<key>=<value>` for each answered key in the order above, for
  example `object:emissions:group:level=group:net=net`. The slug is `same_as` when that is in the list given to the
  model, else the object name in lower case ASCII, other runs of characters as one `-`, at most 60 characters. When
  the name is longer or leaves nothing, the slug ends in `-` and the first 8 hex digits of the name's sha256, within
  the 60. `object:` joins `LIST_ITEM_BASES` and both frontend constants `LIST_BASIS` (`lib/reviewKeys.ts`,
  `lib/walkthrough.ts`), so every fact has its own review item.
- `confidence` is 1.0 for a confirmed row and 0.5 for any other; the models give none. `provenance` names both models.
- `object_type` and `object_name` (always the printed name) are new optional keys on `ExtractedField`.
- `qualifiers` also gets each answered key as `<key>=<value>`, and `period_assumed` when a `dated` type has no year.
- `period_end` is the company's fiscal year end in the stated year; without a year the latest planned period.
- The answer names no document. The quote is looked for in all blocks of the prompt, first in those with the stated
  page number; the block where it is found gives the citation's document and page.
- Grounded means the quote is found and, for a numeric field, contains the value as printed. Otherwise `not_grounded`.
- An unanswered key that the field asks for gives the reason `check_failed` and the note `The report does not say:
  <keys>.`
- **Confirmed** means the second reading has a fact with the same field, period and answers and the same value
  (numbers after conversion, relative difference up to 1e-6; without a converted value the printed number after its
  scale word, with the same printed unit; text without case and outer spaces). The second fact must also have the
  same slug, or its quote must overlap the first one's in the document, because equal values repeat between objects
  (three pay metrics with 25 % each). One second fact confirms at most one row.
  Note: `Both readings agree.` Otherwise the reason `unverified_list_item`, note `Only the first reading found this.`
- A second fact that confirms nothing but has the field, period and `basis` of a row does not become a row: its value
  goes into that row's `alternatives`, the row gets the reason `conflict` and the note `The readings differ.`
- Any other fact that only the second reading found becomes a row too, with `unverified_list_item` and the note `Only
  the second reading found this.`
- Two facts of one reading with the same field, period and basis: the same value is one row; with different values the
  first is kept, the others are its `alternatives`, and the row has the reason `conflict`.
- The prompt names a field's excluded keywords and its rules that apply during extraction. A quote with an excluded
  keyword goes to review (`cites_excluded_keyword`); a broken rule starts no reading of the field on its own.
- The prior-period jump check compares an object row only with rows of the same `basis`.
- Routing is as for any field: a confirmed, grounded row of a released and audited field is accepted, everything else
  goes to review. A field without any fact is one `not_found` row without an `object_type`.

List rows are not in the project's Results table, as today.

## Slice 5: two vocabularies, the object view and the sample

**Presets** `sch_facts_cement` and `sch_facts_pay` (lists below), each from a data file under `arp/presets/data/`,
registered after the existing presets. Definitions are written by the builder from the named standard and reviewed in
the PR. All fields are `required: false` and `high_risk: false`. "Year features" are those whose id ends in `_year`.
`MJ` (0.000277778 MWh) is added to the unit table.

**Object view.** On `#/argus/run/<id>`, fields with an object type are not columns of the grid. The name of a company
with at least one row for such a field, a fact or `not_found`, is a button; it opens below the grid the heading "Facts
by object" with the company's name and one block per object (type and name), with a table Feature, Year, Value,
Distinction, Status, Page. "Distinction" shows the answers in words (`net, CO2e, per t cementitious`), "Status" is
`Accepted`, `Needs review`, `Approved`, `Corrected` or `Rejected` (an escalated or held row is `Needs review`), "Page"
opens the source on that page. A row that needs review has the button `Approve`, which approves its review item with
the usual reason `confirmed`; every other decision stays on the review page. A filter "Needs review" keeps only open
rows. This goes by the field in the run's schema: a `not_found` row of such a field is not a column either. Below the
blocks one line names them: `Not found: <feature names>`; for a company without any fact that line is all there is.
The blocks share one scroll window, and more than ten facts get a search over object and feature names (`DESIGN.md`).
Fields without an object type are shown as today.

**Sample.** `arp golden-set fact-sample --run <id> --size 150 --seed <n> --out <csv>` draws rows with an object type
and a value at random from one run (all of them when there are fewer) and writes company, object, feature, year,
value, unit, distinction, quote, page, item key and an empty column `right`. A person writes `yes` or `no`. `arp
golden-set fact-sample --score <csv>` prints right, checked, share right and the lower end of the two-sided 95 %
Wilson interval; it exits 1 when a row is empty or holds anything else.

**Golden command.** `arp golden-set facts --schema <preset id> --cases <file> --documents-dir <dir> --out <file>
[--min-found <0..1>] [--min-grounded <0..1>] [--min-confirmed <0..1>]` runs one schema for the companies of the case
file. A case is `{company, field_id, year, distinguish, value, unit}`; `company` is a `CompanyRef` and its documents
lie in `<dir>/<company_id>/`, as in `golden-set precision`. All cases of one company use one run. It is found when a
row has the same field and year, the same answers for the keys the case names, and the value (numbers ±0.5 % after
conversion, else equal; a printed `$` counts as in slice 1). The report gives found, rows with a value, share
grounded, share confirmed and USD per company; a missed limit exits 1.

## Cost

Estimate, to be replaced by the measured cost of slice 2: a page costs about 2,000 to 2,500 input tokens as image plus
text. At 0.75 USD per million tokens, six pages cost about 0.01 USD per reading. The doc-eval test paid about 2 USD
per report for all facts of a sector topic with three readings.

## Non-goals

- No yes/no indicator is replaced and no vote or score is derived from the new facts. That is a later spec.
- No editor for object types in the app; they come from the presets and from schema JSON over the API.
- No power, steel or chemicals vocabulary yet; they are the next presets after cement is checked.
- No change to the transition plan preset, the barrier rule book, theme runs or the `golden-set precision` command
  itself.
- No recalculation of stored values with ECB rates.
- No change to how a printed `$` is stored: it stays ambiguous, so US pay amounts printed that way go to a person.
- No unit conversion between distinctions (gross to net, CO2 to CO2e).

## Object types and features

Types: n = number, % = percentage, cur = currency amount, y/n, text, enum. `level` allows all six answers unless
listed.

**`sch_facts_cement`** (ISIC 2394; documents: `sustainability_report`, `annual_report`, `10-K`, `transition_plan`)

| Object type (one object is) | Feature | Type, unit | Distinguish |
|---|---|---|---|
| `emissions` (the group or a named part of it; ESRS E1-6) | `fc_scope1_t` | n, tCO2e | level, net, gas |
| | `fc_scope2_t` | n, tCO2e | level, s2 |
| | `fc_scope3_t` | n, tCO2e | level |
| | `fc_scope1_intensity` | n, tCO2e/t | level, net, gas, per: t_cementitious, t_cement, t_clinker |
| `target` (one stated climate target; ESRS E1-4) | `fc_target_scopes` | enum: s1, s2, s1_2, s3, s1_2_3 | |
| | `fc_target_kind` | enum: absolute, intensity | |
| | `fc_target_reduction_pct` | %, 0 to 100 | net |
| | `fc_target_base_year`, `fc_target_year` | n | |
| | `fc_target_sbti_validated` | y/n | |
| `production` (the group or a named part of it) | `fc_clinker_t`, `fc_cementitious_t` | n, t | level |
| | `fc_clinker_factor_pct`, `fc_alt_fuel_pct` | %, 0 to 100 | level |
| | `fc_thermal_energy_intensity` | n, MWh/t | level, per: t_cementitious, t_cement, t_clinker |
| `project` (one named decarbonisation project; ESRS E1-3) | `fc_project_technology` | enum: ccs, alternative_fuel, clinker_substitution, renewable_power, efficiency, other | |
| | `fc_project_status` | enum: operating, building, decided, planned | |
| | `fc_project_capex` | cur | |
| | `fc_project_abatement_t` | n, tCO2e | |
| | `fc_project_start_year` | n | |

**`sch_facts_pay`** (all sectors; documents: `DEF-14A`, `annual_report`, `10-K`, `other`)

| Object type (one object is) | Feature | Type, unit | Distinguish |
|---|---|---|---|
| `pay_component` (salary or one named incentive plan) | `fp_component_kind` | enum: base, short_term, long_term, pension, other | |
| | `fp_component_instrument` | enum: cash, shares, options, mixed | |
| | `fp_component_target_pct_of_base`, `fp_component_cap_pct_of_target` | % | |
| | `fp_component_performance_years`, `fp_component_vesting_years` | n | |
| | `fp_component_payout_pct_of_target` | % | |
| `pay_metric` (one performance measure in one plan) | `fp_metric_class` | enum: financial, share_price, climate, other_esg, strategic | |
| | `fp_metric_integration` | enum: weight, multiplier, underpin | |
| | `fp_metric_weight_pct` | %, 0 to 100 | |
| | `fp_metric_multiplier_min`, `fp_metric_multiplier_max` | n | |
| | `fp_metric_target_level` | enum: group_target, milestone, operational | |
| | `fp_metric_quantified`, `fp_metric_method_published` | y/n | |
| `executive` (one named executive) | `fp_exec_role` | enum: ceo, cfo, other | |
| | `fp_exec_total_pay`, `fp_exec_base_salary` | cur | |
| | `fp_exec_ownership_multiple` | n | |
| `pay_safeguard` (malus, clawback, severance limit or ownership guideline) | `fp_safeguard_kind` | enum: malus, clawback, severance_cap, ownership_guideline | |
| | `fp_safeguard_applies` | y/n | |
| | `fp_safeguard_limit_years` | n | |

## Test setup

Superseded: `review-export-correctness` AC-9 and, if its hidden test names the columns, `argus-run-backend` AC-42
(header of 17 columns; now 19, the first 17 unchanged) with slice 3, and the exact-list form of `sector-schemas` AC-29
with slice 5.


Stand-ins answer model calls by output model name; the page prompt is checked in the stand-in's call log, which from
slice 2 on also records the number of images per call. A small PDF of 8 pages with one figure per page, made in the
test, serves slice 2. The object readings use the output model `ObjectReading`: `{objects: [{name, same_as, facts:
[{field_id, value, unit, year, page, quote, answers: {<key>: <value>}}]}]}`; the second reading uses the subclass
`ObjectSecondReading` with the same keys, so each has its own stand-in file. The public reports for the golden rows
are not in the repo; the PR names title, URL and sha256 of each file.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | one company, 7 tagged facts for 2025; the stand-in reads 5 right, 1 with another value, 1 not | `golden-set tagged` | output has right 5, wrong 1, missed 1, precision 83.3 %, coverage 85.7 % | unit |
| AC-2 | 1 | 54 right, 0 wrong | same | `error_upper_bound` is 6.6 % | unit |
| AC-3 | 1 | tagged revenue 1000; read value 1004, then 1006 | same | `right`, then `wrong` | unit |
| AC-4 | 1 | tagged capital expenditure 250; read value -250 | same | `right` | unit |
| AC-5 | 1 | a company without tagged facts | same | listed as `skipped`, reason `no tagged facts`; not in any count | unit |
| AC-6 | 1 | a folder with a PDF and an ESEF package | same | the expected value comes from the package; no prompt contains text of the package | unit |
| AC-7 | 1 | a field with a tagged fact | same | the stand-in log has a model call for that field | unit |
| AC-8 | 1 | a baseline with 6 right; now 5 of the same fields are right | with `--baseline` | exit code 1; the output names the field that got worse | unit |
| AC-9 | 1 | the baseline has the same number right | with `--baseline` | exit code 0 | unit |
| AC-10 | 1 | `ARP_LLM_MODEL=gemini-flash-latest` | load the settings | refused with `Use a fixed model version, not gemini-flash-latest.` | unit |
| AC-11 | 1 | analyst | create an Argus profile with `model` `gemini-flash-latest` | `422`; the detail contains `Use a fixed model version, not gemini-flash-latest.` | holdout |
| AC-11a | 1 | a profile with a `-latest` model stored before this change | list the profiles; start a run with it | the list contains it; the run is refused with the message of AC-10 | unit |
| AC-11f | 1 | analyst, `verifier_model` `gemini-flash-latest` | save it in a project's settings; start a run with it | both refused with the message of AC-10 | unit |
| AC-11b | 1 | tagged revenue 1,000,000,000 USD; read value 1.0 with the unit `$ billion` | `golden-set tagged` | `right` | unit |
| AC-11c | 1 | the case of AC-1 | with `--min-precision 0.9`; with `--min-coverage 0.9`; with neither | exit codes 1, 1, 0 | unit |
| AC-11d | 1 | only companies without tagged facts; one whose folder holds only an ESEF package | same | exit code 1, nothing scored; the second is `skipped` with `no documents` | unit |
| AC-11e | 1 | the case of AC-1 | with `--out` | the file lists the wrong and the missed value with company, field, expected value, read value and page (null for the missed one), the cost in USD per company, both model names and the reading | unit |
| AC-12 | 2 | the 8-page PDF, `evidence_reading` `pages`, `evidence_max_pages` 3, the figure on page 5 | extract the field | the extractor call has 3 images; its prompt has 3 blocks `page:<doc>:<n>` in page order, page 5 among them | unit |
| AC-13 | 2 | same | same | the verifier call has the same 3 blocks and 3 images | unit |
| AC-14 | 2 | same, the PDF file is missing on disk | same | 3 page blocks with text, 0 images, the value is found and grounded | unit |
| AC-15 | 2 | same, plus an HTML document that ranks in the first 12 passages | same | the prompt has page blocks for the PDF and passage blocks for the HTML document | unit |
| AC-16 | 2 | `vision_fallback_enabled` false; the figure is only in the page's image, the stand-in returns it with a quote that is not in the text | same | the row is in review with `not_grounded` | unit |
| AC-17 | 2 | `extraction_group_size` 3, `evidence_max_pages` 2, three fields on six pages | same | the group call has 4 pages and 4 images | unit |
| AC-18 | 2 | the evidence gate is on, `pages` | same | the log has no gate call | unit |
| AC-19 | 2 | must not change: `evidence_reading` `passages` | extract the fields of `test_vision_check.py`; call `input_settings` with default settings | same prompts, 0 images; the same dict as on `731311d61` | unit |
| AC-20 | 2 | a run with `passages`, then the same with `pages` | second run with reuse on | the field is asked again, not reused | unit |
| AC-21 | 2 | analyst | `POST` a profile with `reading` `pages`, `pages_per_field` 21 | `422` | holdout |
| AC-22 | 2 | analyst, ESG project | in the browser: open the project's settings, set "What the model reads" to "Whole pages" and "Pages per field" to 8, reload | both settings show the chosen values and are marked as deviating from the profile | holdout |
| AC-22a | 2 | must not change: `evidence_reading` `pages` | the list fields of the transition plan preset; a barrier extraction; a theme run | same prompts as with `passages`, 0 images | unit |
| AC-23 | 2 | the PDF annual reports of 30 US filers, real model | `golden-set tagged` with `passages`, then with `pages` | with `pages`: at least 180 fields scored, precision at least 99 %, coverage at least 95 %, and at least as many right as with `passages` | golden |
| AC-24 | 3 | a database at the revision before | `arp db upgrade` twice | both columns exist; old rows have `qualifiers` `[]` and `fx_rate_ref` null; the second call changes nothing | unit |
| AC-25 | 3 | a run result with `qualifiers` [`estimated`] and `fx_rate_ref` `fx_v2:EUR->USD:2024` | the importer writes it | the `field_observations` row has both values | unit |
| AC-26 | 3 | same run | `GET /api/runs/{id}/export.csv` | the header ends with `qualifiers,fx_rate_ref`; all earlier columns are unchanged | holdout |
| AC-27 | 3 | 100 EUR for 2024, field unit USD | `typed_value` | `fx_rate` is the ECB annual average for 2024, 1.0824 (±0.0001); `fx_rate_ref` `fx_v2:EUR->USD:2024` | unit |
| AC-28 | 3 | 100 GBP for 2024, field unit USD | same | canonical value = 100 × (USD per EUR ÷ GBP per EUR) from `fx_v2.csv` (±0.01) | unit |
| AC-29 | 3 | must not change: a stored fact converted with the Fed rate | upgrade, then read it | same `canonical_value` and `fx_rate` | unit |
| AC-30 | 3 | a result with `fx_rate_ref` `fx_v1:EUR->USD:2023`, one with `fx_v2:EUR->USD:2024`, one for 2022 with `fx_rate` and no reference | open the value detail | `Federal Reserve annual average 2023`; `ECB annual average 2024`; `Federal Reserve annual average 2022` | evaluator |
| AC-31 | 4 | a schema with an object type without fields; one whose field names the unknown type `x`; one whose object field has `xbrl_tags`; one with `distinguish` `{"colour": ["red"]}` | `POST /api/extraction/schemas` | `422` each; the detail names the type or field | holdout |
| AC-31a | 4 | a saved schema with an object type | save it again with one other `search_queries` entry | the version is one higher; the read-back has the new query | holdout |
| AC-32 | 4 | must not change: all presets of `731311d61` | build and dump them | the content hash of every field and schema is the same | unit |
| AC-33 | 4 | both readings: object `Group`, Scope 1 gross 61.3 `Mt CO2e` and net 55.0 `Mt CO2e`, 2025 | extraction | two rows for `fc_scope1_t` with `basis` `object:emissions:group:level=group:net=gross:gas=co2e` and `…:net=net:gas=co2e`, canonical values 61,300,000 and 55,000,000 | unit |
| AC-34 | 4 | those two rows, accepted | the importer writes them | two current `company_facts` rows, no conflict in review | unit |
| AC-35 | 4 | same as AC-33, field released and audited | extraction | both rows are `auto_accept`, note `Both readings agree.` | unit |
| AC-35a | 4 | group gross 61.3 `Mt CO2e` for 2025 and 60 for 2024, one site 0.8 for 2024, all confirmed, field released and audited | same | all three are `auto_accept` | unit |
| AC-35b | 4 | extractor and verifier are the same model | same | one model call; every row has `unverified_list_item` | unit |
| AC-36 | 4 | the second reading calls the object `Heidelberg group` and gives the same facts | same | both rows are still confirmed | unit |
| AC-36a | 4 | three pay metrics with a weight of 25 % each, one sentence per metric; the first reading has EBIT and ROCE, the second ROCE and Free cash flow | same | ROCE is confirmed; EBIT has the note `Only the first reading found this.`, Free cash flow is a row with `Only the second reading found this.` | unit |
| AC-37 | 4 | the second reading gives the answer `net` for the value 61.3, and net 55.0 as well | same | the gross row has the reason `unverified_list_item`, note `Only the first reading found this.`; the net row keeps 55,000,000, has the reason `conflict` and 61.3 in `alternatives` | unit |
| AC-37a | 4 | first reading: metric A, `fp_metric_quantified` yes, page 3; second reading: only metric B, yes, page 9 | same | A has the reason `unverified_list_item` | unit |
| AC-37b | 4 | the second reading fails, also in halves | same | the first reading's rows are kept, all with `unverified_list_item` | unit |
| AC-37c | 4 | the case of AC-37a from an HTML document, the two quotes in different passages | same | A has the reason `unverified_list_item` | unit |
| AC-37d | 4 | both readings: total pay 1,200,000 with the unit `$`; then the second reading 1,300,000 | same | note `Both readings agree.` and still in review with `check_failed`; then reason `conflict` | unit |
| AC-38 | 4 | only the second reading has a fact | same | a row in review with the note `Only the second reading found this.` | unit |
| AC-39 | 4 | a fact with the right quote but another number than in the quote | same | `not_grounded`, in review | unit |
| AC-39a | 4 | two PDFs, both with a page 5; the fact names page 5, its quote is only in the second one | same | the citation has the second document and page 5 | unit |
| AC-40 | 4 | a fact without an answer for `net` | same | `basis` has no `net=`; reason `check_failed`; note contains `The report does not say: net.` | unit |
| AC-41 | 4 | the first reading has two values for one field, period and basis | same | one row with the first value, the other in `alternatives`, reason `conflict` | unit |
| AC-41a | 4 | first reading 61.3, second reading 60.3, same field, period and basis | same | one row with 61.3, 60.3 in `alternatives`, reason `conflict`, note `The readings differ.` | unit |
| AC-41b | 4 | object names of 90 characters that differ only in the last one | same | two slugs of 60 characters that differ | unit |
| AC-42 | 4 | a fact without a year, latest planned period 2025-12-31 | same | `period_end` 2025-12-31, `qualifiers` contains `period_assumed` | unit |
| AC-42a | 5 | the 2025 report states a target of 30 % by 2030 | same | `fc_target_reduction_pct` and `fc_target_year` (2030) have `period_end` 2025-12-31 and no `period_assumed` | unit |
| AC-43 | 4 | both rows of AC-33 in review | approve the gross row | the net row's item is still open | unit |
| AC-44 | 4 | the company's current facts have the `basis` `object:project:lengfurt-plant` for two fields | the next run | the prompt for `project` contains `lengfurt-plant` once in the list of known objects; the prompt for `target` does not contain it. An answer `Lengfurt Plant` with `same_as` `lengfurt-plant` gives that `basis` and `object_name` `Lengfurt Plant` | unit |
| AC-45 | 4 | the call over 14 pages fails, the calls over 7 pages answer | extraction | the facts of both halves are rows | unit |
| AC-45a | 4 | the call over 14 pages and one half fail, the other half has facts for one of two fields | same | that field has its rows; the other is `not_found` with `extraction_failed`, in review | unit |
| AC-45b | 4 | the first reading fails, also in both halves | same | every field `not_found` with `extraction_failed`, in review; no call to the verifier model | unit |
| AC-45c | 4 | a finished run; the same run again with reuse on | second run | the object types are read again | unit |
| AC-45d | 4 | a run stopped after one of two object types | resume it | a model call only for the other | unit |
| AC-45e | 4 | `evidence_reading` `passages`, a PDF | extraction | the object type's prompt has page blocks and images | unit |
| AC-46 | 4 | no page matches | same | one `not_found` row per field, reason `no_passage`, no model call | unit |
| AC-47 | 4 | an object type whose fields all apply only to ISIC 2394, a company with 3510 | same | no model call; its fields are `not_applicable` | unit |
| AC-48 | 4 | an ESG project copies the schema | read the copy | the object types are equal; every field keeps its `object_type` | holdout |
| AC-49 | 5 | signed in | `GET /api/extraction/presets/sch_facts_cement` and `…/sch_facts_pay` | 4 object types and 20 fields; 4 object types and 22 fields; ids as listed, in order | holdout |
| AC-50 | 5 | signed in | `GET /api/extraction/presets` | all presets registered on `main` before this PR in their order; `sch_facts_cement` directly before `sch_facts_pay` | holdout |
| AC-50a | 5 | 3,600 `MJ/t`, field unit MWh/t | `typed_value` | canonical value 1.0 (±0.001) | unit |
| AC-51 | 5 | the 2025 reports of Heidelberg Materials and Holcim as PDF, real models | extraction of `sch_facts_cement` | `golden-set facts` with `--min-found 0.9 --min-grounded 0.95 --min-confirmed 0.7` exits 0; the PR contains its report | golden |
| AC-52 | 5 | same run; the ten figures of `tests/golden/fact_vocabulary/cement.json` (group level 2025: Scope 1 gross 61.3 Mt and 52 Mt; Scope 1 intensity net 512 and 502, gross 551 and 551 kg per t cementitious; clinker factor 68.2 % and 70 %; Scope 3 24.5 Mt and 37 Mt), each checked by the builder on the report page first | the report of AC-51 | found is at least 9 of 10 | golden |
| AC-53 | 5 | the two proxy statements in `tests/golden/proxy_governance_facts/documents` (text without pages, as most US proxy statements arrive from the SEC as HTML); 20 pay facts in `tests/golden/fact_vocabulary/pay.json`, ten per company, written by the builder from the filings before the run | `golden-set facts` for `sch_facts_pay` with `--min-found 0.9`, real models | exit code 0 | golden |
| AC-53a | 5 | a stand-in run, two cases, one of them found | `golden-set facts` with `--min-found 0.9` | exit code 1; the output has found 1 of 2 | unit |
| AC-54 | 5 | a run with 200 fact rows | `fact-sample --size 150 --seed 1` twice | both files are the same and have 150 rows, no item key twice | unit |
| AC-55 | 5 | a file with 150 rows, 149 `yes` and 1 `no` | `fact-sample --score` | right 149, checked 150, 99.3 %, lower bound 96.3 % | unit |
| AC-56 | 5 | a file with one empty `right` | same | exit code 1; the message names the row | unit |
| AC-57 | 5 | analyst; a finished stand-in run with 2 objects, 3 facts each, one in review | in the browser: open `#/argus/run/<id>`, click the company's name, choose "Needs review" under "Facts by object", click `Approve` in the row, reload, click the name and choose "Needs review" again, then switch the filter off | 1 row before, no row after the reload; without the filter that row's status is `Approved` | holdout |
| AC-57a | 5 | the run of AC-57; one feature of its schema has no fact | open the run page, click the company's name | the grid has no column with that feature's name; the line `Not found:` under the blocks contains it | holdout |
| AC-58 | 5 | the run of AC-57 | open it at 1440 and 390 px | the blocks have the object names as headings, distinctions in words, no horizontal page scroll | evaluator |
| AC-59 | 5 | must not change: a run of a preset without object types | open the run page | no heading "Facts by object"; the rows as before | evaluator |

Must not change: today's passage reading and input hashes (AC-19), stored values (AC-29), existing presets (AC-32),
the order of the preset list (AC-50), run pages without object types (AC-59).
