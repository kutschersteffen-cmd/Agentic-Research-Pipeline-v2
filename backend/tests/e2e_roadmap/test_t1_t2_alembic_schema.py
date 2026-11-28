"""Area 2 (Feature 2 / PR F2): Unified Idempotent Alembic 0002 Migration & ORM Models."""

from __future__ import annotations

from datetime import UTC, datetime
from io import StringIO

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, pool, text
from sqlalchemy.exc import IntegrityError

from arp.db.migrations import ALEMBIC_DIR, ALEMBIC_INI, alembic_config, current_revision, stamp_head, upgrade_head
from arp.db.postgres_models import Base
from arp.db.postgres_schema import ensure_schema, schema_report
from arp.db.session import transaction

EXPECTED_HEAD = "0002_signal_store_and_desk_uploads"

SIGNAL_ITEMS_COLS = {
    "content_hash",
    "source",
    "source_type",
    "title",
    "text",
    "url",
    "raw_entity_names",
    "published_at",
    "published_at_is_estimated",
    "item_at",
    "first_seen_at",
    "last_seen_at",
}

SIGNAL_SCANS_COLS = {
    "scan_id",
    "kind",
    "run_id",
    "started_at",
    "finished_at",
    "items_fetched",
    "items_new",
    "fetch_failures",
    "lag_hours",
    "unclustered_share",
}

DESK_UPLOADS_COLS = {
    "id",
    "chat_id",
    "owner_id",
    "filename",
    "stored_path",
    "size_bytes",
    "sha256",
    "status",
    "error",
    "full_text",
    "page_breaks",
    "detected_company_id",
    "detection",
    "saved_company_id",
    "saved_doc_type",
    "saved_at",
    "created_at",
}


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_alembic_single_linear_head_and_orm_registration():
    """Alembic has single linear head 0002_* and Base.metadata registers all 3 new tables."""
    import arp.db.models  # noqa: F401
    import arp.db.postgres_models as pgm
    import arp.storage.postgres_models as spgm

    assert ALEMBIC_INI.is_file() and ALEMBIC_DIR.is_dir()
    cfg = alembic_config("postgresql+psycopg://user:pass@localhost/arp")
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [EXPECTED_HEAD]

    assert hasattr(pgm, "SignalItemModel")
    assert hasattr(pgm, "SignalScanModel")
    assert hasattr(spgm, "SignalItemModel")
    assert hasattr(spgm, "SignalScanModel")
    assert {"signal_items", "signal_scans", "desk_uploads"} <= set(Base.metadata.tables.keys())


@pytest.mark.tier1
def test_t1_alembic_offline_sql_emits_vector_and_new_tables():
    """Offline SQL generation succeeds without Postgres and emits vector + 0002 revision."""
    buf = StringIO()
    cfg = alembic_config("postgresql+psycopg://user:p%40ss@localhost/arp")
    cfg.output_buffer = buf
    command.upgrade(cfg, "head", sql=True)
    sql = buf.getvalue()
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "signal_items" in sql
    assert "signal_scans" in sql
    assert "desk_uploads" in sql
    assert EXPECTED_HEAD in sql


@pytest.mark.tier1
def test_t1_alembic_fresh_db_creates_all_columns_indexes_and_zero_drift(isolated_pg_db):
    """Fresh isolated DB upgraded to head has all columns, indexes, and zero schema_report drift."""
    upgrade_head(isolated_pg_db)
    assert current_revision(isolated_pg_db) == EXPECTED_HEAD

    eng = create_engine(isolated_pg_db, poolclass=pool.NullPool)
    try:
        insp = inspect(eng)
        assert {c["name"] for c in insp.get_columns("signal_items")} >= SIGNAL_ITEMS_COLS
        assert {c["name"] for c in insp.get_columns("signal_scans")} >= SIGNAL_SCANS_COLS
        assert {c["name"] for c in insp.get_columns("desk_uploads")} >= DESK_UPLOADS_COLS
        assert any(ix["name"] == "ix_signal_items_item_at" for ix in insp.get_indexes("signal_items"))
        assert any(ix["name"] == "ix_signal_scans_finished_at" for ix in insp.get_indexes("signal_scans"))
        assert any(ix["name"] == "ix_desk_uploads_chat_id" for ix in insp.get_indexes("desk_uploads"))
    finally:
        eng.dispose()

    report = schema_report(isolated_pg_db)
    assert report["current"] is True
    assert report["vector_extension"] is True
    assert report["missing_tables"] == []
    assert report["missing_columns"] == []
    assert report["pending_steps"] == []
    assert report["drift"] == []


@pytest.mark.tier1
def test_t1_alembic_cli_db_commands_report_0002_head(isolated_pg_db, run_cli):
    """`arp db upgrade`, `arp db current`, and `arp db stamp-head` exit 0 with 0002 head."""
    for subcmd in ("upgrade", "current", "stamp-head"):
        res = run_cli("db", subcmd)
        assert res.exit_code == 0, res.output
        assert EXPECTED_HEAD in res.output


@pytest.mark.tier1
def test_t1_alembic_desk_upload_orm_defaults_roundtrip(isolated_pg_db):
    """Inserting a minimal DeskUpload row persists spec defaults and nullable fields."""
    from arp.db.models import DeskChat, DeskUpload

    upgrade_head(isolated_pg_db)
    with transaction(isolated_pg_db) as s:
        chat = DeskChat(owner_id="alice", title="Test chat")
        s.add(chat)
        s.flush()
        upload = DeskUpload(
            chat_id=chat.id,
            owner_id="alice",
            filename="report.pdf",
            stored_path="1/1/report.pdf",
            size_bytes=512,
            sha256="a" * 64,
        )
        s.add(upload)
        s.flush()
        assert upload.status == "reading"
        assert upload.page_breaks == []
        assert upload.detection == "none"
        assert upload.created_at is not None
        assert upload.error is None
        assert upload.full_text is None
        assert upload.saved_at is None


@pytest.mark.tier1
def test_t1_alembic_signal_scan_health_cols_nullable_for_zero_drift(isolated_pg_db):
    """SignalScanModel health columns default cleanly and remain nullable on ORM for zero drift."""
    from arp.db.postgres_models import SignalScanModel

    upgrade_head(isolated_pg_db)
    cols = SignalScanModel.__table__.columns
    assert cols["fetch_failures"].nullable is True
    assert cols["lag_hours"].nullable is True
    assert cols["unclustered_share"].nullable is True

    now = datetime.now(UTC)
    with transaction(isolated_pg_db) as s:
        scan = SignalScanModel(
            scan_id="scan_t1_001",
            kind="light",
            run_id=None,
            started_at=now,
            finished_at=now,
            items_fetched={"gdelt": 2},
            items_new={"gdelt": 1},
        )
        s.add(scan)
        s.flush()
        assert scan.fetch_failures == {}
        assert scan.lag_hours == {}
        assert scan.unclustered_share is None


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_alembic_repeated_upgrade_and_init_postgres_idempotent(isolated_pg_db, run_cli):
    """Repeated upgrade_head and `arp db init-postgres` are strictly idempotent with zero drift."""
    upgrade_head(isolated_pg_db)
    upgrade_head(isolated_pg_db)
    res1 = run_cli("db", "init-postgres")
    res2 = run_cli("db", "init-postgres")
    assert res1.exit_code == 0, res1.output
    assert res2.exit_code == 0, res2.output
    assert current_revision(isolated_pg_db) == EXPECTED_HEAD
    assert schema_report(isolated_pg_db)["drift"] == []


@pytest.mark.tier2
def test_t2_alembic_upgrade_from_0001_baseline_to_0002_no_duplicate_table(isolated_pg_db):
    """Upgrading a DB stamped at 0001_baseline (where tables already exist) runs 0002 cleanly via if_not_exists."""
    cfg = alembic_config(isolated_pg_db)
    command.upgrade(cfg, "0001_baseline")
    assert current_revision(isolated_pg_db) == "0001_baseline"
    command.upgrade(cfg, "head")
    assert current_revision(isolated_pg_db) == EXPECTED_HEAD
    assert schema_report(isolated_pg_db)["current"] is True


@pytest.mark.tier2
def test_t2_alembic_legacy_signal_scans_without_health_cols_upgraded_ac41(isolated_pg_schema, run_cli):
    """AC-41: pre-existing signal_scans lacking slice-d health cols keeps rows after `arp db init-postgres`."""
    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    eng = create_engine(schema_dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text("ALTER TABLE signal_scans DROP COLUMN IF EXISTS fetch_failures"))
            conn.execute(text("ALTER TABLE signal_scans DROP COLUMN IF EXISTS lag_hours"))
            conn.execute(text("ALTER TABLE signal_scans DROP COLUMN IF EXISTS unclustered_share"))
            conn.execute(
                text(
                    "INSERT INTO signal_scans (scan_id, kind, run_id, started_at, finished_at, items_fetched, items_new) "
                    "VALUES ('scan_legacy_1', 'light', NULL, NOW(), NOW(), '{}'::jsonb, '{}'::jsonb)"
                )
            )
    finally:
        eng.dispose()

    res = run_cli("db", "init-postgres")
    assert res.exit_code == 0, res.output
    report = schema_report(schema_dsn)
    assert report["missing_columns"] == []
    assert report["drift"] == []

    eng2 = create_engine(schema_dsn, poolclass=pool.NullPool)
    try:
        with eng2.connect() as conn:
            row = conn.execute(
                text("SELECT scan_id, fetch_failures, lag_hours, unclustered_share FROM signal_scans WHERE scan_id='scan_legacy_1'")
            ).mappings().one()
            assert row["scan_id"] == "scan_legacy_1"
            assert row["fetch_failures"] in ({}, None)
            assert row["lag_hours"] in ({}, None)
            assert row["unclustered_share"] is None
    finally:
        eng2.dispose()


@pytest.mark.tier2
def test_t2_alembic_desk_upload_fk_violation_raises_integrity_error(isolated_pg_db):
    """Inserting a DeskUpload pointing to a nonexistent chat_id is rejected by FK constraint."""
    from arp.db.models import DeskUpload

    upgrade_head(isolated_pg_db)
    with pytest.raises(IntegrityError), transaction(isolated_pg_db) as s:
        s.add(
            DeskUpload(
                chat_id=999999999,
                owner_id="alice",
                filename="orphan.pdf",
                stored_path="999/1/orphan.pdf",
                size_bytes=10,
                sha256="b" * 64,
            )
        )
        s.flush()


@pytest.mark.tier2
def test_t2_alembic_desk_upload_not_null_violation_raises_integrity_error(isolated_pg_db):
    """Inserting a DeskUpload with NULL filename or sha256 fails NOT NULL constraint."""
    from arp.db.models import DeskChat, DeskUpload

    upgrade_head(isolated_pg_db)
    with transaction(isolated_pg_db) as s:
        chat = DeskChat(owner_id="alice", title="FK parent")
        s.add(chat)
        s.flush()
        chat_id = chat.id

    with pytest.raises(IntegrityError), transaction(isolated_pg_db) as s:
        s.add(
            DeskUpload(
                chat_id=chat_id,
                owner_id="alice",
                filename=None,  # type: ignore[arg-type]
                stored_path="1/1/x.pdf",
                size_bytes=10,
                sha256="c" * 64,
            )
        )
        s.flush()


@pytest.mark.tier2
def test_t2_alembic_unversioned_db_reports_unversioned_and_upgrades_to_0002(isolated_pg_db, run_cli):
    """Dropping alembic_version reports 'unversioned' via CLI and cleanly upgrades to 0002 head."""
    upgrade_head(isolated_pg_db)
    eng = create_engine(isolated_pg_db, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    finally:
        eng.dispose()

    assert current_revision(isolated_pg_db) is None
    res_cur = run_cli("db", "current")
    assert res_cur.exit_code == 0, res_cur.output
    assert "unversioned" in res_cur.output

    stamp_head(isolated_pg_db)
    assert current_revision(isolated_pg_db) == EXPECTED_HEAD
