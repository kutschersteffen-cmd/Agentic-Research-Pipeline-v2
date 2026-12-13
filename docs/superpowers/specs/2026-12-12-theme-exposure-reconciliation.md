# A03 · Prevent replay inflation and expose overlap bounds

Status: Proposed for owner merge · 12 December 2026 · Agentic Research Platform v2
Slug: `theme-exposure-reconciliation`
Implementation risk: `risk:high` · Spec baseline: `9144a92`

## Decisions proposed for approval

P1. Build on A05. Analysts need an idempotent company revenue estimate and a way to see the uncertainty when several activities may describe the same sales. Preserve the existing additive default for distinct activities in theme-company-exposure AC-4, AC-17 and AC-19. Offer a conservative view through an optional query parameter. Never treat equal percentages as evidence of duplication.

## Contract

GET /api/themes/runs/{run_id}/exposure in backend/arp/api/routers/themes.py and backend/arp/research/company_exposure.py. Add overlap=additive (default) or bounds. Both modes first reconcile raw company_matches **within** the run, exact company _key and nonempty activity_id. Collapse identical JSON objects ignoring member order, retaining the first and preserving array order. Treat JSON numbers 0.40 and 0.4 as equal. Compare the entire match. Reordered input must not select a winning revision. Any nonidentical versions under one activity ID, including opposite verdicts, are a conflict. An included match with absent, null or empty activity ID also conflicts. For display normalize absent or null IDs to the empty string before building activities.

For a conflict keep one copy of each distinct match visible, preserve the pre-existing non-revenue momentum calculation, set needs_check true, tier unresolved and role, share, share_low, share_high and share_basis null for that company. Append unresolved after out in tier order using existing secondary sorting. Do not modify the stored run. Verify consumers tolerate unresolved before release. Corrections come from a new source run, never last-write-wins.

Bounds mode applies to two or more distinct included numeric contributions. By requesting it, the caller asserts a common company revenue denominator and period. The current payload cannot independently verify this. Prohibit using this view for mixed bases or portfolio totals pending source lineage. Use maximum of individual lower endpoints and minimum of 1 and sum of upper endpoints, substituting the point value separately for each missing endpoint. Suppress point share, set needs_check true, tier unresolved, role and share_basis null. If any included activity lacks a numeric share alongside two or more numeric ones, return the conflict representation instead. Keep zero or one numeric contribution unchanged. Apply current four-place rounding after aggregation. Regenerate API clients.

## Fixtures

Use backend/tests/test_company_exposure_api.py match shapes, default thresholds 0.70, 0.50, 0.05. Unless specified, R has one company X and an included reported activity A, share 0.40, estimate significant, no review flags. B is a different activity, reported share 0.30. A replay is an exact copy. Check every GET without writing historical data. If rolling back, pause affected exports rather than publish known duplicates.

## Glossary and decisions

Unresolved is an output tier, not a workflow state. No new UI path. Bounds quantify possible union under common-denominator assumptions, not statistical confidence.

## Slices

A03 supersedes A05 AC-10 and AC-11 for identical replays. Replace those two expectations with AC-1 and AC-2 below when S1 lands. Retain the distinct-activity regressions.

S1 · Reconcile replays and conflicts in both modes' shared calculation before introducing the parameter. AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-12, AC-13, AC-15, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27. Use A plus A with 0.50 wherever revised A appears.
S2 · Add bounds parameter and regenerate clients. AC-8, AC-9, AC-10, AC-11, AC-14, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-28, AC-29, AC-30, AC-31, AC-32. GET bounds means overlap=bounds.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Fake store with A repeated across two result records | GET default | X share is 0.4 | unit |
| AC-2 | Three copies of A in one record | GET default | X activities length is 1 | holdout |
| AC-3 | A plus same ID with share 0.50 | GET in either input order | X share is null | holdout |
| AC-4 | A plus exclusion under A | GET default | X needs_check is true | holdout |
| AC-5 | A plus revised A | GET default | X retains two activities | holdout |
| AC-6 | X with revised A and Y with no matches | GET default | Ordered tier list is [out,unresolved] | holdout |
| AC-7 | A and B | GET default | X share is 0.7 | holdout |
| AC-8 | A and B | GET overlap=bounds | X share is null | holdout |
| AC-9 | A and B | GET overlap=bounds | X lower and upper pair is [0.4,0.7] | holdout |
| AC-10 | A and B with B modelled at 0.30 with limits 0.20 and 0.50 | GET overlap=bounds | X bounds are [0.4,0.9] | holdout |
| AC-11 | A at 0.8 plus B at 0.6 | GET overlap=bounds | X upper is 1.0 | holdout |
| AC-12 | A and B with identical 0.40 percentages | GET default | X share is 0.8 | holdout |
| AC-13 | X and Y each have A | GET default | Shares by company are X 0.4 and Y 0.4 | holdout |
| AC-14 | A and B | GET overlap=guess | HTTP 422 | holdout |
| AC-15 | A with empty activity_id | GET default | X tier is unresolved | holdout |
| AC-16 | A and B | GET overlap=bounds | X tier is unresolved | holdout |
| AC-17 | Conflicting A versions | GET bounds | Tuple (share_low,share_high,role,share_basis) is all null | holdout |
| AC-18 | A and B plus included C with label only | GET bounds | X share_high is null | holdout |
| AC-19 | Only A | GET bounds | Decoded payload equals default | holdout |
| AC-20 | A and B | GET bounds | X needs_check is true | holdout |
| AC-21 | A and B | GET bounds | X role and share_basis are both null | holdout |
| AC-22 | A replay | GET default twice | Stored results equal the pre-request snapshot | holdout |
| AC-23 | A without activity_id | GET default | X tier is unresolved | holdout |
| AC-24 | A without activity_id | GET default | First activity_id is the empty string | holdout |
| AC-25 | A plus a replay with JSON keys reversed | GET default | One activity remains | holdout |
| AC-26 | A plus A differing only in adjudicator_rationale | GET default | X tier is unresolved | holdout |
| AC-27 | Conflicting A versions with extracted RD intensities 0.2 and 0.6 and no other signals | GET default | X momentum is 0.6 | holdout |
| AC-28 | A plus replay of A plus B | GET bounds | Bounds are [0.4,0.7] | holdout |
| AC-29 | A and modelled B at 0.3 with low 0.2 and no upper | GET bounds | Bounds are [0.4,0.7] | holdout |
| AC-30 | A and B plus included C with label only | GET bounds | X tier is unresolved | holdout |
| AC-31 | A and B plus included C with label only | GET bounds | X share_low is null | holdout |
| AC-32 | Only label-only C with significant estimate | GET bounds | Decoded payload equals default | holdout |

Must not change: Additive distinct activities (AC-7, AC-12), issuer separation (AC-13) and stored history (AC-22).
