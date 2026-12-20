# Design Studio — Multi-Architecture Scoring Engine, Canvas DAG & Schema Endpoints (PR 2)

Status: Approved (owner approved updated integration plan)
Risk: `risk:normal`
Domain: `backend/arp/domains/transition/` + `backend/arp/api/routers/design_studio*.py`
Spec slug: `design-studio-multi-arch-engine`

## Summary

Adds the complete backend engine and 12 API endpoints required by Design Studio v1 (`arpv2_design_studio_v1.html`) with **zero DDL/Alembic migrations** and **100% backward compatibility** with existing live `fw_climate_transition` v1:

1. **Backward-Compatible Model Extensions (`frameworks.py`):**
   - `FrameworkScoring`: optional `architecture` (`pillar|flat|staged|canvas`, default `pillar`), `paradigm` (`weighted|powermean|matrix|notching|ladder`, default `weighted`), `scale_config` (`{ min, max, unit }`, default `0..100`), `flat_config`, `staged_config`, `power_mean_p`, `matrix_config`, `notching_config`, `ladder_config`, `canvas_graph`, and enriched `ScoringGrade` (`code`, `color`, `description`) + compound `conditions` (AND/OR) on `ScoringRule`.
   - `FrameworkVersion` / `FrameworkEdit`: optional `esma_disclosures` (6 ESMA Annex III fields) and `indicators` list (imported from Reference Library or custom).
2. **Pure Multi-Architecture Scoring & DAG Engine (`scoring_architectures.py`):**
   - Flat Checklist evaluator (`1pt | 100pt | pct`, mandatory policies `flag | cap | override`).
   - Staged Maturity evaluator (non-compensatory staircase with stage unlock % and blocker diagnostics).
   - 5 Multi-Pillar Synthesis Paradigms (`weighted`, `powermean` with `p=0` geometric & all-zero guard, `matrix`, `notching`, `ladder`) + `compare_paradigms()` Stress Test.
   - Canvas DAG validator & evaluator (Kahn's topological sort + explicit cycle path error + starter templates: `Transition Gate`, `EU Taxonomy 3-Gate Alignment`, `Empty Canvas`).
   - JSON Schema Draft 2020-12 generator & payload validator.
3. **12 New Endpoints (`/api/design-studio/*`):**
   - `POST /reference-library/custom-indicators` & `DELETE /reference-library/custom-indicators/{key}` (persisted in `app_documents` JSONB).
   - `POST /reference-library/eu-taxonomy/{activity_id}/install-schema` (persists EU Taxonomy `DataPointSchema` into `SchemaRegistry`).
   - `POST /frameworks/{framework_id}/versions/{version}/import-indicators`.
   - `GET /frameworks/{framework_id}/schema.json` & `POST /frameworks/{framework_id}/validate-payload`.
   - `POST /frameworks/{framework_id}/versions/{version}/validate-architecture`.
   - `POST /frameworks/{framework_id}/versions/{version}/compare-paradigms`.
   - `GET /canvas-templates`, `POST /frameworks/{framework_id}/versions/{version}/canvas/validate`, `POST /frameworks/{framework_id}/versions/{version}/canvas/evaluate`.
   - `POST /frameworks/{framework_id}/companies/{ref}/what-if`.

## Acceptance

| ID | Criterion | Verification |
| --- | --- | --- |
| AC-1 | Existing `fw_climate_transition` v1 deserializes and scores identically (`architecture="pillar"`, `paradigm="weighted"`). | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-2 | Flat Checklist with `mandatory_policy="cap"` and failed mandatory gate caps score accurately and emits breach flag. | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-3 | Staged Maturity locks higher stages when an earlier stage fails unlock %, listing unmet blockers. | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-4 | Power Mean (`p=0`) returns `0.0` when all components are `0` (never `NaN`), and `compare_paradigms` returns all 5 paradigms. | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-5 | Canvas DAG validator rejects cyclic graphs (`A -> B -> A`) with cycle details and evaluates acyclic DAGs topologically. | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-6 | User-defined `scale_config` (`min/max/unit`) validates monotonic bands ending at `scale.min` and rejects `max <= min`. | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-7 | JSON Schema 2020-12 export & payload validator catch missing mandatory/out-of-range/wrong-type fields; `what-if` evaluates ephemeral overrides. | `pytest backend/tests/test_design_studio_multi_arch.py` |
| AC-8 | OpenAPI (`openapi.json`, `schema.gen.ts`) regenerated and all gates (`arch_guard.py --strict`, `ruff`, `pytest`, `npm run lint`, `npx tsc -b`, `npm test`) pass. | CI / local gate run |
