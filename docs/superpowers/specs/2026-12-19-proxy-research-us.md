# Proxy research USA: a direction for every US ballot item, written rationale, comparison with the provider

Status: Draft 2026-12-19 (owner go 2026-12-19 23:54 Berlin, feature branch only, not reviewed by spec-critic yet: owner token limit 2026-12-19)
Slug: `proxy-research-us`
Risk: slice 1 `risk:normal` (pure engine), slice 2 `risk:normal` (new schema fields, no DDL), slice 3 `risk:high`
(new table, Alembic revision), slice 4 `risk:normal`
Size: `L`, four slices, one PR each, in order 1 → 2 → 3 → 4. Each PR says `Spec: proxy-research-us` and lists its
rows in a line `Rows: AC-…`.
Plan: stream 1 of "Plan: ISS, MSCI und ESG-Anbieter ersetzen, Green Bonds, Themenprodukte"
(https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j). Builds on `stewardiq-stewardos` (shadow season, PR #527) and on
`wave1-foundation` slice 4 (8-K for vote results) only for AC-24.

## Summary

The 2027 US shadow season must show that ARP's own research is good enough to drop the provider's US research in
July 2027 (owner cards 2026-12-19 23:31 Berlin: USA 2027, global 2028; keep the voting platform for agendas and vote
execution, ARP replaces only research and recommendations). Today the engine gives an automatic direction only for
`director_election` and `auditor_ratification`; every other kind is `refer`. This spec:

1. gives every US ballot kind a direction from the house policy (the 46 positions are drafted already),
2. extracts the pay and capital facts those positions need from the DEF 14A,
3. stores a written rationale per item, the thing an analyst and a client actually read, and
4. compares ARP's direction with the provider's recommendation per item and per kind, so the July decision has numbers.

## Basis

- Engine: `arp/stewardship/voting.py`. `classify()` kinds: `director_election`, `say_on_pay`, `auditor_ratification`,
  `share_issuance`, `shareholder_proposal_environmental`, `shareholder_proposal_social`,
  `shareholder_proposal_governance`, `other`. `PILOT_KINDS = ("director_election", "auditor_ratification")`; other
  kinds get `refer` plus a trailing `pilot.scope` out-of-scope entry. Twelve checks in `CHECKS`, fact keys in
  `COMPANY_FACT_KEYS`, `DIRECTOR_FACT_KEYS`, `FEE_FACT_KEYS`. `evaluate(kind, director, facts, positions, escalating)`.
- Policy: `arp/stewardship/data/house_voting_policy_draft.json`, 46 positions with `issue_id`, `action`,
  `vote_target`, `parameters`, `scope`, `rationale` (e.g. `pay.say_on_pay`, `pay.quantum`, `pay.performance_alignment`,
  `pay.equity_plans`, `capital.share_buybacks`, `capital.mergers_acquisitions`, `climate.shareholder_proposals`,
  `social.shareholder_proposals`, `gov.shareholder_proposals`).
- DEF 14A facts: `arp/domains/stewardiq/vote_facts.py::voting_schema()` (schema `sch_proxy_governance_facts`, company
  and up to 20 director fields), `vote_lab.py` fetches the newest DEF 14A.
- Shadow season: `vote_season.py` (`freeze`, `compare(items)` → `checked`, `agreement_pct`, `not_checkable`,
  `by_class` over `CLASSES = ("factual_error", "policy_difference", "timing", "judgment")`), `vote_shadow.py`,
  provider file load `vote_provider.py` (`arp voting load-provider`, table `vote_provider_recommendations`), N-PX ledger.
- Provider use for comparison is licensed (owner 2026-12-13).

## Decisions taken (defaults)

1. **All kinds get a direction.** `PILOT_KINDS` is replaced by a setting `voting_auto_kinds` (default: all eight kinds
   from `classify`). The `pilot.scope` entry appears only for kinds not in the setting. Setting it to the old two kinds
   restores today's behaviour exactly.
2. **New checks**, appended to `CHECKS` in this order, each reading the named policy parameter:
   - `pay.performance_alignment` on `say_on_pay`: against when `tsr_3y_percentile < parameters.min_tsr_percentile`
     **and** `ceo_pay_peer_percentile > parameters.max_peer_percentile_when_lagging`.
   - `pay.equity_plans` on new kind `equity_plan`: against when `plan_dilution_pct > parameters.max_dilution_pct` or
     `plan_allows_repricing` is true.
   - `capital.share_buybacks` on new kind `share_buyback`: against when `buyback_pct_of_shares > parameters.max_pct`.
   - `capital.mergers_acquisitions` on new kind `merger`: always `refer` (judgment item, analyst decides).
   - `climate.shareholder_proposals`, `social.shareholder_proposals`, `gov.shareholder_proposals` on the matching
     `shareholder_proposal_*` kind: the position's `action` when the proposal text matches one of the position's
     `parameters.support_topics` keywords (case-insensitive), else `against`.
3. **New kinds** `equity_plan`, `share_buyback`, `merger` come from `classify` keywords: `equity plan`, `incentive
   plan`, `stock plan` → `equity_plan`; `repurchase`, `buyback`, `buy back` → `share_buyback`; `merger`, `acquisition`,
   `business combination` → `merger`. They are checked before `other`, after the existing kinds.
4. **New facts** (company level, need `fiscal_period` like the fee facts): `tsr_3y_percentile`, `plan_dilution_pct`,
   `plan_allows_repricing` (bool), `buyback_pct_of_shares`. Added as fields to `voting_schema()`.
5. **Rationale.** Each evaluated item stores `rationale_text`: one sentence per failed or passed check, in check order,
   built from the position's `rationale` plus the measured value and the limit (template:
   `<check label>: <value> against a limit of <limit> (<position rationale>)`). No LLM writes it. `refer` items say
   `Referred to an analyst: <reason>`.
6. **Comparison** reuses `vote_season.compare` and adds a split by kind: `GET /api/stewardship/voting/compare?season=
   <year>&provider=<name>` returns `{"overall": <compare()>, "by_kind": {<kind>: <compare()>}}` over frozen meetings.
7. **Throughput** is measured, not built: `arp voting season-report --season 2027` prints meetings, items, items with a
   direction, items `refer`, median minutes from agenda load to freeze.

## Slice 1: engine for all kinds

Decisions 1 to 3 and 5 in `arp/stewardship/voting.py` (pure). Policy parameters for the new checks are added to the
draft policy file with these defaults: `min_tsr_percentile` 25, `max_peer_percentile_when_lagging` 50,
`max_dilution_pct` 10, `max_pct` (buybacks) 10, `support_topics` lists as in the table below.

| position | support_topics |
|---|---|
| climate.shareholder_proposals | `scope 3`, `transition plan`, `climate lobbying`, `emissions target` |
| social.shareholder_proposals | `human rights`, `pay gap`, `workforce`, `supply chain` |
| gov.shareholder_proposals | `declassify`, `majority vote`, `special meeting`, `proxy access`, `independent chair` |

## Slice 2: DEF 14A facts

Decision 4: four fields in `voting_schema()`, their prompts name the DEF 14A sections (pay-versus-performance table for
TSR, equity plan proposal for dilution and repricing, buyback authority).

## Slice 3: rationale stored

New column `rationale_text TEXT NULL` on the stored evaluation (`vote_recommendations` or the table `vote_shadow` reads),
Alembic revision on the current head. Shown in the existing item detail in the StewardIQ voting screen under
"Rationale".

## Slice 4: comparison by kind and season report

Decisions 6 and 7.

## Non-goals

- Vote execution, agenda feeds (the voting platform stays).
- Non-US markets (H2 2027 spec), client policy overlays (after StewardIQ slice 5, decided 2026-12-13).
- LLM-written rationale (later, with citations, once the rule texts are accepted by analysts).

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | default settings; a `say_on_pay` item, facts `ceo_pay_peer_percentile` 40 | `evaluate` | direction is not `refer`; no `pilot.scope` entry | holdout |
| AC-2 | `voting_auto_kinds = director_election,auditor_ratification` | `evaluate` on a `say_on_pay` item | direction `refer`; last entry `pilot.scope` out of scope (today's behaviour) | holdout |
| AC-3 | `say_on_pay`, `tsr_3y_percentile` 20, `ceo_pay_peer_percentile` 70 | `evaluate` | direction `against`; `pay.performance_alignment` failed | holdout |
| AC-4 | `say_on_pay`, `tsr_3y_percentile` 20, `ceo_pay_peer_percentile` 45 | `evaluate` | `pay.performance_alignment` passed | holdout |
| AC-5 | `say_on_pay`, no `tsr_3y_percentile` fact | `evaluate` | `pay.performance_alignment` outcome `missing_fact`; direction `refer` | holdout |
| AC-6 | description `Approve 2027 Omnibus Stock Plan` | `classify` | kind `equity_plan` | holdout |
| AC-7 | description `Authorize Share Repurchase Program` | `classify` | kind `share_buyback` | holdout |
| AC-8 | description `Approve Merger Agreement with X Corp` | `classify` | kind `merger` | holdout |
| AC-9 | must not change: description `Elect Director Jane Doe` | `classify` | kind `director_election`, director `Jane Doe` | holdout |
| AC-10 | `equity_plan`, `plan_dilution_pct` 12, `plan_allows_repricing` false | `evaluate` | direction `against`; `pay.equity_plans` failed | holdout |
| AC-11 | `equity_plan`, `plan_dilution_pct` 6, `plan_allows_repricing` true | `evaluate` | direction `against` | holdout |
| AC-12 | `share_buyback`, `buyback_pct_of_shares` 5 | `evaluate` | direction `for` | holdout |
| AC-13 | `merger` item | `evaluate` | direction `refer`; rationale `Referred to an analyst: mergers are judged case by case` | holdout |
| AC-14 | `shareholder_proposal_environmental`, text `Report on Scope 3 emissions targets` | `evaluate` | direction `for` | holdout |
| AC-15 | `shareholder_proposal_environmental`, text `Report on charitable contributions` | `evaluate` | direction `against` | holdout |
| AC-16 | `say_on_pay` failing `pay.quantum` with `ceo_pay_peer_percentile` 80, limit 75 | `evaluate` | `rationale_text` contains `pay.quantum: 80 against a limit of 75 (` | holdout |
| AC-17 | must not change: the twelve existing checks on a `director_election` item with today's test facts | `evaluate` | same direction and outcomes as on main `c729b26` | holdout |
| AC-18 | a DEF 14A stand-in with a pay-versus-performance table (company TSR percentile 31) | extraction with `sch_proxy_governance_facts` | field `tsr_3y_percentile` = 31 with a citation on that table's page | unit |
| AC-19 | the four new fields | `GET /api/extraction/schemas/sch_proxy_governance_facts` | contains `tsr_3y_percentile`, `plan_dilution_pct`, `plan_allows_repricing`, `buyback_pct_of_shares` | holdout |
| AC-20 | DB on the previous head | `arp db upgrade` twice | second run is a no-op; column `rationale_text` exists | unit |
| AC-21 | an evaluated meeting | open the item in the StewardIQ voting screen | the panel shows a "Rationale" section with the stored text | evaluator |
| AC-22 | season 2027, 3 frozen meetings, provider file loaded: 10 comparable items, 8 agree; kinds: 6 `director_election` (6 agree), 4 `say_on_pay` (2 agree) | `GET /api/stewardship/voting/compare?season=2027&provider=iss` | `overall.agreement_pct == 80.0`; `by_kind.director_election.agreement_pct == 100.0`; `by_kind.say_on_pay.agreement_pct == 50.0` | holdout |
| AC-23 | no frozen meetings in season 2027 | same call | `overall.checked == 0`, `overall.agreement_pct` null, `by_kind == {}` | holdout |
| AC-24 | same data as AC-22 | `arp voting season-report --season 2027` | prints lines `meetings 3`, `items 10`, `refer 0`; exit 0 | unit |
| AC-25 | must not change: a frozen meeting | `POST .../evaluate` | `409` | holdout |
