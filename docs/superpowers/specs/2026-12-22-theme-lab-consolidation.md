# One theme model and one Theme Lab flow

Status: Approved 2026-12-22 (Steffen approved the recommended options for the 21 Dec review, 23:41 Berlin). Steps that change stored data (re-scoring, data migrations, dropping tables) still go to the owner with a dry-run diff before they run.
**Slug:** `theme-lab-consolidation`
**Risk:** slices 1 and 3 `risk:high` (governance routes and stored sign-offs), slices 2, 4, 5 `risk:normal`. No DDL, no Alembic revision, no data migration.
**Size:** `L`, 5 slices, one PR each off `main`.
**Source:** 21 Dec code review, `review-2026-12-21/S3.md`: "Rebuild today" and findings S3-14 to S3-17 (main `32f6259`).
**Starts after:** PR #794 (Theme Lab slice 4, spec `2026-12-20-theme-lab-real-data.md`) and review slice R3 (fixes S3-01 to S3-13) are on `main`. Re-check every file and line count here against `main` then; skip what they already did. From R3 this spec relies on the S3-03 fix: `PUT` of a ratified workspace answers 409, and `PUT` keeps the stored `lifecycle_state` and `taxonomy_version`; if R3 did not ship it, slice 3 does.

## 1. Summary

For analysts and approvers who use Theme Lab: a theme is one thing (a taxonomy with its versions, plus one settings record), drafted by one job, and built, ratified and run on one screen set, `#/rdLab`. The second builder, the controls that no run reads, and the features that never had data are removed. Behaviour that `theme-lab-real-data` requires stays.

## 2. Design

### 2.1 One theme model

| Record | Holds | Change |
|---|---|---|
| Taxonomy (versioned) | name, description, activities, `draft`/`ratified` | none |
| Theme workspace (`app_documents`, `theme_workspace`, key = taxonomy id) | universe and filters, `data_rules`, `scope_overrides`, thesis, include/exclude rules, authority sources, `schema_config`, `reuse_cached_filings`, override log, sign-off | loses `sources`, `graph_enabled`, `roles`, `depth`, `descoped_activity_ids`, `mnpi_doc_ids`, `research_state` |
| Theme graph, theme catalog, dossiers, radar candidates | as today, each pointing at a taxonomy id | none |

**Stored data.** Nothing is converted or deleted. The workspace model ignores keys it no longer declares, and a save writes `{stored keys} + {declared fields}`, so removed keys (and old sign-off stamps) stay in the document. Snapshots (`theme_workspace_snapshot`) stay; new ones are keyed `<taxonomy_id>:v<taxonomy version>:w<workspace version>`, so an old `<taxonomy_id>:v<n>` snapshot (numbered by the old fork counter) can never swallow a new one. The `PUT` router stops listing `mnpi_doc_ids` among the server-kept fields; the merge keeps it. `override_log` entries keep their `mnpi` flag and `OverrideRequest.mnpi` stays optional. `derivation_method` values on stored taxonomies stay valid. Old authority-run states load because every new run field has a default.

**Thesis and rules become inputs (S3-14).** "Redraft from sources" first saves the workspace, then starts the draft job with:

- `scope` = the thesis; if the thesis is empty, the taxonomy's current description.
- `guidance` = a line `Include: a; b` and a line `Exclude: c; d` from the include/exclude rules; an empty list leaves its line out.
- `sources` = `{urls}` of the stored authority sources with `selected: true` and a `url`; none if there is no such URL.
- `find_sources=false`, `taxonomy_id` = the theme.

### 2.2 One draft job

The authority-taxonomy run (`/api/authority-taxonomy/runs`, `arp/research/authority_taxonomy/run.py`) is the only draft path in API and UI.

- Start takes `theme_name`, `theme_key?` (as today), `scope`, `guidance`, `value_chain`, `taxonomy_id?` (redraft; unknown id is 404), `find_sources` (default `false`), and `sources`: `{urls, files}`, or `{news: true, universe_path?}`, or omitted. `files` are paths returned by `/uploads`, with today's checks on URLs and paths. 422 and no run for: urls/files together with news; `find_sources=true` with any `sources`; `news` with `value_chain=true`. `universe_path` keeps the server-path guard (`tests/test_path_guard.py`).
- What the builders and the document extraction receive as description/scope is `scope`, followed by a blank line and `guidance` when `guidance` is not empty (same prompt templates, more input text). The drafted theme's `description` and `scope` are set to `scope` alone.
- `find_sources=true`: today's `discovering → awaiting_sources → extracting → awaiting_review`. `false`: straight to `extracting`, in the worker job. A failed extraction of a document draft goes back to `awaiting_sources` as today; a failed no-source or news draft has no sources to reselect and ends `failed` with the error (also after a restart).
- No sources: the existing `build_theme` (or `build_theme_industry_anchored` when `value_chain=true`). News: the existing `build_theme_from_news_and_transcripts`. Documents: today's extraction, unchanged prompts. `value_chain=true` needs the configured input-output model as today: without one the start answers 422 and names it (the old create option `use_sample_io` is dropped).
- Citations are required on every activity only for a document draft (a run whose stored selection has urls or files).
- Accept creates a taxonomy, or with `taxonomy_id` a new draft version of it (name unchanged). The UI then opens Step 1 of that theme. `derivation_method` follows the source kind (`llm_draft`, `industry_anchored`, `news_transcript_mining`, `authority_source`).
- `POST /api/taxonomies` keeps only `manual` and `merged` (save a given theme: copy, compare & merge). The other methods, with or without a `theme`, answer 422 naming the draft route; the request loses `use_sample_io`, `authority_urls`, `universe_path`, `mine_news` and `companies` (regenerate OpenAPI). Existing tests that create drafts through it move to the job; each PR lists them.
- Unchanged: the CLI (`arp taxonomy create` and `author` call the same builder functions), catalog draft and adopt, radar promote.

### 2.3 One Theme Lab flow

The four steps stay. Addresses are the ones `theme-lab-real-data` slice 4 (#794) set: `#/rdLab?theme=<id>&screen=<screen>&step=<n>`; older path links such as `#/rdLab/builder/1` still open. `#/rdLab/new` and `#/rdLab/match...` are unchanged.

| Screen | Holds after this spec | Removed |
|---|---|---|
| Overview | themes, radar candidates; "Promote" opens `#/rdLab/new?candidate=<run>/<theme>` | the one-click promote |
| `#/rdLab/new` | New / Promote candidate / Copy existing. New: name, description (sent as `scope`), sources (URLs, files, or "Search news"), "Find authority sources" (ticked: shows "Theme key" and "Source guidance", disables the other sources), "Anchor to industry list" (= `value_chain`); then the run page (source selection, draft review) | derivation-method select, Setup panel, `#/taxonomy/authority` start form (redirects here; run pages keep their address) |
| Step 1 Define | thesis, include/exclude rules, sources, universe filters and data rules, the **activities editor** (`TaxonomyStepActivities`, moved, without its per-activity descope toggle), "Redraft from sources" (disabled for `viewer`) | funnel, standard-field, custom-KPI and add-on settings |
| Step 2 Graph | the graph page's `ThemeGraphCanvas` with stored edges, node approve; "Release Schema" only if R3 kept it, plus a link to Schema Workbench | `ThemeLabValueChainSvg`, `ThemeLabSchemaPanel` editor |
| Step 3 Companies | unchanged | — |
| Step 4 Results | table, override, attach, "Export CSV" (the run's `export.csv`); the existing `GovernanceControls` sign-off buttons stay; once ratified, a link "Next: Match companies" to `#/rdLab/match` with the theme preselected | cohort, MNPI export, concentration; the override form and export block inside `GovernanceControls` |
| Research | steps 2 and 4 only (both required by `theme-lab-real-data`); `/research`, `/research/1,3,5` open `/research/4` | question picker, execute, memo |
| Glasbox, Review | unchanged | — |
| Portfolios & Export | — (`#/rdLab/portfolio` opens `#/rdLab`) | the whole screen |

**One sign-off.** The workspace field `taxonomy_version` now means the taxonomy's version, not a separate counter. `submit` sets it to the latest version (409 if that version is already ratified); its `company_count` becomes the number of in-scope issuers on Step 3 (today: visible Step 4 rows). `ratify` keeps its four-eyes rules and also ratifies the recorded version, not a later edit, in the router, with the same calls as `POST /api/taxonomies/{id}/ratify` (schema registration included). Order: all workspace checks including `expected_version`, and the open-graph-proposal check (409), then the taxonomy (a no-op if already ratified, keeping the first `ratified_by`), then the workspace and its snapshot. `fork` also creates a new draft taxonomy version, a copy of the ratified one (none if a later draft already exists).

**Button names.** New theme: "Draft theme". Draft review: "Accept draft". Step 1: "Redraft from sources", and the editor's "Save as new version" / "Start version N". Step 4 keeps today's "Submit for review", "Ratify v<N>", "Fork v<N+1> draft" and status line (`… ratified by <user>`).

**Second builder (S3-15).** `TaxonomyStepper`, `PreFilterCascadePanel`, `AuthoritativeSourcesPanel`, `DownstreamHandoffPanel`, `ThemeSetup`, `themeSetup.ts` and their tests are deleted once Step 1 holds the activities editor. `PreFlightCheck` and `GovernanceControls` stay (Theme Lab Steps 3 and 4 use them). `GraphPanel`, which `ThemeDossiers` imports from `TaxonomyStepper`, moves to its own file. `themeFlow.ts` and `ThemeLabList` keep only what `#/rdLab/new` and Match need. `#/taxonomy/theme/<id>` with any step opens Step 1 of that theme (`schema` and `graph` open Step 2). Every link to it (Library, side lists, Themes in progress, Data Hub Definitions) points there.

**Backend deletions.** `domains/rd_lab/downstream.py`, `build_redacted_export`, routes `/export`, `/stewardship-cohort`, `/portfolio-concentration`; the graph `/synthesize` route and module if R3 left them. The theme in the address (S3-17) comes with #794.

## 3. Non-goals

- Match companies (`#/rdLab/match...`), Theme Radar, Dossiers, theme catalog, Taxonomy Library, theme tracking and drivers: unchanged apart from links named above.
- No four-eyes rule on `POST /api/taxonomies/{id}/ratify` or `arp taxonomy ratify`.
- No new extraction, funnel or ranking behaviour; no prompt changes.

## 4. Slices

| # | Slice | Risk | Approx. LOC |
|---|---|---|---|
| 1 | Remove MNPI export, cohort, concentration and the Portfolios screen; Step 4 "Export CSV"; keep stored keys and remove the fields only these used (AC-1 to AC-4) | `risk:high` | −1,100 |
| 2 | Remove the schema settings editor and Research steps 1, 3, 5; Step 2 uses `ThemeGraphCanvas` (AC-5 to AC-7, AC-27) | `risk:normal` | −1,200 |
| 3 | One builder: activities editor in Theme Lab, `ratify`/`fork` act on the taxonomy, delete the second builder and the New theme Setup panel, remove the remaining dropped workspace fields, redirects (AC-8 to AC-12, AC-21 to AC-23, AC-31, AC-32, AC-38, AC-39, AC-43, AC-44) | `risk:high` | −1,300 |
| 4 | Draft job takes all sources and `taxonomy_id` (API and job; CLI unchanged) (AC-16, AC-17, AC-24, AC-25, AC-29, AC-30, AC-36, AC-40, AC-41) | `risk:normal` | +150 |
| 5 | New theme and Redraft use the job; remove the old create branches, the authority start form and the derivation select (AC-13 to AC-15, AC-18 to AC-20, AC-28, AC-33 to AC-35, AC-42) | `risk:normal` | −450 |

Estimates, not measured: about −3,900 production LOC (±500); the Theme Lab workbench plus workspace backend goes from about 8,200 to about 4,800. The review's 2,900 assumes that Research, the sign-off and the Match pages also go (see section 5). Each PR states its measured delta and the tests it deletes with the code.

## 5. Decisions taken (owner approved recommended options on 21 Dec)

1. **Second builder:** removed; Theme Lab stays.
2. **MNPI export, StewardIQ cohort, concentration:** removed.
3. **Research:** the parts no merged spec requires are removed. Steps 2 and 4 stay because `theme-lab-real-data` AC-3, AC-5, AC-32 and AC-42 require them.
4. **Sign-off:** kept as the one theme ratification, because `theme-lab-real-data` says "`theme-lab-unified` AC-11 stays" (submit, then a different approver ratifies).
5. **One draft job;** the theme catalog stays its own page and command (merged specs `theme-catalog`, `theme-catalog-adopt`).
6. **Match companies** stays: merged specs (`research-workbench`, risk mode, revenue share) use it.

**Still open for the owner** (not assumed above):
- Remove the rest of Research (retires real-data AC-5, AC-32, AC-42 and half of AC-3; about −400 more).
- Drop four-eyes sign-off for the plain taxonomy ratification (retires unified AC-11, AC-12, AC-19; about −350 more).

## 6. Superseded rows

- `theme-lab-real-data` AC-39: only the clause "the Setup stepper still lists them" (replaced by AC-12 below). All other rows stay.
- `theme-lab-unified` AC-3 (MNPI part), AC-10, AC-23, AC-24, AC-28 (the `synthesize` clause, if R3 did not already retire it).
- `theme-lab-real-data`: rows R3 already changed (schema release, graph synthesis) stay as R3 left them.
- `workbench-shell` 3.5: the `#/rdLab/portfolio` screen.
- `research-workbench` rows for the taxonomy step pages and the derivation-method choice, `authority-taxonomy-ui` rows for its start form and "Accept" button, and `workbench-shell` AC-21/AC-22 if #794 has not already retired their path-style addresses: the test-writer lists the exact IDs in each slice's holdout PR and retires those hidden tests there.

## Acceptance

Given for all `holdout` and `evaluator` rows: app from `backend/scripts/e2e_stack.sh up` with the demo pack, tokens of `config/users.e2e.json`, `ARP_STANDINS_DIR` set before `up` where a model answers. Theme runs come from `backend/scripts/e2e_theme_lab_seed.py`. Journey rows need a prototype first (factory stage 1b). Holdout tests write their own `model/_ActivityDraftList.json` and `model/_SynthesizedActivityDraftList.json` into `ARP_STANDINS_DIR`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A stored workspace document with `mnpi_doc_ids: ["d1"]`, `research_state: {"a":1}` | `PUT` of the workspace with a changed thesis | 200; the stored document still has both keys with those values | unit |
| AC-2 | Any theme `<id>` | `POST /api/rd-lab/workspaces/<id>/export`, `.../<id>/stewardship-cohort` and `/api/rd-lab/portfolio-concentration` | each answers 404 | holdout |
| AC-3 | — | Open `#/rdLab/portfolio` | address becomes `#/rdLab` (Overview); no element reads `Portfolios & Export` | holdout |
| AC-4 | A theme whose latest completed run has 3 matches | Click "Export CSV" on Step 4 | the downloaded file is the body of `GET /api/runs/{run_id}/export.csv` | holdout |
| AC-5 | A theme with a stored graph of 4 nodes and 0 edges | Step 2 opens | 4 nodes and 0 edges are drawn | holdout |
| AC-6 | A theme | Step 1 and Step 2 are opened | no settings editor for funnel parameters, standard fields, custom KPIs or add-on presets is shown on either | evaluator |
| AC-7 | A theme | Open `#/rdLab?theme=<id>&screen=research&step=3` | the address reads `step=4` and the Research step 4 heading shows | holdout |
| AC-8 | A draft theme | Open `#/taxonomy/theme/<id>/ratify` | address becomes `#/rdLab?theme=<id>&screen=builder&step=1`; the theme's activities are listed | holdout |
| AC-9 | Journey: draft theme with a saved universe of ≥1 in-scope company and 0 open graph proposals | `analyst1` edits an activity name to `X` on Step 1, clicks "Save as new version", clicks "Submit for review" on Step 4; `approver1` clicks "Ratify v<N>" and reloads | the Step 4 status line contains `ratified by approver1`; `GET /api/taxonomies/{id}` has `status: "ratified"` and an activity `X`; `GET .../versions/{v}/schema` is 200 | holdout |
| AC-10 | A workspace submitted by `approver1` | `approver1` calls `ratify` | 403; workspace stays `in_review` and the taxonomy stays `draft` | holdout |
| AC-11 | A submitted theme with 1 open graph proposal | `approver1` calls `ratify` | 409; workspace stays `in_review` and the taxonomy stays `draft` | holdout |
| AC-12 | A workspace with 2 data rules and 3 inclusion rules | `analyst1` saves in Theme Lab and reloads | Step 1 lists the 2 data rules and 3 inclusion rules, and `GET` of the workspace returns the same | holdout |
| AC-13 | Journey: stand-in `model/_ActivityDraftList.json` with 4 activities | On `#/rdLab/new` enter name `Grid`, no sources, "Find authority sources" off, click "Draft theme", then "Accept draft", reload | the hash is `#/rdLab?theme=<new id>&screen=builder&step=1`; Step 1 lists those 4 names; the taxonomy's `derivation_method` is `llm_draft` | holdout |
| AC-14 | Journey: same stand-in; a theme at v1 with no authority sources and no other theme of its name | Click "Redraft from sources" on Step 1, click "Accept draft" (stand-in `model/_ActivityDraftList.json`), reload | the theme selector reads `<name> (v2)` and lists no second theme of that name; `GET .../versions` shows v1 unchanged and v2 `draft` with the stand-in's 4 activities | holdout |
| AC-15 | A theme with thesis `T` and exclusion rule `nuclear` | "Redraft from sources" is clicked | the run's stored `scope` is `T` and its `guidance` contains `nuclear` (`GET /api/authority-taxonomy/runs/{id}`) | holdout |
| AC-16 | — | `POST /api/authority-taxonomy/runs` with `sources` holding both `urls` and `news: true` | 422; no run is created | holdout |
| AC-17 | A document draft with one activity without a citation | `PUT .../draft` | 422 naming that activity | unit |
| AC-18 | — | `POST /api/taxonomies` with `derivation_method: "llm_draft"` | 422, detail contains `/api/authority-taxonomy/runs`; no taxonomy is created | holdout |
| AC-19 | `#/rdLab` with a radar candidate | Click "Promote" | path is `#/rdLab/new` with decoded `candidate=<run>/<theme>`; no promote request is sent | holdout |
| AC-20 | — | Open `#/taxonomy/authority` | hash becomes `#/rdLab/new` | holdout |
| AC-27 | A theme | Open `#/rdLab/research/4` | no button "Execute Research Plan ($0)" and no button "Save Memo" exists | holdout |
| AC-28 | Journey: an uploaded `.txt` source; `ARP_STANDINS_DIR` holds the answers of the document-draft models (`backend/tests/fixtures/authority_taxonomy_ui/standins`) | On `#/rdLab/new` enter a name, add the file, click "Draft theme", then "Accept draft", reload | Step 1 lists the drafted activities, each with its source quote; `derivation_method` is `authority_source` | holdout |
| AC-29 | Start request with `sources: {news: true}`; news search and model replaced by stand-ins | the job finishes and is accepted | the taxonomy's `derivation_method` is `news_transcript_mining` | unit |
| AC-30 | No sources, `value_chain: true` | the job finishes and is accepted | the taxonomy's `derivation_method` is `industry_anchored` and its activities keep their `core_sectors` | unit |
| AC-31 | A draft theme in the Taxonomy Library | Click its name | the address is `#/rdLab?theme=<id>&screen=builder&step=1` | holdout |
| AC-32 | A ratified workspace | `analyst1` clicks "Fork v<N+1> draft" on Step 4 and reloads | the workspace reads `lifecycle_state: "draft"`; the latest taxonomy version is N+1, `draft`, with the same activities; version N is still `ratified` | holdout |
| AC-21 | TW6: any sequence of save, override, submit, ratify, fork | — | a ratified workspace's content never changes until a fork | unit |
| AC-22 | TW7: same | — | `override_log` only grows; no entry changes | unit |
| AC-23 | TW8: same | — | whenever a workspace is ratified by this flow, `ratified_by != submitted_by`, its snapshot exists and holds this ratification, and the version recorded at submit is `ratified`, also when a later version was saved between submit and ratify | unit |
| AC-24 | AD1 (new model `tests/state_models/test_authority_run.py`): any sequence of start, select, accept, cancel on a draft run | — | an `accepted` or `cancelled` run never changes stage | unit |
| AC-25 | AD2: same | — | one run creates at most one taxonomy version | unit |
| AC-33 | Journey: stand-in `search.json` with 2 news results and `model/_SynthesizedActivityDraftList.json` with 3 activities | On `#/rdLab/new` enter a name, tick "Search news", click "Draft theme", then "Accept draft", reload | Step 1 lists those 3 names; `derivation_method` is `news_transcript_mining` | holdout |
| AC-34 | Journey: stand-ins of `backend/tests/fixtures/authority_taxonomy_ui/standins` | On `#/rdLab/new` enter a name, tick "Find authority sources", click "Draft theme", select a listed source, start extraction, click "Accept draft", reload | Step 1 of the new theme lists the drafted activities; `derivation_method` is `authority_source` | holdout |
| AC-35 | — | Open `#/rdLab/new`, "New" | there is no "Derivation method" control and no "Setup" tab | holdout |
| AC-36 | A stored run state written before this spec (no new fields), at `awaiting_review` | `GET` of the run, then accept | 200, then 201 | unit |
| AC-37 | — | `POST /api/authority-taxonomy/runs` with `find_sources: true` and `sources: {"urls": ["https://example.org/a"]}` | 422; no run is created | holdout |
| AC-38 | A theme whose latest taxonomy version is `ratified` and whose workspace is `draft` | `analyst1` calls `submit` with `company_count: 1` | 409; workspace stays `draft` | holdout |
| AC-39 | A ratified workspace | Step 4 opens and "Next: Match companies" is clicked | `#/rdLab/match` opens with that theme selected | holdout |
| AC-40 | No sources; the model stand-in returns an error | the job finishes | the run's stage is `failed` and `error` contains that error | unit |
| AC-41 | No sources, `scope: "T"`, `guidance: "Exclude: nuclear"` | the job finishes and is accepted | the model prompt contains `T` and `Exclude: nuclear`; the taxonomy's description is `T` | unit |
| AC-42 | A theme with 1 selected authority source with a URL (stand-in fetch and document models) | "Redraft from sources" is clicked | the run's stored `selection.urls` is exactly that URL | holdout |
| AC-43 | A theme with 2 activities | Step 1 opens | both activities are listed with editable name, a "Save as new version" button exists, and no descope control exists | evaluator |
| AC-44 | An in-review workspace whose `expected_version` in the request is stale | `approver1` calls `ratify` | 409; the taxonomy stays `draft` | unit |
| AC-26 | **Must not change:** `theme-lab-real-data` rows other than the AC-39 clause, as they read on `main` after #794 and R3; `workbench-shell` AC-23 to AC-32 and AC-38 (AC-21/22 as #794 left them); `#/rdLab/match`; `#/taxonomy` library, catalog, compare (including "merged" save); `POST /api/taxonomies` with `manual`; `arp taxonomy create`, `theme-catalog draft` and `adopt` | Full CI and holdout run | all pass; `arch_guard.py --strict` passes with the allowlist empty | unit |

Must not change: AC-26, and TW1 to TW5 in `backend/tests/state_models/test_theme_workspace.py` (the removed fields leave its generator; the rules stay).

## 7. Risks

- Slice 3 moves the only sign-off UI and couples it to taxonomy ratification: the two writes are not one transaction. Ratify the taxonomy first and the workspace second, so a failure leaves a ratified taxonomy with an `in_review` workspace that a second click completes (AC-23 covers it; ratifying an already ratified version must be a no-op).
- Themes ratified before this spec through only one of the two routes stay as they are; no backfill.
- Holdout tests may call removed routes or pages; retire them in the same slice.
- The "Release Schema" button's final form depends on R3 (S3-05).

Wiki: `openwiki/` needs an update after slices 3 and 5 (regenerated weekly, not by hand).

## Spec-critic (fresh pass, 22 Dec)

21 findings, all fixed above. Row IDs AC-1 to AC-32 unchanged; AC-33 to AC-44 added.

| # | Flagged | Fix |
|---|---|---|
| 1 | §2.3 deleted `PreFlightCheck` and `GovernanceControls`, which Theme Lab Steps 3 and 4 use | kept; only the override form and export block leave `GovernanceControls` |
| 2 | `GraphPanel` in `TaxonomyStepper` is used by Dossiers | moves to its own file |
| 3 | Addresses `#/rdLab/builder/1?theme=` contradicted #794 and real-data AC-31 | query format everywhere |
| 4 | Workspace `taxonomy_version` is a separate fork counter; after a fork nothing could be submitted; old snapshot keys could collide | one meaning, fork creates a draft version, new snapshot key |
| 5 | Edit between submit and ratify, stale `expected_version`: undefined | recorded version is ratified (AC-23); AC-44 |
| 6 | AC-21 depended on an unstated R3 fix | dependency stated |
| 7 | Button names "Ratify", "Fork new version" differed from the existing UI | existing labels kept (AC-9, AC-32) |
| 8 | AC-32 "snapshot unchanged" not observable | observable fields; snapshot stays in AC-23 |
| 9 | No-source and news drafts would ignore thesis rules; document extraction never reads `guidance` | one input-text rule (AC-41) |
| 10 | Redraft: rule format, which authority sources, unsaved edits, empty thesis open | defined (AC-42) |
| 11 | Start request: invalid combinations, defaults, unknown `taxonomy_id`, missing input-output model, `theme_key` open | defined (AC-37) |
| 12 | A failed no-source draft would land on `awaiting_sources` | ends `failed` (AC-40) |
| 13 | New screen dropped "Theme key" and "Source guidance" | shown with "Find authority sources" |
| 14 | No journey rows for the news and find-sources paths | AC-33, AC-34 |
| 15 | Goals without a row: derivation select and Setup gone, activities editor, Match link, old run states, submit on a ratified version | AC-35, AC-43, AC-39, AC-36, AC-38 |
| 16 | Removing descope and the "Next: Match companies" link was silent | descope removal stated; link moves to Step 4 |
| 17 | `POST /api/taxonomies` request fields, `llm_draft` with a given theme, affected tests open | stated |
| 18 | Snapshot/MNPI fields and the `PUT` server-kept list open | stated |
| 19 | Slices did not say which rows they deliver; slice 3 removes the Setup panel's code before slice 5 | rows per slice; panel removal in slice 3 |
| 20 | Superseded rows missed unified AC-28 and workbench-shell AC-21/22; AC-26 claimed them unchanged | listed |
| 21 | AC-9, AC-13, AC-14 stand-in and click details missing | named |

Not checked by running anything: a read of spec and code (`main` 32f6259, #794 diff).
