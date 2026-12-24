---
type: system architecture
title: System architecture
description: How the Agentic Research Pipeline fits together. A FastAPI app and a Typer CLI share the same pipelines in backend/arp, which call models through one structured-output LLM interface, model per-item flows as LangGraph graphs, persist runs and facts in Postgres, and serve a React SPA in frontend/src.
tags: [architecture, backend, fastapi, cli, postgres, langgraph, auth, frontend]
sources:
  - id: openwiki-source-c94e0735a2b69ebb45e6b1e7
    resource: repo://.github/scripts/arch_guard.py
  - id: openwiki-source-34ac182ccebb11435b800ced
    resource: repo://backend/arp/api/auth.py
  - id: openwiki-source-437a2f8588e05b5405bb765e
    resource: repo://backend/arp/api/main.py
  - id: openwiki-source-30ae3537dbe994ca14056d4c
    resource: repo://backend/arp/cli/__init__.py
  - id: openwiki-source-07e1021d4b7b6b7207c06144
    resource: repo://backend/arp/config.py
  - id: openwiki-source-465d5bd4d70ef3bddf4e234f
    resource: repo://backend/arp/domains/__init__.py
  - id: openwiki-source-611159a3fdd09bb1f9841af8
    resource: repo://backend/arp/platform/hooks.py
  - id: openwiki-source-6499fc5ebc06985d7f61e60d
    resource: repo://backend/arp/platform/llm/base.py
  - id: openwiki-source-5d95a5b5cf208866bea7565a
    resource: repo://backend/arp/runtime/container.py
generated: { by: "claude-code", at: "2026-12-24T21:43:41.614Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:43:41.614Z
---

# System architecture

The repository is one Python package, `backend/arp`, a modular monolith with three front doors (an HTTP API, a CLI and a
worker process), plus a React SPA in `frontend/src` that talks only to the API. Postgres with pgvector is the required
system of record. Two rules hold across the code, as `README.md` states. First, the LLM plans and deterministic code
computes. Second, every citation is re-verified programmatically against the source text (`backend/arp/grounding.py`)
instead of being trusted from the model.

```
frontend/src (React + Vite)     arp CLI (Typer)        arp worker run
        │  fetch + bearer token       │                    │ leader lock + job slots
        ▼                             ▼                    ▼
FastAPI app (arp/api/main.py) ───► pipelines (extraction, research, stewardship, transition, …)
  routers/* · auth · deps               │                    ▲
  enqueues rows in `jobs` ──────────────┼────────────────────┘ claims and runs them
                                        ├─► LLM layer (arp/llm, arp/platform/llm) ── Anthropic / Gemini
                                        ├─► ingestion + retrieval (documents → evidence)
                                        ├─► grounding.py (citation re-verification)
                                        └─► Postgres: RunStore, fact ledger, published facts, jobs
```

## Layers and domains

`.github/scripts/arch_guard.py --strict` enforces the layer rules in CI and in the agents' Stop hook. Accepted exceptions
are in three files that only shrink: `.github/arch_allowlist.json` (empty), `.github/arch_domain_baseline.json` (51
cross-domain edges between legacy packages) and `.github/arch_frozen.json` (the existing top-level packages and the
modules that build an LLM client themselves; new ones fail). Each layer may import only the layers after the arrow:

- Entrypoints `arp.api`, `arp.cli`, `arp.worker` and `arp.__main__` → anything, except `arp.worker` → `arp.api`.
- `arp.runtime` (the composition root) → domains, platform, core and the legacy packages; never entrypoints.
- `arp.domains.<x>` and the legacy top-level packages (`arp.extraction`, `arp.research`, `arp.stewardship`, …) →
  platform, core and legacy packages; never entrypoints or runtime.
- `arp.platform` (LLM base, blob storage, interval scheduler, hooks, cost tracker, agent catalog, semantic layer,
  telemetry, trace) → platform and core.
- `arp.core` (errors, auth principal and roles, safe paths, NACE/GICS, …) → core only.

Five bounded contexts are listed in `backend/arp/domains/__init__.py::DOMAINS`: `stewardiq`, `argus`, `transition`
(Design Studio), `rd_lab` (Theme Lab) and `data_hub`. Domain A reaches domain B only through
`arp.domains.<B>.public`. New code goes into its domain: Argus projects
([Argus projects](../workspaces/argus-projects.md)), data states and company identity
([Data Hub](../workspaces/data-hub.md)), voting and the engagement desk
([Voting recommendations and engagement](../workspaces/stewardship-voting.md)), theme graph and drivers. The older code of a
domain still lives in legacy packages (`arp/argus`, `arp/research_desk`, `arp/stewardship`, `arp/transition_*`), which the
facades re-export.

Cross-domain behaviour is wired at startup, not imported. `wire()` in `backend/arp/runtime/container.py` is called by
every entrypoint. It registers, through the domain facades and the hook registry in `backend/arp/platform/hooks.py`: the
extraction runner, the job kinds (`register_job_kinds`), the engagement figures and case studies for RFP answers, the
trace recorder, the preset, query-term and portfolio-emissions providers, the theme tracker and exposure sync, the
semantic-layer adapters, the action executors, and the agent capabilities and skills. Reading the extraction runner before
`wire()` ran raises a clear error.

## Entry points

**HTTP API.** `backend/arp/api/main.py` builds the FastAPI app. On startup (`lifespan`) it refuses to run in dev auth
with a wildcard origin, requires `ARP_SANDBOX_SHARED_SECRET` in local auth, validates the rule book and benchmarks files,
and refuses to run without a reachable Postgres (`require_postgres`) or on a database that has not been migrated and
cut over (`require_cutover`). In `auth_mode="local"` it loads the users file, so a bad file, an example token or a token
under 24 characters stops startup; in dev mode it logs a warning that everybody on the machine is an approver. The API does
not start schedulers: those run in the worker (see [Runtime, worker and the job engine](runtime-and-jobs.md)). Each
feature has a router in `backend/arp/api/routers/` (about 110 files) mounted under `/api/...`. Middleware: host check
(`TrustedHostMiddleware`, against DNS rebinding into the loopback dev caller), a whole-request size limit, CORS for
`allowed_origins` and gzip.

**CLI.** `arp = "arp.cli:app"` is the Typer app in `backend/arp/cli/__init__.py`, with one sub-app per feature (`extract`,
`runs`, `publish`, `db`, `worker`, `golden-set`, `argus`, `stewardship`, …). It calls `wire()` at import. Its callback
requires a reachable Postgres for every command, and a cut-over database for every command except `arp db ...`;
`--help` and `arp io ...` need neither.

**Worker.** `arp worker run` (`backend/arp/worker/main.py`) runs queued jobs and, as the one leader, the schedulers.

## Authentication and roles

`backend/arp/core/auth.py` defines the `Principal` and the role ranks (`viewer` < `analyst` < `approver`) plus grants
(`snapshot_reader`, `holdings_reader`); `backend/arp/api/auth.py` holds the FastAPI dependencies.

- `current_user` reads a bearer token and looks it up in the users file (JSON, `config/users.example.json`, re-read when
  the file changes). In `auth_mode="dev"`, same-site requests from loopback or `dev_trusted_networks` are signed in as
  `dev_user` with the approver role, all grants and `approves_own` (this one person may also confirm their own decisions)
  unless they carry a known token.
- `authorize` is the router-level dependency used by most routers: viewers may use safe methods, any other method needs
  analyst. A few POST routes that only read use `require_role("viewer")`.
- Endpoints with stronger requirements add `require_role("approver")`, for example publishing and withdrawing facts
  (see [Publishing facts](../pipeline/publish.md)). The sandbox tool route is signed in by its execution token instead.

## Configuration and wiring

`backend/arp/config.py` holds `Settings`, a pydantic-settings class with the `ARP_` prefix that reads `.env`. It has
about 270 fields, among them model ids (`llm_model`, plus a deliberately different `llm_verifier_model`), grounding and
review thresholds, data directories, `postgres_dsn`, job slots and lease times, and the auth mode.
`backend/arp/api/deps.py` turns settings into cached singletons that routers receive through `Depends` (run store,
document registry, content store, publish store, LLM clients).

## Running long work

Routers do not run pipelines inline. A request creates the run and enqueues a row in the `jobs` table; `arp worker run`
claims it and executes it through the shared batch runner, which checkpoints every company into Postgres and can
resume or cancel. See [Runtime, worker and the job engine](runtime-and-jobs.md) and
[Runs, persistence and review](../operations/runs-and-review.md).

## Backend subsystems

| Area | Packages | Role |
|---|---|---|
| Ingestion | `backend/arp/ingestion`, `backend/arp/discovery` | Document sources (local files, EDGAR, ESEF), parsing, document identity, IR-site crawling |
| Planning and retrieval | `backend/arp/planning`, `backend/arp/retrieval` | Which fields and periods apply, which documents to route, evidence selection (BM25 or hybrid) |
| Extraction | `backend/arp/extraction`, `backend/arp/checks`, `backend/arp/normalise` | Extractor, verifier and adjudicator graphs, record checks, units, periods and FX |
| Grounding | `backend/arp/grounding.py` | Programmatic citation verification |
| Persistence | `backend/arp/db`, `backend/arp/storage` | SQLAlchemy models, RunStore, fact ledger, document stores |
| Jobs | `backend/arp/job_runtime`, `backend/arp/orchestration`, `backend/arp/worker` | Jobs table, batch runner, review queue, plan worker, leader and schedulers |
| Publishing | `backend/arp/publish` | Versioned published facts, releases, outbox |
| Workspaces | `backend/arp/domains/*`, `backend/arp/argus`, `backend/arp/research_desk`, `backend/arp/research`, `backend/arp/stewardship`, `backend/arp/transition_*`, `backend/arp/portfolio`, `backend/arp/holdings`, `backend/arp/themes`, `backend/arp/emerging_themes`, `backend/arp/rfp`, `backend/arp/risk_view` | Argus, Theme Lab, StewardIQ, Design Studio, Data Hub and portfolio work |
| Agents | `backend/arp/agent`, `backend/arp/agents`, `backend/arp/agent_board`, `backend/arp/platform/agent`, `backend/arp/platform/semantic` | Ask ARP turns and routing, capability catalog, skills, semantic layer |
| Evaluation | `backend/arp/golden_set` | Golden-set precision and retrieval evaluation against a real model |

Removed in v2 and not to be reintroduced: Superset BI, the old Projects page (Argus projects are something else), Decision Studio, Index Builder, Strategy Replication,
Signal Lab, OpenSearch, S3 object storage and snapshots, proxy-voting execution. The wiki covers three workspaces (above) and the extraction path:
[Data-point extraction engine](../pipeline/extraction.md), [Citation grounding](../pipeline/grounding.md),
[Publishing facts](../pipeline/publish.md) and [LLM clients and evidence retrieval](../integrations/llm-and-retrieval.md).

## Frameworks

- **Anthropic and Gemini SDKs** behind one narrow `LLMClient.complete_structured` interface
  (`backend/arp/platform/llm/base.py`); every agent gets schema-validated output, never free text.
- **LangGraph** models per-item multi-step flows (extract → verify → adjudicate → aggregate). Batch fan-out,
  checkpointing and resumability stay outside the graphs.
- **LlamaIndex, BM25 and local or gateway embeddings** handle evidence selection.

## Frontend

The SPA is described in [Frontend application](frontend.md). For how a value travels from a document to the screen, see
[Data flow: documents to UI](data-flow.md).
