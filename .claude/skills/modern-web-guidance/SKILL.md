---
name: modern-web-guidance
description: Look up current web platform practice (dialogs, popovers, tables, forms, scroll, focus, a11y, CSS layout, performance) before writing or changing frontend HTML/CSS/client JS. Not for backend, CI, build config or tests.
---

# Modern Web Guidance

Search and retrieve curated web platform guides at the **start** of building or changing a UI pattern, CSS
layout or animation, or client-side logic (dates, sanitization, focus, performance), before writing an
ad-hoc solution or adding a dependency. The guides come from the Chrome, Edge, Firefox and MDN teams.

In this repo the look is fixed elsewhere: `DESIGN.md`, the `--arp-*` tokens in `frontend/src/index.css`, the
spec and the agreed canvas win over any guide. Use the guides for *how* the platform does something
(native `<dialog>`, popover, anchor positioning, scroll containers, `:focus-visible`), not for colours,
fonts or spacing.

## Commands

Always use the pinned version and keep `--telemetry=false` on every call (the tool reports usage to Google
by default).

```sh
npx -y modern-web-guidance@1.0.4 search "<query>" --telemetry=false
npx -y modern-web-guidance@1.0.4 retrieve "<id>[,<id>...]" --telemetry=false
npx -y modern-web-guidance@1.0.4 list --categories --telemetry=false
```

The search runs locally (no network after the package is in the npm cache).

### Step 1. Search

Use a **2–5 word English query** for **one** platform capability or UI pattern: `<verb> + <UI object>`.
Leave out framework and app names (React, TanStack, Argus, ledger). Split compound tasks into several
searches. Translate intent into the UI primitive: "confirm first" → `"confirm dialog"`, "pick a date" →
`"date picker input"`.

Search returns `[{ "id", "description" }, ...]`. If a description matches, retrieve it. If nothing
matches, rephrase once with the concrete component noun (`dialog`, `popover`, `table`, `form`), then
`list --categories`. If still nothing fits, go on without a guide.

### Step 2. Retrieve

Retrieve the matching guide(s), plus a broad discipline guide when it applies (`html`, `css`, `js`,
`forms`, `accessibility`, `performance`, `security`). If `retrieve` saves long output to a temp file,
read that file in full.

### Step 3. Apply and check

- The guides are vanilla HTML/CSS/JS. Keep the modern feature when adapting to React: pass new HTML
  attributes through (`{...({ popover: 'auto', closedby: 'any' } as any)}`), call `showModal()` via refs,
  make ids per instance with `useId()`, keep `:root` and `@starting-style` rules top-level.
- Browser support: features that are Baseline *widely available* need no fallback. For anything newer,
  follow the guide's fallback section. Never add a polyfill package without asking (dependencies come
  through a mirror in the corporate environment).
- Smallest diff still wins (`/ponytail`): use a guide to replace code, not to add features nobody asked for.
- Name the guide id in the PR description when one shaped the code.

## Legacy scan (only when asked)

Only for an explicit, open-ended "modernize the frontend" request, not for a single feature:

```sh
npx -y modern-web-guidance@1.0.4 legacy-scan frontend/src --json --telemetry=false
```

It covers about a fifth of the guides. Check each finding against its `keepWhen` / `dropWhen` rubric and
drop false positives before reporting or changing code.
