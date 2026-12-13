# Frontend polling: one run list, one beat, and a light issuer table

Status: Approved 2026-12-13. Self-approved by thread "Spezifiziere weniger Frontend-Polling" under the owner's standing rule (spec approval after all spec-critic findings are resolved; nine critic rounds, 16 → 10 → 5 → 5 → 4 → 3 → 3 → 2 → 3 findings, all fixed as suggested). The owner chose virtual scrolling for the issuer table on a card (decision 6).
Slug: `frontend-polling`
Risk: `risk:normal` for both slices (frontend; slice 1 also changes one step of `backend/scripts/demo_pack.py
import`; no schema, migration or response-model change)
Size: `M`, two slices, one PR each. Each PR body has `Spec: frontend-polling` and a `Rows:` line listing the holdout
rows of its slice (the table has a Slice column).

## Summary

The performance review of v2 `main` on 2026-12-13 (thread "Prüfe Performance von ARPv2", page
https://claude.ai/artifact/4qQf2uCaXxivXrzhZYfhVE, raw data in the project folder `perf-review-2026-12-13/`) toured
26 pages with Playwright on the demo pack (production build, 1440 × 900) and found:

- `GET /api/runs` is requested 4 to 6 times per page view: five places fetch it on their own (`lib/hubData.ts`
  `useRuns`, used by the sidebar and by the page; `StatusLine`'s query; `App.tsx`'s `recentRuns` query under a second
  key; `lib/useArgusRun.ts`; `RunHistory`'s own `listRuns`). `lib/poll.ts` `listAllRuns` only merges calls made at the
  same moment.
- 60 s idle on `#/home`: 82 requests, 42 of them `GET /api/runs` and 40 `GET /api/runs/<id>/progress`. Two
  `authority_taxonomy` runs in the demo pack have been `running` since 29 Nov (the pack was exported while they ran),
  so every poller stays on its 3 s beat for ever. At 50 open tabs that is about 70 requests per second for nothing.
- Run progress has two query keys for the same request (`["run", "progress", id]` in `RunningNow` and `WaitChart`,
  `["run", id, "progress"]` in `ArgusMonitor` and `ArgusInspector`), so both are fetched.
- `GET /api/review/items` is requested twice per page view (the sidebar's query and the page's query mount with
  `staleTime` 0, and `ReviewQueue` reads it without the query); `#/agent` requests `/api/waiting` twice (its own
  `getWaiting` beside the shared query); `#/stewardship/workbench` requests `/api/climate/simulated-schema` twice
  (`workbench.tsx` and `workbenchFilters.tsx`).
- `#/portfolio-monitoring/emissions` (`#/portfolioMonitor` redirects there) renders 30,813 DOM elements: the issuer
  table draws all 2,577 issuers of the demo pack, 12 elements each (0.76 s and 5.7 MB at 10,000 companies).

This spec makes every run reader share one run list fetched on one beat, gives progress one key, stops pages from
refetching shared data they already hold, ends the two stuck demo runs at import, and draws only the visible rows of
the issuer table. Request and DOM budgets are acceptance rows, so the Holdout job gates them on every PR once they
move to `regression/`.

## Basis

- Owner decisions (2026-12-13, card taps relayed by the coordinator): write all four performance-sprint specs now
  (perf-harness, stewardship-speed, evidence-speed, frontend-polling); CI strictness: SQL-count gate on PRs, time
  budgets in a nightly report only for two weeks. Request and DOM counts are counts, not times, so they gate PRs.
- Owner rule (2026-12-06): tables have a fixed size with a scrollbar.
- Owner decision 2026-12-13 10:19 Berlin (hot-paths): no server-side pagination of list endpoints.
- Earlier specs that fix today's beat, kept here: runs refresh every 3 s while a listed run is `running` or
  `pending`, else every 15 s (`expressive-ui-orb`, `argus-screens`, `desk-uploads-ledger`); Home's Running now box
  refetches `/progress` and `/calls` every 3 s while it is shown (`app-a1b-layout`); a route change and a decision
  refresh the waiting counts, the run list and the review items (`App.tsx`, comment above the `firstRoute` effect).
- Measured numbers: raw `tour.json` in `perf-review-2026-12-13/raw/`, script `scripts/tour.js`.

## Decisions taken (defaults; the owner can change them in a word)

1. **The beat stays 3 s / 15 s.** Faster or slower is a product choice; this spec only removes duplicates.
2. **The stuck demo runs end at import, not in the browser.** A run whose `updated_at` is old may still be working
   (a long single company), and a browser-side "stalled" rule would need a threshold nobody can pick for all run
   types. A pack has no live worker, so `demo_pack.py import` marks every imported `running` or `pending` run
   `failed` with error `Interrupted: still running when the demo pack was exported.` The two `authority_taxonomy`
   runs then show as `failed` with that error in Run History (that run type is not resumable; a new run is started
   from its page).
3. **A run stuck after a crash outside the demo pack** is the job engine's (`postgres-job-engine`, PR #537): its
   recovery ends runs whose job died. Runs started before the engine, which have no `jobs` row, are not covered
   there; this spec does not add a browser-side workaround (raised with the coordinator).
4. **A route change still refreshes** the run list, the review items and the waiting counts once each (today's
   behaviour), and a decision (`arp:decided`) does the same. Data that a page mounts with is not fetched again when
   that refresh already covers it.
5. **Hidden tabs do not poll** the run list or progress. "Hidden" is `document.visibilityState === "hidden"` (the
   value TanStack's focus manager reads; `lib/poll.ts` `pollAfter` reads `document.hidden` today and changes to the
   same test if it is reused). When the tab is shown again the next fetch follows within one beat.
6. **Issuer table: virtual scrolling** (owner's card tap "Virtuelles Scrollen", 2026-12-13 12:35 Berlin, on "Wie soll
   die Emittenten-Tabelle im Portfolio Monitor schlanker werden?"). The table
   sits in a box of fixed height with its own scrollbar; only the rows in view plus a few above and below are in the
   DOM; every row has the same height; search and sort work over all issuers as today. No new npm dependency.
7. **The review page's 8,404 elements are not in this spec.** `context-panel` slice 2 replaces the card list of
   `#/review` with a table; whether that table needs windowing is decided once it exists.
8. **Agent screen pollers stay.** `#/agent` re-reads the Refine and Present thread lists every 3 s while open
   (`refine-chat` and `presentation-agent` specs, so other people's edits show). They only run on that page.

## Design

### Slice 1: one run list, one beat

- **One run list.** Every reader of `GET /api/runs` without a `run_type` reads one TanStack query,
  `queryKeys.allRuns` (`["runs", "all"]`): `useRuns` (sidebar, Home, Landing, workspace pages, Argus Overview, Argus
  Review, design strategy), `StatusLine`, `WaitChart`, `useArgusRun` (Monitor, Inspector), the command palette's
  recent runs (today `queryKeys.recentRuns`, which goes; the palette takes the shared list sorted by `updated_at`
  newest first, first 50), and the one-off readers (`PresentThread`, `ArgusWalkthrough`, `ArgusSettings`), which read it with
  `queryClient.ensureQueryData({ queryKey: queryKeys.allRuns, queryFn })`, so a mount sends nothing when the list is
  cached. `RunHistory` shows the shared list (in the API's order, newest `created_at` first) and its `Refresh`
  button refetches that query; with a type chosen in `Show` it filters the shared list in the browser, and no request
  carries `run_type`. `useRuns` keeps its return shape (`runs` null until the first answer, `error` set by a failed
  fetch while the last answer stays in `runs`, `retry` refetching the shared query). Today's rule that signing in or
  switching user (a changed reviewer token, `useToken`) refetches the run list at once moves into the beat hook, so
  it sends one request however many readers are mounted.
- **One beat.** Exactly one place schedules the run list: one hook mounted once in `AppEntry` (`App.tsx`), so it
  covers both the app and `Landing`; no reader, `useRuns` included, sets `refetchInterval` or polls on its own. It
  fetches 3 s after the last fetch settled while any listed run is
  `running` or `pending`, else 15 s; paused while `document.visibilityState` is `"hidden"`. Any fetch of the list (a
  route change, a decision, `Refresh`) restarts the wait, so a page view never adds a request on top of the beat.
  The other readers subscribe without an interval; the query has `staleTime: Infinity`, so a mount never fetches
  when the list is already cached (the beat, a route change, `arp:decided` and `Refresh` are what refresh it).
  (TanStack v5 runs one `refetchInterval` timer per observer, so two observers with an interval fetch twice.)
- **One progress key.** `queryKeys.runProgress(id)` = `["run", id, "progress"]` for `RunningNow`, `WaitChart`,
  `ArgusMonitor`, `ArgusInspector`, with `staleTime: Infinity` (a mount fetches only when nothing is cached) and one
  beat per run (3 s after the last fetch settled while the run is `running` or `pending`), however many components
  show it. A run's progress beat runs only while at least one mounted component shows that run's progress; no
  global poller fetches progress. When a run leaves `running`/`pending` in the shared list, its `runProgress` key (and any shared `/calls`
  key of that run) is invalidated once, so a page opened later reads the final progress. The same rule holds for
  `/calls` keys polled in more than one place.
- **Shared reads do not refetch on mount.** `queryKeys.reviewItems` and `queryKeys.waiting` get `staleTime:
  Infinity`: they are refreshed only by a route change and by `arp:decided` (both already invalidate them in
  `App.tsx`), and by code that invalidates them after a write, as today. The default `staleTime` 0 stays for every
  other query. `ArgusReview` without a run id reads `queryKeys.reviewItems` and filters it to Argus run types in the
  browser (with a run id it keeps `GET /api/review/items?run_id=<run>`). `ReviewQueue` (`#/review`) is left as it is:
  `context-panel` slice 2 replaces it (see Coordination). `Agent.tsx` reads `queryKeys.waiting` instead of its own `getWaiting()`; every
  `loadInbox()` call except the first on mount invalidates `queryKeys.waiting` (one `GET /api/waiting` each, so the
  count stays as fresh as today while a plan runs); the Workbench's
  two components read the simulated schema from one query (`["climate", "simulated-schema"]`, `staleTime:
  Infinity`).
- **Demo pack.** `import_pack` (`backend/scripts/demo_pack.py`), right after `ok upgrade`, runs one `UPDATE runs SET
  status = 'failed', error = 'Interrupted: still running when the demo pack was exported.' WHERE status IN
  ('running', 'pending')`, also setting `updated_at = now()` (the column has no database default on update), and
  prints `ok interrupted runs: <n> marked failed` (`0` when none).
- Deleted when unused: `listAllRuns`'s in-flight merge, `queryKeys.recentRuns`.

### Slice 2: the issuer table draws what is in view

`PortfolioMonitor.tsx` (`features/stewardiq/portfolio-monitor/`):

- `div.table-wrap.pm-ledger` gets a fixed height (`height: 540px; max-height: 70vh`, as `styles/argusLedger.css`
  does for the company ledger) and `overflow: auto`; the header row is sticky at the box's top.
- Rows have one fixed height. The issuer link is `display: block; max-width: 24rem; overflow: hidden; white-space:
  nowrap; text-overflow: ellipsis` and has the full name in `title`. The rows that intersect the box are rendered,
  plus exactly 10 above and 10 below (fewer at the ends of the list); one spacer row above and one below keep the
  scrollbar's length and position true to all rows.
- The issuer `table` (in `div.pm-ledger`) gets `aria-rowcount` = issuers shown + 1 (header row); each data row gets `aria-rowindex` = its position
  in the sorted, searched list + 2 (the header row is 1).
- `sortIssuers`, `searchIssuers`, the filters, the KPIs, the programme table and Ask the portfolio do not change. A
  new search, sort or filter (Asset class, Sector, Region, Hotspots only) scrolls the box to its top.
- The windowing is a small hook in `frontend/src/lib/` (no new dependency), written so another fixed-row table can
  use it later.

## Budgets

The numbers the perf-harness and later specs can cite. All are counted in a real browser against the production
build; "Checked by" is in the Acceptance table.

| Budget | Before (`main` 6efe722, demo pack) | Limit | Row |
|--------|------------------------------------|-------|-----|
| `GET /api/runs` per page view (route change to an L14 route), no live run | 4–6 | exactly 1 | AC-2 |
| `GET /api/review/items` per page view | 2 | exactly 1 on a route change to an L14 route; at most 1 on first open | AC-2, AC-1 |
| Requests per idle minute on `#/home`, no live run | 82 | at most 6 | AC-3 |
| `GET /api/runs` per idle minute, one live run | 42 | 15–20, at least 2.5 s apart | AC-4 |
| `GET /api/runs/<id>/progress` per minute per live run, however many places show it | 20 per place | at most 20, at least 2.5 s apart | AC-4, AC-5, AC-6 |
| Requests to the run list or progress while the tab is hidden | paused by `usePoll`, not by the queries | 0 | AC-9 |
| DOM elements on the Financed emissions tab, 2,600 issuers | 30,813 (2,577 issuers) | at most 3,000 | AC-30, AC-38 |

## Acceptance

Settings for every holdout row: e2e stack (`backend/scripts/e2e_stack.sh up`, production build on `:5173`), viewport
1440 × 900, Marine. The test records every request whose URL path starts with `/api/`. "`GET /api/runs`" means the
path exactly `/api/runs` with no query string; other paths are named in full. Times are measured from the test's own
clock.

Fixtures (Playwright `page.route`, the rest of the stack answers as it does):

- **F0** (no live run): `GET /api/runs` answers `{"runs": [R9, R8, R3]}` (newest first, as the API sorts): `R3` `extraction` `completed`, `R8` `theme`
  `completed`, `R9` `discovery` `failed`, each with `created_at` and `updated_at` `2026-12-01T10:00:00Z` (R3),
  `2026-12-02T10:00:00Z` (R8), `2026-12-03T10:00:00Z` (R9), `company_count` 1, and every other `RunManifest` field:
  `params` `{}`, `completed_count` 0, `failed_count` 0, `review_count` 0, `input_tokens` 0, `output_tokens` 0,
  `cache_read_tokens` 0, `cache_creation_tokens` 0, `estimated_cost_usd` 0, `batch_saved_usd` 0, `error` null,
  `cancel_requested` false. Every run in F1 and AC-12 has these defaults for fields the row does not name. `GET /api/review/items` answers
  `{"items": []}`; `GET /api/waiting` answers the stack's own body with `total` 0.
- **F1** (one live run): F0 with run `L` first in the list, `extraction`, `running`, `created_at` and `updated_at`
  `2026-12-04T10:00:00Z`, `company_count` 2, `completed_count` 0. `GET /api/runs/L/progress` answers
  `{"companies": []}`; `GET /api/runs/L/calls` (any query) answers `[]`; `GET /api/runs/L/attempts` answers `[]`;
  `GET /api/review/items?run_id=L` answers `{"items": []}`.
- "Settled" means: the page opened, then 6 s passed.
- A **data row** of the issuer table is a `tbody tr` that holds a link to `#/companies/`; spacer rows hold none.
- **Route list L14**, visited in this order: `#/stewardiq`, `#/argus`, `#/transitionIntel`, `#/rdLab`, `#/dataHub`,
  `#/argus/review`, `#/agent`, `#/stewardship/workbench`, `#/stewardship/mandates`, `#/portfolio-monitoring/emissions`,
  `#/companies`, `#/theme`, `#/history`, `#/home`.
- "Dispatches `visibilitychange`" means `document.dispatchEvent(new Event("visibilitychange", { bubbles: true }))`.
- **F-issuers** (slice 2): `GET /api/portfolio/monitor` (any query) answers the stack's own answer with `issuers`
  replaced by 2,600 entries `i` = 1…2,600: `company_id` `c<i, 4 digits>`, `issuer_name` `Issuer <i, 4 digits>`
  (except `i` = 2, whose name is `Issuer 0002 ` followed by 108 `x`), `sector` `Utilities`, `region` `DE`,
  `exposure_eur` `(2601 − i) × 1000`, `financed_emissions_ktco2e`, `waci_tco2e_per_eur_m`, `composite_risk_score`,
  `walk_talk_gap` all `1.0`, `is_hotspot` false, `active_engagement_id` null, every other field of an issuer as the
  stack's first issuer has it; `kpis.financed_emissions_ktco2e` `2600.0`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | F0 | Open `#/home`, wait 6 s | Exactly 1 `GET /api/runs`; at most 1 `GET /api/review/items` (no query string); at most 1 `GET /api/waiting` | holdout |
| AC-2 | 1 | F0, `#/home` settled | For each route X of L14 in order: set `location.hash` to X, count the 6 s after | Exactly 1 `GET /api/runs`; exactly 1 `GET /api/review/items` (no query string); exactly 1 `GET /api/waiting` | holdout |
| AC-3 | 1 | F0, `#/home` settled | Count for 60 s with no input | 3 or 4 `GET /api/runs`; no request to any `/api/runs/<id>/…` path; at most 6 requests in all | holdout |
| AC-4 | 1 | F1, `#/home` settled | Count for 60 s with no input | Between 15 and 20 `GET /api/runs`, each at least 2.5 s after the one before; at most 20 `GET /api/runs/L/progress`, each at least 2.5 s after the one before | holdout |
| AC-5 | 1 | F1, `#/home` settled, Home shows `Running now` with run `L` | Press `w` (the wait chart opens), count for 30 s | Between 8 and 10 `GET /api/runs/L/progress`, each at least 2.5 s after the one before; the wait sheet holds an `a.wait-run` for run `L` | holdout |
| AC-6 | 1 | F1 | Open `#/argus/monitor/L`, wait 6 s, count for 30 s | Between 8 and 10 `GET /api/runs`, each at least 2.5 s after the one before; between 8 and 10 `GET /api/runs/L/progress`, each at least 2.5 s after the one before | holdout |
| AC-7 | 1 | F0, `#/home` settled | The test makes `GET /api/runs` answer F1's run list from now on | Within 16 s a `GET /api/runs` is answered with F1's list; in the 10 s after that answer at least 3 more `GET /api/runs` | holdout |
| AC-8 | 1 | F1, `#/home` settled | The test makes `GET /api/runs` answer F0's run list (run `L` gone) from now on | After the first `GET /api/runs` answered with F0's list, no other `GET /api/runs` in the next 14 s | holdout |
| AC-9 | 1 | F1, `#/home` settled | The test overrides `document.visibilityState` to `hidden` and `document.hidden` to `true` and dispatches `visibilitychange`, counts for 30 s, then sets them to `visible` / `false`, dispatches `visibilitychange` and waits 4 s | No `GET /api/runs` and no `GET /api/runs/L/progress` during the 30 s; at least 1 `GET /api/runs` in the 4 s after | holdout |
| AC-10 | 1 | F0, `#/home` settled | `window.dispatchEvent(new Event("arp:decided"))`, count for 3 s | Exactly 1 `GET /api/runs`, exactly 1 `GET /api/review/items` (no query string), exactly 1 `GET /api/waiting` | holdout |
| AC-11 | 1 | F1, `#/home` settled | Read the status line, then the test makes `GET /api/runs` answer F0's list and waits 20 s | First `.app-status-agents` reads `1 agent running`; after the 20 s it reads `No agent running` | holdout |
| AC-11b | 1 | As AC-11 | The same | Before the switch Home has an `h2` `Running now`; after the 20 s it has none | holdout |
| AC-12 | 1 | F0 with 60 completed `extraction` runs `P01`…`P60` added, `created_at` `2026-11-01T00:00:00Z` and `updated_at` `2026-12-05T00:00:00Z` plus `i` minutes for `Pi` | Open `#/home`, open the command palette (`Ctrl+K`), type `Run` | The palette lists exactly 50 entries whose hint is `Run`; of those 50, the first's label (its text without the hint span) is `Data extraction P60` and the last's `Data extraction P11`; no label names `R3`, `R8` or `R9` | holdout |
| AC-13 | 1 | F0 with `R3`'s `updated_at` set to `2026-12-10T00:00:00Z` (the API order stays `R9`, `R8`, `R3`) | Open `#/home`, open and close the command palette (`Ctrl+K`, `Escape`), then set `location.hash` to `#/history` and wait 6 s | The runs are listed in the order `R9`, `R8`, `R3` | holdout |
| AC-13b | 1 | F0, `#/history` open for 6 s | Press `Refresh`, count 3 s | Exactly 1 `GET /api/runs` | holdout |
| AC-14 | 1 | F0, `#/history` open for 6 s | Choose `Show` = `Data extraction`, count 3 s | Exactly one run row, `R3`; no request whose query string holds `run_type` | holdout |
| AC-15 | 1 | A demo pack archive whose `db.sql` holds runs `A` `running`, `B` `pending`, `C` `completed`, `D` `cancelled`, `E` `partially_completed`, `F` `failed` with error `boom` | `python scripts/demo_pack.py import <archive>` into an empty database | `A` and `B` have status `failed`, error `Interrupted: still running when the demo pack was exported.` and an `updated_at` later than the archive's; `C` to `F` keep their status, error and `updated_at`; the output has a line `ok interrupted runs: 2 marked failed` | unit |
| AC-15b | 1 | A demo pack archive with no `running` or `pending` run | The same | The output has a line `ok interrupted runs: 0 marked failed` | unit |
| AC-16 | 1 | The demo pack (arp-demo-data `main`) imported into an empty database with `python scripts/demo_pack.py import <pack>`, then `bash backend/scripts/e2e_stack.sh up` (the `verify` skill's set-up) | Open `#/home`, wait 6 s, count 60 s idle | At most 6 requests in the 60 s; no `GET /api/runs/<id>/progress`; the status line reads `No agent running` | evaluator |
| AC-17 | 1 | As AC-16; `main` is screenshotted against the same database (imported with this PR's `demo_pack.py`) | Visit each route of L14 in turn (hash change, 6 s each) | Every route renders as on `main` (side by side screenshots, Marine and Schneeweiß, 1440 and 390); per route exactly 1 `GET /api/runs` | evaluator |
| AC-18 | 1 | The beat hook (as `AppEntry` mounts it) and `useRuns` mounted twice under one `QueryClient`, the run list answered once | The reviewer token changes (`useToken`'s setter) | Exactly 1 more `GET /api/runs` within 1 s | unit |
| AC-19 | 1 | F1, `#/home` settled | Count for 60 s with no input | At least 15 `GET /api/runs/L/progress` | holdout |
| AC-20 | 1 | F0, `#/home` settled | The test makes `GET /api/runs` answer 500 from now on, waits 17 s | Home's `role=alert` text starts `Runs could not be loaded:` and contains `Showing the last answer.` | holdout |
| AC-20b | 1 | As AC-20 after the 17 s | Press `Retry`, count 1 s | Exactly 1 `GET /api/runs` | holdout |
| AC-21 | 1 | F1, `#/home` settled (Home shows `Running now` with `L`) | The test makes `GET /api/runs` answer F1's list with `L` `completed`; after that list was answered once, set `location.hash` to `#/argus/monitor/L` (no reload) and wait 3 s | At least 1 `GET /api/runs/L/progress` was sent after that answer | holdout |
| AC-22 | 1 | `Agent` rendered with an active plan (status `running`), fake timers, the first `GET /api/waiting` answered | Advance 9 s | Exactly 3 more `GET /api/waiting` | unit |
| AC-23 | 1 | F0, `#/home` settled | Set `location.hash` to `#/argus/settings`, count 6 s; then set it to `#/argus/walkthrough`, count 6 s | Exactly 1 `GET /api/runs` in each 6 s | holdout |
| AC-24 | 1 | F1, `#/stewardiq` settled | Count for 30 s with no input | No `GET /api/runs/L/progress` | holdout |
| AC-25 | 1 | As AC-16 (the demo pack's Workbench has worklist rows) | Open `#/stewardship/workbench` by hash change from `#/home`, wait 6 s | Exactly 1 `GET /api/climate/simulated-schema` (2 on `6efe722`) | evaluator |
| AC-26 | 1 | F0 | Open `#/welcome`, wait 6 s, count 60 s with no input | 3 or 4 `GET /api/runs` | holdout |
| AC-26b | 1 | F1, `#/welcome` settled | The test makes `GET /api/runs` answer F0's list, waits 20 s | Before: the landing page reads `1 agent at work`; after the 20 s it reads `No agents at work` | holdout |
| AC-27 | 1 | F0 with `GET /api/review/items` (no query string) answering `{"items": [I1, I2]}`: I1 = `{"item_key": "k1", "kind": "value", "run_id": "R3", "run_type": "extraction", "payload": {"item_key": "k1", "company_id": "c1", "name": "Acme", "field_id": "f1", "field": {"field_id": "f1", "field_name": "Scope 1", "value": 1, "confidence": 0.5}}, "state": "pending", "escalated": false, "high_risk": false, "decision": null}`; I2 the same with `item_key` `k2`, `run_id` `R8`, `run_type` `theme` | Open `#/argus/review`, wait 6 s | The review table lists exactly 1 row, `Acme` / `Scope 1` (item `k1`); exactly 1 `GET /api/review/items` (no query string) | holdout |
| AC-30 | 2 | F-issuers | Open `#/portfolio-monitoring/emissions`, wait until a link `Issuer 0001` is visible | `document.getElementsByTagName('*').length` is at most 3,000; the issuer table has at most 60 `tbody tr` that hold a link to `#/companies/` | holdout |
| AC-31 | 2 | As AC-30 | Read the issuer table | `div.pm-ledger table` has `aria-rowcount` `2601`; the row holding `Issuer 0001` has `aria-rowindex` `2`; the header row is in the DOM | holdout |
| AC-32 | 2 | As AC-30 | Set `div.pm-ledger`'s `scrollTop` to its `scrollHeight`, wait 500 ms | A link `Issuer 2600` is inside the box's visible rectangle and its row has `aria-rowindex` `2601`; no link `Issuer 0001` is in the DOM | holdout |
| AC-32b | 2 | As AC-32 | Read the header | The `th` holding the `Exposure` button has its top within 1 px of the box's top | holdout |
| AC-33 | 2 | As AC-30 | Type `Issuer 2500` in `Search issuers` | Exactly one `tbody tr` holds a link to `#/companies/`, `Issuer 2500` to `#/companies/c2500`; `div.pm-ledger table` has `aria-rowcount` `2` | holdout |
| AC-34 | 2 | As AC-32 (box scrolled to the end) | Press the `Exposure` header button once | `div.pm-ledger`'s `scrollTop` is 0; the first data row's link reads `Issuer 2600`; that `th` has `aria-sort` `ascending` | holdout |
| AC-34b | 2 | As AC-32 (box scrolled to the end) | Type `Issuer 25` in `Search issuers` | `div.pm-ledger`'s `scrollTop` is 0; the first data row's link reads `Issuer 2500` | holdout |
| AC-34c | 2 | As AC-32 (box scrolled to the end) | Tick `Hotspots only` | Once a `GET /api/portfolio/monitor` with `hotspots_only=true` has been answered, `div.pm-ledger`'s `scrollTop` is 0 | holdout |
| AC-35 | 2 | As AC-30 | Read the rendered data rows | Every rendered data row's height equals the first one's ± 0.5 px, the `Issuer 0002 …` row included | holdout |
| AC-35b | 2 | As AC-30 | Read the `Issuer 0002 …` link | Its `title` equals its full 120-character name; its `clientWidth` is at most 384 and its `scrollWidth` is greater than its `clientWidth` | holdout |
| AC-36 | 2 | e2e stack's own data (no route) | Open `#/portfolio-monitoring/emissions`, then scroll `div.pm-ledger` from its top to its end in steps of its `clientHeight`, reading the data rows at each step | `div.pm-ledger table` has `aria-rowcount` = the answer's `issuers` count + 1; the issuers read, without repeats, are exactly the answer's, in descending `exposure_eur` order, each row with 10 cells | holdout |
| AC-37 | 2 | F-issuers, 390 × 844 | Open the tab, scroll `div.pm-ledger` to its end, wait 500 ms | A link `Issuer 2600` is inside the box's visible rectangle | holdout |
| AC-37b | 2 | F-issuers, 390 × 844 | Open the tab | `document.documentElement.scrollWidth` is at most 390 | holdout |
| AC-38 | 2 | The demo pack set up as in AC-16 | Open `#/portfolio-monitoring/emissions` with no portfolio selected | At most 3,000 DOM elements (30,813 on `6efe722`); the KPI tiles show the same values as on `main` | evaluator |
| AC-39 | 2 | F-issuers | Repeat until the end of the box: add 2,000 px to `div.pm-ledger`'s `scrollTop`, wait 50 ms, read the rows | After every step at least one data row intersects the box's visible rectangle below the header row | holdout |
| AC-39b | 2 | As AC-38, Marine and Schneeweiß, 1440 and 390 | Scroll the issuer table from top to bottom and back, sort by each column, search, hover a cut name | Screenshots of each state attached; rows read as one table with the header on top; a cut name ends in `…` and shows the full name on hover | evaluator |
| AC-40 | 2 | The slice 2 PR head | Compare `frontend/package.json` with `main`'s | `dependencies` and `devDependencies` have the same keys and versions as on `main` | unit |

Must not change: today's beat of 3 s / 15 s (AC-4, AC-7, AC-8); one refresh per route change and per decision
(AC-2, AC-10); the status line's agent count (AC-11); the palette's recent runs (AC-12); Run History's list and filter
(AC-13, AC-14); every page's look (AC-17); the issuer table's rows for the stack's data
(AC-36); final progress after a run ends (AC-21); Agent's waiting count while a plan runs (AC-22); the 3 s Running-now beat (AC-19); Home's error and Retry (AC-20, AC-20b); the refetch on sign-in (AC-18); and these earlier rows, which keep passing: `app-a1b-layout` AC-6, AC-7, AC-11, AC-12, AC-16b, AC-18,
AC-18b, AC-19, AC-20; `context-panel` AC-35, AC-47, AC-48, AC-55.

## Slices and order

| Slice | Rows | Files | Depends on |
|-------|------|-------|------------|
| 1 one run list | AC-1 to AC-27 | `frontend/src/lib/{poll,hubData,queryClient,useArgusRun}.ts`, `App.tsx`, `components/{StatusLine,RunningNow,WaitChart,AppSidebar,PresentThread}.tsx`, `pages/{Home,WorkspacePage,Landing,ArgusOverview,ArgusReview,ArgusMonitor,ArgusInspector,ArgusWalkthrough,ArgusSettings,RunHistory,Agent}.tsx`, `pages/steward/{workbench,workbenchFilters}.tsx`, `backend/scripts/demo_pack.py` | `context-panel` slice 1 merged (it changes `App.tsx` and `StatusLine`; build on top of it) |
| 2 issuer table | AC-30 to AC-40 (with the b and c rows) | `features/stewardiq/portfolio-monitor/PortfolioMonitor.tsx`, its CSS, one hook in `frontend/src/lib/` | none; can start now |

Coordination:

- `context-panel` slice 4 adds a `Trace` list on Monitor that polls `GET /api/runs/<run>/calls` every 3 s. If it
  lands after slice 1, it uses `queryKeys.runCalls(...)` (added by slice 1 if a second reader exists by then) and one
  beat per key, as above. If slice 1 lands after it, slice 1 moves that query onto the shared key.
- `context-panel` slice 2 replaces `#/review`'s card list with a table. `#/review` is not in L14 and this spec does
  not change `ReviewQueue`; the new table should read `queryKeys.reviewItems` (raised with the coordinator), and
  `#/review` joins the request rows in a later change once it does.
- `postgres-job-engine` (PR #537) does not change `GET /api/runs` or `/progress`; its slices can land in any order
  with these.
- `perf-harness` measures the backend (SQL counts on PRs, times nightly). Browser budgets live here as holdout rows;
  the harness does not run a browser tour.

## Non-goals

- Server push (SSE or WebSocket) for run status.
- Changing the 3 s / 15 s beat, or the pollers of pages that poll only while their own item runs (flows, desk turns,
  run reviews, schema drafts, RFP answers, profile tests, plans).
- The Agent screen's Refine and Present thread lists (3 s by earlier specs).
- Pagination or smaller payloads of `GET /api/portfolio/monitor` or any other endpoint.
- Windowing the review page (see decision 7) or any table other than the issuer table.
