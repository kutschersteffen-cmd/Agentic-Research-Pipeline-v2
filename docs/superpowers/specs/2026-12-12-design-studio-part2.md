# Design Studio redesign, part 2: assessing companies inside a framework

Status: Approved 2026-12-12 (owner card 23:49 Berlin)
Slug: `design-studio-part2`
Amends: `2026-12-12-design-studio-redesign.md` (part 1, PR #458). Part 1's "Part 2" outline is replaced by this text.
Risk: `risk:normal` for every slice (no DDL; new data lives in `app_documents` and in the existing transition tables)
Size: `L`, six slices (7 to 12, continuing part 1's numbering), one PR each. Each slice PR says
`Spec: design-studio-part2` and lists its rows in a line `Rows: AC-…`. A row of a later slice is skipped until that slice
is on `main`. Slice 7 needs part 1 slice 2 on `main`; slices 8 to 12 need slice 7; 9 needs 8.

## Summary

Part 1 lets an analyst create and ratify theme frameworks. Part 2 makes a live framework assess companies: each
framework gets its own barrier matrix on the existing barrier engine, the plan's actions are scored against the four
barrier pillars (feasibility), the framework's scoring rule engine runs on top of the ratified Scorecard Builder
(credibility, grade, a per-company trace), and the results reach StewardIQ as one grade per company. For analysts and
approvers in Design Studio.

What it takes over from branch `integration/transition-pipeline-v2` (owner, 2026-12-12 23:21 and 23:26 Berlin: "klingt
gut. dann los", "übernehme die relevanten Anteile aus transition pipeline v2 in Design Studio"), rebuilt on main's code:
the five credibility dimensions with their walk/talk fallback, the lever × four-pillar feasibility (environment score,
readiness multipliers, impact-weighted company figure), maturity and feasibility tiers, the 3 × 3 conclusion labels, the
barrier cap (as framework rules), the shared company screen with an Overview tab, the Argus and Data Hub links into it,
and the nature and critical-minerals topic packs as framework templates (definitions only). What it does not take over
(review `/mnt/project-files/reviews/transition-pipeline-v2-f8b3ed4.md`): the second barrier engine and overlay store, the
`ScoringConfig`, the pack YAMLs' `initial_barrier_facts` (unsourced "verified" facts), the Argus hydration with
placeholder citations and unit errors, the signal emits, sector fallbacks, and the untyped endpoints. Parser, retrieval
and checks are ported in their own thread.

## Basis

- Part 1 spec and its decisions; mockup https://claude.ai/artifact/MtXV7qiUqwqoESGXesagVJ (plan page with framework
  tabs, R T D E chips, grade column; Scoring step with `Try it on a company`).
- Code it builds on: `arp/domains/transition/projects.py` (project registry), `overlays.py` (`barrier_matrix`,
  `propose_criterion`, `ratify_criterion`, `propose_cell`, `ratify_cell`), `audit.py` (`lowest_barrier`, `lever_rows`),
  `analysis.py` (`_walk_talk`, `company_detail`), `argus_values.py` (`project_companies`), `scorecards.py`
  (`latest_ratified`), `scorecard/engine.py` (`evaluate_scorecard`), `handoffs.py` (`AssessmentHandoffModel` rows of kind `GRADES` =
  `grades`, `live_grades`), `inputs.py` (`CompanyInputs`, `Lever`), `arp/schemas/transition_barrier.py`
  (`CRITERION_CODE_PATTERN`, `Region`), the part 1 router `api/routers/design_studio.py`.
- Owner rules: Marine and Schneeweiß tokens only; no thick bar on one side of a box or row; boxes only for a decision
  or a live agent; amber means a person must act; barrier ratings as `Supports` / `Partly` / `Blocks` with a hollow,
  half or full dot, never colour stripes; four-eyes for barrier changes, scoring versions and frameworks.

## Decisions taken (defaults; the owner can change them in a word)

1. **One project per framework.** A framework's barrier matrix, company inputs, scorecards and grade handoffs live in a
   transition project. `fw_climate_transition` uses the existing project `climate_transition` (bundled criteria and
   cells included). Every other framework gets its own project (`prj_<12 hex>`, theme `custom`, name = framework name),
   created with the framework (`POST /frameworks`) or, for one made before slice 7, on its first read. The id is stored
   as `project_id` on every version (server-set). A framework's **barrier matrix** is `barrier_matrix(project_id)`
   (unchanged endpoint and function), with the bundled criteria and cells left out for every framework except
   `fw_climate_transition`; the filtering happens in the framework code, `GET /api/transition-projects/*/barriers/matrix`
   does not change.
2. **Pillars.** The four pillars are `regulation`, `technology`, `demand`, `economics`. The engine derives a criterion's
   pillar; the matrix response is not changed. A project criterion: its `pillar` lowercased when it is one of the four,
   else derived from its `category` as below, else it has no pillar and is ignored. A bundled criterion (and a project
   criterion falling back to its category): `Regulation` → `regulation`, `Technology` → `technology`,
   `Demand & Economics` → `demand`, unless the framework version's `pillar_map` says otherwise (pending owner card; this
   default counts nothing twice). `GET /barriers`, the Barriers page and assessments use the live version's
   `pillar_map`; builder step 3 shows the draft's. Only live criteria count: a criterion that is only a proposal does not; a ratified criterion with a pending change keeps counting with its last ratified version until the change is ratified (owner, 2026-12-13).
2a. **Companies of a framework.** `fw_climate_transition`: every company of `project_companies("climate_transition")`
   (stored inputs and Argus values, as Plan Analysis today). Any other framework: only the companies with stored inputs
   in its project (`CompanyInputModel` rows), merged as `project_companies` merges them.
3. **Ratings.** A live cell `H` reads `supports`, `M` `partly`, `L` `blocks`; a cell with no live rating is unknown.
   Points for feasibility: supports 100, partly 55, blocks 20 (pipeline-v2 values). Order: blocks < partly < supports.
4. **Component points come from the Scorecard Builder** (pending owner card). A component's score (0 to 100) is the
   group score, with the same id, of the framework project's latest ratified scorecard (`latest_ratified`,
   `evaluate_scorecard`); the framework's weights replace the scorecard's group weights; the scorecard's gates and scale
   are not used. Values per company are built as `assessments.run_assessment` builds them (its merged `indicators`
   flattened, plus `COMPANY_FIELDS` and `abatement_on_l_or_m_tech_pct`). Group scores come from one `evaluate_scorecard`
   over all the framework's companies (so
   `peer_min_max` groups compare the same set in the list, the detail and `try`). No ratified scorecard, a latest
   ratified rating of format 2 (`rating-builder-2`, no `groups`), or no group with that id: the component has no score.
5. **Credibility** = the base score: the weighted mean of the components that have a score (weights rescaled over them).
   With no scored component, the walk/talk fallback: `(2 × walk_pct + talk_pct) / 3` from `_walk_talk`; with only one
   of them known, that one; with neither, no credibility. Tiers: `Advanced` ≥ 75, `Intermediate` ≥ 45, `Basic` below.
6. **Feasibility per action** (a company's `levers`). Region: the lever's, else the company's. Per pillar the rating is
   the lever's `criterion_code` cell when that criterion is in the pillar (no live rating there → unknown, no fallback),
   else the lowest live cell over the live criteria of the pillar (decision 2) whose `sector` equals the company's
   sector, in that region; on a tie the first criterion in matrix order is reported. Environment = `0.65 × mean + 0.35 × min` of the
   known pillar points; no known pillar → no feasibility. Readiness by `status` (case ignored): `implemented` 1.0;
   `piloting` 0.8 funded, 0.65 not; `planned` 0.75 funded, 0.5 not; anything else (incl. `delayed`, empty) 0.4. Funded
   = `capex_allocated` and `capex_needed` both given, `capex_needed` > 0 and `capex_allocated / capex_needed` ≥ 1; the
   two amounts are the analyst's, in one currency, never converted. Action feasibility = environment × readiness.
7. **Feasibility per company** = the mean of its actions' feasibility weighted by `promised_abatement_share` (actions
   with no feasibility left out; when no such action has a share above 0, the plain mean); no actions → none. Tiers:
   `High` ≥ 70, `Moderate` ≥ 45, `Low` below. `blocked_share_pct` = the share of promised abatement on actions with at
   least one `blocks` pillar, over all actions with a share (none without shares).
8. **Company pillars** (what a `barrier` rule reads): per pillar the lowest rating over the company's actions; with no
   actions, the lowest live cell of the pillar for its sector in its home region. `any_pillar` = the lowest known
   pillar.
9. **Rule engine run.** Rules run in list order on the score, starting from credibility. A rule fires when its test is
   true; `missing` is true for an unknown value, `present` for a known one; any other comparator on an unknown value is
   false. `indicator` reads the company's merged `indicators`; `metric` has no value source in part 2 (always unknown,
   so only `missing` fires). Barrier values compare by the order of decision 3 and are written `Supports`, `Partly`,
   `Blocks` in rule text (e.g. `Any pillar = Blocks → Cap the score at 55`). Part 2 adds one `reads` value: `feasibility`, with `field`
   `score` or `blocked_share_pct`. `cap` lowers to the amount, `floor` raises to it, `add`/`subtract` move it, always kept
   within 0 to 100; `set_grade` fixes the grade (the last one fired wins). With no credibility, no rule fires and there is
   no score or grade. `final_score` is the score after the rules, rounded to 1 decimal; `capped` = final < credibility.
   The grade is the first entry of `grades` whose `min` the final score reaches, unless a `set_grade` fired.
10. **Conclusion** (credibility tier × feasibility tier): Advanced × High `Credible and feasible`; Advanced × Moderate
    `Credible, execution constrained`; Advanced × Low `Credible, structural headwinds`; Intermediate × High
    `Execution-ready, plan gaps remain`; Intermediate × Moderate `Developing, plan and barrier risk`; Intermediate × Low
    `High risk, weak plan meets hard barriers`; Basic × High `Laggard in a supportive environment`; Basic × Moderate
    `Early stage, unbacked ambition`; Basic × Low `Structurally blocked`; either missing `Not placed`.
11. **Provisional** when coverage is below 50 or unknown, or the walk/talk fallback was used. Coverage =
    `_coverage(values, coverage_pct, preset_fields)["pct"]` as `analysis._company_row` computes it.
11a. **`stewardiq_grade`** = `grade` when it is one of `A` to `F`, else null.
12. **One grade in StewardIQ.** A framework assessment hands grades off as one `AssessmentHandoffModel` row of kind
    `stewardship_grades` (the existing `GRADES` constant) in the framework's project, `assessment_id` the `fwa_` id,
    payload `{"grades": {ref: {"grade", "letter_rating": <the grade>, "scorecard_id": <framework_id>,
    "scorecard_version": <version>}}, "by", "at"}`, so `ratified_grades`, `live_grades` (newest handoff wins) and the StewardIQ worklist need no change. Only
    letters `A` to `F` go to StewardIQ; other letters are listed as skipped.
13. **Regions.** Barrier cells exist for the three matrix regions (`European Union`, `United States`, `China`) only; a
    framework's other regions are descriptive until a later spec adds regions.
14. **Criterion codes** get pillar letter `E`: `CRITERION_CODE_PATTERN` becomes `^[A-Z]{3}-[TRDE]\d+$`.
15. **Templates.** `Nature and biodiversity` and `Critical minerals` from the pipeline-v2 packs become builder templates,
    literal data in `backend/arp/domains/transition/framework_templates.py` (no YAML, no facts, no ratings):
    - `nature_biodiversity`: name `Nature and biodiversity`, standards `["ESRS E4", "TNFD LEAP Framework", "SBTN"]`,
      sectors `["Agriculture and food", "Mining and extractives", "Consumer goods", "Financial services"]`, unit `ha_eq`,
      criteria (sector `Agriculture and food`): regulation `Binding deforestation-free trade and land-use enforcement`,
      technology `Polygon geolocation and satellite MRV coverage`, demand `Verified deforestation-free and regenerative
      buyer offtake`, economics `Regenerative transition payback and farmer co-financing`.
    - `critical_minerals`: name `Critical minerals`, standards `["EU Critical Raw Materials Act", "EU Battery Regulation
      (2023/1542)", "OECD Responsible Minerals Due Diligence"]`, sectors `["EV battery OEM", "Mining and refining",
      "Clean energy manufacturing"]`, unit `kt_mineral_eq`, criteria (sector `EV battery OEM`): regulation `Binding
      recycled-content and strategic permitting mandate`, technology `Commercial black-mass hydrometallurgical recovery
      rate`, demand `OEM diversified and low-cobalt or LFP adoption share`, economics `Regional refining and recycling cost
      premium vs. incumbent midstream`.
16. **Screen labels.** `Plan Analysis` → `Plan assessment`, `Scorecard` → `Scoring`, `Transition Barriers` →
    `Barriers`, company tab `Actions × Tech Barriers` → `Actions and barriers`, in the page `h1`, the crumbs, the
    sidebar group links of part 1 slice 1 and `WORKSPACES.transitionIntel.screens`. Addresses stay. The company screen's
    default tab becomes `overview`.
17. **Sectors** offered when adding a criterion: for `Climate transition` the nine matrix sector names (`Power &
    Utilities`, `Steel`, …, as `sector_for_isic` gives companies); for any other framework its own `sectors`, from the live version, or from the newest version when none is
    live (the same rule as `GET /barriers` uses for `pillar_map`).
18. **Supersedes** (rows of earlier specs that this changes): part 1 AC-12 for the `h1`s of `#/transition/plans`,
    `#/transition/scorecard` and `#/transitionBarrier` (now `Plan assessment`, `Scoring`, `Barriers`); part 1 AC-45 is
    retired (criteria are added on the Barriers page; a `PUT` with `pillars` is a `422`); part 1 AC-24 no longer compares
    `pillars` (a copy gets its own project and so its own criteria); part 1 AC-3 loses `#/argus/new/transition_plan` (that
    address creates an Argus flow and moves to `#/argus/<flow>/settings`, Argus View's sidebar); part 1 AC-5 sidebar texts `Plan Analysis`, `Transition
    Barriers`, `Scorecard` (now the labels of decision 16, AC-247); transition-intel-workbench AC-67 (Plan Analysis
    cells linking company tabs: the Plan assessment table links the company screen instead); transition-intel-linear
    AC-3 and ui-trim AC-11 where they assert the old labels; any row that expects the company screen to open on
    `walk-talk` without `?tab=`. The slice 8, 10 and 11 builders list every holdout row that fails on these labels in
    their PR, and the test-writer updates those rows.

## Users, fixtures, run order

Users and the Demo stack as in part 1. Rows name things `AC-<n> <random>` (random = 8 hex). Rows that create a
Climate transition draft (AC-226, AC-227, AC-227b, AC-264) run serially and never in parallel with part 1 AC-20 or AC-38. Every figure is computed
unrounded and rounded once on output to 1 decimal, half away from zero; readiness is output unrounded (one of 1.0, 0.8,
0.75, 0.65, 0.5, 0.4). Rows compare to 1 decimal.

**Fixture F2**, built once by the suite through the API on the Demo stack (a row that changes F2 data builds its own
copy with its own `<random>`, named F2′ in its Given):

1. `t_analyst1` `POST /api/design-studio/frameworks` `{"name": "F2 <random>", "theme": {"source": "blank"}, "sectors":
   ["Steel"], "schema_id": "transition_plan_indicators"}`, then `submit`; `t_approver1` `ratify`. Its `project_id` is P.
2. `t_analyst1` creates criteria on P with the existing `POST /api/transition-projects/P/barriers/criteria` (body
   `{"code", "sector", "category", "criterion", "pillar"}`): `FTW-R1` (sector `Steel`, category and pillar `regulation`,
   criterion `Carbon price`), `FTW-T1` (`technology`, `Scrap EAF`), `FTW-D1` (`demand`, `Green steel offtake`), `FTW-E1`
   (`economics`, `Power cost`); `t_approver1` ratifies each.
3. Cells, each proposed by `t_analyst1` (`PUT .../barriers/cells/<code>/<region>`) and ratified by `t_approver1`:
   European Union R1 `H`, T1 `M`, D1 `H`, E1 `L`; United States R1 `L`, T1 `H`, D1 `M`, E1 `M`.
4. Inputs with `PUT /api/transition-projects/P/companies/<ref>/inputs`:
   - `f2a-<random>`: company `F2 Alpha`, sector `Steel`, region `European Union`, walk_pct 80, talk_pct 50,
     coverage_pct 60, levers `[{"name": "EAF switch", "status": "Implemented", "region": "European Union",
     "promised_abatement_share": 60}, {"name": "Hydrogen DRI", "status": "Planned", "region": "United States",
     "promised_abatement_share": 40, "capex_allocated": 50, "capex_needed": 100}]`.
   - `f2b-<random>`: company `F2 Beta`, sector `Steel`, region `European Union`, walk_pct 90, talk_pct 90,
     coverage_pct 80, no levers.

Expected under F2 with the default scoring (worked out for the rows):

| | F2 Alpha | F2 Beta |
|-|-|-|
| EAF switch: pillars, environment, readiness, feasibility | supports, partly, supports, blocks; 51.7; 1.0; 51.7 | |
| Hydrogen DRI | blocks, supports, partly, partly; 44.4; 0.5; 22.2 | |
| feasibility, tier, blocked_share_pct | 39.9, `Low`, 100.0 | none, none, none |
| pillars R T D E, any_pillar | blocks, partly, partly, blocks; blocks | supports, partly, supports, blocks; blocks |
| credibility, tier | 70.0 (fallback), `Intermediate` | 90.0 (fallback), `Advanced` |
| rules fired | #1 `cap 55` | #1 `cap 55` |
| final_score, capped, grade, stewardiq_grade | 55.0, true, `B`, `B` | 55.0, true, `B`, `B` |
| conclusion, provisional | `High risk, weak plan meets hard barriers`, true | `Not placed`, true |

## Slice 7: engine and API

Pure module `backend/arp/domains/transition/framework_engine.py` (no I/O): `assess(framework, scorecard_groups,
matrix, inputs) -> CompanyAssessment` for decisions 3 to 11. The router reads the data and calls it. Typed response
models in the OpenAPI export and a line each in `frontend/src/api/contract.ts`. Auth as part 1.

Framework document changes (part 1 slice 2 amended): server-set `project_id` (decision 1); a twelfth editable field
`pillar_map` (`{criterion_code: pillar}`; `422` `Unknown bundled criterion: <code>.` for a code not bundled, `422` `Unknown pillar: <x>.` for a
value that is not a pillar; on a framework other than `fw_climate_transition` → `422` `Only Climate transition has
bundled criteria.`); `reads` `feasibility` with `field` `score` | `blocked_share_pct` (else `422`), written `Feasibility` and `Blocked share` in rule text (e.g. `Feasibility < 45 →
Subtract 10`) and offered by builder step 4's rule form; `pillars` becomes
read-only: the criterion names, project criteria only (never bundled ones; the Climate transition seed's lists stay empty
unless `climate_transition` has project criteria), of the project's live and proposed criteria per pillar (a `PUT` with `pillars` → `422`
`Barrier criteria are edited on the Barriers step.`).

Endpoints, prefix `/api/design-studio/frameworks/{framework_id}`; unknown framework → `404`. `GET /companies`,
`GET /companies/{ref}`, `POST /companies/{ref}/try` and `POST /assessments` need a `live` version, else `409`, detail
`This framework has no live version.`; `GET /barriers` and `POST /barriers/criteria` work on any framework (they read
and write its project; `GET /barriers` uses the live version's `pillar_map`, or the newest version's when none is live):

- `GET /companies` → `{"framework_id", "version", "companies": [Row]}`, one row per company of
  the framework (decision 2a), sorted by `company` case-insensitive. `Row`: `issuer_ref`, `company`, `sector`,
  `region`, `credibility`, `credibility_tier`, `feasibility`, `feasibility_tier`, `blocked_share_pct`, `pillars`
  (`{regulation, technology, demand, economics, any_pillar}`, each `supports` | `partly` | `blocks` | null),
  `final_score`, `capped`, `grade`, `stewardiq_grade`, `conclusion`, `provisional`.
- `GET /companies/{ref}` → `Row` plus `components` (`[{id, name, weight, score}]` in framework order), `rules`
  (`[{index, text, fired, score_before, score_after}]`, `text` as the builder's `When … Then …` line), `actions`
  (`[{name, region, status, promised_abatement_share, pillars: {p: {rating, criterion_code}}, environment, readiness,
  feasibility, funded}]`). Unknown ref → `404`, detail `Unknown company: <ref>.`
- `POST /companies/{ref}/try` (analyst and up) with `{"scoring": {...}}` → the same body as `GET /companies/{ref}`
  computed with that scoring instead of the live one; invalid scoring → `422` with part 1's details. Nothing is stored.
- `POST /assessments` (analyst and up) → `201` `{"assessment_id": "fwa_<12 hex>", "framework_id", "version",
  "created_by", "created_at", "companies": [Row]}`, stored in `app_documents` namespace `design_studio_assessments`.
  `GET /assessments` → `{"assessments": [{assessment_id, version, created_by, created_at, company_count}]}` newest first;
  `GET /assessments/{assessment_id}` → the stored body; unknown → `404`.
- `GET /assessments/{assessment_id}/export.csv` → `text/csv`, header
  `issuer_ref,company,sector,region,credibility,feasibility,blocked_share_pct,regulation,technology,demand,economics,final_score,capped,grade,stewardiq_grade,conclusion,provisional`,
  one line per company in stored order, written with Python `csv` (minimal quoting), numbers with 1 decimal, booleans
  `true`/`false`, empty for null.
- `POST /assessments/{assessment_id}/handoff` (analyst and up), body `{"issuer_refs": [str] | null}` → `201`
  `{"handoff_id", "sent": {ref: grade}, "skipped": [{"issuer_ref", "reason"}]}`; writes one handoff row of kind `GRADES`
  (`stewardship_grades`) in the framework's project, payload as decision 12; a row whose `grade` is null is skipped with
  `No grade.`, one whose `stewardiq_grade` is null with `Grade <x> is not a StewardIQ grade.`
- `GET /barriers` → `{"framework_id", "project_id", "regions": [3 names], "criteria": [{code, sector, criterion,
  pillar, status, proposed}], "cells": {code: {region: {rating, status, proposed_rating}}}}`: the framework's matrix
  (decision 1), `pillar` the derived one (decision 2, null when none), criteria in `barrier_matrix` order.
- `POST /barriers/criteria` (analyst and up) `{"pillar", "sector", "criterion"}` → `201` the new criterion, proposed in
  the framework's project with a generated code (slice 10); `pillar` not one of the four → `422`, detail `Unknown
  pillar: <x>.`; `sector` not offered (decision 17) → `422`, detail `Unknown sector: <x>.`; blank `criterion` → `422`.
- `GET /api/design-studio/framework-templates` (no framework id, outside the prefix above) → `{"templates": [{template_id, name, standards, sectors, unit, pillars}]}`:
  `nature_biodiversity`, `critical_minerals` as decision 15.

## Slice 8: Plan assessment page

`#/transition/plans` keeps its address and becomes `Plan assessment`: crumbs `Design Studio / Plan assessment`, `h1`
`Plan assessment`. Under it a framework switch: `role="group"` `aria-label="Framework"`, one button per framework with a
live version (`Climate transition` first, then by name), `aria-pressed` on the chosen one; the choice is in the address
as `?fw=<framework_id>` (default `fw_climate_transition`).

- A chart: credibility on x, feasibility on y, both 0 to 100, guide lines at x 45 and 75 and y 45 and 70, one point per
  company with both values (equal size; label on hover and focus, `aria-label` `<company>: credibility <x>, feasibility
  <y>`); companies without both are counted below the chart as `<n> not placed`.
- Tabs over the table: `All`, `Credible and feasible`, `Blocked` (feasibility tier `Low`), `Weak plan` (credibility
  tier `Basic`), `Not placed`, each with its count.
- Table columns: `Company` (link to `#/transition/company/<ref>?fw=<id>`), `Sector`, `Credibility`, `Feasibility`,
  `R T D E` (four dots with `aria-label` `<Pillar>: <Supports|Partly|Blocks|Not rated>`), `Score` (final, with the tag
  `capped` when capped), `Grade`, `Conclusion`, and `Provisional` as a tag after the company.
- Buttons (analyst and up): `Run assessment` (primary, `POST /assessments`); after a run the line `Assessment
  <assessment_id> saved.` with `Export CSV` (the export link) and `Send grades to StewardIQ` (handoff of every company),
  then the line `<n> grades sent to StewardIQ, <m> skipped.`
- 390 px: the chart above the table, the table in its scroll wrapper; no horizontal page scroll.

## Slice 9: company screen

`#/transition/company/<ref>` reads `?fw=` as slice 8 (default Climate transition). The framework switch sits under the
`h1`. With Climate transition the page loads as today. With any other framework the header and company switcher come
from `GET /api/design-studio/frameworks/<id>/companies[/<ref>]`, and only the tabs `Overview` and `Actions and barriers`
are shown (the five older tabs read the Climate transition project and stay Climate transition's). A new first tab `Overview` (key `overview`, default when `?tab=` is absent; the other tab keys stay):

- Score line: `Credibility <x>` → one line per fired rule (`<When> → <Then>: <before> → <after>`) → `Final <score>`,
  then `Grade <g>` and the conclusion; `Provisional` tag when provisional.
- Components table: `Component`, `Weight`, `Score` (`No score` when null), with the note `Component points come from the
  Scorecard Builder.` linking `#/transition/scorecard`; when the fallback is used the note reads `No component has
  points yet; credibility uses walk and talk.`
- Pillar strip: the four pillars with dot and word.

Tab `actions` is relabelled `Actions and barriers` and, for every framework (Climate transition included), shows the
framework table from `GET .../companies/<ref>`; today's lever content is replaced: one row per action with `Action`, `Region`, `Status`, `Share`,
`Regulation`, `Technology`, `Demand`, `Economics` (dot, word, criterion code linking
`#/transition/pathways/cell/<code>/<region>?fw=<id>`, the existing cell page, which reads `?fw=` to pick the framework's
project), `Environment`,
`Readiness`, `Feasibility`; below, the line `Feasibility <x> (<tier>), <y> % of promised abatement faces a blocking
barrier.` (without actions: `No plan actions recorded.`)

Links into the screen: the Argus results of a transition-plan flow show per company `Open in Design Studio` →
`#/transition/company/<ref>` (ref `isin_<ISIN>` when the company has one, else its UUID, as `argus_values` builds
refs); the Data Hub company page `#/companies/<uuid>` shows the same link when the Climate transition framework has the
company.

## Slice 10: Barriers per framework

`#/transitionBarrier` keeps its address and becomes `Barriers` with the framework switch. For every framework,
Climate transition included, the page reads `GET /api/design-studio/frameworks/<id>/barriers`. Rows grouped by pillar
(`Regulation`, `Technology`, `Demand`, `Economics`; criteria without a pillar under `No pillar`); per region a dot and
word, `To ratify` (amber) for a proposed cell or criterion. A cell opens `#/transition/pathways/cell/<code>/<region>?fw=<id>`, the propose and ratify page
`#/transition/pathways` uses today, on the framework's project (four-eyes as today); a proposed criterion offers
`Ratify` to approvers who did not propose it. The derive and refresh controls of today's page stay, for Climate
transition only.

`Add criterion` (analyst and up): pillar, sector (decision 17), criterion text, posted with `POST .../barriers/criteria`.
The code is `<prefix>-<pillar letter><n>`: prefix the first three letters A–Z of the uppercased framework name, padded
with `X`; pillar letter `R`, `T`, `D`, `E`; `n` the lowest number from 1 not used with that prefix and letter by the
project's criteria or by a bundled criterion.

Builder step 3 (`Barriers`) shows the same criteria read-only per pillar (criterion text and code) with a link `Edit on
the Barriers page` → `#/transitionBarrier?fw=<id>`; for
`Climate transition` drafts it also lists the bundled `Demand & Economics` criteria with a `Pillar` select (`Demand`,
`Economics`) that writes `pillar_map`.

## Slice 11: Scoring page

`#/transition/scorecard` keeps its address and becomes `Scoring` with the framework switch. It shows the live version's
components, rules and grades read-only, with `Edit as new version` (as part 1's builder) and the link `Component points:
Scorecard Builder` to the builder tab that stays on the page. `Try it on a company`: a select of the framework's
companies; choosing one calls `POST /companies/{ref}/try` with the live scoring and shows the score line of slice 9.
Part 1 builder step 4 gets the same `Try it on a company` under its tables, calling `try` with the draft's scoring.

## Slice 12: templates

Builder step 1 gets a fourth choice `From a template` listing `GET /framework-templates` with `Use`; using one fills
name, standards, sectors and unit and creates the template's criteria as proposed criteria of the new framework's
project on the first `Next` (through `POST .../barriers/criteria`, codes as slice 10), with no cells. The template's
sectors become the framework's sectors, so the criterion sectors are offered.

## Non-goals

- Point size by financed emissions; region weights per action; regions beyond the three matrix regions.
- Assumption-versus-reality gaps (the bundled scenario prices carry no unit and analyst values carry none either; a
  later spec adds units first); climate math checks (ported elsewhere).
- Overrides of framework grades (the scorecard override flow stays as it is for scorecard assessments).
- Catalog metrics for credibility and feasibility (Analytics and screen rules) and the StewardIQ war-room grade link.
- Any `initial_barrier_facts`, `ScoringConfig`, signal store or Argus hydration from pipeline-v2.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-201 | 7 | Demo stack, `t_analyst1` | `POST /api/design-studio/frameworks` `{"name":"AC-201 <random>","theme":{"source":"blank"}}` | `201`; `project_id` matches `^prj_[0-9a-f]{12}$`; `GET /api/transition-projects/<project_id>` is `200` | holdout |
| AC-202 | 7 | Demo stack | `GET /api/design-studio/frameworks/fw_climate_transition` | `project_id` `climate_transition` | holdout |
| AC-203 | 7 | F2 | `GET /api/design-studio/frameworks/<F2>/barriers` | `criteria` codes are exactly `FTW-R1`, `FTW-T1`, `FTW-D1`, `FTW-E1`, with `pillar` `regulation`, `technology`, `demand`, `economics` | holdout |
| AC-203b | 7 | Demo stack | `GET /api/design-studio/frameworks/fw_climate_transition/barriers` | At least 35 criteria; `STL-D1` has `pillar` `demand`; `ACX-E1` of AC-204 is not listed | holdout |
| AC-204 | 7 | Demo stack, `t_analyst1`, project of AC-201 | `POST /api/transition-projects/<P>/barriers/criteria` with code `ACX-E1`, sector `Steel`, pillar `economics` | `201` (code accepted) | holdout |
| AC-205 | 7 | F2 | `GET .../frameworks/<F2>/companies/f2a-<random>` | `actions[0]` `environment` 51.7, `readiness` 1.0, `feasibility` 51.7; `actions[1]` `environment` 44.4, `readiness` 0.5, `feasibility` 22.2, `funded` false | holdout |
| AC-206 | 7 | F2 | as AC-205 | `feasibility` 39.9, `feasibility_tier` `Low`, `blocked_share_pct` 100.0 | holdout |
| AC-207 | 7 | F2 | as AC-205 | `pillars` `{"regulation":"blocks","technology":"partly","demand":"partly","economics":"blocks","any_pillar":"blocks"}` | holdout |
| AC-208 | 7 | F2 | as AC-205 | `credibility` 70.0, `credibility_tier` `Intermediate`, `final_score` 55.0, `capped` true, `grade` `B`, `stewardiq_grade` `B`, `provisional` true | holdout |
| AC-209 | 7 | F2 | as AC-205 | `rules[0]` `text` `Any pillar = Blocks → Cap the score at 55`, `fired` true, `score_before` 70.0, `score_after` 55.0; `rules[1]` `fired` false | holdout |
| AC-210 | 7 | F2 | as AC-205 | `conclusion` `High risk, weak plan meets hard barriers` | holdout |
| AC-211 | 7 | F2 | `GET .../frameworks/<F2>/companies/f2b-<random>` | `feasibility` null; `pillars.economics` `blocks`; `credibility` 90.0; `final_score` 55.0; `conclusion` `Not placed`; `actions` `[]` | holdout |
| AC-212 | 7 | F2′ (own copy), plus a scorecard on its P with groups `ambition` (weight 50, one `yes_no` indicator `f2_amb`) and `levers` (50, one `yes_no` indicator `f2_lev`) ratified by `t_approver1`; f2a′ inputs re-sent with all F2 fields plus `indicators` `{"f2_amb": true, "f2_lev": false}` | `GET .../companies/f2a-<random>` | `components` scores: ambition 100.0, levers 0.0, the other three null; `credibility` 50.0; `final_score` 50.0; `capped` false; `grade` `C`; `provisional` false | holdout |
| AC-213 | 7 | F2 | `GET .../frameworks/<F2>/companies` | Exactly two rows, `F2 Alpha` then `F2 Beta`, with the values of AC-206 to AC-211 | holdout |
| AC-213b | 7 | Demo stack | `GET .../frameworks/fw_climate_transition/companies` | `200`; the set of `issuer_ref`s equals that of `GET /api/transition-projects/climate_transition/analysis` `companies` | holdout |
| AC-214 | 7 | F2, `t_analyst1` | `POST .../companies/f2a-<random>/try` with the default scoring whose rules are `[{"reads":"feasibility","field":"score","comparator":"lt","value":45,"action":"subtract","amount":10}]` | `200`; `final_score` 60.0; `rules[0]` `fired` true | holdout |
| AC-214b | 7 | after AC-214 | `GET .../companies/f2a-<random>` | `final_score` 55.0 (nothing stored) | holdout |
| AC-215 | 7 | F2, `t_analyst1` | `try` with rules `[{"reads":"barrier","field":"any_pillar","comparator":"eq","value":"blocks","action":"set_grade","amount":"A"}]` | `grade` `A`; `final_score` 70.0 | holdout |
| AC-216 | 7 | F2, `t_analyst1` | `try` with rules `[{"reads":"indicator","field":"f2_none","comparator":"missing","value":null,"action":"floor","amount":90}]` | `final_score` 90.0 | holdout |
| AC-217 | 7 | F2, `t_analyst1` | `try` with rules `[{"reads":"barrier","field":"technology","comparator":"lt","value":"supports","action":"cap","amount":60}]` | `rules[0]` `fired` true; `final_score` 60.0 | holdout |
| AC-217b | 7 | F2, `t_analyst1` | `try` with rules `[{"reads":"metric","field":"waci","comparator":"gt","value":0,"action":"cap","amount":10}]` | `rules[0]` `fired` false; `final_score` 70.0 | holdout |
| AC-218 | 7 | F2, a draft `AC-218 <random>` by `t_analyst1` | `PUT` its version with rules `[{"reads":"feasibility","field":"speed","comparator":"lt","value":1,"action":"add","amount":1}]` | `422` | holdout |
| AC-219 | 7 | a framework with only a draft, `AC-219 <random>` | `GET .../frameworks/<id>/companies` | `409`, detail `This framework has no live version.` | holdout |
| AC-220 | 7 | F2 | `GET .../frameworks/<F2>/companies/nope` | `404`, detail `Unknown company: nope.` | holdout |
| AC-221 | 7 | F2, `t_analyst1` | `POST .../frameworks/<F2>/assessments` | `201`; `assessment_id` matches `^fwa_[0-9a-f]{12}$`; `companies` equal AC-213's rows | holdout |
| AC-221b | 7 | after AC-221 | `GET .../frameworks/<F2>/assessments` | The first entry is AC-221's with `company_count` 2 | holdout |
| AC-221c | 7 | F2 | `GET .../frameworks/<F2>/assessments/fwa_000000000000` | `404` | holdout |
| AC-222 | 7 | AC-221's assessment | `GET .../assessments/<id>/export.csv` | Line 1 is exactly the slice 7 header; line 2 is exactly `f2a-<random>,F2 Alpha,Steel,European Union,70.0,39.9,100.0,blocks,partly,partly,blocks,55.0,true,B,B,"High risk, weak plan meets hard barriers",true` | holdout |
| AC-223 | 7 | AC-221's assessment, `t_analyst1` | `POST .../assessments/<id>/handoff` `{"issuer_refs": null}` | `201`; `sent` `{"f2a-<random>":"B","f2b-<random>":"B"}`; `skipped` `[]` | holdout |
| AC-224 | 7 | after a handoff as AC-223 | `live_grades()` and `ratified_grades(P)` in the backend | `live_grades` maps `f2a-<random>` to `B`; `ratified_grades` returns `("B", 1)` for it, no error | unit |
| AC-225 | 7 | a framework version whose grades are `[{"grade":"X","min":50},{"grade":"Y","min":0}]`, assessed | handoff | `sent` `{}`; each ref skipped with reason `Grade X is not a StewardIQ grade.` | unit |
| AC-225b | 7 | F2, `t_viewer1` | `POST .../companies/f2a-<random>/try`, `POST .../assessments`, `POST .../assessments/<AC-221 id>/handoff` | `403` each | holdout |
| AC-226 | 7 | Demo stack, `t_analyst1` creates a Climate transition draft (`POST .../frameworks/fw_climate_transition/versions`) and deletes it (`DELETE .../versions/<n>`) when the row ends, pass or fail | `PUT` with `pillar_map` `{"STL-D1":"economics"}`, then `GET` | `200`; `GET` shows `pillar_map` `{"STL-D1":"economics"}` | holdout |
| AC-227 | 7 | its own Climate transition draft, created and deleted as AC-226 | `PUT` with `pillar_map` `{"FTW-R1":"economics"}` | `422`, detail `Unknown bundled criterion: FTW-R1.` | holdout |
| AC-227b | 7 | its own Climate transition draft, created and deleted as AC-226 | `PUT` with `pillar_map` `{"STL-D1":"water"}` | `422`, detail `Unknown pillar: water.` | holdout |
| AC-228 | 7 | the framework of AC-201 (version 1 is a draft by `t_analyst1`) | `PUT` version 1 with `pillar_map` `{"STL-D1":"economics"}` | `422`, detail `Only Climate transition has bundled criteria.` | holdout |
| AC-229 | 7 | `framework_engine` with the bundled matrix (no overlays), `pillar_map` `{"STL-D1":"economics"}`, a Steel company in the European Union with no actions | `assess` | `pillars.demand` null; `pillars.economics` `supports` | unit |
| AC-230 | 7 | a draft by `t_analyst1` | `PUT` with `pillars` | `422`, detail `Barrier criteria are edited on the Barriers step.` | holdout |
| AC-231 | 7 | F2, `t_analyst1` | `POST .../frameworks/<F2>/barriers/criteria` `{"pillar":"water","sector":"Steel","criterion":"x"}`; then `{"pillar":"economics","sector":"Cement","criterion":"x"}` | `422` `Unknown pillar: water.`; then `422` `Unknown sector: Cement.` | holdout |
| AC-232 | 7 | `framework_engine.assess` (its returned action `readiness`), lever status `Piloting` with allocated 100 needed 100, then allocated 10 | `assess` | readiness 0.8, then 0.65 | unit |
| AC-233 | 7 | `framework_engine`, company with walk_pct 60 only | `assess` | `credibility` 60.0; `provisional` true | unit |
| AC-234 | 7 | `framework_engine`, rules `add 50` then `cap 80` on credibility 70 | `assess` | `final_score` 80.0 | unit |
| AC-235 | 7 | Demo stack | `GET /api/design-studio/framework-templates` | Two templates, ids `nature_biodiversity` and `critical_minerals`, names `Nature and biodiversity` and `Critical minerals`; no key `initial_barrier_facts` anywhere in the body | holdout |
| AC-236 | 7 | Demo stack | `GET /api/transition-projects/climate_transition/barriers/matrix` | 35 criteria with `status` `bundled`, each with keys `code, sector, category, criterion, pillar, status, proposed`; `STL-D1` `pillar` `Demand & Economics` (must not change) | holdout |
| AC-236b | 7 | Demo stack, `t_analyst1` | `POST /api/transition-projects` `{"name":"AC-236b <random>","theme":"custom"}`, then its `barriers/matrix` | The matrix still lists the 35 bundled criteria (must not change) | holdout |
| AC-237 | 7 | Demo stack, a ratified scorecard in `climate_transition` | `POST /api/transition-projects/climate_transition/assessments`, then its `export.csv` | `201`; the CSV header equals the one transition-intel-workbench AC-59 fixes (must not change) | holdout |
| AC-238 | 7 | slice 7 PR | `grep -rn "initial_barrier_facts\|ScoringConfig\|emit_signal" backend/arp/domains/transition backend/arp/api/routers/design_studio.py` | No output | unit |
| AC-239 | 7 | `backend/tests/test_framework_engine.py` | Plant, one at a time: rules run in reverse order; `missing` true on a known value; `cap` raising a lower score | Each planted bug fails at least one test | unit |
| AC-240 | 8 | F2, `t_analyst1`, 1440 px | Open `#/transition/plans?fw=<F2>` | `h1` `Plan assessment`; the `Framework` group has `aria-pressed="true"` on `F2 <random>` | holdout |
| AC-241 | 8 | as AC-240 | Read the chart | One point with `aria-label` `F2 Alpha: credibility 70.0, feasibility 39.9`; the text `1 not placed` | holdout |
| AC-242 | 8 | as AC-240 | Read the tabs | `All 2`, `Credible and feasible 0`, `Blocked 1`, `Weak plan 0`, `Not placed 1` | holdout |
| AC-243 | 8 | as AC-240 | Read the `F2 Alpha` row | Credibility `70.0`, Feasibility `39.9`, dots labelled `Regulation: Blocks`, `Technology: Partly`, `Demand: Partly`, `Economics: Blocks`, Score `55.0` with tag `capped`, Grade `B`, tag `Provisional` | holdout |
| AC-244 | 8 | as AC-240 | `Run assessment` | A line matching `^Assessment fwa_[0-9a-f]{12} saved\.$` | holdout |
| AC-244b | 8 | after AC-244 | `Send grades to StewardIQ` | The line `2 grades sent to StewardIQ, 0 skipped.` | holdout |
| AC-245 | 8 | Demo stack, `t_viewer1` | Open `#/transition/plans` | No `Run assessment` button; `Climate transition` is pressed | holdout |
| AC-246 | 8 | both themes, 1440 and 390 | Look at the page | Points, guide lines and dots use tokens only; at 390 `scrollWidth` ≤ viewport; dots are hollow, half or full, no colour stripe | evaluator |
| AC-247 | 8 | Demo stack, 1440 px | Open `#/transitionIntel`, read group `Plans and barriers` and `Rules and scoring` | Links `Plan assessment`, `Barriers`, `Policies & Pathways`, `Evidence & Action-Barriers`; then `Scoring`, `Rules`, `Assessments & Rankings` | holdout |
| AC-250 | 9 | F2, `t_analyst1` | Open `#/transition/company/f2a-<random>?fw=<F2>` | Tab `Overview` is selected; the score line reads `Credibility 70.0`, then `Any pillar = Blocks → Cap the score at 55: 70.0 → 55.0`, then `Final 55.0` | holdout |
| AC-251 | 9 | as AC-250 | Read the components note | `No component has points yet; credibility uses walk and talk.` | holdout |
| AC-252 | 9 | as AC-250 | Open tab `Actions and barriers` | Two rows; `EAF switch` Feasibility `51.7`; `Hydrogen DRI` Readiness `0.5`; the line `Feasibility 39.9 (Low), 100.0 % of promised abatement faces a blocking barrier.` | holdout |
| AC-253 | 9 | Demo stack, `<ref>` = the first `issuer_ref` of `GET /api/transition-projects/climate_transition/analysis` | Open `#/transition/company/<ref>?tab=walk-talk` | The `Walk / Talk` tab is selected (old tab keys still work) | holdout |
| AC-254 | 9 | Demo stack, an Argus transition-plan flow with results | Look at a company row | `Open in Design Studio` links `#/transition/company/<ref>` with the ref rule of slice 9 | evaluator |
| AC-254b | 9 | Demo stack, `<ref>` = the first `issuer_ref` of `GET /api/transition-projects/climate_transition/analysis` that starts with `isin_` (the Demo stack has one), `<uuid>` the registry company with that ISIN | Open `#/companies/<uuid>` | A link `Open in Design Studio` with `href` `#/transition/company/<ref>` | holdout |
| AC-255 | 9 | both themes, 1440 and 390 | Look at the Overview and Actions tabs | Tokens only; no horizontal page scroll at 390 | evaluator |
| AC-260 | 10 | F2, 1440 px | Open `#/transitionBarrier?fw=<F2>` | `h1` `Barriers`; four groups `Regulation`, `Technology`, `Demand`, `Economics`, each with one `FTW-*` row | holdout |
| AC-261 | 10 | Demo stack | Open `#/transitionBarrier` | Climate transition pressed; group `Demand` lists `STL-D1` | holdout |
| AC-262 | 10 | Demo stack, a live framework `Water AC-262 <random>` with sectors `["Steel"]`, `t_analyst1` | Open `#/transitionBarrier?fw=<id>`, `Add criterion`, pillar `Economics`, sector `Steel`, text `AC-262 <random>`, save | One row, code `WAT-E1`, marked `To ratify` | holdout |
| AC-262b | 10 | Demo stack, a live framework `Cement AC-262b <random>` with sectors `["Cement"]` | `POST .../barriers/criteria` `{"pillar":"technology","sector":"Cement","criterion":"x"}` | `201`; `code` `CEM-T3` (bundled `CEM-T1`, `CEM-T2` are skipped) | holdout |
| AC-263 | 10 | as AC-262, `t_approver1` | Ratify the new criterion | `To ratify` is gone from that row | holdout |
| AC-264 | 10 | its own Climate transition draft by `t_analyst1` (empty `pillar_map`), created and deleted as AC-226 | Builder step 3, set `STL-D1` to `Economics`, `Next` | `GET` of the draft shows `pillar_map` `{"STL-D1":"economics"}` | holdout |
| AC-265 | 10 | F2′ (own copy), a draft `v2` of it by `t_analyst1` | Builder step 3 | Four read-only rows with codes `FTW-R1`, `FTW-T1`, `FTW-D1`, `FTW-E1`; a link `Edit on the Barriers page` with `href` `#/transitionBarrier?fw=<F2′ id>` | holdout |
| AC-270 | 11 | F2, `t_analyst1` | Open `#/transition/scorecard?fw=<F2>`, `Try it on a company` = `F2 Alpha` | `h1` `Scoring`; the score line of AC-250 | holdout |
| AC-271 | 11 | F2′ (own copy), a draft `v2` of it by `t_analyst1` with rules as AC-214 | Builder step 4, `Try it on a company` = `F2 Alpha` | The line ends `Final 60.0` | holdout |
| AC-272 | 11 | Demo stack | Open `#/transition/scorecard`, the `Component points: Scorecard Builder` link | The Scorecard Builder of today shows (must not change) | evaluator |
| AC-280 | 12 | Demo stack, `t_analyst1` | Builder `From a template`, `Use` on `Critical minerals`, name `AC-280 <random>`, `Next` | `GET .../frameworks/<id>/barriers` lists four proposed criteria with the decision 15 texts, sector `EV battery OEM`, no rated cell | holdout |
| AC-281 | 12 | as AC-280 | `GET .../frameworks/<id>` | `standards`, `sectors` and `unit` equal decision 15's for `critical_minerals` | holdout |
| AC-290 | 7–12 | every slice PR | `python3 .github/scripts/arch_guard.py --strict` | Exit 0 | unit |
| AC-291 | 7–12 | every slice PR | Run part 1's colour check (AC-131) | No output | unit |

Must not change: `GET /api/transition-projects/*/barriers/matrix` (AC-236, AC-236b); scorecard assessments and their CSV (AC-237);
the company screen's existing tab keys (AC-253); the Scorecard Builder (AC-272); `live_grades` as the worklist's grade
provider (AC-224).
