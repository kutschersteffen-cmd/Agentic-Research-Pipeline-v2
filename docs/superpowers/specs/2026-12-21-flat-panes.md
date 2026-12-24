# Flat panes: hairlines instead of cards and shadows, app-wide

**Status:** Approved (thread self-approval after spec-critic, owner rule 2026-11-28)
**Slug:** `flat-panes`
**Risk:** `risk:low` (CSS, class names, `data-box` attributes and `DESIGN.md`; no API, no DDL)
**Size:** `S`, 2 slices, one PR each, off `main`, in order
**Source:** thread "Linear design analysis", 2026-12-21. The owner asked whether the design copies Linear's panel structure, where panes are separated only by straight lines. On a card at 10:58Z he chose "Ja, Folge-Spec schreiben": the whole app gets hairlines only, with no cards and no shadows. Boxes stay only for a decision, a live agent, chat and floating layers. Prototype variant A: https://claude.ai/artifact/YL2a3WLoyH6MUyaqhTwr9Z.
**Assets:** `assets/flat-panes/`. The six before shots per theme are `baseline-<theme>-<name>.png`. `boxes.js` is the box audit (the definition below as a Playwright script). `routes.txt` holds the 99 routes the audit opens; its ids exist in the demo pack. The `baseline-*.jsonl` files are the audit's output on `main` 70133363 with the demo pack: 46 boxes on 18 routes at 1440 px in both themes, and 45 boxes on 20 routes at 390 px.
**Depends on:** slice 1 starts after `linear-a-brand` slice 1, because both edit `DESIGN.md`. Slice 2 starts after `linear-a-brand` slice 3, which replaces Home's five workspace cards with `a.ws-link`.
**Not in scope:** colours, type, the rail, the right panel's own layout (`workbench-shell`), charts, and the content of any screen.

## 1. Problem

The shell already follows the rule. Rail, left pane, page and right panel are divided by 1 px `--arp-line` borders, and `workbench-shell` forbids cards and framed panes in Argus, Theme Lab and Design Studio. `DESIGN.md` still prescribes the opposite: cards on the "Linear pages" take a 10 px radius and `--arp-shadow`, bands are filled, and phone tables turn rows into cards. On `main`, 46 framed, filled or shadowed boxes remain on 18 routes. Most are in Theme Lab (`.card` sections, the universe band, the radar card and form), ProxyDesk (tables with a frame and shadow), Argus New and the Research Desk (framed setup sections and the chat list), and Glasbox (flow nodes and the engine log).

In two sentences: analysts see every screen as panes and sections divided only by 1 px lines, the way Linear does it. A frame remains only where it means something: a decision waiting on a person, a working agent, a chat, a quoted source page, a node of a diagram, and layers that float above the page.

## 2. Definitions

A **box** is an element under `#root`, outside `nav[aria-label="Main"]`, that is visible (not `visibility:hidden`, `display:none` or opacity 0). Its bounding box must be at least 160 px wide and 48 px high. It is a box when at least one of these holds:
- **shadow:** its computed `box-shadow` is not `none` and is not a single `0 0 0 <n>px` ring (focus rings and inset edges stay allowed);
- **frame:** all four borders are at least 1 px and not `none`, and `border-top-left-radius` is at least 6 px;
- **fill:** `border-top-left-radius` is at least 4 px, and its `background-color` is not transparent and differs from the nearest ancestor's non-transparent `background-color`.

These are not boxes:
- An element that is itself, or sits inside, one of `button, input, select, textarea, kbd, code, pre, img, svg, canvas, [data-box], [aria-current], [aria-selected="true"], [aria-pressed="true"], [data-active="true"], dialog, [role=dialog], [role=menu], [role=listbox], [role=tooltip], [popover]`.
- A **floating** element: it, or an ancestor below `body`, has computed `position` `fixed` or `absolute` and `z-index` of at least 1.

`boxes.js` implements exactly this. The **box audit** means running it over `routes.txt` with the demo pack, signed in as `t_approver1`.

**Allowed boxes** carry `data-box` with one of six values:
- `decision`: waits on a person, amber edge.
- `agent`: an agent working, run-colour edge.
- `chat`: a conversation with an agent.
- `paper`: a quoted page of a source document, set on `--paper`.
- `node`: a node of a flow or graph diagram.
- `card`: what belongs together or stands side by side (a fact, a document, a form, a set of choices, a drop area). Added on 2026-12-23, when the owner allowed cards again where they make sense; `DESIGN.md`, the Card Rule. It replaces "never a card" and "the five kinds" in §3.

An allowed box keeps its 1 px edge and its radius but takes no shadow.

## 3. Design

**3.1 Rules and shared classes (slice 1).**
- **`DESIGN.md`:**
  - "Elevation & Depth" becomes: "Depth comes from the ground and rail steps and from 1 px hairlines. Nothing on the page takes a shadow; only floating layers (popovers, menus, the command palette, toasts, dialogs, the phone drawer) do, with `--shadow-md` or `--shadow-lg`."
  - The Flat Inside Rule becomes "The Hairline Rule: panes and sections are divided by 1 px `--arp-line`; never a card, a filled band or a shadow. A frame marks one of the five `data-box` kinds and nothing else." The glow sentence stays.
  - "Cards / Containers" becomes "### Sections and boxes". A **section** is a heading plus content: no fill, no side borders, no radius, and sections sit 24 px apart with a 1 px `--arp-line` top border (the first one in a pane has none). A **table** has no outer frame: a hairline under the header row and between rows. **Key figures** are one row of label/value pairs between two hairlines (`.key-figures`), never tiles. Then the five `data-box` kinds as in §2.
  - Delete the bullets "Card (Linear pages)", "Band" and "Panel (older screens)". The Colors line `**Band / card**` (`--arp-band`/`--arp-card`) stays: those are colour tokens.
  - "Phone tables" becomes: at 560 px and below every stacked table row has a 1 px `--arp-line` `border-bottom`, each cell still labelled, with no fill and no corners.
  - In "Shapes", delete "cards 10px; bands 12px;" and add "`data-box` boxes 10px (8px inside the right panel)".
  - "Workspace Card (signature component)" is deleted (Home shows a row of links since `linear-a-brand`).
  - In "Process flow", "numbered cards in a row" becomes "numbered steps in a row divided by hairlines; a step that waits on you is a `data-box="decision"`".
- **Shared classes:** every `.card:not([data-box])` app-wide (not only under `.scr-page`; this includes `section.card.argus-add` and `.argus-docs-setup` on `#/argus/new`) and `.scr-page .table-wrap` lose background, side borders, radius and shadow. A `.card` gets the section rule (1 px top border, 24 px top padding, first-of-type none). `[data-box]` keeps its current border, radius, fill and padding (10 px on the page, 8 px in the right panel's decision box, `workbench.css` `.ctx-panel [data-box="decision"]`); only its shadow becomes `none`. A `paper` box keeps its own paper fill, serif and padding: the `[data-box]` rule in `screenLinear.css` must not override them.
- **`data-box` on today's exceptions:**
  - `paper` on `.rv-page` (`ItemPanel.tsx`, `reviewScreen.css`), `.ag-paper` (`FlowSetup.tsx`) and `blockquote.source-excerpt-page` (`SourcePanel.tsx`).
  - `node` on every `.gb-node` (Glasbox flow).
  - `chat` on `section.orb-chat` (`OrbChat.tsx`).
- Slice 1 removes every `section.card*` and every `.scr-page div.table-wrap` box in the baseline, including one whose own rule adds styling back (for example `.scr-page .radar-form`): `universe-card`, `radar-card`, `radar-form`, `tb-card`, the `#/taxonomy/catalog` cards and the tables on `#/themes` and `#/proxybeacon/*`.
- `--arp-shadow` stays declared, and after slice 1 only floating selectors use it.

**3.2 Remaining screens and phone tables (slice 2).**
- Every box the audit still finds becomes a section, a table, key figures or plain content under 3.1. Shown with the baseline's selectors:
  - Theme Lab: `section.hub-process` and `ol.hub-flow` on `#/designStrategy`; `form.themes-ask` and the stacked `tr` on `#/themes`; `div.metric-tile` (becomes `.key-figures`), `div.theme-chips` and `summary` on `#/rdLab/match*` and `#/theme`; `section.tg-stage` on `#/taxonomy/graph/*`.
  - Argus: the chat list `ul` and `div.desk-drop` on `#/argus/desk`; `section.gb-stream.ag-eng-drawer` on `#/argus/glasbox` (a section with a top hairline).
  - Errors: `p.error-text` (text in `--arp-red` with no fill).
  - Phone: the stacked `tr` on `#/transition/frameworks`.
- A box the audit finds on a route that the baseline did not list is treated the same way.
- Some text in `workbench-shell` §2 changes. "Boxes only for a decision (amber), a live agent (blue) and chat" now reads "Boxes only for the five `data-box` kinds (flat-panes)". That spec file is not edited; this line records the change.

## 4. Slices

1. Rules, shared classes and `data-box` exceptions (3.1).
2. Remaining screens and phone tables (3.2).

## 5. Rows this spec supersedes

`landing-linear`, `expressive-ui-orb`, `app-layout-linear` and `legacy-screens-linear` may hold rows that pin a shadow or a 10 px card on a page element (not a floating one). The test-writer retires each such row with the slice that removes the shadow or card it pins, and names it in the holdout PR. In `legacy-screens-linear`, the rows on `data-box` kinds stay; a `box-shadow` clause in them is retired.

## Acceptance

Holdout rows run with the demo pack (`specs/flat-panes/needs-demo-pack`) at 1440 × 960 unless stated. "The audit" is `assets/flat-panes/boxes.js` (copy it into the holdout; it reads base URL, routes file, width, height, theme and token from its arguments).

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | `DESIGN.md` | Read it | It has a heading `Sections and boxes`; no line contains `**Card (Linear pages):**`, `**Band:**` or `**Panel (older screens):**`; no heading contains `Workspace Card`; the text `The Hairline Rule` appears once; the "Elevation & Depth" section contains `Nothing on the page takes a shadow`; each of the six values `decision`, `agent`, `chat`, `paper`, `node`, `card` appears inside backticks in the section `Sections and boxes` | holdout |
| AC-2 | 1 | `DESIGN.md` | Read the "Phone tables" bullet | It contains `hairline` and does not contain `cards` | holdout |
| AC-3 | 1 | e2e stack, demo pack, dark | Run the audit over `routes.txt` | No reported box has a selector starting `section.card`, `div.table-wrap`, `div.rv-page`, `div.ag-paper`, `blockquote.source-excerpt-page`, `div.gb-node` or `section.orb-chat` | holdout |
| AC-4 | 1 | The same, light | Run the audit over `routes.txt` | The same as AC-3 | holdout |
| AC-5 | 1 | e2e stack, demo pack | Open `#/argus/glasbox` | There is at least one `.gb-node`; every `.gb-node` has `data-box="node"` and a computed `box-shadow` of `none`; its computed `border-top-width` is `1px`, or `0px` inside `.gb-chain[data-finished]` (a finished run) | holdout |
| AC-6 | 1 | e2e stack, demo pack | Open `#/argus/desk` | `section.orb-chat` has `data-box="chat"` and a computed `box-shadow` of `none` | holdout |
| AC-7 | 1 | e2e stack, demo pack | Open `#/argus/review/extraction_ab475b6f3b99`, wait for `.rv-page` | `.rv-page` has `data-box="paper"`; its computed `font-family` still starts with `Georgia`, and its computed `background-color` and `padding` equal `main` 70133363's for the same element in the same theme (dark on `main`: `rgb(245, 242, 234)`, `20px 24px`; the holdout stores both themes' values as a fixture) | holdout |
| AC-8 | 1 | e2e stack, demo pack, dark then light | On each route in `routes.txt`, read every visible `[data-box]` | Each has a computed `box-shadow` of `none`; each `data-box` value is one of `decision`, `agent`, `chat`, `paper`, `node`, `card` | holdout |
| AC-9 | 1 | e2e stack, demo pack | Open `#/rdLab/match`, read the first visible `section.card` | Its computed `background-color` is `rgba(0, 0, 0, 0)` or equals the nearest non-transparent ancestor's `background-color`; `border-left-width` and `border-right-width` are `0px`; `border-top-left-radius` is `0px`; `box-shadow` is `none` | holdout |
| AC-10 | 1 | e2e stack | Press `Ctrl+K` on `#/home` | The `dialog` named `Search or ask` is open and its computed `box-shadow` is not `none` (floating layers keep their shadow) | holdout |
| AC-11 | 2 | e2e stack, demo pack, dark | Run the audit over `routes.txt` at 1440 × 960 | It reports 0 boxes on every route | holdout |
| AC-12 | 2 | The same, light | The same | It reports 0 boxes on every route | holdout |
| AC-13 | 2 | e2e stack, demo pack, dark | Run the audit over `routes.txt` at 390 × 844 | It reports 0 boxes on every route | holdout |
| AC-14 | 2 | e2e stack, demo pack | Open `#/rdLab/match/theme_8990bf15d12a/results` | No `.metric-tile` exists; the figures that were in metric tiles are in a `.key-figures` element | holdout |
| AC-15 | 2 | e2e stack, demo pack, 390 × 844 | Open `#/transition/frameworks`, read the stacked table rows | Each visible `tr` has a computed `background-color` that is `rgba(0, 0, 0, 0)` or equals the nearest non-transparent ancestor's `background-color`, `border-top-left-radius` `0px`, and `border-bottom-width` `1px` | holdout |
| AC-16 | 2 | e2e stack, demo pack, dark and light, 1440 | Screenshot `#/designStrategy`, `#/emergingThemes`, `#/rdLab/match/theme_8990bf15d12a/results`, `#/proxybeacon/analytics`, `#/argus/new` and `#/argus/glasbox`; compare with `assets/flat-panes/baseline-<theme>-<name>.png` (names: `designStrategy`, `emergingThemes`, `rdlab-results`, `proxybeacon-analytics`, `argus-new`, `argus-glasbox`; taken on `main` 70133363) | Every former card, band or framed table reads as a section with a top hairline or a plain table; no section looks raised or tinted; the content, order and actions are unchanged | evaluator |
| AC-17 | 2 | e2e stack, demo pack, 1440, dark | Open `#/inbox` and press `j`; open `#/argus/review/extraction_ab475b6f3b99` and pick the first item | The right panel's content has no shadow, and frames appear only on `data-box` elements; the decision box still has its amber edge | evaluator |
| AC-18 | all | Regression | `cd frontend && npm run lint && npx tsc -b && npm test` | Exit 0 | unit |
| AC-19 | all | Regression, e2e stack, demo pack | Open `#/argus/review/extraction_ab475b6f3b99`, press `j` until a `[data-box="decision"]` is visible (at most 10 presses) | That element's computed `border-top-width` is `1px` and its computed `border-top-color`, `border-top-left-radius` and `background-color` equal those of the same element on `main` 70133363 (the holdout stores `main`'s values as a fixture) | holdout |
| AC-20 | all | Regression, `index.css` | Read every `--arp-*` colour declaration in both theme blocks | Each value equals `main` 70133363's | holdout |

Must not change: what any screen shows or does, the decision box's amber edge (AC-19), floating layers' shadows (AC-10), the colour tokens (AC-20).
