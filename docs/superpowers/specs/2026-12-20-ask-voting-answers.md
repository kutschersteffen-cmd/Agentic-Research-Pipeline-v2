# Ask ARP answers proxy-voting questions

Status: Approved (self-approved 2026-12-20 after two spec-critic passes, 19 and 11 findings, all fixed, under the owner's standing rule of 2026-11-28 that threads approve their own specs; the owner chose "Ja, komplett nach Factory" for this fix the same day)
Slug: `ask-voting-answers`
Risk: slice 1 `risk:high` (a command rewrites `vote_meetings.company_uuid` on existing rows; no DDL, no Alembic revision),
slice 2 `risk:normal`.
Size: `M`, two PRs (slice 1 backend, slice 2 summary writer and card).
Source: test of v2 main 72b20d3 on 2026-12-20, `/mnt/project-files/voting-ask-test-2026-12-20/BERICHT.md` (1 of 12 vote
questions answered right).

## Summary

People ask Ask ARP about the house's proxy votes ("How have we voted at Microsoft?", "say-on-pay against management this
season", "write an executive summary of our voting"). Today almost every such question returns the totals of all
61,964 vote items, because the router's keyword fast path drops the company, year and topic, the vote read takes only
registry UUIDs, and only 2 of 4,131 proxy meetings are linked to a registry company. This spec makes the answer match
the question: the filters survive routing, company names resolve to the meetings of that company, every meeting the
registry knows is linked, an empty data source says so, and a requested summary is written by the model, in the
question's language, from the filtered votes.

## What changes

### Slice 1 (backend)

1. **Link meetings to companies.** `arp stewardship link-meetings [--apply]` sets `vote_meetings.company_uuid` for every
   meeting whose `company_uuid` is null: the registry company `resolve_ref(s, "ISIN:<isin>")` returns, else the one
   `resolve_ref(s, "CUSIP:<cusip>")` returns (the lookups `load-npx` already uses in `npx_load._Companies._match`); a company merged away (`MERGED_INTO`) is replaced by its final
   survivor. A meeting with no match keeps null; a meeting that already has a `company_uuid` is not touched. Without
   `--apply` the transaction is rolled back. Output, two lines: `linked <n> of <m> unlinked meetings` and
   `unmatched <k>` (`--apply` adds the line `applied`). `arp stewardship load-npx` sets `company_uuid` the same way for
   the meetings it creates. `backend/scripts/demo_pack.py import` runs the link with apply after `arp db upgrade` and prints
   `ok vote links: <n> meetings linked`. Only `vote_meetings.company_uuid` changes; `vote_items.company_uuid` and
   `vote_decisions.company_uuid` are left as they are.
2. **The vote read takes names and counts items once.** `query_votes` and `query_stewardship_brief` gain an argument
   `companies: list[str]` (names or tickers as the person typed them, at most 10). A name matches a meeting when the
   meeting's `company_uuid` equals the `company_uuid` of one of the candidates `resolve_entities(name, kind=company)`
   returns (candidates without one are skipped) (status `exact` or
   `ambiguous`), or when the meeting's `issuer_name` contains the name as whole words, case ignored. The scope is the
   union over all names; `company_ids` and `portfolio_id` keep working and combine with `companies` as a union. When
   names were given and none matches, the read returns zero totals (it never falls back to all votes).
   `resolve_entities` candidates count only when their registry name contains the typed name as whole words, case
   ignored (so a fuzzy `ambiguous` hit such as `Pineapple Corp` for "Apple" is dropped). More than 10 names: HTTP 422.
   An item counts once in every total. It counts as against management when any of its decisions has
   `against_management` true. Its vote for `for_count`, `against_count` and `abstain_count` is the vote of its decision
   with the greatest `decision_id`. The same two rules set each row's `vote` and `against_management` and decide which
   items `against_management_only` keeps.
3. **The read says what it answered.** The `query_votes` response gains `scope`:
   `{"companies": [{"query": str, "matched_issuers": [str], "meetings": int}], "date_from": str|null, "date_to": str|null,
   "category": str|null}`, `matched_issuers` sorted, at most 10. `matched_issuers` and `meetings` count the name's meetings after the date filter and before the category and
   against-management filters; a name with no meeting in the date range is a no match. A no match adds the warning
   `No votes found for "<name>".` to `provenance.warnings`. The summary gains `by_year`
   (`{"2025": {"items": int, "against_management": int, "against_management_pct": float}}`, meeting date year, all
   years in scope, pct = against_management / items × 100 rounded to 2 decimals), `against_management_pct` (the same for
   the whole scope),
   `against_management_by_category` (top 10 categories by against-management items, `{category: int}`) and `notable`
   (at most 10 rows of items voted against management, shareholder proposals (`proponent == "shareholder"`, as
   `npx_load._PROPONENT` sets it) first, then newest meeting first; each
   row `issuer`, `meeting_date`, `description` cut to 200 characters, `vote`, `management_recommendation`,
   `categories`).
4. **No fast path for vote questions.** `try_fast_route` no longer returns `query_votes` or `query_stewardship_brief`;
   those questions go to the router model. The voice, policy and engagement fast paths stay as they are. The router's
   user prompt (`router.user_prompt`) gains the line `Today: <UTC date, YYYY-MM-DD>` and the `query_votes` catalog
   summary says: "Pass company names the question
   names in `companies`; a proxy season is a calendar year; `category` matches part of an N-PX vote category such as
   `SAY-ON-PAY`, `ENVIRONMENT OR CLIMATE`, `DIRECTOR ELECTIONS`."
5. **An empty source says so.** When the ISS VDS tables (`vds_meetings`, `vds_ballot_items`) hold no row,
   `query_vds_voting` and `query_vds_benchmarks` return their usual empty shapes plus the warning
   `No ISS VDS voting data is loaded; ISS recommendations and fund-level votes are not available. The N-PX votes carry the management recommendation only.`
   in `provenance.warnings`.
6. **The brief drops empty lines.** `query_stewardship_brief`'s `answer_text` leaves out a count that is 0 (policy
   expectations, approved Q&As, overrides, engagements) instead of printing "0 …", and its example `rows` are the
   `notable` rows of item 3, not the first rows of the ledger; they keep the brief's existing keys: `issuer`, `date` (= `meeting_date`),
   `proposal` (= `description`), `vote`, `vs_management` (`Against` for these rows), `override`.

### Slice 2 (summary writer and card)

7. **A requested summary is written by the model.** A read turn on `query_votes` or `query_stewardship_brief` writes a
   narrative when the question ends with `[Output format: Executive Brief]`, or when the router model sets the new
   field `write_summary: bool = False` on `TurnRouting` (stand-in file `model/TurnRouting.json`; the router prompt:
   "set write_summary when the question asks for a summary, overview, executive summary, Zusammenfassung or
   briefing"). One more call, `complete_structured` with the new output model `VoteSummaryNarrative {markdown: str}`
   (stand-in file `model/VoteSummaryNarrative.json`), gets the read's result and the question and writes Markdown. The
   code picks the language and names it in the prompt: German when the question (without its format suffix) contains
   any of `ä ö ü ß` or one of the whole words `der die das und unsere unserer wie wo welche erstelle zusammenfassung
   abstimmung abstimmungen`, case ignored; else English. Headings, in this order: English `Bottom line`, `Themes`,
   `Notable votes`, `Trend`; German `Kernaussage`, `Themen`, `Auffällige Abstimmungen`, `Entwicklung`. The prompt asks
   for dates as `YYYY-MM-DD` and percentages from the `_pct` fields. When `by_year` has two or more years the prompt
   asks `Trend` to compare `against_management_pct` year by year; with one year it asks `Trend` to say that only one
   year is in scope. The turn's `narrative` is the text and `narrative_unverified` lists the numbers
   `arp/agent/narrative_check.unverified_numbers` cannot find in the result; that function now skips ISO dates
   (`YYYY-MM-DD`) as it already skips years. The prompt also says to copy every number exactly as it appears in the result. The call uses the turn's main model
   client (`llm` with `effective_settings`, not `_router_llm`) with a timeout of 120 s; on a timeout or a model error
   `narrative` stays null and the turn stays `done`. Items 4 and 7 apply to `POST /api/agent/turns` and
   `POST /api/agent/turns/stream` alike.
8. **The card shows the answer first and its scope.** In the Ask panel (`TurnCard`), a read turn with a `narrative`
   shows it above the tiles; a `query_votes` result shows a scope line under the question:
   `Scope: <companies> · <date_from or "all dates"> to <date_to or "today">[ · <category>]`, where `<companies>` is the
   matched issuers of all names joined by `, `, a name with no match written `<name> (no match)`, and `all companies`
   when no name was given. Its tiles, in this order and with these labels, replace the generic first-four rule for
   `query_votes`: `Total Items` (`total_items`), `Meetings` (`meetings_count`), `Against management`
   (`against_management_count`), `Overrides` (`override_count`). No `No rows.` line when the read was `summary_only`.
   Each entry of `provenance.warnings` is shown as one line under the tiles.

## Non-goals

- Linking `stw_companies` keys or creating registry companies for unmatched issuers.
- Merging the duplicate registry companies (e.g. `MICROSOFT` and `Microsoft Corp.`); the name rule in item 2 works
  around them.
- Loading ISS VDS data into the demo pack.
- Changing the Ballots, Voting Analytics or other StewardIQ screens.
- A fast path that keeps the filters (a later speed change may add one; correctness first).
- Narratives for other read capabilities.

## Defaults chosen (no owner question)

- Vote questions always pay one router model call (item 4); the fast path was the cause of 8 of 11 wrong answers.
- Name matching by `issuer_name` (item 2) is needed because about 610 meetings have an ISIN the registry does not hold
  (e.g. Exxon Mobil, `US30231G1022`).

## Acceptance

Demo-pack numbers below are from `arpv2-demo-pack` imported on v2 main 72b20d3 (61,964 items, 4,131 meetings, 2 linked).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A meeting with null `company_uuid` whose ISIN is a current `ISIN` identifier of company C (so `resolve_ref` finds C) | `arp stewardship link-meetings --apply` | The meeting's `company_uuid` is C; output lines `linked 1 of 1 unlinked meetings`, `unmatched 0`, `applied` | holdout |
| AC-2 | A meeting whose ISIN resolves to no company and whose CUSIP `resolve_ref` resolves to company D | `link-meetings --apply` | `company_uuid` is D | holdout |
| AC-3 | A meeting whose ISIN belongs to company B, B merged into A (`MERGED_INTO`) | `link-meetings --apply` | `company_uuid` is A | holdout |
| AC-4 | A meeting that already has `company_uuid` E, its ISIN belonging to F | `link-meetings --apply` | `company_uuid` stays E | holdout |
| AC-5 | One unlinked meeting with a registry match | `link-meetings` without `--apply` | Output `linked 1 of 1 unlinked meetings`, `unmatched 0`; the row's `company_uuid` is still null afterwards; no `applied` line | holdout |
| AC-6 | A meeting whose ISIN and CUSIP match no company | `link-meetings --apply` | `company_uuid` stays null; output `unmatched 1` | holdout |
| AC-7 | An N-PX CSV folder whose meeting's ISIN is a current identifier of company C, C has no `stw_companies` row | `arp stewardship load-npx <dir>` | The new meeting has `company_uuid` C | holdout |
| AC-8 | The demo pack tarball, empty database | `scripts/demo_pack.py import` | Output has a line matching `^ok vote links: \d+ meetings linked$` with a number ≥ 3,500; afterwards `select count(*) from vote_meetings where company_uuid is not null` ≥ 3,502 | evaluator |
| AC-9 | Meetings of issuers `MICROSOFT CORPORATION` (2 meetings, 3 items) and `Apple Inc.` (1 meeting, 2 items), no company linked | `POST /api/semantic/query/votes` `{"companies":["Microsoft"],"summary_only":true}` | `summary.total_items` 3, `summary.meetings_count` 2, `scope.companies[0].matched_issuers` `["MICROSOFT CORPORATION"]` | holdout |
| AC-10 | Meeting linked to company C (registry name `Contoso Plc`, issuer name `CTSO HOLDINGS`) | `companies: ["Contoso"]` | The meeting is in scope (`meetings_count` 1) | holdout |
| AC-11 | Meetings of `Apple Inc.`, `Apple Hospitality REIT` and `Pineapple Corp`; the `Pineapple Corp` meeting is linked to registry company `Pineapple Corp` | `companies: ["Apple"]` | `matched_issuers` `["Apple Hospitality REIT", "Apple Inc."]`; the `Pineapple Corp` meeting is not in scope | holdout |
| AC-12 | 100 meetings, none named `Zzyzx` | `companies: ["Zzyzx"]` | `summary.total_items` 0, `summary.meetings_count` 0, `provenance.warnings` contains `No votes found for "Zzyzx".` | holdout |
| AC-13 | Meetings with issuer name `Tesla, Inc.`, not linked: 2024-06-13 (2 items) and 2025-06-12 (3 items) | `companies: ["Tesla"], date_from "2025-01-01", date_to "2025-12-31"` | `summary.total_items` 3; `scope` = `{"companies":[{"query":"Tesla","matched_issuers":["Tesla, Inc."],"meetings":1}],"date_from":"2025-01-01","date_to":"2025-12-31","category":null}` | holdout |
| AC-14 | One item with two decisions, one `against_management` true, one false | `query_votes` on its company | `total_items` 1, `against_management_count` 1 | holdout |
| AC-15 | Items in 2024 (3 items, 1 against management) and 2025 (2 items, 2 against) | `query_votes`, `summary_only` true | `summary.by_year` = `{"2024": {"items": 3, "against_management": 1, "against_management_pct": 33.33}, "2025": {"items": 2, "against_management": 2, "against_management_pct": 100.0}}`; `summary.against_management_pct` 60.0 | holdout |
| AC-16 | 12 items against management: 2 shareholder proposals (meetings 2024-05-01, 2025-05-01), 10 management proposals | `query_votes` | `summary.notable` has 10 rows; rows 1 and 2 are the shareholder proposals, 2025 first; every `description` ≤ 200 characters | holdout |
| AC-17 | Items against management in categories `COMPENSATION` (3) and `AUDIT-RELATED` (1) | `query_votes` | `summary.against_management_by_category` = `{"COMPENSATION": 3, "AUDIT-RELATED": 1}` | holdout |
| AC-18 | AC-9's data, the `Apple Inc.` meeting linked to company A | `companies: ["Microsoft"], company_ids: [A]` | `total_items` 5, `meetings_count` 3 | holdout |
| AC-19 | Router stand-in that records whether it was called | `POST /api/agent/turns` `{"question":"How have we voted at Microsoft?","context":{"workspace":"stewardiq"}}` | The stand-in was called once; the turn's `reason` does not start with `Fast-path` | holdout |
| AC-20 | Same, question `Where did we vote against management at Tesla?` | Turn | Router stand-in called once | holdout |
| AC-21 | Must not change: question `What is our FIR VOICE ledger for RWE?` | Turn | Routed without a model call to `query_voice_ledger` (fast path, `reason` starts with `Fast-path`) | holdout |
| AC-22 | Must not change: question `What is our house stance on climate?` | Turn | Fast path to `query_stewardship_policy` | holdout |
| AC-23 | Must not change: question `Show our engagements with BASF` | Turn | Fast path to `query_stewardship` | holdout |
| AC-24 | Any turn that reaches the router model | The router request | Its user prompt has a line `Today: <date>` in `YYYY-MM-DD`, the server's UTC date | unit |
| AC-25 | Empty `vds_meetings` and `vds_ballot_items` | `POST /api/semantic/query/vds-voting` `{"view":"overview"}` | 200; `provenance.warnings` contains exactly the sentence of item 5 | holdout |
| AC-26 | Same | `POST /api/semantic/query/vds-benchmarks` `{"view":"company_timeline","company_name":"X"}` | 200; `provenance.warnings` contains the same sentence | holdout |
| AC-27 | Must not change: one `vds_meetings` row loaded | `vds-voting` overview | `provenance.warnings` does not contain that sentence | holdout |
| AC-28 | No policy expectations, no approved Q&As, no overrides, no engagements; 5 vote items | `query_stewardship_brief` | `answer_text` contains `**5** proxy votes` and none of `**0** policy`, `**0** approved`, `**0** overrides`, `**0** stewardship engagements` | holdout |
| AC-29 | Same data as AC-16 | `query_stewardship_brief` | `rows` has 10 entries; entry n has `issuer`, `date` equal to `notable[n].issuer`, `notable[n].meeting_date`, `proposal` equal to `notable[n].description`, `vs_management` `Against` | holdout |
| AC-30 | Must not change: company C linked to 2 meetings with 4 items, other meetings exist | `query_votes` `{"company_ids":[C],"summary_only":true}` | `total_items` 4, `meetings_count` 2 | holdout |
| AC-31 | Router stand-in returns `query_votes` with `write_summary: true`; summary stand-in `model/VoteSummaryNarrative.json` = `{"output":{"markdown":"fixed"}}` | Turn `Write an executive summary of our proxy votes` | Turn `narrative` equals the summary stand-in's text; the summary stand-in was called once | holdout |
| AC-32 | Router stand-in returns `write_summary` false, question without format suffix | Turn | `narrative` null; no summary call | holdout |
| AC-33 | Question ends with `[Output format: Executive Brief]`, router returns `write_summary` false | Turn | One summary call; `narrative` set | holdout |
| AC-34 | German question `Erstelle eine Executive Summary unserer Abstimmungsergebnisse.` | The summary request | Its prompt names German as the output language and the headings `Kernaussage`, `Themen`, `Auffällige Abstimmungen`, `Entwicklung` | unit |
| AC-35 | Summary stand-in writes a number not in the result (`12345`) | Turn | `narrative_unverified` contains `12345` | holdout |
| AC-36 | Demo pack linked (AC-8), real model | Ask panel on `#/proxybeacon`, question `Write an executive summary of our proxy voting for Microsoft.` | The answer shows the four English headings in order, names Microsoft, its totals equal `query_votes` for `companies ["Microsoft"]` (65 items, 21 against management), `Notable votes` lists at least one item of the `notable` rows, `narrative_unverified` is empty | evaluator |
| AC-37 | Same, German question `Erstelle eine Executive Summary unserer Abstimmungsergebnisse für Tesla 2025.` | Ask panel | German text with the four German headings, 16 items and 7 against management | evaluator |
| AC-38 | Demo pack linked, real model | Ask `How have we voted at Microsoft?` | Scope line `Scope: MICROSOFT CORPORATION, Microsoft Corporation · all dates to today`; tiles `Total Items` 65, `Meetings` 3, `Against management` 21, `Overrides` 0; no `No rows.` | evaluator |
| AC-39 | Demo pack, real model | Ask `How often did our votes deviate from the ISS recommendation?` | The card shows the item-5 sentence | evaluator |
| AC-40 | Demo pack, real model | Ask `Where did we vote against management at Tesla in 2025?` | Scope line ends `2025-01-01 to 2025-12-31`; `Total Items` 7 when the router sets `against_management_only`, else 16 with `Against management` 7 | evaluator |
| AC-41 | Demo pack, real model | Ask `How have we voted at Zzyzx?` | Scope line `Scope: Zzyzx (no match) · all dates to today`; the line `No votes found for "Zzyzx".`; tile `Total Items` 0 | evaluator |
| AC-42 | A `query_votes` turn with `summary_only` true, empty `scope.companies` | `TurnCard` render | Scope line `Scope: all companies · all dates to today`; tiles `Total Items`, `Meetings`, `Against management`, `Overrides` in this order; text `No rows.` absent | unit |
| AC-43 | A read turn with `narrative` `## Bottom line` | `TurnCard` render | The narrative's heading is above the first tile in DOM order | unit |
| AC-44 | A read result with two `provenance.warnings` | `TurnCard` render | Two warning lines under the tiles | unit |
| AC-45 | One item with decisions `for` (decision_id `vote_a`) and `against` (decision_id `vote_b`) | `query_votes` | `against_count` 1, `for_count` 0, `total_items` 1 | holdout |
| AC-46 | Router stand-in recording calls | Turn `What is our house stance on say-on-pay and how have we voted?` | Router stand-in called once; `reason` does not start with `Fast-path` | holdout |
| AC-47 | AC-9's data | `POST /api/semantic/query/stewardship-brief` `{"companies":["Microsoft"]}` | `summary.votes_total` 3 | holdout |
| AC-48 | Any data | `query_votes` with 11 entries in `companies` | HTTP 422 | holdout |
| AC-49 | English question `Write an executive summary of our proxy votes.` | The summary request | Its prompt names English and the headings `Bottom line`, `Themes`, `Notable votes`, `Trend` | unit |
| AC-50 | A result whose `by_year` has one year | The summary request | Its prompt asks `Trend` to say that only one year is in scope and does not ask for a year-by-year comparison | unit |
| AC-51 | A `query_votes` turn with `scope.category` `SAY-ON-PAY`, dates 2026-01-01 to 2026-12-31 | `TurnCard` render | Scope line ends `· 2026-01-01 to 2026-12-31 · SAY-ON-PAY` | unit |
| AC-52 | Journey. Stack with `ARP_STANDINS_DIR`: `model/TurnRouting.json` = `{"output":{"route":"read","capability":"query_votes","args":{"summary_only":true},"standalone_question":"q","reason":"r","write_summary":true}}`, `model/VoteSummaryNarrative.json` = `{"output":{"markdown":"## Bottom line\nStand-in summary."}}`; at least one vote meeting loaded | Open `#/proxybeacon`, click `Ask ARP`, type `Write an executive summary of our proxy votes.`, press Enter; then reload the page and open the chat from `Chats` | The answer shows `Bottom line` and `Stand-in summary.` above the first tile, with a line starting `Scope:`; after the reload the same turn shows the same text | holdout |
| AC-55 | Same stand-ins as AC-31 | `POST /api/agent/turns/stream` with the AC-31 question | The final turn's `narrative` equals the summary stand-in's text | holdout |
| AC-56 | Meetings with issuer `Tesla, Inc.` only in 2024 | `query_votes` `companies: ["Tesla"], date_from "2025-01-01", date_to "2025-12-31"` | `total_items` 0, `scope.companies[0].matched_issuers` `[]`, warning `No votes found for "Tesla".` | holdout |
| AC-57 | AC-14's item | `query_votes` `against_management_only: true` | 1 row, its `against_management` true | holdout |
| AC-58 | Summary stand-in returns a model error | Turn as AC-31 | `status` `done`, `narrative` null, the read result present | holdout |
| AC-53 | `unverified_numbers("Vote on 2025-05-01: 7 items", {"n": 7})` | Call | `[]` (the ISO date is skipped) | unit |
| AC-54 | Must not change: `unverified_numbers("12 of 30", {"a": 12})` | Call | `[30.0]` | unit |

Must not change: AC-21, AC-22, AC-23, AC-27, AC-30, AC-54.
