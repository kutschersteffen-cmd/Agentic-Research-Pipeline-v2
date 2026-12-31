---
version: alpha
name: Agentic Research Platform
description: "A Linear-style research workbench in two palettes, Marine (dark, default) and Schneeweiß (light): one sidebar, calm ink on a quiet ground, and amber only where a person must act."
colors:
  primary: "#2B6CD9"
  on-primary: "#FFFFFF"
  ground: "#08090A"
  rail: "#0F1011"
  wash: "#050606"
  band: "#0F1011"
  hover: "#141516"
  selection: "#23252A"
  line: "#202122"
  ink: "#EAF1F7"
  ink-2: "#A8B0BD"
  ink-3: "#8B94A7"
  ghost: "#0F1011"
  ghost-edge: "#34343A"
  card: "#0F1011"
  card-edge: "#23252A"
  teal: "#5C9BF5"
  amber: "#F0A06E"
  amber-dot: "#EC844A"
  red: "#F06A7D"
  green: "#6FD08C"
  run: "#8FB4F0"
  focus: "#A9C3EE"
  segment-edge: "#4A4B52"
  segment-line: "#6A6B73"
  chip: "#23252A"
  tint: "#0F1011"
  paper: "#f5f2ea"
  paper-ink: "#1b1a17"
  paper-mark: "#F2DFB2"
  light:
    primary: "#2B6CD9"
    on-primary: "#FFFFFF"
    ground: "#FFFFFF"
    rail: "#FBFBFB"
    wash: "#F6F6F6"
    band: "#F8F8F8"
    hover: "#F4F4F4"
    selection: "#EDEDEF"
    line: "#E9E8EA"
    ink: "#071426"
    ink-2: "#455B6E"
    ink-3: "#526577"
    ghost: "#FFFFFF"
    ghost-edge: "#D7D6D9"
    card: "#F8F8F8"
    card-edge: "#D7D6D9"
    teal: "#1F66D1"
    amber: "#9A5218"
    amber-dot: "#D2731F"
    red: "#C8281E"
    green: "#1A7A2F"
    run: "#2A4FB0"
    focus: "#1F3A8A"
    segment-edge: "#C4C3C8"
    segment-line: "#8B8A91"
    chip: "#F0F0F0"
    tint: "#F4F4F4"
    paper: "#FAF8F3"
    paper-mark: "#F6E2B3"
typography:
  page-title:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 14.5px
    fontWeight: 600
    lineHeight: 1
    letterSpacing: -0.015em
  landing-headline:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 56px
    fontWeight: 600
    lineHeight: 1.02
    letterSpacing: -0.03em
  section-title:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 1.3
  control:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 14px
    fontWeight: 500
    lineHeight: 1.45
  content:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.5
  body:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 1.45
    letterSpacing: -0.008em
  sidebar:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.2
  label:
    fontFamily: "Geist Mono, ui-monospace, monospace"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 1.3
  group-title:
    fontFamily: "Geist Mono, ui-monospace, monospace"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 1.3
    letterSpacing: 0.06em
  excerpt:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 1.6
rounded:
  xs: 2px
  check: 4px
  sm: 8px
  md: 8px
  lg: 12px
  pill: 999px
spacing:
  s-0_5: 2px
  s-1: 4px
  s-1_5: 6px
  s-2: 8px
  s-3: 12px
  s-4: 16px
  s-6: 24px
  s-8: 32px
  s-12: 48px
  page-bar: 44px
  sidebar: 52px
  workspace-pane: 228px
  context-panel: 340px
  phone-bar: 56px
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.sm}"
    height: 32px
    padding: 0 10px
  button-primary-light:
    backgroundColor: "{colors.light.primary}"
    textColor: "{colors.light.on-primary}"
    rounded: "{rounded.sm}"
    height: 32px
  button-ghost:
    backgroundColor: "{colors.ghost}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: 32px
  button-ghost-light:
    backgroundColor: "{colors.light.ghost}"
    textColor: "{colors.light.ink}"
    rounded: "{rounded.sm}"
  sidebar:
    backgroundColor: "{colors.rail}"
    textColor: "{colors.ink-2}"
    width: "{spacing.sidebar}"
  sidebar-light:
    backgroundColor: "{colors.light.rail}"
    textColor: "{colors.light.ink-2}"
  sidebar-row-current:
    backgroundColor: "{colors.selection}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: 30px
  sidebar-row-current-light:
    backgroundColor: "{colors.light.selection}"
    textColor: "{colors.light.ink}"
    rounded: "{rounded.sm}"
  needs-you-count:
    backgroundColor: "{colors.amber}"
    textColor: "{colors.ground}"
    rounded: "{rounded.pill}"
    height: 18px
  needs-you-count-light:
    backgroundColor: "{colors.light.amber}"
    textColor: "{colors.light.ground}"
    rounded: "{rounded.pill}"
  card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: 14px 16px
  card-light:
    backgroundColor: "{colors.light.card}"
    textColor: "{colors.light.ink}"
    rounded: "{rounded.lg}"
  filter-chip:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.pill}"
    height: 30px
  input:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: 32px
    padding: 0 10px
  input-light:
    backgroundColor: "transparent"
    textColor: "{colors.light.ink}"
    rounded: "{rounded.sm}"
  status-running:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.run}"
  status-running-light:
    backgroundColor: "{colors.light.ground}"
    textColor: "{colors.light.run}"
  status-failed:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.red}"
  status-failed-light:
    backgroundColor: "{colors.light.ground}"
    textColor: "{colors.light.red}"
  status-done:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.green}"
  status-done-light:
    backgroundColor: "{colors.light.ground}"
    textColor: "{colors.light.green}"
  link:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.teal}"
  link-light:
    backgroundColor: "{colors.light.ground}"
    textColor: "{colors.light.teal}"
  evidence-paper:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.paper-ink}"
    typography: "{typography.excerpt}"
    rounded: "{rounded.sm}"
---

# Design System: Agentic Research Platform

## Overview

**Creative North Star: "The Annotated Report", in a Linear-style workbench**

ARP is a calm workbench for teams that run long agent pipelines and ratify what the agents propose. It reads like a well-kept research report: ink on a quiet ground, one engineered sans, and every number traceable to the page it came from. The sidebar and a workspace pane on the left carry the navigation, a context panel stands on the right; there is no top bar. One colour, amber, is reserved for what a person must look at: a decision waiting on them, or a warning. When nothing waits and nothing warns, no amber appears.

There are two palettes for the whole app: Marine (dark, the default) and Schneeweiß (light), switched by Theme under More. Since 2026-12-24 the surfaces and lines of both are near-neutral greys, taken from Linear; the name Marine is older. Blue marks actions, links and running work, not the ground. Both are the same `--arp-*` tokens in `frontend/src/index.css` with different values; the front matter lists Marine at the top level and Schneeweiß under `colors.light`. Older screens read the legacy variables (`--bg`, `--panel`, `--accent`, `--hi`, …), which map onto the `--arp-*` tokens, so every screen follows the switch. What a screen holds and how it is laid out comes from its newest spec or agreed canvas. Colours, type sizes, corners, buttons and cards come from this file: where a spec or canvas from before 2026-12-24 gives another value for one of these (`2026-12-06-landing-linear.md`, `2026-12-06-app-layout-linear.md`, `2026-12-14-research-workbench.md`), this file wins. Its layout sizes still hold where this file says nothing.

**Key Characteristics:**
- Marine and Schneeweiß app-wide, one sidebar, amber reserved for 'a person must act' and warnings.
- Status colours (green / red / blue for running) describe runs and ratings, never the person-must-act state.
- Depth from ground, rail and card steps plus hairlines; nothing on the page takes a shadow, only floating layers.
- Geist for titles, figures, column heads and reading; Geist Mono for IDs, code and the figures of a table; a serif only for quoted source text. All fonts are self-hosted.
- Home leads with what needs a decision, then the five workspaces and today's runs; everything else is reached from the rail.
- The Orb, a black hole, stands for the agents.

## Users and principles

**Users.** Primary: a stewardship and ESG team at an asset manager, who run engagement, decide proxy votes and assess transition plans and barriers. The research functions (thematic universes, extraction, portfolio analysis) serve them and adjacent analysts, and are secondary.

**Operating context.** ARP is often screen-shared in committees and client meetings, and used on phones, laptops, wide screens and projectors. Phone use is real: checking a run, a stalled issue or a pending vote away from the desk.

**Principles.**
1. Provenance over polish: a figure without its source is unfinished.
2. Propose, never apply: automation suggests, a named person decides.
3. Show the uncertainty: guesses, gaps and rank ranges are surfaced, never smoothed away.
4. Legible in the room: the screen must read when shared, to people who did not drive it.
5. Same truth at every size: a phone shows fewer things, never a different or less-sourced answer.

**Terms to keep.** run, Inbox (everything that waits on a person), grounded / ungrounded citation, ratify, calibration, escalation stage, walk / talk, tier.

**Evidence and accessibility.** No customers, testimonials, benchmarks or pricing exist; none may be invented. WCAG 2.1 AA is the working bar, plus projector and screen-share legibility.

## Colors

Read every colour from a token (`var(--arp-ink)`, `var(--arp-amber)`, or a legacy variable that maps onto one). A hard-coded hex breaks one of the two palettes.

### Ground and surfaces
- **Ground** (`--arp-ground`, legacy `--bg`; Marine #08090A, Schneeweiß #FFFFFF): the page.
- **Rail** (`--arp-rail`, legacy `--sidebar-bg`): the sidebar, the workspace pane, the context panel and the phone bar.
- **Wash** (`--arp-wash`): the quietest step beside the ground, today only behind the table heads in StewardIQ. Cards take the card tone, not the wash.
- **Band / card** (`--arp-band` = `--well`, `--arp-card` = `--panel`): wells, the panels of older screens and every card (`data-box`): a grey surface one small step from the page, plus the card edge.
- **Hover** and **Selection** (`--arp-hover`, `--arp-sel`): row hover; the current sidebar row and selected items.
- **Line** (`--arp-line`): hairlines and dividers. **Card edge** (`--arp-cardEdge` = `--panel-border`) and **ghost edge** (`--arp-ghostEdge` = `--panel-border-strong`): card borders, ghost buttons, the hover edge.
- **Field edge** (`--arp-segLine` = `--field-border`): form fields only; it clears 3:1 on the field and the page (WCAG 1.4.11), which the hairline does not.

### Text
- **Ink** (`--arp-ink` = `--text`): titles, values, the current sidebar row.
- **Ink 2** (`--arp-ink2` = `--muted`): body copy, sidebar rows, labels; ≥4.5:1 on ground, rail and selection.
- **Ink 3** (`--arp-ink3`): group titles, meta lines, counts that don't need you.
- **Secondary text** (`--text-2`): page intros and descriptions on older screens.

### Actions
- **Primary button** (`--arp-btn` with `--arp-onBtn`): mid blue #2B6CD9 with white text in both palettes. White text belongs on this fill only; text on an amber, red or data fill is `--arp-ground`.
- **Ghost button** (`--arp-ghost`, `--arp-ghostEdge`, ink text).
- **Accent** (`--arp-teal` = `--accent`; mid blue, #5C9BF5 in Marine and #1F66D1 in Schneeweiß, the token name is older): links and done steps, on every screen. Never a button fill. It stands near the agent blue (`--arp-run`), so running work always carries its word or moving icon, never the colour alone.
- **Petrol** is a data colour only: `--cat-1` in charts, and `--arp-fill` for rising and cooling themes on the radar, where new themes take the agent blue.
- **Focus** (`--focus-ring`): a 3px ring in the accent at 45%, directly at the control, on every link, button and field on `:focus-visible`. A control with an edge shows that edge in the full accent too, so the focus reaches 3:1. In toggle bars, tabs and scrolling lists, which cut what stands out, the ring lies inside.

### Signal and status
- **Signal Amber** (`--arp-amber` = `--hi`, `--warn`, `--await-edge`; text-safe in both palettes; `--arp-amberDot` for dots): the Inbox count, waiting items, warnings. Its wash (`--await`) backs waiting tiles and pending banners.
- **Status** (`--arp-green` = `--high`, `--arp-red` = `--low`, `--arp-run` = `--run` agent blue, `--neutral`): run status, escalation stage, H/M/L ratings. A rating or status is its word with an 8px square in the colour, never a filled block or a framed tag. The middle rating is an outlined square, not a yellow, which stood too close to the amber of open work; `--mid` yellow only marks a passage in source text. A finished run is grey (`--arp-ink2`), because nothing is left to do; running, failed and waiting keep their colour (owner, 2026-12-31).

### Named Rules
**The One Signal Rule.** Amber means one thing only: a person must look, to decide or to read a warning. Never use it for branding, decoration, hover, focus of a normal control, or "running". When nothing waits and nothing warns, no amber appears anywhere on the screen. The Orb never takes amber (see The Orb Colour Rule). A proposed item's box is neutral; only its "Proposed" tag and the needs-you shape carry the signal, so a queue never turns into a wall of amber.

**The Orb Colour Rule.** The Orb is a black hole and its mark is drawn from it. At rest the matter takes the natural colours: white and blue on the side that comes towards us, dimmer and redder on the other (`--hole-1` to `--hole-5`, with a black core `--hole-core`). The whole matter takes the run colour only while an agent works; on the landing picture that is blue with bright clumps falling in, in the small mark a soft light that sweeps round the core. It is never amber: the left side is red so that it cannot be taken for the signal. The words beside the Orb, not the Orb, say that something waits for a person.

**Provenance Is Not Status.** Where a number came from (live, synthetic sample, portfolio holdings, not built) is shown with neutral marks: filled, half, ring, dashed ring. Metric numbers are ink. Green, yellow and red stay for status.

**The Status Is Not The Signal Rule.** Status colours describe runs and ratings. Red marks a failed run and also a Low (L) rating on Transition Barriers; that second use is a deliberate, confirmed exception, because the matrix reads as a traffic light. It never marks something waiting on a person.

**Mark Only What Waits.** In a table of values (Argus Results) a cell carries no word for its state: a value that waits for a person has a 6px amber dot (`--arp-amberDot`), before a figure and after a text; a settled one is plain ink. The state in words stands in the tooltip and in the panel, and the filter for open values carries the same dot as the key. Only "rejected" stays as a word, because its dash would read as "not found" (owner, 2026-12-31).

**Chart Colours.** Charts with categories use four slots, `--cat-1` to `--cat-4` (different values per palette; never amber, which is the signal; `lib/palette.ts` explains the validation). They are neither status nor signal. Board diagrams colour up to four flowchart groups with `--cat-1`, `--cat-4`, `--cat-2`, then `--muted`, never amber, because amber means a person must act.

**The Icon Accent Rule.** Every sidebar icon is drawn on a 24-unit grid with 1.5 px lines: a quiet base in `--arp-ink2` and exactly one accent element in `--arp-ink`. An icon takes a colour only from a status: amber on the Inbox's accent and on the status icon Waiting. The one exception is the icon of a page in a left pane, which has the page's own muted colour (`--page-violet`, `--page-sea`, `--page-plum`, `--page-moss`, `--page-slate`, never the colour of the page above it and the same colour wherever that page stands; `pageColor` in `icons.ts`), so that a page is found faster. Its status is a 7px dot on the icon, as on a workspace: amber when something waits for the person, else the run colour on such a page while a run goes. The tooltip of the page gives the numbers. The current row shows only its selection fill. A row that shows a count itself has no tooltip. The workspaces and the tab bars stay without a colour.

## Typography

**Sans:** Geist (system sans fallback), `--font-display`
**Mono:** Geist Mono, `--font-mono`
**Source Font:** Source Serif 4 (Georgia fallback), for quoted source text only
All three are self-hosted (`frontend/src/assets/fonts`); no page loads a font from another host.

**Character:** a report voice in one engineered sans. Titles and big figures are Geist with tight tracking; running text and controls are Geist; a monospace carries IDs, code and the figures in table cells; every other count uses Geist with `tabular-nums`, so data never shifts width. The serif is kept for text that comes from a document, so a quotation looks quoted.

### Hierarchy
The CSS scale tokens are `--text-xs` (13px), `--text-sm` (14px), `--text-base` (15px), `--text-md` (16px), `--text-lg` (22px) and `--text-xl` (24px).

- **Landing headline** (Geist 600, clamp(36px → 56px), 1.02, −0.03em).
- **Page title** (Geist 600, 14.5px, −0.015em) in the page bar, the same on every page (see The Page Bar Rule).
- **Section titles** (Geist 600, 16px); sub-titles 14px. Key figures 20px, 17 to 18px on object pages.
- **Tables:** cells Geist 14px with tabular numbers, column heads Geist 14px, weight 500, `--arp-ink`, no capitals, 40px high, stated once for every table in `styles/type.css`. The name of a column that sorts is a button (`SortHead`): two arrows, or one arrow for the direction it sorts in. Argus states the rest of its scale in `styles/argusType.css`.
- **Controls:** buttons, fields and selects Geist 14px (`--text-control`; fields 16px on touch, or iOS zooms); chips, toggle bars and the lines beside them 13px; tabs 14px.
- **Content** (Geist 400, 14px): table cells, cards, intros and running text on the workbench pages.
- **Body** (Geist 400, 15px, 1.45, `--track-body`): the base size of the page, for reading text that sets no size of its own. Help text stays at about 70ch.
- **Rail:** a 16px icon without a name; the name is a tooltip at its right. A touch screen has no hover and keeps the names, Geist 11px under the icon; the rows of More Geist 14px, a hairline between the pages and the tools.
- **Workspace pane** (the left column, `.wb-list`), one form in every workspace: the name in the 44px bar, group titles Geist 500 13px in `--arp-ink3`, one 30px row per screen in Geist 13px, the open screen on `--arp-sel`. No lines between rows, no second line under a name, no dot except the status dot on an icon; a count stands at the right end, 12px in `--arp-ink3`, or in amber when it counts what waits on a person (Argus: Open reviews). The first title or row stands on the line of the page bar, every row 30px under the one above. Pages in groups (`PaneRows.tsx`, Argus View and Theme Lab): first what is open now (Extraction, Theme) or the start page, `New` at the right end of the title where one can be started, a hairline between two groups. A page the work has not reached is grey, has no link and says so in its tooltip. A name that people gave (a project) stays on one line, cut with an ellipsis, with the full name in its tooltip; the count is never cut. On a phone every row and `New` are 44px high. The list of projects takes five rows at most, plus the open project: with more than five the last row is `All 27 projects`, which opens the searchable list and counts what waits in the projects not shown.
- **Label** (500, 13px, sentence case): step labels, table meta, the small head of a list; run IDs in mono. 13px is the floor for text people must read; the count on a badge (11px), keys, menu headings, tooltips (12px, `--text-2xs`) and meta notes (12px) are the only exceptions.
- Numbers in tables and tiles use `font-variant-numeric: tabular-nums`.
- **Figures stand right, text left,** head and cell alike (class `r`); a share has the same number of decimals all down its column.
- Company amounts read in billions from one billion up and in millions below, always with the unit (`716.9 USD bn`, `512 USD m`); amounts side by side in a row share one unit, the company list always uses billions, a table of extracted values always uses millions (`8,500 EUR m`; a bare `$` reads `USD` where the server knows the report or the company's country is US, else it stays `$`: `257 $ m`; the server finds the currency, `arp/core/amounts.py`), and the tooltip holds the stored amount. Use `valueText()` in `features/data_hub/companies/ledgerFormat.ts`.
- A small amount never reads as zero: a volume or share that is not zero but would round to `0.0` shows up to two significant digits (`EUR 0.03m`, `0.0042%`), and below 0.0001 the text is `<EUR 0.0001m` or `<0.0001%` (`formatVolume`, `formatShare`). A difference keeps one decimal place. Cash is not counted as a holding.

### Named Rules
**The Page Bar Rule.** Every page starts with one 44px bar (`.page-bar`, `--topbar-h`) that holds the title of the screen, on a page inside another one with the links to the pages above it in front (`PageBar`, `above`), and nothing else: no button, no drawing, no ids or counts. The links are Geist 14px in `--arp-ink2` with a small arrow after each; on a phone only the nearest one shows, and a long title is cut with an ellipsis. The bar and its line never change and never move, on any screen, also while the page scrolls. The same bar heads the left pane (the workspace name: the workspace's icon, 16px, then Geist 600, 10.5px capitals) and the right panel (the title of what it shows, with its expand and close buttons), so one line crosses all three, as in Theme Lab. Everything else is the first row under the line (`.page-sub`): what the screen shows (a run, an as-of date) at the left (`.page-what`), its buttons and filters at the right. The title sits at the same place on every page, so nothing that loads later can move it; while a page loads, its empty bar is already there.

**The Change Rule.** One name for one thing: a person who decides a value differently from ARP presses **Change** (`Change…` where a form follows) and afterwards the value is **Changed**; "Override" and "Overridden" are not used on Argus Review, Theme Lab Review or the shared decision bar. "Corrected value" stays the name of the field a person types into, and "Override" stays in Proxy Desk. Likewise a Theme Lab list is a **theme**, a signal's rise is its **Jump**, and a contact is logged with **Log contact**.

**The Serif Means Source Rule.** The serif is for text quoted from a source document (the evidence paper). Nothing else uses it.

**The Mono Means Data Rule.** Mono is for IDs, code and the figures in table cells. A label, a page number, a state or a sentence is never set in mono for a "technical" feel.

**The No Dots, No Capitals Rule.** Facts beside each other are held apart by space, never by a middle dot: `GAP` (`src/lib/gap.ts`, an em space) inside one text, `.facts` for separate facts. In a head, an option or a name read aloud a comma stands instead. Labels are in sentence case, never in small capitals. A link says where it leads in words and carries no arrow. The browser tab keeps its dots (`Page · Workspace · ARP`).

**No pixel type.** Geist Pixel Square (`--font-pixel`) is no longer used by any screen; don't bring it back without a spec.

- **Tracking by size band:** `--track-display` (−0.025em) for display sizes, `--track-title` (−0.015em) for card and section titles, `--track-body` (−0.008em) for body text. `kbd` and `code` keep normal tracking.

## Layout

**Shell.** One row of columns: the rail `nav[aria-label="Main"]` (52px, 84px on a touch screen), the workspace pane (`.wb-list`, 228px; Home and Inbox have none), `main#main`, and the context panel (`.ctx-panel`, 340px, 280 to 560px). Only the context panel can be dragged to another width: its grip shows a handle in the middle of its line (12 x 24px, six dots, `--arp-run` edge on hover, focus and drag). The rail holds the mark, the icons of the five workspaces and More; a name shows at the right of its icon when the mouse rests on it (0.12s) or the keyboard reaches it, and a touch screen shows it under the icon (11px). More has a list with everything else: Home, Inbox, Companies, Portfolios, Agent ARP, Theme, Account and the switches of both panes; More carries the Inbox count. A phone has a bar at the bottom instead. Each pane stands on `--arp-rail`, its head included, is as high as the window, scrolls on its own and is parted by a 1px `--arp-line`. The landing page (`#/welcome`) has no shell. Content uses the full width with 22px side padding (16px on a phone); there is no centred column. Grids add columns on wide windows instead of growing the cells. Tables have a fixed height and scroll inside their frame with a scrollbar; they never push the page sideways. The scrollbar is one rule for the whole app (`styles/scroll.css`): thin, `--arp-scroll`, always visible where something scrolls, and the page keeps its own bar so nothing shifts. A long table or list goes into `.scroll-box` (560px high) or `.scroll-page` (fills the window); its head stays in view from 760px. No list runs down the page: every list that grows with the data gets such a window, and one that can pass 10 rows also gets a search above it (`lib/useListSearch.tsx`). Several long lists of one kind share one window with group heads (`.scroll-groups`). On a phone a list keeps its window, a little lower than the screen, so the page can still be moved beside it.

**What the side panes hold.** In the five workspaces the left pane lists the screens, on every page of the workspace, so a person can always move on from there; in Portfolios and Agent ARP it lists the portfolios and the chats. The right panel holds only what belongs to the open screen: the source, the details, the checks and the decision for what is picked, and Ask ARP where the page offers it. It starts closed and opens with a pick, and stays open once the person opened it. It is open from the start where the source or the steps are the point of the page: Agent ARP, Reports, a page of the library, and Argus Results and Review, which open on the first value.

**Nothing jumps, nothing overlaps.** Heads, buttons, filters and search fields keep their place while content loads, while someone types and when the view changes. No text, button or edge lies over another, at any width; only floating layers (menus, windows, and the context panel below 1101px) lie over the page.

**Sizes.** From 1101px the context panel is a column that pushes the page; below that it lies over the page. The rail keeps its width. At 759px and less it becomes a 56px bar at the bottom, and the workspace pane is the page until a row is opened. `document.documentElement.scrollWidth` never exceeds the viewport width.

**Scrollbars** look the same wherever something scrolls and follow the theme: 10px wide, a round 6px thumb in `--arp-scroll` (dark #63666D, light #8F8E95), the track transparent. Set once in `styles/scroll.css`; no component styles its own.

**Spacing** runs on a 4px base (4, 8, 12, 16, 24, 32, 48), plus two half steps for dense parts: 2px (`--s-0_5`) and 6px (`--s-1_5`). New padding, margin and gap values read from these tokens or the spec's numbers rather than ad-hoc pixels. Groups are tight (8–12px inside), sections generous (24–48px between). Object pages such as a company are denser: 16px between sections, 6px above and below a table row.

## Elevation & Depth

Depth comes from the ground, rail and card steps and from 1px hairlines. Nothing on the page takes a shadow; only floating layers (popovers, menus, the command palette, toasts, dialogs, a context panel over the page) do, with `--shadow-lg`, small menus with `--shadow-md`.

### Named Rules
**The Hairline Rule.** Panes and sections are divided by 1px `--arp-line`; never a filled band or a shadow; only the foot of a card or a window, where its commands stand, is a grey band. A fill with a frame marks one of the six `data-box` kinds, or a small card that carries the same look by its own class (`.va-card`, `.rs-card`, `.argus-ask`, `.rv-ask`); in new work use `data-box`.

**The Card Rule.** Small cards are good for single things that stand side by side or that the reader picks out: a fact, a document, an item, a form, a set of choices. Never one large card around a whole page section, never a card around other cards, and none around a table or its rows. If the page reads the same without the frame, leave it out. Portfolio Analytics and Voting Analytics have no cards: their charts stand free (owner, 2026-12-24). The schema crate in the Schema Workbench has a frame around its cards, because it is meant as a box with cards in it (owner, 2026-12-31). An empty page shows one card (`EmptyCard`): what is missing and the button for the next step.

Glows are status light, not elevation: only the node that is working on Argus Progress glows, in the run colour, and the soft light round the black hole on the landing page. Nothing else glows.

## Shapes

**One shape per role** (the owner's choice, 2026-12-24). The corner says what a thing is, on every page and on the landing page:

| Role | Corner |
| --- | --- |
| What a person presses or fills in: buttons, fields, selects; rows of a navigation | 8px, `--r-sm` |
| Toggle bars, filter chips, counts, status pills | round, `--r-pill` |
| What holds other things: cards, windows | 12px, `--r-lg` |
| Menus and pop-ups | 8px, `--r-menu` |
| Short messages | 16px, `--r-toast` |
| Tables, tabs, chart segments | square |
| Checkboxes | 4px, `--r-check` |
| Tags, badges, marks | 2px, `--r-xs` |

Read the radius from its token, never as a number. A picture, quote or frame inside a box takes `--r-sm`. Status markers may be circles or icons. Borders are 1px hairlines; a dashed edge marks something proposed and not yet ratified, or a place that is still empty (`EmptyCard`).

## Motion & Micro-interaction

`--dur-fast` (100ms) for colour hovers, `--dur` (140ms) with `--ease` for state changes, `--dur-slow` (240ms) with `--ease-out` for bars and panels. A window with `soft` (the research memo) rises in `--dur-slow` with `--ease-out` and leaves in `--dur` with `--ease-in`; what it shows is loaded first, so it never changes size on the way. A pressed button moves 1px down at once. Under `prefers-reduced-motion: reduce` nothing slides, moves, flows or pulses.

A menu grows from the button that opened it (scale 0.96, 160ms) and is gone at once when it closes, so two menus never stand open together; opened from the keyboard it is there at once. The content of the right panel grows from the right edge (scale 0.97, 200ms); it never starts outside the window, or the page would scroll sideways while it moves. These are transitions, so a second click turns them round where they stand. When the theme changes, all transitions are off for a moment. `styles/motion.css` holds them.

**Lists that load** show grey rows in about the height of the real ones (`RowsLoading`) after 0.15s; a faster answer shows nothing in between.

**The loading wheel** is one form everywhere: eight strokes in the colour of its text, one turn in 0.8s, first shown after 0.3s, still under reduced motion. `styles/loading.css` draws it; no component draws its own.
- **A button that works** gets `aria-busy`. Its label, colour and width stay; the wheel stands left of the label. Only the button that was pressed turns, the others are just locked. Buttons that open, close, filter or switch never get it.
- **A page, list or widget that loads** gets the class `loading` on its loading line. A count such as "0" shows only once it is known.
- **A search or select field** gets `aria-busy`: the wheel stands inside the field and the old results stay.
- Where progress is known, the bar or the steps show it, without a wheel beside them.

## Signature Elements

These elements make an ARP screen recognisable. Use them as specified; don't invent variants.

### Icons
One meaning, one icon, on every page. The list is `frontend/src/lib/icons.ts`: a meaning (Company, Document, Save, Failed) and its Lucide drawing. A component names the meaning, `<Icon name="Save" />`, and never imports a drawing. The main sidebar keeps its own drawings (`lineIcons.ts`).
- **Where:** in front of a page's name in the left panes and tab bars, in front of the verb on a button, for the kind of a row where a list mixes kinds (Inbox, run types), and in a run's status.
- **Not:** on the level under a page or group of a left pane, such as the views of Proxy Desk or the projects of Argus (words on a branch line), on the controls of a chart (the head of a widget, the bar over a dashboard and Voting Analytics), in table heads (except the arrows of a column that sorts), in front of numbers or ratings, on Cancel and Close, or in a list whose rows are all the same kind.
- **Form:** 16px, 1.5px lines, in the colour of its word and always beside it. Colour comes only from a status, except in a left pane (Icon Accent Rule); amber still means that a person must act. On a phone, tab bars and the row of buttons over a page show words only. An icon is hidden from screen readers; a button without a word needs `aria-label` and `title`.

### Branch line
What hangs under a parent and is shown with a line has one form in the whole app: a 1px line in `--arp-segLine` runs down beside the items and bends to each name in a 10px curve; at the last one it ends in the bend. It is the class `branch` on the list (`workbench.css`): the views and SEC filings under Proxy Desk, the projects of Argus, the steps of a research question, the figures of a report page, the conditions of a group. Never a straight line beside such a list. A line between two areas, beside a quote or in a timeline is not a branch.

### Status markers
Status markers may be circles or icons. A progress track is one thin bar (4 to 8px) in the run colour or the accent on the well (`--arp-hover` in a table), with its figure beside it. In a table it is `Progress`, 72 × 4px in front of the count.

### The Needs-You Shape
Anything that waits on a person has a shape as well as a colour, so it reads in grayscale.
- **Waiting edge:** a solid 1px signal-amber border (`--await-edge`); a waiting banner sits on the amber wash (`--await`).
- **Proposed tag:** a dashed amber edge on the wash, with a ✎ before the word: agent output nobody has ratified yet.

### Agent log
The line an agent works on now has the blue wash (`--arp-run-wash`) and its time in `--arp-run` (`.ctx-trace-live`). No blinking cursor or bar.

### Evidence Paper

**The source comes first.** The panel of a value starts with the figure and its year, then why it waits (amber dot, one sentence), then the sentence of the report it was read from, in serif on paper with the figure marked, then the file and page. The page of the document follows; how the value is stored and checked is folded under `Details for checking`. A company's own description of itself is set in the same serif (`.own-words`).
Source excerpts are shown as a sheet of paper.
- Serif on `--arp-paper` with `--arp-paper-ink`, warm in both palettes, with `--r-sm` corners: 16px / 1.6 for a page, 13 to 15px for a short quote.
- The cited span gets the paper's highlighter mark (`--arp-paper-mark`).
- Older source views (`SourcePanel`, `DocViewer`) still read `--paper` and `--paper-mark`; use the `--arp-` names in new work.

### The Orb
The visual for ARP's agents: a black hole, with a black core, a ring of light, a disk of hot matter in front and its light bent over the top, drawn live in WebGL. It appears on the landing page only. At rest the matter circles slowly; while an agent works it is 2.6 times faster, blue, and three bright clumps spiral in; while something waits for a person it slows to a stop and one white spot stands in front of the core. Under reduced motion, without WebGL or on a machine too slow for it, it is a still drawing of the small mark.

### The agent mark
The same black hole as a small still drawing, in three sizes (56, 24 and 16 px): a black core, a ring of light, the disk in front, its light over the top. It appears in the brand lockup, the favicon and next to an agent that acts, so that its colour keeps one meaning: while the agent works, the whole matter takes the run colour and a soft light sweeps round the core; amber stays for a person who must act. The light theme leaves out the ring of light. It never appears in toasts, tabs, empty states or as decoration, and never on rows done by a person or already settled.

### Step squares
Steps are shown by `DotStepper`: an 8px square before each step's name, one below the other in a pane or in a row on the page. Solid ink = done, blue = now, amber = waiting on you, outlined = not started. Nothing in it moves.

## Components

### Buttons
- **Primary:** `--arp-btn` fill, `--arp-onBtn` text, 32px high, 10px side padding, 8px corners, 14px text, weight 500 (44px high on touch): one size for every button on every screen, only the colour ranks them; hover darkens slightly, so the white text stays readable. No screen has a second primary colour.
- **Ghost:** `--arp-ghost` fill, `--arp-ghostEdge` border, ink text; hover `--arp-hover`.
- **Group:** the commands at the right of a page's bar, in the head of a widget and of a voting rule stand together: no gap, one line between two, corners only at the ends. On a phone, where they wrap, the page bar's keep their gaps.
- **Focus:** the 3px ring (see Signal and status).
- **In tables:** per-row actions are compact outlined buttons (28px, the same text), never a column of solid primaries.
- **24px to press:** every link, text button and fold that is not inside a sentence, and the picks that open a row, can be pressed over at least 24px of height from 700px wide (`styles/targets.css`); text size and place stay. A new link needs no class for that; lines of links stand at least 24px apart. A link inside a sentence is underlined (`a.in-text`, or any link in a paragraph of `main`).
- **A scroll area takes the focus:** it has `tabindex="0"`, `role="region"` and a name (the caption of its table, or the nearest heading), scrolls with the arrow keys and shows the focus ring inside its edge, so no side is cut off.
- **One blue button per view:** in the `main` of a view only the button for the step that goes on has the `--arp-btn` fill; the others stay in place with their text and are outlined (`secondary`). A window and the right panel count for themselves. A button that would read "Add 0 companies" reads "Add companies" and is disabled.
- **Disabled:** the control in its own colours at 50% opacity, for buttons and fields alike.

### Chips and Badges
- **Rating badge:** the word with an 8px square (see Signal and status), no fill and no border.
- **Status pill:** the status icon (an 8px square where a status has none) in the status colour, then the status word; no border (running is `--run` agent blue).
- **"Needs you" count:** the number on More in the rail and at the right of Inbox in its list, 11px mono on a round amber fill. One number for everything waiting on a decision: open review items, open stewardship decisions and undecided ballots (`GET /api/waiting`). Hidden at 0. When the count cannot be read a neutral `?` stands in its place, never amber: an empty place would read as "nothing waits".
- **Tile strip:** related figures (`.stat-tile-grid`, Design Studio and the company page) stand in one row between two hairlines, parted by a 1px `--arp-line`, without a frame or a fill. At 640px and below two stand side by side.
- **Filter chips:** (`.chips`) the filters of a list, as separate round buttons with `aria-pressed`; one or several may be pressed. 30px tall, no fill, 13px text, 6px apart; the pressed chip has an `--arp-btn` edge on `--arp-sel`.
- **Toggle bar:** (`.seg`) one view of a few (Chart or Table, Mine or Whole team), exactly one chosen. A round track with 26px round buttons; the chosen one is lifted. Too many for the width: the bar scrolls sideways, it never wraps.
- **Tabs:** (`.tabs`) the pages of one thing. Plain text over a hairline, the open one with a straight 2px ink line, never a curved one. A row of pages inside a page that already has tabs is a toggle bar (Voting Analytics, Voting Policy). The three controls live in `styles/shapes.css`; a page sets only where they stand, never how they look.
- **Phone tables:** on a phone a table becomes a list (`phone-rows` at 759px and less, the older `stack-on-phone` at 560px and less). Every row has a 1px `--arp-line` hairline as its `border-bottom`, each cell still labelled, with no fill and no corners.

- **Settings table** (Theme Lab, Companies): `table[aria-label="Settings"]` with the columns Setting, Your choice, Leaves out, in two groups with a 13px grey heading row. One row per setting; the choice is a toggle bar (`.seg`, exactly one), a row of filter chips (`.chips`, many may be on) or a switch. A chip that is on carries a check mark, so on and off differ without colour. A saved value that the index does not have stays as a chip with the number 0. On a phone each row is a block: name, choice, number. Below it the save bar: one line between two hairlines with the profile text and the buttons Save study and Save profile.

- **Stage chart** (Theme Lab, Results, "How the list came about"): one field of dots per stage (Filters only if a filter left a company out, Report, Search words, Theme check), then the outcomes. A number and its words stand above each field, a button below it names how many stopped and why. One dot is one company (from 1,500 companies on one dot stands for several, and the key says so). Dots that go on are `--cat-1`, dots that stop are `--arp-ink3` at 55%, so the chart reads without amber; amber marks only the outcome "Needs you". A dot's ring marks the company whose panel is open. Fields and buttons are outlined 12px boxes, not filled; the chosen button has an `--arp-btn` edge on `--arp-sel`. The same numbers stand in a table (Chart / Table toggle) and in the lists, which work with the keyboard; the dots are one image with a text. On a phone the fields stand one below the other.

### Sections and boxes
- **Section:** a heading plus its content: no fill, no side borders, no radius. Sections sit 24px apart with a 1px `--arp-line` top border; the first one in a pane has none (`.card` without `data-box` is this).
- **Table:** no outer frame; a hairline under the header row and between rows.
- **Key figures:** one row of label/value pairs between two hairlines, not one tile per number: the name above (13px), the figure (20px, weight 500), its note below (13px). `styles/keyFigures.css` gives every such row the one form.
- **Boxes:** an element marked `data-box` has the card fill (`--arp-card`), a 1px `--arp-cardEdge` and 12px corners, takes no shadow, and is one of six kinds: `decision` (waits on a person; in Agent ARP, the Data Hub release and the context panel its edge is amber, in the panel without a fill), `agent` (an agent working), `chat` (a conversation with an agent; the field one types in has the field edge), `paper` (a quoted page of a source document, set on `--arp-paper`, keeps its serif and padding), `node` (a node of a flow or graph diagram) and `card` (what belongs together or stands side by side: a fact, a document, a form, a set of choices, a drop area). The stages of a finished Argus run are the one kind of node without an edge: they stand in one line between two hairlines. Beyond these and the classes named in the Hairline Rule, a frame, a fill or a shadow is a bug. In the context panel a decision on what the tabs show stands with them: tabs on top, the content scrolling, the decision pinned at the foot under a hairline (`actionsAtFoot`).

### Charts
- **Controls stay.** Every chart keeps the controls it has (Chart or Table, Edit, Export), for flexibility. Never take them away to make a page calmer.
- A widget opens as a chart and has the same figures as a table. Each one can be exported by itself (Excel, PowerPoint or PDF); for the page as a whole there is one Export button, not several.
- One series is drawn in the first chart colour (`--c0`), never in grey; this holds for the bars of a filter (`FacetBars`) too, with the bar beside the name, not behind it (owner, 2026-12-31).
- Labels are fully readable, and a filter stands with what it filters.
- A flow from one company over its parts to an outcome (revenue by business, in Theme Lab) is drawn by `Flow` of the shared set: bars as high as their share, bands between them, `--c0`, `--c3` and `--c5`, never amber. A click keeps what a bar belongs to.
- New charts use the shared set in `components/charts/widget`, so that they look and work the same everywhere.
- What moves a number from one level to another is the waterfall of the shared set (`Waterfall.tsx`): grey start and end, `--c0` for a step up, `--c1` for a step down, a sign on every step, the axis at zero unless the steps would be too small to see.
- **Reading aid.** Every line chart drawn by `WidgetChart` has one: the pointer, a finger or Left and Right pick the nearest point in time, and one line and one box show every series there with its change against the point before (`widget/reading.tsx`). Charts whose points open something keep those points as buttons and have no slider. Files and slides made with `Picture` do not show it.

### Windows
- A long description or a form with many fields opens in a window (`Modal`) over the page, not in a narrow column beside the list. Short details of a picked row stay in the right panel. Example: a field in the Schema Workbench, whose window fills the screen on a phone.
- **Closing:** an X at the top right (`Close`), Escape and a press outside do the same; where work would be lost they ask first. The focus goes back to the button that opened the window.
- **Foot:** the buttons stand on a grey band (`--arp-hover`) under a hairline, `Cancel` first, the main button at the right (`foot` of `Modal`).
- **Question** (`Question`, `useConfirm`): a small window without an X; a press outside leaves it open, Escape means no.

### Menus, messages, tooltips
They come from `components/ui`; a new screen never builds its own.
- **Menu** (`Menu`): commands behind one button. Rows 32px (44px on touch), 14px text, the row under the pointer or the focus on `--arp-hover`, a heading in 12px. Arrow keys, Home, End and typing a letter move in it.
- **Pop-up** (`Popover`): the same box, for fields and links.
- **Short message** (`Toast`): at the bottom right, on a phone above the bar. It goes after 6 seconds, not while the pointer or the focus is on it; one with `Undo` or about a refusal stays until it is dismissed.
- **Run island** (`RunIsland`): what runs in the background, a round box over the lower edge of every page, in the middle of the page's column and no wider, so it never lies over a panel beside it. On a page with a chat box (Agent ARP, Research Desk) it stands above that, and in the Inbox above the bar that approves several parts; on a phone it gives way to both. It opens into the list of runs and says for 6 seconds when one is over, with its count and `Open`; a failed one stays until it is dismissed. It says nothing of a run that a person stopped or whose own page is open, nor of a change to a document, which its page reports. While a panel lies over the page it is gone, and its message comes at the top.
- **List on a phone:** a `Select` and a `Menu` come from the lower edge over the full width, rows 44px, with a handle that pulls them down.
- **Tooltip:** write a `title`; `Tooltips` shows it after 400ms, at once on keyboard focus, 12px on ink. Keys at its end, `(Ctrl K)`, are drawn as a key. An icon without a visible name has the name in `data-icon-name`: it shows after 120ms at its right.

### Inputs / Fields
- **Style:** no fill in Schneeweiß, card fill in Marine (`--field-fill`); field edge, `--r-sm`, 32px high, 10px side padding, 14px text (16px and 44px high on touch).
- **Rows:** fields in a row centre on one line and wrap as a group; checkbox labels and buttons never break mid-label.
- **Native controls:** a checkbox is 16px (22px on touch) with 4px corners and the button blue when ticked; a native select shows our own arrow; file pickers get a themed button.
- **List to pick from** (`Select`): looks like a field with an arrow; the list is the box of a menu, the picked row has a tick, headings in 12px. New screens use it instead of a native select.
- **List to type in** (`Combobox`): shows what matches while typing; while the text is not a name of the list, nothing is chosen, and it goes when the field is left. `Suggest` is the same with free text allowed.
- **Switch** (`ui/Switch`): 32 × 18px with a white knob, button blue when on. **Slider** (`Slider`): a 4px track, filled in button blue up to a white 14px knob.
- **The edge of a table is the edge of the page:** the first column starts and the last one ends on it; the colour of a pointed or picked row reaches 8px over it on both sides (`styles/lists.css`). Filters and the page's button share the row above the table.
- **A count on a filter or tab** stands after its word as a quieter number (`Count`): "All 13", never "All (13)" or "All · 13".
- **Search over a list:** 320px wide on a laptop, the search icon at the left and the number of rows it finds at the right, both inside the edge of the field (`.wb-find`).
- **A search stands in the address.** The search of a long list is written into the address as `q` 300 ms after the last key, with replace, so a reload, Back and a pasted link keep it and Back leaves the list; an empty field removes `q`. Lists use `useAddressListSearch`, a search field of their own `useSearchInAddress` (`lib/useAddressSearch.ts`); other parameters of the address stay.
- **Questions:** before work is lost, ask with `useConfirm` or `useLeaveQuestion`, never with `window.confirm`.
- **Typed text is never lost without a question.** Every form asks "Discard your changes?" ("What you changed here is lost.", `Keep editing`, `Discard`) when a person goes to another address, Back or a reload while a text or number field differs from how the form opened. Choices, ticks and dates do not count, text that the app put in counts once the person changes it, and Cancel or a saved form never asks. `DeskForm` does this by itself; other forms use `useLeaveQuestion(unsaved, drop, staysOn)`.
- **A day is typed as text.** Every date field of the app is `DayField`, the only place with an `input` of the type `date`: `31 Dec 2026`, placeholder "Day month year", also `31 December 2026`, `31.12.2026` and `2026-12-31`, written as the first form on leaving the field. A text that is no day stays as typed, keeps the form from being sent ("Write the date as 31 Dec 2026.") and `Choose a date` opens the browser's calendar. A latest day says "The date cannot be after today.", an earliest "The date must be after today." A field that saves by itself saves on leaving it, Enter or a picked day (`onSave`). What is stored stays `YYYY-MM-DD`.
- **A save that fails says so in plain words.** Where ARP gave no answer (the connection failed within 5 seconds, a page that is no JSON, a status of 400 or above without a text in `detail`) a form says "Could not be saved. Your text is still here. Try again." (`SaveFailed`, `role="alert"`); a connection that failed later or a 504 says "No answer yet. It may have been saved." with the link to the list; an answer with a text in `detail` shows that text. Everywhere else a failed connection reads "ARP did not answer" and a status of 500 or above without a text "The server had a problem". The words never name the browser's "Failed to fetch".
- **A save that gets no answer says so.** A read (a page, a list) that has not begun to answer after 30 s fails with "ARP did not answer" and the page offers `Try again`. A save is never cut off: after 30 s the form shows "No answer yet. It may have been saved. Your text is still here." with a `See the list` link that opens in a new tab, the button reads `Save again`, and the typed text stays. A second press sends again; the first answer ends the form once. Files and event streams are never limited. Forms use `useNoAnswer` and `<NoAnswer list=…>`, saves go through `useSend`.
- **A press outside a form that stores something** (a decision, a setting, a small edit) ends after 30 s: "No answer yet. It may have been saved. Reload to see." (also a 504 and a connection that broke after 5 seconds), or "Could not be saved. Try again." when nothing can have been saved. The text stands alone in the red line of the place (`role="alert"`), directly below the button where the place has none; the button can be pressed again and the next press clears the text; what was typed or ticked stays. Several at once stop at the first item without an answer. An answer with a text of its own shows that text. Such a request goes through `storing` (`lib/storing.ts`), a read it needs first through `readFirst`. Not for files, models, runs, calculations and searches, which take longer by themselves.

### Keys, folds, empty pages
- **Key** (`kbd`): 20px high, 5px corners, 12px Geist on `--arp-hover`, no edge.
- **Fold** (`Fold`): one line that opens, its arrow at the right end; the arrow turns when open.
- **Empty page** (`EmptyCard`): a dashed edge without a fill, an icon, what is missing, what it is for and the next step.
- **Foot of a card:** where a card ends in its commands, they stand on a grey band (`--arp-hover`) under a hairline.
- **Scrollbar:** 10px wide with a round 6px thumb, stated once in `styles/scroll.css`.

### People and attachments
- **Avatar** (`Avatar`): the initials in a round 32px mark, 24px in a table, 12px text, in front of the written name of a person; never alone.
- **Company logo** (`CompanyLogo`): a company has a square tile, a person a round one. 20px with a 4px corner in a row, 28px with a 6px corner before a heading, `--arp-line` edge, white under a logo in Marine and in Schneeweiß. Without a logo, and for a wide one in a row, it shows the initials on `--arp-hover`. It has its size from the start, is empty while the logo is on its way, and stands only before the written name: the name cell of a table of companies and the heading of a page about one.
- **Attachment** (`Attachment`): a small card with an icon, the name, its kind in 12px (`Table`, `Image`, `Completed run`) and an X that takes it out.

### Failed reads
- `LoadError` says what could not be read, in words, with a "Try again" button; never a status code. A figure that is still loading or could not be read is "—", never 0, and a list says it is empty only once it was read.

### Navigation
- **Sidebar:** the rail. Top to bottom: the flat mark, a link to Home; the workspaces Argus View, Theme Lab, StewardIQ, Design Studio and Data Hub; More. Each is 40 x 40px with an 8px corner and a 16px icon, its name in the tooltip at its right (on a touch screen 76 x 50px, the name under the icon); a 7px dot on the icon says what goes on there, amber when something waits for the person, else blue while a run goes, with the numbers in the tooltip; the current one sits on `--arp-sel`, More while a page of its list is open.
- **More:** a 208px list beside the rail with 30px rows: Home, Inbox (with the amber count), Companies, Portfolios and Agent ARP; a hairline; Theme, Account, Workspace pane and Panel. A choice, Escape and a press beside it close it.
- **Workspace pane:** the screens of the open workspace in groups (see Hierarchy). It does not repeat the workspace's name, which its icon in the rail stands for; on a phone, which has no rail, the name stands on top. Each workspace's groups are listed once, in `lib/sidebar.ts`.
- **A decided row** (Inbox, from 1101px): it keeps its place for 6 seconds with the decision and `Undo`, not counted down while the pointer or the focus is on it, then it folds away, and with it a time heading that has no row left. An Undo that failed stays with its reason. Only one Undo shows at a time; where the panel lies over the list, the panel has it.
- **New rows in a list a person works through** (Inbox): they wait behind a button, `Show 2 new tasks`, so that no row moves under the finger. In an empty list they show at once.
- **Phone bar:** 759px and less, a 56px bar at the bottom with 44 × 44px buttons: Home, Inbox, Agent ARP, Menu (every other area, Panel, which has the chat beside the page, and the theme), then Account and Workspace pane (where the area has one). On an area's page a Back link over the page bar leads to its pane.
- **Browser tab:** `<page> · <workspace> · ARP`, the page being the heading (`h1`) of the screen and the workspace one of the five in the rail; the workspace is left out where it is the page itself, on a page that belongs to none (Portfolios, Companies, Inbox, Agent ARP, Home) and on a page of one company (`RWE AG · ARP`). While the page loads, the tab names the workspace. An address no page has opens "Page not found" with `Open Home`.
- **Workspace overview header:** the page bar with the workspace name, then the row under the line with a purpose line at the left and the buttons at the right.

### Which component for what
One role, one component. The right column is what a review sends back.

| For | Use | Never |
| --- | --- | --- |
| Switch a view or one of a few values | `Switch`, `.seg`, `StepTabs` | Buttons that look like tabs |
| Pick one of a list | `Select`; on a phone it comes from the lower edge with a handle | A new native `<select>` |
| Pick by typing | `Combobox`; in the chat box `@` and a name | A list of hundreds to scroll |
| Filter by a value with counts | `FacetBars` | A list that hides how much is behind a value |
| Rows the filters leave out | `HiddenRows` under the list; above it where the list keeps its height | An empty or short list without a word |
| Change a value in a row | `Select quiet`, with `Undo` in the short message | A form for one value |
| Release; approve several at once in the Inbox | `HoldButton`, says "Hold to" | A click without a way back |
| Compare with before | `PeekButton`; old beside new in the Inbox | Two pages to compare by eye |
| Content that loads | `RowsLoading`, after 0.15s, in about the height of the rows | "Loading" as text in place of a list |
| An action that runs | `WorkButton`: the wheel in the button | A wheel in the middle of the page |
| Work in the background | `RunIsland`; in a list `Ring` with its count | A message for every step |
| Copy | `CopyButton`: the icon turns into a tick | A short message |
| Say that it worked | `Toast`, only where the page does not show it, or with `Undo` | A message for every press |
| What an agent did | One line above the answer ("3 steps, 12 s") that opens | All steps in the text |
| A change nobody approved | The new value, pale, until it is approved | The same look as a value in force |

## Do's and Don'ts

### Do:
- **Do** read every colour from the tokens (`var(--arp-ink)`, `var(--hi)`, …); the theme depends on it.
- **Do** check a changed screen in Marine and in Schneeweiß, at 1440, 1024 and 390px.
- **Do** use amber for exactly one meaning: a person must act (see The One Signal Rule).
- **Do** give anything that waits on a person the needs-you shape as well as the colour.
- **Do** keep text at 13px or larger and at ≥4.5:1 contrast.
- **Do** let wide tables scroll inside their fixed frame.
- **Do** say it once: leave out a column no row has a value for, and a text the head or the line above already says. A thing has its name, link or button once per screen.
- **Do** write everything on screen in English.
- **Do** show a missing value as "—", never as 0 or "none", and say how many companies are behind a figure while others lack the fact ("of 10, 1 company", "1 of 3").

### Don't:
- **Don't** add a top bar, a second navigation row or tabs that repeat the sidebar or the workspace pane.
- **Don't** use amber for anything that doesn't wait on a person: not branding, not "running", not hover.
- **Don't** use the run colour on the Orb or its mark except while an agent works.
- **Don't** put a thick line on one side of a box, card, chip, quote or selected row, neither as a border nor as an inset shadow. Mark a state with a square, a fill or a thin line all round.
- **Don't** animate a drawing while its status is unchanged, except the black hole on the landing page.
- **Don't** put a shadow or a filled band on the page (the foot of a card or a window is the exception), or a large card around a section, a table or other cards (the Card Rule).
- **Don't** load fonts or images from another host.
- **Don't** use emoji as icons or status markers; draw icons in the shared stroke family. (The ✎ on "Proposed" is a text glyph, not an icon.)
- **Don't** hard-code colours or fonts in components (third-party editors included); follow the live theme.
- **Don't** give a locked control a look of its own; it is the same control at 50% opacity (see Buttons).
