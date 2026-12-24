# Home and Inbox as one list of tasks

Status: The owner approved the prototype. The project coordinator approved this text (at 359c2f3) under the owner's standing delegation on
2026-12-23; the five points of the independent review were added after that. Look and wording: the prototype the owner approved on 2026-12-23
(https://claude.ai/artifact/6urzt7NqppzfEQvWhLXkkQ, 45 screens), with the landing page added the same day.
Slug: `home-inbox-tasks`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency.
Size: `M`, two slices, one PR each: 1 (server: tasks, decisions, reopen) → 2 (Home, Inbox, landing page). Each PR says
`Spec: home-inbox-tasks` and lists its rows in a line `Rows: AC-…`.

## Summary

Today Home counts kinds, the Inbox mixes single items with links to other pages, and the landing page, the rail and Home
each count for themselves. New: one server list of **tasks**. A task is what a person would call one job ("Electrolyser
makers, 11 companies"), it has **parts** (each company), and every part is decided in the Inbox's right panel, one after
the other. Home shows the five most urgent tasks, the rail and the landing page show the same number.

## Terms

- **Task**: one row of the Inbox. **Part**: one decision in it. A task disappears when its last open part is decided.
- **For you** and **Waiting for others**: which list an open part is in, see "Who sees what". A task whose parts split
  appears in both lists, each with its own count. A person with `approves_own` (dev sign-in) never waits for others.
- **Reopen**: take one's own last decision on a part back. The part has the state it had before.

## Slice 1: the server

Router `arp/api/routers/inbox.py`, prefix `/api/inbox`, helpers in `arp/api/inbox/`. The orchestration over several
domains lives in the API layer; each decision goes through the function that decides it today, so its rules (roles, second
reviewer, etag, four eyes) stay where they are and their refusals keep their status and text. Reads need a signed-in
user, writes `analyst`.

### Sources

`N` in a title or reason is a number. `2p` = the reason reads as given for signed-in people; with `approves_own` it is `You decide this alone.`

| Source | Task id | Task per | Workspace | Title | Why | Unit |
|---|---|---|---|---|---|---|
| Open items `value`, `conflict` | `values:<run_id>` | run | Argus View | `params.schema_name` | ARP is not sure about these values | value/values |
| Open items `other` of a theme run | `theme:<run_id>` | run | Theme Lab | `params.theme_name` | Does each company belong to the theme? | company/companies |
| Open items `sector_code` | `items:sector_code:<run_id>` | run | Theme Lab | Industry codes | Is each code right? | company/companies |
| `identity` | `items:identity:<run_id>` | run | Data Hub | Company identities | Is this the right company? | company/companies |
| `security` | `items:security:<run_id>` | run | Data Hub | Securities without a company | Which company issued them? | security/securities |
| `barrier_cell` | `items:barrier_cell:<run_id>` | run | Design Studio | Barrier ratings | A person confirms each rating | rating/ratings |
| `quarantined_document` | `items:quarantined_document:<run_id>` | run | Argus View | Reports held back | ARP could not trust the text | report/reports |
| `discovered_document` | `items:discovered_document:<run_id>` | run | Data Hub | Reports ARP found | Does each report belong to the company? | report/reports |
| `no_documents` | `items:no_documents:<run_id>` | run | Data Hub | Companies without a report | ARP found nothing for them | company/companies |
| `restatement_candidate` | `items:restatement_candidate:<run_id>` | run | Argus View | Restated values | A newer report gives another value | value/values |
| `other` of any other run type | `items:other:<run_id>` | run | Argus View | Reports ARP could not read (transition plan run: Transition plan answers) | A person looks at each | item/items |
| Ontology actions `PENDING_APPROVAL` | `action:<action_id>` | action | Data Hub | `<Kind>: <company_id or target id>`; kind: the enum without `propose_`, spaces for `_`, first letter upper (`Fact correction`) | the rationale | none |
| Runs `failed`, created in the last 7 days, not dismissed | `run:<run_id>` | run | the workspace of the run type, else Agent ARP | schema name, theme name, else the run type with spaces, first letter upper | `The run stopped after N of M companies` (N = `completed_count`), N = 0: `The run failed` | none |
| StewardIQ `vote_override` | `steward:vote_override:<ref>` | item | StewardIQ | `Vote recommendation for <company>` | 2p: `<override_by> changed it, a second person decides` | none |
| Vote recommendations nobody has rated yet (those `ballots` of `GET /api/waiting` counts, without the changed ones) | `ballots:<meeting_id>` | meeting | StewardIQ | `Votes at <company>` | `<n> to decide, <m> to confirm`, a part with 0 left out; to decide = the policy gives no direction (`refer`) | vote/votes |
| `guideline_version` | `steward:…` | item | StewardIQ | its title in `GET /api/stewardship/review-queue` | 2p: `New version, a second person releases it` | none |
| `outreach_draft` | `steward:…` | item | StewardIQ | `<Type> to <company>` (`Letter to Hafenbank`) | 2p: `A second person reads it before it goes out` | none |
| `client_exception` | `steward:…` | item | StewardIQ | its title there | 2p: `A second person decides` | none |
| `triage_item` | `steward:…` | item | StewardIQ | its title there | its `category_label` | none |
| RFP questions `drafted` or `edited` with an answer | `rfp:<project_id>` | project | Agent ARP | `RFP of <investor>` | 2p: `A second person approves each answer` | answer/answers |
| Sent back (below) | `returned:<n>` | record | that of the part | `Sent back: <part title>` | the reason | none |

A run without a schema or theme name uses its run type in words. Rows for data the app does not have yet (a data state to
release, letters after votes against, duplicate companies) are **not** listed; the builds that bring them add their source here.

### Who sees what

For each open part: which list, and what the panel offers. The first match counts, in this order: wrote it, decided first,
one of the two who disagree, role too low, may decide. A `returned` task belongs to its addressee, whatever their role.

| Part and viewer | List | Buttons | `note` |
|---|---|---|---|
| The viewer may decide it now | `you` | as below | none |
| The viewer's role is too low (viewer; analyst where an approver is asked: escalated or disagreed items, all of StewardIQ, RFP, ontology actions, held reports, a second review of a rating change) | `you` | none | `You can read this. Only people with the role “Approver” decide.` (`“Analyst”` for a viewer where an analyst may decide) |
| The viewer wrote it (`authors` of the StewardIQ queue, which for a vote override holds its evaluator too; last editor of an RFP answer; the proposer of an action, who neither approves nor rejects it here; a fact the viewer entered for a barrier rating) | `waiting` | none | `You wrote this. A second person decides.` |
| `ballots`: the viewer may decide it, but only in Proxy Desk, next to the filing | `you` | none | `Decide these in Proxy Desk, next to the filing.` |
| Review item `first_done`, first decision by the viewer | `waiting` | none | `You decided first. A second person confirms.` |
| Review item `disagreed`, the viewer is one of the two | `waiting` | none | `Two people disagree. A third person decides.` |

With `approves_own` the last three rows do not apply. `can_decide` of a task is true when at least one open part of it in `you` has buttons.

### Decisions

| Source | Buttons (verb → label after) |
|---|---|
| value, restatement_candidate | Approve (`approve` → Approved), Change (`change` → Changed), Reject (`reject` → Rejected) |
| conflict | Take the new value (`approve` → Changed), Keep the old value (`reject` → Kept) |
| theme, verdict include or exclude | Approve, Change, Reject |
| theme, verdict uncertain | Belongs, Does not belong (both `change` with that `value`) |
| sector_code, identity, security | Approve, Change, Reject |
| barrier_cell, quarantined_document, discovered_document, other | Approve, Reject |
| no_documents | Approve |
| action | Approve, Reject |
| run | Try again (`retry` → Started again), only when the run can be resumed; Dismiss (`dismiss` → Dismissed) |
| vote_override, triage_item, outreach_draft, RFP answer | Approve, Send back (`send_back` → Sent back) |
| guideline_version | Release (`approve` → Released), Send back |
| client_exception | Adopt (`approve` → Adopted), Decline (`reject` → Declined) |
| returned | Got it (`got_it` → Read) |

**Second person on a value, code or company the first person corrected** (`first_done`): the part shows the fact `Changed to`, the first
person's value, and the section `Reason for the change`, and `approve` confirms that correction (today's "Agree": the same correction is stored as the
second review, label `Approved`). After any other first decision the part has the fact `First decision` with its label; `approve` and `reject` mean what they say,
and one that differs makes the item `disagreed`. Where today's rule hides the first decision (`blind_for`: high risk, the second
person is not an approver), the part, the list and the buttons do not show it, and `approve` means ARP's value.

A reason is needed for `change`, `reject` and `send_back`, except on a conflict and an action, and for `approve` of an
outreach draft with open style flags (the flags are a section of the part; the reason is today's note). Without one: 422 `Write a reason`.

### Routes

- `GET /api/inbox` → `{"you": [Task], "waiting": [Task]}`. Task: `id`, `title`, `why`, `workspace`, `open` (open parts in
  this list), `unit` (`[one, many]` or null), `due` (date or null), `since` (time or null), `can_decide`, `waits_for`
  (`waiting` only, else null: `A second person`), `withdraw` (`waiting` only, else false), `href` (the page in the workspace that shows it).
  Order: tasks with a `due` first, earliest first; then `since`, newest first; without `since` last; ties by `id`.
  `due`: `vote_override` the day of `cutoff_at` if stored, else the meeting date; `rfp` the project's due date; `ballots` the day of `cutoff_at` if stored, else the meeting date, null once that day has passed; else null.
  `since`: items and runs the run's `created_at`; the others when the thing was written, null if not stored.
- `GET /api/inbox/task?id=` → `{"id", "title", "workspace", "unit", "href", "columns": [text], "parts": [{"key", "cells": [text], "status", "label"}]}`.
  `status` is `open`, `waiting` or `done`; `label` the label after the decision, else null. All parts of the
  task are returned, decided ones too, in a fixed order (that of the source), so a position does not move while deciding.
  Columns: values and restated values `Company`, `Field`, `Value`; theme `Company`, `ARP proposes`, `Confidence`; others `Item`. Unknown id → 404.
- `GET /api/inbox/part?task=&key=` → `{"title", "facts": [{"label", "value"}], "sections": [{"title", "lines": [text]}],
  "quotes": [{"text", "place"}], "buttons": [{"verb", "label", "value", "reason": bool}], "change": Change | null, "note",
  "decided": {"label", "reason", "reopen": bool, "at"} | null, "etag", "href"}`. A task without parts of its own has the one key `-`. So has `ballots`: its part lists the waiting votes in the sections
  `The policy leaves these to you` and `Proposed by the policy, to confirm`, and `open` counts them.
  `place` is `Page 102`, else the document's title, else empty. Unknown task or key → 404.
  `Change` = `{"kind": "choice" | "text", "options": [text], "value", "unit", "share": bool, "quote": bool}`. `share`: when `Belongs`
  is chosen, ask for the share of business. It is true when the verdict is uncertain or the exposure is none. `quote`: the
  part has no quote, so the form asks for the sentence right away.
- `POST /api/inbox/decisions` `{"task", "key", "verb", "reason", "value", "share", "quote", "etag"}` →
  `{"label", "reopen": bool, "waiting": bool, "note", "at"}`. `waiting`: somebody else still has to decide; `note` then says who:
  `A second person confirms.` or `Two people disagree. A third person decides.`, else null. `at`: the time of the decision, which `reopen` takes. A verb the part does not offer
  the viewer: 403 with the part's `note` when it has one, else 422 `Not possible here`.
- A decision is checked in this order: signed in as analyst (403), known task and key (404), etag (409), verb offered (403 or 422), then reason, share and quote (422).
- **etag**: every part has one, a hash of what the panel shows and of the part's state. Missing or not the current one → 409
  `This changed in the meantime. Check it again.` Only a stale part gives this text; every other refusal keeps the text of today's function, except the three below.
  For review items the check holds until the decision is stored (run lock), so nobody confirms a decision they did not see.
- **Change on values and restated values** sends `value` as the corrected value, the unit and period stay, with the part's first quote as
  citation, or with `quote`, which is searched in the item's documents in their order. Refusals: a number that is not in the
  quote → 422 `This number is not in the quoted sentence. Paste the sentence that states it.`; a pasted sentence that is in no document → 422
  `This sentence is not in the report. Copy it exactly.`; neither → 422 `Paste the sentence that states it.` Reason codes: change
  `wrong_value`, reject `other`; the reason is the comment.
- **Change on a theme part**: `Belongs` = today's `edit` with a tier, `Does not belong` = `edit` with tier `None`. Tier: from `share`, else from ARP's
  exposure: `Almost all` = High (pure_play), `Large` = Medium (significant), `Small` = Low (minor). Asked for and missing → 422 `Choose the share of business`.
- **Change on codes and identities**: one text field. sector_code: the ISIC code; security: the LEI; identity: a 20-character LEI, else digits only =
  CIK, else the website.
- **RFP**: `approve` confirms the flags that the part shows in the section `Check before you approve`.
- `retry` = today's resume; `dismiss` hides the failed run for everyone until it is started again. Both need an analyst.
- **Send back** stores who, when, the reason and what was decided on (`app_documents`, namespace `inbox_returned`). A sent back
  vote override also is today's reject of the override; an own policy also leaves the release. `reject` of a client exception stores the same record.
  While the content is the same the part is in nobody's list. Content: draft = its text; triage item = its title and detail; RFP answer = its answer; guideline = its release time;
  so a new text, a new answer or a new release brings it back. The record ends as well when the source item is decided on another page.
  Its authors get a `returned` task; without an author who can sign in the person who sent it back gets it. `got_it` ends the task for the person who
  presses it; the part itself stays out of the other lists until its content changes. A new override on the same recommendation ends it for all.
- `POST /api/inbox/reopen` `{"task", "key", "at"}` → 204. `at` (optional) names the decision; when it is no longer the last live one: 409 `This changed in the
  meantime. Check it again.`, so a double click takes back one decision. Only for the person whose decision on the part is the last live one, else 403
  `Only the person who decided this can open it again`.
  - Review items: a new row in `review_decisions`: `decision` `escalate`, `step` `reopen`, the person, the time, no reason code or snapshot. The
    fold skips it together with the last live row before it, so the item has the state it had before that decision. The
    company data goes back with it: the facts this decision wrote are closed, and the versions it had closed or replaced (computed values too) are current again, as new versions. A fact that something else
    has replaced since stays. The gold case of a confirmed correction goes when the confirmation is taken back. No decision row is changed or deleted.
    `ItemState.rows` holds the live rows only. A **final** decision on `barrier_cell`, `quarantined_document`, `discovered_document` or `no_documents` → 409 below; while it is `first_done` it is reopened like any other.
  - Outreach draft approved and not sent → draft. Sent back vote override → `override_requested` as before, with a new audit
    event `reopen`; not when the meeting is frozen or the recommendation changed since. RFP answer → the status it had before (`drafted` or `edited`), last editor unchanged, its library entry retired as an edit does today, a renewed entry gets its old dates and owner back; 409 when the answer was edited or
    approved by somebody else since. Dismissed run → listed
    again. Sent back → the record goes, an own policy is released again with its old time.
  - Everything else (approved vote recommendation, released policy, adopted or declined exception, ratified triage item, action, retried run, sent draft, frozen meeting) → 409
    `Already used elsewhere. Change it in <workspace>.`
- `POST /api/inbox/withdraw` `{"task"}` → 204, for the viewer's own waiting work: review items = reopen of each of the
  viewer's first decisions that still waits (`first_done`; a disagreement is not withdrawn); vote override (`override_by` is the viewer) = `evaluated` or `refer` as today's reject, with
  audit event `withdraw`; own policy = leaves the release. All others have `withdraw: false` and answer 409 as above.
- `GET /api/inbox/done` → `{"rows": [{"task", "key", "title", "workspace", "label", "reason", "at", "reopen", "note"}]}`:
  the viewer's own live decisions, newest first, at most 200. `title` is the part's title, for a task without parts the task's. `reason` is the reason; a change puts the
  new value before it (`Belongs. Builds them`). Review items come from `review_decisions`, wherever they were
  decided; the others from a record the Inbox writes (namespace `inbox_decisions`), so a StewardIQ decision made on its own
  page is not listed. When `reopen` is false `note` is the 409 text, or `Somebody else decided after you.`

`item_state` (`arp/core/review_state.py`), `latest_decisions` and the item list (`arp/review/items.py`, which today calls an
`other` item final as soon as it has a row) use the live rows, and so does every reader that asks whether an item is decided:
`extraction/run_outputs.py`, `argus/ledger.py`, `argus/rows.py`, `research_desk/turn.py`, `observations.rejected_before`, the golden-set export. Review analytics, reviewer quality and the run review do not count `reopen` rows.

## Slice 2: Home, Inbox, landing page

`lib/inbox.ts` and `useInbox.ts` read `GET /api/inbox`; their row builder and per-kind counts go. After every decision
in any workspace (`arp:decided`) and every 30 s the list is read again.

**Home** (`#/home`), headline `Good morning, <name>` as today, then:

1. `Needs your decision <n>`: table `Task` (title, below it `why`), `Workspace`, `Open` (`11 companies`, without a unit `1`), `Due`
   (`29 Dec`, amber); the first five tasks; more than five → link `All <n> in the Inbox`. A row opens `#/inbox?task=<id>`.
   None: `Nothing waits for you.` Failed: `The decisions could not be loaded`, `The rest of ARP still works.`, `Try again`.
   Loading: five grey rows of the final height.
2. `Workspaces`: the five, each with the sentence below, then `<n> waiting` (amber, tasks of `you`) and `<n> running`.
   Argus View "Extract cited data points from reports and score them."; Theme Lab "Research themes and find the companies
   behind them."; StewardIQ "Engage companies, vote, and track what they promise."; Design Studio "Look up standards and
   build the schemas ARP reads with."; Data Hub "Load feeds, keep the data and the list of companies."
3. `Runs today`: running runs (title, workspace, blue bar, `25 of 40 companies`), then runs that completed today
   (local day): `Finished 09:40`, `Open result`. None: `No runs today.` No remaining time: ARP does not know it.
   When the runs cannot be read: `Runs could not be loaded` and `Try again`; the last answer stays.

**First day**: no run and no task and no portfolio → headline `Welcome, <name>` (dev: `Welcome`) and `Start here` with three steps instead of
1 and 3: `Load your holdings` → `Open Feeds` (`#/feeds`), `Read your first reports` → `Start a run` (`#/argus`), `Define a theme` → `New theme` (`#/rdLab`).

**Inbox** (`#/inbox`), tabs `For you <n>`, `Waiting for others <n>`, `Done` (kept in the address as `tab=`), search and a list window of fixed
size that scrolls inside. Columns: For you `Task`, `Workspace`, `Open`, `Due`, `Since`; Waiting `Task`, `Workspace`,
`Waits for`, `Since`; Done `Task`, `Workspace`, `Decision`, `When`. Search covers all columns. Nothing is chosen on
open. `?kind=`, `?item=` and `?action=` of old links open the Inbox without a choice.

The panel of a chosen task: headline = task title; `‹ 1 of 11 ›` and `Show as a list` (more than one part); part title,
facts, sections, quotes (a light paper box each); at the foot the buttons and `Open in <workspace>`.

- After a decision the next open part shows at once, with a line `<part>: Approved` and, where `reopen` is true, `Undo`. `Undo` = reopen, and the
  part is shown again. When the decision waits for a second person the line says `Approved, a second person confirms`.
- Reject, Send back, Decline and Change open a form at the foot; its button is disabled until the reason is filled.
- Labels of the reason field: `Why do you reject this?`, `Why do you send this back?`, `Why do you decline this?`, `Reason` (change), `Why is this fine?` (style flags).
  Of the change field: `Right answer` (theme), `Right value` plus ` in <unit>`, `Right code`, `Right LEI`, `Right website, CIK or LEI`; `Share of business`; `Sentence from the report`.
- Section titles: `Why`, `Why it waits`, `From the report`, `Reason for the change`, `What changes`, `Text`, `Answer`, `Source`, `Check before you approve`.
- Empty: For you `Nothing waits for you.` with `Back to Home`; Waiting `Nothing of yours waits for someone else.`; Done `You have not decided anything yet.`; a search without a match `Nothing found`.
- After the last part: `All done`, one line per decision kind with its count, `Next task` and its title, or `Back to Home`.
- `Show as a list` replaces the task list by the parts with search and status; `Back to all tasks` returns.
- Done: the decision, by whom, when, workspace, reason, `Open again` (or the note).
- Waiting: what waits since when; `Withdraw` where `withdraw` is true.
- Keys `J`/`K` next/previous task (in the panel's list: part), `A` the first button, `R` the refusal, as today without effect while typing. `O` (Override) opens Change.
- A refusal by the server shows its text above the buttons; nothing is lost from the form. On a stale etag the part is read
  again and the line says `This changed in the meantime. Check it again.`

**Landing page** (`#/welcome`): `Review what waits <n>` counts the `you` tasks; the five workspace lines use Home's
sentences. Layout, headline and Orb stay (spec `linear-a-brand`).

**Texts not listed here** are the prototype's (`ARP could not decide. What is right?`, `ARP found no sentence about this.`, the sentence under each step of the
first day, the load error of the Inbox `The Inbox could not be loaded`). A decided part reached with the arrows shows the decision, its reason and `Open again`. Key `A` on a
button that needs a reason opens its form and sends nothing.

**Look**: `DESIGN.md`. Amber = a person must act, blue = work running or changed by a person, green = approved, grey = settled.
390 px: Home shows four tasks, the tables keep `Task` and `Open` (Done: `Task`, `Decision`), the panel covers the page.

## Defaults taken

- A person who may not decide still sees the task and counts it: they can read it and tell somebody.
- The rail's number counts tasks, not parts. Argus View's own `values` number is unchanged.
- The pages that list the same items today (StewardIQ Review, Argus Review, RFP) stay as they are. A part that was sent back still shows
  there, because only the Inbox knows the record.

- In the Inbox only an approver decides a held report; in Argus Review an analyst may still reject one.
- An approved vote recommendation stays final, as today (state rule V1), so the Inbox offers no Undo after that approval.

## Superseded rows

- `research-workbench`: AC-10, AC-14, AC-15, AC-16, AC-17, AC-18, AC-20, AC-71, AC-72 (old Inbox table, chips and keys);
  AC-11 and AC-13 as far as they read `Running now`.
- `linear-a-brand`: AC-7a and AC-14a (the number comes from `GET /api/inbox`), AC-23, AC-23b, AC-24, AC-25, AC-25b, AC-25c, AC-25d, AC-26, AC-27a,
  AC-27e (`Runs today` replaces `Running now`), AC-28, AC-28b, AC-34. AC-30d keeps its rule with the new table.
- `frontend-polling`: AC-2, AC-10 and AC-3 as far as they count `GET /api/review/items`: Home and the Inbox send `GET /api/inbox` instead (one on a route change, one on
  `arp:decided`, every 30 s; Home within 60 s: at most 8 requests in all). AC-5, AC-20 and AC-21 read `Runs today` for `Running now`, AC-20 its new text.
- `flat-panes` AC-17 as far as it reads the Inbox's panel.

## Acceptance

"Users" are those of `config/users.e2e.json` (`approver1`, `approver2`, `analyst1`, `viewer1`). "Theme run T": a completed run of type `theme` with `params.theme_name` `Heat pumps` and
three open queue items `c1:a` (verdict include, exposure significant, confidence 0.6), `c2:a` (uncertain, exposure none), `c3:a` (include, minor).
"Value run V": a completed extraction run with `params.schema_name` `Capex facts` and two open value items, not high risk, first audit passed,
item keys outside the second-review sample of 10 %, each with a grounded quote. The database may hold other data: a row speaks only of the tasks and decisions it made.
Unless a row says otherwise requests are signed in as `approver1` and a decision sends the part's current `etag`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|---|-------|------|--------------------------|------------|
| AC-1 | 1 | T and V | `GET /api/inbox` | `you` has one task `theme:<T>` (title `Heat pumps`, workspace `Theme Lab`, open 3, unit `["company","companies"]`, `due` null, `can_decide` true) and one `values:<V>` (`Capex facts`, `Argus View`, open 2, `["value","values"]`); `waiting` has neither | holdout |
| AC-2 | 1 | T; RFP project of investor `Northfield`, due 2027-01-08, one of `Southfield`, due 2027-01-05, each with one drafted answer | The same | `RFP of Southfield` comes before `RFP of Northfield`, both before `Heat pumps`; `due` is the project's date | holdout |
| AC-3 | 1 | A failed theme run created 2 days ago, 12 completed and 1 failed of 40 companies; one failed 8 days ago | The same | A `run:` task for the younger with `why` `The run stopped after 12 of 40 companies`; none for the older | holdout |
| AC-4 | 1 | T | `GET /api/inbox/task?id=theme:<T>` | `columns` `["Company","ARP proposes","Confidence"]`; three parts in queue order, all `open`; the last two cells of `c1:a` are `Belongs`, `60 %`, the second of `c2:a` `Not clear` | holdout |
| AC-5 | 1 | T | `GET /api/inbox/part` for `c1:a` | Facts contain `ARP proposes`/`Belongs`, `Share of business`/`Large`, `Confidence`/`60 %`; button labels `Approve`, `Change`, `Reject` | holdout |
| AC-5b | 1 | T | The same for `c2:a` | `Share of business`/`Not known`; buttons `Belongs` and `Does not belong`, both verb `change`, `reason` true; `change.share` true | holdout |
| AC-6 | 1 | V, an item with a grounded quote on page 3 | `GET /api/inbox/part` | `quotes[0].place` is `Page 3`; facts contain labels `Company` and `Value`; `change.kind` `text`, `change.quote` false | holdout |
| AC-6b | 1 | A signed-in user | `GET /api/inbox/task?id=theme:nope`; `POST /decisions` with verb `got_it` on `c1:a` of T | 404; 422 `Not possible here` | holdout |
| AC-7 | 1 | T | `approve` on `c1:a` | 200 `{"label": "Approved", "reopen": true, "waiting": false}`; the task's open is 2; `GET /api/themes/runs/<T>/review-queue` lists `c1:a` under `decided` with decision `approve` | holdout |
| AC-8 | 1 | T | `change` on `c2:a`, value `Belongs`, share `Small`, reason `Builds them` | Label `Changed`; the stored decision is `edit` with `edited_value.value` `Low` and comment `Builds them` | holdout |
| AC-8b | 1 | T | The same without `share` | 422 `Choose the share of business`; the part is open | holdout |
| AC-9 | 1 | T | `reject` on `c3:a` with reason `" "` | 422 `Write a reason`; the part is open | holdout |
| AC-10 | 1 | V | `change` on an item to a number in its first quote, with a reason | 200, label `Changed`, `waiting` true | holdout |
| AC-10b | 1 | V | `change` to a number that is not in the quote | 422 `This number is not in the quoted sentence. Paste the sentence that states it.` | holdout |
| AC-10c | 1 | V | The same with a `quote` that no document of the item has | 422 `This sentence is not in the report. Copy it exactly.` | holdout |
| AC-10d | 1 | An open `conflict` item | Its part; `reject` without a reason | Button labels `Take the new value`, `Keep the old value`; 200, label `Kept` | holdout |
| AC-10e | 1 | After AC-10 | The part as `approver2`, then `approve` | Facts contain `Changed to` with the new number; 200, `waiting` false, the item's state is `second_done` and its effective decision the correction | holdout |
| AC-10f | 1 | AC-10e on a high-risk field, second person an analyst | The part | No fact `Changed to`, no `First decision`, no section `Reason for the change` | unit |
| AC-11 | 1 | After AC-10 | `GET /api/inbox` as `approver1` | `values:<V>` is in `you` with open 1 and in `waiting` with open 1, `waits_for` `A second person`, `withdraw` true | holdout |
| AC-11b | 1 | After AC-10 | The same as `approver2` | `values:<V>` is in `you` with open 2 and not in `waiting` | holdout |
| AC-11c | 1 | A value item two people decided differently | The task and the part as one of the two, then as an uninvolved approver | `waiting`, no buttons, note `Two people disagree. A third person decides.`; then `you` with buttons | holdout |
| AC-12 | 1 | After AC-10 | `approver1` `POST /withdraw` for `values:<V>` | 204; it is not in `waiting` and has open 2 in `you` | holdout |
| AC-13 | 1 | AC-7 | `reopen` of `c1:a` | 204; the task's open is 3; `c1:a` is under `pending` of the theme's review queue | holdout |
| AC-13b | 1 | AC-13 | Read table `review_decisions` for `c1:a` | Two rows; the first is the approval, unchanged; the second has `row.step` `reopen` | holdout |
| AC-14 | 1 | AC-7 | `reopen` of `c1:a` as `approver2` | 403 `Only the person who decided this can open it again` | holdout |
| AC-14b | 1 | An item `approver1` approved, reopened with its `at` | `reopen` with the same `at` again | 409 `This changed in the meantime. Check it again.`, no new row | holdout |
| AC-15 | 1 | V, an item corrected by `approver1`, confirmed by `approver2` | `reopen` as `approver2`, then `GET /api/review/items?run_id=<V>` | The item's state is `first_done` | holdout |
| AC-15b | 1 | A value item approved for good, then rejected in a new round for good | `reopen` of the rejection | The item is final with decision `approve`, and its fact in `company_facts` is current with status `approved` | unit |
| AC-15c | 1 | A value item approved, then reopened | The run's export | Its `review_status` is the one before the approval | unit |
| AC-15d | 1 | A value item with a pending fact | Approve, reopen, reject (each final) | After the reopen the fact is current as `pending_review`; after the rejection no fact of the key is current | unit |
| AC-15e | 1 | The same | Correct, reopen, reject | The corrected value is not current | unit |
| AC-15f | 1 | A conflict on an accepted fact | Take the new value, reopen, keep the old value | The accepted value is current again after the reopen and after the last step | unit |
| AC-15g | 1 | A computed value made from a value that was rejected for good | Reopen of the rejection | The computed fact is current again | unit |
| AC-16 | 1 | State model `review_item` with the action reopen | Any sequence of decisions and reopens | R8: the state after a reopen equals the state before the decision it takes back, and no row is changed or removed | unit |
| AC-17 | 1 | An outreach draft written by `analyst1` | `approver1` `send_back`, reason `Name the vote`; `GET /api/inbox` as `approver1` and `approver2` | Neither has the draft in a list, nor a task titled `Sent back: …` for it | holdout |
| AC-17b | 1 | The same | `GET /api/inbox` as `analyst1` | A task with title starting `Sent back: ` and `why` `Name the vote`; `got_it` on it removes it | holdout |
| AC-18 | 1 | AC-17 | `analyst1` edits the text (`PUT /api/stewardship/drafts/<id>`) | `approver1` has the draft in `you` again; `analyst1` has it in `waiting` and no `Sent back` task | holdout |
| AC-18b | 1 | AC-17 | `approver2` approves the draft on its own route | `analyst1` has no `Sent back` task | holdout |
| AC-18c | 1 | A drafted RFP answer without a last editor | `send_back` as `approver1` | `approver1` has the `Sent back` task | holdout |
| AC-18d | 1 | An outreach draft with an open style flag | Its part; `approve` without and with a reason | The `Approve` button has `reason` true; 422 `Write a reason`; 200 | holdout |
| AC-19 | 1 | A recommendation (`against`) with an override to `for` requested by `analyst1`, meeting 2027-01-05, no cutoff | Task and part | `due` `2027-01-05`; facts contain `Policy says`/`Against`, `Changed to`/`For` | holdout |
| AC-19b | 1 | The same | `approve`, then `reopen` | Status `approved`, and the decision's `reopen` is false; 409 `Already used elsewhere. Change it in StewardIQ.`, still `approved` | holdout |
| AC-20 | 1 | The same override, open | `send_back` with a reason, then `reopen` | `evaluated` with `against`, then `override_requested` with `for`; `GET /api/stewardship/voting/audit/verify` has `valid` true | holdout |
| AC-20b | 1 | The same, open | `withdraw` as `analyst1` | `evaluated` with `against`; the task is in nobody's list | holdout |
| AC-20c | 1 | State model `vote_recommendation` with reopen and withdraw | Any sequence | V7: reopen restores the row before the send back, and the audit chain stays valid; V1 to V6 hold unchanged | unit |
| AC-20d | 1 | An ontology action proposed by `approver1` | Task and part as `analyst1`, `approver1`, `approver2` | `you` without buttons; `waiting` without buttons; `you` with `Approve` and `Reject` | holdout |
| AC-21 | 1 | A failed run (AC-3) | `dismiss`, `GET`, `reopen`, `GET` | Not listed after the first, listed after the second | holdout |
| AC-21b | 1 | A failed run of type `transition_plan` | Its part | Only the button `Dismiss` | holdout |
| AC-22 | 1 | A guidelines version by `analyst1` waiting | `approve`, then `reopen` | Label `Released`, the version is active; 409 `Already used elsewhere. Change it in StewardIQ.` | holdout |
| AC-23 | 1 | T, as `viewer1` | Task and part `c1:a` | The task is in `you` with `can_decide` false; `buttons` `[]`, `note` `You can read this. Only people with the role “Analyst” decide.` | holdout |
| AC-23b | 1 | The same | `POST /decisions` | 403 | holdout |
| AC-24 | 1 | An RFP answer edited last by `approver1` | Task and part as `approver1` | In `waiting`, not in `you`; `buttons` `[]`, `note` `You wrote this. A second person decides.` | holdout |
| AC-24b | 1 | AC-24's answer | `approve` as `approver2`, then `reopen` | The question is `approved`, then `edited`; the library entry the approval made is `retired` | holdout |
| AC-24c | 1 | AC-24's answer approved by `approver2`, edited by `analyst1`, approved by `approver1` on the RFP page | `reopen` as `approver2` | 409, the answer stays `approved` | unit |
| AC-25 | 1 | AC-7, then AC-8, then `approve` of an outreach draft | `GET /api/inbox/done` | The three come newest first: `Approved`, `Changed` with reason `Belongs. Builds them`, `Approved`; all with `reopen` true | holdout |
| AC-25b | 1 | The same | The same as `approver2` | None of the three | holdout |
| AC-26 | 1 | AC-13 | `GET /api/inbox/done` | No row for `c1:a` of T | holdout |
| AC-27 | 1 | Dev sign-in, a draft written by `dev` | `GET /api/inbox`, then `approve` | The draft is in `you`, `why` `You decide this alone.`; `waiting` is `[]`; approve is 200 | unit |
| AC-28 | 1 | V, a part read, then decided by `approver2` | `approve` with the old `etag` | 409 `This changed in the meantime. Check it again.` | holdout |
| AC-28c | 1 | V, a decision by `approver2` stored between the etag check of `approver1` and the write | `approve` as `approver1` | 409, one decision is stored | unit |
| AC-28b | 1 | An outreach draft read, then its text edited | The same | The same | holdout |
| AC-29 | 1 | Demo pack, dev sign-in | `GET /api/inbox` | Answers within 1 s; has `Electrolyser makers` with open 11, and `Transition plan indicators` and `Transition capex, R&D and redline facts` with together 256 open | evaluator |
| AC-30 | 1 | AC-13 | `GET /api/review/analytics` for the month | The reopen adds no decision to a total | unit |
| AC-61 | 1 | Regression: T, V and an outreach draft | `GET /api/stewardship/review-queue`, `GET /api/review/items/summary` | The draft is an item with exactly the keys `kind, ref, title, company, staged_by, staged_at, authors, mandate_id, category_label`; `value_runs` contains V | holdout |
| AC-62 | 1 | Meeting M1 of Test Corp, no dates: item 6 `refer` and item 7 `evaluated` with policy `against`, neither rated; item 8 a requested override | `GET /api/inbox` as `approver2`; the part `-` of `ballots:M1` | One task `ballots:M1` in `you`: `Votes at Test Corp`, `1 to decide, 1 to confirm`, open 2, `due` null, `can_decide` false, href `#/proxybeacon/research?meeting=M1`. The part has no buttons, the note `Decide these in Proxy Desk, next to the filing.` and both sections; item 8 is only in `steward:vote_override:…` | holdout |
| AC-62b | 1 | AC-62 | Rate item 7 (`PUT /api/stewardship/voting/items/<item_id>/rating`), then item 6 | Open 1 and `1 to decide`; then the task is gone and its part answers 404 | holdout |
| AC-40 | 2 | e2e stack, `GET /api/inbox` answered with 7 tasks, two with `due` | Open `#/home` | Table heads `Task`, `Workspace`, `Open`, `Due`; 5 body rows in the order answered; the `h2` count reads `7`; a link `All 7 in the Inbox` to `#/inbox`; the rail link's name is `Inbox 7` | holdout |
| AC-41 | 2 | The same | Click the first row | The hash is `#/inbox?task=<encoded id>` and the panel's headline is the task's title | holdout |
| AC-42 | 2 | `GET /api/inbox` answered with no tasks, one run in `GET /api/runs` | Open `#/home` | `Nothing waits for you.`; no `All … in the Inbox`; the rail link's name is `Inbox` | holdout |
| AC-43 | 2 | `GET /api/inbox` answers 500 | Open `#/home`, then answer it normally and press `Try again` | First `The decisions could not be loaded` and the five workspace links; then the table | holdout |
| AC-44 | 2 | No tasks, no runs, no portfolios | Open `#/home` | `h1` starts `Welcome`; `Start here` with `Open Feeds`, `Start a run`, `New theme`; no `Needs your decision`, no `Runs today` | holdout |
| AC-45 | 2 | One run `running` (25 of 40 companies), one completed today, one completed yesterday | Open `#/home` | `Runs today` has two rows: one contains `25 of 40 companies`, the other `Finished ` and a link `Open result` | holdout |
| AC-46 | 2 | Seven tasks answered, two of them in Theme Lab | Open `#/home` | The Theme Lab link contains `Research themes and find the companies behind them.` and `2 waiting` | holdout |
| AC-47 | 2 | e2e stack, T in the database | Open `#/inbox`, click `Heat pumps`, press `Approve` | The panel shows `1 of 3` before and `2 of 3` after, a line with `Approved` and `Undo`; the row's Open cell reads `2 companies` | holdout |
| AC-48 | 2 | AC-47 | Press `Undo` | The panel shows `1 of 3` with `Approve`; the row reads `3 companies`; the same after a reload | holdout |
| AC-49 | 2 | T | Press `Reject` | A text field with the label `Why do you reject this?`; the form's `Reject` is disabled; after typing it is enabled; pressing it moves to the next part | holdout |
| AC-50 | 2 | T | Decide all three parts (approve, `Belongs` with share and reason, reject with reason) | `All done`, lines `Approved 1`, `Changed 1`, `Rejected 1`; the row is gone; the `For you` count is one lower | holdout |
| AC-51 | 2 | T, `Show as a list` pressed | Type a company name into the search, click its row, press `Back to all tasks` | One row with status `Open`; the panel shows that company; then the task list is back | holdout |
| AC-52 | 2 | Journey: AC-50 | Tab `Done`, click the changed company, press `Open again`, tab `For you` | The row shows `Changed` and the reason; after `Open again` it is gone from Done and `Heat pumps` is back with `1 company`; the same after a reload | holdout |
| AC-53 | 2 | Signed in as `viewer1`, T | Open the task | The read-only sentence of AC-23, no button `Approve` | holdout |
| AC-54 | 2 | V after AC-10's first step, `approver1` | Tab `Waiting for others`, click the row, press `Withdraw` | The row leaves; in `For you` the row `Capex facts` reads `2 values` | holdout |
| AC-55 | 2 | 60 tasks answered, 1440 × 900 | Open `#/inbox`, type a word that matches 3, then one that matches none | The page itself does not scroll; the list window has the same height in all three states (± 1 px); 3 rows; then `Nothing found` | holdout |
| AC-56 | 2 | T is the first task of the list | Open `#/inbox`, press `j`, `j`, `k`, `a` | T is chosen; exactly one `POST /api/inbox/decisions` with verb `approve` for its first part | holdout |
| AC-57 | 2 | Seven tasks answered; then none | Open `#/welcome` | `Review what waits 7 →`; then `Review what waits →`; the five workspace lines carry the sentences of slice 2 | holdout |
| AC-58 | 2 | `#/inbox?kind=Rating`, `#/inbox?item=x/y` | Open each | The Inbox with no row chosen and no error | holdout |
| AC-59 | 2 | Demo pack, dev sign-in, 1440 × 900 and 390 × 844, dark and light | Home, Inbox, a theme part, a value part, a list, Done, compared with the prototype | Same order, columns and wording; no sideways scroll; nothing jumps after loading; amber only where a person must act | evaluator |
| AC-60 | 2 | Regression, `#/inbox` | Read the rail labels; press `g` then `a` with a task chosen | Labels as in `workbench-shell` AC-37; the hash is `#/argus` and no `POST` was sent | holdout |

Must not change: who may decide what (AC-23, AC-24), second reviews (AC-10, AC-15), the pages of the workspaces (AC-61),
the rail and the G keys (AC-60).
