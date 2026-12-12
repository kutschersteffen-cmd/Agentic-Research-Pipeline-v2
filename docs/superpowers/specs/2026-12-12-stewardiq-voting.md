# StewardIQ Voting: ballot queue, voting guidelines and policy check

Status: Draft 2026-12-12, waiting for the owner (spec-critic: 3 rounds, all 68 findings fixed)
Slug: `stewardiq-voting`
Risk: slice 1 `risk:high` (new tables, one Alembic revision); slices 2–4 `risk:normal`
Size: `L`, four slices, one PR each. Each slice PR says `Spec: stewardiq-voting` and runs the Acceptance rows of its
slice (Slice column). A row of a later slice is skipped, not failed, until that slice is on `main`.

## Summary

StewardIQ can engage, draft and report, but it cannot yet prepare a vote. The vote ledger (`vote_meetings`,
`vote_items`, `vote_decisions`) only stores votes already cast, and `GET /api/waiting` always answers `ballots: 0`.
This spec adds the voting step as a **recommendation-only** desk for stewardship analysts and approvers, built from the
good ideas of the branch `feat/stewardos-proxybeacon-integration` (review 2026-12-12, project file
`stewardos-review-b405bdf/REVIEW.md`) and rebuilt inside v2 on v2's own store, auth, four-eyes rule and policy versions:

1. **Voting guidelines** as a versioned house policy (`voting_guidelines`): one position per issue with parameters and
   a rationale, saved and activated through the existing `PolicyStore`.
2. **A deterministic policy engine** that turns a ballot item plus governance facts into a recommendation with a
   **rule trace** (which positions fired, on which facts, under which policy version). No model in the decision.
3. **Governance facts with sources**: board independence, director mandates, attendance, pay percentile, auditor
   tenure and so on, each tied to a proxy statement, a page and a quote that passes the grounding check. A fact without
   a grounded quote is shown but never used by the engine.
4. **A ballot queue** in three columns (meetings, items with recommendation and trace, source inspector). An approver
   signs off; an override needs a reason and a second person.
5. **A tamper-evident audit trail**: every recommendation event is hash-chained over all of its columns.
6. **What-if and policy check**: preview how a changed guideline changes recommendations before saving, and compare
   the policy's direction with votes already filed (N-PX ledger).
7. **Peer benchmark** per numeric fact, **engagement escalation** into votes, **exports** (decisions CSV, significant
   votes JSON), and the hooks into Home's waiting count, the StewardIQ overview and the Issuer War-Room.

It stops at an approved recommendation. Nothing is sent to a voting platform (v2 removed proxy-voting execution; this
spec does not bring it back).

## Basis

- Owner request 2026-12-12 22:14 Berlin: "erstelle einen spec mit allen guten ideen zum import nach v2 StewardIQ";
  card 22:21 Berlin: delete the branch, port the good parts through the factory. Owner target for StewardIQ
  (2026-12-07): controls of research and recommendations against policy and guidelines; an end-to-end US vote research
  and recommendation system as a shadow system in 2027.
- Only ideas come from the branch; **no code, data or catalogue is copied from it** (its review found header-spoofable
  auth, self-approved overrides, an audit hash that skips fields, invented "verbatim" quotes for real companies and a
  catalogue comment naming a real asset manager).
- The positions are v2's own illustrative draft `backend/arp/stewardship/data/house_voting_policy_draft.json` (46
  positions, "common institutional-investor practice, not an approved house policy"), already on `main`; issue
  categories and titles come from `policy_issue_catalogue.json` next to it. Slice 1 leaves both files unchanged. The
  compiled `house_voting_policy_draft.graph.json` is not used by the engine.
- Mockup of the result: https://claude.ai/artifact/Lxz1yV2EYHTpUe466xpHVA ("StewardIQ nach dem Voting-Import", sample
  data, fictional companies), built on the A1+ B app prototype https://claude.ai/artifact/BwEg2BbLoN3sfQbqjFZLUJ. Where text and mockup differ, this text wins.

## What we take from the branch, and what we leave

| Idea on the branch | Here |
|---|---|
| House policy catalogue with thresholds and rationale | Taken, from v2's own draft, as `PolicyStore` policy `voting_guidelines` |
| Deterministic policy engine with rule trace | Taken, `arp/stewardship/voting.py`, pure functions |
| Governance facts with source quote | Taken, with `arp.grounding.is_grounded`; ungrounded facts never decide |
| Recommendation states and human sign-off | Taken, with v2's four-eyes rule (`domains/stewardiq/rbac.check_approval`) |
| Ballot queue in three columns | Taken, screen `#/voting` |
| SHA-256 audit chain | Taken and fixed: hash over every column, written under an advisory lock |
| What-if thresholds and backtest | Taken as "Preview" on `#/voting/guidelines` |
| Shadow agreement (policy vs. filed votes) | Taken as "Policy check" `#/voting/check` |
| Peer benchmark | Taken, in the item detail |
| Stalled engagement escalates to a vote against the chair | Taken via `stewardship.engagement_escalation` and `stw_engagements.escalation_stage` |
| Exports: decisions CSV, SRD II significant votes | Taken (slice 4) |
| Separate app, DB, Alembic chain, auth, React app | Left: v2 has them |
| Header-based demo actors, Chinese-wall RLS scopes | Left: v2 auth and roles apply |
| OPA/Rego, LangGraph, YAML policy DSL drafted by a model | Left: Python engine, parameters edited in a form |
| Shock engine, thematic universe builder, SEC HTML lab | Left: world graph (arp-lab), Selection Workbench, evidence pipeline |
| Seed data of 16 real companies with invented facts | Left: demo facts come only from real filings (slice 2) |
| Split votes per client mandate | Later, own spec: v2 holds no client voting policies yet |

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
4. **Who may do what.** `analyst` and `approver` evaluate, add facts and request overrides; only `approver` approves,
   rejects overrides and activates guideline versions. An approver may not approve a recommendation whose
   `evaluated_by` they are or whose override they requested. `evaluated_by` changes only when an evaluation changes
   the row. The reserved actor `model` can never approve.
5. **Approved is final.** Re-evaluating skips `approved` and `override_requested` items. A newly activated guideline
   version applies from the next evaluation.
6. **Demo data lives in this repo.** Slice 2 commits the 2026 proxy statements (DEF 14A) of Kinder Morgan (meeting
   2026-05-13) and Nucor (2026-05-14) as downloaded from EDGAR, plus their extracted facts, under
   `data/voting/proxy_2026/`. Both meetings already have filed votes in `data/voting/npx_urth/urth_npx_2026-06-30.csv`.
   `backend/scripts/e2e_stack.sh up` loads the N-PX ledger (slice 1) and these facts (slice 2), so the demo and the
   tests need no model call.
7. **Navigation.** StewardIQ gets a third process "Vote" with the steps Ballot queue → Voting guidelines → Policy
   check, which puts `#/voting` "Ballot queue", `#/voting/guidelines` "Voting guidelines" and `#/voting/check` "Policy
   check" into a sidebar group "Vote".
8. **Parameters the checks don't name are ignored in slice 1** (for example `chair_counts_as`,
   `markets_with_higher_threshold`, `target_by_theme`); `mandates` is the raw count of board seats.

## Dependencies

| Slice | Needs on `main` first |
|---|---|
| 1 | nothing |
| 2 | slice 1 |
| 3 | slice 1 (demo data from slice 2 only for the demo; the rows use fixtures) |
| 4 | slices 1 and 3 |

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

### Slice 3: the ballot queue screen

`#/voting` "Ballot queue". Head: sub "Recommendations from the house voting guidelines. A person approves; nothing is
sent.", buttons "Export CSV" (slice 4; the selected
meeting's `export.csv`) and "Evaluate meeting" (primary). Tabs over the items of the meetings in the queue: **Needs
you** (open items), **Against** (`final_direction` `against`), **Refer** (status `refer`), **All**, each with its count.
Three columns at ≥ 1200 px wide (meetings 280 px, items flexible, source 360 px), stacked in that order below.

- **Meetings**: rows "Company · d Mon yyyy" with the open count in amber.
- **Items**: one ruled row per item: number, text, management recommendation, the recommendation as a dot and word
  (`against` a filled ink dot, `for` a ring, `refer` amber, `override_requested` amber "Override requested", approved
  a check and "Approved"; amber means a person must act, so settled directions stay ink),
  and the fired position ids under the text. Selecting an item opens its detail under the row: the trace (position,
  outcome, rationale, the facts used as buttons), "Not checked automatically: <ids>" for `not_checked` positions, the
  benchmark of each numeric fact as "<value> <unit> · sector median <m> <unit> · <p>th percentile" ("Too few peers"
  when null), the audit line "Evaluated by <id>" (+ " · Override by <id>", " · Approved by <id>"), and the actions
  **Approve** (approvers only; hidden for the evaluator and the override requester), **Override** (direction and a
  reason of at least 20 characters), **Reject override** (approvers, on `override_requested`).
- **Source**: the selected fact's quote on paper: document title, "Page <n>", the quote inside a `mark`;
  "Not grounded, not used" in `--arp-amber` when `grounded` is false.

Hooks: the StewardIQ overview (`#/stewardiq`) shows "Votes to decide <n>" (n = `ballots`) and "Earliest open
meeting <d Mon yyyy>", linking `#/voting`; the Issuer War-Room's existing "Votes" tab gets, above its unchanged filed-vote table,
a heading "Recommendations" with one row per recommendation ("<item number> · <final direction>"), linking `#/voting`.
Its recommendations are those of meetings selected like the filed votes (`company_uuid`, `stw_companies` id or ISIN).

Benchmark text: units by key suffix: `_pct` → "%", `_years` → "years", ratio and percentile keys → no unit; the
percentile gets the English ordinal suffix (1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st).

### Slice 4: voting guidelines and policy check

`#/voting/guidelines` "Voting guidelines": "Version <n> · active · activated by <id>", then positions grouped by the
`category` of `policy_issue_catalogue.json` (11 groups: board, remuneration, audit, capital, rights, climate, nature,
social, governance, stewardship, general), each row with issue title, action, target, parameters and rationale;
positions with a check carry "Checked". **Edit** opens one position's parameters as a form; **Preview** calls
`POST /api/stewardship/voting/preview {content}` → `{changed: [{item_id, company_name, item_number, from, to,
issue_ids}], unchanged}` over every recommendation not `approved`: it re-runs the engine on current facts under the active
version and under `content`; `from`/`to` are the two `policy_direction`s, items where they are equal count as
`unchanged`, and `issue_ids` = positions whose outcome differs between the two runs, in trace order. The page lists "<company>, item <n>: <from> → <to>,
<ids>"; **Save as version** (analyst, approver) shows "Version <n> · saved by <id> · not active"; **Activate**
(approver who did not save it) makes it active; for others it is disabled with "Needs an approver other than <saver>".
The head carries a link "Significant votes (JSON)" to `significant-votes.json?year=<current year>`.

`#/voting/check` "Policy check", route `GET /api/stewardship/voting/check?meeting_id=` (optional filter): every filed
vote in `vote_decisions` whose item has a recommendation. Only filed `for`, `against`, `withhold` and `abstain` count;
other filed values are left out of every count. Filed `withhold` counts as `against`; filed `abstain` never agrees.
The filed vote is compared with `policy_direction`. `checked` = counted filed votes whose `policy_direction` is not
`refer`;
`agreement_pct` = agreeing / `checked` × 100, one decimal; `not_checkable` = counted filed votes whose `policy_direction` is
`refer`; `disagreements` = rows `{company_name, item_number, filed, policy, issue_ids}`. The page shows "Agreement
<p> %", the disagreement rows and "Not checkable: <n>"; `#/voting/check?meeting=<id>` filters by meeting.

Exports: `GET /api/stewardship/voting/export.csv?meeting_id=` (`text/csv`, header
`company,meeting_date,item_number,text,management_recommendation,policy_direction,final_direction,status,positions,approved_by`,
`positions` = fired ids joined by `;`) and `GET /api/stewardship/voting/significant-votes.json?year=` (a JSON list of `{item_id, company_name,
meeting_date, item_number, final_direction, management_recommendation, reason}` (`year` = year of `meeting_date`) for items whose
`final_direction` is neither `refer` nor management's recommendation, or with an override, or where
`stewardship.engagement_escalation` fired).

## Must not change

- `GET /api/stewardship/policies/priority_weights`, `/phrase_blocklist` and `/monitoring_rules` answer as before, and
  their activation keeps today's rule (no role check).
- The N-PX loader writes the same rows as before; the Issuer War-Room's filed-vote list is unchanged.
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
| AC-26 | 1 | Slice-1 branch | `git grep -i -n -w "dws" -- backend/arp/stewardship backend/migrations frontend/src/features/stewardiq data/voting` | No match | holdout |
| AC-27 | 2 | e2e stack | `GET /meetings?status=open` | Lists the Kinder Morgan meeting of 2026-05-13 and the Nucor meeting of 2026-05-14 | holdout |
| AC-28 | 2 | e2e stack | `GET /meetings/<Nucor 2026-05-14>` | ≥ 10 facts; each has `document_id`, `page`, a non-empty `quote` and `grounded` true | holdout |
| AC-29 | 2 | e2e stack | For each fact of AC-28, `GET /documents/<document_id>`, then `is_grounded(quote, text)` | True for every fact | holdout |
| AC-30 | 2 | `data/voting/proxy_2026/README.md` | Recompute SHA-256 of each file in `documents/` | Equals the README's value | unit |
| AC-31 | 2 | Golden set | `arp golden-set precision --schema-file backend/tests/golden/proxy_governance_facts/schema.json --cases backend/tests/golden/proxy_governance_facts/cases.json --documents-dir backend/tests/golden/proxy_governance_facts/documents --min-precision 0.9` | Exits 0 | golden |
| AC-31b | 2 | Stand-in extraction returning 3 values with quotes, one quote not in the document | `arp voting facts --meeting <id> --document <id>` | 3 facts stored with `source` `extraction`, page and quote; 2 `grounded` true, 1 false | unit |
| AC-32 | 3 | e2e stack, F-meeting, F-facts, nothing evaluated | Open `#/voting` | h1 "Ballot queue"; three columns side by side; the "Needs you" count equals the sum of `open_items` of `GET /meetings?status=open` | holdout |
| AC-33 | 3 | e2e stack, F-meeting, F-facts, analyst1 | Journey: open `#/voting`, pick "Test Corp · 14 May 2025", click "Evaluate meeting", pick item 1 | Item 1 shows "against" and "board.independence" under its text; after a reload both still show | holdout |
| AC-34 | 3 | AC-33 done, approver1 | Journey: open `#/voting`, Test Corp, item 4, click "Approve" | Row shows "Approved"; detail "Evaluated by analyst1 · Approved by approver1"; Needs you count one lower; after a reload all three hold | holdout |
| AC-35 | 3 | AC-33 done, analyst1 | Journey: open `#/voting`, Test Corp, item 6, "Override", choose "against", type a 25-character reason, confirm | Row shows "Override requested" in `--arp-amber`; after a reload it still does; signed in as approver2, the detail shows "Approve" | holdout |
| AC-36 | 3 | AC-33 done | Click fact `board_independence_pct` in item 1's trace | Source column shows "Test Corp 2025 Proxy Statement", "Page 12" and "Test Corp board_independence_pct: 45." inside a `mark` | holdout |
| AC-37 | 3 | F-facts as in AC-12, evaluated | Open item 2, click the `attendance_pct` fact of its `board.attendance` entry | Source column shows "Not grounded, not used" in `--arp-amber` | holdout |
| AC-38a | 3 | Evaluated; grounded `board_independence_pct` facts for 6 other Utilities companies: 40, 50, 60, 70, 80, 90 | Open item 1's detail | "45 % · sector median 65 % · 17th percentile" | holdout |
| AC-38b | 3 | Same with 4 peers | Open item 1's detail | "Too few peers" | holdout |
| AC-39 | 3 | Evaluated, no other recommendations | Open `#/stewardiq` | "Votes to decide 7" and "Earliest open meeting 14 May 2025", linking `#/voting` | holdout |
| AC-40 | 3 | e2e stack | Open `#/voting` | The sidebar group "Vote" lists "Ballot queue", "Voting guidelines", "Policy check" linking `#/voting`, `#/voting/guidelines`, `#/voting/check` | holdout |
| AC-41 | 3 | Evaluated | Open `#/issuerWarRoom/<CU1>`, tab "Votes" | Heading "Recommendations" with 7 rows; row 1 "1 · against"; each links `#/voting` | holdout |
| AC-41b | 3 | AC-35 done, approver2 | Journey: open `#/voting`, Test Corp, item 6, "Reject override" | Row shows "for"; after a reload still "for" | holdout |
| AC-41c | 3, 4 | e2e stack, Evaluated | Evaluator looks at `#/voting` and `#/voting/check` | "Export CSV" in the Ballot queue head downloads the selected meeting's CSV; "Significant votes (JSON)" on Policy check opens the JSON | evaluator |
| AC-42 | 3 | `#/voting` at 1440 and 390 px, Marine and Schneeweiß | Evaluator looks | Columns stack at 390 px with no horizontal scroll; amber only on open counts, `refer`, "Override requested" and ungrounded facts; no one-sided thick borders | evaluator |
| AC-43 | 4 | e2e stack | Open `#/voting/guidelines` | h1 "Voting guidelines"; "Version 0 · active"; 46 positions in 11 groups; 12 marked "Checked" | holdout |
| AC-44a | 4 | Evaluated | `POST /preview` with the draft but `min_attendance_pct` 65 | `changed` has no `M1-2` entry | holdout |
| AC-44b | 4 | Evaluated | `POST /preview` with `min_attendance_pct` 65 and `max_mandates_non_executive` 6 | `changed` has `{item_id: "M1-2", from: "against", to: "for", issue_ids: ["board.overboarding", "board.attendance"]}` | holdout |
| AC-45 | 4 | Evaluated, analyst1 | Journey: open `#/voting/guidelines`, Edit `pay.quantum`, set `max_peer_percentile` 96, "Preview", then "Save as version" | Preview lists "Test Corp, item 3: against → for, pay.quantum"; then "Version 1 · saved by analyst1 · not active"; after a reload still listed | holdout |
| AC-46a | 4 | AC-45 done | analyst1 views the guidelines | "Activate" disabled with "Needs an approver other than analyst1" | holdout |
| AC-46b | 4 | AC-45 done | Journey: approver1 opens `#/voting/guidelines`, clicks "Activate" on version 1 | "Version 1 · active · activated by approver1"; after a reload the same | holdout |
| AC-47 | 4 | Evaluated, F-filed | `GET /api/stewardship/voting/check?meeting_id=M1` | `checked` 6, `agreement_pct` 66.7, `not_checkable` 1; `disagreements` for items 1 (filed `for`, policy `against`) and 5 (filed `abstain`, policy `for`) | holdout |
| AC-48 | 4 | AC-47 data | Open `#/voting/check?meeting=M1` | "Agreement 66.7 %"; 2 disagreement rows; "Not checkable: 1" | holdout |
| AC-49 | 4 | Evaluated, AC-17a | `GET /export.csv?meeting_id=M1` | `text/csv`; the header above; 7 data rows; `M1-4` row: `for`, `approved`, `positions` empty, `approver1`; `M1-2` row `positions` `board.overboarding;board.attendance` | holdout |
| AC-50 | 4 | Evaluated, AC-18b | `GET /significant-votes.json?year=2025` | A list whose `item_id`s are exactly `M1-1`, `M1-2`, `M1-3`, `M1-5`, `M1-6`; each entry has the 7 keys above | holdout |
| AC-51a | 1 | Fresh e2e stack | `GET /api/stewardship/policies/{priority_weights,phrase_blocklist,monitoring_rules}` | Each 200 with `active_version` 0 and `active` equal to that policy's bundled default file | holdout |
| AC-51b | 1 | approver1 saved `priority_weights` version 1 | analyst1 activates it | 200 (no role check for this policy) | holdout |
| AC-52 | 1 | Slice-1 branch | `pytest backend/tests/test_stewardship_npx_load.py`, file unchanged from `main` | Passes | unit |
| AC-53 | 1 | F-meeting, F-filed, evaluated | `GET` the War-Room of `CU1` | `votes` has 7 entries, each with `item_number`, `description`, `vote` | holdout |
| AC-54 | 1 | Code of all slices | `git grep -n -i -E "proxyedge|broadridge|submit_vote|cast_vote" -- backend/arp frontend/src` | No match | holdout |
