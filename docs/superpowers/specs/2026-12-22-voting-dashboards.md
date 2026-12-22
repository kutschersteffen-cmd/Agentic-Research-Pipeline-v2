# Voting dashboards on the one store: charts, builder, exports, fund reports

Status: Draft 2026-12-22, for the owner's approval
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
More than 100,000 items: 422 `Too many rows to export; narrow the filters.`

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
| AC-4 | The demo-pack app, Overview | Choose `Heat map` on the category table | A cell for every category and year; the cell `DIRECTOR ELECTIONS` / `2025` shows the same number as `GET /votes/stats?group_by=category&then_by=year` gives for that pair | evaluator |
| AC-5 | The demo-pack app, Overview | Open `Show as` of the category table | It lists `Table`, `Bars`, `Lines`, `Ranking bars`, `Lollipop ranking`, `Stacked share`, `Donut`, `Treemap`, `Waffle`, `For vs against`, `Scatter`, `Heat map`, `Small multiples` | unit |
| AC-6 | The demo-pack app | Choose each of the 12 charts in the dark and the light theme, at 1440 px and 390 px | Each draws an SVG within 2 s; no console error; no `<text>` lies outside its SVG's `viewBox` | evaluator |
| AC-7 | First render of Overview | Count | The Year block draws one bar chart `<svg>` and the Category block one heat map `<svg>` (category by year); `Show as` reads `Bars` and `Heat map`; choosing `Table` shows one `<table>` per block. Benchmark and Categories views still open as tables. "Save as dashboard" saves these two charts | unit |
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
| AC-28 | 100,001 matching items | `GET /votes/report?format=xlsx` | 422 `Too many rows to export; narrow the filters.` | unit |
| AC-29 | The demo-pack app with G loaded. Journey | On Overview click `Excel report`, pick scope `Fund`, `Alpha Growth`, download | A file `votes-report-fund-alpha-growth.xlsx` with 6 rows in `Votes` | holdout |
| AC-30 | The app. Journey | `Dashboards` tab, `+ New dashboard`, title `T1`, add the widget `Heat map`, category by year, items; `Save`; reload | `T1` is listed; its widget draws a heat map in which `DIRECTOR ELECTIONS` / `2025` shows the number of AC-4 | holdout |
| AC-31 | The Overview view | Click `Save as dashboard` | A custom dashboard with two widgets (year table, category table) with the view's filters; the view itself is unchanged | holdout |
| AC-32 | A saved dashboard of widgets W1, W2, W3 | Remove W2, `Save`, reload | The widgets are W1, W3 in this order | holdout |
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
| AC-43 | A dashboard exported in each format | Open the files | Page, slide and sheet backgrounds are white; chart colours are the `PALETTE` of `charts.tsx`; table headers use the screen's header colour and hairlines; no dark panel | evaluator |
| AC-44 | The app. Journey | On the `Dashboards` tab click a widget's export `PPTX` | A deck of one slide with that widget's chart and table | evaluator |

Must not change: `one-voting-store` AC-1..31 and AC-33..42 (the loader output gains `funds` and `meeting_funds`; no
one-voting-store row asserts their absence) and AC-34, AC-35.

**Superseded rows:** `one-voting-store` AC-32 (no dashboard, fund-group or export controls): replaced by AC-29 to AC-32
and AC-44. The screen, dashboard and export behaviour of `2026-12-19-stewardiq-voting-studio` stays retired; this spec does
not bring back its split-vote detector.
