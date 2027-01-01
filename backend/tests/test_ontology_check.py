"""`arp ontology check` (spec ontology-three-layers, slice 2): rules, output, exit code, nothing changed."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from typer.testing import CliRunner

from arp.cli.ontology import ontology_app
from arp.config import get_settings
from arp.db.engine import get_engine

A, B = "00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"
RULE_IDS = ["fact_has_source", "fact_unit_plain", "field_has_definition", "link_ends_exist", "company_has_official_id",
            "company_has_sector"]


def _run(*args: str):
    return CliRunner().invoke(ontology_app, ["check", *args])


def _sql(dsn: str, statement: str, **params):
    with get_engine(dsn).begin() as conn:
        return conn.execute(text(statement), params)


def _company(dsn: str, company_id: str, sector: str | None = None) -> None:
    _sql(dsn, "insert into companies (id, name, sector) values (:i, 'Co', :s)", i=company_id, s=sector)


def _fact(dsn: str, company_id: str, field_id: str, period: str, unit: str, source_id: int | None) -> int:
    """A fact with an observation of the field's first version; returns the fact id."""
    obs = _sql(dsn, "insert into field_observations (company_id, field_id, field_version, source_kind, value_state, "
                    "source_id) values (:c, :f, 1, 'manual', 'found', :s) returning id", c=company_id, f=field_id,
               s=source_id).scalar_one()
    return _sql(dsn, "insert into company_facts (company_id, field_id, period_end, status, observation_id, canonical_unit) "
                     "values (:c, :f, :p, 'approved', :o, :u) returning id", c=company_id, f=field_id, p=period,
                o=obs, u=unit).scalar_one()


@pytest.fixture
def database_f(pg):
    """F of the spec: A (sector Energy, a current LEI), B (nothing), fields t_x (released definition) and t_y (none),
    four facts of A in t_x."""
    _company(pg, A, "Energy")
    _company(pg, B)
    _sql(pg, "insert into company_identifiers (company_id, scheme, value) values (:a, 'LEI', 'L1')", a=A)
    _sql(pg, "insert into fields (field_id, kind) values ('t_x', 'extracted'), ('t_y', 'extracted')")
    _sql(pg, "insert into field_definitions (field_id, version, name, data_type, definition, released_at) "
             "values ('t_x', 1, 'X', 'number', '{}', now())")
    _sql(pg, "insert into data_sources (slug, name, kind, licence) values ('s', 'S', 'file', 'internal_only') ")
    source = _sql(pg, "select source_id from data_sources").scalar_one()
    f1 = _fact(pg, A, "t_x", "2021-12-31", "EUR", source)
    f2 = _fact(pg, A, "t_x", "2022-12-31", "EUR", None)
    f3 = _fact(pg, A, "t_x", "2023-12-31", "in €m", source)
    f4 = _fact(pg, A, "t_x", "2024-12-31", "EUR", None)
    _sql(pg, "insert into documents (doc_id, company_id, doc_type, title, content_key) values ('d', :a, 'ar', 'T', 'k')", a=A)
    _sql(pg, "insert into value_citations (observation_id, doc_id, role) "
             "select observation_id, 'd', 'primary' from company_facts where id = :f", f=f4)
    return {"dsn": pg, "f1": f1, "f2": f2, "f3": f3, "f4": f4}


def _lines(result) -> list[str]:
    return result.stdout.splitlines()


def test_an_empty_database_has_nothing_to_report(pg):  # AC-13
    result = _run()
    assert result.exit_code == 0
    assert _lines(result) == [*(f"ok {r}" for r in RULE_IDS), "", "0 violations, 0 warnings"]


def test_the_rules_find_what_they_name(database_f):  # AC-14
    result = _run()
    assert result.exit_code == 1
    assert _lines(result) == [
        f"violation fact_has_source: 1 ({database_f['f2']})",
        f"violation fact_unit_plain: 1 ({database_f['f3']})",
        "violation field_has_definition: 1 (t_y)",
        "ok link_ends_exist",
        f"warning company_has_official_id: 1 ({B})",
        f"warning company_has_sector: 1 ({B})",
        "",
        "3 violations, 2 warnings",
    ]


def test_a_unit_that_starts_with_in_is_found_whatever_its_case(database_f):  # AC-14, "case ignored"
    upper = _fact(database_f["dsn"], A, "t_x", "2025-12-31", "In €m", 1)
    lines = _lines(_run())
    assert f"violation fact_unit_plain: 2 ({database_f['f3']}, {upper})" in lines or \
        f"violation fact_unit_plain: 2 ({upper}, {database_f['f3']})" in lines


def test_an_undecided_theme_verdict_needs_no_source(database_f):  # AC-39
    dsn, facts = database_f["dsn"], {}
    for verdict in ("uncertain", "exclude"):
        field = f"theme:{verdict}"
        _sql(dsn, "insert into fields (field_id, kind) values (:f, 'extracted')", f=field)
        _sql(dsn, "insert into field_definitions (field_id, version, name, data_type, definition, released_at) "
                  "values (:f, 1, 'X', 'text', '{}', now())", f=field)
        facts[verdict] = _fact(dsn, A, field, "2025-12-31", "", None)
        _sql(dsn, "update company_facts set value = jsonb_build_object('verdict', cast(:v as text)) where id = :i", v=verdict, i=facts[verdict])
    both = ", ".join(sorted([str(database_f["f2"]), str(facts["exclude"])]))
    assert _lines(_run())[0] == f"violation fact_has_source: 2 ({both})"


def test_a_link_to_a_code_that_no_table_lists_is_a_broken_end(database_f):  # AC-15
    _sql(database_f["dsn"], "insert into drivers (driver_id, kind, title, jurisdiction, stage, source, created_by, created_at) "
                            "values ('d1', 'regulation', 'T', 'EU', 'adopted', '{}', 'u', now())")
    _sql(database_f["dsn"], "insert into driver_links (link_id, driver_id, target, scheme, code, direction, mechanism, band, "
                            "rationale, evidence, status, proposed_by, proposed_at) values ('l', 'd1', 'code', 'NACE2.1', "
                            "'99.99', 'positive', 'demand', 'weak', 'r', '[]', 'proposed', 'u', now())")
    assert _lines(_run())[3] == "violation link_ends_exist: 1 (AFFECTS d1 -> NACE2.1/99.99)"


def test_warnings_alone_exit_0(pg):  # AC-16
    _company(pg, B)
    result = _run()
    assert result.exit_code == 0 and _lines(result)[-1] == "0 violations, 2 warnings"


def test_examples_are_sorted_as_text_and_limited(database_f):  # AC-17, AC-18
    other = "00000000-0000-0000-0000-000000000009"
    _company(database_f["dsn"], other)
    assert f"warning company_has_sector: 2 ({other}, ...)" in _lines(_run("--examples", "1"))
    assert _lines(_run("--examples", "0"))[0] == "violation fact_has_source: 1"


def test_the_check_changes_nothing(database_f):  # AC-19
    dsn = database_f["dsn"]

    def snapshot():
        with get_engine(dsn).connect() as conn:
            return {t: conn.execute(text(f"select count(*), md5(string_agg(x::text, '' order by x::text)) from {t} x")).one()
                    for t in inspect(conn).get_table_names() if t != "alembic_version"}

    before = snapshot()
    _run()
    assert snapshot() == before


def test_a_current_classification_is_a_sector(database_f):  # AC-20
    _sql(database_f["dsn"], "insert into company_classifications (company_id, scheme, code, basis, source) "
                            "values (:b, 'GICS', '10', 'reported', 'x')", b=B)
    assert "ok company_has_sector" in _lines(_run())


def test_an_empty_sector_text_is_no_sector(database_f):  # AC-32
    _sql(database_f["dsn"], "update companies set sector = '' where id = :b", b=B)
    assert f"warning company_has_sector: 1 ({B})" in _lines(_run())


def test_a_holding_of_an_index_has_no_portfolio_end_to_check(pg):  # AC-33
    _sql(pg, "insert into securities (security_id, name, asset_class, currency) values ('s', 'S', 'equity', 'EUR')")
    _sql(pg, "insert into holdings (kind, portfolio_id, security_id, as_of_date) values ('index', 'i', 's', '2026-01-01')")
    assert "ok link_ends_exist" in _lines(_run())


def test_no_database_is_one_line_and_exit_1(monkeypatch):  # AC-34
    monkeypatch.setenv("ARP_POSTGRES_DSN", "")
    get_settings.cache_clear()
    try:
        result = _run()
    finally:
        get_settings.cache_clear()
    assert result.exit_code == 1 and "ARP_POSTGRES_DSN is required" in result.stderr


def test_the_root_command_leaves_the_database_check_to_check(monkeypatch):
    from arp.cli import app

    monkeypatch.setenv("ARP_POSTGRES_DSN", "")
    get_settings.cache_clear()
    try:
        result = CliRunner().invoke(app, ["ontology", "check"])
    finally:
        get_settings.cache_clear()
    assert result.exit_code == 1 and "ARP_POSTGRES_DSN is required" in result.stderr
