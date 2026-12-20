# Design Studio — Reference Library, Crosswalk & EU Taxonomy Catalog (PR 1)

Status: Approved (owner approved 5-PR plan and Meridian × Argus Flow v1 prototype)
Risk: `risk:normal`
Domain: `backend/arp/domains/transition/` + `frontend/src/pages/transition/`
Spec slug: `design-studio-reference-library`

## Summary

Adds the institutional **Reference Library & Crosswalk** foundation to Design Studio (`#/transition/reference`), backed by read-only typed API endpoints under `/api/design-studio/reference-library/*` and static curated JSON catalogs bundled inside `backend/arp/domains/transition/data/`:

1. **7 Institutional Frameworks + 127 Enriched Indicators:** `TPI` (MQ v6.0 + Carbon Performance), `TPT` (19 sub-elements), `TCFD` (11 disclosures), `TNFD` (14 disclosures + 16 Core Global Metrics), `SBTN` (12 Step 1–5 metrics), `EU_TAX` (Art. 8 KPIs + 6 Objectives + Safeguards), and `EuGBS_ICMA` (EuGBS + ICMA GBP/SLBP), each with per-indicator methodology, scoring criteria, evidence requirements, and cross-framework crosswalk links.
2. **7 On-Demand Standard Overview Guides:** Core definitions (e.g., EU Taxonomy Eligible vs. Aligned vs. TSC vs. DNSH vs. Minimum Safeguards), assessment workflow, and analyst pitfalls per standard.
3. **242 Official EU Taxonomy Activity × Objective Definitions:** Sourced from European Commission DG FISMA (`webgate.ec.europa.eu/sft/api/v1/en/activities/matches/all`), covering 151 unique activities across 16 sectors and 6 environmental objectives (`CCM`, `CCA`, `CE`, `WTR`, `PPC`, `BIO`), with NACE codes, legal scope, Substantial Contribution TSC, and DNSH gates.
4. **Deterministic Schema Workbench Draft Generator:** `POST /api/design-studio/reference-library/eu-taxonomy/{activity_id}/schema-draft` synthesizes a valid ARPv2 `DataPointSchema` draft (eligibility, turnover/CapEx/OpEx %, TSC boolean/numeric criteria, DNSH gates, Minimum Safeguards, and a deterministic `derived_rule.all_of` alignment gate) ready for Schema Workbench handoff.

## Architecture & Constraints

- Zero DDL migrations (static JSON catalogs loaded lazily and cached in memory via `@lru_cache`).
- Bounded domain: `backend/arp/domains/transition/reference_library.py` (no cross-domain internal imports, `arch_guard.py --strict` clean).
- Ruff `C901 <= 15` (no `noqa`).
- Frontend uses `frontend/src/api/typedClient.ts` + TanStack Query, exposed under `#/transition/reference` in `TransitionWorkbench.tsx` and linked in `DESIGN_STUDIO_GROUPS` (`sidebar.ts`), styled with Meridian × Argus Flow (`--arp-*` tokens, `2px` geometry, hairline tables, docked inspector).

## Acceptance

| ID | Criterion | Verification |
| --- | --- | --- |
| AC-1 | `GET /api/design-studio/reference-library` returns all 7 frameworks, 127 enriched indicators, and 7 standard guides with filter support (`framework`, `domain`, `q`). | `pytest backend/tests/test_design_studio_reference_library.py` |
| AC-2 | `GET /api/design-studio/reference-library/crosswalk` returns bidirectional crosswalk pairs linking indicators across frameworks. | `pytest backend/tests/test_design_studio_reference_library.py` |
| AC-3 | `GET /api/design-studio/reference-library/eu-taxonomy` returns all 242 official EU Taxonomy Activity × Objective records with objective, sector, NACE, and text search filters. | `pytest backend/tests/test_design_studio_reference_library.py` |
| AC-4 | `POST /api/design-studio/reference-library/eu-taxonomy/{activity_id}/schema-draft` returns a valid `DataPointSchema`-compatible draft including a deterministic `derived_rule.all_of` alignment gate. | `pytest backend/tests/test_design_studio_reference_library.py` |
| AC-5 | `#/transition/reference` renders the Reference Library UI with tabs for EU Taxonomy Activities (242), Indicator Bank (127), Standards Catalog (7), and Crosswalk Matrix, plus an on-demand Standard Guide modal and docked Inspector. | `npm test` (`frontend/tests/ReferenceLibrary.test.tsx`) |
| AC-6 | OpenAPI (`openapi.json`, `schema.gen.ts`) is regenerated and all CI gates (`arch_guard.py --strict`, `ruff check .`, `pytest`, `npm run lint`, `npx tsc -b`, `npm test`) pass. | CI / local gate run |
