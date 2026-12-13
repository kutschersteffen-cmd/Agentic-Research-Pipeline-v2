---
name: react-best-practices
description: "React performance rules (re-renders, bundle size, async waterfalls, rendering, JS hot paths), trimmed to our React 19 + Vite SPA. Use in the factory UI review on changed frontend files, or when the owner names it. Not while writing code."
---

# React best practices (Vercel, trimmed)

52 rules for React performance, ordered by impact. Read only the rule files whose trigger the diff
hits, and report each hit as `file:line - <rule id> - <one-line fix>`. A rule is a finding only when the
diff shows the cost (a real waterfall, a real re-render on a hot path, a heavy import on first load);
a style preference is not. Never ask for `useMemo`/`memo` without a measured or obvious cost
(ponytail wins).

Repo rules win where they clash: one barrel per domain (`frontend/src/features/<domain>/index.ts`),
data through TanStack Query and the typed client, no new dependencies. Where a rule shows
`next/dynamic`, read it as `React.lazy` + `Suspense`. Where a rule uses `useSWRSubscription`, read it as one
module-level listener shared through a ref-counted subscribe; don't add `swr`.

## Rules (`rules/<id>.md`)

1. **Waterfalls (critical)**: `async-cheap-condition-before-await`, `async-defer-await`,
   `async-parallel`, `async-suspense-boundaries`
2. **Bundle size (critical)**: `bundle-analyzable-paths`, `bundle-dynamic-imports`,
   `bundle-conditional`, `bundle-preload`
3. **Client data (medium-high)**: `client-event-listeners`, `client-passive-event-listeners`,
   `client-localstorage-schema`
4. **Re-renders (medium)**: `rerender-defer-reads`, `rerender-memo`, `rerender-memo-with-default-value`,
   `rerender-dependencies`, `rerender-derived-state`, `rerender-derived-state-no-effect`,
   `rerender-functional-setstate`, `rerender-lazy-state-init`, `rerender-simple-expression-in-memo`,
   `rerender-split-combined-hooks`, `rerender-move-effect-to-event`, `rerender-transitions`,
   `rerender-use-deferred-value`, `rerender-use-ref-transient-values`, `rerender-no-inline-components`
5. **Rendering (medium)**: `rendering-animate-svg-wrapper`, `rendering-content-visibility`,
   `rendering-hoist-jsx`, `rendering-svg-precision`, `rendering-activity`,
   `rendering-conditional-render`, `rendering-usetransition-loading`, `rendering-resource-hints`
6. **JavaScript (low-medium)**: `js-batch-dom-css`, `js-index-maps`, `js-cache-property-access`,
   `js-cache-function-results`, `js-cache-storage`, `js-combine-iterations`, `js-length-check-first`,
   `js-early-exit`, `js-hoist-regexp`, `js-min-max-loop`, `js-set-map-lookups`,
   `js-tosorted-immutable`, `js-flatmap-filter`, `js-request-idle-callback`
7. **Advanced (low)**: `advanced-effect-event-deps`, `advanced-event-handler-refs`,
   `advanced-init-once`, `advanced-use-latest`

In the factory UI review these findings are `optional` unless the diff adds a waterfall or a
re-render loop a user would notice; then `blocking`, with the rule file as `Proof:`.
