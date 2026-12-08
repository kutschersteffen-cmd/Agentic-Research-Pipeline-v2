# Holdout lessons

Faults in hidden tests that cost a PR a round, each with the check that prevents it. Add one when a
holdout fault is found (by a reviewer, an evaluator or the prototype run).

| Fault | Check | Where |
|---|---|---|
| CI ran 0 rows: `run.py --rows` matched only `test_ac_<n>_*.py`, the tests were `test_slice<k>_*.py` | name every file `test_ac_<n>_<short_name>.py`; after the PR, read the CI log for `holdout rows: <n>` with n > 0 | PR #230 |
| Button found by name also matched a row's `Edit <name>` aria-label | locate by role inside the region the row names, `exact=True` | PR #230 AC-17/18 |
| Locator for the step chain also caught the header link `Continue to companies` | scope the locator to the container; assert the count first | PR #385 AC-54 |
| Assumed an order the spec does not give | sort both sides, or assert a set, unless the row states the order | PR #316 AC-19 |
| Fixture set a field the row's Given says is empty (`entity_id`) | build the fixture from the Given, word by word | PR #230 AC-13 |
| Fixture company did not resolve the way the app resolves it | create fixture data through the app's API, not by writing rows | code-mode-eval, router specs |
| A setting the row depends on was set after the app started | put settings in the Given and set them before `e2e_stack.sh up` | ACCEPTANCE_TEMPLATE |
| Dialog-close race: the next click hit the closing dialog | wait for the dialog to be detached before the next step | app-layout-linear AC-20 (holdout #376) |
| A module or session fixture failed: printed as `test_ac_N: fail` with no label | when many rows fail at once, run one with `-x -s` before blaming the app | nightly holdout, 2026-12-08 |
| Command rows wiped the shared e2e database | give each command its own database (`holdout_sm_*`), dropped after | state-model-tests |
| Hypothesis names invariants `state.<inv>()` in the falsifying example | count only `@rule` and `@initialize` names | state-model-tests AC-15 |
| `v2_skip.json` ignored | it works only in folders without an `APP_REPO` file; edit the test there instead | nightly holdout |
| Flaky row passed `--check-new` once | run `--check-new` twice; a row whose result differs is fixed first | this file |
