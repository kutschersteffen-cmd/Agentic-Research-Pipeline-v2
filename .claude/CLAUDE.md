@../AGENTS.md

# Claude Code

The shared rules are in `AGENTS.md`, imported above; put new rules there. This part holds only what is specific
to Claude Code. Skill copies, licences, the Matt Pocock skills and the mods: `docs/agents/claude-tooling.md`.

## Which plugin owns which phase

`.claude/settings.json` enables seven plugins (ponytail, ui-ux-pro-max, impeccable, i-have-adhd,
andrej-karpathy-skills, humanizer, superpowers), installed by the `SessionStart` hook
`.claude/hooks/install-plugins.sh`. Project-thread and factory sessions start outside the repo and never run that
hook; they use the copies in `.claude/skills/` (`/ponytail`, `/ponytail-review`, `/impeccable audit`).

- **Planning → superpowers:** `superpowers:brainstorming`, then `superpowers:writing-plans`; apply ponytail's
  ladder to the plan. Trivial changes skip planning.
- **Implementation → ponytail.** Run `/simplify` on your own diff before the PR.
- **Frontend design → impeccable and ui-ux-pro-max.** After a UI change, run `/impeccable:impeccable audit` on
  the screenshot. `frontend-design` is for new UI or a reshaped screen. `modern-web-guidance` is a lookup before
  frontend HTML/CSS work. `hallmark`, `unslop`, `design-taste-frontend`, `web-design-guidelines` and
  `react-best-practices` run only when the owner names them (the last two also in the factory UI review); never
  pick them yourself. For a screen that loads data, lists names or is used on a phone, check with `fix-layout-shift`,
  `break-ui` or `mobile-native`: only the screen you changed; report other finds, don't fix them.
- **Review → `/ponytail:ponytail-review`** (over-engineering) plus `/code-review` (correctness). Don't use
  `superpowers:requesting-code-review` or `superpowers:receiving-code-review`.
- **Finishing:** `superpowers:finishing-a-development-branch` opens a PR against `main`; never merge locally.

## Asking the owner

The owner answers by tapping buttons. Every question to the owner goes through the `AskUserQuestion` tool, never
as plain chat text:

- Approvals (specs, plans, PRs, destructive steps): `Approve` and `Not approved`, each saying what it triggers.
- Choices: one button per option, the recommended one first and marked `(Recommended)`.
- The question stands alone: say what was found and what is being decided.
- Show a spec or plan as a claude.ai artifact (Artifact tool) first; the buttons collect the verdict.

## Context tools

- Atlas (graph, wiki, notes, graph report): https://claude.ai/artifact/HiK8Umom2NheYkkQFFjRau.
  `/context-refresh --atlas-only` republishes it daily, `/context-refresh` weekly with the wiki PR.
- The weekly `/context-refresh` and Monday `retro` scheduled tasks start with no repository attached and cannot
  push (GitHub 403 on 2026-12-14; fix in `docs/AGENT_SETUP.md`, "Scheduled tasks"). Until one produces its PR, run
  `/context-refresh` or `/retro` by hand.
- When the user types `/graphify`, use the graphify skill (`.claude/skills/graphify/SKILL.md`) before anything else.
