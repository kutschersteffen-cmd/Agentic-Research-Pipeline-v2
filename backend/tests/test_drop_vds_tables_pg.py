"""One voting store, slice 5 (spec one-voting-store): revision 0044 drops the vds_* tables only when their votes are in vote_*."""

from __future__ import annotations

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, pool, text
from typer.testing import CliRunner

from arp.cli import app as cli
from arp.config import get_settings
from arp.db.migrations import alembic_config, current_revision
from arp.db.session import transaction
from arp.domains.stewardiq.vds_load import load_vds
from tests.postgres_helpers import fresh_database
from tests.test_vds_load_pg import _fixture

BEFORE, AFTER = "0043_vote_funds", "0044_drop_vds_tables"
HEAD = ScriptDirectory.from_config(alembic_config("postgresql+psycopg://unused")).get_current_head()  # where `arp db upgrade` ends
TABLES = {"vds_funds", "vds_meetings", "vds_meeting_funds", "vds_ballot_items"}
NAMESPACES = ("stewardiq_voting_dashboards", "stewardiq_voting_fund_groups")


def _tables(dsn: str) -> set[str]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        return TABLES & set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _old_screen_data(dsn: str) -> None:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO vds_meetings (meeting_id, year, company_name, customer_id) VALUES (1, 2025, 'Alpha AG', 1)"))
        conn.execute(text("INSERT INTO vds_ballot_items (meeting_id, year, proposal_text) VALUES (1, 2025, 'Elect Jane Roe')"))
        for namespace in (*NAMESPACES, "other"):
            conn.execute(text("INSERT INTO app_documents (namespace, doc_key, payload) VALUES (:n, 'd', '{}')"), {"n": namespace})
    engine.dispose()


def _upgrade_cli(dsn: str, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    get_settings.cache_clear()
    try:
        return CliRunner().invoke(cli, ["db", "upgrade"])
    finally:
        get_settings.cache_clear()


def test_votes_that_are_not_in_vote_stop_the_upgrade_and_change_nothing(pg, monkeypatch):  # AC-34
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        _old_screen_data(dsn)
        result = _upgrade_cli(dsn, monkeypatch)
        assert result.exit_code != 0
        assert "vds_* tables hold votes that are not in vote_*" in result.output
        assert current_revision(dsn) == BEFORE and _tables(dsn) == TABLES
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM vds_meetings")).scalar_one() == 1
        engine.dispose()


def test_after_the_files_are_loaded_the_tables_and_namespaces_go(pg, monkeypatch, tmp_path):  # AC-35
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        _old_screen_data(dsn)
        _fixture(tmp_path)
        with transaction(dsn) as s:
            load_vds(s, tmp_path, years=[2024, 2025], customer_id=1)
        result = _upgrade_cli(dsn, monkeypatch)
        assert result.exit_code == 0, result.output
        assert current_revision(dsn) == HEAD and _tables(dsn) == set()
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT namespace FROM app_documents")).scalars().all() == ["other"]
            assert conn.execute(text("SELECT count(*) FROM vote_items WHERE source = 'vds'")).scalar_one() == 6
        engine.dispose()


def test_a_loaded_meeting_with_fewer_items_than_the_old_table_is_still_refused(pg, monkeypatch, tmp_path):
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        _old_screen_data(dsn)
        _fixture(tmp_path)
        with transaction(dsn) as s:
            load_vds(s, tmp_path, years=[2024, 2025], customer_id=1)
            s.execute(text("INSERT INTO vds_ballot_items (meeting_id, year, proposal_text) SELECT 1, 2025, 'x' FROM generate_series(1, 7)"))
        assert _upgrade_cli(dsn, monkeypatch).exit_code != 0 and _tables(dsn) == TABLES


def test_a_missing_item_is_not_made_up_for_by_an_extra_item_elsewhere(pg, monkeypatch, tmp_path):  # review of PR 879
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        _old_screen_data(dsn)  # meeting 1 of customer 1 has one old item
        _fixture(tmp_path)
        with transaction(dsn) as s:
            load_vds(s, tmp_path, years=[2024, 2025], customer_id=1)
            s.execute(text("INSERT INTO vds_meetings (meeting_id, year, company_name, customer_id) VALUES (90, 2024, 'Gamma SA', 1)"))
            s.execute(text("INSERT INTO vds_ballot_items (meeting_id, year, proposal_text) VALUES (90, 2024, 'Elect a director')"))
            # meeting 90 is in vote_meetings but has no item there; the stored vds items outnumber the old rows
            s.execute(text("INSERT INTO vote_meetings (meeting_id, source, external_id, issuer_name, meeting_date) "
                           "VALUES ('mtg_90', 'vds', '1:90', 'Gamma SA', '2024-05-01')"))
        result = _upgrade_cli(dsn, monkeypatch)
        assert result.exit_code != 0 and "vds_* tables hold votes that are not in vote_*" in result.output
        assert 'alembic upgrade 0043_vote_funds' in result.output.replace("\n", " ")
        assert current_revision(dsn) == BEFORE and _tables(dsn) == TABLES


def test_a_fund_link_that_is_not_in_vote_stops_the_upgrade(pg, monkeypatch, tmp_path):  # AC-19
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        _old_screen_data(dsn)
        _fixture(tmp_path)
        with transaction(dsn) as s:
            load_vds(s, tmp_path, years=[2024, 2025], customer_id=1)
            s.execute(text("INSERT INTO vds_meeting_funds (meeting_id, fund_id, year) VALUES (1, 1, 2025), (1, 99, 2025)"))
        result = _upgrade_cli(dsn, monkeypatch)
        assert result.exit_code != 0 and "vds_* fund links are not in vote_*" in result.output
        assert current_revision(dsn) == BEFORE and _tables(dsn) == TABLES
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM vds_meeting_funds")).scalar_one() == 2
        engine.dispose()
        with transaction(dsn) as s:  # the link of fund 1 is loaded; a link to fund 99 never will be, so leave only the loaded one
            s.execute(text("DELETE FROM vds_meeting_funds WHERE fund_id = 99"))
        assert _upgrade_cli(dsn, monkeypatch).exit_code == 0 and _tables(dsn) == set()


def test_an_empty_database_upgrades_downgrades_and_upgrades_again(pg):  # AC-36
    with fresh_database(pg) as dsn:
        cfg = alembic_config(dsn)
        command.upgrade(cfg, AFTER)
        assert _tables(dsn) == set()
        command.downgrade(cfg, BEFORE)
        assert _tables(dsn) == TABLES
        command.upgrade(cfg, AFTER)
        assert current_revision(dsn) == AFTER and _tables(dsn) == set()
