---
type: workspace
title: Stewardship voting and engagement
description: How StewardIQ turns filings, facts and versioned voting guidelines into a vote recommendation with its reasons, how a person overrides, approves and freezes it, and how it connects to the Engagement Desk, Company 360, the VOICE rule and the Outlook and Aladdin control. ARP recommends votes and never casts one.
tags: [stewardiq, voting, proxy, guidelines, engagement, voice, aladdin, outlook]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:43:41.614Z
sources:
  - id: openwiki-source-edd7abe542636792b5512317
    resource: repo://backend/arp/domains/stewardiq/project_meetings.py
  - id: openwiki-source-7f6a944e90ebf1547ddb9ff7
    resource: repo://backend/arp/domains/stewardiq/tracker/control.py
  - id: openwiki-source-db0480814d03bcc21b7e17ed
    resource: repo://backend/arp/domains/stewardiq/tracker/meetings.py
  - id: openwiki-source-bfd858bffeb2cdca592acdc7
    resource: repo://backend/arp/domains/stewardiq/voice/rule.py
  - id: openwiki-source-b243d26ded3538989db7c820
    resource: repo://backend/arp/domains/stewardiq/vote_filings.py
  - id: openwiki-source-7c468fadfb119a570219950f
    resource: repo://backend/arp/domains/stewardiq/vote_gaps.py
  - id: openwiki-source-84ad820e93b397775668bd9f
    resource: repo://backend/arp/domains/stewardiq/vote_store.py
  - id: openwiki-source-dfd929c4d841d57c0a367245
    resource: repo://backend/arp/domains/stewardiq/vote_workflow.py
  - id: openwiki-source-7e88c2fe0186b7e18b29a7fc
    resource: repo://backend/arp/stewardship/voting_backtest.py
  - id: openwiki-source-d32c59fd418eeeed5badfcbe
    resource: repo://backend/arp/stewardship/voting_rules.py
  - id: openwiki-source-1426825785df631ad51cb7f9
    resource: repo://backend/arp/worker/tracker_control.py
  - id: openwiki-source-88eb1dea0ac872dce18b1173
    resource: repo://backend/arp/worker/vds_autoload.py
generated: { by: "claude-code", at: "2026-12-24T21:43:41.614Z" }
---

# Stewardship voting and engagement

StewardIQ recommends how to vote on each item of a shareholder meeting and keeps the record of engagements. It never casts a
vote. The rules engine is in `backend/arp/stewardship/`, everything that reads or writes the database in
`backend/arp/domains/stewardiq/`.

## From meeting to recommendation

| Step | Code | What happens |
|---|---|---|
| Meetings and own votes | `vds_load.py`, `worker/vds_autoload.py` | loads the voting files into the `vote_*` tables. The daily load runs only with `vds_auto_load` on, and refuses a file that would change stored items |
| Filings | `vote_filings.py` | job `vote_filings`: proxy statement (DEF 14A) and 10-K, later filings (DEFA14A, PX14A6G, 8-K), with a status per step |
| Facts | `vote_facts.py` | the central extraction reads the governance facts, each with its quote |
| Missing facts | `vote_gaps.py` | fetches the filings a missing fact may be in. `not_found` only when every one was read without an error |
| Evaluation | `voting_rules.py`, `vote_store.evaluate_meeting` | runs the active guidelines on every item |

## The rules engine (`voting_rules.py`)

It is made of pure functions: facts, the content of the guideline version and the meeting's context go in, a direction and
the trace of rules come out. `voting_kinds.py` sorts items into kinds, which decide what positions of the guidelines cover an item.

`_direction` takes the first step that applies: constraints, then house rules, then defaults.

- **"For" is never a fallback.** It comes from a rule that fired, and only when every required position covering the item was
  checked.
- **A missing fact gives `refer`**: the item goes to an analyst with the name of what is missing.

A version of the guidelines without a `rules` key still runs the older engine in `voting.py`.

A new version of the rules goes live only after a finished backtest of exactly that version without conflicts
(`voting_backtest.gate_message`). `vote_backtest.py` evaluates past seasons and writes no recommendation; `vote_trial.py` tries a
rule on a few items, also without writing.

## What a person does

`vote_workflow.py` holds the statuses and `vote_store.act` applies them. An analyst can ask for an override with a reason; an
approver approves or rejects it. A `refer` item needs an override before it can be approved. Approved recommendations are
final, and evaluating again skips them and items with an open override request. Each event is chained to the one before by a hash, so
`verify_audit` finds a changed entry.

`vote_shadow.freeze` stores a meeting's recommendations as a numbered version with a checksum. After the meeting `check` compares
them with filed or provider votes.

`project_meetings.py` is the view of the same meetings for the [Argus project](argus-projects.md) Proxy USA: five steps (filing, facts,
recommendation, compared, released). A release to Proxy Desk is refused while an item is open or a deviation from
the provider has no reason.

## Engagement

- **Engagement Desk** (`desk/`): the yearly list, open and closed engagements, contacts, letters, expectations, reports and the
  page Today. `goal_votes.py` shows whether our votes fit an engagement's open goal; a change goes to Proxy Desk as a
  request.
- **Company 360** (`company_360.py`): the Stewardship tab of a company, with the next meeting and the vote we expect per item.
- **VOICE** (`voice/`): `rule.py` runs 17 yes-or-no tests over the record of a goal and gives its level of influence. A
  test without data never counts as met, so the level is a minimum.
- **Outlook and Aladdin control** (`tracker/`): once an hour the worker compares engagement meetings of a watched Outlook
  calendar with the entries in BlackRock Aladdin. For a meeting without an entry it mails the lead after 7, 14 and 21 days, then
  the line manager. Mails go out only when both sides were read in the same check. Reminders are off until somebody switches them on in the settings, and nothing runs until both
  sides are set up;
  see `docs/OUTLOOK_ALADDIN.md`.

## Tests

`backend/tests/test_voting_rules*.py`, `test_voting_backtest.py`, `test_vote_*.py`, `test_voice_*.py`, `test_goal_votes.py` and
`test_tracker_control.py`, which runs against stand-ins for Outlook and Aladdin.
