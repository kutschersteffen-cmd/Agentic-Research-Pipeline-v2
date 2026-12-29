# Research folder

Status: Approach approved by the owner on 2026-12-27 ("fixed workflow with a folder"). The owner asked for it on `main` on 2026-12-28 (prepare, merge after his word).
On 2026-12-27 the owner asked why not one agent with a fixed workflow and a folder structure. This spec is that answer.

Second part of the target picture https://claude.ai/artifact/S2U9EZRxDAZSft7Yd9ewcR (German); it builds on `2026-12-27-valuation-foundation.md`.

## Goals

1. One agent works on one research question in a fixed order. The order is code, not a decision of the language model.
2. Each question has one folder with a numbered part per step. A person can open it, change a step and go on from there.
3. A person approves the sources, the assumptions and the report.
4. Every number in the report can be traced to a calculation, an assumption or a quoted finding.
5. The check is a separate call that does not see the first result.

## Non-goals (next slices)

- Reading full texts. The agent reads abstracts; a person can add a source with its full text.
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
  a missing company or an objection stops the folder until the cause is fixed. An approver may overrule an objection with a reason, never a
  result that differs (`POST /{id}/check/overrule`). The decision stays in the folder, goes to a later check and into the report.
- The API returns the calculation to every reader. The agent passes on the brief and nothing else to the checker.
- The number check covers the report and its limits. It accepts numbers of the question, of a finding's size and quote, of the approved assumptions
  with their notes, of the calculation and its second result, and of an overruled objection. Numbers of the plan, of `left_out`, of a finding's method,
  of remarks and of counter-evidence are words of a model that nobody checked. A number from the annual report counts only when a quote holds it. The check does not prove that the sentence around the number is right.

### The agent

`agent.py` writes the steps, `drafts.py` holds the prompts and the shapes of the answers, `run.py` is the background job `research_folder` of the worker.
`POST /{id}/run` starts it. It goes on until a person has to approve, the check finds something, or it cannot go on; `run` on the folder says which.

| Step | The model does | Code does |
|---|---|---|
| question | writes plan and searches, when the person left the plan empty | keeps the person's question and companies |
| sources | picks studies from the abstracts found | searches OpenAlex (free, CC0; economics and other social sciences only), drops retracted ones |
| findings | reads one study per call | gives ids, drops a finding without a literal quote and names it in `left_out`; has a study without a finding read a second time |
| assumptions | proposes growth, cost of capital and effects | takes the figures from the 10-K or from the person, never from the model; gives the model the lines of the 10-K that hold the plan's `filing_words` (`filing.py`, at most 14,000 characters) and refuses a quote that is not in them |
| check | the verifier model writes its own program for the method in `drafts.METHOD` | runs it in the sandbox without any access to ARP data, compares |
| report | writes text and limits | refuses unknown numbers, adds which studies were read only as an abstract |

- A refused answer goes back to the model with the fault, three attempts in all. An objection stops the folder, a remark does not.
- What a person changes during a run is not overwritten: the run ends with "load it again".
- OpenAlex takes about 100 searches a day without a key; `ARP_OPENALEX_API_KEY` (free) raises that. No name or e-mail is sent to it.
- 10-K figures hold no material or energy cost, so a price effect goes on `other_cost` in percent of that line, so that it
  grows with the company, or the person gives the figures.
- A run with a real model costs money and needs the owner's release. The first one (27 Dec 2026) ended at the check with an objection;
  the filing passages, the second reading and overruling come from it.

### The screens

Theme Lab holds them, under `Research` in the left pane (`frontend/src/features/rd_lab/research/`, prototype
https://claude.ai/artifact/61zk8HH11w7zbHBpXPiFhg). The pane shows how many questions wait for a person and, in an open question, its
seven steps with their state; the page shows one step, the panel on the right a study or a finding with the quoted sentence marked.

| Address | What it is |
|---|---|
| `#/research` | every question with what it waits for |
| `#/research/new` | question and companies; each company says at once if the SEC has its figures (`GET /filing-year`, one SEC request) |
| `#/research/<folder>` | the step the agent works on or that waits; it moves on with the agent |
| `#/research/<folder>/<step>` | one step |

- `Approve and continue` approves the version that is shown and starts the agent. Unsaved assumptions block it.
- Figures that a person enters (`PUT /{id}/figures`) do not touch sources and findings, since these do not rest on figures. The assumptions
  and all that follows become outdated.
- A person can change the question, the studies and the assumptions. Findings, calculation, check and report are read only on the screen.

## Acceptance

Rows marked `holdout` work through the API alone and need no language model. The other rows are checked by the builder's own tests with
a stand-in for the model, the study search and the SEC. `RF1` to `RF4` stand in `tests/state_models/test_research_folders.py`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | An invented cable maker, copper +30 %, pass-through 60 % then 90 % | all seven steps are written and approved | the calculation shows -16.75 %; `next_step` is null | holdout |
| AC-2 | A folder whose sources are saved but not approved | findings are saved | 409 with "sources is to approve" | holdout |
| AC-3 | A person with role `analyst` | approves the sources | 403 | holdout |
| AC-4 | A complete folder | the sources are saved again | sources is `to_approve`, every later step is `outdated`; approving the old version is 409 | holdout |
| AC-5 | A finding whose quote is not in its source, whose size is not in the quote, or whose source is not in the folder | saved | 422 that names the finding's fault; the step stays empty | holdout |
| AC-6 | An effect marked `evidence` that names no finding of the folder | saved | 422 with "names no finding" | holdout |
| AC-7 | A check with another result or an objection | saved | the check is `problem`, the report is refused with 409; `check-brief` holds no result | holdout |
| AC-8 | A report with a number the folder does not hold | saved | 422 that names the number | holdout |
| AC-9 | A complete folder | exported | a zip with seven numbered directories and a README; the texts of the studies are left out | holdout |
| AC-10 | Any order of saving and approving | after each action | a done step rests only on steps that are not outdated, and an approval step is done only with an approval | unit |
| AC-11 | A question without a plan, faked model and search | the agent is started, and again after each approval | it stops at sources, assumptions and report; after the last approval `next_step` is null and a start is 409 | unit |
| AC-12 | A model answer with one real and one invented quote | the findings are written | one finding; the other is named in `left_out` | unit |
| AC-13 | A company with a 10-K, one with figures from the person, one without either | the assumptions are written | figures of the filing, figures of the person, a failed run that names the company | unit |
| AC-14 | An answer or a program that breaks a rule | written | it goes back with the fault; after three attempts the run is `failed` with the fault | unit |
| AC-15 | A finished calculation | the check runs | its prompt holds no result, and it uses the verifier model | unit |
| AC-16 | A check with another result | written | the run stops with "The check found something"; a new start checks again | unit |
| AC-17 | A running folder; a lost job | started again; swept | 409; the run is `failed` and can be started | holdout |
| AC-18 | A person saves a step while the agent writes it | the agent saves | the person's version stays, the run is `failed` | unit |
| AC-19 | No study, none that fits, OpenAlex limited or down | sources are written | the run is `failed` with that reason | unit |
| AC-20 | Any valid valuation | a program written from `METHOD` alone runs | it gives the values of `value_company` | unit |
| AC-21 | A finished folder; one with outdated sources; one the agent works on | a person enters a company's figures | sources and findings stay done, the later steps are outdated; outdated steps stay outdated; 409. A company that is not in the question is 422 | holdout |
| AC-22 | An empty folder; one whose sources wait | the list is read | `next_step`/`next_state` are question/empty and sources/to_approve, with the number of companies | holdout |
| AC-23 | A company with a 10-K, one ARP does not know, a silent SEC | `filing-year` is asked | period end and what is missing; 422 with the reason; 503 | unit |
| AC-24 | Four folders: waiting, running, stopped, complete | the list is opened | "Approve sources", "Agent works: findings", "Stopped", "Complete"; "4 questions, 2 need you" | unit |
| AC-25 | A new question with a company that has a 10-K | `Start research` | folder made, question saved, agent started; the page follows it. After a refused save the second try uses the same folder | unit |
| AC-26 | A company the SEC does not have | `Start research` | nothing is sent, "Enter the figures of ... first."; with entered figures it starts | unit |
| AC-27 | A step that waits | approved by an approver; seen by an analyst; the report approved | shown version approved and agent started; no button, "An approver decides"; nothing is started | unit |
| AC-28 | Sources and findings | a finding is picked; a study is removed or added | its sentence is marked in the study; removal asks first, a new study gets a free id | unit |
| AC-29 | Assumptions | a value is changed, or is no number | approval is blocked until saved; saving is blocked and the field is named | unit |
| AC-30 | An agent that stopped because a company has no figures | the person enters them | figures saved, agent started again | unit |
| AC-31 | A finished calculation; a check that differs | opened | change in percent with its range and every forecast year; what differs, `Open assumptions` and `Check again` | unit |
| AC-32 | A company with a 10-K, one without | assumptions are written | the lines of the report with the plan's `filing_words` go to the model and to the check; a quote that does not stand in them goes back; without a passage a note says so | unit |
| AC-33 | A study without a finding | findings are written | it is read a second time; when that finds nothing either, `left_out` names it with the reason | unit |
| AC-34 | A check with two objections, one with another result | an approver overrules an objection with a reason | it leaves the problems and stays in `overruled`; after the last one the folder goes on; a later check gets the decision and keeps it; a result that differs is refused with 409, as is a running folder | holdout |
| AC-35 | A check, assumptions with a filing | opened | `Overrule` only for an approver and only on objections, a reason is required; what was overruled shows person, day and reason; the quotes and a link to the filing stand under the assumptions | unit |
| AC-36 | A note with 329.9, a quote from the 10-K with 36.7, a line of the 10-K nobody quoted with 71.3 | a report states all three | refused, and only 71.3 is named | holdout |
| RF1 | A research folder | any order of actions | a done step rests only on done steps, and an approval step is done only with an approval of its newest version | unit |
| RF2 | A research folder | any order of actions | an old version is never saved over or approved | unit |
| RF3 | A research folder | any order of actions | the agent runs once at a time and only with something to do; a run that has ended does not change | unit |
| RF4 | A research folder | a person gives figures | sources and findings keep their state, every later step is empty or outdated | unit |
| AC-38 | Numbers that stand only in the plan, in what was left out, in a finding's method, in a remark or in counter-evidence | the report, or one of its limits, states them | 422 that names each | unit |
| AC-39 | A check a person entered through the API | the check and the report are opened | both say who entered it by hand | unit |
| AC-37 | A folder written through the API up to its sources, which wait for an approval | an approver opens Theme Lab, `Research` in the left pane, then the folder, and approves the sources | the list says "Approve sources"; on the folder page the step Sources is done; both also after a reload | holdout |
