# Proxy Desk: check the Argus research, correct a recommendation with a reason, compare policies

Status: Approved by the owner 2026-12-22 (PR 922). Look and wording: the prototype Steffen approved on
2026-12-22 (https://claude.ai/artifact/6cW6KxzJjVsxpBpQYHH9Sn, 44 screens).
Slug: `proxy-desk`
Risk: slice 3 `risk:high` (it changes when a policy may be activated), the others `risk:normal`. No table, column or Alembic revision, no new dependency.
Size: `L`, five slices, one PR each: 1 (stored reviews, original document) → 2 (Verify research and Corrections
screens), 3 (own policies, release, comparison) → 4 (Policies and Backtest screens) → 5 (only the four tabs). Each PR says `Spec: proxy-desk`
and lists its rows in a line `Rows: AC-…`.
Depends: `voting-rules-engine` slice 5 and its follow-up (dossier with several policy versions and the provider's
recommendation) before slice 2; the shared page header and scroll bars (PR 908) before slice 2.

## Summary

For the proxy team. ARP casts no votes. Argus researches a meeting, the house policy turns the research into a
recommendation, and the proxy team checks both independently against the source document. A person confirms the
recommendation or corrects it virtually, with a cause and a reason. The corrections show where the approach is wrong:
a wrong or missing fact goes back to Argus, a rule that does not fit goes into a policy draft. Own policies run on the
same research next to the house policy and are compared with our votes, the provider and the index funds.

## Terms

- **Researched meeting:** a meeting with at least one row in `vote_governance_facts`.
- **Policy:** a version of `voting_guidelines` in `stw_policy_versions`. The **house policy** is the active version. An
  **own policy** is a version whose content has the key `name`; saving it again under the same name (compared trimmed,
  case-insensitive) makes a newer version, and the newest version of a name is the one shown.
- **Rating:** one person's answer to one item: confirmed, or corrected to another direction.
- **Correction:** a rating that names a cause. It usually changes the direction, but may keep it (right result, wrong fact).
- **Our vote:** the vote of source `vds`. The loader keeps our votes as meetings of their own, next to the filed meeting
  that carries the research. An item finds our vote through the `vds` meeting with the same ISIN and UTC date and in it
  the item with the same text (trimmed, white space collapsed, case-folded), else the same item number. None or several
  matches = no vote. **Index fund vote:** the votes filed on the item itself from any other source, compared with
  `vote_season.compared_value`, so a mixed vote is no vote.

## Slice 1: reviews and the original document (backend)

New module `arp/domains/stewardiq/vote_reviews.py`, router `arp/api/routers/stewardship_voting_reviews.py`, prefix
`/api/stewardship/voting`. Documents in `app_documents`, namespaces `vote_reviews` (key item id) and
`vote_fact_checks` (key fact id). Reads need a signed-in user, writes `analyst`. Nothing here writes a
`vote_recommendations` or `vote_recommendation_events` row.

- `PUT /items/{item_id}/rating` with `{"direction", "cause", "fact_key", "fact_id", "director_name", "rule_id", "reason"}`.
  `direction` is `for`, `against`, `abstain`, `withhold` or `refer`. The server compares it with the item's stored
  recommendation (`policy_direction`): equal and no `cause` = confirmed; otherwise a correction, which needs a `cause`
  (422 `Say what was wrong`) and a reason of at least 10 characters after trimming (422 `Write a reason of at least 10 characters`). `cause`: `fact_wrong` (needs `fact_id`), `fact_missing`
  (needs `fact_key`), `rule_misfit` (needs `rule_id`), `rule_missing`, `judgement`. A needed
  id that is absent, or a fact of another meeting → 422 `Name the fact or rule that was wrong`; a `fact_id` that does not exist gives the same 422; a missing director fact on an item without a director → 422 `This fact belongs to one director. Report it on that director's item`; an unknown item → 404. The document keeps the policy
  version and direction seen, `by`, `at`, `status` (`new`) and `history` (earlier ratings of the item, oldest first).
  An item without a recommendation → 409 `Evaluate the meeting first`. Rating an item again is a new rating with
  `status` `new`; the earlier one goes to `history` with its status.
- `DELETE /items/{item_id}/rating` → 204. The rating moves to `history`.
- `PUT /facts/{fact_id}/check` with `{"verdict": "right" | "wrong" | null}`; null removes the check.
- `GET /meetings/{meeting_id}/reviews` → `{"ratings": {item_id: …}, "fact_checks": {fact_id: …}}`.
- `GET /researched-meetings` → `{"meetings": […], "total_meetings"}`, newest first, at most 200: `meeting_id`, company, date, `items`, the number of items per
  recommendation (`for`, `against`, `refer`; `withhold` counts as `against`, `abstain` separately) and `rated`; plus
  `total_meetings`, all meetings with an own vote.
- `GET /corrections` → `{"corrections": […]}`, every correction, newest first, with item text, company, meeting, and `would_change`.
- **`would_change`** counts the items of all researched meetings whose recommendation under the active policy changes
  when the correction is applied; `changes` lists them (item, company, from, to), at most 100.
  - `fact_missing` on a yes/no fact: the value, `true` or `false`, that turns the corrected item into the corrected
    direction, applied to every item that lacks this fact. Neither or both values do: null.
  - `fact_wrong` on a yes/no fact: the opposite value, for this fact only.
  - `rule_misfit`: the rule counts as not applicable everywhere.
  - Any other correction: null, because the effect is not known before a person decides it.
- `POST /corrections/{item_id}/send` (cause `fact_wrong` or `fact_missing`) starts the existing search for missing facts
  of the meeting (`POST /meetings/{id}/gaps`, same refusals) and sets `status` to `sent_to_argus`. For `fact_wrong` it first
  sets `grounded` to false on that fact, so no rule uses it any more. The search reads the corrected fact in any case, also when no rule misses it; a fact no filing can state → 422 `No filing states this fact`; when Argus reads
  the same quote again, the fact stays unused and an analyst decides. The search ends with an evaluation of the
  meeting, as today. Another cause → 422 `Only a fact can go back to Argus`. A refusal of the search changes nothing.
- A correction keeps the policy version and direction it was made on. When the item's recommendation has changed
  since, `GET /corrections` also returns `now`, the present direction.
- State rules (`tests/state_models/test_vote_reviews.py`): **VR1** rating, deleting and drafting never change a stored
  recommendation (only the search started by `send` evaluates the meeting);
  **VR2** `status` leaves `new` only through `send` or, in slice 3, `draft`, and a used correction is never used again
  (409 `Already used`); **VR3** no rating is lost: ratings set = current ratings + history.
- `GET /documents/{document_id}/original?fact_id=…` → the stored HTML of an SEC filing, found in the blob store by the
  document's `sha256` or by the content key its `source_url` gives, never fetched from the internet. `arp voting load-demo`
  puts the bytes of its documents into the blob store, also for documents it stored earlier. Scripts, forms, frames, event attributes and external
  references are removed. Each page starts with `<a id="page-<n>">` (split at the filing's page breaks). With
  `fact_id`, the fact's quote (compared without white space) is wrapped in `<mark id="quote">`. Header `X-Page-Count`.
  Not stored, or not HTML → 404 `The original document is not stored`.

## Slice 2: Verify research and Corrections (frontend)

`#/proxybeacon` gets the four tabs of the prototype: Verify research (`#/proxybeacon`, open meeting
`?meeting=<id>&item=<id>`), Corrections (`/corrections`), Policies (`/policy`), Voting Analytics (`/analytics`, unchanged).
Until slice 4 Policies shows today's Policy screen. The old screens stay unchanged behind a menu "More" at the end of the
tabs: Ballots (`/ballots`, with its number strip), SEC lab (`/lab`), Shadow (`/shadow`). Deleting them is a separate change
once the owner has decided. The links "Open ballot in Proxy Desk" of the cockpit, the Review queue and the waiting
counter go to `/ballots`, because people sign off there; every other `#/proxybeacon` link opens Verify research.

- **Meetings:** screens `list`, `load`, `err`, `none` of the prototype.
- **Meeting:** three columns: agenda; facts, recommendation and rating; the original document. Screens `m1` to `m4`,
  `blind`, `wrong`, `form`, `ferr`, `rated`, `noprov`, `ro`, `doc`, `docp`. On a phone the columns stack.
  - Facts show words, not keys. A missing fact shows "Missing" and "Report", which opens the correction form with the
    cause "Fact is missing". "Wrong" opens it with "Fact is wrong".
  - Recommendation: one line per policy (house policy, own policies), the provider, our vote. Below it what the house
    policy checked.
  - "Find missing facts" (today a button in Ballots) stands under the facts, with the state of the last search.
  - "Hide the recommendation until I have rated" is remembered per browser.
  - Picking a fact scrolls the document to the marked quote. Without a stored original the column shows the quote,
    the page and the link to the source.
- **Corrections:** screens `corr`, `c1`, `c2`, `c3`, `cflt`, `cno`. `would_change` null shows "–". The
  button "Add to a policy draft" appears with slice 4; until then a rule correction has no button.

## Slice 3: own policies, release, comparison (backend)

- `GET /policies` → the house policy first, then own policies by name: version, name, status (`active`, `own`,
  `waiting`), author, time, and the numbers of the newest finished comparison that contains the version.
- `POST /policies` with `{"name", "from_version", "limits"?, "content"?}` saves an own policy (name 1 to 80 characters; the name
  `House policy` is refused with 422 `This name is reserved`). `limits` is `{issue_id: {parameter: value}}`; the rule tests that
  give a number for the fact compared with a changed limit move by the same amount, so a rule tested just above its
  limit still is. `content` replaces the whole content (rule form). A save from an older
  version of the same policy, when a newer one exists, is refused with 409, so that nobody's changes are lost. The route also starts a comparison with the active version.
- An activated own policy is listed only as the house policy.
- `POST /policies/{version}/release` (404 for a version without a `name`) marks an own policy as `waiting` in `app_documents`, namespace `vote_policy_releases`, key
  version, with `by` and `at`, and starts a backtest of it against the active
  version for the seasons with research. Activation stays as it is: an approver other than the author, after a
  finished backtest without conflicts. The review queue lists an own policy only while it is `waiting`,
  whatever its number; versions without a `name` appear there as today.
- State rules: **P1** an own policy is activated only after a release (else 422 `Send the policy for release first`); **P2** a second
  release of a version → 409 `Already sent for release`; **P3** a newer version of the same name does not inherit the release.
- `POST /corrections/{item_id}/draft` (cause `rule_misfit` or `rule_missing`): saves the own policy `House policy, draft`
  from its newest version if that is newer than the active one, else from the active one, and sets the correction's `status` to `in_draft`. When the rule is a
  single `<` or `>` comparison of a number with a limit from its position, and it still fires on the item under the limits of that
  source, the limit becomes the value the item had (tests move as above), so the rule no longer fires on it and one correction never
  undoes another. Two corrections at the same moment go into the draft one after the other. In every other case the draft is unchanged and the person edits it. Another cause → 422 `Only a rule can go into a draft`.
- `POST /comparisons` with `{"versions": [1 to 5], "against": "own" | "provider" | "fund", "provider"?, "with_corrections": bool}` → 202,
  job kind `vote_comparison`, document namespace `vote_comparisons` with the statuses of `voting_backtest`.
  `GET /comparisons/{id}` and `GET /comparisons?latest=true`. Result: per version the counts `for`, `against`, `abstain`,
  `refer`, `decided` (not `refer`), `compared` (decided, and a vote to compare with exists) and `agree` (compared, same
  direction); `withhold` counts as `against`;
  per item the directions and the compared vote (at most 2,000 items, newest meeting first, with the full total); per
  year our items and the items with research. `with_corrections` applies every `fact_missing` and `fact_wrong` correction with a known effect
  exactly as `would_change` does; two that give one fact opposite values are both left out and counted in `left_out`. Without
  `provider` the only loaded one is used; several loaded and none named → 422 `Name the provider`, none loaded → 422 `No provider file is loaded`.
- `POST /provider-file` (analyst, multipart, at most 20 MB): the file of `arp voting load-provider`, same checks and
  message. When the meeting is stored twice, once from our own votes (`vds`), the row goes to the other one.
- Answers (all under `/api/stewardship/voting`): `GET /policies` `{"policies": [{version, name, status, author, created_at,
  changed_limits: [{issue_id, parameter, house, value}], numbers}]}`; `POST /policies` 201 `{"version"}`; `POST
  /policies/{version}/release` 202 `{"backtest_id"}`, or 422 when no meeting has finished research; `POST /comparisons` 202
  `{"comparison_id"}`; `GET /comparisons/{id}` `{comparison_id, status, requested, against, provider, with_corrections, versions:
  [{version, for, against, abstain, refer, decided, compared, agree}], items: [{item_id, directions: {"<version>": direction},
  vote, …}], items_total, years: [{year, own_items, researched_items}], left_out, error}`; `GET /comparisons` `{"comparisons": […]}`
  without items, unless `latest`; `POST /provider-file` (field `file`) `{"message"}`.

## Slice 4: Policies and Backtest (frontend)

Screens `pol`, `phouse`, `pedit`, `pdraft`, `pnew`, `pnerr`, `prule`, `prel`, `pwait`, `bt`, `btfix`, `btdiff`, `btrun` of the prototype,
from the slice 3 routes. "Add rule" uses the existing rule form. The rule tests, the position text and the mandates
of today's Policy screen stay reachable from the policy page, at `#/proxybeacon/policy?view=guidelines`, `rules`, `seasons` and `whatif`;
`?version=<n>` opens one policy. A policy whose rule tests fail shows which ones, with a
link to them, because it cannot be activated. Corrections gets "Add to a policy draft".

## Slice 5: only the four tabs (frontend)

The owner decided on 22 December 2026 that Ballots, SEC lab and Shadow go once "Write the analysis" has a place in Verify research.

- An item in Verify research has a part "Analysis" between the recommendation and the rating: "Write the analysis" starts
  `POST /items/{item_id}/analysis` of `voting-rules-engine`, then each question stands with its answer, its quote and the document. It
  never changes a recommendation. A failed or refused analysis shows the server's message; a viewer reads a written analysis and has no button.
  While "Hide the recommendation until I have rated" is ticked and the item is not rated, the part is hidden too: an answer can give the
  direction away.
- The menu "More" and the screens `/ballots`, `/lab` and `/shadow` are removed; their old addresses open Verify research, with
  `?meeting=<id>` that meeting. The links of
  the cockpit, the Review queue and the waiting counter go to Verify research.
- `ballots` of `GET /waiting` and of the review queue no longer counts a recommendation somebody has rated. A requested override still counts.
- The routes behind the removed screens (approve, override, freeze, dates, SEC lab, N-PX check, exports, audit) stay as they are.
- SEC lab is the only screen that reads the research of a further meeting, so the step moves first: "Load research for a meeting" in Verify
  research (analyst) opens the right panel with a search by company and the newest 50 meetings `POST /meetings/{meeting_id}/lab` can load.
  One click fetches the proxy statement and reads its facts, then the meeting opens. A refusal of the route stands above the list.
  `GET /loadable-meetings?company=` → `{"meetings": [{meeting_id, company_name, meeting_date, items}]}`: meetings with items, of a company
  with a CIK, without research; a meeting stored twice (two sources, two share classes) stands once, as the filed one.

## Non-goals

- Casting, sending or approving votes. Changing the active recommendation or a filed vote through a rating.
- New research for further companies, a new extraction, PDF filings in the document column.
- Voting Analytics (own spec), a different rule engine, email or notifications.
- Weights or scores for reviewers.

## Superseded rows

Rows of `stewardiq-stewardos` and `voting-rules-engine` that open Ballots at `#/proxybeacon` or `#/proxybeacon?meeting=…` keep their
content and move to `#/proxybeacon/ballots…` (slice 2). Rows that use the Policy screen move with slice 4. The
test-writer updates them in the same step as the rows of the slice. Slice 5 retires every row that needs `/ballots`, `/lab` or `/shadow`
in the browser; rows that call their routes stay.

## Must not change

Meeting evaluation, sign-off and audit chain, activation with two people, `POST /backtests`, the review queue for
versions without a name, and the Voting Analytics tab.

## Test setup

**F-meeting**, **F-facts**, **F-rules**, **F-provider** and "Evaluated" of `voting-rules-engine` (meeting `M1`, 14 May 2025, seven items).
analyst1 and analyst2 have the role `analyst`, viewer1 `viewer`, approver1 `approver`. The stack also holds the demo meetings of Nucor and Kinder Morgan.
**X1** (unit tests only) is a director election whose recommendation is `refer` only because the yes/no fact `lead_independent_director` of its
board chair rule is missing, so that `true` gives `for` and `false` gives `against`.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | F-rules, Evaluated | analyst1 puts a rating with the item's stored `policy_direction` and no cause | 200, `confirmed` is true, `status` null; `GET /meetings/M1/reviews` shows it under the item id with `by` analyst1 | holdout |
| AC-2 | F-rules, Evaluated | analyst1 puts a rating with another direction, cause `judgement` and a 9-character reason | 422 `Write a reason of at least 10 characters` | holdout |
| AC-3 | F-rules, Evaluated | the same with a 10-character reason | 200, `confirmed` false, `status` `new`, `cause` `judgement` | holdout |
| AC-4 | F-rules, Evaluated | analyst1 puts another direction without a cause | 422 `Say what was wrong` | holdout |
| AC-5 | F-rules, Evaluated | viewer1 puts a rating | 403 | holdout |
| AC-6 | `M1` without recommendations | analyst1 puts a rating | 409 `Evaluate the meeting first` | holdout |
| AC-7 | a correction of an item | `GET /meetings/M1` | the item's `recommendation` is byte-for-byte as before the correction, and `GET /audit/events` has no new event | holdout |
| AC-8 | a correction by analyst1 | analyst2 puts a confirmation for the item | the rating is analyst2's; `history` has one entry, analyst1's correction | holdout |
| AC-9 | a correction | `DELETE` its rating | 204; the item is not in `GET /corrections`; a new rating of the item has the old one in `history` | holdout |
| AC-10 | F-facts | analyst1 puts the check `wrong` on a fact, then null | the fact is under `fact_checks` with `verdict` `wrong`, then absent | holdout |
| AC-11 | `X1`, corrected to `for` with cause `fact_missing`, `fact_key` `lead_independent_director` | `GET /corrections` | `would_change` equals the number of entries in `changes`, `X1` is among them with `from` `refer` and `to` `for` | unit |
| AC-12 | a correction with cause `judgement` | `GET /corrections` | `would_change` is null and `changes` empty | holdout |
| AC-13 | a correction with cause `judgement` | `POST /corrections/{item_id}/send` | 422 `Only a fact can go back to Argus` | holdout |
| AC-14 | a `fact_missing` correction, active version 0 | send | 409 `The active guidelines have no rules`; `status` stays `new` | holdout |
| AC-15 | a `fact_wrong` correction, model and SEC replaced by stand-ins | send, then send again | first 202 and `status` `sent_to_argus`, the wrong fact has `grounded` false and is among the asked keys; then 409 `Already used` | unit |
| AC-16 | meetings `M1` (with facts) and one without facts | `GET /researched-meetings` | contains `M1` with `items` 7 and `rated` 2 after two ratings, and not the meeting without facts | holdout |
| AC-17 | a stored filing with three page breaks, a script and a fact quote split over two tags | `GET …/original?fact_id=…` | 200, `X-Page-Count` 4, `id="page-1"` to `id="page-4"`, no `<script`, the quote's text inside `<mark id="quote">` elements | unit |
| AC-18 | a document whose original is not stored | the same | 404 `The original document is not stored` | holdout |
| AC-18a | a meeting with research and a `vds` meeting of the same ISIN and day whose item texts differ only in case and spaces | compare against `own` | each item has the `vds` vote; with a second `vds` meeting that day it has none | unit |
| AC-18b | F-facts | a rating with cause `fact_wrong` and no `fact_id` | 422 `Name the fact or rule that was wrong` | holdout |
| AC-18c | demo pack, Nucor's proxy statement | `GET …/original` | 200, `X-Page-Count` above 60 | holdout |
| AC-19 | rating workflow | any sequence of rate, delete, send, draft | VR1: rate, delete and draft change no stored recommendation | unit |
| AC-20 | rating workflow | any such sequence | VR2: a used correction is never used again | unit |
| AC-21 | rating workflow | any such sequence | VR3: no rating is lost | unit |
| AC-30 | F-rules, Evaluated | analyst1 opens `#/proxybeacon`, opens `M1`, picks an item, chooses "Correct", picks "Against", "Judgement", writes a reason, saves, opens Corrections, reloads | the item shows "Corrected" in the agenda; Corrections lists it with the reason in its details, also after the reload | holdout |
| AC-30a | `M1` open, active version 0 | "Report" a missing fact, give a reason, save, open Corrections, open it, "Send to Argus" | the text `The active guidelines have no rules`; after a reload the status is still "New" | holdout |
| AC-31 | `M1` open | tick "Hide the recommendation until I have rated" | no direction is shown in the agenda or the middle column for unrated items; after a rating it appears for that item | evaluator |
| AC-32 | demo pack, Nucor meeting | pick a fact with a quote | the right column shows the filing with the quote marked and in view | evaluator |
| AC-33 | the same with a document that has no stored original | pick a fact | the quote, its page and the source link are shown | evaluator |
| AC-34 | viewer1 | open `M1` | no "Right", "Wrong", "Confirm" or "Correct" button; the text "Rating it needs the analyst role." | holdout |
| AC-35 | `M1` open at 390 px width | scroll the page | no horizontal scrolling of the page; columns stacked | evaluator |
| AC-36 | the prototype | compare the screens named in slice 2 in dark and light | same layout, order and wording, apart from real data | evaluator |
| AC-37 | Verify research | look for a way to cast or approve a vote | there is none | evaluator |
| AC-38 | F-rules, Evaluated | analyst1 opens `#/proxybeacon?meeting=M1&item=M1-3`, reloads | the middle column shows the headings Research, Recommendation, What the house policy checked and Your rating in this order; the house policy says Against; the CEO pay check shows 95 and the limit 90; after the reload item 3 is still open with the same recommendation | holdout |
| AC-40 | F-rules | analyst1 posts a policy `Strict board` from version 1 | 201; `GET /policies` lists the active version first and `Strict board` with `status` `own` | holdout |
| AC-41 | AC-40 | post a policy named ` house POLICY ` | 422 `This name is reserved` | holdout |
| AC-41a | version 2 and a newer version 3 of `Strict board` | post `Strict board` from version 2 | 409 naming version 3, nothing is saved; from version 3 it is saved | unit |
| AC-42 | AC-40 | post `strict board` again | `GET /policies` has one entry of that name, with the newer version | holdout |
| AC-43 | AC-40 | `GET /api/stewardship/review-queue` before and after `POST /policies/{version}/release` | before: no entry for the version; after: one entry `guideline_version` | holdout |
| AC-44 | AC-40, released | analyst1 activates it | 403 `Requires role 'approver' for activate voting guidelines`; the active version is unchanged | holdout |
| AC-44a | AC-40, released, its backtest `done` without conflicts, all rule tests pass | approver1 activates it | 200; `GET /policies` lists it as the active one only | holdout |
| AC-44b | policy workflow | any sequence of save, release, activate | P1, P2 and P3 hold | unit |
| AC-45 | a version saved without a `name` | read the review queue | listed as today | holdout |
| AC-46 | a `rule_misfit` correction on `board.overboarding.executive` of an item whose value is 2 with limit 1 | `POST …/draft` | the own policy `House policy, draft` exists with `max_mandates_executive` 2; `status` `in_draft`; the active version is unchanged; all rule tests of the draft pass | unit |
| AC-46a | a `rule_misfit` correction on a `>=` rule, or on a rule without `fires_if` | `POST …/draft` | the draft has the limits of its source; `status` `in_draft` | unit |
| AC-46b | a draft whose limit already lets the item pass; two corrections with limits of their own | `POST …/draft`; both at the same moment | the higher limit stays; the newest draft has both limits | unit |
| AC-47 | F-rules, AC-40 | compare both versions against `own`, wait for `done` | per version `for` + `against` + `abstain` + `refer` equals the number of items of researched meetings, and `agree` ≤ `compared` ≤ `decided` | holdout |
| AC-48 | AC-47 and `X1`'s correction of AC-11 | the same with `with_corrections` | `refer` of the active version is lower by the `would_change` of that correction | unit |
| AC-49 | F-provider's file | `POST /provider-file`, then compare against `provider` | the line of `arp voting load-provider`; the compared vote of a matched item is the file's | holdout |
| AC-50 | comparison workflow | any sequence of start, finish, fail | C1: a `done` or `failed` comparison never changes again | unit |
| AC-60 | F-rules | analyst1 opens Policies, chooses "New policy", names it, changes one limit, chooses "Backtest", reloads | the policy is listed with "1" changed limit; the backtest shows both policies item by item | holdout |
| AC-61 | AC-60 | "Save and send for release", confirm | the policy shows "Waiting for a second person" | holdout |
| AC-61a | a `rule_misfit` correction | "Add to a policy draft", then open Policies | "House policy, draft" is listed with 1 changed limit; the correction shows "In policy draft" after a reload | holdout |
| AC-61c | a changed limit, not saved | leave by a tab, the menu, a link on the page or the back button, choose "Cancel" | the policy stays open with the changed limit | unit |
| AC-61b | no provider file | "Load provider file" on an item, choose F-provider's file | the line "Voting provider" shows the file's recommendation, also after a reload | holdout |
| AC-62 | the prototype | compare the screens named in slice 4 in dark and light | same layout, order and wording, apart from real data | evaluator |
| AC-70 | F-meeting, F-facts, F-rules, Evaluated; the model cannot be reached | analyst1 opens item 3 in Verify research, chooses "Write the analysis", reloads | "The model could not be reached" stands under "Analysis" and the recommendation is unchanged | holdout |
| AC-70a | as AC-70, with a stand-in model that answers | "Write the analysis" | each question stands with its answer, its quote and the document; the recommendation is unchanged | unit |
| AC-70b | an item with a written analysis | viewer1 opens it | the answers stand there, and there is no button "Write the analysis" | unit |
| AC-70c | an unrated item with a written analysis | tick "Hide the recommendation until I have rated", then rate the item | "Analysis" is not on the page while the tick is set and the item is unrated; after the rating it is | unit |
| AC-70d | an item with a written analysis whose newest run failed; an ordinary election of a director | open each | the earlier answers stand there with the reason of the failure; the election says there are no questions and has no button | unit |
| AC-71 | a signed-in user | open `#/proxybeacon/ballots`, `#/proxybeacon/lab` and `#/proxybeacon/shadow` | each shows Verify research; the tabs are Verify research, Corrections, Policies, Voting Analytics; there is no menu "More" | holdout |
| AC-71a | F-meeting | open `#/proxybeacon/ballots?meeting=M1` | Verify research with meeting `M1` open | unit |
| AC-72 | F-meeting, F-facts, F-rules, Evaluated | rate an item that waits for a sign-off, read `GET /api/waiting` and the review queue, withdraw the rating, read them again | `ballots` of both is one less, then as before | unit |
| AC-72a | an item with a requested override | rate it, read `GET /api/waiting` | `ballots` still counts it | unit |
| AC-73 | a meeting without research of a company with a CIK, stored twice | analyst1 chooses "Load research for a meeting", finds it by a part of the name, chooses "Load" | it is listed once; after the load it opens in Verify research and is no longer listed; a refusal shows the server's message; viewer1 has no button | unit |
| ~~AC-63~~ | ~~any slice~~ | ~~open Voting Analytics~~ | Retired with the new Voting Analytics: replaced by AC-61 of `voting-dashboards` | evaluator |

Must not change: AC-7, AC-44, AC-45, AC-63.
