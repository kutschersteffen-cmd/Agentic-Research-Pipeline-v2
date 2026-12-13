---
name: web-design-guidelines
description: "Terse UI code checklist (accessibility, focus, forms, motion, typography, content, performance) with file:line findings. Use in the factory UI review on the changed frontend files, or when the owner names it. Not a design guide: don't use it while writing UI."
argument-hint: <file-or-pattern>
---

# Web Interface Guidelines

Review UI code against a fixed rule list and report findings as `file:line`.

1. Read [references/command.md](references/command.md). Do not fetch rules from the network.
2. Read the files you were given (in the factory UI review: the PR's changed files under
   `frontend/src/`). If none were given, ask which ones.
3. Check them against every rule. Where `$ARGUMENTS` appears in the rules, it means those files.
4. Output findings in the format at the end of `command.md`.

Where a rule clashes with this repo, the repo wins: `DESIGN.md`, the spec's acceptance table,
`docs/CODE_STYLE.md` and Steffen's design rules (sentence case, Marine/Schneeweiß tokens, no
one-sided accent bars), and no new dependencies (read `priority` as `fetchpriority="high"`; skip the
`nuqs` hint, the hash router holds URL state). A rule hit that the spec asks for is not a finding.

In the factory UI review, accessibility and focus failures are `blocking`; the rest are `optional`.
