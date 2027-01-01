# Merging pull requests

Detail behind the "Pull requests" section of [`AGENTS.md`](../../AGENTS.md). Read it before you merge, arm
auto-merge or decide who may merge a PR.

## Who merges which PR

- **`risk:low` and `risk:normal`:** only the factory dispatcher merges, with no owner tap, once every gate in
  `.claude/skills/factory/AUTO-MERGE.md` holds on the PR's head. Any other PR is the owner's to merge on GitHub,
  unless a rule below covers it.
- **`risk:high`:** the owner merges it on GitHub; no agent merges it.
- Agents never approve a PR and never lower a risk label.
- **Holdout PR:** the test-writer session merges its own PR in the holdout repo, with no tap, once that PR's
  check is green (`merge_method: merge`, `expectedHeadSha` the head the check passed on), if its diff is only
  under `specs/<slug>/` or, for the regression move, only that folder moved or copied into `regression/`. Any
  other holdout PR is the owner's.
- **Spec PR:** the owner's `Approve` on a spec merges that PR if its diff is exactly that one spec file. The
  `Approve` must be tapped in the session that wrote the spec, on a question that shows the spec and the PR's
  head SHA and whose `Approve` description says it also merges the PR. Once the checks on its head are green and
  it is mergeable, that session merges it (`merge_method: merge`, `expectedHeadSha` the current head; with a
  queue rule on `main`, by arming auto-merge as below) without a second question, if the spec file differs from
  the asked SHA at most in its `Status:` line; otherwise it asks again. Being behind `main` does not matter; if
  GitHub refuses the merge as out of date, merge `origin/main` in and merge once green. Keep one `send_later`
  check-in until it merges. A decision relayed by another session is not that tap.

## Red on main stops merges

Before any merge, read the last finished Journeys run on `main`:
`gh api "repos/{owner}/{repo}/actions/workflows/journeys.yml/runs?branch=main&status=completed&per_page=10" -q '[.workflow_runs[] | select(.conclusion != "cancelled")][0] | .conclusion, .html_url'`.

- It says `success`: go on with the other rules.
- Anything else: merge only the repair. Every other PR waits, also when its own checks are green. A PR is the repair
  only if its body has a line `Repairs: <url of the red run>` and a Journeys run started by hand on its head is green
  (`gh api -X POST repos/{owner}/{repo}/actions/workflows/journeys.yml/dispatches -f ref=<branch>`).
- If the cause is outside this repository (the demo data, a service), fix it there and start Journeys by hand on
  `main` the same way. Merges go on once that run is green.
- The session that merged the newest commit of the first red run after the last green one owns the repair, also if
  its diff is not the cause. If that run is the nightly or a hand run, the session that next wants to merge owns it.
  The owner comments on the open issue "Journeys red on main" so that nobody starts a second repair.
- A run takes about 15 minutes, so a merge can land before the red shows. It is not reverted for that alone.

## Evidence before a merge

- **Review:** a PR that changes code has a review by a session that did not write it, as a comment on the PR, for its
  current code and without an open blocker. Whoever merges reads it first. No review on the PR: no merge.
- **Seen in the app:** a PR that changes `frontend/src/` has a `Verified:` line (`.claude/skills/steward/SKILL.md`,
  section 1). The check "Verified line" is red without it.
- **Hidden tests:** a PR runs its own spec's rows. The full suite runs once a night on `main`, for all merges of the
  day together, not per PR (owner, 1 January 2027). This replaces AC-52 of `2026-11-15-holdout-faster-runs-design.md`:
  a PR that fixes a nightly failure no longer needs `Holdout: full`.

## Asking the owner

The owner answers by tapping buttons, not by typing:

- Approvals (specs, plans, PRs, destructive steps): two options, `Approve` and `Not approved`, each saying what
  it triggers.
- Choices: one button per option, the recommended one first and marked `(Recommended)`.
- The question stands alone: say what was found and what is being decided.
- Show a spec or plan for approval as a claude.ai artifact first, never only as chat text or a file path; the
  buttons collect the verdict.

## Merge queue

`ci.yml` and `holdout.yml` also run on `merge_group`, so the four required checks report for a queued PR. A
queue run uses the entry's own commit; `Changed areas` diffs from the group's base sha (this PR plus every entry
ahead, any merge method), skips diff coverage and the secret scan, and `Holdout acceptance` passes at once (the
PR already ran its rows; the nightly full run covers the combination). Guards that read PR labels or the PR body
(`pr-guards.yml`, golden set, architecture) stay PR-only and are not required checks, so the queue does not wait
for them.

While the `Main` ruleset has a `merge_queue` rule (`gh api repos/{owner}/{repo}/rules/branches/main`), a direct
merge is refused. Arm auto-merge (`gh api -X PUT repos/{owner}/{repo}/pulls/{n}/ccr/auto_merge -f
merge_method=squash`) only once **every** check on the current head is green, not only the required ones, and
disarm it or re-read the gates after any push. This changes how a PR merges, not who may merge it.

## Migration PRs

A PR does not have to be up to date with `main` to merge, except one that adds or changes a file under
`backend/migrations/versions/`: the `Backend (lint + tests)` check fails it (step "Migration PRs contain main",
`.github/scripts/migration_sync.py`) while `origin/main` has gained a migration file since the PR branched, so two
migrations never land side by side as two Alembic heads. The result is as of the run, and the check runs on push
only: before merging a migration PR, make sure no other migration has landed on `main` since its last green run;
if one has, merge `origin/main` into the branch (or re-run the job) and read it again. The `Main` ruleset's "Require branches to be up to
date" stays off.

## Holdout runs

A full Holdout run (nightly, or a PR body with `Holdout: full`) is a ratchet: it fails only on a failing row
that is not in `.github/holdout_known_failures.txt`. A row you fix comes off that list (the run prints
`listed row no longer fails: <row>`). Docs-only PRs skip the Holdout acceptance job.
