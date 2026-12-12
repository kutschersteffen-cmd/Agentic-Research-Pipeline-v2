# StewardOS

Open-source, self-hosted, Postgres-first, API-first **neuro-symbolic Active Ownership & Investment Stewardship platform** designed for seamless standalone operation and future drop-in integration with `Agentic-Research-Pipeline-v2` (ARPv2).

## Core Principles

1. **Recommendation Only (Zero External Vote Execution):** StewardOS evaluates House Stewardship Policy, surfaces governance facts from SEC filings (DEF 14A / 10-K / Form N-PX), drafts cited recommendations, and governs human review/overrides—stopping cleanly at an auditable **Approved Recommendation**.
2. **Neuro-Symbolic Separation:** Deterministic code owns truth, KPI math, cycle-safe value-chain shock propagation, executable House Policy (OPA/Rego + Python fallback evaluator), finite state machines, and post-generation citation/metric verification. LLMs only draft briefings, outreach, and structured extractions into `staged_actions`.
3. **API-First Single Governed Boundary:** FastAPI serves both the React/Vite UI and LangGraph agents under unified auth, OPA policy enforcement, Postgres RLS `audience_scope` Chinese walls, and an append-only `stewardship_audit_log`.
4. **ARPv2 Modular Monolith Compatibility:** Mirrors ARPv2's strict layer DAG (`core` -> `platform` -> `domains/<name>/public.py` -> `runtime/container.py::wire()` -> `api` / `worker`), enforced by `scripts/arch_guard.py --strict`.

## Quick Start

```bash
# 1. Start Postgres (pgvector) + OPA
docker compose up -d

# 2. Install backend
cd backend
python -m venv .venv
.venv\Scripts\activate   # or source .venv/bin/activate
pip install -e ".[dev]"

# 3. Run migrations & seed broad SEC-grounded dataset
alembic upgrade head
python -m stewardos.cli seed

# 4. Verify architecture & tests
python scripts/arch_guard.py --strict
pytest -q

# 5. Run API + separate Worker
uvicorn stewardos.api.main:app --reload --port 8010
python -m stewardos.worker.main

# 6. Run Frontend (React + Vite + TypeScript)
cd ../frontend
npm install
npm run dev
```
