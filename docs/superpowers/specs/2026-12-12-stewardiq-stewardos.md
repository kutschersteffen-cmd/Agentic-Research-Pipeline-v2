# StewardIQ with the StewardOS screens: ProxyBeacon, What-If, Issuer 360, Engagements, Review Queue

Status: Draft 2026-12-12, waiting for the owner (spec-critic: 3 rounds, 83 findings, all fixed)
Slug: `stewardiq-stewardos`
Risk: slices 1 and 5 `risk:high` (new tables or columns, one Alembic revision each); slices 2–4 and 6–8 `risk:normal`
Size: `XL`, eight slices, one PR each. Each slice PR says `Spec: stewardiq-stewardos` and runs the Acceptance rows of
its slice (Slice column). A row of a later slice is skipped, not failed, until that slice is on `main`.

## Summary

The branch `feat/stewardos-proxybeacon-integration` (review 2026-12-12, project file
`stewardos-review-b405bdf/REVIEW.md`) built a second stewardship app, StewardOS, next to v2. Its code cannot be merged,
but its screens are better than ours. The owner decided to use **all StewardOS screens and replace the StewardIQ
screens they cover**. This spec rebuilds those screens inside v2 StewardIQ, in the A1+ B design (Marine and
Schneeweiß), on v2's own store, auth, four-eyes rule and policy versions, for stewardship analysts and approvers:

| StewardOS screen | v2 route | Replaces |
|---|---|---|
| ProxyBeacon: Ballots and grounding, SEC lab, Policy and backtest (incl. split voting per client mandate), Shadow and audit | `#/proxybeacon`, `/lab`, `/policy`, `/shadow` | Client overlay (`#/stewardship/mandates`); adds the voting step v2 lacks |
| What-If Simulator | `#/whatif` | new |
| Issuer 360 Ledger | `#/issuer360/<company_uuid>` | Issuer War-Room (`#/issuerWarRoom`) |
| Engagements (with the Thematic Universe Builder) | `#/engagements`, `#/engagements/universes` | Engagement (`#/engagement`), Priority worklist (`#/stewardship/workbench`), Selection Workbench (`#/selection`) |
| Review Queue | `#/stewardship/review` | new |

Screens without a StewardOS counterpart: Drafting, Reporting and RFP Answers stay; **Triage Inbox and Portfolio
Monitor are removed** (owner card 2026-12-12 23:25 Berlin); the four-eyes items the Triage Inbox ratifies today move
into the Review Queue.

The voting step underneath ProxyBeacon is **recommendation only**: versioned voting guidelines (`voting_guidelines`),
a deterministic engine with a rule trace, governance facts with grounded quotes from proxy statements, human sign-off
under the four-eyes rule, a hash-chained audit trail, a what-if preview, a shadow comparison with votes already filed
(N-PX), split directions per client mandate, and exports. Nothing is sent to a voting platform (v2 removed
proxy-voting execution; this spec does not bring it back).

## Basis

- Owner requests 2026-12-12 (Berlin): 22:14 "erstelle einen spec mit allen guten ideen zum import nach v2 StewardIQ";
  22:21 card: delete the branch, port the good parts through the factory; 23:08 "selection workbench goes out";
  23:12 "Wir sollten alle screens von Stewardos nutzen, und die bisherigen ersetzen"; 23:25 card: keep only Drafting,
  Reporting and RFP Answers of the screens without a counterpart. Owner target for StewardIQ (2026-12-07): controls of
  research and recommendations against policy and guidelines; a US vote research and recommendation system as a
  shadow system in 2027.
- Only screens and ideas come from the branch; **no code, data or catalogue is copied from it** (its review found
  header-spoofable auth, self-approved overrides, an audit hash that skips fields, invented "verbatim" quotes for real
  companies and a catalogue comment naming a real asset manager).
- The positions are v2's own illustrative draft `backend/arp/stewardship/data/house_voting_policy_draft.json` (46
  positions, "common institutional-investor practice, not an approved house policy"), already on `main`; issue
  categories and titles come from `policy_issue_catalogue.json` next to it. Both stay unchanged. The compiled
  `house_voting_policy_draft.graph.json` is not used by the engine.
- Mockup of the result: https://claude.ai/artifact/Lxz1yV2EYHTpUe466xpHVA ("StewardIQ mit allen StewardOS-Screens",
  sample data, fictional companies), built on the A1+ B app prototype https://claude.ai/artifact/BwEg2BbLoN3sfQbqjFZLUJ.
  Where text and mockup differ, this text wins. The mockup shows holdings, WACI, business segments, an ESG trend and
  news on Issuer 360 and exposure, WACI and financed emissions on universes; v2 has no source for these on those
  screens, so this spec leaves them out (Issuer 360 links the Company ledger instead).
- Existing v2 pieces this builds on: the War-Room API (`GET /api/stewardship/issuers`, `/issuers/{uuid}/warroom`,
  `/history`, `/brief`), engagement records (`/api/engagement/records…`), the worklist (`GET /api/stewardship/worklist`),
  engagement programmes (`/api/stewardship/programmes…`), client mandates and exceptions
  (`/api/stewardship/mandates…`), outreach drafts (`/api/stewardship/drafts…`) and `PolicyStore`. Their routes stay;
  only the screens that used them change, unless a slice says otherwise.

## What we take from the branch, and what we leave

| Idea on the branch | Here |
|---|---|
| House policy catalogue with thresholds and rationale | Taken, from v2's own draft, as `PolicyStore` policy `voting_guidelines` |
| Deterministic policy engine with rule trace | Taken, `arp/stewardship/voting.py`, pure functions |
| Governance facts with source quote | Taken, with `arp.grounding.is_grounded`; ungrounded facts never decide |
| Recommendation states and human sign-off | Taken, with v2's four-eyes rule (`domains/stewardiq/rbac.check_approval`) |
| ProxyBeacon: three-column ballots, SEC lab, policy and backtest, shadow and audit | Taken, `#/proxybeacon` with four tabs |
| SHA-256 audit chain | Taken and fixed: hash over every column, written under an advisory lock |
| What-If Simulator | Taken, `#/whatif`, on the preview endpoint |
| Shadow agreement (policy vs. filed votes) | Taken, Shadow and audit tab |
| Split voting per client mandate | Taken, as client exceptions of a new type `voting_override` (slice 5) |
| Peer benchmark | Taken, in the item detail and the source column |
| Stalled engagement escalates to a vote against the chair | Taken via `stewardship.engagement_escalation` and `stw_engagements.escalation_stage` |
| Issuer 360 Ledger | Taken, on the War-Room API plus upcoming votes |
| Engagements with objectives, dialogues and a thematic universe builder | Taken, on engagement records, the worklist and engagement programmes |
| Review Queue | Taken, over v2's existing four-eyes items |
| Exports: decisions CSV, split CSV, SRD II significant votes | Taken |
| Separate app, DB, Alembic chain, auth, React app | Left: v2 has them |
| Header-based demo actors, Chinese-wall RLS scopes | Left: v2 auth and roles apply |
| OPA/Rego, LangGraph, YAML policy DSL drafted by a model | Left: Python engine, parameters edited in a form |
| Shock engine | Left: world graph (arp-lab) |
| Seed data of 16 real companies with invented facts | Left: demo facts come only from real filings (slice 2) |

## Decisions taken (defaults; the owner can change them in a word)

1. **Recommendation only.** No route, button or export sends a vote anywhere.
2. **Twelve automatic checks in slice 1** (table "Checks"). Positions without a check never change a direction on
   their own; they show in the trace as `not_checked` when they cover the item (see "Coverage").
3. **Direction.** Any check `fired` → `against`. Else any check `missing`, or a covering position (see "Coverage")
   with action `case_by_case` or `escalate` → `refer`. Else, for kind `other`, management's recommendation (null, i.e.
   N-PX "none", → `refer`). Else `for`. Covering positions without a check and with action `for`, `against` or
   `abstain` never change the result; they only show as `not_checked`. A director election with no `roles` fact runs
   only the checks for every director, and every role-dependent check shows as `missing` (reason "roles"), which makes
   it `refer`.
4. **Who may do what.** `analyst` and `approver` evaluate, add facts, fetch proxy statements and request overrides;
   only `approver` approves, rejects overrides and activates guideline versions. An approver may not approve a
   recommendation whose `evaluated_by` they are or whose override they requested. `evaluated_by` changes only when an
   evaluation changes the row. The reserved actor `model` can never approve.
5. **Approved is final.** Re-evaluating skips `approved` and `override_requested` items. A newly activated guideline
   version applies from the next evaluation.
6. **Demo data lives in this repo.** Slice 2 commits the 2026 proxy statements (DEF 14A) of Kinder Morgan (meeting
   2026-05-13) and Nucor (2026-05-14) as downloaded from EDGAR, plus their extracted facts, under
   `data/voting/proxy_2026/`. Both meetings already have filed votes in `data/voting/npx_urth/urth_npx_2026-06-30.csv`.
   `backend/scripts/e2e_stack.sh up` loads the N-PX ledger (slice 1) and these facts (slice 2), so the demo and the
   tests need no model call.
7. **Navigation.** StewardIQ's sidebar gets fixed groups like Argus (see "Navigation"). Each slice adds its screens
   and removes the screens it replaces; old addresses redirect to the new screen.
8. **Parameters the checks don't name are ignored in slice 1** (for example `chair_counts_as`,
   `markets_with_higher_threshold`, `target_by_theme`); `mandates` is the raw count of board seats.
9. **The SEC lab fetches the newest DEF 14A on or before the meeting date** for the meeting's company; there is no
   year or form picker (the mockup's are left out).
10. **A voting override applies to every meeting**, not only to companies the client mandate holds (v2 cannot yet
    tie a vote meeting to a mandate's holdings). Only adopted overrides (decision `adopt`) count.
11. **What-If never saves.** It previews; saving stays on Policy and backtest.
12. **The Review Queue lists, it does not add states.** Its buttons call the existing approve, reject, activate and
    decide routes, which keep their own role and four-eyes checks. Evaluated vote recommendations stay in
    ProxyBeacon's "Needs you"; the Review Queue shows only their count with a link.
13. **Removed screens' backend routes stay** where another screen uses them; the selection lifecycle routes
    (`/api/stewardship/lifecycle/…`) and the triage and portfolio-monitor routes stay too (other clients may call
    them); only their pages go.
14. **What the removed pages did and where it goes.** Client overlay: voting rules per mandate move to Policy and
    backtest; pending exceptions of every type are decided in the Review Queue (slice 8); creating the four older
    exception types and the mandate holdings view have no screen any more (their routes stay; between slices 5 and 8
    older exception types can only be decided through the API). Issuer War-Room: every section moves to Issuer 360.
    Engagement page: its "Open a new issue" form and "Trigger & detection scan" go (routes stay; new issues open from
    "Who to engage next"); its issue panel (`components/EngagementIssuePanel.tsx`: next action, escalation lever,
    correspondence, commitments, research and drafting agents, meeting summary, contacts) opens unchanged under an
    issue row of Engagements. Priority worklist: its ranking becomes "Who to engage next"; its filters, notes and
    upload views go. Selection Workbench: programmes become Thematic universes; its lifecycle review screens go.
    Triage Inbox: its queue (`GET /api/stewardship/triage`) and ratify action move into the Review Queue. Portfolio
    Monitor: no successor (owner card 23:25).

## Dependencies

| Slice | Needs on `main` first |
|---|---|
| 1 | nothing |
| 2 | slice 1 |
| 3 | slices 1 and 2 (the rows use fixtures; slice 2's lab route is used by the SEC lab tab) |
| 4 | slice 3 |
| 5 | slice 4 |
| 6 | slice 3 |
| 7 | slices 3 and 6 |
| 8 | slices 4, 5, 6 and 7 |

## Navigation (final state, after slice 8)

`frontend/src/lib/sidebar.ts` gets `STEWARDIQ_GROUPS`, used by `sidebarGroupsFor` for `stewardiq` as `ARGUS_GROUPS`
is for `argus`:

| Group | Links |
|---|---|
| StewardIQ | Overview `#/stewardiq` |
| Engage | Issuer 360 `#/issuer360`, Engagements `#/engagements`, Drafting `#/stewardship/drafting` |
| Vote | ProxyBeacon `#/proxybeacon`, What-If Simulator `#/whatif` |
| Review and report | Review Queue `#/stewardship/review`, Reporting `#/stewardship/reporting`, RFP Answers `#/rfp` |

Slice 3 adds `STEWARDIQ_GROUPS` and the process "Vote" (its steps "SEC lab" and "Ballots and grounding"; "Shadow and
audit" `planned` until slice 4). Each slice adds its links to `WORKSPACES.stewardiq.screens` (so `workspaceOfRoute`
puts its routes under StewardIQ) and to `row` or `more` at their final position. Until slice 8, screens of the table
that are not on `main` yet are left out, and today's StewardIQ screens not yet replaced stay in a last group "More" (Portfolio Monitor, Triage Inbox, Selection Workbench, Issuer War-Room, Client
overlay, Priority worklist, Engagement); each slice takes out the ones it replaces. `WORKSPACES.stewardiq` in
`lib/processes.ts` ends with `screens` = the eight links above (without Overview) in that order, `row` = Issuer 360,
Engagements, ProxyBeacon, Review Queue, `more` = What-If Simulator, Drafting, Reporting, RFP Answers, and the
processes "Engage and draft" (Issuer 360 → Engagements → Drafting), "Vote" (cadence "Per meeting": SEC lab
`#/proxybeacon/lab` → Ballots and grounding `#/proxybeacon` → Shadow and audit `#/proxybeacon/shadow`) and
"Stewardship reporting" (Engagements → Presentations & Reports). `STAGE_TABS` in `pages/steward/common.tsx` ends as
Drafting, Reporting, Review Queue (`review`); from slice 7 `#/stewardship` (no stage) opens Drafting, and the
StewardIQ workspace head button "New engagement →" links `#/engagements`. From slice 8 `alsoWaiting`'s
"stewardship decisions" entry (on the Needs you page) links `#/stewardship/review`.

Redirects (`lib/nav.ts`), each added by the slice that removes the screen:

| Old address (and any path under it) | Lands on | Slice |
|---|---|---|
| `#/stewardship/mandates`, `#/stewardiq/overlay` | `#/proxybeacon/policy` | 5 |
| `#/issuerWarRoom/<rest>`, `#/stewardiq/war-room/<rest>` | `#/issuer360/<rest>` (moved, rest kept) | 6 |
| `#/engagement`, `#/stewardship/workbench` | `#/engagements` | 7 |
| `#/selection`, `#/stewardiq/selection` | `#/engagements/universes` | 7 |
| `#/portfolioMonitor`, `#/stewardiq/monitor` | `#/issuer360` | 8 |
| `#/triage`, `#/stewardiq/triage` | `#/stewardship/review` | 8 |

Every StewardIQ screen in this spec follows the A1+ B rules: no cards except for decisions, a live agent or chat; no
one-sided thick borders; amber (`--arp-amber`) only where a person must act; settled directions in ink; tables of a
fixed layout with a scrollbar rather than wrapping numbers.

## What changes

### Slice 1: guidelines, documents, facts, engine, recommendations (backend)

**Policy.** `config_store.POLICIES` gets `voting_guidelines` with `default` = `house_voting_policy_draft.json` and
`validate` = every position has `issue_id`, `action` in {`for`, `against`, `abstain`, `case_by_case`, `escalate`},
`vote_target`, `parameters` (object) and a non-empty `rationale`; `issue_id`s are unique; 422 with the first problem
otherwise. Saving and activating use `POST /api/stewardship/policies/voting_guidelines/versions` and `…/activate`.
For `voting_guidelines` only, activate needs role `approver` (403 "Requires role 'approver' for activate voting
guidelines") before the existing four-eyes check; other policies keep today's behaviour.

**Tables** (one Alembic revision after the head on `main` at build time, idempotent like the others):

- `vote_documents`: `document_id` PK, `company_id` FK `stw_companies` (null allowed), `title`, `form` (e.g. `DEF 14A`),
  `filed_at`, `source_url`, `sha256`, `text`, `created_at`.
- `vote_governance_facts`: `fact_id` PK, `meeting_id` FK `vote_meetings`, `director_name` (null for company facts),
  `fact_key`, `value_num`, `value_bool`, `value_text`, `document_id` FK `vote_documents` (null allowed), `page`,
  `quote`, `grounded`, `source` (`extraction` | `manual` | `demo`), `created_by`, `created_at`.
- `vote_recommendations`: `rec_id` PK, `item_id` FK `vote_items` (unique), `meeting_id`, `policy_version`,
  `item_kind`, `director_name`, `policy_direction`, `final_direction`, `status`, `trace` (JSONB list of
  `{issue_id, outcome, reason, fact_ids}`), `evaluated_by`, `override_by`, `override_reason`, `approved_by`,
  `approved_at`, `created_at`, `updated_at`.
- `vote_recommendation_events`: `event_id` bigserial PK, `rec_id`, `action` (`evaluate` | `override` |
  `reject_override` | `approve`), `actor`, `actor_role`, `at`, `before` (JSONB), `after` (JSONB), `prev_hash`, `hash`.
  `before`/`after` = the `vote_recommendations` row as JSON (`before` null on the first evaluate). The writer takes
  `pg_advisory_xact_lock` on one fixed key, draws `event_id` from the sequence, then computes `hash` = SHA-256 of the
  canonical JSON of every column except `hash`, `event_id` included (keys sorted, `at` as ISO 8601 UTC);
  `prev_hash` = the `hash` of the event with the next lower `event_id` (`GENESIS` for the first).

**Fact keys** (fixed; others → 422 "Unknown fact key '<key>'; allowed: <the 14 keys in this order>"): company facts
`board_independence_pct`, `controlled_company`, `audit_committee_independence_pct`, `women_on_board_pct`,
`ceo_pay_peer_percentile`, `prior_say_on_pay_support_pct`, `auditor_tenure_years`, `non_audit_to_audit_fee_ratio`,
`issuance_without_preemption_pct`; director facts `independent`, `is_executive`, `mandates`, `attendance_pct`, `roles`
(comma list of `board_chair`, `nomination_committee_chair`, `compensation_committee_chair`, `audit_committee_member`).
The engine uses, per (meeting, director, key), the latest fact with `grounded` true. `grounded` is true only when the
fact has a `document_id` and `is_grounded(quote, vote_documents.text)` holds.

**Item kinds** (from `vote_items.description`, `categories`, `proponent`; case ignored, leading spaces ignored, first
match wins): `director_election` (category `DIRECTOR ELECTIONS`, or description starts with "Elect", "Re-elect" or
"Director:"); the director's name is the text after the last ":"; else after the last 4-digit year; else the text
after the leading words "Election of Directors", "Re-elect", "Elect" and then "Director" (each removed at most once, in
that order, so "Elect Director Anna Berg" → "Anna Berg"), minus a trailing "as Director"; trimmed.
An empty result gives `director_name` null, and then every director check is `missing`. A director fact belongs to
an item when `director_name` is equal after trim and casefold. `say_on_pay` (category `SECTION 14A SAY-ON-PAY VOTES`, or "advisory vote" with "compensation");
`auditor_ratification` ("ratif" with "auditor" or "accounting firm"); `share_issuance` ("issue" or "issuance" with
"shares"); `shareholder_proposal_environmental` | `_social` | `_governance` (proponent `shareholder` or `security
holder`; category `ENVIRONMENT OR CLIMATE` → environmental, `HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE` or `DIVERSITY,
EQUITY, AND INCLUSION` → social, else governance); `other`.

**Checks** (position → applies to → fires `against` when; parameters from the active version; a parameter set to
`null` turns its check into outcome `skipped`):

| Position | Applies to | Fires when |
|---|---|---|
| `board.independence` | election of a director with role `nomination_committee_chair` | `board_independence_pct` < `min_independent_pct` (`controlled_company_min_pct` when `controlled_company`) |
| `board.committee_independence` | election of a director with role `audit_committee_member` and `independent` false | `audit_committee_independence_pct` < `audit_min_independent_pct` |
| `board.overboarding` | every director election | `mandates` > `max_mandates_executive` if `is_executive`, else > `max_mandates_non_executive` |
| `board.attendance` | every director election | `attendance_pct` < `min_attendance_pct` |
| `board.gender_diversity` | election of a `nomination_committee_chair` | `women_on_board_pct` < `min_underrepresented_gender_pct` |
| `board.responsiveness` | election of a `compensation_committee_chair` | 100 − `prior_say_on_pay_support_pct` > `dissent_threshold_pct` |
| `pay.quantum` | `say_on_pay` | `ceo_pay_peer_percentile` > `max_peer_percentile` |
| `audit.non_audit_fees` | `auditor_ratification` | `non_audit_to_audit_fee_ratio` > `max_non_audit_to_audit_ratio` |
| `audit.auditor_tenure` | `auditor_ratification` | `auditor_tenure_years` > `max_auditor_tenure_years` |
| `capital.share_issuance` | `share_issuance` | `issuance_without_preemption_pct` > `max_without_preemption_pct` |
| `stewardship.engagement_escalation` | election of a `board_chair` | a `stw_engagements` row of the meeting's company has `status` `open` or `stalled` and `escalation_stage` `vote_against_management`, `file_or_cofile_resolution` or `public_statement` |
| `general.default_management` | `other` | never fires |

**Trace.** Outcomes are `fired`, `passed`, `missing`, `skipped` and `not_checked`. An applying check whose fact is
missing (or only ungrounded) has outcome `missing`, with the key in its reason; `general.default_management` is always
`passed`; covering positions without a check are `not_checked`. A check needs only its compared key (`board_independence_pct`,
`audit_committee_independence_pct`, `mandates`, `attendance_pct`, …) and, for role-dependent checks, `roles`; a missing
`controlled_company` or `is_executive` counts as false; a missing `independent` makes `board.committee_independence`
`missing` for a director with role `audit_committee_member`. Entries follow the order of the Checks table, then the
`not_checked` positions in draft order. Each entry's `fact_ids` lists every fact of its key(s) for the item, grounded
or not; `positions` in exports keeps the trace order.

**Coverage** (which positions without a check appear as `not_checked`, or make an item `refer`): for a director
election, positions whose `vote_target` is one of the director's `roles`; for `say_on_pay`, targets `say_on_pay` and
`remuneration_policy`; for `auditor_ratification`, `auditor_ratification`; for `share_issuance`, `share_issuance`; for
the shareholder-proposal kinds, `shareholder_proposal_environmental` / `_social` / `_governance`. Targets that are not
roles (`responsible_director`, `overboarded_director`, `low_attendance_director`, `non_independent_committee_members`,
`committee_chair_responsible`, `combined_chair_ceo`) never cover an item in slice 1. So `climate.shareholder_proposals`
and `gov.shareholder_proposals` (`for`) give `for`, `social.shareholder_proposals` (`case_by_case`) gives `refer`.

**Statuses.**

| From | Action (who) | To |
|---|---|---|
| none | evaluate (analyst, approver) | `evaluated` (direction `for` or `against`) or `refer` |
| `evaluated`, `refer` | evaluate again | same or other of the two; unchanged rows write no event |
| `evaluated`, `refer`, `override_requested` | override `{direction ∈ for, against, abstain, withhold; reason ≥ 20 chars}` (analyst, approver) | `override_requested`, `final_direction` = the override |
| `override_requested` | reject override (approver, not `override_by`) | back to the policy result (`evaluated` or `refer`), `final_direction` = `policy_direction`, `override_by` and `override_reason` null |
| `evaluated`, `override_requested` | approve (approver, not `evaluated_by`, not `override_by`) | `approved` |
| `refer` | approve | refused, 409 "A refer recommendation needs an override first" |
| `approved` | anything | refused, 409 "Approved recommendations are final" (evaluate skips it) |

**Routes** (`/api/stewardship/voting`, signed in):

- `GET /meetings?status=open|all&limit=200` → newest first; `company_name` = `stw_companies.name` via
  `vote_meetings.company_id`, else `issuer_name`; fields `meeting_id`, `company_name`, `meeting_date`, `items`,
  `open_items` (no recommendation, or status `evaluated`, `refer` or `override_requested`), `against_items`
  (`final_direction` `against`). `open` = meetings with at least one fact or recommendation and at least one open item;
  ledger-only meetings show only under `all`.
- `GET /meetings/{meeting_id}` → the meeting, its items (`item_id`, `item_number`, `description`, `kind`,
  `director_name`, `management_recommendation`, `recommendation` or null, `filed_votes`) and its facts; each numeric
  company fact carries `benchmark {value, median, percentile, peers}`: peers = the latest grounded fact with the same
  key of each other company whose `stw_companies.sector` is equal, the company itself excluded; `median` of the peers;
  `percentile` = share of peers below the value × 100, rounded; `benchmark` null below 5 peers.
- `POST /meetings/{meeting_id}/evaluate` → `{evaluated, unchanged, skipped_approved, skipped_override, policy_version}`.
- `POST /meetings/{meeting_id}/facts` → one fact (fields as the table); 201 with the stored fact.
- `GET /documents/{document_id}` → `{document_id, title, form, filed_at, source_url, text}`.
- `POST /recommendations/{rec_id}/override`, `/reject-override`, `/approve` → the updated recommendation. A
  `recommendation` in any response carries every `vote_recommendations` column.
- Roles: `GET` routes need `viewer`; every `POST` needs `analyst` or higher (403 "Requires role 'analyst' or higher",
  the existing `require_role` text); approve and reject-override need `approver` (403 "Requires role 'approver' for
  approve vote recommendation" / "… for reject override"); the four-eyes refusal is 403 "Four-eyes rule: <action>
  needs an approver who is not an author" with action `approve vote recommendation` or `reject override`.
- `GET /audit/verify` → `{valid, events, broken_event_ids}`.
- CLI `arp voting load-demo <dir>` loads `<dir>/documents/*.htm` (with `<dir>/documents.json` for company, form, date,
  URL) and `<dir>/facts.json` (facts with document, page and quote) into the tables, idempotently. Each fact names
  its meeting by `isin` + `meeting_date`; the loader resolves that to the N-PX `vote_meetings` row and exits 1 with
  "No meeting for <isin> <date>" or "Several meetings for <isin> <date>" otherwise.

`GET /api/waiting`: `ballots` = recommendations with status `evaluated`, `refer` or `override_requested`; `total`
includes it. `backend/scripts/e2e_stack.sh up` also runs `arp stewardship load-npx data/voting/npx_urth/`.

**State rules** (new model `backend/tests/state_models/test_vote_recommendation.py`): V1 an approved recommendation
never changes; V2 an approver never approves a recommendation they evaluated last or whose override they requested;
V3 after any sequence `GET /audit/verify` is valid; V4 re-evaluation never changes an `override_requested`
recommendation; V5 a `refer` recommendation never becomes `approved` without an override; V6 each evaluate that
changes a row, each override, reject and approve writes exactly one event.

### Slice 2: facts from proxy statements, demo data

A golden schema file `backend/tests/golden/proxy_governance_facts/schema.json` (a `DataPointSchema`: the 9 company keys as fields,
plus `director_<n>_name` and `director_<n>_<key>` for the 5 director keys, n = 1…20, in proxy order) is extracted from a DEF 14A by the existing extraction pipeline. CLI
`arp voting facts --meeting <id> --document <id>` runs it, maps `director_<n>_<key>` back to `director_name` =
`director_<n>_name` (a director field without a name is dropped), and stores each value as a fact with `source` `extraction`,
its page and quote, and `grounded` from `is_grounded`. `data/voting/proxy_2026/` holds the two DEF 14A files as
downloaded, `documents.json`, `facts.json` (made once with that command, then checked by hand) and a README with each
file's EDGAR URL and SHA-256. `e2e_stack.sh up` runs `arp voting load-demo data/voting/proxy_2026/`. The golden set
(`cases.json` + `documents/`) runs in `golden-set.yml` with a path trigger on `arp/stewardship/voting*` and
`backend/tests/golden/proxy_governance_facts/`.

**Companies for the demo meetings.** `arp voting load-demo` also creates, or reuses by ISIN, a `companies` row with a
`cik` identifier for each company in `documents.json` (name, ISIN and CIK from that file) and sets `company_uuid` on
the meetings its facts name, so the lab route and Issuer 360 find them. `GET /meetings` rows carry the field
`company_uuid` from this slice on.

**SEC lab route.** `POST /api/stewardship/voting/meetings/{meeting_id}/lab` (analyst or higher) fetches the newest
DEF 14A filed on or before the meeting date for the meeting's company through `arp.ingestion.edgar.EdgarDocumentSource`
(stored filing first, as that source already does; CIK from the `companies` identifiers of `vote_meetings.company_uuid`),
stores it in `vote_documents` (an existing row with the same `sha256` is reused), runs the same extraction as
`arp voting facts`, and answers `{document_id, title, filed_at, facts_stored, grounded}`. Refusals: 422 "No CIK for
<company name>", 404 "No DEF 14A on EDGAR for <company name> before <yyyy-mm-dd>", 502 "EDGAR could not be reached"
when the source fails and nothing is stored.

### Slice 3: ProxyBeacon, Ballots and grounding, SEC lab

New tab id `proxybeacon` in `App.tsx`, page in `frontend/src/features/stewardiq/proxybeacon/`, exported from the
StewardIQ barrel. `#/proxybeacon` opens Ballots and grounding, `#/proxybeacon/lab` the SEC lab; `?meeting=<id>`
selects a meeting.

**Head** (every tab): h1 "ProxyBeacon", sub "Proxy statements checked against the house voting guidelines, with the
evidence behind every recommendation. Nothing is sent to a voting platform.", the existing `SignedInAs` control and a
link button "What-If Simulator" (slice 4). Under the head a tab strip "Ballots and grounding", "SEC lab", "Policy and
backtest" (slice 4), "Shadow and audit" (slice 4), each a link; the current one is underlined in ink.

**Ballots and grounding.** Sub-line "Recommendations from the house voting guidelines. A person approves; nothing is
sent.", buttons "Export decisions (CSV)" (slice 4; the selected meeting's `export.csv`), "Split decisions (CSV)"
(slice 5) and "Evaluate meeting" (primary). Item tabs over the meetings of `GET /meetings?status=open`: **Needs you**
(open items), **Significant** (slice 4: items in `significant-votes.json` without `year`), **Split** (slice 5),
**Against** (`final_direction` `against`), **Refer** (status `refer`), **All**, each with its count over all items of
the open meetings; **All** is selected on first load; after an action the lists refetch and the selected item stays
selected and shown even when it no longer belongs to the tab (every tab but Needs you includes approved items); a tab filters the Meetings column to meetings with at least one such item and the Items column to those
items; on the right
"Guidelines version <n>" and a link "Policy and backtest" (slice 4). Three columns at ≥ 1200 px wide (meetings 280 px,
items flexible, source 360 px), stacked in that order below.

- **Meetings**: rows "<company>" over "d Mon yyyy · <items> items", with "<n> open" in amber. `?meeting=<id>` of a
  meeting that is not open adds that meeting at the top of the column (without a count) and selects it.
- **Items**: heading "<company> · d Mon yyyy"; one ruled row per item: number, text, "Mgmt <recommendation>", the
  recommendation as a dot and word (`against` a filled ink dot, `for` a ring, `refer` amber, `override_requested`
  amber "Override requested", approved a check and "Approved"; amber means a person must act, so settled directions
  stay ink), and the fired position ids under the text. Selecting an item opens its detail under the row: the trace
  (position, outcome, rationale, the facts used as buttons), "Not checked automatically: <ids>" for `not_checked`
  positions, the benchmark of each numeric fact as "<value> <unit> · sector median <m> <unit> · <p>th percentile"
  ("Too few peers" when null), the audit line "Evaluated by <id>" (+ " · Override by <id>", " · Approved by <id>"),
  and the actions **Approve** (approvers only; hidden for the evaluator and the override requester, with "Approve
  needs an approver." or "Approve needs an approver other than <id>." instead), **Override** (direction and a reason of
  at least 20 characters), **Reject override** (approvers other than `override_by`, on `override_requested`). On a
  `refer` item "Approve" is hidden and the detail says "Refer needs an override first". Viewers see none of the
  actions and no "Evaluate meeting".
- **Source**: with no fact picked, "Pick a fact in an item's trace to see the page it comes from." and a table
  "<company> against sector peers" (Metric, Value, Median, Pctl) of the meeting's numeric company facts with a
  benchmark ("Too few peers" in the Median cell when null). With a fact picked: document title, "Page <n>", the quote
  inside a `mark`; "Not grounded, not used" in `--arp-amber` when `grounded` is false.

Benchmark text: units by key suffix: `_pct` → "%", `_years` → "years", ratio and percentile keys → no unit; the
percentile gets the English ordinal suffix (1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st).

**SEC lab.** Sub-line "Fetch a proxy statement, extract governance facts with their quotes, check each quote against
the document and run the guidelines on them.", a meeting select (the meetings of `GET /meetings?status=open`, plus the one in `?meeting=` when it is not among
them; labels "<company> · d Mon yyyy"; picking one sets `#/proxybeacon/lab?meeting=<id>`, so a reload keeps it) and a primary button "Fetch and
extract" (analyst or approver; calls slice 2's lab route; while it runs the
button reads "Fetching and extracting…" and is disabled; a refusal shows its message under the button). For the
selected meeting the tab shows a line "<document title> · <n> facts · <g> grounded" per document of its facts, then:

- "Extracted facts with verbatim quotes": Fact (`fact_key`, plus " · <director>" for director facts), Value, Page,
  Quote (in quotes), Grounded ("Verified" with an ink dot, or "Not grounded" in amber).
- "Guideline verdicts on these facts": one row per trace entry of the meeting's recommendations whose `fact_ids`
  include a fact of the table: Position, Item ("<item number> · <director name or item text>"), Verdict (`fired` →
  "Fired", `passed` → "Passed", `missing` → "Missing fact" in amber, `skipped` → "Skipped"); "Evaluate the meeting to
  see verdicts." before any evaluation.
- A button "Evaluate meeting" and the line "Ungrounded facts are stored but never used by the guidelines."

**Hooks.** `alsoWaiting` in `lib/workspaceCard.ts` (the note on the Needs you page) names ProxyBeacon for ballots:
"<n> ballot(s) also wait(s), in ProxyBeacon →" linking `#/proxybeacon` (today "Proxy Voting", `#/voting`). The
StewardIQ overview (`#/stewardiq`) shows a section "Votes to decide" with "<n>" votes to decide
(n = `ballots`) and "<d Mon yyyy>" earliest open meeting, and a link "ProxyBeacon" to `#/proxybeacon`.
`GET /meetings` gets an optional filter `company_uuid=` (used by Issuer 360, slice 6).

### Slice 4: Policy and backtest, Shadow and audit, What-If, exports

**KPI strip** under the ProxyBeacon head, on every tab: "<agreement_pct> %" over "shadow agreement, <agreeing> of
<checked>" (from `GET /check`; agreeing = `checked` − number of `disagreements`; "–" and "shadow agreement, nothing
checked yet" when `checked` is 0), "<n>" over "significant votes" (length of `significant-votes.json` without
`year`), "<ballots>" over "recommendations to decide" (amber when > 0); slice 5 adds a fourth figure.

**Policy and backtest** (`#/proxybeacon/policy`). Sub-line "Version <n> · active · activated by <id>. 46 positions,
12 checked automatically. Illustrative draft, not an approved house policy." with <id> = `approved_by` of the newest
activation, and "Version 0 · active · bundled draft. 46 positions,
12 checked automatically. Illustrative draft, not an approved house policy." while no version was ever activated;
buttons **Preview** and **Save as version** (primary). Then, in this order:

1. "Live guideline check": a select of the ten positions in the table below and a number input; the line under them
   shows `GET /api/stewardship/voting/rule-check?issue_id=&value=` → `{issue_id, parameter, limit, fires}` as
   "<parameter> <limit> → Fires: against" or "<parameter> <limit> → Passes", "<parameter> not set → Skipped" when the
   active limit is null (`fires` null). Another `issue_id` → 422 "No numeric check for '<id>'". Comparison as in the
   Checks table, against the active version:

   | Position | Parameter | Fires when value |
   |---|---|---|
   | `board.independence` | `min_independent_pct` | < limit |
   | `board.committee_independence` | `audit_min_independent_pct` | < limit |
   | `board.overboarding` | `max_mandates_non_executive` | > limit |
   | `board.attendance` | `min_attendance_pct` | < limit |
   | `board.gender_diversity` | `min_underrepresented_gender_pct` | < limit |
   | `board.responsiveness` | `dissent_threshold_pct` | 100 − value > limit |
   | `pay.quantum` | `max_peer_percentile` | > limit |
   | `audit.non_audit_fees` | `max_non_audit_to_audit_ratio` | > limit |
   | `audit.auditor_tenure` | `max_auditor_tenure_years` | > limit |
   | `capital.share_issuance` | `max_without_preemption_pct` | > limit |

2. "Client mandates and split voting" (slice 5).
3. "House voting guidelines": positions grouped by the `category` of `policy_issue_catalogue.json` (11 groups: board,
   remuneration, audit, capital, rights, climate, nature, social, governance, stewardship, general), each row with
   issue title, action (underscores shown as spaces), target, parameters and rationale; positions with a check carry
   "Checked". **Edit** opens one position's parameters as a form; each field follows its value's JSON type in the active
version: number or null → number input (empty saves `null`), boolean → checkbox, string, list and object → read-only
text. Beside the list (below it under 1200 px) "What
   changes" and "Versions", without a card frame.

**Preview** calls `POST /api/stewardship/voting/preview {content}` → `{changed: [{item_id, company_name, item_number,
description, from, to, issue_ids}], unchanged}` over every recommendation not `approved`: it re-runs the engine on
current facts under the active version and under `content`; `from`/`to` are the two `policy_direction`s, items where
they are equal count as `unchanged`, and `issue_ids` = positions whose outcome differs between the two runs, in trace
order. The page lists "<company>, item <n>: <from> → <to>, <ids>"; **Save as version** (analyst, approver) shows
"Version <n> · saved by <id> · not active"; **Activate** (approver who did not save it) makes it active; for others it
is disabled with "Needs an approver other than <saver>".

**Shadow and audit** (`#/proxybeacon/shadow`). Route `GET /api/stewardship/voting/check?meeting_id=` (optional
filter): every filed vote in `vote_decisions` whose item has a recommendation. Only filed `for`, `against`, `withhold`
and `abstain` count; other filed values are left out of every count. Filed `withhold` counts as `against`; filed
`abstain` never agrees. The filed vote is compared with `policy_direction`. `checked` = counted filed votes whose
`policy_direction` is not `refer`; `agreement_pct` = agreeing / `checked` × 100, one decimal (null when `checked` is 0; the tab then shows "Agreement
–, nothing checked yet"); `not_checkable` =
counted filed votes whose `policy_direction` is `refer`; `disagreements` = rows `{company_name, item_number, filed,
policy, issue_ids}`. The tab shows "Agreement <p> %", the disagreement rows, "Not checkable: <n>" and a button
"Significant votes (JSON)" (fetches the route with the signed-in token and opens the blob URL in a new tab with `window.open`;
"Export decisions (CSV)" and "Split decisions (CSV)" fetch the same way and download the file like `downloadBrief`
in `IssuerWarRoom.tsx`); `#/proxybeacon/shadow?meeting=<id>` filters by meeting. Below: "Audit trail,
hash-chained" from `GET /api/stewardship/voting/audit/events?limit=50` (newest first; `{event_id, rec_id, action,
actor, at, hash}`), columns Event, Action, Actor, At, SHA-256 (first 4 and last 4 hex characters joined by "…"), and a
button "Verify chain" that calls `GET /audit/verify` and shows "Valid · <events> events · no broken links" or, in
amber, "Broken at event <ids joined by ', '>".

**What-If Simulator** (`#/whatif`, tab id `whatif`). h1 "What-If Simulator", sub "Move a threshold and see which
recommendations would flip, before anyone saves a guideline version.", link button "Policy and backtest". A
"Thresholds" column (no card frame) with six sliders, each showing its label, its value and "Active version: <v>":

| Label | Position · parameter | Range, step |
|---|---|---|
| Max board seats, non-executive | `board.overboarding` · `max_mandates_non_executive` | 1–10, 1 |
| Min independent directors, % | `board.independence` · `min_independent_pct` | 0–100, 5 |
| Min attendance, % | `board.attendance` · `min_attendance_pct` | 50–100, 5 |
| Max CEO pay percentile | `pay.quantum` · `max_peer_percentile` | 50–100, 1 |
| Max auditor tenure, years | `audit.auditor_tenure` · `max_auditor_tenure_years` | 5–30, 1 |
| Max non-audit to audit fees | `audit.non_audit_fees` · `max_non_audit_to_audit_ratio` | 0–2, 0.1 |

On load and after "Reset to active version" the page posts the active values once, so the counts show before any
change (for viewers no call is made and the table is hidden). Values show with the slider's step precision ("1.0", "50", "5"). A slider whose active value is null starts at its
range minimum and is marked "Active version: not set". Any change
posts the active version's content with the six values to `/preview` (300 ms after the last change) and shows
"Flipped recommendations (<n>)" with "<changed + unchanged> items in scope" and the columns Company, Item ("<n> ·
<description>"), Active (`from`), Simulated (`to`), Positions (`issue_ids` joined by ", "); "No recommendation changes
with these thresholds." when none. "Reset to active version" puts every slider back. Nothing is saved; after a reload
the sliders show the active values. `/preview` needs role analyst (slice 1 rule for every `POST`), so for viewers
the sliders are disabled and the page shows "Simulation needs role analyst".

**Exports**: `GET /api/stewardship/voting/export.csv?meeting_id=` (`text/csv`, header
`company,meeting_date,item_number,text,management_recommendation,policy_direction,final_direction,status,positions,approved_by`,
`positions` = fired ids joined by `;`) and `GET /api/stewardship/voting/significant-votes.json?year=` (`year`
optional; a JSON list of `{item_id, company_name, meeting_date, item_number, final_direction,
management_recommendation, reason}`, with `year` = year of `meeting_date`, for items whose `final_direction` is
neither `refer` nor management's recommendation, or with an override, or where `stewardship.engagement_escalation`
fired); `reason` = `against_management`, `override` or `engagement_escalation`, the first that applies in that
order.

### Slice 5: split voting per client mandate (`risk:high`)

One Alembic revision adds `stw_client_exceptions.vote_direction TEXT NULL` and drops and recreates the CHECK
`ck_stw_client_exceptions_type` with `voting_override` added to its four types (idempotent: add the column if
missing, drop the constraint if it exists, then create it). Client exceptions get the type
`voting_override`: `POST /api/stewardship/mandates/{mandate_id}/exceptions` with `exception_type` `voting_override`
needs `theme` = an `issue_id` of the active `voting_guidelines` (422 "Unknown voting position '<id>'") and
`vote_direction` ∈ `for`, `against`, `abstain` (missing → 422 "vote_direction is required for voting_override";
another value → 422 "vote_direction must be for, against or abstain"), and takes no
`company_id` (422 "company_id is not allowed for voting_override"); for every other type `company_id` stays required
and `vote_direction` must be absent (422 "vote_direction is only allowed for voting_override"). Deciding keeps
today's route and four-eyes check; `ClientException` responses carry `vote_direction`.

**Mandate direction.** For a recommendation R and a client mandate M (house excluded): take M's exceptions of type
`voting_override` with decision `adopt`, oldest `created_at` first; the first whose `theme` appears in R's trace with
an outcome other than `skipped` gives its `vote_direction`; without one, R's `final_direction`. R is **split** when at
least one client mandate's direction differs from R's `final_direction`.

Routes (`/api/stewardship/voting`, viewer or higher):

- `GET /meetings/{meeting_id}/split` → `{mandates: [{mandate_id, label}], items: [{item_id, item_number, house,
  directions: {<mandate_id>: <direction>}}]}`; mandates in `GET /mandates` order without the house; items with a
  recommendation, by item number (as an integer where it is one, else as text).
- `GET /split-summary` → `{split_items, mandates: [{mandate_id, label, voting_overrides, split_items}]}` over every
  recommendation; `voting_overrides` counts adopted ones.
- `GET /export-split.csv?meeting_id=` → `text/csv`, header
  `company,meeting_date,item_number,mandate,house_direction,mandate_direction`, one row per (item, mandate) whose
  directions differ, by item number (as above), then mandate order.

Screens: Policy and backtest's section "Client mandates and split voting" lists the client mandates (Mandate, Voting
rules = adopted overrides as "<issue title>: <direction>" joined by "; ", or "House guidelines"; Split items) and,
for analysts and approvers, "Add voting rule" per mandate (position select: every position of the active version,
labelled by its catalogue title, in draft order; direction select: for, against, abstain; a note; button "Add
rule", enabled once the note has 20 characters; the API keeps its own rule, a non-blank note) which posts the
exception; a pending one shows "Waiting for a second person" in amber and, for approvers other than its
`created_by`, the buttons "Adopt" and "Decline" (the existing decision route). Below, a meeting select
(the meetings of `GET /meetings?status=open` plus the one in `?meeting=`; `?meeting=<id>` or else the newest open
meeting selected) and the matrix of `/split` for it
(columns House, then one per mandate; cells that differ from House carry an amber dot). Ballots and grounding gets the item tab **Split** and the button "Split decisions (CSV)"; the KPI strip
gets "<split_items>" over "split across mandates". The Client overlay page and its stage tab go (`STAGE_TABS` loses
`mandates`, `ClientOverlay.tsx` is deleted); its redirects are in "Navigation".

### Slice 6: Issuer 360

Tab id `issuer360`, page `frontend/src/features/stewardiq/Issuer360.tsx`, replacing `IssuerWarRoom.tsx` (deleted
with its barrel export; `downloadBrief` moves to `Issuer360.tsx`;
redirect in "Navigation"). Two columns at ≥ 1200 px (companies 280 px, dossier flexible), stacked below.

- **Head**: h1 "Issuer 360", sub "One dossier per company: identifiers, engagements, objectives, commitments, votes and
  their history."
- **Companies**: the companies of `GET /issuers` (engaged ones; the route lists only companies with an engagement)
  together with the companies of `GET /api/stewardship/voting/meetings?status=open` that have a `company_uuid`, one row
  per `company_uuid`, by name. KPI strip above: "<n>" issuers, "<e>" engaged (rows from `/issuers` with
  `engagement_count` > 0), "<b>" votes to decide (`ballots`). "Companies (<n>)", filter tabs All / Engaged / Not
  engaged, a search box (case-insensitive substring of the name, in the browser), rows "<name>" over "<sector> ·
  <country>" ("Votes to decide" for companies known only from meetings) with "Engaged" and an ink dot when engaged.
  `#/issuer360` without a company opens the first row (address becomes `#/issuer360/<company_uuid>`); with no
  companies it shows "None yet." and stays on `#/issuer360`. The dossier comes from `GET /issuers/{uuid}/warroom`,
  which answers for every row in `companies`.
- **Dossier**, sections in this order, each with "None yet." when empty: head "<issuer_name>" over "<sector> ·
  <country>", buttons "Stage gap briefing" (primary; downloads `GET /issuers/{uuid}/brief` as "<issuer name>
  briefing.md") and "Open company ledger" (`#/companies/<uuid>`); "Identifiers" (one line per `identifiers` key and
  value) and "Programmes" ("<label> · <status>"); "Meetings and recommendations" from
  `GET /api/stewardship/voting/meetings?status=all&company_uuid=<uuid>` (rows "d Mon yyyy" with "<items> ballot items,
  <against_items> against"; under the earliest meeting with open items its item table Item, Resolution, Mgmt, House
  rec with the ProxyBeacon dot and word, and a link "Open in ProxyBeacon" to `#/proxybeacon?meeting=<id>`);
  "Engagements" (Theme, Status, Interaction, Coalition role, VOICE cap); "Engagement objectives" ("<description>"
  over "<programme_id> · <milestone_progress_pct> % of milestones", status word on the right); "Commitments"
  (Commitment, Status, Target date, then "<open> open · <fulfilled> fulfilled · <broken> broken"); "VOICE assessments"
  (Level, Validation, Date, Assessed by); "Sector barriers" (Region, Category, Criterion, Rating); "Votes filed"
  (Meeting, Item, Vote, Against management); "Timeline" (`/history`, newest first).

### Slice 7: Engagements and thematic universes

Tab id `engagements`, page `frontend/src/features/stewardiq/engagements/`, replacing the Engagement page
(`pages/EngagementDashboard.tsx`), the Priority worklist (stage tab `workbench`, `pages/steward/workbench*.tsx`,
`WorkbenchPanel.tsx`, `NewHighTriggerTag.tsx`) and the Selection Workbench (`SelectionWorkbench.tsx`,
`selectionApi.ts`), all deleted with their tests, with `lib/workbench.ts`, `lib/workbenchFilters.ts`,
`lib/workbenchPanel.ts` (an export still imported elsewhere moves to its user) and the barrel exports
`EngagementDashboard` and `SelectionWorkbench`; `components/EngagementIssuePanel.tsx` stays and is reused below;
redirects in "Navigation". Head: h1 "Engagements", sub "Dialogues
and objectives on every engaged company, who to engage next, and the thematic universes engagement starts from."
Tabs "Objectives and dialogues" (`#/engagements`) and "Thematic universes" (`#/engagements/universes`), each with
its count (open issues; programmes).

**Objectives and dialogues**, sections in this order:

1. "Open issues (<n>)" from `GET /api/engagement/records`: one row per issue with status `open` or `stalled`, newest
   `opened_at` first: "<company>: <theme>" over "<milestone_stage> · <escalation_stage> · opened d Mon yyyy" (stage
   values with underscores as spaces), and "last contact d Mon yyyy" from its newest correspondence entry when there
   is one; on the right the status word (`stalled` in amber). Clicking a row opens the existing
   `EngagementIssuePanel` for that record and issue under the row, unchanged (next action, the escalation lever with
   its "Escalation stage" select and "Set escalation stage" button, correspondence, commitments, research and drafting
   agents, meeting summary, contacts); its `onUpdated` refreshes the row, `onClose` closes it. One panel is open at a
   time. The panel keeps its card frame (it holds the research and drafting agents).
2. "Post-call documentation": the 10 newest correspondence entries over all records: "d Mon" date, "<company> ·
   <type>" over "<summary>" and " Logged by <logged_by>." when set.
3. "Who to engage next": the 10 rows of `GET /api/stewardship/worklist` (scope `house`) with the highest `score`
   that have no open engagement (`open_engagements` 0), by score descending: Company, Sector, Score (one decimal),
   Next meeting (the worklist's `as_of` + `next_meeting.days`, as "d Mon yyyy", "–" when `next_meeting` is null), and "Open
   engagement" (analyst or higher; asks for a theme in a text field, default the row's first `last_topics` entry,
   else empty, button "Open issue"; posts `POST /api/engagement/records/{issuer_id}/issues?name=<company>` with
   `{theme, sector}`; the worklist is fetched again (always scope `house`; the "Companies covered" switch stays in
   the Drafting and Reporting header and sets the house universe as today), so the row leaves the list as its `open_engagements` becomes 1).
4. "Closed objectives (<n>)": issues with status `resolved` or `closed`: "<company>: <theme>" over "Mon yyyy" (e.g. "Dec 2026") of their
   last milestone transition (else of `opened_at`), status word on the right.

**Thematic universes** (engagement programmes): "Saved universes (<n>)" from `GET /api/stewardship/programmes`, one
row per programme with a checkbox, "<name>" over "<confirmed> confirmed, <proposed> proposed", and "Union" /
"Intersection" toggles (Union preselected); with at least one box ticked, "Merged set (<n>)" lists the companies of
the ticked programmes' members with status `proposed` or `confirmed` (`GET /programmes/{id}`), union or intersection
by `issuer_id`: Company, In universes (names joined by ", "), Status ("confirmed" when confirmed in every ticked
programme that holds it, else "proposed"). Beside it (below under 1200 px), without a card frame, "Define a thematic
universe": "Universe name" (posts `POST /programmes {name}`; a name whose id exists → the route's 422 shown under the
field), then for the selected programme (clicking a programme's name selects it, one at a time; a new programme is
selected once saved) "Suggestions" from `GET /programmes/{id}/suggestions` with checkboxes and
"Propose" (posts `members {add}`), and "Confirm proposed" (posts `/confirm`). Programme rows and members stay as the
programme routes keep them.

Processes and other workspaces: the StewardIQ "Engage and draft" process becomes Issuer 360 → Engagements → Drafting;
steps in other workspaces that open `stewardship/workbench` (label "Steward · Workbench") open `engagements` with the
label "StewardIQ · Engagements".

### Slice 8: Review Queue, removing Triage Inbox and Portfolio Monitor, final navigation

**Review Queue** (`#/stewardship/review`, stage tab `review`; page
`frontend/src/features/stewardiq/review/StewardReviewQueue.tsx`; for `review` `StewardWorkflow` renders only this
page, without its own title, help text or "Companies covered" switch; not to be confused with the global "Needs you"
page `pages/ReviewQueue.tsx`). Route `GET /api/stewardship/review-queue` (viewer or
higher) → `{items: [{kind, ref, title, company, staged_by, staged_at, authors}], ballots}`, newest `staged_at` first,
items without `staged_at` last in source order:

| kind | Source | title | staged_by, staged_at |
|---|---|---|---|
| `outreach_draft` | drafts with status `draft` | "<type> on <theme>" | `created_by`, `created_at` |
| `vote_override` | recommendations with status `override_requested` | "Item <n> <description>: <policy_direction> → <final_direction>" | `override_by`, `updated_at` |
| `guideline_version` | `voting_guidelines` versions above the active one that were never activated | "Voting guidelines version <n>" | `created_by`, `created_at` |
| `client_exception` | client exceptions with decision `pending`, every client mandate | "<exception_type with underscores as spaces> · <mandate label>" | `created_by`, `created_at` |
| `triage_item` | `GET /api/stewardship/triage?status=pending` (what the Triage Inbox ratifies today: VOICE L3+ validation, E6 advocacy outreach, PM voice capture, broken-commitment confirmation) | the item's `title` | `proposed_by`, null |

`ref` = the draft's `draft_id`, the recommendation's `rec_id`, the version number as text, the exception's
`exception_id` (with an extra field `mandate_id` on `client_exception` items, null elsewhere) and the triage item's
`id`. `authors` = the ids that may not decide the item: for a draft every `by` of its `created` and `edited` history
entries; for a vote override `[override_by, evaluated_by]` (Reject is refused only to `override_by`, so "Reject" shows
for approvers other than `override_by`); otherwise `[staged_by]`.

`company` is the draft's `company`, the meeting's company name, null, the name of the mandate's overlay holding with
the exception's `company_id` (else that id; null for `voting_override`), and the triage item's `issuer_name`;
`ballots` is the count of `GET /api/waiting`. The page: h1 "Review Queue", sub "Outreach drafts,
vote overrides, guideline versions and client exceptions wait here for a second person.", the `SignedInAs` control,
"Awaiting review (<n>)" with one ruled row per item ("<kind label> · <company>" over the title over "Staged by <id> ·
d Mon", or "Staged by <id>" without a date), kind labels "Outreach draft", "Vote override", "Guidelines version",
"Client exception", and for triage items their `category_label`; then a line "<n>
recommendations wait in ProxyBeacon" with n = `ballots` minus the `vote_override` rows, linking `#/proxybeacon`. Buttons per row, for approvers whose id
is not in `authors` (except the vote override's "Reject", which shows for every approver other than `override_by`): `outreach_draft` "Approve" (`POST /drafts/{id}/approve`) and a link "Open in Drafting"; `vote_override`
"Approve" and "Reject" (`/approve`, `/reject-override`); `guideline_version` "Activate" (`…/activate`);
`client_exception` "Adopt" and "Decline" (`…/decision`); `triage_item` "Ratify" (`POST /triage/{id}/ratify`). For
others: "Needs an approver other than <viewer id>" when the viewer is in `authors`, else "Needs an approver". A refused call shows the route's message in the row. A decided
item leaves the list.

**Removals.** The Triage Inbox (`features/stewardiq/triage/`) and Portfolio Monitor
(`features/stewardiq/portfolio-monitor/`) pages go with their tests, their barrel exports, their tab ids, sidebar icons and palette entries;
redirects in "Navigation". The ghost head button "Open Triage Inbox" of StewardIQ in `HEAD_BUTTONS`
(`pages/WorkspacePage.tsx`) becomes "Open ProxyBeacon" (`#/proxybeacon`). `WorkspacePage` newly shows, under the
StewardIQ head, `stewardActivityWord`, which now takes `ballots` instead of pending triage and starts with "1 vote to decide" or "<n> votes to decide" (n =
`ballots`) instead of "<n> items to ratify"; the " · <n> engagements" part stays. `alsoWaiting`'s stewardship-decisions entry links
`#/stewardship/review` and names "Review Queue". The sidebar and `WORKSPACES.stewardiq` reach the final state of "Navigation", without "More".

## Supersedes

These earlier specs' rows that test the replaced screens' pages are retired in the slice that removes the page (their
backend rows stay); each slice PR lists the retired rows and the frontend test files it deletes or changes:

| Slice | Spec rows retired (every row of the spec that opens or asserts the named page, redirect or sidebar entry) | Frontend and e2e tests deleted or changed |
|---|---|---|
| 3 | `stewardiq-navigation-design`: rows on the StewardIQ sidebar groups; `waiting-count-design` AC-9 (ballots part) | `tests/stewardiqNav.test.ts`, `tests/workspaceCard.test.ts`, `backend/tests/e2e/test_waiting_count.py` (changed) |
| 5 | `stewardiq-client-overlay-design` (page rows); `stewardiq-navigation-design`: rows on `#/stewardiq/overlay` and `stewardship/mandates` | `tests/ClientOverlay.test.tsx` (deleted); `tests/stewardiqNav.test.ts` (changed) |
| 6 | `stewardiq-issuer-war-room-design` (page rows); `stewardiq-navigation-design`: rows on `#/stewardiq/war-room` and `#/issuerWarRoom` | `tests/IssuerWarRoom.test.tsx` (deleted); `tests/stewardiqNav.test.ts` (changed) |
| 7 | `stewardiq-selection-workbench-design`, `stewardship-priority-worklist-design`, `stewardship-cockpit-programmes`, `stewardship-workbench-overlap-design`, `stewardship-workbench-uploads-design`, `workbench-review-fixes` (page rows); `showcase-stewardship-fixes`: rows that open `#/engagement`; `stewardiq-navigation-design`: rows on `#/selection`, `#/stewardiq/selection` and the "Workbench, Engagement, Drafting" steps | `tests/SelectionWorkbench.test.tsx`, `tests/workbench.test.ts`, `tests/workbenchFilters.test.ts`, `tests/workbenchPanel.test.ts` (deleted); `tests/DemoPolish.test.tsx`, `tests/TechLookPages.test.tsx`, `tests/workspaceRoute.test.ts`, `tests/stewardiqNav.test.ts`, `backend/tests/e2e/test_showcase_stewardship_side.py`, `tests/showcaseSmallItems.test.ts` (changed to the new routes and labels) |
| 8 | `stewardiq-triage-inbox-design`, `stewardiq-portfolio-monitor-design` (page rows); `stewardiq-navigation-design`: rows on `#/stewardiq/monitor`, `#/stewardiq/triage` and the workspace row; `waiting-count-design` AC-9 (decisions part) | `backend/tests/e2e/test_waiting_count.py` (changed); `tests/TriageInbox.test.tsx`, `tests/PortfolioMonitorPage.test.tsx`, `tests/portfolioMonitor.test.tsx` (deleted); `tests/techLookFixes.test.ts`, `tests/workspaceCard.test.ts`, `tests/stewardiqNav.test.ts` (changed) |

## Must not change

- `GET /api/stewardship/policies/priority_weights`, `/phrase_blocklist` and `/monitoring_rules` answer as before, and
  their activation keeps today's rule (no role check).
- The N-PX loader writes the same rows as before; the War-Room API (`/issuers…`) answers as before.
- Client exceptions of the four existing types are created and decided as before.
- The engagement, worklist, programme, drafting, triage and portfolio-monitor routes answer as before.
- Drafting (`#/stewardship/drafting`), Reporting (`#/stewardship/reporting`) and RFP Answers (`#/rfp`) render as
  before.
- No route calls an external voting service.

## Acceptance

Unless a row says otherwise: "API" and "e2e stack" are the stack of `backend/scripts/e2e_stack.sh up` (users from
`config/users.e2e.json`: `t_analyst1`, `t_approver1`, `t_approver2`, `t_viewer1`), viewport 1440 × 900, Marine.
Guidelines version 0 (the bundled draft) is active unless a row says otherwise.

**F-meeting** (inserted by the test with SQL; `item_number` of `M1-n` is "n"): `companies` row `CU1` (a fixed UUID) "Test Corp"; `stw_companies` row
`TC1` "Test Corp", sector `Utilities`, `company_uuid` `CU1`; meeting `M1` (company `TC1`, `company_uuid` `CU1`, 2025-05-14) with items `M1-1` "Elect Director Anna Berg" (category `DIRECTOR ELECTIONS`, mgmt `for`),
`M1-2` "Elect Director Carl Dahl" (`DIRECTOR ELECTIONS`, `for`), `M1-3` "Advisory Vote to Ratify Named Executive
Officers' Compensation" (`SECTION 14A SAY-ON-PAY VOTES`, `for`), `M1-4` "Ratify KPMG LLP as Auditors" (`for`), `M1-5`
"Report on Climate Lobbying" (proponent `shareholder`, `ENVIRONMENT OR CLIMATE`, `against`), `M1-6` "Approve Reverse
Stock Split" (`for`), `M1-7` "Report on Workforce Pay Gaps" (proponent `shareholder`, `HUMAN RIGHTS OR HUMAN
CAPITAL/WORKFORCE`, `against`). Document `D1` in `vote_documents` ("Test Corp 2025 Proxy Statement", `DEF 14A`, company
`TC1`) whose `text` is the unmodified F-facts quotes joined by spaces (also in rows that post a changed quote).

**F-facts** (posted by analyst1 through `POST /meetings/M1/facts`, each with `document_id` `D1`, `page` 12 and the
quote "Test Corp <key>[ for <director>]: <value>."): `board_independence_pct` 45, `controlled_company` false,
`women_on_board_pct` 36, `ceo_pay_peer_percentile` 95, `auditor_tenure_years` 12, `non_audit_to_audit_fee_ratio` 0.4;
Anna Berg `roles` `nomination_committee_chair`, `independent` true, `is_executive` false, `mandates` 3,
`attendance_pct` 96; Carl Dahl `roles` `board_chair`, `independent` true, `is_executive` false, `mandates` 6,
`attendance_pct` 70.

**F-filed** (SQL, `vote_decisions`, source `test`): `M1-1` `for`, `M1-2` `against`, `M1-3` `against`, `M1-4` `for`,
`M1-5` `abstain`, `M1-6` `for`, `M1-7` `for`.

"Evaluated" means analyst1 called `POST /meetings/M1/evaluate` after F-meeting and F-facts.

**F-mandate** (slice 5; created the way `backend/tests/test_stewardiq_client_overlay.py` creates mandates): portfolio
`p_pfn` tagged `client:pfn` and `client_name:Pension fund North`, portfolio `p_ins` tagged `client:ins` and
`client_name:Insurance Group`, each holding one company of the e2e stack's portfolio data, so `GET /mandates` lists
house, `ins`, `pfn` in that order (client mandates are sorted by id).


| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | `main` with slice 1 | Diff `backend/arp/stewardship/data/house_voting_policy_draft.json` against `main` before slice 1 | No change; it holds 46 positions | unit |
| AC-2 | 1 | API, analyst1 | `GET /api/stewardship/policies/voting_guidelines` | 200; `active_version` 0; `active.positions` has 46 entries with unique `issue_id` | holdout |
| AC-3 | 1 | API, analyst1 | `POST …/policies/voting_guidelines/versions` with the draft but one `rationale` "" | 422; `versions` still lists only version 0 | holdout |
| AC-4a | 1 | approver1 saved version 1 | approver1 posts `…/voting_guidelines/activate {version: 1}` | 422 "Four-eyes rule: a version must be activated by someone other than the person who saved it" | holdout |
| AC-4b | 1 | approver1 saved version 1 | approver2 activates it | 200; `GET …/voting_guidelines` `active_version` 1 | holdout |
| AC-4c | 1 | approver1 saved version 1 | analyst1 activates it | 403 "Requires role 'approver' for activate voting guidelines" | holdout |
| AC-5 | 1 | F-meeting | `GET /api/stewardship/voting/meetings/M1` | `kind` of `M1-1`…`M1-7`: `director_election`, `director_election`, `say_on_pay`, `auditor_ratification`, `shareholder_proposal_environmental`, `other`, `shareholder_proposal_social`; `M1-1` `director_name` "Anna Berg" | holdout |
| AC-5b | 1 | e2e stack (N-PX ledger loaded) | `GET /meetings/<Nucor 2026-05-14>` | Item "DIRECTOR: Leon J. Topalian" has `kind` `director_election`, `director_name` "Leon J. Topalian" | holdout |
| AC-5c | 1 | e2e stack | `GET /meetings/<Kinder Morgan 2026-05-13>` | The item ending "2027 Richard D. Kinder" has `director_name` "Richard D. Kinder" | holdout |
| AC-6 | 1 | F-meeting, F-facts | analyst1 `POST /meetings/M1/evaluate` | 200 `{evaluated: 7, unchanged: 0, skipped_approved: 0, skipped_override: 0, policy_version: 0}` | holdout |
| AC-7 | 1 | Evaluated | `GET /meetings/M1` | `M1-1` `final_direction` `against`; trace entry `board.independence` outcome `fired`, reason contains "45" and "50" | holdout |
| AC-7b | 1 | Evaluated | `GET /meetings/M1` | `M1-1` trace has `board.tenure_refreshment` and `board.election_practices` with outcome `not_checked` | holdout |
| AC-8a | 1 | Evaluated | `GET /meetings/M1` | `M1-2` `against`; `board.overboarding` `fired` | holdout |
| AC-8b | 1 | Evaluated | `GET /meetings/M1` | `M1-2` `board.attendance` `fired` | holdout |
| AC-9a | 1 | Evaluated | `GET /meetings/M1` | `M1-3` `against`; `pay.quantum` `fired` | holdout |
| AC-9b | 1 | Evaluated | `GET /meetings/M1` | `M1-4` `for`; `audit.non_audit_fees` and `audit.auditor_tenure` both `passed` (tenure 12 ≤ the draft's limit) | holdout |
| AC-10a | 1 | Evaluated | `GET /meetings/M1` | `M1-5` `final_direction` `for`; trace has `climate.shareholder_proposals` outcome `not_checked` | holdout |
| AC-10b | 1 | Evaluated | `GET /meetings/M1` | `M1-6` `final_direction` `for`; trace has `general.default_management` outcome `passed` | holdout |
| AC-10c | 1 | Evaluated | `GET /meetings/M1` | `M1-7` status `refer`, `final_direction` `refer`; trace has `social.shareholder_proposals` outcome `not_checked` | holdout |
| AC-10d | 1 | Engine unit fixture: item "Election of Directors Leon J. Topalian", category `DIRECTOR ELECTIONS` | Classify | `director_election`, `director_name` "Leon J. Topalian" | unit |
| AC-10e | 1 | Engine unit fixture: item "Elect Director Ann Lee", no facts for Ann Lee | Evaluate | `refer`; `board.overboarding` and `board.attendance` `missing` | unit |
| AC-10f | 1 | Engine unit fixture: kind `other`, management recommendation null | Evaluate | `refer` | unit |
| AC-10g | 1 | Engine unit fixture: director with `roles` `audit_committee_member`, `independent` false; `audit_committee_independence_pct` 60, draft limit 100 | Evaluate | `board.committee_independence` `fired` | unit |
| AC-10h | 1 | Engine unit fixture: `nomination_committee_chair`, `women_on_board_pct` 20, independence 80 | Evaluate | `board.gender_diversity` `fired`; `board.independence` `passed` | unit |
| AC-10i | 1 | Engine unit fixture: `compensation_committee_chair`, `prior_say_on_pay_support_pct` 60 | Evaluate | `board.responsiveness` `fired` | unit |
| AC-10j | 1 | Engine unit fixture: item "Authorize Issue of Shares without Pre-emptive Rights", category `CAPITAL STRUCTURE`, `issuance_without_preemption_pct` 25 | Evaluate | kind `share_issuance`; `capital.share_issuance` `fired` | unit |
| AC-10k | 1 | Engine unit fixture: `nomination_committee_chair`, `board_independence_pct` 45, `controlled_company` true | Evaluate | `board.independence` `passed` (controlled-company limit applies) | unit |
| AC-11 | 1 | F-facts without `ceo_pay_peer_percentile` | Evaluate | `M1-3` status `refer`; `pay.quantum` outcome `missing`, reason contains `ceo_pay_peer_percentile` | holdout |
| AC-12 | 1 | F-facts, but Carl Dahl's `attendance_pct` is posted with quote "Carl Dahl attended every meeting." (D1 unchanged) | Evaluate | That fact has `grounded` false; `M1-2` `board.attendance` `missing`; `M1-2` still `against` | holdout |
| AC-13 | 1 | F-facts, plus a `stw_engagements` row for `TC1` with `status` `stalled`, `escalation_stage` `vote_against_management` | Evaluate | `M1-2` trace has `stewardship.engagement_escalation` `fired` | holdout |
| AC-14 | 1 | Version 1 = draft with `board.attendance.parameters.min_attendance_pct` null, saved by approver1, activated by approver2 | Evaluate | `M1-2` `board.attendance` outcome `skipped`; recommendation `policy_version` 1 | holdout |
| AC-15 | 1 | Evaluated | Evaluate again | `evaluated` 0, `unchanged` 7; `vote_recommendations` has 7 rows for `M1`; event count unchanged | holdout |
| AC-16 | 1 | Evaluated | analyst1 `POST /recommendations/<M1-4>/approve` | 403 "Requires role 'approver' for approve vote recommendation" | holdout |
| AC-17a | 1 | Evaluated | approver1 approves `M1-4` | 200; `status` `approved`, `approved_by` `approver1` | holdout |
| AC-17b | 1 | AC-17a done | Evaluate again | `skipped_approved` 1; `M1-4` `approved_at` unchanged | holdout |
| AC-18a | 1 | Evaluated | analyst1 overrides `M1-6` with `{direction: "against", reason: "too short"}` | 422 | holdout |
| AC-18b | 1 | Evaluated | analyst1 overrides `M1-6` with `against` and a 25-character reason | 200; `status` `override_requested`, `final_direction` `against`, `policy_direction` `for`, `override_by` `analyst1` | holdout |
| AC-19a | 1 | Evaluated by analyst1; approver1 requested an `against` override on `M1-6` | approver1 approves `M1-6` | 403 "Four-eyes rule: approve vote recommendation needs an approver who is not an author" | holdout |
| AC-19b | 1 | approver1 evaluated `M1` | approver1 approves `M1-4` | 403 with the same message | holdout |
| AC-19c | 1 | approver1 evaluated `M1` | approver2 approves `M1-4` | 200 | holdout |
| AC-19d | 1 | Evaluated | Approve `M1-4` as actor `model` (direct call of the domain function) | Refused "Rule R1: the reserved actor 'model' cannot approve" | unit |
| AC-19e | 1 | Evaluated | approver1 approves `M1-7` (`refer`) | 409 "A refer recommendation needs an override first" | holdout |
| AC-19f | 1 | AC-18b done | approver1 `POST /recommendations/<M1-6>/reject-override` | 200; `status` `evaluated`, `final_direction` `for` | holdout |
| AC-19g | 1 | analyst1 evaluated `M1`; approver1 evaluates again (all unchanged) | approver1 approves `M1-4` | 200; `evaluated_by` still `analyst1` | holdout |
| AC-19h | 1 | AC-17a done | approver2 overrides `M1-4` with `against` and a 25-character reason | 409 "Approved recommendations are final" | holdout |
| AC-19i | 1 | AC-17a done | approver2 approves `M1-4` again | 409 "Approved recommendations are final" | holdout |
| AC-19j | 1 | Evaluated; approver1 requested an `against` override on `M1-6` | approver1 rejects it | 403 "Four-eyes rule: reject override needs an approver who is not an author" | holdout |
| AC-19k | 1 | F-meeting, F-facts | viewer1 `POST /meetings/M1/evaluate` | 403 "Requires role 'analyst' or higher" | holdout |
| AC-20 | 1 | Any events written | `GET /audit/verify` | `valid` true; `events` = rows in `vote_recommendation_events`; `broken_event_ids` [] | holdout |
| AC-21 | 1 | AC-17a done | The test changes the `before`, `actor_role` or `at` of the approve event by SQL (each separately, restoring between), then verifies | Each time `valid` false and `broken_event_ids` contains that event | holdout |
| AC-22 | 1 | F-meeting | analyst1 posts a fact with key `ceo_tweets` | 422 "Unknown fact key 'ceo_tweets'; allowed: board_independence_pct, controlled_company, audit_committee_independence_pct, women_on_board_pct, ceo_pay_peer_percentile, prior_say_on_pay_support_pct, auditor_tenure_years, non_audit_to_audit_fee_ratio, issuance_without_preemption_pct, independent, is_executive, mandates, attendance_pct, roles" | holdout |
| AC-23a | 1 | F-meeting | analyst1 posts Anna Berg `attendance_pct` 96, `D1`, quote "Test Corp attendance_pct for Anna Berg: 96." | 201; `grounded` true | holdout |
| AC-23b | 1 | F-meeting | Same with quote "Anna Berg attended all meetings." | 201; `grounded` false | holdout |
| AC-23c | 1 | F-meeting | `GET /documents/D1` | 200; `title` "Test Corp 2025 Proxy Statement"; `text` equal to D1's text | holdout |
| AC-24 | 1 | Evaluated, no other recommendations | `GET /api/waiting` | `ballots` 7; `total` = `review` + `decisions` + 7 | holdout |
| AC-24b | 1 | Evaluated | `GET /meetings?status=open` | Contains `M1` with `items` 7, `open_items` 7, `against_items` 3; no meeting without facts and recommendations | holdout |
| AC-25 | 1 | `backend/tests/state_models/test_vote_recommendation.py` | `python scripts/state_model_mutants.py --only V1` … `--only V6`, one run per rule | Each run prints `<id>-<n>: caught` for every planted bug of that rule | unit |
| AC-26 | 1 | Each slice's branch | `git grep -i -n -w "dws" -- backend/arp/stewardship backend/migrations frontend/src/features/stewardiq data/voting` | No match | holdout |
| AC-27 | 2 | e2e stack | `GET /meetings?status=open` | Lists the Kinder Morgan meeting of 2026-05-13 and the Nucor meeting of 2026-05-14 | holdout |
| AC-28 | 2 | e2e stack | `GET /meetings/<Nucor 2026-05-14>` | ≥ 10 facts; each has `document_id`, `page`, a non-empty `quote` and `grounded` true | holdout |
| AC-29 | 2 | e2e stack | For each fact of AC-28, `GET /documents/<document_id>`, then `is_grounded(quote, text)` | True for every fact | holdout |
| AC-30 | 2 | `data/voting/proxy_2026/README.md` | Recompute SHA-256 of each file in `documents/` | Equals the README's value | unit |
| AC-31 | 2 | Golden set | `arp golden-set precision --schema-file backend/tests/golden/proxy_governance_facts/schema.json --cases backend/tests/golden/proxy_governance_facts/cases.json --documents-dir backend/tests/golden/proxy_governance_facts/documents --min-precision 0.9` | Exits 0 | golden |
| AC-31b | 2 | Stand-in extraction returning 3 values with quotes, one quote not in the document | `arp voting facts --meeting <id> --document <id>` | 3 facts stored with `source` `extraction`, page and quote; 2 `grounded` true, 1 false | unit |
| AC-32 | 3 | e2e stack, F-meeting, F-facts, nothing evaluated | Open `#/proxybeacon` | h1 "ProxyBeacon"; the tab "Ballots and grounding" is the current one; three columns side by side; the "Needs you" count equals the sum of `open_items` of `GET /meetings?status=open` | holdout |
| AC-33 | 3 | e2e stack, F-meeting, F-facts, analyst1 | Journey: open `#/proxybeacon`, pick the meeting row "Test Corp" ("14 May 2025 · 7 items"), click "Evaluate meeting", pick item 1 | Item 1 shows "against" and "board.independence" under its text; after a reload both still show | holdout |
| AC-34 | 3 | AC-33 done, approver1 | Journey: open `#/proxybeacon`, Test Corp, item 4, click "Approve" | Row shows "Approved"; detail "Evaluated by analyst1 · Approved by approver1"; Needs you count one lower; after a reload all three hold | holdout |
| AC-35 | 3 | AC-33 done, analyst1 | Journey: open `#/proxybeacon`, Test Corp, item 6, "Override", choose "against", type a 25-character reason, confirm | Row shows "Override requested" in `--arp-amber`; after a reload it still does; signed in as approver2, the detail offers "Approve" and "Reject override" | holdout |
| AC-35b | 3 | e2e stack, F-meeting, F-facts; approver1 evaluated `M1` | Open item 4's detail as approver1, then as analyst1 | approver1 sees no "Approve" and "Approve needs an approver other than approver1."; analyst1 sees no "Approve" and "Approve needs an approver." | holdout |
| AC-36 | 3 | AC-33 done | Click fact `board_independence_pct` in item 1's trace | Source column shows "Test Corp 2025 Proxy Statement", "Page 12" and "Test Corp board_independence_pct: 45." inside a `mark` | holdout |
| AC-36b | 3 | AC-33 done, the 6 peers of AC-38a | Open `#/proxybeacon?meeting=M1` without picking a fact | Source column shows "Pick a fact in an item's trace to see the page it comes from." and "Test Corp against sector peers" with a row `board_independence_pct`, "45 %", "65 %", "17th" | holdout |
| AC-37 | 3 | F-facts as in AC-12, evaluated | Open item 2, click the `attendance_pct` fact of its `board.attendance` entry | Source column shows "Not grounded, not used" in `--arp-amber` | holdout |
| AC-38a | 3 | Evaluated; grounded `board_independence_pct` facts for 6 other Utilities companies: 40, 50, 60, 70, 80, 90 | Open item 1's detail | "45 % · sector median 65 % · 17th percentile" | holdout |
| AC-38b | 3 | Same with 4 peers | Open item 1's detail | "Too few peers" | holdout |
| AC-39 | 3 | Evaluated, no other recommendations | Open `#/stewardiq` | Section "Votes to decide" shows "7" and "14 May 2025" and a link "ProxyBeacon" to `#/proxybeacon` | holdout |
| AC-40 | 3 | e2e stack | Open `#/proxybeacon` | The sidebar group "Vote" lists "ProxyBeacon" linking `#/proxybeacon` | holdout |
| AC-41b | 3 | AC-35 done, approver2 | Journey: open `#/proxybeacon`, Test Corp, item 6, "Reject override" | Row shows "for"; after a reload still "for" | holdout |
| AC-55 | 3 | e2e stack, F-meeting, F-facts | Journey: open `#/proxybeacon/lab`, pick "Test Corp · 14 May 2025" in the meeting select | The address is `#/proxybeacon/lab?meeting=M1`; "Test Corp 2025 Proxy Statement · 16 facts · 16 grounded"; the facts table has 16 rows, each "Verified"; after a reload the same | holdout |
| AC-55b | 3 | e2e stack (N-PX ledger loaded), F-meeting, F-facts | Open `#/proxybeacon/lab` | The meeting select has at most the meetings of `GET /meetings?status=open` and contains "Test Corp · 14 May 2025" | holdout |
| AC-55c | 2 | e2e stack | `GET /meetings?status=open` | The Nucor 2026-05-14 and Kinder Morgan 2026-05-13 meetings have a non-null `company_uuid`, and `companies` has a `cik` identifier for each | holdout |
| AC-55d | 3 | Evaluated, viewer1 | Open `#/proxybeacon?meeting=M1`, item 7 (`refer`) as approver1, then item 1 as viewer1 | approver1 sees no "Approve" and "Refer needs an override first"; viewer1 sees no "Approve", "Override", "Reject override" or "Evaluate meeting" | holdout |
| AC-55e | 3 | Waiting with `ballots` 2 | Call `alsoWaiting` | An entry "2 ballots also wait, in ProxyBeacon →" with `href` `#/proxybeacon` | unit |
| AC-56 | 3 | F-facts as in AC-12, evaluated | Open `#/proxybeacon/lab`, pick Test Corp | The row "attendance_pct · Carl Dahl" shows "Not grounded" in `--arp-amber`; the verdict table has the row `board.attendance`, "2 · Carl Dahl", "Missing fact" | holdout |
| AC-57 | 2 | Stand-in EDGAR source returning one DEF 14A for a company with a CIK, stand-in extraction returning 3 values with quotes (one not in the document) | Call the lab route twice | Both 200 with `facts_stored` 3 and `grounded` 2; `vote_documents` holds one row for that file | unit |
| AC-58 | 2 | F-meeting (`CU1` has no CIK identifier) | analyst1 `POST /meetings/M1/lab` | 422 "No CIK for Test Corp" | holdout |
| AC-59 | 2 | F-meeting | viewer1 `POST /meetings/M1/lab` | 403 "Requires role 'analyst' or higher" | holdout |
| AC-60 | 3 | e2e stack, F-meeting | `GET /meetings?status=all&company_uuid=CU1` | Exactly one meeting, `M1` | holdout |
| AC-61 | 3 | e2e stack, network to EDGAR available | Evaluator opens `#/proxybeacon/lab`, picks the Nucor meeting of 2026-05-14, clicks "Fetch and extract" | The button reads "Fetching and extracting…" while it runs; then a document line for Nucor's 2026 proxy statement and a facts table appear | evaluator |
| AC-42 | 3 | `#/proxybeacon` and `#/proxybeacon/lab` at 1440 and 390 px, Marine and Schneeweiß | Evaluator looks | Columns stack at 390 px with no horizontal scroll; amber only on open counts, `refer`, "Override requested", "Missing fact" and ungrounded facts; no card frames; no one-sided thick borders | evaluator |
| AC-43 | 4 | e2e stack | Open `#/proxybeacon/policy` | The tab "Policy and backtest" is current; the sub-line starts "Version 0 · active · bundled draft"; 46 positions in 11 groups; 12 marked "Checked"; "Social shareholder proposals" shows the action "case by case" | holdout |
| AC-44a | 4 | Evaluated | `POST /preview` with the draft but `min_attendance_pct` 65 | `changed` has no `M1-2` entry | holdout |
| AC-44b | 4 | Evaluated | `POST /preview` with `min_attendance_pct` 65 and `max_mandates_non_executive` 6 | `changed` has `{item_id: "M1-2", from: "against", to: "for", description: "Elect Director Carl Dahl", issue_ids: ["board.overboarding", "board.attendance"]}` | holdout |
| AC-45 | 4 | Evaluated, analyst1 | Journey: open `#/proxybeacon/policy`, Edit `pay.quantum`, set `max_peer_percentile` 96, "Preview", then "Save as version" | Preview lists "Test Corp, item 3: against → for, pay.quantum"; then "Version 1 · saved by analyst1 · not active"; after a reload the version line still shows | holdout |
| AC-46a | 4 | AC-45 done | analyst1 views `#/proxybeacon/policy` | "Activate" disabled with "Needs an approver other than analyst1" | holdout |
| AC-46b | 4 | AC-45 done | Journey: approver1 opens `#/proxybeacon/policy`, clicks "Activate" on version 1 | "Version 1 · active · activated by approver1"; after a reload the same | holdout |
| AC-47 | 4 | Evaluated, F-filed | `GET /api/stewardship/voting/check?meeting_id=M1` | `checked` 6, `agreement_pct` 66.7, `not_checkable` 1; `disagreements` for items 1 (filed `for`, policy `against`) and 5 (filed `abstain`, policy `for`) | holdout |
| AC-48 | 4 | AC-47 data | Open `#/proxybeacon/shadow?meeting=M1` | "Agreement 66.7 %"; 2 disagreement rows; "Not checkable: 1" | holdout |
| AC-49 | 4 | Evaluated, AC-17a | `GET /export.csv?meeting_id=M1` | `text/csv`; the header above; 7 data rows; `M1-4` row: `for`, `approved`, `positions` empty, `approver1`; `M1-2` row `positions` `board.overboarding;board.attendance` | holdout |
| AC-50 | 4 | Evaluated, AC-18b | `GET /significant-votes.json?year=2025` | A list whose `item_id`s are exactly `M1-1`, `M1-2`, `M1-3`, `M1-5`, `M1-6`; each entry has the 7 keys above | holdout |
| AC-50b | 4 | Evaluated, AC-18b | `GET /significant-votes.json` (no `year`) and `?year=2024` | Without `year` the same 5 `item_id`s; with 2024 an empty list | holdout |
| AC-62 | 4 | Evaluated, F-filed, no other recommendations | Open `#/proxybeacon` | KPI strip: "66.7 %" over "shadow agreement, 4 of 6"; "4" over "significant votes"; "7" over "recommendations to decide" in `--arp-amber` | holdout |
| AC-62b | 4 | Evaluated | Open `#/proxybeacon`, item tab "Significant" | Count 4; the items 1, 2, 3 and 5 of Test Corp | holdout |
| AC-63a | 4 | e2e stack | `GET /rule-check?issue_id=board.independence&value=45`, then `value=55` | `{issue_id: "board.independence", parameter: "min_independent_pct", limit: 50, fires: true}`; then `fires` false | holdout |
| AC-63b | 4 | e2e stack | `GET /rule-check?issue_id=pay.say_on_pay&value=1` | 422 "No numeric check for 'pay.say_on_pay'" | holdout |
| AC-63c | 4 | e2e stack | Journey: open `#/proxybeacon/policy`, "Live guideline check", pick `board.independence`, type 45 | "min_independent_pct 50 → Fires: against"; typing 55 shows "min_independent_pct 50 → Passes" | holdout |
| AC-64 | 4 | AC-17a done | `GET /audit/events?limit=50` | Newest first; the first entry has `action` `approve`, `actor` `approver1`; length = rows in `vote_recommendation_events` (≤ 50) | holdout |
| AC-65 | 4 | AC-17a done | Journey: open `#/proxybeacon/shadow`, click "Verify chain" | "Valid · <n> events · no broken links" with n = rows in `vote_recommendation_events`; the audit table's first row shows "approve" and "approver1" | holdout |
| AC-66 | 4 | Evaluated, analyst1 | Journey: open `#/whatif`, set "Min attendance, %" to 65 and "Max board seats, non-executive" to 6 | "Flipped recommendations (1)"; the row "Test Corp", "2 · Elect Director Carl Dahl", "against", "for", "board.overboarding, board.attendance"; `GET …/voting_guidelines` still lists only version 0; after a reload the two sliders show their active values and "Flipped recommendations (0)" | holdout |
| AC-66b | 4 | Evaluated | Open `#/whatif` | "Flipped recommendations (0)", "No recommendation changes with these thresholds." and "7 items in scope"; each slider shows "Active version: <its draft value>" | holdout |
| AC-66c | 4 | Evaluated, viewer1 | Open `#/whatif` | Every slider is disabled; "Simulation needs role analyst" | holdout |
| AC-41c | 4 | e2e stack, Evaluated | Evaluator looks at `#/proxybeacon` and `#/proxybeacon/shadow` | "Export decisions (CSV)" downloads the selected meeting's CSV; "Significant votes (JSON)" opens the JSON | evaluator |
| AC-42b | 4 | `#/proxybeacon/policy`, `/shadow` and `#/whatif` at 1440 and 390 px, Marine and Schneeweiß | Evaluator looks | No horizontal scroll at 390 px; thresholds and "What changes" without card frames; amber only on the "recommendations to decide" figure when > 0 and on "Broken at event …" | evaluator |
| AC-67 | 5 | F-meeting, F-mandate, analyst1 | `POST /mandates/pfn/exceptions {exception_type: "voting_override", theme: "climate.shareholder_proposals", vote_direction: "against", note: "Client votes climate proposals stricter"}` | 201; `vote_direction` `against`; `decision` `pending` | holdout |
| AC-68a | 5 | F-mandate | The same without `vote_direction` | 422 "vote_direction is required for voting_override" | holdout |
| AC-68b | 5 | F-mandate | The same with `company_id` of a holding | 422 "company_id is not allowed for voting_override" | holdout |
| AC-68c | 5 | F-mandate | The same with `theme` "climate.nothing" | 422 "Unknown voting position 'climate.nothing'" | holdout |
| AC-68d | 5 | F-mandate | `exception_type` `exclusion_list` with a held `company_id` and `vote_direction` `for` | 422 "vote_direction is only allowed for voting_override" | holdout |
| AC-69 | 5 | Evaluated, AC-67 done, approver1 adopted it | `GET /meetings/M1/split` | `mandates` `[ins "Insurance Group", pfn "Pension fund North"]`; `M1-5` `house` `for`, `directions` `{ins: for, pfn: against}`; every other item has both directions equal to `house` | holdout |
| AC-69b | 5 | Evaluated, AC-67 done, not decided | `GET /meetings/M1/split` | Every item's `directions` equal `house` (a pending override changes nothing) | holdout |
| AC-69c | 5 | AC-69 data | `GET /meetings/M1` | `M1-5` `final_direction` still `for` (an override never changes the house recommendation) | holdout |
| AC-69d | 5 | F-mandate | `voting_override` with `vote_direction` "withhold" | 422 "vote_direction must be for, against or abstain" | holdout |
| AC-70 | 5 | AC-69 data, plus an `ins` override `social.shareholder_proposals` → `abstain` adopted by approver2 | `GET /split-summary` | `split_items` 2; `pfn` `voting_overrides` 1, `split_items` 1; `ins` `voting_overrides` 1, `split_items` 1 | holdout |
| AC-71 | 5 | AC-70 data | `GET /export-split.csv?meeting_id=M1` | `text/csv`; header `company,meeting_date,item_number,mandate,house_direction,mandate_direction`; exactly the rows `Test Corp,2025-05-14,5,Pension fund North,for,against` and `Test Corp,2025-05-14,7,Insurance Group,refer,abstain` | holdout |
| AC-72 | 5 | Engine unit fixture: override on `board.attendance` and a recommendation whose `board.attendance` outcome is `skipped` | Compute the mandate direction | The recommendation's `final_direction` | unit |
| AC-73 | 5 | Evaluated, F-mandate, analyst1 | Journey: open `#/proxybeacon/policy`, "Add voting rule" for Pension fund North, pick "Climate shareholder proposals" and "against", type a 25-character note, click "Add rule" | The mandate row shows "Waiting for a second person" in `--arp-amber`; after a reload it still does | holdout |
| AC-73b | 5 | AC-73 done, approver1 | Journey: open `#/proxybeacon/policy`, click "Adopt" on the pending Pension fund North rule | The mandate's voting rules read "Climate shareholder proposals: against"; no "Waiting for a second person"; after a reload the same; signed in as analyst1 before the adoption, the row shows no "Adopt" | holdout |
| AC-74 | 5 | AC-73 adopted by approver1 | Open `#/proxybeacon?meeting=M1`, then `#/proxybeacon/policy?meeting=M1` | Item tab "Split" with count 1; KPI "1" over "split across mandates"; the matrix cell Pension fund North × item 5 shows "against" with an amber dot | holdout |
| AC-75 | 5 | e2e stack | Open `#/stewardship/mandates` and `#/stewardiq/overlay` | Both land on `#/proxybeacon/policy` | holdout |
| AC-76 | 5 | Slice-5 branch | `pytest backend/tests/test_stewardiq_client_overlay.py`, file unchanged from `main` | Passes | unit |
| AC-77 | 5 | Slice-5 branch | `arp db upgrade` twice on an empty database, then `cd backend && alembic heads` | Both upgrades succeed; exactly one head | unit |
| AC-78 | 6 | e2e stack, a `stw_engagements` row for `TC1` (`company_uuid` `CU1`) | Open `#/issuer360` | The address becomes `#/issuer360/<company_uuid of the first row>`; h1 "Issuer 360"; "Companies (<n>)" with n = distinct `company_uuid`s of `GET /issuers` and `GET /meetings?status=open` | holdout |
| AC-78b | 6 | Component test: both sources answer empty lists | Render Issuer 360 at `#/issuer360` | "None yet."; the address stays `#/issuer360` | unit |
| AC-79 | 6 | Evaluated | Journey: open `#/issuer360/CU1`, click "Open in ProxyBeacon" | Before the click "Meetings and recommendations" shows "14 May 2025" with "7 ballot items, 3 against" and a 7-row item table whose row 1 shows "against"; after it the address is `#/proxybeacon?meeting=M1` and Test Corp is the selected meeting | holdout |
| AC-80 | 6 | F-filed | Open `#/issuer360/CU1` | "Votes filed" has 7 rows | holdout |
| AC-81 | 6 | e2e stack | Open `#/issuerWarRoom/CU1` and `#/stewardiq/war-room/CU1` | Both land on `#/issuer360/CU1` | holdout |
| AC-82 | 6 | e2e stack, F-meeting | Click "Stage gap briefing" on `#/issuer360/CU1` | A download named "Test Corp briefing.md" whose content equals `GET /issuers/CU1/brief` | holdout |
| AC-83 | 6 | Evaluated, no `stw_engagements` row for `TC1` | Open `#/issuer360`, tab "Not engaged", type "test" in the search; then add a `stw_engagements` row for `TC1` and reload with tab "Engaged" | First Test Corp is listed under "Not engaged" with "Votes to decide"; after the engagement it is listed under "Engaged" with "Engaged" | holdout |
| AC-83b | 6 | Evaluated; a `stw_engagements` row for `TC1` with one commitment (status open) | Open `#/issuer360/CU1` | "Engagements" has 1 row; "Commitments" has 1 row and "1 open · 0 fulfilled · 0 broken"; "Identifiers" and "Timeline" are present ("None yet." when empty) | holdout |
| AC-84 | 6 | Slice-6 branch | `pytest backend/tests/test_stewardiq_war_room.py`, file unchanged from `main` | Passes | unit |
| AC-85 | 6 | `#/issuer360/<uuid>` at 1440 and 390 px, Marine and Schneeweiß | Evaluator looks | Columns stack at 390 px with no horizontal scroll; no card frames; amber only on open counts, `refer` and "Override requested" | evaluator |
| AC-86 | 7 | e2e stack; analyst1 opened an issue with theme "board_governance" for `TC1` "Test Corp" through `POST /api/engagement/records/TC1/issues?name=Test Corp` | Journey: open `#/engagements`, click the row "Test Corp: board_governance" | The row reads "identified · private engagement · opened <d Mon yyyy of today>"; the issue panel opens under it with the heading "Escalation-lever decision"; after a reload the row is still listed | holdout |
| AC-87 | 7 | AC-86 data, analyst1 | Journey: in that panel pick "written escalation to board" in "Escalation stage", click "Set escalation stage" | The row reads "identified · written escalation to board · opened …"; after a reload the same | holdout |
| AC-88 | 7 | e2e stack | Open `#/engagements` | "Who to engage next" has at most 10 rows, in descending score, none of them a company with `open_engagements` > 0 in `GET /worklist` | holdout |
| AC-89 | 7 | e2e stack, analyst1 | Journey: "Open engagement" on the first row of "Who to engage next", type the theme "board_governance", click "Open issue" | `GET /api/engagement/records` has a record for that company with an open issue "board_governance"; the row is gone from "Who to engage next" and listed under "Open issues"; after a reload the same | holdout |
| AC-89b | 7 | AC-86 data; a correspondence entry added through `PostgresEngagementStore` (type letter, summary "Asked for a board refresh", logged by analyst1) on that issue | Open `#/engagements` | "Post-call documentation" lists "Test Corp · letter" over "Asked for a board refresh" with "Logged by analyst1."; the issue row shows "last contact <d Mon yyyy>" | holdout |
| AC-89c | 7 | AC-86 data, the issue then set to `resolved` through the store | Open `#/engagements` | "Closed objectives (1)" lists "Test Corp: board_governance" with "resolved"; "Open issues" no longer lists it | holdout |
| AC-90 | 7 | e2e stack, analyst1 | Journey: open `#/engagements/universes`, type "Coal exit" in "Universe name", save | "Saved universes" lists "Coal exit" with "0 confirmed, 0 proposed"; after a reload it still does | holdout |
| AC-91 | 7 | A, B, C = the first three `issuer_id`s of `GET /worklist`; programmes P1 with A, B and P2 with B, C proposed through the programme routes | Tick P1 and P2; read "Merged set"; switch to "Intersection" | Union "Merged set (3)" with B's "In universes" "P1, P2"; intersection "Merged set (1)" with only B | holdout |
| AC-92 | 7 | e2e stack | Open `#/engagement`, `#/stewardship/workbench`, `#/selection` and `#/stewardiq/selection` | The first two land on `#/engagements`, the last two on `#/engagements/universes` | holdout |
| AC-93 | 7 | Slice-7 branch | `git ls-files frontend/src/features/stewardiq/SelectionWorkbench.tsx frontend/src/features/stewardiq/selectionApi.ts frontend/src/pages/EngagementDashboard.tsx frontend/src/pages/steward/workbench.tsx`; `npx knip` | No file listed; knip reports nothing new | unit |
| AC-94 | 7 | e2e stack | Read the process steps of every workspace (`WORKSPACES` in `lib/processes.ts`) | No step opens `stewardship/workbench`; the steps that did open `engagements` with the label "StewardIQ · Engagements" | unit |
| AC-95 | 7 | e2e stack; by SQL an open issue with `fir_theme` `climate_mitigation` on the record of a house-universe company X; analyst1 | Journey: open `#/engagements/universes`, click "Climate engagement programme", tick X in "Suggestions", "Propose", tick the programme, then "Confirm proposed" | The merged set lists X as "proposed", then "confirmed"; after a reload X is still "confirmed" | holdout |
| AC-96 | 8 | AC-18b done (override by analyst1); approver1 saved guideline version 1; analyst1 created an outreach draft on the AC-86 issue of `TC1`; analyst1 created a pending `exclusion_list` exception for `pfn` (F-mandate) | `GET /api/stewardship/review-queue` | At least these 4 items, one of each kind, newest `staged_at` first; the `vote_override` title "Item 6 Approve Reverse Stock Split: for → against", `staged_by` `analyst1`; `ballots` = `GET /api/waiting` `ballots` | holdout |
| AC-96b | 8 | A pending triage item proposed by analyst1 (created the way `backend/tests/test_stewardiq_triage.py` creates one) | `GET /review-queue`, then approver1 clicks "Ratify" on it in `#/stewardship/review` | The queue has a `triage_item` with that item's `title`, `staged_by` `analyst1`; after the click `GET /triage?status=pending` no longer lists it and the row is gone | holdout |
| AC-97 | 8 | AC-96 data, approver2 | Journey: open `#/stewardship/review`, click "Approve" on the vote override | The row leaves the list; `M1-6` has status `approved`; after a reload the row is still gone | holdout |
| AC-97b | 8 | AC-96 data, approver2 | Journey: "Approve" on the outreach draft | The row leaves; `GET /drafts` shows the draft with `status` `approved`; after a reload the row is still gone | holdout |
| AC-97c | 8 | AC-96 data, approver2 | Journey: "Reject" on the vote override | The row leaves; `M1-6` is `evaluated` with `final_direction` `for`; after a reload the row is still gone | holdout |
| AC-97d | 8 | AC-96 data, approver2 | Journey: "Decline" on the client exception | The row leaves; the exception's `decision` is `decline`; after a reload the row is still gone | holdout |
| AC-97e | 8 | AC-18b done but `M1` evaluated by approver1 and overridden by analyst1 | approver1 opens `#/stewardship/review` | The vote override row shows no "Approve" and "Needs an approver other than approver1", and does show "Reject" | holdout |
| AC-98 | 8 | AC-96 data | approver1 opens `#/stewardship/review` | The guidelines version row shows "Needs an approver other than approver1" and no "Activate"; signed in as analyst1, every row shows "Needs an approver" or "Needs an approver other than analyst1" | holdout |
| AC-99 | 8 | AC-96 data, approver2 | Journey: "Activate" on the guidelines version, "Adopt" on the client exception | `GET …/voting_guidelines` `active_version` 1; the exception's `decision` `adopt`; both rows gone after a reload | holdout |
| AC-100 | 8 | e2e stack | Open `#/triage`, `#/stewardiq/triage`, `#/portfolioMonitor`, `#/stewardiq/monitor` | The first two land on `#/stewardship/review`, the last two on `#/issuer360` | holdout |
| AC-101 | 8 | e2e stack | Open `#/stewardiq` | The sidebar shows exactly the groups and links of "Navigation" in that order and no group "More" | holdout |
| AC-102 | 8 | Evaluated, no other recommendations | Open `#/stewardiq` | The head button "Open ProxyBeacon" links `#/proxybeacon`; under the head a status word that starts with "7 votes to decide" | holdout |
| AC-103 | 8 | Slice-8 branch | `git ls-files frontend/src/features/stewardiq/triage frontend/src/features/stewardiq/portfolio-monitor`; `frontend/tests/StewardReporting.test.tsx` unchanged from `main` | No file listed; that test passes | unit |
| AC-103b | 8 | e2e stack | Open `#/stewardship/drafting`, `#/stewardship/reporting`, `#/rfp` | h1 "Drafting", "Reporting", "RFP Answers" | holdout |
| AC-105 | 1 | Each slice's branch | `pytest` on `test_stewardship_worklist.py`, `test_stewardship_drafting.py`, `test_stewardiq_triage.py`, `test_stewardiq_portfolio_monitor.py`, `test_postgres_engagement_store.py`, `test_engagement_orchestrator.py`, each unchanged from `main` | All pass | unit |
| AC-106 | 7 | e2e stack | Open `#/stewardship`, then the StewardIQ workspace page | `#/stewardship` shows h1 "Drafting"; the head button "New engagement →" links `#/engagements` | holdout |
| AC-106b | 8 | Slice-8 branch | Read `WORKSPACES.stewardiq` and `STEWARDIQ_GROUPS` | `screens`, `row`, `more`, the three processes and the groups equal the "Navigation" section; `alsoWaiting`'s decisions entry links `#/stewardship/review` | unit |
| AC-106c | 4 | Version with `laggard_threshold` of a position set to a number; analyst1 edits it to empty and saves | `GET …/voting_guidelines/versions/<n>` | That parameter is `null` | unit |
| AC-104 | 8 | Every new screen at 1440 and 390 px, Marine and Schneeweiß | Evaluator looks | No horizontal scroll; cards only for decisions, a live agent or chat (the unchanged issue panel on Engagements keeps its card: it holds the research and drafting agents); no one-sided thick borders; amber only where a person must act | evaluator |
| AC-51a | 1 | Fresh e2e stack | `GET /api/stewardship/policies/{priority_weights,phrase_blocklist,monitoring_rules}` | Each 200 with `active_version` 0 and `active` equal to that policy's bundled default file | holdout |
| AC-51b | 1 | approver1 saved `priority_weights` version 1 | analyst1 activates it | 200 (no role check for this policy) | holdout |
| AC-52 | 1 | Slice-1 branch | `pytest backend/tests/test_stewardship_npx_load.py`, file unchanged from `main` | Passes | unit |
| AC-53 | 1 | F-meeting, F-filed, evaluated | `GET` the War-Room of `CU1` | `votes` has 7 entries, each with `item_number`, `description`, `vote` | holdout |
| AC-54 | 1 | Code of all slices | `git grep -n -i -E "proxyedge|broadridge|submit_vote|cast_vote" -- backend/arp frontend/src` | No match | holdout |
