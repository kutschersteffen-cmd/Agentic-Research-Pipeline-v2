# Research Desk: one question, one answer row per company

Status: Approved 2026-12-22 (Steffen approved the prototype with all 23 screens, 23:42 Berlin).
Slug: `research-desk-company-table`
Size: 2 slices, one PR each, both `risk:normal`. Slice 2 needs the shared page head of PR 908.
Prototype: https://claude.ai/artifact/LCvQc1XoSbjmHivEuVLj1U

## Summary

The Research Desk answers one question from the reports of several companies: one row per company, each with its
report page. It is the quick comparison before someone sets up an Argus extraction. It is not a second chat (that is
Agent ARP) and it does not save reviewed values (that is Argus).

Today a turn ranks the passages of all companies together and keeps 8. Asked for six companies' coal exit year it
answered for two and said "Every figure checked", although a third report names the year on page 95.

## Design

**Slice 1, backend.**

- `POST /api/desk/question-scope` `{"question"}` tells which companies a question is about: the ones it names, else
  every company with a report file (33 in the demo pack), at most 50. A company known only by its 10-K risk factors is
  read when the question names it. A name that fits several companies
  comes back under `ambiguous`; the page asks which one is meant. It only reads. The page then puts the companies
  into the chat's scope, so the existing chat, scope and turn routes stay as they are.
- A company is known by its name without legal form, written with its capitals ("Eni" is also ENI). A company with a
  report is also known by the beginning of its name ("Heidelberg"), unless that is ordinary words ("Green Hydrogen").
  Registry entries with the same short name count once: the one with the largest reports; without any report, once per
  legal form.
- A turn searches, asks the model and checks the quotes **per company** (and per uploaded report): 4 searches and 6
  model calls at once. A company's quotes are checked against its own sources only.
- `answer.companies` holds a row per company in scope order: `company_id`, `company_name`, `upload_id`, `status`
  (`answered`, `not_found`, `no_report`, `unreadable`, `failed`), `answer` (its first sentence), `to_check`,
  `source`, `page`, `error`, `sentences` (their `n`). While the `write` stage runs, its `detail.companies` holds the
  same rows (without `sentences`; `reading` = still working), so the event stream fills the table.
- The model reports a miss with `found: false`. A failed model call or an unreadable file costs its own row; the
  turn fails only when every model call failed.

**Slice 2, frontend.** The screens of the prototype: ask box with "Try", "Attach a report", answer table, source
panel, report page, recent questions, export, hand-over to an extraction. Gone: saved company data, company chips,
universe menu, Quick/Thorough, follow-up questions, "How was this found?". The page head is the app's shared head,
which holds the title only, so "Recent questions" and "New question" sit in the row below the ask box.

## Superseded rows

- `research-desk-wave1`: AC-36 to AC-47, AC-49, AC-59, AC-60 (slice 2). The panel now belongs to a company, not to a
  citation chip; a missing question reads `This question was not found.`
- `desk-uploads-ledger` rows that drop files on the start page or read the chat's upload list (slice 2).
- The Desk 10-K risk rows: at most 18 risks in all (AC-8) becomes at most 3 per company, without a total. With a
  total the seventh company's risks were left out without a word.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | companies `RWE AG`, `E.ON SE`, `Heidelberg Materials AG`, each with a report | `POST /api/desk/question-scope` `Has Heidelberg or RWE a coal exit year?` | `named` true, `companies` are Heidelberg Materials AG and RWE AG in this order, `ambiguous` `[]` | unit |
| AC-2 | 1 | `Siemens AG` and `Siemens Energy AG`, each with a report | `What is the target of Siemens?`; then `… of Siemens Energy?` | first `companies` `[]` and one `ambiguous` entry, `term` `Siemens`, with both; second only Siemens Energy AG | unit |
| AC-3 | 1 | report folders `acme` and `beta`, an empty folder `empty` | a question that names no company | `named` false, `companies` acme and beta, `total` 2 | unit |
| AC-4 | 1 | two registry companies `Alphabet Inc. Class A` and `Alphabet Inc. Class C`, a report for the second | a question naming Alphabet | one company: the second | unit |
| AC-5 | 1 | scope beta and acme with a report each, `nofiles` without | a Quick turn | one `DeskAnswer` call for beta and one for acme; `answer.companies` has the 3 rows in scope order, the last `no_report`; every source belongs to beta or acme | unit |
| AC-6 | 1 | as AC-5; the model's quote for acme is in beta's report only | a Quick turn | acme's row has `to_check` true | unit |
| AC-7 | 1 | the model answers `found: false` | a Quick turn | the row is `not_found`, its `answer` null | unit |
| AC-8 | 1 | scope beta and a company whose only file holds no text | a Quick turn | beta `answered`, the other `unreadable`; the turn is `done` | unit |
| AC-9 | 1 | the model writes `61.3% (c1)` for calculation `c1` | a Quick turn | the sentence reads `61.3%` | unit |
| AC-10 | 1 | scope beta only | a Quick turn | sources, sentences and `check` as before this change | unit |
| AC-11 | 1 | scope of two companies; the model call fails for one | a Quick turn | that row `failed` with its `error`, the other `answered`, the turn `done` | unit |
| AC-12 | 2 | the demo pack, a stand-in model | open `#/argus/desk`, click the first suggestion, `Ask` | a row per named company from the start; when done each row has its answer and page or says that nothing was found; after a reload the same table | unit |
| AC-13 | 2 | AC-12's answer | click a row, then `Open the report` | the panel shows the full answer and the quote with its page; then the report page itself, with a way back | unit |
| AC-14 | 2 | a question with the ambiguous name of AC-2 | `Ask` | `“Siemens” can mean two companies. Which one?` with a button for each; a click asks the question for that company | unit |
| AC-15 | 2 | 3 running questions; or a model at its spending limit | `Ask` | `Three of your questions are still running. Ask again when one is done.`; or `The language model has reached its spending limit. Your question is kept, ask again later.`; the question stays in the box | unit |

Must not change: a chat is visible to its owner only; uploads stay in their chat; the check of every quote in code.
