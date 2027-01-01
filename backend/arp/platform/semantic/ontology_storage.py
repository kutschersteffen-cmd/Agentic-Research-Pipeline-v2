"""Where each kind and relation of the ontology lives: one SQL query each (spec ontology-three-layers).

Text only, no database import, so it may sit in `platform`. The check (`arp ontology check`) and the export
(`arp ontology export`) are built from these queries.

A kind's query gives one row per thing with the columns `key + attributes`. A relation entry's query gives
`from_<key column>` for each key column of its from-kind, `to_<key column>` for each of its to-kind, then one column
per attribute that a column holds; the others are in `calculated`. Anything that is not in Postgres has `sql = None`
and says where it is in `not_stored`.
"""

from __future__ import annotations

from dataclasses import dataclass

from arp.platform.semantic.ontology import THEME_GRAPH_EDGE_STORE, EntityKind, RelationKind, build_ontology

E = EntityKind
R = RelationKind


@dataclass(frozen=True)
class KindStorage:
    key: tuple[str, ...]
    attributes: tuple[str, ...]
    sql: str | None
    not_stored: str | None = None


@dataclass(frozen=True)
class RelationStorage:
    sql: str | None
    calculated: tuple[str, ...] = ()
    not_stored: str | None = None


NODE_KEY = ("taxonomy_id", "taxonomy_version", "node_id")
_NODE_KINDS = (E.THEME, E.SUB_THEME, E.BUSINESS_ACTIVITY, E.PRODUCT_TECHNOLOGY, E.INPUT_MATERIAL, E.APPLICATION)
# The order in which a company's current identifiers are taken as its official id.
_OFFICIAL_SCHEMES = "'LEI', 'ISIN', 'CIK', 'TICKER'"


def _kind(key: str, attributes: str, sql: str) -> KindStorage:
    return KindStorage(tuple(key.split(", ")), tuple(attributes.split(", ")) if attributes else (), sql.strip())


def _node_kind(kind: EntityKind) -> KindStorage:
    return _kind(
        ", ".join(NODE_KEY), "name, status",
        f"""select taxonomy_id, taxonomy_version, node_id, nullif(name, '') as name, nullif(status, '') as status
            from theme_graph_nodes where kind = '{kind.value}'""")


# An activity of a taxonomy that has no theme graph is not in the BusinessActivity query: the activities live in the
# taxonomy document, and the graph is where they have a key of their own.
KINDS: dict[EntityKind, KindStorage] = {
    E.COMPANY: _kind("id", "name, country, sector, official_id, merged_into", f"""
        select c.id, nullif(c.name, '') as name, nullif(c.country, '') as country,
               case when lower(btrim(c.sector)) in ('unknown', 'unclassified') then null else nullif(c.sector, '') end as sector,
               (select i.value from company_identifiers i
                where i.company_id = c.id and i.valid_to is null and i.scheme in ({_OFFICIAL_SCHEMES})
                order by array_position(array[{_OFFICIAL_SCHEMES}], i.scheme::text), i.value limit 1) as official_id,
               (select m.company_id from company_identifiers m
                where m.scheme = 'MERGED_INTO' and m.valid_to is null and m.value = upper(c.id::text)
                  and m.company_id <> c.id limit 1) as merged_into
        from companies c"""),
    E.SECTOR: _kind("scheme, code", "", """
        select scheme, code from backbone_codes union select scheme, code from company_classifications"""),
    E.SECURITY: _kind("security_id", "isin, name", """
        select security_id, nullif(isin, '') as isin, nullif(name, '') as name from securities"""),
    E.PORTFOLIO: _kind("portfolio_id", "name", "select portfolio_id, nullif(name, '') as name from portfolios"),
    E.HOLDING: _kind("id", "portfolio_id, security_id, as_of_date", """
        select id, portfolio_id, security_id, as_of_date from holdings where kind = 'portfolio'"""),
    E.FACT: _kind("id", "period_end, basis, status, valid_from, valid_to, unit, source_id, undecided, decided", """
        select f.id, f.period_end, nullif(f.basis, '') as basis, f.status::text as status, f.valid_from, f.valid_to,
               nullif(f.canonical_unit, '') as unit, o.source_id,
               case when f.field_id like 'theme:%' and f.value->>'verdict' = 'uncertain' then 'uncertain' end as undecided,
               case when f.status in ('approved', 'edited') and f.decision_id is not null then 'decided' end as decided
        from company_facts f join field_observations o on o.id = f.observation_id"""),
    E.DOCUMENT: _kind("doc_id", "title, doc_type", """
        select doc_id, nullif(title, '') as title, nullif(doc_type, '') as doc_type from documents"""),
    E.TRANSITION_BARRIER: _kind("code, region, fact", "", "select distinct code, region, fact from barrier_facts"),
    E.TAXONOMY: _kind("taxonomy_id, taxonomy_version", "name", """
        select payload->>'taxonomy_id' as taxonomy_id, (payload->>'version')::int as taxonomy_version,
               nullif(payload->>'name', '') as name
        from app_documents
        where namespace = 'taxonomy_versions' and payload->>'taxonomy_id' is not null
          and payload->>'version' is not null"""),
    **{kind: _node_kind(kind) for kind in _NODE_KINDS},
    E.ENGAGEMENT: _kind("engagement_id", "theme, status", """
        select engagement_id, nullif(theme, '') as theme, nullif(status, '') as status from stw_engagements"""),
    E.VOTE_MEETING: _kind("meeting_id", "meeting_date", "select meeting_id, meeting_date from vote_meetings"),
    E.RUN: _kind("run_id", "run_type, status", "select run_id, run_type, status::text as status from runs"),
    E.DRIVER: _kind("driver_id", "title, kind", """
        select driver_id, nullif(title, '') as title, nullif(kind, '') as kind from drivers"""),
    E.FIELD: _kind("field_id", "name, data_type, unit", """
        select f.field_id, nullif(d.name, '') as name, nullif(d.data_type, '') as data_type,
               nullif(d.unit, '') as unit
        from fields f left join lateral (
            select name, data_type, unit from field_definitions d where d.field_id = f.field_id
            order by (d.released_at is not null) desc, d.version desc limit 1) d on true"""),
    E.PERSON: _kind("sec_number", "name", "select sec_number, nullif(name, '') as name from people"),
    E.GROUP_ENTITY: _kind("id", "name, country, lei", """
        select id, nullif(name, '') as name, nullif(country, '') as country, nullif(lei, '') as lei
        from group_entities"""),
    E.BILL_OF_MATERIALS: _kind("bom_id", "label", "select bom_id, nullif(label, '') as label from boms"),
    E.IMPACT_POOL: _kind("pool_id", "name", "select pool_id, nullif(name, '') as name from impact_pools"),
    E.VOTING_FUND: _kind("fund_id", "name", "select fund_id, nullif(name, '') as name from vote_funds"),
    E.CALCULATION: _kind("calculation_id", "name", """
        select calculation_id, nullif(name, '') as name from calculations where removed_at is null"""),
    E.THEME_DOSSIER: KindStorage(("dossier_id",), (), None, "Dossier files under <runs_dir>/_dossiers, not in Postgres."),
    E.EMERGING_THEME_CANDIDATE: KindStorage(
        ("run_id", "theme_id"), (), None, "Radar run files of the emerging themes scan, not in Postgres."),
    E.THEME_RESEARCH_NOTE: KindStorage(
        ("dossier_id", "round"), (), None, "Research files under <runs_dir>/_dossiers/research, not in Postgres."),
    E.VALUE_CHAIN_SECTOR: KindStorage(
        ("region", "sector_code"), (), None, "The EXIOBASE value chain tables on disk, not in Postgres."),
}

_COMPANY_RELATION = """
    select subject_id as from_id, object_id as to_id, {columns} from company_relations where kind = '{kind}'"""
_NODE_JOIN = """join theme_graph_nodes {alias} on {alias}.taxonomy_id = {table}.taxonomy_id
    and {alias}.taxonomy_version = {table}.taxonomy_version and {alias}.node_id = {table}.{node_column}
    and {alias}.kind = '{kind}'"""


def _node_join(alias: str, table: str, node_column: str, kind: EntityKind) -> str:
    return _NODE_JOIN.format(alias=alias, table=table, node_column=node_column, kind=kind.value)


def _link_to_node(kind: EntityKind) -> str:
    return f"""
        select l.driver_id as from_driver_id, l.taxonomy_id as to_taxonomy_id, l.taxonomy_version as to_taxonomy_version,
               l.node_id as to_node_id, l.direction, l.mechanism, l.band, l.status
        from driver_links l {_node_join('n', 'l', 'node_id', kind)} where l.target = 'node'"""


def _code_to_sector() -> str:
    return """
        select driver_id as from_driver_id, scheme as to_scheme, code as to_code, direction, mechanism, band, status
        from driver_links where target = 'code'"""


def _code_to_node(kind: EntityKind) -> str:
    return f"""
        select c.taxonomy_id as from_taxonomy_id, c.taxonomy_version as from_taxonomy_version, c.node_id as from_node_id,
               c.scheme as to_scheme, c.code as to_code, c.scheme, c.match, c.status
        from theme_node_codes c {_node_join('n', 'c', 'node_id', kind)}"""


def _bom_component(kind: EntityKind) -> str:
    return f"""
        select l.bom_id as from_bom_id, b.taxonomy_id as to_taxonomy_id, b.taxonomy_version as to_taxonomy_version,
               l.component_node_id as to_node_id, l.low, l.central, l.high, l.unit, l.year, l.status
        from bom_lines l join boms b on b.bom_id = l.bom_id
        join theme_graph_nodes n on n.taxonomy_id = b.taxonomy_id and n.taxonomy_version = b.taxonomy_version
            and n.node_id = l.component_node_id and n.kind = '{kind.value}'"""


def _theme_graph_edge(relation: RelationKind, from_kind: EntityKind, to_kind: EntityKind, attributes: list[str]) -> str:
    columns = ", ".join(f"e.{a}" for a in attributes)
    return f"""
        select e.taxonomy_id as from_taxonomy_id, e.taxonomy_version as from_taxonomy_version, e.from_node_id,
               e.taxonomy_id as to_taxonomy_id, e.taxonomy_version as to_taxonomy_version, e.to_node_id, {columns}
        from theme_graph_edges e {_node_join('a', 'e', 'from_node_id', from_kind)}
        {_node_join('b', 'e', 'to_node_id', to_kind)} where e.relation = '{relation.value}'"""


_CODED = {
    R.HELD_IN: RelationStorage("""
        select security_id as from_security_id, portfolio_id as to_portfolio_id, as_of_date,
               weight_pct / 100.0 as weight, market_value_eur
        from holdings where kind = 'portfolio'"""),
    R.ISSUES: RelationStorage("""
        select company_uuid as from_id, security_id as to_security_id from securities where company_uuid is not null
        union
        select company_uuid, security_id from security_resolutions where company_uuid is not null"""),
    R.HAS_FACT: RelationStorage("""
        select company_id as from_id, id as to_id, period_end, basis, status::text as status, valid_from, valid_to
        from company_facts"""),
    R.CITES: RelationStorage("""
        select f.id as from_id, c.doc_id as to_doc_id, c.page, c.quote, c.grounded
        from value_citations c join company_facts f on f.observation_id = c.observation_id"""),
    R.EXPOSED_TO_THEME: RelationStorage("""
        select distinct company_id as from_id, taxonomy_id as to_taxonomy_id, taxonomy_version as to_taxonomy_version
        from company_theme_exposures where verdict = 'include'""", ("layer", "exposure_tier", "revenue_share")),
    R.EXPOSED_TO_NODE: RelationStorage("""
        select company_id as from_id, taxonomy_id as to_taxonomy_id, taxonomy_version as to_taxonomy_version,
               node_id as to_node_id, verdict, share, share_low, share_high, basis, run_id
        from company_theme_exposures"""),
    R.SUPPLIES_TO: RelationStorage(_COMPANY_RELATION.format(
        columns="share_pct / 100.0 as revenue_share, effective_date, published_at", kind="supplier_of")),
    R.PPA_SUPPLIES_TO: RelationStorage(_COMPANY_RELATION.format(
        columns="share_pct, effective_date, published_at", kind="ppa_supplier_of")),
    R.PARENT_OF: RelationStorage(_COMPANY_RELATION.format(
        columns="share_pct, effective_date, published_at", kind="parent_of")),
    R.IN_SECTOR: RelationStorage("""
        select company_id as from_id, scheme as to_scheme, code as to_code, scheme
        from company_classifications where valid_to is null"""),
    R.HAS_ENGAGEMENT: RelationStorage("""
        select company_uuid as from_id, engagement_id as to_engagement_id, status, milestone_stage, escalation_stage
        from stw_engagements where company_uuid is not null""", ("commitments",)),
    R.HAS_VOTE_MEETING: RelationStorage("""
        select company_uuid as from_id, meeting_id as to_meeting_id, meeting_date
        from vote_meetings where company_uuid is not null""", ("items", "decisions")),
    R.MEASURES: RelationStorage("select id as from_id, field_id as to_field_id from company_facts"),
    R.HAS_ROLE_AT: RelationStorage("""
        select sec_number as from_sec_number, company_id as to_id, role, title, first_on, last_on, left_on
        from person_roles"""),
    R.HAS_GROUP_ENTITY: RelationStorage("""
        select company_id as from_id, id as to_id, source, first_on, last_on from group_entities"""),
    R.HAS_BILL_OF_MATERIALS: RelationStorage("""
        select taxonomy_id as from_taxonomy_id, taxonomy_version as from_taxonomy_version, node_id as from_node_id,
               bom_id as to_bom_id from boms"""),
    R.HAS_IMPACT_POOL: RelationStorage("select company_id as from_id, pool_id as to_pool_id from impact_pools"),
    R.FINANCED_BY: RelationStorage("""
        select pool_id as from_pool_id, security_id as to_security_id, relation from impact_pool_bonds"""),
    R.VOTES_AT: RelationStorage("select fund_id as from_fund_id, meeting_id as to_meeting_id from vote_meeting_funds"),
    R.COMPUTES: RelationStorage("""
        select calculation_id as from_calculation_id, field_id as to_field_id
        from calculations where removed_at is null"""),
}

_NOT_STORED = {
    R.ORIGINATED_FROM: "A dossier file names the radar candidate it began with, not in Postgres.",
    R.DEFINED_BY: "A dossier file names the taxonomy version it uses, not in Postgres.",
    R.HAS_RESEARCH_NOTE: "The research files under <runs_dir>/_dossiers/research belong to a dossier by their folder, not in Postgres.",
    R.FLOWS_TO: "The EXIOBASE value chain tables on disk, not in Postgres.",
    R.SUBJECT_TO_BARRIER: "Found by code: a company's sector and region select the barrier facts, no table holds the link.",
}


def _relation_storage() -> dict[tuple[RelationKind, EntityKind, EntityKind], RelationStorage]:
    out: dict[tuple[RelationKind, EntityKind, EntityKind], RelationStorage] = {}
    for rel in build_ontology(value_chain_built=True).relation_kinds:
        entry = (rel.kind, rel.from_kind, rel.to_kind)
        if rel.kind in _NOT_STORED:
            out[entry] = RelationStorage(None, (), _NOT_STORED[rel.kind])
        elif rel.store == THEME_GRAPH_EDGE_STORE:
            out[entry] = RelationStorage(_theme_graph_edge(rel.kind, rel.from_kind, rel.to_kind, rel.attributes).strip())
        elif rel.kind == R.CLASSIFIED_AS:
            out[entry] = RelationStorage(_code_to_node(rel.from_kind).strip())
        elif rel.kind == R.HAS_COMPONENT:
            out[entry] = RelationStorage(_bom_component(rel.to_kind).strip())
        elif rel.kind == R.AFFECTS:
            sql = _code_to_sector() if rel.to_kind == E.SECTOR else _link_to_node(rel.to_kind)
            out[entry] = RelationStorage(sql.strip())
        else:
            stored = _CODED[rel.kind]
            out[entry] = RelationStorage(stored.sql.strip(), stored.calculated)
    return out


RELATIONS: dict[tuple[RelationKind, EntityKind, EntityKind], RelationStorage] = _relation_storage()
