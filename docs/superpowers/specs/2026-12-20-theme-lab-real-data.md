# Theme Lab real data and saved decisions

**Status:** Approved — 2026-12-20 (owner tap: threads approve their own audit-fix specs after spec-critic; decision 2 "one reviewer as today" tapped by the owner 17:47 UTC)
**Slug:** `theme-lab-real-data`
**Risk:** `risk:high` (review decisions and audited overrides are governance records). No DDL, no migration.
**Size:** `L`, 4 slices, one PR each off `main`.
**Audit source:** bundle H5, findings F3-01, F3-02, F3-13, F4-06, F4-07, F4-15 (`/mnt/project-files/audit-2026-12-20/`, `REPORT.md` section H5).
**Builds on:** [`2026-12-19-theme-lab-workbench.md`](./2026-12-19-theme-lab-workbench.md) (`theme-lab-unified`), which defined these screens.

## 1. Summary

For the analysts and approvers who use `#/rdLab`: the Theme Lab screens (Step 3 and 4 issuers, review queue, overrides and audit, Glasbox, attach, graph node approval) read their data from the API and every decision is saved on the server, so it is still there after a reload and shows in the audit trail.

Stop-gap PR #705 already removed the sample issuers, review queue, sources and fallback graph and switched off the actions that only changed browser state (Crawl Missing Filings, Bulk Import, Attach PDF, Advance Stage, Retry Issuer, Approve Node), and made Save Draft read `authority_sources` and `schema_config` back. This spec turns those screens on again from real data.

### Existing routes this uses (checked against `main` 6d0765e)

- `GET/PUT /api/rd-lab/workspaces/{taxonomy_id}` (`expected_version`, 409 on conflict); `POST .../prefilter-cascade` (body: `companies: list[CascadeCompany]` plus regions, sectors, market cap, data rules; returns `remaining_company_ids`); `POST .../preflight` (`impacts[]`, `total_companies`, `excluded_pre_funnel`, `db_reused`, `entering_funnel`); `POST .../override` (`OverrideRequest`: `company_id`, `activity_id`, `old_tier`, `new_tier`, `rationale`; appends to `override_log`).
- `GET /api/themes/runs/{run_id}/results` (`company_matches[]` with `exposure_estimate` of `pure_play | significant | minor | none` and `confidence` 0-1).
- `GET /api/runs?run_type=theme` (manifests with `params.taxonomy_id`, `status`, `created_at`, `company_count`, `failed_count`).
- `GET /api/themes/runs/{run_id}/review-queue` (`pending[]`, `decided[]`) and `POST /api/themes/runs/{run_id}/review` with `item_key`, `decision` of `approve | edit | reject | escalate`, `edited_value`, `comment`. This is the theme runs' own review route; it records one decision per call with the signed-in user and has no second reviewer. The `/api/review/*` workbench is not used: it refuses theme-run items (`decide.py`).
- `GET /api/theme-graph/{taxonomy_id}/{version}`, `POST .../review` (role `approver`), `POST .../synthesize`.
- `GET /api/runs/{run_id}/progress` (per company, stages `read, find, extract, check, combine`; only extraction runs write it).
- `GET /api/me` for the signed-in user's role.

New server work, kept to the minimum: `GET /api/rd-lab/universe-sources/{source_id}/companies` returning `list[CascadeCompany]` (slice 1, feeds `prefilter-cascade`; today `universe-sources` returns no companies), and the empty-graph answer of `GET /api/theme-graph/{taxonomy_id}/{version}` (slice 4). AC-22 lists them as the only OpenAPI changes. Also new: the seed script `backend/scripts/e2e_theme_lab_seed.py` (slice 1), which writes a theme run's manifest, `company_matches` and review-queue rows straight through `RunStore`, so holdout and evaluator can build their Given without a model call.

## 2. Slices

1. **Issuers from the API (F3-01, F4-07).** Step 3 posts the workspace's saved universe (`universe_source_id`) to `prefilter-cascade` and `preflight`; rows are `remaining_company_ids`, the Impact Bar is the preflight summary. Step 4 and Research step 4 rows come from `GET /api/themes/runs/{run_id}/results` of the taxonomy's latest run: highest `created_at` among `GET /api/runs?run_type=theme` manifests with `params.taxonomy_id` equal to it and `status` `completed`. Rows keep the order of `/results`. Bucket mapping: `pure_play` High, `significant` Medium, `minor` Low, `none` None. The revenue-share cell shows the stored `revenue_exposure` as a percentage with no decimals. Empty states: `Not Yet Run` (no completed run), `Not Disclosed` (the match's `revenue_exposure` is null). Never `0%`. The run's `failed_count`, when above 0, shows in the Step 4 header as `N failed in this run`; the per-company reason is not shown. Switching theme changes the rows.
2. **Decisions that persist (F3-02, F4-07).** The queue is `GET /api/themes/runs/{run_id}/review-queue` of the latest run. Approve posts `decision=approve`, queue Override posts `decision=edit` with `edited_value`, Reject posts `decision=reject`, each with the typed comment; the queue re-reads after each post and lists `decided` entries with their decision. Exposure overrides in Step 4 post to `/override` with `expected_version` and `activity_id` of the selected activity; Save Audited Override stays disabled while the rationale is blank; the Audit tab lists `override_log`. The signed-in role comes from `GET /api/me`; the topbar role switcher is removed. For `viewer`, Approve, Override, Reject and Save Audited Override are disabled and no request is sent. Approve Node posts `theme-graph .../review`. No second reviewer is added here (decision 2).
3. **Glasbox, attach, release (F3-02).** Glasbox shows the theme run's status with `company_count` and `failed_count` from its manifest. The five-stage waterfall (`read, find, extract, check, combine`, company counts from `/api/runs/{run_id}/progress`) shows only when the run has progress rows; otherwise the area reads `No stage detail for this run.` Attach PDF stores the file through `POST /api/documents/upload` (`company_id` of the row, `doc_type=annual_report`) and shows the basename of the returned `path`; after a reload the name comes from `GET /api/documents/{company_id}`. Crawl Missing Filings, Bulk Import, Advance Stage and Retry Issuer are removed until a route exists. Release Schema sends `schema_config.status` through the workspace PUT; the toast waits for the 200.
4. **Address and leftovers (F3-13, F4-15).** `#/rdLab?theme=<taxonomy_id>&screen=<overview|builder|research|glasbox|review|portfolio>&step=<n>` (`step` for builder and research). Moving between steps pushes history; opening a theme or screen from the list does too. `GET /api/theme-graph/{tax}/{v}` answers a theme with no stored graph with 200 and empty `nodes` and `edges`. Step 1 thesis and activity rules come from the stored workspace, not hydrogen defaults; `DEFAULT_SCOPE_ISSUERS` is deleted. Save Draft reads back `data_rules`, `inclusion_rules`, `exclusion_rules`, regions, sectors and market cap too, resetting each to empty when the workspace has none (today it replaces rules saved on the theme Setup stepper with `[]` and the include/exclude rules with hydrogen defaults, and a theme switch carries the previous theme's values). Data rules are saved in the backend `DataRule` shape (`rule_id`, `label`, `operator`), not Theme Lab's `{id, op, missingPolicy}`; a rule saved from Theme Lab makes `prefilter-cascade` answer 500 today (reproduced in the PR #705 review). Research step 4's platinum and iridium cells come from the selected BoM, not fixed 0.45 and 0.12 kg per MW. Research step 5 saves the memo through the hypotheses log or its button is removed. Out of scope: ratification, exports, Design Studio.

## 3. Decisions for the owner (recommended first; the table below assumes them)

1. **Step 4 numbers** come from the latest completed run of the taxonomy, not only ratified snapshots.
2. **Review of theme-run items** uses the themes route as it is, one reviewer per decision, recorded with the user. Alternative: a second-reviewer rule for theme items, which needs a server change in `/api/themes/runs/{id}/review` and its own spec (`risk:high`).
3. **Glasbox** shows the run status and counts, and the stage waterfall only for runs that have progress rows (theme runs have none today).
4. **Bulk Import and Crawl Missing Filings** are removed until a route exists.

## Acceptance

Holdout and evaluator rows build theme runs, results and review items with `backend/scripts/e2e_theme_lab_seed.py` (slice 1) and sign in with the bearer tokens of `config/users.e2e.json`: `analyst1` (analyst), `approver1` and `approver2` (approver), `viewer1` (viewer).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Taxonomies A and B; each has a saved universe; the cascades return different `remaining_company_ids` | `analyst1` opens Step 3 for A, then switches to B | Row count equals `len(remaining_company_ids)` of each theme's own cascade; every row has `data-company-id` in that list; no company of A's list appears for B unless B's list has it | holdout |
| AC-2 | Same | Step 3 loads | The Impact Bar reads `total_companies`, `excluded_pre_funnel`, `db_reused`, `entering_funnel` of that theme's `/preflight` response | holdout |
| AC-3 | Theme with no completed run | `analyst1` opens Step 4 and Research step 4 | Every revenue-share cell reads exactly `Not Yet Run` | holdout |
| AC-4 | Latest completed run with 3 `company_matches`: `pure_play` 0.91, `significant` 0.70, `minor` 0.55 | Step 4 opens | Exactly 3 rows in `/results` order (pure_play, significant, minor) with buckets High, Medium, Low and confidences `0.91`, `0.70`, `0.55`; revenue shares as stored | holdout |
| AC-5 | Same run | Research step 4 opens | The same 3 companies in that same order with the same buckets | holdout |
| AC-6 | Same theme; a second theme with its own run | User switches theme on Step 4 | Rows equal the second run's matches; none of the first run's companies remain unless matched there | holdout |
| AC-7 | A match whose `revenue_exposure` is null | Step 4 opens | Its revenue-share cell reads exactly `Not Disclosed` | holdout |
| AC-8 | A run with `failed_count` 2 | Step 4 opens | The header reads exactly `2 failed in this run` | holdout |
| AC-9 | A theme run with 2 pending review items; `analyst1` | `analyst1` types a comment and clicks Approve on item 1 | Exactly one `POST /api/themes/runs/{run_id}/review` with that `item_key`, `decision=approve` and the comment | holdout |
| AC-10 | Same, after a reload | Review opens | Item 2 is listed pending; item 1 is listed decided with decision `approve`, the comment and `analyst1` | holdout |
| AC-11 | A pending item | `analyst1` clicks Override with an edited value and a comment | One `POST` with `decision=edit`, that `edited_value` and `comment`; after a reload the item is listed decided with decision `edit` | holdout |
| AC-12 | A pending item | `analyst1` clicks Reject with a comment, then reloads | One `POST` with `decision=reject`; after the reload the item is listed decided with decision `reject` | holdout |
| AC-13 | The review route answers 400 with detail `D` | User decides an item | The screen shows `D` and no success toast; the item stays pending after a reload | unit |
| AC-15 | `viewer1` | Opens Review and Step 4 | Approve, Override, Reject and Save Audited Override are disabled; no request to `/decision` or `/override` is sent from any control | unit |
| AC-16 | `analyst1` on Step 4, company at `Medium` | Saves an override to `High` with rationale `Verified 96% pure play.` | One `POST .../override` with `expected_version`, `activity_id`, `old_tier=Medium`, `new_tier=High` and that rationale | holdout |
| AC-17 | Same, after a reload | Audit tab opens | Lists one entry with actor `analyst1`, `Medium` to `High` and that rationale, read from `override_log`; the Step 4 row reads `High (overridden)` | holdout |
| AC-18 | Same company, rationale field blank | User looks at Save Audited Override and clicks it | The button is disabled and no `/override` request is sent | unit |
| AC-19 | Two sessions load workspace version 4; session A saves, making it 5 | Session B saves an override with `expected_version` 4 | Session B shows the server's conflict text and a Reload button; the override is not in the Audit tab after reload | holdout |
| AC-20 | `viewer1` token | Calls `POST .../override` directly | Status 403, text `Requires role 'analyst' or higher`; `override_log` unchanged | unit |
| AC-21 | Graph with a proposed node; `approver1` | Selects the node, clicks Approve Node, reloads | One `POST .../review`; after reload the node's label reads `Approved` (stored `approved`) | holdout |
| AC-22 | Any PR of this spec | CI runs `export_openapi.py` | The OpenAPI diff holds only `GET /api/rd-lab/universe-sources/{source_id}/companies` (slice 1) and the changed `GET /api/theme-graph/{taxonomy_id}/{version}` response (slice 4) | unit |
| AC-23 | An extraction run with progress rows: 3 companies with `read` done, 2 with `find` done, 1 with `extract` done | Glasbox opens on that run | The five stage cells read counts 3, 2, 1, 0, 0 | holdout |
| AC-24 | A theme run with status `completed`, `company_count` 3, no progress rows | Glasbox opens | The area reads exactly `No stage detail for this run.` next to `completed` and `3 companies`; no stage cell reads `not_reached` | holdout |
| AC-25 | Glasbox | Opens | There is no Advance Stage and no Retry Issuer control | unit |
| AC-26 | An issuer row without a filing | `analyst1` picks a PDF in Attach PDF | One `POST /api/documents/upload` with that row's `company_id`; the row shows the basename of the returned `path`; after a reload the name is still there (from `GET /api/documents/{company_id}`) | holdout |
| AC-27 | The upload is refused with status 413 and detail `File is larger than the 50 MB upload limit.` | Same | The row shows that text verbatim and no file name | unit |
| AC-28 | Step 3 and Step 1 | Opens | No Bulk Import button, no Crawl Missing Filings button, and no element with title `Not connected yet` exists on any Theme Lab screen | unit |
| AC-29 | A draft schema | `analyst1` clicks Release Schema | One `PUT` with `schema_config.status = "released"`; the success toast appears only after the 200; after a reload the schema reads `Released` | holdout |
| AC-30 | The server refuses a save, graph synthesis, run start or discovery with detail `D` | The action runs | The toast reads `<Action> failed: D` | unit |
| AC-38 | The repo at the PR head | `grep` runs over `frontend/src` | The strings `saved locally`, `queued locally` and `Opened Glasbox` occur 0 times | unit |
| AC-39 | A theme whose Setup stepper stored 2 data rules and 3 inclusion rules | `analyst1` opens it in Theme Lab, clicks Save Draft, reloads | The PUT body holds the same 2 data rules and 3 inclusion rules; after reload the Setup stepper still lists them | holdout |
| AC-40 | A data rule added in Theme Lab, then Save Draft | `POST .../prefilter-cascade` runs for that workspace | Status 200 with `steps` listing that rule | holdout |
| AC-41 | Theme A has regions excluded `[EU]`; theme B has none | User switches from A to B | B's Step 1 shows no region excluded | holdout |
| AC-42 | Research step 4 on a theme without a BoM | Opens | The platinum and iridium cells read exactly `No BoM` and no `kg` value | holdout |
| AC-31 | `analyst1` on Step 3 of theme B, having come from Step 2 | Reloads, then presses Back | After the reload the address holds `theme=B&screen=builder&step=3` and the page shows Step 3 of B; after Back it shows Step 2 of B | holdout |
| AC-32 | Research step 2 | Opened by address `screen=research&step=2` | The Research step 2 heading shows | holdout |
| AC-33 | A theme without a stored graph | Step 1 opens | No request to `/api/theme-graph/<tax>/1` ends in 404; Step 2 shows exactly `No graph yet. Synthesize one from Step 1.` | holdout |
| AC-34 | A non-hydrogen theme with `thesis_text` `X` | Step 1 opens | The thesis reads `X`; no activity rule named `PEM & Alkaline Electrolysers` shows | holdout |
| AC-35 | A workspace with 3 stored `authority_sources` and a stored `schema_config` | Save Draft, then reload | The PUT body holds the same 3 sources and the same `schema_config`; none is replaced by defaults | unit |
| AC-36 | ~~State rule R8~~ | | Retired: the themes review route has no state model and this spec adds no review workflow | |
| AC-37 | **Must not change:** Argus review (`tests/test_review_*.py`, `tests/e2e/test_review_queue_one_list.py`), `/api/review/*` responses, `ThemeGraph.test.tsx`, Design Studio, `arch_guard.py --strict` | Full CI runs | All pass unchanged | unit |

Supersedes: rows AC-2, AC-3 and AC-6 of `theme-lab-unified` where they describe local-only behaviour, and its AC-20 and AC-21 (replaced by AC-16 to AC-19); their hidden tests are retired in the slice that makes the behaviour real. Its AC-11 stays.

Must not change: AC-37 above.
