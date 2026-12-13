# A05 · Group company matches once per exposure request

Status: Proposed for owner merge · 12 December 2026 · Agentic Research Platform v2
Slug: `theme-exposure-index`
Implementation risk: `risk:normal` · Spec baseline: `9144a92`

## Decision and scope

P1. Accelerate GET /api/themes/runs/{run_id}/exposure without changing any financial result. Land before A03. In backend/arp/research/company_exposure.py replace repeated full scans with one request-local grouping by exact _key. Extend each group in source order. Keep load_companies authoritative and preserve repeated matches for A03 to reconcile separately. Retain the existing tier, rounding and sort logic. No persistent or cross-request cache.

## Measurement

Use a dedicated benchmark test in backend/tests. Generate 250, 1000, 2000 and 4000 companies named C0 onward with string IDs starting at 0. One result per company with one included Solar activity a, significant estimate, reported 0.4. Use in-memory store, theme manifest, no theme.json, thresholds 0.9/0.5/0.1. Compare load_run_exposure including grouping and sort to a frozen nested-scan reference using identical row math. Exclude fixture creation. One warm-up, then five paired alternating runs per size, monotonic high-resolution timer, median per variant. Attach raw times and peak allocations from a separate tracemalloc run. Controlled performance check outside shared CI. Audit reference 916.82 vs 35.02 ms at 4000 is illustrative.

## Glossary and decisions

Use pre-change commit 9144a92 and API thresholds 0.70/0.50/0.05. Fixture G refers to backend/tests/test_company_exposure_api.py and the theme-company-exposure spec. Comparison is decoded JSON including array order. No new workflow.

## Slices

S1 · One implementation PR covering AC-1 through AC-11.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Fixture G | GET exposure | Decoded response equals pre-change fixture response | holdout |
| AC-2 | Fake store with two records for one company separated by another company with distinct activity IDs a then b | GET exposure | Company activity IDs are [a,b] | unit |
| AC-3 | Listed company with no matching result | GET exposure | activities is [] | holdout |
| AC-4 | Unlisted company in stored results | GET exposure | Zero rows for that company | holdout |
| AC-5 | Unknown run | GET exposure | HTTP 404 | holdout |
| AC-6 | Four benchmark sizes | Compare full outputs to reference | Zero mismatches across all four sizes | unit |
| AC-7 | 4000 companies under measurement protocol | Divide reference median by grouped median | Ratio is at least 3.0 | unit |
| AC-8 | 4000 rows in a counting iterable | Load exposure once | At most 4000 source rows yielded | unit |
| AC-9 | Same run updated by committed test fixture replacement between requests from reported 0.4 to 0.5 | Repeat GET | New share is 0.5 | holdout |
| AC-10 | One result with two identical reported 0.4 matches for a | GET exposure | Activity IDs are [a,a] | holdout |
| AC-11 | Same duplicate fixture | GET exposure | Share is 0.8 | holdout |

Must not change: Existing response shape, values and ordering for Fixture G (AC-1) and unknown-run response (AC-5).
