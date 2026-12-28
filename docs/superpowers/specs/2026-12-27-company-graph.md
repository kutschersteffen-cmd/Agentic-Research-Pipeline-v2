# Company graph: groups and boards

Status: Approved 2026-12-27 by the owner ("Starte den bau"), on the plan https://claude.ai/artifact/NBLrMgxDrFMMfYp5QPdxDB (German). Prepared
for `main` on the owner's word of 2026-12-28.

## Goals

1. For a company: its subsidiaries, its directors and officers, and who among them also serves another company in ARP.
2. Every entry leads to its source. Nothing here uses a language model.
3. People only from public SEC filings, with name, SEC number, company, role, days and source. Never address, age, pay, share deals or a
   rating of a person.

## Non-goals

- Board seats at companies outside ARP and start dates from proxy statements (needs a model, own approval), a screen (prototype first).
- Merging two SEC numbers because the names match. Guessing the day a role ended.
- People in the theme graph (ADR 0003), in the GitHub repositories or in the data pack.

## Design

| Table | Holds |
|---|---|
| `group_entities` | an entity a source lists under a registry company, with first and last day a list named it |
| `people` | SEC number and name |
| `person_roles` | director or officer, title, first and last filing that says so, the filing that says the person left |
| `blocked_people` | SEC numbers deleted on request |

Code: `arp/domains/data_hub/company_graph/`. Not to be confused with the older `arp/company_graph.py`, which imports supply edges.

- Subsidiaries: `arp db graph load-sec-subsidiaries` reads Exhibit 21 of the newest 10-K (Exhibit 8 of a 20-F) by rule;
  `load-gleif-subsidiaries` asks GLEIF. The newest list of a source counts; an entity both name is shown once. A list in an unknown form is
  reported, never half read.
- People: `arp db graph load-insiders <quarter>_form345.zip`, SEC's quarterly data set of Forms 3, 4 and 5. Only two tables and nine
  columns of it are read. Funds and firms that report as director are left out by their name; the load prints those names, because a person
  can be called Bank or Holding.
- Current is who the newest filing names in a role, unless it says the person left or is more than a year older than the newest filing loaded.
- `arp db graph forget-person <SEC number>` deletes the person, their roles and the copies in the change journal, and blocks the number.
  It does not reach answers that Ask ARP saved, the reads and audit trails behind them (written once, with checksums), exported files and
  backups. The command says so; the data protection officer has to know it before people are loaded.
- `scripts/demo_pack.py export` refuses a database that names people, in these tables or the change journal, or with a row in any
  table that Ask ARP or an analysis saved from the graph: a package goes to a public repository.
- Read: `query_company_graph` (`/api/semantic/query/company-graph`), also for the agent. Its `caveats` say what the sources leave out.

## Measured on 2026-12-27

- Boards: 20 random companies of the 24 that are in the demo pack and whose proxy statement was at hand, mostly large ones. ARP names 228
  directors; compared by hand with the 2026 proxy statements about 222 are right (97 %) and about 10 are missing (96 % complete). Six
  had left without a filing that says so. Missing are chief executives who report only as officer, and at Kinder Morgan six directors without
  any report.
- Subsidiaries: in 28 lists of random large companies the rules read 2,405 entities; fewer than 1 % of the lines that look like an entity
  were missed. Of 100 random companies in the demo pack 86 gave a list or a clear "none" at the first run; 11 failed because SEC did not
  answer in time and came through on a second try. 4 lists had an unknown form; two of them are read since then.
- GLEIF by ISIN: 12 of 40 random companies without an SEC number had a list. Many Asian ISINs have no LEI in GLEIF.

## Acceptance

| ID | Given / when | Then (observable, exact) | Checked by |
|---|---|---|---|
| AC-1 | A 10-K whose Exhibit 21 lists subsidiaries in a table, in lines or as "name (place)" | each name and place once; no heading, footnote or table of former names | unit |
| AC-2 | No Exhibit 21, or one in an unknown form | nothing is stored and the reason is printed | unit |
| AC-3 | GLEIF answers in several pages | all active children are read | unit |
| AC-4 | A newer list without an entity | the dropped entity is not current | holdout |
| AC-4a | The same entity in the SEC list and in the GLEIF list | it counts once | unit |
| AC-5 | The quarterly files in any order, also twice | the same people and roles | holdout |
| AC-6 | Two people with one name; a person who left (the only filer of a form with `NOT_SUBJECT_SEC16` = 1); a person whose last filing is more than 365 days older than the newest one loaded | two people; the others only with `include_former` | holdout |
| AC-7 | A director of two companies; an unknown company id | the other company under `elsewhere` with its filing; the id under `unknown` | holdout |
| AC-8 | A data set with addresses, deals and remarks | none of them is in the database or in what the reader returns | holdout |
| AC-9 | `forget-person`, then every load again | the person is in no table and not in the change journal | holdout |
| AC-10 | Two companies are merged | one board, no duplicate roles | holdout |
| AC-12 | A fund that reports as director | not stored; the load prints its name, unless its number is blocked | unit |
| AC-13 | A database that holds a person, a blocked number or a read or answer from the graph saved in any table | `demo_pack.py export` ends with 1, "FAIL people", no file | unit |
| AC-11 | 20 random companies | at least 95 % of the directors named are right, and at least 95 % of the real ones are named | evaluator |
