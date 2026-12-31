# Ontology in three layers: what things are, where they live, which rules hold

Status: Approved 2026-12-30 by the owner ("Freigeben und bauen", decision card on PR 1427 at dbbdf537).
Slug: `ontology-three-layers`
Risk: every slice is `risk:normal`. No Alembic revision, no new dependency, no write to stored data.
Size: `M`, three slices, one PR each, in this order. Each PR says `Spec: ontology-three-layers` and has a `Rows:` line with single ids.

## Summary

ARP already lists its kinds of things and their relations in `backend/arp/platform/semantic/ontology.py`. The agents read
that list. The review of 30 December 2026 (https://claude.ai/artifact/8dgwR9WjMyGVTTzHVH5a3C) compared it with the three
layers OWL (what things are), R2RML (where they live) and SHACL (the rules) and found three gaps: things such as fields,
people and bills of materials are missing, some storage places are wrong and nothing tests them, and there are rules only
for the theme graph. The owner chose "Alle drei Schichten in ARP ergänzen".

After this change one description in code says, for each kind, what it is in one sentence and which SQL query reads it.
A test runs every query against the real schema. `arp ontology check` counts the stored rows that break a rule, and
`arp ontology export` writes the three layers as standard files. Users of it: the agents (through `describe_ontology`),
the data team (the check) and anyone who loads ARP's model into another tool (the export).

## Decisions

1. **Postgres stays the only store** (ADR 0003). No triple store, SPARQL endpoint or reasoner. OWL, R2RML and SHACL are
   written from the code, never read back.
2. **The storage place of a kind or relation is one SQL query.** It is what R2RML calls an R2RML view, it needs no format
   of our own for joins, and a test can run it.
3. **`key`, `store` and `attributes` in the API keep their meaning**: the names agents see. The real columns are in the
   query. So `Company` keeps the key `company_uuid` although the column is `companies.id`.
4. **The check only reads and reports.** It changes no row and blocks nothing. Correcting a finding is a data change
   and needs the owner's OK as always.
5. **The queries are not in the API answer.** Agents cannot run SQL on the database, so the text would only cost tokens.

## Non-goals

- A screen for the findings. It would need a prototype first; the command comes before it.
- Running the check on a schedule or in CI against real data.
- Correcting the findings of the first run.
- New capabilities for agents to read the new kinds, or new `traverse_relations` relations.
- Scorecards: their results name companies only inside a JSON payload, so no relation can be described yet.
- Connecting `transition_ontology.yaml`, and changing `arp theme-graph export` or `check`.
- An export of the data itself. The files describe the model; the mapping file lets a tool read the data.

## Slice 1: things and storage places

### Definitions

`EntitySpec` and `RelationSpec` get a required field `definition: str`. `describe_ontology` and
`GET /api/semantic/ontology` return it. `compact_skeleton()` does not print definitions. The texts:

| Kind | Definition |
|---|---|
| `Company` | A company ARP keeps in its company list, with one id across all sources. |
| `Sector` | One code of an official classification, such as NACE 2.1 or GICS. |
| `Security` | A share, bond or other instrument that a portfolio can hold. |
| `Portfolio` | A named set of holdings, such as a fund. |
| `Holding` | The position of one portfolio in one security on one date. |
| `Fact` | One value of one field for one company and period, with its status and source. |
| `Document` | A stored source document, such as an annual report or a filing. |
| `TransitionBarrier` | One fact about what hinders a low-carbon technology in one region. |
| `ThemeDossier` | The file that collects the research on one investment theme. |
| `EmergingThemeCandidate` | A possible new theme that a radar run found in news and filings. |
| `Taxonomy` | One version of the definition of a theme: its activities and their criteria. |
| `BusinessActivity` | Something companies do that belongs to a theme, such as making battery cells. |
| `ThemeResearchNote` | The written result of one research round on a theme. |
| `ValueChainSector` | One sector of one region in the EXIOBASE input-output tables. |
| `Engagement` | A dialogue with one company about one topic, with its goal and stage. |
| `VoteMeeting` | One shareholder meeting with its agenda items and votes. |
| `Run` | One execution of a pipeline, with its settings, status and cost. |
| `Theme` | The root of a theme graph: the investment theme itself. |
| `SubTheme` | A part of a theme that groups activities. |
| `ProductTechnology` | A product, technology or service in a theme's value chain. |
| `InputMaterial` | A raw or processed material that products need. |
| `Application` | A use of products that creates their demand, such as electric vehicles. |
| `Driver` | An outside cause, such as a law, that helps or hurts a part of a theme. |
| `Field` | A defined measure, such as Scope 1 emissions, with its unit and meaning. |
| `Person` | A director or officer named in a company's filings. |
| `GroupEntity` | A legal entity that belongs to a company's group but is not in the company list. |
| `BillOfMaterials` | The materials and costs that go into one unit of a product. |
| `ImpactPool` | A group of green bonds whose impact the issuer reports together. |
| `VotingFund` | A fund whose votes at shareholder meetings are on record. |
| `Calculation` | A formula that computes a field from other fields. |

The last seven are new. Relations (a relation with several pairs has the same text on every entry):

| Relation | Definition |
|---|---|
| `HELD_IN` | The portfolio holds the security on a date. |
| `ISSUES` | The company issued the security. |
| `HAS_FACT` | The fact is about the company. |
| `CITES` | The fact's value is quoted from the document. |
| `EXPOSED_TO_THEME` | The company was found to take part in the theme. |
| `EXPOSED_TO_NODE` | The company was checked for one activity of a theme, with the verdict. |
| `SUPPLIES_TO` | The first company supplies the second. |
| `PPA_SUPPLIES_TO` | The first company sells power to the second under a long-term contract. |
| `PARENT_OF` | The first company owns the second. |
| `FLOWS_TO` | The first sector delivers to the second. |
| `IN_SECTOR` | The company belongs to the sector. |
| `CLASSIFIED_AS` | The official code describes the theme graph node. |
| `SUBJECT_TO_BARRIER` | The barrier applies to the company's sector and region. |
| `ORIGINATED_FROM` | The dossier began with this radar candidate. |
| `DEFINED_BY` | The dossier uses this version of the theme's definition. |
| `HAS_RESEARCH_NOTE` | The note belongs to the dossier. |
| `HAS_ENGAGEMENT` | The dialogue is with the company. |
| `HAS_VOTE_MEETING` | The meeting is the company's. |
| `HAS_SUBTHEME` | The theme contains the sub-theme. |
| `INCLUDES_ACTIVITY` | The activity is part of the theme or sub-theme. |
| `PRODUCES` | The activity makes the product or material. |
| `PROVIDES_SERVICE` | The activity delivers the service. |
| `USES_TECHNOLOGY` | The first needs the technology to work. |
| `INPUT_TO` | The material goes into the product or into the other material. |
| `COMPONENT_OF` | The first product is a part of the second. |
| `PROCESSED_INTO` | The first material is processed into the second. |
| `USED_IN` | The product is used in the application. |
| `ENABLES` | The product makes the application or other product possible. |
| `CONTRIBUTES_TO` | The application advances the theme or sub-theme. |
| `DRIVES_DEMAND_FOR` | More of the first means more demand for the second. |
| `SUBSTITUTES_FOR` | The first product can replace the second. |
| `DISPLACED_BY` | The first loses its market to the second. |
| `REDUCES_NEED_FOR` | More of the application means less need for the product. |
| `THREATENED_BY` | The application endangers the activity. |
| `DEPENDS_ON` | The first activity cannot continue without the second. |
| `AFFECTS` | The driver helps or hurts the node or sector. |
| `MEASURES` | The fact is a value of the field. |
| `HAS_ROLE_AT` | The person is a director or officer of the company. |
| `HAS_GROUP_ENTITY` | The legal entity belongs to the company's group. |
| `HAS_BILL_OF_MATERIALS` | The bill of materials describes the product. |
| `HAS_COMPONENT` | The bill of materials lists the product or material. |
| `HAS_IMPACT_POOL` | The company reports the pool's impact. |
| `FINANCED_BY` | The bond's money pays for the pool's projects. |
| `VOTES_AT` | The fund voted at the meeting. |
| `COMPUTES` | The formula gives values of the field. |

### New entries

| Kind | key | store | workspaces |
|---|---|---|---|
| `Field` | `field_id` | `fields + field_definitions` | `All` |
| `Person` | `sec_number` | `people` | `Data Hub` |
| `GroupEntity` | `id` | `group_entities` | `Data Hub` |
| `BillOfMaterials` | `bom_id` | `boms, bom_lines` | `R&D Lab` |
| `ImpactPool` | `pool_id` | `impact_pools` | `Argus` |
| `VotingFund` | `fund_id` | `vote_funds` | `StewardIQ` |
| `Calculation` | `calculation_id` | `calculations` | `Argus` |

They follow `Driver` in this order. The new relations follow `HAS_VOTE_MEETING`, before the theme graph entries, all
with `optional=false`, `available=true`, `family=null`:

| Relation | From → To | attributes | store |
|---|---|---|---|
| `MEASURES` | Fact → Field | | `company_facts` |
| `HAS_ROLE_AT` | Person → Company | `role, title, first_on, last_on, left_on` | `person_roles` |
| `HAS_GROUP_ENTITY` | Company → GroupEntity | `source, first_on, last_on` | `group_entities` |
| `HAS_BILL_OF_MATERIALS` | ProductTechnology → BillOfMaterials | | `boms` |
| `HAS_COMPONENT` | BillOfMaterials → ProductTechnology; BillOfMaterials → InputMaterial | `low, central, high, unit, year, status` | `bom_lines` |
| `HAS_IMPACT_POOL` | Company → ImpactPool | | `impact_pools` |
| `FINANCED_BY` | ImpactPool → Security | `relation` | `impact_pool_bonds` |
| `VOTES_AT` | VotingFund → VoteMeeting | | `vote_meeting_funds` |
| `COMPUTES` | Calculation → Field | | `calculations` |

That makes 30 kinds and 60 relation entries (today 23 and 50). The theme graph keeps its 25 entries, 22 of them available.

### Corrected entries

- `TransitionBarrier.key`: `(code, region, fact)`.
- `SUBJECT_TO_BARRIER.store`: `derived: company sector and region + barrier_facts`.
- `ISSUES.store`: `securities + security_resolutions`.

Every other existing entry changes only by gaining `definition`.

### Storage queries

New module `backend/arp/platform/semantic/ontology_storage.py`. It holds constants only (SQL text, no database import),
so it may live in `platform`. Two lookups: per `EntityKind`, and per relation entry `(kind, from, to)`.

- A **kind** has `key: tuple[str, ...]` (column names), `attributes: tuple[str, ...]` and `sql`, a `SELECT` whose columns
  are exactly `key + attributes`, one row per thing, no key column null.
  An empty text in an attribute is returned as null (`nullif(…, '')`), so the check and the exported rules agree.
- A **relation entry** has `calculated: tuple[str, ...]` and `sql`, a `SELECT` whose columns are `from_<key column>` for
  each key column of the from-kind, `to_<key column>` for each of the to-kind, and one per attribute of the entry. An
  attribute that no column holds is left out and named in `calculated`.
- Something not in Postgres, or found only by code, has `sql = None` and `not_stored: str`, one sentence saying where it is.
  These are, and only these: `ThemeDossier`, `EmergingThemeCandidate`, `ThemeResearchNote`, `ValueChainSector`,
  `ORIGINATED_FROM`, `DEFINED_BY`, `HAS_RESEARCH_NOTE`, `FLOWS_TO`, `SUBJECT_TO_BARRIER`.

Kinds:

| Kind | key columns | attributes | Rows from |
|---|---|---|---|
| `Company` | `id` | `name, country, sector, official_id` | `companies`; `official_id` = one current (`valid_to is null`) `company_identifiers.value` of scheme `LEI`, `ISIN`, `CIK` or `TICKER`, in this order of preference, then the smallest value |
| `Sector` | `scheme, code` | | `backbone_codes` union `company_classifications` (GICS codes are only in the second) |
| `Security` | `security_id` | `isin, name` | `securities` |
| `Portfolio` | `portfolio_id` | `name` | `portfolios` |
| `Holding` | `id` | `portfolio_id, security_id, as_of_date` | `holdings` of kind `portfolio` (an index has no `portfolios` row) |
| `Fact` | `id` | `period_end, basis, status, valid_from, valid_to, unit, source_id, undecided` | `company_facts` joined to `field_observations` on `observation_id`; `unit` = `company_facts.canonical_unit`, `source_id` = `field_observations.source_id`, `undecided` = `uncertain` for a fact of a `theme:` field with that verdict, else null |
| `Document` | `doc_id` | `title, doc_type` | `documents` |
| `TransitionBarrier` | `code, region, fact` | | distinct rows of `barrier_facts` |
| `Taxonomy` | `taxonomy_id, taxonomy_version` | `name` | `app_documents`, namespace `taxonomy_versions`, from `payload` |
| `BusinessActivity`, `Theme`, `SubTheme`, `ProductTechnology`, `InputMaterial`, `Application` | `taxonomy_id, taxonomy_version, node_id` | `name, status` | `theme_graph_nodes` of that `kind` |
| `Engagement` | `engagement_id` | `theme, status` | `stw_engagements` |
| `VoteMeeting` | `meeting_id` | `meeting_date` | `vote_meetings` |
| `Run` | `run_id` | `run_type, status` | `runs` |
| `Driver` | `driver_id` | `title, kind` | `drivers` |
| `Field` | `field_id` | `name, data_type, unit` | `fields` with its newest released row of `field_definitions`, else its newest row, else nulls |
| `Person` | `sec_number` | `name` | `people` |
| `GroupEntity` | `id` | `name, country, lei` | `group_entities` |
| `BillOfMaterials` | `bom_id` | `label` | `boms` |
| `ImpactPool` | `pool_id` | `name` | `impact_pools` |
| `VotingFund` | `fund_id` | `name` | `vote_funds` |
| `Calculation` | `calculation_id` | `name` | `calculations` where `removed_at is null` |

Relations (attributes come from the columns of the same name unless said otherwise):

| Relation | Rows from | Notes |
|---|---|---|
| `HELD_IN` | `holdings` of kind `portfolio` | `weight` = `weight_pct / 100.0` |
| `ISSUES` | `securities` (`company_uuid`) union `security_resolutions` (`company_uuid`) | rows with a company only |
| `HAS_FACT`, `MEASURES` | `company_facts` | |
| `CITES` | `value_citations` joined to `company_facts` on `observation_id` | |
| `EXPOSED_TO_THEME` | distinct company and taxonomy version of `company_theme_exposures` with verdict `include` | calculated: `layer, exposure_tier, revenue_share` |
| `EXPOSED_TO_NODE` | `company_theme_exposures` | |
| `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF` | `company_relations` of kind `supplier_of`, `ppa_supplier_of`, `parent_of`, subject → object | `SUPPLIES_TO.revenue_share` = `share_pct / 100.0` |
| `IN_SECTOR` | `company_classifications` where `valid_to is null` | |
| `CLASSIFIED_AS` | `theme_node_codes` joined to its node, one entry per node kind | |
| `AFFECTS` | `driver_links`: target `node` joined to its node, one entry per node kind; target `code` for `Sector` | |
| `HAS_ENGAGEMENT` | `stw_engagements` with a `company_uuid` | calculated: `commitments` |
| `HAS_VOTE_MEETING` | `vote_meetings` with a `company_uuid` | calculated: `items, decisions` |
| theme graph relations | `theme_graph_edges` joined to both nodes, one entry per pair | calculated: none |
| `HAS_ROLE_AT` | `person_roles` | |
| `HAS_GROUP_ENTITY` | `group_entities` | |
| `HAS_BILL_OF_MATERIALS` | `boms` | |
| `HAS_COMPONENT` | `bom_lines` with a `component_node_id`, joined to its `boms` row for the taxonomy version and to the node for its kind | |
| `HAS_IMPACT_POOL` | `impact_pools` | |
| `FINANCED_BY` | `impact_pool_bonds` | |
| `VOTES_AT` | `vote_meeting_funds` | |
| `COMPUTES` | `calculations` where `removed_at is null` | |

An activity of a taxonomy without a theme graph is not in the `BusinessActivity` query; the module says so in a comment.

After the API change: `export_openapi.py`, `npm run gen:api`, commit the generated files.

## Slice 2: the rules and `arp ontology check`

New package `backend/arp/domains/data_hub/ontology/`, exported through `arp.domains.data_hub.public`; new command group
`arp ontology` in `backend/arp/cli/ontology.py`. A rule is data: `id`, `level` (`violation` or `warning`), `kind`,
`message`, and either `needs` (at least one of these relations or attributes must be there) or
`not_matching` (attribute, regular expression, case ignored; a missing value never breaks it). The SQL of a rule is built from the storage
queries of slice 1. Rules, in this order:

| id | level | kind | Test | message |
|---|---|---|---|---|
| `fact_has_source` | violation | Fact | needs `CITES`, `source_id` or `undecided` (added 2026-12-31, the owner's card "Ja, ausnehmen": a theme verdict `uncertain` decided nothing it could cite; `include` and `exclude` without a source stay violations) | A fact names a document or a data source. |
| `fact_unit_plain` | violation | Fact | `unit` not matching `^in\s` | A unit is written without "in". |
| `field_has_definition` | violation | Field | needs `name` | A field has a definition. |
| `link_ends_exist` | violation | every relation entry with a query whose two kinds have queries | each end is a row of its kind's query | Both ends of a relation exist. |
| `company_has_official_id` | warning | Company | needs `official_id` | A company has an LEI, ISIN, CIK or ticker. |
| `company_has_sector` | warning | Company | needs `IN_SECTOR` or `sector` | A company has a sector. |

`arp ontology check [--examples N]` (`N` from 0, default 5) reads in one read-only transaction and prints one line per
rule in the table's order, then a total:

```
violation fact_has_source: 12 (10422, 10423, 10424, 10425, 10426, ...)
ok field_has_definition
warning company_has_sector: 996 (...)

14 violations, 1027 warnings
```

- Example keys are sorted ascending as text, the parts of a key joined by `/`. `, ...` follows when there are more than
  `N`. With `--examples 0` a line ends after the number.
- `link_ends_exist` counts relation rows with a missing end, once per row and entry; its example is
  `<RELATION> <from key> -> <to key>`.
- The totals add the numbers of the lines, with a blank line before them. They always say `violations` and `warnings`.
- Exit code 1 when there is a violation, else 0. Without a database, or with one that is not migrated, the command fails like every other
  command (the startup check in `arp/cli/__init__.py`).

On the data pack of 30 December 2026 the trial queries gave 12, 2, 0, 0, 31 and 996 and took under 3 seconds together.

## Slice 3: `arp ontology export`

`arp ontology export DIR` creates `DIR` when missing, writes three Turtle files, replacing files of the same name, and
prints `wrote <path>` for each. It needs the `rdf` extra, imported when the command runs, and no database: the
startup check in `arp/cli/__init__.py` lets it pass, also when the command runs in-process, but still stops `arp ontology check`.
The simplest way: the root callback skips the group `ontology`, and `check` runs the same check itself. Without the
extra it prints `ontology export needs the rdf extra: pip install "arp[rdf]"` to stderr and exits 1. Two runs of the same
code write identical files. Relations not in V1 are left out of all three files. Names are in the namespace `urn:arp:ontology:` that `arp theme-graph export` uses.

- `ontology.ttl` (OWL): one `owl:Class` per kind and one `owl:ObjectProperty` per relation kind, each with `rdfs:label`
  (its name) and `rdfs:comment` (its definition); domain and range, as `owl:unionOf` where a relation has several; one
  `owl:DatatypeProperty` per attribute name in the kinds' storage queries.
- `mapping.ttl` (R2RML, https://www.w3.org/TR/r2rml/): one `rr:TriplesMap` per kind and per relation entry that has a
  query, with the query as `rr:sqlQuery`. A thing's address is `urn:arp:data:<Kind>:{key column}`, further key columns
  joined by `/`. A comment in the file lists what has no query, with its `not_stored` sentence. Attributes of relations are not
  mapped: a plain triple cannot carry them.
- `rules.ttl` (SHACL): one node shape per rule, with `sh:message` and `sh:severity` (`sh:Violation` or `sh:Warning`).
  `needs` becomes `sh:minCount 1`, in an `sh:or` when there are two; `not_matching` becomes a property shape on the
  attribute with `sh:not [ sh:pattern …; sh:flags "i" ]`, so a missing value passes. `link_ends_exist` becomes one shape per from-kind that checks the class of each relation's target.
  A missing from-end is not expressible there; a comment in the file says so. The four theme graph rules stay in
  `theme_graph_shapes.ttl`; a comment points to it.

## Tests and rows this replaces

The builder adapts these unit tests; the test-writer adapts the hidden tests with the same content:

- `tests/test_semantic_layer.py`: 23 → 30 kinds, 50 → 60 relations. `tests/test_semantic_query.py`: 23 → 30 kinds.
- `agent-semantic-layer-ontology` AC-1: 30 kinds and 60 relation entries.
- `theme-knowledge-graph` AC-5, `ontology-context` AC-37, `theme-drivers` AC-45 ("every earlier entry is unchanged"): they
  now allow the added `definition` and the three corrected entries of slice 1.

`openwiki/` needs an update after slice 2 (new command group); the weekly refresh does it.

## Acceptance

"Empty database" means migrated to head, with the rows a migration seeds deleted; `alembic_version` stays. `F` is an empty database with: company A (sector `Energy`, one current `LEI`
identifier) and company B (no sector, no identifier, no classification); field `t_x` with one released definition and field `t_y` with
none; four facts of A in `t_x`: F1 with a data source and unit `EUR`, F2 with neither source nor citation and unit `EUR`, F3 with
a data source and unit `in €m`, F4 without a data source but with one citation of a stored document, unit `EUR`. `F+` is `F` plus a
driver `d1` with a link of target `code` to scheme `NACE2.1`, code `99.99`, which no table lists. A fact's unit means
`company_facts.canonical_unit`; the four facts differ in `period_end`. Rows run the command in-process
with `ARP_POSTGRES_DSN` set to that database.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|---|
| AC-1 | 1 | the app | `GET /api/semantic/ontology` | 30 `entity_kinds`, 60 `relation_kinds` | holdout |
| AC-2 | 1 | the app | same | the entry of each of the 30 kinds has the `definition` of the kinds table | holdout |
| AC-3 | 1 | the app | same | each of the 60 relation entries has the `definition` of the relations table | holdout |
| AC-4 | 1 | the app | same | the 7 new kinds have the key, store and workspaces of the "New entries" table | holdout |
| AC-5 | 1 | the app | same | the 10 new relation entries have the ends, attributes and store of the "New entries" table, `optional` false, `available` true, `family` null | holdout |
| AC-6 | 1 | the app | same | `TransitionBarrier.key` is `(code, region, fact)` | holdout |
| AC-7 | 1 | the app | same | `SUBJECT_TO_BARRIER.store` is `derived: company sector and region + barrier_facts`; `ISSUES.store` is `securities + security_resolutions` | holdout |
| AC-8 | 1 | the app | `POST /api/semantic/query/describe-ontology {}` | `skeleton` contains `Field(field_id)` and `Fact-[MEASURES]->Field`, and not `A defined measure` | holdout |
| AC-9 | 1 | empty database | run every storage query | none fails; the columns of each are exactly those the "Storage queries" rules demand | unit |
| AC-10 | 1 | none | read `ontology_storage` | every kind and relation entry has either a query or `not_stored`; those with `not_stored` are exactly the 9 named in the spec | unit |
| AC-11 | 1 | a company with a share of 25 in a `supplier_of` row and a holding with `weight_pct` 2.5 | run the `SUPPLIES_TO` and `HELD_IN` queries | `revenue_share` 0.25; `weight` 0.025 | unit |
| AC-12 | 1 | a company with current identifiers `TICKER` `AAA` and `CIK` `1`, and an `LEI` whose `valid_to` is set | run the `Company` query | `official_id` is `1` | unit |
| AC-13 | 2 | empty database | `arp ontology check` | exit 0; stdout is the six lines `ok <id>` in the table's order, a blank line, `0 violations, 0 warnings` | holdout |
| AC-14 | 2 | F | `arp ontology check` | exit 1; the lines are, in order: `violation fact_has_source: 1 (<id of F2>)`, `violation fact_unit_plain: 1 (<id of F3>)`, `violation field_has_definition: 1 (t_y)`, `ok link_ends_exist`, `warning company_has_official_id: 1 (<id of B>)`, `warning company_has_sector: 1 (<id of B>)`, blank, `3 violations, 2 warnings` | holdout |
| AC-15 | 2 | F+ | `arp ontology check` | the fourth line is `violation link_ends_exist: 1 (AFFECTS d1 -> NACE2.1/99.99)` | holdout |
| AC-16 | 2 | empty database with company B only | `arp ontology check` | exit 0; last line `0 violations, 2 warnings` | holdout |
| AC-17 | 2 | F with a second company like B | `arp ontology check --examples 1` | the line `warning company_has_sector: 2 (<id>, ...)`, where `<id>` is the one that sorts first as text | holdout |
| AC-18 | 2 | F | `arp ontology check --examples 0` | first line `violation fact_has_source: 1` | holdout |
| AC-19 | 2 | F | `arp ontology check` | the row counts and contents of all tables are the same before and after | holdout |
| AC-20 | 2 | F, and B gets a current row in `company_classifications` (scheme `GICS`, code `10`) | `arp ontology check` | the line `ok company_has_sector` | holdout |
| AC-21 | 3 | no database set, directory `D` does not exist | `arp ontology export D` | exit 0; stdout `wrote D/ontology.ttl`, `wrote D/mapping.ttl`, `wrote D/rules.ttl`, one per line; `rdflib` parses all three | holdout |
| AC-22 | 3 | AC-21 | read `ontology.ttl` | 30 named `owl:Class` in `urn:arp:ontology:`, each with its definition as `rdfs:comment` | holdout |
| AC-23 | 3 | AC-21 | read `ontology.ttl` | 42 `owl:ObjectProperty` (45 relation kinds without the 3 not in V1); `MEASURES` has domain `Fact` and range `Field` | holdout |
| AC-24 | 3 | AC-21, database F | run each `rr:sqlQuery` of `mapping.ttl` on F | none fails; the query of the triples map whose class is `Company` returns 2 rows | holdout |
| AC-25 | 3 | AC-21; a small graph with a `Fact` that has neither `CITES` nor `source_id`, and a `Fact` with `source_id` and unit `EUR` | validate it with `pyshacl` against `rules.ttl` | exactly one result, on the first fact, severity `sh:Violation`, message `A fact names a document or a data source.` | holdout |
| AC-26 | 3 | AC-21; a graph with one `Fact` with `source_id` and unit `In €m` | same | exactly one result, message `A unit is written without "in".` | holdout |
| AC-27 | 3 | AC-21 | export again into a second directory | the files are byte-identical | holdout |
| AC-28 | 3 | `rdflib` cannot be imported | `arp ontology export D` | exit 1; stderr `ontology export needs the rdf extra: pip install "arp[rdf]"`; `D` is not created | unit |
| AC-29 | 1 | the app | `GET /api/semantic/ontology` | exactly 25 entries have store `theme_graph_edges`, 22 of them available (regression) | holdout |
| AC-30 | 1 | the app | same | apart from `definition` and the entries of AC-6 and AC-7, the 23 kinds and 50 relation entries of `main` before slice 1 are unchanged and in the same order relative to each other (regression) | holdout |
| AC-31 | 3 | a ratified taxonomy with a theme graph | `arp theme-graph export --format turtle` and `arp theme-graph check` | output as on `main` before slice 1 (regression) | unit |
| AC-32 | 2 | F, and the sector of B is an empty text | `arp ontology check` | the line `warning company_has_sector: 1 (<id of B>)` | holdout |
| AC-33 | 2 | empty database plus one security and one holding of kind `index` whose `portfolio_id` has no `portfolios` row | `arp ontology check` | the line `ok link_ends_exist` | holdout |
| AC-34 | 2 | no database set | `arp ontology check` | exit 1; stderr contains `ARP_POSTGRES_DSN is required` | holdout |
| AC-35 | 3 | AC-21 | read `mapping.ttl` | 78 `rr:TriplesMap`: 26 kinds and 52 relation entries | holdout |
| AC-36 | 3 | AC-21 | read `mapping.ttl` | the map with class `Company` has the subject template `urn:arp:data:Company:{id}`; the map with predicate `urn:arp:ontology:MEASURES` goes from `urn:arp:data:Fact:{from_id}` to `urn:arp:data:Field:{to_field_id}` | holdout |
| AC-37 | 3 | AC-21; a graph with one `Fact` with `source_id` and a `MEASURES` link to a node without a class | validate with `pyshacl` against `rules.ttl` | exactly one result, message `Both ends of a relation exist.` | holdout |
| AC-38 | 3 | AC-21; a graph with one `Company` with `official_id` and neither `sector` nor `IN_SECTOR` | same | exactly one result, severity `sh:Warning`, message `A company has a sector.` | holdout |
| AC-39 | 2 | F, and A gets two facts without data source and citation in the fields `theme:a` and `theme:b` (both with a released definition), with the values `{"verdict": "uncertain"}` and `{"verdict": "exclude"}` | `arp ontology check` | `fact_has_source` counts 2: F2 and the fact with `exclude` | holdout |

Must not change: the existing entries (AC-30), the theme graph vocabulary (AC-29) and its export and check (AC-31), stored
data (AC-19).
