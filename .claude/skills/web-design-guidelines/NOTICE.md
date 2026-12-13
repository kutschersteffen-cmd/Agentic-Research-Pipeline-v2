# Third-Party Notice

`references/command.md` is adapted from
[vercel-labs/web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines)
`command.md` at commit `434b7f91364665f2f733b310ec54809bf8f37937` (the snapshot that
vercel-labs/agent-skills `web-design-guidelines` 1.1.0 pins, SHA-256
`d246b026f4f29b5823a9cc857f9edf3d2507002e055e32040cadeaf3b38e0234`), MIT License, copyright Vercel
Labs. The license text is in `LICENSE` next to this file.

Changes made here: the Hydration Safety section (Next.js server rendering) is dropped, except the
controlled-input rule, which moved to Forms; the "Title Case for headings/buttons" rule is dropped (we
use sentence case). `SKILL.md` is rewritten: narrow trigger, repo rules win, blocking/optional split.

Not installed with `npx skills`: that CLI sends usage telemetry to skills.sh by default. To update,
read the new upstream `command.md`, carry over what changed, and bump the commit above.
