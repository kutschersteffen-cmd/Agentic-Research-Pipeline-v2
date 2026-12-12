# 100x practice adopted by ARPv2

Follow docs/superpowers/specs/2026-12-07-state-model-tests.md and
backend/tests/state_models/README.md. This uses the project's selected 100x technique.
It requires no third-party skill or CLI installation.

1. Spec author lists states, operations, legal and forbidden transitions and a stable
   rule ID per invariant. Include retries, cancellations, duplicate events and stale
   approvals where relevant. For stateless changes record why no state rule applies.
2. Builder adds Hypothesis operations against real workflow code in backend/tests/state_models.
   Check each rule after every step with an inline assertion naming the rule. Update
   COVERS and SYNC. Preserve a minimal failing sequence for a discovered defect.
3. Add a corresponding controlled defect to backend/scripts/state_model_mutants.py.
   From backend with a disposable test Postgres DSN in ARP_TEST_POSTGRES_DSN, run
   `pytest -q tests/state_models`, `python3 scripts/state_model_mutants.py --stale`
   and `python3 scripts/state_model_mutants.py --only B2` replacing B2 with each changed ID.
   Use the harness's temporary copy. Never introduce a defect into deployed code.
4. Reviewer requires a green baseline, inspected stale report and a caught result
   attributable to the intended rule for every changed ID. A crash or missing database
   does not establish detection. Record rule, assertion path, result and commit.
   If a mutant survives, improve the model and rerun before release.

Example for voting research. Approve an agenda version, amend a resolution, then retry
the old approval. The amendment must invalidate approval and a stale retry must leave
the new version pending. A mutant that ignores the version check should be caught.
