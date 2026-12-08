# Journey catalog

The user paths the `verify` skill walks. Each row: where the user starts, what they do, what must hold
after a reload. Add a row in the same PR that adds a user path; a spec's journey rows add theirs.
Hash routes as `App.tsx` parses them; demo-pack data unless the row says otherwise. Test paths are under
`backend/tests/`.

| Journey | Area (paths that trigger it) | Start | Steps | After reload | Browser test |
|---|---|---|---|---|---|
| argus-new-run | Argus run, `frontend/src/features/argus/`, `arp/argus/` | `#/argus/new` | pick a preset, choose companies, start the run | the run shows in `#/argus/monitor` with its company count | `e2e/test_argus_start.py`, `test_argus_step1..3.py` |
| argus-review | Review queue, `arp/review/`, `arp/core/review_state.py` | `#/argus/review` | open an item, approve with a second reviewer token | item state `final`; the "needs you" count dropped by one for that reviewer | `e2e/test_review_queue_one_list.py`, `test_waiting_count.py` |
| ledger-rwe | Company ledger, `arp/company_data/`, ledger pages | `#/argus/ledger/RWE` | open each tab; follow one fact to its source | same values and units; the source link opens the passage | `e2e/test_argus_ledger.py` |
| theme-graph-approve | R&D Lab graph, `frontend/src/features/rd_lab/` | `#/taxonomy/graph/<taxonomy>/<version>` | select a node, reject with a reason, select the next node | the first node shows rejected with its reason; the next node's reason box is empty (PR #387) | holdout `theme-graph-view` |
| theme-builder-run | Theme Builder, `arp/theme*/` | `#/theme/theme_8990bf15d12a` | open a company, switch Source/Debate/Checks | the panel keeps the company; counts unchanged | `e2e/test_showcase_themes_screens.py` |
| home-to-workspace | Shell, sidebar, `frontend/src/components/` | `#/home` | open each workspace from the sidebar at 1440 and 390 | no overflow; the sidebar marks the active workspace | `e2e/test_workspace_layout.py`, `test_app_smoke.py` |
