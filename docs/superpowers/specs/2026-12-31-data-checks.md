# Data Checks: a Data Hub screen for the rules of the ontology

Status: Draft. The project coordinator chose on 2026-12-31 to go ahead with this text, including decision 6; tests and build may start. The owner has approved the prototype ("Ja, so bauen"), not yet this text: PR 1469 merges on the owner's own tap.
Slug: `data-checks`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency. ARP changes stored data only when a person saves.
Size: `M`, two slices, one PR each, in this order. Each PR says `Spec: data-checks` and has a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/DvGsQjFmmdZXMtXxnVU53N, approved by the owner on 2026-12-31 ("Ja, so bauen"). Where this
spec and the prototype differ, this spec wins; the differences are listed at the end.

## Summary

Since 31 December 2026 `arp ontology check` counts the stored rows that break one of six rules, for example a value without a
source. Only someone with a terminal sees the result. This spec adds the page **Data Checks** to the Data Hub for the people
who look after the data. It shows the six rules with their last result, lists what breaks each rule, and lets a person fix a
gap on the spot: add a missing number, set a missing sector, or accept the gap with a reason. ARP checks every night, after
every release and on request.

## Decisions

1. **Errors and gaps.** Rules of level `violation` are errors ("Must always hold"), rules of level `warning` are gaps ("Should
   be filled"). An error shows on the Overview until it is repaired. Neither stops a release.
2. **Only what counts today is checked.** The two fact rules check current values (`company_facts.valid_to` is empty). A
   corrected value closes the old row, and the old row must not stay an error forever. The two company rules leave out
   companies that were merged into another one, because nobody can open or fix them. A sector stored as `Unknown` or
   `Unclassified` (any case) is no sector, as in the Security Master. `arp ontology check`, the page and the exported SHACL rules all follow this.
3. **The last result is stored** in `app_documents`, together with the one before it. A page load does not check everything.
   The two gap rules are the exception: they take a few milliseconds, so the page counts them fresh and a fix shows at once.
4. **Fixes are recorded changes.** A number is added with the existing Security Master endpoint. A sector gets an endpoint of
   the same kind. Both appear under Changes and can be undone. An accepted gap is a note of its own, not a change to the company.
5. **Errors are not fixed or accepted on this page.** A wrong value is corrected where it came from, and the page links there.

6. **A person's decision is a source.** A current value with the status `approved` or `edited` and a stored decision
   (`company_facts.decision_id`) keeps `fact_has_source`, because ARP knows who decided it and when. Otherwise the correction of a
   value without a source would be the next error, and nobody could ever clear it.

## Non-goals

- New rules, or rules a person writes.
- Filling sectors automatically, for example from the industry codes of the SEC.
- Correcting a value, a field definition or a link on this page; accepting an error.
- Stopping a release because of an error, and sending messages about errors.
- A CSV export of the lists.

## Slice 1: check, stored result and endpoints

### Rules

`Rule` gets three texts for the page: `title`, `counted` (what is counted) and `why`.

| id | title | counted | why |
|---|---|---|---|
| `fact_has_source` | Every value names its source | values | A value without a document or a data source cannot be checked by anyone. A theme verdict that is still uncertain needs none: nothing was decided. A value a person approved or corrected needs none either: ARP knows who decided. |
| `fact_unit_plain` | Every unit is written plainly | values | A unit such as “in €m” was copied from a table heading and not read. ARP then calculates with 264.5 euros instead of 264.5 million. |
| `field_has_definition` | Every field has a definition | fields | Without a definition nobody can say what a value of this field means. |
| `link_ends_exist` | Both ends of every link exist | links | A link to a company, field or document that is not there leads nowhere. |
| `company_has_official_id` | Every company has an official number | companies | An ISIN, LEI, CIK or ticker says without doubt which company is meant. Without one, holdings and filings can only be matched by name. |
| `company_has_sector` | Every company has a sector | companies | Sector shares in Portfolios leave the company out, and it is compared with no peers. |

Decision 2 is a third part of a rule, `skip`: attributes of the kind. A row that has one of them is not checked and not
counted. Fact rules skip `valid_to`. Company rules skip `merged_into`, a new column of the `Company` storage query: the id of
the company that took this one over, found as `not_merged_away()` in `arp/db/company_merge.py` finds it (the identifier holds the id in upper
case), and empty when that is the company itself. The `sector` column of that query is empty for `Unknown` and `Unclassified`
in any case. Decision 6 is a new column `decided` of the `Fact` query and a fourth entry in `needs` of `fact_has_source`. In `rules.ttl` a node with a skipped attribute conforms.
The attributes of `Company` and `Fact` in `GET /api/semantic/ontology` do not change. The number of rows checked, `of`, is new in the result
of a rule. For `link_ends_exist` it is the number of relation rows of the entries the rule reads. The output of
`arp ontology check` keeps its form.

On the data pack of 31 December 2026 the check then gives 0, 0, 0, 0, 11 and 1,010, and takes about 3 seconds.

### Running a check

- Job kind `data_check` in `arp worker run`: one attempt, timeout 15 minutes. It runs the six rules in one read-only
  transaction, then stores the result: `at` (UTC, when the check ended), `took_s`, and per rule `count` and `of`. The result stored so
  far becomes the previous one. Accepted gaps are not in `count`.
- While it runs, the job keeps the number of the rule it is at (1 to 6) in the same namespace of `app_documents`.
- At most one check is queued or running. Asking for another one meanwhile starts none and is no error.
  Looking for an active job and adding one happen under a Postgres advisory lock that is held until the job row is committed, so two requests at
  the same moment start one check.
- A check that fails or loses its worker leaves the stored results as they are.
- Three things start a check: `POST /api/data-hub/checks`; a release, once the job that writes it has put the state in use; and
  the worker's clock. The clock looks every 15 minutes and starts a check when no `data_check` job was created since the last
  01:00 UTC. So a night the worker missed is caught up, and the first start of the worker brings the first result.

### Endpoints

All under `/api/data-hub`, for `holdings_reader` like the rest of the Data Hub. Those that write or start something also need the role `analyst`. The one
exception is the sector endpoint: like adding an identifier it needs `analyst` only.

| Endpoint | Does |
|---|---|
| `GET /checks` | The state of the page, below |
| `POST /checks` | Starts a check, 202, answers like `GET /checks` |
| `GET /checks/{rule_id}` | What breaks the rule now, below. Unknown rule: 404 |
| `POST /checks/{rule_id}/accept` `{key, reason}` | Accepts a gap, 201, answers with its entry |
| `POST /checks/{rule_id}/reopen` `{key}` | Takes an acceptance back, 204. Not accepted: 404 `This gap is not accepted.` |
| `GET /checks/model/{file}` | `ontology.ttl`, `mapping.ttl` or `rules.ttl` as `text/turtle`, download name `arp-<file>`. Other names: 404. Without the `rdf` extra: 503 with the message of `arp ontology export` |
| `POST /master/companies/{company_id}/sector` `{sector}` | Sets the sector, 201, answers with the change, like the other writes of the Security Master |

`GET /checks` answers:

- `checking`: null, or `{rule}`: 0 while the job is queued, else 1 to 6.
- `failed`: true when the newest `data_check` job ended without a result.
- `last`: null before the first result, else `{at, took_s}`.
- `errors`: the sum of `count` over the error rules, 0 before the first result.
- `rules`: the six in the table's order, each `{id, title, counted, why, level, of, count, before}` with `level` `error` or
  `gap`. `of` and `count` of an error rule come from the last result; those of a gap rule are counted now, without the accepted
  ones. `before` is `count` in the result before the last one. Before the first result `of` and `count` of the error rules
  are null; `before` is null until there are two results.
- `model`: `{kinds, relations, rules}`: how many entity kinds and relation kinds `ontology.ttl` describes, and 6.

`GET /checks/{rule_id}` answers `{rule, total, hits, accepted}`. `rule` is the entry above, with `of` and `count` counted now.
`hits` are at most 5,000, `total` says how many there are. `accepted` are the accepted gaps the rule would still list; a
company that has its number by now is in neither. `key` is the row's key as in the examples of `arp ontology check`. A hit:

- Company rules: `key`, `name`, `country`, `number` (the first current ISIN, LEI, CIK or ticker, in this order), `held_in` (names of the
  portfolios and indices whose snapshot in use holds the company, by name), `known_from`: `{kind: "document", title}` for the newest
  document linked to the company (by `published_at`, those without one last, then by `first_seen_at`), else `{kind: "theme_run"}` when it has a current value in a `theme:` field, else null. By name, case ignored.
- Fact rules: `key`, `name` (the company), `company_id`, `field` (the name of the field), `period_end`, `value` as text (for a
  theme field the verdict), `unit`, `status` (of the fact), `run_id`, `run_type`, and the first citation as `document`, `page`, `quote`, or null each. By company name,
  field, newest period first.
- `field_has_definition`: `key`. `link_ends_exist`: `key`, `relation`, `from`, `to`. By key.
- An accepted entry also has `reason`, `by` (name) and `at`.

Accepting: only for gap rules, else 422 `Only gaps can be accepted.`; a blank reason is 422 `Give a reason.`; more than 500
characters is 422; a `key` the rule does not list now is 404 `This is not an open gap.` Accepted gaps are kept in
`app_documents`, one document per rule and key.

Setting a sector: one of the 11 GICS sectors by its English name, else 422 `Not a known sector.` The change is titled `Set the
sector of <company> to <sector>`, kind `sector`. A company that has a sector may get another one. An unknown company is 404, the id
of a merged one sets the sector of the company it went into.

## Slice 2: the screen

The page follows the prototype in layout, wording and behaviour, in Marine dark and Schneeweiß light. The parts:

- **Left pane:** `Data Checks` (`#/checks`) between Security Master and Release, also in the workspace's list of screens. The number behind it is
  `errors`; none at 0.
- **`#/checks`:** heading line (`No errors`, or `<n> entries break a rule`, `1 entry breaks a rule`; before the first result `Not checked yet`; while
  a check runs `Checking the data`) with `Checked on <date, time>, in <n> seconds. ARP checks every night and after every
  release.` Buttons `Download model` (a menu with the three files) and `Check now`. Two tables, `Must always hold` and `Should be
  filled`, with the columns Rule, Checked, Result, Since the last check and `Look`.
- **Result:** `Kept`, `<n> break it` / `1 breaks it` for an error, `<n> miss it` / `1 misses it` for a gap, `Not checked yet` for null. While a check runs, the
  row of the rule it is at says `Checking`, later rows say `Waiting`; earlier rows and the other parts stay. A rule at 0 has no `Look` button and no link, unless something is
  accepted.
- **Since the last check:** `count` against `before`: `No change`, `<n> fewer`, `<n> more`; `First check` when `before` is null.
- **While a check runs** the page asks again every second, and `Check now` is off. When a check failed: `The last check did not
  finish. The results below are from the one before.`
- **`#/checks/<rule id>`:** `<count> of <of> <counted> break this rule` or `miss it`, the `why`, a search, and the list. Company rules have the
  choice `Open <n>` / `Accepted <n>` and a menu `Held in` with `All`, each portfolio with its number, and `Not held`.
  Columns: Company, Country, Number (sector rule) or Known from (number rule), Held in, and Reason under Accepted; for values Company, Field, Period,
  Value (with unit), Status; for fields Field; for links Link, From, To. A list longer than 5,000 says `The first 5,000 of <total> are shown.` The list scrolls
  inside the page.
- **Right panel** for a row: its facts, `What it means`, and
  - number rule: kind (LEI, ISIN, CIK, Ticker), number, `Save`. The server's refusal shows in the form, for example `This ISIN
    belongs to SUNGROW POWER SUPPLY LTD A.`;
  - sector rule: a menu of the 11 sectors, `Save`;
  - both: `Accept with a reason`, `Open in Security Master`; for an accepted one `Take back`;
  - a value: the quote with its document and page when there is one, and one link: `Open in the theme run` (`#/theme/<run id>`) for run type `theme`,
    `Correct in Review` (`#/argus/review/<run id>`) for `extraction`, else `Open company page`.
- After `Save` or `Accept` the row leaves the list, the next one opens, and a message with `Undo` shows for 5 seconds. `Undo`
  undoes the change, or takes the acceptance back.
- **Overview:** with `errors` above 0 the first row of Open points is `<n> entries break a rule`, from `Data Checks`, `To decide`, with the
  button `Look` to `#/checks`. It is in the numbers of `All` and `To decide` and behind `Overview` in the left pane. It cannot be
  accepted there. Where the page would say `All data is current`, the heading is `<n> entries break a rule` instead, with the text `The data in use
  stays as it is.` and the table Open points below. With a new or waiting state, or with other points, heading and steps stay as they are without
  the row, because an error does not hold up a release.
- Without the role `analyst` a person reads everything and sees no `Check now`, form or `Take back`. Without holdings access the page
  says `Needs holdings access.`

## Differences from the prototype

- `Held in` is a menu of all portfolios instead of three fixed groups, so it works with every company's portfolios.
- The panel does not guess a second entry of the same company. The names of the 11 companies give no safe match; instead the
  form names the company a typed number belongs to.
- `Checked` counts current values only: about 464,000 instead of 474,121 (decision 2).
- The Overview says `entries`, because a field or link can break a rule too.

## Acceptance

"DB" is a database migrated to head, with the rows a migration seeds deleted. `C1` = a company with sector `Energy` and a
current `LEI`; `C2` = a company with neither; `C3` = a company with neither, merged into `C1` (`C1` has the current identifier
`MERGED_INTO` whose value is the id of `C3` in upper case, as a merge writes it). API rows call the endpoints as a user with the roles `analyst` and `holdings_reader` and let the queued job run to its end where they say "check". Paths
leave out `/api/data-hub`. The `holdout` rows of slice 2 run in the browser on `e2e_stack.sh up` with its worker and add their own
companies and facts. `n` is `errors` of `GET /checks` at that moment. "The data pack" is the demo pack of `arp-demo-data` of 31 December
2026, loaded as the `verify` skill says.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | DB with a released field and one fact of `C1` in it without source and citation, whose `valid_to` is set | `arp ontology check` | the line `ok fact_has_source` | holdout |
| AC-2 | 1 | as AC-1, but `valid_to` is empty | `arp ontology check` | the line `violation fact_has_source: 1 (<id>)` | holdout |
| AC-3 | 1 | DB with a released field and one fact of `C1` with a data source and unit `in €m`, whose `valid_to` is set | `arp ontology check` | the line `ok fact_unit_plain` | holdout |
| AC-4 | 1 | `C1`, `C2`, `C3` | `arp ontology check` | the lines `warning company_has_official_id: 1 (<id of C2>)` and `warning company_has_sector: 1 (<id of C2>)` | holdout |
| AC-5 | 1 | `C1` and `C2`, `C2` with the sector `unknown`; then with `Unclassified` | `arp ontology check`, each time | the line `warning company_has_sector: 1 (<id of C2>)` | holdout |
| AC-6 | 1 | the exported `rules.ttl`; a graph with one `Fact` that has `valid_to` and no source, and one `Company` that has `merged_into` and nothing else | validate with `pyshacl` | conforms | holdout |
| AC-7 | 1 | DB, no check yet | `GET /checks` | 200; `last` null, `checking` null, `failed` false, `errors` 0; six rules in the order of the table with its titles; levels four times `error`, twice `gap` | holdout |
| AC-8 | 1 | as AC-7 | same | `of` and `count` of the four error rules and `before` of all six are null | holdout |
| AC-9 | 1 | the fact of AC-2, `C1`, `C2`, `C3` | `POST /checks`, check, `GET /checks` | POST is 202; `last` is set, `errors` 1; `fact_has_source` has `count` 1 and `of` 1 | holdout |
| AC-10 | 1 | AC-9 | same | both company rules have `count` 1 and `of` 2 | holdout |
| AC-11 | 1 | AC-9, then the fact gets a `valid_to` | check, `GET /checks` | `fact_has_source` has `count` 0, `before` 1; `errors` 0 | holdout |
| AC-12 | 1 | AC-9, then `C2` gets the sector `Energy` through the endpoint | `GET /checks` without a new check | `company_has_sector` has `count` 0 | holdout |
| AC-13 | 1 | a queued `data_check` job and no worker | `POST /checks` twice | both 202, `checking` is `{"rule": 0}`, one job of kind `data_check` in `jobs` | holdout |
| AC-14 | 1 | `DC1: at most one data_check job is queued or running` (new model `test_data_checks.py` in `backend/tests/state_models/`) | any sequence of `POST /checks`, releases, clock turns, finished, failed and lost jobs, also two requests at once | the rule holds after each | unit |
| AC-15 | 1 | a stored result, then a check whose job fails | `GET /checks` | `failed` true, `last` as before | unit |
| AC-16 | 1 | a stored result and a new state ready to release | release it, let the jobs run | a second result is stored; the state is `in_use` | unit |
| AC-17 | 1 | the last `data_check` job created before the last 01:00 UTC; then one created after it | a turn of the clock, each time | one new job; then none | unit |
| AC-18 | 1 | no `data_check` job | a turn of the clock | one new job | unit |
| AC-19 | 1 | `C2`, held by portfolio `P1` in its newest snapshot | `GET /checks/company_has_sector` | `total` 1; the hit has `key` = id of `C2`, its `name`, `held_in` `["<name of P1>"]`, `number` null, `known_from` null | holdout |
| AC-20 | 1 | `C2` with two linked documents: `Report 2025` published 2026-03-01 and `Report 2024` published 2025-03-01, stored later | `GET /checks/company_has_official_id` | `known_from` is `{"kind": "document", "title": "Report 2025"}` | holdout |
| AC-21 | 1 | the fact of AC-2 with period end 2025-12-31 and value 5 | `GET /checks/fact_has_source` | the hit has the names of company and field, `period_end` `2025-12-31`, `value` `5`, `document` null | holdout |
| AC-22 | 1 | no such rule | `GET /checks/nothing` | 404 | holdout |
| AC-23 | 1 | `C2` | `POST /checks/company_has_official_id/accept` with its id and `Private company` | 201; then `hits` is empty, `accepted` has one entry with `reason` `Private company` and the caller's name in `by` | holdout |
| AC-24 | 1 | AC-23 | `GET /checks` | `company_has_official_id` has `count` 0, `company_has_sector` has `count` 1 | holdout |
| AC-25 | 1 | AC-23 | `POST …/reopen` twice | 204, then `C2` is in `hits` again; the second time 404 `This gap is not accepted.` | holdout |
| AC-26 | 1 | AC-23, then `C2` gets a valid LEI | `GET /checks/company_has_official_id` | `hits` and `accepted` are empty | holdout |
| AC-27 | 1 | the fact of AC-2 | accept it under `fact_has_source` with a reason | 422 `Only gaps can be accepted.` | holdout |
| AC-28 | 1 | `C2` | accept it with the reason `  ` | 422 `Give a reason.` | holdout |
| AC-29 | 1 | `C1` | accept it under `company_has_sector` | 404 `This is not an open gap.` | holdout |
| AC-30 | 1 | `C2` | `POST /master/companies/<id>/sector` `{"sector": "Utilities"}` | 201; `companies.sector` is `Utilities`; `GET /changes` lists `Set the sector of <name> to Utilities` with `can_undo` true | holdout |
| AC-31 | 1 | AC-30 | `POST /changes/<id>/undo` | the sector of `C2` is empty again | holdout |
| AC-32 | 1 | `C2` | the same endpoint with `Cars` | 422 `Not a known sector.`; nothing changed | holdout |
| AC-33 | 1 | the `rdf` extra installed | `GET /checks/model/rules.ttl` | 200, `text/turtle`, file name `arp-rules.ttl`, the same bytes as `arp ontology export` writes | holdout |
| AC-34 | 1 | `rdflib` cannot be imported | same | 503 with `ontology export needs the rdf extra: pip install "arp[rdf]"` | unit |
| AC-35 | 1 | a user with `holdings_reader` and without `analyst` | `GET /checks`; then `POST /checks`, accept, reopen, sector | 200; then 403 each | holdout |
| AC-36 | 1 | a user without `holdings_reader` | `GET /checks` | 403 | holdout |
| AC-37 | 1 | DB with the rows of AC-9 | a check | apart from `app_documents` and `jobs`, the rows of all tables are the same before and after | holdout |
| AC-38 | 1 | the app | `GET /api/semantic/ontology` | the same answer as on `main` before slice 1 (regression) | holdout |
| AC-39 | 2 | journey: a new company with a ticker and no sector, `#/dataHub` | open `Data Checks`, `Check now`, wait, `Look` at `Every company has a sector`, search the company, open it, choose `Utilities`, `Save`, reload | it is not under Open; its page in the Security Master shows `Utilities` | holdout |
| AC-40 | 2 | journey: a second such company, on the page of the sector rule | open it, `Accept with a reason`, give one, `Accept`, reload, choose `Accepted`, open it, `Take back`, reload | after the first reload it is under Accepted with the reason, after the second under Open | holdout |
| AC-41 | 2 | a third such company | set its sector, press `Undo` in the message, reload | it is under Open | holdout |
| AC-42 | 2 | a current fact without a source is added, then a check has run | open `#/dataHub` | the first row of Open points is `<n> entries break a rule` (`1 entry breaks a rule` for 1), from `Data Checks`; `Look` leads to `#/checks` | holdout |
| AC-43 | 2 | AC-42 | look at the left pane | `Data Checks` stands between `Security Master` and `Release` with the number `n` | holdout |
| AC-44 | 2 | AC-42, an otherwise releasable new state | release it | it is released; no refusal | holdout |
| AC-45 | 2 | a company without a number, on the number rule | save an ISIN another company has | the form shows `This ISIN belongs to <name>.`; the company stays under Open | evaluator |
| AC-46 | 2 | the data pack | `#/checks` after a check | `No errors`; four times `Kept`, then `11 miss it` and `1,010 miss it` | evaluator |
| AC-47 | 2 | a check that is running | look at `#/checks` | `Checking the data`, one row `Checking`, later rows `Waiting`, `Check now` off; the results come without a reload | evaluator |
| AC-48 | 2 | a reader without `analyst` | open both pages and a row | no `Check now`, no form, no `Take back` | evaluator |
| AC-49 | 2 | widths 1440 and 390 px, dark and light | both pages with an open panel | nothing overlaps, nothing scrolls sideways, the list scrolls inside the page; the look is that of the prototype | evaluator |
| AC-50 | 2 | the sector rule on the data pack | choose a portfolio under `Held in`, then `Not held` | only companies with that portfolio, then only companies with `Not held`; each number in the menu equals the rows shown | evaluator |
| AC-51 | 2 | no result yet | open `#/checks` | heading `Not checked yet`; the four error rules say `Not checked yet` | unit |
| AC-52 | 1 | the fact of AC-2 with status `edited` and a stored decision; then the same with status `auto_accepted` and no decision | `arp ontology check`, each time | `ok fact_has_source`; then `violation fact_has_source: 1 (<id>)` | holdout |
| AC-53 | 1 | `DC2: a check that failed, timed out or lost its worker never changes the stored results` (same model) | any sequence as in AC-14 | the rule holds after each | unit |
| AC-54 | 1 | `C1` without a sector, `C3` | set the sector of `C3` to `Energy` | 201; `C1` has the sector `Energy`, `C3` none | holdout |
| AC-55 | 1 | a random id | set its sector | 404 | holdout |
| AC-56 | 1 | `C2` | accept it with a reason of 501 characters | 422 | holdout |
| AC-57 | 1 | `C2` without a document, with a current fact in the field `theme:a` | `GET /checks/company_has_official_id` | `known_from` is `{"kind": "theme_run"}` | holdout |
| AC-58 | 1 | the cut set to 2 and three companies without a sector | `GET /checks/company_has_sector` | `total` 3, two `hits` | unit |
| AC-59 | 1 | a user with `analyst` and without `holdings_reader`, `C2` | set its sector | 201 | holdout |
| AC-60 | 2 | journey: AC-42, the fact comes from no run | on `#/checks` press `Look` at `Every value names its source`, search the company, open the row | the panel shows field, period and value, and `Open company page` leads to `#/companies/<id>` | holdout |
| AC-61 | 2 | journey: a new company whose only number is ended, on the number rule | open it, choose `Ticker`, type a free one, `Save`, reload | it is not under Open; its page in the Security Master shows the ticker | holdout |
| AC-62 | 2 | `#/checks` | `Download model`, each of the three entries | three files `arp-ontology.ttl`, `arp-mapping.ttl`, `arp-rules.ttl`, none empty | evaluator |
| AC-63 | 2 | `count` 3 and `before` null, 3, 5, 2 | show the rule | `First check`, `No change`, `2 fewer`, `1 more` | unit |
| AC-64 | 2 | `failed` true | open `#/checks` | `The last check did not finish. The results below are from the one before.` | unit |
| AC-65 | 2 | values of runs of type `theme` and `extraction` | open each in the panel | links to `#/theme/<run id>` and `#/argus/review/<run id>` | unit |
| AC-66 | 2 | no open point, no new state, `errors` 2 | open `#/dataHub` | heading `2 entries break a rule`, and Open points with that row | unit |

Must not change: the form of the output of `arp ontology check` and its rows AC-13 to AC-20, AC-32 to AC-34 and AC-39 in
`ontology-three-layers`; the API of the ontology (AC-38); stored data during a check (AC-37); what stops a release (AC-44).
