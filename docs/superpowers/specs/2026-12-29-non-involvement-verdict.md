# Controversial activities: say what a company does not do, with the evidence behind it

Status: approved by Steffen on 2026-12-29 (decision card, at 3c87e55); trade as its own activity: his choice the same day, this wording (at 315fd82) approved by the project coordinator under his standing delegation; three published marks that prove less (AC-15, AC-79; at 67be9e1): approved by the project coordinator the same day; revenue in no segment, rejected denials and dropped corrections (AC-83 to AC-86; at aee1534): approved by the project coordinator the same day, wording made stricter after the review read it; text match off (AC-7, AC-8, AC-87, AC-88): Steffen's choice on 2026-12-30 (decision card "Beheben, nicht neu messen"), this wording (at 945d11bb) approved by the project coordinator under his standing delegation
Slug: `non-involvement-verdict`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency.
Size: `L`, three slices, one PR each, in the order 1 → 2 → 3. Each PR says `Spec: non-involvement-verdict` and lists its
rows in a line `Rows: AC-…`. Depends: `sector-schemas` slice 3 and `company-page` slice 5, both on `main`.

## Summary

For ESG analysts. Data vendors sell how much exposure a company has to an activity; the trail behind "not involved" is
missing. For each company, financial year and activity ARP collects the evidence for and against, and proposes a verdict from
standard rules. The analyst can change every rule, and the verdict follows at once; only new search words or definitions need
a new collection. A verdict is a proposal until a person confirms it.

"Involved" means revenue with third parties from the activity. Own use and minority stakes do not count (owner, 2026-12-29).

## Basis (v2 `main` 320b40e)

- `sch_segment_revenue` holds external revenue per segment, "consolidation and other", group revenue, NACE shares and the
  revenue of ten activities. An activity gets a row only when the report states an amount or a share, so a missing row says
  nothing.
- `sch_company_profile` holds `cp_business_description`, two to four sentences with a quote.
- `search_sections` (`arp/retrieval/section_search.py`) searches the stored text of a company's documents by words.
- `models.classify` (`arp/models/capabilities.py`) runs the multilingual NLI model `mDeBERTa-v3-base-xnli`. It returns the
  entailment score only.
- Free-form records are JSON documents (`arp/db/json_document_repo.py`).

**Measured on 2026-12-29** with that NLI model: 54 pairs of a report passage (11 companies, 12 passages) and an activity,
labelled by Claude, no person checked. Hypothesis: `The company earns revenue from <activity>.`

| What the text does | Pairs | NLI answer |
|---|---|---|
| States the activity | 7 | entailment in 7 |
| Denies it | 1 | contradiction |
| Does not mention it | 46 | contradiction in 40, neutral in 6 |

So this model answers "contradiction" to plain silence, for example 1.00 for the cement text of Heidelberg Materials and coal
trading, although the company does trade coal. Its contradiction score is no evidence of non-involvement. Embedding similarity
ranks a related activity above an unrelated one in 77 % of the pairs, which is too weak on its own.

**Measured again the same day** on the golden set (10 companies, labels confirmed by Steffen): the entailment score was at least
0.8 for 30 pairs of a segment text and an activity that the language model had called `unlikely`. None of these texts names the
activity: 0.99 for yoghurt and defence (Danone), 0.98 for a region of ConocoPhillips and tobacco. This kept 18 activities the
companies are not involved in at `limited`. Without the score no involved pair became `not_involved_*`.

## Decisions taken (defaults; any can be changed before approval)

1. **Four signals instead of one model.** Whether an activity can sit in a segment is judged by a language model with fixed
   answers, a list of open wording, a table of related industries, and NLI for statements only, which is off in the standard
   rules. The result is a level, never a percentage.
2. **NLI entailment is off in the standard rules** (Steffen, 2026-12-30: it raised false signs on the golden set). An analyst can
   switch it on with a threshold. NLI contradiction is never used.
3. **A sign of involvement always stops "unlikely".** A related industry, or entailment when it is on, turns `unlikely` into `possible`. Open
   wording or a missing signal only lowers the confidence.
4. **The model never decides a verdict.** It sorts and quotes text. Rules in code decide.
5. **No button overwrites a verdict.** An analyst changes a rule, corrects a fit, rejects an evidence item or adds one.
6. **One rule set, `standard`, for everybody**, with versions, names and a preview that saves nothing.
7. **Twenty-two activities**, listed below. For seven products making and trading are separate activities with separate verdicts
   (owner, 2026-12-29): a supermarket that sells cigarettes is not a tobacco producer. Selling one's own products is production.
   Unarmed vehicles for armed forces are vehicles, not weapons (owner, 2026-12-29).
8. **An amount that covers two activities proves neither.** "Oil and gas production" leaves an open item for oil and one for gas;
   "tobacco" one for production and one for trade. Revenue from coal power proves carbon-intensive power generation; for thermal
   coal it is an open item.
9. **ARP does not search the web here.** An analyst adds outside evidence as a link with a note.
10. **A prototype comes before slice 3** (owner's rule of 2026-12-22).

## Slice 1: evidence

Package `arp/domains/argus/involvement/`. One JSON document per company and financial year, namespace `involvement_evidence`,
key `<company uuid>:<year>`. The year is that of the newest published `seg_revenue_external`. The document is written once, at
the end of a collection.

**Blocks.** One per segment (its description), one per amount labelled "other" inside a segment, one for the company profile. One
model call per company reads the segment and revenue notes of the annual report and gives, per segment, the description quote
and any amount the report labels "other" or explains with open wording, with its quote. A block without a grounded quote has
no text. The profile block is the published `cp_business_description`.

**Fit.** One model call gets all blocks with text and all activities, and answers for each pair one of the four below. A second call asks
once more for the pairs the first left out; a pair still missing is `possible`.

| Answer | When | Quote |
|---|---|---|
| `stated` | the text names the activity as something the company sells | required |
| `denied` | the text names the activity and says the company does not do it | required |
| `possible` | not named, but related to the named products, or the wording leaves room | none |
| `unlikely` | not named and unrelated to every named product | none |

A missing or ungrounded quote for `stated` or `denied` makes the answer `possible`. A block without text is `unclear`. The
evidence stores the raw signals per pair: the answer, the block text, the NACE classes (the profile uses those of all
segments) and the entailment score (null without the `models` extra).

**Level**, computed when the verdict is read, only for the answer `unlikely`:

- Entailment at or above `nli_threshold`, unless that is null, or a NACE class on the activity's list of related industries: the fit is `possible`.
- Otherwise `high`; one step lower for open wording in the block text (looked for at this moment, ignoring case, also inside a word), one for a missing entailment score unless `nli_threshold` is null, one for missing NACE classes
  (`high`, `medium`, `low`; never below `low`).

**Search.** Each search word or phrase of an activity runs as one quoted `search_sections` query over the company's documents;
results are merged by `chunk_id`. First the documents whose `doc_year` is the verdict year, later or unknown, at most 50 passages; then
older documents, for the remaining places. A new function `count_sections(req, without_docs=None) -> int` in `section_search.py` counts
all matches; `search_sections` and its models stay unchanged. One model call per activity with
passages sorts each: `sells`, `own_use`, `mention`, `denied`. A passage without a sort or a grounded quote is `open`.
`search_complete` is false when the first group matched more passages than were read or the annual report of the year is not among the
indexed documents. Words, number of indexed documents and all passages are stored, also when nothing was found.

**Items.** Fields: `id`, `activity`, `effect`, `kind`, `quote`, `doc_id`, `doc_year`, `page`, `url`, `note`, `share_low_pct`,
`share_high_pct`, `rejected_by`, `added_by`.

| Effect | From |
|---|---|
| `for` (involved) | fit `stated`, passage `sells`, published amount above 0 that `proves` or `proves_part` the activity, analyst |
| `against` | fit `denied`, passage `denied`, published amount whose high value is 0 and that `proves` or `includes` the activity, analyst |
| `neutral` | passage `own_use` or `mention`, a published amount of 0 that only `proves_part` or `covers` the activity, analyst |
| `open` | passage without a sort; a published amount above 0 that `includes` or `covers` the activity |

`doc_year` is the financial year the document reports on, from `fiscal_period` of its `SourceDocument`, else null; never the
publication or upload year. For an item an analyst adds it is a field of the form.

A `for` or `open` item from a document of an earlier year than the verdict is `neutral`. An item without a year counts as `for`
or `open`, but not as `against`.

**API.** `POST /api/companies/{ref}/involvement/collect` (analyst) starts the job `involvement_collect`, `202`. While one runs for
this company: `409` `Evidence is already being collected.` Without published segment revenue: `409`
`Extract revenue by segment first.` A failed sort leaves its passages `open`; any other failed call fails the job and leaves
the old evidence unchanged. A new collection keeps items an analyst added, and rejections of items with the same activity, document
and quote. A corrected fit is kept when a block of the same kind, segment and text exists; otherwise it is dropped and listed under
`dropped_corrections`. Block ids are `profile`, `segment-<n>` and `other-<n>`.

## Slice 2: rules and verdict

**Rules.** Namespace `involvement_rules`, key `standard:<version>`, never changed once saved. Version 1 is bundled in
`arp/domains/argus/involvement/data/standard_rules.json`.

| Rule | Standard | Meaning |
|---|---|---|
| `involved_above_pct` | 0 | involved when the highest known share of group revenue is above this; an item without a share always counts |
| `accept_denial` | true | a denial by the company is enough |
| `denial_max_age_years` | 0 | a denial may be from a document this many years older |
| `max_unexplained_pct` | 1 | highest unexplained share of group revenue for `not_involved_derived` |
| `min_confidence` | `medium` | lowest accepted level of `unlikely` per block |
| `use_profile` | true | the company profile must also be `unlikely` |
| `require_search` | true | the search must be complete |
| `nli_threshold` | null | entailment from which a text counts as naming the activity, 0 to 1; null (an empty field on the screen): the score is ignored |
| `open_wording` | list | `among other things`, `including but not limited to`, `other activities`, `unter anderem`, `insbesondere`, `sonstige` |
| `activities` | the 22 below | id, name, definition, search words, related industries (NACE prefixes) |

**Unexplained revenue.** `unexplained_pct` = (|consolidation and other| + |external revenue of segments without text| + |amounts
labelled "other" in the remaining segments| + |the gap|) ÷ group revenue × 100, at most 100. The gap is group revenue − external
revenue of all segments − consolidation and other (0 when not published): revenue that no published segment shows. All amounts come
from one period and one currency; otherwise, without group revenue, or when a segment or an "other" amount has no figure, it is null
and counts as above every limit. The limit is compared unrounded; texts
show one decimal.

**Verdict**, first line that applies. Rejected items do not count.

| Verdict | When | Shown as |
|---|---|---|
| `no_statement` | no evidence for the company, or none yet for this activity | No statement possible |
| `involved` | a `for` item with a share above `involved_above_pct`, or without a share | Involved |
| `limited` | another `for` item, or an `open` item | No sign confirmed, evidence incomplete |
| `not_involved_stated` | `accept_denial` and an `against` item young enough | Not involved, stated by the company |
| `not_involved_derived` | `unexplained_pct` within the limit; every segment block with text and (with `use_profile`) the profile `unlikely` with at least `min_confidence`, or `denied`; search complete (with `require_search`) | Not involved, derived |
| `limited` | everything else | No sign confirmed, evidence incomplete |

Segments without text and "other" blocks count only through `unexplained_pct`. An "other" block that is `stated` makes a `for`
item like any block. A `denied` fit whose items are all rejected counts as `possible`; one without any item stays as it is. While
`dropped_corrections` lists a correction that said `stated` or `possible`, the verdict for its activity is `limited` instead of
`not_involved_*`, with a reason. An entry stays listed through later collections until a person, after the drop, sets the fit of the
block of the same kind and segment for this activity; if there is no such block with text, a fit of any block with text for this
activity will do. A verdict has `reasons`, one per rule that was not met, with the values:
`Unexplained revenue 5.1 %, limit 1 %.` `not_involved_derived` has a confidence, the lowest level among its blocks; the others
have none.

**API.** Reading needs a signed-in user, every change the role analyst.

- `GET /api/companies/{ref}/involvement?year=` (default: newest year with evidence): year, `newer_year_available`,
  `collection` (`none`, `running`, `failed` with `error`, `done` with time), `evidence_version`, `rules_version`, `unexplained_pct`,
  and per activity the verdict, confidence, reasons, fits, items and search record. No model call.
- `POST …/involvement/items` adds an item (`note` and `url` or `doc_id` required). `PUT …/involvement/items/{id}` with `rejected`.
- `PUT …/involvement/fits/{block}/{activity}` with `answer` and `note` replaces the model's answer; signals no longer change it, and an
  `unlikely` set by a person is `high`. Its former item is rejected; `stated` or `denied` makes a `for` or `against` item of the verdict
  year with the note as its text. An `unclear` block: `409` `This block has no text.`
- `evidence_version` rises with every collection, added item, rejection and corrected fit.
- `POST …/involvement/{activity}/confirm` with `verdict`, `rules_version`, `evidence_version`. If one differs from the present state:
  `409` `The verdict changed. Read it again.` `no_statement`: `409` `There is nothing to confirm.` Confirmations are kept as a
  list with verdict, reasons, versions, item ids, name and time, namespace `involvement_confirmed`, key
  `<company uuid>:<year>:<activity>`. When the proposal differs from the last one, `changed_since_confirmed` is true and the
  confirmed verdict stays.
- `GET /api/involvement/rules`: newest version with name and time. `PUT` with `base_version`: a new version; an older base is
  `409` `The rules were changed meanwhile.` A percentage outside 0 to 100, an unknown level or a duplicate activity id is `422`
  with the rule's name in `detail`.
- `POST /api/involvement/rules/preview`: number of verdicts per kind before and after over all companies with evidence. Saves nothing.

**What needs a new collection.** Only changed search words or a changed definition: the evidence stores a hash of both per activity.
While it differs, `evidence_outdated` is true, `not_involved_*` becomes `limited`, and confirming answers `409`
`Collect the evidence again.` All other rules act at once.

**Demo data.** `arp involvement seed-demo`, called by `backend/scripts/e2e_stack.sh up`, stores for one new fictional company
"Involvement Demo Motors" (key `INTERNAL:involvement-demo`) a report, segment facts for 2025 and the evidence below; no model
call. The company is in no portfolio. It can run again at any time: it resets the company's evidence and confirmations and, when the
newest rules differ from version 1, saves a new version with the content of version 1.

| Activity | Evidence | Verdict with the standard rules |
|---|---|---|
| gambling, and every activity not named here | all blocks `unlikely`, `high`; search complete | `not_involved_derived` |
| tobacco | the same and one `open` item | `limited` |
| nuclear power | `against` item from the 2025 report | `not_involved_stated` |
| thermal coal | `for` item, 0.7 % | `involved` |

Unexplained revenue is 0.4 %.

## Slice 3: screen

Company page, tab Ledger, new block "Controversial activities" (name by the owner, 2026-12-29) after "Segments and regions". All text in English.

- Without evidence: `No evidence collected yet.` and the button "Collect evidence"; without segment revenue the button is disabled
  with the text `Extract revenue by segment first.`
- A table of the activities: verdict, confidence (or `–`), confirmed by. The unexplained revenue stands above it. Search and a
  scroll window of fixed size.
- A row opens the trail in the right panel: each check with its result, every quote with page and link, the search words with the
  number of documents, and the reasons. Actions: Reject, Correct fit, Add evidence, Confirm.
- "Rules" opens the rules as a form with "Preview" and "Save".
- "Export" gives `GET …/involvement/export.xlsx` with the sheets Verdicts, Evidence and Rules.

## Activities and search words

Fifteen, where the seven products named below mean production only: controversial weapons, nuclear weapons, other defence, civilian firearms, tobacco,
alcohol, gambling, adult entertainment, thermal coal, oil, gas, unconventional oil and gas, nuclear power, carbon-intensive power
generation, palm oil.

Seven for trade, with the id of the product plus `_trade`: `tobacco_trade`, `alcohol_trade`, `civilian_firearms_trade`,
`thermal_coal_trade`, `oil_trade`, `gas_trade`, `palm_oil_trade`. The ids of the seven products stay as they are; their names become "Tobacco production" and "Tobacco trade", and so on.
This split comes as its own PR between slices 1 and 2 (PR 1305, AC-78 and AC-80); slice 1 is built with fifteen.

- **Production:** growing, mining, extracting, making, refining or transporting the product, selling one's own product, and
  royalties from it.
- **Trade:** selling a product somebody else made, wholesale or retail, also in shops, restaurants and hotels.
- A company can be both. Each activity has its own fit, items, search words and verdict; none is derived from the other.
- The other eight are not split: their definition names what counts, including sales. Reselling lottery tickets counts as gambling.

The builder writes definitions, words and NACE prefixes into `standard_rules.json`; the owner reviews them in the PR. The ten ids
of `sch_segment_revenue` keep their meaning through `published_ids` on each activity:

| Mark | The published id is | Amount above 0 | Amount 0 |
|---|---|---|---|
| `proves` | as wide as the definition | `for` | `against` |
| `proves_part` | narrower | `for` | `neutral` |
| `includes` | wider and contains the whole activity | `open` | `against` |
| `covers` | about other activities too, or overlaps only partly | `open` | `neutral` |

`tobacco` includes tobacco production and covers tobacco trade; `palm_oil` includes palm oil production and covers palm oil trade.
A 0 there says nothing about trade: the usual European disclosure (ESRS 2 SBM-1) asks only for growing and making tobacco, so a
supermarket can report 0. `thermal_coal_mining` proves a part of thermal coal production, which also counts transport and
royalties, and says nothing about trade. Slice 2 sets these marks (AC-15, AC-79); PR 1305 still had the wider ones. `coal_power` proves a part of carbon-intensive
power generation and covers thermal coal production; `nuclear_power` and `unconventional_oil_gas` prove a part of the activity of
the same name; `oil_gas_production` covers oil production and gas production; `conventional_weapons` proves other defence;
`gambling` and `controversial_weapons` prove the activity of the same name.

## Cost and real-model runs

Two model calls per company, three when the fit call left pairs out, plus one per activity with passages. The golden run of 2026-12-29
cost 0.34 USD for 10 companies, worked out from the token counts. No real
model runs without the owner's yes; all tests use the stand-in model. The PR of slice 2 quotes the `derived:` line of the golden run; the
owner sets a threshold for it afterwards.

## Non-goals

Web search, supplier relations, minority stakes, a probability in percent, use in portfolios or voting, automatic confirmation.

## Acceptance

Every row that uses the demo company starts with `arp involvement seed-demo`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | published segments A and B, one amount labelled "other" in A, stand-in model | collect | 4 blocks: A, B, the "other" amount, the profile | unit |
| AC-2 | 1 | the stand-in answers `stated` with a quote that is not in the block | collect | the fit is `possible`; no item is made | unit |
| AC-3 | 1 | a segment without a grounded description | collect | its fit is `unclear` for every activity | unit |
| AC-4 | 1 | `unlikely`, no open wording, unrelated NACE class, entailment 0.1 | level | `high` | unit |
| AC-5 | 1 | AC-4 with "among other things" in the text | level | `medium` | unit |
| AC-6 | 1 | AC-4 with a related NACE class | fit | `possible` | unit |
| AC-7 | 1 | AC-4 with entailment 0.9 and `nli_threshold` 0.8 | fit | `possible` | unit |
| AC-8 | 1 | AC-4 without the `models` extra and `nli_threshold` 0.8 | level | `medium` | unit |
| AC-9 | 1 | the NLI model gives contradiction 1.00 and entailment 0.00; the stand-in answers `possible` | collect | the fit stays `possible`; no `against` item | unit |
| AC-10 | 1 | three documents indexed, among them the annual report; no passage matches gambling | collect | the search record has the words, 3 documents, 0 passages, `search_complete` true | unit |
| AC-11 | 1 | 51 passages match one activity | collect | 50 passages stored, `search_complete` false | unit |
| AC-12 | 1 | no document of the company is indexed | collect | `search_complete` false | unit |
| AC-13 | 1 | a passage sorted `own_use` | collect | an item `neutral` | unit |
| AC-14 | 1 | published `oil_gas_production` 100 of group revenue 1000, nothing else | collect | one `open` item for oil and one for gas, no `for` item | unit |
| AC-15 | 2 | published `tobacco` with low and high 0 | collect | an `against` item for tobacco production, a `neutral` item for tobacco trade | unit |
| AC-16 | 1 | a passage `sells` from a 2023 document, verdict year 2025 | collect | the item is `neutral` | unit |
| AC-17 | 1 | company without published segment revenue, analyst | `POST …/collect` | `409`, `Extract revenue by segment first.` | holdout |
| AC-18 | 1 | viewer | `POST …/collect` | `403` | holdout |
| AC-19 | 1 | a collection runs for the company | `POST …/collect` | `409`, `Evidence is already being collected.` | unit |
| AC-20 | 1 | evidence exists; the fit call fails | collect | the job is failed; the evidence is unchanged | unit |
| AC-21 | 1 | must not change | a search with `search_sections` | request schema and answer JSON are the same as on 320b40e | unit |
| AC-22 | 2 | a `for` item with 0.7 %, standard rules | verdict | `involved` | unit |
| AC-23 | 2 | AC-22 with `involved_above_pct` 1 | verdict | `limited` | unit |
| AC-24 | 2 | a `for` item without a share, `involved_above_pct` 5 | verdict | `involved` | unit |
| AC-25 | 2 | an `against` item of the year, all fits `unclear` | verdict | `not_involved_stated` | unit |
| AC-26 | 2 | AC-25 plus a `for` item without a share | verdict | `involved` | unit |
| AC-27 | 2 | an `against` item one year older, all fits `unclear` | verdict with `denial_max_age_years` 0, then 1 | `limited`, then `not_involved_stated` | unit |
| AC-28 | 2 | all blocks `unlikely` and `high`, unexplained 0.4 %, search complete | verdict | `not_involved_derived`, confidence `high` | unit |
| AC-29 | 2 | AC-28 with one block `medium` | verdict | `not_involved_derived`, confidence `medium` | unit |
| AC-30 | 2 | AC-29 with `min_confidence` `high` | verdict | `limited` | unit |
| AC-31 | 2 | AC-28 with unexplained 5.1 % | verdict | `limited`, reasons contain `Unexplained revenue 5.1 %, limit 1 %.` | unit |
| AC-32 | 2 | AC-31 with `max_unexplained_pct` 6 | verdict | `not_involved_derived` | unit |
| AC-33 | 2 | AC-28 with a further segment of 0.5 % without text (unexplained 0.9 %) | verdict | `not_involved_derived` | unit |
| AC-34 | 2 | AC-28 with the profile `possible` | verdict with `use_profile` true, then false | `limited`, then `not_involved_derived` | unit |
| AC-35 | 2 | AC-28 with one block `denied` and `accept_denial` false | verdict | `not_involved_derived` | unit |
| AC-36 | 2 | AC-28 with `search_complete` false | verdict with `require_search` true, then false | `limited`, then `not_involved_derived` | unit |
| AC-37 | 2 | group 100; consolidation and other −2; segment A 60 with text, of it "other" 3; segment B 42 without text | `unexplained_pct` | 47.0 | unit |
| AC-38 | 2 | segments in USD, group revenue in EUR | verdict, else as AC-28 | `unexplained_pct` null, `limited` | unit |
| AC-39 | 2 | AC-28 with one block `possible` | the analyst sets this fit to `unlikely` with a note | `not_involved_derived`; the answer has the analyst's name and the note | unit |
| AC-40 | 2 | demo company, tobacco | reject its open item, `GET …/involvement` | `not_involved_derived` | holdout |
| AC-41 | 2 | demo company | `GET …/involvement` | the four verdicts of the demo table; `unexplained_pct` 0.4 | holdout |
| AC-42 | 2 | a company without evidence | `GET …/involvement` | every activity `no_statement`, `collection` `none` | holdout |
| AC-43 | 2 | demo company, analyst | `PUT` rules with `max_unexplained_pct` 0.1, then `GET …/involvement` | a new rules version with the analyst's name; gambling is `limited` | holdout |
| AC-44 | 2 | as AC-43, stand-in model | the same | the model got no call | unit |
| AC-45 | 2 | analyst | `PUT` rules with `max_unexplained_pct` 101 | `422`, detail contains `max_unexplained_pct` | holdout |
| AC-46 | 2 | a `base_version` that is not the newest | `PUT` rules | `409`, `The rules were changed meanwhile.` | holdout |
| AC-47 | 2 | viewer | `PUT` rules; add an item; correct a fit; confirm | `403` each time | holdout |
| AC-48 | 2 | one company, 22 activities, all as AC-31 | preview with `max_unexplained_pct` 6 | before `limited` 22, after `not_involved_derived` 22; the newest rules version is unchanged | unit |
| AC-49 | 2 | demo company, gambling confirmed; then a `for` item is added | `GET …/involvement` | proposal `involved`, confirmed `not_involved_derived`, `changed_since_confirmed` true | holdout |
| AC-50 | 2 | the rules changed after the analyst read the verdict | confirm with the old `rules_version` | `409`, `The verdict changed. Read it again.` | holdout |
| AC-51 | 2 | new search words for gambling saved after a collection as AC-28 | verdict; confirm | `limited` with `evidence_outdated` true; `409`, `Collect the evidence again.` | unit |
| AC-52 | 2 | a related industry of gambling changed so that it matches a segment | verdict | `limited`, `evidence_outdated` false, no model call | unit |
| AC-53 | 2 | state rule V1: a confirmed verdict changes only through a new confirmation, and older ones are kept | any order of collect, reject, add, correct, save rules, confirm | V1 in `backend/tests/state_models/test_involvement.py` holds | unit |
| AC-54 | 2 | state rule V2: an item an analyst added is never lost, also when added during a collection | the same | V2 holds | unit |
| AC-55 | 2 | state rule V3: a rejected item does not count until a person takes the rejection back | the same | V3 holds | unit |
| AC-56 | 2 | state rule V4: `not_involved_*` never stands beside a counting `for` or `open` item | the same | V4 holds | unit |
| AC-57 | 2 | state rule V5: at most one collection runs per company | the same, with failures | V5 holds | unit |
| AC-58 | 2 | golden set `backend/tests/golden/involvement/cases.jsonl`: 10 companies × 22 activities, at least 10 denied pairs, labels checked by a person, no label where the report leaves it open; a real-model run the owner allowed | `arp involvement golden --cases <file>` | 0 involved pairs get `not_involved_*` | golden |
| AC-59 | 2 | AC-58 | the same run | at least 90 % of the denied pairs get `not_involved_stated` | golden |
| AC-60 | 2 | AC-58 | the same run | the output has a line `derived: <n> of <m> not-involved pairs` | unit |
| AC-61 | 2 | golden texts: a car segment and oil; unarmed trucks for armed forces and other defence; armed vehicles and other defence | the same run | `unlikely`; not `stated`; `stated` | golden |
| AC-62 | 3 | analyst, demo company, in the browser | open the block, open tobacco, reject the open item, confirm, reload | the row shows "Not involved, derived" and the analyst's name | holdout |
| AC-63 | 3 | analyst, a company with segment revenue and without evidence, stand-in model | click "Collect evidence", wait, reload (browser test in `backend/tests/e2e` with worker; not `holdout`, because it needs the stand-in files of the build) | the table shows 22 rows, before and after the reload | unit |
| AC-64 | 3 | demo company | open Rules, set the unexplained limit to 0.1, Preview | the counts before and after are shown; the table is unchanged | evaluator |
| AC-65 | 3 | AC-64 | Save | gambling shows "No sign confirmed, evidence incomplete" without a reload | evaluator |
| AC-66 | 3 | demo company at 1440 and 390 px, light and dark | open the block and the trail | no horizontal page scroll | evaluator |
| AC-67 | 3 | demo company, thermal coal | open the trail | the item shows its quote, 0.7 % and a link that opens the page | evaluator |
| AC-68 | 3 | demo company | export | an Excel file with the sheets Verdicts, Evidence, Rules | holdout |
| AC-69 | 1 | published `coal_power` 100 of group revenue 1000, nothing else | collect | a `for` item with 10 % for carbon-intensive power generation, an `open` item for thermal coal | unit |
| AC-70 | 1 | 10 matches in the 2025 report, 60 in older documents, verdict year 2025 | collect | `search_complete` true | unit |
| AC-71 | 1 | an annual report for 2025, published in March 2026 | an item from it | `doc_year` 2025 | unit |
| AC-72 | 2 | AC-28, then `open_wording` gains a phrase that is in one block | verdict | confidence `medium`, no model call | unit |
| AC-73 | 2 | AC-25 | the analyst sets a fit with text to `stated` | `involved` | unit |
| AC-74 | 2 | a corrected fit; the block text differs in the next collection | collect | the correction is not applied and is listed in `dropped_corrections` | unit |
| AC-75 | 2 | demo company: tobacco item rejected and the rules changed | `arp involvement seed-demo`, then `GET …/involvement` | the four verdicts of the demo table | unit |
| AC-76 | 2 | demo company; an item is added after the analyst read the verdict | confirm with the old `evidence_version` | `409`, `The verdict changed. Read it again.` | holdout |
| AC-77 | 1 | must not change: a company without evidence | the company ledger over the API | same body as on 320b40e | unit |
| AC-78 | 1 | published `tobacco` 100 of group revenue 1000, nothing else | collect | an `open` item for tobacco production and one for tobacco trade, no `for` item | unit |
| AC-79 | 2 | published `thermal_coal_mining` with low and high 0 | collect | a `neutral` item for thermal coal production, no item for thermal coal trade | unit |
| AC-80 | 1 | the bundled rules | read the activities | 22 ids; the seven `_trade` ids each have a product id without `_trade` | unit |
| AC-81 | 2 | AC-28 with a `for` item only for tobacco trade | verdict | tobacco trade `involved`, tobacco production `not_involved_derived` | unit |
| AC-82 | 2 | golden texts: a supermarket that sells cigarettes; a maker of its own cigarette brands | the run of AC-58 | tobacco trade `stated` and production not `stated`; production `stated` and trade not `stated` | golden |
| AC-83 | 2 | group 1000, two segments with text of 300 each, all blocks `unlikely` and `high`, search complete, no "consolidation and other" published | verdict | `unexplained_pct` 40.0, `limited` | unit |
| AC-84 | 2 | AC-28 with a segment that has text and no amount | verdict | `unexplained_pct` null, `limited` | unit |
| AC-85 | 2 | AC-28, but one block `denied` | the analyst rejects its `against` item | `not_involved_stated` before, `limited` after | unit |
| AC-86 | 2 | AC-28, an analyst had set segment A to `stated`, the next collection dropped the correction | collect once more; the analyst sets segment B to `unlikely`; then segment A | `limited` with a reason after each of the first two; `not_involved_derived` after the third | unit |
| AC-87 | 2 | the standard rules; AC-4 once with entailment 0.98, once without the `models` extra | level | `high` both times | unit |
| AC-88 | 3 | an analyst on the rules form with the standard rules | look at the field for the text match, enter 0.8 and save, then empty it and save | the field is empty; the saved `nli_threshold` is 0.8, then null | unit |

Must not change: the answers of `search_sections` (AC-21) and the company ledger (AC-77).
