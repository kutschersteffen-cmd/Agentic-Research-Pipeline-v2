# Codex task handoffs

Use one role per task. Read instructions and review checklists from trusted main.
Paths below such as steward refer to .claude/skills/<name>/SKILL.md.
Replace placeholders before dispatch. Keep implementation prompts free of prototype
and private test details. For each role preserve the corresponding source Factory
stage's acceptance requirements. Replace Claude messaging with a returned receipt.

## Common header

Task title `factory: <slug> - <role> - <slice>`. Work only on <role> in ARPv2.
Use <scope>, <spec file and SHA>, <AC IDs>, <risk floor> and <PR URL and SHA>
as applicable. Follow repository conventions. Report task ID, model, stage, outcome,
verified links, checks run, missing evidence and next blocker. Never approve your own
work. No private repository access except for the designated private test roles.

## 0. Intake

Inspect product docs, affected code, existing features and open work. Return GO with
scope, exclusions, risk and size S (one PR) or M (two or three). For larger requests
propose a split and mark NEEDS-INFO. Ask up to three material questions. REJECT a
duplicate or out-of-scope request with evidence. Stop on REJECT or pending questions.

## 1. Spec

After GO, compare safe, strong and ambitious outcomes. Pick the strongest testable
target. Quantify performance or quality changes against a baseline. Use spec-critic,
docs/superpowers/ACCEPTANCE_TEMPLATE.md and state-models.md. Include owner decisions,
defaults, glossary, architectural decisions, state rules, journeys and ordered small
slices with exact row IDs. Open a spec-only PR under docs/superpowers/specs/YYYY-MM-DD-<slug>.md
with Intake scope, risk and size. Wait for owner approval and merge to main.

## 1b, 2 and 3. Launch independently after spec merge

- Prototype only for journey rows. Build a disposable branch, no PR. Use verify with
  demo data. Return screenshots per step and gaps. Share the branch only with the
  owner and test writer. Route changed requirements through a spec amendment.
- Private test writer only for holdout rows. In a separate restricted task follow
  test-writer, verify journey tests on the prototype and complete the private PR
  under its rules. Return only permitted status and row IDs to dispatch. After merge
  rerun Holdout acceptance for each active implementation head. Defer early empty or
  red holdout results until the private tests exist.
- Builder starts without waiting for private tests. Branch from main. Read docs/CODE_STYLE.md,
  ponytail and steward. Use frontend-design for new screens. Write failing journey tests
  first, follow the state-model checklist, implement one slice, simplify and run repo
  checks including diff coverage, one Alembic head and
  `python3 .github/scripts/arch_guard.py --strict`. Walk changed user paths with verify.
  Open one PR with the correct risk label, `Spec: <slug>`, exact `Rows:` when sliced,
  and `Verified:` evidence. Report failures truthfully. Batch fixes into one push per round.

## 4. Independent checks on green CI

Start each applicable role separately. No reviewer pushes or approves. Return the
required comment with head SHA and evidence. Publish only when authorized.

- Code review (factory). Use factory/REVIEW-CHECKLIST.md, ponytail-review and spec-review.
  Check every owed row and state-rule assertion. For each blocker include Proof with a
  reproducer or precise code path. Verify disputed findings independently. Separate
  optional and pre-existing issues. Include Readable and Not checked lines.
- Security review (factory). Required on high-risk paths. Review trust boundaries,
  permissions and data handling. Use the same proof standard.
- UI review (factory). Required for frontend/src changes. Use Playwright screenshots
  and accessibility checks. Flag broken layouts and accessibility failures.
- Acceptance matrix (evaluator). For evaluator rows follow evaluator in a running app.
  Record head, expected and actual outcomes and inspectable evidence for every row.
- Evidence review (factory). After the matrix, a fresh reviewer compares each row with
  actual artifacts without rerunning the app. Missing, inaccessible, unclear, failed or
  unrun rows fail. Return Head, ID | Verdict | Why and final Verdict: pass or Verdict: fail.

## 5 and 6. Release and regression

Dispatcher applies SKILL.md release control. Track outstanding holdout IDs across slices.
After final merge, a separate private task follows test-writer's post-merge procedure
to move the spec suite into regression and confirm the private PR merged. Retire the
temporary prototype only with appropriate branch deletion authority.
