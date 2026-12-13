# The last old screens in the new design: one head, no boxes, sources in the context panel

Status: Ready for approval 2026-12-13 (spec-critic: 5 rounds, 46 findings fixed)
Slug: `legacy-screens-linear`
Risk: `risk:normal` for every slice (frontend only; no API, schema or migration change)
Size: `L`, five slices, one PR each. Each slice PR body has `Spec: legacy-screens-linear` and a `Rows:` line listing
the holdout rows of its slice and of every slice already merged on `main` when the PR is opened (the table has a
Slice column). Rows are written to hold on
every later slice too.

## Summary

The owner asked whether the whole app is in the new design (2026-12-13 20:40 Berlin). A check of all 64 hash routes on
`main` a476d60 with the demo pack, in Marine and Schneeweiß (report: project files `design-check-2026-12-13/`), found
that the shell is new everywhere (sidebar, status line, context panel, both palettes, no hard-coded colours), and about
36 screens have the new page as well. About 25 screens still have the old page body: a large title with no breadcrumb,
framed `.card` boxes around every section, filled accent tabs, and on some of them their own right-hand column next
to the context panel. The Runs screens still have a tab strip above the page, a second navigation row. The cause is
decision 2 of `app-layout-linear`: screens without a mockup only got the palette and the sidebar.

The owner chose (card, 2026-12-13 20:59 Berlin) a factory spec that moves them over, in slices by workspace:

1. **Slice 1, Data Hub.** Data Library, Search, Security Master, Feeds, Issues, Smart Search, Outputs and the company
   pages get the shared head and lose their boxes.
2. **Slice 2, StewardIQ and reports.** Priority worklist, Client overlay, Drafting, Reporting, Selection Workbench,
   Engagement, RFP Answers, Triage Inbox and Presentations & Reports, the same way.
3. **Slice 3, Runs and the rest.** Run History, Agent and Background Agents (the Runs tab strip goes; the sidebar gets
   `Agent` and `Runs` rows), Argus Ratings, Extraction settings and Walkthrough, and the authority-sources screens of
   Theme Lab.
4. **Slice 4, sources in the panel.** The source columns of Data Library, Theme Builder, the company facts page and
   the report preview move into the context panel's `Source` tab.
5. **Slice 5, the Agent stage in the panel.** The Agent screen's Stage column (Board, Steps, Diff, Audit, Mini-app)
   moves into the panel's `Trace` tab.

## Basis

- Owner decisions (Berlin time): 2026-12-05 23:26 and 2026-12-06 01:15 (Schneeweiß + Marine for the whole app, one
  sidebar, cards only where they help, no second nav bar); 2026-12-09 standing design rules (no thick bar on one side
  of a box or row, boxes only for a decision, a live agent or a chat); 2026-12-13 09:12 (one context panel on the
  right; its tabs replace the page's own side panels); 2026-12-13 20:59 card "Ja, Spec für die Factory" (start after
  `context-panel` slice 4).
- Builds on `app-layout-linear` (sidebar, palettes), `transition-intel-linear` (`ScreenHead`, `.scr-page`, the selected
  look of segmented controls), `context-panel` (the panel, `useContextSelection`, its `Source`/`Checks`/`Trace`/`Ask`
  tabs), `app-a1b-layout` (status line), `orb-drawn` (the Agent mark on `#/agent`).
- Reference look: the Design Studio inner screens on `main` (for example `#/transition/plans`) for the head, and the
  Argus Review screen (`#/argus/review`) for a list beside its source in the panel.

## Decisions taken (defaults; the owner can change them in a word)

1. **Scope is the old screens only.** The ~36 screens that already have the new head keep their boxes for now (Design
   Studio's `.scr-page .card`, Theme Radar, Scorecard). Removing boxes there is a follow-up spec, because many earlier
   holdout rows read those boxes.
2. **One head for every screen: `ScreenHead`.** Breadcrumb, `h1`, lead line, optional control on the right. The
   breadcrumb starts with the workspace the screen belongs to; screens that belong to no workspace (Runs, Agent,
   Presentations & Reports) start with `Home`.
3. **Titles and leads keep their words.** The `h1` text and the first paragraph under it stay as they are on `main`;
   they move into the head. Screens without a lead on `main` get none.
4. **What may keep a frame.** Only an element that is a decision a person takes now (a Triage item with `Ratify`, the
   Agent's approval card), a live agent's work (the Agent's running call card) or a chat composer. Such an element
   carries `data-box="decision"`, `data-box="agent"` or `data-box="chat"`. The list is closed: `data-box="decision"`
   goes on Triage items and the Agent approval card only; Selection Workbench's open review (`.sw-review`), the RFP
   answer approval and Drafting's four-eyes approval are unframed. `data-box="chat"` goes on the Agent composer only;
   the context panel's Ask composer carries none. Every other section is unframed: a section
   title, its content, and hairlines (`--arp-line`) between table rows.
5. **Runs leave the tab strip.** `HUBS` becomes empty and `nav.hub-nav` is gone. The sidebar's top rows become `Home`,
   `Needs you`, `Agent` (`#/agent`), `Runs` (`#/history`). Background Agents is reached from a `Background Agents` link
   in the Run History head and from the command palette; on `#/backgroundAgents` the `Runs` row is current. The
   document titles become the screen's own: `Run History · ARP`, `Agent · ARP`, `Background Agents · ARP`.
6. **Out of scope:** the rating board editor (`#/argus/ratings/new`, `#/argus/ratings/<id>/v/<n>`, a builder canvas),
   the company list's embedded ledger column on `#/companies` (it is a whole ledger, not a source; it renders no
   `header.scr-head` of its own), Theme Radar's and
   Portfolio Monitor's detail columns (they show a theme or holding, not a source), and every screen with the new head
   already.
7. **The panel shows a source only while one is open.** With no source open the panel has only `Ask`, as on every
   other page. Opening a source opens the panel on `Source` (below 1600 px as the overlay, per `context-panel`
   decision 2); `Close source` in the tab removes the tab. From 1600 px `Escape` (focus on the page, not in a field)
   also removes it. Below 1600 px one `Escape` closes the overlay panel and clears the source with it, so a reopened
   panel has `Ask` only.
8. **The Agent's Stage is the Trace tab.** For a plan or an exploration, its five views (Board, Steps, Diff, Audit,
   Mini-app) are the `StepTabs` control at the top of the `Trace` tab, as on `main`. For a refine or present thread the
   `Trace` tab holds that thread's own stage (`RefineStage`, `PresentStage`) as on `main`. An ask thread, or no thread,
   has no `Trace` tab. The `Stage` button in the Agent head opens the panel on `Trace` and is disabled when there is
   no `Trace` tab; the Stage drawer is gone. The Threads column stays in the page (left of the stream). Buttons: in
   slice 3 `Threads` and `Stage` move into the head unchanged (hidden from 900 px, as on `main`); from slice 5 `Stage`
   is visible at every width, `Threads` still only below 900 px. `Show as mini-app` (a done exploration) opens the panel
   on `Trace` with `Mini-app` selected and focused, at every width.
9. **Lines under a title that are not a lead.** Where `main` shows a meta line under the `h1` that is not a sentence
   (the company ledger's ticker · sector · country line, the facts page's `p.company-meta` line with its fallback text, the RFP detail's file line), it stays as it is, directly
   under the head, and is not `p.scr-lead`. Back links above a title (`← All companies`, `← All RFPs`, the authority
   run's `Taxonomies`) go; the breadcrumb replaces them.

## Design

### The head and frame rules (slices 1 to 3)

Every screen in the table below renders, as the first element of the page:

- one `header.scr-head` (from `components/ScreenHead.tsx`) inside the page wrapper, with `nav[aria-label="Breadcrumb"]`
  whose list items read the crumbs in the table, the last one with `aria-current="page"`;
- one `h1` in `main#main`, inside that header, with the title in the table;
- `p.scr-lead` with the lead, where the table names one.

No `header.page-header`, no `.agent-head` outside the `scr-head` (see slice 3) and no `h1` outside the `scr-head`
remain on these screens.

**Frame check F** (used by the rows): inside `main#main`, take every visible element whose rendered height is at least
48 px, except `input`, `select`, `textarea`, `button`, `iframe`, `canvas`, `svg`, `img`, `footer.app-status` and its
children, and elements inside or carrying `[data-box]`. None of them has all four computed `border-*-width` above 0 px
with a `border-*-style` other than `none`, and none has a computed `box-shadow` other than `none`.

**Selected segmented control:** inside `main#main`, every `.nav-tab.active`, `.nav-tab[aria-pressed="true"]` and
`[role="tab"][aria-selected="true"]` and pressed toggle button (`button[aria-pressed="true"]` inside a
`[role="group"]` or `.toolbar`, such as Selection Workbench's `.sw-queues`) has the computed background of `--arp-sel` and the text colour of `--arp-ink`
(the `.scr-page` rule of `transition-intel-linear`).

`.scr-page .card` keeps its box on the Design Studio screens (decision 1); the builder gives these screens a page
class whose `.card` and `.table-wrap` are unframed, without changing `.scr-page .card` itself.

| Slice | Route | Crumbs | `h1` | Lead starts with |
|---|---|---|---|---|
| 1 | `#/library` | Data Hub / Data Library | `Data Library` | `Browse every stored extraction result` |
| 1 | `#/search` | Data Hub / Search | `Search` | — |
| 1 | `#/securityMaster` | Data Hub / Security Master | `Security Master` | `The golden source for the whole tool` |
| 1 | `#/feeds` | Data Hub / Feeds | `Feeds` | `Every input the tool runs on` |
| 1 | `#/issues` | Data Hub / Issues | `Issues` | `Every open data problem in one list` |
| 1 | `#/smartSearch` | Data Hub / Smart Search | `Smart Search` | `Ask about open data issues` |
| 1 | `#/outputs` | Data Hub / Outputs | `Outputs` | `Every stored result one step produces` |
| 1 | `#/companies` | Data Hub / Companies | `Companies` | the company count, then ` companies, largest revenue first` |
| 1 | `#/companies/<ref>` | Data Hub / Companies / <company name> | the company name | — |
| 1 | `#/companies/<ref>/facts` | Data Hub / Companies / <company name> / Facts | the company name | — (its meta line stays under the head, decision 9) |
| 2 | `#/stewardship/workbench` | StewardIQ / Priority worklist | `Priority worklist` | `Prioritise companies for engagement` |
| 2 | `#/stewardship/mandates` | StewardIQ / Client overlay | `Client overlay` | `Prioritise companies for engagement` |
| 2 | `#/stewardship/drafting` | StewardIQ / Drafting | `Drafting` | `Prioritise companies for engagement` |
| 2 | `#/stewardship/reporting` | StewardIQ / Reporting | `Reporting` | `Prioritise companies for engagement` |
| 2 | `#/selection` | StewardIQ / Selection Workbench | `Selection Workbench` | `Decide per programme` |
| 2 | `#/engagement` | StewardIQ / Engagement | `Engagement` | `One record per company` |
| 2 | `#/rfp` | StewardIQ / RFP Answers | `RFP Answers` | `Upload an investor's RFP` |
| 2 | `#/rfp/<id>` | StewardIQ / RFP Answers / <investor> | the investor name as on `main` | — |
| 2 | `#/triage` | StewardIQ / Triage Inbox | `Triage Inbox` | `Checkpoints that need a second person` |
| 2 | `#/reporting` | Home / Presentations & Reports | `Presentations & Reports` | `Draft a report plan` |
| 3 | `#/history` | Home / Runs | `Run History` | — |
| 3 | `#/agent` | Home / Agent | `Agent` | — |
| 3 | `#/backgroundAgents` | Home / Runs / Background Agents | `Background Agents` | `Two standing agents that run continuously` |
| 3 | `#/argus/ratings` | Argus View / Ratings | `Ratings` | `One verdict per company from many Argus fields` |
| 3 | `#/argus/settings` | Argus View / Extraction settings | `Extraction settings` | `Named sets of settings for an extraction` |
| 3 | `#/argus/walkthrough` | Argus View / Walkthrough | `Walkthrough` | `How one stored value was found` |
| 3 | `#/argus/walkthrough/run` | Argus View / Walkthrough | `Walkthrough` | — |
| 3 | `#/argus/walkthrough/<run>` | Argus View / Walkthrough | `Walkthrough` | — |
| 3 | `#/argus/walkthrough/<run>/<company>/<field>` (one value; every route with two or more parts after `walkthrough/` renders this screen) | Argus View / Walkthrough | `Walkthrough` | `How one stored value was found` |
| 3 | `#/taxonomy/authority` | Theme Lab / Define theme / Authority sources | `Build from authority sources` | — |
| 3 | `#/taxonomy/authority/<run>` | Theme Lab / Define theme / Authority sources / <h1 text> | the run's `theme_name`; `Authority sources` while it loads; `Run not found` when the run is missing | — |

Crumb links: `Data Hub` → `#/dataHub`, `StewardIQ` → `#/stewardiq`, `Argus View` → `#/argus`, `Theme Lab` →
`#/rdLab`, `Home` → `#/home`, `Companies` → `#/companies`, `RFP Answers` → `#/rfp`, `Runs` → `#/history`,
`Define theme` → `#/taxonomy`, `Authority sources` on the run page → `#/taxonomy/authority`, `<company name>` on the
facts page → `#/companies/<ref>`.

Screen-specific notes:

- **StewardWorkflow** (`#/stewardship/*`): the `Companies covered` control (`Synthetic sample` / `Portfolio holdings`)
  sits in the head's right side (`.scr-aside`), with its count and hint under the lead.
- **Triage Inbox:** each item is a decision with `Ratify`: it keeps a frame and carries `data-box="decision"`.
- **Agent cards:** the approval card is `data-box="decision"`; a call card is `data-box="agent"` while its status is
  `pending` or `running`, and unframed when it is `awaiting_review`, `done` or `failed`; the brief card, exploration card and failure card are unframed.
- **Authority run:** the line `Taxonomies` link above the page goes (the breadcrumb replaces it); candidate sources
  become rows with hairlines between them.
- **Agent:** the `AgentMark` (56 px, `aria-hidden`) is the head's icon (`ScreenHead` `icon`), and the head keeps the
  class `agent-head` so `orb-drawn` rows still find it; the `Threads` and `Stage` buttons sit in `.scr-aside`. The
  composer form is `data-box="chat"` (cards: see "Agent cards" above).
- **Run History:** the `Background Agents` link sits in `.scr-aside`.
- **Ratings and company ledger:** Ratings' `New rating` and the ledger's `Filing ↗` and `All facts` links sit in
  `.scr-aside`.

### Slice 4: sources in the panel

`SourceSplit` and the page's own source columns go from these four screens; each publishes the open source with
`useContextSelection`, the panel head showing the source's title and the `Source` tab its `SourcePanel` content. The `Source` tab holds the component's body without its own header or
`Close` button: the panel head carries the title, and `Close source` is the only close. `FactTrailPanel`'s own `Escape`
listener goes (the panel's `Escape` of decision 7 replaces it).

| Screen | Opened by | Panel head title | `Source` tab shows |
|---|---|---|---|
| `#/library` (Run results, By company) | a field's source link (`FieldDetail`, `ExtractionResultsTable`), as on `main` | the document's title as `SourcePanel` shows it on `main` | the same `SourcePanel` content as on `main` |
| `#/theme/<run>` (Theme Builder table) | clicking a row, then `view source` in its company detail, as on `main` | the same | the same |
| `#/companies/<ref>/facts` | a fact row, as on `main` | the trail's `field_id`; detail `period_end · basis` as the trail heading on `main` shows them | the fact trail (`FactTrailPanel` content) |
| `#/companies/<ref>` (ledger) | a value, as on `main` | the same | the fact trail (`FactTrailPanel` content) |
| `#/companies` (the embedded ledger, same `CompanyLedgerView`) | a value, as on `main` | the same | the fact trail; the embedded column itself stays (decision 6) |
| `#/reporting` | every `Preview` button on the page (the previous-reports table and the two shown after a render), each as on `main` | `Preview — <report title>` | the preview's page thumbnails (`Page 1` … `Page n`), click to enlarge as on `main` |

Parsed documents on `#/library` keeps its inline expand (`tr.detail-cell` with the cached text) as on `main`; it opens
no source in the panel.

The `Source` tab's content ends with a `Close source` button; it and `Escape` (focus on the page, not in a field)
clear the selection (decision 7 for `Escape` below 1600 px).

### Slice 5: the Agent stage in the panel

The Stage aside (`aside.agent-stage`) and the Stage drawer go. While a plan, exploration, refine or present thread is
selected, the page publishes a selection titled with the thread's title whose `trace` tab holds the stage of
decision 8. An ask thread or no thread publishes nothing (panel `Ask` only). The head's `Stage` button opens the panel
on `Trace`. Below 900 px the Threads drawer stays as on `main`.

## Dependencies

| Slice | Needs on `main` first |
|---|---|
| all | `context-panel` slice 4 (owner's card); slices 1-3 also need its slice 3 (`#577`) |
| 2 | `stewardiq-stewardos` slice 4 (`#574`, sidebar and StewardIQ files) |
| 3 | `walkthrough-pages` slice 3 (`#528`, `ArgusWalkthrough.tsx`) |
| 4 | slice 1 (Data Library and company pages) and slice 2 (`#/reporting`) |
| 5 | slice 3 (Agent head) |

Slices 1, 2 and 3 can run in parallel once their dependencies merge.

## Acceptance

Viewport 1680 × 900 (the panel docked), Marine, unless a row says otherwise. "e2e stack" is the stack as
`backend/scripts/e2e_stack.sh up` seeds it (portfolio demo, N-PX votes, voting demo; no demo pack, no triage items,
no Argus runs). Holdout rows intercept with `page.route` whatever that stack lacks. "demo pack" (evaluator rows only)
is the stack with the demo pack imported, as in the `verify` skill.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | e2e stack | Open each slice-1 route of the head table (`<ref>` a company the stack serves, or intercepted) | Each has exactly one `header.scr-head` in `main#main`; its breadcrumb items read the table's crumbs in order, the last with `aria-current="page"` | holdout |
| AC-2 | 1 | The same | Read `main#main h1` on each | Exactly one `h1` per screen, inside the `header.scr-head`, with the table's text | holdout |
| AC-3 | 1 | The same | Read `p.scr-lead` on each | Where the table names a lead, the text starts with it; where it says —, no `p.scr-lead` | holdout |
| AC-4 | 1 | The same | Run frame check F on each | No element fails it | holdout |
| AC-5 | 1 | e2e stack | Open `#/issues` and `#/outputs` | The selected filter button (`All (…)`) has the computed background of a `--arp-sel` probe and the text colour of an `--arp-ink` probe | holdout |
| AC-6 | 1 | The same as AC-4, Schneeweiß (`localStorage["arp.theme"]="light"`) | Run frame check F on `#/library`, `#/securityMaster`, `#/companies` | No element fails it | holdout |
| AC-7 | 1 | e2e stack, 390 × 844 | Open each slice-1 route | `document.documentElement.scrollWidth` ≤ 390 on each | holdout |
| AC-8 | 1 | e2e stack | Click the `Data Hub` crumb on `#/feeds` | The hash becomes `#/dataHub` | holdout |
| AC-9 | 1 | demo pack, Kinder Morgan `#/companies/50a8df2d-cffa-44f3-91e2-cee0f3f0b9cf` | Open it, then its facts page | Ledger: crumbs `Data Hub / Companies / Kinder Morgan Inc.`, the ticker line under the head, no `← All companies`; facts: `Data Hub / Companies / Kinder Morgan Inc. / Facts`, no `p.scr-lead`, and `p.company-meta` starting with `US · Energy` directly after the `header.scr-head`; both pass frame check F | evaluator |
| AC-9b | 1 | e2e stack, `GET /api/company-list` intercepted with two companies, `GET /api/companies/<first>/ledger` intercepted | Open `#/companies`, click the first company | `.ledger-side` shows the first company's name as its `h2`; `main#main` holds exactly one `header.scr-head` and one `h1` (`Companies`) | holdout |
| AC-10 | 1 | demo pack | Look at the slice-1 screens in Marine and Schneeweiß at 1680 and 1440 | Each reads like `#/transition/plans`: breadcrumb, title, lead, unframed sections, hairline tables; no section box, no filled accent tab | evaluator |
| AC-11 | 2 | e2e stack (no extra data; `#/rfp/<id>` with an intercepted project) | Open each slice-2 route | AC-1, AC-2 and AC-3 hold with the slice-2 rows of the table; on `#/rfp/<id>` `main#main` has no link whose text contains `All RFPs` | holdout |
| AC-12 | 2 | The same | Run frame check F on each | No element fails it | holdout |
| AC-13 | 2 | e2e stack | Open `#/stewardship/workbench` | `.scr-aside` holds the buttons `Synthetic sample` and `Portfolio holdings`; the pressed one has the `--arp-sel` background of AC-5 | holdout |
| AC-14 | 2 | e2e stack, the triage queue `GET` intercepted with two pending items proposed by another user, the ratify `POST` intercepted | Open `#/triage` | Each of the two `li.triage-row` carries `data-box="decision"`; no other element inside `main#main` carries `data-box` | holdout |
| AC-15 | 2 | The same | Press `J`, then `A` | Exactly one ratify `POST` is sent, for the second item (`J` moved to it), as on `main` (regression of the triage keys) | holdout |
| AC-16 | 2 | e2e stack, 390 × 844 | Open each slice-2 route | `scrollWidth` ≤ 390 on each | holdout |
| AC-17 | 2 | e2e stack, Schneeweiß | Run frame check F on `#/engagement`, `#/rfp`, `#/reporting` | No element fails it | holdout |
| AC-18 | 2 | demo pack | Look at the slice-2 screens in both themes at 1680 and 1440 | As AC-10 | evaluator |
| AC-19 | 3 | e2e stack | Open each slice-3 route (an intercepted authority run for `<run>`) | AC-1, AC-2 and AC-3 hold with the slice-3 rows of the table | holdout |
| AC-20 | 3 | The same | Run frame check F on each | No element fails it | holdout |
| AC-20b | 3 | e2e stack, `#/agent/<plan>` with an intercepted plan of `status: "draft"` | Read the cards, run frame check F | The approval card carries `data-box="decision"`; the brief card carries no `data-box`; no element fails F | holdout |
| AC-20c | 3 | e2e stack, `#/agent/<plan>` with an intercepted approved plan whose calls are `[{status: "running"}, {status: "done"}]` | Read the call cards, run frame check F | The running call card carries `data-box="agent"`; the done call card carries no `data-box`; no element fails F | holdout |
| AC-21 | 3 | e2e stack | Open `#/history`, `#/agent`, `#/backgroundAgents` | None has a `nav.hub-nav` or any `nav.sub-nav` | holdout |
| AC-22 | 3 | e2e stack | Read the sidebar's top rows on `#/home` | In order: `Home`, `Needs you`, `Agent` (`href="#/agent"`), `Runs` (`href="#/history"`), then the workspace's groups | holdout |
| AC-23 | 3 | e2e stack | Open `#/history`, `#/history/<any id>`, `#/backgroundAgents`, `#/agent` | The sidebar row with `aria-current="page"` is `Runs`, `Runs`, `Runs`, `Agent` | holdout |
| AC-24 | 3 | e2e stack | Read `document.title` on the three Runs screens | `Run History · ARP`, `Agent · ARP`, `Background Agents · ARP` | holdout |
| AC-25 | 3 | e2e stack | On `#/history` click `Background Agents` in `.scr-aside` | The hash becomes `#/backgroundAgents` | holdout |
| AC-26 | 3 | e2e stack | Open the command palette (`Ctrl+K`), type `Background` | An item `Background Agents` leads to `#/backgroundAgents` (must not change) | holdout |
| AC-27 | 3 | e2e stack, dark then light, 1440 × 960 | Open `#/agent` | `header.scr-head.agent-head` holds exactly one `svg.agent-mark[aria-hidden="true"]` 56 px wide, left of the `h1` (its right edge ≤ the `h1`'s left edge) | holdout |
| AC-28 | 3 | e2e stack | Open `#/agent` | `.scr-aside` holds the buttons `Threads` and `Stage` (in the DOM; at 1680 both hidden in slice 3 as on `main`, AC-41 changes `Stage` in slice 5); the composer form carries `data-box="chat"` | holdout |
| AC-29 | 3 | e2e stack, an intercepted authority run `Hydrogen` at `awaiting_sources` with two candidates | Open `#/taxonomy/authority/<run>` | Crumbs `Theme Lab / Define theme / Authority sources / Hydrogen`; no `a[href="#/taxonomy"]` with text `Taxonomies` outside the breadcrumb; the two candidates are `li` rows that pass frame check F and keep their checkbox, title link, chips and summary | holdout |
| AC-30 | 3 | e2e stack, 390 × 844 | Open each slice-3 route | `scrollWidth` ≤ 390 on each | holdout |
| AC-31 | 3 | demo pack | Look at the slice-3 screens in both themes at 1680 and 1440 | As AC-10; the Runs screens show no tab strip above the head | evaluator |
| AC-32 | 4 | e2e stack, `#/library` Run results, the run list and one run with one field that has one citation whose `quote` is `ALPHA-TEXT-1` (`source_filename` set, no `page`), intercepted | Open that field's source | `aside.ctx-panel` tablist is `Source`, `Ask` with `Source` selected; the `Source` tab's excerpt contains `ALPHA-TEXT-1`; `main#main` has no `.split-review` and no `.source-panel` | holdout |
| AC-33 | 4 | The same | Press `Close source` | The tablist is `Ask` only; the panel head reads the page title `Data Library` | holdout |
| AC-34 | 4 | The same, focus on the page body | Open a source, press `Escape` | As AC-33 | holdout |
| AC-35 | 4 | The AC-32 intercepts, viewport 1440 × 900, the panel closed | On `#/library` open the source, press `Escape`, then `Open panel` in the status line | The panel opened as the overlay on `Source`; `Escape` closed it; reopened, its tablist is `Ask` only | holdout |
| AC-36 | 4 | e2e stack, a theme run `T` with a match row that has one citation whose `quote` is `BETA-TEXT-2`, intercepted | On `#/theme/T` click the row, then `view source` in its company detail | The `Source` tab's excerpt contains `BETA-TEXT-2`; `main#main` has no `.split-review` and no `.source-panel` | holdout |
| AC-37 | 4 | e2e stack, a company `C`, its facts and one fact with `field_id` `Revenue` whose trail holds a citation `GAMMA-QUOTE-3`, intercepted | On `#/companies/C/facts` click the `Revenue` row | `aside.ctx-panel .ctx-head h2` reads exactly `Revenue`; the `Source` tab contains `GAMMA-QUOTE-3` and no `h2`; `main#main` has no `.trail-panel`, no `.ledger-trail` and no `.split-review` | holdout |
| AC-37b | 4 | The AC-37 intercepts plus the ledger of `C` | On `#/companies/C` open `Revenue`'s trail as on `main` | As AC-37 | holdout |
| AC-37c | 4 | The AC-37b intercepts plus `GET /api/company-list` with `C` | On `#/companies` select `C`, open `Revenue`'s trail in the embedded ledger | As AC-37; `.ledger-side` is still shown | holdout |
| AC-38 | 4 | e2e stack, `#/reporting` with an intercepted previous report titled `Q3 pack`, status `completed`, preview `page_count` 2 | Press its `Preview` | The panel head reads `Preview — Q3 pack`; `Source` holds two thumbnails with alt texts `Page 1` and `Page 2`; no `.source-panel` in `main#main` | holdout |
| AC-39 | 4 | e2e stack | Open `#/history`, `#/home` | The tablist is `Ask` only on both (regression of `context-panel` AC-1) | holdout |
| AC-40 | 4 | demo pack | Walk AC-32 to AC-38 in both themes at 1680 and 1440 | The source reads as on Argus Review's panel; the list keeps its width when the source opens | evaluator |
| AC-41 | 5 | e2e stack, `#/agent/<plan>` with an intercepted plan of three script lines | Open it | No `aside.agent-stage` in the page; the panel tablist is `Trace`, `Ask` with `Trace` selected; the `Trace` tab holds the tabs `Board`, `Steps`, `Diff`, `Audit`, `Mini-app` in this order, `Board` with `aria-selected="true"`; the head's `Stage` button is visible, `Threads` hidden | holdout |
| AC-42 | 5 | The same | Select `Steps` in the `Trace` tab | `pre[aria-label="Plan steps, read-only"]` in the `Trace` tab holds the plan's three script lines | holdout |
| AC-43 | 5 | e2e stack, `#/agent` with no thread selected, then an intercepted ask thread selected | Read the panel and the head each time | Tablist `Ask` only both times; the head's `Stage` button is disabled both times | holdout |
| AC-43b | 5 | e2e stack, an intercepted refine thread selected | Read the panel | Tablist `Trace`, `Ask`; `Trace` holds the refine stage as on `main` and no `Board` tab | holdout |
| AC-43c | 5 | e2e stack, an intercepted done exploration selected, its `POST /api/agent/explorations/<id>/miniapp` intercepted with the exploration and a mini-app | Press `Show as mini-app` | The panel is open on `Trace`; its `Mini-app` tab has `aria-selected="true"` and is `document.activeElement` | holdout |
| AC-43d | 5 | e2e stack, an intercepted present thread selected | Read the panel | Tablist `Trace`, `Ask`; `Trace` holds the present stage as on `main` and no `Board` tab | holdout |
| AC-44 | 5 | e2e stack, 1440 × 900, panel closed, `#/agent/<plan>` | Press `Stage` | The panel opens as the overlay on `Trace` | holdout |
| AC-45 | 3 | e2e stack, `#/agent`, the ask request held 2 s by `page.route` | Send a question, read `header.agent-head svg.agent-mark` after 1 s and again after the answer | It has class `work` after 1 s and no class `work` after the answer (regression of `orb-drawn` AC-14a) | holdout |
| AC-47 | 3 | e2e stack | From `#/home` click the sidebar's `Runs`, then `Background Agents` in `.scr-aside`, then reload | The hash is `#/backgroundAgents` and the `Runs` sidebar row has `aria-current="page"`, before and after the reload (journey) | holdout |
| AC-48 | 4 | The AC-32 intercepts | On `#/library` open the field's source, then reload | Before the reload the panel shows `Source`; after it the tablist is `Ask` only and `main#main` has no `.source-panel` (journey) | holdout |
| AC-49 | 1 | e2e stack, `GET /api/transition-projects/<id>/analysis` intercepted with `companies: []` | Open `#/transition/plans`, read `.scr-page .card.ti-empty` | All four computed `border-*-width` are above 0 px (decision 1: Design Studio keeps its boxes; must not change) | holdout |
| AC-50 | 2 | e2e stack, `localStorage["arp.reviewer"]="Tester"`, `GET /api/stewardship/universe` intercepted (`source: "sample"` first, `"portfolio"` after the `PUT`), the `PUT` intercepted | On `#/stewardship/workbench` press `Portfolio holdings` in `.scr-aside` | Exactly one `PUT /api/stewardship/universe` with body `{"source": "portfolio"}` is sent, and the button then has `aria-pressed="true"` (must not change) | holdout |
| AC-51 | 2 | e2e stack, the selection candidates `GET` intercepted with an empty list | Open `#/selection` | The pressed `.sw-queues` button has the computed background of a `--arp-sel` probe and the text colour of an `--arp-ink` probe | holdout |
| AC-52 | 1 | e2e stack, a company `C` and its ledger intercepted | Open `#/companies/C` | `main#main` has no link whose text contains `All companies` | holdout |
| AC-46 | 5 | demo pack | Walk Agent with a plan, an exploration and a refine thread in both themes, panel at 440 and 720 px | `Trace` shows the thread's stage with no horizontal scroll inside `.ctx-body`; for the plan and exploration `Board` … `Mini-app` are all visible without scrolling; the page has no `aside.agent-stage` and no Stage drawer | evaluator |

Must not change: what each screen does (its buttons, filters, forms and API calls), the triage keys (AC-15), the palette's `Background Agents` item (AC-26), the
Agent's ask path and mark (AC-27, AC-45), the panel's Ask-only state on pages without a selection (AC-39), and the
~36 screens that already have the new head.

### Repo tests the slices may change

The repo rule is that no test is deleted or weakened without being listed. These tests read markup the slices remove;
the slice PR changes them to read the new markup (or retires the assertion) and lists each one with the AC row that
now covers it:

| Slice | Test | Reads |
|---|---|---|
| 1 | `frontend/tests/AppRouting.test.tsx`, `frontend/tests/ArgusLedger.test.tsx` | the `All companies` back link (decision 9) |
| 2 | (none found on `main` a476d60) | — |
| 3 | `frontend/tests/agent.test.ts`, `frontend/tests/RdLabSlice1.test.tsx` | the `HUBS` `Runs` entry |
| 3 | `frontend/tests/AppSidebar.test.tsx` (its AC-8/AC-9 and AC-10 tests) | the sidebar href list; it gains `#/agent`, `#/history` after `#/review` |
| 3 | `frontend/tests/startPage.test.ts`, `backend/tests/e2e/test_ui_polish_1.py` | `.hub-nav` |
| 4 | `frontend/tests/SourceSplit.test.tsx`, `frontend/tests/ThemeBuilderResultFirst.test.tsx`, `frontend/tests/polishMinors.test.ts`, `backend/tests/e2e/test_showcase_themes_screens.py` | `.split-review` on the slice-4 screens |
| 5 | `backend/tests/e2e/test_agent_miniapp.py`, `backend/tests/e2e/test_refine_agent.py` | `aside.agent-stage`, the Stage drawer |

A test not in this list that breaks is a finding for the slice's reviewer, not a reason to weaken it.

### Earlier rows this spec supersedes

- `rd-lab-target-state` AC-7 (the `Runs` entry of `HUBS` unchanged): `HUBS` is empty after slice 3.
- `app-layout-linear` AC-9 and AC-10 and `rd-lab-stepper` AC-51 (the sidebar links after `Needs you`): the sidebar now
  has `Agent` (`#/agent`) and `Runs` (`#/history`) after `Needs you`; these rows read the links after `Runs`
  (`rd-lab-stepper` AC-51: between `Runs` and `Argus`). The test-writer updates their holdout twins in the slice-3
  holdout PR.
- `orb-drawn` AC-13a: `.agent-head` now is the `header.scr-head.agent-head`; the row's check (one 56 px mark in
  `.agent-head`) still holds, and AC-27 restates it with the head.
- Any holdout row that reads `nav.hub-nav` on the Runs screens, the Stage column or drawer on `#/agent`, `.split-review`
  or `.source-panel`, `.trail-panel`, `.ledger-trail` on the slice-4 screens, or `.page > h1` / `header.page-header` on the screens of the
  head table: the test-writer lists them and retires them in the holdout PR of the slice that removes them.
