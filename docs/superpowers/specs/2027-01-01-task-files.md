# Hand over a task as a file

Status: Approved by the owner on 2027-01-01 (head c2d0ae02)
Slug: `task-files`
Risk: `risk:normal` (no DDL; new documents in `app_documents`, two plan steps, one page)
Size: `M`, two slices, one PR each, in order: 1 the API and the plan steps, 2 the screen.

## Summary

An analyst writes down a colleague's task as a Markdown file, like a key operating document, and uploads it in ARP. ARP says for each step of the file whether ARP does it, a person does it, or nobody in ARP can do it yet, and drafts a research plan from it. The person approves the plan, ARP runs it and stops where values need a decision. The first task is collecting data from company reports: read the reports of an Argus project, let a person decide the doubtful values, and list per company what is missing and why. The person then hands the released values over with the button the project already has.

It is step 2 of the uniform agent layer. Everything between upload and result is what ARP has: plans, Argus projects, the review, the hand-over.

## Owner's decisions (1 January 2027)

- One file per activity, describing all steps; a person writes it and hands it over.
- First task: collect data from reports.
- Every gap has a reason. A schema only reads printed facts; released values need a person.

## Decisions

1. **The file.** UTF-8 text, 1 to 20,000 characters. Its first line that starts with `# ` is the name of the task (1 to 120 characters). Under the first heading of level 2 or deeper that reads `Steps` or `Schritte` (any case, nothing else on the line) stands a list numbered `1.`, `2.`, … with 1 to 30 entries; the list ends at the next heading. Only lines without indentation count as entries or headings, lines in a code block never do, and the numbers run 1, 2, 3 without a gap. A step's text is its entry and the lines below it, joined with a newline and trimmed. The rest of the file is free text: goal, yardstick, what a person decides. German or English.
2. **Storage.** One document per task in `app_documents`, namespace `task_files`: `task_id` (`task_` and 12 hex characters) and its versions, each with `version` (1, 2, …), `text`, `uploaded_by`, `uploaded_at`. A version never changes. ARP never writes or changes a file. There is no delete in this step.
3. **No extra release of the file.** The plan drafted from it needs approval before anything runs, and it shows the version it came from. A second approval would ask the same person the same thing.
4. **Drafting** is one model call (answer type `TaskPlan`, module `arp/orchestration/task_plan.py`), with one retry that gets the errors, as the planner does today. It sees the file, the numbered steps, the step kinds and what a plan may name (today's context plus the Argus projects with id, name, number of companies, name of the schema). It answers `steps` (plan steps as today) and `file_steps`: one entry per step of the file with `number`, `who` (`arp`, `person`, `missing`), `plan_steps` (ids) and `note` (at most 200 characters, why).
5. **Code checks the answer**: each number of the file exactly once and no other; `arp` names at least one step of the plan and the other two name none; every plan step is named by at least one `file_steps` entry; then the checks every plan gets. Errors twice: 422 with the second errors, and no plan is stored. An answer with no plan step and no `arp` entry is valid but makes no plan: 422 `ARP cannot do any step of this task yet.`, without a retry.
6. **Two new plan step kinds**, offered to the model only when it drafts from a task file. The prompt for a plan drafted from a question stays byte for byte as it is. The checker knows both kinds everywhere, so a person may write them into any plan by hand.
   - `read_reports` (`project_id`, `scope` `new`, `all` or `failed`, default `new`) starts a run of that Argus project, as `POST /api/argus/projects/{id}/runs` does, and waits for it. The run carries the step's launch key, and a resumed step looks for that run first, so it never starts a second one or trips over its own. Whatever the `scope`, the answer `No company to run.` makes the step `done` with `run_id` null; every other refusal (no companies, no schema, a run still going) fails the step with that message. A run that ends `failed` or `cancelled` fails the step with `The run ended failed.` or `The run ended cancelled.`; a partly completed one goes on. The step then waits for review like an extraction step: while a value in its run's review queue has no decision.
   - `list_gaps` (`project_id`, `year`, default the project's own default year) starts no run and asks no model. Its `result` has `project_id`, `year`, `ready` (number of values a person approved, plus calculated ones, which the project can hand over) and `gaps`. It hands nothing over: that stays a person's click on the project's page.
7. **Gaps.** One entry per company of the project that misses something, by name: `company_id`, `company`, `state` (`no_report`: no document of the project's kinds; `not_read`: a document, but no run of the project completed the company; `read`), and for that year the number of fields that are `waiting` (need a decision, also a second person's), `not_approved` (a value accepted by ARP that no person approved), `nothing_found` (no value, nobody confirmed that) and `not_disclosed` (a person confirmed that it is not in the report). The four are 0 unless `state` is `read`. A field that does not apply to the company is not counted. A field without a value in that year is `nothing_found`, whatever other years hold. A row without a value and without a period end counts for the year asked for, unless the field has a cell in that year: queued and undecided it is `waiting`, confirmed it is `not_disclosed`, else `nothing_found`. A company is left out when it is `read` and all four are 0. In a project without any value `year` is null and every field of a `read` company is `nothing_found`.
8. **The plan knows its file.** `app_documents`, namespace `task_plans`, key = plan id: `task_id`, `version`, `file_steps`. The plan's `brief` is the name of the task. `GET /api/plans/{id}` gets `task`: null, or `task_id`, `name`, `version` and `file_steps` with the text of each step. A later version of the file changes nothing in it. `revise` and `replan` of such a plan use the task prompt's step kinds and context, see the text of the file version the plan came from, and answer with today's type `PlanSteps`; `file_steps` stay as drafted. `PUT`, `revise` and `replan` refuse an unknown project with 422 and its id. When none of an `arp` entry's plan steps is left in the plan, the entry is served as `missing` with the note `Removed from the plan.`
9. **Which companies, fields and years** are set in the Argus project, not in the file: the file names the project. This keeps one place for them.

## API (viewer reads, analyst writes, as every router)

- `POST /api/tasks` `{text}`: 201 with the task (`task_id`, `name`, `version`, `text`, `steps` (list of texts), `uploaded_by`, `uploaded_at`). A file that breaks decision 1: 422 with one of `The file is empty.`, `The file is longer than 20,000 characters.`, `The file needs a name: a first heading that starts with "# ", at most 120 characters.`, `The file needs a heading "Steps" or "Schritte" with a list numbered 1, 2, 3 of 1 to 30 steps.`
- `POST /api/tasks/{task_id}/versions` `{text}`: 201, the same answer with the next version. The text of the newest version again: 409 `This is already the newest version.`
- `GET /api/tasks`: newest upload first: `task_id`, `name`, `version`, `steps` (number), `uploaded_by`, `uploaded_at`, `plan_id` and `plan_status` of the newest plan drafted from it, or null.
- `GET /api/tasks/{task_id}?version=`: one version, by default the newest. Unknown: 404 `Unknown task.`
- `POST /api/tasks/{task_id}/plan`: 201 with the plan (as `GET /api/plans/{id}`), from the newest version.

## Screen (slice 2)

Picture: `assets/task-files/screens.png`. `DESIGN.md` wins where they differ.

- The left panel of Agent ARP gets `Tasks` under `Documents`; address `#/agent?mode=tasks`.
- The page lists the tasks in a scroll table: Task, Version, Steps, Uploaded, Plan, and the actions `Draft a plan` and `New version`. Above it `Upload a task file` (`.md`, `.txt`) and a fold `What the file looks like` with a short example. A viewer sees no actions.
- A click on a task opens its text. Empty list: `No task yet. Upload a file that describes one.`
- A plan from a task shows above its steps the line `From the task: <name>, version <n>` and a table `Steps of the file`: number, text, who does it (`ARP`, `You`, `Not possible yet`) and the note.
- On a draft, a `read_reports` step shows what it will read, from `GET /api/argus/projects/{id}/run-plan`: `12 companies, 31 documents, about $4.20`, or `cost unknown` in place of the sum.
- A `read_reports` step that waits links with `Review it` to `#/review/extraction/<run_id>`.
- A finished `list_gaps` step shows `48 values ready to hand over` with the link `Open the hand-over` to `#/argus/projects/<project_id>/results/handover`, and a scroll table `What is missing` with one line per company of `gaps` in words. No gap: `Nothing is missing.`

## Non-goals

- Values from data providers and requests to colleagues (ways 2 and 3 of the task), a start every month, other new step kinds, a shared reviewer. Each comes when a task needs it.
- A hand-over by the agent. Releasing values stays with a person.
- Holding the plan at a `person` step other than the review of values. The table shows such a step; the person does it outside the plan.
- Editing a file in ARP, deleting a task, and any change to the 14 skill files of the chat.
- Choosing companies, fields or years in the file (decision 9).

## Limits

- The model decides which steps ARP can do. Code checks that the answer is complete, not that it is right; the person sees it before approving.
- A file is readable by everyone who can read in ARP. The screen says so next to the upload.
- After the last decision the plan goes on with the worker's next scan, not at once.
- `list_gaps` counts what is there when it runs. Values decided later show on the project's page, not in the plan.

## After the merge, before we call it a success

An analyst collects the same values for five companies by hand; the agent gets only the file. We compare values found, wrong values and the minutes a person still needs. This needs a paid model run, so the owner decides on it then.

## Acceptance

Given for all rows, unless the row says otherwise: the app of `backend/scripts/e2e_stack.sh` with Postgres and `ARP_STANDINS_DIR`, `ARP_SECOND_REVIEW_SAMPLE_RATE=0`, the users of `config/users.e2e.json` (the analyst is `analyst1`). That stack has no plan worker, so a test runs `arp plan worker --once` after the last decision of a review. File F:

```
# Collect climate data

Goal: checked values with their source.

## Steps

1. Read the new reports of the project.
2. Decide the doubtful values.
3. List what is missing, with the reason.
4. Ask colleagues for what is missing.
```

Project P is an Argus project with a released schema of two fields, none calculated or high-risk, no review rules, and three companies: A and B each have one annual report with text, C has none. The stand-ins for reading give A and B one value each that goes to review and one that is accepted, all with the period end 2025-12-31. Answer T is the `TaskPlan` stand-in with the plan steps `r` (`read_reports`, P) and `g` (`list_gaps`, P) and the file steps 1 `arp` [`r`], 2 `person`, 3 `arp` [`g`], 4 `missing`. Plan L is the plan drafted from F with T.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | no task | the analyst posts F to `/api/tasks` | 201; `name` `Collect climate data`, `version` 1, `steps` has 4 texts, the second `Decide the doubtful values.` | holdout |
| AC-2 | F with the heading `### schritte` in place of `## Steps` | it is posted | 201 with the same 4 steps | holdout |
| AC-3 | an empty file | it is posted | 422 `The file is empty.` | holdout |
| AC-4 | F filled up to 20,001 characters | it is posted | 422 with the message on length | holdout |
| AC-5 | F without its `# ` line, and F with a name of 121 characters | each is posted | 422 with the message on the name | holdout |
| AC-6 | F without the heading `Steps`, F with the numbers 1, 2, 4, and F with 31 steps | each is posted | 422 with the message on the steps | holdout |
| AC-7 | F with an indented line `   1. Check the year.` below step 1 | it is posted | 4 steps; the first is two lines long and ends with `1. Check the year.` | unit |
| AC-8 | F is stored | F is posted to its `/versions` | 409 `This is already the newest version.` | holdout |
| AC-9 | F is stored | F with a fifth step is posted to its `/versions` | 201 with `version` 2 and 5 steps | holdout |
| AC-10 | AC-9 is done | `GET /api/tasks/{id}?version=1` | `text` equals F | holdout |
| AC-11 | no such task | `GET /api/tasks/task_000000000000` | 404 `Unknown task.` | holdout |
| AC-12 | F is stored | the viewer posts F to `/api/tasks` | 403 | holdout |
| AC-13 | F is stored | the viewer reads `GET /api/tasks/{id}` | 200 with the text | holdout |
| AC-14 | F is stored, T | the analyst posts to `/api/tasks/{id}/plan` | 201; `status` `draft`; `brief` `Collect climate data`; `dry_run` has the kinds `read_reports`, `list_gaps` in this order | holdout |
| AC-15 | AC-14 is done | `GET /api/plans/{id}` | `task.version` 1 and `task.file_steps` with `who` `arp`, `person`, `arp`, `missing` and the four texts of F | holdout |
| AC-16 | AC-14 is done, then version 2 is posted | `GET /api/plans/{id}` | `task` is the same as in AC-15 | holdout |
| AC-17 | AC-14 is done, then a second task is posted | `GET /api/tasks` | the second task first, with `plan_id` null; then F with the id of plan L and `plan_status` `draft` | holdout |
| AC-18 | AC-14 is done, nobody approved | 10 seconds pass and `arp plan worker --once` ran | P has no run | holdout |
| AC-19 | the stand-in leaves out file step 4 both times | a plan is drafted | 422, `GET /api/plans` lists no new plan, `calls.jsonl` has two `TaskPlan` lines | holdout |
| AC-20 | the stand-in leaves it out the first time and gives T the second time | a plan is drafted | 201 | holdout |
| AC-21 | a stand-in where file step 1 is `arp` without a plan step | a plan is drafted | 422 | unit |
| AC-22 | a stand-in where no file step names `g` | a plan is drafted | 422 | unit |
| AC-23 | a stand-in with no plan step and four `missing` | a plan is drafted | 422 `ARP cannot do any step of this task yet.`, one `TaskPlan` line | holdout |
| AC-24 | a stand-in that names an unknown project | a plan is drafted | 422, the message contains that id | holdout |
| AC-25 | plan L, approved and started | the run of P ended, nothing decided | the plan is `awaiting_review` at step 1, whose `run_id` is a run of P | holdout |
| AC-26 | AC-25 | the analyst approves A's queued value and confirms B's as not disclosed, and `arp plan worker --once` ran | within 30 seconds the plan is `done`; step 2 has `year` 2025 and `ready` 1 | holdout |
| AC-27 | AC-26 | `gaps` of step 2 is read | three entries, by name: A `read` with `not_approved` 1; B `read` with `not_approved` 1 and `not_disclosed` 1; C `no_report`; all other numbers 0 | holdout |
| AC-28 | AC-26 | `GET /api/argus/projects/{P}/datasets` | no dataset | holdout |
| AC-29 | P was read and nothing decided; a plan with `g` alone | it ran | A and B each have `waiting` 1 and `not_approved` 1; `ready` 0 | holdout |
| AC-30 | P was read, a report for C came after the run; a plan with `g` alone | it ran | C is `not_read` | holdout |
| AC-31 | the stand-ins find nothing for A's second field, and nobody confirmed that; P was read; a plan with `g` alone | it ran | A has `nothing_found` 1 | holdout |
| AC-32 | P has a second period end, 2024-12-31, with one approved value; a plan with `g` alone and `year` 2024 | it ran | `year` 2024, `ready` 1 | holdout |
| AC-33 | P was read and no report is new | plan L is approved and started | step 1 is `done` with `run_id` null, and P has no new run | holdout |
| AC-34 | P was read and no report is new; step `r` has `scope` `all` | the plan is approved and started | step 1 has a new run of P that reads A and B | holdout |
| AC-35 | a run of P is going | plan L is approved and started | the plan is `failed`; its `error` contains `A run of this project is still going.` | holdout |
| AC-36 | plan L runs, one company read at a time | the run of its step 1 is cancelled before the first company ends | the plan is `failed`; its `error` contains `The run ended cancelled.` | unit |
| AC-37 | plan L as a draft | its steps are edited so that only `r` is left | file step 3 is served as `missing` with the note `Removed from the plan.` | holdout |
| AC-38 | plan L as a draft | its steps are edited to name an unknown project | 422 with that id | holdout |
| AC-39 | plan L as a draft; the stand-in `PlanSteps` answers L's steps with `scope` `all` | the analyst asks for `Read everything again.` (`/revise`) | still `draft`, step 1 has `scope` `all`, `task.file_steps` as before | holdout |
| AC-40 | today's `main` and this change, the same question and context | the system prompt and the prompt of a plan drafted from a question are compared | both are equal byte for byte | unit |
| AC-41 | a plan drafted from a question | `GET /api/plans/{id}` | `task` is null | holdout |
| AC-42 | the state model of plan steps, with a `read_reports` step that may crash in its start | any sequence of its actions | P8: one attempt of the step never has two runs, and it never fails because of its own run | unit |
| AC-43 | journey: P, T, no task | the analyst opens `#/agent`, clicks `Tasks`, uploads F, clicks `Draft a plan`, then `Approve and run`, decides the two queued values through `Review it`, `arp plan worker --once` runs, and the analyst returns to the plan | the plan shows `1 value ready to hand over` and `What is missing` with three companies; the same after a reload | holdout |
| AC-44 | journey: F is stored | the analyst clicks `New version` on `#/agent?mode=tasks` and picks F with a fifth step | the row shows version 2 and 5 steps; the same after a reload | holdout |
| AC-45 | AC-14 is done | the plan is opened as a draft | the table `Steps of the file` shows `ARP`, `You`, `ARP`, `Not possible yet`; step 1 shows `2 companies, 2 documents, cost unknown` | evaluator |
| AC-46 | no task | `#/agent?mode=tasks` is opened | `No task yet. Upload a file that describes one.` | evaluator |
| AC-47 | one task | the viewer opens the page | the task is listed, and there is no `Upload a task file`, `Draft a plan` or `New version` | evaluator |
| AC-48 | a file without steps | it is uploaded on the page | the message on the steps stands on the page, and the list is unchanged | evaluator |
| AC-49 | 40 tasks | the page is opened at 1440 and at 390 pixels width | the list scrolls inside its frame, and the page does not scroll sideways | evaluator |
| AC-50 | AC-31, then a person confirmed that field as not disclosed; a plan with `g` alone and `year` 2025 | it ran | A has `nothing_found` 0 and `not_disclosed` 1 | unit |
| AC-51 | a draft plan from a question | its steps are edited to one `read_reports` step of P | 200 | holdout |

Slice 1 has AC-1 to AC-42, AC-50 and AC-51, slice 2 AC-43 to AC-49.

Must not change: the prompt of plans drafted from a question (AC-40), plans without a task (AC-41), that nothing runs before approval (AC-18), and that only a person hands values over (AC-28).
