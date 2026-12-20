# Proxy research USA: a direction for every US ballot item, written rationale, comparison with the provider

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic rounds 1-4, ready for approval)
Slug: `proxy-research-us`
Risk: slice 1 `risk:normal` (pure engine), slice 2 `risk:normal` (new schema fields, no DDL), slice 3 `risk:high`
(new column, Alembic revision), slice 4 `risk:normal`
Size: `L`, four slices, one PR each, in order 1 → 2 → 3 → 4. Each PR says `Spec: proxy-research-us` and lists its
rows in a line `Rows: AC-…`.
Plan: stream 1 of "Plan: ISS, MSCI und ESG-Anbieter ersetzen, Green Bonds, Themenprodukte"
(https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j). Builds on `stewardiq-stewardos` (shadow season, PR #527). No
dependency on `wave1-foundation`.

## Summary

For stewardship analysts running the 2027 US shadow season: ARP's own research must be good enough to drop the
provider's US research in July 2027 (owner cards 2026-12-19 23:31 Berlin: USA 2027, global 2028; keep the voting
platform for agendas and vote execution, ARP replaces only research and recommendations). Today the engine gives an
automatic direction only for `director_election` and `auditor_ratification`; every other kind is `refer`. This spec:

1. gives every US ballot kind a direction from the house policy (the 46 positions are drafted already),
2. extracts the pay and capital facts those positions need from the DEF 14A,
3. stores a written rationale per item, the thing an analyst and a client actually read, and
4. compares ARP's direction with the provider's recommendation per item and per kind, so the July decision has numbers.

## Basis

- Engine: `backend/arp/stewardship/voting.py`. `classify(description, categories, proponent)` kinds:
  `director_election`, `say_on_pay`, `auditor_ratification`, `share_issuance`, `shareholder_proposal_environmental`,
  `shareholder_proposal_social`, `shareholder_proposal_governance`, `other`. `PILOT_KINDS = ("director_election",
  "auditor_ratification")`; other kinds get `refer` plus a trailing `pilot.scope` `out_of_scope` entry. Twelve checks
  in `CHECKS`. `Outcome.outcome` is one of `fired | passed | missing | skipped | not_checked | out_of_scope`.
  `_direction`: any `fired` → `against`; else any `missing`, or a covering position with action `case_by_case` or
  `escalate` → `refer`; else `for`. A position covers an item (`_covers`) when its `vote_target` is one of the director's `roles` for `director_election`,
  else when it equals the kind or `_ALSO_COVERS[kind]` (`say_on_pay` also covers `remuneration_policy`).
- Second caller: `arp/domains/stewardiq/vote_report.py::preview` (backs `POST /api/stewardship/voting/preview`, the
  What-if screen) calls `classify` and `evaluate` twice per item, with the active and the proposed positions.
- Caller: `arp/domains/stewardiq/vote_store.py::evaluate_meeting` (calls `classify` and `evaluate` per `vote_items`
  row; refuses a frozen meeting with `409 Meeting is frozen`). Results go to table `vote_recommendations`
  (`policy_direction`, `final_direction`, `trace`, …). A freeze (`vote_meeting_freezes.snapshot`) copies every column of
  each recommendation row.
- Policy: `arp/stewardship/data/house_voting_policy_draft.json`, 46 positions. Relevant ones today:
  `pay.quantum` (`max_peer_percentile` 90), `pay.performance_alignment` (vote_target `say_on_pay`, parameters
  `max_misalignment_years`, `min_long_term_share_pct`, `min_vesting_period_years`), `pay.equity_plans` (vote_target
  `equity_plan`, `max_dilution_pct` 10, `oppose_repricing` true), `capital.share_buybacks` (vote_target
  `share_buyback`, `max_buyback_pct` 10), `capital.mergers_acquisitions` (vote_target `merger_acquisition`, action
  `case_by_case`), `climate.shareholder_proposals` (action `for`), `social.shareholder_proposals` (action
  `case_by_case`), `gov.shareholder_proposals` (action `for`), `general.default_management` (vote_target `other`,
  action `for`).
- DEF 14A facts: `arp/domains/stewardiq/vote_facts.py::voting_schema()` (schema `sch_proxy_governance_facts`, built in
  code, not in the schema registry), `vote_lab.py` fetches the newest DEF 14A. Fee facts take their period from the
  extra field `fees_fiscal_period`.
- Shadow season: `vote_season.py::compare(items)` → `checked`, `agreement_pct`, `not_checkable`, `disagreements`,
  `by_class`; provider file load `vote_provider.py` (`arp voting load-provider`, table
  `vote_provider_recommendations` with `provider`, `item_id`, `recommendation`); `GET /api/stewardship/voting/providers`.
- e2e demo data: `arp voting load-demo data/voting/proxy_2026/` loads the 2026 proxy meetings of Kinder Morgan and
  Nucor with their facts.
- Provider use for comparison is licensed (owner 2026-12-13).

## Decisions taken (defaults)

1. **All kinds get a direction.** `PILOT_KINDS` is replaced by `evaluate(..., auto_kinds: tuple[str, ...])`. The
   setting `voting_auto_kinds: list[str]` in `arp/config.py` (env `ARP_VOTING_AUTO_KINDS`, comma-separated) defaults to
   all eleven kinds (the eight of `classify` plus the three of decision 3); `vote_store.evaluate_meeting` passes it.
   The `pilot.scope` entry appears only for kinds not in `auto_kinds`. Passing `("director_election",
   "auditor_ratification")` restores today's behaviour exactly.
2. **New checks**, appended to `CHECKS` in this order. Each returns an `Outcome` with today's words (`fired`, `passed`,
   `missing`):
   - `pay.performance_alignment` on `say_on_pay`: `fired` when `tsr_3y_percentile < min_tsr_percentile` **and**
     `ceo_pay_peer_percentile > max_peer_percentile_when_lagging`; `missing` when either fact is absent; else `passed`.
   - `pay.equity_plans` on `equity_plan`, in this order: `fired` when `plan_allows_repricing` is true and
     `oppose_repricing` is true (with or without a dilution fact); else `missing` when `plan_dilution_pct` is absent;
     else `fired` when `plan_dilution_pct > max_dilution_pct`; else `passed`.
   - `capital.share_buybacks` on `share_buyback`: `fired` when `buyback_pct_of_shares > max_buyback_pct`; `missing`
     when absent; else `passed`.
   - `climate.shareholder_proposals` on `shareholder_proposal_environmental` and `gov.shareholder_proposals` on
     `shareholder_proposal_governance`: `missing` when the item text is None or empty; `passed` when the text contains
     one of the position's `support_topics` (case-insensitive substring; the matched topic is the first one in
     `support_topics` order that matches); else `fired`.
   - No new check for `merger_acquisition` and `shareholder_proposal_social`: their positions are `case_by_case`, so
     `_direction` gives `refer`. This is the house policy's choice and stays.
3. **New kinds** from `classify`, tested after the existing kinds and before `other`: description contains (case-
   insensitive) `equity plan`, `incentive plan` or `stock plan` → `equity_plan`; `repurchase`, `buyback` or `buy back` →
   `share_buyback`; `merger`, `acquisition` or `business combination` → `merger_acquisition` (the existing vote_target
   name, so the existing position covers it).
4. **`evaluate` gets the item text**: `evaluate(kind, director, facts, positions, escalating, auto_kinds, text: str |
   None)`; `vote_store.evaluate_meeting` passes `vote_items.description`. `vote_report.preview` passes the same two inputs (`settings.voting_auto_kinds`,
   the item's `description`) to both of its `evaluate` calls.
5. **Policy parameters** added to the draft policy file, existing ones kept: `pay.performance_alignment` gains
   `min_tsr_percentile` 25 and `max_peer_percentile_when_lagging` 50; the buyback check reads the existing
   `max_buyback_pct`; the equity check reads the existing `max_dilution_pct` and `oppose_repricing`;
   `climate.shareholder_proposals` and `gov.shareholder_proposals` gain `support_topics` (table in slice 1).
6. **New facts** (company level) in `COMPANY_FACT_KEYS` and as fields of `voting_schema()`: `tsr_3y_percentile`,
   `plan_dilution_pct`, `plan_allows_repricing`, `buyback_pct_of_shares`. Key lists in `voting.py`:
   `plan_allows_repricing` also goes into `BOOL_FACT_KEYS` (stored in `value_bool`); a new tuple
   `PERIOD_FACT_KEYS = FEE_FACT_KEYS + ("tsr_3y_percentile",)` replaces `FEE_FACT_KEYS` in the
   `check_fiscal_period(..., required=...)` call of `vote_store.validate_fact`, so a TSR fact without `fiscal_period`
   is refused with `422 fiscal_period is required for tsr_3y_percentile`. Extraction takes the TSR period from a new
   extra field `pay_fiscal_period` (`FY<yyyy>`), as fee facts take theirs from `fees_fiscal_period`. The other three
   describe the proposal on this ballot and need no period.
7. **Rationale.** `Outcome` gains two optional fields `value: str | None` and `limit: str | None` (already formatted,
   `None` where the table below says `—`); `Outcome.as_dict` adds them as keys `value` and `limit`, so each trace entry
   keeps `issue_id`, `outcome`, `reason`, `fact_ids` and gains `value`, `limit`. `Evaluation` gains `rationale_text`,
   built by a pure function `rationale(trace: list[dict], positions: list[dict], direction: str) -> str`, where
   `positions` is the covering list `evaluate` already computes with `_covers`, in draft order (so `<position rationale>`
   is that list's entry for the line's `issue_id`, empty string when none covers), no LLM:
   - One line per trace entry with outcome `fired`, `passed` or `missing`, in trace order, lines joined with `\n`.
     `skipped`, `not_checked` and `out_of_scope` get no line.
   - `fired`/`passed` line: `<issue_id>: <value> against a limit of <limit> (<position rationale>)` when both `value`
     and `limit` are set, else `<issue_id>: <reason> (<position rationale>)`.
   - `missing` line: when the Outcome's `reason` has the form `<key>: no grounded fact`, the line is
     `<issue_id>: no <key> fact` with that key (e.g. `roles`, `independent`); otherwise the line is `<issue_id>: <reason>`
     (e.g. `audit.non_audit_fees: audit_fees must be above 0`). The table's last column only lists the usual keys.
   - A `refer` item starts with a first line `Referred to an analyst: <reason>`, where `<reason>` is the `rationale` of
     the first covering position (draft order) with action `case_by_case` or `escalate`, else `a fact is missing`, else
     `outside the automatic kinds`.

   | check | `<value>` | `<limit>` | fact key on `missing` |
   |---|---|---|---|
   | board.independence, board.committee_independence, board.gender_diversity, board.attendance, pay.quantum, audit.auditor_tenure, capital.share_issuance, capital.share_buybacks | the measured number (`_fmt`) | the position parameter (`_fmt`) | the check's fact key |
   | board.overboarding | `mandates` (`_fmt`) | `max_mandates_executive` or `max_mandates_non_executive`, whichever the check used | `mandates` |
   | board.responsiveness | `prior_say_on_pay_support_pct` | `100 - dissent_threshold_pct` | `prior_say_on_pay_support_pct` |
   | audit.non_audit_fees | `non_audit_to_audit_fee_ratio`, two decimals | `max_non_audit_to_audit_ratio`, two decimals | `non_audit_to_audit_fee_ratio` when either fee fact is absent; else the reason text |
   | pay.performance_alignment | `tsr <t>, pay <p>` | `tsr <min_tsr_percentile>, pay <max_peer_percentile_when_lagging>` | `tsr_3y_percentile`, then `ceo_pay_peer_percentile` |
   | pay.equity_plans | fired on repricing: `repricing yes`; else `dilution <d>` | fired on repricing: `repricing no`; else `dilution <max_dilution_pct>` | `plan_dilution_pct` |
   | climate.shareholder_proposals, gov.shareholder_proposals | the matched topic, or `no supported topic` | the `support_topics` joined with `, ` | `description` |
   | stewardship.engagement_escalation, general.default_management | — | — | per the reason rule (`roles` for engagement_escalation) |

   Existing checks set `value` and `limit` from the numbers they already compare; their `outcome` and `reason` do not
   change.
8. **Comparison** reuses the item building of `vote_shadow.check`: the item list is factored out into
   `vote_shadow._items(s, freezes, source)` (freezes with `reopened_at` null, snapshot rows, provider rows with
   `status == "accepted"`, `vote_season.compared_value`, `class` from `vote_shadow_disagreements`), and `check` keeps
   its output. `GET /api/stewardship/voting/compare?season=<year>&provider=<name>` filters those freezes to meetings
   whose `vote_meetings.meeting_date` falls in calendar year `<year>`, and returns `{"overall": compare(items),
   "by_kind": {<item_kind>: compare(items of that kind)}}`, `item_kind` from the snapshot row. `by_kind` has one key per
   `item_kind` present among the snapshot items, including kinds with `checked` 0. A provider with no row in
   `vote_provider_recommendations` (any status) → `404` with the same detail as `/check`:
   `No provider recommendations for '<name>'`.
9. **Season report** `arp voting season-report --season <year>` prints, one per line: `meetings <n>` (meetings in the
   season), `frozen <n>` (of those, meetings with an un-reopened freeze), `items <n>`, `with direction <n>` and
   `refer <n>`, the last three counted over the snapshot rows of those freezes (`policy_direction` not `refer` /
   `refer`); unfrozen meetings add nothing to them. Exit 0. No timing metric (no agenda-load timestamp is stored today).

## Slice 1: engine for all kinds

Decisions 1 to 5 and 7 in `arp/stewardship/voting.py` (pure) and the policy file; `vote_store.evaluate_meeting` passes
`auto_kinds` and `text`.

| position | support_topics |
|---|---|
| climate.shareholder_proposals | `scope 3`, `transition plan`, `climate lobbying`, `emissions target` |
| gov.shareholder_proposals | `declassify`, `majority vote`, `special meeting`, `proxy access`, `independent chair` |

## Slice 2: DEF 14A facts

The slice 2 builder writes `backend/tests/golden/proxy_governance/schema.json` (`voting_schema().model_dump_json()`) and
10 hand-checked cases beside it for AC-36; the schema is not added to `PRESETS`.

Decision 6: five fields in `voting_schema()` (four facts plus `pay_fiscal_period`); their prompts name the DEF 14A
sections (pay-versus-performance table for TSR, equity plan proposal for dilution and repricing, buyback authority).

## Slice 3: rationale stored

New column `rationale_text TEXT NULL` on `vote_recommendations`, Alembic revision on the current head (idempotent).
`rationale_text` joins the `fresh` fields in `vote_workflow.after_evaluation`, so it follows the existing rules:
`approved` and `override_requested` rows keep theirs (`skipped_approved`, `skipped_override`), an unchanged
evaluation stays `unchanged`, any other evaluate writes the new text. An override leaves it unchanged; a freeze copies
it with the row (snapshot = every column, as today). `GET /api/stewardship/voting/meetings/{meeting_id}` returns it per
recommendation. The StewardIQ voting screen's item detail shows it under a heading "Rationale".

## Slice 4: comparison by kind and season report

Decisions 8 and 9.

## Non-goals

- Vote execution, agenda feeds (the voting platform stays).
- Non-US markets (H2 2027 spec), client policy overlays (after StewardIQ slice 5, decided 2026-12-13).
- LLM-written rationale (later, with citations, once the rule texts are accepted by analysts).
- Automatic directions for mergers and social proposals (the house policy keeps them `case_by_case`).

## Test setup

Holdout rows that need 2027 meetings use one mechanism: a fixture folder in the holdout repo in the format of
`data/voting/proxy_2026/` (meetings with `meeting_date` in 2027, items, facts), loaded into the e2e database with
`arp voting load-demo <fixture dir>`, and a provider CSV in the `vote_provider.py` format (`provider, isin,
meeting_date, proposal_text, recommendation`) loaded with `arp voting load-provider <csv>`. The test then calls
`POST /api/stewardship/voting/meetings/{meeting_id}/evaluate` and `POST /api/stewardship/voting/meetings/{meeting_id}/freeze`
for the meetings its Given calls frozen. The fixture's facts are chosen so the evaluated directions match the Given.

## Acceptance

Unless stated otherwise, `evaluate` rows use the draft policy with decision 5's parameters, `auto_kinds` = the
decision 1 default, `escalating=False`, and `classify` rows use `categories=[]`, `proponent="management"`. Outcomes
named in a Then are the trace entry's `outcome` for that `issue_id`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | a `say_on_pay` item, facts `ceo_pay_peer_percentile` 40, `tsr_3y_percentile` 60 | `evaluate` | direction `for`; the trace has no `pilot.scope` entry | unit |
| AC-2 | `auto_kinds=("director_election","auditor_ratification")`, same item as AC-1 | `evaluate` | direction `refer`; last trace entry `pilot.scope` with outcome `out_of_scope` | unit |
| AC-3 | `say_on_pay`, `tsr_3y_percentile` 20, `ceo_pay_peer_percentile` 70 | `evaluate` | direction `against`; `pay.performance_alignment` outcome `fired` | unit |
| AC-4 | `say_on_pay`, `tsr_3y_percentile` 20, `ceo_pay_peer_percentile` 45 | `evaluate` | `pay.performance_alignment` outcome `passed` | unit |
| AC-5 | `say_on_pay`, `ceo_pay_peer_percentile` 40, no `tsr_3y_percentile` fact | `evaluate` | `pay.performance_alignment` outcome `missing`; direction `refer` | unit |
| AC-6 | description `Approve 2027 Omnibus Stock Plan` | `classify` | kind `equity_plan` | unit |
| AC-7 | description `Authorize Share Repurchase Program` | `classify` | kind `share_buyback` | unit |
| AC-8 | description `Approve Merger Agreement with X Corp` | `classify` | kind `merger_acquisition` | unit |
| AC-9 | must not change: description `Elect Director Jane Doe` | `classify` | kind `director_election`, director `Jane Doe` | unit |
| AC-10 | `equity_plan`, `plan_dilution_pct` 12, `plan_allows_repricing` false | `evaluate` | direction `against`; `pay.equity_plans` outcome `fired` | unit |
| AC-11 | `equity_plan`, `plan_dilution_pct` 6, `plan_allows_repricing` true | `evaluate` | direction `against` | unit |
| AC-12 | `share_buyback`, `buyback_pct_of_shares` 5 | `evaluate` | direction `for` | unit |
| AC-13a | `merger_acquisition` item, no facts | `evaluate` | direction `refer` | unit |
| AC-13b | same | `evaluate` | `rationale_text` first line exactly `Referred to an analyst: Transactions are judged on their merits and on the independence of the process.` | unit |
| AC-14 | `shareholder_proposal_environmental`, text `Report on Scope 3 emissions targets` | `evaluate` | direction `for`; `climate.shareholder_proposals` outcome `passed` | unit |
| AC-15 | `shareholder_proposal_environmental`, text `Report on charitable contributions` | `evaluate` | direction `against` | unit |
| AC-16 | positions with `pay.quantum.parameters.max_peer_percentile` = 75; `say_on_pay`, `ceo_pay_peer_percentile` 80, `tsr_3y_percentile` 60 | `evaluate` | `rationale_text` contains the line `pay.quantum: 80 against a limit of 75 (<pay.quantum rationale>)`, `<…>` the position's full `rationale` | unit |
| AC-17 | must not change: `director_election` of `Jane Doe`, director facts `independent` true, `attendance_pct` 95, `mandates` 2, `roles` `nomination_committee_chair`; company facts `board_independence_pct` 80, `women_on_board_pct` 40 | `evaluate` | direction `for`; `board.independence`, `board.attendance`, `board.overboarding`, `board.gender_diversity` outcome `passed` | unit |
| AC-18 | a DEF 14A stand-in with a pay-versus-performance table (company TSR percentile 31, page 54) | extraction with `voting_schema()` and the stand-in model | `tsr_3y_percentile` = 31 with a citation on page 54 | unit |
| AC-19 | — | `voting_schema()` | field ids include `tsr_3y_percentile`, `pay_fiscal_period`, `plan_dilution_pct`, `plan_allows_repricing`, `buyback_pct_of_shares` | unit |
| AC-20 | DB on the previous head | `arp db upgrade`, then again | second run exits 0 and `arp db current` is unchanged; column `vote_recommendations.rationale_text` exists | unit |
| AC-21 | e2e demo data, Nucor 2026 meeting | analyst opens the StewardIQ voting screen, picks the Nucor meeting, clicks "Evaluate meeting", picks the say-on-pay item, then reloads the page | the "Item" pane in the context panel shows a heading "Rationale" followed by the same text as that item's `rationale_text` in `GET /api/stewardship/voting/meetings/{meeting_id}`; after reload it is still shown | holdout |
| AC-22 | Test setup: season 2027, 3 frozen meetings, provider `iss` loaded: 10 comparable items, 8 agree; kinds: 6 `director_election` (6 agree), 4 `say_on_pay` (2 agree) | `GET /api/stewardship/voting/compare?season=2027&provider=iss` | `overall.agreement_pct == 80.0`; `by_kind.director_election.agreement_pct == 100.0`; `by_kind.say_on_pay.agreement_pct == 50.0` | holdout |
| AC-23 | Test setup: provider `iss` loaded, no frozen meetings with a 2027 `meeting_date` | same call | `overall.checked == 0`, `overall.agreement_pct` null, `by_kind == {}` | holdout |
| AC-24 | season 2027 with 3 meetings: 2 frozen (snapshots with 7 items, 5 with a direction, 2 `refer`), 1 unfrozen with 4 evaluated items | `arp voting season-report --season 2027` | stdout lines `meetings 3`, `frozen 2`, `items 7`, `with direction 5`, `refer 2`; exit 0 | unit |
| AC-25 | must not change: a frozen meeting | `POST /api/stewardship/voting/meetings/{meeting_id}/evaluate` | `409`, detail `Meeting is frozen` | holdout |
| AC-26 | must not change: `auditor_ratification` item, facts `auditor_tenure_years` 8, `audit_fees` 10, `non_audit_fees` 2, both `fiscal_period` `FY2025` | `evaluate` | direction `for`; `audit.auditor_tenure` and `audit.non_audit_fees` outcome `passed` | unit |
| AC-27 | `share_issuance` item, `issuance_without_preemption_pct` 5 | `evaluate` | direction `for` (no `pilot.scope` entry) | unit |
| AC-28 | `other` item (description `Approve Minutes of Meeting`) | `evaluate` | direction `for`; `general.default_management` outcome `passed` | unit |
| AC-29 | `shareholder_proposal_social`, text `Report on human rights due diligence` | `evaluate` | direction `refer` | unit |
| AC-30 | `shareholder_proposal_governance`, text `Adopt majority vote standard` | `evaluate` | direction `for` | unit |
| AC-31 | `shareholder_proposal_governance`, text `Report on charitable contributions` | `evaluate` | direction `against` | unit |
| AC-32 | `say_on_pay`, `ceo_pay_peer_percentile` 70, `tsr_3y_percentile` 20 (both default parameters) | `evaluate` | `rationale_text` equals exactly `pay.quantum: 70 against a limit of 90 (<pay.quantum rationale>)\npay.performance_alignment: tsr 20, pay 70 against a limit of tsr 25, pay 50 (<pay.performance_alignment rationale>)`, each `<…>` the position's full `rationale` | unit |
| AC-33 | a frozen meeting whose recommendation has `rationale_text` R | `GET /api/stewardship/voting/meetings/{meeting_id}/freeze` | the snapshot row of that item has `rationale_text == R` | holdout |
| AC-34 | an item with `rationale_text` R, then an analyst override to `against` | `POST /api/stewardship/voting/recommendations/{rec_id}/override` | the recommendation's `rationale_text` is still R | holdout |
| AC-35 | no provider `foo` loaded | `GET /api/stewardship/voting/compare?season=2027&provider=foo` | `404`, detail `No provider recommendations for 'foo'` | holdout |
| AC-36 | golden cases for the five new fields on 10 US DEF 14A filings | `arp golden-set precision --schema-file <file written by voting_schema().model_dump_json()> --cases <cases file> --documents-dir <dir> --min-precision 0.9` | exits 0 | golden |
| AC-37 | must not change: trace of AC-17 | `evaluate` | every trace entry has the keys `issue_id`, `outcome`, `reason`, `fact_ids` with the same values as before this spec, plus `value` and `limit` | unit |
| AC-38 | `say_on_pay`, `tsr_3y_percentile` 20, `ceo_pay_peer_percentile` 45 | `evaluate` | `rationale_text` contains the line `pay.performance_alignment: tsr 20, pay 45 against a limit of tsr 25, pay 50 (<rationale>)` | unit |
| AC-39 | `equity_plan`, no `plan_dilution_pct`, `plan_allows_repricing` true | `evaluate` | `pay.equity_plans` outcome `fired`; direction `against`; line `pay.equity_plans: repricing yes against a limit of repricing no (<rationale>)` | unit |
| AC-40 | `shareholder_proposal_environmental`, text `Report on Scope 3 emissions targets` | `evaluate` | `climate.shareholder_proposals` `value == "scope 3"` | unit |
| AC-41 | `shareholder_proposal_governance`, text None | `evaluate` | `gov.shareholder_proposals` outcome `missing`; direction `refer`; line `gov.shareholder_proposals: no description fact` | unit |
| AC-42 | a `director_election` item whose director has `roles` `responsible_director` (covered by `nature.laggard_accountability` and `nature.disclosure`, both action `escalate`), all other checks `passed` | `evaluate` | direction `refer`; first rationale line `Referred to an analyst: <nature.laggard_accountability rationale> (the first covering one in draft order)` | unit |
| AC-43 | must not change: frozen meetings and provider `iss` as in AC-22 | `GET /api/stewardship/voting/check?source=iss` | same body as before this spec; `?source=foo` → `404` detail `No provider recommendations for 'foo'` | holdout |
| AC-44 | Test setup: season 2027, frozen meeting with 2 `merger_acquisition` items (both `refer`) and accepted provider rows `for` for both | `GET /api/stewardship/voting/compare?season=2027&provider=iss` | `by_kind.merger_acquisition.checked == 0`, `agreement_pct` null, `not_checkable == 2` | holdout |
| AC-45 | V1: a recommendation with status `approved` and `rationale_text` R, policy changed so a fresh evaluate gives R2 | evaluate its meeting | outcome `skipped_approved`; `rationale_text` still R (rule V1 in `tests/state_models/test_vote_recommendation.py` covers `rationale_text`) | unit |
| AC-46 | V4: a recommendation with status `override_requested` and `rationale_text` R | evaluate its meeting | outcome `skipped_override`; `rationale_text` still R (rule V4 covers `rationale_text`) | unit |
| AC-47 | a meeting | `POST /api/stewardship/voting/meetings/{meeting_id}/facts` with key `tsr_3y_percentile`, value 40, no `fiscal_period` | `422`, detail `fiscal_period is required for tsr_3y_percentile` | holdout |
| AC-48 | env `ARP_VOTING_AUTO_KINDS=director_election,auditor_ratification` | `Settings()`, then `vote_store.evaluate_meeting` on a meeting with a `say_on_pay` item | `voting_auto_kinds == ["director_election", "auditor_ratification"]`; the stored `policy_direction` is `refer` | unit |
| AC-49 | default settings; a meeting with item description `Adopt majority vote standard`, proponent `shareholder` | `vote_store.evaluate_meeting` | the stored `policy_direction` is `for` (the item text reached `evaluate`) | unit |
| AC-50 | must not change: description `Approve Issuance of Shares in Connection with Merger`, proponent `management` | `classify` | kind `share_issuance` | unit |
| AC-51 | must not change: description `Report on Share Buyback Policy`, proponent `shareholder` | `classify` | kind `shareholder_proposal_governance` | unit |
| AC-52 | default settings; active positions = proposed positions; a meeting with a `say_on_pay` item, `ceo_pay_peer_percentile` 40, `tsr_3y_percentile` 60 | `POST /api/stewardship/voting/preview` | the item is not in `changed`; `vote_report.preview` passed `settings.voting_auto_kinds` and the item description (direction `for` on both sides, not `refer`) | unit |
| AC-53 | `director_election` item, director `roles` fact absent | `evaluate` | trace has `board.independence` outcome `missing`; `rationale_text` contains the line `board.independence: no roles fact` | unit |
| AC-54 | `auditor_ratification`, `audit_fees` 0, `non_audit_fees` 2, both `FY2025` | `evaluate` | `rationale_text` contains the line `audit.non_audit_fees: audit_fees must be above 0` | unit |
