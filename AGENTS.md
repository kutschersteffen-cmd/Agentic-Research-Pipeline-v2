# ARP v2: instructions for coding agents

This file is the one source of agent instructions for this repository. Claude Code reads it through
`.claude/CLAUDE.md`, Gemini CLI through `GEMINI.md`, and Codex reads it directly. Put new rules here, not in
those two files; they only hold what is specific to one tool.

**Corporate workspace setup.** If you are a coding agent setting up or starting ARP in a corporate Jupyter or
AI workspace, follow [`docs/CORP_AGENT_INSTRUCTIONS.md`](docs/CORP_AGENT_INSTRUCTIONS.md) and nothing else here:
you hand-edit only `backend/.env`, never commit, and stop and report when a step fails.

## Where things are documented

- Product overview and quick start: `README.md`. Install: `docs/INSTALLATION.md`.
- Visual design (Marine dark, Schneeweiß light, tokens, components, the amber "needs a person" rule):
  `DESIGN.md`. The logo only: `docs/BRAND.md`. A screen's content and layout come from its newest spec or agreed
  canvas; for colours, type sizes, corners, buttons and cards `DESIGN.md` wins over specs and canvases from before
  2026-12-24.
- Feature designs and plans: `docs/superpowers/specs/` and `docs/superpowers/plans/`, each spec ending in an
  `## Acceptance` table (`docs/superpowers/ACCEPTANCE_TEMPLATE.md`).
- Architecture decisions: `docs/adr/`. Target agent architecture: `docs/AGENTIC_ARCHITECTURE.md`.
  Domain terms: `GLOSSARY.md`. Code style: `docs/CODE_STYLE.md`.
- Detail behind this file: `docs/agents/` (merging, checks, architecture detail).

## Pull requests

- Branch off `main`; every PR targets `main`, which is protected (required CI checks must be green). If a branch
  came from anything else, merge `origin/main` in before opening the PR.
- One item per PR, with a `risk:` label. Stop after three failed fix rounds; label spec questions
  `factory:blocked`. The full rules: `.claude/skills/steward/SKILL.md`.
- A PR that implements a spec says `Spec: <slug>` in its body. The Holdout acceptance job then runs hidden tests
  from the private `holdout` repo and prints only `AC-n pass|fail`. Never attach `holdout` to a session that
  implements; the tests are written by a separate test-writer session.
- A PR that adds or changes a file in `backend/migrations/versions/` must contain every migration that `origin/main` has.
  Other PRs need not be up to date.
- **Before you merge, arm auto-merge or decide who may merge, read `docs/agents/merging.md`** (merge queue, who
  merges which PR, holdout and spec PRs).
- Agents never approve a PR, never lower a risk label and never merge a `risk:high` PR. Never merge locally.
- If CI goes red on `main` after a merge, the Main guard workflow opens a `Revert <sha>` PR (or an issue):
  merge it, or close it when a fix is already on the way.

## How work is done

- **Plan** non-trivial work as a spec in `docs/superpowers/specs/`. Cut tasks that need not exist before writing
  them down. Run the `spec-critic` skill on the acceptance table; the owner approves the spec before anyone builds.
- **Build** the smallest diff that works, following the plan's tasks and no more. Read `docs/CODE_STYLE.md` first
  (reference domain `backend/arp/domains/transition/`). A reviewer asks: would a new developer understand this in
  5 minutes? A no blocks the PR.
- **After a UI change**, screenshot the affected page with Playwright and check it against `DESIGN.md`.
- **Factory.** `/factory <feature>` runs a feature through spec, hidden tests, build, review, evaluator and merge,
  one session per stage. Builders run `claude-sonnet-5-5`, reviewers and the evaluator `claude-opus-5-5`, both at
  effort high. Every Monday the `retro` skill logs the week's failures in `docs/FACTORY_RETRO_LOG.md`.

## Coding rules

- Before you add or change an extraction schema field, follow `.claude/skills/schema-design/SKILL.md`.
- Ambiguity that would change the result: ask one question first. Otherwise pick a default and say so.
- Don't touch adjacent code, comments or formatting. Mention unrelated dead code; don't delete it.
- Remove imports and variables your own change made unused.
- Never delete or weaken an existing test to make it pass. List every test change in the PR description.

## Architecture

v2 is a modular monolith. `python3 .github/scripts/arch_guard.py --strict` (stdlib only, about 6 s) enforces
the rules below in CI and in the Claude Stop hook. Its allowlist `.github/arch_allowlist.json` is empty, and
`.github/arch_domain_baseline.json` (accepted cross-domain edges between legacy packages) only shrinks, so any
new violation fails. GitHub does not yet require this check, so run it yourself after changing `backend/arp/`.

Layers in `backend/arp/`, each importing only what follows the arrow:

- Entrypoints `arp.api`, `arp.cli`, `arp.worker`, `arp.__main__` → anything, except `arp.worker` → `arp.api`.
- `arp.runtime` (composition root, `runtime/container.py::wire()`, called by every entrypoint at startup) →
  domains, platform, core, legacy packages.
- `arp.domains.<x>` and the legacy top-level packages (`arp.extraction`, `arp.research`, …) → platform, core,
  legacy.
- `arp.platform` (LLM base, blob storage, scheduler, hooks, cost tracker, `agent`, `semantic`, `telemetry`,
  `trace`) → platform, core.
- `arp.core` (errors, auth, safe paths, atomic I/O, NACE/GICS, …) → core only.

Rules:

- **Domains.** Five bounded contexts (`arp/domains/__init__.py::DOMAINS`): `stewardiq`, `argus`, `transition`,
  `rd_lab`, `data_hub`. Domain A reaches domain B only through `arp.domains.<B>.public`. Most code still lives in
  legacy packages that the facades re-export. New cross-domain wiring goes through `arp.platform.hooks`,
  registered in `wire()`.
- **New code goes into its domain** (`arp/domains/<x>/`), or into `arp/platform` / `arp/core` for
  infrastructure. Never add a top-level package under `backend/arp/`.
- **No import cycles**, at module or package level; a deferred import does not hide one. Break a cycle by moving
  the shared piece down a layer or into a hook, never with an allowlist entry.
- **Keep features decoupled.** Where a spec keeps two packages independent, the orchestration that needs both
  lives in the API router.
- **Worker.** Schedulers and long work run only in `arp worker run`, never in the FastAPI lifespan. Work that
  outlives a request is a row in the `jobs` table (`arp/job_runtime/jobs.py`, handlers in
  `arp/runtime/job_kinds.py`). No new threads or `keep_task` calls.
- **Database.** Postgres is the system of record; new state goes into Postgres, never into a new file store.
  Every schema change is a new idempotent Alembic revision in `backend/migrations/versions/`, one head only.
  New JSON documents go through `arp/db/json_document_repo.py`. DDL and data migrations are `risk:high`.
- **Extras.** Heavy dependencies are optional extras in `backend/pyproject.toml`. Import them lazily, fail with a
  message naming the extra, and never move one into the core `dependencies`.
- **Frontend.** One barrel per domain (`frontend/src/features/<domain>/index.ts`) with lazy pages; `HashRouter`;
  new API calls through `src/api/typedClient.ts` and TanStack Query, never new `request<T>()` calls in
  `src/api/client.ts` or fetches inside effects. Memoise values passed into `App` state (`useContextSelection`).
- **Hygiene.** Ruff `C901` max complexity 15 with no `noqa`; oxlint for the frontend; vulture and knip in CI.
- **Removed in v2, don't bring back:** Superset BI, the old Projects page, Decision Studio, Index Builder, Strategy
  Replication, Signal Lab, the XBRL Facts page, OpenSearch (use Postgres full-text search), pageindex,
  S3/object storage, snapshots, proxy-voting execution, most Stewardship workflow screens, Arcade, the retired
  Argus presets.

Before you change the worker, jobs, the database or frontend state, read `docs/agents/architecture.md`.

## Checks

- Install dependencies first: `bash .claude/hooks/ensure-deps.sh backend` (or `frontend`, `postgres`).
- Backend: `cd backend && ruff check . && python3 -m pytest tests/<file>`
- Frontend: `cd frontend && npm run lint && npx tsc -b && npm test`
- After changing an API request or response model: `cd backend && python scripts/export_openapi.py`, then
  `cd frontend && npm run gen:api`, fix what `tsc -b` reports, and commit both generated files.
- Browser flows, golden sets, mutation checks, retrieval recall and the secret scan: `docs/agents/checks.md`.
  Read it before a PR that touches `arp/extraction`, `arp/llm`, `arp/retrieval`, `arp/ingestion` or test fixtures
  with id-like strings.

## Finding your way around the code

Read in this order; where they disagree, the source wins (the wiki was last regenerated 2026-12-13):

1. `openwiki/` (the `openwiki_search` tool, or `openwiki/quickstart.md`). Never edit it by hand except
   `openwiki/INSTRUCTIONS.md`; the weekly `/context-refresh` PR regenerates it.
2. The code graph: `graphify query "<question>"`, `graphify path "A" "B"`, `graphify explain "X"`; without the
   CLI, `bash .claude/hooks/fetch-graph.sh` and read `graph.json`. INFERRED edges are guesses.
3. `notes/`, which overrides the wiki.
4. Source files.

After a change that alters behaviour, say whether `openwiki/` needs an update.
