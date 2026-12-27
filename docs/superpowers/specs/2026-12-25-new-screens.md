# New layouts for the old screens, and nine screens fewer

Status: Approved 25 Dec 2026 under the owner's standing approval for specs and merges (22 and 23 Dec); the owner decided the screens one by one in the prototype
Slug: `new-screens`
Risk: `risk:normal`, all slices. No database change and no change to stored data.
Size: `L`, ten slices, one PR each. Each PR says `Spec: new-screens` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/D9j5mBsECVcRriRaEzbZ7o (every screen can be clicked; `Heute neben neu` shows both). One picture per screen: `docs/superpowers/specs/assets/new-screens/<id>.webp`.

## Summary

The prototype has 32 entries: 24 screens in a new layout, 6 places that take over functions of removed screens, and 2 icons.
The 24 screens still look and read like the old app: bare tables, field codes, browser controls. They get the layout of the prototype the owner went through screen by screen.
Nine more screens have a newer successor. They go away, and what only they could do moves to the successor in the same slice, with one exception that ends (rule 2).
The icons and a visible handle on the edge of the panes complete it. For analysts and portfolio managers the functions stay the same; the screens become easier to read.

## Decided by the owner (25 Dec 2026)

| # | Topic | Decision |
|---|---|---|
| 1 | Go away | Issuer 360, Drafting, Reporting (Layer A and B), the old voting policy pages, Policies & Pathways, Evidence & Action-Barriers, the start page of Design Studio, Argus Documents, Refine a document |
| 2 | Stays as it is | Reference Library |
| 3 | New layout | all 32 entries of the prototype: 30 as shown, 2 with a change (4 and 5) |
| 4 | Check | the companies can be hundreds: they stand in a scroll window with a search |
| 5 | Review | the side panel stays exactly as it is today, with the view into the original document; nothing in it is derived. Everything else as in the prototype |
| 6 | Pane edges | a small handle on the line shows that the width can be changed |
| 7 | Thematic universes and results of Theme Lab | they can be saved (25 Dec, 21:12, replaces the earlier choice to drop Thematic universes): the page Thematic universes stays, and the step Results gets `Save or send` (slice 10) |

## Rules for every slice

1. **What the prototype fixes.** Layout, order, wording of heads, buttons and empty pages. This spec wins over the prototype, and `DESIGN.md` (as the `shadcn-look` slices change it) wins over both for buttons, fields, table heads, menus, windows, the title bar and corners. Texts in the prototype that start with `Prototype:`, `New here:` or `Example` are notes to the owner and are not built.
2. **No function is lost.** Every action, link, filter, keyboard key, locked state and error message a screen has today is still there afterwards, also where the prototype does not show it; what does not fit the first view goes into the panel, a `More` menu or a fold. The PR lists today's functions of each screen with their new place. One thing ends with its page: the head links from one old page to another.
3. **Real data only.** Numbers in the prototype are examples. Screens use the endpoints they use today. New endpoints or parameters are only those named here. A value that is not stored shows `—`; nothing is calculated or worded that no endpoint gives.
4. **Shared parts first.** `EmptyCard`, `components/workbench/Fold`, `StepTabs`, `FilterButton`, `useListSearch`, `.scroll-box`, `.scroll-page`, `.page-sub`, `PanelHost` and, once `shadcn-look` has built them, the parts in `components/ui` are used where they fit. The prototype's own CSS is not copied.
5. **Long lists** follow the Shell rule of `DESIGN.md`: a window that scrolls, a search from 10 rows on.
6. **Words instead of codes.** No field code (`tp_a_headline_2`), environment name, raw enum value or parser name in the first view. Where a specialist needs one it stands in a fold or a tooltip.
7. **Phone.** At 390 px every screen works with touch and nothing runs over the edge; tables use the existing `phone-rows`.
8. **Old addresses** keep working. A removed screen's address redirects in `lib/nav.ts` (`redirectHash`), and no link, menu entry, palette entry or process step in the app points to a removed address.
9. A removed page takes its styles, helpers, tests of its own look and `processes.ts` entries with it. Endpoints stay, also when no screen uses them any more. A PR that removes pages retires the hidden rows listed under `Supersedes` for its slice.

## Slices

Order, agreed with the `shadcn-look` thread: 1 can start at once. Slice 2 comes as two PRs: Check and Progress (AC-9 to AC-13, AC-56) at once, Companies (AC-7, AC-8) when slice 3 of `shadcn-look` is on `main`, because that slice changes the company picker. 3 to 9 start when that slice is on `main` (new lists, sort heads, switches); 6 and 8 also wait for its slice 4 (path in the title bar of the same pages). Otherwise the slices do not depend on each other. Two slices that touch the same file merge one after the other.

### 1. Handle and icons

- `PaneGrip` shows a handle in the middle of its line, always visible on the computer: 12 x 24 px, 1px `--arp-segLine` edge, 4px corners, fill `--arp-rail`, six dots (two columns) in `--arp-ink2`. The edge becomes `--arp-run` on hover, focus and drag. It stands on all three grips (sidebar, workspace pane, right panel). The catch area grows to 12px at the handle only. Nothing else about the grip changes: drag, double click for the default width, arrow keys, `Home`, `End`, limits. Under 760px it is hidden as today.
- The head of the workspace pane shows the icon of the workspace (`LineIcon`, 16px, as in the sidebar) in place of the 7px blue square, in all five workspaces and in the lists of Companies, Portfolios and Agent ARP, where those have a head. `DESIGN.md`, Page Bar Rule: `7px square` becomes `the workspace's icon, 16px`.
- `Agent ARP` gets a speech bubble in `lineIcons.ts` (picture `i-agent-new.webp`) in place of the page with lines.

### 2. Argus: Companies, Check, Progress

- **Companies** (`#/argus/new`, `#/argus/<flow>/1`; prototype `comp`). One switch `Search`, `Portfolio or index`, `Upload`, `Earlier extraction` replaces the four ways under each other. At the right `In this extraction`: count, the chosen companies in a scroll window with a search from 10 rows on, each with a remove button. The upload states its columns in words (`CSV or JSON with the company name. ISIN, LEI or ticker help to match it.`). Below it stay, with today's behaviour and texts, the check of the matched companies (correct a row, `Confirm the companies`) and then the documents (find, drop files, assign, keep or remove, reporting year). `Continue to extraction profile` keeps its three locks and their texts: `Add a company first`, `Confirm the companies first`, `Keep at least one document first`.
- **Check** (prototype `check`). Left the companies: head with the count and, when some have none, `<n> without a report yet`; a search over company and sector; the switch `All` / `No report yet` when some have none; a scroll window (`.scroll-box`, at most 480px high) with company, sector, report (`On file` when a document is kept, else `None`) and a remove button; `Change list` opens Companies. `Skip` and `Run again` of a company stay in the row's menu. Right two cards: `What to extract` (schema, number of fields, version, settings; `Change`, `Remove`) and `Cost` (the limit, editable as today; the cost of the last run of this schema if there is one). Below, closed, `All settings` in words. `Start` keeps every lock of today's `FlowCheck` and names the reasons as today (`Something is still missing: …`). Companies without a kept document are not read, as today; the line beside `Start` says so.
- **Many companies.** With 1,300 companies the lists of Companies and Check hold at most 200 rows in the page; more load when the list is scrolled to its end. The search covers all of them.
- **Progress** (`#/argus/glasbox/<run>`; prototype `progress`). The view `Overview` comes first: five steps, each with a bar and `<done> of <all> companies` (`done` counts the states done and skipped); below one row per company in a scroll window with a state per step and the number of fields; the log in a fold. Today's views `Flow` and `Matrix` stay behind the same switch. `Stop run` while it runs, `Restart run` where it is offered today, `Continue to review` when it is done.

### 3. Argus: Review and Open reviews

- `ArgusReview` keeps its three uses (a run, `Open reviews`, a project) and all its keys (arrow keys, J, K, A, C, R, E and every other key `ArgusReview` handles).
- **The list.** The first line says `<n> values need a decision`. One chip per reason with its count replaces the column `Reason`: the reasons are the sentences the app shows today (`reviewRows.ts`), grouped by equal text; `All` comes first, then by count. `Verifier disagrees` and `Failed`, pills today, stay as chips with their count; the pill `Needs you` stays beside `All`. One chip is active at a time. The rows are grouped by company and, for list fields, by the object's name (`Annual incentive · Nucor Corp`), with the columns `Value of`, `Reads`, `Year`. Confidence and verifier leave the list; they stand in the tab `Checks`.
- **Several at once.** Each row the person may approve has a checkbox. With one or more ticked, `Approve <n> selected` stands in the first line. For each ticked value, one after the other in the order of the list, ARP reads its context (for the `context_etag`) and sends the approval, both through the calls of today's `Approve` (`useItemDecision`). Only values on which `Approve` is offered today have a checkbox; held documents, conflicts and other items keep their own controls. Values that fail stay in the list, ticked, with `<k> of <n> could not be approved` and the reason; the others leave it. In dev mode an approval is final and the row leaves. With sign-in the first approval leaves the row in the list, as today, with `Waiting for a second reviewer` and without a checkbox for that person.
- **The panel does not change**: `ItemPanel`, `PdfPageView`, the tabs `Source`, `Checks`, `Trace`, `Passage` and `Full PDF`, zoom, page arrows, thumbnails, passages, note, `Approve`, `Override`, `Reject` and the foot stay as they are, in look, order and wording. No sentence that ARP words itself is added to it.

### 4. Argus: Results of lists, Inspector, Research Desk

- **Results** of a schema with list objects (prototype `results`): one row per object (a pay component, a measure), the fields as columns, one tab per kind of object, a switch per company. A row opens the panel with all fields of the object, the quote and the page of the picked field, and `Open in review`. The first company is chosen, so the table is never empty at the start. Results of a schema without lists stay as they are.
- **Inspector** (prototype `inspector`): four figures (questions, cost, tokens, failed), chips for the step (`Reads values`, `Checks values`, `Decides`) and the company, one low row per call. Model, tokens, cost, time, the question and the answer of a call open in the panel. Every tab and view of today's Inspector stays reachable.
- **Research Desk** (prototype `desk`): built like Agent ARP. The examples fill the field and do not send. The panel lists what the desk reads.

### 5. StewardIQ

- **Review Queue** (`queue`): whole sentences in place of narrow columns, one chip per kind that `KIND_LABELS` and the triage labels of `review.ts` give, the decision in the panel with today's buttons (`VERBS`), reasons and links. After a decision the next entry opens.
- **What-If Simulator** (`whatif`, `#/whatif`): left the limits with the value in force, right the recommendations that change, at once after a limit moved (300ms after the last move). `Back to the limits in force` resets.
- **Outlook & Tracker** (`tracker`): three cards with the state of Outlook, Aladdin and reminders; the matched meetings; server settings in a closed fold, without values.
- **Case study** (`casestudy`): reads like a text, one `Edit`, and in the panel what is missing before the release.
- **Prepare** a conversation (`prepare`): left goal, stage, promises, questions; right holdings and the company's plan.
- **Empty pages** (`empty`, `letters`, `release`, `present`): each says what will stand here and has one next step. The picture `empty.webp` shows the first (`#/stewardiq/settings`, tab `Team`); the others are `#/engagements/letters` and `/closed`, `#/release`, and Presentations in Agent ARP. A button stands only where the app has that function today.

### 6. Design Studio, without its start page, Policies & Pathways and Evidence

- **Start page.** The sidebar entry `Design Studio` opens Schema Workbench. Its table of taxonomies becomes a second list `Taxonomies` in the pane of Schema Workbench (name, activities, version and status, link as today). Open decisions stand in the Inbox and running work with `Resume` in Run history, where both already are.
- **Plan Assessments** (`plans`): one row per company with two points on a line from 0 to 100 % (`Does (walk)`, `Says (talk)`), sorted by the largest gap or by name. Everything a row opens today it opens afterwards.
- **One company** (`assessment`): five tabs, `?tab=`: `overview` (today's Walk / Talk), `questions` (today's Coverage & Extraction, one row per question, with the switch `Answered only`), `money` (Capex & Pathway), `redlines`, `actions` (Actions × Tech Barriers, plus the table of Evidence & Action-Barriers Section A: each lever against its three barriers, capex, verdict, share of abatement). The old ids open the new tab: `walk-talk` → `overview`, `coverage` → `questions`, `capex` → `money`. A question opens in the panel: the answer, how it is judged, the review state, the rule check, and the quote with its page, from `GET .../companies/{ref}/evidence-audit`.
- **Transition Barriers** (`barriers`, `#/transitionBarrier`): ratings in words (`High`, `Moderate`, `Low`), one bar per region, the table grouped by sector, the filter by pillar, the count of stale ratings and `Source refresh` in a fold. The page reads the project's matrix (`workbench.matrix()`, the one Policies & Pathways shows today: the shipped ratings with the approved changes on top), so that table, bars and panel all show an approved rating. A condition opens in the panel (`?condition=<code>`): each region's rating with reason, figure, source, history and, when a change is proposed, the proposal with `Approve` for an approver (`ratifyCell`).
- **Change a rating.** `Propose new rating` in the panel opens today's workbench for one cell (`CellWorkbench`: find, upload and approve sources, draft by the agent, cited figures with the viewer, confidence, evidence, reason) unchanged in function at `#/transitionBarrier/propose/<code>/<region>`. The page `#/transitionBarrier/cell/<code>/<region>` (derivation, facts, choice between values) stays; the panel links to it as `How this rating is derived`.
- **New tab `Sector pathways`** (`pathways`, `?tab=pathways`): sector, benchmark as a bar and in %, `Approve` for an approver, and in the panel the red lines, R&D tests, delivery figures and cited sources of the sector. `Propose change` opens today's `SectorWorkbench` at `#/transitionBarrier/pathways/<sector>`.
- **Addresses:** `#/transitionIntel` → `#/transition/workbench`; `#/transition/pathways` → `#/transitionBarrier`; `#/transition/pathways/sectors` → `#/transitionBarrier?tab=pathways`; `#/transition/pathways/cell/<code>/<region>` → `#/transitionBarrier/propose/<code>/<region>`; `#/transition/pathways/sector/<sector>` → `#/transitionBarrier/pathways/<sector>`; `#/transition/evidence` → `#/transition/plans`; `#/transition/evidence/<ref>` → `#/transition/company/<ref>?tab=questions`.

### 7. Theme Lab

- **Theme Radar** (`radar`): the chart in the app's type, chips, a calm table. A point or a row opens the theme in the panel, with today's decisions and words: `Promote`, `Not a candidate`, `Disconfirm`, `Watch`, each with its reason field, and locked with today's sentence while no run has found the theme as a candidate. The prototype's `Make candidate` is not built, because ARP has no such function.
- **Drivers and one driver** (`drivers`, `driver`): kinds, regions and stages in words; the page of a driver shows the activities it moves and the companies behind them. `Drivers` keeps its place behind the button on Theme Radar.
- **Theme Builder, Companies and Activities** (`tlcomp`, `tlstep`): real lists to tick for regions and sectors; the table shows once an index or portfolio is chosen; a theme without a graph says so and offers `Build theme graph`.

### 8. Data Hub and Agent ARP, without Argus Documents and Refine

- **A document** (`doctext`): text to read. The machine-readable head of a filing is in a closed fold `File header`: everything on page 1 before the words `UNITED STATES SECURITIES AND EXCHANGE COMMISSION` (any case, first place). Without these words there is no fold and all text shows. A value at the right jumps to its passage. The passages ARP cuts the text into, shown on Argus Documents today, stand in a fold `How ARP cut the text`.
- **Load holdings** (`loadhold`): a drop area and three steps; a column ARP does not recognise is asked for. **Security Master, one company** (`smcompany`): identifiers as a table with `Correct` in the row; company and holdings as cards.
- **Standard reports** (`stdreports`): four cards to choose from, the form of the chosen report, the files created since the page was opened. **Background agents** (`agents`): two cards with a switch and a schedule, and the entry `Background agents` in the pane of Agent ARP.
- **Data Library** (`m-library`): two more filters in `FilterButton`, `Company` and `Result`. `GET /api/data-hub/library` already takes `company`; it gets `run` (a run id): documents that at least one value of the run cites (`field_observations.run_id`, `value_citations.doc_id`), values whose observation belongs to the run, results only that run, no lists and no passages; it combines with `q`, `status` and `company`; an unknown run gives 404. `Company` searches the companies on the server, `Result` lists finished runs as `<name> · <date>`. Both stand in the address (`company=<ref>`, `run=<run id>`).
- **Argus Documents goes away.** `Run results` with its CSV is the page Results of the run; `By company` is the company's page in Data Hub (documents and ledger); `Parsed documents` is the document page above.
- **Refine goes away as a screen** (menu entry, palette entry, picker). RFP answers and presentations already change their document by chat through the same turns. A deck that is not a presentation (made in the report builder) has no such place, so `Refine in Agent` on the finished report keeps opening its thread at `#/agent/refine/deck/<id>`, and decks with turns stay in the list of Agent ARP as today.
- **Addresses:** `#/argus/docs` → `#/library?kind=documents`; `#/agent/refine` → `#/agent`; `#/agent/refine/rfp/<id>` → `#/agent?mode=rfp&project=<id>`; `#/agent/refine/deck/<id>` of a presentation → `#/agent/presentation/<id>`.

### 9. StewardIQ without Issuer 360, Drafting, Reporting and the old policy pages

- **Company page, tab Stewardship** (`m-company`): the fold `Engagement Programme` becomes the card `Programmes` with label and state of each programme (from `.../warroom`), and `Stage gap briefing` downloads the same file as today (`.../brief`). The link `Open in Issuer 360` goes. The other blocks of Issuer 360 are already there: meetings and votes filed in the shareholder meetings and the timeline, commitments and objectives under `Topics`, identifiers on the company's first tab. VOICE assessments and sector barriers become two closed folds with today's content. The filter `Engaged` / `Not engaged` of the list goes to StewardIQ Companies.

- **Reports** gets two tabs (`m-reports`). `Engagement ledger` (`#/stewardiq/reports/ledger`): Layer A with the switch `For clients` / `Internal audit`, `CSV` and `PDF`. `Outcome texts` (`#/stewardiq/reports/outcomes`): Layer B with framework, options, text, style check, save, approval and the files of each run.
- **Drafting goes away.** Letters are written, checked for wording, approved and marked as sent on the engagement (`#/engagements/<id>/letter`), as today. Two things move there: the letter's `Interaction type` can be changed before approval (`updateDraft`), and the page Letters shows the count of sent letters by interaction type in a fold. An open draft of the old page is a draft of its engagement and opens there; one without an engagement opens from the Review Queue, where after the approval `Mark as sent` stands (`markDraftSent`).
- **Settings** gets, on `Data`, the switch `Companies covered` (`Synthetic sample` / `Portfolio holdings`, `setHouseUniverse`) that stood in the head of Drafting and Reporting, and the tab `Wording` (`wording`, `#/stewardiq/settings/wording`): the list of blocked phrases with versions, as `BlocklistEditor` does it today.
- **Voting Policy Engine** (`m-policy`) gets tabs in place of the menu `More`: `Rules` (today's page with `Rules` and `Criteria`), `Positions` (the guideline table with its panel: parameters, preview, save, versions, live check), `Client mandates`, `Season test` (today's `view=seasons`) and `Rule tests` (today's `view=rules`). They stand in the address as `?tab=positions|mandates|seasons|tests`, and `version` is kept. The question before unsaved changes are lost comes on every change of tab, for changes in `Rules` and in `Positions`. The comparison of policies (`?view=backtest`) stays.
- **Addresses:** `#/issuer360` → `#/stewardiq/companies`; `#/issuer360/<company>` → `#/companies/<company>/stewardship`; `#/stewardship/drafting` → `#/engagements/letters`; `#/stewardship/reporting` → `#/stewardiq/reports/ledger`; `?view=guidelines` → `?tab=positions`, `?view=seasons` → `?tab=seasons`, `?view=rules` → `?tab=tests`, `?view=whatif` → `#/whatif`, each with its `version`; `?view=guidelines&meeting=<id>` → `?tab=mandates&meeting=<id>`; `#/stewardship/mandates` and `#/stewardiq/overlay` → `#/proxybeacon/policy?tab=mandates`; `#/issuerWarRoom/<company>` and `#/stewardiq/war-room/<company>` → `#/companies/<company>/stewardship`, without a company `#/stewardiq/companies`. The older addresses in `RETIRED` and `MOVED` that pointed to removed pages go straight to the new place, in one hop; those that pointed to `#/engagements/universes` keep doing so.
- **Thematic universes stays** (`#/engagements/universes`) with all it does today: define, take the suggestions, propose, confirm, `Union` and `Intersection`. The page and its code are not touched.
- **The way to it (26 Dec):** the Engagements list has the link `Thematic universes` next to `New engagement`, and the command palette lists it. The page's title bar says `Thematic universes`, with `Engagements` above it as a link; the rest of the page is as it was.

### 10. Theme Lab: save the results

- **Results** (`tlresults`) gets the button `Save or send` as soon as the run has ratings and is no longer running, in every approval state, for everyone who may edit. It opens the existing `SendPanel` (`features/data_hub/portfolios`) with the title `Save or send`; the panel is moved to a shared place, not copied, and stays as it is in Portfolio Analytics.
- **Which companies:** three boxes `High exposure`, `Medium exposure`, `Low exposure`, each with its count, all ticked at first. Left out are companies rated `None`, companies still waiting for a decision and companies a person excluded. The filter and the search of the table do not change the choice. With nothing ticked the button is locked.
- **To:** `A saved universe` first and preselected here, then `StewardIQ programme`, `Argus extraction`, `Transition plan assessment`, as the panel has them today. The proposed name is `<theme>, version <n>`; it can be changed.
- **Button and answer:** `Save <n> companies`, for the other targets `Send <n> companies`. The panel's answer stays as today and names how many companies were left out and why. After saving a universe the link `Open in Data Library` leads to `#/library?kind=lists`.
- **What is saved** is the list of companies. The ratings, reasons and sources stay with the version of the theme, as today. A later correction of a rating does not change a saved universe. If the ratings are not approved, the panel says `These ratings are not approved yet.` and saving still works.
- **Same words as the table (26 Dec):** the boxes read `High exposure (Pure play)`, `Medium exposure (Significant)` and `Low exposure (Minor)`, from the map `EXPOSURE`; the labels still begin with `High exposure`, `Medium exposure`, `Low exposure`.
- `Export CSV` and `Send to project Themes` stay. No new endpoint: `POST /api/design-studio/universe` and `/handoff`.

## Non-goals

- Storing exposure ratings in a saved universe; updating a saved universe when its theme changes.
- Reference Library, Voting Analytics, Portfolio Analytics and every screen not named here.
- New endpoints beyond the `run` filter; removing endpoints; deleting stored universes, drafts or programmes.
- The controls that `shadcn-look` builds.
- A new way to enrol a company in a programme.

## Supersedes

Earlier acceptance rows that name an address or page this spec removes. Their hidden tests are retired or moved to the new address by the test-writer, in the slice named; a row that only passes through a redirect stays.

- Slice 6: `transition-intel-linear` AC-1, 3, 18, 27, 28, 43; `transition-intel-workbench` AC-64; `barriers-plan-pages` AC-17; `design-studio-redesign` AC-1, 9; `design-studio-part2` AC-247; `design-studio-linear` AC-14.
- Slice 8: `refine-chat-design` AC-62, 62c, 73, 73b, 73c.
- Slice 9: `stewardiq-stewardos` AC-78, 78b, 80 to 83b, 85, 100, 103b, 182 (90, 92 and 95 stay: they check Thematic universes); `stewardiq-issuer-war-room-design` AC-28, 31, 40, 41; `stewardiq-reporting-design` AC-36, 37, 54; `stewardiq-client-overlay-design` AC-41; `stewardiq-navigation-design` AC-6, 7, 16, 18, 25; `stewardship-house-universe-cache` AC-4; `one-voting-store` AC-31; `engagement-desk` AC-140, only its second address; `voice-influence` AC-51.
- Layout and navigation, checked in each of the slices 6, 8 and 9: `workbench-shell` AC-1, 3, 4, 17; `research-workbench` AC-2, 12, 66; `app-layout-linear` AC-9, 10, 30, 46; `app-a1b-layout` AC-22, 49, 75; `ui-trim-workspaces` AC-11, 24, 26b, 34f; `company-page` AC-29; `linear-a-brand` AC-19, 29.

## Acceptance

"The app" is the demo pack in the running app, 1440 x 900, light theme, unless a row says otherwise. The app runs in dev mode (one person, approver, may approve own work) unless a row says otherwise. "The pay run" is `extraction_15967dfd70e5` (Nucor, Kinder Morgan). "The transition run" is `extraction_bfd585c1f692` (10 companies, 66 open values). A row that writes starts from a freshly imported pack or undoes its change.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | `#/argus/review` with a value open in the panel | the three elements with `role="separator"` are measured | each has a `::before` of 12 x 24px that is visible without hovering | holdout |
| AC-2 | 1 | the page of AC-1 | the panel's separator is dragged 100px to the left | the panel is 100px wider | holdout |
| AC-3 | 1 | the page of AC-1, the panel's separator has the focus | Arrow Left is pressed | the panel is 16px wider | holdout |
| AC-4 | 1 | 390 x 844 | `#/argus/review` is opened | no element with `role="separator"` is visible | holdout |
| AC-5 | 1 | Argus View, Theme Lab, StewardIQ, Design Studio, Data Hub | the head of the workspace pane is read | it holds an `svg` before the name, and its `::before` has `content: none` | holdout |
| AC-6 | 1 | the sidebar and the picture `i-agent-new.webp` | the icon of `Agent ARP` is compared | a speech bubble, not a page | evaluator |
| AC-7 | 2 | `#/argus/new`, nothing chosen | the page is read | `Continue to extraction profile` is locked | holdout |
| AC-8 | 2 | `#/argus/new` | `Portfolio or index` is pressed, `MSCI Europe (public ETF holdings, 2026-11-02)` chosen and the companies confirmed; the page is reloaded | the count in `In this extraction` equals the number of companies of the stored flow (`GET` of the flow), before and after the reload | holdout |
| AC-9 | 2 | Check of a flow with more than 200 companies | the box round the companies is measured, then scrolled to its end | at most 480px high, its `scrollHeight` is larger than its `clientHeight`; it holds at most 200 rows at first and more after scrolling | holdout |
| AC-10 | 2 | Check of AC-9, whose companies include SAP | `SAP` is typed into the search | only rows whose company or sector contains `SAP` show, among them the company SAP, also when it was not among the first 200 | holdout |
| AC-11 | 2 | Check of AC-9 | the remove button of the first company is pressed and the page reloaded | the count is one lower and the company is not in the list | holdout |
| AC-12 | 2 | Check of a flow without a schema, companies confirmed | the page is read | `Start` is locked and the text contains `choose what to extract` | holdout |
| AC-13 | 2 | `#/argus/glasbox/extraction_15967dfd70e5` | it is read | five steps, each with `2 of 2 companies`, and one row each for Nucor and Kinder Morgan; `Flow` and `Matrix` can still be chosen | holdout |
| AC-14 | 3 | the review of the transition run | the chips of the reasons are read | the counts of the reason chips add up to the count of `All`, which is 66 | holdout |
| AC-15 | 3 | the review of the transition run | a reason chip is pressed | as many rows show as the chip's count says | holdout |
| AC-16 | 3 | the review of the transition run, one value open | the panel is compared with the panel of the same value on `main` before slice 3 | same tabs, buttons, texts and order; no difference in the picture except the handle of slice 1 and changes of `shadcn-look` | evaluator |
| AC-17 | 3 | a value of the transition run with a cited PDF page | `Full PDF` is pressed | the image of the cited page shows with a mark on the quote; `Next page` shows the page after it | holdout |
| AC-18 | 3 | the review of the transition run | two rows are ticked, `Approve 2 selected` is pressed and the page reloaded | both values are gone from the list, the count is 2 lower, and each has a stored decision `approve` by the signed-in person | holdout |
| AC-19 | 3 | two ticked values, the server refuses the second | `Approve 2 selected` is pressed | the first leaves the list, the second stays ticked, and `1 of 2 could not be approved` shows | unit |
| AC-20 | 3 | the review of the transition run, a row has the focus | `A` is pressed | the value is approved and the next row is open, as before | holdout |
| AC-21 | 4 | the results of the pay run | the page is opened | the table holds at least one row without a click, and there are the tabs of the kinds of objects the run has | holdout |
| AC-22 | 4 | AC-21 | the first row is pressed | the panel shows the object's name and a quote that is part of the document's text | holdout |
| AC-23 | 4 | the Inspector of the pay run | `Checks values` is pressed | only calls of the verifier show, as many as the run's stored calls of that role | holdout |
| AC-24 | 4 | `#/argus/desk` | an example is pressed | the field holds its question, and no request was sent to answer it | holdout |
| AC-25 | 5 | the Review Queue with two entries of the kind `Outreach draft` that the test created | the first is approved in the panel and the page reloaded | right after the decision the next entry is open; after the reload the first is gone and the second is there | holdout |
| AC-26 | 5 | `#/whatif` | the limit of board seats for non-executives is set to 2 | the number of changed recommendations equals the number the simulate endpoint returns for that value; no version of the policy was saved | holdout |
| AC-27 | 5 | `#/stewardiq/tracker`, Outlook not set up | the page is read | `Not connected` shows, and no name that starts with `ARP_` is visible while the fold is closed | holdout |
| AC-28 | 5 | an engagement of the pack | `Prepare meeting` is pressed | goal, stage, open promises and holdings of the engagement show | holdout |
| AC-29 | 6 | `#/transition/plans` | `Name` is pressed, then `Largest gap` | first the companies stand A to Z; then the one with the largest `Says` minus `Does` is first and companies without both values are last | holdout |
| AC-30 | 6 | the plan of BASF SE, tab `Questions` | a question with a stored quote is pressed | the panel shows the answer, the review state, the rule check, the quote and its page | holdout |
| AC-31 | 6 | an approver, `#/transitionBarrier?tab=pathways` | a change of Steel to 81 is proposed, approved and the page reloaded | Steel shows 81 % | holdout |
| AC-32 | 6 | a person who is not an approver | the page of AC-31 is opened | no button `Approve` | holdout |
| AC-33 | 6 | an approver | `#/transition/pathways/cell/PWR-T1/European%20Union` is opened, `Low` proposed with a reason, then approved in the panel of `PWR-T1` on `#/transitionBarrier`; the page is reloaded | the first address became `#/transitionBarrier/propose/PWR-T1/European%20Union`; at the end table and panel both read `Low` for the European Union (it was `High`), and the bar of the European Union counts one `Low` more | holdout |
| ~~AC-34~~ | 7 | | | retired 25 Dec 2026: `Make candidate` does not exist in ARP; replaced by AC-75 | |
| AC-75 | 7 | `#/emergingThemes`, a theme with the status `To review` | its row is pressed, a reason typed and `Not a candidate` pressed in the panel; the page is reloaded | the theme's status is `Rejected`, and the panel shows the reason | holdout |
| AC-35 | 7 | `#/drivers` | the list is read | 4 rows; no cell reads `regulation`, `policy`, `in_effect`, `in_force`, `adopted` or `proposed` in small letters | holdout |
| AC-36 | 7 | Theme Builder, `Companies`, no index chosen | the page is read; then `DAX` is chosen | first no table and `Start run` locked; then a table with the companies of DAX | holdout |
| AC-37 | 8 | `KMI_proxy_statement_2026.txt` in the library (its `doc_id` read from the library) | the page is opened | the fold `File header` is closed, and the text outside the fold starts with `UNITED STATES SECURITIES AND EXCHANGE COMMISSION` | holdout |
| AC-38 | 8 | AC-37 | a value in the panel is pressed | its quote is marked and inside the visible part of the text | holdout |
| AC-39 | 8 | `GET /api/data-hub/library?kind=documents&run=extraction_bfd585c1f692` | it is called | 200 with `documents.total` 11; with `run=extraction_f6e6399e454a` 3; with an unknown run 404 | holdout |
| AC-40 | 8 | `#/library?kind=documents` | the filter `Company` is set to RWE AG and the page reloaded | only documents of RWE AG show, and the address holds `company=` with a ref that the API resolves to RWE AG | holdout |
| AC-41 | 8 | `#/agent` | the pane is read and `Background agents` pressed | the page with the two agents opens and its entry is marked | holdout |
| AC-42 | 8 | an RFP project and one finished `rfp` turn that the test wrote to the database | `#/agent/refine/rfp/<id>` is opened | the address is `#/agent?mode=rfp&project=<id>`, and the turn's text shows | holdout |
| AC-43 | 9 | RWE, tab Stewardship | `Stage gap briefing` is pressed | a file is downloaded with the text of `GET .../issuers/<RWE>/brief` | holdout |
| AC-44 | 9 | a company with a programme | its tab Stewardship is read | the card `Programmes` shows each programme of `.../warroom` whose state is not `none` | holdout |
| AC-45 | 9 | `#/stewardiq/reports/ledger` | `CSV` is pressed for `For clients` | the file equals `GET /api/stewardship/reporting/layer-a.csv` with the client audience | holdout |
| AC-46 | 9 | `#/stewardiq/reports/outcomes` | a text is created, saved and the page reloaded | the run is in the list with its framework | holdout |
| AC-47 | 9 | an approver, `#/stewardiq/settings/wording` | a phrase `test phrase` is added, saved, activated and the page reloaded | the phrase is in the list | holdout |
| AC-48 | 9 | `#/proxybeacon/policy?tab=positions` | the table is read | 46 positions | holdout |
| AC-49 | 9 | `#/proxybeacon/policy`, tab `Rules`, a rule changed and not saved | the tab `Season test` is pressed | the question about unsaved changes comes | holdout |
| AC-50 | 9 | `#/proxybeacon/policy?tab=mandates` | a mandate is added for a portfolio and the page reloaded | it is in the list | holdout |
| AC-51 | 6 | every address in slice 6's list, with `PWR-T1`, `European Union`, `Steel` and BASF SE | it is opened | the new address stands in the address bar and its page shows, not `Not found` and not Start | holdout |
| AC-52 | 6, 8, 9 | every `href`, palette entry, `processes.ts` step and address built by a helper (`rulesPath`, `cellHref`, `agentHref`) | the test of links runs | `redirectHash` returns null for each: no link in the app relies on a redirect | unit |
| AC-53 | 2 to 9 | the screens of the slice at 1440, 1176 and 390px, both themes | each is opened and every button pressed once | no error in the console, no text over another, `document.documentElement.scrollWidth` not larger than the window | evaluator |
| AC-54 | 2 to 9 | the screens of the slice and their pictures in `assets/new-screens/` | they are compared | no difference in layout or wording that rule 1 or 2 does not explain | evaluator |
| AC-55 | 2 to 9 | the list of today's functions in the PR | each is tried in the new screen | each works at the place the list names | evaluator |
| AC-56 | 2 | Check with one company with a kept report and one without, limit set to 30, model stand-ins on | `Start` is pressed | the stored run's cost limit is 30 and its only company is the one with the report | holdout |
| AC-57 | 8 | the addresses of slice 8's list | each is opened | as AC-51 | holdout |
| AC-58 | 9 | the addresses of slice 9's list, with RWE AG where a company is needed | each is opened | as AC-51 | holdout |
| AC-59 | 3 | sign-in on, `t_approver1`, the review of the transition run | two rows are ticked and approved, the page is reloaded | both read `Waiting for a second reviewer` and have no checkbox | holdout |
| AC-60 | 3 | the state model of review items | any sequence of single and several approvals by one person with sign-in on | one person's approvals never complete a value that needs two people | unit |
| AC-61 | 6 | an approver, `#/transitionBarrier/propose/PWR-T1/European%20Union` | the page is read | the search for sources, the upload, the cited figures, and the fields for confidence, evidence and reason are there | holdout |
| AC-62 | 6 | `#/transition/company/<BASF SE>?tab=walk-talk`, then `?tab=coverage` | each is opened | `Overview`, then `Questions` is the active tab | holdout |
| AC-63 | 6 | the plan of BASF SE, tab `Actions` | it is compared with the Section A of `GET .../evidence-audit` | one row per lever of the answer | holdout |
| AC-64 | 6 | `#/transition/workbench` | `Taxonomies` is chosen | one row per taxonomy of the pack | holdout |
| AC-65 | 9 | an open letter on an engagement that the test created | it is approved in the Review Queue, marked as sent on the engagement and the page reloaded | the engagement's record holds the sent letter with its interaction type | holdout |
| AC-66 | 9 | `#/stewardiq/settings/data` | `Companies covered` is switched and the page reloaded | the other choice is active and `GET` of the house universe names it | holdout |
| AC-67 | 9 | the company page of RWE AG, tab Stewardship | it is read | no text `Issuer 360`; the folds `VOICE assessments` and `Sector barriers` are there | holdout |
| AC-68 | 9 | `#/proxybeacon/policy?tab=positions`, a parameter changed and not saved | the tab `Client mandates` is pressed | the question about unsaved changes comes | holdout |
| AC-69 | 8 | `#/feeds/load/holdings`, a CSV whose weight column is called `Gewicht (x)` | it is dropped, the column assigned to weight and the load confirmed; the page is reloaded | the portfolio holds the rows of the file with their weights | holdout |
| AC-70 | 8 | Security Master, RWE AG | the ticker is changed with `Correct` and the page reloaded | the new ticker shows | holdout |
| AC-71 | 8 | `#/agent/refine/deck/<id>` of a deck without a presentation that the test created with one turn | it is opened | its thread with the turn shows, not `Not found` | holdout |
| AC-72 | 5 | a case study of the pack | `Edit` is pressed, one sentence added, saved and the page reloaded | the sentence shows | holdout |
| AC-73 | 9 | the pack before and after slice 9 | stored universes, programmes and drafts are counted | the same numbers | holdout |
| AC-76 | 10 | a theme of the test with a finished run, companies rated High, Medium, Low and None, not approved | `Save or send` is pressed on Results | the target is `A saved universe`, the three boxes are ticked with the counts of the ratings, None is not offered, and `These ratings are not approved yet.` shows | holdout |
| AC-77 | 10 | as AC-76, all companies known to the portfolio data | `Low exposure` is unticked, a new name typed, `Save` pressed, and `#/library?kind=lists` opened and reloaded | a list with that name holds exactly the companies rated High and Medium | holdout |
| AC-78 | 10 | the universe saved in AC-77 | Companies of a new Argus extraction is opened and that universe chosen under the saved universes | exactly its companies are chosen | holdout |
| AC-79 | 10 | as AC-76, companies of the house universe | they are sent to `New programme` with a name, and `#/engagements/universes` is opened | the programme is there and its companies are proposed, not confirmed | holdout |
| AC-80 | 10 | as AC-76 | all three boxes are unticked | the button is locked | holdout |
| AC-81 | 10 | the ratings of a theme before and after AC-77 | they are compared | the same ratings, reasons and sources | holdout |
| AC-74 | 1 to 9 | `#/transition/reference` | it is compared with `main` before the slices | no difference except from `shadcn-look` and slice 1 | evaluator |

Must not change: the review panel (AC-16, AC-17), the keys of the review (AC-20), who may approve (AC-32, AC-59, AC-60), stored drafts, universes and programmes (AC-73), the page Thematic universes (`stewardiq-stewardos` AC-90, 92, 95), the ratings of a theme (AC-81), the Reference Library (AC-74), what a run does once it is started (AC-56).
