# Journey catalog

The user paths the `verify` skill walks. Each row: where the user starts, what they do, what must hold
after a reload. Add a row in the same PR that adds a user path, and its test under `backend/tests/e2e/journeys/`;
a spec's journey rows add theirs. Hash routes as `App.tsx` parses them; demo-pack data unless the row says otherwise.
Test paths are under `backend/tests/`.

The first eight rows are a CI job, **Journeys (demo pack)** (marker `journey`): the real demo pack, a real browser at
1440 and 390 px, the model stand-ins (`e2e/journeys/standins/`, no key), no `page.route`. After every step it checks for the
"This screen stopped working" screen (or the root "The app stopped working"), a panel guard message of the render-loop kind, a page error, an API answer >= 500 and `[object Object]` / `NaN` in the text; after
every save it reloads and reads the stored state from the API. It runs on a PR that touches `frontend/src`, the frontend build files, the API routers, the backend packages named in the
"Area" column or the journey tests, nightly on main, and by hand (Actions -> CI -> Run workflow). A failed step does not stop the journey:
the CI job summary lists each journey and width as `walked` or the steps that failed; the artifact `journeys` holds the
screenshots and `journeys.jsonl`. It is not a required check yet; a red there is yours only when your diff touched that screen.

Run it by hand: import the pack (`.claude/skills/verify/SKILL.md`, step 1), start the stack with the stand-ins
(`mkdir /tmp/arp-standins && cp -r backend/tests/e2e/journeys/standins/. /tmp/arp-standins/ &&
ARP_AUTH_MODE=local ARP_STANDINS_DIR=/tmp/arp-standins bash backend/scripts/e2e_stack.sh up`), then
`cd backend && ARP_JOURNEY_URL=http://localhost:5173 pytest -q -m journey tests/e2e/journeys` (`-k themelab` for one;
`ARP_JOURNEY_OUT` is where the screenshots go).

Rows 1-8 and the last two test rows below are checked by that job on real data; the other rows' browser tests mostly answer the API with
canned JSON on an empty database, so walk those rows yourself with the demo pack. A journey step that fails on main today is a
known audit finding (hardening bundles H1, H5, H6, H7, H13); when your PR fixes one, the job turns green for that step.

| Journey | Area (paths that trigger it) | Start | Steps | After reload | Browser test |
|---|---|---|---|---|---|
| argus-results-review | Argus run page, Review queue, `frontend/src/pages/ArgusRunPage.tsx`, `arp/review/`, `arp/core/review_state.py` | `#/argus/run/extraction_ab475b6f3b99` | click a value cell; open the Review queue, pick an item, open its source, Approve | the decision is stored (one more item awaits the second reviewer) and "Needs you" dropped for this approver | `e2e/journeys/test_journeys.py::test_argus_results_review` |
| glasbox | Glasbox, `frontend/src/pages/ArgusGlasbox.tsx`, `arp/job_runtime/run_progress.py` | `#/argus/glasbox/<run>` as a fresh load, then in-app from the run page | open the Matrix view and a company row | no crash screen; "<n> companies · <m> done" equals the run's completed count | `e2e/journeys/test_journeys.py::test_glasbox` |
| portfolios | Portfolios, `frontend/src/features/data_hub/portfolios/` | `#/portfolios` | click a portfolio row (phone: open the list first); open a portfolio by its link; show a widget as a table | the row opens `#/portfolios/<id>/overview` | `e2e/journeys/test_journeys.py::test_portfolios` |
| themelab | Theme Lab, `frontend/src/pages/theme-builder/`, `arp/api/routers/theme_builder.py` | `#/rdLab` | open the run of two themes; decide an unclear company and reload; describe a new theme with an uploaded source, build its graph, check the boxes, submit | each theme shows its own companies; the decision and the source are still there, in the page and in `GET /api/theme-builder/themes/<id>/<version>` | `e2e/journeys/test_journeys.py::test_themelab` |
| argus-new-run | Argus New extraction, `frontend/src/features/argus/`, `arp/argus/`, `arp/extraction/` (model stand-ins) | `#/argus/new` | add RWE by ISIN; upload the annual report and keep it; reload; profile (saved schema); check; Start from the panel | the run completes; it is in Run history; Glasbox shows 1/1 on every stage | `e2e/journeys/test_journeys.py::test_argus_new_run` |
| argus-project | The four Argus projects, `frontend/src/features/argus/projects/`, `frontend/src/pages/ArgusProject*.tsx`, `arp/domains/argus/projects/` | `#/argus/projects/esg` | Setup: Add companies, tick a portfolio, add; copy a schema; set a maximum; Save; Start a run (needs a model or a stand-in); Runs: choose a run; Results: Hand over dataset | the companies, the maximum and the next schema version are on Setup; the dataset is listed as a new version | `frontend/tests/ArgusProjectScreens.test.tsx` (canned API) |
| argus-green-bonds | Green Bonds, `frontend/src/features/argus/projects/green-bonds/`, `arp/domains/argus/projects/bonds.py`, `arp/presets/green_bond_report.py` | `#/argus/projects/green-bonds` | Setup: pick a bond, Save; Results: By bond, By portfolio, a bond; on an overdue bond upload a PDF, on another Accept for this year; reload | the bond and its issuer are kept; the PDF is the last report; neither bond reads Report missing | `frontend/tests/GreenBonds.test.tsx` (canned API) |
| argus-project-themes | The project Themes, `frontend/src/features/argus/projects/themes/`, `arp/domains/argus/projects/themes.py`, `theme_views.py` (a theme with approved ratings) | `#/argus/projects/themes` | send a theme from Theme Lab; Look at it; Take over; Setup: choose the revenue share, Save; Results: open a company; send a second version, Keep or Take it | before Take over the project has none of its companies, afterwards all; after Take version 2 only that version is listed | `frontend/tests/ArgusProjectThemes.test.tsx` (canned API) |
| argus-project-esg | ESG pages of an Argus project, `frontend/src/features/argus/projects/esg/`, `compare.ts`, `ValueDetail.tsx` | `#/argus/projects/esg/results` (the project needs a finished run) | Overview: By indicator; Results: click a value, Sector, All values, a company; reload on All values | the panel shows both years, the change, the status and the marked source; open values are amber and in no change or median; the view stays after the reload | `frontend/tests/ArgusProjectEsg.test.tsx` (canned API) |
| security-master | Security Master, `frontend/src/features/data_hub/master/`, `arp/domains/data_hub/master/` | `#/securityMaster` | match a security to the suggestion; set a fund aside; Listed twice: merge one name, keep one apart, Follow ARP for all; Changes: Undo each | the numbers on the tabs drop after each step and are as at the start after the last Undo | `frontend/tests/securityMaster.test.tsx` (canned API) |
| research-desk | Research Desk, `frontend/src/pages/desk/`, `frontend/src/components/desk/`, `arp/research_desk/`, `arp/api/routers/desk.py` (model stand-in) | `#/argus/desk` | click a suggestion, Ask; click a row, Open the report, back; Export; Recent questions; ask for "Siemens"; attach a report and ask about it | the same table; the question is in Recent questions | `e2e/test_research_desk.py` |
| ledger-rwe | Company ledger, `arp/company_data/`, ledger pages | `#/argus/ledger/RWE` | open each of the four page tabs; ledger Transition; click a value | the Value column is on screen (not drawn past the right edge) and a value opens its source | `e2e/journeys/test_journeys.py::test_ledger_rwe` |
| ask-turn | Ask ARP, `arp/api/routers/agent.py`, `frontend/src/features/agent/` (router stand-in) | `#/home`, Ask ARP in the rail | ask "Which Data Hub issues are open?" | the answer shows; the chat is listed | `e2e/journeys/test_journeys.py::test_ask_turn` |
| ask-no-model | `arp/api/routers/agent.py`, `arp/agent/` | a second API process with no stand-ins and no key | `POST /api/agent/turns` "Show engagements" | answers 200 from the fast route, not 503 | `e2e/journeys/test_ask_without_model.py` |
| all-routes | any route, `frontend/src/App.tsx` | the 99 routes of the audit | open each | no crash screen, no page error, no API >= 500 | `e2e/journeys/test_routes.py` |
| theme-graph-approve | Theme Lab step Activities, `frontend/src/pages/theme-builder/` | `#/rdLab/activities/<taxonomy>/<version>` | select a box, reject it with a reason, select the next box | the first box shows rejected with its reason; the next box's reason field is empty (PR #387) | none |
| home-to-workspace | Shell, sidebar, `frontend/src/components/` | `#/home` | open each workspace from the sidebar at 1440 and 390 | no overflow; the sidebar marks the active workspace | `e2e/test_workspace_layout.py`, `test_app_smoke.py` |
