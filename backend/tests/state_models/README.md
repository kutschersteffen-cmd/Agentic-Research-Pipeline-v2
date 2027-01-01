# State-model tests

Each file writes one workflow down as a small model (its steps and its rules) and lets
[Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html) try many step sequences against the real
code. After every step the rules are checked. A pass means 60 derandomized sequences of up to 20 steps found no
break: it is not a proof.

| File | Workflow | Rules |
|------|----------|-------|
| `test_batch_runs.py` | batch sub-runs with cancel, and a lost worker whose job is queued again | B1..B7 |
| `test_review_item.py` | review decision with a second review | R1..R7 |
| `test_plan_steps.py` | plan steps with a review gate, run as `plan_run` jobs | P1..P7 |
| `test_plan_read_reports.py` | the plan step that reads an Argus project: its start crashes, its run outlives it, the plan is run again | P8 |
| `test_vote_recommendation.py` | vote recommendation sign-off and its audit chain | V1..V6 |
| `test_vote_shadow.py` | vote shadow season: freeze and reopen of a meeting, class of a disagreement | F1..F4 |
| `test_schema_draft.py` | a schema draft's status (from a document or a description), also when it is stopped | SD1, SD2, SD3 |
| `test_schema_versions.py` | an extraction schema's versions: save, save over a draft, release, used by a run | SV1, SV2, SV3 |
| `test_rule_formulas.py` | a formula rule and its examples: save, edit, copy into a project, release | F1 |
| `test_run_review_suggestions.py` | stored run review: POST, task finishes, apply or dismiss, 15 minutes pass | RS1..RS4 |
| `test_profile_tests.py` | stored profile test with a lost thread | PT1..PT5 |
| `test_theme_workspace.py` | Theme Lab workspace save and load (two taxonomies, stale version, saved from loaded or default state) | TW1..TW5 |
| `test_theme_ratings.py` | Theme Lab ratings with a company reading: corrections (also back to Unclear), submit, take back, send back, approve, a new run and a run that reads anew, in any order | TW8 |
| `test_theme_lab_links.py` | Theme Lab choice of link types: saved and applied, corrections (also taken back), submit, take back, approve, in any order | TW11, TW12 |
| `test_theme_lab_review.py` | Theme Lab quarterly review: starts, runs, corrections, filters, decisions, submits, take-backs, send-backs, approvals and cancels in any order | TW13, TW14 |
| `test_argus_flow.py` | Argus draft flow: companies, keep or remove, schema, Start that dispatches or dies, delete | AF1..AF6 |
| `test_policy_versions.py` | house policy versions: save (with or without rules), activate with a second person | PV1..PV5 |
| `test_backtests.py` | backtests of policy versions: queued, running, done or failed, retries and late workers; comparisons of policies move the same way | BT1, BT2, C1 |
| `test_policy_release.py` | own voting policies: save, send for release, activate | VP1..VP3 |
| `test_gap_searches.py` | searches for missing facts: queued, running, done or failed, one active search per meeting, results kept | GF1 |
| `test_analyses.py` | analyses of ballot items: queued, running, done or failed, one active analysis per item, answers kept | AN1 |
| `test_vote_reviews.py` | ratings of ballot items: rate, withdraw, use a correction once | VR1, VR2, VR3 |
| `test_argus_projects.py` | an Argus project's `rev`: settings, review rules and schema change in any order | PJ1 |
| `test_project_themes.py` | themes sent to the project Themes: send, take, keep the old version, a Setup page saved late | T1 |
| `test_argus_project_runs.py` | an Argus project's own runs and dataset versions: start, end, decide a value, change the project, hand over | D1, R1 |
| `test_agent_turns.py` | a code or plan agent turn run as an `agent_turn` job, with a sweep | T1, T2 |
| `test_workbench.py` | a project workbench dry run (two trial runs), the project changing meanwhile, adopt B | W1 |
| `test_computed_fields.py` | a computed row's inputs approved, rejected or edited in any order, and the run read for publication | C1, C1x |
| `test_case_study.py` | an engagement case study: texts and figure written by four people, record changes, release and withdrawal of the named and anonymous version | C1, C2 |
| `test_engagement_steps.py` | an engagement's steps: contacts with or without an answer or a promise, objectives, checked promises, escalations, joint work and its check, closing and reopening | E1..E8 |
| `test_engagement_list.py` | the engagement list of a year: companies added, changed, taken off, loaded from a file and put back, with old versions and refused values | L1..L3 |
| `test_engagement_campaigns.py` | letters to many companies: texts changed by three people, new facts, legal checks, reading, approval, send-back, sending | C0..C4 |
| `test_engagement_letters.py` | one letter that Legal has to check first: edits, checks, approval, send-back, sending | D1, D2 |
| `test_voice_facts.py` | the VOICE facts of a goal: records and links added, excluded and restored in any order, with old versions | VF1..VF3 |
| `test_calibration.py` | a project's calibration analyses: start, worker runs or loses the job, time passes, sweep | K1, K2 |
| `test_project_readiness.py` | a run with `require_ready`: values of not-ready fields never auto-accepted, any mix of lists, routes and values | R1 |
| `test_rfp_project.py` | an RFP project's answers: copies by code, the check of similar answers, drafting, people editing, approving or leaving blank meanwhile; an answer with a figure or a case study that never changes the library, and never approved while its case study version is gone | F1, F2, F4, F5 |
| `test_data_changes.py` | company merges, their undo in any order and edits by hand in between | J1..J3 |
| `test_data_states.py` | a data state of the Data Hub: files loaded, replaced and undone, points accepted, a security matched, sent, released (works, fails, worker lost), going back | DS1..DS7 |
| `test_green_bond_results.py` | saved Green Bonds results: a figure corrected and confirmed, a report assigned and confirmed, results saved and released by two people | G1..G6 |
| `test_research_folders.py` | a research folder and its watch: steps saved, approved and outdated, old versions, the agent started, stopped and late, figures from a person, reports read and decided on | RF1..RF5 |
| `test_involvement.py` | the controversial activities of a company: collections that run, fail or are asked for twice, items added and rejected, fits corrected and corrections dropped, rules saved, verdicts confirmed, replaced collections kept | V1..V6 |
| `test_calculations.py` | a project's stored calculations: inputs and a printed value stored and decided, versions released, the step run, queued twice or run by two workers at once; one company's cases saved and decided by two people who sign in | C1..C8 |
| `test_data_checks.py` | a check of the ontology rules (Data Checks page): queued by a request, a release or the worker's clock, also two requests at once; runs, fails, times out or loses its worker | DC1, DC2 |

## Run

`cd backend && pytest -q tests/state_models` (needs `ARP_TEST_POSTGRES_DSN`, as the other Postgres tests do).
The profile in `conftest.py` is fixed, so a run repeats the same sequences.
`python scripts/state_model_mutants.py` plants one bug at a time in a copy of `backend/` and checks that the rules
catch it: a rule that catches none is not testing anything. `--only B2` plants only that rule's bugs (what a builder
runs after adding a rule); the full run is nightly in `mutation.yml`, in 4 parallel parts (`--part 2/4`).
`--stale` names each model whose `COVERS` files changed since its `SYNC` commit: read the change, add a rule for
any new transition, then set `SYNC` to that commit. The nightly run warns about stale models.

## Add a model

Copy the smallest file (`test_review_item.py`). Give the machine its steps as `@rule` methods and each rule as an
`@invariant` or an assert right after a step, with a message that starts with the rule id (`"B2: ..."`). Add one
test function that runs the machine, `COVERS` (the production files it checks) and `SYNC` (the commit you read
them at), and at least one planted bug per rule in a new `mutants/<model>.py` (a `MUTANTS` list, one dict per line;
the script finds it and the model's `SYNC` line by itself).

## Read a failure

The test prints `AssertionError: B2: ...`, then the shortest sequence that breaks it, one line per step
(`state.request_cancel(which=1)`). Replay it by hand. If the code is right and the rule is wrong, fix the rule.
If the code is wrong and its fix is a separate PR, list the rule in the file's `KNOWN_BROKEN` with the issue URL;
the fix PR empties the entry.
