# Design Studio in the new design: no boxes, its own titles, documents and rules in the context panel

Status: Approved 2026-12-13 (self-approved after spec-critic: 9 rounds, clean; owner allows self-approval)
Slug: `design-studio-linear`
Risk: `risk:normal` for every slice (frontend only; no API, schema or migration change)
Size: `M`, three slices, one PR each. Each slice PR body has `Spec: design-studio-linear` and a `Rows:` line listing
the holdout rows of its slice and of every slice already merged on `main` when the PR is opened (the table has a
Slice column). Rows are written to hold on every later slice too.

## Summary

The design check of 2026-12-13 (project files `design-check-2026-12-13/BERICHT.md`, `main` a476d60) found every
Design Studio screen with the new head (breadcrumb `Design Studio / …`, `h1`, lead), but with framed boxes
(`.scr-page .card` and `.scr-page .table-wrap`: border, 10 px radius, shadow) around every section, a document viewer
column of its own on four detail screens, and a rule side panel of its own on Rules. `legacy-screens-linear` (PR #586)
left these boxes in place on purpose (its decision 1) for this follow-up. The owner asked for the follow-up spec
(2026-12-13 22:16 Berlin, "ja starte das").

1. **Slice 1, no boxes and the right titles.** Every Design Studio screen loses its section frames: sections are a
   title, their content and hairlines between table rows. Only three kinds of element keep a frame, each marked with
   `data-box`: the framework's `Ratify and publish` decision, the research agent while it drafts, and the two
   portfolio question fields. The audit history loses its one-sided line. Every `#/transition/*` screen gets its own
   browser-tab title and context-panel head (today both read `Plan Analysis` on all of them).
2. **Slice 2, documents in the panel.** The document viewer column (`aside.ti-viewer`, 42 % of the page) leaves the
   cell, sector, indicator and evidence screens. A cited passage opens in the context panel's `Source` tab; the page
   becomes one column.
3. **Slice 3, rules in the panel.** The Rules screen's side panel (`aside.rules-panel`) leaves the page. A rule opens
   in the context panel: its name in the head, `Ratify` and `Delete` under it, its condition, kind and four-eyes state
   in the `Checks` tab; the rule table keeps the full width.

## Basis

- Owner decisions (Berlin time): 2026-12-05 23:26 and 2026-12-06 01:15 (Schneeweiß + Marine for the whole app, cards
  only where they help); 2026-12-08 and 2026-12-09 standing design rules (boxes only for a decision, a live agent or a
  chat; never a thick bar or line on one side of a box, row or list item); 2026-12-13 09:12 (one context panel on the
  right; its tabs replace the page's own side panels); 2026-12-13 20:59 card (old screens into the new design, with a
  follow-up for Design Studio's boxes); 2026-12-13 22:16 ("ja starte das").
- Builds on `transition-intel-linear` (`ScreenHead`, `.scr-page`, `components/ScreenHead.tsx`,
  `styles/screenLinear.css`), `context-panel` (`lib/contextPanel.ts`: `useContextSelection`, `PanelSelection` with
  `title`, `detail`, `actions`, `tabs.source` / `tabs.checks`; `components/ContextPanel.tsx`), `legacy-screens-linear`
  (frame check, `data-box`, the `Close source` / `Escape` behaviour of its decision 7), `design-studio-redesign`
  (sidebar groups, Frameworks, Rules, Portfolio analytics) and `design-studio-part2`.
- Reference look: `#/transition/frameworks` (no boxes today) and the Argus Review screen (`#/argus/review`) for a page
  beside its source in the panel.

## Decisions taken (defaults; the owner can change them in a word)

1. **Scope: the Design Studio screens of the route table below.** Out of scope: `#/definitions/extraction` (an Argus
   View route that Design Studio's sidebar links, `design-studio-redesign` decision 5), the workspace overview
   `#/transitionIntel` beyond the must-not-change row, and what `design-studio-part2` slices 8 to 12 add. Those slices
   build their screens under the rules of this spec once slice 1 is on `main`. A PR's Holdout job runs one spec's rows,
   so those part-2 PRs carry the line `Holdout: full` in their body (the full suite, this spec's rows included); the
   nightly run on `main` catches the rest. The rows that must keep holding on them are AC-1, AC-2, AC-5, AC-7, AC-8,
   AC-10, AC-12, AC-14 and AC-15. AC-3, AC-4, AC-6, AC-6b and AC-9 read today's markup of the plan, scorecard and
   cell pages; when a part-2 slice replaces that markup, its PR lists them and the test-writer rewrites them for the
   new page under the same rule.
2. **Frames.** The root element of every screen of the route table carries the class `ds-page` (next to `scr-page`;
   `ti-page` is not used for scoping). Inside `.ds-page`, `.card:not([data-box])` and `.table-wrap` have no border, radius, shadow or
   own background and no horizontal padding (`padding-left` and `padding-right` `0px`, so a section's content lines
   up with the head); tables keep hairlines (`--arp-line`) between rows and their sticky head. `.metric-tile`s become a
   strip between two hairlines like `.stat-tile-grid` on `transition-intel-linear`, with the same 1 px divider between
   cells. `.scr-page .card` keeps its box on the other screens that use `.scr-page` (Theme Lab, Definitions, Issuer
   360, ProxyBeacon, Value Chain), which `legacy-screens-linear` does not cover either.
3. **What keeps a frame (closed list).** Each carries `data-box`:
   - `data-box="decision"`: the framework builder's `Ratify and publish` section (`RatifyStep`, step 6), at every state.
   - `data-box="agent"`: the research pane (`Research agent & authoritative sources`) from the press of its
     `Draft with <agent>` button until the answer or the error arrives; unframed before and after.
   - `data-box="chat"`: the element that holds the question field (`[aria-label="Question"]`) and its `Ask` button. In
     Financed emissions that is the existing `form` inside `Ask the portfolio`. On the `Ask the Portfolio` screen a new
     wrapper holds the `Question` textarea and its `.toolbar` (`Ask` and the example questions); the help text, the
     `Scoped to:` line and the answer stay outside it.
   This extends `legacy-screens-linear` decision 4's closed list by these three. `data-box` and its frame do not exist
   on `main` 93b13ca: whichever of this slice 1 and `legacy-screens-linear` slices 1 to 3 lands first adds the rule
   `.scr-page [data-box], [data-box] { border: 1px solid var(--arp-cardEdge); border-radius: 10px;
   box-shadow: var(--arp-shadow); background: var(--arp-ground); }` to `styles/screenLinear.css` (with padding as the builder needs), and the other
   reuses it.
   Everything else is unframed, including the live-rating block (`.ti-live`), the agent draft (`.proposed.ti-draft`,
   its amber `✎ Proposed` tag carries the state), the cell and benchmark forms, and the portfolio pane.
4. **No line on one side.** The audit history list loses its left line: each `.ti-history li` except the last has
   `border-bottom: 1px solid var(--arp-line)`, and none has a left, right or top border. No element inside `main#main` on these screens has a left or right border without the other
   three.
5. **Titles.** On every route of the route table the browser-tab title is `<h1 text> · ARP` and the context panel
   head (with nothing selected) reads the `h1` text, as `#/transitionBarrier` and `#/portfolio-monitoring` already do
   (today every `#/transition/*` screen reads `Plan Analysis`, and the barrier cell page `Transition Barriers`). While
   the `h1` shows a loading text (`Company`), the title shows that text too. When part 2 renames an `h1`, the title
   follows it. The Ask tab's page context stays as on `main` (`Design Studio`, kind `Workspace`). Only `ds-page` screens report their `h1` to the shell (for example a `ScreenHead` prop the Design Studio
   screens set, read by `App.tsx`); the report is cleared when the screen unmounts. Titles of every route outside the
   table stay as they are (AC-12), except `#/transition/<unknown>`, whose not-found page (also `ds-page`) reads
   `Not found · ARP`.
6. **Documents in the panel (slice 2).** `FocusLayout`'s 58/42 grid and the empty viewer (`Click a cited figure …`)
   go. Opening a cited passage, figure or approved document (every place that calls the viewer on `main`) publishes a
   selection: panel head title = the document title as the viewer heading shows it on `main`; detail `Page <n>`, the
   page shown; `Source` tab = the viewer's body as on `main` without its heading and its `Close` link: the document
   select (two or more documents), `Prev`, the `Page <n>` label (`data-testid="viewer-page"`), `Next`, `Go to page`,
   the cited passage and the document frame (no screen on `main` passes `onExtract`, so `Extract Highlighted
   Passage` is not shown and slice 2 does not add it); at its end a
   `Close source` button. Opening a source opens the panel on `Source` (below 1600 px as the overlay, `context-panel`
   decision 2). `Close source` and `Escape` (focus on the page, not in a field) clear the selection, so the panel has
   `Ask` only. `Escape` clears it when focus is anywhere outside `input`, `select` and `textarea`, on the page or in
   the panel. Below 1600 px one `Escape` closes the overlay and clears the source with it. This is
   `legacy-screens-linear` decision 7, widened from "focus on the page" to "page or panel" for every screen that uses
   it; whichever slice lands first builds the shared handler so, and the other reuses it (or widens it if it lands
   second). Closing the panel by its `Close panel` button or `Ctrl+Alt+B` keeps the selection: `Open panel` reopens
   it on the tab chosen last (`Source` unless the person picked `Ask`). The page shown (after `Prev`, `Next`, `Go to page` or another document) survives switching to `Ask`
   and back; the head detail always names the page the tab shows. Both additions to the panel (opening it on a tab,
   clearing on `Escape`) are opt-in per selection (opening through `PanelShowContext`, clearing for example through
   `PanelSelection.clearOnEscape`); selections published without them (Argus Ledger, Argus Review, `#/argus`,
   Needs you) behave exactly as on `main`, including `context-panel` decision 6.
7. **Rules in the panel (slice 3).** Clicking a rule row selects it (`aria-selected="true"`, as on `main`) and
   publishes: head title = the rule's name; detail `Alert rule` or `Screen rule`; head actions = the buttons the side
   panel shows on `main` for this viewer (`Ratify` for an approver who is not the author of a draft, `Delete` for an
   analyst or approver on a draft); `Checks` tab = the side panel's facts as on `main` (`Condition`, `Kind`,
   `Author <user_id>`, `Ratified by <user_id>`, the link `Edit in Alerts` for an alert rule), the error line after a
   failed action, and at its end a `Close rule` button. `Checks` is the tab because a rule's content here is its
   four-eyes state. `Close rule`, `Escape` (as decision 6) and a successful `Delete` clear the selection and the row's
   `aria-selected`; a successful `Ratify` keeps the rule open with its new state. Closing the panel by `Close panel` or
   `Ctrl+Alt+B` keeps the selection; clicking the selected row again reopens the panel on `Checks`; `Open panel` reopens it on the tab chosen last.
   Clicking any rule row opens the panel on `Checks`, whatever tab was chosen before and whether the panel was open
   or closed; on this screen that replaces `context-panel` decision 6 (a new selection keeps the chosen tab and does
   not open a closed panel). The table keeps the full width.
8. **Old addresses and behaviour stay.** Every route, button, form, API call and four-eyes rule of these screens
   stays; only frames, the two side columns, the history line and the titles change.

## Route table

The routes the frame rule covers. "e2e stack" is the stack as `backend/scripts/e2e_stack.sh up` seeds it (portfolio
demo, N-PX votes, voting demo; the bundled `climate_transition` project with its criteria, cells, pathways and
indicators; no demo pack). Holdout rows intercept with `page.route` whatever that stack lacks.

| # | Route | `h1` on `main` 93b13ca | State the rows use |
|---|---|---|---|
| R1 | `#/transition/frameworks` | `Frameworks` | as served |
| R2 | `#/transition/frameworks/new` | `New framework` | as served (step 1, `Theme`) |
| R3 | `#/portfolio-monitoring/analytics` | `Portfolio analytics` | as served |
| R4 | `#/portfolio-monitoring/emissions` | `Portfolio analytics` | as served (portfolio demo holdings) |
| R5 | `#/portfolio-monitoring/monitoring` | `Portfolio analytics` | as served |
| R6 | `#/portfolio-monitoring/profiles` | `Portfolio analytics` | the first issuer chosen |
| R7 | `#/portfolio-monitoring/ask` | `Portfolio analytics` | as served |
| R8 | `#/portfolio-monitoring/holdings` | `Portfolio analytics` | as served |
| R9 | `#/transition/schemas` | `Extraction Schemas` | the first field picked |
| R10 | `#/transition/indicators` | `Plan Indicators` | as served |
| R11 | `#/transition/indicators/<id>` | the indicator id | the first indicator of the list |
| R12 | `#/transition/plans` | `Plan Analysis` | `GET /api/transition-projects/climate_transition/analysis` intercepted with two companies |
| R13 | `#/transition/company/<ref>` | the company name | the first R12 company, its detail intercepted |
| R14 | `#/transitionBarrier` | `Transition Barriers` | as served |
| R15 | `#/transitionBarrier/cell/<code>/<region>` | `<code> — <region>` | the first bundled cell |
| R16 | `#/transition/pathways` | `Policies & Pathways` | as served |
| R17 | `#/transition/pathways/cell/<code>/<region>` | `<code> · <criterion>` | the first bundled cell |
| R18 | `#/transition/pathways/sector/<sector>` | the sector | the first bundled pathway |
| R19 | `#/transition/evidence/<ref>` | `Evidence & Action-Barriers` | the R12 company, its evidence audit intercepted |
| R20 | `#/transition/scorecard` | `Scorecard` | template state (no scorecard saved) |
| R21 | `#/transition/rules` | `Rules` | as served |
| R22 | `#/transition/assessments` | `Assessments & Rankings` | as served |
| R23 | `#/transition/pathways/sectors` | `Policies & Pathways` | as served |
| R24 | `#/transition/indicators/new` | `Add indicator` | as served |
| R25 | `#/transition/evidence` | `Evidence & Action-Barriers` | as served (no company: the empty state) |
| R26 | `#/transition/frameworks/fw_climate_transition` | `Climate transition` | the seeded live framework (`design-studio-redesign` slice 2) |
| R27 | `#/portfolio-monitoring` | `Portfolio analytics` | as served (opens Analytics) |
| R28 | `#/transition/nope` | `Not found` | as served (the not-found page) |

`design-studio-part2` renames some of these `h1`s (`Plan assessment`, `Barriers`, `Scoring`); the rows read the `h1`
the page shows, not the table's text.

**Frame check F-DS** (used by the rows; it is `legacy-screens-linear`'s frame check F plus the `aside.ti-viewer`
exemption and the one-sided clause, so a shared test helper needs both additions): inside `main#main`, take every visible element whose rendered height is at least
48 px, except `input`, `select`, `textarea`, `button`, `iframe`, `canvas`, `svg`, `img`, `footer.app-status` and its
children, elements carrying or inside `[data-box]`, and `aside.ti-viewer` and its children wherever present (slice 2
removes it; AC-17 and AC-25 check that it is gone). None of them has all four computed `border-*-width` above 0 px with a `border-*-style` other than `none`, and
none has a computed `box-shadow` other than `none`. Among all visible elements inside `main#main` (no height limit,
the same exemptions), none has exactly one of `border-left-width` and `border-right-width` above 0 px with a style
other than `none` (decision 4), except the left border of a `.stat-tile`
or `.metric-tile` that follows another one in its strip (the 1 px cell divider of decision 2).

## Slices and dependencies

| Slice | Files it changes (expected) | Needs on `main` first |
|---|---|---|
| 1 | the title hand-over in `components/ScreenHead.tsx` and `App.tsx` (the dynamic `h1`s come from `CompanyTransition.tsx`, `BarrierCellDetail.tsx`, `FrameworkBuilder.tsx`, `PlanIndicators.tsx`, `PolicyPathways.tsx`), `styles/screenLinear.css` or a new Design Studio stylesheet, `index.css` (`.ti-history`, `.metric-tile` scoped), `ds-page` on the root `div.page` (every early-return root included) of `PlanAnalysis.tsx`, `CompanyTransition.tsx`, `PolicyPathways.tsx` (overview and `FocusLayout`), `PlanIndicators.tsx`, `EvidenceAudit.tsx`, `ScorecardBuilder.tsx`, `Assessments.tsx`, `SchemaStudio.tsx`, `TransitionWorkbench.tsx` (its not-found page), `frameworks/FrameworkList.tsx`, `frameworks/FrameworkBuilder.tsx`, `rules/Rules.tsx`, `TransitionBarrierAssessment.tsx`, `BarrierCellDetail.tsx`, `PortfolioRiskMonitoringTool.tsx`, `data-box` in `RatifyStep.tsx`, `ResearchPane.tsx`, `PortfolioMonitor.tsx`, `AskThePortfolio.tsx`, the title in `App.tsx` / `TransitionWorkbench.tsx` | `design-studio-redesign` slice 6 (#581) and `design-studio-part2` slice 7 (#587), both merged (`main` 93b13ca); nothing else |
| 2 | `DocViewer.tsx`, `PolicyPathways.tsx` (`FocusLayout`), `PlanIndicators.tsx`, `EvidenceAudit.tsx`, `index.css` (`.ti-focus-grid`, `.ti-viewer`), `lib/contextPanel.ts`, `App.tsx` | slice 1 |
| 3 | `rules/Rules.tsx`, `rules/RulePanel.tsx`, `styles/rules.css`, `lib/contextPanel.ts`, `App.tsx` | slice 1 |

Slices 2 and 3 run in parallel. On `main` 93b13ca a page publishes a selection (`useContextSelection`) and opens the
panel on a tab through `PanelShowContext` (`show(tab)`); slices 2 and 3 open on `Source` / `Checks` with it. Nothing
clears a selection on `Escape`: whichever of slice 2, slice 3 and `legacy-screens-linear` slice 4 lands first adds
that to `lib/contextPanel.ts` (opt-in, for example `PanelSelection.clearOnEscape`), and the others reuse it. `design-studio-part2` slice 9 and 10 also change `PolicyPathways.tsx` (the cell page
reads `?fw=`); whichever of slice 2 and those lands second merges `main` in. Part 2 slices 8 to 12 that open after
slice 1 merges build without frames (decision 1); slice 1's rows F-DS and the closed `data-box` list run on them.

## Acceptance

Viewport 1680 × 900 (the panel docked), Marine, unless a row says otherwise. UI rows sign in with `t_analyst1`
(`config/users.e2e.json`) unless a row names another token.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | e2e stack, each route R1 to R28 in the state of the route table | Run frame check F-DS; read `main#main [data-box]` | No element fails F-DS; `main#main [data-box]` matches nothing on every route except R4 and R7, where it matches exactly one element, with `data-box="chat"` | holdout |
| AC-2 | 1 | The same, Schneeweiß (`localStorage["arp.theme"]="light"`), R4, R9, R12, R17, R20 | Run frame check F-DS | No element fails it | holdout |
| AC-3 | 1 | e2e stack, R12 | Read the first `.table-wrap` and the first `td` of its table | The wrapper: `border-top-width` `0px`, `box-shadow` `none`, `border-top-left-radius` `0px`, `padding-left` and `padding-right` `0px`; the cell: `border-bottom-width` `1px`, `border-bottom-color` equal to an `--arp-line` probe | holdout |
| AC-4 | 1 | e2e stack, R20 | Read the first `section.card` (`Scorecard version` or the first group) | `border-top-width` `0px`, `border-left-width` `0px`, `box-shadow` `none`, `background-color` `rgba(0, 0, 0, 0)`, `padding-left` and `padding-right` `0px` | holdout |
| AC-5 | 1 | e2e stack, `t_viewer1`, R26 | Press the step button whose text ends with `Ratify and publish`; read `section[aria-label="Ratify and publish"]` | It carries `data-box="decision"`; all four computed `border-*-width` are above 0 px; no other element inside `main#main` carries `data-box` | holdout |
| AC-6 | 1 | e2e stack, R17, the research endpoints intercepted: `GET …/research/sessions/latest` answering a session with one approved source, `POST …/research/draft-barrier` held 2 s by `page.route` and then answering a draft | Press `Draft with Barrier Research Agent`; read the research section after 1 s and after the answer | After 1 s the section (`aria-labelledby="ti-research"`) carries `data-box="agent"`; after the answer it carries no `data-box` and passes frame check F-DS | holdout |
| AC-6b | 1 | The AC-6 intercepts, but the draft `POST` held 2 s and then answering `500` with `{"detail": "Draft failed."}` | Press `Draft with Barrier Research Agent`; read the research section after the error | It carries no `data-box`; it holds a `[role="alert"]` whose text contains `Draft failed.` | holdout |
| AC-7 | 1 | e2e stack, R4 | Read the element with `data-box` around `main#main [aria-label="Question"]` | Exactly one element in `main#main` carries `data-box`; it is `chat`, contains the `Question` field and the `Ask` button, and no `h2` or `h3` | holdout |
| AC-8 | 1 | e2e stack, R7 | The same | As AC-7 | holdout |
| AC-9 | 1 | e2e stack, R17 with `GET /api/transition-projects/climate_transition/barriers/cells/<code>/<region>/history` intercepted with three entries | Read the `.ti-history li` | Each has `border-left-width` `0px`; the first two have `border-bottom-width` `1px` | holdout |
| AC-10 | 1 | e2e stack, each route in the state of the route table | Open R1, R2, R9 to R12, R14 to R28; read `document.title` and `aside.ctx-panel .ctx-head h2` | On each: `document.title` is the page's `h1` text followed by ` · ARP`; the panel `h2` is the `h1` text (for example `Scorecard · ARP` and `Scorecard` on R20) | holdout |
| AC-11 | 1 | e2e stack, R13 with the company `Alpha Power AG` intercepted | Read the same after the `h1` reads `Alpha Power AG` | `Alpha Power AG · ARP`; panel `h2` `Alpha Power AG` | holdout |
| AC-11b | 1 | e2e stack, R13 with the company detail `GET` held 3 s by `page.route` | Read the same after 1 s, while the `h1` reads `Company` | `Company · ARP`; panel `h2` `Company` | holdout |
| AC-12 | 1 | e2e stack, `#/transition/rules` open (title `Rules · ARP`) | Set `location.hash` to `#/argus`, then `#/rdLab`, `#/library`, `#/taxonomy`, `#/argus/desk`, without a reload; read `document.title` and the panel `h2` after each | `Argus View · ARP`, `Theme Lab · ARP`, `Data Library · ARP`, `Taxonomies · ARP`, `Argus View · ARP`; the panel `h2` the same names without ` · ARP` (must not change) | holdout |
| AC-13 | 1 | e2e stack, 390 × 844 | Open R1 to R28 | `document.documentElement.scrollWidth` ≤ 390 on each | holdout |
| AC-14 | 1 | e2e stack | Open `#/transitionIntel`, then `#/transition/frameworks` | Both have exactly one `header` inside `main#main`, whose breadcrumb starts `Design Studio` (`#/transitionIntel`: `header.wk-head`, whose `p.wk-head-crumb` starts `Design Studio`, as on `main`); and the sidebar group titles `Design Studio`, `Frameworks`, `Portfolio`, `Schemas`, `Plans and barriers`, `Rules and scoring` in this order (must not change) | holdout |
| AC-15 | 1 | e2e stack, `#/definitions/extraction` | Read the first `.scr-page .card` (`.defs-pane.card`) | It exists and its `border-top-width` is above 0 px (decision 2: other `.scr-page` screens keep their boxes; must not change); the row fails when none is found | holdout |
| AC-16 | 1 | demo pack | Look at R1 to R28 in Marine and Schneeweiß at 1680 and 1440 | Each reads like `#/transition/frameworks`: breadcrumb, title, lead, unframed sections with titles, hairline tables; only the three `data-box` kinds of decision 3 are framed; nothing has a line on one side | evaluator |
| AC-17 | 2 | e2e stack, R17 with the matrix intercepted so the cell has a proposal whose `approved_sources` hold one document `Grid code 2025` (`doc_id` `doc_a`) cited on page 3 with the quote `DELTA-QUOTE-4` | Press the cited figure `“DELTA-QUOTE-4”` | `aside.ctx-panel` tablist is `Source`, `Ask` with `Source` selected; panel head `h2` `Grid code 2025`, detail `Page 3`; the `Source` tab contains `DELTA-QUOTE-4` and `[data-testid="viewer-page"]` with text `Page 3`; `main#main` has no `aside.ti-viewer` and no `.ti-focus-grid` | holdout |
| AC-18 | 2 | The same | Press `Next` in the `Source` tab | `viewer-page` reads `Page 4`; the panel detail reads `Page 4` | holdout |
| AC-18b | 2 | The AC-24b intercepts | Open `Grid code 2025`; read `Prev`; type `7` in `Go to page`, press `Enter` | `Prev` is disabled; then `viewer-page` reads `Page 7` and the panel detail `Page 7` | holdout |
| AC-18c | 2 | The AC-17 intercepts | Open the source, press `Next`, select the tab `Ask`, then the tab `Source` | `viewer-page` reads `Page 4`; the panel detail `Page 4` | holdout |
| AC-18d | 2 | The AC-17 intercepts | Open the source, press `Close panel` (×), then `Open panel` in the status line | The panel reopens on `Source` with `DELTA-QUOTE-4` (the selection was kept) | holdout |
| AC-19 | 2 | The same | Press the cited figure `“DELTA-QUOTE-4”`, then `Close source` in the `Source` tab | The tablist is `Ask` only; the panel head `h2` is the page's `h1` text | holdout |
| AC-20 | 2 | The same | Press the cited figure, press `Next` in the `Source` tab (focus now in the panel), press `Escape` | As AC-19 | holdout |
| AC-20c | 2 | The AC-17 intercepts | Press the cited figure, click into `Go to page` in the `Source` tab, press `Escape` | The tablist is still `Source`, `Ask` with `Source` selected; `viewer-page` reads `Page 3` | holdout |
| AC-20b | 2 | The same | Press the cited figure, click the page's `h1`, press `Escape` | As AC-19 | holdout |
| AC-24b | 2 | e2e stack, R17 with `GET …/research/sessions/latest` answering one approved uploaded document `Grid code 2025` (`doc_id` `doc_a`) | Press `Grid code 2025` under `Approved sources` | `Source` selected; head `h2` `Grid code 2025`; `viewer-page` `Page 1`; the `Source` tab has no `.source-excerpt` | holdout |
| AC-24c | 2 | The AC-17 intercepts, but the proposal's `approved_sources` hold two documents, `Grid code 2025` (page 3) and `Network plan` (page 9) | Press `“DELTA-QUOTE-4”`, then choose `Network plan` in the `Document` select of the `Source` tab | Head `h2` `Network plan`; `viewer-page` `Page 9` | holdout |
| AC-21 | 2 | The AC-17 intercepts, 1440 × 900, the panel closed | Open the source, press `Escape`, then `Open panel` in the status line | The panel opened as the overlay on `Source`; `Escape` closed it; reopened, its tablist is `Ask` only | holdout |
| AC-22 | 2 | e2e stack, R11 with the indicators intercepted so the first has a proposal citing `Plan 2024` page 12 with the quote `EPSILON-QUOTE-5` | Press the cited passage | The `Source` tab contains `EPSILON-QUOTE-5` and `viewer-page` `Page 12`; no `aside.ti-viewer` in `main#main` | holdout |
| AC-23 | 2 | e2e stack, R19 with the evidence audit intercepted so Section B has one indicator whose `evidence` is `{"title": "Annual report", "page": 25, "quote": "ZETA-QUOTE-6", "source_url": "https://example.test/ar.pdf", "doc_id": "doc_ar"}` | Press its citation link `p. 25` in Section B | The `Source` tab contains `ZETA-QUOTE-6` and `viewer-page` `Page 25` | holdout |
| AC-24 | 2 | e2e stack, R18 with the pathways intercepted so the first sector's proposal cites `Sector study` page 2 with the quote `ETA-QUOTE-7` | Press the cited figure | The `Source` tab contains `ETA-QUOTE-7` and `viewer-page` `Page 2` | holdout |
| AC-25 | 2 | e2e stack, R11, R17, R18, R19, R24 with nothing opened | Read the panel and the page | Tablist `Ask` only; `main#main` has no element with the text `Click a cited figure`; as wide as `header.scr-head` (± 1 px): `section[aria-labelledby="ti-research"]` on R11, R17 and R18, `section[aria-labelledby="ti-def"]` on R24, the first `table.data-table` on R19 | holdout |
| AC-26 | 2 | The AC-17 intercepts | Open the source, then reload | Before the reload the panel shows `Source`; after it the tablist is `Ask` only (journey) | holdout |
| AC-26b | 2 | e2e stack, `#/argus/ledger/<C>` with `GET /api/argus/ledger/<C>` and `GET /api/argus/ledger/<C>/source` intercepted (one field, one year) | Press the value so the panel head shows it; click the page's `h1`; press `Escape` | The panel head still shows that value and the tablist is unchanged (must not change: decision 6's opt-in) | holdout |
| AC-27 | 2 | demo pack, the panel open before the source opens | Walk AC-17, AC-22, AC-23, AC-24 in both themes, panel at 440 and 720 px | The document reads as on Argus Review's panel; the document frame fills the tab's width with no horizontal scroll in `.ctx-body`; the page column keeps its width when the source opens | evaluator |
| AC-28 | 3 | e2e stack, `t_analyst1`; `GET /api/design-studio/screen-rules` intercepted with one draft `Large holdings` (author `analyst1`, `market_value_eur` `gt` 40000000) and `GET /api/portfolio/monitoring/rules` with one alert rule `Breach watch` | On R21 click the row `Large holdings` | Tablist `Checks`, `Ask` with `Checks` selected; panel head `h2` `Large holdings`, detail `Screen rule`; the head holds a `Delete` button and no `Ratify` button; the `Checks` tab contains `Market value > 40000000`, `Screen` and `Author analyst1`; `main#main` has no `aside.rules-panel`; the row has `aria-selected="true"` | holdout |
| AC-29 | 3 | The same intercepts as `t_approver1`, `POST …/screen-rules/<id>/ratify` intercepted answering the rule `ratified` by `approver1` and the list `GET` answering it ratified afterwards | Open `Large holdings`, press `Ratify` in the panel head | Exactly one ratify `POST` is sent; the panel stays on the rule; the `Checks` tab then contains `Ratified by approver1`; the head has no `Ratify` and no `Delete` | holdout |
| AC-30 | 3 | The AC-28 intercepts, `DELETE …/screen-rules/<id>` intercepted with `204` and the list `GET` answering without the rule afterwards | Open `Large holdings`, press `Delete` | Exactly one `DELETE` is sent; the tablist is `Ask` only; no row has `aria-selected="true"`; the row is gone | holdout |
| AC-31 | 3 | The AC-28 intercepts | Click the row `Breach watch` | Panel head `h2` `Breach watch`, detail `Alert rule`; the `Checks` tab holds the link `Edit in Alerts` with `href="#/portfolio-monitoring/monitoring"`; the head has no `Ratify` and no `Delete` | holdout |
| AC-32 | 3 | The AC-28 intercepts | Open `Large holdings`, press `Close rule`; open it again, click the page's `h1`, press `Escape` | Both times the tablist is `Ask` only and no row has `aria-selected="true"` | holdout |
| AC-33 | 3 | The AC-28 intercepts, `t_viewer1` | Open `Large holdings` | The head has no `Ratify` and no `Delete` (must not change: a viewer cannot write) | holdout |
| AC-34 | 3 | The AC-28 intercepts | Read the width of `table.data-table` before and after opening `Large holdings` | Equal (± 1 px), and equal to the width of `header.scr-head` (± 1 px) | holdout |
| AC-35 | 3 | The AC-28 intercepts, 1440 × 900, the panel closed | Click `Large holdings` | The panel opens as the overlay on `Checks` | holdout |
| AC-35c | 3 | The AC-28 intercepts, 1680 × 900 | Open `Large holdings`, press `Close panel` (×), then click the row `Large holdings` again | The panel is open on `Checks` with head `h2` `Large holdings`; the row has `aria-selected="true"` | holdout |
| AC-35e | 3 | The AC-28 intercepts, 1680 × 900 | Open `Large holdings`, press `Close panel` (×), read the row, then press `Open panel` in the status line | The row still has `aria-selected="true"`; the panel is open on `Checks` with head `h2` `Large holdings` | holdout |
| AC-35d | 3 | The AC-28 intercepts | Open `Large holdings`, select the tab `Ask`, click the row `Breach watch` | `Checks` is selected; head `h2` `Breach watch` | holdout |
| AC-35b | 3 | The AC-28 intercepts, 1440 × 900, the panel closed | Click `Large holdings`, press `Escape`, then `Open panel` in the status line | The overlay closed; no row has `aria-selected="true"`; the reopened tablist is `Ask` only | holdout |
| AC-37 | 3 | The AC-29 intercepts, but the ratify `POST` answering `409` with `{"detail": "Rule already ratified."}` | Open `Large holdings`, press `Ratify` | The `Checks` tab holds a `[role="alert"]` whose text contains `Rule already ratified.`; the panel stays on `Large holdings`; `Ratify` is still in the head | holdout |
| AC-38 | 3 | The AC-28 intercepts with the draft's author `approver1`, as `t_approver1` | Open `Large holdings` | The head holds `Delete` and no `Ratify` (must not change: four-eyes) | holdout |
| AC-39 | 3 | e2e stack; a draft screen rule `AC-39 <random>` created with `POST /api/design-studio/screen-rules` as `t_analyst1` (`market_value_eur`, `gt`, 40000000) | As `t_approver1` on R21 click its row, press `Ratify` in the panel head, reload, click the row again | After the reload its `State` cell reads `Ratified`; the `Checks` tab contains `Ratified by approver1` (journey) | holdout |
| AC-36 | 3 | demo pack, as `t_approver1`, a draft screen rule by another user, the panel open | Open it, ratify it, close it, in both themes | The rule reads as a decision in the panel head (amber only on `Draft`); the table keeps the width of `header.scr-head` whether a rule is open or not; no box or side line on the page | evaluator |

Must not change: what each screen does (its buttons, filters, forms, API calls and four-eyes rules; the earlier specs'
holdout rows of these screens keep guarding it, among them `transition-intel-linear` AC-34 and AC-42,
`design-studio-redesign` AC-100 to AC-108, and AC-33 and AC-38 here), the panel behaviour of selections outside this
spec (`context-panel` AC-7b and AC-52 and its other regression rows; decision 6's opt-in), the
`Ratify and publish` box (AC-5), the sidebar groups (AC-14), the boxes of `.scr-page` screens outside Design Studio
(AC-15), the titles of other routes (AC-12), a viewer's read-only Rules (AC-33).

### Repo tests the slices may change

The repo rule is that no test is deleted or weakened without being listed. These tests read markup the slices remove;
the slice PR changes them to read the new markup (or retires the assertion) and lists each one with the AC row that
now covers it:

| Slice | Test | Reads |
|---|---|---|
| 1 | `frontend/tests/TransitionWorkbench*.test.tsx`, `frontend/tests/AppRouting.test.tsx` (if one reads `Plan Analysis` as the title of another `#/transition/*` screen) | the tab title |
| 2 | `frontend/tests/TransitionWorkbenchScreens.test.tsx` (its AC-71 viewer test), `frontend/tests/TransitionWorkbenchSlice5.test.tsx` (its AC-75 viewer test) | `viewer-page` inside the page; they render the page with the panel (or read the published selection) |
| 3 | `frontend/tests/designStudioRules.test.tsx` | the `complementary` role named `Rule <name>` and its buttons |

A test not in this list that breaks is a finding for the slice's reviewer, not a reason to weaken it.

### Earlier rows this spec supersedes

- `transition-intel-linear` AC-11 (the first `.table-wrap` of `#/transition/plans` framed: cardEdge border, 10 px
  radius, shadow) and AC-12 (the first `.card` of `#/transition/scorecard` the same): AC-3 and AC-4 replace them.
- `transition-intel-workbench` AC-71 and AC-75 (the side viewer opens on the cited page): AC-17 and AC-23 replace
  them; the viewer now opens in the panel's `Source` tab.
- `legacy-screens-linear` AC-49 (`#/transition/plans` `.card.ti-empty` keeps four borders): the empty state is unframed
  after slice 1. The test-writer retires its holdout twin in the slice-1 holdout PR.
- `design-studio-redesign` slice 5's side panel wording ("A row opens a side panel"): AC-28 to AC-35 replace the place;
  its rows AC-104 to AC-106 keep their meaning and read the panel.
- Any holdout row that reads `aside.ti-viewer`, `.ti-focus-grid` or the viewer's `Close` link (slice 2), or
  `aside.rules-panel` / the `complementary` role `Rule <name>` (slice 3): the test-writer lists them and retires or
  rewrites them in the holdout PR of the slice that removes them.

## Non-goals

- New content on any Design Studio screen (part 2 owns that), new sidebar entries, new routes.
- The boxes of `.scr-page` screens outside Design Studio (decision 2).
- Moving Portfolio Monitor's ledger or charts, the Schema field list (`.ti-blocks`, a left column) or the framework
  builder's step list into the panel: they are the page's own content, not a side column.
