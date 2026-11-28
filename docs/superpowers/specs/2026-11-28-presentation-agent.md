# Presentation Agent: conversational house-deck authoring on the Agent screen

Slug: presentation-agent

Risk: this spec PR is `risk:low`. The build is size L, delivered as 5 slices (see `## Slices`); each slice names its own risk label.

Status: **Draft for owner review** (28 Nov 2026). Created from a `/grill-me` design session; decisions D1–D8 await owner sign-off before implementation begins.

Source: `/grill-me` session (28 Nov 2026). The owner asked for an in-app Presentation Agent built exclusively on top of ARP's house-deck presentation architecture (`backend/arp/reporting/`). Builds on approved specs `2026-11-21-agent-panel-code-mode` (the Agent screen, stage, inbox, and Plan/Explore lanes), `2026-11-22-agent-board` (the Board tab and shared Vega/Mermaid drawing rules), and `2026-11-15-deck-design-system-design` / `2026-11-18-house-deck-*` (typed `Visual` component slides, Vega-Lite charts, Mermaid flowcharts, and image slides).

## Decisions for the owner

Approving this spec accepts D1–D8 as recommended. Each decision maps to acceptance rows below.

| # | Decision | Recommended | If not |
|---|---|---|---|
| D1 | **Home on the existing Agent screen.** Presentation authoring is a new `Present` mode and `presentation` thread kind on [`Agent.tsx`](../../frontend/src/pages/Agent.tsx) (alongside `Ask`, `Plan`, `Explore`, `Refine`), showing the storyline and live house deck on the right-hand stage. | Yes (AC-1, AC-2, AC-22) | A separate top-level Presentation Agent page outside `Agent.tsx`, splitting history and inbox across two screens. |
| D2 | **Orchestrate `ReportingService` as the single rendering core.** Every Presentation Agent thread owns one `report_id` in `ReportingStore` (`output_format = house_deck`) and runs `draft_storyline` → human approval → `build_house_deck` → `render_house_outputs`, keeping 100% compatibility with `ReportBuilder.tsx`, `output.pdf`, `output.pptx`, and `rerun`. | Yes (AC-3, AC-8, AC-12) | A free-form ReAct loop constructing `Deck` JSON slide-by-slide from scratch, duplicating `fill_slide`, `fit_ladder`, `layout_flows`, and `visual_qa`. |
| D3 | **Grounded data assembly only; no silent heavy runs.** The agent pulls from completed ARP runs (`RunRef`), read-only capabilities (`portfolio_exposure`, `transition_plan`, `smart_search` — materialized as `QuantitativeDataset`s / notes on `ReportRequest` before planning), thread artifacts (`Ask`, accepted `Exploration`, `AgentBoard` blocks), and user uploads (CSV/XLSX/notes/images). It never triggers new `Plan`-lane runs (`universe_build`, `extraction`, `xbrl_facts`) mid-chat. | Yes (AC-4, AC-5, AC-6) | Allow the Presentation Agent to kick off background extraction/universe runs mid-conversation, introducing hidden spend and long review waits. |
| D4 | **Mandatory storyline approval gate (`STORYLINE_READY`).** After assembling sources and drafting the `Storyline`, the agent pauses and lists an inbox item (`Review storyline`). The user can revise the storyline conversationally (or edit directly) across as many turns as needed before clicking **Approve & Build** to invoke `build_house_deck`. | Yes (AC-7, AC-8, AC-9) | Auto-build immediately after the first prompt; wastes slide-fill and visual-QA tokens whenever the narrative angle or slide order is off. |
| D5 | **Modern `Visual`-aware edit ops replace legacy-only deck refine.** Upgrade `backend/arp/refine/deck_ops.py` (and share it with the Presentation Agent) so post-build chat edits every modern `Visual` slide (`cover`, `section`, `kpi_row`, `chart`, `comparison_table`, `two_column`, `points`, `next_steps`, `flow`, `image`) — including adding/replacing slides, swapping `chart.kind`, editing Mermaid `flow`, switching `theme`, and editing headlines/copy — while preserving legacy `layout`/`variant`/`slots` support for older decks. | Yes (AC-13 to AC-18) | Leave `deck_ops.py` legacy-only, which breaks conversational edits on every new house deck produced by `build_house_deck`. |
| D6 | **Number-grounding on post-build edits: flag & warn, never silently fabricate.** Every `Visual` edit runs deterministic `lint_deck` + `design_checks` + `layout_flows` (for `flow` slides). Schema/Mermaid/chart errors reject the op (returning `not_changed`); unbacked numbers are surfaced via `check_figures` and persisted in `findings.json` rather than silently accepted or blocking legitimate calculated shares/totals. | Yes (AC-16, AC-17) | Hard-reject any edit with a derived figure (blocking e.g. "show the combined 2-year delta"), or skip grounding checks on post-build edits. |
| D7 | **Per-turn snapshot undo + explicit Re-render.** Every mutating turn (both storyline revision and post-build deck edit) records `before` and `after` snapshots in Postgres under the same single-running-turn lock (`uq_refine_turns_running` pattern) so **Undo** restores the exact prior `Storyline` or `Deck`. Post-build edits re-render live HTML immediately (`GET /api/reports/{id}/deck/html`) and mark `deck_edited_since_render = true`; heavy PDF/PPTX/PNG export runs on **Re-render / Export** (or automatically on finalization). | Yes (AC-10, AC-18, AC-19) | Re-run headless Chromium PDF + PPTX + PNG generation on every small wording tweak, making every chat edit take 10–20 seconds. |
| D8 | **Enrich `Plan` mode's `report_render` step to hand off to `Present`.** Extend `ReportRender` in `capabilities.py` / `plan_steps.py` with optional `title`, `goal`, `profile`, `purpose`, `detail`, `theme`, and `qualitative_notes`, and link the resulting `report:<id>` directly into a Presentation Agent thread at `STORYLINE_READY` (and add a **Turn into a deck…** action on answered `Ask`, accepted `Exploration`, and `Plan` threads). | Yes (AC-20, AC-21, AC-25) | Keep `report_render` hardcoded to `"Research plan report"` with empty notes and no link to conversational storyline review. |

## Why

ARP already has a strong deterministic house-deck presentation engine (`backend/arp/reporting/`): 10 typed `Visual` primitives, Vega-Lite charts, Mermaid + ELKjs flowcharts, hero/split/gallery image slides, `.pptx` `TemplateFrame` ingestion, light/dark graphite themes, writing/grounding lint, headless-Chromium fit ladder, visual QA, and pixel-consistent PDF/PPTX export.

However, three gaps prevent a user from **building a presentation with an agent inside ARP**:

1. **Creation is form-only.** Building a house deck today requires manually filling out `ReportBuilder.tsx` (uploading datasets, pasting notes, picking run IDs) and clicking through one-shot form steps. There is no conversational agent that helps scope the deck, pull ARP data, draft/iterate a storyline, and refine slides.
2. **Refine chat is stuck on legacy slides.** `backend/arp/refine/agent.py` and `deck_ops.py` can only edit an *already-built* deck (`NO_DECK` otherwise) and only operate on legacy `layout`/`variant`/`slots` slides — they cannot inspect or edit modern `Visual` component slides (`KpiRow`, `Chart`, `ComparisonTable`, `TwoColumn`, `Points`, `NextSteps`, `Flow`, `ImageVisual`), nor add new slides or change theme/cover image.
3. **Plan mode's `report_render` is a stub.** `plan_steps.py` hardcodes `title="Research plan report"` and `qualitative_notes=""`, with no conversational handoff to revise the storyline before building.

After this spec, a user on ARP's **Agent** screen can:
- start a `Present` thread from a brief (or click **Turn into a deck…** on any `Ask`, accepted `Exploration`, or `Plan` thread, importing its data and `AgentBoard` blocks);
- let the agent assemble grounded ARP runs, read-capability answers, uploaded CSV/XLSX files, and images into a `ReportRequest` and draft a house-deck `Storyline`;
- converse with the agent to reshape the storyline (headlines, sections, visual choices, profile, theme) with full Undo, then click **Approve & Build**;
- watch `build_house_deck` progress and inspect the rendered house deck, findings (`lint`, `fit`, `design`, `low_resolution`), and source datasets right on the Agent stage;
- iterate conversationally on any `Visual` slide (copy, emphasis, chart kind, Mermaid flow, slide additions/reorders/deletions, theme), undo any turn, and export fresh `output.pptx` and `output.pdf`.

## What exists today

| Piece | Where | Used by this spec |
|---|---|---|
| House-deck schemas (`ReportRequest`, `Storyline`, `Deck`, `SlideContent`, `Finding`) | `backend/arp/schemas/reporting.py`, `backend/arp/schemas/visuals.py` | Reused unchanged as the canonical artifacts |
| House-deck build pipeline (`draft_storyline`, `build_house_deck`, `render_house_outputs`) | `backend/arp/reporting/service.py`, `house_pipeline.py`, `storyline.py`, `slide_fill.py`, `flow_layout.py`, `lint.py`, `fit.py`, `design_checks.py`, `visual_qa.py` | Deterministic build & render core (D2) |
| Reporting store & API (`/api/reports/*`) | `backend/arp/storage/reporting_store.py`, `backend/arp/api/routers/reporting.py` | Stores `request.json`, `storyline.json`, `deck.json`, `findings.json`, images, and outputs |
| Refine turn log & deck ops | `backend/arp/refine/turns.py`, `agent.py`, `deck_ops.py`, `undo.py` | Upgraded to support modern `Visual` slides + shared undo/lock pattern (D5, D7) |
| Agent screen, threads, inbox, stage | `frontend/src/pages/Agent.tsx`, `frontend/src/lib/agent.ts`, `frontend/src/components/RefineThread.tsx` | Adds `Present` composer mode, thread row, inbox item, and live `Deck`/`Storyline`/`Findings`/`Sources` stage (D1) |
| Read capabilities & Plan steps | `backend/arp/orchestration/capabilities.py`, `plan_steps.py`, `arp/ask.py` | Grounded data gathering (D3) + enriched `report_render` handoff (D8) |
| Agent Board blocks | `backend/arp/agent_board/store.py`, `models.py` | Optional seed source when turning a thread into a deck (D3, D8) |

## Goals

- G1. One conversational `Present` agent on `Agent.tsx` owns the full presentation lifecycle: brief + data assembly → storyline drafting & revision → human approval → `build_house_deck` → iterative `Visual` slide editing → PPTX/PDF export.
- G2. Zero duplicate rendering engines: every deck is stored in `ReportingStore` as a standard `house_deck` report and renders through `render_deck_html`, `write_pdf`, `write_pngs`, and `build_house_pptx`.
- G3. Strict data grounding: every quantitative figure pulled from ARP read capabilities or thread context is saved into `request.datasets` or `request.qualitative_notes` with provenance labels so `lint_deck` verifies the entire deck.
- G4. Full modern `Visual` editing: conversational edits work across all 10 `Visual` types (`cover`, `section`, `kpi_row`, `chart`, `comparison_table`, `two_column`, `points`, `next_steps`, `flow`, `image`) plus slide add/reorder/delete and theme switching.
- G5. Safe, durable turns with Undo: one running turn per presentation thread, stale turn reaping on restart, full `before`/`after` snapshot undo for both storyline edits and deck edits, and instant HTML preview refresh before explicit PDF/PPTX re-render.
- G6. Seamless handoff from `Ask`, `Explore`, `Plan`, and `AgentBoard` into `Present`.

## Non-goals

- Direct WYSIWYG drag-and-drop canvas editing of pixel coordinates on slides (slides stay strictly governed by house-deck tokens and `Visual` schemas).
- Multi-user concurrent editing or live commenting on slides.
- Launching new heavy research runs (`universe_build`, `extraction`, `xbrl_facts`) automatically from inside a `Present` turn (D3).
- External export targets such as Google Slides or Keynote; outputs stay `output.pptx`, `output.pdf`, live HTML, and preview PNGs.
- Replacing `ReportBuilder.tsx`: form-based report creation continues working unchanged and can open any report created by the Presentation Agent (and vice versa).

## Anti-goals

- The Presentation Agent never fabricates numbers outside `request.datasets` / `request.qualitative_notes` without flagging them in `check_figures` and `findings.json`.
- A `Present` turn never overwrites `deck.json` or `storyline.json` without first persisting the turn's `before` snapshot for Undo.
- Unaccepted `Exploration` results are never imported into a deck as official numbers without explicit user confirmation (and are labeled `exploratory` in `source_line` if imported).
- Never bypass `STORYLINE_READY` approval silently when creating a deck from a brief.

## Design

### Architecture overview

```mermaid
flowchart LR
    UI["Agent.tsx (Present mode + Stage)"] -->|POST /api/agent/presentations| API["presentations router"]
    UI -->|POST .../turns| API
    UI -->|POST .../approve| API
    UI -->|POST .../undo| API
    API --> ORCH["PresentationAgent (arp/agent_presentation/)"]
    ORCH -->|read tools| READ["ARP Read Capabilities + RunStore + AgentBoard"]
    ORCH -->|storyline & build| SVC["ReportingService (arp/reporting/service.py)"]
    ORCH -->|Visual edit ops| OPS["deck_ops (modern Visual + legacy)"]
    SVC --> STORE["ReportingStore (reports/<report_id>/)"]
    OPS --> STORE
    ORCH --> PG["Postgres (presentation_threads, presentation_turns)"]
```

### Data & persistence (Slice 1)

Two Postgres tables in `backend/arp/db/agent_models.py` (with Alembic migration), linking each Presentation Agent conversation to its `ReportingStore` `report_id`:

- `agent_presentations(id text pk, report_id text unique not null, title text not null, status text not null, source_thread_kind text null, source_thread_id text null, created_by text not null, total_input_tokens int default 0, total_output_tokens int default 0, cost_usd numeric default 0, created_at timestamptz, updated_at timestamptz)`
  - `status` mirrors lifecycle phase: `gathering | storyline_ready | building | ready | failed`.
  - `source_thread_kind` ∈ `{ask, exploration, plan, report, null}` tracks provenance when launched from another thread or an existing `report_id`.
- `agent_presentation_turns(id serial pk, presentation_id text fk -> agent_presentations.id on delete cascade, phase text not null, user_id text not null, message text not null, status text not null, reply text null, ops jsonb null, tool_calls jsonb null, result jsonb null, before_snapshot jsonb null, after_snapshot jsonb null, error text null, input_tokens int default 0, output_tokens int default 0, created_at timestamptz, updated_at timestamptz)`
  - Partial unique index `uq_agent_presentation_turns_running` on `(presentation_id) WHERE status = 'running'` enforces at most one active turn per presentation across workers (same concurrency pattern as `backend/arp/refine/turns.py`).
  - `phase` ∈ `{intake, storyline, build, deck}` records which artifact (`storyline.json` vs `deck.json`) `before_snapshot` / `after_snapshot` apply to.

All presentation artifacts (`request.json`, `storyline.json`, `deck.json`, `findings.json`, `images/`, `output.pdf`, `output.pptx`, `preview/page-*.png`) stay exclusively in `ReportingStore` under `reports/<report_id>/` (D2).

### Lifecycle state machine

```mermaid
stateDiagram-v2
    [*] --> gathering: POST /api/agent/presentations
    gathering --> storyline_ready: sources assembled + draft_storyline()
    gathering --> failed: assembly or planning error
    storyline_ready --> storyline_ready: conversational storyline turn (revise/undo)
    storyline_ready --> building: POST .../approve (human gate)
    building --> ready: build_house_deck() succeeded
    building --> failed: build error (retryable)
    ready --> ready: conversational deck edit turn (Visual ops / undo / re-render)
    failed --> storyline_ready: retry draft
    failed --> building: retry approve_storyline
```

1. **Phase 1 — Gathering & Scoping (`gathering` → `storyline_ready`)**
   - Accepts brief (`prompt`), optional explicit settings (`profile`, `purpose`, `detail`, `max_slides`, `theme`, `template_id`, `cover_image`), optional `run_refs`, uploaded `dataset_ids` / `images`, and optional `source_thread: {kind, id}`.
   - Runs a bounded **Data Assembly pass** (max 4 read-capability calls):
     - Loads datasets from any `run_refs` via `with_run_datasets`.
     - If `source_thread` is supplied: extracts the `Ask` answer/cards, accepted `Exploration` result rows (converted into a `QuantitativeDataset`), `Plan` step outputs (`RunRef`s), and any `AgentBoard` `table` / `chart` (`data.values`) / `flow` / `note` blocks into `datasets` and `qualitative_notes`.
     - If the brief references portfolio exposures, transition plans, or stored feeds not yet attached, the planner may issue read-only calls (`portfolio_exposure`, `transition_plan`, `smart_search`) and materialize every returned table/figure as a named `QuantitativeDataset` + source note in `request.qualitative_notes` (D3).
   - Calls `ReportingService.create_and_plan(request, llm)` with `output_format = OutputFormat.HOUSE_DECK`, producing `storyline.json` and transitioning to `storyline_ready`.
   - Emits an inbox entry (`kind: "storyline_review"`, `needs_you: "Review storyline"`).

2. **Phase 2 — Conversational Storyline Revision (`storyline_ready`)**
   - While in `storyline_ready`, each chat turn calls `PresentationAgent.revise_storyline(...)` using structured output `StorylineOps` against the current `Storyline` and available datasets/images:
     - `set_meta(title?, subtitle?, answer?, figures?)`
     - `set_settings(profile?, purpose?, detail?, max_slides?, theme?, template_id?, cover_image?)`
     - `add_section(title, summary?, at?)` / `update_section(index, title?, summary?)` / `delete_section(index)`
     - `add_slide(headline, purpose, visual, section?, chart_kind?, subheading?, kicker?, source_refs?, rationale?, at?)`
     - `update_slide(slide, headline?, subheading?, purpose?, visual?, chart_kind?, section?, kicker?, source_refs?)`
     - `move_slide(slide, to)` / `delete_slide(slide)`
     - `set_closing(actions)`
     - `attach_source(run_ref? | query?)` — pulls one additional grounded ARP source and appends its dataset/notes before updating slides.
   - Every op validates against `Storyline` Pydantic constraints and `storyline._errors` before persisting; `before_snapshot` and `after_snapshot` are written atomically so **Undo** restores the exact prior storyline.

3. **Phase 3 — Approved House-Deck Build (`building` → `ready`)**
   - Triggered only by explicit user action (`POST /api/agent/presentations/{id}/approve`) (D4).
   - Runs `ReportingService.approve_storyline(report_id, llm)` in a background task (reaped cleanly on server restart; retryable via `approve_storyline`'s built-in retry semantics).
   - Surfaces per-stage progress on the build turn (`filling slides` → `laying out flows` → `linting & rewriting` → `fitting layout` → `visual QA` → `rendering PDF & PPTX`), total token/USD cost, and final `Finding` counts (`data`, `lint`, `fit`, `qa`, `low_resolution`).

4. **Phase 4 — Modern `Visual`-Aware Deck Refinement (`ready`)**
   - Upgrades `backend/arp/refine/deck_ops.py` so both `Present` threads and `Refine` deck threads understand modern `SlideContent.visual` slides (`Visual` discriminated union in `backend/arp/schemas/visuals.py`), while keeping legacy `layout`/`variant`/`slots` ops intact (D5):
     - **Slide-level**: `set_headline(slide, text)`, `set_subheading(slide, text)`, `set_kicker(slide, text)`, `set_source_line(slide, text)`, `set_speaker_notes(slide, text)`, `move_slide(slide, to)`, `delete_slide(slide)`, `set_theme(theme: "light" | "dark")`, `set_cover_image(name | null)`.
     - **Visual-level (typed & validated against `arp.schemas.visuals.Visual`)**:
       - `replace_visual(slide, visual)` — replaces a slide's `Visual` object (validating Pydantic word/char limits, chart dataset columns, table columns/max_rows, Mermaid `parse_mermaid` syntax, and registered image names).
       - `add_slide(after_slide, headline, visual, subheading?, kicker?, source_line?, speaker_notes?)` — inserts a brand-new `Visual` slide anywhere in the deck.
       - `regenerate_slide(slide, instruction)` — re-runs `fill_slide` on one slide using the user's instruction and the report's grounded datasets/images (for heavy rewrites or switching visual types cleanly).
       - `set_chart_kind(slide, kind, highlight?, unit?, data_labels?)` — swaps `Chart.kind` (`bar`, `column`, `stacked_column`, `line`, `waterfall`, `heatmap`) after verifying Vega-Lite builds cleanly via `layout_spec` + `to_svg`.
       - `set_emphasis(slide, emphasis)` — updates the single emphasis target on `kpi_row`, `points`, `next_steps`, `flow`, or `image(split)`.
       - `set_flow_mermaid(slide, mermaid)` — validates via `parse_mermaid` and runs `layout_flows` (ELKjs) for that slide.
       - `set_type_step(slide, type_step)` — adjusts the fit-ladder `type_step` (`-1..2`) for density/overflow tuning.
     - **Post-edit verification**: after applying ops, runs `layout_flows` (if any `Flow` changed), `lint_deck(new_deck, request)`, `design_checks.check_slides(...)`, and `low_resolution(...)`. Updates `findings.json`, flags any unbacked figures in `check_figures` (D6), saves `deck.json`, sets `manifest.deck_edited_since_render = True`, and returns immediately so the Stage's HTML deck preview refreshes in < 1 s (D7).
     - **Export / Re-render**: clicking **Re-render PPTX & PDF** calls `POST /api/reports/{report_id}/render`, running `render_house_outputs` (zero LLM calls) and clearing `deck_edited_since_render`.

### API routes (Slice 2 & Slice 3)

New router `backend/arp/api/routers/presentations.py` mounted at `/api/agent/presentations` (same auth & CSRF model as `/api/agent` and `/api/refine`):

| Method & Path | Purpose |
|---|---|
| `POST /api/agent/presentations` | Create a Presentation thread from a brief (+ optional settings, `run_refs`, `dataset_ids`, `images`, `source_thread`). Starts Phase 1 gathering + `draft_storyline` (202 Accepted). |
| `GET /api/agent/presentations` | List presentation threads (newest first) for the `Agent.tsx` thread rail. |
| `GET /api/agent/presentations/{id}` | Thread detail: manifest, status, `storyline`, `deck` summary, `findings`, `datasets` metadata, `turns`, token/cost totals. |
| `POST /api/agent/presentations/{id}/turns` | Submit a chat turn (`storyline_ready` → storyline revision; `ready` → modern `Visual` deck edit) (202 Accepted; 409 if a turn is already running). |
| `GET /api/agent/presentations/{id}/turns/{turn_id}` | Poll turn status, progress stage, reply, ops, `changed`, `not_changed`, `check_figures`. |
| `POST /api/agent/presentations/{id}/approve` | Human gate: approves `storyline.json` and launches `build_house_deck` (202 Accepted). |
| `POST /api/agent/presentations/{id}/undo` | Restores `before_snapshot` from the latest mutating turn in the current phase (`storyline` or `deck`). |
| `POST /api/agent/presentations/{id}/rerender` | Proxies to `ReportingService.render_from_plan(report_id)` to rebuild `output.pdf`, `output.pptx`, and preview PNGs. |

`GET /api/agent/inbox` adds `kind: "storyline_review"` rows for any presentation in `storyline_ready`.

### Plan-mode `report_render` enrichment (Slice 4)

In `backend/arp/orchestration/capabilities.py`:

```python
class ReportRender(_Step):
    source_ids: list[str]
    title: str = "Research plan report"
    goal: str = ""
    qualitative_notes: str = ""
    profile: Literal["executive", "client_pitch", "committee", "workshop"] = "committee"
    purpose: Literal["recommendation", "review", "process", "briefing"] = "recommendation"
    detail: Literal["concise", "balanced", "comprehensive"] = "balanced"
    theme: Literal["light", "dark"] = "light"
    template_id: str | None = None
```

`plan_steps.py` creates a `house_deck` report with these parameters **and** creates a linked `agent_presentations` row (`source_thread_kind = "plan"`, `status = "storyline_ready"`), returning `presentation_id` alongside `result_ref: "report:<id>"` so clicking the step card opens the Presentation Agent directly at storyline review (D8).

### Agent screen UX (`Agent.tsx`, Slice 5)

- **Composer mode switch**: `Ask | Plan | Explore | Present`. Selecting `Present` exposes compact inline controls above the composer:
  - Profile (`executive` / `committee` / `client_pitch` / `workshop`), Purpose, Theme (`light` / `dark`), Template picker (if templates exist), and `+ Attach` popover (ARP Runs, CSV/XLSX, Images).
- **Threads & Inbox rail**:
  - `Present` threads appear in the unified chronological thread list with status chips (`gathering`, `storyline ready`, `building`, `ready`, `failed`).
  - `storyline_ready` presentations appear in the Inbox under `Review storyline`.
- **Center stream**:
  - Gathering card showing every grounded source attached (runs, read-tool queries materialized as datasets, uploaded files/images).
  - Storyline revision turns showing changed/unchanged items, Undo button, and a prominent **Approve & Build Deck** action bar while `storyline_ready`.
  - Build progress card showing pipeline stage, duration, token cost, and findings summary.
  - Post-build edit turns showing changed slides, any `check_figures` warnings, Undo button, and a banner when `deck_edited_since_render` is true (`Re-render PPTX & PDF`).
- **Right-hand Stage** (tabs for a `Present` thread):
  - **Deck** (default when `ready`): live 16:9 house-deck slide viewer (`GET /api/reports/{id}/deck/html` or interactive slide-by-slide frame), slide filmstrip, quick light/dark preview toggle, **Re-render**, **Download PPTX**, **Download PDF**, and **Open in Report Builder**.
  - **Storyline** (default while `storyline_ready`): structured view of Executive Answer, headline figures, section outline, and per-slide visual cards (visual badge, conclusion headline, source refs, rationale).
  - **Findings**: grouped deterministic findings (`data`, `lint`, `fit`, `qa`, `low_resolution`) with click-to-jump to the slide and one-click **"Ask agent to fix"** chip.
  - **Sources**: read-only provenance inspector showing attached `RunRef`s, materialized `QuantitativeDataset` tables, and registered `ReportImage`s.
- **Cross-lane handoff**: answered `Ask` cards, accepted `Exploration` cards, and completed `Plan` threads gain a **Turn into a deck…** button that opens `Present` pre-seeded with `source_thread`.

### v2 constitution constraints

All implementation slices must uphold the v2 modular-monolith guardrails on `main`:

- **`arch_guard.py --strict` (`0/0/0`)**: `backend/arp/agent_presentation/` may depend on `arp.reporting`, `arp.refine`, `arp.schemas`, `arp.storage`, `arp.db`, and canonical strict leaf `arp.core.auth` (`Principal`), and MUST NOT import `arp.api.*`, `arp.cli.*`, or `arp.runtime.*`. Neither `arp.reporting` nor `arp.refine` may import back into `arp.agent_presentation`.
- **Alembic chaining**: Slice 1's idempotent Postgres migration chains cleanly off `head` (post-`0002` from PR #59).
- **Optional `reporting` extra (PR #50)**: Keep heavy `arp.reporting` renderer imports lazy inside functions/handlers so core installs without the `reporting` extra continue importing cleanly.
- **API contract & frontend data layer (PR #49)**: Regenerate `openapi.json` (`python3 scripts/export_openapi.py`) whenever routes/schemas change, and wire Slice 5 through the typed `openapi-fetch` + TanStack Query client.
- **Code hygiene**: Keep all functions at `C901 <= 15` and `vulture`-clean.

## Slices

| Slice | Scope | Risk | Verification |
|---|---|---|---|
| **Slice 1** | DB models (`agent_presentations`, `agent_presentation_turns`), Alembic migration, single-turn locking/reaping, `PresentationStore`, and unit tests. | `risk:low` | Migration up/down on Postgres; concurrency lock & stale-turn reaping tests. |
| **Slice 2** | Modern `Visual`-aware `deck_ops` (`backend/arp/refine/deck_ops.py` + `visual_ops.py`) supporting all 10 `Visual` types, `add_slide`, `replace_visual`, `set_chart_kind`, `set_flow_mermaid`, `set_emphasis`, `set_theme`, deterministic post-edit `lint_deck` + `design_checks` + `low_resolution`, and full snapshot undo. | `risk:medium` | Pure unit tests covering every `Visual` op, invalid schema/Mermaid/chart rejection, unbacked-number `check_figures`, and legacy deck backward compatibility. |
| **Slice 3** | `PresentationAgent` orchestrator (`backend/arp/agent_presentation/`): grounded data assembly (runs + read capabilities + thread artifacts), conversational `StorylineOps` revision, `approve_storyline` handoff, and `/api/agent/presentations` + inbox integration. | `risk:medium` | API & stand-in LLM tests for full lifecycle (`gathering` → `storyline_ready` → revise/undo → `approve` → `ready` → edit/undo → `rerender`), plus `409` concurrent turn lock. |
| **Slice 4** | Enriched `ReportRender` step in `capabilities.py` / `plan_steps.py` + `Plan` → `Present` linked handoff + `Ask`/`Exploration`/`Board` → `Present` seed adapters. | `risk:low` | Plan dry-run/checker tests, `plan_steps` integration test, exploratory-label preservation test. |
| **Slice 5** | Frontend `Present` mode & Stage (`Deck`, `Storyline`, `Findings`, `Sources`) on `Agent.tsx`, inbox `storyline_review` routing, and **Turn into a deck…** buttons. | `risk:medium` | Vitest unit tests on `lib/agent.ts` state/routing helpers + evaluator walkthrough in running app. |

## Acceptance criteria

- **AC-1**: `Agent.tsx` composer includes `Present` alongside `Ask`, `Plan`, `Explore`; submitting a brief calls `POST /api/agent/presentations` and opens the new thread.
- **AC-2**: Presentation threads appear in the unified thread rail with accurate status chips (`gathering`, `storyline ready`, `building`, `ready`, `failed`).
- **AC-3**: Every Presentation thread creates a standard `house_deck` report in `ReportingStore` (`reports/<report_id>/`) readable by `GET /api/reports/{report_id}` and `ReportBuilder.tsx`.
- **AC-4**: Attached `run_refs` load via `with_run_datasets`; read-capability calls (`portfolio_exposure`, `transition_plan`, `smart_search`) materialize their results into `request.datasets` and `request.qualitative_notes` before `draft_storyline` runs.
- **AC-5**: A Presentation thread never starts a `Plan`-lane execution (`universe_build`, `extraction`, `xbrl_facts`, etc.).
- **AC-6**: Importing an unaccepted `Exploration` either requires explicit confirmation or marks imported figures clearly as `exploratory` and never silently presents them as reviewed run outputs.
- **AC-7**: Creation stops at `storyline_ready` and never invokes `build_house_deck` until `POST /api/agent/presentations/{id}/approve` is called.
- **AC-8**: Any `storyline_ready` presentation appears in `GET /api/agent/inbox` with `kind: "storyline_review"`.
- **AC-9**: Conversational turns in `storyline_ready` apply typed `StorylineOps`, validate against `Storyline` schema rules, persist `storyline.json`, and reject invalid ops in `not_changed` without corrupting the storyline.
- **AC-10**: `POST /api/agent/presentations/{id}/undo` restores `before_snapshot` for the latest mutating turn in `storyline_ready` (restoring `storyline.json`) or `ready` (restoring `deck.json`).
- **AC-11**: Starting a second turn while one is `running` returns `409`; stale `running` turns are reaped on API startup and timeout.
- **AC-12**: `POST /api/agent/presentations/{id}/approve` executes `ReportingService.approve_storyline` (`build_house_deck`), persists `deck.json`, `findings.json`, `output.pdf`, `output.pptx`, and preview PNGs, and transitions status to `ready`.
- **AC-13**: Post-build conversational turns operate on all 10 `Visual` types (`cover`, `section`, `kpi_row`, `chart`, `comparison_table`, `two_column`, `points`, `next_steps`, `flow`, `image`) without requiring legacy `layout`/`variant`/`slots`.
- **AC-14**: `set_chart_kind` validates that the new chart kind renders via Vega-Lite (`layout_spec` + `to_svg`) against the slide's dataset; incompatible kinds are returned in `not_changed`.
- **AC-15**: `set_flow_mermaid` validates via `parse_mermaid` and runs `layout_flows` (ELKjs) so the updated flowchart lays out cleanly on HTML and PPTX.
- **AC-16**: Every post-build deck edit re-runs `lint_deck`, `design_checks.check_slides`, and `low_resolution`, updating `findings.json`.
- **AC-17**: Numbers introduced in a post-build edit that do not appear in `request.datasets` or `request.qualitative_notes` are reported in `turn.result.check_figures` and surfaced in the UI.
- **AC-18**: Legacy `layout`/`variant`/`slots` decks continue working unchanged through `refine/deck_ops.py`.
- **AC-19**: Post-build edits set `manifest.deck_edited_since_render = true` without blocking on PDF/PPTX rendering; `POST .../rerender` runs `render_house_outputs` (zero LLM calls), refreshes `output.pdf`/`output.pptx`/`preview/page-*.png`, and clears `deck_edited_since_render`.
- **AC-20**: `ReportRender` in `capabilities.py` accepts `title`, `goal`, `profile`, `purpose`, `detail`, `theme`, `qualitative_notes`, and `template_id`; running it in a Plan creates a linked `storyline_ready` Presentation thread.
- **AC-21**: **Turn into a deck…** on an `Ask`, accepted `Exploration`, or `Plan` thread launches a `Present` thread seeded with that thread's data and `AgentBoard` blocks.
- **AC-22**: Stage tabs (`Deck`, `Storyline`, `Findings`, `Sources`) render cleanly on desktop and inside the narrow-viewport drawer (`< 900px`) with no horizontal page overflow.
- **AC-23**: Clicking a finding in the `Findings` tab jumps to the offending slide and offers a one-click **"Ask agent to fix"** prompt prefill.
- **AC-24**: Token usage and USD cost across gathering, storyline turns, build, and deck edits accumulate on `agent_presentations` and show on the thread header.
- **AC-25**: All existing `backend/tests/test_reporting_*.py` and `backend/tests/test_refine_*.py` suites remain green.
