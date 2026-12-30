"""Migration 0056 (one company id, ADR 0004) on a database in which one company has two older ids."""

from __future__ import annotations

import hashlib
import json
import uuid

import pytest
from alembic import command
from sqlalchemy import create_engine, pool, text

from arp.core.auth import Principal
from arp.db.change_journal import undo
from arp.db.migrations import alembic_config
from arp.db.session import transaction
from tests.test_demo_pack_pg import _database

ACME = "11111111-1111-4111-8111-111111111111"
OLDER, YOUNGER = "isin_DE0000000001", "acme"
BEFORE, AFTER = "0055_calculations", "0056_one_company_id"


def _trigger(company: str) -> str:
    return hashlib.sha256(f"{company}|clti".encode()).hexdigest()[:16]


def _observation(company: str, day: str, value: float) -> str:
    payload = json.dumps({"company_id": company, "field_id": "f", "value": value, "source": "simulated", "observed_at": day})
    return ("INSERT INTO portfolio_observations (company_id, field_id, observed_at, source, payload) "
            f"VALUES ('{company}', 'f', '{day}', 'simulated', '{payload}')")


def _json(value) -> str:
    return f"'{json.dumps(value)}'::jsonb"


ROWS = [
    f"INSERT INTO companies (id, name, country, sector) VALUES ('{ACME}', 'Acme', 'DE', 'Tech')",
    *(f"INSERT INTO company_identifiers (company_id, scheme, value) VALUES ('{ACME}', 'UNIVERSE', '{key.upper()}')" for key in (OLDER, YOUNGER)),
    "INSERT INTO legacy_companies (company_id, name, country) VALUES "
    f"('{OLDER}', 'Acme', 'Germany'), ('{YOUNGER}', 'Acme', 'Germany'), ('isin_FR0000000002', 'Beta', 'France'), ('isin__CURRENCYUSD', 'US Dollar', NULL)",
    "INSERT INTO securities (security_id, name, asset_class, currency, company_id) VALUES "
    f"('S1', 'Acme', 'equity', 'EUR', '{OLDER}'), ('S2', 'Beta', 'equity', 'EUR', 'isin_FR0000000002'), ('USD', 'US Dollar', 'cash', 'USD', 'isin__CURRENCYUSD')",
    _observation(OLDER, "2026-01-01", 1), _observation(YOUNGER, "2026-01-01", 1),  # the same value twice
    _observation(OLDER, "2026-02-01", 2), _observation(YOUNGER, "2026-02-01", 3),  # two values for one day
    "INSERT INTO portfolio_events (stream, scope_id, payload) VALUES ('alert', '" + OLDER + "', " + _json({"event_type": "alert_raised", "alert": {
        "alert_id": "a", "scope_id": OLDER, "company_id": OLDER, "rationale": f"Cap: {OLDER} = 9.00% of NAV gt 5.00%"}}) + ")",
    "INSERT INTO app_documents (namespace, doc_key, payload) VALUES ('alert_rules', 'r', " + _json({"company_ids": [YOUNGER, "ghost", OLDER]}) + "), "
    "('portfolio_groups', 'g', " + _json({"versions": [{"kind": "companies", "members": [OLDER, YOUNGER, "ghost"]}]}) + ")",
    f"INSERT INTO stw_companies (company_id, source, name) VALUES ('{YOUNGER}', 'app', 'Acme')",
    f"INSERT INTO vote_meetings (meeting_id, source, company_id, issuer_name) VALUES ('m', 'app', '{YOUNGER}', 'Acme')",
    "INSERT INTO app_log_rows (log, body) VALUES ('stewardship_notes', " + _json({"company_id": YOUNGER, "text": "n"}) + "), "
    "('stewardship_triggers', " + _json({"event": "run", "triggers": [{"issuer_id": YOUNGER, "rule": "clti"}]}) + "), "
    "('stewardship_triggers', " + _json({"event": "decided", "trigger_id": _trigger(YOUNGER)}) + ")",
]


@pytest.fixture
def db():
    with _database(BEFORE) as dsn:
        engine = create_engine(dsn, poolclass=pool.NullPool)

        def run(sql: str) -> list:
            with engine.begin() as conn:
                found = conn.execute(text(sql.replace(":", "\\:")))
                return [tuple(r) for r in found] if found.returns_rows else []

        for row in ROWS:
            run(row)
        run.dsn = dsn
        yield run
        engine.dispose()


def _upgrade(db):
    command.upgrade(alembic_config(db.dsn), AFTER)


def test_values_and_securities_name_the_registry_company(db):
    _upgrade(db)
    assert db("SELECT name, country, sector FROM companies ORDER BY name") == [("Acme", "Germany", "Information Technology"), ("Beta", "France", None)]
    [(beta,)] = db("SELECT id::text FROM companies WHERE name = 'Beta'")
    assert db("SELECT security_id, company_id, company_uuid::text FROM securities ORDER BY 1") == [("S1", ACME, ACME), ("S2", beta, beta), ("USD", None, None)]
    values = db("SELECT company_id, payload->>'company_id', payload->'value', payload->>'notes' FROM portfolio_observations ORDER BY id")
    assert {v[:2] for v in values} == {(ACME, ACME)}
    assert [v[2] for v in values if v[3] is None][-1] == 2  # of two values for one day the older id's is the last and counts
    assert [v[2:] for v in values if v[3]] == [(3, f"Value of the former id {YOUNGER}; the value of {OLDER} counts")]
    assert len(values) == 3
    assert dict(db("SELECT company_id, company_uuid::text FROM legacy_companies_backup")) == {
        YOUNGER: ACME, OLDER: ACME, "isin_FR0000000002": beta, "isin__CURRENCYUSD": None}
    assert dict(db("SELECT company_id, securities FROM legacy_companies_backup"))["isin__CURRENCYUSD"] == ["USD"]


def test_an_issuer_id_of_the_security_master_becomes_an_older_id(db):
    db(f"UPDATE securities SET company_uuid = '{ACME}' WHERE security_id = 'S1'")
    db("INSERT INTO security_resolutions (security_id, company_id, confidence, method, needs_review, resolved_at) VALUES ('S1', 'I-A', 1, 'isin_exact', false, '2026-01-01')")
    _upgrade(db)
    assert db("SELECT company_id::text FROM company_identifiers WHERE scheme = 'UNIVERSE' AND value = 'I-A'") == [(ACME,)]
    assert db("SELECT company_id FROM security_resolutions") == [(ACME,)]


def test_a_sector_unknown_gives_way_to_the_old_table(db):
    db("UPDATE companies SET sector = 'Unknown'")
    db(f"UPDATE legacy_companies SET sector = 'Industrials' WHERE company_id = '{OLDER}'")
    db(f"UPDATE legacy_companies SET sector = 'Industrials' WHERE company_id = '{YOUNGER}'")
    _upgrade(db)
    assert db("SELECT sector FROM companies WHERE name = 'Acme'") == [("Industrials",)]


def test_a_merge_recorded_before_is_undone_to_the_registry_ids(db):
    other, change = "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
    db(f"INSERT INTO companies (id, name) VALUES ('{other}', 'Other')")
    db(f"INSERT INTO data_changes (change_id, kind, title, by_id, by_name) VALUES ('{change}', 'merge', 't', 'a', 'A')")
    db(f"SET LOCAL arp.change_id = '{change}'; UPDATE securities SET company_uuid = '{ACME}' WHERE security_id = 'S1'")
    db(f"UPDATE change_journal SET old_row = old_row || '{{\"company_uuid\": \"{other}\"}}'")
    _upgrade(db)
    with transaction(db.dsn) as s:
        undo(s, uuid.UUID(change), Principal(user_id="a", name="A", role="analyst"))
    assert db("SELECT company_id, company_uuid::text FROM securities WHERE security_id = 'S1'") == [(other, other)]
    command.downgrade(alembic_config(db.dsn), BEFORE)
    assert db("SELECT DISTINCT old_row->>'company_id' FROM change_journal WHERE change_id = '" + change + "' AND table_name = 'securities'") == [(OLDER,)]


def test_alerts_rules_and_groups_move(db):
    _upgrade(db)
    [(scope, alert)] = db("SELECT scope_id, payload->'alert' FROM portfolio_events")
    assert (scope, alert["scope_id"], alert["company_id"], alert["rationale"]) == (ACME, ACME, ACME, f"Cap: {ACME} = 9.00% of NAV gt 5.00%")
    assert db("SELECT payload FROM app_documents WHERE namespace = 'alert_rules'") == [({"company_ids": [ACME, "ghost"]},)]
    assert db("SELECT payload->'versions'->0->'members' FROM app_documents WHERE namespace = 'portfolio_groups'") == [([ACME, "ghost"],)]


def test_stewardship_rows_move_and_a_decision_still_finds_its_trigger(db):
    _upgrade(db)
    assert db("SELECT company_id, company_uuid::text FROM stw_companies") == [(ACME, ACME)]
    assert db("SELECT company_id FROM vote_meetings") == [(ACME,)]
    note, run, decided = (b for (b,) in db("SELECT body FROM app_log_rows ORDER BY id"))
    assert (note["company_id"], run["triggers"][0]["issuer_id"], decided["trigger_id"]) == (ACME, ACME, _trigger(ACME))


def test_a_key_of_two_companies_stops_the_upgrade_and_changes_nothing(db):
    other = "22222222-2222-4222-8222-222222222222"
    db(f"INSERT INTO companies (id, name) VALUES ('{other}', 'Other')")
    db(f"INSERT INTO securities (security_id, name, asset_class, currency, company_id, company_uuid) VALUES ('S3', 'x', 'equity', 'EUR', '{OLDER}', '{other}')")
    with pytest.raises(RuntimeError, match=f"1 older company ids name two companies, e.g. {OLDER}"):
        _upgrade(db)
    assert db("SELECT version_num FROM alembic_version") == [(BEFORE,)]
    assert db("SELECT count(*) FROM portfolio_observations WHERE company_id = '" + OLDER + "'") == [(2,)]


def test_the_downgrade_gives_every_row_an_older_key(db):
    _upgrade(db)
    command.downgrade(alembic_config(db.dsn), BEFORE)
    assert db("SELECT count(*) FROM legacy_companies") == [(4,)]
    [(key,)] = db("SELECT DISTINCT company_id FROM portfolio_observations")
    assert key in (OLDER, YOUNGER)
    assert db("SELECT security_id, company_id FROM securities ORDER BY 1") == [("S1", OLDER), ("S2", "isin_FR0000000002"), ("USD", "isin__CURRENCYUSD")]
    assert db("SELECT scope_id FROM portfolio_events") == [(key,)] and db("SELECT company_id FROM stw_companies") == [(key,)]
    assert db("SELECT body->>'trigger_id' FROM app_log_rows ORDER BY id DESC LIMIT 1") == [(_trigger(key),)]
    _upgrade(db)
    assert db("SELECT scope_id FROM portfolio_events") == [(ACME,)]
    assert db("SELECT count(*) FROM companies") == [(2,)]  # the US dollar still is no company
