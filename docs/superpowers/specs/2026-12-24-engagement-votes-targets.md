# Engagement: votes against open goals, yearly targets, two filters

Status: Approved. The owner approved the clickable prototype on 24 Dec 2026 ("Approved"); the table is approved by the building thread under the owner's standing rule after the critic's findings were fixed. The owner has not read it.
Slug: `engagement-votes-targets`
Risk: `risk:normal`. No Alembic revision, no new dependency, no change to stored rows.
Prototype: https://claude.ai/artifact/Pf42dEkvG5M7ZFX52yfrW5

## Summary

1. The page of an engagement shows how we voted, and what is recommended for the next shareholder meeting, on the topic of its goal. A vote with the board while the goal is open asks for a decision or a reason.
2. Settings gets a tab `Targets`: how many engagements we want to hold in a year, in total and per theme. The figures show them.
3. The list of open engagements gets a filter `Escalated` and `Vote to check`; the financed emissions by company get a filter `Not yet` and a button to start a Transition engagement.

Slice 1 is part 1 and the filters of the engagement list. Slice 2 is part 2 and the filter on emissions.

## Decisions

1. **Topics.** A goal and an item of a meeting belong together when they are about the same company and share a topic. The kind that `arp.stewardship.voting_kinds.classify` gives an item decides its topic:
   pay: `say_on_pay`, `remuneration_policy`, `equity_plan`; board: `director_election`; audit: `auditor_ratification`; climate: `shareholder_proposal_environmental`, `say_on_climate`; people: `shareholder_proposal_social`, and shareholder items with the category `OTHER SOCIAL ISSUES`, which `classify` calls governance; capital: `share_issuance`, `share_buyback`, `capital_structure`. Other kinds have none.
   A goal's topics come from its theme: Transition and Nature: climate; Supply Chain & Human Rights and Norm Violations: people; Financial Matters: capital. For Corporate Governance and Individual the words of the goal decide: board (`board`, `director`, `directors`, `chair`, `independence`), audit (`auditor`, `auditors`). The words for pay (`pay`, `remuneration`, `compensation`, `incentive`, `bonus`) count for every theme. Whole words, any case, of the goal's text only. `topics` stands in the order pay, board, audit, climate, people, capital. A goal without a topic (AI) and an information talk have no lines.
2. **One line per meeting.** All items of a meeting on the goal's topics are one line. Past are meetings before today (UTC) of the last 365 days with our own votes, never the filed votes of the index fund. Coming (`ahead`) is only the next meeting from today on that has such items; its recommendations count, not votes.
3. **Against the board** is any vote other than what the board recommends, `abstain` and `withhold` too; without a stored recommendation of the board it is for the item, and an `abstain` then does not count as against it. Items not voted do not count; an item without a recommendation, or with `refer`, has no recommended vote.
4. **State of a line**, the first that applies:
   `not_recommended`: a coming meeting where no item has a recommended vote. `before_goal`: the meeting is before the day the goal started (`started_at` of the current goal, which a change of its text does not move; without one, that of the engagement). `fits`: at least one item goes against the board. `explained` or `other_topic`: a person left a note. `with_board`: the engagement is closed. `to_check`: the rest.
5. **Decide**, for a coming meeting that is `to_check`. `Against the board, because the goal is open` asks the Proxy Desk to change the chosen items: the same request as `Override` there, with a reason of at least 20 characters, approved there by the same rule. ARP does not vote. The direction is `against`, or `for` where the board is against the item. An item without a recommendation, an approved one or one of a released meeting (`frozen_at` is set) is refused. `With the board all the same` keeps a reason as a note.
6. **Add reason**, for a past meeting that is `to_check`: a reason, or `Not about this goal`. A line that `fits`, is `before_goal` or `not_recommended` takes no note (409). A note is kept on the engagement and can be taken back while the engagement is open. The request, a note and taking it back each add an event to `What happened`: `Vote against the board requested`, `Reason for a vote with the board`, `Vote is not about this goal`, `Note on a vote taken back`.
7. **Escalated** is an engagement with at least one escalation step.
8. **Targets** are whole numbers from 0 to 999; empty means no target. They count what the figures count: an engagement counts once the company has answered, with one theme. Any analyst changes them. A year has a version; a stale save is refused. `themes` holds only themes with a number; `null` removes one. A past year below its target says `4 below the target`. While years are compared, only the chosen year's key figure names a target; the charts draw none.
9. A company with an open Transition engagement that has not answered yet stays under `Not yet`; starting another gives the form's existing message with the link to the open one.
10. Amber only marks a vote to check.

## Interfaces

- `GET /api/engagement/desk/engagements/{id}/votes` → `{topics, lines: [{meeting_id, day, ahead, items: [{item_id, number, text, board, vote, status}], state, note}]}`, coming first, then the newest. `vote` is our vote, or for a coming meeting the recommended one (`null` without one); `status` is that of the recommendation, `null` for past items. `note` is `{answer, text, by, at}` or `null`.
- `GET /api/engagement/desk/votes-to-check` → `{engagement_ids}` of open engagements.
- `PUT /api/engagement/desk/engagements/{id}/votes/{meeting_id}/note` `{answer: "reason" | "other_topic", text}`; `DELETE` takes it back.
- `POST /api/engagement/desk/engagements/{id}/votes/{meeting_id}/against-board` `{item_ids, reason}`.
- `PUT /api/engagement/desk/figures/{year}/targets` `{version, total, themes}`; `GET /figures/{year}` gains `targets` of the same shape.

Notes live in the engagement's `extension_metadata`, targets in the settings document of the desk.

## Not part of it

A line on Today, targets for sectors or people, linking single items by hand, changing the target path of the financed emissions.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | open Corporate Governance engagement, goal `Link 20 % of pay to targets` set 60 days ago; our vote `for` on a say-on-pay item 30 days ago, board for | `GET …/votes` | `topics` is `["pay"]`; one line, state `to_check` | holdout |
| AC-2 | the same with the vote `against` | `GET …/votes` | state `fits` | holdout |
| AC-3 | AC-1, plus a director election at the same meeting | `GET …/votes` | the line has only the say-on-pay item | holdout |
| AC-4 | AC-1, but the meeting was 90 days ago | `GET …/votes` | state `before_goal` | holdout |
| AC-5 | goal `Publish the attendance of every board member`; three director elections at one meeting, two `for`, one `against` | `GET …/votes` | one line with three items, state `fits` | holdout |
| AC-6 | Transition engagement; a shareholder item in `ENVIRONMENT OR CLIMATE`, board against, our vote `for` | `GET …/votes` | state `fits` | holdout |
| AC-7 | theme AI, goal `Publish the rules for AI`; votes on pay and directors | `GET …/votes` | `topics` and `lines` are empty | holdout |
| AC-8 | AC-1, but the only votes are filed votes of the index fund | `GET …/votes` | no lines | holdout |
| AC-9 | AC-1, but our vote was 366 days ago; the goal is older | `GET …/votes` | no lines | unit |
| AC-10 | a say-on-pay item in 20 days, recommended `for`, and one in 200 days | `GET …/votes` | one line with `ahead` true, the one in 20 days, state `to_check` | holdout |
| AC-11 | AC-10 without a recommendation | `GET …/votes` | state `not_recommended` | holdout |
| AC-12 | AC-10 | `POST …/against-board` with the item and a reason of 20 characters | the recommendation has status `override_requested` and direction `against`; the line is `fits`; the newest event is `Vote against the board requested` | holdout |
| AC-13 | AC-12 | an approver rejects the request in the Proxy Desk | the line is `to_check` again | holdout |
| AC-14 | AC-10 | the same with a reason of 19 characters; with an item of another company or topic; with an approved item | 422; 404; 409; nothing is stored | holdout |
| AC-15 | the board is against a shareholder item on climate, `against` is recommended | `POST …/against-board` | the requested direction is `for` | holdout |
| AC-16 | AC-1 | `PUT …/note` with a reason; `DELETE` it | state `explained` with `note` of text, name and time; then `to_check` and `note` null; the two newest events are `Note on a vote taken back` and `Reason for a vote with the board` | holdout |
| AC-17 | AC-1 | `PUT …/note` with `other_topic` | state `other_topic` | holdout |
| AC-18 | AC-1 | `PUT …/note` with `reason` and an empty text; for a meeting that is not in the lines | 422; 404 | holdout |
| AC-19 | a viewer | `PUT …/note`, `POST …/against-board`, `PUT …/targets` | 403 | holdout |
| AC-20 | a closed engagement with a vote with the board | `GET …/votes` | state `with_board` | holdout |
| AC-21 | three engagements: AC-1, AC-2, and AC-1 with a stored reason | `GET …/votes-to-check` | exactly the first one | holdout |
| AC-22 | two open engagements, one with an escalation step | open `#/engagements`, pick `Escalated, 1` | only that one stays; `All` shows both | unit |
| AC-23 | one engagement with a vote to check | pick `Vote to check, 1` | only that one stays, with the words `Vote to check` under its goal in amber | unit |
| AC-24 | AC-10 on the page of the engagement | press `Decide`, choose the item, `Save` | the page says `Against, waits for approval in the Proxy Desk`; after a reload too | holdout |
| AC-25 | AC-1 on the page of the engagement | press `Add reason`, write one, `Save`; press `Take back` | the reason with name and day; then `Vote to check` again | holdout |
| AC-26 | an engagement whose goal has a topic and no meeting | open its page | `No item of a shareholder meeting belongs to this goal yet.` | unit |
| AC-27 | no targets stored | `GET /figures/2026` | `targets` is `{version: 0, total: null, themes: {}}` | holdout |
| AC-28 | version 0 | `PUT …/2026/targets` with total 15 and `transition` 8; the same body again | 200 with version 1; 409 and nothing changes | holdout |
| AC-29 | AC-28 | `GET /figures/2026`; `PUT …/2026/target`; change the settings of the desk; `GET /figures/2026` | `target` and `version` are those before AC-28; afterwards `targets` is still that of AC-28 | holdout |
| AC-30 | nothing | `PUT …/targets` with -1, 1000, 1.5 or an unknown theme | 422 | holdout |
| AC-31 | 11 engagements in 2026, total 15 | open the figures of 2026 | the key figure reads `11 of 15` and `4 to go until the end of the year`; with total 11: `target reached` | unit |
| AC-32 | the same | look at `Engagements in the year` and `By theme` | a dashed line at 15 named `Target`; per theme with a target a second mark, and `6 of 8` in the table; a theme with target 2 and no engagement has a row `0 of 2` | unit |
| AC-33 | no target | open the figures | as before this spec | unit |
| AC-34 | the page Companies with its charts of the list | look at `By theme` | no target, as it counts companies | unit |
| AC-35 | Settings, tab `Targets` | set the total to 15, `Save`, reload | 15 is there, next to the number so far; a past year can be picked | holdout |
| AC-36 | 3 companies with emissions, 1 under Transition engagement | open `Financed emissions by company`, pick `Not yet, 2` | the two others, the largest first | unit |
| AC-37 | AC-36 | press `Start engagement` on one | the form `New engagement` with the company and the theme Transition chosen, also when the list has it on another theme; a viewer sees no button | unit |
| AC-38 | AC-10, the meeting is released | `POST …/against-board` | 409; the recommendation is unchanged | holdout |
| AC-39 | AC-10 with the direction `refer`; AC-11 | `GET …/votes`; `POST …/against-board` for the item without a recommendation | state `not_recommended`; 409 | holdout |
| AC-40 | AC-1 with the vote `abstain` | `GET …/votes` | state `fits` | holdout |
| AC-41 | AC-4 with the vote `against` | `GET …/votes` | state `before_goal` | holdout |
| AC-42 | a Transition goal `Link pay to emissions` | `GET …/votes` | `topics` is `["pay", "climate"]` | holdout |
| AC-43 | Supply Chain & Human Rights; a shareholder item in `OTHER SOCIAL ISSUES`, our vote `against`, board against | `GET …/votes` | `topics` is `["people"]`; one line, `to_check` | holdout |
| AC-44 | an information talk on Transition; votes on climate items | `GET …/votes` | `topics` and `lines` are empty | holdout |
| AC-45 | AC-10 with the meeting today | `GET …/votes` | `ahead` is true | unit |
| AC-46 | AC-10 on the page of the engagement | press `Decide`, choose `With the board all the same`, write a reason, `Save`, reload | the reason with name and day; the recommendation is still `for` | holdout |
| AC-47 | AC-1 on the page of the engagement | press `Add reason`, choose `Not about this goal`, `Save`, reload; press `Take back` | `Not about this goal`; then `Vote to check` | holdout |
| AC-48 | an engagement with a note on a vote | close it; `PUT` and `DELETE` a note; open it again; `DELETE` the note | 409 twice, the note stays; then 200 | unit |
| AC-49 | a past meeting with a pay item without a recommendation of the board | our vote is `abstain`; our vote is `against` | `to_check`; `fits` | unit |
| AC-50 | AC-2 | `PUT …/note` | 409, no note | unit |

Must not change: the target path of the financed emissions (AC-29), the figures without targets (AC-33), the rules of approval in the Proxy Desk (AC-12, AC-13).
