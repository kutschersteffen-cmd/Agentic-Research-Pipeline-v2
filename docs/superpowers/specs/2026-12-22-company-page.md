# Company page: a dense profile, one ledger, stewardship at a glance

Status: Approved. The owner approved the clickable prototype and the build on 22 Dec 2026, 22:32 UTC.
Slug: `company-page`
Risk: every slice is `risk:normal`. No Alembic revision, no new dependency, no change to auth.
Size: `M`, five slices, one PR each. Each PR says `Spec: company-page` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/MV3toQQespBAFkiTorZj52, source `/mnt/project-files/company-overview-2026-12-22/mockup/`.
It fixes the look and the wording; where this spec is silent, the prototype decides. Its engagements are invented examples.
Where the two differ, this spec wins (see "Differences from the prototype").

## Summary

The company page (`#/companies/<ref>`) spreads what we know about a company over ten filter buttons, and its Overview says
little about the business. This spec rebuilds it for portfolio managers and ESG analysts. `Overview` becomes a dense company
profile. `Ledger` replaces `Data and documents` and holds everything stored about the company in blocks that open and close.
`Stewardship` starts with the last engagement activity and the last shareholder meeting; one click opens an engagement or
the single votes. Three buttons act on the company: start an engagement, extract missing values, export a fact sheet.
`Transition` stays as it is.

## Non-goals

No change to the Transition tab, to the Companies list, to ProxyBeacon or to Argus Review. No extraction of financial years,
regions or risk factors. No new report format. No new chart: the bars in "Where the revenue comes from" are CSS widths in a list.

## Decisions

1. **Tabs and addresses.** Exactly four tabs, each a route: `Overview` (`/overview`), `Ledger` (`/ledger`), `Transition`
   (`/transition`), `Stewardship` (`/stewardship`). `/data` and `/data?tab=<t>`, `/facts` and `#/argus/ledger/<ref>` become
   `/ledger`. Slice 1 keeps a `?tab=<t>` on `/ledger`, whose chips still read it; from slice 3 a known one becomes
   `?open=<block>` (table in "Ledger blocks") and an unknown one is dropped. `#/companies/<ref>?tab=<t>` follows the same rule.
2. **Head.** The shared 44 px page bar of PR 908 holds the company name only and stays fixed. Below the line, in `.page-sub`:
   the ticker, sector and country on the left, the three buttons on the right. Panels are the shared right panel and lists
   scroll in the shared `.scroll-box`. This spec adds no header, panel or scroll bar style of its own.
3. **A button appears with the slice that makes it work.** Until then it is absent, not disabled. A viewer sees none of the
   three: every POST behind them answers 403 to a viewer, as today (`fast-rfp-and-reports` AC-71).
4. **Figures** use `valueText` and `inBillions` of `ledgerFormat.ts`. A figure that has a fact opens the fact's source in the
   right panel, as the ledger does today. A missing figure is `—`.
5. **Nothing is invented.** "Approved" in this spec means a fact status of `PUBLISHED` (`auto_accepted`, `approved`, `edited`), as
   the ledger's segments already read it. A run started from
   this page sends every value it finds to review, whatever its confidence and also after the first audit: it passes all its field ids as
   `always_review_fields` of the run's `project_review` (`arp/extraction/project_review.py`). So a person approves every value that such a run adds.
   Its misses reach Argus Review too, which is intended: a person can confirm the miss or enter the value. The gap still reads `missing`. A value waiting for review is never shown on Overview as a value. The company description and the
   number of employees come from a new extraction preset and appear only after approval.
6. **Own votes first.** On a date with a meeting of source `vds` (our own votes), meetings of other sources on that date are left
   out. What is left stays one row per meeting, also two on one date; undated meetings come last. A meeting of another source
   carries the note `from the fund filing`.
7. **AGM and "last".** "Last" always means dated today or earlier. A later meeting appears only in the Stewardship list, marked
   `upcoming`, and never in `Last AGM`, `Last shareholder meeting`, a closed ledger line or a prefilled reason. A meeting is an AGM when its type starts with `annual` or equals `agm`, in any case. `Last AGM` is the newest of these;
   the Stewardship tab's `Last shareholder meeting` is the newest of any type. A meeting without a type reads `Shareholder meeting`, an AGM `Annual general meeting`,
   another type as stored.

## Overview (slice 1)

- **Key figures** (`.key-figures`, six, in this order): `Revenue`; `Revenue growth` (`cagr_pct` of the trends tab, note
  `a year, <first>–<last>`, `—` with `one year stored`, or `—` with `no revenue stored`); `Operating income` (note `<x>% margin`, with the revenue of the same year, else the year only); `Capex`
  (note `<x>% of revenue`); the fifth is `Net cash` when the newest net debt is below zero (shown as a positive amount),
  `Net debt` when it is zero or more, and `R&D` when no net debt is stored; `Rating` (newest ratified, as today, else `—` with
  `not rated yet`). Each amount is the newest stored
  year, written by `valueText` with its currency. `Revenue` and the fifth figure carry the note `FY<year>`; the year of the others is in the
  Financials table. An amount from another year than the revenue adds its year to its note.
- **Main column**, `h2`s in this order:
  - `What the company does`: the approved description and a line `Source: <document title>, p. <page>`. None:
    `No description stored yet.`
  - `Where the revenue comes from`: one list per axis, in the order `By segment` (API axes `segment`,
    `operating_segment`), `By region` (`geography`), `By product line` (`product_company`); other axes are shown only in the Ledger, at most 8 lines each, each `<amount> · <share>%` with
    a bar of that share. Link `All breakdowns` opens the ledger block. None: `Not stored yet.`
  - `Financials`: one table, a column per stored year (at most five, oldest first), rows `Revenue`, `Growth`,
    `Operating income`, `Operating margin`, `Capex`, `Capex, share of revenue`, `R&D`, `Free cash flow`,
    `Net debt (minus: net cash)`. A row without any value is left out, but `Growth` stays from two
    stored revenue years on. Margin and shares use the revenue of
    the same year. Growth needs the previous calendar year in the same unit, else `—`. All have one decimal. No year: `No financials stored yet.`
- **Side column**, `h2`s in this order:
  - `At a glance`: `Industry`, `Sector`, `Country`, `Employees`, `Ticker`, `ISIN`, `Latest report`.
    `Industry` is the title of the GICS classification, else of the NACE one, else `—`: the classification rows of the
    `activities` tab gain `title` (string or null; `nace_title` for NACE, for GICS the 2023 alias name where
    the bundled files have one, else the reference name, so 255030 reads `Broadline Retail`).
  - `Stewardship`: `Last engagement`, `Last AGM`, `Our votes there`, link `Open`. Until slice 2 it shows the last meeting date only.
  - `Transition` (only when the transition tab of the ledger has rows): `Plan rating`, `Stored indicators`, link `Open`.
  - `Main risks` (only when `GET /api/companies/{ref}/risk-factors` has any): the five largest themes with their count (without `Other`), link `All <n>`.
  - `Held in` (only when a portfolio holds it): portfolio name and weight, largest first. The name comes from
    `GET /api/portfolio/portfolios`, else the holder id. A user who may not read holdings gets no holders, so neither this nor the ledger block is drawn.
- The sections `Values`, `Ratings`, `Notes` and `Connections` leave Overview; ratings and groups move into the Ledger. `Notes` goes: it has no store and only ever showed a fixed text.
- Below 900 px the side column follows the main column.

## Ledger blocks (slice 3)

One `<details>` per topic, in this order. The closed line shows the title, the summary and a count. A block without data is not
drawn; its title is named once at the end: `No data yet: <title>, <title>.` From slice 5 the titles `Segments and regions` and `Transition values` carry a link `extract` there, which opens
the extraction panel with that gap ticked.

| Block (`?open=`) | From today's tab | Closed line |
|---|---|---|
| `Company` (`company`) | identifiers of the head, classifications of `activities`, `parent`, groups | industry, country, ISIN |
| `Financials` (`financials`) | `trends`, `finances` | newest revenue and operating margin; `<n> years` |
| `Segments and regions` (`segments`) | `segments`, every axis | largest line with share; `<n> breakdowns` |
| `Risk factors` (`risks`) | all of `GET /api/companies/{ref}/risk-factors`, grouped by theme (the `profile` tab stops at 10) | three largest themes; `<n> risks` |
| `Transition values` (`transition`) | `transition` | `<n> values`; link to the Transition tab |
| `Themes and drivers` (`themes`) | `activities` without classifications; its sections `Drivers` and `Theme exposures` keep title and columns | `<n> themes` |
| `Engagement and votes` (`stewardship`) | engagements of the war room, the meetings endpoint of slice 2 | date of the last AGM; `<n> meetings`; link to the Stewardship tab |
| `Group and supply chain` (`relations`) | `relations` | `<n> relations` |
| `Portfolios` (`portfolios`) | `holdings` | three largest weights; `<n> portfolios` |
| `Ratings` (`ratings`) | ratings of Overview | newest rating |
| `Documents and sources` (`documents`) | `sources`, stored files with upload as today | newest document; `<n> sources` |

`?tab=` mapping: `profile`→`risks`, `activities`→`themes`, `trends` and `finances`→`financials`, `segments`→`segments`,
`relations`→`relations`, `transition`→`transition`, `stewardship`→`stewardship`, `holdings`→`portfolios`, `sources`→`documents`.

- On opening the page `Financials` is open, or the first block with data when it is not drawn; `?open=<block>` opens that one
  instead. Several blocks can be open. `Open all` opens every drawn block and reads `Close all` while all are open.
- A search field (`aria-label` `Search the ledger`) keeps only blocks and rows whose visible text contains the words
  (case ignored) and opens the blocks that match. No match: `Nothing found for “<words>”.` Clearing it restores what was open before.
- A list longer than ten rows scrolls inside its block. The page head and the tabs do not move when a block opens.

## Stewardship (slice 2)

- Two facts on top: `Last engagement activity` (date and summary of the newest activity of any engagement; an engagement's own
  start counts, as `Engagement started: <theme>`; none: `None yet`) and `Last shareholder meeting` (date, type, number of items, our votes).
- Vote summary, everywhere: with votes against management `<n> of <items> against management`, else `<n> for` followed by
  `, <n> against`, `, <n> abstained`, `, <n> withheld`, `, <n> split` and `, <n> other` (every other vote value and items without
  a vote) for each that is not zero.
- `Engagements` (`h2`): one row per engagement, newest activity first, the first one open, a click opens or closes one. Open it
  shows, each only when it has rows: the reason, stage and priority, `Activity`, `Objectives`, `Commitments by the company`
  (Commitment, Due, Status) and `Our influence (VOICE)`. None: `None yet.`
- `Shareholder meetings` (`h2`): one row per meeting, newest first, the newest one held open; an upcoming one is closed and shows `upcoming` instead of a vote summary. Open it shows `We voted against management · <n>`
  first and `Other items · <n>` after it (`All items · <n>` when nothing was voted against), columns Item, Resolution,
  Management, Our vote; a shareholder proposal is marked `shareholder proposal`. Link `Open in ProxyBeacon`.
- One line `Programmes: <name> (<status>), …` for programmes whose status is not `none`.
- Not on this page any more: the stage gap briefing, the house recommendations for open meetings, sector barriers and the timeline. They stay on
  Issuer 360 (`#/issuerWarRoom/<uuid>`), linked as `Open in Issuer 360`.
- The page uses the workbench type sizes, not `issuer360.css`. `Issuer360.tsx` keeps its own dossier.
- **API**: `GET /api/stewardship/issuers/{company_uuid}/meetings` answers
  `{meetings: [{meeting_id, meeting_date, meeting_type, source, items: [{item_number, description, proponent, management_recommendation, vote, against_management, rationale}]}]}`,
  newest first, by the same "which rows belong to an issuer" rule as the war room, decision 6 applied, items in natural order (`2` before `10`).
  Unknown and malformed ids answer 404 and 422 as the war room does. When funds voted differently on one item, `vote` is `split`; `against_management` is
  true when any fund voted against management; `rationale` is the first non-empty one by `decision_id`; an item without a vote has `vote` null and `against_management` false.
  Items of `/history` with kind `dialogue` gain `engagement_id`; war-room engagements gain `reason`, `stage` and `priority`
  (`source_detail`, `milestone_stage`, `severity`). Nothing else in those two answers changes.

## Start engagement and Export fact sheet (slice 4)

- `Start engagement` opens a form in the right panel: `Theme` (required), `Reason` (prefilled with
  `<n> of <items> votes against management at the <AGM or shareholder meeting> on <date>.` when the last meeting has votes against management, else empty), `Priority`
  (`Low`, `Medium`, `High`; Medium chosen), buttons `Start engagement` and `Cancel`. After success the page shows the Stewardship
  tab with the new engagement open. An error stays in the panel and keeps what was typed.
- `POST /api/engagement/companies/{ref}/issues` with `{theme, reason, severity}` (analyst or higher) answers 201 and `{engagement_id}`.
  It uses the stewardship company already linked to the registry company (by `company_uuid`, else `isin_<ISIN>`); none: it creates one with the id `isin_<ISIN>`, or the
  registry UUID when the company has no ISIN, linked by `company_uuid`. The engagement row gets `company_uuid` too, so the ledger and the fact sheet list it. A blank theme answers 422. The existing `/records/{company_id}/issues` stays.
- `Export fact sheet` opens a panel with the four formats `PowerPoint`, `Word`, `PDF`, `Excel` and a `Download` button; it calls
  `POST /api/reports/standard/company` as today and saves `<company name> fact sheet.<ext>`. It replaces the link `Export report`.
  The company report then says what Overview says, in all four formats: it gains the six key figures, the description with its source, the full
  Financials table, `At a glance`, `Stewardship`, `Transition`, `Main risks` and `Held in`, each under the rules of Overview and left out when it has nothing.
  `Held in` needs the same right to read holdings as the page: without it the file has neither the section nor a weight.
  Its segments are read as the ledger reads them, its votes follow decision 6, and its sources stay at the end.

## Extract missing values (slice 5)

- **New preset** `sch_company_profile`, `Company profile`: `cp_business_description` (text, two to four sentences) and
  `cp_employees` (number), both with a citation. The ledger's `profile` tab gains `description` and `employees` (value rows or null),
  read from approved facts, newest period. Until this slice both are absent and Overview shows the empty texts.
- **Gaps** that can be filled: `profile` (`Company profile`, `sch_company_profile`), `segments` (`Revenue by segment`,
  `sch_segment_revenue`), `transition` (`Transition values`, preset `transition_plan_indicators`). A gap exists while the company has no approved
  fact of that schema; `profile` exists until both fields are approved; `segments` only while also the ledger's segments tab has no axis shown as `By segment`.
- **Regions stay.** Today one published extracted segment hides every provider axis. From this slice it replaces only the axes shown as
  `By segment`; regions and product lines stay. Their year can differ, so each axis in the answer gains `fy`, and the heading names it when they do.
- `GET /api/companies/{ref}/gaps` answers `{document: {filename, title} | null, gaps: [{id, label, state, note, run_id, released}]}`, gaps in the order above, filled ones left out.
  `document` is a stored file of type `annual_report` or `10-K` (the two the
  extraction reads); the newest by publication date, files without one by upload time; a dated file and an undated one compare by these two dates. `released` says whether the preset's current version may run. `state`: `running` while a run of that schema for this company is pending or running; else `review` when it has a fact of
  that schema waiting for review; else `missing`, with `note` `Last extraction failed.` or `Not found in the last extraction.` when the newest run ended so.
- `POST /api/companies/{ref}/gaps/extract` with `{gaps: [<id>, …]}` (analyst or higher) installs the preset where needed, starts one
  run per gap for this company, reading only `document`, and answers 202 and `{runs: {<id>: <run_id>}}`. It refuses the whole request, starting nothing: 422 for an unknown or empty list;
  409 `Upload an annual report first.` without a document; 409 `This extraction is already running.`; 409 `An approver must release the schema <name> first.` for an unreleased preset version;
  503 as today when no model is configured. The checks run in this order.
  The panel shows a gap with `released` false unticked and disabled, with the text `An approver must release the schema <name> first.`
- **Screen.** `Extract missing values` opens a panel listing every gap with a checkbox (missing ones ticked), the document and
  `Extract <n> values` (`Extract 1 value` for one). Without a document it shows an upload (`annual_report`, PDF, the existing `POST /api/documents/upload`) instead, and after the upload the list. No gap: `Nothing to extract. Every value we can extract is stored.`
  Where Overview shows an empty description or revenue block, a link `Extract from the annual report` opens the panel with only that gap ticked.
  While `running` the place reads `Extracting from the annual report.`, in `review` `Extracted, waiting for your review.` with a link `Review` to the run in Argus Review.
  The page asks for the state again every 5 seconds while something runs, and it survives a reload.

## Differences from the prototype

- The panel offers only what an extraction exists for: no regions, no missing financial years, no risk factors.
- The form field is `Theme`, the word the engagement pages use, not `Topic`; the export has a `Download` button after the format.
- The prototype shows an extraction's steps; the page shows the state and links to the run, whose page has the steps.

## Slices

| Slice | Content | After |
|---|---|---|
| 1 | Tabs, addresses, head, Overview; `/ledger` still shows today's ledger and documents | PR 908 |
| 2 | Stewardship tab, meetings endpoint | 1 |
| 3 | Ledger blocks, search | 2 |
| 4 | Start engagement, Export fact sheet | 3 |
| 5 | Company-profile preset, gaps endpoints, Extract missing values | 4 |

## Supersedes

`research-workbench`: AC-25 (tab names, key figures), AC-26 (the `Source` link; a figure itself opens the source now), AC-27 (section titles; the Transition part stays as AC-7 here) and
AC-30 (targets `/data`). `company-data-model`: AC-108 to AC-112 (ten tabs in the browser; the API rows AC-96 to AC-105 stay). `fast-rfp-and-reports`: AC-80, only its
company-page part (`Export report`). `theme-drivers` AC-35 stays: its address opens the block `Themes and drivers` with the section `Drivers`;
`ontology-context` AC-51 and AC-52 stay the same way with the section `Theme exposures`.

## Acceptance

"Fixture company" is a registry company the test creates with the facts and rows the row names; `<ref>` is its UUID. Browser rows run at 1440×900 unless they say otherwise.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | e2e app, a company | open `#/companies/<ref>` | the address becomes `#/companies/<ref>/overview`; the `role="tab"` names are exactly `Overview`, `Ledger`, `Transition`, `Stewardship` | holdout |
| AC-2 | 1 | same | open `#/companies/<ref>/data`, `#/companies/<ref>/facts`, `#/argus/ledger/<ref>` | each becomes `#/companies/<ref>/ledger` | holdout |
| AC-3 | 1 | `GET …/ledger` intercepted: revenue 100, 110, 121 USD million for FY2023 to FY2025, `cagr_pct` 10.0, operating income 12.1 and net debt -5 in FY2025, capex 24.2 in FY2025; no rating | open Overview | the `.key-figures` labels are `Revenue`, `Revenue growth`, `Operating income`, `Capex`, `Net cash`, `Rating` | holdout |
| AC-4 | 1 | same as AC-3 | read the figures' notes | growth `+10.0%` with `a year, 2023–2025`; operating income `10.0% margin`; capex `20.0% of revenue`; rating `—` with `not rated yet` | holdout |
| AC-5 | 1 | as AC-3 without net debt, with R&D 6 in FY2025 | open Overview | the fifth label is `R&D` | holdout |
| AC-6 | 1 | as AC-3, but only FY2025 stored and `cagr_pct` null | open Overview | growth reads `—` with `one year stored`; the Financials table has one year column, `FY2025` | holdout |
| AC-7 | 1 | a company with 64 indicators in 4 pillars | open `/transition` | sections, rows and row click as `research-workbench` AC-27 (Transition) and AC-28 say (must not change) | holdout |
| AC-8 | 1 | a company without any fact | open Overview | the page shows `No description stored yet.`, `Not stored yet.`, `No financials stored yet.` and growth `—` with `no revenue stored`; no `h2` `Main risks`, `Held in` or `Transition`; no page error | holdout |
| AC-9 | 1 | segments with axis `segment` of 3 lines (59.5, 22.6, 18.0 %) | open Overview | `Where the revenue comes from` lists the 3 names, largest first, each with its share | holdout |
| AC-10 | 1 | as AC-3, `GET /api/facts/<id>/trail` of that fact intercepted too | click the revenue of FY2025 in the Financials table | the right panel opens and names the trail's source | holdout |
| AC-11 | 1 | demo pack, Amazon, 1440 and 390 px, dark and light | open Overview and compare with prototype screen 01 | same sections in the same order; no sideways page scroll; the word `Strata` appears nowhere | evaluator |
| AC-12 | 3 | fixture company with an ISIN and revenue facts for two years | open `/ledger` | only the block `Financials` is open; no `role="tab"` other than the four page tabs | holdout |
| AC-13 | 3 | a company with only identifiers and one stored document | open `/ledger` | exactly the blocks `Company` and `Documents and sources` are drawn; the last line starts `No data yet: Financials, Segments and regions, Risk factors, Transition values` | holdout |
| AC-14 | 3 | as AC-12 | click `Open all` | every block is open and the button reads `Close all` | holdout |
| AC-15 | 3 | a company with risk factors `Data loss incident` (cyber security) and `Tax liabilities` (regulation) | type `data loss` into `Search the ledger` | `Data loss incident` is visible, `Tax liabilities` is not, and `Risk factors` is the only block drawn | holdout |
| AC-16 | 3 | as AC-15 | type `zzz` | the page shows `Nothing found for “zzz”.` | holdout |
| AC-17 | 3 | as AC-12 | open `#/companies/<ref>/data?tab=holdings` | the address becomes `#/companies/<ref>/ledger?open=portfolios`, and the block `Portfolios`, when drawn, is the open one | holdout |
| AC-18 | 3 | a company with facts on every ledger tab | compare the ledger with the answers of the ten `?tab=` calls | every value row's label and value is found in some open block | evaluator |
| AC-19 | 3 | as AC-12 | click the closed block `Company` | the `h1` and the tab row keep their position (top edge moves 0 px) | holdout |
| AC-20 | 2 | company X; meeting of type `Annual` on 2026-05-20 stored with source `vds` (2 items, one against management) and with source `npx_urth_demo` | `GET …/<X>/meetings` | 1 meeting, `source` `vds`, 2 items | holdout |
| AC-21 | 2 | company X; a meeting stored only with source `npx_urth_demo` | `GET …/<X>/meetings` | 1 meeting with `source` `npx_urth_demo` | holdout |
| AC-22 | 2 | company X; one meeting with items `10`, `2`, `1a` | `GET …/<X>/meetings` | `item_number`s in the order `1a`, `2`, `10` | holdout |
| AC-23 | 2 | company X; one item, one fund `FOR`, one fund `AGAINST` | `GET …/<X>/meetings` | one item with `vote` `split` and `against_management` true (management recommended `FOR`) | holdout |
| AC-24 | 2 | a random uuid; `not-a-uuid` | `GET …/meetings` | 404; 422 | holdout |
| AC-25 | 2 | engagement `e1` with activity `a1` | `GET …/history?kind=dialogue` | the item has `id` `a1` and `engagement_id` `e1` | holdout |
| AC-26 | 2 | company with engagement `Scope 3` started 1 Feb 2026, activity on 27 Nov 2026 `Call with IR`; AC-20's meeting | open `/stewardship` | on top `Last engagement activity` with `27 Nov 2026` and `Call with IR`, and `Last shareholder meeting` with `20 May 2026` and `1 of 2 against management` | holdout |
| AC-27 | 2 | as AC-26 with a second, older meeting | click the older meeting's row | its items appear with their `Management` and `Our vote` cells | holdout |
| AC-28 | 2 | a company without engagement and meeting | open `/stewardship` | `Last engagement activity` reads `None yet`; both lists read `None yet.` | holdout |
| AC-29 | 2 | demo pack, BASF, 1440 and 390 px, dark and light | compare with prototype screen 09 | same order and wording; the war-room page `#/issuerWarRoom/<uuid>` looks as before | evaluator |
| AC-30 | 4 | registry company X with an ISIN and no stewardship company | `POST /api/engagement/companies/<X>/issues` `{"theme":"Pay","reason":"r","severity":"high"}`, then `GET …/warroom` | 201; the war room lists 1 engagement with theme `Pay`, `reason` `r`, `priority` `high`, and `GET …/ledger?tab=stewardship` lists it too | holdout |
| AC-31 | 4 | registry company X without any ISIN | as AC-30 | same result | holdout |
| AC-32 | 4 | stewardship company `acme` linked to X by `company_uuid` | as AC-30 | the engagement's `company_id` is `acme`; no second stewardship company for X | holdout |
| AC-33 | 4 | theme `"  "`; a viewer | the same POST | 422; 403 | holdout |
| AC-34 | 4 | Journey: fixture company, analyst, on Overview | click `Start engagement`, type theme `Board elections`, choose `High`, press `Start engagement` in the panel, reload | the address is `/stewardship`; `Last engagement activity` reads `Engagement started: Board elections`; after the reload it still does | holdout |
| AC-35 | 4 | AC-20's meeting | click `Start engagement` | `Reason` holds `1 of 2 votes against management at the AGM on 20 May 2026.` | holdout |
| AC-36 | 4 | Journey: a company named `Test Co` | click `Export fact sheet`, choose `Excel`, press `Download` | a file `Test Co fact sheet.xlsx` is saved that opens as a workbook | holdout |
| AC-37 | 4 | a company whose only segments are published `seg_revenue_external` facts | `POST /api/reports/standard/company` as xlsx | the workbook contains each segment's name | holdout |
| AC-38 | 4 | a viewer | open the page | none of the three buttons is present | holdout |
| AC-39 | 5 | a company with no fact and no file | `GET …/gaps` | `document` null; gap ids `profile`, `segments`, `transition`, each `state` `missing` | holdout |
| AC-40 | 5 | same | `POST …/gaps/extract` `{"gaps":["segments"]}` | 409 `Upload an annual report first.`; no run is created | holdout |
| AC-41 | 5 | a company with an annual report file; the preset released; the worker stopped; `ARP_STANDINS_DIR` set | the same POST, then `GET …/gaps` | 202 with a run id under `segments`; that gap has `state` `running` and the same `run_id` | holdout |
| AC-42 | 5 | as after AC-41 | the same POST with `["profile","segments"]` | 409 `This extraction is already running.`; no run for `profile` | holdout |
| AC-43 | 5 | an annual report file; `sch_company_profile` not released | POST with `["profile"]` | 409 `An approver must release the schema Company profile first.` | holdout |
| AC-44 | 5 | `{"gaps":[]}`; `{"gaps":["x"]}`; a viewer with `["segments"]` | POST | 422; 422; 403 | holdout |
| AC-45 | 5 | a fact `seg_revenue_external` with status `pending_review` and none approved | `GET …/gaps`; open Overview | `segments` has `state` `review`; Overview reads `Extracted, waiting for your review.` and shows no segment amount | holdout |
| AC-46 | 5 | an approved `cp_business_description` `Makes test goods.` and `cp_employees` 1200 with a citation | open Overview | `What the company does` shows the text and a line starting `Source:`; `Employees` reads `1,200`; gap `profile` is gone from `GET …/gaps` | holdout |
| AC-47 | 5 | Journey: a company with a stored annual report and no segments, presets released, worker stopped, `ARP_STANDINS_DIR` set | on Overview click `Extract from the annual report`, press `Extract 1 value`, reload | the block reads `Extracting from the annual report.` before and after the reload | holdout |
| AC-48 | 5 | golden documents of `sch_company_profile` (three annual reports, committed with the slice) | `arp golden-set precision --schema sch_company_profile … --min-precision 0.9` | exits 0 | golden |
| AC-49 | 1 | segments with axes `operating_segment`, `geography`, `product_company`, `product_standard` | open Overview | `By segment`, `By region`, `By product line` in this order; the lines of `product_standard` are not on the page | holdout |
| AC-50 | 5 | provider revenue by `operating_segment` | `GET …/gaps` | no gap `segments` | holdout |
| AC-51 | 5 | provider revenue by `geography` and a published `seg_revenue_external` | `GET …/ledger?tab=segments` | axes `segment` and `geography`, each with its `fy` | holdout |
| AC-52 | 3 | 12 stored risk factors | open the block `Risk factors` | all 12 headings are in it; the closed line says `12 risks` | holdout |
| AC-53 | 2 | two `vds` meetings on one date, types `Annual` and `Special` | `GET …/meetings` | 2 meetings | holdout |
| AC-54 | 5 | a released `cp_employees`, first audit passed, a run started by `POST …/gaps/extract`, stand-in answer with confidence 1.0 and a grounded quote | the run completes | the fact is `pending_review`; gap `profile` has `state` `review` | unit |
| AC-55 | 2 | company with a `vds` meeting of type `Annual` on 2026-05-20 and one dated 30 days after today | open `/stewardship` | `Last shareholder meeting` shows `20 May 2026`; the later meeting is in the list, marked `upcoming` | holdout |
| AC-56 | 2 | as AC-55 | open Overview | `Last AGM` reads `20 May 2026` | holdout |
| AC-57 | 2 | a meeting with 5 items voted `FOR`, `FOR`, `ABSTAIN`, `WITHHOLD` and split, none against management | open `/stewardship` | the summary reads `2 for, 1 abstained, 1 withheld, 1 split` | holdout |
| AC-58 | 1 | revenue stored for FY2022 and FY2024 only | open Overview | growth of FY2024 in the Financials table reads `—` | holdout |
| AC-59 | 1 | risk factors in 6 themes with 6, 5, 4, 3, 2 and 1 entries | open Overview | `Main risks` lists the five largest, in that order, and the link `All 21` | holdout |
| AC-60 | 1 | a portfolio named `Test Fund` holds the company at 2.5 % | open Overview as a user who may read holdings | `Held in` shows `Test Fund` and `2.50%` | holdout |
| AC-61 | 1 | a GICS classification `255030` | open Overview | `Industry` reads `Broadline Retail` | holdout |
| AC-62 | 3 | AC-12's company | open `#/companies/<ref>/data?tab=nonsense` | the address becomes `#/companies/<ref>/ledger` | holdout |
| AC-63 | 4 | a company with revenue, operating income, net debt, a rating, risk factors, an own-vote AGM also stored as `npx_urth_demo`, and a holding | download the fact sheet as Excel | the workbook names `Operating margin`, `Net debt`, the rating, the risk themes and the portfolio, and counts the AGM once | holdout |
| AC-64 | 4 | demo pack, Amazon | download the fact sheet as PDF, compare with prototype screen 21 | every section of screen 21 that has data is in the file, with the same figures as Overview | evaluator |
| AC-65 | 4 | any engagement record | `POST /api/engagement/records/<id>/issues?name=X` with `{"theme":"T"}` | 200 with `record` and `issue_id` (must not change) | holdout |
| AC-66 | 5 | approved `cp_business_description`, no approved `cp_employees` | `GET …/gaps` | gap `profile` is listed | holdout |
| AC-67 | 5 | the newest run of `sch_segment_revenue` for the company failed; another company whose newest run completed without a value | `GET …/gaps` | `missing` with note `Last extraction failed.`; `missing` with note `Not found in the last extraction.` | holdout |
| AC-68 | 5 | no gap left | click `Extract missing values` | `Nothing to extract. Every value we can extract is stored.` | holdout |
| AC-69 | 5 | a company without a file | open the panel, upload a PDF | the panel shows the file's name and the button `Extract <n> values` | holdout |
| AC-70 | 5 | `sch_company_profile` not released | open the panel | the gap `Company profile` is disabled and says `An approver must release the schema Company profile first.` | holdout |
| AC-71 | 5 | stored annual report, preset released, no model configured | `POST …/gaps/extract` | 503; no run is created | unit |
| AC-72 | 5 | a company without segments | on `/ledger` click `extract` after `Segments and regions` in the last line | the panel opens with only `Revenue by segment` ticked | holdout |
| AC-73 | 4 | AC-63's company; an analyst without `holdings_reader`, where that right is enforced | download the fact sheet as Excel | the workbook contains neither the portfolio's name nor `Held in` | holdout |
| AC-74 | 2 | as AC-55 | open `/stewardship` | the meeting of 20 May 2026 is open; the upcoming one is closed and its row has no vote summary | holdout |

Must not change: the Transition tab (AC-7), the war room page and answers beside the named new fields (AC-29, war-room spec rows), `GET …/ledger?tab=` for all ten tabs beside the named new fields and AC-51, `POST /api/engagement/records/{company_id}/issues`.
