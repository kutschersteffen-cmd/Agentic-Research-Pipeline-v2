# A04 · Keep proposal identities distinct across observation and review

Status: Proposed for owner merge · 12 December 2026 · Agentic Research Platform v2
Slug: `vote-observation-identity`
Implementation risk: `risk:high` · Spec baseline: `9144a92`

## Decision proposed for approval

P1. Protect new proxy_voting observations and their proposal-based review targets. The audit produced vote:M:3_a for both 3/a and 3 a. The old sanitizer could replace any unsafe character with underscore, so historical underscores cannot be presumed literal. Prefer leaving ambiguous historical proposals unlinked to guessing. No migration or recasting of votes.

## Contract

In backend/arp/db/to_observations.py generate vote:<meeting>:<proposal>. Accept nonempty strings and nonnegative JSON integers (excluding booleans). Numeric 0 and string "0" are equivalent. Missing, null, empty string and other invalid segments yield no observation and no proposal target. Convert accepted identifiers to text without trimming, case folding or Unicode normalization. For each segment preserve only ASCII letters, digits, dot and hyphen. Encode every other byte of UTF-8 as % followed by two uppercase hex digits, **including underscore, percent and colon**. No second decode. Existing _segment behavior for themes stays unchanged. These keys satisfy backend/arp/db/field_ensure.py and the fields CHECK. Use one encoder for vote_field_id, to_observations and review_target. Preserve existing explicit field-only payloads. When a proposal and explicit field_id coexist require exact agreement or return no target. Do not silently downgrade to the old sanitizer.

Apply to new writes and lookup by raw proposal. In backend/arp/db/observations.py guard proposal queueing before the existing observation_id fallback or coalesce. A proposal with a mismatched supplied observation ID, conflicting field_id, or prior queue item for another raw proposal must be rejected atomically with ValueError("vote_identity_conflict"). Validate company, run and canonical field. Any proposal with no matching canonical observation, even if its item key equals the company ID, is rejected with the same error. Never reuse an ambiguous old link. Do not alter unrelated whole-record reviews. The meeting ledger, ballot execution, historical row migration and policy logic are outside this adapter change.

## Compatibility and release

Preflight read-only counts of legacy vote fields containing underscores and existing percent signs, linked reviews and raw identifiers available. Block rollout if existing percent-encoded-looking IDs come from other writers, or if an active key consumer still assumes the old encoding. Compare replay on a disposable snapshot. After writes, a rollback must suspend proxy observation imports and proposal relinking until compatible readers are restored. No bulk rewrite.

## Fixtures and glossary

Use backend/tests/test_to_observations.py shapes, meeting M, proposal 3/a by default. Seed Postgres tests with one run and company unless specified. In isolated fixtures use to_observations("proxy_voting", ...) and insert the resulting field observations under those exact keys, then use queue_item and inspect ReviewItem and ReviewItemObservation in a separate transaction. For atomic rejection tests (especially AC-11 and AC-22), catch ValueError inside a savepoint. Flush, expire cached objects and compare full review and link snapshots including payload within the same transaction before any rollback. A failed transaction that cannot be inspected fails the test. For successful writes use the separate transaction described above. These are unit and integration checks in the public repo. Independent API holdouts are owed when there is a supported external proxy write route. Do not invent a live endpoint. Source identity is the ordered raw pair. Queue identity includes run and company. No new workflow status or UI path.

## Slices

S1 · One implementation PR covering AC-1 through AC-28.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | M and 3/a | Convert proxy result | field_id is vote:M:3%2Fa | unit |
| AC-2 | M and 3 a | Convert proxy result | field_id is vote:M:3%20a | unit |
| AC-3 | M and 3_a | Convert proxy result | field_id is vote:M:3%5Fa | unit |
| AC-4 | M and literal 3%2Fa | Convert proxy result | field_id is vote:M:3%252Fa | unit |
| AC-5 | Meeting M:1 and proposal ä | Convert proxy result | field_id is vote:M%3A1:%C3%A4 | unit |
| AC-6 | M1 and 3 with vote for | Convert proxy result | field_id is vote:M1:3 | unit |
| AC-7 | Theme activity a b:c | Convert theme | field_id is theme:a_b_c | unit |
| AC-8 | Both 3/a and 3 a in one run | Persist the two observations | Two distinct vote field IDs exist in Postgres | unit |
| AC-9 | Same two observations | Resolve review for 3/a | Linked observation has field vote:M:3%2Fa | unit |
| AC-10 | Only legacy vote:M:3_a exists | Queue proposal 3/a without observation ID | ValueError message is vote_identity_conflict | unit |
| AC-11 | Both observations and an existing link for 3/a | Requeue same item key for 3 a | Full review and link snapshots are unchanged | unit |
| AC-12 | Explicit vote:M:3_a and proposal 3/a | Resolve review_target | Result is None | unit |
| AC-13 | Explicit ID of another company’s observation | Queue proposal | ValueError message is vote_identity_conflict | unit |
| AC-14 | Existing legacy vote:M:3_a | Ingest a fresh 3/a observation | Original persisted legacy observation is unchanged | unit |
| AC-15 | Missing meeting_id | Convert proxy result | Zero observations are produced | unit |
| AC-16 | M and 3/a | Encode then decode the segments once as UTF-8 | Recovered pair is exactly M and 3/a | unit |
| AC-17 | Explicit field-only payload vote:M1:3 | Resolve review_target | First element is vote:M1:3 | unit |
| AC-18 | M and numeric 0 | Convert proxy result | field_id is vote:M:0 | unit |
| AC-19 | M and string 0 | Resolve proposal target | First element is vote:M:0 | unit |
| AC-20 | Empty proposal number | Convert proxy result | Zero observations | unit |
| AC-21 | Missing or empty meeting_id | Resolve proposal target for each case | Each target is None | unit |
| AC-22 | Company-keyed proposal with no matching observation and two unrelated review rows | Queue and inspect links after rejection | Zero new links | unit |
| AC-23 | Both observations and existing link for 3/a | Requeue same key for 3 a | ValueError message is vote_identity_conflict | unit |
| AC-24 | Canonical 3/a exists but explicit field is vote:M:3_a | Queue proposal | ValueError message is vote_identity_conflict | unit |
| AC-25 | Supplied observation belongs to another run | Queue proposal | ValueError message is vote_identity_conflict | unit |
| AC-26 | Supplied observation belongs to 3 a in same run and company | Queue proposal 3/a | ValueError message is vote_identity_conflict | unit |
| AC-27 | Two review-routed observations in one company | Queue a company-keyed whole record without proposal | Exactly those two IDs linked | unit |
| AC-28 | No matching observation in run | Queue a proposal with company item key | ValueError message is vote_identity_conflict | unit |

Must not change: Simple identifiers, theme sanitization, legacy data and field-only handling (AC-6, AC-7, AC-14, AC-17).
