# StewardIQ Institutional Voting Analytics & Dashboard Studio

**Status:** Draft (Implementation in progress on `feat/stewardiq-voting-studio`)
**Domain:** `arp.domains.stewardiq`
**Route:** `#/proxybeacon/analytics` (ProxyBeacon tab: *Analytics & Studio*)
**Data Source:** DWS Investment GmbH ISS VDS (`customerID=4585`, 2023–2026); all non-VDS voting rows purged from Postgres.

---

## 1. Objective

Deliver an institutional-grade proxy voting analytics workspace and custom dashboard builder integrated into **StewardIQ → ProxyBeacon** (`#/proxybeacon/analytics`). Users can:

1. **Explore DWS Investment GmbH voting results (2023–2026)** across years, countries, sectors, meeting types, fund families, individual issuers, and DWS policy clauses (`§1.1.11`, `§2.1.2`, `§3.2.8`, etc.).
2. **Build, save, edit, and duplicate completely new dashboards & custom charts** (bar, horizontal bar, line/seasonality, stacked vote-split, KPI strip, policy-clause dissent ranking, and drill-down data tables) backed by a flexible server-side aggregation engine and persisted in Postgres (`app_documents` JSONB under namespace `stewardiq_voting_dashboards`).
3. **Export institutional-grade deliverables** from any built-in or custom dashboard (respecting active filters and selected charts):
   - **Excel (`.xlsx`)** via `openpyxl`: formatted multi-sheet workbook (Executive Summary, Chart Data Tables, Policy Clauses, Raw Filtered Proposals, formula-injection-safe cells, frozen panes, auto-column widths, Marine corporate styling).
   - **PowerPoint (`.pptx`)** via `python-pptx`: executive slide deck in ARPv2 Marine/Schneeweiß palette (Title slide, Executive KPIs, native editable PowerPoint charts for every widget on the dashboard, Policy Clause Dissent highlights, and Appendix summary).
   - **Word (`.docx`)** via `python-docx`: board/client-ready stewardship voting report (Cover block, Executive Summary, KPI callout table, structured per-widget analytical tables, top dissents with full DWS policy-clause rationales).
   - **PDF (`.pdf`)** via `reportlab`: crisp, self-contained publication-grade institutional PDF report (no headless browser required at runtime) matching the Word/Executive structure with styled tables, vector horizontal bar charts, page numbers, and audit metadata.

---

## 2. Data Model & Non-VDS Purge (Postgres)

Alembic revision `0028_vds_voting_analytics` (revises `0027_ontology_action_logs`, idempotent `if_not_exists=True`):

- **`vds_funds`**: `fund_id` (PK, integer), `fund_name`, `fund_family_id`, `fund_family_name`, `customer_id` (`4585`).
- **`vds_meetings`**: `meeting_id` (PK, integer), `year` (indexed), `company_name`, `ticker`, `security_id`, `country` (indexed), `sector`, `meeting_date` (indexed), `record_date`, `meeting_type` (indexed), `voting_policy`, `fund_count`, `customer_id`.
- **`vds_meeting_funds`**: composite PK `(meeting_id, fund_id)` linking meetings to participating DWS funds.
- **`vds_ballot_items`**: `id` (PK, bigserial), `meeting_id` (FK/indexed), `year` (indexed), `item_number`, `proposal_text`, `mgmt_rec`, `dws_vote` (indexed), `voted_against_mgmt` (boolean, indexed), `policy_clause` (extracted e.g. `1.1.11`, indexed), `rationale`.
- **Purge of non-VDS voting rows (`purge_non_vds_vote_rows`)**: deletes all legacy/seed rows from `vote_recommendation_events`, `vote_recommendations`, `vote_shadow_disagreements`, `vote_npx_rows`, `vote_provider_recommendations`, `vote_meeting_freezes`, `vote_governance_facts`, `vote_documents`, `vote_decisions`, `vote_items`, and `vote_meetings` in FK-safe order so Postgres holds exclusively DWS VDS voting data going forward.

---

## 3. Architecture (ARPv2 Layer Compliance)

| Layer | Module | Responsibility |
|---|---|---|
| ORM & Migration | `backend/arp/db/postgres_models.py`, `backend/migrations/versions/0028_vds_voting_analytics.py` | VDS tables + idempotent DDL |
| Domain: Ingest & Purge | `backend/arp/domains/stewardiq/vds_ingest.py` | Idempotent loader from `data/dws_votes/` JSON/JSONL into Postgres + `purge_non_vds_vote_rows()` |
| Domain: Analytics Engine | `backend/arp/domains/stewardiq/vds_analytics.py` | Flexible query/aggregation engine (`query_widget`, `overview`, `filter_options`, `search_proposals`) supporting arbitrary dimensions (`year`, `month`, `country`, `meeting_type`, `fund_family`, `dws_vote`, `policy_clause`, `company_name`) & metrics (`unique_meetings`, `fund_meetings`, `proposals`, `dissent_count`, `dissent_rate`) |
| Domain: Dashboard Store | `backend/arp/domains/stewardiq/vds_dashboards.py` | CRUD for custom dashboards & widget definitions persisted via `JsonDocumentRepo(dsn, "stewardiq_voting_dashboards")`, plus built-in institutional presets |
| Domain: Export Suite | `backend/arp/domains/stewardiq/vds_exports.py` | Institutional `.xlsx`, `.pptx`, `.docx`, and `.pdf` builders consuming any dashboard spec + filter set |
| API Router | `backend/arp/api/routers/stewardship_voting_analytics.py` (mounted via `stewardship.py`) | `/api/stewardship/voting/analytics/*` endpoints with Pydantic schemas & RBAC (`current_user` reads, `analyst` writes) |
| Frontend | `frontend/src/features/stewardiq/proxybeacon/VotingAnalytics.tsx` + `ChartRenderer.tsx` + `WidgetBuilderModal.tsx` + `analyticsApi.ts` | Marine/Schneeweiß interactive Analytics & Studio tab inside `ProxyBeacon.tsx` |

---

## 4. Acceptance

| ID | Criterion | Verification |
|---|---|---|
| AC-1 | Alembic migration `0028_vds_voting_analytics` creates `vds_funds`, `vds_meetings`, `vds_meeting_funds`, `vds_ballot_items` idempotently and revises `0027_ontology_action_logs`. | `pytest` + `alembic` inspection |
| AC-2 | `purge_non_vds_vote_rows` removes all non-VDS rows from legacy `vote_*` tables in FK-safe order, and `ingest_vds_directory` loads DWS VDS funds, meetings, and ballot items idempotently. | Unit/integration tests in `test_vds_analytics.py` |
| AC-3 | Analytics query engine supports filtering by `years`, `countries`, `meeting_types`, `fund_families`, `dws_votes`, `policy_clauses`, `search` and grouping by any supported dimension. | `pytest backend/tests/test_vds_analytics.py` |
| AC-4 | Custom Dashboard Studio allows creating, editing, duplicating, and deleting dashboards and adding/reordering/removing custom chart widgets persisted in `JsonDocumentRepo`. | Backend + frontend tests |
| AC-5 | Export suite generates valid, well-formatted `.xlsx`, `.pptx`, `.docx`, and `.pdf` files from any dashboard & active filter state. | `pytest backend/tests/test_vds_exports.py` (verifying magic bytes, sheet/slide/paragraph structure, formula-injection escaping) |
| AC-6 | `ProxyBeacon` exposes the new `Analytics & Studio` tab (`#/proxybeacon/analytics`) using ARPv2's typed API client, TanStack Query, and Marine/Schneeweiß tokens. | `npm run lint`, `npx tsc -b`, `npm test` |
| AC-7 | `python3 .github/scripts/arch_guard.py --strict`, `ruff check .`, OpenAPI export, and `npm run gen:api` all pass with zero violations. | CLI verification |
