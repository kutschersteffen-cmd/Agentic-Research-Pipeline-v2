# Controversial activities: the statement comes from a formula

Status: approved by Steffen on 2027-01-01 (decision card, PR 1589). He asked on 2027-01-01 how the formula core reaches the controversial activities and approved the prototype the same day (decision card "Ja, alles so"). He had asked earlier that day for statements such as "none found" with a trail that shows nothing was found.
Slug: `activity-verdict-formula`
Risk: `risk:normal` for both slices. No migration, no model call, no new collection of evidence.

Built after `2027-01-01-rule-core.md` ("the core spec") and `2027-01-01-formula-specialist.md` ("the specialist spec"). Builds on `2026-12-29-non-involvement-verdict.md` ("the verdict spec") and `2026-12-30-involvement-evidence-map.md` ("the map spec").

Today `verdict_of` in `backend/arp/domains/argus/involvement/verdict.py` decides in a fixed order. Analysts can change limits and switches, not the order. `limited` mixes two things: a sign that somebody must check, and a search that was not complete.
After this change ARP counts facts from the stored evidence, one visible formula turns them into one of seven statements, and every statement shows the facts behind it.

## Goals

1. The rule for the statement can be read and changed without a developer.
2. Every statement is clear about what ARP knows: seven statements in place of five.
3. `None found` needs a complete search: no page without text, no document left out.
4. Each activity has its own limit with a source.
5. What people confirmed stays as it is.

## Non-goals

- A change to how evidence is collected, to the model steps, the search words or the definitions.
- Limits in a reference table, as the prototype showed. The limits stand with the rules of the activities: a row missing in a table would hide an involvement.
- A draft on the server for the rule. As today, a saved version counts at once, after a preview.
- Different formulas per activity or per company.
- A measured error rate for `none found`. It needs checked cases and is work of its own.

## The seven statements

| Name in the API | Shown as | Means | Colour |
|---|---|---|---|
| `involved` | `Involved` | the evidence shows a sale above the limit, or a sale without a figure | red |
| `below_limit` | `Below the limit` | there is a sale, and its share is not above the limit | grey |
| `sign_to_check` | `Sign to check` | at least one piece of evidence is open | amber |
| `denied_by_company` | `Denied by the company` | the company says so in a document that counts | green |
| `none_found` | `None found` | every condition of a complete search is met | green |
| `not_sufficiently_checked` | `Not sufficiently checked` | a condition is not met or a fact is missing | grey |
| `not_checked` | `Not checked` | no evidence was collected | grey |

## The facts

ARP counts them from the stored evidence and the activity's rules each time a statement is read. Rejected items do not count.

| Name in the formula | Kind | Is |
|---|---|---|
| `Evidence collected` | yes/no | no where today's verdict is `no_statement`; yes otherwise |
| `Sale without a figure` | yes/no | there is a `for` item without a share |
| `Revenue share` | number, % | the largest share of the `for` items, the upper bound where there are two; missing without one |
| `Limit` | number, % | the activity's limit |
| `Signs to check` | number | `open` items |
| `Denial accepted` | yes/no | today's `denial()`, with its two settings |
| `Search complete` | yes/no | the activity's search record is complete, or the rules do not require it |
| `Documents not searched` | number | documents of the company that were not searched, or whose language the search words do not fit or is not known, such as one without any text; missing in evidence without a list of documents |
| `Unreadable pages` | number | pages without text in the searched documents; a document without pages, such as a web page, counts 0; missing in the same case |
| `Unexplained revenue` | number, % | today's `unexplained_pct` |
| `Unexplained revenue allowed` | number, % | the setting `max_unexplained_pct` |
| `Segments with room` | number | texts about a segment, and the company profile if the rules use it, whose fit is not `unlikely` or `denied`, or whose confidence is under the minimum; missing when there is no text to judge |
| `Evidence out of date` | yes/no | the definition or search words changed since, or a dropped correction for this activity said `stated` or `possible` |

## The formula

The rules of a version get `formula`, and each activity gets `limit_pct` (0 to 100) and `limit_source` (1 to 300 characters). The formula gives a text; only the seven names as shown can be typed results, in any capitals. It reads the thirteen facts and `Activity`, the activity's name. Allowed are `if`, `at_least`, `min`, `max`, `contains`, `found`, `about`, `abs`, `sum_found`; others give `<function> cannot be used here.` An unknown name: `There is no fact “<name>”.` Another typed result: `“<text>” is not a statement.` A result that is not typed, a number or yes/no: `The formula must give one of the seven statements.`

The standard formula:

```
if([Evidence collected] = no, "not checked",
if([Sale without a figure] = yes, "involved",
if(found([Revenue share]) and [Revenue share] > [Limit], "involved",
if([Signs to check] > 0, "sign to check",
if(found([Revenue share]), "below the limit",
if([Evidence out of date] = yes, "not sufficiently checked",
if([Denial accepted] = yes, "denied by the company",
if([Search complete] = yes and [Documents not searched] = 0 and [Unreadable pages] = 0
   and [Unexplained revenue] <= [Unexplained revenue allowed] and [Segments with room] = 0, "none found",
"not sufficiently checked"))))))))
```

- A formula that is undecided gives `not_sufficiently_checked`, never `none_found`, `denied_by_company` or `below_limit`.
- **Guard.** A wrong formula cannot hide an involvement. Whatever it says: without collected evidence the statement is `not_checked`; with a `for` item without a share, or with one above the limit in the core's comparison, it is `involved`; else with an `open` item it is `involved` or `sign_to_check`. Where the guard changes the formula's result, the trail says `ARP does not follow the formula here: the evidence shows a sale above the limit.`, `… there is an open sign.` or `… no evidence was collected.`
- `reasons` are sentences about the facts, whatever way the formula took. For `sign_to_check`: today's sentence on open items, then `Revenue share 0.7 %, limit 5 %.` if there is a share. For `below_limit`: the same sentence on the share. For `not_sufficiently_checked`: today's sentences, and between those on the texts and on the search the new ones `Documents not searched or in a language the search words do not fit: <n>.`, `Pages without readable text: <n>.` and, without a list, `It is not known which documents were searched. Collect the evidence again.` For the others none. When no sentence applies to `not_sufficiently_checked`, the reason is the core's if the formula is undecided, else `The formula asks for more than the settings. See the worked formula.`
- `confidence` stays, for `none_found`, worked out as today.

**Settings.** `involved_above_pct` gives way to the limits per activity. All other settings stay, since they decide the facts.

**Versions of today** have no formula. They are read with the standard formula and with `involved_above_pct` as every activity's limit, source `Rules version <n>`. Nothing stored is changed. The bundled version 1 gives the limit 0 %, source `Standard rules`.

**Confirmations of today** keep their stored word and are shown as they were: `involved`, `limited`, `not_involved_stated`, `not_involved_derived`, `no_statement`.
`changed_since_confirmed` is false for the pairs involved and `involved`; stated and `denied_by_company`; derived and `none_found`; limited and `sign_to_check`, `below_limit` or `not_sufficiently_checked`; no statement and `not_checked`. A new confirmation stores the new word.
A confirmed "Not involved, derived" becomes `Changed since confirmed` where a page has no text, a document was not searched or its language does not fit, or the evidence is from before ARP stored the list of documents. Collecting again fills the list. That is intended; nobody's confirmation is removed.

**API.** `verdict` in `GET …/involvement`, `…/confirm` and the preview takes the seven names; a confirmation of today is answered with its old name. Each activity gets `facts: [{name, value, unit}]`, missing ones with `value` null, and `worked`, the worked formula of the core spec. `GET` and `PUT /api/involvement/rules` have `formula` and per activity `limit_pct` and `limit_source`, all required in `PUT`, and no longer `involved_above_pct`. 422: a wrong formula with its message; `A limit must be between 0 and 100.`; `A limit needs a source.`
`POST /preview` answers `before` and `after` with the seven counts and `changes: [{company, activity, before, after}]`, at most 200, newest year of every company, and `changed`, the number of all changes.

## On the screen

- **Company page, Ledger, `Controversial activities`**: the seven statements replace the five in the headline, the bar, the map, the list, the trail and the Excel file. The headline counts `denied_by_company` and `none_found` separately and no longer adds them up: `<company>: <n> involved, <n> below the limit, …`, without the zeros.
- Below the headline, bar and rows follow the order of the statements above. The texts of each:

  | Statement | Bar | Square on the phone | Sentence of the trail |
  |---|---|---|---|
  | `involved` | `involved` | red | as today |
  | `below_limit` | `below the limit` | grey, `<` | `The report shows sales, but not above the limit of <limit> %.` |
  | `sign_to_check` | `to check` | amber, `?` | `There is a sign that a person must check.` |
  | `denied_by_company` | `denied` | green | as today for "stated" |
  | `none_found` | `none found` | green, a tick | as today for "derived" |
  | `not_sufficiently_checked` | `not sufficiently checked` | grey, `…` | `Nothing shows that <company> does this, but the check is not complete.` |
  | `not_checked` | `not checked` | dashed | as today for "no statement" |

- Step 5 of the trail keeps its title and gains the worked formula and the facts. Its `reasons` and step 3 stay as they are.
- The Excel file uses the words of "Shown as".
- **`Rule for the statement`**, page `#/companies/rules/activities`, in place of the window `Rules`. It has the formula with its editor and the sentence of the core spec, the limits per activity with their source, the settings that stay, the texts per activity, and the preview with the changes. `Release` saves the next version after a question that names the number of changed statements. Leaving with changes asks first.
- `Ask the specialist` stands there as in the other editors, through `POST /api/involvement/rules/specialist`, role `analyst`, body and answer of the specialist spec, with the facts of the newest evidence of each company.
- `GET /api/rules` of the specialist spec also lists the rule: kind `statement`, label `Statement`, name `Statement on controversial activities`, `belongs_to` `Controversial activities`, `visible_in` `Company page, Ledger`, `state` `Released, version <n>`, `href` its page.

## Slices

| Slice | PR content | Rows |
|---|---|---|
| 1 | facts, formula, guard, old versions and confirmations, API, the seven statements on the company page and in the Excel file, demo and golden evidence | AC-1 to AC-21e |
| 2 | the page for the rule | AC-22 to AC-30 |

Until slice 2 is built the window `Rules` stays; it saves the newest version's formula and limits unchanged and no longer offers the limit of involvement.
`arp involvement seed-demo` and the golden set's evidence get one searched document in English with fitting words and no page without text. In `golden.py` an involved pair fails on `none_found`, `denied_by_company` and `below_limit`, and the two lines of output count `denied_by_company` and `none_found`.

## Supersedes

The words of the five verdicts in the verdict spec and the map spec. Rows that pin one of them keep their case and get the new word by the table of pairs above; for `limited` the row's case decides between `sign_to_check`, `below_limit` and `not_sufficiently_checked`. Evidence in rows that expect "derived" (those built on verdict spec AC-28) gets one searched document with fitting words and no page without text.
Changed in content are: verdict spec AC-23 and AC-24 (limit per activity), AC-56 (V4, now AC-17), AC-58 to AC-60 (words of the golden run), AC-88 (slice 2 removes the window); map spec AC-3, AC-4, AC-8, AC-9, AC-10 (headline and bar), AC-22, AC-25 (words of the Excel file) and AC-34 (squares). Slice 2 moves the clicks of verdict spec AC-64 and AC-65 to the page. The PR of each slice lists every test it changes.

## Acceptance

Unless a row says otherwise: the app as `backend/scripts/e2e_stack.sh up` starts it, role `approver` without sign-in, 1440 × 960.
`E` is evidence of one company for 2025 with one activity, limit 0 %: all texts `unlikely` with confidence `high`, unexplained revenue 0.4 %, search complete, 2 documents that were searched with fitting words and have no page without text, no items. "Read" is the activity's entry in `GET …/involvement` or, in `unit` rows, the function behind it. Rules are version 1 unless the row names another formula.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | `E` | read | `none_found`, `confidence` `high`, no reasons | unit |
| AC-2 | 1 | `E` with one document that has 2 pages without text | read | `not_sufficiently_checked`, reasons `Pages without readable text: 2.` | unit |
| AC-2b | 1 | `E` with one document without pages, but with a known language | read | `none_found` | unit |
| AC-3 | 1 | `E` with a third document that was not searched; then with a third one whose language is not known | read | both `not_sufficiently_checked`, reasons `Documents not searched or in a language the search words do not fit: 1.` | unit |
| AC-4 | 1 | `E` without a list of documents | read | `not_sufficiently_checked`, reasons `It is not known which documents were searched. Collect the evidence again.`; the facts `Unreadable pages` and `Documents not searched` have `value` null | unit |
| AC-5 | 1 | `E` with unexplained revenue 5.1 % | read | `not_sufficiently_checked`, reasons contain `Unexplained revenue 5.1 %, limit 1 %.` | unit |
| AC-6 | 1 | `E` with one `open` item | read | `sign_to_check`, reasons `Open evidence items: 1.` | unit |
| AC-7 | 1 | `E` with a `for` item of 0.7 % | read with the limit 0; with the limit 5 | `involved`; `below_limit`, reasons `Revenue share 0.7 %, limit 5 %.` | unit |
| AC-8 | 1 | `E` with a `for` item of 0.7 %, an `open` item and the limit 5 | read | `sign_to_check`, reasons `Open evidence items: 1.` and `Revenue share 0.7 %, limit 5 %.` | unit |
| AC-9 | 1 | `E` with a `for` item without a share and the limit 5 | read | `involved` | unit |
| AC-10 | 1 | `E` with an `against` item of the year and all fits `unclear` | read | `denied_by_company` | unit |
| AC-11 | 1 | AC-10 after the definition of the activity changed | read | `not_sufficiently_checked`, `evidence_outdated` true | unit |
| AC-12 | 1 | no evidence | read | `not_checked` for every activity | holdout |
| AC-13 | 1 | the formula `"none found"` and `E` with a `for` item of 0.7 %; with an `open` item only; no evidence | read | `involved`; `sign_to_check`; `not_checked` | unit |
| AC-14 | 1 | none | `PUT` rules with the formulas `[Nope] > 1`; `"perhaps"`; `[Limit] > 1`; `year([Limit])`; with `limit_pct` 101; with an empty `limit_source` | 422 each: `There is no fact “Nope”.`; `“perhaps” is not a statement.`; `The formula must give one of the seven statements.`; `year cannot be used here.`; `A limit must be between 0 and 100.`; `A limit needs a source.` | holdout |
| AC-15 | 1 | a stored rules version 2 of `main` with `max_unexplained_pct` 6, `involved_above_pct` 1, `require_search` false | `GET` the rules; read `E` with unexplained revenue 5.1 % and an incomplete search | the standard formula; every limit is 1 with the source `Rules version 2`; `none_found` | unit |
| AC-16 | 1 | confirmations stored with each of the five words of `main`, each beside every statement | read | `changed_since_confirmed` is as the pairs under "Confirmations of today" say, in all 35 cases; the stored documents are unchanged | unit |
| AC-17 | 1 | V4: any order of collect, reject, add, correct, save rules (also with the formula `"none found"`), confirm | the state model `backend/tests/state_models/test_involvement.py` runs | the three sentences of the guard hold for every activity | unit |
| AC-18 | 1 | must not change: 2,000 sets of evidence from a fixed random seed, with dropped corrections, denials and outdated definitions among them, all documents searched with `words_fit` true and no page without text; the verdicts of `main` stored as a fixture | read them under version 1 | each is the partner of `main`'s verdict in the table of pairs | unit |
| AC-19 | 1 | the demo company | `GET …/involvement` | thermal coal production `involved`, nuclear power `denied_by_company`, tobacco production `sign_to_check`; each entry has 13 `facts` and a `worked` | holdout |
| AC-20 | 1 | the demo company | open the block and the trail of thermal coal production | the headline is `Involvement Demo Motors: 1 involved, 1 sign to check, 1 denied by the company, 19 none found`; step 5 shows `Revenue share` 0.7 % and `Limit` 0 % | holdout |
| AC-21 | 1 | all companies with evidence in the demo pack, `main` and the branch | a script prints each statement that is not the partner of `main`'s verdict, with the fact that caused it | 0 change from `involved`; the PR holds the output | unit |
| AC-21b | 1 | the golden run with a stand-in that reads an involved pair as `none_found` | `arp involvement golden --cases <file>` | prints a line `wrong: …` for it and exits 1 | unit |
| AC-21c | 1 | the demo company | export | nuclear power reads `Denied by the company`, tobacco production `Sign to check`, gambling `None found` | holdout |
| AC-21d | 1 | rules with another formula and a limit of 5 | save the window `Rules` with a changed `min_confidence` | the new version has the same formula and limits | unit |
| AC-21e | 1 | the formula `"none found"`, 201 activities across companies that change | preview | `changes` has 200 entries, `changed` is 201 | unit |
| AC-22 | 2 | the demo company | Journey: open `Rule for the statement`, type `0.1` in place of `[Unexplained revenue allowed]`, look at the preview, `Release`, reload, open the company | the preview named 19 changes; after the reload the formula has `<= 0.1` and the next version's number; gambling is `Not sufficiently checked`, with the reason `The formula asks for more than the settings. See the worked formula.` | holdout |
| AC-23 | 2 | the page | set the limit of thermal coal production to 5 with an empty source; then with the source `Exclusion policy, page 3`; release | `A limit needs a source.` and `Release` is off; then the demo company shows `Below the limit` for it | holdout |
| AC-24 | 2 | the page | type the formula `[Limit] >` | `The formula is not finished.` under it; `Release` is off; no preview | holdout |
| AC-25 | 2 | role `viewer` | open the page; `PUT` rules | everything can be read, nothing changed; 403 | unit |
| AC-26 | 2 | two people have the page open and the first one releases | the second releases | `The rules were changed meanwhile.`; the typed text is still there | unit |
| AC-27 | 2 | must not change: texts and search words of an activity | change a search word on the page, release, open the company | the activity is `Not sufficiently checked` with `evidence_outdated` true, as AC-51 of the verdict spec | holdout |
| AC-28 | 2 | the page and the company's block at 1440 and 390 px, dark and light | look at them | as `DESIGN.md` and the prototype; the squares and words are those of the table under "On the screen", and can be told apart in greyscale; no sideways scrolling of the page | evaluator |
| AC-29 | 2 | the stand-in for the specialist answers the standard formula with `<= 2` | Journey: open the page, ask, `Use as draft`, `Release`, reload | the formula has `<= 2` | holdout |
| AC-30 | 2 | none | open `All rules` | an entry of the kind `Statement` that leads to the page | holdout |

Must not change: the collection of evidence, what people confirmed (AC-16), every verdict of `main` where all documents were searched (AC-18).
