# Checks

Detail behind the "Checks" section of [`AGENTS.md`](../../AGENTS.md).

- **Dependencies** install on demand: `bash .claude/hooks/ensure-deps.sh backend` (or `frontend`, `postgres`).
  It takes about 1 s when already installed and installs the extras CI uses (`all`, `dev`, `emerging_themes`),
  so tests that need docling or feedparser run instead of failing. It keeps pytest at the current release.
  In Claude Code, `/install-deps` installs everything in the background.
- **API contract:** a new `request<T>()` against an endpoint with a response model gets a line in
  `frontend/src/api/contract.ts`. The file covers only about 36 of about 318 older calls; that is no reason to
  skip it.
- **User journeys** on the demo pack (CI job "Journeys (demo pack)", not required yet):
  `.claude/skills/verify/features/README.md`.
- **Browser flow** (cloud session): `bash .claude/hooks/ensure-deps.sh postgres && bash backend/scripts/e2e_stack.sh up`,
  then `cd backend && ARP_E2E_URL=http://localhost:5173 ARP_CHROMIUM_PATH=$(ls -d /opt/pw-browsers/chromium-*/chrome-linux*/chrome | head -1) pytest -m e2e tests/e2e`;
  `e2e_stack.sh down` when done. CI runs it as the "E2E (browser)" job.
- **Mutation check** (do the tests catch bugs?):
  `cd backend && pip install mutmut==3.8.0 "pytest<9.2" && python scripts/mutation_check.py --base origin/main`
  (some tests need `ARP_TEST_POSTGRES_DSN`; mutmut 3.8 breaks on pytest 9.2). CI runs it nightly on `main`, not on
  PRs, and only on files changed in the last 26 hours. The nightly has been red and unreliable (audit
  2026-12-20), so a surviving mutant is a prompt to look at the test, not proof of a bug.
  Frontend: `python3 .github/scripts/mutation_frontend.py --base=origin/main` (Stryker via npx,
  `frontend/stryker.config.json`).
- **Secret scan:** CI's gitleaks job is not in the Stop hook, and its generic-api-key rule flags id-like test
  literals (`snapshot_id="auth_1"`, test timestamps). Mark a false positive the way `.gitleaksignore` says:
  `# gitleaks:allow` at the end of the flagged line, in the same push that adds the fixture.
- **Retrieval recall** (36 min) runs nightly on `main`, by hand (Actions → CI → Run workflow), and on a PR only
  with the label `run-recall`, set before the push. Set it on a PR that touches `arp/retrieval`,
  `arp/ingestion`, chunking or presets, or whose spec has a "Retrieval recall" row.
- **Golden set** (real model): PRs touching `arp/extraction`, `arp/llm`, `arp/platform/llm`, `arp/golden_set`,
  `arp/grounding.py` or model settings in `arp/config.py` run `arp golden-set run` in CI and fail if any case
  fails. PRs touching `arp/transition_barrier/{extraction,golden,fetching}.py`,
  `arp/transition_data/rule_book.py`, `arp/transition_barrier/data` or `tests/golden/transition_barrier` also run
  `arp transition-barrier golden`. Needs the `ARP_ANTHROPIC_API_KEY` repo secret; without it the check warns and
  passes.

The Claude Stop hook (`.claude/hooks/check.sh`) runs the lint and test checks on the code you changed, plus
`arch_guard.py --strict` when a file under `backend/arp/` changed, and blocks finishing on failure. CI runs the
full suites on `main`; on a PR it skips the jobs whose files the PR does not touch
(`.github/scripts/ci_changes.py`).
