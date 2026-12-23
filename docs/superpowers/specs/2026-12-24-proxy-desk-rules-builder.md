# Proxy Desk: four screens and a rules engine the team builds itself

Status: Approved for build (owner 2026-12-24: build it completely, prototype as the measure; three spec-critic rounds)
Slug: `proxy-desk-rules-builder`
Risk: `risk:normal` for every slice. No table, column or Alembic revision. One new dependency at most: `lucide-react`
(ISC), the approved icon set, in slice 4 if no other PR has added it by then.
Size: `L`, five slices, one PR each: 1 (rules engine) → 2 (criteria, committees, trying a rule, policies) → 3 (filings, figures,
memo, log), then 4 (frame, Overview, Research, Audit) after 3 and 5 (Voting Policy Engine) after 2. 4 and 5 may run at the same time;
4 goes first where both touch the tab frame. Each PR says `Spec: proxy-desk-rules-builder` and lists its rows in a line `Rows: AC-…`.
Builds on: `voting-rules-engine`, `proxy-desk` (all slices on `main`).
Look and wording: the prototype https://claude.ai/artifact/SRaLkoxnQwrBUfDvTxUwjk as of 2026-12-24 00:18 Berlin. The owner gave the
direction in their own words and through decision cards; differences from the prototype are listed before the acceptance table.
Why these backend processes: https://claude.ai/artifact/E5MH3Me1WzN6XMHknrWWSd (German).

## Summary

For the proxy team. Proxy Desk gets four screens: load the filings of a company, see every ballot item with the rules that decided it,
build the voting policy, and read the log. The team can change everything in a policy without a developer: rules, conditions, exceptions,
results, the person a rule holds accountable, and new criteria. A rule can name the director who is responsible for a topic, so an
environmental controversy leads to a recommendation against that director. ARP only recommends. It never votes.

## Goals

1. A person builds or changes a rule in a form and sees at once what it does to real meetings.
2. A rule can reach the person responsible for a topic, with a defined answer when nobody is named or that person is not on the ballot.
3. A person adds a criterion that ARP does not know yet, and uses it in a rule.
4. The four policies of the prototype are the starting point, and each can be changed, copied, renamed and deleted.
5. Figures the SEC file carries as tags are read without a model, and filings made after the proxy statement are seen.
6. Every screen is in English, with no card inside a card.

## Non-goals

- Casting, sending or approving votes; changing the house policy without a release.
- A new call to a language model. Reading own criteria from a filing uses the existing search for missing facts.
- Reading committees with a model, comparing board seats across companies, deriving a proposal for shareholder proposals.
- A graph database, OPA or another rule language, ready-made policies of ISS, Glass Lewis or others.
- Checking for later filings on a timer. A person starts the check.
- Voting Analytics (stays as it is), the What-If Simulator, mandates.

## Terms

- **Researched meeting**, **house policy**, **own policy**, **rating**, **our vote**: as in `proxy-desk`.
- **Criterion**: a fact key a rule can read: an entry of `vote_fact_catalogue.json`, or an **own criterion**.
- **Topic**: `environment`, `social` or `audit`.
- **Responsible person**: the chair, or all members, of a committee that a meeting's proxy statement names for a topic.
- **Open**: the direction `refer`, shown as `OPEN` ("an analyst decides").
- API paths without a host start with `/api/stewardship/voting`. Reads need a signed-in user, writes the role `analyst`. An unknown
  meeting, item, policy or criterion gives 404.

## Slice 1: rules engine (backend)

In `arp/stewardship/voting_rules.py` and `voting_rules_check.py`. A version without the new keys gives the same directions and traces
as before, except for the derived fact of point 1.

1. **Derived executive role.** `is_executive` of a director without a grounded fact is `false` when that director's grounded
   `independent` is `true`; basis `computed`, reason `an independent director holds no executive role`. `independent` `false` derives
   nothing. A grounded `is_executive` always wins.
2. **`enabled`** on a rule, default `true`. A rule with `false` is not run. Its trace entry has the outcome `switched_off` and the reason
   `switched off in this policy`. A position whose house and default rules are all switched off counts as decided by the policy: it is
   not `not_checked` and does not make the item open. Its rule tests are kept, not required and not counted.
3. **`unless`** on a rule: a condition like `fires_if`. The rule fires and `unless` is true: outcome `excepted`. The rule fires and
   `unless` lacks a fact: outcome `missing`. The rule does not fire: `unless` is not looked at. `unless` is refused on an exception, and `on_missing` does not apply to it.
4. **Comparing two criteria.** The value of a number condition may be `{"fact": "<key>"}`. A missing side is a missing fact. The other
   key must be a number criterion, else the check says `the value for '<key>' must be a number criterion`.
5. **`responsible`** on a rule of the kind `director_election`, not together with `roles` (`use either roles or responsible`):
   `{"topic", "members": "chair" | "all", "if_unknown", "if_not_up"}`. `if_unknown` and `if_not_up` are `refer`, `nomination_committee_chair` or
   `board_chair`; `if_not_up` may also be `next_election`. Defaults: `chair`, `refer`, `nomination_committee_chair`.
   - The committees of a meeting come in with the context (slice 2 stores them). Names are compared trimmed, white space collapsed and
     without regard to case. Several committees with the topic: the responsible persons of all of them. For `all`, the chair counts as a member.
   - A responsible person is up for election: the rule runs on that person's item, as with `roles`. The trace entry carries
     `responsible`: `{"topic", "committee", "persons", "page", "quote", "fallback"}`; `fallback` is null, or the role the rule was moved to.
   - No committee is named: `if_unknown`. `refer` runs the rule on the item of the board chair; when it fires, its result is `refer` with
     the reason `no committee is named for <topic>` and `fallback` is `board_chair`. A role runs the rule on that role's item with its normal result.
   - None of the persons is up: `if_not_up`, in the same way; `refer` has the reason `<names> not up for election`.
   - The role of a fallback is not known, nobody holds it, its holder is not up, or its holder is one of the responsible persons: the
     board chair takes its place.
   - No item is found that way, or `next_election` applies: the rule stands on no item. When its conditions are true or lack a fact, the
     meeting gets an **unplaced finding** `{rule_id, kind: "next_election" | "no_item", missing, reason, persons}`. `reason` is `Kept for the
     next election of <names>` or `No ballot item carries this finding`.
   - The result `for` is refused with `responsible`: `a rule for a responsible person cannot recommend for`.
   - A position whose rule has `responsible` counts as checked on every item where that rule does not stand, so it makes nobody else open.
6. **`name`** on a rule, optional, 1 to 80 characters. Without it the screen uses today's label of the `rule_id`.
   **Own criteria in a version.** The content may have `criteria`, a list of the definitions of slice 2. The check and the engine know the
   keys of the catalogue and of this list. A key that is in neither is the error `unknown fact key '<key>'`, as today.
7. **Values a person enters** through `PUT /meetings/{id}/values/{key}` (slice 2) are stored with `source` `analyst` and `grounded` true, without a quote. The engine reads
   them like any grounded fact; their basis is `analyst`, ranked in `_BASIS` after `other document` and before `computed`. Saving a rating with the cause `fact_wrong` on such a fact sets `grounded` to false at once (there is no filing to
   send it to); withdrawing the rating, or replacing it with one that does not name this fact as wrong, sets it back. Facts posted
   through `POST /meetings/{id}/facts` need their quote, as today, for every key.
8. **New criteria in the catalogue:** `environmental_severity` and `social_severity` (number, 0 to 5, `analyst`), `ceo_pay_ratio`
   (number, `DEF 14A`, CEO pay divided by the median employee's), `pay_tsr_gap_pts` (`computed`: growth of the CEO's pay against the year before minus
   shareholder return of that year, in percentage points, from the figures of slice 3; missing until then) and `repeat_years_against` (`computed`).
   `repeat_years_against`: over the company's own votes (`vds`), grouped by the `area` label of `vote_labels`, not by item text: the number of
   consecutive calendar years, ending with the newest year of an own meeting before this one, in which at least one item of that area
   was voted against management; the highest over all areas. No own meeting before this one: missing.
9. **Generated tests.** `generated_tests(content, rule_id)` gives up to three tests of a rule.
   - *Fires:* every condition of `fires_if` true (of an `any` the first), `when` true, `unless` false, and the first role, market and sector the rule names. A number is set on its limit when that fulfils the condition, else one step past it (1, or
     0.01 for a limit with decimals); a yes/no value to what is asked for. A limit `{"fact": k}` is set to 10 first.
   - *Passes:* the same with the first condition of `fires_if` (of an `any` every condition) not fulfilled. *Missing:* the same as *fires* without the first fact of `fires_if` that can be missing (`engagement_escalating`, for example, always has a value).
   - Each case is run, and one that does not give its outcome is left out, so the rule is reported as untested as today. A test of a `responsible` rule gives `"responsible": true` (the test director is the responsible person). Generated tests
     carry `"generated": true`; a rule with a condition on a text gets none.
10. An own rule (`own.…`, the templates and the rule of `Custom Policy` included) has the `level` `house`. The editor keeps the level of an existing rule and does not show it.

## Slice 2: criteria, committees, trying a rule, policies (backend)

New router `stewardship_voting_builder.py`; stores in `app_documents`.

**Own criteria**, namespace `vote_criteria`. Definition: `key` (`own_` and a slug of the name, made unique with a number; a key is never given twice, not even after its criterion was deleted, so the store keeps the keys of deleted ones), `name` (1 to 80 characters), `type`
(`number` or `bool`), `unit` or null, `level` (`company` or `director`), `source` (`analyst`, `filing` or `calculated`), for `filing`
`form` (`DEF 14A` or `10-K`) and `question` (1 to 500 characters), for `calculated` `a`, `op` (`+ - * /`) and `b`: two number criteria of the same level,
neither of them calculated by a person.

- `GET /criteria` → `{"criteria": […]}`: the catalogue and the own ones: `key`, `name`, `group`, `type`, `unit`, `level`, `source`, `source_label`,
  `own`, `definition` (own only) and `used_by`, the number of rules that read it in the newest version of every policy shown.
  `name` of a catalogue criterion is null (the screen has the labels). `group` is one of `Your criteria`, `Controversies`, `Engagement`, `Climate and nature`, `Board`, `Pay`, `Auditor`, `Shareholder rights and capital`. `source_label` is `Entered by an analyst`,
  the forms joined by ` or `, `Calculated`, `Climate data`, `Engagements`, `Sector`, `Own votes` or `Ballot`. Labels of the new criteria: `Environmental controversy severity (0 to 5)`, `Social controversy severity (0 to 5)`, `CEO pay to median employee pay`,
  `Pay growth minus shareholder return, in points`, `Years in a row against the same guideline`.
  Groups by key: *Controversies* `controversy_severity`, `human_rights_severity`, `ungc_fail`, `environmental_severity`, `social_severity`; *Engagement* `engagement_escalating`, `missed_commitments`, `months_without_progress`, `repeat_years_against`;
  *Climate and nature* the sources `sector` and `esg`; *Auditor* `audit_fees`, `non_audit_*`, `auditor_*`, `audit_fees_itemised`, `lead_partner_*`, `qualified_opinion`, `material_weakness`; *Pay* `ceo_pay_*`, `ceo_total_pay`, `pay_*`, `tsr_*`, `prior_say_on_pay_*`,
  `dissent_addressed`, `long_term_*`, `min_vesting_years`, `*_in_pay`, `severance_multiple`, `single_trigger`, `targets_disclosed`, `undisclosed_discretion`, `nonexec_*`, `plan_*`, `awards_outstanding`, `*_in_place` without `lead_independent_director`, `individual_pay_disclosed`,
  `performance_period_years`, `bonus_exceeds_long_term`, `fixed_pay_share_pct`; *Shareholder rights and capital* `issuance_*`, `buyback_*`, `dual_class*`, `unapproved_pill`, `supermajority_required`, `virtual_only_meeting`, `majority_proposal_ignored`, `related_party_reviewed`,
  `shares_outstanding`, `payout_ratio_pct`, `item_text`, `contested_election`; all others *Board*.
- `POST /criteria` → 201 with the definition. A name that exists already, compared trimmed and without case: 422 `This criterion already exists`.
- `DELETE /criteria/{key}` → 204; used by a rule or by another criterion: 409 `Used in <n> rules` (or `1 rule`), and when no rule uses it `Used by the criterion <name>`. A definition is never changed. The
  stored values stay.
- `PUT /meetings/{meeting_id}/values/{key}` is for own criteria, `environmental_severity` and `social_severity`. The four older criteria with the source `analyst` (`controversy_severity`, `human_rights_severity`, `ungc_fail`, `weighted_mandates`) keep
  `POST /facts` with document and quote: 422 `Enter this value with a document and a quote`. The body `{"value", "director_name"?}` stores the value as a fact with source `analyst` by this user and replaces an
  earlier one of that source; `null` removes it. 422 `This value comes from a filing` for a catalogue criterion that has another source than `analyst`, and for an own criterion whose value a filing has given (a value the search finds with its quote replaces the entered one);
  422 `This value is calculated` for a calculated one; a severity outside 0 to 5 → 422 `Enter a number from 0 to 5`; a frozen meeting → 409 `Meeting is frozen`.
- Saving a value or committees evaluates the meeting again under the active version when it has recommendations and is not frozen, with the same effects as `POST /meetings/{id}/evaluate`.
- A calculated criterion is missing when a part is missing or the divisor is 0. An own criterion with source `filing` joins the search for
  missing facts (`POST /meetings/{id}/gaps`): its question is the prompt, and its value needs a quote found in the filing. The search asks for
  the own criteria with source `filing` that a rule of the house policy or of the newest version of any own policy shown reads. Until a value is found a person can enter it.
- Corrections (`Wrong`, `Report`) accept the keys of own criteria like those of the catalogue.
- Saving a policy writes the definitions its rules need, also through calculated ones, into the version's `criteria`.

**Committees**, namespace `vote_committees`, key meeting id. `GET /meetings/{id}/committees` → `{"committees": [{name, topics, chair, members, page, quote,
document_id, by, at}]}`. `PUT` replaces the list. Each needs a `name`, at least one topic, a `chair` and a `quote`. The quote must stand word for word in the
stored proxy statement `document_id`, white space aside, else 422 `The quote is not in the proxy statement`. A frozen meeting → 409.

**Evaluating without storing.** Nothing here writes, so both routes need only a signed-in user.

- `POST /evaluations` with `version` or `content`, optional `baseline_version` and `meeting_ids` (at most 200; default: the newest 200 researched
  meetings) → `{"meetings": [{meeting_id, items: [{item_id, direction, trace, baseline_direction}], unplaced}], "changed"}`. Traces and `unplaced` come only when `meeting_ids` is given; without it an
  item has `item_id`, `direction` and `baseline_direction` (the Overview needs no more). `changed` counts the items whose
  direction differs from the baseline. Bad content → 422 with the first error of the rule check.
- `POST /rules/try` with `rule`, `positions`, `criteria`, `meeting_ids` (1 to 3) and `assume` `{"values": {key: value}, "committee": "as_filed" | "unknown" |
  "not_up"}` → per meeting `finding` (`true`, `false`, `"missing"`), `missing`, `excepted`, `responsible` as in the trace, `items` with `item_id` and `direction` (the rule's result when it fires, `refer` when a fact is missing, else null),
  and `unplaced`. An assumed value stands for every director of a director criterion.
- `POST /meetings/{id}/evaluate` also stores the unplaced findings, namespace `vote_unplaced`, key meeting id, and replaces earlier ones.

**Policies.** `POST /policies/{version}/release` of a hidden policy → 409 `Restore the policy first`. The content may have `description` (up to 300 characters). `POST /policies` takes `description` and `generate_tests` (default `false`). With `true`, a
  rule that differs from the source version (`enabled`, `name` and `rationale` do not count), or whose limit does, gets generated tests. The tests it came with are replaced only for the outcomes that were
  generated; those that still give their expected outcome are kept for the others. A rule that is not in the source version and comes with tests that all pass keeps them.

- `POST /policies` with `from_version` = the active version and the name `House policy, draft`, while a newer version of that draft than the active one exists → 409
  `A newer draft of the house policy exists`.
`POST /policies/{version}/rename` with `{"name", "description"}` → 201 `{"version"}`: a new version with that name; the old name is hidden. A name in use by a policy shown → 422
  `Another policy already has this name`; a hidden name may be taken and is then shown again. `DELETE /policies/{version}` → 204 hides the policy; `POST /policies/{version}/restore` → 204 shows it again. All
  three: the active version → 409 `The house policy cannot be renamed or deleted`; a name of which any version waits for release → 409 `The policy waits for release`. Hiding a name hides its versions that are not active; the house policy is always listed. Hidden names stand in namespace
  `vote_policies_hidden`; no version is ever deleted. Saving a policy under a hidden name shows it again.
- `GET /policies` leaves hidden policies out and adds `description`, `rules_on`, `rules_total` and `example` (true while the newest version of the name is the one `POST /policies/examples` saved).
- `POST /policies` with `empty: true` saves a version with the positions of the active one, all `required: false`, and no rules. Every item is then open: `no default rule for <kind>`.
- `POST /policies/examples` → 201 `{"added": [names]}` saves those of the three examples whose names do not exist yet, hidden ones included; `arp voting load-demo` does the same when the active
  version has `rules`, else it prints `Example policies skipped: the active guidelines have no rules` and exits 0. Each starts from the active version (which needs `rules`, else 409 `The active guidelines have no rules`):
  `Strict Board` (`max_mandates_non_executive` 3, `min_independent_pct` 66), `Longer Auditor Tenure` (`max_auditor_tenure_years` 40) and `Custom Policy` (one more rule,
  `own.environmental_controversy`: `environmental_severity` at least 4, topic `environment`, chair, result `against`, defaults for the fallbacks, `name` `Environmental controversy: responsible person`, saved with its generated tests), with the position
  `{issue_id: "own.environmental_controversy", vote_target: "director_election", action: "against", parameters: {}, required: false, group: "accountability", rationale: "Severe environmental controversy. The director
  responsible for environmental matters is held accountable."}`. Descriptions: see Texts.

## Slice 3: filings, figures, memo, log (backend)

- **Loading.** `POST /filings/load` with `{"ticker"}` or `{"meeting_id"}` → 202 `{"meeting_id", "status"}`, job kind `vote_filings`, log in namespace `vote_filings`, key meeting id. The ticker
  resolves to a registry company by its CIK; the meeting is its newest stored one with items, our own copy (`vds`) when two sources hold it, else the filed one. None → 404 `No annual meeting found for <TICKER>.
  No values are filled in.` A meeting is loaded when every step of its log is `done`, or when it has no log and has facts with
  source `extraction` or `demo`: 200 with `status` `done`, no job. Otherwise the job runs the steps that are not `done`, and step 5 again whenever an earlier step ran. A job of the meeting that runs → 200 with its status. The job (1) stores the DEF 14A and 10-K and lists the newest 10-Q filed on or before the meeting day, (2) reads the
  figures, (3) lists later filings, (4) reads the facts with the model as `lab` does, (5) evaluates the meeting. A step that fails ends as `failed` with its message and the next ones still run; the job is
  `failed` only when no DEF 14A was stored. `GET /filings?status=active` lists running and failed loads; `GET /meetings/{id}/filings` gives one.
- **Figures.** From the tags of the filing's own HTML (inline XBRL), never from its text: CEO pay (`ecd:PeoTotalCompAmt`), company and peer-group shareholder return
  (`ecd:TotalShareholderRtnAmt`, `ecd:PeerGroupTotalShareholderRtnAmt`) for every fiscal year; revenue, operating income and net income of the fiscal year from SEC company facts through the existing
  `XbrlFactSource`, and revenue of the 10-Q's quarter (three months) against the same quarter of the year before, for which `XbrlFactSource` gets a method; not found is null. Two CEOs in one year: that year's pay is missing. Stored in namespace `vote_figures`, key meeting id, with the document of each value. The newest year is
  also stored as facts `ceo_total_pay`, `tsr_company_value` and `tsr_peer_value` with `source` `sec_tag`, which count as grounded and beat a value the model read.
  Return of a year = value / value of the year before − 1 (first year: value / 100 − 1).
- **Later filings.** From the SEC list of filings: DEFA14A, PX14A6G and 8-K with item 5.02, filed after the proxy statement and not after the meeting day. `POST /meetings/{id}/later-filings`
  → 200 with the list, fetched anew; `PUT /meetings/{id}/later-filings/{accession}` with `{"checked": true | false}` keeps who and when. A fresh list keeps the checks. SEC not reachable → 502 `EDGAR could not be reached`, the stored list stays.
- **Meeting page data.** `GET /meetings/{id}/profile` → `{company, ticker, cik, sector, meeting_date, record_date, filings, later_filings, figures, key_figures, summary, unplaced, kept}`. `figures` is null when nothing is stored, else `{fiscal_year, revenue, revenue_change_pct,
  operating_income, net_income, quarter: {label, revenue, revenue_change_pct}, tsr_pct, peer_tsr_pct, series}`. `key_figures`: `{independence_pct, women_pct, ceo_pay, ceo_pay_change_pct, ceo_pay_ratio, chair_ceo_combined, prior_say_on_pay_support_pct, auditor, auditor_tenure_years,
  non_audit_fee_pct}`. `unplaced`: the stored findings of this meeting; `kept`: those of kind `next_election` of the company's earlier meetings. A value that is not stored is null. `summary` is put together from the stored values with the sentences under Texts; a sentence whose value is missing is left out; none left: null.
- **Memo.** `GET /meetings/{id}/memo?version=` → `{"text"}`, the sections under Texts, from stored values under the
  given policy version (default: the active one). No model. A missing value reads `not found`.
- **Freeze.** A new freeze has, per recommendation, `facts`: the facts its trace names, with `key`, `value`, `quote`, `page`, `source` and `document_sha256`. They are part of the snapshot and its checksum. Earlier freezes stay as they are and still verify.
- **Log.** `GET /log?company=&limit=100&before=` (`company`: part of the company's name, without case) → `{"entries": [{at, by, action, company, detail}], "next"}`, newest first, put together from what is stored: filings loaded and checked, evaluations, ratings and
  withdrawn ratings, fact checks, values and committees entered, criteria added and deleted, policies saved, renamed, deleted, restored, sent for release and activated, freezes. `action` is one of `FILINGS_LOADED`, `FILING_CHECKED`, `EVALUATED`, `RATED`, `RATING_REMOVED`,
  `FACT_CHECKED`, `VALUE_ENTERED`, `COMMITTEES_ENTERED`, `CRITERION`, `POLICY`, `FROZEN`. The documents of slices 2 and 3 therefore keep a `history` of who did what and when,
  and withdrawn ratings and cleared fact checks are recorded with person and time from this slice on (earlier ones are not in the log). One entry stands for one evaluation of a meeting that changed something. `next` is an opaque cursor. Reading the log or a memo writes nothing.
- **CSV.** `GET /recommendations.csv` (optional `meeting_id`), UTF-8 with a byte order mark, over all researched meetings: `Ticker, Company, Meeting date, Item, Proposal, Proponent, Management, Engine, Final, Changed by a person, Reason, Policy`. `Final` is the rating's direction, else the engine's; `Changed by a person` is `yes` or `no`; `Reason` is
  the rating's, else that of the deciding rule; `Ticker` is that of the registry, else empty.
  A cell that starts with `=`, `+`, `-` or `@` gets a leading `'`.
- `arp voting load-demo` also reads the optional files `committees.json` and `figures.json` of its folder; a companion PR in `arp-demo-data` adds them for Nucor and Kinder Morgan.

## Slice 4: frame, Overview & Ingestion, Research & Ballot, Audit Trail & Export (frontend)

The app's own shell stays: the headline frame, the left pane and the right panel. The left pane lists, under Proxy Desk, the five views and, below them, `SEC filings` with one line per researched meeting (ticker, company, number
of recommendations against; at most 10 lines visible, search above 10). Icons come from the approved list (https://claude.ai/artifact/Sg3W2ZEMtDmbs3h9LpRV3k) through `frontend/src/lib/icons.ts`; when that file is not on `main` yet, slice 4 creates it on `lucide-react` with the icons it uses.

| View | Address | Replaces |
|---|---|---|
| Overview & Ingestion | `#/proxybeacon` | the list of Verify research |
| Research & Ballot | `#/proxybeacon/research?meeting=&item=` | the meeting page of Verify research |
| Voting Policy Engine | `#/proxybeacon/policy` | Policies |
| Audit Trail & Export | `#/proxybeacon/audit`, `?view=corrections` | Corrections |
| Voting Analytics | `#/proxybeacon/analytics` | unchanged |

`#/proxybeacon?meeting=…` opens Research & Ballot with that meeting, `#/proxybeacon/corrections` opens `?view=corrections`; `/ballots`, `/lab` and `/shadow` open the Overview, or Research with their `meeting`.
Research & Ballot without a meeting opens the newest researched one.

- **Policy being viewed.** A choice per browser (default: the house policy), made on the policy cards of slice 5 and shown at the ballot items (`Policy: <name>`) and in the left pane. Until slice 5 it is always the house policy. With another policy the engine's
  directions on Overview and Research come from `POST /evaluations`, and `Decide` is disabled with the hint `Switch to the house policy to decide`.
- **Overview:** the four figures, loading by ticker or meeting (`By ticker`, and `Choose a meeting`, which is today's "Load research for a meeting"), `Paste text`, and the table of meetings, as in the prototype. A running or failed load is a line of the table. `Paste text` reads the text in the browser with
  fixed patterns (independence, CEO pay, pay ratio, non-audit fees), shows what it found or `Not found`, and stores nothing.
- **Research & Ballot,** from top to bottom: company line with sector, dates and SEC link; the four key figures as cards; `Governance and financial summary from the filings` as a heading with a line, the summary as plain text, the cards of the filings, unchecked later filings in amber with `Mark as checked`, the strip with the figures; the memo when asked for;
  unplaced findings and findings kept from an earlier meeting; `Ballot items and rules engine trace` with every item. No card around a section.
  - Item: kind, number, management's recommendation, `Engine` and `Final` badge, `Decide` (open) or `Override`, and one box per rule that fired or passed, with its quote, plus one box for the rules that were not checked. Switched-off rules are not shown. `Not evaluated` with a button when there is no recommendation.
  - `Decide` and `Override` open a form with direction, cause and reason and store a **rating** (`PUT /items/{id}/rating`, same rules). `Confirm` stands next to them and stores the engine's direction. The undo button removes the rating. The stored recommendation never changes.
  - `Details` opens the right panel for the item with the tabs `Facts` (Right, Wrong, Report, Find missing facts), `Sources` (house policy, provider with `Load provider file`, our vote, earlier votes), `Analysis` and `Document` (the filing at the marked quote). `Page <n>` shows the quote in place, with `Open in the filing`.
  - `Committees` in the head opens the right panel with the committees and, for an analyst, the form to enter them. Names are picked from the ballot or typed.
  - `Hide the recommendation until I have rated` stays, and hides badges, rule boxes, the counts of this meeting, the memo and the tab `Analysis` of unrated items.
- **Audit Trail & Export:** `Log` and `Corrections` (today's screen). The log shows 100 entries and `Show more`; `Copy CSV` and `Download CSV`. `Copy CSV` also stands in the headline frame of Overview and Research.

## Slice 5: Voting Policy Engine (frontend)

- **Policy cards** with name, status, description, `<n> of <m> rules on`, copy, rename, delete (with `Undo`). Status words: `In force` for the house policy, `Example`, `Draft`, `Waiting for release`. Choosing a card makes it the policy being viewed (`Viewing`). The house policy has no
  rename and no delete. No own policy exists: `Add the example policies`.
- **Rules**, in the three groups under Texts and searchable: switch, name, sentence, slider for a single limit, result, person, `Own`, edit, copy, delete. A rule stands in the group of its position; the group a person picks for an own rule is `group` of its position. The sentence is written from the stored rule, so every rule of the house policy, nested ones too, can be read.
- **Editor**, with `Only if` (when), `If` (fires_if), `Unless`, `Then`, `For whom`, the two fallbacks for a responsible person, `Applies to`, `Group` and the reason. Conditions nest one group deep, as today; a deeper one is shown as a sentence and cannot be edited, the rest of the rule can. `Applies to`: all companies, high-emitting sectors only (writes `high_emitter` into `when`), chosen markets or sectors.
  `For whom` offers the responsible persons, the roles, the kinds of director and the kinds of ballot item, and writes `responsible`, `roles`, `when` and `kinds`. The right side is `POST /rules/try` on the newest two researched meetings, changeable, with the line `Assumed values for a test, not real findings about these companies.`
- **New rule:** from scratch or from the eight templates under Texts. A template shows `Data available`, or `Data missing for <n> of <m> meetings` with the names of the missing criteria, worked out from the researched meetings.
- An own rule gets a position of its own, `own.<slug>`, with `required: false` and the reason as rationale. Deleting the last rule of a position sets it to `required: false`, and `Undo` sets it back.
- **Criteria:** all criteria by group and searchable, with source and use, values to enter per researched meeting (10 lines, then search), `New criterion` with the three sources, delete when unused. From a rule's condition, `New criterion…` returns to the rule with it chosen.
- `Save version` sends `generate_tests` true.
- **Changes** stay in the browser until saved. A bar shows `<n> rules changed, <m> recommendations change` with the list, `Discard` and `Save version`. Changes of the house policy are saved as `House policy, draft`, which then is the policy being viewed. Leaving with unsaved changes asks, as today.
- **No rules yet.** When the active version has no `rules`, the screen says `The house policy has no rules yet` with `Start from the draft rules`, which opens `GET /rules/starter` as unsaved changes of `House policy, draft`. `rules_on` and `rules_total` are 0, `Add the example policies` is not offered.
- **Release:** an own policy has `Backtest` and `Send for release` as today, with the reason when it cannot be sent; the rule tests, position texts, mandates and seasons stay reachable from a menu `More`.

## Differences from the prototype

1. Choosing a policy changes what you see, not what is in force; the prototype calls it `Active`. Only a release changes the house policy.
2. An own policy with no rules leaves every item open; the prototype says `FOR`.
3. `Decide` asks for a cause as well, because Corrections needs it.
4. A criterion can be read from a DEF 14A or a 10-K; the prototype also offers 10-Q and 8-K.
5. `Applies to` has markets and sectors instead of single companies.
6. The template for a repeat breach reaches the chair of the nomination committee, not the environment committee: the count covers every guideline, pay included. Criteria have one more group, `Shareholder rights and capital`.
7. The app's own frame, left pane and icons replace the prototype's sidebar.

## Texts

- **Groups of rules** (`group` of a position: `board`, `pay`, `accountability`; without it: positions `board.*` are `board`; `pay.*`, `audit.*`, `capital.*`, `shareholder.*` and all others `pay`; `climate.*`, `nature.*`, `stewardship.*` and
  `gov.controversy_accountability` `accountability`): `Board structure and independence`, `Pay, auditor and shareholder proposals`, `Accountability for environment, social and engagement`. The last one stands first.
- **Descriptions.** House policy: `Your house guideline. If a required value is missing, an analyst decides.` Strict Board: `Like the House Policy, with at most 3 board seats per director and at least 66% independent directors.` Longer
  Auditor Tenure: `Like the House Policy, but the auditor may serve 40 years instead of 20.` Custom Policy: `Like the House Policy, plus one rule: the responsible director answers for an environmental controversy.`
- **Summary,** one sentence per bullet, `{}` from stored values, percentages signed with one decimal at most:
  - `{Company} had revenue of ${}bn in {year} ({}%).`
  - `Its {year} shareholder return was {}%, against {}% for its peer group.`
  - `The CEO received ${}m ({}%), {} times the median employee.` A missing change or ratio leaves out its part.
  - `{}% of the board is independent, and the chair and CEO roles are combined.` (or `separate`; a missing part is left out)
  - `{Auditor} has been the auditor for {} years.` (`The auditor has served {} years.` when the name is not stored)
- **Memo.** Head `PROXY RESEARCH MEMO: {COMPANY} ({TICKER})`, then `Policy: {} | Meeting: {} | Sources: {forms}`. Sections: `1. FINANCIALS AND BOARD` (revenue, returns, quarter, independence, women, chair and CEO), `2. RECOMMENDATIONS TO VOTE AGAINST ({n})`
  (items with `Final` `against`, `withhold` or `abstain`; per item `• Item {number}, {title}: {DIRECTION}. {reason}`, else `• None.`; the reason is the rating's, else that of the rules that fired), `3. STILL TO DECIDE ({n})` (`• Items {numbers}: required values are missing or the policy asks for a case-by-case decision.`,
  else `• Nothing open.`), `4. PAY AND AUDITOR`, and only with later filings `5. AFTER THE PROXY STATEMENT` (`• {form} of {date}: read it before you recommend.`). `Final` directions count, as on the page.
- **Templates** (all `own.…`, result `against`, chair, fallbacks as by default unless said):

| Name | If | For whom |
|---|---|---|
| Environmental controversy: responsible person | `environmental_severity >= 4` | topic environment |
| Social controversy: responsible person | `social_severity >= 4` | topic social |
| Missed engagement commitments | `missed_commitments >= 1` | topic environment |
| Escalation reaches the responsible person | `engagement_escalating` is true | topic environment |
| Repeat breach: nomination committee chair | `repeat_years_against >= 2` | role `nomination_committee_chair` |
| Weak financial controls | `material_weakness` is true | topic audit |
| No climate target: responsible person | `high_emitter` is true and `net_zero_target` is false | topic environment |
| Pay criticism ignored | `prior_say_on_pay_dissent_pct > 20` and `dissent_addressed` is false | role `compensation_committee_chair` |

## Must not change

Evaluation of a version without the new keys (apart from the derived executive role), sign-off, audit chain, four eyes on activation, backtests, comparisons, corrections, provider files, Voting Analytics, the Argus Proxy project, the engagement desk's list of guidelines.

## Superseded rows

Browser rows of `proxy-desk` and `voting-rules-engine` that open Verify research, Corrections or Policies keep their content where a function moved (list above) and change address and labels with slice 4 or 5. Retired in `proxy-desk`, with the replacement here: AC-30 (AC-80, AC-94), AC-34 (AC-87), AC-36 and AC-62 (AC-90, AC-111), AC-38 (AC-83), AC-60 (AC-100, AC-103), AC-61 (AC-107), AC-71 (AC-84). In `voting-rules-engine`: AC-30 and
AC-32 (AC-115, AC-111), AC-31 (AC-110); AC-42 keeps its backtest and gets the new way to it. The test-writer updates them in the step that writes the rows of the slice.

## Test setup

**F-meeting**, **F-facts**, **F-rules**, **F-provider** and "Evaluated" as in `voting-rules-engine` (meeting `M1` with items `M1-1` "Elect Director Anna Berg" to `M1-7`, document `D1`). viewer1, analyst1, approver1 have those roles.
`D1` has `sha256` set to the SHA-256 of its text. "Evaluated" with F-facts and F-rules gives `M1-1` to `M1-7`: against, against, against, for, for, refer, for.
**F-board** (on purpose with the two roles the other way round than in F-facts; engine rows, passed in directly): directors Anna Berg (`board_chair`), Carl Dahl (`nomination_committee_chair`), Eva Falk (no role), all on the ballot. **C-env**: a committee `EHS Committee`, topic `environment`, chair Eva Falk, members Eva Falk and Carl Dahl.
**R-env**: the rule `own.environmental_controversy` of `Custom Policy` alone, plus the default rule for director elections, no required position. **Sev4**: `environmental_severity` 4, entered by a person.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | a director with grounded `independent` true, no `is_executive`, 2 mandates | evaluate with the starter rules | `board.overboarding.executive` is `not_applicable`, `board.overboarding.non_executive` `passed`; neither lists `is_executive` as missing | unit |
| AC-2 | 1 | the same with `independent` false | evaluate | `board.overboarding.executive` is `missing` | unit |
| AC-3 | 1 | `independent` true and a grounded `is_executive` true, 2 mandates | evaluate | `board.overboarding.executive` is `fired` | unit |
| AC-4 | 1 | the starter content with `enabled` false on `audit.auditor_tenure`, tenure 37 | evaluate the auditor item, all its other facts passing | direction `for`; the trace has `audit.auditor_tenure` with `switched_off` | unit |
| AC-5 | 1 | a rule that fires, with an `unless` that is true | evaluate | outcome `excepted`; the direction is that without the rule | unit |
| AC-6 | 1 | the same, the fact of `unless` is missing | evaluate | outcome `missing`, direction `refer` | unit |
| AC-7 | 1 | the same rule does not fire, the fact of `unless` is missing | evaluate | outcome `passed` | unit |
| AC-8 | 1 | a condition `mandates > {"fact": "auditor_tenure_years"}`, values 5 and 3; then without the tenure | evaluate | `fired`; then `missing` with `auditor_tenure_years` | unit |
| AC-9 | 1 | R-env, F-board, C-env, Sev4 | evaluate the three elections | Falk `against`, Berg and Dahl `for`; Falk's entry has `responsible.committee` `EHS Committee` and `fallback` null | unit |
| AC-10 | 1 | the same with `members` `all` | evaluate | Falk and Dahl `against`, Berg `for` | unit |
| AC-11 | 1 | R-env, F-board, Sev4, no committee | evaluate | Berg `refer` with `no committee is named for environment`; the others `for` | unit |
| AC-12 | 1 | R-env, C-env, Sev4, Falk is not on the ballot | evaluate | Dahl `against` with `fallback` `nomination_committee_chair` | unit |
| AC-13 | 1 | as AC-12, and Dahl is the committee's chair instead of Falk and is not on the ballot | evaluate | Berg `against` with `fallback` `board_chair` | unit |
| AC-14 | 1 | as AC-12 with `if_not_up` `next_election` | evaluate the meeting | every item `for`; one unplaced finding, kind `next_election`, reason `Kept for the next election of Eva Falk` | unit |
| AC-15 | 1 | R-env, Sev4, no committee, no director with a role | evaluate the meeting | one unplaced finding, kind `no_item` | unit |
| AC-16 | 1 | R-env, F-board, C-env, no severity | evaluate | Falk `refer`, missing `environmental_severity` | unit |
| AC-17 | 1 | a rule with `roles` and `responsible` | check | the error contains `use either roles or responsible` | unit |
| AC-18 | 1 | a company with own votes against items of the same area in 2024 and 2025 and none in 2023, a meeting in 2026; then no earlier own meeting | read `repeat_years_against` | 2; then missing | unit |
| AC-19 | 1 | a rule `attendance_pct < 75`, no tests | generate tests, run them | facts 74 `fired`, 75 `passed`, no facts `missing`; the rule is not listed as untested | unit |
| AC-19a | 1 | each of the eight templates; a rule with an `unless`; a rule with a limit `{"fact": …}` | generate tests, run them | every rule gets a test for each outcome it needs (`fired`, `passed`, and `missing` where it can be missing); none is listed as untested | unit |
| AC-19b | 1 | a rule that reads a fact with source `analyst` and one from the proxy statement | evaluate | basis `analyst`, no error | unit |
| AC-20 | 1 | the starter content and its 151 tests | run all | 151 of 151 as expected (must not change) | unit |
| AC-21 | 1 | F-facts, F-rules, Evaluated | read the recommendations of `M1` | `M1-1` to `M1-7`: against, against, against, for, for, refer, for (must not change) | holdout |
| AC-22 | 1 | F-facts, F-rules, a fact `controversy_severity` 4 posted through `POST /meetings/M1/facts` without a quote | evaluate | the fact has `grounded` false; `gov.controversy_accountability` is `missing` in the trace of `M1-2` (must not change) | holdout |
| AC-23 | 1 | the starter rules, `roles` of `gov.controversy_accountability` replaced by `responsible` with the topic `environment`, F-board, C-env, no fact for the rule | evaluate | the position is in Falk's trace as `missing`; Berg has no `not_checked` entry for it | unit |
| AC-24 | 1 | a rule with `responsible` and the result `for` | check | the error contains `a rule for a responsible person cannot recommend for` | unit |
| AC-30 | 2 | F-meeting | analyst1 posts a criterion `Climate expertise`, bool, company, analyst; posts ` climate EXPERTISE ` | 201 with `key` starting `own_climate_expertise`; then 422 `This criterion already exists` | holdout |
| AC-31 | 2 | AC-30 | `PUT /meetings/M1/values/<key>` true, then null | the fact is in `GET /meetings/M1` with `value_bool` true, `source` `analyst`; then it is gone | holdout |
| AC-32 | 2 | AC-30, a policy whose rule reads it | `GET /criteria`, then `DELETE` it | `used_by` 1; 409 `Used in 1 rule` | holdout |
| AC-33 | 2 | F-meeting | put 6 for `environmental_severity` | 422 `Enter a number from 0 to 5` | holdout |
| AC-33d | 2 | F-meeting | put a value for `controversy_severity` | 422 `Enter this value with a document and a quote` | holdout |
| AC-33e | 2 | a criterion of the type `bool` with a value, deleted | add one of the same name as `number` | another key; no value stands under it | holdout |
| AC-33a | 2 | F-meeting | put a value for `mandates` | 422 `This value comes from a filing` | holdout |
| AC-33b | 2 | a value entered for an analyst criterion on which a rule fired | save a rating with cause `fact_wrong` on it, evaluate; withdraw the rating, evaluate | `missing`; then `fired` | unit |
| AC-33c | 2 | a calculated criterion `Beta` that reads an own number criterion `Alpha`, no rule | delete `Alpha` | 409 `Used by the criterion Beta` | holdout |
| AC-34 | 2 | a calculated criterion `auditor_tenure_years / controversy_severity`; severity 2 and tenure 10; then severity 0; then no severity | evaluate a rule on it (`> 4`) | `fired`; `missing`; `missing` | unit |
| AC-35 | 2 | an own policy, not the house policy, whose newest version has a rule on a criterion with source `filing`, form `10-K`; the model replaced by a stand-in that answers with a quote from the filing; then with another quote | search for missing facts | a grounded fact; then no grounded fact and status `error` | unit |
| AC-36 | 2 | F-meeting | put a committee with a quote that stands in `D1`; then with one word of it changed | 200 and `GET` returns it with `by` analyst1; then 422 `The quote is not in the proxy statement`, the first list stays | holdout |
| AC-37 | 2 | F-facts, F-rules, Evaluated, a policy = version 1 plus R-env's rule, a committee for `environment` with chair `Anna Berg`, `environmental_severity` 4 on `M1` | read `GET /meetings/M1`, `POST /evaluations` with that version, baseline 1 and `meeting_ids` `["M1"]`, read it again | the trace of `M1-1` has `own.environmental_controversy` `fired`, result `against`, `responsible.persons` `["Anna Berg"]`; `changed` 0; both reads are equal | holdout |
| AC-37a | 2 | the same policy released and active, `M1` evaluated without committee and severity | put the committee, put the severity | the stored trace of `M1-1` in `GET /meetings/M1` has `own.environmental_controversy` `fired`, with no further call | holdout |
| AC-37b | 2 | viewer1 | `POST /evaluations` with version 1 | 200 | holdout |
| AC-38 | 2 | F-facts, F-rules | `POST /rules/try` with R-env's rule, `M1`, severity 4 assumed, `committee` `unknown` | `finding` true, `responsible.persons` empty, `items` is `M1-2` with `refer`; no fact and no recommendation is stored | holdout |
| AC-39 | 2 | F-facts, F-rules | `POST /policies/examples` twice | first `added` has the three names, then none; `GET /policies` lists the house policy and three own ones with `example` true | holdout |
| AC-39a | 2 | no active version with rules | `arp voting load-demo` | exit code 0, `Example policies skipped: the active guidelines have no rules`, no policy added | unit |
| AC-40 | 2 | AC-39 | read the versions | `Strict Board` has `max_mandates_non_executive` 3 and `min_independent_pct` 66; `Longer Auditor Tenure` `max_auditor_tenure_years` 40; `Custom Policy` one rule more than version 1; `POST /rules/check` of each has `untested` empty | holdout |
| AC-41 | 2 | AC-39 | rename `Strict Board` to `Tight Board`; delete and then restore the version the answer names | the list has `Tight Board` and no `Strict Board`; then neither; then `Tight Board` again | holdout |
| AC-41a | 2 | AC-39 | rename `Strict Board` to `custom policy` | 422 `Another policy already has this name` | holdout |
| AC-42 | 2 | F-rules | delete and rename version 1 | 409 `The house policy cannot be renamed or deleted` both times | holdout |
| AC-43 | 2 | AC-39, `Strict Board` sent for release | delete it | 409 `The policy waits for release` | holdout |
| AC-44 | 2 | F-facts, F-rules | post a policy with `empty` true, `POST /evaluations` with that version and `meeting_ids` `["M1"]` | `rules_total` in `GET /policies` 0; every item `refer` | holdout |
| AC-45 | 2 | F-rules | post version 1's content with one new rule `own.attendance_80` (`attendance_pct < 80`, `against`) with its position, without tests, and `generate_tests` true; send it for release; approver1 activates it once its backtest is `done` | 201, 202, 200: the generated tests satisfy the gate | holdout |
| AC-46 | 2 | a policy saved with a rule on an own criterion, the criterion's document removed from the store | evaluate the version | the rule still runs: the definition is in the version | unit |
| AC-46a | 2 | the starter content saved with `gov.tax_transparency` switched off, then on again, both with `generate_tests` true | read the last version | its tests are those of the starter content, `untested` is empty | unit |
| AC-47 | 2 | viewer1 | post a criterion, committees, a rename, the examples | 403 each | holdout |
| AC-48 | 2 | policy workflow | any sequence of save, rename, delete, restore, release, activate, including a second version saved while the first waits | `VP4`: the active version is always listed and no waiting policy is hidden; `VP5`: no version is lost; VP1 to VP3 still hold | unit |
| AC-49 | 2 | a newer `House policy, draft` than the active version | post `House policy, draft` from the active version | 409 `A newer draft of the house policy exists` | holdout |
| AC-50 | 2 | `M1` frozen | put a value; put committees | 409 `Meeting is frozen` both times | holdout |
| AC-60 | 3 | SEC and model replaced by stand-ins, a company with ticker `TST` and one stored meeting | `POST /filings/load` `tst`, run the job | the log is `done`; DEF 14A and 10-K are stored, the 10-Q is listed; the meeting is evaluated | unit |
| AC-61 | 3 | F-meeting | `POST /filings/load` with `ZZZZ` | 404 `No annual meeting found for ZZZZ. No values are filled in.` | unit |
| AC-62 | 3 | AC-60, the model cannot be reached | run the job | step 4 `failed` with `The model could not be reached`; the figures are stored, the meeting is evaluated | unit |
| AC-62a | 3 | AC-62, the model is back | load again | step 4 `done`; steps 1 to 3 did not run again; the meeting was evaluated with the new facts | unit |
| AC-62b | 3 | the meeting is stored from our own votes and from a fund's filing | load by ticker | the log has the meeting id of our own copy | unit |
| AC-63 | 3 | a DEF 14A with tags for 2024 and 2025: CEO pay 10 and 12 million, company 150 and 180, peers 120 and 126 | read the figures | pay 12,000,000; return 2025 +20 %, peers +5 %; `pay_tsr_gap_pts` 0; three facts with `source` `sec_tag` | unit |
| AC-64 | 3 | the same with two CEOs in 2025 | read | pay of 2025 is null, no fact `ceo_total_pay` with source `sec_tag` | unit |
| AC-65 | 3 | a list of filings with an 8-K item 5.02, an 8-K item 9.01, a DEFA14A, all after the proxy statement, and an 8-K 5.02 after the meeting | `POST …/later-filings` | exactly the first 8-K and the DEFA14A | unit |
| AC-66 | 3 | AC-65, one marked as checked | fetch again | it is still checked, with who and when | unit |
| AC-66a | 3 | AC-65, SEC cannot be reached | fetch again | 502 `EDGAR could not be reached`; the stored list is unchanged | unit |
| AC-67 | 3 | F-facts, F-rules, Evaluated | `GET /meetings/M1/profile` | `key_figures.independence_pct` 45, `women_pct` 36, `ceo_pay` null; `record_date` null; `figures` null; `summary` has `45% of the board is independent` and no `null`, `None` or `NaN` | holdout |
| AC-67a | 3 | an evaluation with one unplaced finding of kind `next_election`; a later meeting of the company | read both profiles; evaluate the first again without the finding, read again | `unplaced` of the first and `kept` of the second have it; then both are empty | unit |
| AC-68 | 3 | the same | `GET /meetings/M1/memo` twice | the same text both times; `RECOMMENDATIONS TO VOTE AGAINST (3)` with items 1, 2 and 3; `STILL TO DECIDE (1)` with item 6 | holdout |
| AC-69 | 3 | the same | freeze `M1`, read the freeze | the entry of `M1-2` has `facts` with `mandates` 6, its quote and `document_sha256` equal to that of `D1`; `sha256` is that of the snapshot | holdout |
| AC-70 | 3 | a freeze stored before this spec | read it | its `sha256` is that of its snapshot (must not change) | unit |
| AC-71 | 3 | F-facts, F-rules, Evaluated; analyst1 rates `M1-1`, withdraws it, saves a policy | `GET /log` | newest first `POLICY`, `RATING_REMOVED`, `RATED`, each with `by` analyst1 | holdout |
| AC-72 | 3 | Evaluated, `M1-1` rated with another direction and a reason that starts with `=` | `GET /recommendations.csv` | the header of this spec; seven rows for `M1`; in the row of `M1-1` `Final` is the rating's direction and the reason starts with `'=` | holdout |
| AC-73 | 3 | filing workflow | any sequence of load, step failure, retry, finish | `F1`: a meeting has at most one running load; `F2`: a `done` load never runs again by itself; `F3`: a failed step never removes a stored value | unit |
| AC-74 | 3 | demo folder with `committees.json` and `figures.json` | `arp voting load-demo` twice | committees and figures of both meetings are stored once | unit |
| AC-80 | 4 | F-facts, F-rules, Evaluated | Journey: analyst1 opens `#/proxybeacon`, clicks the row of `Test Corp`, presses `Override` on item 3 (`Engine` `AGAINST`), picks `For`, `Judgement`, writes a reason, saves, reloads | item 3 has `Final` `FOR` and `Engine` `AGAINST`, also after the reload | holdout |
| AC-81 | 4 | AC-80 | press the undo button of item 3 | `Final` is `AGAINST` again | holdout |
| AC-82 | 4 | F-meeting, a committee quote from `D1` | Journey: open `M1`, `Committees`, enter `EHS Committee`, topic environment, chair `Anna Berg`, the quote, save, reload, open `Committees` | the committee stands there with its chair and quote | holdout |
| AC-83 | 4 | F-facts, F-rules, Evaluated | open `M1` | in this order: company name, `Board independence`, `Governance and financial summary from the filings`, `Ballot items and rules engine trace`; seven items | holdout |
| AC-84 | 4 | the same | open `#/proxybeacon?meeting=M1`, `#/proxybeacon/corrections`, `#/proxybeacon/ballots` | Research & Ballot of `M1`; the corrections in Audit Trail & Export; the Overview | holdout |
| AC-85 | 4 | the same | tick `Hide the recommendation until I have rated` | no `Engine` or `Final` badge, rule box or count of unrated items of `M1` is on the page (management's recommendation stays); after a rating they are there for that item | holdout |
| AC-86 | 4 | the same | open `Details` of item 2, press `Wrong` on a fact, give a reason, save | the correction stands under Audit Trail & Export, `Corrections` | holdout |
| AC-87 | 4 | viewer1 | open `M1` | no button `Decide`, `Override`, `Confirm`, `Right`, `Wrong` or `Mark as checked` | holdout |
| AC-88 | 4 | the Overview | `Paste text` with `75% independent, CEO pay $56.0 million, pay ratio 420:1` | `75%`, `$56.0m`, `420:1` and for non-audit fees `Not found`; nothing is stored | unit |
| AC-89 | 4 | a load that failed | open the Overview | its line shows the message and `Try again` | unit |
| AC-90 | 4 | the page of a meeting in dark and light, 1440 and 390 px | compare Overview, Research and Audit with the prototype | same order, wording and weight apart from the listed differences; no sideways scrolling of the page; no card inside a card; every word is English | evaluator |
| AC-91 | 4 | demo pack, Nucor | click `Page <n>` of a rule, then `Open in the filing` | the quote stands in place; then the right panel shows the filing with the quote marked and in view | evaluator |
| AC-92 | 4 | any screen of Proxy Desk | look for a way to cast or send a vote | there is none | evaluator |
| AC-93 | 4 | AC-80 | open Audit Trail & Export, `Download CSV` | the log has an entry `RATED` for `Test Corp`; the file has the seven items of `M1` | holdout |
| AC-94 | 4 | F-facts, F-rules, Evaluated | Journey: open `M1`, `Decide` on item 6 (`OPEN`), pick `Against`, `Judgement`, a reason, save, reload | item 6 has `Final` `AGAINST`; it stands under Audit Trail & Export, `Corrections`, with the reason | holdout |
| AC-95 | 4 | the same | `Confirm` on item 4, reload | item 4 has `Final` `FOR` and shows that a person confirmed it | holdout |
| AC-96 | 4 | EDGAR and model replaced by stand-ins (the running stack has none for EDGAR, so not `holdout`) | type a ticker, `Load`, let the job finish, reload | the line shows the running step, then the meeting stands in the table and opens | unit |
| AC-97 | 4 | a profile with an unchecked later filing | `Mark as checked` | the card loses its amber state and shows who and when; the request has `checked` true | unit |
| AC-100 | 5 | F-facts, F-rules, Evaluated, AC-39 | Journey: open the Voting Policy Engine, choose `Custom Policy`, `New rule`, start from scratch, name it, set `Meeting attendance` below 80, result `Recommend against`, every director, add it, `Save version`, reload | the rule stands there with `Own`; the card says one rule more; `POST /rules/check` of the saved content has `untested` empty | holdout |
| AC-101 | 5 | F-facts, F-rules, Evaluated, AC-39 | Journey: `New criterion`, name it, `Yes or no`, `Entered by an analyst`, `Add criterion`, enter `Yes` for `Test Corp`, reload | the criterion and its value stand under `Criteria` | holdout |
| AC-102 | 5 | F-facts, F-rules, Evaluated, AC-39, a committee for `environment` with chair `Anna Berg` on `M1` | edit `Environmental controversy: responsible person` with `M1` in the test and the severity at 4 | the right side shows the committee, `Anna Berg` and `AGAINST`; with `Committee not found` it shows `OPEN` | holdout |
| AC-103 | 5 | AC-39, `Strict Board` chosen | move the slider of `Board seats, non-executive` | the bar says `1 rule changed`; `Discard` sets the slider back and removes the bar | holdout |
| AC-104 | 5 | F-rules, the house policy chosen | switch a rule off, `Save version` | a policy `House policy, draft` is listed and chosen; the active version is unchanged | holdout |
| AC-105 | 5 | AC-39 | copy, rename and delete `Longer Auditor Tenure`, then `Undo` | `Longer Auditor Tenure (copy)` is listed; the new name is; after the delete it is not, after `Undo` it is | holdout |
| AC-106 | 5 | F-facts, F-rules, Evaluated, AC-39, `Strict Board` chosen | open Research & Ballot of `M1` | `Policy: Strict Board`; `Decide` is disabled; back on the house policy it is not | holdout |
| AC-107 | 5 | AC-39 | choose `Strict Board`, `Send for release`, confirm | the card says `Waiting for release`, and the review queue lists it | holdout |
| AC-108 | 5 | each of the 63 starter rules | open it in the editor and apply it unchanged | the stored rule is the same, key by key | unit |
| AC-109 | 5 | an unsaved change | leave the page, choose `Cancel` | the page stays with the change | unit |
| AC-110 | 5 | viewer1 | open the Voting Policy Engine | no switch, slider or button that changes something is active | holdout |
| AC-111 | 5 | the page in dark and light, 1440 and 390 px | compare cards, rules, editor, templates, criteria and the bar with the prototype | same order, wording and weight apart from the listed differences; no sideways scrolling; no card inside a card; every word is English | evaluator |
| AC-112 | 5 | a rule `own.x` as the only one of its position | delete it, `Undo` | the item is not open because of it; after `Undo` the policy is as before, position included | unit |
| AC-113 | 5 | F-facts, F-rules, Evaluated, AC-39 | Journey: `Custom Policy`, `New rule`, template `Pay criticism ignored`, add it, `Save version`, reload | the template showed `Data missing for` with the names of the criteria `M1` lacks; the rule stands there after the reload | holdout |
| AC-114 | 5 | the dialog `New criterion` | `Calculated`, two number criteria and `/`, add | `POST /criteria` gets `source` `calculated` with `a`, `op`, `b`; a calculated criterion is not offered as a part | unit |
| AC-115 | 5 | the fresh stack, active version 0 without rules | Journey: analyst1 opens the Voting Policy Engine, `Start from the draft rules`, `Save version`, reloads | first `The house policy has no rules yet`; after the reload `House policy, draft` is listed with 63 rules; `POST /rules/check` of its content has `untested` empty | holdout |
