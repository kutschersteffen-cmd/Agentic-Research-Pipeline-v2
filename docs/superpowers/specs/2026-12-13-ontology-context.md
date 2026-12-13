# Ontology context: company exposure on theme nodes, theme nodes on official codes

Status: Approved 2026-12-13 (self-approved after 8 spec-critic rounds, 50 findings fixed, under the owner's standing rule and the owner's message of 2026-12-13 00:01 Berlin: "i follow your recommendations ... implement everything we discussed and merge when all checks are green")
Slug: `ontology-context`
Risk: slices 1 and 2 `risk:high` (one new table and one Alembic revision each); slices 3 and 4 `risk:normal`
Size: `L`, four slices, one PR each. Each slice PR says `Spec: ontology-context` and has a line `Rows: AC-1,AC-2,…`
(a comma list, not a range) listing the rows of its slice (Slice column). A row of a later slice is skipped until that
slice is on `main`.

## Summary

ARP has a theme knowledge graph (Theme, SubTheme, BusinessActivity, ProductTechnology, InputMaterial, Application,
17 edge kinds, four-eyes review) and an official classification backbone (NACE 2.1, CPA 2.1, HS 2022, CN 2026,
EXIOBASE 3, spec `classification-backbone`). The two are not connected, and companies are not connected to either at
node level:

- A theme run stores, per company and taxonomy activity, a verdict and a revenue share, but only inside the run's
  results and as the observation `theme:<activity_id>`, which does not say which taxonomy or version the activity
  belongs to. The ontology says `EXPOSED_TO_THEME` goes from Company to Taxonomy (`arp/platform/semantic/ontology.py`).
- A graph node carries `industry_codes` copied from the taxonomy as free text (`{"scheme": "NACE", "code": "C27.11"}`).
  Nothing checks them against the backbone, and products and materials have no HS or CPA code at all. The backbone
  module's own docstring leaves "who attaches themes, bills of materials and companies to these codes" to later work.
- An agent that wants the context of a company or a node has to combine `query_themes`, `query_theme_graph`,
  `query_facts` and the backbone itself, and none of them returns node-level exposure.

This spec adds the two missing bridges and one read that uses them:

1. **Slice 1, node exposures.** A table `company_theme_exposures`: one row per company, theme run and graph node, with
   verdict, share (point or low–high range), basis and run. It is filled from finished theme runs, automatically and by
   a backfill command. The ontology gains `EXPOSED_TO_NODE` (Company → BusinessActivity). The Company Ledger's
   Activities tab returns the exposures.
2. **Slice 2, node codes.** A table `theme_node_codes`: a graph node linked to a backbone code with a match kind and a
   four-eyes review. A seed command proposes the codes the nodes already carry; analysts propose and review more by API;
   the CLI seeds and lists.
3. **Slice 3, agent context.** A read capability `ontology_context`: for a company, its node exposures with each node's
   path to the theme and approved codes; for a node, its approved codes, neighbours, bills of materials and the
   companies exposed to it.
4. **Slice 4, screens.** The Ledger's Activities tab shows a "Theme exposures" table; the theme graph's node panel
   shows the linked codes with their labels and review state. Both are read-only.

This is priority 1 of the roadmap assessment of 2026-12-12 (owner decision 2026-12-13, 00:01 Berlin: "i follow your
recommendations"). Priority 2 (company data, sector and activity graph, BoMs) builds on both bridges: segment revenues
map to CPA and HS codes, BoM lines to product nodes, and both reach companies through these tables.

## Basis

- Roadmap assessment doc https://claude.ai/artifact/NJPsW2oZgwJMX7t1c3gxU2 ("Priorität 1: Ontologie und semantischer
  Kontext"), checked on `main` `0e76c9c`.
- The memo's finding "Company exposure points to Taxonomy. Theme nodes also exist in the graph. Define a versioned
  mapping to exact theme nodes" holds on `main`: `ontology.py` line 130.
- Only free, official code lists are used (the backbone's Eurostat and UN sources). GICS, NAICS and SIC codes on nodes
  are not linked: GICS is licensed data, and the backbone holds neither NAICS nor SIC.

## Decisions taken (defaults; the owner can change them in a word)

1. **One exposure row per company, run and node.** Every verdict is stored, `exclude` included: an exclusion is
   evidence too. Screens show `include` and `uncertain` only.
2. **Values come from the existing exposure rules.** Share, range, basis and role are what
   `arp.research.company_exposure._activity` computes for the same match today, so the run's exposure page and the new
   rows never disagree. A share is a fraction from 0 to 1, as in the run results.
3. **Only runs that write facts.** Trial runs (`applies_facts(params)` false) and runs whose params lack
   `taxonomy_id` or `taxonomy_version` (either one missing is enough) write no exposures.
4. **Latest run wins on read.** For a company and a taxonomy, readers use the rows of the newest run of that taxonomy
   (any version) that has rows for the company; older rows stay stored. "Newest" is the largest `runs.created_at`, ties
   broken by `run_id` descending, among runs whose current status is `completed` or `partially_completed` (a resumed run
   that is running again, or ended `failed` or `cancelled`, is passed over; its rows stay stored). The run is
   chosen first, from all of the company's rows for that taxonomy (any verdict, any node); verdict and node filters apply
   afterwards. So a company whose newest run has only `exclude` rows shows no ledger exposures, and a company whose
   newest run has no row on a node is not in that node's `companies`.
5. **Codes are a mapping layer, not part of the graph version.** Codes can be proposed and reviewed on the graph of a
   ratified taxonomy version too; nodes and edges of a ratified version stay read-only.
6. **Allowed schemes by node kind.** BusinessActivity: `NACE2.1`, `CPA2.1`. ProductTechnology and InputMaterial:
   `CPA2.1`, `HS2022`, `CN2026`. No codes on Theme, SubTheme or Application.
7. **Four eyes on codes.** The reviewer must hold role `approver` and must not be the proposer. Seeded codes have
   proposer `seed`, so any approver may review them.
8. **Codes stay out of the node review queue.** `GET /api/theme-graph/{taxonomy_id}/{version}/queue` and the Review
   queue tab are unchanged; codes have their own list.
9. **`ontology_context` lists approved knowledge only** (approved nodes, edges and codes), plus exposures, which come
   from runs and carry their verdict.
   An exposure on a `rejected` node is not listed, here or in the company ledger (both read `current_exposures`).
10. **No traversal change.** `traverse_relations` keeps its four relations; `EXPOSED_TO_NODE` is described by
    `describe_ontology` and read through `ontology_context`.
11. **Skills unchanged.** No skill lists `ontology_context` yet; adding it is a later skill change.
12. **Approved codes carry over to a new graph version.** When `POST /init` copies a graph to a new taxonomy version, it
    also copies the approved code links of the copied nodes that remain after init drops the activities the taxonomy
    removed (codes of dropped nodes are not copied), with a new `code_id` and the same `scheme`, `code`, `match`,
    `source`, `proposed_by`, `proposed_at`, `reviewed_by`, `reviewed_at`, `review_reason`. Proposed and rejected links
    are not copied.

## Dependencies

| Slice | Needs on `main` first |
|---|---|
| 1 | nothing |
| 2 | nothing (independent of slice 1) |
| 3 | slices 1 and 2 |
| 4 | slices 1 and 2 |

## What changes

### Slice 1: node exposures

**Table** `company_theme_exposures`, in one Alembic revision named `<next number>_company_theme_exposures` on the head
of `main` at build time (idempotent like the others; revision id at most 32 characters):

| Column | Type | Rule |
|---|---|---|
| `id` | bigint identity | primary key |
| `company_id` | uuid | not null, FK `companies` |
| `run_id` | text | not null, FK `runs.run_id` |
| `taxonomy_id`, `taxonomy_version`, `node_id` | text, int, text | not null, FK `theme_graph_nodes` |
| `activity_id` | text | not null |
| `verdict` | text | not null, one of `include`, `exclude`, `uncertain` |
| `exposure_estimate` | text | not null, one of `pure_play`, `significant`, `minor`, `none` |
| `share`, `share_low`, `share_high` | numeric | null or `0 <= x <= 1`; `share_low <= share_high` when both set |
| `basis` | text | null, or one of `reported`, `catalogue`, `extracted`, `modelled`, `label` |
| `role` | text | null, or one of `maker`, `supplier`, `adopter`, `operator`, `developer` |
| `recorded_at` | timestamptz | not null, default now |

Unique `(run_id, company_id, node_id)`. Index `(company_id, taxonomy_id)`.

**Sync.** New module `backend/arp/research/theme_exposures.py` (the rd_lab legacy package, which may import `arp.db`
and reuses `_activity` there; `arp/db` must not import `arp.research`), re-exported through `arp.domains.rd_lab.public`,
with `sync_run_exposures(session, run_id) -> SyncResult` (counts `written`, `no_node`, `no_company`, `invalid`) and command `arp db exposures sync`. A run's matches are read the way
`arp.research.company_exposure.load_run_exposure` reads them: each result row's `company_matches`, joined to the run
company whose `company_id` equals the row's `_key`; that run company's `entity_id` is the ledger id. Every output line of
the command, refusals included, goes to stdout, except the four errors below marked "stderr".

- `--run <run_id>`, checked in this order: the run must exist with `run_type` `theme`, else exit 1 and stderr
  `unknown theme run '<run_id>'`. Its status must be `completed` or `partially_completed`, else exit 1 and stderr
  `run <run_id> is <status>; only finished runs are synced`. A trial run prints `run <run_id> is a trial; nothing
  written` and exits 0. A run whose params lack `taxonomy_id` or `taxonomy_version` prints `run <run_id> has no
  taxonomy; nothing written` and exits 0. A taxonomy version without a graph exits 1 with stderr
  `no theme graph for <taxonomy_id> v<version>`.
- Otherwise, in one transaction: delete the run's existing rows, then insert one row for every company match of the
  run whose result row has a run company and whose `activity_id` belongs to a node of that graph version with status
  not `rejected`. Values per Decision 2. A match in a result row whose `_key` matches no run company counts as
  `no_company`; one whose activity has no such node counts as `no_node`; one whose `share`, `share_low` or `share_high`
  is outside 0–1, or whose `share_low` exceeds `share_high`, is not written (no clamping) and counts as `invalid`.
  The checks run in that order and a match counts once. Stdout:
  `run <run_id>: <written> exposures written, <no_node> skipped (no node), <no_company> skipped (company not in ledger), <invalid> skipped (share out of range)`.
- `--all`: goes through every theme run in `created_at` order, oldest first (ties by `run_id`). A run that `--run`
  would write is synced and gets the line above; a run that `--run` would refuse or skip gets one line with the same
  message as `--run` gives it, on stdout, and is not written. A run whose sync raises prints
  `run <run_id>: not synced: <error>` on stdout, is rolled back, and counts as skipped. Last line
  `synced <r> runs, <n> exposures; skipped <s> runs`. Exit 0.
- `--run` and `--all` together, or neither: exit 2, stderr `give --run or --all`.
- Running the same sync twice leaves the same rows (same count, no duplicates).

**Automatic sync.** `JobManager.finish_run` (`arp/job_runtime/job_manager.py`) calls a hook after it has stored the
final status; the hook is registered in `wire()` through `arp.platform.hooks` and calls the sync through the rd_lab facade, like `register_extraction_runner`. When a
theme run that writes facts ends as `completed` or `partially_completed`, the hook runs the same sync for it. A run
that `--run` would skip or refuse (trial, no taxonomy, no graph) is skipped silently, with no log line. If the sync
raises any other error, the run's status does not change and the hook writes
`log_event(run_store, run_id, "", "exposures not synced: <error>")` (`arp/job_runtime/run_events.py`), a line in the
run's live log.

**Ontology.** `RelationKind.EXPOSED_TO_NODE`: from `Company` to `BusinessActivity`, attributes
`["verdict", "share", "share_low", "share_high", "basis", "run_id"]`, store `company_theme_exposures`, optional false,
available true, family null. Every existing relation entry stays as it is, `EXPOSED_TO_THEME` included.

**Numbers.** In every API response of this spec, `share`, `share_low`, `share_high` and (in `ontology_context`
`classifications`) `share_pct` are JSON numbers (floats), not strings, even though the columns are `numeric`.

**Ledger.** `GET /api/companies/{ref}/ledger?tab=activities` gains `content.exposures`, a list (empty when none) of
`{taxonomy_id, taxonomy_version, node_id, node_name, activity_id, verdict, exposure_estimate, share, share_low,
share_high, basis, role, run_id, evidence_count}` where `node_name` is the node's `name` and `evidence_count` is the
number of `value_citations` of the company's observation with field id `theme:<activity_id>` from that run (0 when it
has none). Rows per Decision 4, `include` and `uncertain` only, sorted by `share` descending (nulls last), then
`node_name`, then `taxonomy_id`. The other `activities` fields are unchanged. OpenAPI and the generated frontend types
are regenerated.

### Slice 2: node codes

**Table** `theme_node_codes`, one Alembic revision `<next number>_theme_node_codes` on the head of `main` at build time:

| Column | Type | Rule |
|---|---|---|
| `code_id` | text | primary key, prefix `tgc_` |
| `taxonomy_id`, `taxonomy_version`, `node_id` | text, int, text | not null, FK `theme_graph_nodes` |
| `scheme`, `code` | text, text | not null; no FK (checked against `backbone_codes` when written, because `arp backbone import` deletes and re-inserts that table) |
| `match` | text | not null, one of `exact`, `broader`, `narrower`, `related` (the code compared with the node) |
| `status` | text | not null, one of `proposed`, `approved`, `rejected` |
| `source` | text | not null, `seed` or `user` |
| `proposed_by` | text | not null (`seed` for seeded rows, else the user id) |
| `proposed_at` | timestamptz | not null |
| `reviewed_by`, `reviewed_at`, `review_reason` | text, timestamptz, text | null until reviewed |

Unique `(taxonomy_id, taxonomy_version, node_id, scheme, code)` where `status <> 'rejected'`.

**API** under `/api/theme-graph/{taxonomy_id}/{version}` (same auth as the graph router: viewer reads, analyst writes):

- `GET /codes?node_id=&status=` → 200, list of code records `{code_id, node_id, scheme, code, label, match, status,
  source, proposed_by, proposed_at, reviewed_by, reviewed_at, review_reason}` (`label` from `backbone_codes`, null when the
  code is no longer there), sorted by
  `node_id`, `scheme`, `code`. Both filters optional. An unknown taxonomy version answers as the graph router does today
  (404 `unknown taxonomy version`); a known version without a graph: 404 `no graph`. All error details of
  this API are the exact strings given here, in FastAPI's `detail`.
- `POST /codes` `{node_id, scheme, code, match}` → 201 with the record, `status` `proposed`, `source` `user`,
  `proposed_by` the caller. Errors: node missing or `rejected` → 404 `unknown node`; scheme not allowed for the node's
  kind (Decision 6) → 422 `<scheme> codes do not attach to <kind> nodes`; code not in `backbone_codes` → 422
  `unknown code <scheme> <code>`; same node, scheme and code already proposed or approved → 409 `code already linked`.
- `POST /codes/review` `{code_id, decision, reason}`, role `approver` (else 403 as the graph router's review answers
  today) → 200 with the record. `decision` is `approve` or `reject`. Errors, checked in this order: unknown `code_id`
  (or one of another taxonomy version) → 404 `unknown code link`; caller is `proposed_by` → 409
  `a proposer cannot review their own code`; status already `rejected` → 409 `already rejected`; approve of an
  approved row → 409 `already approved`; `reject` with blank reason → 422 `reject needs a reason`. Transitions:
  proposed → approved or rejected, approved → rejected. A rejected link never changes again; the same node, scheme and
  code can be proposed anew (the unique index skips rejected rows).
- `POST /codes` errors are checked in this order: node, scheme, code, duplicate.
- None of these call `require_writable`: they work on ratified versions (Decision 5).

**CLI** `arp theme-graph codes`:

- `seed <taxonomy_id> <version>`: for every node not `rejected` and each entry of its `industry_codes`: scheme `NACE`
  maps to `NACE2.1`, `CPA` to `CPA2.1`, `HS` to `HS2022`; others are skipped as `scheme`. The code is stripped of
  spaces; for NACE one leading letter is dropped when a digit follows (`C27.11` → `27.11`). A NACE code is then read as NACE Rev. 2 (taxonomies map
  ISIC 4 to Rev. 2) through Eurostat's Rev. 2 → 2.1 correspondence (`arp.core.nace.nace_revision_rows`): it keeps its
  number when the 2.1 targets include it, takes its only target otherwise, and counts as unknown code when it maps to
  several other codes; a code not in that table is taken as written. Each code is checked in
  this order and counts once, at its first failure: scheme, node kind (Decision 6), unknown code (not in
  `backbone_codes`), already linked (same node, scheme and code proposed or approved). A code that passes all four is
  inserted as `proposed`, `match` `exact`, `source` and `proposed_by` `seed`. Stdout one line
  `seeded <n>, already linked <a>, skipped: <u> unknown code, <s> scheme, <k> node kind`, then one line per unknown
  code `unknown: <node_id> <scheme> <code>`. Exit 0. No graph: exit 1 `no theme graph for <taxonomy_id> v<version>`.
- `list <taxonomy_id> <version> [--status <status>]`: one line per record, `<code_id> <node_id> <scheme> <code>
  <match> <status>` separated by single spaces, sorted as the API; no header. Exit 0 (no lines when there are none).
  No graph: exit 1 `no theme graph for <taxonomy_id> v<version>` on stderr, as `seed`. For both commands an unknown
  taxonomy version fails as the theme-graph CLI does today (exit 1, `unknown taxonomy version`), before the graph check.

**Ontology.** New relation kind `CLASSIFIED_AS`: from each of `BusinessActivity`, `ProductTechnology`,
`InputMaterial` to `Sector`, attributes `["scheme", "match", "status"]`, store `theme_node_codes`, optional false,
available true, family null (one `RelationSpec` per from-kind, like the theme-graph relations).

**State rules** (a new state model `backend/tests/state_models/test_theme_node_codes.py`, rule ids `C1`–`C3`):
`C1` a rejected code link never changes status; `C2` at most one non-rejected link per node, scheme and code;
`C3` every approved link has `reviewed_by` different from `proposed_by`.

### Slice 3: agent context

Read capability `ontology_context`: lane `sandbox`, effect `read`, domain `platform`, input model
`OntologyContextRequest`, output `OntologyContextResponse`, registered in `wire()` like the other platform reads. Like
every sandbox read it is also an `agent-semantic` route: `POST /api/semantic/query/ontology-context`, operation id
`ontology_context`, on `semantic.query_router` (viewer and up), errors mapped by that router's `_run` (422 for a
validation or query error, 404 for an unknown entity). The sandbox SDK's allowed paths grow from 11 to 12.

`OntologyContextRequest` has the optional fields `company_id` (a UUID), `taxonomy_id`, `version`, `node_id`. The
handler accepts either `company_id` alone or all three of the others; any other combination raises
`SemanticQueryError("give company_id, or taxonomy_id with version and node_id")`, so the route answers 422 with exactly
that string as `detail`. A `company_id` that is not a UUID answers 422 (Pydantic's own error). `arp/agent/sandbox.py`
`PRIMITIVES` gains `ontology_context`, so `POST /api/sandbox/tools/ontology_context` serves it to agents.

- **Company:** `{kind: "company", company_id, name, exposures, classifications}`. `exposures` are the company's rows
  per Decision 4, all verdicts, each `{taxonomy_id, taxonomy_version, node_id, node_name, verdict, share, share_low,
  share_high, basis, run_id, path, codes}`: `path` is the names of the nodes on the node's `path_to_theme` from
  `query_theme_graph` for that taxonomy version, theme node first and this node last, sub-themes included (empty when
  the node is not approved or has no path); `codes` the node's approved codes `{scheme, code, label, match}`.
  `classifications` are the company's current `company_classifications` `{scheme, code, share_pct, basis}`. Unknown
  company: 404 `unknown company <uuid>`.
- **Node:** `{kind: "node", node: {node_id, kind, name, definition, status}, codes, neighbours, boms, companies}`.
  `codes` approved only; `neighbours` every approved edge touching the node, `{relation, direction ("out" | "in"),
  node_id, name, kind}`, sorted by relation then name; `boms` the node's bills of materials `{bom_id, label,
  line_count}`, where `line_count` counts approved lines only (empty list for nodes without BoMs); `companies` up to 50
  `include` exposures of this node: per company, the rows of its newest run on the requested taxonomy version
  (Decision 4 restricted to that version), each `{company_id, name, share, share_low, share_high, basis, run_id}`, sorted by share
  descending (nulls last), then name. A node that is unknown, `proposed` or `rejected` answers 404
  `unknown node <node_id>` (Decision 9: approved knowledge only). An unknown taxonomy version, or one without a graph,
  answers 404 `no theme graph for <taxonomy_id> v<version>`.

Both shapes also carry `provenance` (a `ProvenanceEnvelope`, as the other sandbox reads); its `restricted_issuers` are the
restricted companies among `company_id` (company mode) or `companies` (node mode), filled with `_restricted` in
`arp/platform/semantic/query_engine.py` as `query_themes` does. Restricted companies are flagged, never hidden.

`GET /api/capabilities` lists it in the `sandbox` lane. No skill changes (Decision 11).

### Slice 4: screens

- **Company Ledger, Activities tab** (`#/companies/<ref>?tab=activities`): a section "Theme exposures" above
  "Theme runs", a table with columns Theme, Activity, Verdict, Share, Basis, Evidence, Run. Theme is
  `<taxonomy_id> v<taxonomy_version>`; Activity the node name, linking to
  `#/taxonomy/graph/<taxonomy_id>/<taxonomy_version>/<node_id>`; Share `34 %` for a point, `20–45 %` for a range
  (whole percent), `—` when none; Evidence `<n> sources` (`1 source`, `—` for 0); Run the run id linking to
  `#/theme/<run_id>`. Without exposures the section is not shown. The tab's empty text shows only when classifications,
  theme runs, tracked themes and exposures are all empty.
- **Theme graph node panel** (`components/ThemeGraphPanel.tsx`): the "Codes" row lists the node's linked codes, one
  line per code, sorted by status (approved, then proposed), then scheme, then code. Each line reads
  `<scheme> <code> · <label>[ (<match>)][ proposed]`: the match in brackets only when it is not `exact`, the word
  `proposed` only for proposed codes. Rejected codes are not shown. With no linked codes it shows the node's
  `industry_codes` as today, followed by ` (not checked)`; with neither, `—`.
- Both follow the existing ledger table and panel styles; no new colours.
- The journey row AC-52 (ledger exposure row → graph node) needs no new screen, so the factory's prototype stage for
  this slice is a screenshot of the section built on the existing ledger table, not a separate prototype.

## Earlier rows this spec changes

The test-writer updates these rows' tests when the named slice merges; the slice's builder updates the repo tests named
here and lists them in the PR.

Slice 1 and slice 2 (relation kinds):

- `GET /api/semantic/ontology` and describe-ontology gain 1 relation entry with slice 1 (`EXPOSED_TO_NODE`) and 3 with
  slice 2 (`CLASSIFIED_AS`). Every row or test that pins the relation-kind count changes by those numbers, among them
  `agent-semantic-layer-ontology` AC-1 as last restated and `tests/test_semantic_layer.py` (`== 41` → 42 after
  slice 1, 45 after both; in `test_existing_relations_keep_their_entries`, `len(old) == 16` → 17 after slice 1 and 18
  after slice 2, because that dict is keyed by kind and the three `CLASSIFIED_AS` entries count once).

Slice 3 (`ontology_context` added to the catalog, sorted by id between `describe_ontology` and `query_facts`):

- `agent-register` AC-13: the `sandbox` lane is exactly these 11, or these 11 plus `search_sections`:
  `aggregate_holdings, describe_ontology, ontology_context, query_facts, query_operations, query_stewardship,
  query_theme_graph, query_themes, resolve_entities, search_metrics, traverse_relations`; the `plan` and `router` lanes
  stay exactly as AC-13 says (AC-49).
- `agent-strata-reads` AC-1: 19 entries (was 18); the sandbox lane has 12 entries (was 11), sorted by id, and still
  includes `search_sections` (AC-50).
- `agent-semantic-layer-ontology` AC-66 (ordered id list, as last restated by `agent-strata-reads`): `ontology_context`
  is inserted after `describe_ontology`.
- `agent-catalog-python-code-mode` AC-5 (catalog length after `wire()` twice): prints `19`.
- Repo tests: `tests/test_agent_catalog.py` (`SANDBOX` list, `body[:11]` → `body[:12]`, `body[11:17]` →
  `body[12:18]`, `body[17]` → `body[18]`, `"18"` → `"19"`, `len(cat.catalog()) == 18` → `== 19`), `tests/test_semantic_openapi_sdk.py` (`ELEVEN` gains
  `/api/semantic/query/ontology-context`, `PAIRS` gains `"ontology_context": "OntologyContext"`),
  `tests/test_sandbox_tools.py` (the primitives list gains `ontology_context`).

Older rows that once pinned 16 or 17 entries or 9 operations (`agent-catalog-python-code-mode` AC-1, `agent-turn-router`
AC-1, `hardened-execution-sandbox` AC-4) were already superseded and are not touched. No other earlier row changes; the
rows under "Must not change" below pin what stays.

## Must not change

- `GET /api/themes/runs/{run_id}/exposure` returns what it returns today (AC-36).
- Existing ontology relation entries, `EXPOSED_TO_THEME` included (AC-37).
- The theme graph review queue and node/edge review (AC-38, AC-39).
- `traverse_relations` relations and the skills' capability lists (AC-40, AC-40b).
- The observation writer (`to_observations`) and theme run results (AC-42).
- `arp backbone import` keeps working with code links present, and links survive it (AC-42b).

## Acceptance

Fixture words used below: taxonomy `T` with a theme graph on v1 (and v2 where a row says so); company `A` in the ledger;
theme run `R` = a finished (`completed`), non-trial theme run on `T` v1 with `A` as its only run company, created first.
Every row's Given is built so that only the inserts or calls it names can fail.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | a database at the previous head | `arp db upgrade`, then `arp db upgrade` again | both exit 0; `SELECT to_regclass('company_theme_exposures')` is not null | holdout |
| AC-1b | 1 | AC-1 done | read `information_schema.columns` for `company_theme_exposures` | exactly the columns of the slice 1 table, with those names | holdout |
| AC-2 | 1 | the upgraded database; a company, a run and a node exist; every other column of each insert is valid | insert a row with `share` 1.2, then one with `share_low` 0.5 and `share_high` 0.2, then one with `verdict` `maybe` | each insert fails with a check-constraint error; the table stays empty | holdout |
| AC-3 | 1 | `R`; `A` has matches on activities a1 (include, revenue `value_pct` 0.34, source `reported`) and a2 (exclude), both with a node in `T` v1 | `arp db exposures sync --run R` | exit 0; stdout `run R: 2 exposures written, 0 skipped (no node), 0 skipped (company not in ledger), 0 skipped (share out of range)` | holdout |
| AC-3b | 1 | AC-3 done | read `company_theme_exposures` for run `R` | 2 rows for `A`, on the nodes of a1 and a2; a1 row `verdict` include, `share` 0.34, `basis` reported; a2 row `verdict` exclude, `share` null, `basis` null | holdout |
| AC-4 | 1 | as AC-3, plus a match on activity a3 that has no node in `T` v1 | same command | stdout `run R: 2 exposures written, 1 skipped (no node), 0 skipped (company not in ledger), 0 skipped (share out of range)`; no row for a3 | holdout |
| AC-5b | 1 | as AC-3, but `_activity` gives a1's match `share` 0.8, `share_low` 0.6, `share_high` 1.2 (modelled, high factor 1.5) | `sync_run_exposures` for `R` | counts `written` 1, `invalid` 1; no row for a1; the CLI line for it reads `run R: 1 exposures written, 0 skipped (no node), 0 skipped (company not in ledger), 1 skipped (share out of range)` | unit |
| AC-5 | 1 | as AC-3, plus a result row with 1 match whose `_key` matches no run company | same command | stdout `run R: 2 exposures written, 0 skipped (no node), 1 skipped (company not in ledger), 0 skipped (share out of range)` | holdout |
| AC-6 | 1 | as AC-3, but a1's match has revenue source `modelled`, `value_pct` 0.3, `low_pct` 0.2, `high_pct` 0.45 | same command | a1 row `share` 0.3, `share_low` 0.2, `share_high` 0.45, `basis` modelled | holdout |
| AC-7 | 1 | as AC-3, but a1 is included with no revenue exposure | same command | a1 row `share` null, `basis` label | holdout |
| AC-8 | 1 | AC-3 done | the same command again | same stdout as AC-3; still exactly 2 rows for run `R` | holdout |
| AC-9 | 1 | a theme run R2 with status `running` | `arp db exposures sync --run R2` | exit 1; stderr `run R2 is running; only finished runs are synced`; no rows | holdout |
| AC-10 | 1 | no run `X` | `arp db exposures sync --run X` | exit 1; stderr `unknown theme run 'X'` | holdout |
| AC-11 | 1 | a finished trial theme run R3 (`outputs` without `database`) | `arp db exposures sync --run R3` | exit 0; stdout `run R3 is a trial; nothing written`; no rows | holdout |
| AC-12 | 1 | a finished theme run R4 whose params have neither `taxonomy_id` nor `taxonomy_version` | `arp db exposures sync --run R4` | exit 0; stdout `run R4 has no taxonomy; nothing written`; no rows | holdout |
| AC-12b | 1 | a finished theme run R4b with `taxonomy_id` `T` and no `taxonomy_version` | `arp db exposures sync --run R4b` | exit 0; stdout `run R4b has no taxonomy; nothing written`; no rows | holdout |
| AC-13 | 1 | a finished theme run R5 on taxonomy T2 v1 that has no graph | `arp db exposures sync --run R5` | exit 1; stderr `no theme graph for T2 v1` | holdout |
| AC-14 | 1 | `R` (as AC-3) and R4 (as AC-12), `R` created before R4; no other theme runs | `arp db exposures sync --all` | exit 0; stdout exactly three lines: AC-3's line, then `run R4 has no taxonomy; nothing written`, then `synced 1 runs, 2 exposures; skipped 1 runs` | holdout |
| AC-14b | 1 | `R` as AC-3, with the sync made to raise `RuntimeError("boom")` for `R` | `arp db exposures sync --all` | exit 0; a stdout line `run R: not synced: boom`; last line `synced 0 runs, 0 exposures; skipped 1 runs`; no rows | unit |
| AC-15 | 1 | any database | `arp db exposures sync` | exit 2; stderr contains `give --run or --all` | holdout |
| AC-15b | 1 | any database | `arp db exposures sync --run R --all` | exit 2; stderr contains `give --run or --all` | holdout |
| AC-16 | 1 | a theme run that writes facts, on a taxonomy with a graph | `JobManager.finish_run` stores `completed` | its exposure rows exist without running the command | unit |
| AC-16b | 1 | a theme run that writes facts, on a taxonomy version without a graph | `finish_run` stores `completed` | status `completed`; the live log has no line containing `exposures not synced` | unit |
| AC-17 | 1 | as AC-16, with the sync made to raise `RuntimeError("boom")` | `finish_run` | run status is `completed`; the run's live log has a line with text `exposures not synced: boom` | unit |
| AC-18 | 1 | fresh app | `POST /api/semantic/query/describe-ontology {}` | an entry `EXPOSED_TO_NODE` with from `Company`, to `BusinessActivity`, attributes `["verdict","share","share_low","share_high","basis","run_id"]`, store `company_theme_exposures`, optional false, available true, family null | holdout |
| AC-19 | 1 | AC-3 done; `A`'s observation `theme:a1` of run `R` has 2 value citations | `GET /api/companies/<A>/ledger?tab=activities` | 200; `content.exposures` has exactly 1 entry (a2 is excluded): `node_id` a1's node, `node_name` its name, `share` the JSON number 0.34, `basis` reported, `run_id` R, `evidence_count` 2 | holdout |
| AC-20 | 1 | AC-3 done, then a finished run R6 on `T` v2 (with graph, a1's node copied), created after `R`, has `A`'s a1 as `uncertain` | `arp db exposures sync --run R6`, then the AC-19 call | `content.exposures` has exactly 1 entry, `run_id` R6, `verdict` uncertain (Decision 4) | holdout |
| AC-20b | 1 | AC-3 done, then `R`'s status set to `running` (as a resume does) | the AC-19 call | `content.exposures` is `[]` | holdout |
| AC-21 | 1 | `A` with include exposures in one run on 3 nodes, shares 0.1, null and 0.5 | the AC-19 call | entries in share order 0.5, 0.1, null | holdout |
| AC-22 | 1 | a company with classifications and no exposures | the AC-19 call | `content.exposures` is `[]`; `classifications`, `themes`, `tracked_themes` equal the same call on `main` before slice 1 (recorded by the test-writer) | holdout |
| AC-23 | 2 | a database at the previous head | `arp db upgrade`, then again | both exit 0; `SELECT to_regclass('theme_node_codes')` is not null | holdout |
| AC-23b | 2 | AC-23 done | read `information_schema.columns` for `theme_node_codes` | exactly the columns of the slice 2 table | holdout |
| AC-24 | 2 | graph `T` v1 where the only node with `industry_codes` is BusinessActivity n1 with `[{"scheme":"NACE","code":"C27.11"},{"scheme":"GICS","code":"201040"},{"scheme":"NACE","code":"99.99"}]`; backbone imported (has `NACE2.1 27.11`, not `99.99`) | `arp theme-graph codes seed T 1` | exit 0; stdout first line `seeded 1, already linked 0, skipped: 1 unknown code, 1 scheme, 0 node kind`, second line `unknown: <n1> NACE2.1 99.99` | holdout |
| AC-24b | 2 | AC-24 done | `GET /api/theme-graph/T/1/codes` | exactly one record: `node_id` n1, `scheme` `NACE2.1`, `code` `27.11`, `match` exact, `status` proposed, `source` seed, `proposed_by` seed | holdout |
| AC-25 | 2 | AC-24 done | the same seed command again | first line `seeded 0, already linked 1, skipped: 1 unknown code, 1 scheme, 0 node kind`; still one record | holdout |
| AC-26 | 2 | graph `T` v1 where the only node with `industry_codes` is ProductTechnology p1 with `[{"scheme":"NACE","code":"27.11"}]` | `arp theme-graph codes seed T 1` | first line `seeded 0, already linked 0, skipped: 0 unknown code, 0 scheme, 1 node kind`; no record for p1 | holdout |
| AC-26b | 2 | taxonomy `T` v9 exists, with no theme graph | `arp theme-graph codes seed T 9` | exit 1; stderr `no theme graph for T v9` | holdout |
| AC-27 | 2 | graph `T` v1 with p1 (ProductTechnology); HS2022 `8501.10` in the backbone; analyst U1 | `POST /api/theme-graph/T/1/codes {"node_id":"<p1>","scheme":"HS2022","code":"8501.10","match":"narrower"}` as U1 | 201; `status` proposed, `source` user, `proposed_by` U1, `label` the backbone label of `HS2022 8501.10` | holdout |
| AC-28 | 2 | as AC-27 | the same POST with scheme `NACE2.1`, code `27.11` | 422; detail `NACE2.1 codes do not attach to ProductTechnology nodes` | holdout |
| AC-29 | 2 | as AC-27 | the POST with `HS2022` `9999.99` | 422; detail `unknown code HS2022 9999.99` | holdout |
| AC-29b | 2 | as AC-27 | the POST with `node_id` `nope` | 404; detail `unknown node` | holdout |
| AC-30 | 2 | AC-27 done | the AC-27 POST again | 409; detail `code already linked` | holdout |
| AC-31 | 2 | AC-27 done; U1 also holds `approver` | `POST /api/theme-graph/T/1/codes/review {"code_id":"<it>","decision":"approve","reason":""}` as U1 | 409; detail `a proposer cannot review their own code`; record still proposed | holdout |
| AC-32 | 2 | AC-27 done; approver U2 | the same review as U2 | 200; `status` approved, `reviewed_by` U2 | holdout |
| AC-32b | 2 | AC-32 done | the same review again as U2 | 409; detail `already approved` | holdout |
| AC-32c | 2 | AC-32 done | review `{"decision":"reject","reason":"wrong heading"}` as U2 | 200; `status` rejected, `review_reason` `wrong heading` | holdout |
| AC-32d | 2 | AC-32c done | review `approve` as U2 | 409; detail `already rejected`; record still rejected | holdout |
| AC-32e | 2 | AC-32c done | the AC-27 POST again as U1 | 201; a new `code_id`, `status` proposed | holdout |
| AC-33 | 2 | AC-27 done; approver U2 | review `reject` with reason `"  "` as U2 | 422; detail `reject needs a reason`; record still proposed | holdout |
| AC-33b | 2 | AC-27 done; analyst U3 without `approver` | the AC-32 review as U3 | 403; record still proposed | holdout |
| AC-33c | 2 | graph `T` v1 | review with `code_id` `tgc_nope` as U2 | 404; detail `unknown code link` | holdout |
| AC-33d | 2 | AC-24 done (a seeded record); approver U2 | review `approve` of the seeded record as U2 | 200; `status` approved, `proposed_by` seed, `reviewed_by` U2 | holdout |
| AC-34 | 2 | taxonomy `T` v1 ratified, graph exists, node p1 | the AC-27 POST | 201 | holdout |
| AC-34b | 2 | AC-34 done | AC-32's review as U2 | 200, `status` approved | holdout |
| AC-34c | 2 | ratified `T` v1 | `POST /api/theme-graph/T/1/nodes` with a valid node | 409, the same detail as on `main` before slice 2 (recorded by the test-writer) | holdout |
| AC-35 | 2 | on nodes n1 and p1, one approved, one proposed and one rejected record | `GET /api/theme-graph/T/1/codes?status=approved` | only the approved record | holdout |
| AC-35b | 2 | as AC-35 | `GET /api/theme-graph/T/1/codes` | all three records, sorted by `node_id`, `scheme`, `code` | holdout |
| AC-35c | 2 | taxonomy `T` v9 exists, with no theme graph | `GET /api/theme-graph/T/9/codes` | 404; detail `no graph` | holdout |
| AC-35d | 2 | AC-35 | `arp theme-graph codes list T 1 --status approved` | exit 0; stdout exactly one line `<code_id> <node_id> <scheme> <code> <match> approved` | holdout |
| AC-35e | 2 | fresh app | describe-ontology | 3 `CLASSIFIED_AS` entries, from `BusinessActivity`, `ProductTechnology` and `InputMaterial`, each to `Sector`, attributes `["scheme","match","status"]`, store `theme_node_codes`, optional false, available true, family null | holdout |
| AC-35f | 2 | the code-link state model | any sequence of propose, approve and reject | `C1`: a rejected code link never changes status | unit |
| AC-35g | 2 | the code-link state model | any sequence | `C2`: at most one non-rejected link per node, scheme and code | unit |
| AC-35h | 2 | the code-link state model | any sequence | `C3`: every approved link has `reviewed_by` different from `proposed_by` | unit |
| AC-35i | 2 | `T` v1 with an approved code `NACE2.1 27.11` (match exact, reviewed by U2) and a proposed code on a1's node; taxonomy `T` v2 draft | `POST /api/theme-graph/T/2/init`, then `GET /api/theme-graph/T/2/codes` | exactly one record: a1's node, `NACE2.1` `27.11`, `status` approved, `reviewed_by` U2, a `code_id` different from v1's | holdout |
| AC-35j | 2 | `T` v1 with an approved code on a1's node; taxonomy `T` v2 draft no longer has activity a1 | `POST /api/theme-graph/T/2/init`, then `GET /api/theme-graph/T/2/codes` | 201 with `removed_nodes` containing a1's node; then 200 and `[]` | holdout |
| AC-36 | 1 | a finished theme run the test-writer creates on `T` v1 with one company whose matches are one include with a reported share, one include with a modelled range and one exclude | `GET /api/themes/runs/<id>/exposure` | equals the JSON the test-writer recorded for that same fixture on `main` before slice 1 | holdout |
| AC-37 | 1, 2 | fresh app | describe-ontology | every relation entry present on `main` before slice 1 is unchanged; `EXPOSED_TO_THEME` has store `derived: theme run include verdicts + theme_graph_edges` | holdout |
| AC-38 | 2 | a proposed code and a proposed node in graph `T` v1 | `GET /api/theme-graph/T/1/queue` | lists the node and not the code | holdout |
| AC-39 | 2 | ratified `T` v1 with a proposed node | `POST /api/theme-graph/T/1/review` on that node | 409, the same detail as on `main` before slice 2 | holdout |
| AC-40 | 3 | fresh app | `GET /api/capabilities` | the `traverse_relations` summary still names exactly `SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO` | holdout |
| AC-40b | 3 | fresh app | `GET /api/agent/skills` | equals the lists of `agent-strata-reads` AC-27 (and so `agent-skills` AC-2a); no skill lists `ontology_context` | holdout |
| AC-41 | 3 | fresh app | `GET /api/capabilities` | an entry `ontology_context` with lane `sandbox`, effect `read`, domain `platform` | holdout |
| AC-42 | 1 | a theme run's company result | it is committed | its `field_observations` rows (`theme:<activity_id>`) equal those written by `main` before slice 1 for the same result | unit |
| AC-42b | 2 | an approved code link `NACE2.1 27.11` on n1; the backbone imported from folder F | `arp backbone import --from F` again | exit 0; `GET /api/theme-graph/T/1/codes` still has that record, `status` approved, `label` the backbone label | holdout |
| AC-43 | 3 | AC-3 done; `T` v1 graph with approved edge `INCLUDES_ACTIVITY` theme → a1's node and no sub-theme; approved code `NACE2.1 27.11` on a1's node; `A` has classification `NACE2.1 27.11` share 60 | `POST /api/semantic/query/ontology-context {"company_id":"<A>"}` | 200; `kind` company; `exposures` has 2 entries (include and exclude); a1's has `path` `[<theme name>, <a1 node name>]` and `codes` `[{"scheme":"NACE2.1","code":"27.11","label":<backbone label>,"match":"exact"}]`; `classifications` `[{"scheme":"NACE2.1","code":"27.11","share_pct":60,"basis":<its basis>}]` | holdout |
| AC-44 | 3 | as AC-43; a1's node also has an approved edge `PRODUCES` to p1 and a proposed edge to p2 | the route with `{"taxonomy_id":"T","version":1,"node_id":"<a1 node>"}` | 200; `neighbours` is exactly `[INCLUDES_ACTIVITY, in, <theme>]`, `[PRODUCES, out, p1]` (as `relation`, `direction`, `node_id`), no p2 entry; `companies` is `A` with `share` 0.34; `boms` `[]` | holdout |
| AC-45 | 3 | as AC-44; p1 has a BoM with 3 approved lines and 1 proposed line | the route for node p1 | `boms` `[{"bom_id":<id>,"label":<label>,"line_count":3}]`; `neighbours` contains `PRODUCES` with `direction` in and `node_id` a1's node | holdout |
| AC-46 | 3 | any | the route with `{"company_id":"<A>","node_id":"x"}` | 422; `detail` is exactly the string `give company_id, or taxonomy_id with version and node_id` | holdout |
| AC-46b | 3 | any | the route with `{}` | 422; `detail` is exactly the string `give company_id, or taxonomy_id with version and node_id` | holdout |
| AC-46c | 3 | any | the route with `{"company_id":"not-a-uuid"}` | 422 | holdout |
| AC-47 | 3 | any | the route with `{"company_id":"<random uuid>"}` | 404; detail `unknown company <that uuid>` | holdout |
| AC-47b | 3 | graph `T` v1 | the route with `{"taxonomy_id":"T","version":1,"node_id":"nope"}` | 404; detail `unknown node nope` | holdout |
| AC-47c | 3 | `A` has include on a1's node in `R` (v1) and in R6 (v2, created later, a1's node copied); both synced | the route for a1's node on `T` v1 | `companies` has `A` once, with `run_id` R | holdout |
| AC-47g | 3 | taxonomy `T` v9 with no graph | the route with `{"taxonomy_id":"T","version":9,"node_id":"x"}` | 404; detail `no theme graph for T v9` | holdout |
| AC-47d | 3 | graph `T` v1 with a `proposed` node q1 | the route for q1 | 404; detail `unknown node <q1>` | holdout |
| AC-47e | 3 | `A` has `include` on a1's node in `R`, and only an `exclude` on a1's node in a later v1 run R7; both synced | `GET /api/companies/<A>/ledger?tab=activities`, then the route for a1's node on `T` v1 | `content.exposures` is `[]`; `companies` has no entry for `A` | holdout |
| AC-47f | 3 | AC-43's data; an execution token minted by `sandbox.mint_token(["ontology_context"], <viewer principal>)` | `POST /api/sandbox/tools/ontology_context {"company_id":"<A>"}` with `Authorization: Bearer <token>` | 200; `kind` company; `exposures` has 2 entries | unit |
| AC-47h | 3 | as AC-44, with `companies.is_restricted` true for `A` | the route for a1's node on `T` v1 | `companies` still has `A`; `provenance.restricted_issuers` is `[<A>]` | holdout |
| AC-48 | 3 | a node with 60 include exposures from 60 companies, distinct shares | the route for that node | `companies` has 50 entries, the 50 highest shares, highest first | holdout |
| AC-49 | 3 | the app started | `GET /api/capabilities` | 200; the `sandbox` lane is exactly the 11 of "Earlier rows this spec changes", or those plus `search_sections`; the `plan` lane is exactly `document_discovery, extraction, identity_resolution, report_render, universe_build, xbrl_facts`; the `router` lane is exactly `query_transition_plan` (replaces `agent-register` AC-13) | holdout |
| AC-50 | 3 | the app started | `GET /api/capabilities` | 19 entries; the sandbox lane has 12 entries, sorted by id, including `search_sections` and `ontology_context` (replaces `agent-strata-reads` AC-1) | holdout |
| AC-51 | 4 | stack with `A` as in AC-19 (one include exposure, share 0.34, 2 sources) | open `#/companies/<A>?tab=activities` | a section "Theme exposures" above "Theme runs" with one row: Theme `T v1`, Activity a1's node name (a link), Verdict `include`, Share `34 %`, Basis `reported`, Evidence `2 sources`, Run R (a link) | evaluator |
| AC-52 | 4 | as AC-51 | click the Activity link, then reload | the theme graph opens at `#/taxonomy/graph/T/1/<a1 node>` with a1's node selected and its panel open; after the reload the same node and panel show | holdout |
| AC-53 | 4 | `A` with a modelled exposure 0.2–0.45 | same page as AC-51 | Share shows `20–45 %` | evaluator |
| AC-54 | 4 | a company with classifications and no exposures | same page | no "Theme exposures" section; the classifications section as on `main` before slice 4 | evaluator |
| AC-55 | 4 | graph `T` v1, node p1 with an approved `HS2022 8501.10` (narrower) and a proposed `CPA2.1 27.11.10` with match `exact` | open the graph view on p1 | the panel's Codes row shows two lines: `HS2022 8501.10 · <label> (narrower)`, then `CPA2.1 27.11.10 · <label> proposed` | evaluator |
| AC-56 | 4 | a node without linked codes and with `industry_codes` `[{"scheme":"NACE","code":"C27.11"}]` | open it | Codes shows `NACE C27.11 (not checked)` | evaluator |
| AC-57 | 4 | both screens at 1440 and 390 px, dark and light theme | open them | no horizontal page overflow; the exposures table scrolls inside its frame at 390 px | evaluator |
