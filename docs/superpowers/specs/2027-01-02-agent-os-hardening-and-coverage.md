# Spec: Agent OS Hardening, Realtime Comms, Kinetic Actions & 3-Tier Generative UI

Status: **Approved by owner** (2027-01-02, local implementation branch `feat/palantir-agent-hardening-os` off `main` `17a9814`).

## Purpose

Harden ARP v2's agentic layer toward a Palantir AIP/Foundry-grade institutional operating system while keeping ARP v2's existing single-host Docker + Deno/Pyodide deployment, Postgres-first modular monolith (`arch_guard.py --strict`), and `DESIGN.md` visual rules (Marine Dark / Schneeweiß Light, amber strictly for "needs a person").

## Owner Decisions

1. **Deployment:** Keep existing single-host Docker + Deno/Pyodide (and Linux seccomp Node fallback); harden container flags, fail-closed shared secret, and audit retention rather than introducing gVisor/Kubernetes.
2. **Execution Ergonomics (1-Click / 2-Click):**
   - `low`-risk actions execute in **1 click** inline from the chat card (`Confirm & Run`), still recording an immutable `ActionReceipt`.
   - `medium`- and `high`-risk actions and plans execute in **2 clicks** inline (`Inspect` to review structured diff/scope/cost -> `Confirm & Run`, verified server-side via `preview_hash`). Optional four-eyes Inbox enforcement remains available via config (`plan_require_four_eyes`) and hard MNPI blocks.
3. **Priority Coverage (Wave 1):** Theme Lab (`rd_lab`), Argus, RFP, and Reports (Standard Reports, Present & Deliverable Exports), followed by Transition and StewardIQ parity.
4. **Generative UI:** All 3 tiers — Tier 1 declarative interactive `UiBlock`s (sortable/filterable tables, Vega-Lite charts, inline Mermaid, entity cards), Tier 2 declarative `interactive_lens` controls (sliders/toggles/filters with deterministic recompute), and Tier 3 Marine/Schneeweiß-themed `MiniApp v2` in an expandable Split-Canvas.

## Architecture & Scope

### 1. Security, Sandbox, Audit & Performance Hardening
- **Fail-closed MNPI & Information Barriers:** `propose_action` rejects issuer-scoped actions when `company_id` is restricted or unresolvable (`strict` UUID/ref check). `Principal.wall_id` filters semantic fact/company reads when wall metadata is present and reports filtered counts in `ProvenanceEnvelope`.
- **Inspection-hash 2-click gate:** `GET /api/plans/{plan_id}` returns `preview_hash`; `POST /api/plans/{plan_id}/approve` accepts optional `preview_hash` (required when `strict_inspect=true`) and enforces optional `plan_require_four_eyes`.
- **Immutable sandbox audit ledger:** `sandbox.mint_token()` no longer deletes `sandbox_executions` audit rows by default (`ARP_SANDBOX_PRUNE_ENABLED=false`).
- **Container & secret hardening:** `docker-compose.yml` sandbox service sets `read_only: true`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `pids_limit: 128`, `mem_limit: 3g`, `tmpfs`, and forwards `ARP_SANDBOX_SHARED_SECRET`. `sandbox/server.mjs` fails closed when `ARP_SANDBOX_REQUIRE_SECRET=1` or `NODE_ENV=production` without a secret.
- **Universal audit chaining & prompt-injection isolation:** `audit_chain.keep()` runs on all completed agent routes (`read`, `code`, `plan`, `act`, `documents`, `edit`, `present`) and surfaces failures cleanly; raw filing excerpts in `loop.py` are wrapped in explicit `UNTRUSTED_DOCUMENT_DATA` delimiters.
- **Hot-path performance & OTel:** SQL-pushed `ILIKE` filtering in `data_hub/semantic/resolver.py`, SQL-pushed company filtering in `stewardiq/semantic.py::votes()`, cached `MetricCatalog` with invalidation, and expanded `telemetry.span()` coverage.

### 2. Unified Realtime Event Bus & Streaming
- **Alembic revision `0059_agent_turn_events.py`:** Idempotent table `agent_turn_events` (`event_id`, `thread_id`, `turn_id`, `seq`, `event_type`, `payload_json`, `created_at`) + `arp_count_changes('agent_turn_events')`.
- **Event publishing (`arp/agent/turn_events.py`):** Persists ordered events and notifies via Postgres `pg_notify('arp_turn_events', ...)`.
- **Endpoints:**
  - `GET /api/agent/turns/{turn_id}/events` — SSE stream with `Last-Event-ID` replay and live updates.
  - `GET /api/events/stream` — unified user notification SSE stream for turn/action/gate updates.
  - `POST /api/agent/turns/stream` — emits immediate `turn.created` with `turn_id`, real LLM token deltas when available, live `code.executed` / `step.progress` events from worker jobs, and `ui.block` events.

### 3. Kinetic Actions, Universal Job Launcher & Wave-1 Coverage
- **Action Registry (`arp/platform/semantic/action_registry.py`):** Declarative `ActionDefinition`s with `preview` (`ActionDiff` + `preview_hash`) and `execute` hooks; REST routes `GET /api/semantic/actions/catalog`, `POST /api/semantic/actions/preview`, `POST /api/semantic/actions/execute`.
- **Wave-1 Capabilities (Theme Lab, Argus, RFP, Reports):**
  - Read primitives: `query_theme_lab`, `query_argus_workspace`, `query_rfp`, `query_reports_catalog`, plus `discover_capabilities` (progressive BM25/keyword capability discovery) and `list_available_jobs`.
  - Wire `theme_revenue_share` and `theme_indirect_exposure` in `query_engine.py`.
  - Full read parity: promote `query_transition_plan`, `read_annual_report`, `list_filings`, and Wave-1 reads into shared discovery and Presentation Agent `gather.py`.
  - Real domain actions & job triggers for Theme Lab, Argus, RFP, and Reports (including triggering Standard Reports and Presentations directly from chat) plus real domain persistence upgrades for existing `ActionKind` executors.
- **Skills v2:** Extended frontmatter (`min_trust_floor`, `required_metrics`, `target_agents`, `output_contract`) with runtime `min_trust_floor` enforcement.

### 4. 3-Tier Generative UI, Universal Export & MCP v2
- **Universal Export (`agent_export.py` & `agent_board.py`):**
  - Turn export supports 8 formats: `docx`, `xlsx`, `pptx`, `pdf`, `md`, `html`, `csv`, `json`.
  - `AgentBoard` supports `chat` threads (`THREAD_KINDS = ("plan", "exploration", "chat")`) and exports boards via `POST /api/agent/boards/{thread_kind}/{thread_id}/export/{fmt}`.
  - `POST /api/agent/presentations` accepts `turn`, `thread`, and `board` sources.
  - `miniapp_html.py` injects Marine Dark / Schneeweiß Light `DESIGN.md` CSS tokens.
- **MCP v2 (`api/routers/mcp.py`):** Adds `resources/list`, `resources/read` (`arp://ontology`, `arp://metrics`, `arp://capabilities`), `prompts/list`, and `prompts/get` (Skills playbooks).
- **Unified Agent OS Frontend:**
  - Fix `DESIGN.md` regressions (`askTab.css` dark tokens & >=13px typography, `MiniAppFrame` theming, `AskTab.tsx` `Select`, `agentPage.css` tokens & curved branch).
  - Add `UiBlockRenderer.tsx` (Tier 1 interactive `DataGridBlock`, `KpiGridBlock`, `VegaChartBlock`, `MermaidBlock`; Tier 2 `InteractiveLensBlock` with live scenario sliders/toggles; Tier 3 themed `MiniAppFrame`).
  - Add `ActionInspectCard.tsx` (1-click `low`, 2-click `Inspect -> Confirm & Run` for `medium`/`high`), `ProvenanceBar.tsx`, expandable Split-Canvas with `Board` enabled for chats, side-by-side Evidence/Audit/Actions tabs, 8-format `ExportMenu.tsx`, and multi-entity `@` mentions.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | A restricted company `C` (MNPI) or unresolvable company ref on an issuer-scoped `ActionProposal` | `POST /api/semantic/actions` or `propose_action` is called | Returns HTTP 403 / `ActionForbiddenError`; no row is written to `ontology_action_logs` | unit |
| AC-2 | A `low`-risk vs `medium`/`high`-risk registered `ActionDefinition` | Caller calls `POST /api/semantic/actions/preview` then `POST /api/semantic/actions/execute` | `low` executes in 1 click without prior hash; `medium`/`high` rejects missing/mismatched `preview_hash` with HTTP 409 and executes with matching hash, returning an `ActionReceipt` with `status == "EXECUTED"` | unit |
| AC-3 | `ARP_SANDBOX_PRUNE_ENABLED` unset (default) | `sandbox.mint_token()` is called repeatedly after releasing prior tokens | Prior `sandbox_executions` rows remain in Postgres (count does not decrease) | unit |
| AC-4 | `sandbox/server.mjs` with `ARP_SANDBOX_REQUIRE_SECRET=1` and empty `ARP_SANDBOX_SHARED_SECRET` | `secretMatches("anything", "")` is evaluated or server boots | `secretMatches` returns `false`; server refuses to accept unauthenticated requests | unit |
| AC-5 | A Postgres database with companies, securities, and vote meetings | `resolve_entities` and `query_votes` run with specific company filters | Both return identical canonical hits via SQL-filtered queries without full-table Python scans | unit |
| AC-6 | An agent turn runs inline or as a job | Client subscribes to `GET /api/agent/turns/{turn_id}/events` with `Last-Event-ID` | Stored events after `Last-Event-ID` replay in strict `seq` order followed by live events and `turn.completed` | unit |
| AC-7 | `POST /api/agent/turns/export/{fmt}` for `fmt` in `md, html, csv, json, docx, xlsx, pptx, pdf` | Called with a valid `TurnExportRequest` | Returns HTTP 200 with matching `Content-Type` and non-empty body; blocked disclosure phrases return HTTP 422 | unit |
| AC-8 | A `chat` thread exists in `agent_turns` | Client calls `GET /api/agent/boards/chat/{thread_id}`, adds a block, and calls `POST /api/agent/boards/chat/{thread_id}/export/md` | Board is created/returned with HTTP 200/201 and exports valid Markdown containing block titles and content | unit |
| AC-9 | Registered Wave-1 capabilities (`query_theme_lab`, `query_argus_workspace`, `query_rfp`, `query_reports_catalog`, `discover_capabilities`, `list_available_jobs`) | `GET /api/capabilities` and `discover_capabilities` are called | All Wave-1 capabilities appear in catalog, are discoverable by keyword, and respect `Principal` entitlements | unit |
| AC-10 | `POST /api/mcp` with `resources/list`, `resources/read`, `prompts/list`, `prompts/get` | Authenticated client invokes each JSON-RPC 2.0 method | Returns ARP ontology/metrics/capabilities resources and curated `SKILL.md` prompts with HTTP 200 | unit |
| AC-11 | Frontend Agent UI renders a turn with `ui_blocks` (Tier 1 grid/chart, Tier 2 `interactive_lens`, Tier 3 `miniapp`), `ActionInspectCard`, and `ProvenanceBar` | User adjusts an `interactive_lens` slider, clicks 2-click `Inspect -> Confirm & Run`, and opens Export menu | Recalculated values update live in DOM, action transitions through inspect->executed, Export menu offers all 8 formats, and `npm run lint && npx tsc -b && npm test` pass with 0 errors | unit |
| AC-12 | Existing `arch_guard.py --strict`, `ruff check .`, existing semantic/agent/mcp/plan tests | Run after all changes | Zero new layer violations, zero cycles, zero ruff errors, zero weakened/broken existing tests | unit |

Must not change: existing `POST /api/semantic/actions` + `approve`/`reject` four-eyes workflow (AC-1 preserves existing behavior), existing `GET /api/agent/boards/plan/*` and `exploration/*` contracts, existing `POST /api/agent/turns/stream` `status`/`read`/`delta`/`done` SSE compatibility, existing `POST /api/mcp` `tools/list` & `tools/call` contracts.
