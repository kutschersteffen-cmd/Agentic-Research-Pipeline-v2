# Theme Lab: revenue share, risks, opportunities and management per company

Status: Approved 2026-12-29 (owner tapped "Freigeben und bauen" on the card showing this spec at 63b036fd)
Slug: `theme-company-reading`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency.
Size: `M`, two slices, one PR each: 1 backend, 2 screens and export. Each PR says `Spec: theme-company-reading`;
the slice 1 PR adds a line `Rows:` with its ids from "Slices", the PR of slice 2 has none.

## Summary

For analysts who build a list of companies for a theme. Today a theme run says whether a company belongs to the theme and
gives a rough exposure. It says nothing about what follows from it. After this change the run also reads, from the company's
newest annual report, the share of revenue that belongs to the theme, up to three risks, up to three opportunities and what
the company does about each one. A second model checks the reading. Every risk and opportunity shown carries a quote that code found in the report. When the readings of the
share do not agree on one exposure level, the level is "Unclear" and a person chooses it.

## Basis

The owner's decisions of 2026-12-28 and 2026-12-29:

1. High from 50 % of revenue, Medium from 20 %, below that Low, also when very small, if the report proves the business.
2. Per company: exposure, up to 3 risks, up to 3 opportunities, how they are managed, each with a quote and page. "Not
   mentioned" is a value of its own. No score. The same fields for all five planned themes.
3. The electricity business of a utility counts in full; its power from coal and gas is shown next to the share.
4. Doubtful cases go to a person.

**Measured on 2026-12-29** with `gemini-3.8-flash` (reading) and `gemini-helium` (check) on 48 annual reports for the theme
"energy infrastructure and electrification", compared with labels by Claude that no second person has read yet:

| What | Result |
|---|---|
| In or out of the theme (today's match) | 48 of 48 right, after one label (Cummins) was corrected by the owner's decision |
| Level by the rule below | 37 decided, 36 of them right; 11 Unclear |
| Risks and opportunities | 151 found, quote in the report for 144, accepted by the check 131 |
| Cost per company, match and reading together | about 0.23 USD |

The level rule was chosen after these results were seen, so the 36 of 37 is no proof for new companies. The search questions
below are neutral; on 49 reports their passages hold 75 of 85 reference quotes.

## Decisions taken (defaults; any can be changed before approval)

1. **Today's match alone decides in or out.** The reading sets the level only for a company that is in, or that a person puts in.
2. **One reading per company and theme**, not per activity: the share counts all matching businesses together.
3. **"Unclear" is settled with the existing "Correct".** No second decision tool, no new workflow.
4. **Only proven items are shown.** An item whose quote is not in the report, or that the check does not accept, is left out;
   the panel says how many.
5. **The words of the app stay**: "Pure play" is High, "Significant" is Medium, "Minor" is Low.
6. **The reading is on by default** and can be switched off for a run, because it adds two model calls per company.

## Non-goals

- Editing, adding or approving single risks and opportunities.
- Reading again the companies of finished runs. They keep their result; a new version of the theme reads them anew.
- Comparing risks across companies, a score, a probability, baskets and backtests.
- A list of the theme's fields that a user can change.
- The table "Risks of these companies" on Results (from US annual reports, `2026-12-28-company-risks.md`): it stays as it is.
- Sending risks and opportunities to the Argus project Themes.

## Slice 1: the reading

**When.** `_match_company` in `arp/research/pipeline.py` calls the new `arp/research/company_reading.py` after the matches, next to
`assess_risk`, if all hold: the run's parameter `company_reading` is true; the theme's kind is `activity`; the phase is not the
screening phase; the company has a document and the searches find a passage; at least one match has the verdict `include`, or `uncertain` with `evidence_status` `selected`. If a call
fails, the company fails like any other company of a run and "Try it again" reads it anew.

`RunRequest` gets `company_reading: bool = False`, `create_theme_run` stores it in the manifest's params, a resumed run uses the
stored value. The Theme Builder's `RunIn` gets `company_reading: bool = True` and passes it on. `RunView` gets `company_reading: bool`, the
value of the run (false for a run from before this change); "Try it again" sends that value.

A run with `deep_check_budget` or `field_request_budget` and `company_reading` is refused: 400, "The company reading does not
work with a deep-check or field-request budget."

**Which report.** The newest document whose type is in `ANNUAL_DOC_TYPES`; without one, the newest of the other documents. Only this one
document is read. Newest means the latest period end: the date just before the closing bracket at the end of the title, as in
`(period 2024-12-31)` or `(2024-12-31)` (SEC filings, whose `fiscal_period` is the filing date), else `fiscal_period` from its first four-digit year on, compared as text. A document without either comes
last. Equal ones: the later `published_at`, then `fetched_at`, a missing one last.

**Which passages.** Seven searches with `document_evidence`, merged with `merge_evidence`, at most 60 passages. Both functions run with their default arguments (the measured run did too), the lists in the order of
the table. `T` is the
theme's name; `K` is the seed keywords of all its activities without duplicates.

| # | Question | Keywords |
|---|---|---|
| 1 | revenue by segment, net sales by reportable segment, total net sales, disaggregation of revenue by product and end market | net sales, segment, revenue, total |
| 2 | percentage of total revenues from T | percent of revenue, % of total revenue, approximately, K |
| 3 | consolidated statements of operations and segment note: total operating revenues, sales by product and by segment | total operating revenues, total net sales, sales, K |
| 4 | electricity generation by fuel source: percent from nuclear, coal, natural gas, renewables | coal, nuclear, natural gas, electric supply, generation mix |
| 5 | risk factors: raw material prices, supply chain, permitting, regulation, tariffs, demand for T | K |
| 6 | growth opportunity from T: strategy, investment, capacity expansion, backlog | K |
| 7 | how the company manages the risks of T: hedging, long-term contracts, supplier diversification, price adjustment, oversight | hedging, supply chain, long-term contracts, tariffs |

**Two calls.** First `llm` fills `CompanyReadingDraft`, then `verifier_llm` gets the same passages and the draft and fills
`CompanyReadingCheck`. Both with `max_tokens=16384`. The system prompt names the theme, what counts (name and in-scope text of every
activity) and what does not (their out-of-scope texts and the theme's `scope`), and says: use only the passages; never estimate
a figure, a share comes from printed figures or is null; a risk or opportunity concerns the matching business, not the company
in general; quotes are copied word for word from one passage. The checker works out the shares itself before it judges the draft.

`CompanyReadingDraft`:

| Field | Type | Meaning |
|---|---|---|
| `businesses` | list of `name`, `revenue` (as printed), `matches` (`fully`, `partly`, `no`), `evidence` or null | the lines of the revenue breakdown |
| `share_low_pct` | number or null | revenue of the fully matching businesses / total revenue |
| `share_high_pct` | number or null | the same with the partly matching ones in full |
| `calculation` | text | the sum with the printed figures, or "not stated" |
| `fossil_power_pct` | number or null | only for power producers: share of coal and gas in their generation, as printed |
| `fossil_power_evidence` | quote or null | |
| `risks`, `opportunities` | 0 to 3 items each | |

An item has `title` (at most 12 words), `text` (what the report says, one or two sentences), `evidence`, `management` (what the
company says it does about it, null if the passages are silent) and `management_evidence`. A quote is `quote` and `passage_id`. The limits of three
items and twelve words stand in the prompt, not in the schema: code keeps the first three items of each list before the check is called, and a
longer title stays as it is.

`CompanyReadingCheck`: `share_low_pct`, `share_high_pct`, `share_note`, `fossil_power_supported`, and `items`: `kind` (`risk`,
`opportunity`), `index` (from 0), `supported`, `management_supported` (for an item without `management`: the passages are indeed
silent), `note`.

**Stored** in the company's result row under `company_reading`, beside `company_matches`. Every quote gets `found`: `grounded` from
`ground_citations` with `settings.grounding_fuzzy_threshold` and `passages` set to the merged passages, so the quote must lie in a passage the model was
shown. It also gets `page` (null without pages). `document.url` is what `_source` in `ratings.py` builds: the `/api/documents/…/raw` address of an uploaded file, else
the document's source url. The cost of both calls is part of the company's cost. The whole form, with every key:

```json
{"document": {"doc_id": "doc_1", "title": "Duke Energy 10-K 2025", "url": "https://example.org/10k.htm"},
 "draft": {
  "businesses": [{"name": "Electric Utilities", "revenue": "$29,357 million", "matches": "fully",
                  "evidence": {"quote": "Electric Utilities and Infrastructure 29,357", "passage_id": "p1", "found": true, "page": null}}],
  "share_low_pct": 90.7, "share_high_pct": 90.7, "calculation": "29,357 / 32,360 = 90.7 %",
  "fossil_power_pct": 48.0,
  "fossil_power_evidence": {"quote": "Coal and natural gas 48.0%", "passage_id": "p2", "found": true, "page": null},
  "risks": [{"title": "Longer delivery times", "text": "Tariffs and shortages may delay projects.",
             "evidence": {"quote": "exposed to supply chain disruptions", "passage_id": "p3", "found": true, "page": 24},
             "management": "Framework agreements with key suppliers.",
             "management_evidence": {"quote": "the use of framework agreements", "passage_id": "p4", "found": true, "page": 51}}],
  "opportunities": []},
 "check": {"share_low_pct": 90.1, "share_high_pct": 91.1, "share_note": "Own sum from the income statement.",
           "fossil_power_supported": true,
           "items": [{"kind": "risk", "index": 0, "supported": true, "management_supported": true, "note": ""}]}}
```

**What is derived when it is read** (`arp/domains/rd_lab/theme_builder/reading.py`, no model call):

- *Shares.* The four shares of both models without the nulls, each cut to 0 to 100. `share_low` is the smallest, `share_high`
  the largest; both null if there is none.
- *Level.* High from `revenue_exposure_pure_play_threshold` (50 %), Medium from `revenue_exposure_significant_threshold` (20 %), else Low. If all
  shares lie in one band, that is the level. If they do not, if there is no share, or if the largest is 0: `Unclear`.
- *Items.* Shown if the quote was found and the check says `supported`; an item the check does not name counts as not supported.
- *Management* of a shown item: `stated` if there is a text, its quote was found and the check says `management_supported`;
  `not_mentioned` if there is no text and the check says `management_supported`; else `not_proven`.
- *Coal and gas.* Shown if the quote was found and the check supports it; else null.

**Rating.** `Tier` gets the value `Unclear`. The reading's level is the company's rating if a reading is stored and the company is in:
any of its matches has the verdict `include`, or its decision (`_decision`) is `open` or `belongs`. It is not used when a person left the company
out or a reviewer edited one of its matches (`review_decision` `edit`): then the rating is derived as today. A person's correction
counts over everything, as today. Without a reading the rating is derived as today. `Unclear` stands first in the list, before High.

`CompanyRating` gets `share_low`, `share_high`, `risks`, `opportunities` (counts of shown items), all null without a reading. The rows
that are stored on submit carry them too.

**API.** `GET /api/theme-builder/themes/{taxonomy_id}/{version}/ratings/{company_id}/reading` returns the reading as derived above:
`businesses`, `share_low`, `share_high`, `calculation`, `share_note`, `fossil_power_pct`, `fossil_power_source`, `risks`,
`opportunities`, `risks_left_out`, `opportunities_left_out` (numbers of items not shown), `document` (`title`, `url`). Null if the company has a rating but no reading; 404 "This
company has no rating yet." without a rating. It reads the run named in the rating's `run_id`, so a submitted list keeps its reading.
A business has `name`, `revenue`, `matches` and `source`; one whose quote was not found is still listed, with `source` null. An item has `title`, `text`, `source`, `management_state`, `management`, `management_source`; a source is today's `RatingSource`.

**Rules of the list.**

- Submit is refused while a rating is `Unclear`: 409, "These companies have an unclear exposure: A, B. Correct it first." (at most five names).
- `Unclear` cannot be chosen in a correction: 422, "Unclear is not an exposure you can choose." The one exception is undoing a
  correction whose earlier value was `Unclear`.
- `ThemeState.ratings` gets `unclear_levels`: how many ratings are `Unclear`. `unclear` keeps its meaning (open assignments). In
  `_next_of_approved`, directly before the texts for `sent_back` and `draft` lists, so after everything about the run, open assignments and
  new filings: if `unclear_levels` is above 0, `next_step` is `results` and `next_text` is "Choose the exposure of 1 company" / "Choose the exposure of 3 companies".

**Very small businesses.** `band_exposure` returns `none` only for a share of 0 and `minor` for every share above 0 and below 20 %.
So a new run, with or without a reading, includes a company with a reported share between 0 and 5 % that it excluded before; finished runs keep their ratings.
`revenue_exposure_minor_threshold` stays for the role tag (`company_role.py`). The assertion for 0.01 in
`test_revenue_resolver.py::test_band_exposure_thresholds` changes from `NONE` to `MINOR`: decision 1 of the owner replaces it.

**Test seed.** A match in the file for `scripts/e2e_theme_lab_seed.py` may carry `company_reading` (the stored form above), which the
script writes into the company's result row, and `verdict`, `evidence_status` and `quote` (today the verdict follows from the estimate). The script also
stores the run's companies (`company_id`, `name`, and `isin`, `lei` if given), so export and "Send to project Themes" work on a seeded run.

**Tests that change.** Besides `test_band_exposure_thresholds`: the exact `ratings` dict in
`test_theme_builder_api.py::test_an_unclear_company_is_decided_as_a_whole_and_can_be_undone` gains `"unclear_levels": 0`. Older tests in this repo that
run a Theme Builder run with stand-ins to the end send `company_reading: false`. Older hidden tests of that kind keep their request and get the two extra stand-in
files `CompanyReadingDraft.json` and `CompanyReadingCheck.json`, which have no effect before slice 1; that change is a holdout PR of its own, merged before slice 1.

**Golden set.** `arp golden-set company-reading --cases <file>`, cases in `backend/tests/golden/company_reading/cases.jsonl`: 12 of the 48
companies, each with its stored passages (about 50 KB of public report text) and expected level. The thread that ran the test
delivers the file. It runs by hand only, never in CI, costs at most 3 USD, and each run needs the owner's yes. These companies were seen before, so
it guards against getting worse; it does not prove accuracy.

## Slice 2: the screens

Prototype: https://claude.ai/artifact/YS5yD9zehtxwSJ1WGnmxJt. It fixes layout and wording; colours and type follow `DESIGN.md`.

**Companies**, before a run: a checkbox above the list, ticked: "Also read revenue share, risks and opportunities", below it
"Two more model calls for each company in the theme."

**Results.**

- New column "Share of revenue" after "Exposure": `52.7 to 79.3 %`, one number if both ends are equal (`90.7 %`), "Not stated" if the
  reading has no share, `–` without a reading. Both ends are rounded to one decimal place first; if they are then equal, one number is
  shown. The level comes from the unrounded shares. New column "Risks / Opp." after it: `3 / 1`, `–` without a reading.
- An `Unclear` rating reads "Unclear" in the column Exposure and counts under "Needs me". The button "Correct" of this row reads "Choose".
- One amber note above the list: "2 companies have an unclear exposure. Choose it before you submit the ratings.", with the button
  "Choose" that opens the first one. "Submit ratings" is disabled until none is left.
- The line with the counts names them first: "2 companies: 1 Unclear, 1 Pure play." The select in "Correct" and "Choose" never offers "Unclear".
- The three filters count as today: an unclear company is in "All", "Needs me" and "Exposed".
- "Save or send" leaves out companies with an unclear exposure and says so: "2 companies have an unclear exposure and are left out."

**The panel of a company** ("Source" in its row) has three views when there is a reading: Exposure, Risks, Opportunities, the
last two with their number.

- *Exposure*: the level and the share; the calculation; the businesses with revenue and "Counts", "Counts partly" or "Does not
  count"; "Power from coal and gas: 48 % of generation" with its quote if there is one; then what the panel shows today. If the
  level is Unclear, first why: "The readings of the share run from 38.1 to 61.3 %, across two levels." ("across three levels." from below 20 to 50 % and more), "The report states no
  share for this theme." or "The readings found no revenue for this theme.", then the note of the check.
- *Risks* and *Opportunities*: per item the title, the text, the quote with document and page, then "What the company does about it" with
  text and quote, "Not mentioned in the report", or "Not proven: the two readings disagree or the quote was not found". Without
  items: "The report names none for this theme." At the end of each view, if any of its own items are left out: "1 item left out: no proof in the report."
- A report without pages (a web page) shows the document without a page number.

**Choose.** The panel "Correct" of an unclear company is titled "Choose the exposure of {name}", shows why it is unclear
above the field and the calculation with the note of the check below the buttons, and has no value chosen at the start.

**Export.** The CSV gets five columns at the end: `share_low_pct`, `share_high_pct`, `coal_gas_power_pct`, `risks`, `opportunities`. Shares have at most one
decimal place, a point as decimal mark and no trailing `.0`. The last two hold all shown items, joined with ` | `, each as `title (p. 12): management`, without `(p. …)` when there is no page, with "not mentioned" or "not proven"
in place of the management. In a public export a redacted row has these five cells empty.

## Slices

Slice 1 also commits the regenerated API types and adds the label `Unclear` to `EXPOSURE` in `RatingCells.tsx`, nothing else on the screens. Until slice 2 an
unclear company is settled with today's "Correct", and the 409 text of the API explains a refused submit.

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23,
  AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-45, AC-46, AC-47, AC-48, AC-49, AC-50, AC-51, AC-52, AC-53, AC-55, AC-62
- Slice 2: AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-54, AC-56, AC-57, AC-58, AC-59, AC-60, AC-61, AC-63

## Acceptance

Holdout rows use stand-ins (`ARP_STANDINS_DIR`, files `CompanyReadingDraft.json` and `CompanyReadingCheck.json`) or the seed script. "Seeded"
means a finished run with a stored reading. Thresholds are the defaults 0.5 and 0.2.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Stand-ins; a theme with one company the match includes; the draft's quotes stand in passages of its report that the searches return; the check supports every item | a Theme Builder run without `company_reading` in the body finishes | `GET …/reading` returns the draft's businesses, shares and items | holdout |
| AC-2 | As AC-1 | the run is started with `company_reading: false` | `GET …/reading` returns null | holdout |
| AC-3 | As AC-2 | the run has finished | the stand-in log `calls.jsonl` has no entry named `CompanyReadingDraft` | holdout |
| AC-4 | Stand-ins; the match excludes the company | a run with the reading finishes | `calls.jsonl` has no entry named `CompanyReadingDraft` | holdout |
| AC-5 | A company with annual reports for 2024 and 2025 | it is read | every passage in the prompt of `CompanyReadingDraft` comes from the 2025 report | unit |
| AC-6 | `POST /api/themes/runs` with `company_reading: true` and `deep_check_budget: 5` | sent | 400 "The company reading does not work with a deep-check or field-request budget." | holdout |
| AC-7 | Stand-in `CompanyReadingCheck.json` answers with an error | the run finishes | the company's row in `GET …/run` has the status `failed` | holdout |
| AC-8 | A run with the reading, stopped after 1 of 3 companies | it is continued | all three companies have a reading | unit |
| AC-9 | Seeded shares: draft 71 and 78, check 71 and 78 | `GET …/ratings` | `rating` `High`, `share_low` 71, `share_high` 78 | holdout |
| AC-10 | Seeded shares: draft 61.3 and 61.3, check 38.1 and 61.3 | `GET …/ratings` | `rating` `Unclear`, `share_low` 38.1, `share_high` 61.3 | holdout |
| AC-11 | Seeded shares: draft 100 and 100, check null and null | `GET …/ratings` | `rating` `High` | holdout |
| AC-12 | Seeded: all four shares null | `GET …/ratings` | `rating` `Unclear`, `share_low` null | holdout |
| AC-13 | Seeded: all four shares 0 | `GET …/ratings` | `rating` `Unclear` | holdout |
| AC-14 | Seeded shares, one company each: 50 / 20 / 19.9 / 0.4, in all four fields | `GET …/ratings` | `High` / `Medium` / `Low` / `Low` | holdout |
| AC-15 | Seeded shares: draft 77.1 and 101.4, check 52.2 and null | `GET …/ratings` | `rating` `High`, `share_high` 100 | holdout |
| AC-16 | Seeded: match verdict `exclude`, reading with shares of 60 | `GET …/ratings` | `rating` `None` | holdout |
| AC-17 | Seeded: one match with verdict `uncertain`, `evidence_status` `selected`, estimate `none`, flagged; a reading with shares of 60 | a person decides "belongs" | `rating` `High` | holdout |
| AC-18 | Seeded: three risks; the quote of the first was not found, the check rejects the second | `GET …/reading` | `risks` has only the third; `risks_left_out` is 2 | holdout |
| AC-19 | Seeded: a shown risk with a management text, its quote found, check `management_supported` true | `GET …/reading` | `management_state` `stated`, with the text and its source | holdout |
| AC-20 | Seeded: a shown risk without management text, check `management_supported` true | `GET …/reading` | `management_state` `not_mentioned` | holdout |
| AC-21 | Seeded, one item each: no management text and check false; a text whose quote was not found | `GET …/reading` | `management_state` `not_proven` for both, `management` null | holdout |
| AC-22 | A company without a rating | `GET …/reading` | 404 "This company has no rating yet." | holdout |
| AC-23 | Seeded: company A `High`, company B `Unclear` | `POST …/ratings-submit` | 409 "These companies have an unclear exposure: B. Correct it first." | holdout |
| AC-24 | As AC-23; B corrected to `Medium` with a reason | `POST …/ratings-submit` | 200; the state is `in_review` | holdout |
| AC-25 | As AC-23 | A is corrected to `Unclear` | 422 "Unclear is not an exposure you can choose." | holdout |
| AC-26 | As AC-23; B corrected to `Medium` | B is corrected to `Unclear` | 200; B's `rating` is `Unclear` again | holdout |
| AC-27 | As AC-23 | `GET` the theme | `ratings.unclear_levels` 1, `ratings.unclear` 0, `next_step` `results`, `next_text` "Choose the exposure of 1 company" | holdout |
| AC-28 | A submitted list with a reading; then a newer run is stored for the same version | `GET …/reading` | the reading of the submitted list | unit |
| AC-29 | TW8: corrections, undone corrections, submits, take-backs and approvals in any order | after each step | a list that is `in_review` or `ratified` holds no `Unclear` rating | unit |
| AC-30 | A revenue share of 0.01; of 0 | `band_exposure` | `minor`; `none` | unit |
| AC-31 | The golden set and the default models | `arp golden-set company-reading --cases tests/golden/company_reading/cases.jsonl`, by hand | exit 0: at most 1 of 12 decided wrong, at most 5 `Unclear`, at least 90 % of the quotes found, at least 80 % of the items accepted by the check | golden |
| AC-32 | Demo pack; an approved theme with a seeded run: Alpha `High`, Beta `Unclear`, both with a reading | Results: "Choose" in the note, exposure Significant, a reason, "Save correction", "Source" of Beta, Risks | Beta reads "Significant" and "Corrected", the panel shows its risks with quotes, "Submit ratings" is enabled; the same after a reload | holdout |
| AC-33 | As AC-32, before the choice | Results is open | the note reads "1 company has an unclear exposure. Choose it before you submit the ratings." | holdout |
| AC-34 | As AC-32, before the choice | Results is open | "Submit ratings" is disabled | holdout |
| AC-35 | Seeded: shares 52.7 to 79.3 with 3 risks and 1 opportunity; shares 90.68 to 90.72; no share; no reading | Results is open | "Share of revenue" reads `52.7 to 79.3 %`, `90.7 %`, `Not stated`, `–` | holdout |
| AC-36 | As AC-35 | Results is open | "Risks / Opp." reads `3 / 1` for the first and `–` for the last company | holdout |
| AC-37 | A company without a reading | "Source" is opened | the panel looks as before, without the three views | evaluator |
| AC-38 | A company whose reading has no risk to show and one risk left out | Risks is opened | "The report names none for this theme." and "1 item left out: no proof in the report." | holdout |
| AC-39 | A power producer with 48 % coal and gas, quote found and supported | Exposure is opened | "Power from coal and gas: 48 % of generation" with the quote | holdout |
| AC-40 | A theme with a chosen index | Companies is open | the checkbox "Also read revenue share, risks and opportunities" is ticked | holdout |
| AC-41 | As AC-40, the checkbox cleared | "Start run" | the request body has `company_reading: false` | holdout |
| AC-42 | Seeded, then approved; a company with shares 71 to 78 and one risk "Copper prices", page 12, management "Hedges copper" | internal export | the row ends with `71,78,,Copper prices (p. 12): Hedges copper,` | holdout |
| AC-43 | As AC-42; its correction rests on non-public information | public export | the five new cells of the row are empty | holdout |
| AC-44 | Results with an open panel at 1440, 1024 and 390 px, dark and light | looked at | nothing overlaps, no sideways scrolling of the page; of the new elements only the note is amber (the pills "Corrected" and "In review" stay amber) | evaluator |
| AC-45 | A finished run from before this change | `GET …/ratings` | every rating as before; the four new fields are null | holdout |
| AC-46 | An Argus project Themes | an approved list is sent | company, rating and source arrive as before, without risks | holdout |
| AC-47 | A company with one match `exclude` (confidence 0.9) and one `uncertain`, estimate `none`, that a person put in; shares of 60 | `GET …/ratings` | `rating` `High` | unit |
| AC-48 | A company the match includes from its reported revenue, without a document | a run with the reading | no `CompanyReadingDraft` call; the rating follows from the match | unit |
| AC-49 | A theme of kind `risk` | a run with `company_reading: true` | the result row has no `company_reading` | unit |
| AC-50 | Two annual reports: one with the title "Example Corp 10-K (period 2024-12-31)" and `fiscal_period` 2025-02-20, one with `fiscal_period` `FY2025` | the report is chosen | the one from `FY2025` | unit |
| AC-51 | AC-17's company | a person decides "left out" | `rating` `None` | holdout |
| AC-52 | AC-51's company | the decision is undone (`open`) | `decision` is `open` | holdout |
| AC-53 | A stopped run with one `Unclear` rating | `GET` the theme | `next_text` as without this change ("Continue the run") | holdout |
| AC-54 | A finished run started with `company_reading: false`, one company failed | "Try it again" | the request body has `company_reading: false` | holdout |
| AC-55 | A reported revenue share of 0.01 for an activity | a new run | the match has verdict `include`, estimate `minor` | unit |
| AC-56 | Seeded: Beta `Unclear`, Alpha `High` | "Save or send" is opened | "1 company has an unclear exposure and is left out." | holdout |
| AC-57 | Seeded, one company each: shares 38.1 to 61.3; no share; all 0 | Exposure is opened | "The readings of the share run from 38.1 to 61.3 %, across two levels."; "The report states no share for this theme."; "The readings found no revenue for this theme." | holdout |
| AC-58 | Beta `Unclear` | "Choose" in its row | the panel is titled "Choose the exposure of Beta" and "Save correction" is disabled until a value and a reason are given | holdout |
| AC-59 | Risks with `not_mentioned` and `not_proven` management | Risks is opened | "Not mentioned in the report"; "Not proven: the two readings disagree or the quote was not found" | holdout |
| AC-60 | Alpha `High`, Beta `Unclear` | Results is open | Beta is the first row | holdout |
| AC-61 | As AC-60 | "Needs me" is chosen | the filter reads "Needs me 1" and only Beta is listed | holdout |
| AC-62 | A draft with 4 risks | the company is read | 3 risks are stored and the company does not fail | unit |
| AC-63 | Alpha `High`, Beta `Unclear` | Results is open | the line reads "2 companies: 1 Unclear, 1 Pure play." | holdout |

Must not change: the ratings of finished runs without a reading (AC-45), what the Argus project gets (AC-46), the decision on unclear assignments on
Companies, and risk themes (`theme-risk-mode`), which never get a reading.
