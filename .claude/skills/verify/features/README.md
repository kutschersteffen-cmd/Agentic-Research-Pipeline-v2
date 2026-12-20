# Journey catalog

The user paths the `verify` skill walks. Each row: where the user starts, what they do, what must hold
after a reload. Add a row in the same PR that adds a user path; a spec's journey rows add theirs.
Hash routes as `App.tsx` parses them; demo-pack data unless the row says otherwise. Test paths are under
`backend/tests/`.

**State on main 6d0765e (audit 2026-12-20):** the "Browser test" column names tests that mostly answer the API with canned
JSON on an empty database, so a green row there does not prove the journey works on real data. A "journeys on the demo pack"
CI job is planned (hardening bundle H14); until it exists, walk the rows yourself with the demo pack. Rows marked
*broken on 6d0765e* failed in the audit walk at the step named; when your PR fixes one, remove the "broken" note in the same PR; never delete the row.

| Journey | Area (paths that trigger it) | Start | Steps | After reload | Browser test |
|---|---|---|---|---|---|
| argus-new-run | Argus run, `frontend/src/features/argus/`, `arp/argus/` | `#/argus/new` | add a company by ISIN, upload and keep an annual report, profile, check, Start | the run shows in `#/argus/runs` and opens at `#/argus/run/<id>` with its company count (the old `#/argus/monitor` is gone) | `e2e/test_argus_start.py`, `test_argus_step1..3.py` (mocked API) |
| argus-results-review | Run results, `frontend/src/features/argus/` | `#/argus/run/<id>` | click a value cell, follow it to the review queue and its source | the value's state is the same; *broken on 6d0765e: a cell click crashes (step 2)* | none on real data |
| argus-review | Review queue, `arp/review/`, `arp/core/review_state.py` | `#/argus/review` | open an item, approve as the first reviewer, then with a second reviewer token | item state `final` after the second approval. After one approval the "needs you" count does not drop (the item still waits for the second reviewer) | `e2e/test_review_queue_one_list.py`, `test_waiting_count.py` |
| glasbox | Glasbox pipeline view | `#/argus/glasbox/<run>` | deep link; then from the run page "Open Glasbox Pipeline"; compare stage counts with the run | stage counts match the run. *broken on 6d0765e: the deep link crashes; in-app it shows 0 done* | `e2e/test_app_smoke.py` (no runs) |
| ledger-rwe | Company ledger, `arp/company_data/`, ledger pages | `#/argus/ledger/RWE` | open each tab; follow one fact to its source | same values and units; the source link opens the passage. *broken on 6d0765e: Value column off screen, KPI strip empty (step 6)* | `e2e/test_argus_ledger.py` |
| theme-graph-approve | R&D Lab graph, `frontend/src/features/rd_lab/` | `#/taxonomy/graph/<taxonomy>/<version>` | select a node, reject with a reason, select the next node | the first node shows rejected with its reason; the next node's reason box is empty (PR #387) | holdout `theme-graph-view` |
| themelab | Theme Lab, `frontend/src/features/rd_lab/` | `#/rdLab` (`#/theme/<id>` redirects to `#/rdLab/match/<id>/review`) | switch theme, upload an authority file and Save Draft, approve in Review & Overrides | issuers follow the theme, the saved upload and the approval are still there. *broken on 6d0765e: issuers do not follow, saved upload and approval are lost (steps 3, 6, 8)* | `e2e/test_showcase_themes_screens.py` (mocked) |
| design-studio-whatif | Design Studio, `arp/domains/transition/`, `frontend/src/features/transition/` | `#/transition/scorecard`, `#/transition/reference` | score a company, open Glass-Box What-If, export the report, add a custom indicator | the export downloads. *broken on 6d0765e: export 401, custom indicator API 500 (steps 4, 5)* | none on real data |
| portfolios | Portfolios | `#/portfolios` | click a row, open a holding, follow it to the company | the portfolio page opens by link. *broken on 6d0765e: a row click crashes (step 2)* | none |
| ask-turn | Ask ARP, `arp/agent/`, `frontend/src/features/agent/` | `#/home`, rail "Ask ARP" | ask a question, read the table answer, export CSV | the turn is in the chat list after reload. Needs a model key or the test stand-ins (`ARP_STANDINS_DIR`); without a model every turn is a 503 | `e2e/test_app_smoke.py` |
| home-to-workspace | Shell, sidebar, `frontend/src/components/` | `#/home` | open each workspace from the sidebar at 1440 and 390 | no overflow; the sidebar marks the active workspace | `e2e/test_workspace_layout.py`, `test_app_smoke.py` |
