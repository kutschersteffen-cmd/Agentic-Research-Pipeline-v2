---
type: frontend architecture
title: Frontend application
description: The React 19 + Vite single-page app in frontend/src, covering hash routing with lazily loaded pages, the single API client with bearer-token auth, the generated OpenAPI types and the compile-time API contract, and the extraction, review and run screens.
tags: [frontend, react, vite, api-client, routing, review-ui]
sources:
  - id: openwiki-source-1047363cf615000e4c9bb694
    resource: repo://frontend/package.json
  - id: openwiki-source-24d84df3b483436bcd3cfb37
    resource: repo://frontend/scripts/bundle-size.mjs
  - id: openwiki-source-e1203af9dfebfe1b0264745d
    resource: repo://frontend/src/api/client.ts
  - id: openwiki-source-c19532cf98f6988dc30041f9
    resource: repo://frontend/src/api/contract.ts
  - id: openwiki-source-c459157ac82e73dd928e2875
    resource: repo://frontend/src/api/typedClient.ts
  - id: openwiki-source-454c9bcdde0b77b35e0fc994
    resource: repo://frontend/src/App.tsx
  - id: openwiki-source-8014e980cd6fa495f8311def
    resource: repo://frontend/src/components/SendPanel.tsx
  - id: openwiki-source-6a235b09a1c573691e67cdd9
    resource: repo://frontend/src/components/ui/Menu.tsx
  - id: openwiki-source-0254d18b052cc78ee5006d3d
    resource: repo://frontend/src/components/ui/Tooltips.tsx
  - id: openwiki-source-3cd7e934ac5cfb7fc6b8bf4f
    resource: repo://frontend/src/features/argus/index.ts
  - id: openwiki-source-6fd848ab8b0cf102e2206f59
    resource: repo://frontend/src/features/data_hub/portfolios/AnalyticsPage.tsx
  - id: openwiki-source-4b14405022447966efb7e84e
    resource: repo://frontend/src/lib/auth.ts
  - id: openwiki-source-97a7813b653b09252925fe15
    resource: repo://frontend/src/lib/nav.ts
  - id: openwiki-source-88e289bd6c07b4f09a4f703a
    resource: repo://frontend/src/lib/poll.ts
  - id: openwiki-source-c2d23bc6c2ea0df1a1314fb6
    resource: repo://frontend/src/lib/queryClient.ts
  - id: openwiki-source-36fdf49531b7ff2af9f7fb9f
    resource: repo://frontend/src/lib/sidebar.ts
  - id: openwiki-source-4b6b17b893bb22d3b91267cf
    resource: repo://frontend/src/lib/theme.ts
  - id: openwiki-source-4622f09188c7b2fdc738352b
    resource: repo://frontend/src/main.tsx
  - id: openwiki-source-f37af51c80a11d92bf31ec91
    resource: repo://frontend/src/pages/theme-builder/ResultsStep.tsx
generated: { by: "claude-code", at: "2026-12-26T01:24:57.418Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-26T01:24:57.418Z
---

# Frontend application

`frontend/src` is a React 19 single-page app built with Vite (`frontend/package.json`). It is the authoring,
monitoring and review UI for the FastAPI backend. Navigation uses `HashRouter` from `react-router-dom`, server state
uses TanStack Query, and almost all page state lives in component state and a few shell-level hooks. Menus, windows and pickers are built on Base UI (`@base-ui/react`).

## Entry and shell

- `frontend/src/main.tsx` mounts `<App/>` in `StrictMode`. It also listens for `vite:preloadError`: a tab left open
  across a deploy points at old hashed chunks, so the app reloads once (at most every 10 s) instead of going blank. An
  outer `ErrorBoundary` wraps the whole app.
- `frontend/src/App.tsx` (about 500 lines) is the shell. It owns the route, the rail with the Inbox count, the workspace
  pane on the left, the command palette (Ctrl/Cmd+K), the Ask chat and the context panel on the right, and it renders the
  active page inline.

### Routing

The URL hash is the source of truth: `#/<tab>/<param>...`. `parsePath` maps it to a `TABS` id plus params; unknown
tabs fall back to `home`, and `themeMachine`, `designStudio` and `processes` lead to the page that replaced them. Addresses
of removed or moved screens are kept in `frontend/src/lib/nav.ts`: `redirectHash` gives the page that does their job now. Refresh, Back and
pasted links therefore land on the same view, for example `#/argus/run/<id>` or `#/companies/<ref>`. When the address
changes, the app asks the open screen whether it may be left (`canLeave`, `frontend/src/lib/leaveGuard.ts`); if the
screen refuses, the shown page stays. A refused Back or Forward steps to the shown entry again (the Navigation API tells its
place in the history), so no entry is lost; any other refused move is put back with a replace navigation. Proxy Desk (`proxybeacon`) keeps its views in the
query, so there a changed query asks as well. Workspace tabs are `home`, `stewardiq`, `argus`,
`rdLab` (Theme Lab) and `dataHub`; Design Studio opens on its Schema Workbench, `#/transition/workbench`. Many more screens
are reached from them. Links name their target directly, not an old address that is redirected.

Some screens share one address and differ by the query. RFPs, reports and background agents are modes of Agent ARP
(`#/agent?mode=rfp`, `mode=presentation`, `mode=agents`). A company has one page, `#/companies/<ref>`, with its stewardship and
transition views as tabs. The Review Queue is `#/stewardship/review`.

### Features and lazy pages

The architecture rule is one barrel per domain: `frontend/src/features/<domain>/index.ts` (`argus`, `data_hub`,
`rd_lab`, `stewardiq`, `transition`, and `agent`). A barrel re-exports its pages as `React.lazy` imports, and `App.tsx`
imports pages from the barrels. Newer screens live inside `features/<domain>/`; older ones still sit in
`frontend/src/pages`, and shared parts in `frontend/src/components`.

`frontend/src/lib/sidebar.ts` holds the links of the left pane per workspace: hand-written groups for Argus, Theme Lab,
Design Studio, Data Hub and StewardIQ. Groups derived from a workspace's processes are only the fallback.

### Shared controls

`frontend/src/components/ui/` holds the controls every page uses, so a page does not build its own: `Menu`, `Popover`,
`Select`, `Combobox` (pick one of a list by typing) and `Suggest` (free text with suggestions), `Modal` and `Question`,
`Switch`, `Slider`, `Toast`, `Progress`, `Avatar`, `Attachment` and `SortHead`. `Menu`, `Popover`, `Select`, `Combobox` and `Modal`
wrap Base UI, which handles keyboard and focus. `Tooltips` is mounted once in `App.tsx` and shows the `title` of whatever is
pointed at or focused, so a component only sets `title`.

`frontend/src/components/SendPanel.tsx` sends companies on: to a StewardIQ programme, to a new Argus extraction, to a transition
plan assessment, or into a saved universe. Portfolio Analytics and the Results step of Theme Lab ("Save or send") use it.

### Shell state and the context panel

The shell keeps panel content in `App` state through `useContextPanel` and `useContextSelection`
(`frontend/src/lib/contextPanel.ts`), and the Ask composer state through `useAskChat`. Because pages render inline under
`App`, an unstable `useMemo` dependency or a new `?? []` default in a page that feeds the panel selection can re-render
the whole app in a loop; such loops have crashed screens before. Memoise stable values.
`ErrorBoundary` (`frontend/src/components/ErrorBoundary.tsx`) catches render errors per screen.

On every route change and after every decision (`arp:decided` events, `frontend/src/lib/announce.ts`) the shell
invalidates the `waiting`, `inbox`, `allRuns`, `reviewSummary` and `reviewItems` queries
(`frontend/src/lib/queryClient.ts`), so the counters follow. On a route change the large review-items list is only marked
stale and read again when a screen that lists it mounts. A decision also invalidates the Argus project queries.

### Themes

Two palettes cover the whole app: Marine (dark, the default) and Schneeweiß (light), the same `--arp-*` tokens in
`frontend/src/index.css` with different values. The choice lives in `data-theme` on `<html>` and in `localStorage`
(`frontend/src/lib/theme.ts`, `arp.theme`); `public/theme-init.js` sets it before first paint. `DESIGN.md` describes the
look. The animated black hole mark (`frontend/src/components/BlackHole.tsx`) loads its WebGL drawing code
(`frontend/src/lib/blackHole.ts`) on demand.

## API access

Two clients coexist:

- `frontend/src/api/client.ts` exports one `api` object with a method per endpoint (about 200 hand-written
  `request<T>()` calls). `request<T>()` prefixes `API_BASE` (`VITE_API_BASE`, default `http://localhost:8000`; the
  one-port build uses `.`), goes through `authFetch` (adds `Authorization: Bearer <token>`, clears the token on 401 and
  throws `Error("<status>: <detail>")` on any non-2xx response) and sets the JSON content type unless the body is
  `FormData`. `fetchFile`, `downloadFile` and `openFile` cover authenticated downloads.
- `frontend/src/api/typedClient.ts` wraps `openapi-fetch` over the generated `paths` type, with the same bearer
  middleware. New calls use it with TanStack Query.

`frontend/src/lib/auth.ts` keeps the token in `localStorage` under `arp.token`, with an in-memory fallback.

### Typed contract

The backend's OpenAPI schema is exported to `frontend/src/api/openapi.json`, and `npm run gen:api` generates
`frontend/src/api/schema.gen.ts` from it; both files are generated. `frontend/src/api/contract.ts` is a compile-time
check: each `Satisfies<Served<S["X"]>, FrontendType>` line fails `tsc -b` when a backend response model no longer fits
the hand-written frontend type. It has about a dozen lines for far more calls, so older calls are not covered; a new
typed `request<T>()` against an endpoint with a response model should get a line there.

## Polling

`usePoll` and `pollAfter` (`frontend/src/lib/poll.ts`) re-run a function a fixed interval after each call settles and
pause while the tab is hidden, firing as soon as it is visible again. A shared beat keeps one poll loop per key
however many components hold it.

## Checks

`npm run lint` (oxlint), `npx tsc -b` (which includes the API contract) and `npm test` (Node's test runner over
`frontend/tests/*.test.ts`, then vitest). `npm run build` also runs
`frontend/scripts/bundle-size.mjs`, which fails when the main script has grown past the limit in
`frontend/scripts/bundle-size.json`; load such a part with its page. `npm run dead-code:check` runs knip with an issue ceiling. Backend routes the
screens drive are described in [System architecture](overview.md) and [Data flow: documents to UI](data-flow.md); a
value's lifecycle is in [Runs, persistence and review](../operations/runs-and-review.md).
