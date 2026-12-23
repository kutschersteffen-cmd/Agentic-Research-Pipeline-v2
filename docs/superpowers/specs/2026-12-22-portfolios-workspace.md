# Portfolios workspace: three pages instead of six links to one page

Status: Approved. The owner approved the clickable prototype and the build on 22 Dec 2026, 21:50 UTC.
Slug: `portfolios-workspace`
Risk: every slice is `risk:normal`, slice 1 `risk:low`. No Alembic revision, no new dependency, no change to auth.
Size: `L`, eight slices, one PR each. Each PR says `Spec: portfolios-workspace` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/3rFw8R2s8jmGwDKZfJAgh8, source `/mnt/project-files/portfolios-redesign/mockup/`
(`app.js`, `charts.js`, `app.css`). It fixes the look, the wording and the 141 states; where this spec is silent, the
prototype decides, except for the wording quoted here. Its two active portfolios, its legal entities and its alert rules are examples and are not built.

## Summary

The links Holdings Intake, Analytics, Financed Emissions, Company Profiles, Alerts & Rules and Ask Portfolio all open one
page with the same picker on top. This spec replaces them, for portfolio managers and ESG analysts, by three pages: a
list of all portfolios with legal entity and active/passive, one Portfolio Analytics page with seven views, and Alerts &
Rules. Every view shows its figures as a chart and as a table. A second portfolio can be laid into the same charts, and
exclusion rules can be simulated.

## Decisions

1. **Pages and addresses.** The left pane has exactly three links: `Portfolios` (`#/portfolios`), `Portfolio Analytics`,
   `Alerts & Rules` (`#/portfolios/alerts`). `Load holdings` is `#/portfolios/load`. An analytics address is
   `#/portfolios/<portfolio_id>/<view>`, optionally `?compare=<portfolio_id>`; `<view>` is `overview`, `holdings`,
   `allocation`, `esg`, `emissions`, `exclusions` or `engagement`; without a view it becomes `/overview`. The id `all` is
   all portfolios together. The pane's `Portfolio Analytics` link opens the portfolio last opened in this browser tab,
   else the one with the largest volume. `POST /api/holdings/upload` refuses the holder ids `all`, `alerts` and `load`.
2. **Old addresses redirect** (table in "Redirects"). The pages in `frontend/src/pages/portfolio-monitoring/`,
   `PortfolioRiskMonitoringTool`, `PortfolioTabs`, `PortfolioPage` and what only they use are deleted in slice 8.
3. **Page head.** The shared 44 px page bar of PR 908 (`components/ScreenHead.tsx`, `styles/pageBar.css`) holds the title
   only and stays fixed. Buttons, selects and filters sit below the line. This spec changes nothing in that bar.
4. **One chart system.** The 12 chart types of Voting Analytics move to `frontend/src/components/charts/` and both areas
   use them. The widget frame (title, `Chart | Table`, `Export`, `Edit`, grip, edit panel, palettes) is there too; it gets
   rows and labels as props and knows nothing about votes or portfolios. The voting screens look as before.
5. **Figures.** The server returns one row per held company with its facts; the browser computes every group, comparison
   and simulation from these rows in one pure module, `frontend/src/features/data_hub/portfolios/figures.ts`, so filters and rules
   answer at once. The list page gets its figures from the server. AC-12 keeps the two equal.
6. **Legal entity and style** are portfolio tags `entity:<name>` and `style:active|passive`; no DDL. Other tags stay. A
   portfolio without the tag shows `–` and is found under the filter value `Not set`.
7. **Saved documents** are shared by all users, last write wins, in `app_documents`: namespaces `portfolio_dashboards`,
   `portfolio_rule_sets`, `portfolio_holdings_views`. Colours and "Show values" are kept in the browser (`localStorage`).
8. **Access.** Every figure needs `holdings_reader`, as today. Without it the page shows
   `Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.` The names of portfolios stay visible to all.
9. **A simulation changes nothing.** It never writes holdings and creates no order.
10. **Saved portfolio groups** (`My`, `Team`, `Saved groups`) leave the Portfolios list; the stored groups and their API stay,
    because the Companies page uses them. The ratified screen rules stay on `#/transition/rules` and in the API; only
    the filter chips of the old Analytics tab go.
11. **Company-weight rules keep their meaning:** the weight of a company over all portfolios of the rule together
    (`_evaluate_concentration_threshold`). The table's `Portfolio` column therefore shows the scope of the rule.

## Design

### Figures (slice 2)

New code in `backend/arp/domains/data_hub/portfolios/` (`facts.py`, `summary.py`, `documents.py`), exported through
`data_hub/public.py`; routes in a new router `backend/arp/api/routers/portfolio_workspace.py`, prefix `/api/portfolio`.

`GET /positions?portfolio_id=<id|all>` (holdings_reader; unknown id 404) returns `{portfolio_id, name, legal_entity,
style, as_of, simulated, positions: [...]}`. `as_of` is the portfolio's latest snapshot, for `all` the oldest of the latest
snapshots; a portfolio without holdings gives `as_of` null and `positions` `[]`. One position per company, sorted by
`market_value_eur` descending:

| Field | Meaning |
|---|---|
| `key`, `company_id`, `name`, `sector`, `country`, `region` | `company_id` is the registry UUID or null; `key` is it, else `universe:<universe key>` (a security that has only the universe company and is not cash-like), `cash` or `security:<security_id>` |
| `market_value_eur` | Sum over the company's securities |
| `esg`, `esg_e`, `esg_s`, `esg_g` (0 to 10), `controversy` (0 to 5), `norms_violation`, `controversial_weapons`, `transition_grade` (`A` to `F`) | Fields `esg_score`, `esg_e_score`, `esg_s_score`, `esg_g_score`, `controversy_level`, `norms_violation`, `controversial_weapons`, `transition_grade` |
| `coal`, `oil_gas`, `tobacco`, `weapons`, `green` | Revenue shares 0 to 1: `coal_revenue_pct`, `oil_revenue_pct` + `gas_revenue_pct` (at most 1; null when both are missing), `tobacco_revenue_pct`, `weapons_revenue_pct`, `green_revenue_pct` |
| `intensity` | `climate_carbon_intensity`, tCO2e per EUR m revenue |
| `universe_keys` | the universe ids of the company, by which alerts name it; empty for cash (added with slice 7) |
| `financed_12`, `financed_3` | tCO2e per EUR m held: (scope 1 + scope 2) / EVIC and scope 3 / EVIC |
| `simulated` | true when one of its facts comes from the source `simulated`; its company panel then says so |

- Company, sector and country come from the same joins as `portfolio_monitor/monitor.py::_ROLLUP_SQL`, with its sector
  names; no sector, or the sector `Unknown`, is `Unclassified`, no country `Not linked`; `country` is the English name, an ISO-2
  code is translated. A security with only a universe company gets name, sector, country and facts from it. Observations are resolved with
  `datapoint_mapping.resolve_observations` as of the snapshot date, for `all` as of the `as_of` it returns. A missing fact is null, never 0. When a company has
  several universe keys, `intensity`, `financed_12` and `financed_3` are the market-value-weighted means over the keys that have
  them (as `_combine`); every other fact is that of the key with the largest market value that has it.
- Holdings without a registry company: a security that `is_cash` accepts or whose asset class is `fund`, `future`, `option` or
  `derivative` goes into one position `Cash, funds and derivatives` (`key` `cash`, sector `Cash and other`, no facts), also when it
  has a universe company of its own, as in ETF imports (`US DOLLAR`); every other security with neither company (asset class `other` included: an upload stores unknown securities that way) is its own position, `Unclassified`.
- `region` comes from the country (name or ISO-2 code) in a new table `arp/core/regions.py`: `Europe ex UK`, `United Kingdom`,
  `North America` (United States, Canada), `Asia-Pacific dev.` (Japan, Australia, Hong Kong, Singapore, New Zealand,
  Israel), `Emerging markets` (every other country), `Not linked` (no country). `Europe ex UK` is Germany, France,
  Netherlands, Switzerland, Italy, Spain, Sweden, Denmark, Finland, Norway, Belgium, Austria, Ireland, Portugal,
  Luxembourg, Greece, Jersey.
- `simulated` is true when any fact returned comes from the source `simulated`; the page then says `ESG and climate values are simulated.`

`GET /summary` (holdings_reader) returns one row per portfolio, largest volume first: `{portfolio_id, name, legal_entity,
style, as_of, market_value_eur, holdings, esg, waci, financed_emissions_tco2e, financed_per_eur_m, coverage, esg_coverage,
waci_coverage, by_sector, by_region, simulated}`; `by_*` are `{<name>: market_value_eur}`. `esg_coverage` and `waci_coverage` are the
share of the volume that has the value (null when the volume is 0); the list joins portfolios into a legal entity or a style with them.

Formulas, the same on both sides. `mv` is a position's market value; sums run over the positions of the group:

- `esg` and `waci`: Σ(value × mv) / Σ(mv) over the positions that have the value; null when none has.
- Financed emissions (PCAF): Σ(mv / 1,000,000 × factor) over the positions with a factor; `factor` is `financed_12`, or
  with `Scope 1 + 2 + 3` `financed_12 + (financed_3 or 0)`. Null when no position has a factor.
- Per EUR m invested: financed emissions / (Σ mv of the covered positions / 1,000,000). `coverage`: that Σ mv / Σ mv.
- `coverage` and `financed_per_eur_m` are null when their divisor is 0.
- Exposure to an ESG criterion: Σ mv of the positions that meet it / Σ mv of the positions with an `esg` value.
- Weight: mv / Σ mv of the portfolio. `holdings`: the number of positions, `Cash, funds and derivatives` counted as one.

`GET /emissions-history?portfolio_id=<id|all>` returns `[{portfolio_id, name, points: [{as_of, financed_emissions_tco2e}]}]`,
Scope 1 + 2, one point per calendar month (its last snapshot), the newest 12 months, each with the facts as of its date.

`PATCH /portfolios/{portfolio_id}` (role `analyst`) with any of `name`, `legal_entity`, `style` (`active`, `passive` or null)
returns the portfolio; a blank `name` is 422, an unknown id 404. `GET /portfolios` is unchanged.

Documents: `GET /workspace/{kind}` returns `[{id, name, ...}]` sorted by name, `PUT /workspace/{kind}/{id}` creates or replaces,
`DELETE` is 204 (unknown: 404). Reading needs a signed-in user, writing the role `analyst`. `kind`: `dashboards`, `rule-sets`, `holdings-views`. Bodies refuse unknown fields:

- dashboard `{name, widgets: [Widget]}`, at most 30 widgets. `Widget` is `{id, title, group, measure, show, chart, split_by,
  width}`: `group` `sector|region|country|company|transition_grade|esg_criterion|esg_score`; `measure` `weight|market_value|
  financed_emissions|per_eur_m|esg|waci|holdings`; `show` `chart|table`; `chart` one of the 12 ids; `split_by` a group or
  null; `width` 2, 3 or 6 (of 6). The portfolio and the comparison are not part of it.
- rule set `{name, rules: [{criterion, value}], redistribute: "all"|"sector"}`; holdings view `{name, columns: [...]}`.

`POST /export/{fmt}` (`xlsx`, `pptx`, `pdf`; holdings_reader) takes the body of the voting dashboard export and builds the
file with `vote_dashboard_files.render`. For `xlsx` its limits rise, in both areas, from 1,000 to 5,000 rows and
from 12 to 24 columns; the other formats keep 1,000 and 12. For `pptx` and
`pdf` the browser sends the first 50 rows and the first 12 columns, with the subtitle `First 50 of <n> rows`. `csv` is written in the browser.

### Charts and widgets (slice 1, 4)

- `components/charts/`: `charts.tsx` (12 types; rows `{label, values[]}`, series names, colours and a formatter as props),
  `chartPng.ts`, `palettes.ts` (8 palettes of `charts.js`).
  `Widget`, `WidgetGrid`, `EditWidgetPanel` and the drawing of the prototype are in `components/charts/widget/`.
  Slice 1 only moves and generalises the first two; a thin adapter `proxybeacon/voteCharts.tsx` keeps `<Chart type rows measure>` for
  the voting screens and their tests. Slice 4 adds the rest.
- A widget is a `section` named by its title. A chart type that cannot show the figure is disabled with the reason of the
  prototype (`For figures over time`, `Needs a comparison`, `Needs a figure that can be split`, `Not for this figure`).
- **Moving.** Every grid of widgets has a grip on each widget, button name `Move <title>`. Dragging with a mouse or a
  finger shows an insertion line; `Escape` cancels; with the grip focused the arrow keys move the widget by one place. On the
  Overview the order belongs to the dashboard; on the other views it is kept in the browser per view.
- Dashboards: `Overview`, `ESG and climate`, `Concentration` are ready-made and cannot be overwritten or deleted; `Save` on
  one stores a new own dashboard. An edited dashboard shows `Edited, not saved`.

### Portfolios and Load holdings (slice 3)

- List: key figures `Portfolios`, `Volume`, `Active`, `Passive`, `Legal entities`; `Search`, `Legal entity`, `Style`, `Group by`
  (`Portfolio`, `Legal entity`, `Active / passive`); one widget, a table at first. Columns: `Portfolio`, `Legal entity`,
  `Style`, `Volume`, `Holdings`, `ESG score`, `WACI`, `Financed emissions`, `Data as of`. A row opens the portfolio's Overview.
  Chart types with a split show the volume, by sector or region. The buttons `Style` and `Export` come with slice 4.
- Load holdings: the form of today's Holdings Intake (same upload, override, templates, monthly run and messages) plus
  `Legal entity` and `Style`, saved by the PATCH after a successful upload, ESG file, `What is loaded`, `Monthly run`.

### Portfolio Analytics (slices 4 to 7)

- Below the bar: select `Portfolio`, select `Compare with` (same width, height and font), `Swap` when both are set, one line with
  legal entity, style and date, `Edit details`, key figures `Volume`, `Holdings`, `ESG score`, `WACI`, `Financed emissions`,
  `Emissions coverage`, then the seven views. With a comparison each key figure shows both values and the difference.
- Comparison: the same widgets with one series per portfolio; tables add a column per portfolio and `Difference` (weights in
  percentage points). When the volumes differ by more than 5 % the page says to compare per EUR m invested. A
  comparison that fails to load leaves the first portfolio visible with a message and `Try again`.
- Holdings: search, `Sector`, `Region`, `Country`, `Sort by`, first 50 rows and `Show 100 more`; `Columns and views`; `Send <n> companies to …`
  with the four targets of today's Analytics tab. A company opens in the right panel with its facts, `Held in`, `Exclude in
  simulation` and `Open company page`. With a comparison: `Overlap` (Σ of the smaller of the two weights), `In both`, `Only in <name>`.
- Sectors & regions: `Group by` and a sector-by-region heat map. ESG: scores, exposure to ESG criteria, transition grade, lowest scores.
  Financed emissions: `Scopes`, by sector, by region, over time, by company.
- Engagement & alerts: `Engaged exposure` and programme gaps from `GET /monitor`; an alert is listed when it names the portfolio, or
  when the portfolio holds its company and is in the scope of its rule.
- A failed answer keeps the question and reads `Ask could not answer this question. Try again.`, as today.
- `Ask ARP` opens the right panel with the portfolio as context and sends `POST /api/portfolio/ask` with `portfolio_ids`.

### Exclusions (slice 6)

A rule is `{criterion, value}`:

| `criterion` | Excludes a position when | Value |
|---|---|---|
| `sector`, `region`, `country`, `transition_grade` | the fact equals the value | text |
| `company` | its `key` equals the value | text |
| `esg_below` | `esg` < value | number |
| `controversy_from` | `controversy` ≥ value | number |
| `norms_violation`, `controversial_weapons` | the fact is true | none (`true`) |
| `intensity_above` | `intensity` > value | number |
| `coal_above`, `oil_gas_above`, `tobacco_above`, `weapons_above` | share × 100 > value | percent |

A company drops out when one active rule applies; a missing fact never excludes. Numbers are compared after rounding
to 6 decimals. The value lists hold every value of the portfolio, `Not linked` and `Cash and other` included. The freed weight goes to all remaining
positions pro rata (`all`), or first to the remaining positions of the same sector pro rata, and then what had no such position
to all pro rata to the weights after that step (`sector`). The volume stays the same. Ready-made rule sets: `Standard exclusions` (norms violation, coal above 5 %, ESG score
below 4; the default), `Fossil fuels` (coal above 1 %, oil and gas above 5 %, intensity above 500), `No rules`. The page shows
the before/after table of the prototype, the active share (½ Σ |weight before − weight after|), sector weights before and
after, and the excluded companies with the rules that hit them. A comparison adds a column; its portfolio is not changed. The rules in use stay when the view or the portfolio changes in this browser tab.

### Alerts & Rules (slice 7)

Alerts with status chips and counts, as a table or as charts by portfolio, rule or status; the panel of an alert with
`Acknowledge`, `Escalate`, `Resolve`, `False positive`; the rules with `Edit`, `Turn on`/`Turn off`, `Delete` and `Check now`
(`evaluate-now`). Deleting a rule with live alerts keeps today's order; the panel says `This rule has <n> live alerts. Clear them first.` and offers the
status, a reason and `Clear alerts`. Without holdings access the page works as today: figures of holdings rules are hidden
(`_redacted`), these rules cannot be changed. The rule form offers:

| Raise an alert when | Stored as |
|---|---|
| the weight of one company over the chosen portfolios is above (%) | `concentration_threshold`, `gt`, value / 100 |
| financed emissions of the portfolio are above (tCO2e) | `portfolio_aggregate_threshold`, field `financed_emissions_tco2e`, `gt` |
| WACI of the portfolio is above (tCO2e/EUR m) | `portfolio_aggregate_threshold`, `climate_carbon_intensity`, `gt` |
| the controversy level of a company is at least | `field_threshold`, `controversy_level`, `gte` |
| the ESG score of a company is below | `field_threshold`, `esg_score`, `lt` |

`financed_emissions_tco2e` is new for the evaluator: the Scope 1 + 2 formula above. Rules of any other shape stay valid; the table shows
them and `Edit` opens the threshold, the name and the scope only.

### Redirects (slice 8; `/holdings` already in slice 3, `/monitoring` in slice 7)

| Old | New |
|---|---|
| `#/portfolio-monitoring/holdings` | `#/portfolios/load` |
| `#/portfolio-monitoring/monitoring` | `#/portfolios/alerts` |
| `#/portfolio-monitoring/analytics`, `/ask` | `#/portfolios/all/overview` |
| `#/portfolio-monitoring/emissions` | `#/portfolios/all/emissions` |
| `#/portfolio-monitoring/profiles` | `#/companies` |
| `#/portfolios/<id>/climate` | `#/portfolios/<id>/emissions` |
| `#/portfolio-monitoring`, any other sub path, `#/portfolios?group=<id>` | `#/portfolios` (the first two as today). `#/portfolioMonitor` keeps going to `#/issuer360` |

### Slices

| # | Content | Order | Rows |
|---|---|---|---|
| 1 | Move `charts.tsx` and `chartPng.ts` to `components/charts/`, values as props | now | AC-1, AC-2 |
| 2 | Backend: positions, summary, history, PATCH, documents, export, regions | now | AC-3 to AC-23, AC-98 to AC-103 |
| 3 | Portfolios list, left pane, Load holdings | after 2 and PR 908 | AC-24 to AC-31, AC-81 |
| 4 | Analytics frame, widgets, dashboards, Overview, Sectors & regions, export | after 1, 3 | AC-32, AC-34 to AC-41, AC-43 to AC-45, AC-82 to AC-85 |
| 5 | Comparison; Holdings, company panel, columns, send | after 4 | AC-42, AC-46 to AC-54, AC-86, AC-87 |
| 6 | ESG, Financed emissions, Exclusions | after 5 | AC-55 to AC-65, AC-88 to AC-92 |
| 7 | Alerts & Rules, Engagement & alerts, Ask ARP | after 5 | AC-66 to AC-74, AC-93 to AC-97 |
| 8 | Redirects, deletion of the old pages, whole-area check | after 6, 7 | AC-33, AC-75 to AC-80 |

Until slice 4 the pane's `Portfolio Analytics` opens today's `#/portfolios/<id>`, until slice 7 `Alerts & Rules` opens
`#/portfolio-monitoring/monitoring`. The other old addresses keep working until slice 8. From slice 4 on, `#/portfolios/<id>` opens the new page, and a view whose slice is
not merged yet is missing from the view bar.

## Non-goals

- Trading, orders, optimisation, or changing holdings from a simulation.
- A benchmark kept per portfolio, comparisons of three or more portfolios, private dashboards.
- New ESG sources; a new language-model call.
- The company page (Companies) and the new look of the voting screens.

## Acceptance

**Fixture P** is loaded by the test on the e2e stack after emptying, with `TRUNCATE ... CASCADE`, the tables `holdings`, `securities`,
`security_resolutions`, `portfolios`, `portfolio_observations`, `portfolio_events`, `legacy_companies` and `companies`, and after
deleting the `app_documents` rows of the namespaces `alert_rules`, `portfolio_dashboards`, `portfolio_rule_sets` and
`portfolio_holdings_views`:

- Companies (registry and `legacy_companies`, universe key in brackets): Alpha Power (`alpha`, Utilities, Germany), Beta Steel
  (`beta`, Materials, France), Gamma Soft (`gamma`, Information Technology, United States).
- Portfolios: `P1` `Fund One`, tags `entity:AM Deutschland GmbH`, `style:passive`; `P2` `Fund Two`, no tags; `P0` `Empty Fund`, no tags, no holdings.
- Securities: `A-EQ` equity and `A-BD` `corporate_bond` of Alpha, `B-EQ` equity of Beta, `C-EQ` equity of Gamma, `CASH-EUR` `cash` without company.
  Each has `name` = its id, `currency` `EUR`, `company_id` = the universe key and `company_uuid` = the registry id.
- Holdings (`kind` `portfolio`, value in `market_value_eur`), EUR m: `P1` 2026-08-31 `A-EQ` 40, `B-EQ` 40; `P1` 2026-09-30 `A-EQ` 100, `B-EQ` 50, `CASH-EUR` 10; `P2` 2026-09-30 `A-BD` 20, `C-EQ` 30.
- Observations (`payload` a full `DataPointObservation`, `field_name` = `field_id`; climate fields `climate_scope1_tco2e`, `climate_scope2_tco2e`,
  `climate_scope3_tco2e`, `climate_evic_eur_m`, `climate_carbon_intensity`), source `extracted`, observed 2026-01-01. Alpha: scope 1 800,000, scope 2 200,000, scope 3 3,000,000, EVIC
  10,000, intensity 400, `esg_score` 3, `controversy_level` 4, `coal_revenue_pct` 0.10, `norms_violation` false, `transition_grade` `D`.
  Beta: 400,000, 100,000, 500,000, 10,000, 200, 6, 1, 0, true, `B`. Gamma: no scopes and no EVIC, intensity 10, `esg_score` 8,
  controversy 0, coal 0, false, `A`.

Expected: P1 volume 160m, 3 holdings, ESG 4.00, WACI 333.3, financed emissions 12,500, coverage 93.75 %, 83.3 per EUR m. P2: 50m, 2, 6.00,
166.0, 2,000, 40 %, 100.0. All: 210m, 4, 4.50, 291.5, 14,500. API rows send `t_monitor1` (holdings_reader) unless they name a user; UI rows
sign in with it. "The grid" is the widget grid of the open view.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Slice 1 head | Run `tests/charts.test.tsx`, `chartPng.test.tsx`, `dashboardsApi.test.tsx`; compare them with `main` | All pass; only import paths differ | unit |
| AC-2 | Demo-pack app, Voting Analytics Overview, both themes, 1440 px | Screenshot on `main` and on the slice 1 head | The two screenshots show no visible difference | evaluator |
| AC-3 | P | `GET /api/portfolio/positions?portfolio_id=P1` | 200; `as_of` `2026-09-30`; `legal_entity` `AM Deutschland GmbH`; `style` `passive`; `name`s in order `Alpha Power`, `Beta Steel`, `Cash, funds and derivatives`; values 100000000, 50000000, 10000000 | holdout |
| AC-4 | P | Read Alpha's position of AC-3 | `sector` `Utilities`, `country` `Germany`, `region` `Europe ex UK`, `financed_12` 100, `financed_3` 300, `intensity` 400, `esg` 3, `coal` 0.1, `oil_gas` null, `tobacco` null | holdout |
| AC-5 | P | `portfolio_id=P2` | Gamma's `financed_12` is null, `region` `North America`; `legal_entity` and `style` null | holdout |
| AC-6 | P | `portfolio_id=all` | Alpha 120000000, Beta 50000000, Gamma 30000000, cash 10000000, in this order | holdout |
| AC-7 | P | `portfolio_id=NOPE`; `portfolio_id=P0` | 404; 200 with `as_of` null and `positions` `[]` | holdout |
| AC-8 | P, `t_analyst1` | `positions`, `summary`, `emissions-history` | 403 each, detail `Requires role 'holdings_reader'` | holdout |
| AC-9 | P | `GET /summary` | Ids in order `P1`, `P2`, `P0`; P1 `market_value_eur` 160000000, `holdings` 3, `esg` 4, `waci` 333.33 ± 0.01, `financed_emissions_tco2e` 12500, `coverage` 0.9375, `financed_per_eur_m` 83.33 ± 0.01 | holdout |
| AC-10 | P | Read P2 and P0 of AC-9 | P2: 50000000, 2, 6, 166, 2000, 0.4, 100; P0: 0, 0, and null for `esg`, `waci`, `financed_emissions_tco2e`, `coverage`, `financed_per_eur_m` | holdout |
| AC-11 | P | Read `by_region` of P1 | `Europe ex UK` 150000000, `Not linked` 10000000 | holdout |
| AC-12 | P plus the positions of AC-3 as a stored test file | `figures.ts` computes the totals of P1 and P2 | Each equals the `summary` value of AC-9 and AC-10 to 0.01 | unit |
| AC-13 | P plus an observation of Alpha's `esg_score` 9 observed 2026-10-15 | `positions` of P1 | `esg` of Alpha is 3 (later than the snapshot) | holdout |
| AC-14 | P plus `simulated` `esg_score` 5 of a new company held by P2 | `positions` of P2, of P1 | `simulated` true; false | holdout |
| AC-15 | P | `GET /emissions-history?portfolio_id=P1` | Points `2026-08-31` 6000 and `2026-09-30` 12500 | holdout |
| AC-16 | P | `PATCH /portfolios/P2` `{"legal_entity": "AM Lux S.A.", "style": "active"}`, then `GET /portfolios` | 200; P2's tags are `entity:AM Lux S.A.` and `style:active`; P1's are unchanged | holdout |
| AC-17 | P, P2 with the tag `mandate:equity` | `PATCH` with `style` `active`, then `style` null | `mandate:equity` stays in both; no `style:` tag at the end | holdout |
| AC-18 | P | `PATCH` with `name` ` `; with `style` `both`; on `NOPE`; as `t_viewer1` | 422, 422, 404, 403 | holdout |
| AC-19 | Any | `PUT /workspace/dashboards/d1` with one valid widget, then `GET /workspace/dashboards` | 200; the list holds `d1` with its name and widget | holdout |
| AC-20 | Any | The same with `measure` `bogus`; with 31 widgets; `kind` `bogus` | 422, 422, 422 | unit |
| AC-21 | AC-19's dashboard | `DELETE` it twice | 204, then 404 | holdout |
| AC-22 | A body of one widget with 5,000 rows, then 5,001 | `POST /export/xlsx` | 200 with a sheet of 5,001 lines; 422 | unit |
| AC-23 | P, any file | `POST /api/holdings/upload` with `holder_id` `all`, `alerts`, `load` | 422 each | holdout |
| AC-24 | P | Open `#/portfolios` | The left pane's links are exactly `Portfolios`, `Portfolio Analytics`, `Alerts & Rules`; the `h1` is `Portfolios` | holdout |
| AC-25 | P | Read the key figures | `Portfolios` 3, `Volume` `EUR 210.0m`, `Active` 0, `Passive` 1, `Legal entities` 1 | holdout |
| AC-26 | P | Read the table row `Fund One` | `AM Deutschland GmbH`, `Passive`, `EUR 160.0m`, `3`, `4.00`, `333.3`, `12,500 t`, `2026-09-30` | holdout |
| AC-27 | P | Press `Chart`, choose each allowed chart type in `Edit` | Each draws an SVG; every disabled types carry a `title` with the reason | evaluator |
| AC-28 | P | `Group by` `Legal entity` | Rows `AM Deutschland GmbH` `EUR 160.0m` and `Not set` `EUR 50.0m`, `Portfolios` 1 and 2 | holdout |
| AC-29 | P. Journey | On `#/portfolios` press `Load holdings`, upload a file for the known holder `P2` as of `2026-10-31` with `Legal entity` `AM Lux S.A.`, `Style` `Active`; go to `Portfolios`; reload | The row `Fund Two` reads `AM Lux S.A.`, `Active`, `2026-10-31` | holdout |
| AC-30 | P | On Load holdings upload a file without the column `Currency` | An alert with `missing required column: Currency`; nothing is stored | holdout |
| AC-31 | P, `t_analyst1` | Open `#/portfolios` | The three names are listed; no figure; the access text of decision 8 | holdout |
| AC-32 | P | Click `Fund One` in the list | Address `#/portfolios/P1/overview`; key figures `EUR 160.0m`, `3`, `4.00`, `333.3`, `12,500`, `93.8%` | holdout |
| AC-33 | P, slice 8 head | Read the view bar | `Overview`, `Holdings`, `Sectors & regions`, `ESG`, `Financed emissions`, `Exclusions`, `Engagement & alerts`, in order | holdout |
| AC-34 | P1 Overview | Read the grid | Widgets `Sector allocation`, `Regional allocation`, `Top holdings`, `Largest financed emissions`, each with an `svg` | holdout |
| AC-35 | Same | Press `Table` in `Sector allocation` | Rows `Utilities` `62.5%`, `Materials` `31.3%`, `Cash and other` `6.3%`, in order | holdout |
| AC-36 | Same. Journey | Focus the grip `Move Top holdings`, press `ArrowLeft` twice, `Save` as `D1 <random>`, reload, choose that dashboard | The first widget is `Top holdings` | holdout |
| AC-37 | Same | Drag the grip of `Top holdings` with the mouse before `Sector allocation`; repeat and press `Escape` before the release | First widget `Top holdings`; after `Escape` the order is unchanged | holdout |
| AC-38 | P1 Overview, 390 px, touch | Drag a widget by its grip | It lands where the line showed; the page does not scroll with the finger, except near the screen edge | evaluator |
| AC-39 | P1 Overview. Journey | `+ Add widget`: what `Country`, measure `Weight`, chart `Bars`, title `T <random>`, `Done`; `Save` as a new dashboard; reload; open it | The widget `T …` draws an `svg` whose table shows `Germany` `62.5%` | holdout |
| AC-40 | Same | Press `Save` on the unchanged ready-made `Overview` | The form proposes `My overview`; afterwards `Overview` still has its four widgets | holdout |
| AC-41 | P1 Overview | `Style`, choose `Forest Ochre`, turn off `Show values on charts`, reload | The palette is still pressed; no value labels on the charts | evaluator |
| AC-42 | P1, `#/portfolios/P1/allocation`, `Group by` `Region`, `Table` | Click `Europe ex UK` | The Holdings view opens filtered to that region with 2 rows | holdout |
| AC-43 | P1 Overview | `Export` of `Sector allocation` as Excel | A file with one sheet: header, 3 rows and one image | holdout |
| AC-44 | P1 Overview | `Edit details`: legal entity `AM X`, save, reload | The line under the selects reads `AM X · Passive · holdings as of 2026-09-30` | holdout |
| AC-45 | P0 | Open `#/portfolios/P0/overview` | `This portfolio has no holdings yet.` and a link `Load holdings` | holdout |
| AC-46 | P1 Overview | Choose `Fund Two` in `Compare with` | The address ends in `?compare=P2`; `Volume` shows `EUR 160.0m` and `EUR 50.0m`; the page reads `The volumes differ: EUR 160.0m and EUR 50.0m. Compare emissions per EUR m invested, not the totals.` | holdout |
| AC-47 | Same | `Sector allocation` as `Table` | `Utilities` `62.5%`, `40.0%`, `+22.5 pp`; `Information Technology` `0.0%`, `60.0%`, `−60.0 pp` | holdout |
| AC-48 | Same | Press `Swap`; then choose `No comparison` | Address `#/portfolios/P2/overview?compare=P1`; then no `compare` | holdout |
| AC-49 | Any analytics page, 1440 and 390 px | Measure the selects `Portfolio` and `Compare with` | Equal width, height and font size | holdout |
| AC-50 | P1 Holdings, compared with P2 | Read the key figures | `Overlap` `40.0%`, `In both` 1, `Only in Fund One` 2, `Only in Fund Two` 1 | holdout |
| AC-51 | P1 Holdings | Choose `Sector` `Materials` | One row, `Beta Steel`, weight `31.3%`, financed emissions `2,500 t` | holdout |
| AC-52 | P1 Holdings | Click `Alpha Power` | The right panel shows ESG score `3.00`, controversy level `4`, coal revenue `10.0%`, and under `Held in` `Fund One` `62.50%`, `Fund Two` `40.00%`; `Open company page` leads to `#/companies/<uuid>` | holdout |
| AC-53 | P1 Holdings. Journey | `Columns and views`: tick `Transition grade`, save as `V <random>`, reload, choose the view | The table has the column `Transition grade`; Alpha reads `D` | holdout |
| AC-54 | P1 Holdings, `Sector` `Materials` | `Send 1 companies to …`, `A saved universe`, name, send | One `POST /api/design-studio/universe` with Beta's id only | holdout |
| AC-55 | P1 `emissions` | Read the text next to `Scopes`; choose `Scope 1 + 2 + 3` | `12,500 tCO2e in total, 83.3 tCO2e per EUR m invested` and `(1)` holding without data; then `45,000 tCO2e` | holdout |
| AC-56 | Same | `Over time` as `Table` | `2026-08` `6,000`, `2026-09` `12,500` | holdout |
| AC-57 | P2 `emissions` | Read `Over time` | `Only one month is loaded. The line appears from the second month on.` | holdout |
| AC-58 | P1 `esg` | All widgets as `Table` | ESG score `4.00`; norms violations 1 company, `33.33%`; grades `D` and `B` | holdout |
| AC-59 | P1 `exclusions`, `No rules`, add `Coal revenue above %` 5 | Read the table | `1 companies out, 62.50% of the portfolio`; `Holdings` 3 to 2; `ESG score` `4.00` to `6.00`; `WACI` `333.3` to `200.0`; `Financed emissions` `12,500` to `6,667`, `−46.7%`; active share `62.50%`; volume `EUR 160.0m` | holdout |
| AC-60 | `figures.ts`, positions X1 (sector S, 20), X2 (S, 20), Y (T, 60), rule excluding X1 | Redistribute `sector`, then `all` | X2 40, Y 60; then X2 25, Y 75 | unit |
| AC-61 | `figures.ts`, a position with `coal` null | Rule `coal_above` 0 | It stays | unit |
| AC-62 | `figures.ts` | Each criterion of the table once at its boundary: `esg` = value, `controversy` = value, share × 100 = value, `intensity` = value | Only `controversy_from` excludes; with `coal` 0.07 and value 7 too the position stays | unit |
| AC-63 | P1 `exclusions`, rules `Region` `Europe ex UK` and `Region` `Not linked` | Read the page | `Nothing is left. Turn off a rule to see the effect.`; no `NaN` | holdout |
| AC-64 | P1 `exclusions`. Journey | Add `Country` `France`, `Save rule set` as `R <random>`, reload, choose it | The rules are those saved; `Beta Steel` is in `Excluded companies` | holdout |
| AC-65 | Database before AC-59 and AC-64 | Compare `holdings` and `portfolio_events` after them | No row added, changed or removed | holdout |
| AC-66 | P, no rules. Journey | `Alerts & Rules`, `New rule`: name, financed emissions above 10000, `All portfolios`, save; `Check now`; reload | One alert, `Fund One`, observed `12,500`, status `Open`; the rule shows 1 live alert | holdout |
| AC-67 | AC-66 | Open the alert, press `Acknowledge`, reload | Chips `Open 0`, `Acknowledged 1` | holdout |
| AC-68 | P, no rules | Add the rule `weight of one company` above 50, `Check now` | One alert: `Alpha Power`, observed `57.1%`, portfolio `All portfolios` | holdout |
| AC-69 | P, no rules | Add `controversy level at least` 4 and `ESG score below` 4, `Check now` | Two alerts, both `Alpha Power` | holdout |
| AC-70 | AC-66's rule with its live alert | `Delete` | The panel reads `This rule has 1 live alerts. Clear them first.`; after `Resolved`, a reason, `Clear alerts` and `Delete` the rule is gone and the alert is `Resolved` | holdout |
| AC-71 | AC-69's alerts | Open `#/portfolios/P1/engagement`, then `#/portfolios/P0/engagement` | 2 alerts; 0 alerts | holdout |
| AC-72 | A rule with `field_id` `climate_scope1_tco2e` stored through the API | Open it with `Edit`, change the threshold, save | `rule_type`, `field_id` and `comparator` are unchanged | unit |
| AC-73 | P1 Overview, `POST /api/portfolio/ask` intercepted | `Ask ARP`, type `x`, `Ask` | One request with `question` `x` and `portfolio_ids` `["P1"]` | holdout |
| AC-74 | Same, answering 502 | Ask | The question stays; the alert reads `Ask could not answer this question. Try again.` | holdout |
| AC-75 | Slice 8 head | Open each old address of the redirect table | It becomes the new one | holdout |
| AC-76 | Slice 8 head | `git ls-files frontend/src/pages/portfolio-monitoring frontend/src/pages/PortfolioRiskMonitoringTool.tsx` | Empty | unit |
| AC-77 | Each page and view, both themes, 1440 and 390 px | Open it | No console error; the document does not scroll sideways; the text holds no `NaN`, `undefined` or `null` | holdout |
| AC-78 | The three pages and seven views | Compare the page bar | Same height (44 px) and line position; it stays at the top while the page scrolls | evaluator |
| AC-79 | Demo pack, all portfolios (about 2,500 companies) | Open `#/portfolios/all/overview` with an empty cache | The four charts are drawn within 5 s; after that a filter, a rule or another view answers within 0.5 s | evaluator |
| AC-80 | Demo pack | Walk the screens of the prototype's page `Alle Screens` in the app | Each exists with the same parts; a difference that this spec does not name fails the row | evaluator |
| AC-81 | P with a `simulated` observation of a company in P2 | Open `#/portfolios`, then remove the observation and reload | `ESG and climate values are simulated.` is shown, then not | holdout |
| AC-82 | P, `t_analyst1` | Open `#/portfolios/P1/overview` | The access text of decision 8; no figure | holdout |
| AC-83 | P1 Overview | `Export` as PDF, as PowerPoint, as CSV | Three files: the PDF names the four widgets, the deck has a title slide and four slides, the CSV of `Sector allocation` has a header and 3 lines | evaluator |
| AC-84 | P, a new browser tab; then after a visit of `#/portfolios/P2/overview` | Click `Portfolio Analytics` in the pane | `#/portfolios/P1/overview`; then `#/portfolios/P2/overview` | holdout |
| AC-85 | P1 `allocation` | Move the second widget to the front, reload | It is still first; the order of `#/portfolios/P1/overview` is unchanged | holdout |
| AC-86 | P1 Overview, `positions?portfolio_id=P2` answering 500 | Choose `Fund Two` in `Compare with`; then let it answer and press `Try again` | P1's figures stay and the message `The comparison with Fund Two could not be loaded. You see Fund One alone.` shows; then both show | holdout |
| AC-87 | P2 with 160 more companies | Open its Holdings, press `Show 100 more` | 50 rows, then 150 | holdout |
| AC-88 | P1 `exclusions`, first visit | Read the rule set and `Excluded companies` | `Standard exclusions`; Alpha (coal, ESG score) and Beta (norms violation) | holdout |
| AC-89 | P1 Holdings, Alpha's panel | `Exclude in simulation` | The Exclusions view opens with a rule for Alpha Power, which is in `Excluded companies` | holdout |
| AC-90 | P1 `exclusions` compared with P2, rule coal above 5 | Read the before/after table | A column `Fund Two` with ESG score `6.00` and WACI `166.0`, the same as without rules | holdout |
| AC-91 | `figures.ts`: X1 20, X2 20 (S), Y 30 (T), Z 30 (U), X1 and Z excluded | Redistribute `sector` | X2 57.14, Y 42.86 (± 0.01) | unit |
| AC-92 | P1 `esg`, compared with P2 | `Scores, weighted` as `Table` | ESG score `4.00`, `6.00`, `−2.00` (U+2212) | holdout |
| AC-93 | AC-66's rule, no alert yet | `Turn off`, `Check now` | No alert; after `Turn on` and `Check now` one | holdout |
| AC-94 | An open alert | `Escalate`, reload; `False positive`, reload | Status `Escalated`, then `False positive` | holdout |
| AC-95 | P, `t_analyst1`, an open weight alert | Open `#/portfolios/alerts` | The alert is listed without its observed figure; its rule has no usable `Delete` | holdout |
| AC-96 | P, one engaged company (Beta, as `stewardiq-portfolio-monitor-design` fixture F1) | Open `#/portfolios/P1/engagement` | `Engaged exposure` equals `kpis.engaged_exposure_pct` of `GET /monitor?portfolio_id=P1` with one decimal | holdout |
| AC-97 | AC-68's alert | Show the alerts as a chart by portfolio | One bar `All portfolios` with 1 | evaluator |
| AC-98 | P plus a security with `company_id` `delta` (legacy company Delta, Energy, `BR`), no `company_uuid`, 5m in P2 | `positions` of P2 | `key` `universe:delta`, `company_id` null, `sector` `Energy`, `country` `Brazil`, `region` `Emerging markets` | holdout |
| AC-99 | P plus an unknown security, asset class `other`, no company, 5m in P2 | `positions` of P2 | `key` `security:<id>`, `sector` `Unclassified`, `country` and `region` `Not linked` | holdout |
| AC-100 | P plus `P2` 2026-10-31 (Alpha 20) and an `esg_score` 9 of Alpha observed 2026-10-15 | `positions?portfolio_id=all` | `as_of` `2026-09-30`; Alpha's `esg` 3 | holdout |
| AC-101 | `t_viewer1` | `PUT` and `DELETE /workspace/rule-sets/x` | 403 both | holdout |
| AC-102 | A body of one widget with 1,001 rows; one with 16 columns | `POST /export/pptx`; `/export/xlsx` | 422; 200 | unit |
| AC-103 | `t_analyst1` | `POST /export/xlsx` | 403 | unit |

Must not change: `GET /api/portfolio/monitor`, `/portfolios`, `/groups` and the design-studio analytics routes with their
API rows; the voting dashboards (AC-1, AC-2; `voting-dashboards` AC-1 to AC-44, except the `xlsx` limits); the grant rules of alert figures
(`test_holdings_grant_rest.py`).

**Superseded rows** (their UI is replaced; the slice that removes it retires their hidden tests):

- Slice 3: `design-studio-redesign` AC-65; `stewardiq-portfolio-monitor-design` AC-57; `research-workbench` AC-31, AC-32, AC-33; `ui-trim-workspaces` AC-17c, AC-33; `showcase-portfolio-fixes` AC-117, AC-118, AC-120, AC-122, AC-131.
- Slice 4: `research-workbench` AC-35.
- Slice 7: `design-studio-redesign` AC-106 (link as below); `ui-trim-workspaces` AC-31b, AC-34, AC-34b, AC-34l, AC-34s; `design-studio-linear` AC-31 (the link becomes `#/portfolios/alerts`).
- Slice 8: `design-studio-redesign` UI rows AC-64, AC-66 to AC-74, AC-80 to AC-87, AC-90b, AC-119 to AC-127;
  `frontend-polling` AC-30 to AC-39b; `ui-trim-workspaces` AC-17b, AC-31, AC-32, AC-32c; `agent-panel-code-mode` AC-76c;
  `transition-intel-linear` AC-23; `stewardiq-portfolio-monitor-design` AC-41 to AC-52.
  `design-studio-linear` AC-7, AC-8 (question boxes of the old Financed emissions and Ask pages); its AC-1 and AC-2 stay and
  only lose the old routes R3 to R8 and R27 of their route table.
  `research-workbench` AC-34 and `design-studio-redesign` AC-101 (`Alerts` on `#/transition/rules`) stand.
