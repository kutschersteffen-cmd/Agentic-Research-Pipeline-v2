# One voting store, one voting analytics

Status: Approved 2026-12-22 (Steffen approved the recommended options for the 21 Dec review, 23:41 Berlin). Steps that change stored data (re-scoring, data migrations, dropping tables) still go to the owner with a dry-run diff before they run.
Slug: `one-voting-store`
Risk: slices 1 and 5 are `risk:high` (Alembic revisions; slice 5 drops tables): the owner merges them. Slices 2 to 4 are
`risk:normal`. No new dependency, no change to auth.
Size: `L`, five slices, one PR each. Each PR says `Spec: one-voting-store` and a `Rows:` line with the rows of its slice
and of every slice already on `main`.
Basis: review of 21 Dec, findings S4-08 (with S4-01..S4-05, S4-10), v2 `main` 32f6259.

## Summary

Voting Analytics reads its own `vds_*` tables (empty on the demo pack), while ProxyDesk, Ask and the Cockpit read
`vote_meetings` / `vote_items` / `vote_decisions` (61,964 items on the demo pack). So the analytics screen is blank and
the same question has two answers. **`vote_*` stays.** ISS VDS files are loaded into it with `source = 'vds'`.
Analytics becomes four fixed views over one query module, with CSV and Excel download. The `vds_*` tables, the dashboard
builder, the Office exports and the two VDS Ask tools go. Users: stewardship analysts.

Estimate (hand-written production code, without generated schema files): about 8,400 lines removed, about 1,100 added,
**net about -7,000**. Tests: about 1,700 lines removed, about 450 added.

## Decisions taken (owner approved recommended options on 21 Dec)

The owner's message of 21 Dec approves every recommended option. Each line below is the reviewer's or spec author's
recommendation, applied under that approval; any can be changed before this spec is approved.

1. **Survivor: `vote_*`.** It holds the data and carries recommendations, approvals, the audit chain, N-PX and Ask.
2. **Importer, not SQL conversion.** `backend/scripts/ingest_vds.py` writes `vote_*`. No migration converts `vds_*`
   rows: they are empty on every known deployment (revision 0035 says so) and the source files can be loaded again. The
   drop revision refuses to run while a `vds_*` meeting has not been loaded again (slice 5).
3. **Four fixed views:** Overview, Company, Benchmark, Categories.
4. **Exports: CSV and XLSX only**, of the filtered vote lines.
5. **Dropped:** dashboard builder and saved dashboards, fund groups, PowerPoint/Word/PDF export, Split Vote Detector
   (S4-10), repeat offenders / remediation rate, emerging topics, company baskets, the name-keyword sector guess, the ESG
   pillar and policy-clause dimensions (the clause stays readable and searchable in the rationale).
6. **Fund-level data is dropped** (`vds_funds`, fund links, "funds holding", voting policy). `vote_*` records one vote per
   line, not per fund.
7. **One definition of every figure, the one Ask already uses:** the unit is a ballot item; an item is against
   management when any of its decisions is; `against_pct` = items against management / all items, 2 decimals. (The old
   screen divided by votable lines, so its percentages were slightly higher.)
8. **One category list:** the SEC N-PX categories already on the 61,964 rows. VDS proposals are mapped onto them.
9. **No replacement Ask tool.** `query_votes` covers Ask; `query_vds_voting` and `query_vds_benchmarks` are removed.
10. **`--purge-legacy` is removed.** Nothing may delete the surviving store.

## What exists today (32f6259)

- `domains/stewardiq/vds_analytics.py` 1,420, `vds_exports.py` 1,150, `vds_dashboards.py` 406, `vds_ingest.py` 335,
  `api/routers/stewardship_voting_analytics.py` 683 lines.
- `vds_voting` / `vds_benchmarks` in `domains/stewardiq/semantic.py` and `platform/semantic/query_engine.py`; their
  registrations in `runtime/platform_capabilities.py`, `runtime/platform_agents.py`, `agent/sandbox.py`,
  `api/routers/semantic.py`; `agent/skills/voice-portfolio-stewardship/SKILL.md`.
- `frontend/src/features/stewardiq/proxybeacon/`: `VotingAnalytics`, `ChartRenderer`, `CompanyTimeline`,
  `ProposalCategoryExplorer`, `RegionalBenchmark`, `CompanyPeerBenchmark`, `RepeatOffendersWidget`, `SplitVoteDetector`,
  `WidgetBuilderModal`, `analyticsApi.ts` (about 4,050 lines).
- Tables `vds_funds`, `vds_meetings`, `vds_meeting_funds`, `vds_ballot_items` (revisions 0028, 0035); `app_documents`
  namespaces `stewardiq_voting_dashboards`, `stewardiq_voting_fund_groups`.

## Design

### Data

One new column, `vote_meetings.country` (text, nullable). A meeting's country is
`coalesce(vote_meetings.country, first two letters of isin)`, else `Unknown`. Sector is the registry company's
(`companies.sector` via `company_uuid`), else `stw_companies.sector`, else `Unknown`. The company name is the registry
name, else `issuer_name`, else `Unknown`. Company names are matched and grouped as exact strings. Region is a fixed table in `vote_stats.py` from the ISO code: `Europe (ex-UK)`, `United Kingdom`,
`North America`, `Asia-Pacific (Dev.)` (the countries of today's `REGION_MAP`, plus `JE`, `GG` under
`United Kingdom` and `BM` under `North America`), any other non-empty country value `Emerging Markets`, no country
`Unknown`.

### Loader (`domains/stewardiq/vds_load.py`, replaces `vds_ingest.py`)

`ingest_vds.py --data-dir <dir> [--years ...] [--customer-id n]` reads `meetings_<year>.json` and
`ballots_<year>.jsonl`; `funds.json` is ignored. `--years` defaults to 2023 2024 2025 2026; a missing file is skipped.
Customer id as today (`--customer-id`, else `ARP_VDS_CUSTOMER_ID`). One transaction. Upsert on `(source, external_id)`
with `source = 'vds'`; nothing is deleted. A meetings file has one row per fund: the first row of a `meetingid` wins.
The load is refused (exit code not 0, nothing stored, message names the meeting id) when a meeting id appears under two
years in the given files, or a ballot line names a `meeting_id` that no given meetings file holds. `company_id`
(the `stw_companies` key) stays empty.

| Row | `external_id` | Fields |
|---|---|---|
| meeting | `<customer>:<meetingid>` | `issuer_name` = companyname, `meeting_date` (00:00 UTC; empty if missing), `record_date`, `meeting_type`, `country` = ISO code of `Country` (name-to-code table in `vds_load.py` for the `REGION_MAP` countries, Jersey, Guernsey and Bermuda; any other name is stored as is; empty stays empty), `isin` when `SecurityID` has the ISIN shape, else `cusip` when it is 9 characters, `company_uuid` = `registry_company(isin, cusip)` |
| item | `<customer>:<meetingid>:<n>`, n = 1-based position among all of the meeting's proposals, in file order across its ballot lines | `item_number` = the file's `item_number` (empty if absent), `description` = proposal_text, `categories` = one N-PX category, `proponent` = `shareholder` or `issuer` (today's sponsor rule), `management_recommendation` in lower case (`none` or empty stays empty) |
| decision | same as item | `vote` = `VoteValue` as `npx_load._VOTE` maps the upper-cased text (`for`, `against`, `abstain`, `withhold`, `do_not_vote`, the frequency values), else `other`; `vote_label` = the file's text; `against_management` = `voted_against_mgmt`; `rationale` |

An empty or `none` `house_vote` gives an item without a decision. A ballots file that has proposals of which none has a
`house_vote` key is refused (today's check looks at empty values instead). Categories, first match: shareholder proposal matching the environment regex →
`ENVIRONMENT OR CLIMATE`, else matching the social regex → `OTHER SOCIAL ISSUES`, other shareholder proposal →
`SHAREHOLDER RIGHTS AND DEFENSES`; then climate plan → `ENVIRONMENT OR CLIMATE`, pay → `SECTION 14A SAY-ON-PAY VOTES`,
discharge → `CORPORATE GOVERNANCE`, director election → `DIRECTOR ELECTIONS`, audit → `AUDIT-RELATED`,
capital/dividend/accounts → `CAPITAL STRUCTURE`, merger → `EXTRAORDINARY TRANSACTIONS`, else `CORPORATE GOVERNANCE`.
The regexes of today's classifier are reused and copied into `vds_load.py` (environment = `_ENV_RE`, social = `_SOC_RE`),
all applied to `proposal_text` only; shareholder or issuer is the sponsor result of `classify_sponsor_and_category`.

Output, one JSON object: `meetings`, `items`, `decisions`, each `{"created", "updated", "unchanged"}`, plus
`stale_items` (stored `vds` items of the loaded meetings that the files no longer contain; they are left in place). `updated` means a stored field value changed, including a newly found `company_uuid`.

### API (new router `api/routers/stewardship_voting_stats.py`, signed-in user; queries in `domains/stewardiq/vote_stats.py`)

All under `/api/stewardship/voting`. Shared filters, repeatable unless noted: `year`, `company`, `category`, `country`,
`region`, `sector`, `source`, `proponent`, `against_only` (single bool), `q` (single; case-insensitive literal substring of
company name, ISIN, item description or the rationale of any decision). `year` is the UTC calendar year of the meeting date; `company` is the
exact company name; `country` is an ISO code or `Unknown`; `region` and `sector` are the labels above. Values of one
filter are OR-ed, different filters AND-ed. The same filters select the same items in all three routes (S4-03);
`meetings` counts the distinct meetings of the selected items.

- `GET /votes/stats?group_by=year|category|country|region|sector|company|source|proponent&sort=items|against_pct&limit=&name=`
  → `{"totals": F, "rows": [{"key": str, ...F}]}` with `F` = `{meetings, items, voted, against_management,
  against_pct}`; `voted` = items with a decision. `year` rows ascending (items without a meeting date have no year row,
  `sort` and `limit` do not apply); else by `sort` descending (default `items`), then key ascending. A missing category or
  proponent is the key `Unknown`. `name` (only with `group_by=company`) keeps companies whose name contains it,
  case-insensitively; the company picker uses it, not `q`. `sort=against_pct` omits rows with `voted` < 5 (totals
  keep them). `limit` default 50, maximum 500.
  An item with two categories counts in both rows and once in `totals`. Aggregation runs in SQL.
- `GET /votes?limit=&offset=` → `{"total", "items": [{meeting_id, meeting_date, company, country, item_id, item_number,
  description, categories, proponent, management_recommendation, vote, against_management, rationale, source}]}`,
  `limit` default 100, maximum 500, newest meeting first, then company, then `item_id`. `vote` and `rationale` come from the decision with
  the greatest `decision_id`, as in `query_votes`; without a decision both are null and `against_management` is false.
  `against_management` is true when any decision is. Meetings without a date come last.
- `GET /votes/export?format=csv|xlsx` → all matching items with the columns above; `categories` joined with `;`, `meeting_date` as
  `YYYY-MM-DD`, booleans `true`/`false`, null empty. Text cells pass `arp.core.csv_safe.csv_text` in both formats (XLSX
  also strips control characters that openpyxl refuses). The header row is the item field names above, in that order.
  XLSX has one sheet `Votes`. More than 250,000 matches: 422
  `Too many rows to export; narrow the filters.`

### Screen: `#/proxybeacon/analytics?view=overview|company|benchmark|categories`

One component with a filter bar (year, source, search, "Against management only"; year and source options come from
`group_by=year` and `group_by=source`), four view buttons, tables with a plain
CSS bar for `against_pct` (no chart library, no drag and drop, no builder), and `Download CSV` / `Download Excel`.

- **Overview:** the five figures, labelled `Meetings`, `Items`, `Voted`, `Against management`, `Against %`, a table by year, a table by category, the vote lines (100 per page).
- **Company:** a type-to-search company picker (`group_by=company&name=`); `company=` in the URL picks a company,
  and a name that matches no company exactly is put into the picker's search box instead. Before a pick: `Pick a company.` and no figures
  (S4-02). After: figures, by year, by category, vote lines with rationale.
- **Benchmark:** group by `region`, `sector` or `company` (switch), sorted by `against_pct`; a company table can be
  narrowed by the region and sector filters.
- **Categories:** table by category; a click filters the vote lines below to that category.

The filters and view live in the URL, so a reload shows the same screen. With no votes at all, every view shows only
`No voting data is loaded.` (decided by an unfiltered stats call; a filter with no match shows zero figures and
`No votes match.`). Links: the header link of `Issuer360.tsx` becomes `#/proxybeacon/analytics?view=company&company=<name
of the open dossier>`; the links in `StewardCockpit.tsx` and `Engagements.tsx` point to `#/proxybeacon/analytics`.

## Slices

| # | Content | Risk | Order | Rows |
|---|---|---|---|------|
| 1 | Revision `<next>_vote_meeting_country`; `vds_load.py`; `ingest_vds.py` writes `vote_*`, `--purge-legacy` removed (`vds_ingest.py` stays until slice 4: the tests of the old screen load their data with it); document the command in `docs/INSTALLATION.md` | `risk:high` | first | AC-1..10, 37, 39, 42 |
| 2 | `vote_stats.py`, the three routes, regenerated API types, budgets in `tests/perf/budgets.json` | `risk:normal` | after 1 | AC-11..25, 38, 41 |
| 3 | New analytics screen; delete the old frontend files, their CSS and `ProxyDeskAnalytics.test.tsx`; update links | `risk:normal` | after 2 | AC-26..32 |
| 4 | Delete the old router, `vds_analytics.py`, `vds_exports.py`, `vds_dashboards.py`, `vds_ingest.py`, both Ask tools (also `agent_semantic_openapi.json` and the generated API types), skill text, their budget entries and tests; `ARP_VDS_CUSTOMER_ID` stays | `risk:normal` | after 3 | AC-33, 40 |
| 5 | Revision `<next>_drop_vds_tables`; delete the four ORM classes | `risk:high` | after 4 | AC-34..36 |

Revision ids take the head on `main` at build time (one head). Start slices 3 and 4 after the 21 Dec fix slice R4 is on
`main`: it changes S4-01..S4-05 and S4-10 in the same files, and this spec then deletes that code. S4-05 (Cockpit's
1,000-meeting cap) is R4's and not part of this spec. Slice 3 has a journey row: it gets a prototype first.
Between slice 1 and slice 3 the old screen and the VDS Ask tools no longer receive newly loaded files.

**Drop revision (slice 5).** Idempotent, imports nothing from `arp`. If `vds_meetings` exists and holds a meeting with no
`vote_meetings` row (`source = 'vds'`, `external_id = customer_id || ':' || meeting_id`), or with fewer `vds` items than
`vds_ballot_items` rows, it raises `vds_* tables hold votes that are not in vote_*. Run "alembic upgrade
<revision of slice 1>" in backend/, then scripts/ingest_vds.py on the source files, then upgrade again.` Otherwise it
drops the four tables and deletes the two `app_documents` namespaces. Downgrade recreates the empty tables.

Tests removed with their code (list them in each PR): `test_vds_analytics_and_exports.py`, `test_vds_audit_fixes.py`,
`ProxyDeskAnalytics.test.tsx`; VDS cases in `test_vote_scope_pg.py`, `test_vote_summary_pg.py`,
`test_fast_agent_routing.py`, `test_capabilities.py`, `test_agent_catalog.py`, `test_sandbox_tools.py`,
`test_semantic_openapi_sdk.py`. Cases of `test_alembic_pg.py` about 0035 keep passing against that revision.

**Superseded rows:** `2026-12-20-ask-voting-answers` AC-25, AC-26, AC-27 and AC-39 (VDS tools and their warning): the
test-writer retires their hidden tests with slice 4. The screen, dashboard and export behaviour of
`2026-12-19-stewardiq-voting-studio` is retired.

`spec-critic`: run by a fresh subagent on 22 Dec; findings and fixes are at the end of this file.

## Not in this spec

Fund-level or client-level analytics; loading provider (ISS) recommendations into analytics; a sector source for
unlinked companies; removing stale VDS items; merging N-PX category names with other taxonomies; anything in ballots,
policy, shadow or audit.

## Acceptance

**Fixture F** (VDS files, customer id 1, loaded with `ingest_vds.py --years 2024 2025 --customer-id 1`):

| meetingid | company, Country, SecurityID, date | proposals: text / mgmt_rec / house_vote / voted_against_mgmt / rationale |
|---|---|---|
| 1 | `Alpha AG`, Germany, DE0000000011, 2025-05-01 | `Elect Jane Roe as director`/For/For/false/–; `Approve remuneration report`/For/Against/true/`3.2.8 clawback missing`; `Shareholder proposal: report on climate lobbying`/Against/For/true/`climate` |
| 2 | `Beta Inc`, USA, US0000000021, 2025-06-01 | `Ratify auditor`/For/For/false/–; `=HYPERLINK(1)`/For/For/false/– |
| 3 | `Alpha AG`, Germany, DE0000000011, 2024-05-02 | `Elect John Doe as director`/For/Against/true/– |

Rows about F pass `source=vds`, so other votes in the database do not count. No registry company matches F's ids.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | No `vds` rows | Load F | Exit 0; output `meetings.created` 3, `items.created` 6, `decisions.created` 6, `stale_items` 0 | holdout |
| AC-2 | F loaded | Load F again | `created` 0 and `updated` 0 everywhere; `unchanged` 3, 6, 6; row counts in `vote_*` as before | holdout |
| AC-3 | F loaded | Read the meeting with `external_id` `1:1` | `country` `DE`, `isin` `DE0000000011` | holdout |
| AC-4 | F loaded | Read item `1:1:2` and its decision | `categories` `{SECTION 14A SAY-ON-PAY VOTES}`, `proponent` `issuer`, `vote` `against`, `against_management` true | holdout |
| AC-5 | F loaded | Read item `1:1:3` | `categories` `{ENVIRONMENT OR CLIMATE}`, `proponent` `shareholder` | holdout |
| AC-6 | F with an empty `house_vote` on `Ratify auditor` | Load | 6 `vds` items, 5 `vds` decisions; that item has none | holdout |
| AC-7 | F with the `house_vote` key removed from every proposal | Load | Exit code not 0; output names `house_vote`; no `vds` row is stored | holdout |
| AC-8 | F loaded, then F with Beta's second proposal removed | Load | `stale_items` 1; the item row still exists | holdout |
| AC-9 | N-PX votes and one recommendation stored | Load F | Their row counts in `vote_meetings`, `vote_items`, `vote_decisions`, `vote_recommendations`, `vote_recommendation_events` for sources other than `vds` are unchanged | holdout |
| AC-10 | Any | `ingest_vds.py --purge-legacy` | Exit code 2 (unknown argument); nothing deleted | holdout |
| AC-11 | F loaded | `GET /votes/stats?group_by=year&source=vds` | `totals` `{meetings 3, items 6, voted 6, against_management 3, against_pct 50.0}`; rows `2024` (items 1, against_pct 100.0), `2025` (items 5, against_management 2, against_pct 40.0) in this order | holdout |
| AC-12 | F loaded | `group_by=category&source=vds` | `DIRECTOR ELECTIONS` items 2, against 1; `SECTION 14A SAY-ON-PAY VOTES` 1/1; `ENVIRONMENT OR CLIMATE` 1/1; `AUDIT-RELATED` 1/0; `CORPORATE GOVERNANCE` 1/0 | holdout |
| AC-13 | F loaded | `group_by=region&source=vds` | `Europe (ex-UK)` items 4, against 3; `North America` items 2, against 0 | holdout |
| AC-14 | F loaded | `group_by=country&source=vds`, then `group_by=sector&source=vds` | Country rows `DE` items 4, `US` items 2; one sector row `Unknown` items 6 | holdout |
| AC-15 | F loaded | `group_by=company&sort=against_pct&source=vds` | `rows` is empty (no company has 5 voted items); `totals.items` 6 | holdout |
| AC-16 | F loaded | `group_by=year&source=vds&company=Alpha AG` | `totals` `{meetings 2, items 4, voted 4, against_management 3, against_pct 75.0}` | holdout |
| AC-17 | F loaded | `group_by=year&source=vds&q=clawback`, and `GET /votes` with the same filters | `totals.meetings` 1, `totals.items` 1; `GET /votes` `total` 1, `company` `Alpha AG` | holdout |
| AC-18 | F loaded | `GET /votes?source=vds&against_only=true&limit=2` | `total` 3; 2 items, both `meeting_date` 2025-05-01 and `company` `Alpha AG` | holdout |
| AC-19 | F loaded | `GET /votes/export?format=csv&source=vds` | 200, `text/csv`; a header and 6 rows; the Beta formula cell reads `'=HYPERLINK(1)` | holdout |
| AC-20 | F loaded | Same with `format=xlsx` | 200; a workbook with one sheet `Votes`, a header and 6 rows; that cell is the string `'=HYPERLINK(1)`, not a formula | holdout |
| AC-21 | Any | `GET /votes/export?format=pptx` | 422 | holdout |
| AC-22 | No signed-in user | Each of the three routes | 401 | unit |
| AC-23 | 250,001 matching items | `GET /votes/export?format=csv` | 422 with `Too many rows to export; narrow the filters.` | unit |
| AC-24 | An item with decisions `for` (`decision_id` `a`, not against) and `against` (`b`, against) | stats and `GET /votes` | 1 item, 1 voted, 1 against management; `vote` `against` | unit |
| AC-25 | F and any other votes stored | `GET /votes/stats?group_by=year` and `POST /api/semantic/query/votes` `{"summary_only":true}` | `totals.items` = `summary.total_items`; `totals.against_management` = `summary.against_management_count` | holdout |
| ~~AC-26~~ | ~~App started by `e2e_stack.sh up` (N-PX votes loaded), no `vds` rows~~ | ~~Open each of the four views~~ | Retired with the new Voting Analytics: replaced by AC-61 of `voting-dashboards` | evaluator |
| ~~AC-27~~ | ~~Same app~~ | ~~On `Categories` click a category; switch `Benchmark` between region, sector and company~~ | Retired with the new Voting Analytics: replaced by AC-82 and AC-86 of `voting-dashboards` | evaluator |
| ~~AC-28~~ | ~~F loaded. Journey~~ | ~~Open `#/proxybeacon/analytics`; choose source `vds`; click `Company`; type `Alpha`, pick `Alpha AG`; reload~~ | Retired with the new Voting Analytics: replaced by AC-77 of `voting-dashboards` | holdout |
| ~~AC-29~~ | ~~F loaded. Journey~~ | ~~On Overview choose source `vds`, tick `Against management only`, click `Download CSV`~~ | Retired with the new Voting Analytics: replaced by AC-55 and AC-118 of `voting-dashboards` | holdout |
| AC-30 | A database with no votes | Open any of the four views | `No voting data is loaded.` and no figures | unit |
| AC-31 | Same app, Issuer 360 dossier of `Nucor Corporation` open | Click the header link to ProxyDesk | The Company view opens with `Nucor Corporation` picked and its figures shown | evaluator |
| AC-32 | Analytics screen | Look for dashboard, widget, fund-group, PowerPoint, Word, PDF or split-vote controls | None exists | evaluator |
| AC-33 | Slice 4 merged | `GET /openapi.json` | No path contains `/query/vds-` or `/stewardship/voting/analytics/` | holdout |
| AC-34 | `vds_meetings` holds meeting 1 of customer 1, not loaded into `vote_*`, DB at the revision before the drop | `arp db upgrade` | Exit code not 0; output contains `vds_* tables hold votes that are not in vote_*`; the `vds_meetings` row still exists | unit |
| AC-35 | Same, after `ingest_vds.py` loaded the source files | `arp db upgrade` | Exit 0; the four `vds_*` tables do not exist; no `app_documents` row in the two namespaces; the `vote_*` rows are there | unit |
| AC-36 | An empty database | `arp db upgrade`, downgrade to the revision before the drop, upgrade | Each exit 0 | unit |
| AC-37 | Must not change: F loaded (no facts, no recommendations) | `GET /api/stewardship/voting/meetings?limit=10000` with default status, then with `status=all` | The default list holds none of F's meetings; `status=all` holds all 3 | holdout |
| AC-38 | Must not change: a meeting with a recommendation | `GET /api/stewardship/voting/export.csv?meeting_id=` | 200; the header row of `vote_report.CSV_HEADER` on 32f6259 and one row per item | holdout |
| AC-39 | Must not change: `data/voting/npx_urth` loaded once, after slice 1 | `arp stewardship load-npx data/voting/npx_urth` again | Creates 0 meetings, items and decisions | holdout |
| AC-40 | Slice 4 merged | `GET /api/capabilities` | No capability is named `query_vds_voting` or `query_vds_benchmarks` | holdout |
| AC-41 | F loaded | `GET /votes/stats?group_by=year&source=vds&year=2025&country=DE&country=US&proponent=issuer` | `totals` `{meetings 2, items 4, voted 4, against_management 1, against_pct 25.0}` | holdout |
| AC-42 | F plus a ballot line with `meeting_id` 9 that no meetings file holds | Load | Exit code not 0; output names 9; no `vds` row is stored | holdout |

Must not change: AC-9, AC-37, AC-38, AC-39.

In AC-11..AC-24 and AC-41, `/votes...` means `/api/stewardship/voting/votes...`.

## Amendment 23 December 2026: the index fund's filing is a benchmark only

The owner decided on 23 December: the filed votes of the index fund (`npx_urth_demo`) stay, only as a benchmark. Our own
figures, reports and research use our own votes (`vds`). `arp stewardship load-npx` stays.

- **Research** (facts, recommendations, sign-off) belongs to our own meeting. `arp voting load-demo` attaches facts to the
  `vds` meeting of the ISIN and day, and to another source's meeting only when there is no `vds` one. Provider files too.
- **Proxy Desk lists** (`GET /meetings`, meetings to load research for) leave out filed meetings once any `vds` meeting is
  stored, except filed meetings that still carry research in `GET /meetings`.
- **Backtests over seasons** evaluate only our own meetings once both sources are stored.
- **Compared with the index fund** (`npx` in the season backtest and the shadow comparison, `fund` in the policy
  comparison): for an item of our own meeting, the vote on the item of the same name at the filed meeting of the same ISIN
  and day. No such meeting, two of them, or a name that is not unique: the item is not compared.
- **Previous meeting** in an item's dossier: our own, never the filed one, when the item is at a meeting of ours.
- Where only the index fund voted, Ask and the company page's meeting list still show its votes, labelled as the fund's.
- The voting season report, company brief, company report, fact sheet, issuer dossier and company ledger follow in the PRs
  of the app check (#1020 and the next one).

| ID | Given | When | Then | Check |
|---|---|---|---|---|
| AC-43 | A `vds` and an `npx_urth_demo` meeting with ISIN I on day D | `arp voting load-demo` with a fact for I and D | The fact is on the `vds` meeting; the filed one has none | holdout |
| AC-44 | Only the `npx_urth_demo` meeting | Same | The fact is on the filed meeting | holdout |
| AC-45 | As AC-43, no research | `GET /meetings?status=all` | Lists the `vds` meeting, not the filed one; without any `vds` meeting it lists the filed one | holdout |
| AC-46 | As AC-43; item "Elect Director Ann Lee" voted `for` in `vds`, "DIRECTOR: Ann Lee" voted `against` in the filing; research on the `vds` meeting | `POST /comparisons` with `against: "fund"` | The item's `vote` is `against`; with `against: "own"` it is `for` | holdout |
| AC-47 | As AC-46 | `POST /backtests` for the season with `vote_source: "npx"` | `items` counts only the `vds` items; `vs_votes` compares with `against` | holdout |
| AC-48 | The e2e stack | Proxy Desk, research of Nucor 14 May 2026 | 10 items numbered 1.1 to 1.8, 2 and 3, with our own votes beside the recommendations | evaluator |

## Open risks

1. Someone loaded VDS data and no longer has the files: slice 5 refuses to upgrade; nothing is lost, but it needs a
   decision then. Check the corporate deployment's `vds_meetings` count before merging slice 5.
2. Loaded VDS meetings now show in ProxyDesk's "all" meeting list and, where the ISIN is held, in the worklist's vote
   ledger. This is intended (one store) but changes those numbers on a database with VDS data.
3. A country taken from the ISIN is the country of incorporation or issue, not the listing market. N-PX sectors are
   `Unknown` for companies the registry does not know.
4. The fixture's VDS field names follow today's ingest code; no real VDS export was available to the review.
5. N-PX rows are one fund's filed votes; VDS rows are the house's. The `source` filter separates them, and the default
   shows both together.
6. A company spelled differently between N-PX years or sources (`KINDER MORGAN,` and `Kinder Morgan, Inc.`) shows as
   two companies unless the registry links the meetings.
7. VDS items are keyed by position. If a corrected file inserts or removes an item in the middle of a meeting, later
   items take each other's text, including any recommendation made on them in ProxyDesk.
8. A country outside the loader's table is stored by name, so it does not group with the N-PX ISO code of that country
   (region is `Emerging Markets` for both).

## Spec-critic (fresh pass, 22 Dec)

| # | Row or part | Flagged | Fix |
|---|---|---|---|
| 1 | AC-37 | The meeting list is capped at 200, newest first; with 4,131 N-PX meetings `status=all` would not show F's three | `limit=10000` |
| 2 | AC-26, 27, 31 | "Demo pack" is not the state `e2e_stack.sh up` produces | Given is the e2e app |
| 3 | AC-31, links | Microsoft may not be in Issuer 360 there; the link is page-level and `company` is a name, so "with that company" was undefined; "Overview" link ambiguous | Nucor; link and fallback defined; files named |
| 4 | Company picker, AC-28 | `group_by=company&q=` also matches item text and rationales, and clashes with the search box | New `name` parameter; AC-28 picks source `vds` |
| 5 | Slice 1 | Deleting `vds_ingest.py` there breaks or removes tests of code that lives until slice 4 | Deletion moved to slice 4 |
| 6 | Loader | Open: fund rows per meeting, orphan ballot lines, repeated meeting ids, years default, `item_number`, position across lines | Defined; AC-42 |
| 7 | Loader | "no `house_vote` key, as today": today refuses empty values, not a missing key | Rule stated |
| 8 | Loader, Data | No country-name table exists; "known country" undefined; regex input text ambiguous | Tables and `proposal_text` only stated |
| 9 | API | Open: null vote, missing category or proponent, `limit` on year rows, date and boolean cells, `against_management` of an item | Defined |
| 10 | Screen | "No votes at all" versus no filter match; option source and figure labels open | Defined |
| 11 | Goals without rows | Ask tool removal; year, country and proponent filters with OR/AND | AC-40, AC-41 |
| 12 | Open risks | Name variants split companies; position keys can shift items; unmapped countries | Risks 6 to 8 |

No stateful workflow is added, so no state-rule rows. Journey rows: AC-28, AC-29.
