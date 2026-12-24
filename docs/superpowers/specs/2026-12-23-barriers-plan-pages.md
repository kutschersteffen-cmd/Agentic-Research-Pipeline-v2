# Transition Barriers and Plan Assessments, as before

Slug: `barriers-plan-pages`

Status: pictures approved by Steffen on 2026-12-22 (decision card "Ja, beide zurückholen"); acceptance table checked with `spec-critic`

The Design Studio gets its two earlier pages back. An analyst reads `Transition Barriers` to see how feasible
decarbonisation is per criterion and region, and `Plan Assessments` to compare every issuer's transition plan. Each is
its own menu entry, and neither needs a framework.

Prototype: https://claude.ai/artifact/JQK2DFBCX2aumSjtuTk2NX, screens 10 to 22. Every screen is a state to build. The
pages are ported from git: `TransitionBarrierAssessment.tsx` before `5958c861e`; `PlanAnalysis.tsx` and
`CompanyTransition.tsx` before `a2a692e88`. Their API still exists and does not change.

## Goals

1. Two menu entries, `Transition Barriers` and `Plan Assessments`, instead of `Plans & Barriers`.
2. Transition Barriers: totals, ratings by region, the matrix with a pillar filter, the criterion below it, `Source refresh`, the rating page.
3. Plan Assessments: totals, filters, one row per issuer, and the company page with five tabs.
4. No framework: no switch, no grades A to C, no request to `/api/design-studio`.
5. Nothing jumps when a filter, a tab or another company is picked.
6. Old addresses still open.

## Non-goals

- Removing the `Frameworks` and `Rules & Scoring` screens or their backend: a later pull request of its own.
- The `Schema Workbench` and `Benchmarks` menu entries: they come with spec `schema-workbench-a`.
- Any change to an endpoint, to stored data or to a stored assessment run.
- A page head or scrollbar style of its own: `components/ScreenHead.tsx`, `styles/pageBar.css` and `styles/scroll.css` (PR 908).

## The screens

| Screens | Address | State |
|---|---|---|
| 10, 11 | `#/transitionBarrier` | overview and matrix; `Pillar` set |
| 12 | `#/transitionBarrier` | a criterion open below the matrix |
| 13 | `#/transitionBarrier/cell/<code>/<region>` | the rating page |
| 14, 15, 16, 17 | `#/transition/plans` | the list; `Sector` set; `Talk-heavy gap` ticked; a search without a hit |
| 18 to 22 | `#/transition/company/<ref>?tab=…` | `walk-talk`, `capex`, `redlines`, `actions`, `coverage` |

On the rating page the menu marks `Transition Barriers`, on a company page `Plan Assessments`. A region's rating on the
tab `Redlines, Flags & Barriers` opens the Policies & Pathways page of that rating, where an analyst proposes a new one, as before.

## Where the build differs from the pictures

- No boxes around sections, by Steffen's rule for the whole app. A thin line separates them. The current rating on the rating page is a card (Card Rule in `DESIGN.md`).
- From 760 px width the matrix and the issuer list are exactly 640 px high, and an indicator table at most 560 px; they
  scroll inside, with the column heads in view.
- The rating page has one way back (`Back to Transition Barriers`, then the criterion's name and the region) above its first line.
- The menu still shows `Frameworks`, `Schemas & Indicators` and `Rules & Scoring` until the two other pull requests merge.

## What goes away on these pages

The framework switch, the chart, the grade and score columns, `Run assessment`, saved runs, overrides, `Send grades to
StewardIQ`, the company tab `Overview`, and `Add criterion` with its `Ratify`. The endpoints behind them stay for now.
Until `Frameworks` is removed, its step `Barriers` still links to `#/transitionBarrier?fw=<id>`, which now opens the plain
matrix: no screen adds or ratifies a framework's own criterion in that time.

## Acceptance

Demo stack = `backend/scripts/e2e_stack.sh up` on the demo pack, no model key, source refresh off, signed in as
`t_analyst1`, 1440 × 900 px unless a row says otherwise. Matrix = `GET /api/transition-barrier/matrix`; analysis =
`GET /api/transition-projects/climate_transition/analysis`; `<ref>` = the first `issuer_ref` of the analysis.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Demo stack | Open `#/transition/plans`, read the Design Studio pane | `Transition Barriers` (`#/transitionBarrier`) directly before `Plan Assessments` (`#/transition/plans`); no `Plans & Barriers`; `aria-current="page"` only on `Plan Assessments` | holdout |
| AC-1b | Demo stack | Open `#/transition/company/<ref>`, then `#/transitionBarrier/cell/PWR-T1/China` | `aria-current="page"` in the pane on `Plan Assessments`, then on `Transition Barriers` | holdout |
| AC-2 | Demo stack | Open `#/transitionBarrier` | `h1` `Transition Barriers`; `High feasibility`, `Moderate`, `Low feasibility` show the matrix's `distribution.overall` H, M, L | holdout |
| AC-2b | Demo stack | Read the fourth total | `Stale (over <threshold_days> days)` with the `stale` count of `GET /api/transition-barrier/staleness` | holdout |
| AC-2c | Demo stack | Read `Ratings by region` | One bar per region of the matrix with `aria-label` `<region>: <H> high, <M> moderate, <L> low` | holdout |
| AC-3 | Demo stack | Read `The matrix` | One row per criterion of the matrix; columns `Criterion`, the regions, `Sector`, `Pillar` (the code is the `title` of the criterion's name); each rating links to `#/transitionBarrier/cell/<code>/<region>` (URL-encoded) | holdout |
| AC-4 | Demo stack | Set `Pillar` to `Regulation` | As many rows as the matrix has criteria with category `Regulation`; the totals of AC-2 unchanged | holdout |
| AC-5 | Demo stack | Press the criterion's name of `PWR-T1`, then `Close` | A section with the `h2` `PWR-T1 — Levelised cost of renewable generation vs. new-build fossil` appears below the matrix; after `Close` it is gone | holdout |
| AC-6 | Demo stack | Open `#/transitionBarrier/cell/PWR-T1/European%20Union` | `h1` `Levelised cost of renewable generation vs. new-build fossil, European Union`; `h2` `Current rating`, `Latest derivation`, `History`; `Enter a fact` is a closed fold; the link `Back to Transition Barriers` has `href` `#/transitionBarrier` | holdout |
| AC-7 | Demo stack | Open `#/transition/plans` | `h1` `Plan Assessments`; totals `In-scope issuers`, `Walk, on average`, `Talk, on average`, `Active redline breaches`, `Avg preset coverage` with the numbers of the analysis' `tiles`; one row per company of the analysis | holdout |
| AC-8 | Three stubbed issuers: Volt (Power, walk 40, talk 60, 1 breach), Nordstahl (Steel, 20, 70, 0), Upside (Power, 40, 60, 0, id `iss_up`) | Each filter alone: `Sector` `Steel`; `Redline breached`; `Talk-heavy gap` (talk minus walk over 30); search `iss_up` | Nordstahl; Volt; Nordstahl; Upside | unit |
| AC-9 | Demo stack | Type `zzz` into `Search issuers` | The column heads stay; the only row reads `No issuer matches these filters.` | holdout |
| AC-10 | Demo stack | Press the capex cell of the first row | Address `#/transition/company/<ref>?tab=capex`; the tab `Capex & Pathway` has `aria-selected="true"` | holdout |
| AC-11 | Demo stack, `#/transition/company/<ref>` | Press the five tabs in turn | `Walk / Talk` shows `Indicators answered`; `Capex & Pathway` `Sector pathway`; `Redlines, Flags & Barriers` `Sector redlines`; `Actions × Tech Barriers` `Decarbonisation levers × tech barriers`; `Coverage & Extraction` `overall coverage` | holdout |
| AC-12 | A company page on `?tab=capex`, the next company's answer held back | Pick another name in `Company` | The first company stays on screen, no `Loading…`; once the answer comes, the `h1` is the new name and the tab is still `Capex & Pathway` | unit |
| AC-13 | Demo stack | Open `#/transition/company/<ref>?tab=overview&fw=fw_x` | The tab `Walk / Talk` is selected | holdout |
| AC-13b | Demo stack | Open `#/transition/assessments` | Address `#/transition/plans`, `h1` `Plan Assessments` | holdout |
| AC-14 | Demo stack | Open both pages with `?fw=fw_x`, a rating page and a company page | No request to a path starting with `/api/design-studio/`; no group named `Framework` | holdout |
| AC-14b | Demo stack | Read `#/transition/plans`, a company page and `#/transitionBarrier` | No column `Grade` or `Score`, no button `Run assessment`, `Send grades to StewardIQ` or `Add criterion`, no tab `Overview` | holdout |
| AC-15 | Demo stack | Set and clear each filter of both pages, once with no hit | The table box's top and height and every column head's left edge stay the same to the pixel | holdout |
| AC-15b | Demo stack, a company page | Press each tab, then pick another `Company` | The left and top edges of the `h1`, the `Company` field and the tab row stay the same to the pixel | holdout |
| AC-16 | Demo stack, dark and light | Walk the 13 screens | Each shows the same sections, columns and texts in the same order as its picture, apart from "Where the build differs" | evaluator |
| AC-16b | Demo stack, 390 and 1440 px | Open each address of "The screens" | `document.documentElement.scrollWidth` ≤ the viewport width; no uncaught error in the console | holdout |
| AC-17 | Journey. Demo stack | Menu `Plan Assessments`; press the first company; tab `Redlines, Flags & Barriers`; press the first rating under `EU`; browser back; reload | The rating opens at `#/transition/pathways/cell/<code>/European%20Union`; back shows the company with `Redlines, Flags & Barriers` selected; after the reload both are the same | holdout |
| AC-18 | Journey. Demo stack | Menu `Transition Barriers`; `Pillar` `Technology`; press the criterion's name of `PWR-T1`; press its rating under `European Union` in the matrix; reload; link `Back to Transition Barriers` | The criterion opens; the rating page shows `Current rating`; the same after the reload; then the matrix with `All pillars` | holdout |
| AC-19 | Demo stack | Press `Re-check legal sources` | `Re-checking sources is switched off on this server. Ask your administrator.` | holdout |
| AC-20 | Analysis stubbed without a company | Open `#/transition/plans` | `No issuers in scope yet` and the link `Extract transition plans in Argus →` | unit |
| AC-21 | The matrix answers 500 with `boom` | Open `#/transitionBarrier` | `h1` stays; an alert contains `boom` | unit |
| AC-22 | Must not change: a criterion open | `Derive all regions`, run `R9` running, then finished; or failed with `interrupted` | `Deriving the regions…` with `R9` and a disabled button, then a line ending in `finished.`; or `Derivation failed: interrupted` | unit |
| AC-23 | Must not change: Demo stack | Open `#/transition/frameworks` and `#/transition/scorecard` | `h1` as on `main` | holdout |
| AC-24 | Must not change | `git diff origin/main -- backend/arp` | Empty | unit |

### Rows this spec retires

Their hidden and unit tests go with this change:

- `design-studio-part2`: AC-240 to AC-246, AC-250 to AC-252, AC-255, AC-260 to AC-262, AC-263. Still valid: AC-253, AC-254, AC-254b, AC-262b, AC-264, AC-265.
- `one-verdict-engine`: AC-22 and AC-22b (saved runs, override and programme on the page), AC-29 (note on the tab `Overview`), and the last step of AC-10, which reads the grade on `#/transition/plans`.
- Page names in older rows: `Plan assessment` and `Plan Analysis` now read `Plan Assessments`, `Barriers` reads `Transition Barriers` (`design-studio-part2` AC-247; `design-studio-redesign` AC-5, AC-12; `one-verdict-engine` AC-25; `transition-intel-linear` AC-3, AC-29, AC-35). `transition-intel-linear` AC-26 (640 px) is valid again.
