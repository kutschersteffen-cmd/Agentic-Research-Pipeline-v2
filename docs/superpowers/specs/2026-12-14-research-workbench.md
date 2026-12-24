# Research workbench: objects first, one workbench layout, details in the panel

Status: Ready for approval 2026-12-14 (spec-critic: 3 rounds, 78 findings fixed)
Slug: `research-workbench`
Risk: `risk:normal` for every slice (frontend only; no API, schema or migration change)
Size: `XL`, nine slices, one PR each. Each slice PR body has `Spec: research-workbench` and a `Rows:` line listing the
holdout rows of its slice and of every slice already merged on `main` when the PR is opened (the table has a Slice
column). Rows are written to hold on every later slice too.

## Summary

On 2026-12-14 18:00Z the owner wrote that the frontend structure "doesn't make any sense". He asked for the structure
that research teams at an asset manager typically use. Over the evening he shaped a clickable prototype in about 45
rounds of comments. Then (22:54Z) he asked to "implement all the changes we have now agreed in relation to the
frontend". This spec brings that prototype into v2.

- **Prototype (the reference look, the screens and the sample flows):** https://claude.ai/artifact/339XdiZoYt2fnhguPbbMCL,
  version `1797288903-e3d9`. The file is project files `frontend-ia/prototype/index.html`. Its hash routes are named
  below as `proto #…`.
- **Side-by-side canvas (v2 `main` 7ab7664 next to the prototype, 63 pairs):**
  https://claude.ai/artifact/Gx3XYzRyADnt8fa9gScQDN.

The change in one paragraph: the app becomes a **workbench**. Down the left runs a narrow icon rail. It has the ARP pixel
logo, then the research objects (Home, Inbox, Companies, Portfolios, Notes & reports), a line, the five workspaces with
their drawings, and Search. Next to the rail is a **list pane** for the current area, then the **page**, then the
**context panel** (from `context-panel`), which carries every detail, decision and setting. Companies and portfolios
become object pages with a few tabs. Each workspace page is one dense page. Flows (Start extraction, New theme, Match
companies) show their steps as a dot stepper in the list pane and their settings in the panel. Every selection opens its
details in the panel.

## Basis

- Owner decisions, all 2026-12-14 (UTC). Each one is built into the prototype:
  - 18:06Z (card): research objects first.
  - 18:4xZ: "keep the workspace names, integrate in a nice way". The five names stay, as rail items and page titles.
  - 18:25Z (card): Linear-style workbench layout.
  - 19:02Z: Inbox details in a right panel.
  - 19:13Z: "less screens, more steps and content on each one".
  - 19:56–19:59Z: workspace cards have no start buttons, and there is no "Start something" menu.
  - 20:00–20:36Z, PDF comments, these layout rules:
    - no cards or framed panes;
    - progress is always the dot stepper;
    - flows put their steps on the left and settings plus Start on the right;
    - existing objects get one dense dashboard each.
  - 21:22Z: no buttons in Home cards.
  - 21:23Z: Home lists everything that needs a decision.
  - 21:27Z and 21:30Z: Argus Review and StewardIQ Review stay standalone pages.
  - 21:36–22:31Z: canvas comments on Company Transition, Theme Lab, Theme Radar, New theme, Match, Portfolios, the
    Agent page, Argus, the Run page, StewardIQ and ProxyBeacon.
  - 22:31Z: the ARP pixel logo stays.
  - 22:34Z: lighter panel and line colours in Schneeweiß.
  - 22:54Z: Home shows each thing once.
- Open cards resolved with their recommended option (coordinator, 22:54Z):
  - Companies gets the same single Filter button as Portfolios.
  - The company Overview opens with key figures.
  - History shows as a sparkline per row, not as a History tab.
- Builds on:
  - `context-panel`: the panel, `useContextSelection`, the tabs `Source`/`Checks`/`Trace`/`Ask`, docking from 1600 px.
  - `legacy-screens-linear`: `ScreenHead`, `data-box`, no framed sections.
  - `app-layout-linear`: the palettes.
  - `stewardiq-stewardos`: the ProxyBeacon, Engagements, Drafting, Reporting and Review Queue components.
  - `theme-catalog`, `schema-workbench`, `argus-target-state` and `rd-lab-target-state`: the pages whose content moves.

## Decisions taken (defaults; the owner can change them in a word)

1. **Frontend only.** Every page reads endpoints that are on `main` today. Some figures the prototype shows have no
   endpoint yet; those are listed under "Data gaps". There the page shows the section with what the API gives, or
   leaves the section out, and says so in the PR. No slice adds an endpoint, a column or a migration.
2. **Hash routes stay; new pages get new routes.** Existing addresses keep working. The new pages are `#/inbox`,
   `#/portfolios`, `#/portfolios/<id>/<tab>`, `#/companies/<ref>/<tab>`, `#/argus/runs`, `#/argus/run/<run>`,
   `#/rdLab/new`, `#/rdLab/match`, `#/rdLab/match/<run>`, `#/rdLab/match/<run>/review` and the `?mode=` values of
   `#/agent`. `runs` and `run` join `ARGUS_SCREENS` (`lib/sidebar.ts`), so they are not read as flow ids. Redirects that
   keep part of the path or the query are written as functions next to `walkthroughMoved` in `lib/nav.ts`, because a
   `RETIRED` entry swallows every sub-path; each slice's redirects are listed exactly in the table under "Redirects". Old
   addresses whose screen became a section of another page redirect through `lib/nav.ts` `RETIRED`/`MOVED`, listed in
   the slice tables.
3. **Code layout stays.** Pages stay in their domain barrels (`features/<domain>`, `pages/`). The shell pieces go into
   `src/components/workbench/` (`Rail`, `ListPane`, `DotStepper`, `KeyFigures`, `FilterButton`). Moving the code into
   `src/areas/` is a separate refactor after this spec, so nine slice PRs don't fight over moved files.
4. **Workbench layout.** The DOM contract, used by the rows:
   - `nav.wb-rail`: 56 px wide, full height. Its links have `aria-label`s equal to the item names.
   - `aside.wb-list`: 300 px, the list pane. It has an `h2` with the area name and is absent on the pages the slice
     tables mark "no list pane".
   - `main#main`: the page.
   - `aside.ctx-panel`: unchanged from `context-panel`.

   The old `AppSidebar` and its collapse button go. Below 760 px:
   - the rail sits at the bottom as a 56 px bar;
   - the list pane is the page until a row is opened;
   - a `Back` link returns to the list.
5. **Rail items, in order.**
   - ARP pixel logo, the `LOCKUP` from `AppSidebar.tsx` scaled to 40 × 12 px: a link to `#/home` with `aria-label`
     `ARP home` that never gets `aria-current`.
   - Home `#/home`.
   - Inbox `#/inbox`, with an amber count: the number of rows the Inbox shows (slice 2), computed client-side from the
     Inbox's own two queries; no count when it is 0. Until slice 2 lands it shows `GET /api/waiting` `review`.
   - Companies `#/companies`.
   - Portfolios `#/portfolios`.
   - Notes & reports `#/agent`.
   - A hairline.
   - Argus View `#/argus`, Theme Lab `#/rdLab`, StewardIQ `#/stewardiq`, Design Studio `#/transitionIntel` and
     Data Hub `#/dataHub`. Each uses its 24 px isometric drawing from `lib/workspaceDrawing.ts`, with the full name as
     `aria-label` and tooltip.
   - Each rail link also has a `title` equal to its `aria-label`.
   - At the bottom, in this order: a `button` `Search` (opens the Ctrl K palette), a `button` `Theme` (today's
     `ThemeToggle`), a `button` `Account` (opens a popover with today's `SignedInAs` and `ReviewerField`), and a
     `button` `Panel`, always present, that toggles the context panel (`aria-expanded` true while it shows). The running-run line
     of today's sidebar goes (Home's Running now and Argus View show runs).

   **Area of a route** (rail `aria-current="page"` and which list pane shows): `#/home` Home; `#/inbox` Inbox;
   `#/companies…` Companies; `#/portfolios…` Portfolios; `#/agent…` Notes & reports; otherwise the workspace of
   `workspaceOfRoute(hash)` from `lib/processes.ts`, with `#/argus…`, `#/history…` and `#/backgroundAgents` under Argus View,
   `#/themes…`, `#/emergingThemes`, `#/taxonomy…`, `#/theme…` and `#/rdLab…` under Theme Lab, `#/issuer360`,
   `#/engagements…`, `#/proxybeacon…`, `#/whatif` and `#/stewardship…` under StewardIQ, `#/definitions…` and
   `#/transition…` under Design Studio. A route with no area has no current rail item and no list pane.
6. **Each thing is named once per screen.**
   - A workspace or object name appears once in `main#main`: in the head or as the card title, not both, and not again
     in an intro paragraph.
   - Status already shown in "Needs your decision" or "Running now" is not repeated on cards.
   - No page has an intro or welcome paragraph (no `.welcome` element, no paragraph before the first `h2` other than
     the head's lead line).
   - Row labels in a table (for example "Argus Review: 10 extracted values" on Home) are data, not a repeat; rule 6
     counts names in headings, cards and prose only.
7. **Frames and colours.**
   - No section has a border or background. Sections are a title, content and 1 px `--arp-line` hairlines.
   - Lists and tables have horizontal hairlines only. Table headers and cells have no background colour, and nothing
     in a table, a review row included, has a coloured background or inset shadow.
   - Frames are only `data-box="decision"` (amber), `data-box="agent"` (blue, a live run or agent) and
     `data-box="chat"`. The Home workspace cards are the one exception: drawing plus name, the whole card one link.
8. **Progress is the dot stepper.**
   - Every step sequence and every progress display is `DotStepper`: vertical in the list pane, horizontal inline. It is
     built from the `hub-mark` squares (`.hub-mark-done`, `.hub-mark-now`, `.hub-mark-wait`).
   - It renders `ol.dot-stepper > li` with `aria-current="step"` on the current step.
   - Numeric progress (62 %) is text next to it. No `progress` element, no `.bar` and no tab-style step strip remain on
     the pages this spec touches.
9. **Details go in the panel.** Clicking a row, a cell, a profile or a schema opens its details in the context panel
   through `useContextSelection`, in a tab named for what it is: `Run`, `Theme`, `Item`, `Setup` and so on. Decision
   buttons sit in the panel's `data-box="decision"`. The page never opens a second right-hand column.
10. **Schneeweiß gets lighter and neutral (22:34Z).**

    | Token | New value |
    |---|---|
    | `--arp-rail` | `#FBFBFC` |
    | `--arp-band` | `#F8F9FA` |
    | `--arp-hover` | `#F4F5F7` |
    | `--arp-sel` | `#EDF1F6` |
    | `--arp-line` | `#E6E8EB` |
    | `--arp-ghostEdge` | `#D3D7DC` |
    | `--arp-cardEdge` | `#D3D7DC` |
    | `--arp-card` | `#F8F9FA` |

    Marine does not change. (Both palettes changed on 2026-12-24; today's values are in `DESIGN.md`.)
11. **The command palette** (Ctrl K) lists actions first, then pages. Actions: `Start extraction` → `#/argus/new`;
    `New theme` → `#/rdLab/new` (until slice 6: `#/taxonomy`); `Match companies` → `#/rdLab/match` (until slice 6:
    `#/theme`); `New note` → `#/agent`. Every old screen name in the "Old names" table finds the page that now does its job.

## Design

Every slice follows decisions 4–9. Where a slice table and the prototype differ, the table wins. Where the table is
silent, the prototype wins.

### Slice 1: shell, rail, list pane, palette

- **Shell.**
  - `App.tsx` renders `Rail`, `ListPane`, `main#main`, `ContextPanel`. In slice 1 the list pane of a workspace area
    shows that workspace's groups of `sidebarGroupsFor` as `h3` titles and link rows (Argus View's `h2` reads
    `Argus View`). Home, Inbox, Companies, Portfolios and Notes & reports have no list pane until their slice builds one.
  - `AppSidebar`, its collapse button and `StatusLine` go. The status line's keys move into the palette's footer.
- **Tokens.** Decision 10 applied in `index.css`. `DotStepper`, `KeyFigures` and `FilterButton` are added (used from
  slice 2).
- **Palette.** Actions first (decision 11) and the old-names table.

**Old names** in the palette (entry → where it goes). An entry whose name equals the typed text (case-insensitive) ranks
first. Until the slice in the last column is on `main`, the entry goes to the "Until then" address.

| Old name | Goes to | Until then | Slice |
|---|---|---|---|
| Needs you | `#/inbox` | `#/review` | 2 |
| Company ledger | `#/companies` | `#/argus/ledger` | 3 |
| Portfolio analytics | `#/portfolios` | `#/portfolio-monitoring` | 4 |
| Monitor | `#/argus` | `#/argus/monitor` | 5 |
| Run History | `#/argus/runs` | `#/history` | 5 |
| Inspector | `#/argus/inspector` | `#/argus/inspector` | — |
| Walkthrough | `#/argus/inspector` | `#/argus/walkthrough` | 5 |
| Theme Radar | `#/emergingThemes` | `#/emergingThemes` | — |
| Define theme | `#/rdLab/new` | `#/taxonomy` | 6 |
| Theme Builder | `#/rdLab/match` | `#/theme` | 6 |
| Review Queue | `#/stewardship/review` | `#/stewardship/review` | — |
| Presentations & Reports | `#/agent?mode=presentation` | `#/reporting` | 8 |
| RFP Answers | `#/agent?mode=rfp` | `#/rfp` | 8 |
| Agent | `#/agent` | `#/agent` | — |
| Background Agents | `#/backgroundAgents` | `#/backgroundAgents` | — |

### Redirects (exact; `<x>` keeps that path segment, nothing else of the path is kept unless shown)

| Slice | From | To |
|---|---|---|
| 2 | `#/review` | `#/inbox` |
| 2 | `#/review/<type>/<run>` where `<type>` is `extraction` or `transition_plan` | `#/argus/review/<run>` |
| 2 | `#/review/theme/<run>` | `#/theme/<run>` (slice 6 sends it on) |
| 2 | `#/review/<type>/<run>` for any other run type | `#/inbox` |
| 2 | `#/tape` (today → `#/review`) | `#/inbox` |
| 3 | `#/companies/<ref>/facts` | `#/companies/<ref>/data` |
| 3 | `#/argus/ledger/<ref>` | `#/companies/<ref>/data` |
| 3 | `#/argus/ledger` | `#/companies` |
| 4 | `#/portfolio-monitoring` and every sub-path | `#/portfolios` |
| 5 | `#/argus/monitor` | `#/argus` |
| 5 | `#/argus/monitor/<run>` | `#/argus/run/<run>` |
| 5 | `#/history` | `#/argus/runs` |
| 5 | `#/history/<run>` | `#/argus/runs?run=<run>` |
| 5 | `#/argus/walkthrough` and `#/argus/walkthrough/run` (after today's `walkthroughMoved`; checked before the next row) | `#/argus/inspector` |
| 5 | `#/argus/walkthrough/<run>` and `#/argus/walkthrough/<run>/<rest>` | `#/argus/inspector/<run>` and `#/argus/inspector/<run>/<rest>`, query kept |
| 6 | `#/taxonomy` (exact; every sub-path such as `#/taxonomy/theme/<id>`, `#/taxonomy/graph/<id>/<v>`, `#/taxonomy/authority` keeps working) | `#/rdLab/new` |
| 6 | `#/theme` | `#/rdLab/match` |
| 6 | `#/theme/<run>` | `#/rdLab/match/<run>/review` |
| 8 | `#/reporting` | `#/agent?mode=presentation` |
| 8 | `#/reporting/<id>` | `#/agent?mode=presentation&id=<id>` |
| 8 | `#/rfp` | `#/agent?mode=rfp` |
| 8 | `#/rfp/<id>` | `#/agent?mode=rfp&project=<id>` |

### Slice 2: Home and Inbox

- **Home** (`#/home`, no list pane), top to bottom, nothing else (proto `#home`; Steffen 2026-12-15 16:34Z: "The home page should only
  hold the workspace cards and information which is running and a running panel below the cards. All else goes."):
  1. `h1` "Home".
  2. The five workspace cards in rail order in a `.hubs` container. Each card is one `a` with the drawing, the name, the
     workspace's `purpose` from `lib/processes.ts` and, when runs of that workspace have status `running`, a line
     "<n> running" (`.hubs-running`). No buttons, caption label or other status line.
  3. `h2` **Running now** with its count: a table with Run, Progress (percentage text), Now (current stage text) for every
     run of `GET /api/runs` with status `running`, a row click to the run (`#/argus/run/<run>` for extraction runs, else
     `#/argus/runs?run=<run>`). When nothing runs: "Nothing running." and no table.

  No greeting, no decision table, "My coverage", "Themes I follow", "My portfolios", intro paragraph, start buttons or status
  line. Everything that waits for a person is in the Inbox.
- **Inbox** (`#/inbox`, no list pane; proto `#inbox`). Everything that waits for a person, one table. The first three kinds are
  decided in the panel:

  | Kind (chip) | Rows from | Decide with |
  |---|---|---|
  | Classification | `GET /api/review/items`, kinds `sector_code`, `identity`, `security`, `barrier_cell`, `other` | `POST /api/review/runs/<run>/items/<key>/decision`, exactly as today's `#/review` does for that kind |
  | Document | the same, kinds `quarantined_document`, `discovered_document`, `no_documents`, `restatement_candidate` | the same |
  | Rating | `GET /api/ratings`: every version whose `status` is `draft` | `POST /api/ratings/<id>/versions/<v>/ratify` |

  Three more kinds open the page that decides them (a row click or its link follows the address; the panel and the keys skip them):

  | Kind (chip) | Rows from | Opens |
  |---|---|---|
  | Fields | one row per run with open items of kind `value` or `conflict` in `GET /api/review/items`: Item "<n> extracted values", Company or theme the run's title | `#/argus/review/<run>` |
  | Runs | every run of `GET /api/runs` with status `failed` and a start in the last 7 days, Why it waits the run's error | the run (as Home's Running now) |
  | Stewardship | one row "StewardIQ Review: <n> items for a second person" when `GET /api/stewardship/review-queue` has <n> > 0 items | `#/stewardship/review` |

  - Chips All / Classification / Document / Rating / Fields / Runs / Stewardship over one table (Kind, Item, Company or theme, Why it waits, Age).
  - The first row the panel decides is selected (`aria-selected="true"`) on open from 760 px.
  - The panel shows the selected row: head kind and age; `Source` tab (quote and source page, from today's item
    context/source endpoints; for a rating, its results); `Checks` tab where the item has checks; a
    `data-box="decision"` with, for a review item, only the decisions `main` allows for its kind (`ALLOWED` in
    `backend/arp/review/decide.py`): `Approve`, `Override` (= `correct`), `Reject` (`Override` opens today's correct form
    for the kind inside the box; `Reject` sends `decision:"reject"`), and `Ratify` for a rating version.
  - Keys (focus not in a field): `J`/`K` move the selection; `A` presses `Approve` (or `Ratify`), `O` presses
    `Override`, `R` presses `Reject`; a key whose button is absent does nothing. After a decision the row leaves the table and the next row is selected.
  - `Approve` on a review item sends the body today's `#/review` sends for that kind (for `sector_code`:
    `{"decision":"approve","reason_code":"confirmed", …}`).

### Slice 3: Companies and the company page

- **Companies** (`#/companies`).
  - List pane `h2` "Companies":
    - "All companies" with `total` of `GET /api/company-list`;
    - "My coverage": the members of the company group named `My coverage` (`GET /api/portfolio/groups`, kind
      `companies`), grouped by sector. When no such group exists: "No coverage group yet." and a `button` `Create` that
      sends `POST /api/portfolio/groups` `{"name":"My coverage","kind":"companies","members":[]}`;
    - "Saved": every other company group.
  - Head: the scope segment (radio buttons `My coverage · <n>`, `Held · <n>`, `All companies · <n>`), a `button`
    "Filter" and nothing else. Held = the `issuers` of `GET /api/portfolio/monitor?top_n=200` (all portfolios). Default scope: My
    coverage when the group has members, else All companies.
  - Below the head a search field (`aria-label` "Search companies").
    - All companies: the field sends `GET /api/company-list?q=<text>&offset=0&limit=100` 300 ms after the last
      keystroke and matches what that endpoint matches. Scrolling to the end loads the next 100 (`offset` += 100) until
      `total`. The table renders every loaded row (no windowing).
    - My coverage and Held: the members are loaded once (Held from the monitor `issuers`; My coverage from one
      `GET /api/companies/<ref>/ledger` head per member, at most 50); search and sort run client-side on name and
      ticker; Filter runs on sector and country; no paging. Columns a source lacks show "—".
  - "Filter" opens a menu with two radio groups: Sector (the 21 NACE sections, label shown, letter sent as `nace`) and
    Country (`countries` of the last answer, sent as `country`). A chosen value is a chip "<Group>: <label> ×" in the head;
    `×` removes it.
  - Table: Company, Sector, Country, Ticker, Revenue, Capex %, R&D % (the fields of `CompanyListRow`). Ticker, Revenue, Capex % and R&D % are left out when no company of the list has a value.
- **Company page** (`#/companies/<ref>/<tab>`; `#/companies/<ref>` opens `overview`; proto `#company-rwe-*`).
  - Head: name (the page `h1`, the only place the name appears in `main#main`), ticker, sector, country.
  - Key figures (`.key-figures`, decision: key figures open the page): `Revenue`, `Capex`, `Capex %`, `R&D %` from the
    ledger head (`GET /api/companies/<ref>/ledger`), and `Rating` (latest ratified, `GET /api/ratings/by-company/<ref>`).
    Where the head has `latest_filing`, Revenue, Capex, Capex % and R&D % carry a link "Source" that opens that filing in
    the panel's `Source` tab. A figure with no value shows "—" and no link.
  - Four tabs (`role="tab"`), each a route:

  | Tab (route) | Sections (`h2`, in order) and data |
  |---|---|
  | Overview (`overview`) | `Values`: compact table of the ledger's default tab, one sparkline per row where the ledger has more than one `fy`; `Ratings`: latest ratified version per rating, link to `#/argus/ratings/<id>`; `Notes`: agent notes about the company; `Connections`: portfolio groups and portfolios that hold it, open engagements |
  | Data and documents (`data`) | `Ledger`: the ledger with today's `CompanyLedger` tabs as filter chips (each chip loads `?tab=<tab>`); `Documents`: plain line items (title, year, pages, parsed or not), an action only where needed (`Parse`, `Replace`) |
  | Transition (`transition`) | `Indicators`: the indicators of `GET /api/transition-projects/<project>/companies/<ref>/detail`, for the newest project of `GET /api/transition-projects` whose detail call answers 200, grouped under one `h3` per pillar; columns Indicator, Value, Walk/talk, Score, Source (a value the answer lacks shows "—"); a row click opens its source page in `Source`. `Sector barriers`: one row per entry of `criteria` of `GET /api/transition-projects/<project>/barriers/matrix` whose `sector` equals the sector the project's company detail names for the company (none: "No sector barriers for this sector."); columns Criterion, Pillar (`category`), one column per entry of `regions` with that cell's rating from `cells`, Status. No project: "No transition assessment yet." |
  | Stewardship (`stewardship`) | `Issuer360Dossier` for the company (data from `GET /api/stewardship/issuers/<uuid>/warroom` as today) without its name `h2`; its section titles become `h2`s, in the dossier's order on `main`; plus a link `Open in Proxy Desk` |

### Slice 4: Portfolios and the portfolio page

- **Portfolios** (`#/portfolios`; proto `#portfolios`). Data: `GET /api/portfolio/portfolios` (`portfolio_id`, `name`,
  `tags`); Strategy is the value of a `mandate:` tag, Client the value of a `client:` tag ("—" when absent).
  - Head: the scope segment (radio buttons `My portfolios · <n>`, `My team · <n>`, `All portfolios · <n>`: the
    portfolio groups named `My portfolios` and `My team` from `GET /api/portfolio/groups`, kind `portfolios`, a missing
    group counting 0; and all portfolios), a `button` "Filter", a `select` "Group by" (None, Strategy, Client, My groups),
    and nothing else. Default scope: All portfolios.
  - Below the head a search field (`aria-label` "Search portfolios") filters by name; a `button` "Show portfolios"
    (`▾`) opens an inline scroll list of the matches, each row with a `button` "Add".
  - Below it the **New group** drop zone (`role="region"`, named "New group"): drag a row of the scroll list or of the
    table onto it, or press `Add`. It lists the added portfolios, a textbox "Group name" and a `button` "Save group",
    which sends `POST /api/portfolio/groups` `{"name":<name>,"kind":"portfolios","members":[<portfolio_ids>]}` and
    empties the zone.
  - Saved groups show under Group by › My groups and in the list pane under `Saved groups` (one link each, to
    `#/portfolios?group=<group_id>`).
  - "Filter" opens a menu with radio groups Strategy and Client; chips as on Companies.
  - Table: Portfolio, Strategy, Client, Alerts (count of `GET /api/portfolio/monitoring/alerts` for the portfolio).
- **Portfolio page** (`#/portfolios/<id>/<tab>`; `#/portfolios/<id>` opens `holdings`). Data:
  `GET /api/portfolio/monitor?portfolio_id=<id>&top_n=200`. Head: name, then key figures from its `kpis`. Three tabs:
  - Holdings (`holdings`): `h2` `Holdings`, the `issuers` table; a row click opens `#/companies/<ref>/overview`.
  - Exposure and climate (`climate`): `h2`s `By sector`, `By region` (`by_sector`, `by_region`), `Charts` (`charts`).
  - Engagement and alerts (`engagement`): `h2`s `Programme gaps` (`programme_gaps`), `Alerts` (the portfolio's alerts of
    `GET /api/portfolio/monitoring/alerts`).

### Slice 5: Argus View, runs, run page, run history, inspector, Argus Review

- **Argus View** (`#/argus`; proto `#runs`).
  - The list pane `h2` "Argus View" lists the runs of `GET /api/runs`, running first, then newest first, each with a
    horizontal `DotStepper` of its stages.
  - The page: a dense runs table (Run, Type, Status, Progress, Started).
  - On open the panel shows tab `Run` for the first running run, or the newest run when none runs: its id, stages
    (`DotStepper`), scope, progress, what needs you, cost ("—" when absent), time. For a failed run: `Retry` (sends
    today's resume call, `POST /api/runs/<run>/resume`) and `Skip`.
  - Clicking a run row shows it in the panel.
  - **Start extraction** appears exactly once on the page and list pane: as the head button (`#/argus/new`).
- **Start extraction flow** (`#/argus/new`; proto `#flow-extract-1`). Same endpoints as today's flow.
  - The list pane is a vertical `DotStepper`: `Companies and documents`, `Profile`, `Check`, then the after-steps
    `Runs`, `Review`, `Results` (greyed until the run starts).
  - Companies and documents is one step: counts (found / stored / missing / candidate), plain line items per company,
    an action only where needed, bulk upload with a proposed file-to-company mapping.
  - The panel `Setup` tab: every setting as a `select`, in five groups (`h3`): Scope, Documents, Extraction,
    Verification, Output; then `What will happen`; then a `button` "Start".
  - `Start` starts the run as today and opens `#/argus/run/<run>`.
- **Run page** (`#/argus/run/<run>`, no list pane; proto `#run-r41-progress`). Data: `GET /api/runs/<run>/progress` and
  `GET /api/extraction/runs/<run>/results` (today's Monitor and Results reads). Top to bottom:
  1. Overall progress: "<done> of <total> values" and the percentage, where <total> = companies × fields and <done> =
     values that are not null, both counted from `GET /api/extraction/runs/<run>/results`, then a row per field with companies
     done.
  2. Filter chips: Needs review, Not found, Running.
  3. The results grid: companies × fields; a cell has value and page; a click opens the page in `Source`.
  4. `Export`.

  The grid is a plain table (decision 7). The panel `Log` tab lists every call of `GET /api/runs/<run>/calls`, with a
  filter field. A link "Walkthrough and inspector" goes to `#/argus/inspector/<run>`.
- **Run history** (`#/argus/runs`, no list pane; proto `#runhistory`). Every run of `GET /api/runs` in today's Run
  History columns; a `select` "Run type" (default `All`). A row click shows all its details in the panel `Run` tab;
  `?run=<run>` selects that row on open (`aria-selected="true"`).
- **Inspector and walkthrough** (`#/argus/inspector/<run>`, no list pane; proto `#inspect-r41`). One page, `h2`
  `Inspector` (stages per company, today's Inspector data) then `h2` `Walkthrough`: the run's model calls of
  `GET /api/runs/<run>/calls` in order, as a vertical `DotStepper` (one `li` per call: stage, company, field). A step
  click loads `GET /api/model-calls/<call_id>` and shows its `prompt` and `answer` in the panel `Step` tab. `#/argus/inspector` without a run lists runs as today.
- **Argus Review** (`#/argus/review`, no list pane; proto `#review`). Standalone. Rows: `GET /api/review/items` items of
  kind `value` or `conflict` (today's reads). One table: Company, Field, Period, Value, Conf, Verifier, Review reason.
  The panel holds the document page and evidence (`Source`) and `data-box="decision"` with `Approve`, `Override`,
  `Reject`, sending today's decision call.

### Slice 6: Theme Lab

All Theme Lab pages use today's endpoints of the pages whose job they take over (`TaxonomyLibrary`, `TaxonomyStepper`,
`ThemeBuilder`, `EmergingThemesDetector`, `ThemeDossiers`).

- **Theme Lab** (`#/rdLab`; proto `#themes`).
  - The list pane lists themes and candidates.
  - The page is one dense dashboard: `h2` `Themes` (the taxonomies of `GET /api/taxonomies`, latest version each),
    `Candidates` and `Recent signals` (the candidates of `GET /api/emerging-themes/radar`, flagged first; newest scan's
    movers).
  - Exactly one `New theme` control on the page and list pane, the head button (`#/rdLab/new`). Promoting a candidate
    and copying an existing theme are start options inside the flow's first step.
  - A theme or candidate row click shows its details, including an `svg` signal chart, in the panel `Theme` tab.
- **Theme page** (`#/themes/<id>`, `<id>` a dossier id as on `main`, data `GET /api/dossiers/<id>`; proto
  `#theme-storage-*`). `Definition` and `Value chain` show the taxonomy the dossier names, else "—" (Data gaps). One page,
  no stepper; `h2`s in order `Thesis`,
  `Definition`, `Universe`, `Value chain` (the v2 theme-graph look), `Signals`, `Notes`.
- **Theme Radar** (`#/emergingThemes`; proto `#radar`): a scatter of mentions × burst, flag/status chips, a table with a
  6-scan sparkline, from `GET /api/emerging-themes/radar`. A row click shows in the panel: an `svg` chart, news flow, the
  filings that mention it, and `Promote`, `Watch`, `Not a candidate` (today's calls).
- **New theme flow** (proto `#flow-theme-1`). `#/rdLab/new` is the Describe step (today's start of `#/taxonomy`:
  name, description, start options New / Promote a candidate / Copy a theme). Creating the draft opens
  `#/taxonomy/theme/<id>/<step>`, today's `TaxonomyStepper` with its endpoints and its step order, in the workbench
  layout. Steps, in main's order:
  - The list pane is a vertical `DotStepper` with 5 `li`: `Describe`, `Activities and value chain` (today's
    `activities` and `graph` steps), `Material topics`, `Check and send` (today's `ratify`), `Extraction schema` (today's
    `schema`, after ratification).
  - The panel `Setup` tab: checkboxes `IEA`, `IRENA`, `EU Taxonomy`, `HS`, `Theme catalog`, `Filings`, `News`
    (authoritative sources), a switch `Theme graph`, checkboxes `Core`, `Upstream`, `Downstream`, a `select` `Depth`.
    Values map onto today's request fields where they exist; the rest are kept in the draft's local state (Data gaps).
  - Activities: today's `ActivityEditorTable` columns plus In scope / Out of scope; `button` `Add activity`, and per row
    `Edit`, `Descope`, `Delete`, using today's activity calls. A row click shows the activity's sources and codes with
    their meaning in the panel `Activity` tab.
  - Material topics: "No material topics defined yet." (Data gaps).
  - Extraction schema: no builder in the flow. `Open in Schema Workbench` opens `#/definitions/extraction?theme=<id>`,
    which prefills the schema name with the theme name; there `Use this schema` links it as today's schema step does and
    returns to the flow.
- **Match companies** (`#/rdLab/match`, a run at `#/rdLab/match/<run>`; proto `#flow-match-1`). `#/rdLab/match` is
  today's `#/theme` start (its settings in the panel `Setup` tab, then `Start`); with a run it shows that run on one page.
  `h2` `Funnel`: seven stages in order `Universe`, `Pre-screen`, `Read`, `Exposure`, `Kept`, `Auto-accepted`, `Review`,
  each with a count where `GET /api/themes/runs/<run>/quality`, `/layers`, `/results` or `/review-queue` gives one, else
  "—" (Data gaps); counts refresh while the run runs. Today's calibration settings of the run sit in the panel `Setup`
  tab under the stage they act on.
- **Match review** (`#/rdLab/match/<run>/review`; proto `#matchreview`). All assessed companies of
  `GET /api/themes/runs/<run>/results` in one table. The panel shows the result per funnel stage, the evidence and
  `data-box="decision"` with `Keep` and `Drop`, each sending `POST /api/themes/runs/<run>/review` with today's body.

### Slice 7: StewardIQ and ProxyBeacon

- **StewardIQ** (`#/stewardiq`) is the cockpit (proto `#stewardship`), `h2`s in order:
  - `Upcoming votes`: meetings of `GET /api/stewardship/voting/meetings` dated today to today + 30 days;
  - `Upcoming engagements`: engagements with a next action due in the next 30 days;
  - `Statistics`: a segment `Region` / `Sector` / `Topic` and a table with engagements, votes against and financed
    emissions covered per group (Data gaps);
  - `Voting`: items voted, with management and against management this year, from
    `GET /api/stewardship/voting/votes/stats` like Voting Analytics (changed 2026-12-23: the meeting rows count only votes
    decided in the app, so imported votes were missing);
  - `Pipeline`: engagements per stage as a horizontal `DotStepper` with counts.
- The list pane `h2` "StewardIQ" has three groups (`h3`) with these links:
  - Engage: Issuer 360 `#/issuer360`, Engagements `#/engagements`, Universes `#/engagements/universes`, Drafting
    `#/stewardship/drafting`
  - Vote · ProxyBeacon: ProxyBeacon `#/proxybeacon`, Policy `#/proxybeacon/policy`, SEC lab `#/proxybeacon/lab`,
    Shadow and audit `#/proxybeacon/shadow`, What-If `#/whatif`
  - Review and report: Review Queue `#/stewardship/review`, Reporting `#/stewardship/reporting`

  (Where a ProxyBeacon sub-route on `main` is named differently, the builder uses `main`'s and notes it in the PR.)
- Each page below keeps its v2 component, data and calls, takes decision 7 and moves its detail column (for example
  `.pb-sidecol`) into the panel:

  | Route | Panel tab | Panel content |
  |---|---|---|
  | `#/proxybeacon` | Item | trace, facts, peers, `data-box="decision"` Approve/Override |
  | `#/proxybeacon/policy` | Position | guideline, live check, versions |
  | `#/proxybeacon/shadow` | Disagreement | N-PX vs provider, classification, hash audit |
  | `#/engagements` | Engagement | stage `DotStepper`, log, Log call |
  | `#/stewardship/drafting` | Draft | draft, source, `data-box="decision"` Approve/Send back |
  | `#/stewardship/reporting` | Ratify | Layer A/B line, `data-box="decision"` Ratify |
  | `#/stewardship/review` | Item | all details, `data-box="decision"` Ratify/Edit/Send back (standalone, same table style as Argus Review; rows from `GET /api/stewardship/review-queue`) |

### Slice 8: Notes & reports (the Agent page)

- `#/agent` (proto `#research-desk`).
  - A segment above the composer: `Ask`, `Research`, `Explore`, `Presentation`, `RFP answers` (`?mode=ask|research|
    explore|presentation|rfp`, default `ask`).
  - In Ask, Research and Explore, `main#main` holds the head, the message list and the composer (one `textarea`) and
    nothing else. The plan (vertical `DotStepper` in `data-box="agent"` while running), values, sources and actions are
    in the panel `Thread` tab.
- The list pane `h2` "Notes & reports" lists notes and threads, and under `Builders`: Presentations and RFP answers.
- **Presentation** (`?mode=presentation`, `&id=<id>` opens one): today's `#/reporting` (`ReportBuilder`, `/api/reports`)
  functions. The items are the `sections` of `GET /api/reports/<id>/plan`, listed on the page; a click opens one in the panel
  `Slide` tab.
- The Agent's own thread addresses (`#/agent/<plan>`, `#/agent/ask/<id>`, `#/agent/exploration/<id>`,
  `#/agent/presentation/<id>`, `#/agent/refine/…`) keep working and open in Ask, Research, Explore or Presentation mode.
- **RFP answers** (`?mode=rfp`, `&project=<id>`; without it the newest project of `GET /api/rfp/projects` opens):
  today's `#/rfp` functions.
  - A question table with status chips.
  - A question click: panel `Answer` tab (draft, source, `data-box="decision"` for the second-person approval, write
    back to the investor file) and `Library` tab (upload RFP, answer library, reference documents by priority, RFP
    list). Answers come from the library first, then reference documents by priority, as today.

### Slice 9: Design Studio and Data Hub

- **Design Studio** (`#/transitionIntel`) and **Data Hub** (`#/dataHub`) take the workbench layout. The list pane holds
  their groups as `h3` titles: Design Studio `Frameworks`, `Portfolio`, `Schemas`, `Plans and barriers`,
  `Rules and scoring` (today's `DESIGN_STUDIO_GROUPS` without its first, self-named group); Data Hub `Data` (Data
  Library, Search, Smart Search, Outputs) and `Reference` (Security Master, Feeds, Issues). Their overview is one dense
  page.
- Their inner screens take decision 7: `.scr-page .card` boxes go (`legacy-screens-linear` decision 1's follow-up).
- Clicking a schema field on `#/definitions/extraction` shows it in the panel `Field` tab with `Instruction` (its
  `extraction_instructions`), `Where to look` and `Search terms` (Data gaps: "—").
- Clicking a profile or schema anywhere shows its details in the panel.

## Data gaps (follow-ups, not built here)

| Prototype shows | Missing on `main` | Slice shows instead |
|---|---|---|
| Inbox "Ratification" of taxonomies and frameworks | no list of versions awaiting ratification across workspaces | Ratings only (kind `Rating`); taxonomy ratification stays in Theme Lab |
| Theme "Material topics" with thresholds and definitions | no field in the theme definition | "No material topics defined yet." |
| New theme Setup values without a request field (sources, graph depth) | no field | Kept in local state of the draft |
| Activity In scope / Out of scope flag (Descope) | `ActivityDefinition` has only scope descriptions | Kept in the draft's local state until the next version save |
| Theme page Definition / Value chain when the dossier names no taxonomy | no link | "—" |
| Match funnel counts for stages no theme-run endpoint counts | no count | "—" |
| Company "Since you last looked", ratings column and history in the company list | no `updated_at` on ledger values; no rating or history in `CompanyListRow` | Left out |
| Source page per key figure | the ledger head has only `latest_filing` | The filing opens, not a page |
| Portfolio Benchmark, AUM, Desk | not in `Portfolio` | Left out |
| StewardIQ financed emissions covered by region/sector/topic | aggregate endpoint | Computed client-side from portfolio climate metrics where present, else the column is left out |
| Schema field "Where to look", "Search terms"; schema-level instructions | only `extraction_instructions` per field | "—" |
| Run cost per run | cost only on some run types | "—" |

## Dependencies

| Slice | Needs on `main` first |
|---|---|
| 1 | — |
| 2–9 | 1 |

Slices 2–9 are independent of each other after slice 1 and may run in parallel. Each merges `origin/main` before its PR.

## Acceptance

Viewport 1680 × 900 (the panel docked), Marine, unless a row says otherwise. "e2e stack" is the stack as
`backend/scripts/e2e_stack.sh up` seeds it (portfolio demo, N-PX votes, voting demo). Holdout rows intercept with
`page.route` whatever that stack lacks, at the endpoints the design names. Schneeweiß is set by
`localStorage["arp.theme"]="light"` before load. Rows that depend on the date fix the clock with `page.clock` at
2026-12-14 21:00 local. No evaluator rows: the owner dropped evaluator runs for this build (2026-12-14 22:56Z).

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | e2e stack | Open `#/home` | `nav.wb-rail` is 56 px wide (±1); its `a` elements' `aria-label`s in DOM order are `ARP home`, `Home`, `Inbox`, `Companies`, `Portfolios`, `Notes & reports`, `Argus View`, `Theme Lab`, `StewardIQ`, `Design Studio`, `Data Hub`; after them `button`s named `Search`, `Theme`, `Account`, `Panel` in that order | holdout |
| AC-2 | 1 | e2e stack | Open `#/home`, then `#/argus`, then `#/issuer360`, then `#/whatif2` (no such route) | Exactly one rail link has `aria-current="page"`: `Home`, `Argus View`, `StewardIQ`; on the unknown route none has it | holdout |
| AC-3 | 1 | e2e stack | Open `#/argus` | `aside.wb-list` is 300 px wide (±1) and its first `h2` reads `Argus View`; no `.app-sidebar` element exists | holdout |
| AC-4 | 1 | e2e stack, 390 × 844 | Open `#/argus` | `nav.wb-rail`'s top is ≥ 780 px; `document.documentElement.scrollWidth` is 390 | holdout |
| AC-5 | 3 | e2e stack, 390 × 844 | Open `#/companies`, click the first link of the list pane | The list pane is hidden and a link `Back` shows; clicking `Back` shows the list pane again | holdout |
| AC-6 | 1 | e2e stack | Press Ctrl K with an empty query | The first four entries read `Start extraction`, `New theme`, `Match companies`, `New note`, linking as decision 11 says for the slices on `main` | holdout |
| AC-7 | 1 | e2e stack | Press Ctrl K, type each old name of the Old-names table | The first page result is that entry; its link is the table's "Goes to" when the row's slice is on `main` (or `—`), else its "Until then" | holdout |
| AC-8 | 1 | e2e stack, Schneeweiß | Read `getComputedStyle(document.documentElement)` on `#/home` | `--arp-line` is `#e6e8eb`, `--arp-rail` is `#fbfbfc`, `--arp-sel` is `#edf1f6` (case-insensitive, trimmed) | holdout |
| AC-9 | 1 | e2e stack, Schneeweiß | Open `#/home` | The rail's first link contains one `svg` of 40 × 12 px (±1) with a `rect` whose computed `fill` is `rgb(232, 145, 74)` | holdout |
| AC-10 | 2 | e2e stack, clock fixed; `GET /api/review/items` → 2 `sector_code` items and 1 `value` item; `GET /api/ratings` → 1 draft version; `GET /api/stewardship/review-queue` → 0 items; `GET /api/runs` → 1 failed run started yesterday, 2 running | Open `#/home` | `main#main` has `h1` `Home` and exactly one `h2`, `Running now`, right after `.hubs`; no text `Needs your decision`; the Running now table has 2 body rows and is the only `table`; one card reads `2 running` | holdout |
| AC-11 | 2 | Same as AC-10 | Read `main#main` | No element with text `My coverage`, `Themes I follow` or `My portfolios`; no `.welcome`; `.hubs` contains no `button` and 5 `a`; each of `Argus View`, `Theme Lab`, `StewardIQ`, `Design Studio`, `Data Hub` occurs exactly once in `main#main` outside `table` elements | holdout |
| AC-12 | 2 | Same as AC-10 | Click the card `Design Studio` | The address is `#/transitionIntel` | holdout |
| AC-13 | 2 | e2e stack, `GET /api/runs` → no running run | Open `#/home` | Under `Running now` the text `Nothing running.` shows and no `table` | holdout |
| AC-14 | 2 | e2e stack; review items → 2 `sector_code`, 1 `quarantined_document`, 1 `value`; ratings → 1 draft version | Open `#/inbox` | The table has 5 body rows (2 Classification, 1 Document, 1 Rating, 1 Fields for the `value` item); row 1 has `aria-selected="true"`; `aside.ctx-panel` has a `[data-box="decision"]` with buttons `Approve`, `Override`, `Reject` | holdout |
| AC-15 | 2 | Same as AC-14 | Click chip `Rating` | 1 body row, Kind `Rating`; the panel's decision box has a button `Ratify` | holdout |
| AC-16 | 2 | Same as AC-14 | Press `J` | Row 2 has `aria-selected="true"`, row 1 has not | holdout |
| AC-17 | 2 | Same as AC-14, decision endpoint intercepted | Select row 1 (`sector_code`), press `A` | Exactly one `POST /api/review/runs/<run>/items/<key>/decision` for that item, body `decision` = `approve`, `reason_code` = `confirmed` | holdout |
| AC-18 | 2 | Same as AC-17; after the POST `GET /api/review/items` answers without that item | After the `A` of AC-17, then reload | Before reload: 4 body rows, the next row has `aria-selected="true"`; after reload: 4 body rows | holdout |
| AC-19 | 2 | e2e stack | Open `#/review`, `#/review/extraction/r1`, `#/review/identity/r2`, `#/tape` | They become `#/inbox`, `#/argus/review/r1`, `#/inbox`, `#/inbox` | holdout |
| AC-20 | 2 | Same as AC-14 | Read the rail link `Inbox` | Its count reads `5` | holdout |
| AC-21 | 3 | e2e stack; `GET /api/company-list` intercepted: `total` 250, 100 rows per call; `q=RWE` → 3 rows; group `My coverage` absent | Open `#/companies`, type `RWE` in "Search companies", wait 1 s | Exactly one request with `q=RWE`; the table has 3 body rows | holdout |
| AC-22 | 3 | Same, no query | Scroll the table to its end | One request with `offset=100`; the table has 200 body rows | holdout |
| AC-23 | 3 | Same; `nace=D` → 12 rows | Press `Filter`, choose `D` (Electricity, gas, steam and air conditioning supply) in Sector | One request with `nace=D`; one chip starting `Sector:`; 12 body rows; pressing its `×` removes the chip and shows 100 body rows | holdout |
| AC-24 | 3 | e2e stack; `GET /api/portfolio/groups` → no company group | Open `#/companies` | The list pane shows `No coverage group yet.`; the scope segment reads `My coverage · 0` and `All companies` is selected | holdout |
| AC-25 | 3 | e2e stack, company `<ref>`: ledger head with `revenue` and `latest_filing`, ratings intercepted | Open `#/companies/<ref>` | The address becomes `#/companies/<ref>/overview`; the tabs are exactly `Overview`, `Data and documents`, `Transition`, `Stewardship`; `.key-figures` labels read `Revenue`, `Capex`, `Capex %`, `R&D %`, `Rating` | holdout |
| AC-26 | 3 | Same | Click the `Source` link of `Revenue` | The panel tab `Source` is selected | holdout |
| AC-27 | 3 | Same, transition project and `GET /api/stewardship/issuers/<uuid>/warroom` intercepted | Open each of the four tabs | The `h2`s in `main#main` are exactly those named in the tab's row of the slice-3 table, in order (Stewardship: the dossier's section titles on `main`, in order); the company name occurs once in `main#main`, in the `h1` | holdout |
| AC-28 | 3 | Same; `GET /api/transition-projects` → 1 project; its detail → 64 indicators in 4 pillars; barriers matrix → 3 rows for the sector | Open `#/companies/<ref>/transition`, click indicator row 1 | 4 `h3` pillar headings; 64 indicator body rows; 3 barrier body rows; after the click the panel tab `Source` is selected | holdout |
| AC-29 | 3 | e2e stack, no company group; the groups endpoint answers with the new group after the POST | Open `#/companies`, press `Create`, reload | One `POST /api/portfolio/groups` with `name` `My coverage`, `kind` `companies`, `members` `[]`; after reload the list pane no longer shows `No coverage group yet.` | holdout |
| AC-30 | 3 | e2e stack | Open `#/companies/<ref>/facts`, `#/argus/ledger/<ref>`, `#/argus/ledger` | They become `#/companies/<ref>/data`, `#/companies/<ref>/data`, `#/companies` | holdout |
| AC-31 | 4 | e2e stack (portfolio demo) | Open `#/portfolios`, press `Show portfolios`, press `Add` on rows 1 and 2, type `Pilot` in "Group name", press `Save group`, reload | One `POST /api/portfolio/groups` with `name` `Pilot`, `kind` `portfolios`, `members` the two ids; after reload `Pilot` is a link in `aside.wb-list` under `Saved groups` | holdout |
| AC-32 | 4 | e2e stack | Drag table row 1 onto the region `New group` | The region lists that portfolio's name | holdout |
| AC-33 | 4 | e2e stack | Open `#/portfolios` | The head holds the 3 scope radios, exactly one `button` (`Filter`) and one `select` (`Group by`) | holdout |
| AC-34 | 4 | e2e stack | Open `#/portfolio-monitoring` and `#/portfolio-monitoring/exposure` | Both become `#/portfolios` | holdout |
| AC-35 | 4 | e2e stack, portfolio `<id>`; `GET /api/portfolio/monitor` intercepted with 2 issuers | Open `#/portfolios/<id>`, click holdings row 1 | First the address is `#/portfolios/<id>/holdings` with tabs exactly `Holdings`, `Exposure and climate`, `Engagement and alerts` and 2 body rows; after the click it is `#/companies/<ref>/overview` for that issuer | holdout |
| AC-36 | 5 | e2e stack; `GET /api/runs` → run `rA` running, `rB` and `rC` done | Open `#/argus` | Exactly one control named `Start extraction` in `main#main` and `aside.wb-list` together; the panel tab `Run` is selected and shows `rA` | holdout |
| AC-37 | 5 | Same | Click run `rB` | The panel tab `Run` shows `rB` and contains an `ol.dot-stepper` | holdout |
| AC-38 | 5 | Same, `rC` failed, resume intercepted | Click `rC`, press `Retry` | One `POST /api/runs/rC/resume` | holdout |
| AC-39 | 5 | e2e stack | Open `#/argus/new` | `aside.wb-list` contains an `ol.dot-stepper` of 6 `li` starting `Companies and documents`, `Profile`, `Check`, `Runs`, `Review`, `Results`; the panel tab `Setup` has `h3`s `Scope`, `Documents`, `Extraction`, `Verification`, `Output`, at least 5 `select`, and a `button` `Start` | holdout |
| AC-40 | 5 | e2e stack, today's flow endpoints intercepted for 1 company with a stored document; the run start → `rN`; `GET /api/runs` answers with `rN` running afterwards | Walk the flow to `Check`, press `Start`, then open `#/argus` | The address became `#/argus/run/rN`; `#/argus` lists `rN` | holdout |
| AC-41 | 5 | e2e stack, run `rA`: `GET /api/runs/rA/progress` and `GET /api/extraction/runs/rA/results` intercepted (3 companies × 4 fields, 7 values done) | Open `#/argus/run/rA` | No `aside.wb-list`; text `7 of 12 values`; the grid has 3 body rows and 4 field columns; every grid `th` and `td` has computed `background-color` `rgba(0, 0, 0, 0)` | holdout |
| AC-42 | 5 | Same, `GET /api/runs/rA/calls` → 5 calls | Open the panel tab `Log` | It lists 5 entries | holdout |
| AC-43 | 5 | e2e stack | Open `#/argus/monitor/rA`, `#/argus/monitor`, `#/history`, `#/history/rA`, `#/argus/walkthrough/rA` | They become `#/argus/run/rA`, `#/argus`, `#/argus/runs`, `#/argus/runs?run=rA`, `#/argus/inspector/rA` | holdout |
| AC-44 | 5 | e2e stack, `GET /api/runs` → 14 runs incl. `rA` | Open `#/argus/runs?run=rA` | The `Run type` select reads `All`; the table has 14 body rows; row `rA` has `aria-selected="true"` and the panel tab `Run` shows `rA` | holdout |
| AC-45 | 5 | e2e stack, `GET /api/runs/rA/calls` → 4 calls, `GET /api/model-calls/<id>` → prompt `P2`, answer `{"v":2}` for call 2 | Open `#/argus/inspector/rA`, click walkthrough step 2 | `h2`s `Inspector` then `Walkthrough`; the walkthrough is an `ol.dot-stepper` of 4 `li`; the panel tab `Step` shows `P2` and `"v": 2` (or `"v":2`) | holdout |
| AC-46 | 5 | e2e stack, review items → 3 `value` items | Open `#/argus/review` | No `aside.wb-list`; table headers `Company`, `Field`, `Period`, `Value`, `Conf`, `Verifier`, `Review reason`; 3 body rows; the panel has `[data-box="decision"]` with `Approve`, `Override`, `Reject` | holdout |
| AC-47 | 5 | Same, decision intercepted | Select row 1, press `Approve`, reload with the item answered as decided | One decision `POST` for that item; after reload the table has 2 body rows | holdout |
| AC-48 | 6 | e2e stack, `GET /api/taxonomies` → 2 themes, `GET /api/emerging-themes/radar` → 1 candidate | Open `#/rdLab`, click theme row 1 | Exactly one control named `New theme` in `main#main` and `aside.wb-list`; the panel tab `Theme` is selected and contains an `svg` | holdout |
| AC-49 | 6 | e2e stack, `GET /api/dossiers/<id>` intercepted | Open `#/themes/<id>` | `h2`s in order `Thesis`, `Definition`, `Universe`, `Value chain`, `Signals`, `Notes`; no `ol.dot-stepper` in `main#main` | holdout |
| AC-50 | 6 | e2e stack, draft taxonomy `<id>` intercepted | Open `#/taxonomy/theme/<id>/activities` | `aside.wb-list` has an `ol.dot-stepper` of 5 `li` whose texts start `Describe`, `Activities and value chain`, `Material topics`, `Check and send`, `Extraction schema`; the panel tab `Setup` has checkboxes `IEA`, `IRENA`, `EU Taxonomy`, `HS`, `Theme catalog`, `Filings`, `News` | holdout |
| AC-51 | 6 | Same, 3 activities | Press `Add activity`, then `Descope` on row 1 | 4 body rows; row 1 shows `Out of scope` | holdout |
| AC-52 | 6 | Same, open `#/taxonomy/theme/<id>/schema` with the version ratified | Press `Open in Schema Workbench` | The address is `#/definitions/extraction?theme=<id>` and the schema name field reads the theme's name | holdout |
| AC-53 | 6 | e2e stack | Open `#/rdLab/new` | The list pane's `ol.dot-stepper` has `Describe` as current step (`aria-current="step"`); `main#main` has the start options `New`, `Promote a candidate`, `Copy a theme` | holdout |
| AC-54 | 6 | e2e stack, theme run `rM`: quality, layers, results, review-queue intercepted | Open `#/rdLab/match/rM` | `h2` `Funnel` with seven stages in order `Universe`, `Pre-screen`, `Read`, `Exposure`, `Kept`, `Auto-accepted`, `Review`, each followed by a number or `—`; `Kept` reads the count of results | holdout |
| AC-55 | 6 | Same, results → 5 companies; `POST /api/themes/runs/rM/review` intercepted | Open `#/rdLab/match/rM/review`, click row 1, press `Keep` | 5 body rows; the panel has `[data-box="decision"]` with `Keep`, `Drop`; exactly one `POST /api/themes/runs/rM/review` | holdout |
| AC-56 | 6 | e2e stack | Open `#/taxonomy`, `#/taxonomy/theme/x`, `#/theme`, `#/theme/rM` | They become `#/rdLab/new`, stay `#/taxonomy/theme/x`, become `#/rdLab/match`, `#/rdLab/match/rM/review` | holdout |
| AC-57 | 6 | e2e stack, `GET /api/emerging-themes/radar` → 3 candidates | Open `#/emergingThemes`, click row 1 | The panel contains an `svg` and buttons `Promote`, `Watch`, `Not a candidate` | holdout |
| AC-58 | 7 | e2e stack (voting demo), clock fixed | Open `#/stewardiq` | `h2`s in order `Upcoming votes`, `Upcoming engagements`, `Statistics`, `Voting`, `Pipeline`; the Statistics segment has `Region`, `Sector`, `Topic` | holdout |
| AC-59 | 7 | Same | Open `#/stewardiq` | `aside.wb-list` has `h3`s `Engage`, `Vote · ProxyBeacon`, `Review and report` in order | holdout |
| AC-60 | 7 | Same | Open `#/proxybeacon`, click item row 1 | The panel tab `Item` is selected and has `[data-box="decision"]`; `main#main` has no `.pb-sidecol`; `main#main`'s right edge ≤ the panel's left edge + 1 | holdout |
| AC-61 | 7 | e2e stack (voting demo); where the stack has no rows, the endpoint the page's component reads on `main` intercepted with 2 rows | Open each route of the slice-7 table, click the first row of its main table | The panel tab with the table's name is selected | holdout |
| AC-62 | 8 | e2e stack | Open `#/agent` | A segment with `Ask`, `Research`, `Explore`, `Presentation`, `RFP answers`, `Ask` selected; `main#main` has exactly one `textarea` and no `h2`; the panel has a tab `Thread` | holdout |
| AC-63 | 8 | e2e stack | Open `#/rfp`, `#/rfp/7`, `#/reporting`, `#/reporting/p1`, `#/agent/ask/a1` | They become `#/agent?mode=rfp`, `#/agent?mode=rfp&project=7`, `#/agent?mode=presentation`, `#/agent?mode=presentation&id=p1`; the last stays and shows `Ask` selected | holdout |
| AC-64 | 8 | e2e stack, `GET /api/rfp/projects` → project 7, `GET /api/rfp/projects/7` → 3 questions | Open `#/agent?mode=rfp`, click question 1 | The panel has tabs `Answer` and `Library`; `Answer` has a `[data-box="decision"]` | holdout |
| AC-65 | 8 | e2e stack, report `p1` with 4 `sections` intercepted at `GET /api/reports/p1/plan` | Open `#/agent?mode=presentation&id=p1`, click item 2 | 4 items listed in `main#main`; the panel tab `Slide` is selected | holdout |
| AC-66 | 9 | e2e stack | Open `#/transitionIntel` and `#/dataHub` | `aside.wb-list` `h3`s: `Frameworks`, `Portfolio`, `Schemas`, `Plans and barriers`, `Rules and scoring`; and `Data`, `Reference`; no `.scr-page .card` in `main#main` | holdout |
| AC-67 | 9 | e2e stack, a schema intercepted with a field whose `extraction_instructions` is `Read the capex table` | Open `#/definitions/extraction`, click that field | The panel tab `Field` shows `Instruction` `Read the capex table`, `Where to look` `—`, `Search terms` `—` | holdout |
| AC-68 | all | e2e stack; the fixture ids of the rows above | Open the routes of the rows of every slice on `main` plus the PR's own slice | No `progress` and no `.bar` element in `main#main` or `aside.ctx-panel` | holdout |
| AC-69 | all | Same | Open the same routes | No `pageerror` event | holdout |
| AC-70 | all | e2e stack | Open `#/<id>` for every `RETIRED` and `MOVED` key of `lib/nav.ts` on the PR's head | Each lands on a page with an `h1` in `main#main` and no `pageerror` | holdout |
| AC-71 | 2 | Same as AC-15, ratify intercepted | Press `Ratify` | Exactly one `POST /api/ratings/<id>/versions/<v>/ratify` | holdout |
| AC-72 | 2 | Same as AC-17 | Select row 1, press `R` | Exactly one decision `POST` with body `decision` = `reject` | holdout |
| AC-73 | 1 | e2e stack | Open `#/home` at 1680 × 900 | `aside.ctx-panel` is docked: `main#main`'s right edge ≤ the panel's left edge + 1 | holdout |
| AC-74 | 1 | e2e stack | Open `#/home`, select the panel tab `Ask`, type `hello`, press Enter | One request to the Ask endpoint `main` uses today (the `context-panel` Ask row's request) | holdout |
| AC-75 | 1 | e2e stack | Press the rail `Theme` button | From Marine, `document.documentElement.dataset.theme` becomes `light` and `localStorage["arp.theme"]` is `light`; a second press makes `dataset.theme` not `light` | holdout |

Must not change: the panel docks from 1600 px (AC-73); the Ask tab still sends (AC-74); old addresses still land
(AC-70); the theme switch still works (AC-75).

### Earlier rows this spec supersedes

The holdout repo is not visible to builders, so the test-writer finds and retires, in the same holdout PR as these rows,
every earlier row that reads what this spec removes: the `AppSidebar`, sidebar collapse, `StatusLine` and Home rows of
`app-layout-linear`, `landing-linear` and `app-a1b-layout`; the `Agent`/`Runs` sidebar rows of `legacy-screens-linear`
slice 3; the Home workspace-card rows; and the routes this spec redirects (`#/review`, `#/history`,
`#/argus/monitor/<run>`, `#/portfolio-monitoring`, `#/taxonomy`, `#/theme`, `#/reporting`, `#/rfp`). It lists them in
its PR.
