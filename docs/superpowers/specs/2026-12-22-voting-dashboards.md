# Voting dashboards on the one store: charts, builder, exports, fund reports

Status: Slices A to E built 2026-12-22. Amendment "Widgets on every page" (slices F to K): approved by the owner 2026-12-22
Slug: `voting-dashboards`
Risk: slice B is `risk:high` (an Alembic revision); the others are `risk:normal`. No new dependency, no change to auth.
Size: `L`, five slices, one PR each. Each PR says `Spec: voting-dashboards` and a `Rows:` line with single ids.
Basis: `one-voting-store` (PRs 825, 837 merged; 845 open). The owner's messages of 22 Dec 2026, 05:28 to 05:57 UTC:
keep the charts and graphics, add flexibility, keep the exports for a whole dashboard and for one widget, make them
look like the app on a light background, and add a quick complete Excel report of all votes per legal entity, fund or
fund group.

## Summary

`one-voting-store` removed the old ProxyDesk dashboards to cut code. The owner wants their analyses back: the same
chart look, more freedom, and Office exports. This spec rebuilds them on `vote_*` with far less code than the old
`vds_*` version: one query module (`vote_stats.py`), one chart module, one widget model.

## Decisions

Routes below are written `/votes/...`; the prefix is `/api/stewardship/voting/votes` everywhere (`vote_stats` router).

1. **Supersedes** `one-voting-store` decision 5 (dropped: builder, saved dashboards, fund groups, PowerPoint/Word/PDF
   export) and decision 6 (fund data dropped), and its row `one-voting-store` AC-32. Its other rows stand.
2. **Funds come into `vote_*`.** A VDS meetings file has one row per fund and meeting (`FundID`); `funds.json` is
   `{"data": [{"fundID", "fundName", "FundFamilyID", "FundFamilyName"}]}` (the family is the legal entity). The loader
   keeps both. The house vote is per meeting, not per fund: the votes of a fund are the votes of the meetings it held.
   N-PX rows have no funds and pass no fund or legal-entity filter.
3. **A widget** is `{title, group_by, then_by?, measure, chart, filters}`: `measure` is one of `items`, `voted`,
   `against_management`, `against_pct`, `meetings`; `chart` is `table` or one of the 12 chart ids; `filters` are the
   query parameters of `GET /votes/stats` (including `fund` and `legal_entity`). A **dashboard** is `{id, title,
   widgets}`. The four views stay exactly as `one-voting-store` built them; a `Save as dashboard` button on each view
   copies its tables and its current filters into a custom dashboard, shown in a fifth tab `Dashboards`
   (`view=dashboards`). Custom dashboards and fund groups are `app_documents` (namespaces `vote_dashboards` and `vote_fund_groups`, key = id; the
   namespaces `stewardiq_voting_dashboards` and `stewardiq_voting_fund_groups` hold the old screen's documents, which slice E
   deletes, so they are not reused), shared by all users, last write wins; no new table.
4. **Charts** are hand-drawn SVG (no chart library): `Bars`, `Lines`, `Ranking bars`, `Lollipop ranking`,
   `Stacked share`, `Donut`, `Treemap`, `Waffle`, `For vs against`, `Scatter`, `Heat map`, `Small multiples`. The table is
   the default; every chart can be shown as the table of the same rows.
5. **Exports** of a dashboard and of one widget: XLSX, PPTX, DOCX, PDF. They look like the app on the light theme: the
   chart colours of `charts.tsx`, the light tokens of `DESIGN.md`, a white page, the table style of the screen. The
   browser draws each chart with the light tokens and sends its PNG with the rows; the server builds the file
   (`openpyxl`, `python-pptx`, `python-docx`, `reporting.browser.print_a4_pdf`; the `reporting` extra, as the answer
   export). The export body is not scanned for disclosure: it holds the user's own voting figures.
6. **The votes report** is one Excel file for a scope: all funds, one legal entity, one fund or a saved fund group.
7. **Unit** stays the ballot item; `against_pct` stays against management / all items, two decimals.

## Design

### Funds (slice B)

- Revision `<next>_vote_funds`, `down_revision` the single head on `main` (at the time of writing `0042_one_verdict_guard`).
  `vote_funds(fund_id text pk = '<customer_id>:<FundID>', source, name, family_id int null, family_name null)` and
  `vote_meeting_funds(meeting_id fk vote_meetings.meeting_id, fund_id fk vote_funds.fund_id, pk both)`. Idempotent
  (`if_not_exists`), one head. A meeting row whose `FundID` is not in `funds.json` gets a fund named `Fund <FundID>`
  without a family; with no `funds.json` the funds are named that way too.
- `load_vds` reads `funds.json` (optional) and every meeting row's `FundID`; a re-run adds missing rows and changes
  nothing else. The summary gains `funds` and `meeting_funds`, each `{created, updated, unchanged}`.
- Filters `fund` (repeatable `<customer_id>:<FundID>`) and `legal_entity` (repeatable family name) on `/votes`,
  `/votes/stats`, `/votes/export` and `/votes/report`: a meeting passes when it was held by a selected fund or by a fund
  of a selected entity; with both, a fund of either. An unknown fund id is 422. `GET /votes/funds` lists
  `{fund_id, name, legal_entity, meetings}`.
- Fund groups: `GET /votes/fund-groups` returns `[{name, fund_ids}]`; `PUT /votes/fund-groups` replaces the list (body
  the same list; names unique, each id must exist, else 422). A group is used by passing its ids as `fund`.
- Slice 5 of `one-voting-store` refuses to drop `vds_meeting_funds` while a link of it is not in `vote_meeting_funds`
  (message: `vds_* fund links are not in vote_*. Run scripts/ingest_vds.py on the source files, then upgrade again.`).
  `one-voting-store` AC-34 and AC-35 create no `vds_meeting_funds` row and are unchanged.

### Votes report (slice C)

`GET /votes/report?format=xlsx` plus the filters above, 200 with the XLSX media type and
`Content-Disposition: attachment; filename="votes-report-<scope>.xlsx"`; `<scope>` is `all`, `legal-entity-<name>`,
`fund-<name>` or `group-<name>`, lower case, other characters `-`. An unfiltered call is scope `all` (every fund).
More than 250,000 items: 422 `Too many rows to export; narrow the filters.`

- `Summary`: `A1:B4` hold `Scope` (`All funds`, `Legal entity: <name>`, `Fund: <name>`, `Fund group: <name>`), `Years`
  (`2024-2025`), `Source` (the filter or `all`), `Created` (UTC date). Row 6 is the header: `Category`, `Items`, `For`,
  `Against`, `Abstain`, `Withhold or other`, `No vote`, `Against management`, `Against %`. Then one row per category
  (an item in two categories counts in both) sorted by `Items` descending then name, and a last row `Total` of distinct
  items. `For + Against + Abstain + Withhold or other + No vote = Items` in every row. `Withhold or other` is withhold,
  one_year and any other stored vote; `No vote` is an item without a decision.
- `Votes`: header and one row per item: `Company`, `Country`, `Meeting date`, `Item`, `Agenda item`, `Category`,
  `Management recommendation`, `Vote` (`For`, `Against`, `Abstain`, `Withhold` or the stored vote capitalised; blank
  without a decision), `Against management`, `Rationale`, `Funds`. Sorted by `Company`, `Meeting date`, `Item` as a
  number (non-numbers last), then item id. `Funds` is every fund that held the meeting; with a fund or entity filter
  only the selected ones. Text cells pass `csv_text`.
- The screen has an `Excel report` button on the Overview and Company views with a scope picker: all funds, legal
  entity, fund, fund group.

### Dashboards (slice D)

`Dashboards` tab: the custom dashboards (list), `+ New dashboard`, then widget cards: title, chart or table, the
`Table/Chart` switch, edit, remove, move up/down, widget export. `+ Add widget` is a form with the fields of the widget.
Routes: `GET /votes/dashboards` (`[{id, title, widgets: n}]`), `GET /votes/dashboards/{id}`,
`PUT /votes/dashboards/{id}` (body `{title, widgets}`; `id` is a client UUID; creates or replaces; 422 for an unknown
`group_by`, `measure` or `chart`), `DELETE /votes/dashboards/{id}`. Export: `POST /votes/dashboards/export/{fmt}`, `fmt`
`xlsx`, `pptx`, `docx` or `pdf` (else 422), body `{title, scope_text, widgets: [{title, subtitle, columns, rows, png}]}`
(`png` base64 or null; at most 30 widgets, 1,000 rows each; a body over 25 MB is 413). A widget export is a dashboard of
one widget; a dashboard export has a title page / title slide / heading block first, a widget export has not. Sheet,
slide, section names are the widget titles; XLSX sheet names drop `[]:*?/\` to `_`, are cut to 31 characters and made
unique with ` (2)`. The PDF needs Chromium; tests of it skip without it, as the answer export's do. The PPTX route needs
`python-pptx` and says `Install the 'reporting' extra` otherwise.

### Slices

| # | Content | Risk | Order | Rows |
|---|---|---|---|------|
| A | `then_by` on stats; `charts.tsx`; Table/Chart switch; tests (built, in review order after PR 845) | `risk:normal` | after PR 845 | AC-1..7 |
| B | Revision `0043_vote_funds`; loader; filters; fund list and groups; `ingest_vds.py --dry-run` | `risk:high` | after A | AC-8..18 |
| C | `/votes/report`; `Excel report` button | `risk:normal` | after B | AC-20..29 |
| D | Widgets, dashboards routes and tab, dashboard and widget export | `risk:normal` | after C | AC-30..44 |
| E | Slices 4 and 5 of `one-voting-store`, after D; the drop revision is `0044_drop_vds_tables` and carries the fund-link guard | as there | after D | its rows, AC-19 |

Slices C and D have journey rows: each gets a throwaway prototype first (factory stage 1b).

## Acceptance

Fixture G is fixture F of `one-voting-store` plus `funds.json`: fund `1:1` `Alpha Growth` (family `Alpha Asset
Management`), fund `1:2` `Beta Index 600` (family `Beta Funds S.A.`). Meeting 1 has funds 1 and 2, meetings 2 and 3
have fund 1 (as F's meetings file). Items of F: meeting 1 has three (`Elect Jane Roe as director` for,
`Approve remuneration report` against, the climate shareholder proposal for), meeting 2 two, meeting 3 one.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | F loaded | `GET /votes/stats?group_by=year&then_by=region&source=vds` | Every row has `key` and `key2`; the rows of `2025` add up to items 5, those of `2024` to items 1 | holdout |
| AC-2 | F loaded | Same call, then without `then_by` | `totals` are equal in both | holdout |
| AC-3 | Any | `then_by` equal to `group_by` | 422 | unit |
| ~~AC-4~~ | ~~The demo-pack app, Overview~~ | ~~Choose `Heat map` on the category table~~ | Retired by the amendment: the figure is checked by AC-62 | evaluator |
| ~~AC-5~~ | ~~The demo-pack app, Overview~~ | ~~Open `Show as` of the category table~~ | Retired by the amendment: chart types are chosen in the edit panel, AC-70 | unit |
| ~~AC-6~~ | ~~The demo-pack app~~ | ~~Choose each of the 12 charts in the dark and the light theme, at 1440 px and 390 px~~ | Retired by the amendment: replaced by AC-90 | evaluator |
| ~~AC-7~~ | ~~First render of Overview~~ | ~~Count~~ | Retired by the amendment: the new Overview, AC-61 | unit |
| AC-8 | A database at the head before this revision | `arp db upgrade` | Exit 0; tables `vote_funds` and `vote_meeting_funds` exist | unit |
| AC-9 | Same | `arp db upgrade` twice, then downgrade one revision and upgrade | Each exit 0; no error from the second run | unit |
| AC-10 | No `vds` rows | Load G | Output `funds.created` 2, `meeting_funds.created` 4; `meetings.created` 3 | holdout |
| AC-11 | G loaded | Load G again | `funds` and `meeting_funds` are all `unchanged`; row counts as before | holdout |
| AC-12 | F loaded by slice 1 (no fund rows) | Load G | `meetings`, `items`, `decisions` all `unchanged`; `funds.created` 2; `meeting_funds.created` 4 | holdout |
| AC-13 | F loaded without `funds.json` | Read `GET /votes/funds` | Fund `1:1` is named `Fund 1`, `legal_entity` null | holdout |
| AC-14 | G loaded | `GET /votes/stats?group_by=year&source=vds&legal_entity=Beta Funds S.A.` | `totals.meetings` 1, `totals.items` 3 | holdout |
| AC-15 | G loaded | `GET /votes?source=vds&fund=1:1&fund=1:2` | `total` 6 (each item once although meeting 1 has two funds) | holdout |
| AC-16 | G loaded | `GET /votes/funds` | Two rows: `Alpha Growth` with 3 meetings and `Beta Index 600` with 1 | holdout |
| AC-17 | G loaded | `GET /votes?fund=9:9` | 422 | unit |
| AC-18 | A new app instance on a database where a group of fund `1:2` was saved by `PUT /votes/fund-groups` | `GET /votes/fund-groups` | `[{"name": ..., "fund_ids": ["1:2"]}]` | unit |
| AC-19 | `vds_meeting_funds` holds a link that `vote_meeting_funds` lacks, DB at the revision before the drop | `arp db upgrade` | Exit not 0; output contains `vds_* fund links are not in vote_*`; the link row still exists | unit |
| AC-20 | G loaded | `GET /votes/report?format=xlsx&source=vds` | 200, the XLSX type, filename `votes-report-all.xlsx`; sheets `Summary` and `Votes` | holdout |
| AC-21 | Same | Read `Summary` rows 1 to 6 | `A1` `Scope` `B1` `All funds`; `A2` `Years` `B2` `2024-2025`; `A3` `Source` `B3` `vds`; row 6 is the nine headers in the order of the design | holdout |
| AC-22 | Same | Read the `Summary` rows from row 7 | `DIRECTOR ELECTIONS`: items 2, for 1, against 1, against management 1, against % 50; `SECTION 14A SAY-ON-PAY VOTES`: 1, 0, 1, 1, 100 | holdout |
| AC-23 | Same | Read the `Total` row and each category row | `Total` items 6; in every row For + Against + Abstain + Withhold or other + No vote equals Items | holdout |
| AC-24 | Same | Read `Votes` | A header and 6 rows, sorted by company, meeting date, item number; the Beta formula item reads `'=HYPERLINK(1)` as text | holdout |
| AC-25 | Same | Read `Funds` of the three items of meeting 1 | `Alpha Growth;Beta Index 600` | holdout |
| AC-26 | G loaded | The call with `legal_entity=Beta Funds S.A.` | Filename `votes-report-legal-entity-beta-funds-s-a.xlsx`; `B1` `Legal entity: Beta Funds S.A.`; `Votes` has 3 rows, `Funds` reads `Beta Index 600`; the `Total` row is 3 | holdout |
| AC-27 | G loaded, a group `Beta only` of fund `1:2` saved | The call with `fund=1:2` | Same rows as AC-26; `B1` `Fund: Beta Index 600` | holdout |
| AC-28 | 250,001 matching items | `GET /votes/report?format=xlsx` | 422 `Too many rows to export; narrow the filters.` | unit |
| ~~AC-29~~ | ~~The demo-pack app with G loaded. Journey~~ | ~~On Overview click `Excel report`, pick scope `Fund`, `Alpha Growth`, download~~ | Retired by the amendment: the report moves to the page export, AC-85 | holdout |
| ~~AC-30~~ | ~~The app. Journey~~ | ~~`Dashboards` tab, `+ New dashboard`, title `T1`, add the widget `Heat map`, category by year, items; `Save`; reload~~ | Retired by the amendment: replaced by AC-69 | holdout |
| ~~AC-31~~ | ~~The Overview view~~ | ~~Click `Save as dashboard`~~ | Retired by the amendment: every page is a layout that can be saved, AC-68 | holdout |
| ~~AC-32~~ | ~~A saved dashboard of widgets W1, W2, W3~~ | ~~Remove W2, `Save`, reload~~ | Retired by the amendment: replaced by AC-71 | holdout |
| AC-33 | A saved dashboard | `DELETE /votes/dashboards/{id}`, then `GET` | 204, then 404 | unit |
| AC-34 | Any | `PUT /votes/dashboards/{id}` with `measure` `bogus` | 422; nothing stored | unit |
| AC-35 | A body of three widgets, each with 2 rows and a PNG | `POST /votes/dashboards/export/xlsx` | A workbook with 3 sheets named by the titles, each a header and 2 rows and exactly one image | unit |
| AC-36 | Same | `.../pptx` | 4 slides: a title slide, then 3 slides each with one picture and one table | unit |
| AC-37 | Same | `.../docx` | The headings are the dashboard title, then the 3 widget titles in order; 3 pictures and 3 tables | unit |
| AC-38 | Same, Chromium available | `.../pdf` | A PDF whose text holds the 3 titles in this order | unit |
| AC-39 | A body of one widget | The four formats | No title page, title slide or title heading: 1 sheet, 1 slide, 1 table, a PDF of one section | unit |
| AC-40 | Widgets titled with 40 characters equal in their first 31 and a title with `[]:*?/\` | XLSX | Sheet names `<31 chars>` and `<29 chars> (2)`; the title with forbidden characters has them as `_` | unit |
| AC-41 | A body over 25 MB, and a body with 31 widgets | Any format | 413, and 422 | unit |
| AC-42 | `fmt` `rtf` | The export route | 422 | unit |
| AC-43 | A dashboard exported in each format, palette `App` | Open the files | Page, slide and sheet backgrounds are white; chart colours are the light colours of the palette `App`; table headers use the screen's header colour and hairlines; no dark panel | evaluator |
| ~~AC-44~~ | ~~The app. Journey~~ | ~~On the `Dashboards` tab click a widget's export `PPTX`~~ | Retired by the amendment: replaced by AC-84 | evaluator |

Must not change: `one-voting-store` AC-1..31 and AC-33..42 (the loader output gains `funds` and `meeting_funds`; no
one-voting-store row asserts their absence) and AC-34, AC-35.

**Superseded rows:** `one-voting-store` AC-32 (no dashboard, fund-group or export controls): replaced by AC-29 to AC-32
and AC-44. The screen, dashboard and export behaviour of `2026-12-19-stewardiq-voting-studio` stays retired; this spec does
not bring back its split-vote detector.

---

# Amendment 2026-12-22: widgets on every page, recorded reasons

Size: `L`, six slices, one PR each. Every slice is `risk:normal`: no Alembic revision, no new dependency, no change to auth.
Basis: the owner's messages of 22 Dec 2026, 16:09 to 22:31 UTC, and the approved clickable prototype
(https://claude.ai/artifact/QnugEFZckp4fK1D3gVoTFW). Where this text is silent, the prototype decides the look and the wording.

## What changes

Voting Analytics (`#/proxybeacon/analytics`) gets four pages, `Overview`, `Proposals`, `Company` and `Benchmark`. Everything on a
page is a widget the user can move, resize, edit, duplicate, remove, add and export. The old views `Categories` and
`Dashboards` go away: a saved layout belongs to its page. The reason for a vote is shown word for word where the public
vote disclosure publishes one, with our guideline and its expectation next to it.

## Decisions

A1. **Own votes are the default.** Without a `source` parameter the routes `/votes`, `/votes/stats`, `/votes/export` and `/votes/report` leave out the filed votes of
    the index fund (`npx_urth_demo`) when any `vds` meeting is stored. `source=all` means every source. An explicit source works as before. The old
    screen's `All sources` sends `source=all`. A stored dashboard without the key `page` is from before this amendment: reading it sets `filters.source` to
    `["all"]` in every widget without a source, so nothing that is saved changes. Cell B3 of `/votes/report` reads `All` for `source=all` and when the
    default leaves nothing out, else `Own votes`.
A2. **Labels of an item** come from pure functions in `arp/domains/stewardiq/vote_labels.py`; the text rules are listed under "Text rules":
    - `pillar`: `E`, `S` or `G`; `topic`: one of seven new topics or null;
    - `issue`: the agenda text without roles, years and brackets, so that the same item is found at the next meeting;
    - `area`: the subject every item has, from its type: `board`, `pay`, or the id of one policy issue;
    - `guidelines`: a list of `{id, section, expects}`. **Recorded:** the section numbers in the stored reason (`1.1.9`) are looked up in
      `arp/stewardship/data/guideline_sections.json` (a number counts at the start of the reason or of a
      line, and after `- ` or `: `; "Please refer to Item 4.1.1" does not count). **Derived:** the item was voted against management and its reason names no known
      section, or there is no reason: one entry with the id of the area and `section` null. Else the list is empty.
      `area` is then the area of the first recorded guideline, so that chart and reason never contradict each other.
    N-PX items have no `area` and no `guidelines`: the filing gives no reason and the votes are not ours.
A3. **Expectation.** For a recorded guideline: `expects` of its section, our own short wording, 121 sections. For a derived one: `rationale` of
    the position in `am_house_voting_policy.json`; `board` and `pay` have the two texts of the prototype. The screen says whose text it is:
    `Published reason` (upright, word for word), below it `Our guideline expects` with name and expectation. A derived guideline stands in italics
    with `Derived from the type of item`, also when a reason without a section is published. Nothing is guessed about a single vote.
A4. **One fact file for the screen.** `GET /votes/cube` returns all votes once, folded to meetings and kinds of items; the browser computes every
    chart, filter and comparison from it, so that a change of filter needs no request. The server keeps the labels and the result in memory
    under a stamp: number of rows and sum of `xmin` of `vote_meetings`, `vote_items`, `vote_decisions`, `vote_meeting_funds`, `vote_funds`,
    `companies`, `stw_companies`, and a hash of the section file, the house policy and `vote_labels.py`. A changed row or rule changes the stamp. Vote lines, company pages and files come from the SQL routes.
A5. **Layouts** are the documents of slice D (`vote_dashboards`), shared by all users, with `page` and more widget fields. The ready-made ones live in the
    code and cannot be overwritten or deleted. Documents saved before keep working. Saving under the title of the own layout that is open
    replaces it; the screen refuses any other title that exists on the page, ready-made ones included, with `A layout with this name exists.` The page filters are in the address
    and are not saved with the layout.
A6. **The chart drawing, the widget frame, the edit panel and the palettes** are the shared ones of `frontend/src/components/charts/widget/`, which the build of
    `portfolios-workspace` adds in its next PR (its slice 3a). `WidgetGrid.tsx` is built here, in the same folder, and used by slice 4 of that spec (agreed between the two
    builds): it knows nothing about votes, takes the widths it may offer from its caller (there 2, 3, 6; here 2, 3, 4, 6) and reports order and widths through
    `onChange`. Slice K deletes `proxybeacon/voteCharts.tsx`, and `components/charts/charts.tsx` when nothing imports it any more.
A7. **Page header and scroll bars** are the app-wide ones (PR 908). The screen adds none.
A8. **Not built although the prototype names it:** the dimension `Voting policy`, because no vote says under which policy it was cast. **Changed:** the
    prototype's `Share against, by policy guideline` counts by `area` (`Subject`), because a cited guideline exists only for votes that broke it, so its share
    against would always be near 100 %. The new dimension `Policy guideline` counts votes against only.
A9. **Repeated breach:** a company whose items of the same `area` were voted against management in at least two calendar years, own votes only. The year
    filter does not apply, all others do. Areas judged case by case are left out: `gov.shareholder_proposals`, `social.shareholder_proposals`,
    `climate.shareholder_proposals`, `climate.say_on_climate`, `capital.mergers_acquisitions`, `general.default_management`.
A10. **A company** is its ISIN, without one its name. Its shown name is that of its newest own meeting; the search finds every name. `?company=` takes a name
    or an ISIN.

### Text rules

First match wins, case is ignored, `\b` stands around each word group.

- **`pillar`:** `E` when `_ENV_RE` of `vds_load.py` matches the text, else `S` when `_SOC_RE` matches, else `G`.
- **`topic`:** `AI governance`: artificial intelligence, ai, algorithmic, facial recognition. `Climate and nature transition`: transition plan, climate,
  biodiversity, nature, deforestation, net-zero, net zero. `Virtual meetings`: virtual, electronic meeting, hybrid meeting, remote participation.
  `Cybersecurity and data privacy`: cyber security, cybersecurity, data privacy, data breach, information security. `Emissions in the value chain`: scope 3, value
  chain emissions, methane, fossil fuel, financed emissions, ghg, greenhouse. `Workforce and human rights`: human rights, living wage, freedom of
  association, pay gap, gender pay, worker safety, supply chain labor. `Anti-ESG proposals`: anti-esg, dei, civil rights audit, viewpoint, debanking, ideological,
  discrimination.
- **`issue`:** drop ` (…)`; drop ` for Fiscal Year …`, ` for FY …` and ` for the Year Ended …` to the end, and a year at the end (` for 2025`); a year that
  names a plan (`2025 Share Scheme`) stays; `Approve Discharge of Management Board Member `, `Approve Discharge of Supervisory Board Member ` and
  `Approve Discharge of ` become `Discharge: `; `Elect [Director]` and
  `Reelect [Director]` (also `Re-elect`) become `Election: `; for elections, ratifications and appointments drop ` as …` and ` to …`. So `Elect John Doe as director` gives
  `Election: John Doe`, and `Approve Discharge of Management Board Member Jane Roe for Fiscal Year 2024` gives `Discharge: Jane Roe`.
- **`area`:** in this order: `one-vote`, `recapitalization plan` → `capital.one_share_one_vote`; for management proposals `virtual` → `rights.shareholder_rights`,
  `appoint` with `committee` → `board`, `repurchase` → `capital.share_buybacks`, `stock plan` → `pay` (these words also inside a longer one: `Reappoint … Compensation Committee` is `board`); for shareholder proposals `child`, `human rights`, `hate`,
  `pay gap` → `social.shareholder_proposals`; then the kind of `voting_kinds.classify`: `director_election` → `board`; `say_on_pay`,
  `say_on_pay_frequency`, `remuneration_policy` → `pay`; `auditor_ratification` → `audit.auditor_tenure`; any other kind → the first position of the house policy with that `vote_target`; without
  one `gov.shareholder_proposals` or `general.default_management`. Every `board.*` id folds to `board`, every `pay.*` id to `pay`.
- **Sections in a reason:** every number of two or three parts, with an optional letter part (`1.1.11.b`), that stands at the start of the reason, or after `Against - `,
  `For - `, `Withhold - `, `Abstain - ` or a line break. Whole parts are compared: `1.1.11.c` falls back to `1.1.11`, `1.1.1.b` never matches `1.1.11.b`; a section that is not in
  the file takes the entry of the longest shorter one; none found means unknown (`2.9.9`: neither `2.9` nor `2` is in the file). Several sections give several guidelines, in the order of the text, each id once.
  A number that runs on (`5.12.2024`, `5.5%`) is no section.
- **Older numbers:** in spring 2026 the guidelines renumbered the sections about issuing shares. When the words after the number speak of an `issuance`, of shares that `can be
  issued` or of `preferred shares`, 4.3.2, 4.3.3 and 4.4.4 are read as today's 4.2, 4.3.5 as 4.2.7, 4.3.6 as 4.2.8 and 4.3.7 as 4.2.5. `section` stays the published number.
- **Section file** (slice F writes `section: {id, expects}`, the texts are part of its PR), id and its sections:
  `gov.controversy_accountability`: 1.1.1, 1.1.1.a, 1.1.1.d, 1.1.1.e;
  `climate.disclosure`: 1.1.1.b;
  `board.responsiveness`: 1.1.1.c, 1.1.19, 1.2.24;
  `stewardship.engagement_escalation`: 1.1.1.f;
  `capital.one_share_one_vote`: 1.1.1.g, 4.2.1, 4.3.1, 6.1.5;
  `board.election_practices`: 1.1.2, 1.1.3, 1.1.4, 1.1.5, 1.1.6;
  `board.chair_ceo_separation`: 1.1.7, 1.1.8, 1.1.20;
  `board.overboarding`: 1.1.9, 1.1.24;
  `board.committee_independence`: 1.1.10, 1.1.12, 1.1.13, 1.1.15, 1.1.22, 1.2.22;
  `board.independence`: 1.1.11, 1.1.11.a, 1.1.17, 1.1.18, 1.1.21, 1.1.23;
  `board.gender_diversity`: 1.1.11.b;
  `capital.mergers_acquisitions`: 1.1.14, 1.2.9, 7, 7.2, 7.2.2, 7.2.4, 7.2.6;
  `board.attendance`: 1.1.16, 1.1.25, 1.1.26;
  `audit.discharge`: 1.2, 1.2.5, 1.2.6, 1.2.8, 1.2.10, 1.2.14, 1.2.15, 1.2.16, 1.2.17, 1.2.18;
  `pay.performance_alignment`: 2.1.1, 2.1.2, 2.1.3, 2.3.2, 2.3.3, 2.3.3.a, 2.3.3.b, 2.3.4, 2.3.6, 2.4.1;
  `pay.disclosure`: 2.1.4, 2.1.6, 2.2, 2.2.1, 2.2.2, 2.2.4, 2.4.2, 2.4.4;
  `pay.quantum`: 2.1.5, 2.3.1, 2.4.5;
  `pay.esg_metrics`: 2.2.3;
  `pay.equity_plans`: 2.3.5;
  `pay.severance`: 2.4.3;
  `pay.non_executive_fees`: 2.4.6, 2.4.7, 2.4.8, 2.4.9;
  `audit.financial_statements`: 3.1, 3.2.1, 4.1;
  `audit.auditor_tenure`: 3.2.2, 3.2.4, 3.2.7, 3.2.8, 3.2.9, 3.2.10;
  `audit.non_audit_fees`: 3.2.3, 3.2.5, 3.2.6;
  `capital.share_issuance`: 4.2, 4.2.7, 4.2.8;
  `capital.takeover_defences`: 4.2.5, 4.3.3, 4.4.3, 7.1;
  `capital.share_buybacks`: 4.3, 4.3.4, 4.3.5, 4.4, 4.4.4, 4.4.5;
  `climate.say_on_climate`: 5;
  `rights.shareholder_rights`: 6, 6.1.1, 6.1.2, 6.1.3, 6.1.7, 6.1.8;
  `capital.related_party_transactions`: 8;
  `gov.shareholder_proposals`: 9, 9.1;
  `social.shareholder_proposals`: 9.2;
  `climate.shareholder_proposals`: 9.3.

## Design

### Routes (slices F and G)

- **Filters.** `VoteFilter` and the query parameters of the four routes gain `month` (1 to 12), `vote`, `meeting_type`, `pillar`, `topic`, `area` and `guideline` (an id of
  `guidelines`), each repeatable. `pillar`, `topic`, `area` and `guideline` are answered from the labels in memory: the route passes the matching item ids to the
  same SQL as one array (`= ANY`). `GET /votes` gains `sort` (`date`, `company`, `item`, `category`, `vote`; default `date`) and `desc` (default true for `date`, else false); ties end with
  company, meeting date and agenda order.
- **Agenda order:** the item number by the value of its parts (`2` before `10`, `4.2` before `4.10`); items without a number follow, by the last part of their
  external id.
- **A line** of `GET /votes` gains `isin`, `meeting_type`, `pillar`, `topic`, `issue`, `area`, `guidelines`. `rationale` stays the stored text.
- **`GET /votes/guidelines`:** `[{id, name, expects}]`, every id an item can carry, sorted by id. Names come from `policy_issue_catalogue.json`, `expects` is the
  `rationale` of the position in the house policy. Three ids have none there: `board` (`Board composition`: `Independence, number of mandates, attendance, gender diversity or
  combined chair and CEO. The item alone does not tell which one applied.`), `pay` (`Executive pay`: `Link to performance, amount, severance or disclosure. The item alone does
  not tell which one applied.`) and `board.election_practices` (`Candidates are qualified, disclosed and elected one by one for short terms.`).
- **`GET /votes/export`** (CSV and XLSX): columns `Meeting date`, `Company`, `ISIN`, `Country`, `Item no.`, `Item`, `Category`, `Proposed by`, `Management`, `Our vote`, `Against
  management`, `Published reason`, `Guideline`, `Our guideline expects`. A derived guideline is followed by ` (derived)`; several are joined by `; `, as are several
  categories. `Against management` is `Yes` or `No`. Dates are ISO, countries are English names. The CSV starts with a UTF-8 byte order mark. Order: newest meeting
  first, then company, then agenda order. No internal id. Category names: `Director elections`,
  `Corporate governance`, `Say on pay` (`SECTION 14A SAY-ON-PAY VOTES`), `Capital structure`, `Extraordinary transactions`, `Audit` (`AUDIT-RELATED`), `Shareholder rights` (`SHAREHOLDER RIGHTS AND
  DEFENSES`), `Environment and climate` (`ENVIRONMENT OR CLIMATE`), `Other social issues`, `Compensation`, `Human rights and workforce` (`HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE`), `Diversity and
  inclusion` (`DIVERSITY, EQUITY, AND INCLUSION`), `Investment company matters`; any other in sentence case. Votes: `For`, `Against`, `Abstain`, `Withhold`, `Did not vote`, `One year`; any other in
  sentence case.
- **`GET /votes/cube`:** `{stamp, funds: [{fund_id, name, legal_entity}], companies: [{name, names, isin, sector}], kinds: [{category, vote, proponent, pillar, topic,
  area, guidelines, against, reason}], meetings: [[source, date, company, country, region, meeting_type, [fund, …], [kind, count, …]], …]}`. `company`, `fund` and `kind`
  are positions in the lists above; `guidelines` are ids; `reason` says that a published reason is stored. The answer carries `ETag`; `If-None-Match` gives 304.
- **`GET /votes/repeats`:** `{again, back, items: [{company, isin, item, category, pillar, area, meetings: [{date, against}]}]}` without filters: own items with the same
  `issue` at the same company that were voted against at two or more meetings, most votes against first, then company, then item. `category` is a list. `again` counts how
  often an item voted against was voted against at its next meeting, `back` how often not, over all own items.
- **Dashboards:** `DashboardIn` gains `page` (`overview`, `proposals`, `company`, `benchmark`; default `overview`). `Widget` gains `kind` (`chart`, default, or a special
  widget: `key_figures`, `proposals`, `against_by_year`, `by_category`, `by_year`, `by_pillar`, `timeline`, `peers`, `master_data`, `funds`, `agenda`, `how_to_read`, `gap`,
  `over_the_years`, `new_topics`, `vote_lines`, `repeats`, `breaches`), `size` (2, 3, 4 or 6 sixths of the width; default 3), `table` (default false), `more` (up to three
  further measures) and `hide` (names of key figures). `group_by` is needed for `chart` only. In a dashboard `group_by` and `then_by` also take `month`, `vote`,
  `meeting_type`, `fund`, `legal_entity`, `pillar`, `topic`, `area`, `guideline`, and `measure` also `fund_votes`, `for_pct`, `share_pct`, `with_reason`; `/votes/stats` keeps its
  eight groups. The list gains `page`. A widget of `kind` `chart` with `chart` `table` opens as a table. `WidgetFilters` gains the new filter fields
  and `all` as a source; `filters` of a saved widget is AND-ed with the page filter; widgets added on the new screen store none.
- **Measures:** `for_pct` = items voted `for` / items with a vote other than `do_not_vote`; `share_pct` = items / all items of the selection; `fund_votes` = sum over the meetings of the
  selected funds that voted there; `with_reason` = items with a published reason; `against_pct` as in `one-voting-store`.

### Screen (slices H to J)

- **Address:** `view` (`overview`, default, `proposals`, `company`, `benchmark`), `layout` (id or name), `company`, and the filters under the names of the API. A reload
  and a shared link show the same. `?view=company&company=<name>` of the company page keeps working.
- **Every page:** tabs; one bar with the layout menu (ready-made, own, `New empty`, delete own after `Delete layout?`), `Save`, `Style` (eight palettes, `Show values on
  charts`; kept in the browser), `Export`, `+ Add widget`, the same size on every page; one filter row; the grid. Leaving an edited layout asks `Open without
  saving?`. Removing a widget offers `Undo`.
- **Widget:** grip, title, one line that says what it shows, `Chart | Table`, `Export`, menu (edit, duplicate, width, move, remove). It starts as a chart. Moving: mouse,
  finger, arrow keys on the grip; `Escape` cancels. The corner changes the width in steps. Lists show ten rows, the rest scrolls inside.
- **Edit panel:** what to show, measure, show beside it, split by, the 12 chart types, width, title. A chart type that does not fit is disabled and says why. Changes
  are seen at once; `Done` closes the panel.
- **Filters** (Overview and Proposals): funds, fund groups and the index fund in one menu with `Save the selection as fund group`; years; companies, category, E/S/G, proposed
  by, market, sector, meeting type, vote, guideline, `Against management only`; each as a chip that can be removed. `Search company, item or reason` filters
  the Proposals list only, and says so.
- **Overview**, ready-made: `Overview` with, in this order, `Key figures`, `How much we vote`, `Proxy season`, `How we voted`, `Where we vote against management`, `For and
  against by region`, `Dissent by category and year`, `Largest markets`, `E, S and G`, `Management and shareholder proposals`, `Fund votes per year`, `Our funds compared`, `Repeat
  cases`, `Who repeatedly breaches our guidelines`, `Vote lines`; and `Governance dissent`, `Funds and markets`, `Repeated guideline breaches` (with the new widget `Votes against,
  by policy guideline`), `E, S and G`, `Proposal categories`. A click on a chart opens the Proposals page with that filter.
- **Proposals:** `Proposal list`, `List with charts`. Columns can be sorted. A click on a row opens the details on the right: the item, our vote, the published reason, our
  expectation, all meetings of the same item.
- **Company:** the search stays at the top; layouts `Company profile` and `Votes against, linked across meetings`. The timeline has one column per meeting; a line links the
  same item voted against again. It shows `Against management`, `Repeated only`, `Same reason` or `Full agenda`, as `Reasons`, `Lines only`, `Cards` or `Table`. Under each vote against stands
  the published reason; its expectation is in the details and in the table. `Same reason` links items with a guideline id in common. `Master data` shows sector, market and ISIN
  from the votes and, when the registry knows the company, the fields of `GET /api/companies/{ref}`; a missing field reads `Not in the data`.
- **Benchmark:** own votes against the index fund at the meetings where both voted (same ISIN, same date), or against our own average; by region, sector, market, category
  (own average only, because the two sources sort items differently), topic or company. A row needs 8 own items for a company, 30 for a market (100 against our own average), 5 for a
  topic. Layouts `Full comparison`, `Gaps only`. The page says what is compared, how to read it and what to do.
- **Repeat cases** count own votes of all years: the widget takes the filters market, sector, company, category, E/S/G and funds, and says `All years`.
- **Without own votes** the index fund is selected, `Repeat cases` and the breaches say `Repeated breaches are counted for our own votes only.`, Company shows the filed votes without
  guidelines, and Benchmark says `The comparison needs our own votes. None are loaded.`

### Files (slice K)

`Export` on a page or a widget gives Excel, PowerPoint, PDF and Word through `POST /votes/dashboards/export/{fmt}`; the page export adds `Vote lines` as Excel (`/votes/report`) and
CSV (`/votes/export`) of the current filters. For `xlsx` a widget may have 5,000 rows and 24 columns (now 1,000 and 12), as in `portfolios-workspace`; the other formats keep
their limits. On the Company page the Excel file is the whole report (`layout` `report` in the body; without it the file is as before, AC-35): one sheet per widget with the title in row
1, the header in row 3 in the colour of the screen, fitted column widths, number formats, and the chart to the right of the table; the sheet of the timeline lists every vote against with the published reason and our expectation.

### Vote reasons in the data (separate from the slices)

The public vote disclosure publishes a reason per item, for nearly every vote against management from October 2024 on; the build step of the demo pack skipped the field.
`own_votes_files.py` (repo `arp-demo-data`) fills `rationale` with the published text: `NA` and repeated parts are dropped, several texts are joined by a line break, and the
name of the asset manager is replaced by `we`, `our` or `us`. Guidelines quoted in full and the sentence about a watchlist are left out; their place reads `[Shortened: …]`, and
of a quote the number of its section stays. Nothing else is changed. The loader reads
the words `shareholder proposal` in a reason as a sign of who proposed the item; slice F takes this out, so that a reason cannot move an item to another category. The new pack is loaded only after a dry run and the owner's tap on a card with the
differences. Slices F to K work without it: they then show derived guidelines only.

### Slices

| # | Content | Order | Rows |
|---|---|---|---|
| F | Labels, section file, filters, lines, guidelines route, default source, CSV and XLSX export | now | AC-45 to AC-57, AC-92 to AC-99, AC-122 to AC-124, AC-126, AC-129 |
| G | `/votes/cube`, `/votes/repeats`, dashboard fields | after F | AC-58 to AC-60, AC-72 to AC-76, AC-100 to AC-102, AC-125 |
| H | `WidgetGrid`, page frame, Overview | after G, PR 908 and the shared widget | AC-61 to AC-71, AC-90, AC-91, AC-103 to AC-111, AC-128 |
| I | Company page | after H | AC-77 to AC-81, AC-112, AC-113, AC-127 |
| J | Proposals and Benchmark | after H | AC-82, AC-83, AC-86, AC-87, AC-114 to AC-117 |
| K | Files, removal of the old views and the old drawing, superseded rows in the two other specs | after I, J | AC-84, AC-85, AC-88, AC-89, AC-118, AC-119 |
| Data | Published reasons in the demo pack (repo `arp-demo-data`) | after the owner's tap | AC-120, AC-121 |

Until slice K a tab whose page is not built yet opens its old view.

## Acceptance (amendment)

Fixture H is fixture G with two changes: the rationale of `Approve remuneration report` (meeting 1) is `Against - 2.1.2. A vote AGAINST is warranted because no system is in place
that entitles the company to recover any sums already paid (e.g. claw-back-system).`, and that of the climate shareholder proposal is `For - We consider shareholder proposals on a
case-by-case basis.` Rows about H run on a database of their own that holds only H, plus the N-PX votes (`npx_urth_demo`) where the row says so. "Demo-pack app": `demo_pack.py import` into an
empty database, then `e2e_stack.sh up` on it.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-45 | H and the N-PX votes loaded | `GET /votes/stats?group_by=source` | One row, `vds`, `items` 6 | holdout |
| AC-46 | Same | The same with `source=all` | Rows `vds` and `npx_urth_demo` | holdout |
| AC-47 | N-PX votes loaded, no `vds` rows | `GET /votes/stats?group_by=source` | `npx_urth_demo` is the only row | unit |
| AC-48 | H loaded | `GET /votes?q=clawback&source=vds`, then `GET /votes?q=claw-back&source=vds` | `total` 0, then `total` 1 whose `rationale` is the text of the fixture, character for character | holdout |
| AC-49 | H loaded | Read that line | `area` `pay`; `guidelines` has one entry: `id` `pay.performance_alignment`, `section` `2.1.2`, `expects` `Pay that was already paid can be recovered (clawback).` | holdout |
| AC-50 | H loaded | `GET /votes?source=vds&q=John Doe` | `area` `board`, `rationale` null, `guidelines` one entry with `id` `board` and `section` null, `issue` `Election: John Doe` | holdout |
| AC-51 | H loaded | Read the climate shareholder proposal | `pillar` `E`, `topic` `Climate and nature transition`, `rationale` as in the fixture, `guidelines` one entry with `section` null | holdout |
| AC-52 | Director election, against, reason `Against - 1.1.12. A vote … independent.` line break `Against - 1.1.9. A vote … overboarded.` | Label it | `guidelines` ids `board.committee_independence`, `board.overboarding`, sections `1.1.12`, `1.1.9`; `area` `board` | unit |
| AC-53 | H loaded | `GET /votes/guidelines` | Ids are sorted and unique; `board` is `Board composition`; `pay.severance` has the `rationale` of that position in `am_house_voting_policy.json` as `expects` | holdout |
| AC-54 | H loaded | `GET /votes?source=vds&area=pay`, then `guideline=pay.performance_alignment` | Each: `total` 1, `Approve remuneration report` | holdout |
| AC-55 | H loaded | `GET /votes/export?format=csv&source=vds` | The bytes start with `EF BB BF`; the first line is the 14 column names of the design in their order; 6 rows follow | holdout |
| AC-56 | Same | Read the row of `Approve remuneration report` | `Country` `Germany`, `Our vote` `Against`, `Against management` `Yes`, `Category` `Say on pay`, `Proposed by` `Management`, `Published reason` the text of the fixture, `Our guideline expects` the text of AC-49 | holdout |
| AC-57 | Same, `format=xlsx` | Read sheet `Votes` | The same header and rows; no cell holds an id that starts with `mtg_` or `vitem_` | holdout |
| AC-58 | H loaded | `GET /votes/cube`, sum the counts of the meetings with source `vds` | 3 meetings, 6 items, 3 of a kind with `against` true, 2 of a kind with `reason` true | holdout |
| AC-59 | Same | The same request with `If-None-Match` set to the `ETag` of the first; then change the text of one stored rationale and repeat | 304 without a body; then 200 and a new `ETag` | unit |
| AC-60 | H loaded; then a fourth meeting of `Alpha AG` on 2023-05-02 with `Elect John Doe as director` against | `GET /votes/repeats` each time | `items` empty; then one: `Alpha AG`, `Election: John Doe`, dates 2023-05-02 and 2024-05-02, both `against` true, and `again` 1, `back` 0 | unit |
| AC-61 | Demo-pack app, 1440 px | Open `#/proxybeacon/analytics` | Page `Overview`, layout `Overview`, the 15 widgets of the design in that order, each drawn as a chart except `Key figures` and `Vote lines`; no console error | evaluator |
| AC-62 | Same | Read the widget `Dissent by category and year` | The cell `Director elections`, `2025` shows the `against_pct` of `GET /votes/stats?group_by=category&then_by=year&source=vds` for that pair, with one decimal | evaluator |
| AC-63 | Same | Choose year `2025` | Every widget changes except `Repeat cases` and `Who repeatedly breaches our guidelines`; the only request to `/votes` or below is `GET /votes` for the vote lines | evaluator |
| AC-64 | Demo-pack app. Journey | Overview: fund menu, tick `DAX ETF`; `Filters`, vote `Against`; reload | Chips and key figures are the same as before the reload; `Meetings` equals `totals.meetings` of `/votes/stats` with the same filters | holdout |
| AC-65 | Same | Tick two funds, `Save the selection as fund group`, name `Group <random>`, reload, open the menu | The group is listed and selects these two funds | holdout |
| AC-66 | Demo-pack app. Journey | Focus the grip `Move Proxy season`, press `ArrowLeft`; `Save` as `V <random>`; reload; choose that layout | `Proxy season` stands before `How much we vote` | holdout |
| AC-67 | Same | Drag the grip of `Proxy season` with the mouse to the first place, press `Escape` before the release | The order is unchanged | evaluator |
| AC-68 | Same | Press `Save` on the unchanged ready-made `Overview`; save as `My overview <random>` | The form proposes `My overview`; afterwards `Overview` is unchanged and the new layout is listed under own layouts | holdout |
| AC-69 | Demo-pack app. Journey | `+ Add widget`: `Region`, measure `Items voted`, chart `Bars`, title `T <random>`, `Done`; `Save` as a new layout; reload; open it | The widget `T …` draws an `svg`; as `Table` its row `North America` shows the items of `/votes/stats?group_by=region` | holdout |
| AC-70 | Same | Open the edit panel of `How much we vote` | It offers the 12 chart types of the prototype; those that do not fit are disabled and say why | evaluator |
| AC-71 | An own layout with widgets W1, W2, W3 | Remove W2, `Save`, reload, open it | The widgets are W1, W3 | holdout |
| AC-72 | Any | `PUT /votes/dashboards/{id}` with `page` `company` and a widget `{title, kind: "timeline", size: 6}`, then `GET` | 200; the document holds `page`, `kind` and `size` as sent | holdout |
| AC-73 | Any | `PUT` a widget with `kind` `bogus`; with `size` 5; with four entries in `more`; a dashboard with `page` `bogus` | 422 each | unit |
| AC-74 | A dashboard stored before this amendment, one widget without a source | `GET /votes/dashboards/{id}` | 200; `page` `overview`, the widget has `kind` `chart`, `size` 3, `filters.source` `["all"]` and its old `chart` | unit |
| AC-75 | A widget with `kind` `chart` and no `group_by` | `PUT` | 422 | unit |
| AC-76 | A widget with `kind` `timeline` and no `group_by` | `PUT` | 200 | unit |
| AC-77 | Demo-pack app. Journey | Tab `Company`, type `Continental`, pick `Continental AG`, choose the layout `Votes against, linked across meetings`; reload | The same company and layout; the first widget is the timeline with one column per own meeting, newest right | holdout |
| AC-78 | H loaded in an empty database | Company `Alpha AG`, timeline as `Reasons` | 2025: the text of AC-48 upright; 2024: `Board composition` in italics | evaluator |
| AC-79 | Same | Click `Approve remuneration report` | On the right: `Published reason` with the text word for word, `Our guideline expects` with `Pay that was already paid can be recovered (clawback).` | evaluator |
| AC-80 | Demo-pack app, company `Continental AG` | Choose `Lines only` | No reason is shown; the lines that link repeated items stay | evaluator |
| AC-81 | Company page | Type another name in the search and pick it | The search field does not move; there is no button `Change company` | evaluator |
| AC-82 | Demo-pack app. Journey | Overview: click the bar `Say on pay` of `Where we vote against management` | The page `Proposals` opens with the chip `Say on pay`; its heading names the `total` of `GET /votes` with that category | holdout |
| AC-83 | Proposals page | Click the column `Company` twice | The first row is the last company of the alphabet in the selection | evaluator |
| AC-84 | Any page | `Export` on one widget, `PowerPoint` | A deck of one slide with that widget's chart and table; a table too wide to be read beside the chart gets the next slide, and a tall chart as many slides as it needs to stay readable | evaluator |
| AC-85 | Demo-pack app. Journey | Company `Continental AG`, `Export report`, `Excel` | A workbook with one sheet per widget of the layout; the sheet of the timeline has its header in row 3 and one row per vote against management | holdout |
| AC-86 | Demo-pack app | Page `Benchmark` | It names the number of meetings where both voted; the rows are sorted by the size of the gap, largest first; `What is compared`, `How to read it`, `What to do with it` each have a text | evaluator |
| AC-87 | Same | Choose `Category` | The comparison is with our own average and the page says why | evaluator |
| AC-88 | Demo-pack app | Search the page text and every exported file of a Company page | None of `mtg_`, `vitem_`, `npx_urth_demo`, `vds` and none of the names in `tests/test_no_former_name.py`, apart from names of companies and items in the votes | evaluator |
| AC-89 | Any | Open `#/proxybeacon/analytics?view=categories` and `?view=dashboards` | The Overview opens, no error page | unit |
| AC-90 | Slice H, I or J: every ready-made layout of its pages, dark and light theme, 1440 px and 390 px | Open it | No text is cut off or overlaps another, nothing scrolls sideways except the timeline and tables, no console error | evaluator |
| AC-91 | A database with no votes | Open each page of the slice | `No voting data is loaded.` and no figures | unit |
| AC-92 | Elections, against, with the reasons `Against - 1.1.9. …`, `Against - 1.1.11.b. …`, `Against - 1.1.11.c. …`, `Against - 2.9.9. …` | Label them | Ids `board.overboarding`; `board.gender_diversity`; `board.independence`; derived `board` with `section` null | unit |
| AC-93 | A discharge item, against, reason `Against - 1.2.3. …` | Label it | `audit.discharge`, section `1.2` | unit |
| AC-94 | Every text in the design's list of topics | Label it | The topic of that list; `Approve the annual report` has none, and `Maintain the plan` is not `AI governance` | unit |
| AC-95 | An N-PX item voted against management | Read its line | `area` null, `guidelines` empty | unit |
| AC-96 | One meeting with the item numbers `10`, `2`, `4.10`, `4.2` and one item without a number | `GET /votes?sort=date` and the CSV | Order `2`, `4.2`, `4.10`, `10`, then the one without a number | unit |
| AC-97 | H loaded | `GET /votes?source=vds` with `month=6`; `vote=against`; `pillar=E`; `topic=Climate and nature transition` | `total` 2; 2; 1; 1 | holdout |
| AC-98 | H loaded | `GET /votes?source=vds&sort=company&desc=true` | The first two lines are `Beta Inc`; with `sort=bogus` 422 | holdout |
| AC-99 | H and the N-PX votes loaded | `GET /votes/report?format=xlsx`, then with `source=all` | Cell B3 `Own votes`, then `All` | unit |
| AC-100 | Any | `PUT` a dashboard with `page` and a widget without a source, then `GET` | `filters.source` is empty | unit |
| AC-101 | H loaded, a dashboard widget with `kind` `chart`, `group_by` `area`, `measure` `with_reason` | `PUT`, `GET`; then `GET /votes/stats?group_by=area` | 200 with the fields as sent; 422 | unit |
| AC-102 | H and the N-PX votes loaded | `GET /votes/cube`, folded to category and year | The items and votes against of every pair equal `/votes/stats?group_by=category&then_by=year&source=all&limit=50&then_limit=50` | unit |
| AC-103 | One meeting held by two funds, votes `for`, `against`, `do_not_vote` | Fold it in the browser code | `for_pct` 50, `fund_votes` 2, `share_pct` 100 | unit |
| AC-104 | Demo-pack app. Journey | Remove `Proxy season`, press `Undo` | The widgets are the 15 in the old order | holdout |
| AC-105 | Same | Move a widget, choose the layout `Governance dissent` | `Open without saving?` is asked; `Cancel` keeps the moved order | holdout |
| AC-106 | Same | Duplicate `How we voted`; then delete an own layout and confirm | A second `How we voted` follows the first; the layout is gone after a reload | evaluator |
| AC-107 | Same | `Style`: palette `Newsprint`, `Show values on charts` off; reload | Both are kept | evaluator |
| AC-108 | Same | Drag the corner of `Proxy season` to half of the width | The widget takes half of the row and its chart is drawn again | evaluator |
| AC-109 | Same | Remove the chip `Against` of AC-64 | The key figures are those of the fund filter alone | evaluator |
| AC-110 | Own layouts `V` and `W`, `W` open | `Save` as `V`, then as `Overview` | Both times `A layout with this name exists.`, nothing is stored | unit |
| AC-111 | One company with votes against under `board` in 2024 and 2025, under `audit.auditor_tenure` in 2025 only, and on shareholder proposals in both years | Fold the breaches, once without a filter and once with year 2025 | Both times one breach: `board`, years 2024 and 2025 | unit |
| AC-112 | Demo-pack app | Open the company link of Nucor's company page | Company page with Nucor's own votes | evaluator |
| AC-113 | N-PX votes loaded, no `vds` rows | Open Company with `Nucor`, then Benchmark | The filed votes without guidelines; the text of the design | unit |
| AC-114 | Proposals page | Click a row with a published reason | Details on the right with our vote, the published reason word for word, our expectation and the other meetings of the item | evaluator |
| AC-115 | Proposals page | `Search company, item or reason`: `climate` | The heading names the `total` of `GET /votes?q=climate`; the field says that it filters the list only | evaluator |
| AC-116 | Demo-pack app | Benchmark, layout `Gaps only`, compare by `Company`, region `North America` | Every company listed has at least 8 own items in that region | evaluator |
| AC-117 | Demo-pack app | Benchmark, by `Topic`, then `Market` | Rows for each; a market with fewer than 30 own items is not listed | evaluator |
| AC-118 | Demo-pack app. Journey | Overview with year `2025`: page `Export`, `Vote lines (CSV)` | A CSV with the header of AC-55 whose rows are all from 2025 | holdout |
| AC-119 | A body of one widget with 5,000 rows and 24 columns, then 5,001 rows | `POST /votes/dashboards/export/xlsx`; the first also as `pptx` | 200; 422; 422 | unit |
| AC-120 | Published texts `NA<br>NA`; the same text twice, separated by `<br>`; two different texts | Build the vote files | Empty; the text once; both, separated by a line break; no name of the asset manager in any | unit |
| AC-121 | The new pack | Dry run of the loader against the stored votes | Nothing is stored; it reports changed decisions only, no created, stale or changed item or meeting | unit |
| AC-122 | A management item `Approve the articles amendment`, against, reason `Against - 9.1. A shareholder proposal would be better.` | Load it | `proponent` `issuer`, `categories` as without the reason | unit |
| AC-123 | H loaded | `GET /votes?source=vds` with `company=DE0000000011`; with `meeting_type` of meeting 2 | `total` 4; only lines of meetings with that type | unit |
| AC-124 | An election with the reason of AC-52, and one without a reason, both against | Read the CSV | `Guideline` `Committee independence; Overboarding` by their catalogue names; `Board composition (derived)` | unit |
| AC-125 | An item against at one meeting and for at the next | `GET /votes/repeats` | `again` 0, `back` 1, `items` empty | unit |
| AC-126 | 70,000 item ids | Filter `GET /votes` by a label that matches all of them | 200 | unit |
| AC-127 | Company with two different items against for the reason `1.1.9` at two meetings | Timeline, `Same reason` | One line links the two | unit |
| AC-128 | N-PX votes loaded, no `vds` rows | Open the Overview | The index fund is selected, its figures are shown, the breaches widget has the text of the design | unit |
| AC-129 | Reasons `4.3.5. The cumulative equity issuances …` and `4.3.5. … the share repurchase program exceeds 10% …` | Read the guidelines | `capital.share_issuance` with the text of section 4.2.7; `capital.share_buybacks` with the text of 4.3.5; `section` `4.3.5` both times | unit |

Must not change: AC-1 to AC-3, AC-8 to AC-28, AC-33 to AC-43 of this spec; `one-voting-store` AC-1 to AC-25, AC-30, AC-31 and AC-33 to AC-42.

**Superseded rows:** here AC-4 to AC-7, AC-29 to AC-32 and AC-44 (struck through above, with the row that replaces each).
`one-voting-store` AC-26, AC-27, AC-28 and AC-29 (the four old views, their source picker and `Download CSV`): replaced by AC-61, AC-77, AC-82 and
AC-55. `proxy-desk` AC-63 (the four old views open): replaced by AC-61. Slice K strikes these rows through in the two specs. Their hidden tests are retired with the slice that replaces the view.
