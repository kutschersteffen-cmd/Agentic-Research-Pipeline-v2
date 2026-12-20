# Design Studio: fix what is on main and keep one scoring engine

Status: Approved (self-approved once spec-critic read `Ready for approval`, under the owner's standing rule of 2026-11-28; the owner chose "Fix and cut to one engine" on audit card H6, 2026-12-20 17:20 UTC)
Risk: slice 1 `risk:normal`, slice 2 `risk:high` (it changes which grades a framework can be ratified with)
Spec slug: `design-studio-one-engine`
Source: ranked audit 2026-12-20, bundle H6 (F4-08, F3-04 = F4-09, F3-20, F3-23, F3-24, F4-17, OP-03 to OP-14)

## Decisions for the owner

All taken on card H6; nothing is open. In short: the Design Studio code merged with #698 is fixed, and the second
scoring engine in `scoring_architectures.py` is deleted, so `framework_engine.py` is the only code that scores a company.

## What a user can do afterwards that they cannot do today

- Click "Export Report (.md)" or "Export Spec (.md)" and get the file (today both end in a cancelled 401 download).
- Run a what-if on one company: change the score of one or more components and see that company's score, grade and rule
  trace under the draft's rules (today the what-if ignores which company was picked, and takes raw JSON).
- Trust that a ratified framework is graded the way its saved settings say: a draft whose settings the live engine does not
  use (another architecture, a rating scale other than 0 to 100, a rule with several conditions) is refused at submit, with
  the reason, instead of being ratified and graded as if it had the default settings.

## Why it is shaped like this

`framework_engine.assess` is the only engine that scores real companies; it reads components, rules and grades on a 0 to 100
score. #698 added `scoring_architectures.py` (789 lines): a second engine (flat, staged, canvas, five paradigms) that only
the What-If table calls. The two disagree on grade picking and on rules, and the second one can never produce a stored grade.
Instead of wiring it into the first, this spec removes it. What-if becomes "the try-on-a-company call, with some component
scores replaced", so it starts from the company's own current scores and cannot disagree with the live engine.

What this does to the findings:

| Finding | Where it lands |
|---|---|
| F4-08 export 401, base URL | Slice 1: both downloads go through `FileLink` (bearer token, `API_BASE`) |
| F3-04 = F4-09 custom indicators 500 | Slice 2: store and its two routes deleted; there was never a UI |
| OP-03 null crashes | Slice 2: `compare-paradigms` and the old what-if are deleted |
| OP-04 saved settings the live engine ignores | Slice 2: refused at submit, ratify and try-on (rows AC-8 to AC-13, AC-20, FW6) |
| OP-05 grades on custom scales | Slice 2: the second grade picker is deleted; a non-default scale is refused before any grade is shown |
| OP-06 what-if ignores the company | Slice 2: AC-14 to AC-19, AC-28, AC-29 |
| OP-07 staged unlock, OP-10 imported indicators | Slice 2: both live only in code that is deleted |
| OP-08 canvas | Slice 2: valid template keys, EU Taxonomy template removed (the catalog has no such keys), cycle refused on save |
| OP-11 scale editor re-sorts | Slice 1: AC-4 |
| OP-12 eight uncalled endpoints | Slice 2: AC-6 |
| OP-13 one engine | Slice 2 |
| OP-14 speculative paradigms | Slice 2: `paradigm`, `power_mean_p`, `matrix_config`, `notching_config`, `ladder_config` leave the model and the UI |
| F3-20 no spec rows or holdouts | This file, and the holdouts the test-writer writes for it |
| F3-23 ESMA block | Slice 1: AC-5 |
| F3-24 `schema.json` empty | Slice 2: the route is deleted (AC-6) |
| F4-17 what-if is a JSON textarea | Slice 2: AC-26, AC-27 |

## Slices

1. **Slice 1, frontend only (`risk:normal`)**: AC-1 to AC-5.
2. **Slice 2, backend and its UI (`risk:high`)**: AC-6 to AC-33 and FW6. Builds after slice 1 is merged. Net about 1,500 lines out.

## Rules this spec fixes

- **Order of checks.** Submit: the existing checks (own draft, sector, schema, weights, known schema), then unscored. Ratify: the existing
  checks (role, author, status), then unscored. Try-on: `check_scoring`, then unscored, then unknown component, then score range.
- **Numbers in messages.** A whole number prints without decimals (`1`, `10`, as `framework_engine._figure` does), any other as
  stored (`0.5`).
- **Unscored settings.** A scoring is *unscored* when it has any of: `architecture` other than `pillar` (absent counts as
  `pillar`); a `scale_config` whose `min` is not 0 or whose `max` is not 100 (its `unit` is a label and does not count); a rule
  whose `conditions` list has at least one entry. Drafts with such settings can still be saved.
- **Refusal message.** `Not scored yet: <list>.` where `<list>` joins, in this order and separated by `; `, `architecture <name>`,
  `rating scale <min> to <max>`, `compound rule conditions`. HTTP status 422.
- **Where it applies.** `POST .../versions/{v}/submit`, `POST .../versions/{v}/ratify` and `POST .../companies/{ref}/try`.
  Saving (`PUT .../versions/{v}`) stays allowed.
- **Scores are validated in code, not by Pydantic.** A `scores` value that is below 0, above 100 or not a number gives
  `A score is between 0 and 100.` (422).
- **Score overrides.** `POST .../companies/{ref}/try` takes an optional `scores` object: component id to a number from 0 to 100.
  Each named component uses that number as its group score for that company; every other component keeps the company's current score
  from the latest ratified scorecard (null when it has none). Without `scores` the response is exactly what it is today.
- **Stored data.** Versions already stored as `to_ratify` or `live` with unscored settings are left as they are; ratify refuses
  the `to_ratify` ones (AC-13). No data migration.
- **Canvas on save.** A `canvas_graph` that has a directed cycle is refused by `PUT .../versions/{v}` and by create, with
  `Cycle in the canvas: <ids>.` (422): the ids of the nodes that lie on or behind a cycle (those Kahn's sort cannot order),
  sorted alphabetically and joined by `, `. A self-loop `a`→`a` gives `Cycle in the canvas: a.`

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Signed in as an analyst, demo pack imported, `#/transition/scorecard?fw=fw_climate_transition` and a company picked under "Try it on a company" | Click "Export Report (.md)" | The browser saves `<framework_id>-<ref>-report.md`, 200, non-empty, first line starts `# Executive Assessment Report`; the download request carried an `Authorization: Bearer` header | holdout |
| AC-2 | A draft of `fw_climate_transition` (v2) open on its Ratify step | Click "Export Spec (.md)" | The browser saves `<framework_id>-spec.md`, 200, first line starts `# `; the download request carried an `Authorization: Bearer` header | holdout |
| AC-3 | `fw_climate_transition` live, one of its companies `<ref>`, an analyst token | `GET /api/design-studio/frameworks/fw_climate_transition/companies/<ref>/report.md` with the token | 200, `Content-Type: text/markdown; charset=utf-8`, `Content-Disposition: attachment; filename="fw_climate_transition-<ref>-report.md"` | holdout |
| AC-3b | The API started with `ARP_AUTH_MODE=local` | The same GET without a token | 401 | unit |
| AC-4 | A draft whose grades are A 75, B 55, C 0, on the Scoring step | Select all of row 1's minimum field (it shows 75), then type `8`, then `0` | After `8` and after `80` (the field shows 8, then 80) row 1 is still labelled A, row 2 B with minimum 55 and row 3 C with minimum 0; the order of the three rows never changes | evaluator |
| AC-5 | A live framework whose six ESMA Annex III fields are empty, its Ratify step | Open the step | None of the six example sentences is shown in a field (each empty field reads `Not documented`); the text beside the heading reads exactly `Optional: 0/6 (0%)`; on a draft the editable fields keep their example sentences as placeholders | evaluator |
| AC-6 | The demo pack, an analyst token | Call each of: `POST /api/design-studio/reference-library/custom-indicators`; `DELETE /api/design-studio/reference-library/custom-indicators/x`; `POST /api/design-studio/frameworks/fw_climate_transition/versions/1/import-indicators`; `GET /api/design-studio/frameworks/fw_climate_transition/schema.json`; `POST /api/design-studio/frameworks/fw_climate_transition/validate-payload`; `POST /api/design-studio/frameworks/fw_climate_transition/versions/1/validate-architecture`; `POST /api/design-studio/frameworks/fw_climate_transition/versions/1/compare-paradigms`; `POST /api/design-studio/frameworks/fw_climate_transition/versions/1/canvas/validate`; `POST /api/design-studio/frameworks/fw_climate_transition/versions/1/canvas/evaluate`; `POST /api/design-studio/frameworks/fw_climate_transition/companies/<ref>/what-if` (each with body `{}`) | Every call answers 404 | holdout |
| AC-6b | `/openapi.json` | Read its `paths` | None of these templated paths is present: `/api/design-studio/reference-library/custom-indicators`, `/api/design-studio/reference-library/custom-indicators/{key}`, `/api/design-studio/frameworks/{framework_id}/versions/{version}/import-indicators`, `/api/design-studio/frameworks/{framework_id}/schema.json`, `/api/design-studio/frameworks/{framework_id}/validate-payload`, `/api/design-studio/frameworks/{framework_id}/versions/{version}/validate-architecture`, `/api/design-studio/frameworks/{framework_id}/versions/{version}/compare-paradigms`, `/api/design-studio/frameworks/{framework_id}/versions/{version}/canvas/validate`, `/api/design-studio/frameworks/{framework_id}/versions/{version}/canvas/evaluate`, `/api/design-studio/frameworks/{framework_id}/companies/{ref}/what-if` | unit |
| AC-7 | The demo pack, `fw_climate_transition` live | `GET .../companies/<ref>` for its first company | The body equals the fixture the test-writer recorded from `main` at `6d0765e` (credibility, feasibility, final_score, grade, components, rules) | holdout |
| AC-8 | A draft owned by the caller, otherwise ready to submit (a sector, a schema, weights adding to 100), with `scoring.architecture = "flat"` | `POST .../versions/<v>/submit` | 422, detail `Not scored yet: architecture flat.`; the version is still `draft` | holdout |
| AC-9 | A draft with `scoring.scale_config = {min: 1, max: 10, unit: "pts"}` and grades A 7, B 4, C 1 | Submit | 422, detail `Not scored yet: rating scale 1 to 10.` | holdout |
| AC-10 | A draft with one rule carrying `logic: "AND"` and `conditions` with one entry | Submit | 422, detail `Not scored yet: compound rule conditions.` | holdout |
| AC-11 | A draft with `architecture: "staged"`, scale 0 to 5 and a compound rule | Submit | 422, detail `Not scored yet: architecture staged; rating scale 0 to 5; compound rule conditions.` | holdout |
| AC-12 | A draft with `architecture: "pillar"`, `scale_config {min: 0, max: 100, unit: "%"}` and a rule with `logic: "AND"`, `conditions: []`, weights adding to 100, schema and sectors set | Submit | 200, status `to_ratify` | holdout |
| AC-13 | A version in status `to_ratify` stored with `architecture: "canvas"`, and an approver who is not the author | `POST .../ratify` | 422, detail `Not scored yet: architecture canvas.`; the version stays `to_ratify` (author, role and status checks come first) | unit |
| AC-14 | `fw_climate_transition` live, scoring body with `rules: []` and the default components and grades | `POST .../companies/<ref>/try` with `scores` giving every component 100 | 200 for two different companies: `credibility` 100.0, `final_score` 100.0, `grade` "A" for both | holdout |
| AC-15 | Same body, `rules: []`, default weights (25, 25, 20, 15, 15) | `try` with `scores {"ambition": 100, "levers": 0, "resources": 0, "governance": 0, "delivery": 0}` | `credibility` 25.0, `final_score` 25.0, `grade` "C"; `components` lists ambition 100.0 and the other four 0.0 | holdout |
| AC-16 | Same body, `rules: []`, grades A 75, B 55, C 0 | `try` with every component 55, then every component 54.9 | First answer `grade` "B", second `grade` "C" | holdout |
| AC-17 | Same body with `scores` naming only `ambition: 90` | `try` for a company, compare with `GET .../companies/<ref>` | `components` has ambition 90.0 and the four others equal to the GET's values (a null stays null); `try` without `scores` returns a body equal to the fixture the test-writer recorded from `main` at `6d0765e` | holdout |
| AC-17b | A live `fw_climate_transition`, `#/transition/scorecard?fw=fw_climate_transition`, a company picked, What-If closed | Read the score line | Credibility, final score and grade equal those of `GET .../companies/<ref>` for that company | holdout |
| AC-18 | `try` body with `scores {"nope": 50}` | Call | 422, detail `Unknown component: nope.` | holdout |
| AC-19 | `try` body with `scores {"ambition": 120}` | Call | 422, detail `A score is between 0 and 100.` | holdout |
| AC-20 | `try` body whose scoring has `architecture: "flat"` | Call | 422, detail `Not scored yet: architecture flat.` | holdout |
| AC-21 | A draft, and a `PUT .../versions/<v>` whose `scoring.canvas_graph` has nodes `a`, `b` and edges `a`→`b`, `b`→`a` | Call | 422, detail `Cycle in the canvas: a, b.` | holdout |
| AC-21b | `POST /api/design-studio/frameworks` with a name and the same cyclic `canvas_graph` | Call | 422, detail `Cycle in the canvas: a, b.`; `GET /frameworks` lists no new framework | holdout |
| AC-21c | A `PUT` whose `canvas_graph` has one node `a` and an edge `a`→`a` | Call | 422, detail `Cycle in the canvas: a.` | holdout |
| AC-22 | `GET /api/design-studio/canvas-templates` | Call | Exactly two templates, ids `tpl_transition_gate` and `tpl_empty`; every `config.key` of their indicator nodes is a `key` in `GET /api/design-studio/reference-library` | holdout |
| AC-23 | `/openapi.json` | Read the `FrameworkScoring` schema | It has no property `paradigm`, `power_mean_p`, `matrix_config`, `notching_config` or `ladder_config` | unit |
| AC-24 | A draft of `fw_climate_transition` (v2) on the Scoring step, signed in as its author | Look at "Rating Architect" | No "Synthesis Paradigm" group is shown | evaluator |
| AC-24b | The same screen | Click "Flat Checklist" | The text `Not scored yet: architecture flat. You can save this draft; it cannot be submitted until the live engine supports it.` is shown | evaluator |
| AC-25 | The same draft, architecture Flat Checklist, on the Ratify step | Click "Submit for ratification" | The decision box shows `Not scored yet: architecture flat.` and the version stays a draft after a reload | holdout |
| AC-26 | Demo pack, a new draft version (v2) of `fw_climate_transition` on its Scoring step, signed in as the author | Choose a company under "Try it on a company", click "Glass-Box What-If" | One number field per component, labelled `<component name> score`, each prefilled with that company's current score (empty when it has none); no field for JSON | holdout |
| AC-27 | A draft of `fw_climate_transition` (v2) saved with `rules: []`, its Scoring step open, a company chosen and What-If open | Set every component field to 90, click "Run What-If", reload the page, repeat | After each run the score line reads `Credibility 90.0 · Final 90.0 · Grade A` and shows the picked company's name | holdout |
| AC-29 | A draft of `fw_climate_transition` (v2) with the default rules and the first company of `GET .../companies` whose `pillars.any_pillar` is `blocks` (the demo pack has at least one; otherwise the test-writer adds a barrier rating that blocks) | `try` with `scores` 100 for every component | `final_score` 55.0; `rules[0]` has `fired: true` and `text` `Any pillar = Blocks → Cap the score at 55` | holdout |
| AC-29b | The same draft and company on the What-If panel | Set every component field to 100 and click "Run What-If" | The rule list shows the line `Any pillar = Blocks → Cap the score at 55` followed by the word `fired`, and the score line reads `Final 55.0` | holdout |
| AC-28 | Two companies of one framework whose current scores from the latest ratified scorecard are `levers` 40.0 and 80.0 and null for the other four components (the test-writer builds that scorecard through the transition-projects scorecard API, group ids equal to the component ids, and ratifies it); body with `rules: []` and default weights | `try` for each with `scores {"ambition": 100}` | `credibility` 70.0 for the first and 90.0 for the second | holdout |
| AC-30 | `fw_climate_transition` live | `GET /api/design-studio/frameworks/fw_climate_transition/spec.md` | 200, first line starts `# `, `Content-Disposition: attachment; filename="fw_climate_transition-spec.md"` | holdout |
| AC-31 | The demo pack, an EU Taxonomy activity id `<id>` from `GET /reference-library/eu-taxonomy` | `POST /api/design-studio/reference-library/eu-taxonomy/<id>/install-schema` | 201, body `schema_id` equals the one `POST .../schema-draft` returns for the same id | holdout |
| AC-32 | The demo pack | `GET /api/design-studio/reference-library`, `/reference-library/crosswalk`, `/reference-library/eu-taxonomy` | Each 200, and the `indicators` count of the first equals the count recorded from `main` at `6d0765e` | holdout |
| AC-33 | `fw_climate_transition` live with a saved assessment | `GET .../assessments/<id>/export.csv` and `GET .../barriers` | 200 each, bodies equal to the fixtures the test-writer recorded from `main` at `6d0765e` | holdout |
| FW6 | Any sequence of create, edit, submit, return, ratify, new version and delete on frameworks | After every step | A version with unscored settings is never `to_ratify` or `live` (state rule FW6, added to `backend/tests/state_models/test_frameworks.py`) | unit |

Must not change: the score line of "Try it on a company" without What-If (AC-17b), the company screen and assessments
(AC-7, AC-33), the reference-library reads and EU Taxonomy install (AC-31, AC-32), `GET /canvas-templates` (AC-22) and the
spec export (AC-30).

Supersedes: `design-studio-multi-arch-engine` AC-2, AC-3, AC-4, AC-5 and AC-7 (their unit tests go with the code they test);
its AC-1 (without the `paradigm` clause) and AC-6 stay as backend unit tests. `design-studio-reference-library`: no rows retired.
Neither spec has holdout rows.

## Glossary and decisions

- *Unscored settings*: see "Rules this spec fixes". The word "unscored" appears only in the refusal message `Not scored yet`.
- Defaults chosen here: the EU Taxonomy canvas template is removed rather than given new catalog keys; the Rating Architect
  UI stays for drafts (architecture buttons, scale editor, canvas builder) and is not deleted; the API base for downloads is
  `API_BASE`, as every other download uses.
- Next step up (not in this spec): make `framework_engine.assess` read a second architecture or a non-default scale. It
  needs its own spec with rows on stored grades.
