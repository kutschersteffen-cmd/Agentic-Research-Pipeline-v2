# Claude Code tooling

Claude-specific detail behind `.claude/CLAUDE.md`. Install commands, what each plugin does and the
`not found in marketplace` fix: [`docs/AGENT_SETUP.md`](../AGENT_SETUP.md).

## Skill copies in `.claude/skills/`

Project-thread and factory sessions start outside the repo and never run the plugin hook, so these are copied in:

- `ponytail`, `ponytail-review`, `ponytail-audit`: unmodified (MIT, notice in `.claude/skills/ponytail/NOTICE.md`).
- `impeccable` (upstream 4.12.0, `89dd7ea`), listed as `Agentic-Research-Pipeline-v2:impeccable`, and
  `ui-ux-pro-max` (2.15.0, `968fb31`, without its tests).
- `frontend-design` (Anthropic, Apache-2.0): asks for a design plan before code. Where the spec, the agreed
  canvas or `DESIGN.md` already fixes the look, that wins.
- `hallmark` (new pages, MIT) and `unslop` (AI-looking UI, CC BY 4.0): only when the owner names them
  (`/hallmark`, `/unslop`). Licence and update notes in their `NOTICE.md`.
- `design-taste-frontend` (Taste Skill 2.6.0, compact package, MIT): new standalone pages, only when the owner names
  it (`/design-taste-frontend`). For v2 screens `DESIGN.md` wins. Update notes in its `NOTICE.md`.
- `fix-layout-shift`, `mobile-native` and `break-ui` (Emil Kowalski, MIT, `82d613b`): checks for content that jumps
  while loading, phone faults, and very long or extreme values. Local note in each: no installs, no toggle in the app.
- `modern-web-guidance` (Google Chrome, Apache-2.0, pinned 1.0.4, telemetry off): platform how-to (dialog,
  popover, tables, focus, scroll); trial since 2026-12-08.
- `web-design-guidelines` (UI checklist) and `react-best-practices` (React performance, 52 of 70 rules): Vercel,
  MIT, trimmed copies (`NOTICE.md`); factory UI review or when the owner names them.

## Matt Pocock skills

Ten skills from [mattpocock/skills](https://github.com/mattpocock/skills) (MIT, upstream `49dd158`; the last four
`bbadaa6`), copied rather than installed so they can be edited. Local edit: `handoff` and
`improve-codebase-architecture` save to `docs/handoffs/` and `docs/architecture-reviews/` instead of `/tmp`; keep
that edit when re-copying.

- `domain-modeling`: maintain `GLOSSARY.md` and ADRs in `docs/adr/`.
- `research`: answer a question from primary sources, saved as a cited Markdown file.
- `codebase-design`: deep-module vocabulary; `/improve-codebase-architecture` builds on it.
- `handoff`: `/handoff` writes a handoff doc for the next session.
- `grilling`: the interview step of `/improve-codebase-architecture`, and of the factory spec stage after
  brainstorming.
- `grill-with-docs`: `grilling` plus `domain-modeling` in one session.
- `spec-review` (upstream `code-review`, renamed so it does not shadow `/code-review`): Standards and Spec
  reviewers in parallel; the factory review stage runs it.
- `writing-for-agents`: how to write skills, `AGENTS.md` and `CLAUDE.md`; use it when editing any of them.
- `software-factory` (upstream beta): factory design vocabulary and the five questions per task.

## Mods

Five mods live in `.claude/mods/`; keep them out of `.claude/skills/`, where a trusted workspace would load them a
second time. The hook installs the first four from the repo's marketplace (`arp-mods`). After editing one, run
`/reload-plugins`; check one with `claude plugin validate .claude/mods/<mod>` and `claude plugin test .claude/mods/<mod>`.

- `test-guard`: toast and status line when an edit under `backend/tests/` or `frontend/tests/` removes tests or
  asserts. Never blocks the edit.
- `runs-pane`: live pane of `arp runs list`, refreshed every 15 s; `/runs` refreshes now. Needs
  `ARP_POSTGRES_DSN` and the backend installed.
- `threads-pane`: pane of links to the owner's selected threads, opened at session start; `/threads` reopens it.
  Edit the list in `.claude/mods/threads-pane/hooks/threads.ts`.
- `token-usage`: status line with context fill, session cost and rate-limit use. When the pace would use up a
  limit before it resets, it adds `⚠ 5h out in ~40m` and a toast: start fewer parallel sessions or jobs. There is
  no cap on agent PRs in flight; this warning replaces it.
- `engineering-playbook`: `/engineering plan|start|status|verify|release-check`, adapter for
  `.agents/skills/engineering-playbook/`. Optional, installed by hand (`docs/ENGINEERING_SKILL.md`).
