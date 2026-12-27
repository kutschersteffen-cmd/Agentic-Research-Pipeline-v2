---
type: quickstart
title: Quickstart
description: Orientation for the Agentic Research Pipeline repository. Covers what it does, its two design rules, how to run Postgres, the FastAPI backend, the arp CLI and the React frontend locally, how sign-in works, which checks to run, and which wiki page to read for each kind of task.
tags: [quickstart, setup, orientation, routing]
sources:
  - id: openwiki-source-34ac182ccebb11435b800ced
    resource: repo://backend/arp/api/auth.py
  - id: openwiki-source-30ae3537dbe994ca14056d4c
    resource: repo://backend/arp/cli/__init__.py
  - id: openwiki-source-c6094f2fa4ec04b771864dae
    resource: repo://backend/arp/cli/db.py
  - id: openwiki-source-07e1021d4b7b6b7207c06144
    resource: repo://backend/arp/config.py
  - id: openwiki-source-aba379072b740ddddafb7888
    resource: repo://backend/arp/grounding.py
  - id: openwiki-source-070c6307b3860e1806baf566
    resource: repo://backend/pyproject.toml
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
generated: { by: "claude-code", at: "2026-12-26T01:24:57.418Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-26T01:24:57.418Z
---

# Quickstart

The Agentic Research Pipeline (ARP) runs agent pipelines for investment research at scale, designed for up to about
4,000 companies per run. Its functions include building thematic company universes, extracting schema-defined data
points from disclosures, assessing transition plans, and analysing portfolios. The full list of numbered functions is
in `README.md`.

Two rules hold throughout the code:

1. **The LLM plans, deterministic code computes.** Models draft, verify and propose. Numbers, routing, aggregation and
   scoring are plain code.
2. **Every citation is re-verified programmatically** against the source document by `backend/arp/grounding.py`. The
   model's own claim to have quoted correctly is never trusted.

## Layout

| Path | What it holds |
|---|---|
| `backend/arp/` | Python package, a modular monolith: FastAPI app (`backend/arp/api`), Typer CLI (`backend/arp/cli`), worker (`backend/arp/worker`), composition root (`backend/arp/runtime`), five domains (`backend/arp/domains`), platform and core layers, and the older top-level packages |
| `backend/tests/` | pytest suite (needs `ARP_TEST_POSTGRES_DSN`) |
| `frontend/src/` | React + TypeScript (Vite) UI |
| `docs/` | Design and methodology documents, ADRs in `docs/adr/`, install guides (`docs/INSTALLATION.md`, `docs/AGENT_SETUP.md`) |
| `notes/` | Decisions written by people. Where a note disagrees with the wiki, the note wins |
| `runs/`, `data/` | Local files: documents and files of older runs (not part of the wiki). The state of a run is in Postgres |

## Run it locally

```bash
# Backend (Python 3.11; the corporate install uses 3.12 or 3.14 with constraints, see docs/INSTALLATION.md)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[all,dev]"       # [dev] alone runs the app without docling, reporting, Neo4j or embeddings
cp .env.example .env              # set a model key (Gemini or Anthropic); ARP_POSTGRES_DSN is preset
docker compose up -d postgres     # required: Postgres + pgvector
arp db upgrade                    # Alembic migrations; re-run after every upgrade
uvicorn arp.api.main:app --reload # API on :8000
arp worker run                    # job worker, schedulers and plan worker: a separate process

# Frontend
cd frontend && npm install
cp .env.example .env              # VITE_API_BASE
npm run dev                       # UI on :5173
```

Postgres is mandatory. The API's startup (`backend/arp/api/main.py`) and every CLI command
(`backend/arp/cli/__init__.py`) refuse to run without a reachable, migrated database. Only `arp db ...` skips the
cut-over check. Settings are `ARP_*` environment variables, read from `backend/.env` through `Settings` in
`backend/arp/config.py`. A run started in the UI is a row in the `jobs` table that only `arp worker run` executes, so
start the worker too, or runs stay queued (see [Runtime, worker and the job engine](architecture/runtime-and-jobs.md)).

**Sign-in.** The default `ARP_AUTH_MODE=dev` signs in same-site requests from loopback, or from
`ARP_DEV_TRUSTED_NETWORKS`, as an approver named `ARP_DEV_USER`. For real per-person sign-in, set
`ARP_AUTH_MODE=local` and create `config/users.json` from `config/users.example.json` with a token, `user_id` and role
(`viewer`, `analyst` or `approver`) for each person. The API refuses to start in this mode with an example token or one
under 24 characters. See `backend/arp/api/auth.py`, the principal and roles in `backend/arp/core/auth.py`, and
[System architecture](architecture/overview.md).

**CLI.** `arp --help` lists the sub-apps (`extract`, `runs`, `publish`, `golden-set`, `db`, ...). The CLI is the
headless path for large batch runs and calls the same pipeline functions as the API.

## Checks

From `AGENTS.md`:

- Backend: `cd backend && ruff check . && python3 -m pytest tests/<file>`
- Frontend: `cd frontend && npm run lint && npx tsc -b && npm test`
- After changing an API request or response model: `python scripts/export_openapi.py` in `backend/`, then
  `npm run gen:api` in `frontend/`. `frontend/src/api/contract.ts` fails `tsc -b` if a typed response no longer fits.
- `python3 .github/scripts/arch_guard.py --strict` checks the layer, domain and import-cycle rules.
- PRs touching `backend/arp/extraction`, `backend/arp/llm`, `backend/arp/platform/llm`, `backend/arp/golden_set`,
  `backend/arp/grounding.py` or model settings run the real-model golden set (`arp golden-set run`) in CI.

## Where to read next

| If you need to... | Read |
|---|---|
| See the main parts and how API, CLI, pipelines, LLM layer and Postgres connect | [System architecture](architecture/overview.md) |
| Follow a value from a PDF or filing to the screen | [Data flow: documents to UI](architecture/data-flow.md) |
| Change how values are extracted, verified, adjudicated or routed to review | [Data-point extraction engine](pipeline/extraction.md) |
| Understand why a citation is (not) grounded, or change matching rules | [Citation grounding](pipeline/grounding.md) |
| Publish, withdraw or read versioned facts as of a date | [Publishing facts](pipeline/publish.md) |
| Work on run checkpointing, resume or cancel, the fact ledger, or reviewer rules | [Runs, persistence and review](operations/runs-and-review.md) |
| Change model clients, caching, cost, or evidence retrieval | [LLM clients and evidence retrieval](integrations/llm-and-retrieval.md) |
| Work on screens, routing, the API client or typed contract | [Frontend application](architecture/frontend.md) |
| Change an Argus project: companies, runs, datasets, calibration | [Argus projects](workspaces/argus-projects.md) |
| Change how data files are loaded, checked and released, or who is who | [Data Hub](workspaces/data-hub.md) |
| Change vote recommendations, guidelines, VOICE or the tracker control | [Stewardship voting and engagement](workspaces/stewardship-voting.md) |
| Change how a background job is queued, claimed, resumed or scheduled | [Runtime, worker and the job engine](architecture/runtime-and-jobs.md) |

The wiki focuses on the extraction, grounding and publish path, the runtime that executes it, and three workspaces built on
it: Argus projects, the Data Hub and stewardship voting. For the other functions, start from their sections in `README.md` and their documents in `docs/`. Index construction, strategy
replication, Decision Studio and Superset BI were removed in v2 and are not to be brought back (`AGENTS.md`
lists what is removed). When a page and the source disagree, the source wins; the wiki was last regenerated on
2026-12-26 and changes after that are not in it.
