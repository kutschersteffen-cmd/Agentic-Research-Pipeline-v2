# Theme drivers: regulatory, policy and technology changes and their effect on themes and companies

Status: Draft, waiting for the owner's approval (five spec-critic passes, 43 findings fixed)
Slug: `theme-drivers`
Risk: slice 1 `risk:high` (two new tables, one Alembic revision); slices 2, 3 and 4 `risk:normal`
Size: `L`, four slices, one PR each. Each slice PR says `Spec: theme-drivers` and has a line `Rows: AC-1,AC-2,…`
(a comma list, not a range, nothing else on the line) listing the rows of its slice (Slice column). A row of a later
slice is skipped until that slice is on `main`.

## Summary

ARP tracks themes (spec `theme-tracking`), keeps a theme graph per taxonomy version (Theme, SubTheme,
BusinessActivity, ProductTechnology, InputMaterial, Application, with flow edges along the value chain), links graph
nodes to official codes (`theme_node_codes`) and companies to graph nodes (`company_theme_exposures`, spec
`ontology-context`). What it cannot say is *why* a theme moves: a law such as the EU's CBAM or the Net-Zero Industry
Act, a policy such as a subsidy or a tariff, or a technology step such as a cost drop in electrolyser stacks. Today
such a change lives at most as a citation in a theme definition.

This spec makes such a change a **driver**: an object of its own, separate from any theme, linked by reviewed links to
graph nodes or official codes, with a direction, a mechanism and a strength band. Its effect is then read along the
value chain to further nodes and to the companies exposed to them.

1. **Slice 1, driver store.** Tables `drivers` and `driver_links`, an API to create, read, change and link drivers,
   a four-eyes review of links, a CLI to import drivers from a folder and to list them. The ontology gains the entity
   `Driver` and the relation `AFFECTS`.
2. **Slice 2, impact.** A read that walks from a driver's approved links along the graph's flow edges and returns the
   affected nodes and companies, each with direction, mechanism, band and step; the same read per company. Both as API
   routes and as one agent capability `driver_impact`.
3. **Slice 3, screens.** R&D Lab pages "Drivers" (list) and a driver page (head, source, links with review, add link,
   impact), and a "Drivers" section in the Company Ledger's Activities tab.
4. **Slice 4, tracking.** Drivers with search words are counted per ISO week in the same signal texts and the same
   week documents as tracked themes, get the same trend flag, and add one search group each to the radar's EDGAR and
   GDELT queries.

The owner decided the model on 2026-12-13 (card "Wo sollen Treiber wie Gesetze, Politik oder Technologiesprünge im
Datenmodell liegen?", option "Eigene Treiber-Objekte", 17:28 Berlin): drivers are their own objects linked to many
nodes, not a new node kind in the theme graph and not the world-graph scenario prototype. "Treiber und Wirkung" was
agreed on 2026-12-07 as building block 2 after theme tracking (card "Ja, nach dem Tracking"); theme tracking is on
`main` (PRs #410, #414, #415, #418).

## Basis

- Plan doc "Themen-Tracking nach dem Vorbild der Robeco Theme Machine", section "Baustein 2: Treiber und Wirkung":
  https://claude.ai/artifact/8UTtteqmoCg2SZEdz5DRfw.
- `main` `d3b2674`: `theme_graph_trace.FLOW` and `signed_steps` (upstream/downstream walk, spec `theme-graph-view`),
  `theme_node_codes` and `company_theme_exposures` (spec `ontology-context`), `company_classifications` (spec
  `company-data-model`), theme tracking week documents in `app_documents` namespace `theme_tracking` and
  `query_groups` (specs `theme-tracking`, `theme-catalog-adopt`).
- Only free, official or self-written sources: a driver's source is a URL with a verbatim quote, as the start-set
  definitions do (EUR-Lex, national gazettes, agency pages). No licensed provider texts.

## Decisions taken (defaults; the owner can change them in a word)

1. **A driver is not reviewed; its links are.** Anyone with write access may create or change a driver record. A link
   (driver → node or code) is proposed and approved by a second person, like code links (four eyes). Only approved
   links count for impact.
2. **Kinds and stages.** `kind` is one of `regulation`, `policy`, `technology`, `market`. `stage` is one of
   `proposed`, `adopted`, `in_effect`, `ended`. For `technology` and `market`: `proposed` = announced or demonstrated,
   `adopted` = first commercial use, `in_effect` = in broad use. A stage change overwrites the record (no stage
   history in this spec).
3. **A link targets a graph node or a code.** A node target is `(taxonomy_id, taxonomy_version, node_id)` of a node
   that is not `rejected`; node kinds `BusinessActivity`, `ProductTechnology`, `InputMaterial` and `Application`
   (not `Theme` or `SubTheme`: a driver acts on something concrete). A code target is `(scheme, code)` in
   `backbone_codes`, schemes `NACE2.1`, `CPA2.1`, `HS2022`, `CN2026`. A link holds direction (`positive`, `negative`),
   mechanism (`demand`, `cost`, `supply`, `ban`, `subsidy`, `competition`), band (`weak`, `medium`, `strong`), a
   rationale and its own quote.
4. **Links stay on their taxonomy version.** A node link names one version. When a taxonomy gets a new version, its
   links are not copied (as BoMs are not). Impact reads each link on the version it names.
5. **Propagation follows the mechanism.** From a directly linked node the effect walks the approved flow edges of the
   same graph version (`FLOW` of `theme_graph_trace`): `demand`, `subsidy` and `ban` walk **upstream** (a mandate for
   aviation fuel raises demand for its inputs); `cost` and `supply` walk **downstream** (a tariff on steel reaches the
   products made from steel); `competition` does not walk. The band drops one level per step (`strong` → `medium` →
   `weak`); a node is not reached once the band would fall below `weak`. So `strong` reaches 2 steps, `medium` 1,
   `weak` only the linked node. The direction stays the same along the walk. A `Theme` or `SubTheme` node reached by
   the walk (for example through `CONTRIBUTES_TO`) is left out of `nodes`, and the walk does not continue past it.
6. **Code targets reach nodes and companies.** A code link reaches (a) every node that has an approved
   `theme_node_codes` row with the same scheme and code, on any taxonomy version, at step 0, walking from there as in
   Decision 5, and (b) every company with a current `company_classifications` row with the same scheme and code, as a
   direct company hit.
7. **One entry per node and direction.** When a driver reaches a node by several links or paths with the same
   direction, the entry with the stronger band wins; on equal bands the smaller step, then the smaller `link_id`. A
   positive and a negative entry on the same node are both kept.
8. **Companies come from node exposures.** A company is affected through a node when it has an `include` exposure on
   that node in its newest finished run on that taxonomy version (the rule of `ontology_context`'s node mode,
   `arp/domains/rd_lab/ontology_context.py::_companies`, without its cap of 50). Each hit carries the node's direction,
   mechanism, band and step and the company's share on that node. No number combines band and share: the read lists,
   it does not score (non-goal: no price or valuation effect). Theme runs write exposures only for BusinessActivity
   nodes, so in practice companies are reached through activity nodes (directly linked or reached by the walk) and
   through code links (Decision 6b).
9. **Tracking reuses theme tracking.** A text matches a driver when any of its `keywords` occurs as whole words in the
   text's title and body (`arp.research.keywords.kw_match`, the rule `activity_match` uses for seed keywords; drivers
   have no contextual or exclusion keywords). Its counts go into the same week document under a key `drivers`; its
   trend uses `trend_of` as a theme's does.
10. **Where the code lives.** ORM models in `arp/db/postgres_models.py`; `arp/domains/rd_lab/drivers.py` (store,
    links, review), `drivers_impact.py` (slice 2), router `arp/api/routers/drivers.py` (two routers: prefix
    `/api/drivers`, and prefix `/api/companies` for the company read), CLI `arp/cli/drivers.py`, frontend
    `features/rd_lab` pages. The ledger section is filled by the ledger router, as `tracked_themes` is.
11. **Jurisdiction values.** A two-letter upper-case code from the ISO 3166-1 alpha-2 list kept as a constant in
    `drivers.py` (the 249 officially assigned codes), or `EU`, or `global`. Anything else, `de` included, is refused.
12. **Agent read is a platform capability.** `driver_impact` follows `ontology_context`: domain `platform`, an entry in
    `PLATFORM_CAPABILITIES` (`arp/runtime/platform_capabilities.py`) and in `arp/agent/sandbox.py::PRIMITIVES`,
    reaching rd_lab through a new `driver_impact` method on the `ThemeSource` port (`platform/semantic/ports.py`)
    implemented by `RdLabThemeSource`; request and response models in `platform/semantic/query_engine.py`.

## Dependencies

- `theme_node_codes`, `company_theme_exposures`, `backbone_codes` and the theme graph tables exist on `main`.
- Alembic: slice 1 adds one revision `<next number>_drivers` on the head of `main` at build time (`main` is at
  `0023_jobs` on 2026-12-13); the revision id is at most 32 characters.
- Slice 2 needs slice 1; slice 3 needs slice 2; slice 4 needs slice 1 and adds a column to the slice 3 list, so it
  starts after slice 3.

## What changes

### Slice 1: driver store

**Table** `drivers`:

| Column | Type | Rule |
|---|---|---|
| `driver_id` | text | primary key, `drv_` followed by a lower-case slug (`[a-z0-9_]{1,60}`) |
| `kind` | text | not null, Decision 2 |
| `title` | text | not null, 1 to 200 characters after trimming |
| `summary` | text | not null, default `''` |
| `jurisdiction` | text | not null, Decision 11 |
| `stage` | text | not null, Decision 2 |
| `stage_date` | date | null allowed |
| `source` | jsonb | not null, object `{url, quote, location}`, each a non-empty string; `url` starts with `https://` |
| `keywords` | jsonb | not null, default `[]`, list of strings (slice 4 uses them) |
| `created_by`, `created_at` | text, timestamptz | not null |
| `updated_by`, `updated_at` | text, timestamptz | null until changed |

**Table** `driver_links`:

| Column | Type | Rule |
|---|---|---|
| `link_id` | text | primary key, prefix `drl_` |
| `driver_id` | text | not null, FK `drivers` |
| `target` | text | not null, `node` or `code` |
| `taxonomy_id`, `taxonomy_version`, `node_id` | text, int, text | all set when `target` is `node`, all null when `code`; FK `theme_graph_nodes` |
| `scheme`, `code` | text, text | both set when `target` is `code`, both null when `node`; no FK (checked against `backbone_codes` on write) |
| `direction`, `mechanism`, `band` | text | not null, Decision 3 |
| `rationale` | text | not null, non-empty |
| `evidence` | jsonb | not null, object `{url, quote, location}` as `drivers.source` |
| `status` | text | not null, `proposed`, `approved` or `rejected` |
| `proposed_by`, `proposed_at` | text, timestamptz | not null |
| `reviewed_by`, `reviewed_at`, `review_reason` | text, timestamptz, text | null until reviewed |

Check constraints for every enumerated column, for the target columns (node xor code) and four eyes (`status <>
'approved' OR (reviewed_by IS NOT NULL AND reviewed_by <> proposed_by)`). Unique index on `(driver_id, taxonomy_id,
taxonomy_version, node_id, direction)` where `target = 'node' AND status <> 'rejected'`, and on `(driver_id, scheme,
code, direction)` where `target = 'code' AND status <> 'rejected'`.

**API** under `/api/drivers`. Reads for `viewer` and up; create, change and propose for role `analyst` and up (a
`viewer` gets 403); review for role `approver` (else 403, as the graph router's review). Roles are ranked
(`viewer` < `analyst` < `approver`), so an approver can also propose. All error details
are the exact strings below, in FastAPI's `detail`.

- `GET /api/drivers?kind=&stage=&jurisdiction=` → 200, list of driver records `{driver_id, kind, title, summary,
  jurisdiction, stage, stage_date, source, keywords, links_approved, links_proposed, created_by, created_at,
  updated_by, updated_at}` sorted by `title` (case-insensitive), then `driver_id`. Filters optional, exact match;
  an unknown filter value gives an empty list.
- `POST /api/drivers` `{key, kind, title, summary?, jurisdiction, stage, stage_date?, source, keywords?}` → 201 with
  the record, `driver_id` = `drv_` + `key`. Errors in this order: `key` not `[a-z0-9_]{1,60}` → 422 `bad key`;
  `kind` → 422 `unknown kind <kind>`; `stage` → 422 `unknown stage <stage>`; `jurisdiction` → 422 `unknown
  jurisdiction <jurisdiction>`; `title` blank or longer than 200 → 422 `title must be 1 to 200 characters`; any
  `source` field blank or `url` not `https://` → 422 `source needs url, quote and location`; driver id exists → 409
  `driver exists`.
- `GET /api/drivers/{driver_id}` → 200, the record plus `links`: every link `{link_id, target, taxonomy_id,
  taxonomy_version, node_id, node_name, node_kind, scheme, code, code_label, direction, mechanism, band, rationale,
  evidence, status, proposed_by, proposed_at, reviewed_by, reviewed_at, review_reason}`, sorted by status (approved,
  proposed, rejected), then `link_id`. `node_name`/`node_kind` from the graph, `code_label` from `backbone_codes`,
  each null when not found. Unknown id → 404 `unknown driver`.
- `PATCH /api/drivers/{driver_id}` with any of `title, summary, jurisdiction, stage, stage_date, source, keywords` →
  200 with the record; `updated_by` the caller, `updated_at` now. Same validation messages as POST; unknown id → 404
  `unknown driver`. `kind` cannot change (422 `kind cannot change`).
- `POST /api/drivers/{driver_id}/links` `{target, taxonomy_id?, version?, node_id?, scheme?, code?, direction,
  mechanism, band, rationale, evidence}` → 201 with the link, `status` proposed, `proposed_by` the caller. Errors in
  this order: unknown driver → 404 `unknown driver`; `target` not node/code, or the fields of the other target given,
  or its own fields missing → 422 `give taxonomy_id, version and node_id for a node, or scheme and code for a code`;
  node target: unknown taxonomy version → 404 `unknown taxonomy version`, no graph → 404 `no graph`, node missing or
  `rejected` → 404 `unknown node`, node kind Theme or SubTheme → 422 `drivers attach to activities, products,
  materials and applications, not <kind> nodes`; code target: scheme not in Decision 3 → 422 `<scheme> codes cannot
  be linked`, code not in `backbone_codes` → 422 `unknown code <scheme> <code>`; then `direction`, `mechanism`,
  `band` each → 422 `unknown <field> <value>`; blank `rationale` → 422 `a link needs a rationale`; `evidence` as
  `source` → 422 `evidence needs url, quote and location`; same driver, target and direction already proposed or
  approved → 409 `link exists`. The 201 body is the link in the `GET /api/drivers/{driver_id}` link shape (with
  `node_name`, `node_kind`, `code_label`); the review answers the same shape.
- `POST /api/drivers/links/review` `{link_id, decision, reason}`, role `approver` → 200 with the link. Errors in this
  order: unknown `link_id` → 404 `unknown link`; caller is `proposed_by` → 409 `a proposer cannot review their own
  link`; status `rejected` → 409 `already rejected`; approve of an approved link → 409 `already approved`; `reject`
  with blank reason → 422 `reject needs a reason`. Transitions: proposed → approved or rejected, approved → rejected.
  A rejected link never changes again; the same link can be proposed anew.
- None of these call `require_writable`: links work on ratified taxonomy versions.

**CLI** `arp drivers`:

- `import <folder> --by <name>`: reads every `*.json` file of the folder in name order. Each file is one driver: the
  `POST /api/drivers` body (same required and optional keys) plus an optional `links` list (default `[]`) of link POST
  bodies. A driver whose id exists is left as it is (`already present`); its links are still proposed. Each
  link is proposed by `<name>`; a link that fails a check is skipped and counted by its first failing check. Stdout:
  one line per file `<file>: <driver_id> created|already present, <n> links proposed, <s> skipped`, then a last line
  `imported <c> drivers (<p> already present), <n> links proposed, <s> skipped`; then one line per skipped link
  `skipped: <file> link <i>: <detail>` (`i` from 1, `detail` the API's message). Exit 0. A file that is not valid
  JSON (`detail` `not valid JSON`), or a driver that fails a driver check: import stops at that file, exit 1, stderr
  `<file>: <detail>`, nothing of that file written; earlier files stay written and their stdout lines stay; no summary
  line. Folder missing: exit 1, stderr `no folder <folder>`.
- `list [--kind <kind>] [--stage <stage>]`: one line per driver, `<driver_id> <kind> <jurisdiction> <stage>
  <approved>/<proposed> <title>` separated by single spaces, sorted as the API; no header. Exit 0.

**Ontology.** Entity kind `Driver`, key `driver_id`, store `drivers`, workspaces `["R&D Lab"]`. Relation kind
`AFFECTS`, one `RelationSpec` per target kind: from `Driver` to each of `BusinessActivity`, `ProductTechnology`,
`InputMaterial`, `Application` and `Sector`, attributes `["direction", "mechanism", "band", "status"]`, store
`driver_links`, optional false, available true, family null.

**State rules** (new state model `backend/tests/state_models/test_driver_links.py`, rule ids `D1`–`D3`): `D1` a
rejected link never changes status; `D2` at most one non-rejected link per driver, target and direction; `D3` every
approved link has `reviewed_by` different from `proposed_by`.

### Slice 2: impact

`arp/domains/rd_lab/drivers_impact.py` computes, for one driver, its affected nodes and companies by Decisions 5 to 8,
from approved links only, approved nodes and approved edges only (as `select_items` with `include_proposed=false`,
as of today in UTC, as `trace` does).

**Driver impact** `GET /api/drivers/{driver_id}/impact` → 200:

```json
{"driver_id": "...", "nodes": [...], "companies": [...]}
```

- `nodes`: one entry per node and direction (Decision 7), `{taxonomy_id, taxonomy_version, node_id, node_name,
  node_kind, step, via, link_id, direction, mechanism, band}`. `step` 0 for a linked node, 1 or 2 for a reached one;
  `via` is `node` (a node link), `code` (Decision 6a) or `flow` (reached by the walk); `link_id` the link it came from.
  Sorted by band (strong, medium, weak), then step, then `taxonomy_id`, `taxonomy_version`, node name.
- `companies`: one entry per company, `{company_id, name, hits}` where `hits` are `{source, taxonomy_id,
  taxonomy_version, node_id, node_name, scheme, code, step, direction, mechanism, band, share, share_low, share_high,
  basis, run_id}`. `source` is `exposure` (Decision 8: node fields and exposure share filled, `scheme`/`code` null) or
  `classification` (Decision 6b: `scheme`, `code` set, `share` = `share_pct` / 100, `basis` the classification's
  basis, node fields and `run_id` null, `step` 0). Hits sorted by band, then share descending (nulls last), then
  step. Companies sorted by their first hit's band, then its share descending (nulls last), then name; at most 200
  companies, and the response has `companies_more` = the number left out (0 when none).
- A node link whose node is no longer approved gives no entry. A driver without approved links: 200 with both lists
  empty. Unknown driver: 404 `unknown driver`.

**Company drivers** `GET /api/companies/{ref}/drivers` → 200, `{company_id, drivers}`: one entry per driver that has a
hit on this company, `{driver_id, title, kind, stage, hits}` with `hits` as above, sorted by first hit's band, then
driver title. `ref` resolves as the ledger route resolves it; unknown company: 404 `Company not found`.

**Agent capability** `driver_impact` (Decision 12): lane `sandbox`, effect `read`, domain `platform`, served at `POST
/api/semantic/query/driver-impact` (operation id `driver_impact`) and through `POST /api/sandbox/tools/driver_impact`.
Input either `{driver_id}` or `{company_id}` (a UUID); any other combination answers 422 with detail `give driver_id
or company_id`. Unknown driver: 404 `unknown driver`; unknown company: 404 `unknown company <uuid>`. Output the driver
or company shape above plus `provenance` (a `ProvenanceEnvelope`, its `restricted_issuers` the restricted companies
among the result, filled as `ontology_context` fills it; restricted companies are flagged, never hidden). After this
slice the catalog has 20 capabilities, 13 in the `sandbox` lane.

### Slice 3: screens

- **Sidebar**: `["#/drivers", "Drivers"]` is added to the rdLab `screens` in `frontend/src/lib/processes.ts`, after
  `#/valueChain`. No process step names it, so it shows in the Theme Lab (rdLab) sidebar group "More" (`lib/sidebar.ts`);
  `workspaceOfRoute` maps `#/drivers` and `#/drivers/<id>` to rdLab. The workspace's `row` and `more` lists stay as
  they are (spec rd-lab-stepper, section on the sidebar and workspace). `#/drivers` gets its own icon path in
  `AppSidebar.tsx`'s screen icon map, different from every other path there.
- **Drivers list** (`#/drivers`): a table with columns Title, Kind, Jurisdiction, Stage, Links. Links reads
  `<approved> approved · <proposed> proposed` (`· <proposed> proposed` left out when 0). A title links to
  `#/drivers/<driver_id>`. Filters Kind and Stage as selects above the table. Empty text `No drivers yet. Import a
  folder with arp drivers import.` A button "New driver" opens a form with the POST fields; on success the page goes
  to the new driver.
- **Driver page** (`#/drivers/<driver_id>`): head with title, kind, jurisdiction, stage and stage date; the source as
  a quote block with the location and a link to the URL. Section "Links": table Target, Direction, Mechanism, Band,
  Rationale, Status, with the evidence quote under the rationale. Target is the node name linking to
  `#/taxonomy/graph/<taxonomy_id>/<taxonomy_version>/<node_id>` followed by `<taxonomy_id> v<version>`, or
  `<scheme> <code> · <label>`. A user with `approver` sees Approve and Reject on proposed links (Reject asks for a
  reason); on their own proposals both are disabled with the title `You proposed this link`. Button "Add link" opens a
  form: target type, then taxonomy + version + node (a select of the version's approved and proposed nodes of the four
  kinds) or scheme + code, then direction, mechanism, band, rationale, evidence URL, quote and location. Section
  "Impact": a nodes table (Node, Theme, Step, Direction, Mechanism, Band) and a companies table (Company, Through,
  Direction, Band, Share), Through being the node name or `<scheme> <code>`, Share as in the ledger (`34 %`, `20–45
  %`, `—`), one row per company with its first hit and `+<n> more` when it has more. Company names link to
  `#/companies/<company_id>`. Empty impact text `No approved links yet.`; with approved links but no company hits the
  companies part reads `No companies exposed to these nodes yet.`
- **Company Ledger, Activities tab**: a section "Drivers" after "Theme exposures": table Driver, Kind, Through,
  Direction, Mechanism, Band, Share, one row per hit; Driver links to the driver page. Not shown without hits. The
  ledger route `GET /api/companies/{ref}/ledger?tab=activities` gains `content.drivers`, the `drivers` list of
  `GET /api/companies/{ref}/drivers`, filled by the ledger router (Decision 10); OpenAPI and `schema.gen.ts` are
  regenerated. The
  tab's empty text shows only when all its sections are empty.
- Existing table, form and panel styles; Marine and Schneeweiß both; no new colours. Direction `negative` and band are
  words, not colours alone.

### Slice 4: tracking

- `theme_tracking.build_week` also counts drivers that have keywords and at least one approved link: per driver,
  `mention_count` (texts matched by Decision 9), `share` (`mention_count` / the week's text count, as themes),
  `source_counts` (as themes) and `evidence`: up to 5 entries, newest first as themes, each `{content_hash, title,
  url, published_at, keyword, snippet}` (`keyword` the driver's first keyword that matches, `snippet` as themes). The
  week document gains `"drivers": {<driver_id>: {...}}` for every counted driver (also with `mention_count` 0); a
  week without counted drivers has `"drivers": {}`. Themes in the document are unchanged. With no tracked theme the
  run still fails `no tracked themes`, as today.
- `GET /api/drivers` and `GET /api/drivers/{id}` records gain `trend`: `null` when no stored week has the driver, else
  `{flag, share, history}` where `flag` and `share` come from `trend_of` over all stored weeks (a week without the
  driver counts as 0) with `source_entropy` of the latest week's `source_counts`, and `history` is the last
  `HISTORY_SCANS` weeks as `{period, mention_count, share}`, as a theme's history.
- New `driver_query_groups(settings) -> list[tuple[str, list[str]]]`: per counted driver, sorted by `driver_id`, its
  keywords without the terms an earlier group kept (theme groups included, ignoring case), cut to
  `theme_tracking_max_terms_per_query`; empty groups dropped. `theme_tracking.query_groups` (exported as
  `tracked_query_groups` and registered as the radar's query-terms hook; still `list[list[str]]`) returns the theme
  groups followed by these groups' terms, cut to `theme_tracking_max_queries` in total; with
  `theme_tracking_query_terms_per_activity <= 0` it returns `[]` as today. The driver groups kept are the first
  `theme_tracking_max_queries` minus the number of theme groups (none when that is 0 or less). `arp theme-tracking
  terms` prints the theme lines, then one line `driver <driver_id>: t1 OR t2` per kept driver group (labels from
  `driver_query_groups`), then the summary line `queries: N, terms: M` counting both.
- `arp theme-tracking run`'s line gains `, <d> drivers matched` where `d` is the number of counted drivers with
  `mention_count > 0`; the part is left out when `d` is 0.
- The drivers list gains a column Trend showing the flag word (`new`, `accelerating`, `rising`, `steady`, `cooling`,
  `quiet`) or `—`.

## Earlier rows this spec changes

Slice 1 (ontology counts):

- `GET /api/semantic/ontology` and describe-ontology gain the entity `Driver` (22 → 23 entity kinds) and 5 `AFFECTS`
  entries (45 → 50 relation kinds). Every row or test that pins these counts changes by these numbers, among them
  the counts in `ontology-context`'s "Earlier rows" prose and `tests/test_semantic_layer.py` (`== 22` → 23, `== 45` →
  50; in `test_existing_relations_keep_their_entries` `len(old) == 18` → 19, the dict being keyed by kind) and
  `tests/test_semantic_query.py` (`== 22` → 23).

Slice 2 (`driver_impact` added to the catalog, sorted by id after `describe_ontology`):

- Every row and repo test that lists the `sandbox` lane or counts catalog entries gains `driver_impact`
  (`agent-register` AC-13 as restated by `ontology-context`, `agent-strata-reads` AC-1, `agent-semantic-layer-ontology`
  AC-66, `agent-catalog-python-code-mode` AC-5; `tests/test_agent_catalog.py` (19 → 20 entries, sandbox 12 → 13, its
  index slices shift by one), `tests/test_capabilities.py` (its `SANDBOX` list), `tests/test_semantic_openapi_sdk.py`,
  `tests/test_sandbox_tools.py`). Agents whose selector is `lane:sandbox` (`arp/runtime/platform_agents.py`) list
  `driver_impact` in `GET /api/agents`. The builder lists each changed test in the PR; the test-writer updates the
  holdout rows when slice 2 merges.

Slice 3:

- `stewardiq-navigation-design` AC-21 (`frontend/tests/stewardiqNav.test.ts`, its copied rdLab `screens` list) gains
  `["#/drivers", "Drivers"]` after `#/valueChain`.
- `rd-lab-stepper` AC-50 (the More group gains `Drivers` after Value Chain Explorer) and AC-51 (the sidebar link list
  gains `Drivers` after `Value Chain Explorer`).
- The test-writer updates the holdout twins of these rows when slice 3 merges.

Slice 4:

- `theme-tracking` AC rows that compare a whole week document gain `"drivers": {}` when no driver is counted; rows
  that compare `arp theme-tracking terms` output are unchanged when no driver is counted.

## Must not change

- The theme graph: node kinds, edge relations, its review queue and `trace` (AC-44, AC-45).
- `company_theme_exposures`, `theme_node_codes` and their APIs (AC-46).
- Theme tracking output when no driver has keywords and an approved link (AC-47).
- `traverse_relations` relations and the skills' capability lists (AC-48).

## Non-goals

- No price, valuation or earnings effect, and no single impact score.
- No automatic driver detection by a model; drivers are entered by people or imported from reviewed files.
- No stage history, no copy of links to a new taxonomy version, no driver-to-driver links.
- The pilot content (about ten drivers for the 20 start themes, with quotes) is a data task in `arp-demo-data` after
  slice 1, not part of this spec's rows.

## Acceptance

Fixture words used below: taxonomy `T` v1 with a theme graph: theme node `th`, BusinessActivity `a1` and `a2`,
ProductTechnology `p1`, InputMaterial `m1`, all approved; approved edges `INCLUDES_ACTIVITY th → a1`, `PRODUCES a1 →
p1`, `INPUT_TO m1 → p1` and `PRODUCES a2 → m1` (so `a1` and `m1` are upstream of `p1`, and `a2` upstream of `m1`). Backbone imported (has `HS2022
7208.10` and `NACE2.1 27.11`). Users: analyst `U1`, approver `U2`, analyst `U3` without `approver`. Source object `S` =
`{"url":"https://eur-lex.europa.eu/x","quote":"q","location":"Art. 1"}`. Driver `D` = created by `POST /api/drivers
{"key":"cbam","kind":"regulation","title":"CBAM","jurisdiction":"EU","stage":"in_effect","source":S}` as `U1`.
Company `A` with an `include` exposure on `a1` (share 0.4) in finished run `R` on `T` v1; company `B` with an `include`
exposure on `a2` (share null) in finished run `R`. A theme run writes exposures only for BusinessActivity nodes, so the
test-writer may insert these rows (and `R`) directly into `runs` and `company_theme_exposures`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | a database at the previous head | `arp db upgrade`, then again | both exit 0; `to_regclass('drivers')` and `to_regclass('driver_links')` are not null | holdout |
| AC-1b | 1 | AC-1 done | read `information_schema.columns` for both tables | exactly the columns of the slice 1 tables, with those names | holdout |
| AC-2 | 1 | the upgraded database, a driver row | insert a link with `target` `node` and `scheme` set, then one with `band` `huge`, then one `approved` with `reviewed_by` = `proposed_by` | each insert fails with a check-constraint error | holdout |
| AC-3 | 1 | fresh app | the POST that creates `D` | 201; `driver_id` `drv_cbam`, `stage` `in_effect`, `keywords` `[]`, `created_by` U1, `updated_by` null | holdout |
| AC-4 | 1 | AC-3 done | the same POST again | 409; detail `driver exists` | holdout |
| AC-5 | 1 | fresh app | POST as AC-3 with `key` `CBAM!` | 422; detail `bad key` | holdout |
| AC-5b | 1 | fresh app | POST as AC-3 with `kind` `rumour` | 422; detail `unknown kind rumour` | holdout |
| AC-5c | 1 | fresh app | POST as AC-3 with `jurisdiction` `Europe` | 422; detail `unknown jurisdiction Europe` | holdout |
| AC-5d | 1 | fresh app | POST as AC-3 with `source.url` `http://x` | 422; detail `source needs url, quote and location` | holdout |
| AC-5e | 1 | fresh app | POST as AC-3 with `kind` `rumour` and `stage` `maybe` | 422; detail `unknown kind rumour` (kind checked first) | holdout |
| AC-5f | 1 | a user `V` with role `viewer` | `POST /api/drivers` as AC-3 as V | 403; no driver `drv_cbam` | holdout |
| AC-5g | 1 | fresh app | POST as AC-3 with `stage` `maybe` | 422; detail `unknown stage maybe` | holdout |
| AC-5h | 1 | fresh app | POST as AC-3 with a title of 201 characters | 422; detail `title must be 1 to 200 characters` | holdout |
| AC-5i | 1 | AC-3 done; user `V` with role `viewer` | `GET /api/drivers` as V, then `PATCH /api/drivers/drv_cbam {"stage":"ended"}` as V | first 200 with `drv_cbam`; then 403 and `stage` still `in_effect` | holdout |
| AC-5j | 1 | fresh app | `PATCH /api/drivers/drv_nope {"stage":"ended"}` | 404; detail `unknown driver` | holdout |
| AC-6 | 1 | AC-3 done | `PATCH /api/drivers/drv_cbam {"stage":"adopted","stage_date":"2023-05-10"}` as U3 | 200; `stage` adopted, `stage_date` `2023-05-10`, `updated_by` U3 | holdout |
| AC-6b | 1 | AC-3 done | `PATCH /api/drivers/drv_cbam {"kind":"policy"}` | 422; detail `kind cannot change` | holdout |
| AC-7 | 1 | AC-3 done | `POST /api/drivers/drv_cbam/links {"target":"node","taxonomy_id":"T","version":1,"node_id":"<m1>","direction":"negative","mechanism":"cost","band":"strong","rationale":"r","evidence":S}` as U1 | 201; `status` proposed, `proposed_by` U1, `node_name` m1's name, `node_kind` InputMaterial | holdout |
| AC-8 | 1 | AC-7 done | the same POST again | 409; detail `link exists` | holdout |
| AC-8b | 1 | AC-7 done | the AC-7 POST with `direction` `positive` | 201 (another direction is another link) | holdout |
| AC-9 | 1 | AC-3 done | AC-7's POST with `node_id` `<th>` | 422; detail `drivers attach to activities, products, materials and applications, not Theme nodes` | holdout |
| AC-9b | 1 | AC-3 done | AC-7's POST with `node_id` `nope` | 404; detail `unknown node` | holdout |
| AC-9c | 1 | AC-3 done | AC-7's POST with `version` 9 (no such version) | 404; detail `unknown taxonomy version` | holdout |
| AC-9d | 1 | AC-3 done | AC-7's POST with both `node_id` and `scheme` set | 422; detail `give taxonomy_id, version and node_id for a node, or scheme and code for a code` | holdout |
| AC-9e | 1 | AC-3 done; taxonomy `T` v9 exists without a graph | AC-7's POST with `version` 9 | 404; detail `no graph` | holdout |
| AC-9f | 1 | AC-3 done | AC-7's POST with `evidence.quote` `""` | 422; detail `evidence needs url, quote and location` | holdout |
| AC-10 | 1 | AC-3 done | `POST .../links {"target":"code","scheme":"HS2022","code":"7208.10","direction":"negative","mechanism":"cost","band":"medium","rationale":"r","evidence":S}` | 201; `code_label` the backbone label of `HS2022 7208.10` | holdout |
| AC-10f | 1 | AC-10 done | the AC-10 POST again | 409; detail `link exists` | holdout |
| AC-10b | 1 | AC-3 done | AC-10's POST with `scheme` `GICS` | 422; detail `GICS codes cannot be linked` | holdout |
| AC-10c | 1 | AC-3 done | AC-10's POST with `code` `9999.99` | 422; detail `unknown code HS2022 9999.99` | holdout |
| AC-10d | 1 | AC-3 done | AC-7's POST with `mechanism` `vibes` | 422; detail `unknown mechanism vibes` | holdout |
| AC-10e | 1 | AC-3 done | AC-7's POST with `rationale` `"  "` | 422; detail `a link needs a rationale` | holdout |
| AC-11 | 1 | AC-3 done; the AC-7 POST made as `U2` (an approver may propose) | `POST /api/drivers/links/review {"link_id":"<it>","decision":"approve","reason":""}` as U2 | 409; detail `a proposer cannot review their own link`; link still proposed | holdout |
| AC-12 | 1 | AC-7 done | the same review as U2 | 200; `status` approved, `reviewed_by` U2 | holdout |
| AC-12b | 1 | AC-12 done | the same review again as U2 | 409; detail `already approved` | holdout |
| AC-12c | 1 | AC-12 done | review `{"decision":"reject","reason":"wrong"}` as U2, then `approve` | first 200 with `status` rejected and `review_reason` `wrong`; then 409 `already rejected` | holdout |
| AC-12d | 1 | AC-12c done | the AC-7 POST again | 201; a new `link_id`, `status` proposed | holdout |
| AC-13 | 1 | AC-7 done | review `reject` with reason `""` as U2 | 422; detail `reject needs a reason` | holdout |
| AC-13b | 1 | AC-7 done | the AC-12 review as U3 | 403; link still proposed | holdout |
| AC-13c | 1 | fresh app | review with `link_id` `drl_nope` as U2 | 404; detail `unknown link` | holdout |
| AC-14 | 1 | `T` v1 ratified; AC-3 done | AC-7's POST, then AC-12's review | 201, then 200 with `status` approved | holdout |
| AC-15 | 1 | AC-12 and AC-10 done (one approved, one proposed link) | `GET /api/drivers` and `GET /api/drivers/drv_cbam` | the list record has `links_approved` 1, `links_proposed` 1; the detail has 2 links, the approved one first | holdout |
| AC-15b | 1 | drivers with titles `b`, `A`, `c` | `GET /api/drivers` | titles in order `A`, `b`, `c` | holdout |
| AC-15c | 1 | fresh app | `GET /api/drivers/drv_nope` | 404; detail `unknown driver` | holdout |
| AC-15d | 1 | `D` and a driver `drv_ira` (kind `policy`, jurisdiction `US`, stage `in_effect`) | `GET /api/drivers?jurisdiction=US` | exactly `drv_ira` | holdout |
| AC-15e | 1 | `D` only | `GET /api/drivers?kind=market` | 200; `[]` | holdout |
| AC-16 | 1 | a folder F with `01_cbam.json` (`D`'s POST body plus `links`: AC-7's and AC-10's bodies) and `02_nzia.json` (key `nzia`, kind `regulation`, title `NZIA`, jurisdiction `EU`, stage `adopted`, source `S`, `links`: one body like AC-7's but `mechanism` `vibes`) | `arp drivers import F --by U1` | exit 0; stdout lines `01_cbam.json: drv_cbam created, 2 links proposed, 0 skipped`, `02_nzia.json: drv_nzia created, 0 links proposed, 1 skipped`, `imported 2 drivers (0 already present), 2 links proposed, 1 skipped`, `skipped: 02_nzia.json link 1: unknown mechanism vibes` | holdout |
| AC-16b | 1 | AC-16 done | the same command again | exit 0; stdout lines in order `01_cbam.json: drv_cbam already present, 0 links proposed, 2 skipped`, `02_nzia.json: drv_nzia already present, 0 links proposed, 1 skipped`, `imported 0 drivers (2 already present), 0 links proposed, 3 skipped`, then 3 `skipped:` lines (the two for `01_cbam.json` with detail `link exists`); still 2 links on `drv_cbam` | holdout |
| AC-16c | 1 | folder F2 with `01_ok.json` (valid) and `02_bad.json` whose `kind` is `rumour` | `arp drivers import F2 --by U1` | exit 1; stderr `02_bad.json: unknown kind rumour`; `drv_ok` exists, no `drv_bad` | holdout |
| AC-16d | 1 | no folder `nope` | `arp drivers import nope --by U1` | exit 1; stderr `no folder nope` | holdout |
| AC-17 | 1 | AC-16 done | `arp drivers list` | exit 0; stdout exactly two lines, `drv_cbam regulation EU in_effect 0/2 CBAM` then `drv_nzia regulation EU adopted 0/0 NZIA` | holdout |
| AC-17b | 1 | AC-16 done and `drv_ira` as AC-15d | `arp drivers list --kind policy` | exit 0; stdout exactly one line, the `drv_ira` line | holdout |
| AC-18 | 1 | fresh app | describe-ontology | entity `Driver` (key `driver_id`, store `drivers`); 5 `AFFECTS` entries from `Driver` to `BusinessActivity`, `ProductTechnology`, `InputMaterial`, `Application`, `Sector`, attributes `["direction","mechanism","band","status"]`, store `driver_links`, optional false, available true, family null | holdout |
| AC-19 | 1 | the link state model | any sequence of propose, approve and reject | `D1`: a rejected link never changes status | unit |
| AC-19b | 1 | the link state model | any sequence | `D2`: at most one non-rejected link per driver, target and direction | unit |
| AC-19c | 1 | the link state model | any sequence | `D3`: every approved link has `reviewed_by` different from `proposed_by` | unit |
| AC-20 | 2 | `D` with one approved link to `p1`, `positive`, `demand`, `strong` | `GET /api/drivers/drv_cbam/impact` | `nodes` exactly: `p1` step 0 via node band strong; `a1` step 1 via flow band medium; `m1` step 1 via flow band medium; `a2` step 2 via flow band weak (all upstream of `p1`, Decision 5); all `positive`, `demand` | holdout |
| AC-21 | 2 | `D` with one approved link to `m1`, `negative`, `cost`, `strong` | the impact call | `nodes` exactly `m1` (step 0, strong) and `p1` (step 1, medium, via flow); `a1` and `a2` absent (they are not downstream of `m1`) | holdout |
| AC-22 | 2 | as AC-21 but band `medium` | the impact call | `nodes` exactly `m1` (medium) and `p1` (step 1, weak) | holdout |
| AC-22b | 2 | as AC-21 but band `weak` | the impact call | `nodes` exactly `m1` | holdout |
| AC-22c | 2 | as AC-20 but mechanism `competition` | the impact call | `nodes` exactly `p1` | holdout |
| AC-22d | 2 | `D` with one approved link to `p1`, `negative`, `cost`, `strong`; Application `ap1` and approved edges `USED_IN p1 → ap1` and `CONTRIBUTES_TO ap1 → th` | the impact call | `nodes` exactly `p1` (step 0, strong) and `ap1` (step 1, medium, via flow); no entry for `th` (it would be step 2, weak) | unit |
| AC-23 | 2 | AC-20's link plus a second approved link to `a1`, `positive`, `demand`, `medium` | the impact call | exactly one `a1` entry: band medium, step 0, via node (equal band, smaller step wins) | holdout |
| AC-23b | 2 | AC-20's link plus an approved link to `m1`, `negative`, `cost`, `weak` | the impact call | `m1` has two entries: `positive` medium step 1 and `negative` weak step 0 | holdout |
| AC-24 | 2 | AC-20 with companies `A` and `B` | the impact call | `companies`: `A` first (hit on `a1`, band medium, step 1, share 0.4, source exposure, run `R`), then `B` (hit on `a2`, band weak, step 2, share null); `companies_more` 0 | holdout |
| AC-24b | 2 | as AC-24, but `B`'s exposure on `a2` is `exclude` | the impact call | `companies` exactly `A` | holdout |
| AC-25 | 2 | `m1` has an approved `theme_node_codes` row `HS2022 7208.10`; `D` has one approved code link `HS2022 7208.10`, `negative`, `cost`, `medium`; company `C` has a current classification `HS2022 7208.10` share_pct 30 | the impact call | `nodes`: `m1` step 0 via code, `p1` step 1 via flow band weak; `companies` contains `C` with one hit `source` classification, `scheme` HS2022, `code` 7208.10, `share` 0.3, `step` 0 | holdout |
| AC-25b | 2 | as AC-25, plus `T` v2 created from v1 whose `m1` also has an approved code row `HS2022 7208.10` | the impact call | `nodes` has `m1` twice via code, once with `taxonomy_version` 1 and once with 2 | holdout |
| AC-26 | 2 | `T` v1 a draft; AC-20's link; then as U2 the approved edges `PRODUCES a1 → p1` and `INPUT_TO m1 → p1` rejected, then `p1` rejected | the impact call | `nodes` `[]`, `companies` `[]` | holdout |
| AC-26b | 2 | `D` with only a proposed link | the impact call | 200; `nodes` `[]`, `companies` `[]` | holdout |
| AC-26c | 2 | AC-20's link on `T` v1, then `T` v2 initialised from v1 | `GET /api/drivers/drv_cbam` and the impact call | the driver lists only the v1 link; every `nodes` entry has `taxonomy_version` 1 (Decision 4) | holdout |
| AC-27 | 2 | AC-24's state | `GET /api/companies/<A>/drivers` | `drivers` exactly one entry `drv_cbam` with one hit on `a1` | holdout |
| AC-27b | 2 | a company with no hits | `GET /api/companies/<it>/drivers` | 200; `drivers` `[]` | holdout |
| AC-27c | 2 | fresh app | `GET /api/companies/nope/drivers` | 404; detail `Company not found` | holdout |
| AC-27d | 2 | AC-24's state plus driver `drv_aaa` (title `AAA`) with an approved link to `a1`, `positive`, `demand`, `weak` | `GET /api/companies/<A>/drivers` | `drivers` in order `drv_cbam` (first hit medium), `drv_aaa` (weak) | holdout |
| AC-28 | 2 | AC-24's state | `POST /api/semantic/query/driver-impact {"driver_id":"drv_cbam"}` | 200; `nodes` and `companies` equal AC-24's; `provenance` present | holdout |
| AC-28b | 2 | fresh app | the route with `{}` | 422; detail `give driver_id or company_id` | holdout |
| AC-28c | 2 | fresh app | `GET /api/capabilities` | an entry `driver_impact`, lane `sandbox`, effect `read`, domain `platform`; 13 entries in the `sandbox` lane | holdout |
| AC-28d | 2 | AC-24's state, company `A` restricted | `POST /api/semantic/query/driver-impact {"driver_id":"drv_cbam"}` | `provenance.restricted_issuers` lists `A`; `A` is still in `companies` | holdout |
| AC-28e | 2 | fresh app | the route with `{"company_id":"00000000-0000-0000-0000-000000000000"}`, then with `{"driver_id":"drv_nope"}` | first 404 with detail `unknown company 00000000-0000-0000-0000-000000000000`; then 404 with detail `unknown driver` | holdout |
| AC-28f | 2 | AC-24's state | `POST /api/semantic/query/driver-impact {"company_id":"<A>"}` | 200; `drivers` equal AC-27's | holdout |
| AC-28g | 2 | AC-24's state; an execution token for `driver_impact` minted for a viewer (`sandbox.mint_token(["driver_impact"], <viewer>)`, as `tests/test_ontology_context.py` does for `ontology_context`) | `POST /api/sandbox/tools/driver_impact {"driver_id":"drv_cbam"}` with `Authorization: Bearer <token>` | 200; `nodes` and `companies` equal AC-24's | holdout |
| AC-29 | 2 | no fixture companies; exactly 210 companies with include exposures on `a1` and none on `a2`; AC-20's link | the impact call | 200 entries in `companies`, `companies_more` 10 | unit |
| AC-30 | 3 | the app with AC-16's import and AC-12's review done; logged in as U2 | open `#/drivers` | a table row `CBAM`, `regulation`, `EU`, `in_effect`, links `1 approved · 1 proposed`; the Theme Lab sidebar group "More" lists "Drivers" after "Value Chain Explorer" | evaluator |
| AC-31 | 3 | as AC-30 (the approved link is AC-7's: `m1`, negative, cost, strong) | click `CBAM` | the page shows the source quote with location and link; the Links table has 2 rows, the approved one first, its Target `<m1 name> T v1` linking to `#/taxonomy/graph/T/1/<m1>`; Impact nodes `m1` (strong, step 0) and `p1` (medium, step 1); the Impact companies part shows `No companies exposed to these nodes yet.` | evaluator |
| AC-31b | 3 | AC-30's state plus `drv_ira` (policy) | on `#/drivers` choose Kind `policy` | the table shows only `drv_ira`'s row | evaluator |
| AC-31c | 3 | AC-24's state (AC-20's link approved, `A` and `B` inserted as in the fixture) | open `#/drivers/drv_cbam` | the Impact companies table has rows in order `A` (through `a1`'s name, positive, medium, `40 %`) and `B` (through `a2`'s name, positive, weak, `—`) | holdout |
| AC-32 | 3 | as AC-30, logged in as U2, one link proposed by U1 | on the driver page click Approve on that link, then reload | the link shows `approved`; after reload still approved; `GET /api/drivers/drv_cbam` has it approved with `reviewed_by` U2 | holdout |
| AC-32b | 3 | a link proposed by U2, logged in as U2 | open the driver page | Approve and Reject on that link are disabled with title `You proposed this link` | holdout |
| AC-32c | 3 | as AC-32 with another link proposed by U1 | click Reject on it, enter reason `wrong`, confirm; reload | the link shows `rejected`; `GET /api/drivers/drv_cbam` has it with `review_reason` `wrong` | holdout |
| AC-33 | 3 | logged in as U1 on `#/drivers/drv_cbam` | click "Add link", choose node, `T` v1, `a2`, positive, demand, weak, rationale and evidence, save; reload | a new proposed link to `a2` in the table; after reload it is still there | holdout |
| AC-33b | 3 | logged in as U1 on `#/drivers` | click "New driver", fill key `nzia2`, kind `regulation`, title `NZIA 2`, jurisdiction `EU`, stage `adopted`, source URL `https://eur-lex.europa.eu/y`, quote `q`, location `Art. 2`; save; reload `#/drivers` | after save the page is `#/drivers/drv_nzia2`; after reload the list has a row `NZIA 2` | holdout |
| AC-34 | 3 | fresh app with no drivers | open `#/drivers` | text `No drivers yet. Import a folder with arp drivers import.` | holdout |
| AC-35 | 3 | AC-24's state | open `#/companies/<A>?tab=activities` | a section "Drivers" with one row: `CBAM`, `regulation`, `a1`'s name, `positive`, `demand`, `medium`, `40 %` | holdout |
| AC-35b | 3 | a company with exposures and no driver hits | its Activities tab | no "Drivers" section | holdout |
| AC-36 | 3 | the pages at 1440 and 390 px in Marine and Schneeweiß | the evaluator looks at list, driver page and ledger section | no horizontal page scroll at 390 px (tables scroll in their box), text readable, direction and band legible as words | evaluator |
| AC-37 | 4 | tracked theme as in `theme-tracking`; `D` with `keywords` `["carbon border adjustment"]` and one approved link; week W has 4 texts, 2 containing `carbon border adjustment` with different `published_at` | `arp theme-tracking run --period W` | exit 0; the stored document for W has `drivers.drv_cbam.mention_count` 2, `share` 0.5, `evidence` with 2 entries, newer first, each `keyword` `carbon border adjustment`; the stdout line is the line `main` prints for the themes followed by `, 1 drivers matched` | holdout |
| AC-38 | 4 | as AC-37 but `D` has no approved link | the same command | the stored document has `"drivers": {}`; the stdout line has no `drivers matched` part | holdout |
| AC-38b | 4 | as AC-37 but no text contains the keyword | the same command | `drivers.drv_cbam.mention_count` 0; the stdout line has no `drivers matched` part | holdout |
| AC-39 | 4 | AC-37 done, W the only stored week | `GET /api/drivers/drv_cbam` | `trend.flag` `new`; `trend.history` exactly `[{"period": W, "mention_count": 2, "share": 0.5}]` | holdout |
| AC-40 | 4 | as AC-37 | `arp theme-tracking terms` | the theme lines as on `main`, then the line `driver drv_cbam: carbon border adjustment`, then the summary line with `queries` and `terms` one higher than on `main` | holdout |
| AC-41 | 4 | as AC-37 | `query_groups(settings)` | the theme groups as before, then `["carbon border adjustment"]` | unit |
| AC-42 | 4 | as AC-37, `theme_tracking_max_queries` equal to the number of theme groups | `query_groups(settings)` | no driver group | unit |
| AC-42b | 4 | as AC-41, plus a tracked theme whose first seed keyword is `Carbon Border Adjustment` | `query_groups(settings)` | no driver group (its only term is already kept, case ignored) | unit |
| AC-43 | 4 | AC-37 done | open `#/drivers` | the CBAM row's Trend cell reads `new` | evaluator |
| AC-44 | 1, 2 | a theme graph with proposed and approved items | `GET /api/theme-graph/T/1/trace?node=<p1>&direction=both&depth=2` and `/queue` | equal the responses recorded on `main` before slice 1 for the same fixture, ignoring generated ids and `*_at` timestamps | holdout |
| AC-45 | 1 | fresh app | describe-ontology | every entity and relation entry present on `main` before slice 1 is unchanged | holdout |
| AC-46 | 1, 2 | the `ontology-context` fixtures | `GET /api/theme-graph/T/1/codes` and `GET /api/companies/<A>/ledger?tab=activities` | equal the responses recorded on `main` before slice 1, ignoring generated ids and `*_at` timestamps, except the ledger's new `content.drivers` key after slice 3 | holdout |
| AC-47 | 4 | tracked themes, no driver with keywords and an approved link | `arp theme-tracking run --period W` | the stored document equals the one `main` before slice 4 writes for the same texts, ignoring `tracked_at`, plus `"drivers": {}`; stdout equal | holdout |
| AC-48 | 2 | fresh app | `GET /api/capabilities` and `GET /api/agent/skills` | `traverse_relations` still names exactly `SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO`; no skill lists `driver_impact` | holdout |
