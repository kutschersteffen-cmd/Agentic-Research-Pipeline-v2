# Third-Party Notice

`rules/` is copied unmodified (52 of 70 files) from the `react-best-practices` skill
(`vercel-react-best-practices` 1.0.0) of
[vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills) at commit `18e8440`
(2026-12-11). The skill declares `license: MIT` (author Vercel); the upstream repository ships no
`LICENSE` file, so the standard MIT text is in `LICENSE` next to this file.

Left out, because they need Next.js, server rendering, SWR or a new dependency, or clash with our
one-barrel-per-domain rule (`bundle-barrel-imports` would read as one): `server-*` (10), `rendering-hydration-no-flicker`,
`rendering-hydration-suppress-warning`, `rendering-script-defer-async`, `client-swr-dedup`,
`async-api-routes`, `async-dependencies`, `bundle-defer-third-party`, and `bundle-barrel-imports`
(about third-party library barrels, which Vite tree-shakes in production builds); also
`REFERENCE.md` (all 70 rules compiled). `SKILL.md` is rewritten: narrow trigger, repo rules win,
blocking/optional split.

Not installed with `npx skills`: that CLI sends usage telemetry to skills.sh by default. To update,
diff the upstream `rules/` against these files and carry over what changed.
