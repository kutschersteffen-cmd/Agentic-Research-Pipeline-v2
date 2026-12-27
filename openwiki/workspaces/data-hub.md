---
type: workspace
title: Data Hub
description: How the Data Hub loads holdings, index weights, the Security Master, ESG values and Argus datasets into a new data state, checks it, and puts it in use only after an approver releases it. Covers states and their statuses, loads and slots, open points, the release job, going back, identity changes with merge, match and undo, the Data Library, and the locks involved.
tags: [data-hub, data-states, release, security-master, holdings, esg, data-library]
sources:
  - id: openwiki-source-6117967e1ac0d4cbd1f71fc5
    resource: repo://backend/arp/api/routers/data_hub.py
  - id: openwiki-source-bb3599bc77678b04cacd4dbc
    resource: repo://backend/arp/api/routers/data_library.py
  - id: openwiki-source-dc0b9f896a2ca4e196822463
    resource: repo://backend/arp/api/routers/design_studio_send.py
  - id: openwiki-source-d7556771909763fd52d45ad8
    resource: repo://backend/arp/domains/data_hub/changes.py
  - id: openwiki-source-8fa3bf2664a84514b786e5c8
    resource: repo://backend/arp/domains/data_hub/library/hidden.py
  - id: openwiki-source-a6eef72acd7c72182b923ea2
    resource: repo://backend/arp/domains/data_hub/library/intake.py
  - id: openwiki-source-219245ada9f934285b778e18
    resource: repo://backend/arp/domains/data_hub/library/search.py
  - id: openwiki-source-cdf57aff832c92518773552e
    resource: repo://backend/arp/domains/data_hub/states/accept.py
  - id: openwiki-source-a18d7dc6aa14518c5c8ed662
    resource: repo://backend/arp/domains/data_hub/states/apply.py
  - id: openwiki-source-014494f63562e90ff38af0fd
    resource: repo://backend/arp/domains/data_hub/states/companies.py
  - id: openwiki-source-209e14434532628aab22fc69
    resource: repo://backend/arp/domains/data_hub/states/points.py
  - id: openwiki-source-e9b0bae17b09cb4c1fdc3e94
    resource: repo://backend/arp/domains/data_hub/states/steps.py
  - id: openwiki-source-a4ba8ff42b2e9edc78cdf2e0
    resource: repo://backend/arp/domains/data_hub/states/store.py
  - id: openwiki-source-f31fe68b782b13fcd9662873
    resource: repo://backend/arp/worker/data_states.py
generated: { by: "claude-code", at: "2026-12-26T01:24:57.418Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-26T01:24:57.418Z
---

# Data Hub

The Data Hub is where data that did not come out of an extraction run enters ARP: portfolio holdings, index weights, the
Security Master, ESG values, and dataset versions handed over by [Argus projects](argus-projects.md). The code is in
`backend/arp/domains/data_hub/`, with routes in `backend/arp/api/routers/data_hub.py`, `data_hub_changes.py`, `data_hub_master.py` and
`data_library.py`, and screens in `frontend/src/features/data_hub/`.

Two rules explain most of the code:

1. **Values count only after a release.** A file goes into a *new data state* and changes nothing people see until an approver
   releases that state.
2. **Decisions on identity count at once.** Matching a security to a company, merging two companies or correcting an
   identifier takes effect immediately, is written to the change journal and can be undone.

## A data state, step by step (`states/`)

| Status | Meaning | Who moves it on |
|---|---|---|
| `collecting` | takes loads; created with the first one | analyst: `send` |
| `waiting` | sent, open to a decision | approver: `release` or `send_back`; analyst: `take_back` |
| `scheduled` | released for a later day | the worker, on that day |
| `applying` | the job is writing | the worker |
| `failed` | nothing was changed, the reason is kept | approver: `retry` |
| `in_use` | what every screen reads | analyst asks to go back, approver decides |
| `earlier` | replaced by a later state | |

The steps are in `states/steps.py`, one function each. All run under one advisory lock (`store.changing`), and a step that no
longer fits the state it finds is refused.

**Loads.** `files.check_upload` reads a file, recognises its columns (`columns.py`) and lists every problem with a way to fix it;
it stores nothing. `loads.py` puts a checked file into its slot; an earlier load in the same slot is marked `replaced`. ESG
values can also be fetched from the provider's API (`pulls.py`), and dataset versions taken from Argus
(`released_values.py`). Every load stays in the history.

**Open points.** `points.py` computes on every read what is open: holdings missing for the newest month end, securities without
a company, weights that do not add up to 100 %, companies listed twice, holdings without ESG values, and jumps in ESG values.
Missing holdings and unmatched securities stop a release while they are open; the others wait for a person's decision but do
not stop it. Unmatched securities, companies listed twice and ESG jumps cannot be accepted, only settled. Missing holdings, a sum that is off and missing ESG
values can be accepted with a reason; an acceptance ends when its point says something else.

**Release.** `steps.release` queues a job, and `steps.apply_release` writes everything in one transaction as one entry of the
change journal (`apply.write_state`). Readers see the old data until it commits. With sign-in per person, someone other than
the sender must release. States due on a later day are started by the worker's `data_states` loop, which looks every five
minutes (`backend/arp/worker/data_states.py`).

**Going back** undoes that one journal entry, so the data of the state before is in use again and the state collects again
with its loads. It needs a request and an approval.

## Who is who

- `states/matching.py` keeps a person's decisions: the company of a security, securities set aside, companies kept apart. A
  decision also holds for later files.
- `states/companies.py` finds the company of a security in this order: a person's match, the Security Master, the ISIN in the
  registry, the company the security has today. Two answers at one level count as none.
- `changes.merge_companies` moves everything of one company to another as one recorded change; `merge_preview` runs the same merge
  and rolls it back to count the rows; `undo_change` takes a change back.
- `master/` holds the Security Master screens: all companies, securities to match, companies listed twice, and what follows an
  ISIN when it moves to another company.

While a release is being written, a match or merge is refused rather than kept waiting
(`store.refuse_while_writing`), because the release would overwrite it.

## Data Library (`library/`)

One search over documents, values, passages, runs and lists (route in `backend/arp/api/routers/data_library.py`). It can be
narrowed to a company or to a `run`: then it shows the documents that run cites, its values and the run itself, without passages
and lists; an unknown run is a 404. `intake.py` adds a document: it checks the file, proposes company,
kind and year from the first pages, stores it, and reads it as a job. A file ARP cannot read is refused before anything is
stored. `hidden.py` takes a document out of the lists; nothing is deleted.

## Reading Data Hub data elsewhere

Other domains import only `arp.domains.data_hub.public`. Published facts are a separate path, described in
[Publishing facts](../pipeline/publish.md).

`backend/arp/api/routers/design_studio_send.py` turns chosen companies into a saved universe, for example from Portfolio Analytics
or Theme Lab. It adds the ISIN, LEI and CIK the company register holds, so the universe can start an Argus extraction. A company
the portfolio data does not know is kept when the caller sends its name, and skipped otherwise.

The company list (`backend/arp/db/company_list.py`) is ordered by revenue, or by name, sector or country when asked.

## Tests

`backend/tests/test_data_hub_*_pg.py`: loads, matching, points, compare, release, datasets, master.
