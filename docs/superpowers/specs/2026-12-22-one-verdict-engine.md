# One verdict engine for "how good is this company's transition?"

Status: Approved 2026-12-22 (Steffen approved the recommended options for the 21 Dec review, 23:41 Berlin). Steps that change stored data (re-scoring, data migrations, dropping tables) still go to the owner with a dry-run diff before they run.
Spec slug: `one-verdict-engine`
Size: `L`, 6 slices, one PR each, off `main`, in order (slice 5 may go any time after 1)
Source: code review 2026-12-21, lane S6: S6-07 (three verdicts), S6-01, S6-04, S6-05, S6-08, S6-10. Base: `main` at `32f6259`.

## Problem

On the demo pack NextEra is grade C (Design Studio framework, `framework_engine.py`), CCC / F (scorecard assessment,
`scorecard/engine.py` + `assessments.py`) and AAA 100 (Argus rating, `ratings_engine.py`). Both Design Studio paths send
grades to StewardIQ and the last one wins. The framework reads its component points from a scorecard group with the same
id (`framework_companies._group_scores`), so what the Scorecard Builder's template creates (`G1`..`G4`) never counts.

In two sentences: the **framework grade on Plan assessment becomes the only transition verdict**, and each framework
component holds its own metrics, scored by the rating engine. The scorecard engine, the Scorecard Builder and
Assessments & Rankings go; the two things only that screen could do (four-eyes override, programme push) move to Plan
assessment.

## Decisions taken (owner approved recommended options on 21 Dec)

1. **The framework grade is the transition verdict.** It is what Plan assessment and the company screen show today.
2. **Points come from one engine, `ratings_engine.py`.** A component is a list of metrics (`field_id`, `weight`,
   `missing_policy`, rule `yes_no` / `scale` / `enum` / `rank`), the rating builder's metric unchanged. No reference to
   another stored object, so there is no id to match. The metrics are ratified with the framework version.
3. **Argus Ratings stay as they are** on screen, as general field ratings. They never send a grade to StewardIQ (true
   today and pinned by AC-23b). A rating's letter is not the transition verdict; it has no barrier caps.
4. **Nothing stored changes by deploying.** Converting is a command: without `--apply` it only writes a before/after
   report; with `--apply` it writes **drafts**, which a second person ratifies. Stored assessments, handoffs and live
   StewardIQ grades are never recomputed.
5. **Only what counts today is carried.** A scorecard group becomes component metrics only when its id equals a
   component id (what the engine reads now). Groups that never counted (`G1`..`G4`) are listed in the report, not mapped.
6. **Override and programme push move to Plan assessment**, with a picker of saved runs (a second approver must be able
   to open the run). Past scorecard assessments are exported to CSV by the report; their screen goes.
7. **Metrics replace "Built from".** The unused `components[].inputs` list is dropped on the next save.
8. **Rating architectures go** (Flat, Staged, Canvas, scale bounds, "Metric" rules in the rule form). Stored rules that
   read a metric stay stored and keep their current behaviour.

## Design

### Engine
- `ScoringComponent` gets `metrics: list[Metric] = []` (`ratings_engine.Metric`; `missing_policy` default `reweight`).
- Component score = the rating engine's weighted theme score, `100 × Σ(w·points) / Σ(w·top)`, **not floored** (rating
  screens still floor). `rank` compares all companies of the framework. A component with no counted metric, or whose
  counted metrics all have weight 0, has no score (`No score`), as has one with a missing `exclude` metric; credibility
  then works as today (weighted mean of the scored components, else walk and talk).
- `field_id` is any non-retired field of the field registry (with or without values) or a bundled or ratified indicator
  of the framework's project (an id in both is one field). The `Edit metrics` picker offers `GET /api/ratings/fields`
  plus those indicators. Values are those `project_companies` returns (analyst input wins over Argus). Metric fields
  that are not preset fields are read in a second call, so which companies are members, and which preset facts count as
  fresh, stay as today. `project_companies` gets the `raw_fields` argument of `argus_companies`, so enum-rule fields
  keep their text.
- `scorecard/engine.py`, `definition.py`, `ast.py`: the three things the rating engine needs (`rule_output`,
  `top_points`, the rule and band models) move into `ratings_engine.py`; the folder goes.
- Refusals on save and on `try` (422): `Unknown field: <id>.`; `field <id> is used more than once` (across all
  components); `field <id>: rank needs a number field` (any data type but number, currency amount, percentage).
- A save drops `components[].inputs` (the field leaves `ScoringComponent`; reads no longer return it).
- Transitional, slices 1 to 3 only: a component with **no** metrics keeps reading the scorecard group of the same id.
  A component with at least one metric reads only its metrics. From slice 4, a component with no metrics has no score.

### Converting what is stored: `arp db verdict-migrate --out DIR [--apply --author USER]`
A **convertible** group is `pct_of_max` with at least one `yes_no`, `scale` or `enum` indicator; its group cap and
conditional indicators are dropped and listed. Also dropped and listed: an indicator whose id is not a valid metric
`field_id` (`unknown field`; this includes the computed `walk_pct`, `redlines_breached`, `abatement_on_l_or_m_tech_pct`
and the like) and, in a second component, an id already carried by an earlier one (`field used more than once`). A group
with nothing left is not convertible. The `reason` strings are exactly: `matches no component`,
`peer_min_max is not supported`, `raw_weighted_sum is not supported`, `group cap`, `conditional rule`, `unknown field`,
`field used more than once`, `override not carried`, `open version`, `setting not scored`, `weights not whole`. Without `--apply` nothing is written to the database. It writes into `DIR`:
- `diff.csv`: `kind,id,version,company,issuer_ref,old_score,old_grade,new_score,new_grade`. `kind` = `framework` (every
  company of every live framework, changed or not) or `rating` (every company of every format-1 rating's latest ratified
  version). Old = today's result, new = the result of the converted definition on the same values.
- `not_carried.csv`: `kind,id,item,reason`: groups matching no component, conditional rules, group caps, `peer_min_max`
  and `raw_weighted_sum` groups, open and ratified assessment overrides, frameworks skipped because they have an open
  version, stored drafts with an architecture, custom scale or compound rules.
- `live_grades.csv`: `issuer_ref,grade,source_id,new_grade` for every live StewardIQ grade.
- `assessments/<assessment_id>.csv`: the existing export of every stored scorecard assessment.

`live_grades.csv` `new_grade` is the converted framework grade of that issuer in the framework whose project made the
handoff, empty when there is none. `DIR` is created if missing, files in it are overwritten, exit code 0.

With `--apply --author U` (without `--author`: exit 2, nothing written) it also creates, for each framework whose live
version has a component without metrics and with a convertible group of the same id (in the latest ratified scorecard of the framework's own
project), one new draft version, a copy of the live one plus those metrics, authored by `U`, and for each format-1 rating one format-2 draft version (group → pillar with one theme) authored by `U`.
Framework metric weights are copied as stored (no whole-number rule). A format-1 rating that cannot be expressed
(non-whole weights, `peer_min_max`, `raw_weighted_sum`) is listed, not converted. A second `--apply` creates nothing.

**Order for the owner:** run without `--apply` → read the three CSVs → approve → run with `--apply` → a second person
ratifies the drafts. Only then merge slice 4. A framework with an open version is skipped: submit or delete that version
first. Slice 4 removes the old scoring code and with it `verdict-migrate`, so the command runs on the release of
slices 2 and 3 only.

### Screens and routes
- **Scoring step / Scoring screen:** the `Built from` column lists the component's metrics; `Edit metrics` on a draft
  opens a list with add (Argus fields and project indicators), remove, weight, missing policy and the existing rule
  editor (`components/rating/MetricDetail.tsx`). Read-only when locked.
- **Plan assessment:** a `Saved run` picker (newest first, entries `<created_at> · v<version> · <created_by>`; a new run
  is selected when saved) above the run buttons; choosing a run shows its companies with
  a grade, `computed <grade>` when overridden, and per company `Propose override` (grade, rationale required, evidence
  link) / `Ratify` for an approver; a row checkbox, a `Programme name` input and
  `Push selected to StewardIQ programme`; `Ratify` shows to approvers only. `Send grades to StewardIQ` sends the
  selected run's grades, overrides applied.
- Overrides are applied on read: the run, its CSV, the handoff and the programme asks all see the ratified grade.
- **New routes** (under `/api/design-studio/frameworks/{framework_id}/assessments/{assessment_id}`):
  `POST /overrides` (analyst), `POST /overrides/{override_id}/ratify` (approver), `POST /programme` (analyst). A run
  stores per company the asks: `{kind: "indicator", indicator_id, text}` for each metric with 0 points (or missing under
  `score_0`), `text` being the indicator's question, else the id; and `{kind: "lever", lever, verdict}` for each lever
  whose `audit.company_audit` verdict is `tech_barrier_dependent` or `unfunded_delayed`.
- Override body `{issuer_ref, grade, rationale, evidence_url?}`; `rationale` must not be blank (422). The override is
  `{override_id, issuer_ref, grade, rationale, evidence_url, status, proposed_by, proposed_at, ratified_by,
  ratified_at}`, `status` `proposed` / `ratified` / `superseded`, stored in the run's document and written through
  `repo.update`. A new proposal supersedes the company's open one. A run's companies gain `computed_grade` (always the
  stored grade), `override_status` (status of the newest override, else null) and `overrides`; `grade` and
  `stewardiq_grade` follow the newest ratified override. A company not in the run: 404
  `<ref> is not in assessment <id>.`; unknown override: 404; ratifying a non-proposed one: 409
  `This override is <status>.`
- `POST /programme` body `{issuer_refs, programme_name | programme_id}` answers 201 with the stored handoff
  (`handoff_id`, `programme_id`, `issuer_ids`, `members`, `asks`); empty `issuer_refs` is a 422.
  `GET /api/transition-projects/{project_id}/handoffs/{handoff_id}` stays. Grade check: `Grade <g> is not on this framework's scale.` (422). Four eyes:
  `four-eyes: the proposer cannot ratify their own override` (403).
- **Go (slice 4):** screens `ScorecardBuilder.tsx`, `Assessments.tsx`; most of `lib/transitionScorecard.ts` (the Schema
  Studio part stays); nav entry `Assessments & Rankings`; `#/transition/assessments` redirects to `#/transition/plans`;
  `?tab=builder` shows Scoring. Routes: all of `/api/transition-projects/{project_id}/scorecards*` (7) and
  `/assessments*` (8, including both handoffs). Backend: `assessments.py`, the project half of `scorecards.py`
  (`preview`, `company_values`, `latest_ratified`), format-1 rating code (S6-10), `arp db verdict-migrate`. Every rating
  endpoint that would evaluate or copy a format-1 version answers 410; a format-1 body is a 422; `by-company` and
  `audit-h2-report` skip such ratings; `GET /api/ratings/{id}` still returns the stored definition.
- **Go (slice 5):** `ArchitectureBlueprint`, `CanvasBuilder`, `RatingArchitectHeader`, `RatingScaleEditor` scale bounds,
  `canvas_templates.py` and `GET /canvas-templates`, `FlatConfig` / `StagedConfig` / `Canvas*` models, `_check_canvas`,
  `Metric` in the rule form. `unscored_settings` stays for ratify, so a stored version with such keys is still refused.
- **Tables:** `scorecards` stays (ratings live there). `assessment_handoffs` stays (live grades).
  `assessment_snapshots` and `assessment_issuer_scores` are no longer read after slice 4 and are dropped in slice 6.
- **Guard (slice 4):** Alembic revision (no DDL) that fails with
  `On the previous release run "arp db verdict-migrate --apply" and ratify first: <framework and rating ids>.` (ids
  sorted, comma-separated; the checks are written in the revision itself, not imported from removed code) while (a) a live framework version has a
  component without metrics whose id is a convertible group of its own project's latest ratified scorecard, or (b) a
  rating's latest ratified version is format 1 and can be converted. What cannot be converted does not block; it is in
  `not_carried.csv`, which the owner approved.

## Slices

| # | Content | Rows | Risk | Est. prod LOC |
|---|---|---|---|---|
| 1 | Component metrics in the engine and the Scoring step editor; fallback kept | AC-1 to AC-10, AC-36 | `risk:high` | +220 |
| 2 | `arp db verdict-migrate` | AC-11 to AC-15, FW9 | `risk:high` (writes drafts) | +200 |
| 3 | Plan assessment: saved runs, override, programme push | AC-16 to AC-22b, AC-35, FA1 to FA4 | `risk:high` (changes sent grades) | +220 |
| 4 | Remove the scorecard path, format 1 and `verdict-migrate`; guard revision; needs step "Order for the owner" done | AC-23 to AC-29b | `risk:high` | -2,100 |
| 5 | Remove rating architectures | AC-30 to AC-33 | `risk:normal` | -850 |
| 6 | Drop the two assessment tables; merge only once the owner has the CSVs | AC-34 | `risk:high` (DDL) | -40 (+ revision) |

Net about **-2,350** production lines (S6 estimated -2,500; ratings stay, and override and programme push are kept). API changes need `export_openapi.py` + `gen:api`.

## Non-goals
Argus rating screens and rating maths; barrier matrix, feasibility and conclusion maths; the 0-100 scale; merging the two
`CompanyTransition` screens; renaming ratings; report pipelines (S6-09); S6-02, S6-06 (separate quick fixes).

## Acceptance

Slices 1 and 3 have journey rows, so each gets a throwaway prototype first (factory stage 1b).

Setup used below, unless a row says otherwise: the app of `backend/scripts/e2e_stack.sh up` with its auth tokens (no
demo pack; it has none). **Fixture F:**
two ratified boolean indicators `i1`, `i2` in `fw_climate_transition`'s project; companies X (`i1` true, `i2` false),
Y (`i1` true, `i2` true), Z (`i1` true, `i2` not set), values saved with `PUT /api/transition-projects/climate_transition/companies/{ref}/inputs`;
X, Y, Z are the ids of the first three issuers of the StewardIQ worklist; **scoring S:**
the default components and weights, grades A 75 / B 55 / C 0, `rules: []`, component `ambition` with metrics `i1`, `i2`
(`yes_no`, weight 1, `reweight`), no other metrics, no ratified scorecard. **Run R:** S submitted, ratified by a second user, then `POST .../assessments`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | F, S | `POST .../frameworks/fw_climate_transition/companies/<ref>/try` with S for X and Y | X: `components` `ambition` 50.0, the other four null, `credibility` 50.0, `grade` `C`. Y: 100.0, 100.0, `A` | holdout |
| AC-2 | F, S | `try` for Z, then again with metric `i2` `missing_policy: "score_0"` | `ambition` 100.0, then 50.0 | holdout |
| AC-3 | F, S with `ambition` metric `i1` weight 2, `i2` weight 1 | `try` for X | `ambition` 66.7 | holdout |
| AC-4 | S with a metric `field_id` `nope` | `PUT` the draft version | 422, `Unknown field: nope.`; a following `GET` shows the previous scoring | holdout |
| AC-4b | As AC-4 | `try` for X with that scoring | 422, `Unknown field: nope.` | holdout |
| AC-5 | S with `i1` in `ambition` and in `levers` | `PUT` the draft version | 422, `field i1 is used more than once` | holdout |
| AC-6 | S with a `rank` rule on `i1` | `PUT` the draft version | 422, `field i1: rank needs a number field` | holdout |
| AC-7 | An Argus enum field with a counted value `yes` for company X, metric with `enum` map `{"yes": 2, "no": 0}` as the only `ambition` metric | `try` for X | `ambition` 100.0 | unit |
| AC-7b | A ratified number indicator `n1`; X 1, Y 2, Z 3; metric `n1` with `rank`, `better: higher`, the only `ambition` metric | `try` for X, Y, Z | `ambition` 0.0, 50.0, 100.0 | holdout |
| AC-7c | F, `ambition` with one `yes_no` metric `i1` of weight 0 | `try` for X | `ambition` null | unit |
| AC-7d | A company whose only Argus fact is a non-preset field used as a metric, no stored inputs | `GET .../frameworks/fw_climate_transition/companies` | The company is not listed | unit |
| AC-8 | F; live default scoring (no metrics); a ratified scorecard of `climate_transition` with one `pct_of_max` group `ambition` (`i1`, `i2`, `yes_no`, weight 1); slice 1 deployed | `GET .../companies/<ref>` for X and Y | X: `ambition` 50.0, `credibility` 50.0, `grade` `C`. Y: 100.0, 100.0, `A`. The other four components null | holdout |
| AC-9 | A ratified scorecard with groups `ambition` (scores X 80) and `levers` (scores X 40); live version with `ambition` metrics giving X 50.0, `levers` none (slices 1 to 3) | `GET .../companies/<X>` | `ambition` 50.0, `levers` 40.0 | unit |
| AC-10 | Journey. F; a new draft of `fw_climate_transition`, `analyst1` signed in, framework builder step 4 (Scoring) | On `Ambition` click `Edit metrics`, add `i1` and `i2` as Yes/No, save, submit; `approver1` ratifies; open `#/transition/plans`; reload | Y's row shows credibility `100.0` and grade `A`, X's `50.0` and `C`, before and after the reload; `#/transition/scorecard` lists `i1`, `i2` under `Built from` for `Ambition` with no edit control | holdout |
| AC-36 | A stored draft whose component `ambition` has `inputs: ["x"]` | Author saves its scoring, then `GET`s it | No component has an `inputs` key | unit |
| AC-11 | A ratified scorecard with groups `ambition` and `G1`; live `fw_climate_transition` | `arp db verdict-migrate --out d` | Exit 0; `d/diff.csv` has one `framework` row per company with `old_score` = `new_score` and `old_grade` = `new_grade`; `d/not_carried.csv` has a row with `item` `G1` and `reason` `matches no component`; row counts of `scorecards`, `app_documents`, `assessment_snapshots`, `assessment_issuer_scores`, `assessment_handoffs` are unchanged | unit |
| AC-12 | F; default live scoring; a ratified scorecard whose only group `ambition` (`i1`, `i2`, `yes_no`, weight 1) is `peer_min_max` | `arp db verdict-migrate --out d` | `not_carried.csv` has `item` `ambition`, `reason` `peer_min_max is not supported`; `diff.csv` rows for X, Y, Z have empty `new_score` and `new_grade` | unit |
| AC-13 | As AC-11 | `... --apply --author analyst1` | One new version of `fw_climate_transition`, `status` `draft`, `author` `analyst1`, `ambition.metrics` equal to the group's indicators (ids, weights, policies, rules); the live version is byte-identical; a second run creates no further version | unit |
| AC-13b | As AC-11 | `arp db verdict-migrate --out d --apply` (no `--author`) | Exit 2; no table row changes | unit |
| AC-14 | A format-1 rating, ratified, groups `pct_of_max`, whole weights | Dry run, then `--apply --author analyst1` | `diff.csv` `rating` rows have equal old and new score and letter; after apply, a draft version 2 exists whose `GET .../results` gives those scores and letters; version 1 unchanged | unit |
| AC-15 | A stored scorecard assessment with 3 companies; one live StewardIQ grade from it | Dry run | `assessments/<id>.csv` is byte-equal to its `export.csv` route; `live_grades.csv` has that `issuer_ref` with its `grade` and `source_id` = the scorecard id | unit |
| AC-16 | Run R (X is `C`) | Analyst `POST .../overrides` `{issuer_ref: X, grade: "B", rationale: "r"}` | 201, `status` `proposed`; the run still shows X `grade` `C`, `override_status` `proposed` | holdout |
| AC-17 | AC-16, a second user with role approver | `POST .../overrides/{id}/ratify` | 200; run: X `grade` `B`, `computed_grade` `C`, `stewardiq_grade` `B`, `override_status` `ratified`; the run's CSV has `B` in `grade` and `ratified` in a last column `override_status` | holdout |
| AC-18 | AC-16, proposer has role approver | Proposer ratifies | 403, `four-eyes: the proposer cannot ratify their own override` | holdout |
| AC-19 | Run R | Override with `grade: "Z"` | 422, `Grade Z is not on this framework's scale.`; no override stored | holdout |
| AC-19b | Run R | Override with `rationale: ""` | 422; no override stored | holdout |
| AC-20 | AC-17 | `POST .../assessments/{id}/handoff` | `sent` has X → `B`; the StewardIQ worklist shows X grade `B` | holdout |
| AC-21 | Run R | `POST .../programme` `{issuer_refs: [X], programme_name: "Laggards"}` | 201; programme `Laggards` has X as a `proposed` member | holdout |
| AC-21b | As AC-21 | Read the 201 body | `asks[X]` contains an entry with `kind` `indicator`, `indicator_id` `i2` | holdout |
| AC-22 | Journey. Two saved runs of S, `approver1` signed in, an override to `B` on X proposed by `analyst1` on the older one | On `#/transition/plans` pick the older run, click `Ratify` on X, reload, pick the run again; tick X, type `Laggards` in `Programme name`, click `Push selected to StewardIQ programme` | X shows `B` and `computed C` after the reload; a status line contains `Laggards`; X is a proposed member of `Laggards` on StewardIQ | holdout |
| AC-22b | Journey. F, live S, `analyst1` signed in on `#/transition/plans` | Click `Run assessment`, on X click `Propose override`, grade `B`, rationale `r`, submit; reload; pick the run | X's row shows grade `C` and `proposed`; no `Ratify` button | holdout |
| AC-23 | A ratified format-2 rating over seeded facts; its results recorded as a fixture before slice 4 | `GET /api/ratings/{id}/versions/1/results` with slice 4 | Each company's `score` and `letter` equal the fixture | unit |
| AC-23b | The app with slice 4 | Read `/openapi.json` | No path under `/api/ratings` contains `handoff` | unit |
| AC-24 | Slice 4 deployed | Call each removed `/api/transition-projects/{id}/scorecards*` and `/assessments*` path | 404 | holdout |
| AC-25 | Same | Open `#/transition/assessments`; open `#/transition/scorecard?tab=builder` | Plan assessment opens at `#/transition/plans`; the Scoring screen opens; no nav entry reads `Assessments & Rankings` and no link reads `Scorecard Builder` | evaluator |
| AC-26 | A database with a live StewardIQ grade handed off by a scorecard, converted and ratified | Upgrade to slice 4, open the worklist | The grade is unchanged until a framework handoff for that issuer | unit |
| AC-27 | A database at the revision before slice 4, a ratified scorecard of `climate_transition` with a convertible group `levers`, the live version of `fw_climate_transition` without `levers` metrics | `arp db upgrade` with slice 4 | Non-zero exit, output contains `On the previous release run "arp db verdict-migrate --apply" and ratify first: fw_climate_transition.`; database revision unchanged | unit |
| AC-28 | A rating with format-1 version 1 and no newer ratified version, slice 4 | `GET /api/ratings/{id}/versions/1/results` | 410, `This version uses the old format; open the newest version.` | unit |
| AC-28b | Same | `GET /api/ratings/by-company/{ref}` | 200, the rating is not in the list | unit |
| AC-28c | Slice 4 | `POST /api/ratings/preview` with a `definition` that has `groups` | 422 | unit |
| AC-29 | F, live S | Company screen, Overview tab | The note under Components reads `Component points come from the framework's metrics.` and links to Scoring | evaluator |
| AC-29b | Slice 4, a ratified scorecard with group `ambition` still stored; live scoring without metrics; F | `GET .../companies/<X>` | `ambition` null, `credibility` null | unit |
| AC-30 | A draft on Scoring step and Ratify step, slice 5 | Look for architecture buttons, canvas, `Scale min/max`; open the new-rule form | None is shown; `Reads` offers exactly `Indicator`, `Barrier`, `Feasibility` | evaluator |
| AC-31 | A stored live version with a `metric` rule, its company body recorded before slice 5 | `GET .../companies/<ref>`; open Scoring | Body equals the record; the rule is listed as text | unit |
| AC-32 | A stored `to_ratify` version with `architecture: "canvas"` | Approver ratifies | 422, `Not scored yet: architecture canvas.` | unit |
| AC-33 | A stored draft with `architecture: "flat"` and `canvas_graph` | Author saves its scoring, then submits | `GET` shows neither key; submit 200 | unit |
| AC-34 | A database with runs, ratings and live grades, after slice 6 | `arp db upgrade` | Tables `assessment_snapshots`, `assessment_issuer_scores` are absent; `scorecards`, `assessment_handoffs` keep their row counts; `GET .../frameworks/fw_climate_transition/companies` and the worklist answer the same companies and grades as before | unit |
| AC-35 | Run R, no override | `GET .../export.csv`, then `POST .../handoff` | The CSV's columns up to `provisional` equal today's header and order; `override_status` is empty; `sent` has X → `C` | holdout |
| FA1 | Any sequence of run, propose, ratify on framework overrides | After every step | A company has at most one `proposed` override | unit |
| FA2 | Same | After every step | A `ratified` override never changes status or grade | unit |
| FA3 | Same | After every step | No ratified override has `ratified_by` equal to `proposed_by` | unit |
| FA4 | Same | After every step | Every company's `computed_grade` equals the grade stored when the run was made | unit |
| ~~FW7~~ | retired: the id is taken in `test_frameworks.py`; see FW9 | | | |
| FW9 | Any sequence of framework actions and `verdict-migrate --apply` | After every step | `verdict-migrate` never changes or ratifies an existing version | unit |

FA1 to FA4 are a new model `backend/tests/state_models/test_framework_overrides.py`; FW9 goes into `test_frameworks.py`
(it leaves with `verdict-migrate` in slice 4). Slice 5 retires FW8 (scale bounds no longer stored) and seeds FW6's stored
`architecture` directly; the PR lists both test changes.

Must not change: grades before conversion (AC-8, AC-9), rating letters (AC-23), live StewardIQ grades (AC-26), stored
metric rules and unscored refusal (AC-31, AC-32), run / CSV / handoff on Plan assessment (AC-17, AC-20, AC-35).

Supersedes: `transition-intel-workbench` rows for Screens 5 and 6 (scorecard builder, assessments, overrides, both
handoffs); `rating-builder` rows on format 1 and `rating-builder-2` AC-60 (format 1 accepted as before);
`design-studio-part2` rows on component points from the scorecard, the Scorecard Builder tab and the assessment CSV
header; `design-studio-one-engine` AC-8, AC-9, AC-11, AC-20 to AC-22, AC-24b, AC-25; `design-studio-multi-arch-engine`
rows left standing. The test-writer retires the matching holdouts in the same change.

## Open risks
- `MetricDetail.tsx` was written for the rating board; reusing it on the Scoring step may need it cut loose from the
  board's state (not tried). This is the main size risk of slice 1.
- The owner's own database may hold format-1 ratings, renamed groups with caps, or `peer_min_max`: the dry run shows
  them; nothing is lost until slice 4, and tables only in slice 6.
- A rating built on transition fields can still show a letter that differs from the framework grade (no barrier caps).
- Scorecard company gates (redline cap, flag penalty, walk/talk tag) disappear with the scorecard letter; express the
  first two as framework rules on the indicators `redlines_breached` / `consistency_flags` if wanted.

## Spec-critic (fresh pass, 22 Dec)
Flagged, then fixed above:
1. Slice 4 removed the code `verdict-migrate` needs, while its guard told the owner to run it: the command now leaves in slice 4, the guard names the previous release (AC-27).
2. Holdout rows relied on a demo pack that `e2e_stack.sh up` does not load (setup, AC-8, AC-23): own data now; AC-23 is `unit`.
3. FW7 already exists in the state model: retired here, now FW9; FW8/FW6 test changes under slice 5 named.
4. Allowed `field_id`s were unclear (the ratings field list holds only fields with values); metric fields could change membership and freshness (AC-7d).
5. Conversion could produce invalid drafts (computed ids, one id in two groups); reason strings and `new_grade` undefined.
6. Override/programme contract (body, statuses, errors, asks, storage) left open; "lever gaps" undefined.
7. Route counts were 6 and 7, really 7 and 8; format-1 behaviour after slice 4 beyond two endpoints was open (AC-28c).
8. Rows missing: rank, weight 0, `try` refusal, dropped `inputs`, no fallback after slice 4, propose-override journey, FA4 (AC-4b, 7b, 7c, 29b, 36, 22b).
9. Rows not exact or double (AC-8, AC-10, AC-12, AC-21 split into 21/21b, AC-31, AC-34).
