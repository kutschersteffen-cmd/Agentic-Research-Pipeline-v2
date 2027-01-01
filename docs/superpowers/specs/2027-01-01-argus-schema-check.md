# Argus calibration: check the schema before reading

Status: approved by the owner on 2027-01-01 (German plan shown as a file, decision card in the thread)
Slug: `argus-schema-check`
Risk: `risk:normal` (no table, no migration, no change to what a run reads)

## Why

A schema asks only for facts printed in a report; code calculates, and assessments are a step of their own (owner's rule). Until
now nothing checked that before money was spent on reading. Asked only to "find problems", a model named about half of the fields
that break the rule. Asked about every field on its own, it named 8 of 9 and no false one among 44, on 60 fields the wording was
not written on. Both measured with Claude as a stand-in for Gemini, so the numbers are a first sign and no proof.

## Decisions

1. **One question per field** (`schema_check.py`): does the model only copy, or must it calculate or assess? The wording is the
   measured one and stays in code. Fields the app computes itself are not asked about.
2. **Unclear fields** come from the same call, at most 12 per schema. A new text for one is an ordinary `instruction` proposal.
3. **Part of the calibration agent.** A check is an analysis document with `schema_check` set, run by the same job. It needs no run.
   It does not replace the newest analysis, and the workbench takes proposals of both.
4. **The base rule also holds for the wording the agent writes** after a run (`improve.py`).
5. Nothing changes on its own. The critical reviewer stays as it is.

Left out until they are needed: a second model call that checks the findings, hiding a finding for good, add-on schemas.

## Acceptance

| ID | Given / when | Then | Checked by |
|---|---|---|---|
| AC-1 | a project with a schema and no run; `POST .../calibration {"schema_check": true}` | `done` with `schema_check.checked`, `cost_usd` and the findings; `runs_read` 0 | unit |
| AC-2 | the model says a field calculates or assesses | a finding of that kind with the words that cause it | unit |
| AC-3 | a field the app computes (`computed_from`, `derived_rule`) | not in the prompt and not in `checked` | unit |
| AC-4 | the model leaves a field out of its answer | its name is in `unchecked`; the page says "Not checked" | unit |
| AC-5 | an unclear field with a new text | a proposal `instruction`; `Try in workbench` opens the workbench with it | evaluator |
| AC-6 | the check is done | project and schema are as before | unit |
| AC-7 | a viewer | 403 on the start; the last result can be read, without the button | unit |
| AC-8 | an analysis without `schema_check` | as before; `GET .../calibration/latest` never returns a check | unit |
| AC-9 | the schema moved to another version after the check | the page says to check it again | unit |
| AC-10 | the 60 measured fields, read by the check model of the app | at least 80 % of the breaches found, at most 10 % of the facts named | golden: `python scripts/schema_check_golden.py` from `backend/`; a paid run the owner agrees to first. The expected answers are a larger model's reading of the owner's rule, checked by no person; 7 disputed fields do not count |
