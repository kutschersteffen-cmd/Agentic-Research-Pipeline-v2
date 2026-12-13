# One context panel: navigation left, work in the middle, the selection explained on the right

Status: Approved 2026-12-13 10:44 Berlin (owner card tap; spec-critic: 4 rounds, all findings fixed). Amended 2026-12-13 (owner card tap): the panel is a column and open by default from 1600 px, not 1280 px (below it opens as an overlay on click), because most pages still switch layout on the window width.
Slug: `context-panel`
Risk: `risk:normal` for every slice (frontend; slice 3 adds one read-only API route and one field on a response model;
no schema or migration change)
Size: `L`, four slices, one PR each. Each slice PR body has `Spec: context-panel` and a `Rows:` line listing the
holdout rows of its slice and of every earlier slice (the table has a Slice column; the Holdout job runs only the rows
named). Rows are written to hold on every later slice too.

## Summary

The owner wants the app laid out like a coding agent (2026-12-13 07:47 Berlin): a panel on the left, the work in the
middle, and on the right a space for what explains the work, such as the PDF page or the review panel. The goal
(07:48): simpler use, a clearer overview and more transparency. An audit of `main` (7ff4351) found that Argus Review
already works this way, but the right side of the other screens holds about ten different panels, a fixed Ask ARP
window and the Ask drawer, which cover each other (on Review the drawer hides the source page), and that numbers on the
company ledger have no source beside them. Audit and clickable wireframe:
https://claude.ai/artifact/Vi3REvJYvX3BJTUEzx1QFR (files in the project folder `three-pane-layout/`).

This spec builds one **context panel** on the right of every app page and moves four screens onto it:

1. **Slice 1, the frame.** The context panel (tabs **Source**, **Checks**, **Trace**, **Ask**), its width handle and
   its open/closed state, a collapsible sidebar, and the **Ask** tab replacing the Ask drawer and every fixed Ask ARP
   window (`PinnedAsk`).
2. **Slice 2, one review.** Argus Review moves onto the panel; Needs you (`#/review`) becomes the same screen over every
   workspace, replacing its card list.
3. **Slice 3, sources beside numbers.** A value on the company ledger opens its source page and its trace in the panel.
4. **Slice 4, agent work in place.** Monitor and Argus Overview show the selected company's or run's model calls in the
   panel's Trace tab; Overview's decision card moves into the panel.

## Basis

- Owner decisions (Berlin time, 2026-12-13): 07:47 three-part layout like coding agents; 07:48 goal; 09:12 card "Wo soll
  Ask ARP künftig sitzen?" → **Reiter im Kontextpanel** (the Ask drawer and the fixed Ask windows go); 09:12 card "Sollen
  Needs you und Argus Review eine Oberfläche werden?" → **Ja, zusammenlegen**; 09:13 card "Wie sollen wir das
  Kontextpanel umsetzen?" → **Spec für die Factory**.
- Standing design rules: Marine (dark) and Schneeweiß (light), Geist; amber = a person must act, blue (`--arp-run`) =
  an agent works, ink = settled; no thick bar on one side of a box or row (a selected row is a background,
  `--arp-sel`); no blinking cursor (the current log line gets `--arp-run-wash` and a blue time); boxes only for a
  decision, a live agent or a chat.
- Builds on `app-layout-linear` (sidebar, Argus Review, Monitor, Overview, ledger page), `app-a1b-layout` (status line,
  keys, the Ask drawer's chat: context line, `Use this page`, chats list), `argus-run-backend` (`GET
  /api/runs/{id}/calls`), the review API (`GET /api/review/items`, `GET /api/review/runs/{run}/items/{key}/context`,
  `POST …/decision`) and `walkthrough-pages`.
- Reference: the wireframe in the artifact above (sample data). Where this text and the wireframe differ, this text wins.

## Decisions taken (defaults; the owner can change them in a word)

1. **Tab names are English** like the rest of the app copy: `Source`, `Checks`, `Trace`, `Ask` (the wireframe's German
   `Quelle`, `Prüfung`, `Verlauf`, `Fragen`). A page shows only the tabs its selection has (table below); `Ask` is on
   every page.
2. **Open by default from 1600 px.** At a viewport of 1600 px or wider the panel is a column of the page grid: the main
   area ends where the panel starts, nothing lies under it, and `Escape` does not close it (Review and Overview use
   `Escape` themselves). Below 1600 px the panel lies over the main area, starts closed whatever `open` says (it opens on a click on `Open panel`, `Ctrl+Alt+B` or `/`), and
   `Escape` closes it; opening or closing it there does not write `open`. At 600 px or narrower it is as wide as the
   viewport.
3. **Width.** 440 px at first; the handle on its left edge drags it between 320 and 720 px; with the handle focused
   `ArrowLeft` / `ArrowRight` widen / narrow it by 16 px. Width and open state are kept in `localStorage["arp.ctxPanel"]`
   as `{"width": <px>, "open": <bool>}` and apply on every page (the open state from 1600 px, see 2).
4. **Keys.** `Ctrl+B` collapses / expands the sidebar; `Ctrl+Alt+B` closes / opens the panel; `/` opens the panel on the
   `Ask` tab with the question field focused (as it opened the drawer). The status line's key hint `/ ask` stays.
5. **Sidebar collapse, from 1280 px only.** A button `Collapse sidebar` / `Expand sidebar` at the foot of the sidebar
   and `Ctrl+B` switch the sidebar to the icon-only form that today shows between 641 and 1279 px (64 px). Kept in
   `localStorage["arp.nav"]` as `"icons"` or absent. Below 1280 px the sidebar is already icon-only (641–1279 px) or a
   phone drawer (≤ 640 px): the button is not rendered and `Ctrl+B` does nothing there.
6. **One selection drives the panel.** A page that has a selection (a review row, a ledger value, a Monitor company, an
   Overview run) shows it in the panel's head (a title line and one detail line). Picking another row with a click,
   `Enter`, `J` / `K` or the arrow keys changes the panel in place; it does not open a closed panel. Tabs keep the tab
   the person last chose while it exists for the new selection, else the first tab the selection has.
7. **Ask keeps today's drawer chat** (context line, `Use this page`, `This chat` / `Chats`, suggestions, composer, the
   viewer-role note); only where it sits changes, plus two rules. (a) While the chat has no question yet, its context
   follows the page that is open (the panel now stays open across pages, so a context fixed at first opening would be
   stale); once it holds a question it keeps its context until `Use this page` or a new chat, as today. (b) The shell
   gets one entry point that opens the panel on `Ask` with a given context and prefilled text, composer focused; if the
   chat already holds a question it starts a new chat (the old one stays under `Chats`). The `Ask about this value`
   (`ArgusDetail`) and `Ask about these results` (`ArgusResults`) buttons that opened a `PinnedAsk` call it with the
   context and text `PinnedAsk` got. Both pages are imported nowhere on `main` (unreachable; noted, not deleted). The context line's
   label and kind are what `askContext(hash, pageTitle())` gives today (the ledger page's title is `Argus View`). Asking does not send the
   selection yet; that is a later spec.
8. **Needs you becomes Review over every workspace.** `#/review` shows the Review screen titled `Needs you` with the
   open items of every run type; `#/argus/review` stays Review titled `Review` with Argus run types only and its order.
   On `#/review` rows sort lowest confidence first, items without a confidence last (Needs you's order today). The pills
   are computed as Review computes them, over the items shown (only extraction items carry the reason codes). One rule
   splits the items: a `value` item of an Argus run type (`ARGUS_RUN_TYPES`: `extraction`, `transition_plan`) is decided
   with `Approve` / `Override` / `Reject` through the review decision route, as Review does today; every other item
   (another kind, or another run type) is decided in the panel head with the controls the Needs you card shows today
   (`ReviewControls`, exactly as `RunReviewList`'s `ReviewItems` renders them on `main`), so nothing has to leave for
   another screen. Decided rows leave the table (Review's behaviour); the decision history is in `Checks`.
9. **The ledger's chart moves into the panel head** (above the tabs) for a row with numbers in two or more years; the
   Ratings card moves into the main column between the KPIs and the `Ledger sections` tablist.
10. **Out of scope:** Home keeps its layout (its Needs you list and decision panel stay); the Inspector screen stays
    (Monitor's `Open inspector` link stays); ThemeDossiers' own `Ask about Themes` banner (`AskBanner`) stays; Theme
    Radar, Evidence & Action-Barriers, Run History, Research Desk, Agent and the other single-column screens get the
    panel's `Ask` tab only, and move their own detail onto the panel in a later spec; nothing about the Ask backend
    changes.

### Which tabs a selection has

| Page | Selection | Head | Source | Checks | Trace | Ask |
|------|-----------|------|--------|--------|-------|-----|
| `#/argus/review`, `#/review` | open `value` item of an Argus run type | company · field, value, review reason; `Approve` / `Override` / `Reject` | quoted page, passages | failed checks, confidence, field definition, decisions | the item's model calls | yes |
| `#/review` (also `#/argus/review` for a `conflict` etc.) | any other item (decision 8) | the item's fields and its decision controls (`ReviewControls`) | if the context has ≥ 1 `evidence` | failed checks and decisions | if the payload has `company_id` and `field_id` | yes |
| `#/argus/ledger/<company>` | value (field × year) | field · year, value with unit; chart | the value's cited page | — | the value's model calls | yes |
| `#/argus/ledger/<company>` | none yet | company name | — | — | — | yes |
| `#/argus/monitor/<run>` | company | company, percent, what waits | — | — | the company's model calls, live | yes |
| `#/argus` | oldest open value, or a picked run | as Review, or run id · label | as Review, or — | as Review, or open items by reason | as Review, or the run's last 20 calls | yes |
| every other app page | none | the page title | — | — | — | yes |

## Design

### Slice 1: the frame

- **`ContextPanel`** (`frontend/src/components/ContextPanel.tsx`) renders `aside.ctx-panel` labelled `Context` at the
  right of `div.app-shell-linear`: a head (`header.ctx-head`), a `div[role=tablist]` with one `button[role=tab]` per
  shown tab (`Source`, `Checks`, `Trace`, `Ask`, in that order), one `div[role=tabpanel]`, and on its left edge
  `div.ctx-grip[role=separator][aria-orientation=vertical][aria-label="Resize panel"]` with `aria-valuenow` = width.
  A close button `button[aria-label="Close panel"]` sits in the head. When closed, the shell renders no `aside.ctx-panel`
  and the status line shows a button `Open panel` before its key hints. The panel's background is `var(--arp-rail)`
  and its left border `1px solid var(--arp-line)` (the sidebar's tokens); the selected tab is underlined in ink.
- **Pages publish their selection** through a context (`useContextSelection(selection | null)`): the head lines and the
  content of each tab the selection has. Pages without one publish nothing and the panel shows `Ask` only, with the page
  title (`pageTitle()`) as the head.
- **The Ask tab** is today's `AskDrawer` content inside the tab panel; `useAskDrawer` keeps its state in the shell (so
  a chat survives page changes as now). `aside.ask-drawer` and `askDrawer.css` go. `PinnedAsk` (and `pinnedAsk.css`)
  goes from `ArgusLedger`, `ArgusDetail`, `ArgusResults`, `ArgusOverview` (with its `Chat with documents` button) and
  `RdLabHead` (its `WithAsk` wrapper goes: `TaxonomyLibrary`, `DesignStrategy` and `ValueChainExplorer` render their
  content full width and their `ASK` suggestion lists are deleted, the Ask tab shows its suggestions by kind); their
  `Ask about …` buttons use decision 7 (b)'s entry point. The palette's ask (`onAsk={drawer.askNow}`) opens the
  panel on `Ask` and sends, as it did with the drawer. The `.ask-panel` rules outside `pinnedAsk.css` (`.ov-chat .ask-panel` in
  `styles/argusOverview.css`, `.hub-ws-main .ask-panel` in `index.css`) go too. `.ask-panel-dot` stays (ThemeDossiers'
  banner and R&D Lab pages use it): its base rule moves from `pinnedAsk.css` to `index.css`.
- **Layout.** From 1600 px `.app-shell-linear` has three columns: sidebar (240 px, or 64 px collapsed), main
  (`minmax(0, 1fr)`), panel (its width); the panel is `position: sticky; top: 0; height: 100vh` and its tab panel
  scrolls inside, so it stays in view while the main area scrolls. Below 1600 px the panel is `position: fixed; top: 0;
  right: 0; bottom: 0`, above the main area (where the drawer sat). While the panel is a column the shell has the class `app-shell-ctx` (three-column grid); it is absent when the panel is
  closed or an overlay.
- **Sidebar collapse** adds the class `app-shell-nav-icons` to the shell, which applies the existing 641–1279 px
  icon-only rules at any width.
- **Passages fix** (it lives in the Source pane that slice 2 moves): a passage button shows `p. <page>`, the quote on one
  line (ellipsis) and the score; the passage id (`value.citations[].passage_id`, `lib/reviewRows.ts::passageLines`)
  moves to the button's `title`. Today the id and the quote overlap.
- **Tests each slice may change.** Every repo test passes. A test may change only where it asserts an element that
  its slice removes or moves (listed per slice below): retargeted to the panel where the thing still exists, deleted
  where it is gone. The PR lists every changed test with the AC row that now covers it. Slice 1 removes or moves
  `aside.ask-drawer`, `PinnedAsk` (`aside[aria-label="Ask ARP"]`, its `Ask about …` inputs and suggestions), `WithAsk`,
  `Chat with documents`, and the drawer's "stays on the page it was opened on until Use this page" behaviour (rewritten
  to decision 7 (a)). Known affected files: `frontend/tests/AskDrawer.test.tsx`, `PinnedAsk.test.tsx`,
  `workspaceOrb.test.ts`, `TechLookPages.test.tsx`, `AppRouting.test.tsx`, `RdLabSlice1.test.tsx`,
  `AgentPanelContext.test.tsx`, `ArgusOverview.test.tsx`, `ArgusReviewAsk.test.tsx`, `ThemesSlice4.test.tsx`;
  `backend/tests/e2e/test_argus_start.py`, `test_rdlab_target_slice1.py`, `test_workspace_page.py`,
  `test_workspace_layout.py`. `backend/tests/test_agent_turns_pg.py` passes unchanged.

### Slice 2: one review

- `ArgusReview` renders its table in the main area and publishes the chosen row as the selection; `ItemPanel` and
  `FieldCard` move into the panel: decision buttons and the override form in the head, the source pane in `Source`, the
  field definition (`FieldCard`, from `field_definition`), `failed_checks` (their `plain` text), the confidence line
  (`final`, `extractor`, `verifier`, `auto_accept_min` from the context bundle, two decimals) and the decisions list in
  `Checks`, the item's calls (`GET /api/runs/<run>/calls?company_id=<payload.company_id>&field_id=<payload.field_id>`)
  in `Trace`.
- **A trace line** (slices 2–4) is one call, newest last: the browser's local time `HH:MM:SS` of `created_at`, the stage
  label (`STAGE_LABEL` in `lib/runTrace.ts`), the model, the seconds with one decimal and ` s`, the cost as `$` with two decimals, each in its
  own span; its text with whitespace collapsed reads e.g. `06:47:10 Extract claude-sonnet-5-5 3.2 s $0.04`. A null
  cost reads `—`; a call with an `error` ends with `failed`.
- **Tests slice 2 may change** (rule above): Review's `aside.rv-side` / `ItemPanel` placement, Needs you's card list
  (`.review-item`, `useCardKeys` on it, `SourceSplit`) and the `Decide in Needs you →` link. Known files:
  `frontend/tests/ArgusReview.test.tsx`, `ArgusReviewAsk.test.tsx`, `cardKeys.test.ts`,
  `backend/tests/e2e/test_review_queue_one_list.py`, `test_waiting_count.py`, `test_app_smoke.py`.
- `#/review` and `#/review/<kind>/<run>` render the same component with every run type (`api.listReviewItems()`
  unfiltered), title `Needs you`, the three pills, and Needs you's `Show` run filter above the table (`All runs (<n>
  items)` first, then one option per run with open items, value `<kind>/<run>`, text `<REVIEW_KIND_LABEL>: <run> (<n>)`,
  as today). Rows decided with `ReviewControls` (decision 8) show `Field` as `<REVIEW_KIND_LABEL> · <ITEM_KIND_LABEL>`. Needs
  you's `Refresh` button, `SignedInAs` (when no name is set), `alsoWaiting` links and help line stay above the table;
  its `SourceSplit` goes (the `Source` tab replaces it). For them the
  panel head shows the item's fields and decision controls exactly as Needs you's card does today
  (`ReviewItemFields` plus `ReviewControls`, buttons `button[data-decision]` from `decisionChoices`); `A` / `C` / `R`
  press approve / correct / reject there, as on Needs you today. Endpoints as on `main`: an item of kind `other` in a
  non-extraction run with an entry in `SUBMIT_FNS` uses that legacy endpoint; a kind-`other` item with no entry shows
  `Nothing to decide here.`; every other item goes through `POST /api/review/runs/{run}/items/{key}/decision` with the
  context's etag. If an item's context cannot be loaded, the panel shows `Checks` with the error, and `Ask`. Barrier bulk accept stays above the table when barrier items
  are shown. `ReviewQueue`'s card list goes.
- The `Decide in Needs you →` link goes (deciding happens in place).

### Slice 3: sources beside numbers

- Backend: `LedgerRow` gains `field_id: str`. New route `GET /api/argus/ledger/{company_id}/source?field_id=<id>&year=<yyyy>`
  (signed-in user) answers `{run_id, field_id, period_end, value, unit, reported_value, reported_unit, evidence:
  [EvidenceSpan]}` for the value the ledger shows in that cell (the run that wins the year): `value` and `unit` are what
  the ledger cell shows (converted into the row's unit, the newest year's reported unit, as `_in_one_unit` does);
  `reported_value` and `reported_unit` are the accepted value in the unit it was reported in (after a person's
  correction, as `accepted_field` merges it), and `evidence` comes from that accepted value's citations. `value` and `unit` are always what that
  ledger cell shows: a cell that `_in_one_unit` could not convert (its unit differs from the row's and it or the newest
  value has no canonical value) shows its reported value, so there `value` / `unit` equal `reported_value` /
  `reported_unit`. `evidence` has the shape of the review context's
  `evidence` (doc id, title, file name, page, quote, char offsets, page text). 404 `No value for this field and year`
  when the cell is empty or `field_id` is unknown, 404 `Company not found` as the ledger route.
- Frontend: each value cell of the ledger table is a `button` (`aria-label="<field> <year>"`, `<field>` = the row's
  `field`, the indicator id for transition-plan rows). Pressing it selects that value: head `<field> · <year>` and
  `<value> <unit>` from the source answer, the row's chart under it when the row has numbers in two or more years,
  `Source` (the cited page with the quote marked, the same Source pane as Review) and `Trace` (the calls of `run_id`
  for the company and field). The field-name button selects the row's newest value. With nothing selected the head is
  the company name and the panel shows `Ask` only. The side column (`.argus-ledger-side`) goes; the Ratings card moves
  between the KPIs and the `Ledger sections` tablist. A cell that reads `open` is not a button.
- **Tests slice 3 may change** (rule above): `.argus-ledger-side`, the side chart and the ledger's `PinnedAsk` place.
  Known files: `frontend/tests/ArgusLedger.test.tsx`, `ArgusLedgerGrid.test.tsx`, `AgentPanelContext.test.tsx`.

### Slice 4: agent work in place

- **Monitor**: the chosen company (today's row selection that drives the stage cards) is the selection: head
  `<company>`, `<percent>%`, `<n> to review`; `Trace` lists that company's calls, refetched every `POLL_MS` (3 s) while
  the run is running or pending (as Monitor polls today), newest last; while the run is running the newest line has
  `--arp-run-wash` and a blue time.
- **Argus Overview**: `.ov-side` goes. With no run picked the selection is the oldest open value (`oldestItem`, what
  `DecisionPanel` shows today) with the same head, buttons and tabs as on Review. Pressing a run's id (`span.ov-id`, now
  a button for a run row; a batch row's id stays plain text) picks that run: head `<run id>` and its label; `Checks` lists its open items by review reason, one line per
  reason code: the reason in words with a capital first letter (`ROUTE_REASON` in `lib/routeReasons.ts`, exported;
  a code it lacks reads as the code with `_` as spaces) and the count, highest count first; `Trace` its last 20 calls (`GET /api/runs/<run>/calls`), newest last. `Escape` with
  the focus in the run list returns to the oldest open value.
- **Tests slice 4 may change** (rule above): `.ov-side`, `DecisionPanel`'s place on Overview, Monitor's call list place.
  Known files: `frontend/tests/ArgusOverview.test.tsx`, `AppLayoutParts.test.tsx`, `ArgusMonitor.test.tsx`.

## Acceptance

Settings for every row: e2e stack (`backend/scripts/e2e_stack.sh up`; it holds no Argus runs or ledger, so rows that
need them intercept the API as named); viewport 1680 × 900 unless given (the panel is open by default from 1600 px); `localStorage` empty at start unless given;
signed in as `t_approver1`; browser time zone `Europe/Berlin`; where a row asks a question, `POST /api/agent/turns` is
intercepted to answer one turn (`thread_id` `T1`, answer `A`). "AC-72 data" means app-layout-linear AC-72's intercepts
(run R, 4 value items) with these additions: item 1's payload `company_id` `C1`, `field_id` `F1`; item 2's context
`field_definition.description` `Scope 1 emissions in t CO2e`. "Ledger data" means `GET /api/argus/ledger/C` intercepted
with name `Acme`, runs `R1` (`1 Dec`) and `R2` (`2 Nov`), and one row `field` `Scope 1`, `field_id` `F`, values
`{"2024": 11.0, "2025": 12.5}`, plus `GET /api/argus/ledger/C/source?field_id=F&year=2025` intercepted with `run_id`
`R1`, `value` 12.5, `unit` `Mt CO2e`, one `evidence` entry with `page` 41 and `quote` `Scope 1 emissions were 12.5 Mt`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | — | Open `#/history` | One `aside.ctx-panel` labelled `Context`; its width is 440 ± 0.5 px; its right edge at 1680 ± 0.5; `main#main`'s right edge at 1240 ± 1; the tablist holds exactly one tab, `Ask`, selected | holdout |
| AC-1b | 1 | Viewport 1680 × 600 | Open `#/history`, scroll the window to its end | The panel's top is 0 ± 0.5 and its bottom 600 ± 0.5 | holdout |
| AC-2 | 1 | — | Open `#/history`, press `Close panel` | No `aside.ctx-panel` in the DOM; `main#main`'s right edge at 1680 ± 1; the status line holds a button `Open panel`; `localStorage["arp.ctxPanel"]` parses to `open: false` | holdout |
| AC-3 | 1 | `localStorage["arp.ctxPanel"]` = `{"width":440,"open":false}` | Open `#/home` | No `aside.ctx-panel`; press `Open panel`: the panel is there, 440 ± 0.5 px, and the key parses to `open: true` | holdout |
| AC-4 | 1 | — | Open `#/history`, drag `div.ctx-grip` 200 px to the left | The panel is 640 ± 2 px wide; `aria-valuenow` of the grip is the width rounded; after a reload it is still 640 ± 2 | holdout |
| AC-5 | 1 | — | Drag the grip 600 px left, then (new page load) 600 px right | Widths 720 ± 0.5 then 320 ± 0.5 | holdout |
| AC-6 | 1 | Focus on the grip, width 440 | Press `ArrowLeft` twice, then `ArrowRight` once | Width 456 ± 0.5 | holdout |
| AC-7 | 1 | Focus on the sidebar's `Home` link, panel open | Press `Ctrl+Alt+B`, then again | First: no `aside.ctx-panel`; second: the panel is back | holdout |
| AC-7b | 1 | Panel open on `#/history`, focus in the main area | Press `Escape` | The panel is still open | holdout |
| AC-8 | 1 | — | Press `Ctrl+B` on `#/history` | `div.app-shell-linear` has class `app-shell-nav-icons`; `nav.app-sidebar` is 64 ± 0.5 px wide; `localStorage["arp.nav"]` = `"icons"` | holdout |
| AC-8b | 1 | The same | Read the sidebar | Every `.app-row-label` has a bounding box of at most 1 × 1 px | holdout |
| AC-8c | 1 | The same | Reload | Still 64 ± 0.5 px; press `Ctrl+B`: 240 ± 0.5 px and `arp.nav` absent | holdout |
| AC-9 | 1 | — | Press `Collapse sidebar` at the sidebar's foot | `nav.app-sidebar` is 64 ± 0.5 px wide; the button now reads `Expand sidebar` | holdout |
| AC-9b | 1 | Viewport 1024 × 800 | Open `#/history`, press `Ctrl+B` | No button `Collapse sidebar` or `Expand sidebar`; `nav.app-sidebar` is 64 ± 0.5 px wide before and after; `arp.nav` absent | holdout |
| AC-10 | 1 | `localStorage["arp.ctxPanel"]` = `{"width":440,"open":false}` | On `#/home` press `/` | The panel is open on `Ask`; the `textarea` labelled `Question` has focus; the context line reads `Everything you can see` and `Home` | holdout |
| AC-11 | 1 | Ledger data | Open `#/home`, `#/history`, `#/argus`, `#/argus/ledger/C`, `#/taxonomy`, `#/valueChain`, `#/emergingThemes`, `#/theme`, `#/rdLab` | None holds an `aside.ask-drawer`, an `aside.ask-panel`, an `input` whose `aria-label` starts with `Ask about` outside `aside.ctx-panel`, or a button `Chat with documents` | holdout |
| AC-11b | 1 | Slice 1 PR head | Search `frontend/src` | No file `components/PinnedAsk.tsx`; no `.tsx`/`.ts` file imports `PinnedAsk`; no CSS selector contains `.ask-drawer` or `.ask-panel` followed by a character other than `-` | unit |
| AC-12 | 1 | Ledger data, panel open on `Ask`, empty chat | Open `#/argus/ledger/C`, ask `q` | The context line reads `Argus View` and `Company`; the POST to `/api/agent/turns` has `context` `{"workspace":"argus","company_id":"C"}` | holdout |
| AC-12b | 1 | Panel open on `Ask`, empty chat, on `#/home` | Go to `#/rdLab` | The context line reads `Theme Lab` and `Workspace` without pressing `Use this page` | holdout |
| AC-12c | 1 | Panel open on `Ask`, one answered question asked on `#/home` | Go to `#/rdLab` | The context line still reads `Everything you can see` and `Home`; press `Use this page`: `Theme Lab` and `Workspace` | holdout |
| AC-12d | 1 | The shell's chat holds one answered question | Call decision 7 (b)'s entry point with context `{"workspace":"argus","run_id":"R","company_id":"C1"}` and text `About Acme, Scope 1, 2025: ` | The panel is open on `Ask`; the chat has no turns; the composer holds that text and has focus; the next ask posts that context; the earlier chat is listed under `Chats` | unit |
| AC-13 | 1 | Viewport 1024 × 800, `localStorage["arp.ctxPanel"]` = `{"width":440,"open":true}` | Open `#/history` | No `aside.ctx-panel`; press `/`: the panel shows, `position` computed `fixed`, right edge 1024 ± 0.5, `main#main` keeps its width from before; `Escape`: the panel is gone; the key still parses to `open: true` | holdout |
| AC-13b | 1 | Viewport 1440 × 900, `localStorage` empty | Open `#/history` | No `aside.ctx-panel`; `div.app-shell-linear` has no class `app-shell-ctx`; `main#main`'s right edge at 1440 ± 1; `document.documentElement.scrollWidth` ≤ 1440; the status line holds a button `Open panel`. Press it: the panel shows, `position` computed `fixed`, right edge 1440 ± 0.5, `main#main` keeps its width from before; `Escape`: the panel is gone; `localStorage["arp.ctxPanel"]` still holds no `open: true` | holdout |
| AC-14 | 1 | Viewport 390 × 844 | Press `/` on `#/home` | The panel is 390 ± 0.5 px wide; `document.documentElement.scrollWidth` ≤ 390 | holdout |
| AC-15 | 1 | — | Open `#/welcome`, press `/` | No `aside.ctx-panel` (the landing page has no app shell) | holdout |
| AC-16 | 1 | Chat with one answered question in `Ask` on `#/home` | Go to `#/history` | The panel still shows that question and answer | holdout |
| AC-17 | 1 | — | Open `#/history` in Marine and in Schneeweiß | `aside.ctx-panel`'s computed `background-color` equals a probe styled `background: var(--arp-rail)`; its `border-left-color` equals a probe styled `color: var(--arp-line)`; `border-left-width` 1px | holdout |
| AC-17b | 1 | 1680 and 1920, Marine and Schneeweiß | Compare `#/history` with the panel open on `Ask`, and `#/argus/review` (slice 2 on) with an item chosen, against the wireframe | Three columns as in the wireframe; no thick one-sided bar; the selected tab underlined in ink | evaluator |
| AC-18 | 1 | AC-72 data; item 1's context has 3 `evidence` entries and its `value.citations` 3 matching entries with `passage_id` `chk_doc_0a1b2c3d4e5f6a7b8c9d_000412` and `match_score` 0.81 | Open `#/argus/review/R`, read the Passages list of item 1 | Each passage button's `p. …`, quote and score spans have pairwise non-intersecting bounding boxes; the button's text does not contain `chk_`; its `title` contains `chk_doc_0a1b2c3d4e5f6a7b8c9d_000412` | holdout |
| AC-19 | 1 | Slice 1 PR head | Run the repo's frontend and backend suites | All pass; every changed test is listed in the PR with its AC row and asserts something slice 1 removes or moves | unit |
| AC-19b | 2 | Slice 2 PR head | The same | The same, for slice 2 | unit |
| AC-19c | 3 | Slice 3 PR head | The same | The same, for slice 3 | unit |
| AC-19d | 4 | Slice 4 PR head | The same | The same, for slice 4 | unit |
| AC-20 | 2 | AC-72 data | Open `#/argus/review/R` | The panel head holds the first item's company, field and value, and buttons `Approve`, `Override`, `Reject`; tabs `Source`, `Checks`, `Trace`, `Ask` in this order, `Source` selected | holdout |
| AC-21 | 2 | The same | Press `J` | The second row is chosen (`--arp-sel` background); the panel head shows the second item | holdout |
| AC-21b | 2 | The same, panel closed (`Close panel`) | Press `J` | No `aside.ctx-panel`; the second row is chosen | holdout |
| AC-22 | 2 | The same, `Checks` selected | Press `J` | `Checks` is still selected and holds `Scope 1 emissions in t CO2e` | holdout |
| AC-23 | 2 | The same, context of item 1 with `failed_checks` `[{"plain":"Unit is not allowed","severity":"high"}]`, `confidence` `{final:0.5, extractor:0.6, verifier:0.4, auto_accept_min:0.8}`, one decision `{"decision":"approve","role":"approver","decided_at":"2026-12-13T05:00:00Z"}` | Select `Checks` | It shows `Unit is not allowed`, `0.50`, `0.60`, `0.40`, `0.80`, and one decision line with `approve`, `approver` and `06:00` | holdout |
| AC-24 | 2 | The same, `GET /api/runs/R/calls?company_id=C1&field_id=F1` answers 2 calls (`extract`, `claude-sonnet-5-5`, 3.2 s, $0.04, `2026-12-13T05:47:10Z`; `check`, `claude-opus-5-5`, 2.1 s, $0.03, `2026-12-13T05:50:02Z`) | Select `Trace` | Two lines, in this order, reading `06:47:10 Extract claude-sonnet-5-5 3.2 s $0.04` and `06:50:02 Check claude-opus-5-5 2.1 s $0.03` (whitespace collapsed); exactly one calls request, with these `company_id` and `field_id` | holdout |
| AC-25 | 2 | The same | Press `A` / `R` / `O` then type `61.0` and confirm | The requests of app-layout-linear AC-75, AC-76, AC-77 (unchanged) | holdout |
| AC-26 | 2 | The same | Approve the first row | It leaves the table; the second row is chosen and in the panel | holdout |
| AC-26b | 3 | The same, then `Checks` selected on item 1 of the Review, then ledger data | Open `#/argus/ledger/C` (slice 3 on), press the 2025 cell of `Scope 1` | `Source` is selected (`Checks` does not exist there) | holdout |
| AC-27 | 2 | `GET /api/review/items` intercepted with 2 `extraction` value items of run R (confidence 0.7 and 0.4) and 1 `theme` item of run T, kind `value`, no confidence (confidences in `payload.field.confidence`); every item's `GET /api/review/runs/<run>/items/<key>/context` intercepted with `etag` `E1`, no `evidence`, no `failed_checks`, no `decisions` | Open `#/review` | `h1` reads `Needs you`; the table has 3 rows, in this order: confidence 0.4, 0.7, the theme item; the `Show` select's first option reads `All runs (3 items)`; no `.review-item` card in the DOM | holdout |
| AC-28 | 2 | The same | Choose the `theme` row | Its `Field` cell reads `Thematic universe · Value`; the panel head's `button[data-decision]` values are exactly `approve`, `correct`, `reject`, `escalate`; no `Override` button; tabs `Checks`, `Ask` | holdout |
| AC-29 | 2 | The same, `theme` row chosen, focus on the table | Press `A` | The panel head's `button[data-decision="approve"]` has `aria-pressed="true"` (as `A` did on Needs you); no decision request is sent yet | holdout |
| AC-29b | 2 | The same, `POST /api/review/runs/T/items/<key>/decision` intercepted with 200 `{"state":"final"}` | Press `A`, then the form's `Submit` | Exactly one POST to `/api/review/runs/T/items/<key>/decision`, its body with `decision` `approve` and `context_etag` `E1`; no request to `/api/themes/…`; the theme row leaves the table; the first option reads `All runs (2 items)` | holdout |
| AC-30 | 2 | The same as AC-27 | Choose `Show` → run T | The table has 1 row | holdout |
| AC-31 | 2 | The same as AC-27 | Open `#/review/extraction/R` | The `Show` select's value is `extraction/R`; its selected option reads `Data-point extraction: R (2)` | holdout |
| AC-32 | 2 | `GET /api/review/items` with 2 `transition_barrier_derivation` items of run B | Open `#/review` | A button `Bulk accept (2)` whose top is above the table's top | holdout |
| AC-33 | 2 | AC-72 data plus one item of kind `conflict` in run R | Choose it on `#/argus/review/R` | No link `Decide in Needs you →`; the panel head's `button[data-decision]` values are exactly `reject`, `approve`, `escalate` | holdout |
| AC-34 | 2 | app-layout-linear AC-73, AC-74, AC-78, AC-79, AC-80 | Run them with the source pane read inside the `Source` tab | They pass | holdout |
| AC-35 | 2 | Demo pack imported, Marine and Schneeweiß, 1680 | Decide three items on `#/review` with keys only (`J`, `A`, `R`) | Each decision is one request; the focus stays in the table; after the next poll the amber count in the sidebar's `Needs you` has dropped by the number of those items that became final (under four-eyes review an item first decided by this person stays open for a second reviewer, so the count may not drop) | evaluator |
| AC-36 | 3 | A `RunStore` fixture with company C and two runs with accepted values for field `F` (`Scope 1`) | `build_ledger` | Every row has `field_id`; the `Scope 1` row's is `F` | unit |
| AC-37 | 3 | The same; run R2 (newer) reported 2025 = 12.5 `Mt CO2e`, run R1 reported 2024 = 11 000 000 `t CO2e` with canonical values | `GET /api/argus/ledger/C/source?field_id=F&year=2024` | 200; `run_id` `R1`; `value` 11.0 and `unit` `Mt CO2e` (the ledger cell); `reported_value` 11000000, `reported_unit` `t CO2e`; `evidence` holds the fixture's quote and page | unit |
| AC-37b | 3 | The same; run R1's 2024 value has no canonical value | `…/source?field_id=F&year=2024` | `value` and `unit` equal `reported_value` and `reported_unit` | unit |
| AC-37c | 3 | The same; R1's 2024 value corrected by a person to 10.9 `Mt CO2e` | `…/source?field_id=F&year=2024` | `reported_value` 10.9, `reported_unit` `Mt CO2e`, `value` 10.9 | unit |
| AC-37d | 3 | AC-37's fixture plus a 2023 value in `kt CO2e` with no canonical value | `…/source?field_id=F&year=2024` | `value` 11.0, `unit` `Mt CO2e` (the other cells still convert) | unit |
| AC-38 | 3 | The same | `…/source?field_id=F&year=1999`, then `…?field_id=nope&year=2025` | Both 404 with detail `No value for this field and year` | unit |
| AC-39 | 3 | — | `GET /api/argus/ledger/nope/source?field_id=x&year=2025` on the e2e stack | 404 with detail `Company not found` | holdout |
| AC-40 | 3 | — | The same request without an `Authorization` header and with `Origin: http://other.example` | 401 with detail `Missing or invalid bearer token` | holdout |
| AC-41 | 3 | Ledger data | Open `#/argus/ledger/C`, press the 2025 cell of `Scope 1` | The panel head reads `Scope 1 · 2025` and `12.5 Mt CO2e`; tabs `Source`, `Trace`, `Ask`, `Source` selected; the marked quote reads `Scope 1 emissions were 12.5 Mt` | holdout |
| AC-42 | 3 | The same | Select `Trace` | One request `GET /api/runs/R1/calls` with `company_id=C` and `field_id=F` | holdout |
| AC-43 | 3 | The same | Read the panel head | The chart `svg[role=img]` in `header.ctx-head` has exactly 2 `circle` elements | holdout |
| AC-43b | 3 | Ledger data | Open `#/argus/ledger/C` without pressing a cell | The panel head reads `Acme`; the tablist holds exactly `Ask`; press the field name `Scope 1`: head `Scope 1 · 2025` | holdout |
| AC-44 | 3 | Ledger data | Read the ledger page | No `.argus-ledger-side`; the Ratings card is in `main#main` after the KPIs and before the `Ledger sections` tablist; a cell that reads `open` is not a `button` | holdout |
| AC-45 | 3 | `GET /api/argus/ledger/C` intercepted as app-layout-linear AC-82 | Open `#/argus/ledger/C` | app-layout-linear AC-82's KPIs and order are unchanged | holdout |
| AC-46 | 3 | — | `ledgerCsv` and the ledger CSV download | Unchanged (no `field_id` column) | unit |
| AC-47 | 4 | `GET /api/runs` with run R `running`; `GET /api/runs/R/progress` with companies C1, C2 (name `Beta`, `percent` 60), C3; `/api/runs/R/attempts` empty; `/api/review/items?run_id=R` empty; `GET /api/runs/R/calls?company_id=C2` with 3 calls | Open `#/argus/monitor/R`, choose C2 | The panel head reads `Beta`, `60%` and `0 to review`; `Trace` is selected and lists 3 lines, newest last; the last line's computed `background-color` equals a probe styled `background: var(--arp-run-wash)` | holdout |
| AC-48 | 4 | The same | Wait 4 s | At least one more `GET /api/runs/R/calls?company_id=C2` request | holdout |
| AC-49 | 4 | The same, R `completed` | Choose C2 | No line has the run-wash background; no further calls request after 4 s | holdout |
| AC-49b | 4 | The same as AC-47 | Read Monitor | A link `Open inspector` to `#/argus/inspector/R` | holdout |
| AC-50 | 4 | `GET /api/runs` with completed extraction run R (created 2026-12-01); `GET /api/argus/runs` with `{"runs":[R as a completed extraction run, `review_count` 4, 3 companies],"next_cursor":null}`; `GET /api/review/items` with AC-72's 4 items | Open `#/argus` | No `.ov-side`; the panel head shows the item `oldestItem` picks (the one with the smallest `item_key`) with `Approve`, `Override`, `Reject`; tabs `Source`, `Checks`, `Trace`, `Ask` | holdout |
| AC-51 | 4 | The same, `GET /api/runs/R/calls` with 25 calls | Press the id of run R | Head's title line reads `R` and its detail line the label Overview's run list shows for R; tabs `Checks`, `Trace`, `Ask`; `Checks` lines read `The verifier disagrees 2`, then `Extraction failed 1` and `Low confidence 1` (ties in any order) | holdout |
| AC-51b | 4 | The same | Select `Trace` | 20 lines; the last is the newest of the 25 calls | holdout |
| AC-52 | 4 | The same | Press `Escape` with the focus in the run list | The panel head shows that smallest-`item_key` item again | holdout |
| AC-53 | 4 | The same | Press the `4 to review` link of run R | The page is `#/argus/review/R` | holdout |
| AC-54 | 4 | 1680, Marine and Schneeweiß, demo pack imported | Use Monitor and Overview with the panel, compare with the wireframe's Monitor view | Trace lines readable, the current line highlighted, no blinking cursor | evaluator |
| AC-54b | 1 | — | Open `#/themes` | An input labelled `Ask about Themes` outside `aside.ctx-panel` (the banner stays) | holdout |
| AC-55 | 1 | `GET /api/review/items` with AC-72's 4 items, `GET /api/runs` with run R | Open `#/home` | Home's decision panel with a button `Approve` is in `main#main` (Home unchanged) | holdout |
| AC-56 | 1 | — | Read the status line on `#/history` | Its key hints end with `/ ask` | holdout |

Must not change: the decision API and its requests (AC-25), the review keys (AC-21, AC-25, AC-29), the Ask chat's
behaviour (AC-19), the ledger's KPIs and CSV (AC-45, AC-46), Monitor's polling interval (AC-48), Monitor's inspector
link (AC-49b), Home's decision panel (AC-55), the status line's ask hint (AC-56), the Themes ask banner (AC-54b).

### Earlier rows this spec supersedes

- `app-a1b-layout`: AC-41, AC-41b, AC-42, AC-42b, AC-43, AC-44 (the drawer's element, size, push and focus return; now
  AC-1, AC-2, AC-10, AC-13, AC-14), AC-55 and AC-55b (`aside.ask-panel` stays on the ledger; now AC-11, AC-12), AC-58
  (drawer pictures; now AC-17b), AC-72 (agent mark in the drawer header: it moves to the `Ask` tab's first line; the
  test-writer retags it to `aside.ctx-panel`). AC-45 to AC-49b, AC-51 to AC-54, AC-56, AC-56b, AC-57b keep their meaning with "the
  drawer" read as "the panel's `Ask` tab"; their tests are retagged from `aside.ask-drawer` to `aside.ctx-panel`.
- `app-layout-linear`: AC-47 (`aside.ask-panel` behind a button: no such panel any more; AC-11), AC-81 (Review compared
  with `review-*.png`: the source pane now sits in a tab; AC-17b).
- `app-a1b-layout` AC-50 (an empty chat opened on Home keeps `Everything you can see` on `#/rdLab`): replaced by AC-12b
  and AC-12c (decision 7).
- `desk-uploads-ledger`: AC-45 (read inside `.ov-side`, which goes; the `Chat with documents` part is AC-11).
- `rd-lab-target-state`: AC-11 (an `aside[aria-label="Ask ARP"]` on `#/taxonomy`, `#/valueChain`, `#/designStrategy`;
  now AC-11) and AC-17 (`PinnedAsk.test.tsx` unchanged: the component goes in slice 1, its test with it).
- `agent-panel`: AC-21 (Argus Start's pinned panel header `Ask ARP` / `about Argus`; now the `Ask` tab, AC-11).
- Any other earlier row that asserts a `PinnedAsk` (`aside[aria-label="Ask ARP"]` or an `Ask about …` input outside the
  panel, other than the Themes banner): the test-writer lists it in the holdout PR and retires it with a reason.
- Needs you card rows in earlier specs that address `.review-item` or `#/review`'s card list: the test-writer lists
  them in the holdout PR and retires them with a reason (the card list goes in slice 2; AC-27 to AC-33 replace them).
