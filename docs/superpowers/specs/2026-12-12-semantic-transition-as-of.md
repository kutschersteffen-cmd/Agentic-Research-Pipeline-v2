# A01 · Exclude future transition assessments from dated results

Status: Proposed for owner merge · 12 December 2026 · Agentic Research Platform v2
Slug: `semantic-transition-as-of`
Implementation risk: `risk:high` · Spec baseline: `9144a92`

## Decision and scope

P0. A research analyst must be able to reproduce the transition score known at a cutoff. The audit returned February's 75 on January 15. Use the existing valid_from (run.created_at) as the sprint contract. This fixes look-ahead relative to that timestamp. It cannot certify publication-time backtests when creation precedes release. Keep those blocked until release timestamps are verified.

## Contract

POST /api/semantic/query/facts. In backend/arp/platform/semantic/query_engine.py pass the cutoff through the TransitionSource port in ports.py to backend/arp/domains/transition/semantic.py. Apply it before selecting a company's newest finished non-trial run. Compare instants in UTC, inclusive, using run ID descending for ties. Date-only means UTC midnight. Reject invalid or offsetless timestamp inputs on dated transition requests with HTTP 422. With no cutoff keep existing latest semantics. Do not select older rows to fill a missing metric in the chosen assessment.

Apply to all five _TP_METRICS and every caller of _gather. For aggregates use the earlier of the explicit cutoff and the holding snapshot date at UTC midnight when supplied. Preserve grants and trust floors. Transition facts have no period_end. A period filter makes them ineligible without suppressing ordinary facts. Do not rewrite history. If the fix must be withdrawn, suspend dated transition reporting pending reconciliation.

## Fixtures

Seed persisted finished runs and companies in an isolated Postgres test stack before querying. Mirror backend/tests/test_semantic_query.py assessed, including unresolved K3 on main. For aggregate cases POST /api/semantic/query/aggregate-holdings with portfolio_ids [p1], metric_id tp_walk_share_pct, one EUR 100 holding in K1 and the holdings grant unless denied. K1 and K2 mean resolved company UUIDs. Times are UTC midnight in 2026. Finished January 1 old scores K1 at 11. February 1 main scores both at 75. March 1 trial scores K2 at 99. Ask for tp_walk_share_pct with default trust unless specified. One field and K1 unless specified. Read provenance.missing_count.

## Glossary and decisions

Knowledge cutoff is inclusive. Fiscal period and time of observation remain separate. No new persisted workflow or UI journey.

## Slices

S1 · One implementation PR covering AC-1 through AC-20.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | January 15 as_of | Query K1 | Only value is 11 | holdout |
| AC-2 | January 15 as_of | Query K1 | Only source is run:old | holdout |
| AC-3 | December 31 2025 as_of | Query K1 | provenance.missing_count is 1 | holdout |
| AC-4 | January 15 as_of | Query K2 | rows is empty | holdout |
| AC-5 | 2026-02-01T01:00:00+01:00 | Query K1 | Only value is 75 | holdout |
| AC-6 | 2026-01-31T23:59:59Z | Query without company_ids | Only pair is K1 with 11 | holdout |
| AC-7 | No cutoff | Query without company_ids | Pairs are K1 with 75 and K2 with 75 | holdout |
| AC-8 | 2026-01-15T00:00:00 without offset | Query K1 | HTTP 422 | holdout |
| AC-9 | period_end 2025-12-31 plus an authorized ordinary field for K1 with value 4 at that period | Query both fields | Only the ordinary value 4 is returned | holdout |
| AC-10 | January 15 snapshot and explicit February 1 cutoff | Gather transition facts for K1 for the snapshot | Only value is 11 | unit |
| AC-11 | January 15 as_of and a newer finished April run scoring K1 at 90 | Replay query | Only value is 11 | holdout |
| AC-12 | Two eligible January 1 runs old and z scoring 11 and 12 | Query January 15 | Only value is 12 | holdout |
| AC-13 | February run lacks tp_walk_share_pct but carries another transition metric | Query K1 on February 2 | rows is empty | holdout |
| AC-14 | as_of 2026-01-15 plus a noon January 15 run scoring 30 | Query K1 | Only value is 11 | holdout |
| AC-15 | as_of 2026-02-30 | Query K1 | HTTP 422 | holdout |
| AC-16 | January 15 snapshot and February 1 as_of | Aggregate p1 | value is 11 | holdout |
| AC-17 | February 1 snapshot and January 15 cutoff supplied directly at source boundary | Gather K1 transition facts | Only value is 11 | unit |
| AC-18 | January 15 as_of and trust_floor published | Query K1 | rows is empty | holdout |
| AC-19 | local_client with viewer-a from backend/tests/test_semantic_query.py | Aggregate p1 without holdings grant | HTTP 403 | unit |
| AC-20 | Both runs contain all five non-null TP_COLUMNS defined in backend/arp/domains/transition/semantic.py | Query K1 for all five IDs at January 15 | Five rows have source run:old | holdout |

Must not change: Latest non-trial results (AC-7) and ordinary period facts (AC-9).
