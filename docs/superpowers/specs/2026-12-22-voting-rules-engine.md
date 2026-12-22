# Voting rules engine: rules as data, a tested release, and an analysis when facts are missing

Status: Draft 2026-12-22, spec-critic rounds 1 and 2 worked in, waiting for the owner's approval
Slug: `voting-rules-engine`
Risk: slices 1 to 5 `risk:normal`. No new table or column, no Alembic revision, no new dependency.
Size: `L`, five slices, one PR each, in the order 1 → 2 → 3 → 4 → 5. Each PR says `Spec: voting-rules-engine` and
lists its rows in a line `Rows: AC-…`.
Depends: nothing open. Respects `stewardiq-stewardos`, `one-voting-store` and `voting-dashboards`.

## Summary

For stewardship analysts and the approver of the house voting policy. ARP is meant to replace the proxy research
provider (USA in 2027, global in 2028; the voting platform stays). For that the house policy must be written as rules
that an expert edits without a developer, tests on past seasons and releases with a second person, and no
recommendation may say "for" while a position of the policy was not checked. When a fact is missing, ARP looks for it
in other filings, computes it, or reads it from its own ESG and engagement data, and otherwise hands the analyst a
dossier instead of a bare "refer".

## Basis (v2 `main` fc1dde81)

- `arp/stewardship/voting.py` holds twelve checks as Python functions. 34 of the 46 draft positions have none, 19 of
  them never even appear in a trace, because their `vote_target` (for example `responsible_director`,
  `combined_chair_ceo`) matches neither a role nor a kind. The position fields `scope` and
  `parameters.markets_with_higher_threshold` are never read.
- `_direction` ignores `not_checked`: a board chair gets `for` although `social.human_rights` and
  `gov.controversy_accountability` were not checked.
- Only `director_election` and `auditor_ratification` get an automatic direction (`PILOT_KINDS`).
- Policy versions: `arp/stewardship/config_store.py::PolicyStore`, policy `voting_guidelines`, content
  `{"positions": [...]}` in `stw_policy_versions`, four-eyes activation in `stw_policy_activations`. Version 0 is the
  bundled `house_voting_policy_draft.json`.
- Facts: `vote_governance_facts` per meeting, keys in `voting.FACT_KEYS`; only grounded facts count. The model reads
  them from the newest DEF 14A (`vote_facts.py`, `vote_lab.py`).
- Preview: `vote_report.preview` re-runs open recommendations only, with no season, no comparison and no conflicts.

## Decisions taken (defaults; any can be changed before approval)

1. **The content decides the engine.** A `voting_guidelines` version whose content has the key `rules` runs the new
   engine. Content without it (version 0 and every version saved so far) runs today's `voting.evaluate`, unchanged.
   Nothing changes for users until an approver activates a version with rules. Deleting the old engine is a later PR.
2. **Rules live inside the policy version**, so versioning, four-eyes and `vote_recommendations.policy_version` apply
   as they are.
3. **"For" is never a fallback.** It comes only from a rule that fired, and only when every required position that
   covers the item was checked. The one exception is a binding constraint. A null parameter switches a
   check off on purpose (`skipped`) and counts as checked. An item the engine does not recognise goes to an analyst.
4. **Bundled starter rules** (`arp/stewardship/data/house_voting_rules_draft.json`) cover all 46 draft positions (table
   below). They are an illustrative draft like the positions, not an approved house policy.
5. **Mergers, contested elections and other individual cases stay with people**: dossier, never an automatic direction.
6. **A missing fact never leads to "against" unless the listed sources were searched** without a hit and the rule says
   so (`on_missing: "against"`).
7. **The model never decides a direction.** It reads facts (quoted, grounded) and answers fixed questions in the
   dossier (quoted, grounded).
8. **Replaces parts of `proxy-research-us`** (branch only, not on `main`): its slices 1, 2 and 3 are not built;
   the kinds, facts and rationale they add are part of this spec. Its slice 4 (comparison by kind and season report, its
   rows AC-22 to AC-25 and AC-35) stays and can be built after slice 1 here.

## Rule format (slice 1)

Content of a version: `{"positions": [...], "rules": [Rule], "tests": [Test]}`. A position gains the optional key
`required` (default `true`).

```json
{"rule_id": "board.gender_diversity.eu", "issue_id": "board.gender_diversity", "level": "house",
 "kinds": ["director_election"], "roles": ["nomination_committee_chair"], "markets": ["EU"], "sectors": [],
 "valid_from": null, "valid_to": null, "when": null,
 "fires_if": {"fact": "women_on_board_pct", "op": "<", "value": {"param": "markets_with_higher_threshold.EU"}},
 "result": "against", "on_missing": "refer", "overrides": [], "rationale": "Boards in the EU ..."}
```

| Key | Values |
|---|---|
| `level` | `constraint` (binding, for example law or a client ban), `exception`, `house`, `default` |
| `kinds` | at least one item kind |
| `roles` | empty = every director; else the rule applies when the director holds one of them |
| `markets` | ISO country codes or `EU` (the 27 member states); empty = all. The meeting's market is `vote_meetings.country`, else the first two letters of `isin` |
| `sectors` | exact registry sector labels (`companies.sector`, else `stw_companies.sector`); empty = all |
| `valid_from`, `valid_to` | ISO dates, both inclusive, compared with the meeting date; a bound set and no meeting date = the rule does not apply |
| `when`, `fires_if` | a condition or null (null = true). `{"all": [...]}`, `{"any": [...]}` nested at most 3 deep, or a leaf `{"fact", "op", "value"}` |
| `op` | `<`, `<=`, `>`, `>=`, `==`, `!=`, `contains_any` (text fact, list value, case-insensitive substring), `is_not_true` (no `value`; true when the fact is false or absent, never missing) |
| `value` | a literal, or `{"param": "<name>"}` = that parameter of the rule's position, dots for nested keys. So the What-If sliders and the parameter form keep working |
| `result` | `for`, `against`, `abstain`, `withhold`, `refer`. Must be null on an `exception`, which only lifts other rules |
| `on_missing` | `refer` (default), `against`, `pass` |
| `overrides` | only for `exception`: the `rule_id`s it lifts |

**Missing facts** follow three-valued logic: `all` is false when one part is false, else missing when one part is
missing; `any` is true when one part is true, else missing when one part is missing.

**Outcome of one rule** (trace entry). A rule outside its kinds, roles, markets, sectors or dates leaves no entry.

| Outcome | When |
|---|---|
| `missing` | the director's roles are unknown and the rule names roles, the market or sector is unknown and the rule names one, or `when` / `fires_if` is missing |
| `not_applicable` | `when` is false |
| `skipped` | a parameter the rule uses is null in this version |
| `fired`, `passed` | `fires_if` is true, false |
| `undisclosed` | would be `missing`, every missing fact has status `not_found` in the meeting's search log (slice 4) and `on_missing` is not `refer`. Counts as fired with result `against` (`on_missing: "against"`) or as passed (`"pass"`) |
| `excepted` | the rule fired or is `undisclosed`, and an exception that names it fired |

Order when several apply: `not_applicable`, `skipped`, `missing` (then `undisclosed`), then `fired` / `passed`. An
`on_missing` other than `refer` applies to missing facts only, not to an unknown role, market or sector.

**Direction**, first step that applies:

1. A constraint fired: its result; two fired constraints with different results: `refer` (conflict).
2. A constraint is `missing`, or an exception is `missing` that overrides a rule which fired: `refer`.
3. House rules fired and not excepted, with different results: `refer` (conflict); all with the same result other than
   `for`: that result.
4. A house rule is `missing`: `refer`.
5. A required position covers the item and has no trace entry from a house or default rule: `refer`; the position is
   listed as `not_checked`, also when a constraint or an exception has an entry for it. (A position with `required: false` is listed too, but
   does not stop the direction.)
6. House rules fired, all with `for`: `for`.
7. A default rule fired: its result; different results: `refer` (conflict). None fired: `refer`.

The position's `action` is not read when a version has rules: an individual case is a rule with the result `refer`, or
a kind without a default rule.

**Which positions cover an item** follows from `vote_target`:

| `vote_target` | Covers |
|---|---|
| `nomination_committee_chair`, `board_chair` | director election, that role |
| `combined_chair_ceo`, `responsible_director` | director election, role `board_chair` |
| `committee_chair_responsible` | director election, role `compensation_committee_chair` |
| `non_independent_committee_members` | director election, role `audit_committee_member` |
| `overboarded_director`, `low_attendance_director` | every director election |
| `say_on_pay`, `remuneration_policy` | kinds `say_on_pay` and `remuneration_policy` |
| any other | the kind of the same name |

**Trace entry**: `issue_id`, `outcome`, `reason`, `fact_ids` as today, plus `rule_id`, `level`, `result`, `value`,
`limit`, `basis` and `rationale` (the rule's text). `value` and `limit` are the two sides of the first leaf that
decided the outcome, formatted as today, else null. `reason` of a single-leaf rule keeps today's words
(`<key> <value> is above the limit <limit>`), of a missing fact `<key>: no grounded fact`. The last entry is always
`{"issue_id": "engine.decision", "outcome": "decided", "reason": R}`, with `rule_id` and the other new keys null, and
R one of, in the order of the steps:
`constraint: <rule_ids>`, `conflict: <rule_id> (<result>), <rule_id> (<result>)`, `missing: <fact keys>` (an unknown market, sector or role is written `market`, `sector`, `roles`),
`house rule: <rule_ids>`, `not checked: <issue_ids>`, `default: <rule_id>`,
`no default rule for <kind>`. Lists are in rule or position order, joined by `, `.

**Who reads the trace.** The API type of `outcome` gains the new outcomes. Wherever today's code lists the `fired`
positions of a recommendation (CSV column `positions`, the item list in Ballots, `issue_ids` in the comparisons), it
lists the entries that are `fired` or `undisclosed`, whose level is not `default` and whose `result` equals the
recommendation's policy direction; entries without a `level` (old versions) count as today.

**Kinds.** `voting_rules.classify` calls `voting.classify` (unchanged, still used for versions without rules) and
refines its answer. A `say_on_pay` item whose text contains `frequency` becomes `say_on_pay_frequency` (no position
covers it, no default rule, so an analyst decides). An `other` item gets the first match of this table,
case-insensitive on the item text, else stays `other`. `GET /meetings/{id}` shows the `item_kind` of the stored
recommendation when there is one, else `voting.classify`'s.

| Kind | Text contains |
|---|---|
| `share_issuance` | `pre-emptive`, `preemptive` |
| `equity_plan` | `equity plan`, `incentive plan`, `stock plan`, `share plan`, `stock purchase plan` |
| `share_buyback` | `repurchase`, `buyback`, `buy back`, `buy-back`, `market purchase` |
| `related_party_transaction` | `related party`, `related-party` |
| `takeover_defence` | `rights plan`, `poison pill`, `anti-takeover`, `takeover` |
| `merger_acquisition` | `merger`, `acquisition`, `business combination` |
| `non_executive_fees` | `remuneration of directors`, `compensation of directors`, `directors' fees`; or one of `non-executive`, `outside director`, `supervisory board` and one of `fee`, `remuneration`, `compensation` |
| `remuneration_policy` | `remuneration policy`, `remuneration report`, `remuneration system`, `compensation policy`, `compensation report` |
| `say_on_climate` | `climate plan`, `climate report`, `climate strategy`, `climate transition`, `say on climate` |
| `financial_statements` | `financial statements`, `annual accounts`, `annual report` |
| `discharge` | `discharge` |
| `dividend_allocation` | `dividend`, `allocation of income`, `allocation of profit`, `allocation of earnings`, `appropriation of` |
| `capital_structure` | `dual-class`, `dual class`, `recapitalization`, `one vote per share`, `multiple voting` |
| `articles_amendment` | `articles of`, `bylaw`, `by-law`, `certificate of incorporation` |

**Contested elections.** The derived fact `contested_election` is true when one meeting has a `director_election` item
whose proponent is `shareholder` or `security holder`, else false. `contested_election` and `engagement_escalating`
always have a value. The starter constraint `board.contested` answers `refer` then.

**Validation** (`voting_rules.check(content)`, pure; `PolicyStore.save` refuses content with an error, 422 with up to
20 messages, joined by "; "). Errors: a `rule_id` twice; unknown `issue_id`, `level`, `kind`, role, fact key, operator, result or
parameter; an operator that does not fit the fact's type; a `result` on an exception or none on another rule; nesting
deeper than 3; `overrides` on a rule that is not an exception, or naming an unknown rule, a constraint or another
exception; `valid_from` after `valid_to`. Warnings (do not block saving): `uncovered: <issue_id>` for a required
position without a house or default rule, `no default rule for <kind>`.

**Where the code goes.** `arp/stewardship/voting_rules.py` (pure engine, validation, tests) and
`arp/stewardship/data/`, beside `voting.py`: `config_store` needs them, and a legacy package cannot import a domain.
Everything that reads the database goes into `arp/domains/stewardiq/`. The one place that picks the engine is
`voting_rules.evaluate_item(content, item, facts, context)`; `vote_store.evaluate_meeting` and `vote_report.preview`
both call it. `preview` compares outcomes by `rule_id` when there is one, else by `issue_id`.

### Fact catalogue

`arp/stewardship/data/vote_fact_catalogue.json` lists every fact key once: `key`, `type` (`number`, `bool`, `text`),
`level` (`company`, `director`), `period_required`, `sources` (ordered), `prompt`. `voting.FACT_KEYS` and the other key
tuples are derived from it; keys whose only source is the ballot, the sector, a computation, engagement or ESG
data cannot be posted by hand. `voting_schema(form)` builds one schema per filing form from the entries that name it; without an
argument it is the DEF 14A schema as today plus the new fields and `pay_fiscal_period`, the period of `ceo_total_pay`
and the two TSR values (as `fees_fiscal_period` is for the fees). New keys:

| Keys | Source |
|---|---|
| `chair_ceo_combined`, `lead_independent_director`, `chair_is_former_ceo`, `average_tenure_years`, `staggered_board`, `majority_voting`, `long_term_share_pct`, `min_vesting_years`, `esg_metric_in_pay`, `climate_metric_in_pay`, `severance_multiple`, `single_trigger`, `targets_disclosed`, `undisclosed_discretion`, `dissent_addressed`, `majority_proposal_ignored`, `nonexec_performance_pay`, `nonexec_fee_change_pct`, `dual_class`, `dual_class_sunset_years`, `unapproved_pill`, `supermajority_required`, `virtual_only_meeting`, `plan_allows_repricing`, `plan_new_shares`, `plan_available_shares`, `awards_outstanding`, `buyback_pct_of_shares`, `related_party_reviewed` | DEF 14A |
| `ceo_total_pay` (USD), `tsr_company_value`, `tsr_peer_value` (value of 100 USD in the pay-versus-performance table, latest year); all with a fiscal period | DEF 14A |
| `shares_outstanding` | DEF 14A, then 10-K |
| `qualified_opinion`, `material_weakness` | 10-K |
| `prior_say_on_pay_support_pct` (exists) | DEF 14A, then 8-K item 5.07 of the previous annual meeting |
| `payout_ratio_pct` | 10-K |
| `prior_say_on_pay_dissent_pct` = 100 − `prior_say_on_pay_support_pct` | computed (slice 1) |
| `high_emitter`, `high_nature_impact` | the company's sector (slice 1): true for Energy, Materials and Utilities, for nature also Consumer Staples; false for the other GICS sector names; missing for no sector or any other label. The label lists stand in the catalogue, compared case-insensitively |
| `tsr_gap_pct`, `plan_dilution_pct` | computed (slice 4) |
| `engagement_escalating`, `missed_commitments`, `months_without_progress` | engagement records (slice 4) |
| `net_zero_target`, `interim_target`, `scope1_2_disclosed`, `scope3_disclosed`, `framework_aligned`, `tnfd_aligned` | published ESG facts (slice 4) |
| `controversy_severity`, `human_rights_severity`, `ungc_fail` | none yet; an analyst enters it with a document and a quote |
| `item_text`, `contested_election` | the ballot |

Until slice 4 a key whose only source is computed, engagement or ESG data is simply missing, except
`engagement_escalating`, which is today's `_escalating` from slice 1 on, and `non_audit_to_audit_fee_ratio`, whose
formula (slice 4 table) is built in slice 1 with today's precedence: when both fee facts exist, they decide, and a
stored ratio counts only when one of them is absent.

### Starter rules

Level `house`, result `against`, `on_missing` `refer` unless stated. `P(x)` is the position's parameter `x`.

| Position | Rule fires when |
|---|---|
| board.independence | `.general`: `when controlled_company is_not_true`, `board_independence_pct < P(min_independent_pct)`; `.controlled`: `when controlled_company == true`, `< P(controlled_company_min_pct)` |
| board.committee_independence | role audit_committee_member, `when independent == false`: `audit_committee_independence_pct < P(audit_min_independent_pct)` |
| board.chair_ceo_separation | role board_chair: `chair_is_former_ceo == true`, or `chair_ceo_combined == true` and `lead_independent_director == false` |
| board.overboarding | `.non_executive`: `when is_executive is_not_true`, `mandates > P(max_mandates_non_executive)`; `.executive`: `when is_executive == true`, `mandates > P(max_mandates_executive)` |
| board.attendance | `attendance_pct < P(min_attendance_pct)` |
| board.gender_diversity | role nomination_committee_chair: `.general` `women_on_board_pct < P(min_underrepresented_gender_pct)`; `.eu` as in the example |
| board.tenure_refreshment | role nomination_committee_chair: `average_tenure_years > P(max_average_tenure_years)` |
| board.election_practices | role nomination_committee_chair: `staggered_board == true` or `majority_voting == false` |
| board.responsiveness | role compensation_committee_chair: `prior_say_on_pay_dissent_pct > P(dissent_threshold_pct)` and `dissent_addressed == false`, or `majority_proposal_ignored == true` |
| pay.say_on_pay | level `default`, kinds say_on_pay and remuneration_policy, always fires, result `for` |
| pay.quantum | `ceo_pay_peer_percentile > P(max_peer_percentile)` |
| pay.performance_alignment | `tsr_gap_pct < -20` and `ceo_pay_peer_percentile > 50`; or `long_term_share_pct < P(min_long_term_share_pct)`; or `min_vesting_years < P(min_vesting_period_years)` |
| pay.esg_metrics | `when high_emitter == true`: `climate_metric_in_pay == false` |
| pay.equity_plans | `plan_dilution_pct > P(max_dilution_pct)` or `plan_allows_repricing == true` |
| pay.severance | `severance_multiple > P(max_severance_multiple)` or `single_trigger == true` |
| pay.disclosure | `targets_disclosed == false` or `undisclosed_discretion == true`; `on_missing: against` |
| pay.non_executive_fees | `nonexec_performance_pay == true` or `nonexec_fee_change_pct > P(max_fee_increase_pct)` |
| audit.non_audit_fees | `non_audit_to_audit_fee_ratio > P(max_non_audit_to_audit_ratio)` |
| audit.auditor_tenure | `auditor_tenure_years > P(max_auditor_tenure_years)` |
| audit.financial_statements | `qualified_opinion == true` or `material_weakness == true` |
| audit.discharge | `controversy_severity >= P(min_controversy_severity)` |
| capital.share_issuance | `issuance_without_preemption_pct > P(max_without_preemption_pct)` |
| capital.share_buybacks | `buyback_pct_of_shares > P(max_buyback_pct)` |
| capital.dividend_allocation | `payout_ratio_pct > P(max_payout_ratio_pct)` |
| capital.one_share_one_vote | `dual_class == true` |
| capital.takeover_defences | `unapproved_pill == true` |
| capital.mergers_acquisitions | always fires, result `refer` |
| capital.related_party_transactions | `related_party_reviewed == false`; `on_missing: against` |
| rights.shareholder_rights | `supermajority_required == true` |
| rights.virtual_meetings | `virtual_only_meeting == true` |
| climate.laggard_accountability | role board_chair, `when high_emitter == true`: `months_without_progress >= P(min_months_engaged_without_progress)` |
| climate.disclosure | role board_chair: `scope1_2_disclosed == false` or `scope3_disclosed == false` or `framework_aligned == false` |
| climate.targets | role board_chair, `when high_emitter == true`: `net_zero_target == false` or `interim_target == false` |
| climate.say_on_climate (no default: an analyst decides the rest) | `net_zero_target == false` or `interim_target == false` |
| climate.shareholder_proposals | result `for`: `item_text contains_any` `scope 3`, `transition plan`, `climate lobbying`, `emissions target` |
| nature.laggard_accountability, nature.disclosure | role board_chair, `when high_nature_impact == true`: `tnfd_aligned == false`; result `refer` |
| social.human_rights | role board_chair: `human_rights_severity >= P(min_controversy_severity)` or `ungc_fail == true` |
| social.workforce | result `for`: `item_text contains_any` `workforce`, `pay gap` |
| social.shareholder_proposals | result `for`: `item_text contains_any` `human rights` |
| gov.controversy_accountability | role board_chair: `controversy_severity >= P(min_controversy_severity)` |
| gov.lobbying_political | result `for`: `item_text contains_any` `lobbying`, `political` |
| gov.tax_transparency | result `for`: `item_text contains_any` `tax` |
| gov.shareholder_proposals | result `for`: `item_text contains_any` `declassify`, `majority vote`, `special meeting`, `proxy access`, `independent chair` |
| stewardship.engagement_escalation | role board_chair: `engagement_escalating == true` |
| general.default_management | `general.routine`, kind `other`, result `for`: `item_text contains_any` `minutes of`, `chairman of meeting`, `chair of meeting`, `inspector`, `notice of meeting`. Plus rules of level `default`, always fire, result `for`, ids `default.<kind>`, one per kind: `director_election`, `auditor_ratification`, `share_issuance`, `equity_plan`, `share_buyback`, `non_executive_fees`, `financial_statements`, `discharge`, `dividend_allocation`, `capital_structure`, `takeover_defence`, `related_party_transaction`, `articles_amendment` |

Plus the constraint `board.contested` (`issue_id` `board.responsiveness`, kind `director_election`, result `refer`,
`fires_if contested_election == true`). There is no default for `other`, `merger_acquisition`,
`say_on_climate`, `say_on_pay_frequency` and the three shareholder proposal kinds: without a rule that fires they go to
an analyst. A rule whose table entry names no `rule_id` uses the position's `issue_id`; kinds follow the coverage table.

**What the starter rules cannot decide yet.** A board chair goes to an analyst until the controversy facts have a source
and the ESG facts are published. Say on pay at companies in high-emitting sectors needs `climate_metric_in_pay` from the
proxy statement. A house that accepts the gap sets `required: false` and removes the rule; the trace then says so.

## Slice 2: writing, testing and releasing rules

- **Test cases** in the content: `{"rule_id", "name", "facts": {...}, "market", "sector", "roles", "expect"}`, `expect`
  one outcome. Facts are given as key: value and count as grounded. Every rule needs one test with `fired`, one with
  `passed` and one with `missing`; a rule with `fires_if` null needs only `fired`; the `missing` test is not needed
  when the rule can never be `missing`: it names no role, market or sector, and its facts are read with `is_not_true` or
  always have a value (`item_text`, `contested_election`, `engagement_escalating`; false or empty when a test does not
  give them). A rule that is `skipped` because a parameter is null
  needs no tests, and its tests do not count. The starter file has them all.
- `GET /api/stewardship/voting/rules/starter` (signed in): the active positions with the starter rules and tests.
- `GET /api/stewardship/voting/rules/facts` (signed in): the fact catalogue without `prompt`.
- `POST /api/stewardship/voting/rules/check` (analyst) `{content}` → `{"errors": [str], "warnings": [str],
  "tests": [{"rule_id", "name", "expect", "got", "ok"}], "untested": [{"rule_id", "needs": [outcome]}]}`, 200 even with
  errors (tests then empty).
- **Activation gate** in `PolicyStore.activate`, for versions with rules only, after today's role and four-eyes checks:
  a missing or failing test → 422 `Rules are not tested: <n> tests missing, <m> failing`. Slice 3 adds the backtest.
- **Parameters.** When the active version has rules, "Guidelines & backtest" marks every parameter that no rule reads with
  "Not used by a rule", its "Checked" mark means "has a rule", and "Live guideline check" is hidden (tests replace it).
- **Screen** `#/proxybeacon/policy`, third view "Rules" beside "Guidelines & backtest" and "What-If Simulator". A version
  picker shows the newest version with rules by default; "Save as version" makes a new version from the picked one and
  picks it. While no version has rules there is a button "Start from the draft rules"; else a table (Rule, Level,
  Applies to, Condition in words, Result, Tests `3/3`) grouped by the policy categories. A row opens in the context
  panel as a form: level, kinds, roles, markets, sectors, dates, condition rows (fact, operator, value or parameter)
  in one all/any group with at most one nested group, result, on missing, rationale, and its tests with "Run tests"
  (it says "<n> of <m> tests pass"). Deeper nesting shows as read-only JSON. Buttons "New rule", "Copy rule", "Delete
  rule". Changes stay in the page until "Save as version"; leaving with unsaved changes asks first. Viewers see
  everything read-only. Follow `DESIGN.md`.

## Slice 3: backtest on past seasons

- `POST /api/stewardship/voting/backtests` (analyst) `{"version", "baseline_version", "seasons": [2024, 2025, 2026],
  "vote_source": "npx", "provider": null}` → 202 `{"backtest_id": "vbt_…"}`. An unknown version → 404
  `Unknown version <n>`; an empty `seasons` → 422 `seasons must name at least one year`.
- It runs as job kind `vote_backtest` (`arp/runtime/job_kinds.py`, timeout 60 min, 2 attempts). The document lies in
  `app_documents`, namespace `vote_backtests`, with `status` `queued` → `running` → `done` | `failed`.
- It evaluates every item of every meeting whose UTC calendar year is in `seasons`, under both versions, and writes no
  recommendation. **No look-ahead:** ESG facts are read as of the meeting date; of the engagement
  facts, whose past state is not stored, `engagement_escalating` counts as false and the others as missing, for both
  versions.
- `GET …/backtests/{id}` and `GET …/backtests?version=<n>` (signed in, newest first, without `changes`). Per season and
  in total: `items`, `meetings`, `directions` (count per direction, `refer` included), `refer_pct`, `against_pct`
  (`against` / items with a direction other than `refer`), `changed`, `changed_companies`, `vs_votes` and `vs_provider`
  (`checked`, `agreement_pct`, computed by `vote_season.compare`), `conflicts`, `by_kind` (items, refer, against,
  changed); each for `version` and, where it applies, `baseline`. Percentages have one decimal, null for a zero
  denominator. `changes` lists up to 2,000 items (`item_id`, company, season, kind, from, to, rule_ids), with
  `changes_total`; changes to or from `against` come first, then by meeting date (newest first), then `item_id`. A policy
  direction `withhold` is compared as `against`, like a filed `withhold` is today. `conflicts` lists item and rule ids.
- **Activation gate, second part:** a version with rules needs a `done` backtest of exactly this version with at least
  1 item and 0 conflicts → else 422 `Rules need a finished backtest without conflicts`.
- **Screen:** fourth view "Backtest": pick version, baseline, seasons, vote source and provider, "Start backtest", a
  status line, then one column per season and a total, the conflicts, and the changed items as a table with a CSV
  download. Text above the table: "Tune on earlier seasons, then check once on the latest season."

## Slice 4: finding missing facts

The recommendation shows what it rests on (`basis` of each trace entry, the last stage in this order that a used fact
came from): `proxy statement`, `other document`, `computed`, `context`, `not disclosed`. Sector
facts are `context`; ballot facts have no stage (`basis` null when a rule uses nothing else).

1. **Other documents.** "Find missing facts" on a meeting: `POST /api/stewardship/voting/meetings/{id}/gaps` (analyst) →
   202, job kind `vote_gap_fill` (timeout 30 min, 1 attempt). It takes the fact keys of all `missing` and `undisclosed` entries under
   the active version (results of keys not searched again stay in the log, also while a search is queued or running), fetches the filings their `sources` name (DEF 14A, 10-K; the 8-K with item 5.07 of the previous annual meeting is not fetched yet, the EDGAR source does not support it), all filed on or before the meeting date, stores them as
   `vote_documents`, asks the model for these fields only (`request_fields`), twelve fact keys at a time, six batches at the same time (each reads the whole filing), and stores the grounded facts of each batch at once. For a computed key (`tsr_gap_pct`, `plan_dilution_pct`, `board_tenure_years`, `prior_say_on_pay_dissent_pct`, the fee ratio, the pay percentile) it asks for the facts the key is worked out from. Then it
   evaluates the meeting as the user who started it. The log (`app_documents`, namespace `vote_gaps`, key = meeting id)
   has `status` (`queued`, `running`, `done`, `failed`) and per fact key and director `found`, `not_found` or `error`
   with the documents searched. `not_found` only when every listed source was loaded, belongs to the meeting (the DEF 14A filed up to 180 days
   before it and, when its period of report lies after the filing date, within 3 days of it (many companies enter the fiscal year end or the filing date there), the 10-K up to 450 days), was read without an error and the model gave no value for the key. A filing that is not
   there, is last year's, whose download fails or whose reading fails, and a value that gives no grounded fact (its quote is not
   in the filing, no fiscal period, no number, a director spelled otherwise than on the ballot) give `error` for the keys
   affected, never `not_found`, and nothing is stored from a filing that is not the meeting's. One filing that fails gives `error` for its keys and the search
   still ends `done`; it is `failed`, with a reason, when no filing could be fetched or every model call failed. `GET
   …/gaps` returns the log. Refusals: active version without rules → 409 `The active guidelines have no rules`; frozen
   → 409 `Meeting is frozen`; a search already queued or running → 409 `A search is already running`; no CIK → 422 `No
   CIK for <name>`.
2. **Computed facts**, at every evaluation, not stored, only when no grounded fact of the key exists (the fee
   ratio is the exception, see the catalogue). The trace entry's
   `fact_ids` are the inputs and `reason` ends with the formula in numbers.

   | Fact | Formula | Needs |
   |---|---|---|
   | `non_audit_to_audit_fee_ratio` | `non_audit_fees / audit_fees` | same fiscal period, audit fees > 0 |
   | `plan_dilution_pct` | `(plan_new_shares + plan_available_shares + awards_outstanding) / shares_outstanding × 100` | all four, shares > 0 |
   | `tsr_gap_pct` | `(tsr_company_value − tsr_peer_value) / tsr_peer_value × 100` | same fiscal period, peer value > 0 |
   | `ceo_pay_peer_percentile` | share of sector peers with a lower `ceo_total_pay`, × 100, rounded | same fiscal period, at least 5 peers (`MIN_PEERS`) |
   | `board_independence_pct` | nominees with `independent` true / all nominees × 100; with a tenure limit in the version (`max_tenure_for_independence_years` in `board.independence`, else in `board.tenure_refreshment`) a nominee in office longer than the limit counts as not independent | an `independent` fact for every director item of the meeting |

   Exception to "only when no grounded fact exists": when the version sets a tenure limit and the share can be computed, the lower of the computed and the stated share is used. A tenure limit can only lower the share, so the stated one (which counts long-serving directors as independent) cannot be the lower one by that reason; but the computed one covers only the directors on this ballot, while the stated one covers the whole board (a staggered board elects some seats). The model gives the share only when the statement states a percentage. A nominee without a usable start year (missing or no year between 1900 and the meeting year) is not tested against the limit, and the reason says so.

3. **Context facts**, at every evaluation, not stored. The company of a meeting is found by `company_id`, else by `company_uuid` (the registry company; demo meetings have only the latter); its sector comes from `companies.sector`, else from the stewardship company. Peers for `ceo_pay_peer_percentile` are other companies of the sector whose meeting is on or before this one. Engagement: `engagement_escalating` as today;
   `missed_commitments` = commitments of the company with status `open` and a `target_date` before the meeting;
   `months_without_progress` = full months since the last milestone transition of the company's oldest open engagement
   (else since that
   engagement opened). Without an open engagement both are 0. ESG: `data_hub.public.facts_as_of` for the registry company, by the mapping in
   the catalogue (`published_field_ids` per key). The mapping starts empty and is filled by the sector-schema spec;
   until then these facts are missing.
4. **Not disclosed:** `on_missing` with status `not_found`, see "Outcome of one rule".

## Slice 5: analyst dossier

- `GET /api/stewardship/voting/items/{item_id}/dossier` (signed in), assembled from stored data without a model:
  `question` (item text, kind, company, meeting date), `decision` (direction, reason of `engine.decision`),
  `proposal` (the direction when missing and unchecked entries are ignored; null for `merger_acquisition`, contested
  elections and when no default rule exists), `confidence`, `against` (entries that fired against), `for` (entries that
  passed or fired for), `open` (missing or not checked, each with the documents searched), `facts` (value, document,
  page, quote), `prior_year` (the company's item of the same kind at its previous meeting: filed votes and support),
  `peers` (today's benchmarks), `engagement` (open issues and missed commitments), `deadline` (`ready_by`, else null).
- `confidence`: `low` when anything is open or not disclosed; else `medium` when a used fact other than a ballot or sector
  fact is not from this year's proxy statement; else `high`.
- **Questions per kind** in `arp/stewardship/data/vote_dossier_questions.json`, 3 to 6 each, for `say_on_pay`,
  `equity_plan`, `merger_acquisition`, contested `director_election`, the three shareholder proposal kinds,
  `related_party_transaction` and `share_issuance` (for a merger: price against the last undisturbed price, fairness
  opinion, process and competing bids, conflicts of interest, terms for each share class).
- "Write the analysis": `POST …/items/{item_id}/analysis` (analyst) → 202, job kind `vote_analysis` (timeout 15 min, 1
  attempt). The model answers each question from the meeting's documents. An answer is kept only with at least one
  quote found in the cited document, else the question is stored as `not_found`. Stored in `app_documents`, namespace
  `vote_analyses`, with model and time. It never changes a direction. A kind without questions → 422
  `No analysis questions for <kind>`; no document for the meeting → 422 `No document for this meeting`.
  An analysis already queued or running for the item → 409 `An analysis is already running`.
- `arp voting analysis-golden --cases <file> --min-correct <x>`: a case has a document, a question and the expected
  answer (`yes`, `no` or `not_found`; the model returns this value beside its text). Correct = the same value, and for
  `yes` and `no` a grounded quote. Exit code 0 when correct / all questions ≥ x.
- **Screen:** the open item is in the URL (`#/proxybeacon?meeting=M1&item=M1-3`). In its context panel a view
  "Dossier" in the order above, the analysis below it, and "Print" (the browser's print view, one item per page). The
  sign-off buttons stay where they are.

## Non-goals

- Sending votes, reading agendas from the voting platform.
- Rules by company size (no market value is stored), free formulas in rules, rules for client mandates (they stay as
  they are in "Mandates").
- Changing or deleting today's engine, the bundled positions file or stored recommendations.
- An automatic direction for mergers and contested elections.
- New sources for controversies, share prices or non-US filings.
- PowerPoint or Word export of the dossier (spec "RFP and reports").

## Superseded rows

`stewardiq-stewardos` AC-142 (the exact list of allowed fact keys in the 422 message) is replaced by AC-20. Every other
row stays valid, because version 0 has no rules.

## Test setup

- **F-meeting**, **F-facts**, **F-provider** and "Evaluated" are the fixtures of `stewardiq-stewardos` (meeting `M1`,
  14 May 2025, seven items).
- **F-rules**: approver1 saves `GET /rules/starter` as version 1, a backtest of version 1 against 0 for season 2025 is
  `done`, approver2 activates version 1.
- Unit rows call `voting_rules` with the starter content unless they say otherwise, market `US`, sector `Financials`, no
  search log, `contested_election` and `engagement_escalating` false.
- Rows with filings replace EDGAR and the model by stand-ins, as `backend/tests/test_vote_facts.py` does.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | must not change: content without `rules` (version 0) | the cases of `backend/tests/test_voting_engine.py` run unchanged | all pass | unit |
| AC-2 | 1 | must not change: `house_voting_policy_draft.json` | diff against `main` before slice 1 | no change | unit |
| AC-3 | 1 | Starter content | `voting_rules.check` | `errors` `[]`; no `uncovered:` warning | unit |
| AC-4 | 1 | Director, role `board_chair`, `attendance_pct` 95, `mandates` 2, `independent` true, no other facts | evaluate | direction `refer`; `engine.decision` reason starts with `missing: ` and names `controversy_severity` | unit |
| AC-5 | 1 | Starter without the rule `gov.controversy_accountability`; a board chair, sector `Financials`, for whom every other rule passes or is not applicable | evaluate | `refer`; `engine.decision` reason `not checked: gov.controversy_accountability` | unit |
| AC-6 | 1 | As AC-5, the position has `required: false` | evaluate | `for`; the trace has `gov.controversy_accountability` with outcome `not_checked` | unit |
| AC-7 | 1 | Director without roles (`roles` ""), `mandates` 2, `attendance_pct` 95, `is_executive` false | evaluate | `for`; `engine.decision` reason `default: default.director_election` | unit |
| AC-8 | 1 | As AC-7 with `mandates` 6 | evaluate | `against`; reason `house rule: board.overboarding.non_executive`; that entry has `value` "6", `limit` "5" | unit |
| AC-9 | 1 | Nomination chair, all other rules pass, `women_on_board_pct` 35, market `DE` | evaluate | `board.gender_diversity.eu` `fired`; direction `against` | unit |
| AC-10 | 1 | As AC-9, market `US` | evaluate | no entry with `rule_id` `board.gender_diversity.eu`; direction `for` | unit |
| AC-11 | 1 | As AC-9, no country and no ISIN | evaluate | `board.gender_diversity.eu` `missing`; direction `refer`, reason `missing: market` | unit |
| AC-12 | 1 | Two house rules fire on one item, results `for` and `against` | evaluate | `refer`; reason starts with `conflict: ` and names both rule ids with their results | unit |
| AC-13 | 1 | An exception that overrides `board.attendance` fires; `attendance_pct` 60, all else passes | evaluate | `board.attendance` `excepted`; direction `for` | unit |
| AC-14 | 1 | As AC-13, the exception's fact is absent | evaluate | direction `refer` | unit |
| AC-15 | 1 | A constraint fires with `abstain`, a house rule with `against` | evaluate | `abstain` | unit |
| AC-16 | 1 | A rule with `valid_from` 2027-01-01, meeting on 2026-12-31, then on 2027-01-01 | evaluate | no entry for the rule, then an entry | unit |
| AC-17 | 1 | `any` of a true leaf and a missing leaf; `all` of a false leaf and a missing leaf | evaluate | first rule `fired`, second `passed` | unit |
| AC-18 | 1 | One text per kind of the "Kinds" table, for example `Approve 2027 Omnibus Stock Plan` | `voting_rules.classify` | the table's kind | unit |
| AC-19 | 1 | must not change: `Elect Director Jane Doe`; `Authorize Issue of Shares without Pre-emptive Rights`; `Approve Reverse Stock Split` | `voting_rules.classify` | `director_election`, `share_issuance`, `other` | unit |
| AC-20 | 1 | F-meeting | analyst1 posts a fact with key `ceo_tweets` | 422, detail starts with `Unknown fact key 'ceo_tweets'; allowed: ` and contains `plan_new_shares` but not `plan_dilution_pct` | holdout |
| AC-21 | 1 | Starter with one rule using the fact `ceo_tweets` | analyst1 saves it as a version | 422, detail contains `ceo_tweets`; `GET …/policies/voting_guidelines` lists no new version | holdout |
| AC-22 | 1 | A meeting with a director item whose proponent is `shareholder` | evaluate every director item | each `refer`, reason `constraint: board.contested` | unit |
| AC-23 | 1 | Item `Approve Merger Agreement with X Corp`, no facts | evaluate | `refer`, reason `house rule: capital.mergers_acquisitions` | unit |
| AC-23a | 1 | Item `Transact Other Business`, no facts | evaluate | `refer`, reason `no default rule for other` | unit |
| AC-23b | 1 | Item `Authorise Issue of Equity without Pre-emptive Rights`, no facts | evaluate | kind `share_issuance`, `refer`, reason `missing: issuance_without_preemption_pct` | unit |
| AC-23c | 1 | Item `Advisory Vote on the Frequency of Future Advisory Votes on Executive Compensation` | evaluate | `refer`, reason `no default rule for say_on_pay_frequency` | unit |
| AC-23d | 1 | `audit_fees` 10 and `non_audit_fees` 12, both FY2026, and a stored ratio 0.4 | evaluate the auditor item | `audit.non_audit_fees` `fired`, `value` "1.2" | unit |
| AC-23e | 1 | Starter without the rule `gov.tax_transparency`; a governance shareholder proposal `Report on Lobbying` | evaluate | `refer`, reason `not checked: gov.tax_transparency` | unit |
| AC-24 | 3 | F-meeting, F-facts, F-rules, analyst1 | `POST /meetings/M1/evaluate`, then `GET /meetings/M1` | `policy_version` 1; `policy_direction` of `M1-3` `against`, `M1-4` `for`, `M1-5` `for`, `M1-6` `refer` | holdout |
| AC-24a | 3 | As AC-24 | `GET /export.csv?meeting_id=M1` | column `positions` is `pay.quantum` for item 3 and empty for item 4 | holdout |
| AC-25 | 2 | Starter content | `POST /rules/check` | `errors` `[]`, `untested` `[]`, every test `ok` true | holdout |
| AC-26 | 2 | Starter without the `missing` test of `board.attendance` | `POST /rules/check` | `untested` is `[{"rule_id": "board.attendance", "needs": ["missing"]}]` | holdout |
| AC-26a | 2 | Starter with `min_attendance_pct` null and no tests for `board.attendance` | `POST /rules/check` | `untested` `[]` | holdout |
| AC-27 | 2 | approver1 saved a version with rules where one test fails | approver2 activates it | 422 `Rules are not tested: 0 tests missing, 1 failing`; the active version is unchanged | holdout |
| AC-28 | 2 | must not change: a version without `rules`, saved by approver1 | approver2 activates it | 200 | holdout |
| AC-29 | 2 | PV4 in the policy state model: saves and activations of versions with and without rules, in any order | after every step | no active version with rules had a missing or failing test when it was activated | unit |
| AC-30 | 2 | Journey: e2e stack, analyst1, `#/proxybeacon/policy` | opens "Rules", "Start from the draft rules", picks `board.attendance`, sets "On missing" to "against", clicks "Run tests", then "Save as version" | "3 of 3 tests pass"; after a reload the Rules view shows version 1, "Guidelines & backtest" lists "Version 1 · saved by analyst1 · not active", and `GET …/voting_guidelines/versions/1` has `on_missing` `against` for that rule | holdout |
| AC-31 | 2 | A version with rules exists; viewer1 opens the Rules view | looks at a rule | the form is read-only; no "Save as version", "New rule", "Copy rule" or "Delete rule" | holdout |
| AC-32 | 2 | Rules view and rule form at 1440 and 390 px, dark and light | evaluator looks | no horizontal page scroll at 390 px; every condition is readable without opening the JSON; matches `DESIGN.md` | evaluator |
| AC-33 | 3 | F-meeting, F-facts, starter saved as version 1 | `POST /backtests` `{version: 1, baseline_version: 0, seasons: [2025]}`, wait for `done` | the `items` of season 2025 equal the number of `vote_items` of 2025 meetings; `conflicts` `[]`; `changes` has `M1-3` from `refer` to `against` | holdout |
| AC-34 | 3 | As AC-33 | count `vote_recommendations` and `vote_recommendation_events` before and after | both counts unchanged | holdout |
| AC-35 | 3 | One meeting, 4 items under the new version: `for`, `against`, `against`, `refer`; filed votes `for`, `against`, `for`, `for` | backtest | `refer_pct` 25.0, `against_pct` 66.7, `vs_votes` `checked` 3, `agreement_pct` 66.7 | unit |
| AC-36 | 3 | A policy direction `withhold`, filed vote `withhold` | backtest | `vs_votes` `checked` 1, `agreement_pct` 100.0 | unit |
| AC-37 | 3 | approver1 saved the starter, tests pass, no backtest | approver2 activates it | 422 `Rules need a finished backtest without conflicts` | holdout |
| AC-38 | 3 | `seasons` `[]` | `POST /backtests` | 422 `seasons must name at least one year` | holdout |
| AC-39 | 3 | BT1 in a new state model for backtests: start, run, fail, retry in any order | after every step | a `done` backtest never changes again | unit |
| AC-40 | 3 | BT2, same model | after every step | a `failed` or `done` backtest never becomes `queued` or `running` | unit |
| AC-41 | 3 | PV5 in the policy state model | after every step | no active version with rules lacked a `done` backtest of that version with 0 conflicts when it was activated | unit |
| AC-42 | 3 | Journey: AC-33's data, analyst1 | opens "Backtest", picks version 1 against 0 and season 2025, "Start backtest" | the 2025 column and the changed item "Test Corp" item 3 appear; after a reload the result is still listed | holdout |
| AC-43 | 3 | e2e stack with the demo pack | evaluator starts a backtest of the starter for 2024, 2025 and 2026 | it ends `done` within 10 minutes | evaluator |
| AC-43a | 4 | A director with role `board_chair`, sector `Utilities`; the catalogue maps `net_zero_target` to a test field, published as false, valid from 2026-01-01; meetings on 2025-05-14 and 2026-05-14 | backtest both | `climate.targets` is `fired` for the 2026 meeting and `missing` for the 2025 one | unit |
| AC-44 | 4 | `audit_fees` 10 and `non_audit_fees` 12, both FY2026, no ratio fact | evaluate the auditor item | that entry has `basis` `computed` and `fact_ids` the two fees | unit |
| AC-45 | 4 | `plan_new_shares` 8, `plan_available_shares` 2, `awards_outstanding` 5, `shares_outstanding` 120, `plan_allows_repricing` false | evaluate an equity plan | `pay.equity_plans` `fired`, `value` "12.5", `limit` "10" | unit |
| AC-46 | 4 | Fee facts of FY2026 and FY2025, also a stored ratio 0.4 | evaluate | `audit.non_audit_fees` `missing` | unit |
| AC-47 | 4 | `tsr_company_value` 80, `tsr_peer_value` 125, `ceo_total_pay` above 3 of 5 sector peers, same fiscal period, sector `Financials`; `long_term_share_pct` 60, `min_vesting_years` 3 | evaluate say on pay | `pay.performance_alignment` `fired` (gap −36, percentile 60) | unit |
| AC-48 | 4 | As AC-47 with 4 peers | evaluate | `pay.performance_alignment` `missing` | unit |
| AC-49 | 4 | A `financial_statements` item without facts; a stand-in 10-K, filed before the meeting, states a qualified opinion | gap search | log `found` for `qualified_opinion`; `audit.financial_statements` `fired`, `basis` `other document`; the direction changes from `refer` to `against` | unit |
| AC-50 | 4 | As AC-49, the 10-K was filed one day after the meeting | gap search | the 10-K is not stored and not used | unit |
| AC-51 | 4 | `targets_disclosed` and `undisclosed_discretion` in none of the listed filings, all read | gap search, evaluate say on pay | `pay.disclosure` `undisclosed`; direction `against` | unit |
| AC-51a | 4 | As AC-51 | a second gap search | still `undisclosed`, `against` | unit |
| AC-51b | 4 | A company without an open engagement | evaluate its board chair, sector `Utilities` | `climate.laggard_accountability` `passed` | unit |
| AC-52 | 4 | As AC-51, reading the DEF 14A failed, the 10-K was read | gap search, evaluate | log status `error` for the key; `pay.disclosure` `missing` | unit |
| AC-53 | 4 | Version 0 active, analyst1 | `POST /meetings/M1/gaps` | 409 `The active guidelines have no rules` | holdout |
| AC-54 | 4 | GF1 in a state model for the search: start, finish, fail in any order | after every step | at most one search per meeting is `queued` or `running` | unit |
| AC-55 | 4 | An approved recommendation in the meeting | gap search ends | that recommendation is unchanged | unit |
| AC-56 | 4 | Golden set: 10 US proxy statements with hand-checked values of the new DEF 14A fields | `arp golden-set precision --schema-file tests/golden/proxy_governance_facts/schema.json --cases tests/golden/proxy_governance_facts/cases.json --documents-dir tests/golden/proxy_governance_facts/documents --min-precision 0.95` in `backend/` | exit code 0 | golden |
| AC-57 | 4 | Journey: e2e stack, F-rules, the Nucor meeting of 2026-05-14 evaluated, EDGAR and model not reachable | analyst1 clicks "Find missing facts" | the meeting shows "Search failed" with the reason; after a reload it still does, and the recommendations are unchanged | holdout |
| AC-58 | 5 | F-meeting, F-facts, F-rules, Evaluated | `GET /items/M1-3/dossier` | `decision.direction` `against`; `against` contains `pay.quantum` with value "95" and limit "90"; `open` is not empty; `confidence` `low` | holdout |
| AC-59 | 5 | An item where only `for` rules and passes remain once the missing entry is ignored | dossier | `decision.direction` `refer`, `proposal` `for` | unit |
| AC-60 | 5 | A merger item | dossier | `proposal` null | unit |
| AC-61 | 5 | A stand-in model answers two questions, one with a quote from the document, one with an invented quote | analysis | first `answered` with document and quote, second `not_found` | unit |
| AC-62 | 5 | As AC-61 | compare the recommendation before and after | unchanged | unit |
| AC-63 | 5 | 10 items (4 pay, 3 shareholder proposals, 3 mergers) with hand-checked answers in `backend/tests/golden/vote_analysis/` | `arp voting analysis-golden --cases tests/golden/vote_analysis/cases.json --min-correct 0.9` | exit code 0 | golden |
| AC-64 | 5 | Journey: AC-58's data, approver1 | opens `#/proxybeacon?meeting=M1&item=M1-3`, clicks "Dossier" | the sections stand in the spec's order; "Approve" is still in the panel; after a reload item 3 is open with the same decision | holdout |
| AC-64a | 5 | Journey: AC-58's data, analyst1, model not reachable | opens item 3, "Dossier", "Write the analysis" | "The model could not be reached"; after a reload the message still shows and the direction is unchanged | holdout |
| AC-64b | 5 | AN1 in a state model for the analysis: start, finish, fail in any order | after every step | at most one analysis per item is `queued` or `running` | unit |
| AC-65 | 5 | `M1-6` (kind `other`), analyst1 | `POST /items/M1-6/analysis` | 422 `No analysis questions for other` | holdout |

Must not change: AC-1, AC-2, AC-19, AC-28.
