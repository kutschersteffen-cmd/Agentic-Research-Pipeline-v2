"""The storage queries of the ontology (spec ontology-three-layers, slice 1): every one runs on the real schema."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.db.engine import get_engine
from arp.platform.semantic.ontology import EntityKind, build_ontology
from arp.platform.semantic.ontology_storage import KINDS, RELATIONS

NOT_STORED_KINDS = {"ThemeDossier", "EmergingThemeCandidate", "ThemeResearchNote", "ValueChainSector"}
NOT_STORED_RELATIONS = {"ORIGINATED_FROM", "DEFINED_BY", "HAS_RESEARCH_NOTE", "FLOWS_TO", "SUBJECT_TO_BARRIER"}
SPEC = build_ontology(value_chain_built=True)


def _run(dsn: str, sql: str):
    with get_engine(dsn).connect() as conn:
        return conn.execute(text(sql))


def test_every_kind_and_relation_entry_has_a_query_or_says_where_it_is():  # AC-10
    assert set(KINDS) == {e.kind for e in SPEC.entity_kinds}
    assert {(r.kind, r.from_kind, r.to_kind) for r in SPEC.relation_kinds} == set(RELATIONS)
    assert {k.value for k, s in KINDS.items() if s.sql is None and s.not_stored} == NOT_STORED_KINDS
    assert {e[0].value for e, s in RELATIONS.items() if s.sql is None and s.not_stored} == NOT_STORED_RELATIONS
    assert all((s.sql is None) == (s.not_stored is not None) for s in [*KINDS.values(), *RELATIONS.values()])


def test_every_query_runs_and_has_exactly_its_columns(pg):  # AC-9
    for kind, storage in KINDS.items():
        if storage.sql:
            assert list(_run(pg, storage.sql).keys()) == [*storage.key, *storage.attributes], kind
    for (kind, from_kind, to_kind), storage in RELATIONS.items():
        if not storage.sql:
            continue
        spec = next(r for r in SPEC.relation_kinds if (r.kind, r.from_kind, r.to_kind) == (kind, from_kind, to_kind))
        want = [*(f"from_{c}" for c in KINDS[from_kind].key), *(f"to_{c}" for c in KINDS[to_kind].key),
                *(a for a in spec.attributes if a not in storage.calculated)]
        assert list(_run(pg, storage.sql).keys()) == want, (kind, from_kind, to_kind)


@pytest.fixture
def two_companies(pg):
    a, b = "00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"
    with get_engine(pg).begin() as conn:
        for cid in (a, b):
            conn.execute(text("insert into companies (id, name, sector) values (:i, 'Co', '')"), {"i": cid})
        for scheme, value, valid_to in (("TICKER", "AAA", None), ("CIK", "1", None), ("LEI", "L1", "2020-01-01")):
            conn.execute(text("insert into company_identifiers (company_id, scheme, value, valid_to) "
                              "values (:i, :s, :v, :t)"), {"i": a, "s": scheme, "v": value, "t": valid_to})
        conn.execute(text("insert into company_relations (subject_id, object_id, kind, share_pct, source, "
                          "effective_date, published_at) values (:a, :b, 'supplier_of', 25, 't', "
                          "'2026-01-01', '2026-01-01')"), {"a": a, "b": b})
        conn.execute(text("insert into securities (security_id, name, asset_class, currency) "
                          "values ('s', 'S', 'equity', 'EUR')"))
        conn.execute(text("insert into portfolios (portfolio_id, name, tags) values ('p', 'P', '{}')"))
        conn.execute(text("insert into holdings (kind, portfolio_id, security_id, as_of_date, weight_pct) "
                          "values ('portfolio', 'p', 's', '2026-01-01', 2.5), ('index', 'i', 's', '2026-01-01', 1)"))
    return a, b


def _relation_sql(name: str) -> str:
    return next(s.sql for e, s in RELATIONS.items() if e[0].value == name)


def test_shares_are_fractions_and_an_index_holding_is_not_a_portfolios(two_companies, pg):  # AC-11
    supplies = _run(pg, _relation_sql("SUPPLIES_TO")).mappings().all()
    assert [float(r["revenue_share"]) for r in supplies] == [0.25]
    held = _run(pg, _relation_sql("HELD_IN")).mappings().all()
    assert [float(r["weight"]) for r in held] == [0.025]
    assert len(_run(pg, KINDS[EntityKind.HOLDING].sql).all()) == 1


def test_official_id_prefers_lei_isin_cik_ticker_and_only_current_identifiers(two_companies, pg):  # AC-12
    rows = _run(pg, KINDS[EntityKind.COMPANY].sql).mappings().all()
    by_id = {str(r["id"]): r for r in rows}
    assert by_id[two_companies[0]]["official_id"] == "1"
    assert by_id[two_companies[1]]["official_id"] is None
    assert by_id[two_companies[1]]["sector"] is None  # an empty text is null
