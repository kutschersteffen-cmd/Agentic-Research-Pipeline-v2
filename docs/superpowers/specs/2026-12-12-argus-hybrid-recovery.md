# A02 · Recover hybrid retrieval after temporary failures

Status: Proposed for owner merge · 12 December 2026 · Agentic Research Platform v2
Slug: `argus-hybrid-recovery`
Implementation risk: `risk:normal` · Spec baseline: `9144a92`

## Decision and scope

P1. A temporary embedding failure currently disables hybrid retrieval across the process. Analysts should receive lexical results during an interruption and recover automatically. Use a proposed fixed 30-second cooldown measured from failure completion on a monotonic clock. No background retries or new service.

## Contract

In backend/arp/retrieval/select_evidence.py replace the global disabled flag with per-process recovery keyed by configured embed_model. Failures for the same model share the window across stores. Only exceptions escaping hybrid fusion count. Preserve existing internal model fallbacks. At or after expiry allow one recovery attempt. Concurrent requests use lexical fallback without waiting. Retry failure starts a new window. Ignore stale in-flight outcomes from earlier generations. A cancelled probe must release its lease and rearm cooldown without swallowing cancellation. Never hold a lock during inference.

Extend explain with hybrid_status values disabled, no_store, recovered, healthy, error, cooldown or probing. Disabled takes precedence over missing store. Method remains the actual ranking method. For the fusion exception warning emit only the constant message "Hybrid fusion unavailable" plus the exception class truncated to 64 characters. Never log the exception message or add it to explain. Preserve ranking contracts for successful requests. No live model or UI changes.

## Fixtures and verification

Follow backend/tests/test_hybrid_retrieval.py. In unit tests freeze time, enable hybrid with a store, require_hit false, no reranking, max_chunks 1. Lexical top is lex for capex. Stub fused top semantic. A fails with TimeoutError at t=0 then succeeds unless stated. B is a separate embed_model. Use barriers for concurrency. No sleeps. Replace the audit's immediate retry assumption with the explicit time boundary below.

## Glossary and decisions

Add retrieval state model under backend/tests/state_models with H1–H4, COVERS, SYNC and corresponding temporary mutants in backend/scripts/state_model_mutants.py. Require caught for each ID. No production mutation.

## Slices

S1 · One implementation PR covering AC-1 through AC-26.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | A at t=0 | Search fails during fusion | Only hit is lex | unit |
| AC-2 | Same failure | Read explain | hybrid_status is error | unit |
| AC-3 | A after failure | Search at 29.999 seconds | hybrid_status is cooldown | unit |
| AC-4 | A after failure | Search at 30 seconds | Only hit is semantic | unit |
| AC-5 | A after successful recovery | Search at 31 seconds | hybrid_status is healthy | unit |
| AC-6 | A down at t=0 | Search B at t=1 | Only hit is semantic | unit |
| AC-7 | A fails again at 30 | Search A at 59 | hybrid_status is cooldown | unit |
| AC-8 | Recovery attempt held open at 30 | Start seven more searches before releasing it | Seven traces report probing | unit |
| AC-9 | Hybrid disabled even after an A error | Search with a store | Only hit is lex | unit |
| AC-10 | Hybrid enabled without store | Search | Only hit is lex | unit |
| AC-11 | H1: any sequence before cooldown expiry | Search affected model with hybrid and store | Zero outbound fusion attempts during the window | unit |
| AC-12 | H2: any sequence of overlapping retries | Observe simultaneous recovery attempts per model | Maximum is one | unit |
| AC-13 | H3: stale pre-failure success during cooldown | Complete that earlier request | Next eligible search before expiry reports cooldown | unit |
| AC-14 | Recovery cancelled at 30 | Search again with healthy stub at 60 | Only hit is semantic | unit |
| AC-15 | Healthy model with no prior failures | Run existing deterministic hybrid fixture | Ranked chunk IDs equal the pre-change baseline | unit |
| AC-16 | Failed A at t=0 | Inspect explain.method | bm25 | unit |
| AC-17 | A succeeds exactly at 30 | Inspect hybrid_status | recovered | unit |
| AC-18 | Hybrid disabled without a store | Inspect hybrid_status | disabled | unit |
| AC-19 | Hybrid enabled without a store | Inspect hybrid_status | no_store | unit |
| AC-20 | Recovery attempt held open at 30 | Read the seven concurrent results before release | All seven return lex | unit |
| AC-21 | Store one failed on A at 0 | Search A on store two at 1 | hybrid_status is cooldown | unit |
| AC-22 | H4: an earlier generation fails after recovery | Search immediately after late failure | hybrid_status is healthy | unit |
| AC-23 | Recovery cancelled at 30 | Inspect caller result | Original cancellation propagates | unit |
| AC-24 | Recovery cancelled at 30 | Search at 59.999 | hybrid_status is cooldown | unit |
| AC-25 | TimeoutError message contains DOC_SENTINEL | Inspect warning and explain | Zero occurrences of DOC_SENTINEL | unit |
| AC-26 | TimeoutError on A | Read fusion warning message | Exactly Hybrid fusion unavailable TimeoutError | unit |

Must not change: Disabled and no-store behavior and successful rankings (AC-9, AC-10, AC-15).
