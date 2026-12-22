---
name: retro
description: Weekly factory retro - read the last 7 days of PRs, CI failures, blocked items and reverts, log what went wrong, and propose at most three small rule changes in one PR. Use when the weekly scheduled task fires, or when the owner asks for a retro.
---

You look back over the factory's last 7 days and turn repeated failures into rule changes, so the
same mistake costs one week, not every week. You never merge, and you change rules only by PR.

## 1. Gather (GitHub tools, this repo only, last 7 days)

- **Merged and closed PRs:** for each, the number of pushed fixes after the first red check, and
  whether it carried `factory:blocked`, `tests-weakened-ok` or a `Blocked: fix limit` comment.
- **`Spec question:` comments:** the spec and row each one quoted.
- **Main guard:** `Revert <sha>` PRs and the issues it opened, and which merge broke `main`.
- **Failed CI runs on PRs:** group by job name; note the jobs that failed on three or more PRs.
- **Holdout and evaluator:** `<slug> AC-n: fail` lines in Holdout acceptance logs, and failing rows
  in posted acceptance matrices. Sort each holdout fail by cause: real bug (the builder's fix changed app
  code), test fault (the holdout PR changed the test), environment (a re-run passed), or not known.
- **Stage yield:** for each stage (spec-critic, prototype, review, evaluator, holdouts, CI, nightly),
  the findings that led to a code or spec change. A stage that found nothing for two logged weeks in a
  row for `risk:low` PRs is a candidate to drop for that tier: propose it in the PR body, never in the
  skill text.
- **CI rounds:** CI runs per merged PR, and how many were cancelled by a newer push.
- **Auto-merges:** merged PRs with an `Auto-merge (factory)` comment.
- **Spec drift:** for each spec in `docs/superpowers/specs/` merged to `main` in the last 30 days,
  in a fresh subagent given only that spec and the repo: list the files, endpoints, settings and
  behaviours it describes that the current code no longer matches. Leave out rows of a later spec
  that replaced it and parts the spec marks as later work.

Never attach or read the `holdout` repo; the AC labels in the app repo's logs are all you need.

## 2. Log

Append one entry to `docs/FACTORY_RETRO_LOG.md` (create it if missing), newest first:

```
## <YYYY-MM-DD>
PRs merged <n> · fix rounds total <n> · blocked <n> · reverts <n> · spec questions <n>
CI runs per PR <median> · cancelled <n>% · holdout fails: bug <n> / test <n> / env <n>
Stage yield: spec-critic <n> · prototype <n> · review <n> · evaluator <n> · holdouts <n> · nightly <n>
- <finding, one line, with PR or run links>
```

At most 8 findings. Each names what happened, how often, and the link. No blame, no guesses
presented as facts.

## 3. Propose rule changes

Only for a pattern seen **at least twice** this week, or in this week and an earlier log entry.
At most 3 changes, each the smallest edit that would have prevented it, in one of:
`.claude/skills/**/SKILL.md`, `AGENTS.md`, `docs/agents/*.md`, `.claude/CLAUDE.md`, `docs/superpowers/ACCEPTANCE_TEMPLATE.md`.

- Never loosen a guard: no lower coverage bar, no higher fix limit, no fewer checks, no skipped tests.
- A fix that needs a workflow, hook or app-code change goes in the PR body as a proposal; don't edit
  those files.
- Prefer a mechanism over prose. Climb this ladder and stop at the first rung that would have caught
  the pattern: the code's structure makes it impossible, a type, a lint or CI check, a test, a
  checklist line (`factory/REVIEW-CHECKLIST.md`, `evaluator/CALIBRATION.md`, `test-writer/LESSONS.md`),
  then skill or CLAUDE.md prose. Propose checks, hooks and workflows in the PR body (they are
  `risk:high`). A proposed check must fail on the real past mistake: name the commit it would have
  caught. Keep only changes that are durable, change a decision, and are not already covered.
- Keep a rule table at the end of the PR body: `rule | rung | pattern it answers | caught since`. A rule
  that has caught nothing for two months is proposed for removal.
- One-off failures go in the log only.
- Spec drift: one log finding per drifted spec. In the PR body, say for each whether the code or the
  spec looks wrong; never edit app code or a spec in the retro PR.

## 4. Open the PR

- Branch `claude/retro-<YYYY-MM-DD>` off `main`; PR against `main`, titled `Factory retro <date>`.
- Label `risk:normal` if it edits `.claude/`, else `risk:low` (see the steward skill).
- Body: the numbers line, then each rule change with the findings it answers, then the auto-merged
  PRs as links, for the owner to spot-check.
- Nothing happened this week (no PRs, no failures): no PR; say so in the session and stop.
