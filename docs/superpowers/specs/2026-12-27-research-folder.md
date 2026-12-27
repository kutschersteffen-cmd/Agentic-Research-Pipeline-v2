# Research folder

Status: Draft 2026-12-27. The owner is deciding on the agent approach; this may still change.
On 2026-12-27 the owner asked why not one agent with a fixed workflow and a folder structure. This spec is that answer. Nothing of it is on `main`; a merge to `main` is a separate decision.

Second part of the target picture https://claude.ai/artifact/S2U9EZRxDAZSft7Yd9ewcR (German); it builds on `2026-12-27-valuation-foundation.md`.

## Goals

1. One agent works on one research question in a fixed order. The order is code, not a decision of the language model.
2. Each question has one folder with a numbered part per step. A person can open it, change a step and go on from there.
3. A person approves the sources, the assumptions and the report.
4. Every number in the report can be traced to a calculation, an assumption or a quoted finding.
5. The check is a separate call that does not see the first result.

## Non-goals (next slices)

- The runs of the language model for each step, the search for studies, and the screen. They write into this folder through the same API.
- A store of findings across questions, and links from findings to the theme graph.
- Several agents that talk to each other.

## Design

| Folder | Holds | Written by |
|---|---|---|
| `1-question` | question, companies, plan | agent |
| `2-sources` | studies with link and the passages that were read | agent, a person approves |
| `3-findings` | cause, effect, direction, size, method, literal quote | agent |
| `4-assumptions` | per company the figures and the effects on cash flow lines | agent, a person approves |
| `5-calculation` | the answer of `value_company` for each company | code |
| `6-check` | a second calculation, objections, counter-evidence | separate call |
| `7-report` | text and the limits of the evidence | agent, a person approves |

The code is in `arp/domains/rd_lab/research_folder/`: `contents.py` (what a step holds), `folder.py` (order and approvals), `rules.py`
(checks), `store.py` (Postgres), `export.py` (zip). A folder is one document in `app_documents`, so there is no new table. The API is
`/api/research-folders`.

- A step can be written only when all steps before it are done. It remembers their versions; when one of them changes, it is outdated and
  must be written again. Nothing is deleted. An approval covers one version.
- The check gets `check-brief`: steps 1 to 4, without the calculation. Code compares both results. More than 0.5 % of the company value apart,
  a missing company or an objection stops the folder until the cause is fixed.
- The API returns the calculation to every reader, so only the caller of the check keeps it from the checker. The run of the check, in the next
  slice, must pass on the brief and nothing else.
- The number check accepts any number that the folder holds. It does not prove that the sentence around the number is right.

## Acceptance

On the research branch the rows are checked by the builder's own tests. Hidden tests and a state model in `tests/state_models/` are owed
before anything goes to `main`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | An invented cable maker, copper +30 %, pass-through 60 % then 90 % | all seven steps are written and approved | the calculation shows -16.75 %; `next_step` is null | unit |
| AC-2 | A folder whose sources are saved but not approved | findings are saved | 409 with "sources is to approve" | unit |
| AC-3 | A person with role `analyst` | approves the sources | 403 | unit |
| AC-4 | A complete folder | the sources are saved again | sources is `to_approve`, every later step is `outdated`; approving the old version is 409 | unit |
| AC-5 | A finding whose quote is not in its source, whose size is not in the quote, or whose source is not in the folder | saved | 422 that names the finding's fault; the step stays empty | unit |
| AC-6 | An effect marked `evidence` that names no finding of the folder | saved | 422 with "names no finding" | unit |
| AC-7 | A check with another result or an objection | saved | the check is `problem`, the report is refused with 409; `check-brief` holds no result | unit |
| AC-8 | A report with a number the folder does not hold | saved | 422 that names the number | unit |
| AC-9 | A complete folder | exported | a zip with seven numbered directories and a README; the texts of the studies are left out | unit |
| AC-10 | Any order of saving and approving | after each action | a done step rests only on steps that are not outdated, and an approval step is done only with an approval | unit |
