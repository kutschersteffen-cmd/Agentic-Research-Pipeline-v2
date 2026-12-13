# The A1+ B layout: Home, status line, wait chart and the Ask drawer

Status: Approved 2026-12-12, self-approved under the owner rule of 2026-11-28 after 3 spec-critic rounds (59 findings, all fixed)
Slug: `app-a1b-layout`
Risk: `risk:normal` for every slice (frontend, plus two read-only API routes in slice 2; no schema or migration change)
Size: `L`, four slices, one PR each. Each slice PR says `Spec: app-a1b-layout` and runs the Acceptance rows of its
slice (the table has a Slice column). A row of a later slice is skipped, not failed, until that slice is on `main`.
Rows are written to hold on every later slice too; where a later slice extends a text, the row says so.

## Summary

The owner approved the A1+ B design ("Workspaces zuerst") on 2026-12-09 and, on 2026-12-12 20:20 UTC, chose to build
it into the app in slices through the factory (card "Build the A1+ B layout into the v2 app?", answer "Yes, in slices
via factory"). The design lives in the clickable prototype https://claude.ai/artifact/BwEg2BbLoN3sfQbqjFZLUJ (files in
the project folder `app-prototype/`). This spec builds five of its parts:

1. **Home** becomes a decision page: a headline that counts what waits, a full-width **Running now** box (one column
   per running agent: step bar and the last three log lines), the five **workspaces as ruled rows** (drawing, name,
   purpose, the process chain with done/agent/waiting steps, and what waits there), then the existing **Needs you**
   list with its decision panel.
2. **A status line** at the bottom of every app page: what waits, how many agents run, when the data was last
   fetched, and the keys that work on the page.
3. **Keys** `J` `K` (move), `A` (approve), `E` (edit), `R` (reject) on the two pages with a decision list, `/`
   (ask) and `W` (wait chart) everywhere.
4. **The wait chart**: a sheet that opens upward from the status line, one lane per workspace, each waiting item
   on the day it started waiting, running agents in today's column.
5. **The Ask ARP drawer**: one drawer on the right for every page, which sends the page's context with each
   question, lists earlier chats and continues them.

The sidebar, the workspace pages and the inner screens keep their layout (spec `app-layout-linear`); they gain the
status line, the drawer and the agent colour.

## Basis

- Owner decisions (Berlin time): 2026-12-09 07:08–08:22 (running-now agent box with a pulsing dot, full width;
  workspaces more clearly visible, as rows with icons; wait chart as a sheet that pops up from the bottom; no
  blinking cursor in logs, the current log line highlighted instead; no one-sided thick bars; cards only for a live
  agent, a decision or a chat; current workspace icons and the isometric drawings), 2026-12-12 21:20 (build it, in
  slices via the factory). Standing colour roles: amber = a person must act, blue = an agent works, ink = settled.
- Reference screenshots of the prototype, committed in `docs/superpowers/specs/assets/app-a1b-layout/`
  (`<part>-<theme>-<width>.png`, theme `dark` = Marine, `light` = Schneeweiß): `home-*` and `home-full-*` (Home),
  `wait-chart-*` (sheet open), `ask-drawer-*` (drawer open, empty), `ask-answer-*` (drawer with an answer),
  `ask-drawer-push-dark-1680.png` (drawer beside the page at 1680 px), `workspace-argus-*` (a workspace page with
  the status line). The prototype uses sample data and the old workspace names; names, numbers and log lines in the
  pictures are samples. The pictures are the reference for layout, spacing and sizes; where this text and a picture
  differ, this text wins.
- Builds on `app-layout-linear` (sidebar, `DecisionPanel`, `WorkspaceDrawing`, `WorkspaceIcon`, Home's Needs you
  list), `agent-panel` (`POST /api/agent/turns` with a `context`, `TurnCard`), `argus-run-backend` (`GET
  /api/runs/{id}/progress`, `GET /api/runs/{id}/calls`) and `orb-drawn` (the `AgentMark` component, its slice 2).
- Workspace names are those of PR #449: Argus View, Theme Lab, StewardIQ, Design Studio, Data Hub (`WORKSPACES` in
  `frontend/src/lib/processes.ts`; sidebar order `SIDEBAR_ORDER`).

## Decisions taken (defaults; the owner can change them in a word)

1. **Agent blue replaces the purple running colour app-wide.** `--arp-run` becomes blue (`#8FB4F0` Marine, `#2A4FB0`
   Schneeweiß), as the prototype's `--agent`. Everything that shows running work (sidebar dots, process steps, the
   landing pill, the agent mark's working core through `--orb-working: var(--arp-run)`) turns blue with it. A new
   token `--arp-run-wash` (`rgb(143 180 240 / 0.10)` Marine, `rgb(42 79 176 / 0.07)` Schneeweiß) is the highlight of
   the current log line. The `WorkspaceDrawing` "running" accent gradients follow: `.ws-g-now-0` / `.ws-g-now-1`
   become `#22345A` / `#0D1528` (Marine) and `#E3EAF8` / `#C3D2F0` (Schneeweiß), the prototype's values.
2. **`Ctrl K` / `⌘K` stays the command palette** (search and ask), `Ctrl J` stays "go to the Agent screen". The
   prototype's `Ctrl K` = ask is not taken; `/` opens the drawer. The palette's own "Ask" entry opens the drawer with
   the question instead of going to the Agent screen (slice 2).
3. **What "waiting" plots.** The wait chart and the workspace rows show open review items (`GET /api/review/items`),
   dated by their run's `created_at`. StewardIQ decisions and ballots (`GET /api/waiting` `decisions`, `ballots`)
   have no date: they show as a count in StewardIQ's row and lane, not as marks. The status line count is `GET
   /api/waiting` `total`, the same number as the sidebar's Needs you. Items of run types that belong to no
   workspace's `runTypes` (`identity`, `discovery`) count in Argus View, where their Identify and Documents steps
   live: "the workspace of an item" below means the workspace whose `runTypes` include its run type, else Argus View.
   `workspaceOfItem` in `lib/home.ts` gets that fallback, so the Needs you pills count such items under Argus View
   too.
4. **Running agents are runs with status `running` or `pending`** (`ACTIVE_STATUSES`, `GET /api/runs`), the same
   set the process chains already treat as running. A run is *traced* when its `GET /api/runs/{id}/progress` has a
   company with a stage whose status is not `not_reached`; its step bar and log come from the trace. Other runs
   (theme, discovery and the other non-extraction run types write no trace today, and a run whose `/progress` or
   `/calls` request fails) show a company count bar and the line `No log lines yet.`; no backend change for them.
5. **`E` (edit) only where an edit exists.** Argus Review has Override (key `O` today): `E` opens it too. Home's
   decision panel has Approve and Send back only, so Home lists and handles `J K A R`, not `E`.
6. **Chats are the person's own turn threads.** Slice 2 adds two read-only routes over the existing turn store
   (`app_documents` namespaces `agent_turn`, `agent_thread`); no new table. The Agent screen's ask threads
   (`/api/agent/ask-threads`) are a different store and stay where they are.
7. **Inline asks stay.** `PinnedAsk` boxes that are part of a page (Argus chat card, Company ledger, Argus detail and
   results, Theme Lab head) stay. Only the workspace pages' head button `Ask about <name>` changes: it opens the
   drawer instead of a popover.
8. **No undo, no hover cards.** The prototype's Undo after a decision and its hover detail cards are not built (no
   reopen endpoint; hover cards are a separate change).

## Dependencies

| Slice | Needs on `main` first |
|---|---|
| 1 Shell and Home | `main` 9144a92 |
| 2 Ask drawer | slice 1 |
| 3 Wait chart | slice 1 |
| 4 Agent mark places | slices 1–3 and `orb-drawn` slice 2 (`frontend/src/components/AgentMark.tsx`) |

Slices 2 and 3 can run in parallel.

## What changes

### Slice 1: shell and Home

1. **Tokens.** In `frontend/src/index.css`, the first `:root {` block (Marine) sets `--arp-run: #8FB4F0` and adds
   `--arp-run-wash: rgb(143 180 240 / 0.10)`; the `:root[data-theme="light"] {` block (Schneeweiß) sets
   `--arp-run: #2A4FB0` and adds `--arp-run-wash: rgb(42 79 176 / 0.07)`. Nothing else in the palette changes.
2. **Status line.** `frontend/src/components/StatusLine.tsx` renders `footer.app-status` as the last child of
   `main#main` on every page that has the sidebar (not on `#/welcome`). `main#main` becomes a flex column with
   `min-height: 100vh`; the footer has `margin-top: auto`, `position: sticky`, `bottom: 0` and negative side and
   bottom margins equal to `main`'s padding, so it spans `main`'s full width and sits on the viewport's bottom edge
   on short and long pages alike. It is 32 px high, a 1 px top rule in `--panel-border`, background `--bg`, text Geist Mono 12 px in the muted ink. Left to right:
   - `a.app-status-wait` to `#/review` with the text `<n> waiting`, `n` = `GET /api/waiting` `total`; the number
     and word are in `--arp-amber`. When `total` is 0 the text is `Nothing waiting` in the muted ink; while the
     count is unknown (not loaded or failed) the element is absent. Slice 3 turns it into the wait-chart button.
   - `span.app-status-agents`: `<k> agents running` (`1 agent running`) in `--arp-run` with an 8 px round pulse dot
     before it (`span.pulse`), `k` = runs with status `running` or `pending`; `No agent running` in the muted ink without a dot
     when `k` is 0; absent while runs are unknown. From slice 2 on, a question out in the Ask drawer counts as one more agent at
     work in `k`, so the figure never reads `No agent running` beside a working mark (Home's lead sentence still counts runs only).
   - `span.app-status-sync`: `last sync HH:MM`, local time of the last successful `GET /api/runs` answer; absent
     until the first one.
   - `span.app-status-keys` (always rendered, possibly empty), pushed right: the key hints of the page, each key in a `kbd`. Home:
     `J K move · A approve · R reject`. `#/argus/review` (with or without a run): `J K move · A approve · E edit ·
     R reject`. Other pages: none until slices 2 and 3 add `/ ask` and `W wait chart` to every page (they go last,
     `W` before `/`).
   At 640 px and narrower only the wait element and the agents element show; the sync time and the keys are
   `display: none`.
3. **Keys.** A key press is ignored when its target is an `input`, `textarea`, `select` or `[contenteditable]`, when
   Ctrl, Alt or Meta is held, or when a `dialog:modal` or an `[aria-modal="true"]` element is open (the command
   palette is a modal `dialog`). `Escape` is exempt from the target rule (it works from the composer or any
   field, but not while a modal dialog is open): it closes the most recently opened of the Ask drawer and the
   wait sheet.
   - Home: `J` chooses the next of the rows the Needs you list shows (the first if none is chosen; it stops at the
     last), `K` the previous one;
     choosing opens the decision panel as a click does. `A` presses the open panel's `Approve`, `R` its `Send back`;
     with no panel open, or the button absent or disabled, nothing happens.
   - `#/argus/review`: `J` and `K` do what `ArrowDown` and `ArrowUp` do there today, `E` what `O` does (open
     Override). `A`, `R`, `O` and the arrows keep working.
4. **Home head** (`frontend/src/pages/Home.tsx`, `header.home-head`). A crumb `p.home-crumb` with the local date
   (`Saturday 12 December`). One `h1`:
   `<n> items wait for your decision` with the number in a `span` coloured `--arp-amber`, `1 item waits for your
   decision`, or `Nothing waits for your decision` (n = `GET /api/waiting` `total`); `Home` while it is unknown. Under
   it one sentence: `The oldest since <d Month>, in <workspace name>. ` (the open review item whose run has the
   earliest `created_at`; left out when there is none) followed by `<k> agents running.`, `1 agent running.` or
   `No agent running.` (left out while runs are unknown). On the right one primary button `New extraction` linking
   to `#/argus/new` (slice 2 adds `Ask ARP` before it). The greeting, the `N agents working` pill, the lead line,
   `Reports` and `Open Needs you` go.
5. **Running now** (`frontend/src/components/RunningNow.tsx`, `section.running-now`). Shown on Home under the head, full content width,
   only when at least one run is running (decision 4). A card (the one card on Home besides the decision panel): 1 px
   border `--panel-border-strong`, radius 12 px, background `--panel`, padding 16 × 20 px. Its header: the 8 px pulse dot,
   `h2` `Running now`, and right-aligned `span.running-count` `<k> agents` (`1 agent`). Below, one column per running run, newest
   `created_at` first, at most three; the columns sit side by side when the viewport is wider than 980 px (media
   query; a 1 px `--panel-border` rule between them) and stack otherwise. A fourth or later run adds the link `+<m> more running` to `#/history` under the columns.
   Each column (`div.running-agent`):
   - Title link `<workspace name>: <run type label>` (`runTypeLabel`), plus `, <params.schema_name>` when the run has
     one. Workspace = the one whose `runTypes` include the run's type (`decisionRunType`); `Agent` when none does.
     It links to `#/argus/monitor/<run_id>` for run types `extraction` and `transition_plan`, else to
     `#/history/<run_id>`.
   - Right of the title, Geist Mono 12 px in `--arp-run`: `<stage> <n>/5` for a traced run (`<stage> failed` in
     `--arp-red` when the current stage is `failed`), `queued` for a `pending` run, `companies <d>/<c>` otherwise.
   - A step bar (`div.running-steps`, `aria-hidden`), segments 4 px high with 4 px gaps. A traced run (decision
     4) has five segments for the stages `read`, `find`, `extract`, `check`,
     `combine`; `skipped` counts as `done`. The current stage is the last stage, in that order, that has status
     `running` in any company; else the first stage that is `failed` in any company; else the first stage not
     `done` in every company. Segments before it are `--muted`, the current one `--arp-run` (`--arp-red` when it
     is `failed`), later ones `--panel-border-strong`; `n` is its position (1–5). A `pending` run has as many
     segments as it would have running (5 traced, else `min(c, 10)`), all `--panel-border-strong`. An untraced run has `min(c, 10)` segments, `c` =
     `company_count`, `d` = `completed_count + failed_count`; the first `round(d / c × segments)` are ink, the next
     one `--arp-run`, the rest `--panel-border-strong`. (Here and below, "ink" means `--muted`.)
   - A log tail (`ol.running-log`, Geist Mono 13 px), in every column. For a traced run: the last three calls by
     `created_at`, oldest first, of `GET /api/runs/<id>/calls?company_id=<c>`, where `c` is the first company (in
     `/progress` order) that has a stage with status `running`, else the last company in that order; each line
     `HH:MM` (local) in the muted ink, a space, then `<stage> · <company name>` (name
     from the run's `/progress`, else the `company_id`), then ` · <field_id>` when the call has one, then
     ` · failed` when it has an `error`. The last line is the current one: background `--arp-run-wash`, its time in
     `--arp-run`, radius 4 px. No blinking cursor or caret anywhere. For an untraced run, or with no calls, the list
     holds one `li` `No log lines yet.`
   - The box refetches runs, `/progress` and `/calls` every 3 s while it is shown and requests nothing for runs
     that are not running. Under `prefers-reduced-motion: reduce` no `span.pulse` animates (`animation-name:
     none`).
6. **Workspace rows** (`frontend/src/components/WorkspaceRows.tsx`). A section `Workspaces` with a legend on the
   right (`done` ink dot, `agent working` `--arp-run` dot, `waits for you` `--arp-amber` dot), then one `li.ws-row`
   per workspace in `SIDEBAR_ORDER`, separated by 1 px `--panel-border` rules, no card, background transparent.
   Breakpoints are viewport widths (media queries): above 1280 px three columns
   (`280px minmax(0,1fr) 300px`, gap 32 px); 981–1280 px `220px minmax(0,1fr) 260px`; 641–980 px the third column
   moves under the second; 640 px and narrower one column. Each row:
   - **Who:** the `WorkspaceDrawing` (72 px wide, its accent `now` when a run of the workspace is running, else
     `wait` when something waits there, else none), the name as a link to `#/<id>` (18 px, weight 500) and the
     `purpose` without its final full stop.
   - **Process chain:** the process shown is the first of `w.processes` with a step in state `now`, else the first
     with a step in state `wait`, else the first; its `title` sits above the chain, followed by `+<p> process` or
     `+<p> processes` when the workspace has more. The chain (`ol.ws-chain`) has one `li` per step with the step's
     state as a class (`done`, `now`, `wait`, `failed`, `idle`, or `planned` for a planned step) from
     `stepState(step, runs, flow, activity)` (Home loads `activity` with `useActivity()` and the flow with
     `useHouseFlow()`, as `WorkspacePage` does), a 14 px dot (done: ink with a check; now: `--arp-run` ring with a dot;
     wait: `--arp-amber` ring with a dot; failed: `--arp-red` ring; idle and planned: a hollow `--panel-border-strong` ring) on a
     1 px connecting line, and the step `label`. Under a `now` step `agent working` (with `, <stepCount>` when
     `stepCount(step, runs)` returns text) in `--arp-run`; under a `wait` step `waits for you` in `--arp-amber`. Only
     non-planned steps are links, to `stepHref(step)`.
   - **What waits:** the workspace's open review items (decision 3), oldest first by run `created_at`, then by
     `item_key` (the order of `homeRows`). With items: `<n> waits for you`
     or `<n> wait for you` in `--arp-amber`, then up to two chips (`button.ws-chip`: a 6 px amber dot,
     `itemTitle(item)` and the run date `d MMM`) that choose that item in the Needs you list (filter set to the
     workspace's pill, the list scrolled to the row, its decision panel open; the panel opens for the item even when
     its row is beyond the rows shown), then `+<n−2>` as a link to `#/<id>` when more wait.
     StewardIQ adds, when `decisions + ballots` of `GET /api/waiting` is above 0, the link
     `<d> stewardship decisions` (`1 stewardship decision`) to `#/stewardship`. With nothing: `Nothing waits` in the
     muted ink.
7. **Needs you list.** The Home section "Needs you first" stays as it is (rows, workspace pills, decision panel,
   phone sheet) with its heading renamed `Needs you, oldest first`. It comes after the workspace rows at every
   width.

### Slice 2: the Ask drawer

1. **API** (`backend/arp/api/routers/agent.py`, `arp/agent/router.py` `TurnStore`), both for the signed-in
   person only:
   - `GET /api/agent/turn-threads` → `list[TurnThread]`, `TurnThread = {thread_id, title, workspace, updated_at,
     turns}`: the person's threads, newest `updated_at` first, at most 50. `title` is the first turn's `question`,
     cut to 80 characters with `…` added when cut; `workspace` the first turn's `context.workspace`; `updated_at` the
     last turn's `created_at`; `turns` the number of turns.
   - `GET /api/agent/turn-threads/{thread_id}` → `list[AgentTurn]`, oldest first; `404` with detail
     `thread not found` when the thread does not exist or is another person's.
   The list reads the `agent_thread` namespace with `JsonDocumentRepo.list_items()` filtered by `asked_by`. Run
   `scripts/export_openapi.py` and `npm run gen:api`; the client calls go through `typedApi`.
2. **Drawer** (`frontend/src/components/AskDrawer.tsx`), one instance in the app shell, rendered only while open
   (closed, it is not in the DOM; its chat state lives in the shell). An `aside.ask-drawer` labelled `Ask ARP`, fixed to the right edge, full height, 440 px wide, background `--bg`, a
   1 px `--panel-border-strong` left border. Above 1600 px wide `main` gets `margin-right: 440px` while it is open, so nothing is
   covered; from 641 to 1600 px it lies over the page; at 640 px and narrower it is 100 % wide. Content, top to
   bottom:
   - Header: `h2` `Ask ARP`; two toggle buttons `This chat` and `Chats <n>` (`aria-pressed`, `n` = the length of
     `GET /api/agent/turn-threads`); a button `Close` with the hint `Esc`.
   - **This chat** (each answer is a `TurnCard`, which renders `div.ask-card`): a context line (`div.ask-context`): the page's label in bold and its kind under it, and a ghost
     button `Use this page` that replaces the context with the page now open. The answers (`role="log"`,
     `aria-live="polite"`): each question right-aligned in a `--panel` bubble, each answer as `TurnCard`. Empty, the
     log shows `Asks about <label>. Answers cite their source; nothing changes without your approval.` and two
     suggested questions as buttons; pressing one sends it as the question. A composer: a `textarea` labelled `Question`, placeholder `Ask about <label>`,
     `Enter` sends, `Shift+Enter` adds a line, an `Ask` button. While a question is out, the log shows `Working…`.
     A failed ask shows `askErrorText` in a `p` with `role="alert"` under the question. A viewer (role `viewer`) sees the composer disabled and
     `Your role can read answers but not ask questions.`
   - **Chats:** a button `New chat about this page` (empties the chat, sets the context to the page, focuses the
     composer, switches to This chat) and the thread list: per thread its `title`, the workspace name of its
     `workspace` (`Home` for `home`; the map from turn-router names to workspaces, today the private
     `TURN_WORKSPACE` of `pages/WorkspacePage.tsx`, moves to `frontend/src/lib/askContext.ts` and both use it) and `updated_at` as `d MMM HH:MM`, and `<turns> question(s)`. Choosing one loads
     its turns into This chat; the next question continues that thread (`thread_id`).
3. **Sending.** Each question is one `POST /api/agent/turns` with `question`, `context` = the context line's context,
   `thread_id` = the chat's thread (absent for the first question of a new chat).
4. **Page context** (`frontend/src/lib/askContext.ts`, a pure function `askContext(hash, title)` →
   `{ label, kind, context }`), read when the drawer opens with an empty chat and when `Use this page` is pressed:
   | Hash | `context` | `label` | `kind` |
   |---|---|---|---|
   | `#/argus/monitor/<run>`, `#/argus/inspector/<run>…`, `#/argus/review/<run>…` | `{workspace: "argus", run_id}` | the page title | `Run` |
   | `#/argus/ledger/<company>` | `{workspace: "argus", company_id}` | the page title | `Company` |
   | `#/companies/<ref>…` | `{workspace: "data_hub", company_id: ref}` | the page title | `Company` |
   | `#/taxonomy/theme/<id>…`, `#/taxonomy/graph/<id>…` | `{workspace: "rd_lab", taxonomy_id}` | the page title | `Theme` |
   | any other page for which `workspaceOfRoute(hash)` (`lib/processes.ts`) returns a workspace; `#/argus` and `#/argus/<screen>` count as Argus View when it returns none | `{workspace}` via `TURN_WORKSPACE` | the workspace name | `Workspace` |
   | `#/home` and every other page | `{workspace: "home"}` | `Everything you can see` | `Home` |
   The page title is `document.title` without its ` · ARP` ending, as the app sets it today (e.g. `Argus View` on
   a run page; no new titles are added). Suggested
   questions: `home` `Which runs failed?` and `Which items wait longest?`; a workspace `Which runs failed?` and
   `Which issues are open?`; a run `Which values in this run need review?` and `Which values were flagged and why?`;
   a company `Which documents back this company's latest values?` and `What changed since the last report?`; a theme
   `Which companies are exposed to this theme?` and `Which sources back this theme?`.
5. **Opening and closing.** The drawer opens with `/` (key rules of slice 1), with the button `Ask ARP` (with the
   hint `/`; shown to every role) that this slice adds to the Home head before `New extraction`, with the palette's
   ask (the question is sent at once: into the open chat with its context and thread when the drawer holds one,
   else as the first question of a new chat about the page), and with the workspace pages' head button
   `Ask about <short ?? name>` (which no longer opens a popover). Opening focuses the composer; `/` while it is
   open only focuses the composer. An open drawer stays open across page changes until `Esc` or `Close`. `Esc` or `Close`
   closes it and returns focus to the element that had focus before it opened. The drawer keeps its
   chat while closed and across page changes; the context changes only by `Use this page` or `New chat about this
   page`. The status line gets `/ ask` on every page.

### Slice 3: the wait chart

1. **Button.** The status line's wait element becomes `button.app-status-wait` (`aria-controls` the sheet,
   `aria-expanded`), with an up chevron (rotated when open), the word `Wait chart` and `<n> waiting` in
   `--arp-amber` (`Nothing waiting` when 0). It toggles the sheet. `W` toggles it on every page (key rules of slice
   1); `Esc` closes it. The status line gets `W wait chart` on every page.
2. **Sheet** (`frontend/src/components/WaitChart.tsx`, `section.wait-sheet` labelled `Wait chart`). It rises from
   the status line over the page content (nothing is pushed), as wide as `main`, at most `min(56vh, 460px)` high,
   scrolling inside, background `--bg`, a 1 px `--panel-border-strong` top border, padding 16 × 40 px (12 × 16 px at 640 px and
   narrower). Opening focuses its heading; closing returns focus to the button.
3. **Content.** The heading `h2` `Waiting, <d MMM> to <d MMM>` (six days before today to today, local dates) and a
   legend (`needs you` amber dot, `agent running` blue dot). A grid with a lane label column and seven day columns;
   the column headers are `<d MMM>` and, for the last, `today`; the first column also holds every item older than
   its day and its header reads `<d MMM> and before`. One lane per workspace in `SIDEBAR_ORDER`; its label is the
   workspace name as a link to `#/<id>` and under it `<n> open` or `clear` (n = its open review items). Each open
   review item is a `button.wait-mark` in its lane, in the column of its run's `created_at` (local date): a 6 px
   amber dot and `itemTitle(item)`, accessible name `<itemTitle>, waiting since <d MMM>`. A cell shows at most three
   marks, oldest first, then `+<m>` (a link to `#/<id>`). Each running run of the workspace is a link
   `a.wait-run` in the today column: the pulse dot and `<stage> <n>/5` or `companies <d>/<c>` as in Running now,
   linking where its Running now title links. StewardIQ's lane label adds `<d> stewardship decisions` when
   `decisions + ballots` is above 0. At 640 px and narrower the grid scrolls sideways inside the sheet.
4. **Choosing a mark.** On Home it closes the sheet and chooses the item in the Needs you list (as a row chip does).
   On any other page it goes to `#/argus/review/<run_id>/<item_key>` for run types `extraction` and
   `transition_plan`, else to `#/review/<run_type>/<run_id>` (not `itemHref` of `lib/workspacePage.ts`, which
   stays as it is).

### Slice 4: the agent mark in its places

With `orb-drawn` slice 2 on `main`, the hairline `AgentMark` takes the places that spec left to this one. It never
appears elsewhere (no sidebar, toasts, tabs, favicon, empty states, buttons or rows done by a person).

1. Status line: `<AgentMark size={16} working />` replaces the pulse dot before `<k> agents running` (no mark when 0).
2. Running now: each column title gets `<AgentMark size={24} working named />` before it; the header's pulse dot
   stays.
3. Ask drawer: the header shows `<AgentMark size={24} named working={asking} />` before `Ask ARP`; each answer starts
   with a line `<AgentMark size={16} named /> ARP` above its `TurnCard`.
4. Wait chart: each `a.wait-run` shows `<AgentMark size={16} working named />` instead of its pulse dot.

## Must not change

- Every hash route of `main` opens the same page; the sidebar, its counts, the phone bar and the theme switch keep
  their behaviour (`app-layout-linear` AC-5 to AC-27).
- Home's Needs you list keeps its rows, pills, decision requests and phone sheet (`app-layout-linear` AC-31 to
  AC-36).
- `Ctrl K` opens the command palette, `Ctrl J` goes to the Agent screen.
- `POST /api/agent/turns` keeps its request and response.
- `#/welcome` has no status line and no drawer.

## Supersedes

The test-writer retires these holdout rows in the holdout change; the builder changes the matching frontend tests
and lists every test change in the PR.

- `app-layout-linear`: AC-28 (greeting `h1`), AC-29 (`Reports` and `Open Needs you` links), AC-30 (workspace cards),
  AC-37 (Needs you above the workspace band at 390) and AC-38 (Home boards). Its token tables that hold the purple
  `--arp-run` (`#B3A1EC`, `#6B55C2`) take the new blue values; `landing-linear` likewise, and
  `frontend/tests/landing.test.ts` and `frontend/tests/nightDeskTokens.test.ts` (`r2_ac1_run_token`: `--run` becomes
  `#8fb4f0`) where they assert the purple value.
- `orb-drawn` AC-18c (no `svg.agent-mark` on `#/home` and the other routes): from slice 4 on, it holds except for
  the places slice 4 adds; the test-writer narrows it to "outside `footer.app-status`, `div.running-agent`,
  `aside.ask-drawer` and `a.wait-run`".
- The workspace pages' `Ask about <name>` popover (`app-layout-linear` decision 5): AC-47 and AC-51 stay true (no
  `aside[aria-label="Ask ARP"]` before the button is pressed; the ask posts the workspace context).

## Acceptance

Unless a row says otherwise: "e2e stack" is the stack of `backend/scripts/e2e_stack.sh` with the demo pack, viewport
1440 × 900, Marine (no stored theme), browser timezone `UTC`, the clock set with
`page.clock.setFixedTime("2026-12-12T19:20:00Z")` (timers keep running), signed in as analyst
(`localStorage["arp.token"] = "t_analyst1"`). "Light" means `localStorage["arp.theme"] = "light"`. A "probe" is an
element added by the test with `color: var(<token>)`; "equals a probe" compares computed colours.
Fixtures intercept the named GETs with fixed bodies (the demo pack has no running runs and few review items):

- **F-runs** `GET /api/runs`: `R1` `extraction`, `running`, `created_at` = `updated_at` `2026-12-12T18:52:00Z`,
  `company_count` 1, `completed_count` 0, `review_count` 0, `params.schema_name` `Standard climate profile`; `R2`
  `theme`, `running`, `2026-12-12T18:40:00Z`, `company_count` 10, `completed_count` 3, `failed_count` 1,
  `review_count` 0; `R3` `extraction`, `completed`, `2026-12-02T09:00:00Z`, `review_count` 3; `R4` `theme`,
  `completed`, `2026-12-09T09:00:00Z`, `review_count` 1. Other fields as the schema requires, counts 0.
- **F-trace** `GET /api/runs/R1/progress`: one company `{company_id: "c1", name: "Nucor"}` with `read` and `find`
  `done`, `extract` `running`, `check` and `combine` `not_reached`. `GET /api/runs/R1/calls?company_id=c1`: four
  calls on `c1`, `created_at` `2026-12-12T19:03Z`, `19:05Z`, `19:07Z`, `19:08Z`, stages `find`, `extract`, `extract`,
  `extract`, `field_id` null, `revenue`, `capex`, `scope_1`, the 19:07 one with `error` `timeout`.
  `GET /api/runs/R2/progress`: `{companies: []}`; `GET /api/runs/R2/calls`: `[]`.
- **F-items** `GET /api/review/items`: three `value` items of run `R3` (`extraction`, `item_key` `k1`, `k2`, `k3`,
  titles from their payloads) and one item `t1` of run `R4` (`theme`). `GET /api/review/runs/R3/items/<key>/context`
  answers `etag` `E<n>` (`k1` → `E1` …), a `value` and one evidence passage.
- **F-waiting** `GET /api/waiting`: `review` 4, `decisions` 2, `ballots` 0, `total` 6.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | `frontend/src/index.css` | Read the first `:root {` block and the `:root[data-theme="light"] {` block | The first holds `--arp-run: #8FB4F0` and `--arp-run-wash: rgb(143 180 240 / 0.10)`, the second `--arp-run: #2A4FB0` and `--arp-run-wash: rgb(42 79 176 / 0.07)` (hex case-insensitive, spaces ignored) | holdout |
| AC-1b | 1 | `frontend/src/index.css` | Read the `.ws-g-now-0`, `.ws-g-now-1` rules and their `:root[data-theme="light"]` versions | `stop-color` `#22345A`, `#0D1528`, `#E3EAF8`, `#C3D2F0` (case-insensitive) | holdout |
| AC-2 | 1 | e2e stack, F-runs, F-waiting | Open `#/home`, `#/argus`, `#/history` in turn, each scrolled to the top | Each has exactly one `footer.app-status`, the last child of `main#main`, 32 ± 0.5 px high, its bottom edge at 900 ± 1 and its width equal to `main#main`'s ± 1 | holdout |
| AC-3 | 1 | e2e stack | Open `#/welcome` | No `footer.app-status` exists | holdout |
| AC-4 | 1 | e2e stack, F-runs, F-waiting | Open `#/home`, read `.app-status-wait` | Its normalised text ends `6 waiting`; the element holding `6 waiting` has computed `color` `rgb(240, 160, 110)`; before slice 3 it is an `a` with `href` `#/review` | holdout |
| AC-4b | 1 | The same | Read `.app-status-agents` and `.app-status-sync` | `.app-status-agents` reads `2 agents running` with computed `color` `rgb(143, 180, 240)` and holds one `span.pulse` or (slice 4) one `svg.agent-mark`; `.app-status-sync` matches `^last sync \d\d:\d\d$` | holdout |
| AC-5 | 1 | The same, light | Read the two elements | The wait text's `color` is `rgb(154, 82, 24)`, the agents' `rgb(42, 79, 176)` | holdout |
| AC-6 | 1 | e2e stack, `GET /api/waiting` `total` 0, `GET /api/runs` only `R3` | Open `#/home` | `.app-status-wait`'s normalised text ends `Nothing waiting`; `.app-status-agents` reads `No agent running` and holds no `span.pulse` and no `svg.agent-mark` | holdout |
| AC-7 | 1 | e2e stack, `GET /api/waiting` and `GET /api/runs` answer 500 | Open `#/home` | None of `.app-status-wait`, `.app-status-agents`, `.app-status-sync` exists | holdout |
| AC-8 | 1 | e2e stack, F-runs, F-waiting, F-items | Read `span.app-status-keys` on `#/home`, `#/argus/review`, `#/history` | On Home its normalised text begins `J K move · A approve · R reject`, on Argus Review `J K move · A approve · E edit · R reject`; on `#/history` it holds no `J`, `A`, `E` or `R` hint; every key letter is in its own `kbd` | holdout |
| AC-9 | 1 | e2e stack, F-runs, F-waiting, 390 × 844 | Open `#/home` | `.app-status-wait` and `.app-status-agents` are visible; `.app-status-sync` and `.app-status-keys` have computed `display: none`; `document.documentElement.scrollWidth` ≤ 390 | holdout |
| AC-10 | 1 | e2e stack, F-runs, F-waiting, F-items | Open `#/home`, read `header.home-head` | `p.home-crumb` reads `Saturday 12 December`; one `h1` with normalised text `6 items wait for your decision`, whose first `span` holds `6` with computed `color` `rgb(240, 160, 110)` | holdout |
| AC-10b | 1 | The same | Read the sentence under the `h1` and the head's controls | The sentence is `The oldest since 2 December, in Argus View. 2 agents running.`; the last `a` or `button` in `header.home-head` is `New extraction` → `#/argus/new`, and the only other one allowed is `Ask ARP` (slice 2); no text `Good morning`, `Good afternoon`, `Good evening`, `Reports` or `Open Needs you` | holdout |
| AC-11 | 1 | e2e stack, `GET /api/waiting` `total` 1, F-items, `GET /api/runs` only `R3` and `R4` | Open `#/home` | The `h1` reads `1 item waits for your decision` and the sentence ends `No agent running.` | holdout |
| AC-12 | 1 | e2e stack, `GET /api/waiting` `total` 0, `GET /api/review/items` `[]`, `GET /api/runs` only `R3` | Open `#/home` | The `h1` reads `Nothing waits for your decision`; the sentence is `No agent running.` | holdout |
| AC-13 | 1 | e2e stack, F-runs, F-trace, F-waiting | Open `#/home` | One `section.running-now` with an `h2` `Running now` comes after `header.home-head` and before the `h2` `Workspaces`; its `span.running-count` reads `2 agents`; its width equals the `Workspaces` section's ± 1 px; it holds two `div.running-agent` with equal top ± 1 px, the first being R1 | holdout |
| AC-14 | 1 | The same | Read R1's column | The title link reads `Argus View: Data extraction, Standard climate profile` and links to `#/argus/monitor/R1`; the step text is `extract 3/5` | holdout |
| AC-14b | 1 | The same | Read R1's `div.running-steps` | 5 segments: the first two equal a `--muted` probe, the third `rgb(143, 180, 240)`, the last two equal a `--panel-border-strong` probe | holdout |
| AC-15 | 1 | The same | Read R1's `ol.running-log` | Three `li` with normalised texts `19:05 extract · Nucor · revenue`, `19:07 extract · Nucor · capex · failed`, `19:08 extract · Nucor · scope_1`; only the last has computed `background-color` `rgba(143, 180, 240, 0.1)`, and its time's `color` is `rgb(143, 180, 240)` | holdout |
| AC-16 | 1 | The same | Read R2's column | Title link `Theme Lab: Thematic universe` to `#/history/R2`; step text `companies 4/10`; 10 segments, the first 4 equal a `--muted` probe, the 5th `rgb(143, 180, 240)`, the rest a `--panel-border-strong` probe; the log holds one `li` `No log lines yet.` | holdout |
| AC-16b | 1 | F-runs with R1's `/progress` answering `extract` `failed` and the other stages as in F-trace except none `running` | Open `#/home` | R1's step text is `extract failed` with computed `color` equal to an `--arp-red` probe, and its third segment equals the same probe | holdout |
| AC-17 | 1 | The same as AC-13 | Read every element in `section.running-now` | Every element with a computed `animation-name` other than `none` is a `span.pulse` or inside an `svg.agent-mark`; no element has `border-left-width` or `border-right-width` above 1 px; no `::before`/`::after` has content `|` or `▌` | holdout |
| AC-17b | 1 | The same, `prefers-reduced-motion: reduce` | Read every `span.pulse` | Computed `animation-name` `none` | holdout |
| AC-18 | 1 | e2e stack, F-runs plus running `extraction` runs R5, R6 (`created_at` 19:10Z and 19:11Z, `company_count` 2, `completed_count` 0) whose `/progress` and `/calls` answer 404 | Open `#/home` | Exactly three `div.running-agent` (R6, R5, R1, in this order) and a link `+1 more running` to `#/history`; R6's step text is `companies 0/2` and its log `No log lines yet.` | holdout |
| AC-19 | 1 | e2e stack, runs only `R3`; the test counts requests | Open `#/home`, wait 7 s | No `h2` `Running now`; no request to any `/api/runs/<id>/calls` or `/progress` | holdout |
| AC-20 | 1 | e2e stack, F-runs, F-trace; the test counts requests | Open `#/home`, wait 10 s | At least two `GET /api/runs/R1/calls?company_id=c1` after the first | holdout |
| AC-21 | 1 | e2e stack, F-runs, F-trace, 390 × 844 | Open `#/home` | The second `div.running-agent`'s top ≥ the first's bottom | holdout |
| AC-22 | 1 | e2e stack, F-runs, F-items, F-waiting | Open `#/home`, read the section with `h2` `Workspaces` | Five `li.ws-row` with names `Argus View`, `Theme Lab`, `StewardIQ`, `Design Studio`, `Data Hub` in this order, the names links to `#/argus`, `#/rdLab`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub`; each row holds an `svg` drawing and the workspace's `purpose` without its final full stop; each `li.ws-row` has computed `background-color` `rgba(0, 0, 0, 0)` | holdout |
| AC-23 | 1 | The same | Read the legend | Entries `done`, `agent working`, `waits for you`, whose dots' computed `background-color` equal a `--muted` probe, `rgb(143, 180, 240)` and `rgb(240, 160, 110)` | holdout |
| AC-24 | 1 | The same | Read the Argus View row's chain | The title shown is `Extract and score`; one `li` per step: `Companies` … `Schema` without class `now` or `wait`, `Extract` with class `now` holding `agent working, 0 of 1`, `Review` with class `wait` holding `waits for you`; exactly one `li.now` | holdout |
| AC-24b | 1 | The same | Read the links in that chain | Every non-planned step label is a link to `stepHref(step)`; planned steps are not links | holdout |
| AC-25 | 1 | The same | Read the third column of the Argus View, Theme Lab and Design Studio rows | Argus View: `3 wait for you`, two `button.ws-chip` (items `k1`, `k2`), a link `+1` to `#/argus`; Theme Lab: `1 waits for you` and one chip; Design Studio: `Nothing waits` | holdout |
| AC-26 | 1 | The same | Read the StewardIQ row | It holds a link `2 stewardship decisions` to `#/stewardship` | holdout |
| AC-27 | 1 | The same | Press the first chip of the Argus View row | A `region` named `Decision` opens for item `k1`; the Needs you pill for Argus View has `aria-pressed="true"` | holdout |
| AC-28 | 1 | The same | Read Home's `h2` texts in document order | `Running now`, `Workspaces`, `Needs you, oldest first` | holdout |
| AC-29 | 1 | The same, 390 × 844 | Open `#/home` | In each `li.ws-row` the chain's top ≥ the drawing's bottom; `document.documentElement.scrollWidth` ≤ 390 | holdout |
| AC-30 | 1 | e2e stack, F-runs, F-items, F-waiting | On `#/home` press `j`, then `j`, then `k` | After the first `j` the first Needs you row has `data-chosen` and the `Decision` region shows; after the second, the second row; after `k`, the first | holdout |
| AC-31 | 1 | The same | Press `j`, wait until `Approve` shows, press `a` | Exactly one `POST /api/review/runs/R3/items/k1/decision` with `decision` `approve` and `context_etag` `E1` | holdout |
| AC-32 | 1 | The same | Press `j`, wait until `Send back` shows, press `r` | Exactly one decision request, with `decision` `reject` | holdout |
| AC-33 | 1 | The same | Press `a`, `r`, `Alt+J` with no row chosen | No row is chosen and no decision request is sent | holdout |
| AC-33b | 1 | The same | Press `Ctrl+K`, type `j` into the palette's input, press `Escape` | No Needs you row is chosen | holdout |
| AC-34 | 1 | e2e stack | On `#/home` press `Ctrl+J` | The hash starts `#/agent` | holdout |
| AC-34b | 1 | e2e stack | On `#/home` press `Ctrl+K` | A dialog named `Search or ask` opens | holdout |
| AC-35 | 1 | e2e stack, F-runs, F-items, `GET /api/review/items?run_id=R3` the three `R3` items | Open `#/argus/review/R3`, press `j` twice then `k` | The chosen item is the same as after `ArrowDown ArrowDown ArrowUp` on a fresh load | holdout |
| AC-36 | 1 | The same | Press `e` | The Override form opens, as after `o` on a fresh load | holdout |
| AC-36b | 1 | The same, the Override form open | Focus its first text field, type `j` | The chosen item does not change | holdout |
| AC-37 | 1 | 1440 and 390, Marine and Schneeweiß, F-runs, F-trace, F-items, F-waiting | Open `#/home`, compare with `home-*.png` and `home-full-*.png` | Layout, sizes and colours match the reference (head, Running now box, workspace rows, status line) with this spec's names and data; no thick one-sided bar, no blinking cursor, amber only on what waits for a person, blue only on agent work | evaluator |
| AC-38 | 2 | Backend test, Postgres, users U1 and U2; U1 posts turns T1 (new thread, question 100 × `a`) and T2 (same thread), U2 one turn | `GET /api/agent/turn-threads` as U1 | One thread: `title` = 80 × `a` followed by `…`, `turns` 2, `updated_at` = T2's `created_at`, `workspace` = T1's `context.workspace` | unit |
| AC-39 | 2 | The same | `GET /api/agent/turn-threads/<U1's thread>` as U1, then as U2 | As U1: 200 with the two turns, T1 first; as U2: 404 with detail `thread not found` | unit |
| AC-40 | 2 | e2e stack, F-runs, F-waiting, F-items | Read `span.app-status-keys` on `#/history` and `#/home` | On both its normalised text ends `/ ask`; on Home it begins `J K move · A approve · R reject`; where `W wait chart` shows (slice 3), it comes right before `/ ask` | holdout |
| AC-41 | 2 | e2e stack | On `#/home` press `/` | One `aside.ask-drawer` labelled `Ask ARP` is visible, 440 ± 0.5 px wide, its right edge at 1440 ± 0.5; the `textarea` labelled `Question` has focus; the context line reads `Everything you can see` and `Home` | holdout |
| AC-41b | 2 | e2e stack | Open `#/home` without opening the drawer | No `aside.ask-drawer` in the DOM | holdout |
| AC-42 | 2 | e2e stack, focus on the sidebar's `Home` link | Press `/`, then `Escape` | The drawer is gone and the `Home` link has focus | holdout |
| AC-42b | 2 | e2e stack | Press `Ask ARP` on Home, then `Close` | The drawer is gone and `Ask ARP` has focus | holdout |
| AC-43 | 2 | e2e stack, 1680 × 960 | Open the drawer on `#/home` | `main#main`'s right edge is at 1240 ± 1 | holdout |
| AC-44 | 2 | e2e stack, 390 × 844 | Press `Ask ARP` on Home | The drawer is 390 ± 0.5 px wide; `document.documentElement.scrollWidth` ≤ 390 | holdout |
| AC-45 | 2 | e2e stack, the test holds `POST /api/agent/turns`, then answers a turn with `thread_id` `TH1` | On `#/home` open the drawer, type `zzqx which runs failed`, press `Enter` | One POST with `question` `zzqx which runs failed`, `context` `{"workspace":"home"}` and no `thread_id`; while held the log shows `Working…`; after the answer the question and one `div.ask-card` show | holdout |
| AC-46 | 2 | After AC-45 | Ask `second` | Its POST carries `thread_id` `TH1` | holdout |
| AC-47 | 2 | e2e stack, the turn POST answers 503 `{"detail":"Model busy"}` | Ask `x` | Under `x` a `p` with `role="alert"` contains `Model busy`; the `textarea` is enabled | holdout |
| AC-48 | 2 | e2e stack, F-runs | Open `#/argus/monitor/R1`, open the drawer, ask `q` | The POST's `context` is `{"workspace":"argus","run_id":"R1"}`; the context line's kind reads `Run` | holdout |
| AC-49 | 2 | Unit, `askContext` with title `X` | Called with `#/argus/ledger/C9`, `#/companies/C9/facts`, `#/taxonomy/graph/T1/2`, `#/argus`, `#/rdLab`, `#/transitionIntel`, `#/history`, `#/home` | Contexts `{argus, company_id C9}`, `{data_hub, company_id C9}`, `{rd_lab, taxonomy_id T1}`, `{argus}`, `{rd_lab}`, `{transition}`, `{home}`, `{home}`; kinds `Company`, `Company`, `Theme`, `Workspace`, `Workspace`, `Workspace`, `Home`, `Home`; labels `X`, `X`, `X`, `Argus View`, `Theme Lab`, `Design Studio`, `Everything you can see`, `Everything you can see` | unit |
| AC-50 | 2 | e2e stack | Open the drawer on `#/home`, go to `#/rdLab`, read the context line, press `Use this page`, ask `q` | Before: `Everything you can see`; after: `Theme Lab` and `Workspace`; the POST's `context` is `{"workspace":"rd_lab"}` | holdout |
| AC-51 | 2 | e2e stack, `GET /api/agent/turn-threads` answers threads A (`title` `A`, workspace `argus`, 3 turns) and B (`title` `B`, workspace `home`, 1 turn); `GET /api/agent/turn-threads/A` three turns | Open the drawer, press `Chats 2` | The list shows `A` with `Argus View` and `3 questions`, then `B` with `Home` and `1 question` | holdout |
| AC-51b | 2 | The same | Choose `A` | `This chat` has `aria-pressed="true"` and the drawer shows three questions with three `div.ask-card` | holdout |
| AC-51c | 2 | After AC-51b | Ask `q` | The POST carries `thread_id` `A` | holdout |
| AC-52 | 2 | e2e stack, the drawer holds one answered question | Press `Chats`, then `New chat about this page`, then ask `q` | Before asking, This chat shows the two suggestions; the POST has no `thread_id` | holdout |
| AC-53 | 2 | e2e stack, the drawer empty on `#/home` | Press the first suggestion | One POST whose `question` is `Which runs failed?` | holdout |
| AC-54 | 2 | e2e stack, `GET /api/me` answers role `viewer` | Open the drawer | The `textarea` is disabled and `Your role can read answers but not ask questions.` shows | holdout |
| AC-55 | 2 | e2e stack | Open `#/rdLab`, press `Ask about Theme Lab`, ask `q` | `aside.ask-drawer` is open; the page has no `#wsp-ask` and no `aside.ask-panel`; the POST's `context` is `{"workspace":"rd_lab"}` | holdout |
| AC-56 | 2 | e2e stack, the drawer closed and empty | Press `Ctrl+K`, type `zzqx palette ask`, choose the ask entry | The drawer opens; one POST with that question, `context` `{"workspace":"home"}` and no `thread_id`; the hash is still `#/home` | holdout |
| AC-56b | 2 | After AC-45 (thread `TH1` open in the drawer) | Ask `zzqx again` through the palette | The POST carries `thread_id` `TH1` | holdout |
| AC-57 | 2 | e2e stack | On `#/home`, read `header.home-head` | Exactly two controls, in order: `Ask ARP` (holding a `kbd` `/`) and `New extraction` | holdout |
| AC-57b | 2 | e2e stack | Open `#/welcome`, press `/` | No `aside.ask-drawer` exists | holdout |
| AC-58 | 2 | 1440, 1680 and 390, Marine and Schneeweiß | Open the drawer empty and with an answer, compare with `ask-drawer-*.png`, `ask-answer-*.png`, `ask-drawer-push-dark-1680.png` | Layout, sizes and colours match the reference | evaluator |
| AC-59 | 3 | e2e stack, F-runs, F-waiting | Read the status line on `#/history` | `button.app-status-wait` with `aria-expanded="false"` and normalised text `Wait chart 6 waiting`; `span.app-status-keys` holds `W wait chart`, followed only by `· / ask` when slice 2 is on `main` | holdout |
| AC-60 | 3 | The same, F-items, F-trace | Press the button | `section.wait-sheet` labelled `Wait chart` is visible, its bottom edge at the status line's top ± 1, height ≤ 461; the button has `aria-expanded="true"`; the sheet's `h2` has focus and reads `Waiting, 6 Dec to 12 Dec` | holdout |
| AC-61 | 3 | The same | Read the grid headers and lane labels | Day headers `6 Dec and before`, `7 Dec`, `8 Dec`, `9 Dec`, `10 Dec`, `11 Dec`, `today`; lane labels `Argus View 3 open`, `Theme Lab 1 open`, `StewardIQ clear 2 stewardship decisions`, `Design Studio clear`, `Data Hub clear` | holdout |
| AC-62 | 3 | The same | Read the marks | Argus View's first cell holds three `button.wait-mark` whose accessible names end `, waiting since 2 Dec`; Theme Lab's `9 Dec` cell holds one | holdout |
| AC-62b | 3 | The same | Read the today column | Argus View's lane holds `a.wait-run` `extract 3/5` to `#/argus/monitor/R1`; Theme Lab's holds `companies 4/10` to `#/history/R2` | holdout |
| AC-63 | 3 | The same, F-items with five items of R3 (`k1`–`k5`) | Read Argus View's first cell | Three marks and a link `+2` to `#/argus` | holdout |
| AC-64 | 3 | The sheet open | Press `Escape`, then `w`, then `w` | After Escape the sheet is hidden and the button has focus; the first `w` opens it, the second closes it | holdout |
| AC-64b | 3 | The sheet open, then the drawer opened with `/` | Press `Escape` twice | The first closes the drawer only, the second the sheet | holdout |
| AC-64c | 3 | e2e stack | Press `Ctrl+K`, click the palette's title so its input loses focus, press `w` | The sheet does not open | holdout |
| AC-65 | 3 | The sheet open on `#/home` | Press the first Argus View mark | The sheet closes and the `Decision` region shows item `k1` | holdout |
| AC-66 | 3 | The sheet open on `#/history` | Press the Theme Lab mark | The hash becomes `#/review/theme/R4` | holdout |
| AC-66b | 3 | The sheet open on `#/history` | Press the first Argus View mark | The hash becomes `#/argus/review/R3/k1` | holdout |
| AC-67 | 3 | The same, 390 × 844 | Open the sheet | `document.documentElement.scrollWidth` ≤ 390; the grid's container has `scrollWidth` > `clientWidth` | holdout |
| AC-68 | 3 | 1440 and 390, Marine and Schneeweiß | Open the sheet, compare with `wait-chart-*.png` | Layout, sizes and colours match the reference | evaluator |
| AC-69 | 4 | e2e stack, F-runs, F-trace, F-waiting, `orb-drawn` slice 2 on `main` | Read the status line | `.app-status-agents` holds one `svg.agent-mark.work`, 16 × 16 ± 0.5, and no `span.pulse` | holdout |
| AC-70 | 4 | The same, runs only `R3` | Read the status line | No `svg.agent-mark` in it | holdout |
| AC-71 | 4 | The same as AC-69 | Read Running now | Each `div.running-agent` title holds one `svg.agent-mark.work`, 24 × 24 ± 0.5, `aria-hidden="true"`; the box header keeps its `span.pulse` | holdout |
| AC-72 | 4 | e2e stack, a turn answered in the drawer | Read the drawer | The header holds one `svg.agent-mark`, 24 × 24, before `Ask ARP`; the answer starts with an `svg.agent-mark`, 16 × 16, and the text `ARP` | holdout |
| AC-73 | 4 | The same as AC-69, the wait sheet open | Read each `a.wait-run` | One `svg.agent-mark.work`, 16 × 16, and no `span.pulse` | holdout |
| AC-74 | 4 | The same as AC-69 | Read `nav[aria-label="Main"]`, the Needs you list and the `li.ws-row`s on `#/home` | None holds an `svg.agent-mark` | holdout |
| AC-18b | 1 | e2e stack, F-runs plus R7 `extraction` `pending` (`created_at` 19:15Z, `company_count` 3), its `/progress` `{companies: []}` | Open `#/home` | R7's column is first; its step text is `queued`; its 3 segments all equal a `--panel-border-strong` probe | holdout |
| AC-49b | 2 | Unit, `askContext` with title `X` | Called with `#/argus/desk` and `#/argus/new/transition_plan` | Contexts `{rd_lab}` and `{transition}`, the workspaces `workspaceOfRoute` returns for them | unit |
| AC-55b | 2 | e2e stack | Open `#/argus/ledger/<a demo-pack company id>` | The page still holds an `aside.ask-panel` (inline asks stay) | holdout |
| AC-75 | 1 | e2e stack, demo pack only (no intercepts) | Open each of `#/home`, `#/argus`, `#/argus/review`, `#/rdLab`, `#/stewardiq`, `#/transitionIntel`, `#/dataHub`, `#/history`, `#/agent` | No console error and no page error; `document.documentElement.scrollWidth` ≤ 1440 | holdout |
| AC-76 | 1 | `app-layout-linear` AC-31 to AC-36, with the heading `Needs you, oldest first` | Run them | They pass | holdout |
| AC-77 | 1 | `app-layout-linear` AC-5 to AC-27 | Run them | They pass (the sidebar and phone bar are unchanged) | holdout |
| AC-78 | 2 | The backend tests of `POST /api/agent/turns` on `main` | Run them unchanged | They pass | unit |
