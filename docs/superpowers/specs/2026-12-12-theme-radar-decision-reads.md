# A06 · Read each run’s decisions once per radar request

Status: Proposed for owner merge · 12 December 2026 · Agentic Research Platform v2
Slug: `theme-radar-decision-reads`
Implementation risk: `risk:normal` · Spec baseline: `9144a92`

## Decision and scope

P1. The audit counted 100 decision reads for 100 candidates sharing one run. In backend/arp/emerging_themes/radar.py, reuse an ordered decision map per run for the duration of build_radar only. Resolve the latest candidate using existing lineage and timestamp rules first. For repeated decisions within a run use the last row in store order. Cache empty results too. Never share between requests. A read failure must propagate through existing error handling.

## Fixtures

GET /api/emerging-themes/radar. Mirror backend/tests/test_theme_radar.py with a single period 2026-W40, 100 independent clusters c0 to c99 each with three mentions. Each has one candidate t0 to t99 in run R, initial candidate status. Count decision reads using a recording store and actual decision SELECT statements separately through SQLAlchemy events on backend/arp/db/runs.py. Exclude fixture setup, period, lineage and candidate reads. Use Postgres for decision counts. Check output against the pre-change radar at 9144a92 with the same data.

## Glossary and decisions

The lookup identity is (run_id, theme_id). No new durable state or API fields.

## Slices

S1 · One implementation PR covering AC-1 through AC-11.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | 100 candidates in R with no decisions | GET radar with Postgres | One decision SELECT for R | unit |
| AC-2 | 100 candidates in R with promote for t0 using Postgres | GET radar | One decision SELECT for R | unit |
| AC-3 | 50 candidates each in R and S | Build radar | Two decision SELECTs in Postgres | unit |
| AC-4 | No candidate records | Build radar | Zero decision SELECTs in Postgres | unit |
| AC-5 | R has promote then reject for t0 | GET radar | t0 status is rejected | holdout |
| AC-6 | R has no decisions on first GET then receives promote for t0 | GET again | t0 status is promoted | holdout |
| AC-7 | Identical t0 IDs on separate clusters in R and S with reject in R only | Build radar | S candidate status remains candidate | unit |
| AC-8 | 100 candidates in R with no decisions | GET radar | Full decoded response equals the pre-change response | holdout |
| AC-9 | Store raises TimeoutError while reading R | Build radar | TimeoutError propagates | unit |
| AC-10 | One lineage with c0 in W40 and growth successor c1 in W41, R on October 1 rejected and S on October 8 promoted | GET radar | S supplies status promoted | holdout |
| AC-11 | Same two-period fixture with no other candidates | Read decision query parameters | Zero SELECTs for R | unit |

Must not change: Latest decision, fresh reads and complete ordered payload (AC-5, AC-6, AC-8).
