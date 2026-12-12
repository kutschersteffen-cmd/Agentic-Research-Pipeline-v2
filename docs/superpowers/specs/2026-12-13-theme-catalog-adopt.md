# Theme catalog adopt: load reviewed theme definitions from files and track them

Status: Approved by the owner's overnight delegation (2026-12-13 00:01 Berlin, "i follow your recommendations"), after spec-critic findings were resolved
Slug: `theme-catalog-adopt`
Risk: `risk:normal` (no new table, no Alembic revision; taxonomies and the catalog already live in Postgres).
Size: S, one slice.
Basis: spec `theme-tracking` (decision 1: a theme is tracked only through a ratified taxonomy version) and the 20
start-set definitions in `kutschersteffen-cmd/arp-demo-data`, folder `theme-definitions/start-set/` (PR "Start set:
20 theme definitions"). Plan: https://claude.ai/artifact/8UTtteqmoCg2SZEdz5DRfw.

## Why

Theme tracking measures only catalog candidates whose taxonomy has a ratified version. Today a reviewed definition can
reach that state only through a model draft (`arp theme-catalog draft`), then a hand edit, a graph start, a ratify and
`track`, five steps with three different commands, and the first one needs a model. The corporate workspace gets data
only by `git clone`, so the reviewed definitions travel as JSON files and need one command that turns a folder of them
into tracked themes, the same way on every install, and that can run again after a definition changes.

## What the user can do afterwards

`arp theme-catalog adopt <folder> --by <name>` reads every `*.json` file in the folder (each one a `ThemeDefinition`,
the format `arp taxonomy new-version --theme` reads), in file-name order, and for each file:

1. checks it (Decision 1); a file that fails is skipped and writes nothing;
2. finds the catalog candidate whose name matches the definition's `name` (the name rule of `arp theme-catalog
   import`, `normalise` in `theme_catalog.py`; a merged candidate hands the definition to its `merged_into`, as `import` does), or adds one; either way the
   candidate gets the source `arp-theme-definition` with url `<file name>` (once);
3. picks the version (Decision 2): no taxonomy yet -> `TaxonomyStore.create(<definition name>, theme, manual,
   "adopted from <file name>")`, v1; else a new version of the candidate's taxonomy with method `manual` and the same
   notes; else (same theme) no new version;
4. starts the new version's theme graph (`init_graph(version, <name>)`);
5. ratifies the version by `<name>` and registers its schema, as `arp taxonomy ratify` does (a failed registration
   prints `Could not register the schema: <error>` on stderr and the line still reads `adopted`), when
   `open_proposal_count` is 0;
6. links the candidate to the taxonomy (`import_rows` with a row carrying `taxonomy_id`; a candidate that is already
   `drafted` keeps its taxonomy, which step 3 used) and tracks it (`track_candidate`) when a ratified version exists.

It prints one line per file and a summary. Running it again with unchanged files writes nothing, except re-marking an untracked candidate as tracked.

## Decisions taken (defaults)

1. **Only approved definitions.** A file is skipped, with nothing written for it, when it cannot be read, is not a
   valid `ThemeDefinition`, or has an activity with `human_approved: false` (the first such activity in file order is
   named). Approved activities already need a source quote and a 15-word in-scope text (schema validator). Every
   activity must also carry an `activity_id`; one without is skipped as `activity '<name>' has no activity_id`, because
   a generated id would make every run look like a change. After the other files are done the command exits 1.
2. **Which version.** "Same theme" compares the file's `ThemeDefinition` with a stored version's theme, both dumped to
   JSON without `theme_id` and `created_at` (activity ids are compared). If the latest *ratified* version holds the
   same theme: no new version (line `unchanged`). Else, if the latest version is a *draft* holding the same theme: that
   draft is reused, with no new version; `init_graph` is called and `GraphExists` is ignored; step 5 is tried again.
   Else a new version. Every version adopt writes has method `manual`.
3. **Open proposals block ratifying, not the run.** A new version copies the earlier version's graph, open proposals
   included. Then the version stays a draft, the candidate is linked but not tracked, the line says how many
   proposals are open, and the exit code stays 0: the owner decides them in the Review queue and runs adopt again.
4. **One file's failure does not stop the others.**
5. **No API, no UI.** The command is the only entry point; the catalog page already shows tracked themes.

## Output lines

- `adopted <candidate_id> -> <taxonomy_id> v<n> (<k> activities, tracked)`
- `unchanged <candidate_id> -> <taxonomy_id> v<n> (tracked)`
- `left draft <candidate_id> -> <taxonomy_id> v<n>: <m> graph proposals open`
- `skipped <file name>: <reason>`, reason one of `cannot read: <error>` (OSError, UnicodeDecodeError),
  `not a theme definition: <loc>: <msg>` (first pydantic error, `loc` joined by `.`, for example `name: Field
  required`; invalid JSON, whose error has an empty `loc`, gives `__root__`), `activity '<name>' is not approved`, `activity '<name>' has no
  activity_id`
- last line: `adopt: <a> adopted, <u> unchanged, <d> left draft, <s> skipped of <f> files`

A folder that does not exist or holds no `*.json` file: `no theme definitions in <folder>` on stderr, exit 1, nothing
written.

## Slices

One slice: `arp/domains/rd_lab/theme_catalog_adopt.py` (the steps above, built from `TaxonomyStore`, `init_graph`,
`open_proposal_count`, `import_rows`, `track_candidate` and the ratify path of `arp/cli/taxonomy.py`), exported in
`arp.domains.rd_lab.public`, and the `adopt` command in `arp/cli/theme_catalog.py`. Tests in
`backend/tests/test_theme_catalog_adopt_pg.py` against real Postgres.

The flow was tried by hand on 2026-12-13 with the existing functions: on a fresh database with `import --seed`, the 20
start-set files gave 20 ratified v1 taxonomies with no open proposal, linked to the 20 seed candidates and tracked.

## Acceptance

Fixture F: a fresh database (created and migrated by the holdout, `arp db upgrade`), nothing imported; folder D with
`01_a.json` and `02_b.json`, `ThemeDefinition`s named "Alpha theme" and "Beta theme", each with two activities with
fixed `activity_id`s, `human_approved: true`, a source quote, an in-scope text of at least 15 words, at least two seed
keywords per activity, all distinct ignoring case across both files, and `kpis: []`. Fixture S: the 20 files of `arp-demo-data/theme-definitions/start-set/` at the commit that
adds them, vendored into the holdout folder.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | F | `arp theme-catalog adopt D --by owner` | exit 0; stdout line 1 matches `adopted tc_\w+ -> tax_\w+ v1 \(2 activities, tracked\)` (Alpha theme), line 2 the same for Beta theme, line 3 `adopt: 2 adopted, 0 unchanged, 0 left draft, 0 skipped of 2 files` | holdout |
| AC-2 | AC-1 done | `arp theme-catalog list` | two lines ending `-> <tid> [tracked]` with status `drafted`, names Alpha theme and Beta theme, each `(1 sources)`; last line `2 candidates` | holdout |
| AC-2b | AC-1 done; defaults `theme_tracking_query_terms_per_activity=2`, `theme_tracking_max_query_terms=40` | `arp theme-tracking terms` | Alpha theme's activities' first two seed keywords in activity order, then Beta theme's, then `8 terms` | holdout |
| AC-3 | AC-1 done | `arp taxonomy show <Alpha tid>` | printed JSON has `name` `"Alpha theme"`, `status` `"ratified"`, `ratified_by` `"owner"`, `derivation_method` `"manual"`, `version` `1` | holdout |
| AC-4 | AC-1 done | GET `/api/taxonomies/<Alpha tid>/versions/1/schema` | 200; `fields` has 32 entries, 16 with `field_id` starting `<tid>_<activity_id>_` for each activity | holdout |
| AC-5 | AC-1 done | GET `/api/theme-graph/<Alpha tid>/1` and GET `/api/theme-graph/<Alpha tid>/1/queue` | nodes: 1 `Theme` and 2 `BusinessActivity`, all `approved`; edges: 2 `INCLUDES_ACTIVITY`, `approved`; queue empty | holdout |
| AC-6 | AC-1 done | the same command again | exit 0; lines `unchanged <cid> -> <tid> v1 (tracked)` for both; summary `adopt: 0 adopted, 2 unchanged, 0 left draft, 0 skipped of 2 files`; `arp taxonomy show` still version 1 for both | holdout |
| AC-6b | AC-1 done, then `arp theme-catalog untrack <Alpha cid>` | adopt D | Alpha line `unchanged <cid> -> <tid> v1 (tracked)`; `list` shows `[tracked]` for it again | holdout |
| AC-7 | AC-1 done; one seed keyword added to an activity in `01_a.json` | adopt D | Alpha line `adopted <same cid> -> <same tid> v2 (2 activities, tracked)`; `taxonomy show` v2: `status` `ratified`, `derivation_method` `manual`, `based_on_version` `1`; Beta line `unchanged` | holdout |
| AC-8 | F plus `arp theme-catalog import <csv>` with one row "Alpha theme" | adopt D | Alpha line names that candidate's id; `list` shows 2 candidates, Alpha theme `(2 sources)` | holdout |
| AC-9 | F; taxonomy T created through POST `/api/taxonomies` (name `Alpha theme`, method `manual`, the theme of `01_a.json` with the same activity ids but `human_approved: false`), POST `/api/theme-graph/T/1/init`, then `arp theme-catalog import --from-taxonomies` | adopt D | Alpha line `left draft <cid> -> T v2: 4 graph proposals open` (v1's two activity nodes and their two edges, copied as proposed); T v2 `status` `draft`; `list` shows Alpha theme without `[tracked]`; Beta theme adopted; exit 0 | holdout |
| AC-9b | AC-9 done | adopt D again | Alpha line identical to AC-9's; `taxonomy show T` latest version still 2; exit 0 | holdout |
| AC-10 | F with the second activity of `02_b.json` set to `human_approved: false` | adopt D | line `skipped 02_b.json: activity '<its name>' is not approved`; Alpha theme adopted; summary `adopt: 1 adopted, 0 unchanged, 0 left draft, 1 skipped of 2 files`; exit 1; `list` has no Beta theme candidate; `taxonomy list` has no Beta theme | holdout |
| AC-11 | F plus `03_c.json` holding `{}` | adopt D | line `skipped 03_c.json: not a theme definition: name: Field required`; summary `adopt: 2 adopted, 0 unchanged, 0 left draft, 1 skipped of 3 files`; exit 1 | holdout |
| AC-11c | F plus `04_d.json` holding `{` | adopt D | a line starting `skipped 04_d.json: not a theme definition: __root__: `; exit 1 | holdout |
| AC-11b | F with `activity_id` removed from one activity of `02_b.json` | adopt D | line `skipped 02_b.json: activity '<its name>' has no activity_id`; exit 1 | holdout |
| AC-12 | an empty folder E; a path that does not exist | adopt E; adopt the path | each: stderr `no theme definitions in <folder argument as given>`, exit 1, `list` prints `0 candidates` | holdout |
| AC-13 | F | adopt D without `--by` | exit 2 (missing option), `list` prints `0 candidates` | unit |
| AC-14 | fresh database, `arp theme-catalog import --seed` done, fixture S | adopt S `--by owner` | exit 0; last line `adopt: 20 adopted, 0 unchanged, 0 left draft, 0 skipped of 20 files`; `list` last line `193 candidates`; 20 lines with `[tracked]` | holdout |

AC-9's count was measured on 2026-12-13 with the existing functions: a 3-activity theme drafted unapproved, then
versioned approved, leaves 6 open proposals on v2 (a node and an edge per activity).

Must not change:

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-15 | a drafted candidate whose taxonomy has a ratified v1 with 3 activities | `arp theme-catalog track <cid>` | `tracking <cid> with <tid> v1 (3 activities)`, exit 0 | holdout |
| AC-16 | fresh database | `arp theme-catalog import --seed` twice | `imported 193 rows: 193 new, 0 added to existing`, then `imported 193 rows: 0 new, 193 added to existing`, exit 0 both | holdout |
