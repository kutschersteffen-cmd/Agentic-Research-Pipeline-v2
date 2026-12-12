# Theme catalog adopt: load reviewed theme definitions from files and track them; one radar query per tracked theme

Status: Approved by the owner's overnight delegation (2026-12-13 00:01 Berlin, "i follow your recommendations"), after spec-critic findings were resolved; slice 2 (one radar query per theme) added the same night: the recommended option of the query-budget card, taken under that delegation
Slug: `theme-catalog-adopt`
Risk: `risk:normal` (no new table, no Alembic revision; taxonomies and the catalog already live in Postgres).
Size: S, two slices.
Basis: spec `theme-tracking` (decision 1: a theme is tracked only through a ratified taxonomy version) and the 20
start-set definitions in `kutschersteffen-cmd/arp-demo-data`, folder `theme-definitions/start-set/` (PR "Start set:
20 theme definitions"). Plan: https://claude.ai/artifact/8UTtteqmoCg2SZEdz5DRfw.

## Why

Theme tracking measures only catalog candidates whose taxonomy has a ratified version. Today a reviewed definition can
reach that state only through a model draft (`arp theme-catalog draft`), then a hand edit, a graph start, a ratify and
`track`, five steps with three different commands, and the first one needs a model. The corporate workspace gets data
only by `git clone`, so the reviewed definitions travel as JSON files and need one command that turns a folder of them
into tracked themes, the same way on every install, and that can run again after a definition changes. Slice 2 makes
the radar search every tracked theme with one OR query per theme, because today's 40-term cap reaches only six of
the 20 start-set themes.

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

## Slice 2: one radar query per tracked theme

Today the radar adds at most `theme_tracking_max_query_terms` (40) single terms, two per activity, themes in catalog
order (normalised name). The 20 start-set themes have 126 such terms, so only the first six themes alphabetically get
searched on EDGAR and GDELT; the other 14 are measured only on texts that arrive anyway. One request per term also costs
40 GDELT requests per scan, and GDELT throttles the cloud egress to about one request per five seconds or worse.
Slice 2 sends one OR query per tracked theme instead: every tracked theme is searched, with fewer requests.

1. **Groups instead of terms.** `query_terms(settings)` in `arp/domains/rd_lab/theme_tracking.py` becomes
   `query_groups(settings) -> list[list[str]]` (public name `tracked_query_groups`), one group per tracked theme in
   catalog order. Groups are built one after the other: a theme's group is the first
   `theme_tracking_query_terms_per_activity` seed keywords of each activity, in activity order, minus every term that is in an
   earlier group after that group's cut, or already in this group (ignoring case; a term cut from an earlier group
   may appear in a later one), then cut to its first
   `theme_tracking_max_terms_per_query` terms. An empty group is dropped; then the first `theme_tracking_max_queries`
   groups are kept. `per_activity <= 0` or no DSN gives `[]`, as today.
2. **Settings.** `theme_tracking_max_query_terms` is removed. New: `theme_tracking_max_queries` (default 40, cap on
   the number of groups) and `theme_tracking_max_terms_per_query` (default 8, the largest start-set group). Both
   `ge=0`; 0 gives no groups.
3. **Hook.** The names `QueryTermsProvider`, `register_query_terms_provider` and `get_query_terms_provider` stay;
   the provider returns `list[list[str]]`, and so does `scheduler._tracked_terms`. `wire()` registers
   `rd_lab.tracked_query_groups`; `tracked_query_terms` leaves `arp.domains.rd_lab.public` and its `__all__`. `default_sources` passes `query_terms=[*<defaults>, *groups]` when there is at least
   one group, else None, and still falls back to the defaults on a provider error.
4. **Sources.** `EdgarFullTextSearchSource` and `GdeltSource` take `query_terms: list[str | list[str]] | None`. A
   `str` entry is sent exactly as today. A `list` entry is one request:
   - GDELT: terms shorter than 3 characters are dropped (GDELT rejects them); each remaining term that contains a space
     or a hyphen is put in double quotes, the others stay bare; a group with one remaining term sends that term,
     quoted by the same rule; two or more are sent as `(<t1> OR <t2> ...)`; an empty group sends no request.
   - EDGAR: each term in double quotes, joined with ` OR ` (EDGAR full-text search's OR operator), no parentheses; an
     empty group sends no request. For a list entry, the fallback text of a hit without highlight is
     `Matched a tracked-theme search in a <form> filing by <names>.` and names no term, so it cannot match an activity.
   - The per-request caps stay (GDELT `emerging_themes_gdelt_max_records`, 75; EDGAR the first result page), so a
     theme's query returns at most that many texts. Accepted: coverage of every tracked theme over depth per term.
5. **CLI.** `arp theme-tracking terms` prints one line per group, its terms joined with ` OR ` (unquoted), then
   `queries: <groups>, terms: <total terms>`.

Matching is unchanged: a text counts for an activity only by `activity_match` on its own text, so a wider query can add
texts but never adds a mention by itself. The theme-tracking spec's rows AC-23, AC-24, AC-25 and AC-50 (term lines, `<n>
terms`, the flat term list, the 40-term cap) are superseded by AC-17..AC-21, AC-25 and AC-28 below; the test-writer retires them, and the builder updates
the unit tests of `test_theme_tracking_pg.py` that assert the flat term list or `tracked_query_terms` (listed in
the PR).

Measured on 2026-12-13: the 20 start-set files give 20 groups and 126 terms (6 to 8 per group, none shorter than 3
characters), so 20 extra requests per source per scan instead of 40. GDELT's documented limit is that OR blocks need
parentheses and cannot be nested; an OR of five terms per query worked in the news-vs-ETF study (arp-lab PR #16), and on 2026-12-13 an
8-term OR query (the electrolyser and fuel-cell groups' terms, quoted by the rule above) returned articles from the live
GDELT DOC API in `artlist` mode.

## Slices

| Slice | Scope | Rows | Risk |
|---|---|---|---|
| 1 | `adopt` command | AC-1..AC-16 | normal |
| 2 | one radar query per theme | AC-17..AC-34 | normal |

Slice 2 starts after slice 1 is merged: its holdout rows use `adopt`.

Slice 1: `arp/domains/rd_lab/theme_catalog_adopt.py` (the steps above, built from `TaxonomyStore`, `init_graph`,
`open_proposal_count`, `import_rows`, `track_candidate` and the ratify path of `arp/cli/taxonomy.py`), exported in
`arp.domains.rd_lab.public`, and the `adopt` command in `arp/cli/theme_catalog.py`. Tests in
`backend/tests/test_theme_catalog_adopt_pg.py` against real Postgres. Slice 2: the files named in its section plus `arp/runtime/container.py` (`wire()`), tests
in `backend/tests/test_theme_tracking_pg.py` and `backend/tests/test_signal_fetchers.py`.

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
| AC-17 | AC-1 done; defaults | `arp theme-tracking terms` | 3 lines: Alpha theme's four terms (first two seed keywords of each activity, in activity order) joined with ` OR `; the same for Beta theme; `queries: 2, terms: 8`; exit 0 | holdout |
| AC-18 | as AC-17 with `ARP_THEME_TRACKING_QUERY_TERMS_PER_ACTIVITY=1` | `terms` | Alpha line = each activity's first seed keyword joined with ` OR `, then Beta's, then `queries: 2, terms: 4` | holdout |
| AC-19 | as AC-17 with `ARP_THEME_TRACKING_MAX_TERMS_PER_QUERY=3` | `terms` | each theme line holds the first 3 terms of its AC-17 line; last line `queries: 2, terms: 6` | holdout |
| AC-20 | as AC-17 with `ARP_THEME_TRACKING_MAX_QUERIES=1` | `terms` | only Alpha theme's AC-17 line, then `queries: 1, terms: 4` | holdout |
| AC-21 | AC-14 done; defaults | `terms` | 20 theme lines, then `queries: 20, terms: 126` | holdout |
| AC-22 | `GdeltSource(query_terms=["t1", ["electrolyser", "green hydrogen plant", "catalyst-coated membrane", "power-to-x", "AI"]])`, mock transport | `fetch` | exactly 2 requests, `query` params `t1` and `(electrolyser OR "green hydrogen plant" OR "catalyst-coated membrane" OR "power-to-x")` | unit |
| AC-23 | `GdeltSource(query_terms=[["AI", "EV"]])`, mock transport | `fetch` | no request; `failed_requests` 0; result `[]` | unit |
| AC-24 | `EdgarFullTextSearchSource(UA, query_terms=["t1", ["electrolyser", "green hydrogen plant"]])`, mock transport | `fetch` | exactly 2 requests, `q` params `"t1"` and `"electrolyser" OR "green hydrogen plant"` | unit |
| AC-25 | AC-1's two tracked themes | `default_sources(settings)` | EDGAR's and GDELT's query terms = their `_DEFAULT_QUERY_TERMS` followed by the two AC-17 groups as lists | unit |
| AC-28 | F, nothing adopted | `arp theme-tracking terms` | the only line is `queries: 0, terms: 0`; exit 0 | holdout |
| AC-29 | `EdgarFullTextSearchSource(UA, query_terms=[["electrolyser", "green hydrogen plant"]])`, mock hit without `highlight` | `fetch` | one mention whose `text` contains neither `electrolyser` nor `green hydrogen plant` | unit |
| AC-30 | two tracked themes, A (one activity, seed keywords `Alpha one`, `Alpha two`) first in catalog order and B (one activity, `ALPHA ONE`, `alpha two`) | `arp theme-tracking terms` | lines `Alpha one OR Alpha two`, `queries: 1, terms: 2` | unit |
| AC-31 | `GdeltSource(query_terms=[["green hydrogen plant", "AI"]])`, mock transport | `fetch` | exactly 1 request, `query` param `"green hydrogen plant"` | unit |
| AC-32 | `EdgarFullTextSearchSource(UA, query_terms=[[]])`, mock transport | `fetch` | no request; `failed_requests` 0; result `[]` | unit |
| AC-33 | as AC-17, with each of `ARP_THEME_TRACKING_MAX_QUERIES=0`, `ARP_THEME_TRACKING_MAX_TERMS_PER_QUERY=0`, `ARP_THEME_TRACKING_QUERY_TERMS_PER_ACTIVITY=0` in turn | `terms` | the only line is `queries: 0, terms: 0`; exit 0 | holdout |
| AC-34 | two tracked themes, A (one activity, `x1`, `x2`, `x3`) first and B (one activity, `x3`, `y1`); `theme_tracking_query_terms_per_activity=3`, `theme_tracking_max_terms_per_query=2` | `arp theme-tracking terms` | lines `x1 OR x2`, `x3 OR y1`, `queries: 2, terms: 4` | unit |

AC-9's count was measured on 2026-12-13 with the existing functions: a 3-activity theme drafted unapproved, then
versioned approved, leaves 6 open proposals on v2 (a node and an edge per activity).

Must not change:

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-15 | a drafted candidate whose taxonomy has a ratified v1 with 3 activities | `arp theme-catalog track <cid>` | `tracking <cid> with <tid> v1 (3 activities)`, exit 0 | holdout |
| AC-16 | fresh database | `arp theme-catalog import --seed` twice | `imported 193 rows: 193 new, 0 added to existing`, then `imported 193 rows: 0 new, 193 added to existing`, exit 0 both | holdout |
| AC-26 | no tracked theme | `default_sources(settings)` | both sources' query terms equal their `_DEFAULT_QUERY_TERMS` | unit |
| AC-27 | the query provider patched to raise | `default_sources(settings)` | both sources' query terms equal their `_DEFAULT_QUERY_TERMS`; no exception | unit |
