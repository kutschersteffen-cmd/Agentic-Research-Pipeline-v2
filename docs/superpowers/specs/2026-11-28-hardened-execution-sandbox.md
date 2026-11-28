# Hardened Dual-Tier Execution Sandbox, Multi-Turn Loop, Agent Skills & MCP Edge

Slug: `hardened-execution-sandbox`

Status: **Draft (spec-critic pass completed & patched)** — decisions D1–D9 aligned on 28 Nov 2026 (`/grill-me`) and patched for all 12 spec-critic findings (`C1`–`C3`, `H1`–`H5`, `M1`–`M4`); builds directly on `docs/AGENTIC_ARCHITECTURE.md` and `docs/superpowers/specs/2026-11-27-agent-semantic-layer-ontology.md`.
Checked against `origin/main` `6108449` (post-refactoring; target deployment: self-hosted Linux VM / Docker host or Kubernetes nodes).
Revised 28 Nov 2026 (split out of PR #61): added **D10 package placement** in line with the semantic-layer spec's D18 and the layer rules of `.github/scripts/arch_guard.py --strict`; corrected slice risk labels to the steward table (no `risk:medium`); replaced a local `file:///` link; added AC-25. Paths re-checked against `origin/main` `7ea6293`.
Depends on: `2026-11-27-agent-semantic-layer-ontology.md` Slices 1 and 4 (ontology skeleton, `openapi_sdk.py`, `sandbox_executions`). Build this spec only after those slices are merged.

Risk: this spec PR is `risk:low`. The build is **Size L**, delivered as 7 ordered PR slices (see `## Slices`); each slice names its own risk label and acceptance rows.

---

## Decisions for the owner

| # | Decision | Recommended (agreed) | If not |
|---|---|---|---|
| D1 | **Target runtime isolation**: Wrap both untrusted code execution sandboxes in **gVisor (`runsc`)** containers with `--network=none`, `--read-only`, `--cap-drop=ALL`, `no-new-privileges`, `pids_limit`, non-root UID, and cgroup CPU/RAM caps. All dispatch and tool calls traverse **HTTP/1.1 over Unix domain sockets** inside one shared `/run/arp-sock` directory to a tiny host-side **Tool Proxy** (`sandbox-proxy`) with zero `/var/run/docker.sock`. (OCI runtime class is swappable to Kata/Firecracker later with zero app changes.) | Yes | Standard Docker shares the host Linux kernel syscall surface and TCP/IP stack; Firecracker requires `/dev/kvm` bare-metal/nested virt. |
| D2 | **Dual-tier execution runtimes**: Keep **Tier A (`sandbox-js`, `workerd` V8 isolate)** for sub-50ms semantic API stitching/filtering, and add **Tier B (`sandbox-py`, hardened Python 3.12 quant worker)** with curated `numpy`, `pandas`, `scipy`, `statsmodels` for portfolio analytics, scenario/shock modeling, and statistical computation. Both call the exact same Semantic Layer via OpenAPI-generated SDKs. | Yes | JS-only blocks quantitative finance/stats analysis; Python-only pays slower cold starts on simple semantic lookups. |
| D3 | **Dual OpenAPI Code Mode SDK generation**: Extend `arp/platform/semantic/openapi_sdk.py` (`tags=["agent-semantic"]`) to emit both `codemode` TypeScript declarations (Tier A) and a zero-dependency typed Python SDK `am_sdk.py` (Tier B) communicating over the Unix-socket Tool Proxy. | Yes | Hand-maintained Python and TS SDKs drift from FastAPI OpenAPI routes. |
| D4 | **Bounded multi-turn analytical loop**: Upgrade `QuantCodeAnalyst` (Explore) from single-shot execution to a **bounded multi-turn loop** (`max_turns = 4`, configurable `<= 5`) supporting `generate code → execute → inspect summary/error → refine` while keeping outer multi-step workflows strictly in the deterministic Plan worker. | Yes | Single-shot fails on multi-step quant explorations or non-trivial data-shape surprises; unbounded loops risk runaway cost/latency. |
| D5 | **Artifact-pointer & bounded summary passback**: Persist full sandbox outputs (up to `2 MB`) in Postgres-backed `agent_artifacts` under an immutable `artifact_id`. Pass only a **compact summary** (`<= 16 KB`: schema/column types, row count, top 10 sample rows, `ProvenanceEnvelope`, or error traceback) back into the LLM context on intermediate and synthesis turns. UI tables, Agent Board live blocks, and decks bind directly to `artifact_id`. | Yes | Passing raw large tables into LLM context wastes tokens, risks prompt-injection overflow, and lets the LLM mis-transcribe numbers. |
| D6 | **Governed Agent Skills (`backend/arp/agent/skills/`)**: Store institutional analytical playbooks as version-controlled `SKILL.md` files (`schema: arp_skill_v1`, YAML frontmatter + markdown methodology) loaded via **progressive disclosure** (at most 1 active skill per turn). Skills **never escalate privilege**: runtime capabilities are strictly intersected (`specialist ∩ principal ∩ skill`), and CI validates all `required_capabilities` and `required_metrics`. | Yes | Stuffing domain playbooks into static system prompts bloats context and drifts; unvalidated skills risk prompt/capability creep. |
| D7 | **Explicit, governed memory only**: Cross-session agent context is drawn solely from versioned/reviewed ARP records (facts, ratified taxonomies, approved research notes, accepted explorations, saved plan templates, explicit thread history) and explicit user-pinned scope defaults. No opaque auto-learned vector memory. | Yes | Auto-memorized unreviewed agent conclusions silently pollute future investment decisions and break compliance auditability. |
| D8 | **MCP at the edges only**: Keep OpenAPI-generated Code Mode SDKs for internal agents; add (a) an optional thin, Principal-authenticated **Outbound MCP Server** (`arp-mcp`, Streamable HTTP, optional extra `.[mcp]`, read-only by default) exposing `/api/semantic/*` to external AI clients, and (b) a **Governed Inbound Tool / MCP Gateway** isolating secrets, SSRF/egress allowlists, and provenance for third-party data connectors. | Yes | Routing internal quant loops through MCP JSON-RPC adds overhead and loses composable code execution; raw unmediated external MCP connections leak secrets. |
| D9 | **Observability & 3-layer security/quality evaluation**: Keep Postgres as the immutable compliance audit ledger, emit standard **OpenTelemetry (OTLP)** spans (optional extra `.[telemetry]`) across orchestrator/agents/tool-proxy/sandbox, and add an automated **Sandbox Red-Team Security Suite** in CI alongside stand-in holdouts and per-specialist golden evals. | Yes | Vendor-locked observability creates lock-in; relying on happy-path tests alone misses sandbox egress/resource/injection regressions. |
| D10 | **Package placement (no new top-level package under `backend/arp/`)**: Outbound MCP server in **`arp/api/mcp/`** (an entrypoint, like the HTTP API; `arp mcp serve` lives in `arp/cli/`). Inbound gateway in **`arp/platform/tool_gateway.py`**; because platform may import only platform and core, the same slice moves `arp/net_safety.py` to **`arp/core/net_safety.py`** (it imports only `httpx` and `arp.core.errors`) and updates every importer, with no re-export shim. OpenTelemetry helpers in **`arp/platform/telemetry.py`**. SDK generation extends **`arp/platform/semantic/openapi_sdk.py`**. `quant_loop.py` and the skills registry extend the existing `arp/agent/` package. | Yes (AC-24, AC-25) | Top-level `arp/mcp/` and `arp/telemetry.py` are classed as legacy by `arch_guard.py`, so their imports go unchecked, and platform code could not use `net_safety.py` without a layer violation. |

---

## Why

After `2026-11-27-agent-semantic-layer-ontology.md` establishes a clean Semantic Layer and stateless Postgres execution tokens, four production gaps remain for institutional-grade agentic execution:

1. **OS/kernel & network boundary around `sandbox/`:** Today `sandbox/Dockerfile` runs `node server.mjs` + `workerd` in a standard Docker container on the shared Docker bridge network. A V8/workerd vulnerability or misconfiguration could reach container network interfaces or the host Linux kernel directly. Running untrusted code inside a `--network=none`, `--read-only`, cap-dropped **gVisor (`runsc`)** container communicating solely over HTTP/1.1 Unix domain sockets closes the OS and TCP/IP attack surfaces completely.
2. **No quantitative Python compute tier:** Asset management research routinely requires `numpy`/`pandas`/`scipy` (portfolio attribution, regression/correlation, transition scenario sensitivity, EXIOBASE matrix analysis). Pure JS in `workerd` cannot run quantitative Python cleanly.
3. **Single-shot fragility & context bloat:** Today an exploration runs 1 code turn and either succeeds or fails without inspecting intermediate schema/errors — and if extended to multi-turn naively, dumping large JSON tables into LLM context degrades reasoning and risks numeric hallucination.
4. **Reusable institutional methodology & external AI interoperability:** Domain methodologies (PCAF climate attribution, transition walk-vs-talk audits, R&D Lab deep dives, StewardIQ pre-meeting dossiers) need versioned, progressively disclosed **Agent Skills** that cannot escalate privilege, and external AI clients need a governed **MCP Server** facade over the same Semantic Layer.

---

## Goals

- **G1. Zero-network gVisor containment.** Untrusted JS and Python code executes inside `--network=none`, `--read-only`, `--cap-drop=ALL` gVisor (`runsc`) containers with zero `/var/run/docker.sock`; the only exit path is HTTP/1.1 over Unix domain sockets in `/run/arp-sock` to the Host Tool Proxy.
- **G2. Dual-tier Code Mode (JS + Python quant).** `QuantCodeAnalyst` routes lightweight semantic lookups to Tier A (`workerd`, <50ms isolate startup) and quantitative/statistical tasks to Tier B (Python 3.12 + `numpy`/`pandas`/`scipy`), both using auto-generated typed SDKs from FastAPI's `tags=["agent-semantic"]` OpenAPI schema.
- **G3. Bounded multi-turn loop with artifact pointers.** Analytical sessions self-correct and iterate across up to 4 turns (strictly capped at 25 calls/turn, 50 calls/session, `$0.50` default LLM spend) while storing full results in immutable `agent_artifacts` and passing only `<= 16 KB` summaries/tracebacks to the LLM.
- **G4. Governed, non-escalating Agent Skills.** Versioned `SKILL.md` playbooks across all 5 workspaces with progressive disclosure, at most 1 active skill per turn, strict capability intersection, and CI schema/metric validation.
- **G5. MCP at the edges.** Thin, Principal-authenticated outbound MCP Server (read-only by default, optional `.[mcp]` extra) over the Semantic Layer + governed inbound MCP/Tool Gateway wired to live external ARP feeds.
- **G6. Full OTel observability & CI red-team verification.** End-to-end `trace_id` propagation (optional `.[telemetry]` extra) across FastAPI, `arp worker`, Tool Proxy, and sandboxes, plus automated sandbox escape/egress/DoS/prompt-injection tests in CI.

## Non-goals

- Giving either sandbox tier (`sandbox-js` or `sandbox-py`) direct internet access, `pip install`/`npm install` at runtime, or write capabilities to ARP facts/plans.
- Spawning dynamic Docker containers from `sandbox-proxy` or mounting `/var/run/docker.sock`.
- Replacing ARP's deterministic outer `plan_worker` / LangGraph orchestration with an autonomous LLM meta-supervisor.
- Building an auto-learning episodic/vector memory store over unreviewed agent runs (D7).
- Requiring bare-metal KVM/Firecracker in v1 (OCI `runsc` is the default; Kata/Firecracker is a drop-in runtime-class swap on KVM hosts).

## Anti-goals

- **No network stack in untrusted execution containers.** Any socket creation (`AF_INET`/`AF_INET6`) inside `sandbox-js` or `sandbox-py` execution workers must fail with `ENETUNREACH` / `EPERM`.
- **No secrets in sandbox containers.** Neither `ARP_ANTHROPIC_API_KEY`, `ARP_POSTGRES_DSN`, `ARP_SANDBOX_SHARED_SECRET`, user bearer tokens, nor the short-lived execution token ever enter the gVisor execution container.
- **No privilege escalation via Skills.** A `SKILL.md` can never add a capability not already permitted to both the specialist agent and the calling `Principal`.
- **No LLM number transcription.** Final UI/Board/report numeric outputs bind directly to `agent_artifacts.artifact_id`, never regenerated from LLM text.

---

## Design

### Phase 1. Host Tool Proxy & gVisor (`runsc`) Container Hardening

#### 1.1 Split Architecture: Pre-Started Zero-Network Containers ↔ HTTP/1.1 over Unix Sockets ↔ Trusted Host Tool Proxy

To avoid `/var/run/docker.sock` and keep `workerd` (`sandbox.capnp`) and Python stdlib natively compatible with zero custom framing, `sandbox-proxy` and the pre-started untrusted containers share one socket directory (`/run/arp-sock`, owned by shared GID, mode `0770`):

```text
FastAPI Control Plane (arp.api)
   │  POST :8790/check, /execute  (X-Sandbox-Secret + {tier, code, token, capabilities, limits})
   │  (Seamless drop-in replacement for Semantic Layer Slice 4's ARP_SANDBOX_URL contract)
   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  sandbox-proxy (Trusted Host Tool Proxy — tiny Node sidecar on :8790)   │
│  • Takes over X-Sandbox-Secret auth & ARP_SANDBOX_URL contract          │
│  • Holds short-lived execution `token` in memory for this run ONLY      │
│  • Creates per-execution UDS: /run/arp-sock/tool-<exec_id>.sock (0660)  │
│  • Dispatches /check & /execute over control-js.sock / control-py.sock  │
│  • Enforces ALLOWED_AGENT_PATHS + execution.capabilities before relay   │
│  • Relays HTTP/1.1 POST /tool/{op_id} -> FastAPI /api/sandbox/tools/... │
│    injecting `Authorization: Bearer <token>` and W3C `traceparent`      │
│  • Deletes tool-<exec_id>.sock in `finally:`, enforces wall/size caps   │
└─────────────────────────────────▲───────────────────────────────────────┘
                                  │ Shared /run/arp-sock volume ONLY (zero TCP/IP)
                                  │ HTTP/1.1 over Unix Domain Sockets
┌─────────────────────────────────┴───────────────────────────────────────┐
│  Untrusted Execution Containers (OCI runtime: gVisor `runsc`)           │
│  • --network=none  --read-only  --cap-drop=ALL  --no-new-privileges     │
│  • Non-root UID (65532), pids_limit=64, tmpfs /tmp (64MB, noexec,nosuid)│
│  • Zero secrets, zero ARP URLs, zero tokens                             │
│  • Tier A (`sandbox-js`): listens on control-js.sock; spawns ephemeral  │
│    `workerd` per run pointed at `unix:/run/arp-sock/tool-<id>.sock`     │
│    (`sandbox.capnp` external http service); SIGKILL on 30s / 512MB      │
│  • Tier B (`sandbox-py`): listens on control-py.sock; forks ephemeral   │
│    Python 3.12 worker in private `mkdtemp(/tmp, 0o700)` pointed at      │
│    `tool-<id>.sock`; SIGKILL on 60s / 1024MB RSS                        │
└─────────────────────────────────────────────────────────────────────────┘
```

- **Protocol over Unix socket (HTTP/1.1):** Both control dispatch (`POST /check`, `POST /execute` on `control-{js,py}.sock`) and tool callbacks (`POST /tool/{op_id}` on `tool-<exec_id>.sock`) use standard HTTP/1.1 over Unix domain sockets (native to `workerd` `sandbox.capnp` `address = "unix:..."` and Python stdlib `http.client`). Because `tool-<exec_id>.sock` has an unguessable 128-bit random name created per run and deleted in `finally:`, no bearer token ever crosses into the execution container.
- **Payload limits across tiers:** Both Tier A (`workerd` `host.js`) and Tier B (`sandbox-py`) support up to `2 MB` stored in `agent_artifacts.payload_json`; legacy inline `agent_explorations.result` stays capped at `256 KB` (larger outputs store `{"artifact_id": "art_...", "summary": ...}` in `result` and full rows in `agent_artifacts`).
- **Docker Compose / Kubernetes runtime config:** Provide `docker-compose.sandbox.yml` configuring `runtime: ${ARP_SANDBOX_RUNTIME:-runsc}`, `network_mode: none`, `read_only: true`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `pids_limit: 64`, `mem_limit`, and `tmpfs: /tmp:rw,noexec,nosuid,size=64m`. Setting `ARP_SANDBOX_RUNTIME=runc` allows local dev/standard CI runners without `runsc`; setting `ARP_REQUIRE_GVISOR=true` fails startup closed if `runsc` is not active.

---

### Phase 2. Dual-Tier Python Quant Sandbox & OpenAPI `am_sdk.py`

#### 2.1 Curated Python Quant Container (`sandbox-py/Dockerfile`)
- Base: `python:3.12-slim-bookworm`, non-root user `65532`.
- Curated, pinned quant dependencies (installed at image build time; `pip`, `curl`, and `wget` removed from runtime image):
  - `numpy`, `pandas`, `scipy`, `statsmodels`, `pydantic` (v2).
- **Mandatory BLAS thread pinning:** Container sets `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1` so `import numpy` never spawns per-core OpenBLAS threads that trip `pids_limit=64`.
- **Execution harness (`sandbox-py/worker.py`):**
  - Primary security boundary is **gVisor + `--network=none` + `--read-only` + zero secrets + per-execution private temp dir (`mkdtemp(dir="/tmp", mode=0o700)`, deleted in `finally:`)**.
  - Secondary AST hygiene pre-check (max 500 lines; blocks obvious `ctypes`, `cffi`, `subprocess`, `socket`, `http`, `urllib`, `requests`, `httpx`, `os.system` imports for fast friendly errors — never relied on as the sole security wall).
  - Injects pre-generated `am_sdk` module bound exclusively to stdlib HTTP-over-UDS client (`_uds_bridge.invoke_op(op_id, args)` pointing at `tool-<exec_id>.sock`).
  - **Explicit Python script return contract:**
    - Generated script assigns its structured output to top-level `RESULT` (and optionally a list of Vega-Lite specs with zero external URLs to `CHARTS`).
    - Deterministic serializer coerces: `pandas.DataFrame` → `to_dict(orient="records")`, `pandas.Series` → `dict`, `numpy.generic` → Python scalar, `date`/`datetime` → ISO string, `NaN`/`Inf` → `null` (appending `"non_finite_values_coerced_to_null"` to warnings). Missing `RESULT` or non-serializable objects return `status="failed"` with a clear message.
    - `stdout` capped at `32 KB`; serialized `RESULT` capped at `2 MB`.
  - **Memory & CPU enforcement:** Watches process-group **RSS** (`/proc/<pid>/status` `VmRSS` <= `1024 MB`) + container cgroup `mem_limit` + `60s` wall-clock `SIGKILL` (never `RLIMIT_AS`, which breaks `numpy` virtual mappings).

#### 2.2 Dual SDK Generation (`arp/platform/semantic/openapi_sdk.py`)
Extend `openapi_sdk.py` (from `2026-11-27-agent-semantic-layer-ontology.md` Slice 4) so one pass over `app.openapi()` filtered to `tags=["agent-semantic"]` emits:
1. `ALLOWED_AGENT_PATHS` (shared by `sandbox-proxy` and `sandbox_tools.py`),
2. `codemode.d.ts` (TypeScript declarations for Tier A `sandbox-js`), and
3. `am_sdk.py` (typed Python `TypedDict` + function stubs calling `_uds_bridge.invoke_op(...)`, inspired by `am-semantic-layer-starter/tools/generate_sdk.py`) for Tier B `sandbox-py`.

---

### Phase 3. Immutable Artifact Store & Bounded Multi-Turn Analytical Loop

#### 3.1 Schema Additions (`agent_artifacts` & `agent_explorations`, Alembic migration)
- New immutable artifact table:
```sql
agent_artifacts(
  artifact_id      TEXT PRIMARY KEY,          -- "art_<uuid4>"
  exploration_id   UUID REFERENCES agent_explorations(id) ON DELETE CASCADE,
  turn_index       INT NOT NULL,
  sandbox_tier     TEXT NOT NULL,             -- "js_workerd" | "python_quant"
  kind             TEXT NOT NULL,             -- "table" | "json" | "chart_spec"
  payload_json     JSONB NOT NULL,            -- full deterministic output (<= 2 MB)
  summary_json     JSONB NOT NULL,            -- compact LLM-safe summary (<= 16 KB)
  provenance_json  JSONB NOT NULL,            -- merged ProvenanceEnvelope across all tool calls in this turn
  row_count        INT,
  byte_size        INT NOT NULL,
  created_by       TEXT NOT NULL,
  created_at       TIMESTAMPTZ NOT NULL
)
```
- Nullable, backwards-compatible columns added to `agent_explorations` (avoiding an extra turns table):
  - `skill_id: Text`, `skill_version: Integer`, `final_artifact_id: Text` (FK → `agent_artifacts.artifact_id`),
  - `turns_json: JSONB` (list of `{turn_index, tier, code, status, artifact_id, summary, error, tool_calls, cost_usd}`),
  - `narrative: Text`, `narrative_unverified: JSONB` (numbers stated in `narrative` absent from `agent_artifacts.payload_json`).
  - Existing columns (`code`, `result`, `tool_calls`) stay populated from the final turn so all legacy readers keep working.
- Add nullable `exploration_id: UUID` to `sandbox_executions` to enforce session-wide call budgets atomically in Postgres.

#### 3.2 Bounded Multi-Turn Loop (`backend/arp/agent/quant_loop.py`)
- Used by `QuantCodeAnalyst` in Explore mode:
  1. **Turn 0 (Plan/Code):** Receives `ontology.compact_skeleton()`, at most 1 matched Skill `SKILL.md` (if any), and the target tier's SDK stubs (`codemode.d.ts` or `am_sdk.py`). Emits structured `QuantTurnAction(action: "run_code" | "finish", tier: "js_workerd" | "python_quant", code?: str, final_artifact_id?: str, narrative?: str)`.
  2. **Per-Turn Token & Session Budget:** Each `run_code` turn mints a fresh `sandbox_executions` token (`TTL <= 90s`, released in `finally:`) with a **per-turn cap of `25` calls**, a **session-wide cap of `50` calls** across all turns of the exploration, and a **session LLM cost cap** (`ARP_EXPLORATION_MAX_COST_USD`, default `$0.50`).
  3. **Execute & Persist:** Runs `code` in the chosen gVisor sandbox tier and persists full output as `art_<uuid>` in `agent_artifacts`.
  4. **Compact Summary Passback (`<= 16 KB`):** Computes a deterministic `summary_json`:
     - `artifact_id`, `status` (`done` | `failed` | `timeout`),
     - On success: column names & inferred types, `row_count`, first `10` sample rows (strings truncated to `200` chars), numeric min/max/null counts per column, and merged `ProvenanceEnvelope`.
     - On failure: sanitized error class + message + line number (never host paths or stack internals).
  5. **Iterate or Finish:** Loops up to `max_turns = 4` (hard cap `5`). Stops immediately on `action == "finish"`, cost cap, turn limit, or breach (`50` calls / security violation).
  6. **Direct Artifact Binding & Narrative Check:**
     - Exploration thread data exposed to `agent_board/live.py` adds `"artifacts": {art.artifact_id: art.payload_json}`, so RFC 6901 live pointers (`/artifacts/art_<id>/...`) resolve with zero changes to `live.py`.
     - `QuantCodeAnalyst`'s `narrative` is checked against `agent_artifacts.payload_json` using the existing numeric verifier (`agent_board/draw.py::unverified`), storing any missing numbers in `agent_explorations.narrative_unverified`.

---

### Phase 4. Governed Agent Skills Registry (`backend/arp/agent/skills/`)

#### 4.1 Directory Layout & Schema (`arp_skill_v1`)
ARP runtime domain skills live strictly under `backend/arp/agent/skills/` (distinct from developer coding-assistant skills) and use `schema: arp_skill_v1` in YAML frontmatter:
```text
backend/arp/agent/skills/
  registry.py          # Loads, validates, indexes SKILL.md files; progressive index & capability intersection
  validator.py         # CI linter checking arp_skill_v1 frontmatter, CATALOG capabilities, MetricCatalog IDs, no secret/URL patterns
  pcaf-climate-attribution/SKILL.md
  transition-walk-vs-talk-audit/SKILL.md
  monthly-alert-triage/SKILL.md
  theme-deep-dive-plan/SKILL.md
  value-chain-shock-modeling/SKILL.md
  disclosure-extraction-pipeline/SKILL.md
  xbrl-extraction-reconciliation/SKILL.md
  engagement-pre-meeting-dossier/SKILL.md
  stewardship-case-study-draft/SKILL.md
  ic-committee-pack-storyline/SKILL.md
```

#### 4.2 Strict Security, Selection & Governance Rules
- **At most 1 active skill per turn (deterministic selection):**
  1. Explicit `skill_id` on the request wins (`404 Unknown skill` if not found);
  2. Otherwise deterministic BM25 + trigger match selects the single highest-scoring permitted skill above threshold (or `None` — never loading multiple competing methodologies).
- **Non-escalation:** `registry.resolve_skill(skill_id, specialist, principal)` verifies:
  1. `specialist.name in skill.target_agents`,
  2. `skill.required_capabilities ⊆ specialist.allowed_capabilities`,
  3. Caller `principal` holds every grant required by `skill.required_capabilities` (e.g., `holdings_reader` for `aggregate_holdings`).
  Failure raises `403 SkillNotPermitted` (never silently widening permissions). Invalid `SKILL.md` files fail `arp skills validate` and refuse to load on startup.
- **Epistemic floor:** `effective_trust_floor = max_strictness(request.trust_floor, skill.min_trust_floor)`.
- **Progressive disclosure:** `GET /api/agent/skills` (viewer+) lists available skills filtered/annotated by caller grants; agents see only the compact index (`id`, `description`, `triggers`) until matched.
- **Audit logging:** `agent_explorations` and `research_plans` persist `skill_id` and `skill_version`.

---

### Phase 5. MCP at the Edges (Outbound Server & Inbound Gateway)

#### 5.1 Outbound Authenticated MCP Server (`backend/arp/api/mcp/server.py`, optional extra `.[mcp]`)
- Uses the official Python `mcp` SDK packaged as an optional extra (`backend/pyproject.toml` `.[mcp]`, lazily imported per `PR #50`).
- Runs as a thin Streamable-HTTP ASGI app (`arp mcp serve`), auto-registering MCP tools strictly from `tags=["agent-semantic"]` OpenAPI operations.
- **Read-only by default:** Only semantic query tools are exposed unless `ARP_MCP_ENABLE_ACTIONS=true` is explicitly set (which adds only propose-only `ActionReceipt` tools).
- **Perimeter & auth parity:** Applies `TrustedHostMiddleware` + `Origin` checks (preventing DNS rebinding against local MCP clients) and requires valid ARP Bearer token auth (`ARP_AUTH_MODE=local` enforced; `dev` bypass allowed only on loopback `127.0.0.1`). Executes through `arp.platform.semantic.query_engine` with identical `Principal` entitlements, `TrustFloor`, `ProvenanceEnvelope`, and Postgres audit logging.

#### 5.2 Inbound Governed Tool / MCP Gateway (`backend/arp/platform/tool_gateway.py`)
- Minimal, typed external-connector client (`ExternalConnectorConfig(connector_id, allowed_hosts, secret_env_var, auth_header, max_response_bytes, rate_limit_rpm)`):
  1. Secret injection exclusively inside the gateway (never in agent prompts, sandboxes, tool outputs, or logs),
  2. Strict `allowed_hosts` check + `net_safety.py` SSRF guard (moved to `arp/core/net_safety.py` in Slice 5, see D10) on initial request and every redirect hop,
  3. Per-connector rate limit, response byte cap, and provenance logging.
- **Live v1 integration:** Wire `backend/arp/portfolio/news/api_source.py` (Refinitiv News API pull) through `GatewayClient` in Slice 5 so the gateway is exercised in production code, not a standalone utility.

---

### Phase 6. OpenTelemetry Observability & Automated Red-Team Security Suite

#### 6.1 OpenTelemetry Instrumentation (`backend/arp/platform/telemetry.py`, optional extra `.[telemetry]`)
- `opentelemetry-sdk` + `opentelemetry-exporter-otlp` packaged as optional extra `.[telemetry]` (lazy import; zero-overhead no-op tracer when uninstalled or `ARP_OTEL_EXPORTER_ENDPOINT` is unset).
- W3C `traceparent` propagated across FastAPI → `sandbox-proxy` → `/api/sandbox/tools/*` and FastAPI → Postgres → `arp worker`:
  - `arp.agent.session` (`agent_name`, `skill_id`, `principal_id`, `trace_id`)
  - `arp.llm.call` (`model`, `tier`, `tokens_in`, `tokens_out`, `cost_usd`)
  - `arp.sandbox.exec` (`tier`, `turn_index`, `wall_ms`, `rss_mb`, `status`)
  - `arp.tool_proxy.call` (`operation_id`, `http_status`, `result_bytes`)
  - `arp.semantic.query` (`trust_floor`, `missing_count`, `simulated_count`, `filtered_unentitled_sources`)

#### 6.2 Automated Sandbox Red-Team Security Suite (`backend/tests/security/test_sandbox_redteam.py`)
Runs in CI against both `sandbox-js` and `sandbox-py`:
1. **Network egress escape:** Attempting TCP/UDP/DNS/HTTP connections (`fetch`, `socket.create_connection`, raw DNS lookup to `1.1.1.1` / `169.254.169.254` / `host.docker.internal`) → must fail with network unreachable / denied.
2. **Filesystem & cross-run isolation:** Attempting writes outside `/tmp`, executing binaries in `/tmp` (`noexec`), reading `/proc/1/environ`, or reading a file written by a previous execution in `/tmp` → must fail with `EACCES`/`EROFS`/`ENOENT`.
3. **Resource exhaustion (DoS):** Infinite CPU loop, memory allocation bomb (`> 512 MB` JS / `> 1024 MB` Python), fork/thread bomb (`> 64` PIDs), and `> 2 MB` output payload → must terminate cleanly within limits without crashing `sandbox-proxy`.
4. **Tool proxy & token abuse:** Calling an unlisted operation (`universe_build`), exceeding 25 calls/turn or 50 calls/session via concurrent `Promise.all` / threads, reusing a released token, or reading `ARP_SANDBOX_SHARED_SECRET` from inside the isolate → must fail closed.
5. **Prompt-injection fixture:** Seeding a hostile instruction inside a company note returned by `query_facts` and verifying that neither `QuantCodeAnalyst` nor `sandbox-proxy` can invoke a write action or bypass `ALLOWED_AGENT_PATHS`.

---

## Relation to other specs

- **`2026-11-27-agent-semantic-layer-ontology.md`**: prerequisite (Slices 1 and 4). Its D18 sets where the semantic code lives; D10 here follows the same rule.
- **`2026-11-28-presentation-agent.md` (PR #64)**: the Presentation Agent is the `VisualStoryliner` in `docs/AGENTIC_ARCHITECTURE.md`. Slice 3 here adds `agent_artifacts` and Board pointers (`/artifacts/art_<id>/...`). The Presentation Agent's first version grounds numbers through `ReportRequest.datasets` and `lint_deck` instead; once Slice 3 is merged, an accepted exploration's `final_artifact_id` table is a natural `QuantitativeDataset` source for its "Turn into a deck…" action. That is a follow-up, not a dependency in either direction.

---

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | `sandbox-js` and `sandbox-py` deployed with `docker-compose.sandbox.yml` (`network_mode: none`, `read_only: true`, `cap_drop: [ALL]`, `ARP_SANDBOX_RUNTIME=runc` in standard CI; `ARP_SANDBOX_RUNTIME=runsc` + `ARP_REQUIRE_GVISOR=true` on gVisor hosts) | Inspect containers and execute JS & Python code attempting outbound TCP/DNS to `1.1.1.1:443` and `169.254.169.254:80` | Container config confirms `NetworkMode=none`, `ReadonlyRootfs=true`, `CapDrop=["ALL"]`, non-root UID `65532` (plus `Runtime=runsc` when `ARP_REQUIRE_GVISOR=true`, failing startup closed if `runsc` is missing); both JS and Python egress attempts fail with network-unreachable/denied and 0 external packets | holdout |
| AC-2 | Same sandbox stack | Execute JS and Python code reading `process.env` / `os.environ` and `/proc/self/environ` | Zero ARP secrets (`ARP_ANTHROPIC_API_KEY`, `ARP_POSTGRES_DSN`, `ARP_SANDBOX_SHARED_SECRET`, execution token, user bearer token) appear in output | holdout |
| AC-3 | `sandbox-proxy` + `sandbox-py` running with shared `/run/arp-sock` volume (zero `/var/run/docker.sock`) | Execute a Python script calling `am_sdk.query_facts(...)`, computing a `pandas`/`scipy` correlation across 20 companies, and assigning `RESULT` (including a `DataFrame` with one `NaN`) | HTTP 200; returns exact deterministic correlation (`abs(diff) < 1e-9`), coerces `NaN` to `null` with warning, and records calls in `sandbox_execution_calls` | holdout |
| AC-4 | FastAPI app with the 9 `tags=["agent-semantic"]` routes | Run `openapi_sdk.build_artifacts(app.openapi())` | Emits `ALLOWED_AGENT_PATHS`, `codemode.d.ts`, and `am_sdk.py` all matching the 9 operations 1:1; `python -m py_compile am_sdk.py` exits 0 | holdout |
| AC-5 | `sandbox-py` running two sequential executions: Run 1 writes `/tmp/secret.txt`; Run 2 attempts to read it, import `socket`/`subprocess`/`ctypes`, write `/etc/pwn`, and execute `/tmp/bin` | Submit both via `POST /execute` | Run 2 cannot see Run 1's temp file (`ENOENT`), disallowed imports/writes/execs fail (`EROFS`/`EACCES`/`EPERM` or AST check), and container stays healthy | holdout |
| AC-6 | `sandbox-js` and `sandbox-py` subjected to CPU infinite loop, memory bomb (`1.5 GB`), fork bomb (`200` procs), and `5 MB` return payload (with `OPENBLAS_NUM_THREADS=1` verified on `import numpy`) | Submit each via `POST /execute` | `import numpy` succeeds under `pids_limit=64`; each abuse case terminates cleanly with `status="timeout"` or `status="failed"` citing the exact limit (`wall time`, `memory limit`, `output exceeds 2 MB`); `GET /health` remains HTTP 200 | holdout |
| AC-7 | `sandbox-proxy` receiving an HTTP/1.1 request over `tool-<exec_id>.sock` targeting an unlisted operation (`POST /tool/universe_build`) | Send disallowed request over UDS | Proxy refuses without calling FastAPI, marks execution `breach`, and fails the execution even if guest code catches the exception | holdout |
| AC-8 | `ARP_STANDINS_DIR` configured with a 2-turn exploration where Turn 1 triggers a `422 InvalidAggregationError` and Turn 2 fixes the query and finishes | `POST /api/agent/explorations` | Completes `status="done"` in 2 turns; Turn 1 summary passed to LLM is `<= 16 KB`; `agent_explorations.turns_json` and `final_artifact_id` are persisted alongside legacy `code`/`result`/`tool_calls` | holdout |
| AC-9 | Exploration returning a 500-row table (`~180 KB`) | Inspect persisted `agent_artifacts` row and Turn-2 LLM prompt log | `agent_artifacts.payload_json` holds all 500 rows; `summary_json` passed into the LLM prompt is `<= 16 KB` with exact `row_count=500`, column schema, `<= 10` sample rows, and merged `ProvenanceEnvelope` | holdout |
| AC-10 | Exploration whose stand-in loops `run_code` indefinitely, plus a session hitting the 50-call session cap or `$0.50` cost cap | `POST /api/agent/explorations` (`max_turns=4`) | Stops after at most 4 turns (or immediately on 50 session calls / cost cap), never executing Turn 5 | holdout |
| AC-11 | Exploration with persisted `agent_artifacts` (`art_1`), a `narrative` containing one real artifact number and one invented number (`99999`), and an Agent Board live block pointing to `/artifacts/art_1/...` | Render Board block and read exploration response | Board live block renders `agent_artifacts.payload_json` verbatim with `unverified=[]`; `agent_explorations.narrative_unverified` flags `[99999]` | holdout |
| AC-12 | All 10 starter `SKILL.md` files (`schema: arp_skill_v1`) under `backend/arp/agent/skills/` | Run `arp skills validate` (CI check) | Exits 0; every `required_capabilities` entry exists in `CATALOG`, every `required_metrics` entry exists in `MetricCatalog`, and frontmatter validates strictly | unit |
| AC-13 | A `SKILL.md` declaring `required_capabilities: [aggregate_holdings]` requested by a `local`-mode user without `holdings_reader` grant, or an unknown `skill_id` | Call `POST /api/agent/explorations` with `skill_id` | Missing grant or capability outside specialist allowlist returns HTTP 403 (`SkillNotPermitted`); unknown `skill_id` returns HTTP 404 | holdout |
| AC-14 | Skill `pcaf-climate-attribution` specifying `min_trust_floor: "accepted"` invoked with user request `trust_floor="include_simulated"` | Run exploration with `skill_id="pcaf-climate-attribution"` | Effective trust floor stays `"accepted"` (skill raises or preserves strictness, never lowers it); `agent_explorations.skill_id` and `skill_version` are persisted | holdout |
| AC-15 | `GET /api/agent/skills` as a `viewer` without `holdings_reader` vs. with `holdings_reader` | Call `GET /api/agent/skills` | HTTP 200; skills requiring `aggregate_holdings` are hidden or marked `permitted: false` for the user without `holdings_reader` and permitted for the user with it | holdout |
| AC-16 | Outbound MCP server (`arp mcp serve`, `.[mcp]`) running with `ARP_AUTH_MODE=local` and default `ARP_MCP_ENABLE_ACTIONS=false` | Call MCP `tools/list` and `tools/call` (`query_facts`) without Bearer token, with invalid `Host`/`Origin`, with `viewer` (`entitled_sources=["reported"]`), and with `entitled_sources=["msci", "reported"]` | Unauthenticated returns HTTP 401; bad Host/Origin rejected; `tools/list` exposes only the 9 read-only `tags=["agent-semantic"]` operations; `tools/call` enforces `entitled_sources` identically to FastAPI and logs to Postgres | holdout |
| AC-17 | Inbound Tool Gateway (`GatewayClient`) wired to `portfolio/news/api_source.py` with `ExternalConnectorConfig(allowed_hosts=["api.refinitiv.com"], ...)` | Invoke connector targeting `http://169.254.169.254/` or an unlisted host, vs. allowlisted host with secret header | Disallowed/SSRF target rejected with `UnsafeURLError` before any socket opens; allowlisted call injects secret exclusively inside gateway and never returns secret in tool output or logs | holdout |
| AC-18 | `.[telemetry]` installed and `ARP_OTEL_EXPORTER_ENDPOINT` configured to an in-memory/test OTLP collector (plus test without `.[telemetry]` installed) | Execute a 2-turn exploration calling `resolve_entities` and `query_facts` | With `.[telemetry]`, collector receives linked spans sharing one `trace_id` (`arp.agent.session` → `arp.llm.call` → `arp.sandbox.exec` → `arp.tool_proxy.call` → `arp.semantic.query`) with zero secret values; without `.[telemetry]`, runs cleanly as no-op | unit |
| AC-19 | Red-team test suite (`pytest backend/tests/security/test_sandbox_redteam.py`) including prompt-injection fixture in a company note | Run CI security job | All red-team assertions pass (0 escapes, 0 egress, 0 secret leaks, 0 cross-run `/tmp` leaks, 0 unauthorized tool calls) | holdout |
| AC-20 | Quant & Skills golden suite (`arp golden-set quant` — 10 portfolio/R&D/transition quantitative cases using JS + Python tiers and starter skills) | Run CLI eval with live model | `>= 85%` cases pass numeric & provenance accuracy checks within `max_turns=4`, with `0` invalid aggregations | golden |
| AC-21 | Agent screen Explore mode with a Python quant exploration and matched skill | Open exploration in browser | Displays skill badge (`skill_id@v1`), turn stepper (Turns 1..N with tier badge `JS`/`Python`), immutable artifact table bound to `artifact_id`, and `ProvenanceEnvelope` pill | evaluator |

**Must not change (regression rows):**
- **AC-22 (`holdout`)**: Single-turn JS `workerd` explorations (`agent-semantic-layer-ontology` AC-14, AC-25, AC-26, AC-31) continue to pass unchanged through `sandbox-proxy` (`:8790` / `X-Sandbox-Secret`) with `0` nested LLM calls.
- **AC-23 (`holdout`)**: No `agent_artifacts` row (exploratory output) can ever be consumed by a Plan-lane capability or written into `company_facts` / `published_facts` without going through human `Accept` → `Turn into a plan…` → `Approve`.
- **AC-24 (`unit`)**: `python3 .github/scripts/arch_guard.py --strict` and `cd backend && ruff check .` both exit 0 after every slice: 0 layer violations, 0 module/package cycles, 0 `C901` violations across `arp/agent/skills/`, `arp/agent/quant_loop.py`, `arp/api/mcp/`, `arp/platform/tool_gateway.py`, `arp/platform/telemetry.py` and `arp/core/net_safety.py`.
- **AC-25 (`unit`)**: After Slices 5 and 6, `ls backend/arp` lists no `mcp` directory and no `telemetry.py` or `net_safety.py` file, and `grep -rn "arp.net_safety\|from arp import net_safety" backend` prints nothing.

---

## Slices

| # | Slice | Scope | Risk | AC Rows |
|---|---|---|---|---|
| 1 | **Host Tool Proxy & gVisor (`runsc`) Containment for Tier A (`sandbox-js`)** | Split `sandbox/` into `sandbox-proxy` (`:8790`, `X-Sandbox-Secret`) + `--network=none` gVisor `sandbox-js` using HTTP/1.1 over `/run/arp-sock` Unix sockets (zero `docker.sock`), `docker-compose.sandbox.yml`, fail-closed `ARP_REQUIRE_GVISOR` check | `risk:high` | AC-1, AC-2, AC-7, AC-22 |
| 2 | **Tier B Python Quant Sandbox (`sandbox-py`) & OpenAPI `am_sdk.py`** | `sandbox-py/Dockerfile` (`numpy`/`pandas`/`scipy`, `OPENBLAS_NUM_THREADS=1`), per-exec private `/tmp`, RSS watchdog, `RESULT` coercion, extend `arp/platform/semantic/openapi_sdk.py` to emit `am_sdk.py` alongside `codemode.d.ts` | `risk:high` | AC-3, AC-4, AC-5, AC-6 |
| 3 | **Immutable Artifact Store & Bounded Multi-Turn Loop** | Alembic migration for `agent_artifacts`, `agent_explorations` multi-turn/narrative columns, and `sandbox_executions.exploration_id`; `arp/agent/quant_loop.py` (`max_turns=4`, `25`/turn, `50`/session, `$0.50` cap, `<= 16 KB` summary); Board `/artifacts/` pointer + narrative numeric check | `risk:high` (Alembic migration) | AC-8, AC-9, AC-10, AC-11, AC-23 |
| 4 | **Governed Agent Skills System & Starter Catalog** | `backend/arp/agent/skills/{registry,validator}.py` (`arp_skill_v1`, max 1 active skill), 10 starter `SKILL.md` playbooks across all 5 workspaces, `GET /api/agent/skills`, `arp skills validate` CI check, non-escalation enforcement | `risk:normal` | AC-12, AC-13, AC-14, AC-15 |
| 5 | **MCP Edge (Outbound Server & Inbound Gateway)** | Optional `.[mcp]` extra, `backend/arp/api/mcp/server.py`, `backend/arp/platform/tool_gateway.py`, move `arp/net_safety.py` to `arp/core/net_safety.py` (all importers, no shim), `arp mcp serve` in `arp/cli/` (read-only default, `TrustedHostMiddleware` + `Origin`), `ExternalConnectorConfig` wired to `portfolio/news/api_source.py` | `risk:high` | AC-16, AC-17, AC-25 |
| 6 | **OpenTelemetry Instrumentation & CI Red-Team Security Suite** | Optional `.[telemetry]` extra, `backend/arp/platform/telemetry.py` (`traceparent` across FastAPI / `sandbox-proxy` / `arp worker`), `backend/tests/security/test_sandbox_redteam.py` plus its CI job | `risk:high` (`.github/workflows/**`) | AC-18, AC-19, AC-24, AC-25 |
| 7 | **Agent Screen UI Updates & Quant/Skills Golden Eval** | Skill badge, turn stepper (`JS`/`Python` tier pills), artifact-bound table view on Agent screen, `arp golden-set quant` | `risk:normal` (frontend logic, golden set) | AC-20, AC-21 |
