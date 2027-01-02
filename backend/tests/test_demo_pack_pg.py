"""Spec postgres-only-state slice 3, demo package: the observations travel in the database dump (AC-62c) and a package
made before they moved is upgraded, then given the simulated observations (AC-62d). Needs pg_dump and psql."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tarfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, pool, text
from sqlalchemy.engine import make_url

from arp.config import Settings
from arp.core.auth import Principal
from arp.db.migrations import alembic_config, upgrade_head
from arp.db.session import transaction
from arp.domains.data_hub.public import merge_companies
from arp.schemas.portfolio import DataPointObservation

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import demo_pack  # noqa: E402

pytestmark = [
    pytest.mark.skipif(not os.environ.get("ARP_TEST_POSTGRES_DSN"), reason="ARP_TEST_POSTGRES_DSN not set"),
    pytest.mark.skipif(shutil.which("pg_dump") is None or shutil.which("psql") is None, reason="needs pg_dump and psql"),
]


@contextmanager
def _database(rev: str | None):
    """A new database, upgraded to `rev` (None: left empty); dropped afterwards."""
    dsn = os.environ["ARP_TEST_POSTGRES_DSN"]
    name = f"arp_pack_{uuid.uuid4().hex[:10]}"
    admin = create_engine(dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    fresh = make_url(dsn).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        if rev:
            command.upgrade(alembic_config(fresh), rev)
        yield fresh
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _settings(dsn: str, tmp: Path) -> Settings:
    return Settings(postgres_dsn=dsn, **{field: tmp / field for field in demo_pack.FOLDERS})


def _count(dsn: str) -> int:
    return int(demo_pack._psql(dsn, "select count(*) from portfolio_observations"))


def test_ac62c_export_keeps_the_observations_in_the_database_and_out_of_the_folders(tmp_path, monkeypatch):
    with _database(None) as dsn:
        upgrade_head(dsn)
        settings = _settings(dsn, tmp_path)
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        from arp.storage.portfolio_store_factory import build_portfolio_store

        build_portfolio_store(settings).append_observation(
            DataPointObservation(company_id="c1", field_id="f1", field_name="f1", value=1.0, source="internal_api", observed_at="2026-01-01")
        )
        legacy = settings.portfolios_dir / "datapoints" / "c2"
        legacy.mkdir(parents=True)
        (legacy / "f1.jsonl").write_text(json.dumps({"company_id": "c2", "field_id": "f1", "field_name": "f1", "value": 2.0,
                                                    "source": "internal_api", "observed_at": "2026-01-01"}) + "\n")
        out = tmp_path / "pack.tar.gz"
        assert demo_pack.export(settings, out) == 0
        assert _count(dsn) == 1  # unchanged by the export (the marker was set, so the old file is not imported)
        with tarfile.open(out) as tar:
            names = tar.getnames()
        assert not any("datapoints" in n for n in names)
        assert (legacy / "f1.jsonl").exists()


def test_a_package_holds_no_logos_also_not_after_a_merge(tmp_path, monkeypatch):  # company-logos, Rules
    keep, drop, picture = uuid.uuid4(), uuid.uuid4(), b"drawn picture"
    with _database(None) as dsn:
        upgrade_head(dsn)
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        for company, name in [(keep, "Alpha"), (drop, "Beta")]:
            demo_pack._psql(dsn, f"insert into companies (id, name) values ('{company}', '{name}')")
            demo_pack._psql(dsn, f"insert into company_logos values ('{company}', '\\x{picture.hex()}', false, 'drawn', '2026-12-30')")
        with transaction(dsn) as session:
            merge_companies(session, keep, drop, Principal(user_id="ana", name="Ana", role="analyst"))
        assert demo_pack._psql(dsn, "select count(*) from company_logos") == "1"
        out = tmp_path / "pack.tar.gz"
        assert demo_pack.export(_settings(dsn, tmp_path), out) == 0
        with tarfile.open(out) as tar:
            sql = tar.extractfile("demo-pack/db.sql").read().decode()
    assert "CREATE TABLE public.company_logos" in sql
    assert picture.hex() not in sql


@pytest.mark.parametrize(("sql", "said"), [
    ("insert into people (sec_number, name) values ('0000000011', 'Muster Erika')", "1 rows"),
    ("insert into blocked_people (sec_number) values ('0000000011')", "1 rows"),
    ("insert into app_documents (namespace, doc_key, payload) values ('sandbox_reads', 'r1', '{\"result\": {\"people\": [{\"sec_number\": \"0000000011\"}]}}')", "public.app_documents holds"),
    ("insert into agent_explorations (id, question, code, status, tool_calls, created_at) values (gen_random_uuid(), 'q', 'c', 'done', "
     "'[{\"name\": \"query_company_graph\"}]', now())", "public.agent_explorations holds"),
])
def test_a_database_that_names_people_is_not_packed(tmp_path, capsys, sql, said):  # company-graph AC-13
    with _database(None) as dsn:
        upgrade_head(dsn)
        demo_pack._psql(dsn, sql)
        assert demo_pack.export(_settings(dsn, tmp_path), tmp_path / "pack.tar.gz") == 1
    assert f"FAIL people: {said}" in capsys.readouterr().out and not (tmp_path / "pack.tar.gz").exists()


def _old_pack(source_dsn: str, path: Path, run_files: dict[str, str] | None = None) -> None:
    """A package as made before the observations moved: a dump at the earlier revision, `simulated_observations` set.
    `run_files` (path under the run folder -> text) go into the package's runs_dir folder."""
    sql = demo_pack.subprocess.run(["pg_dump", "--no-owner", "--no-privileges", "--format=plain", demo_pack._libpq(source_dsn)],
                                   capture_output=True, text=True, check=True).stdout
    manifest = {"alembic_revision": "0016_run_trace", "folders": {"runs_dir": "/pack/runs"} if run_files else {},
                "simulated_observations": True, "documents_from_blobs": {}, "counts": {}}
    members = [("db.sql", sql), ("manifest.json", json.dumps(manifest))]
    members += [(f"folders/runs_dir/{rel}", text_) for rel, text_ in (run_files or {}).items()]
    with tarfile.open(path, "w:gz") as tar:
        for name, data in members:
            raw = data.encode()
            info = tarfile.TarInfo(f"demo-pack/{name}")
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))


def test_ac62d_an_old_package_is_upgraded_then_gets_the_simulated_observations(tmp_path, monkeypatch, capsys):
    with _database("0016_run_trace") as source, _database(None) as target:
        _old_pack(source, tmp_path / "old.tar.gz")
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        settings = _settings(target, tmp_path)
        assert demo_pack.import_pack(settings, tmp_path / "old.tar.gz") == 0
        assert "ok theme exposures: ['synced 0 runs, 0 exposures; skipped 0 runs']" in capsys.readouterr().out
        assert demo_pack._psql(target, "select version_num from alembic_version") == "0059_agent_turn_events"
        written = _count(target)
        assert written > 0
        assert demo_pack._write_simulated(settings) == 0  # a re-import adds no duplicate rows
        assert _count(target) == written


def test_ac90_an_import_copies_the_old_run_files_into_the_run_tables(tmp_path, monkeypatch):
    with _database("0016_run_trace") as source, _database(None) as target:
        demo_pack._psql(source, "insert into runs (run_id, run_type, status) values ('r_old', 'extraction', 'completed')")
        _old_pack(source, tmp_path / "old.tar.gz", {"r_old/traces/c1.json": json.dumps({"fields": {}})})
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        assert demo_pack.import_pack(_settings(target, tmp_path), tmp_path / "old.tar.gz") == 0
        assert demo_pack._psql(target, "select run_id || '/' || company_key from run_traces") == "r_old/c1"


def _runs(dsn: str, rows: list[tuple[str, str, str | None]]) -> None:
    for run_id, status, error in rows:
        err = f"'{error}'" if error else "null"
        demo_pack._psql(dsn, "insert into runs (run_id, run_type, status, error, created_at, updated_at) values "
                             f"('{run_id}', 'extraction', '{status}', {err}, '2026-01-01', '2026-01-01')")


def test_ac15_runs_still_running_when_the_pack_was_made_end_as_failed(tmp_path, monkeypatch, capsys):
    with _database(None) as source, _database(None) as target:
        upgrade_head(source)
        _runs(source, [("A", "running", None), ("B", "pending", None), ("C", "completed", None), ("D", "cancelled", None),
                       ("E", "partially_completed", None), ("F", "failed", "boom")])
        _old_pack(source, tmp_path / "pack.tar.gz")
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        assert demo_pack.import_pack(_settings(target, tmp_path), tmp_path / "pack.tar.gz") == 0
        assert "ok interrupted runs: 2 marked failed" in capsys.readouterr().out
        rows = demo_pack._psql(target, "select run_id, status, coalesce(error, ''), updated_at > '2026-01-02' from runs order by run_id")
        assert rows.splitlines() == [
            f"A|failed|{demo_pack.INTERRUPTED}|t", f"B|failed|{demo_pack.INTERRUPTED}|t",
            "C|completed||f", "D|cancelled||f", "E|partially_completed||f", "F|failed|boom|f",
        ]


def test_ac15b_a_pack_with_no_live_run_marks_none(tmp_path, monkeypatch, capsys):
    with _database(None) as source, _database(None) as target:
        upgrade_head(source)
        _runs(source, [("C", "completed", None)])
        _old_pack(source, tmp_path / "pack.tar.gz")
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        assert demo_pack.import_pack(_settings(target, tmp_path), tmp_path / "pack.tar.gz") == 0
        said = capsys.readouterr().out
        assert "ok interrupted runs: 0 marked failed" in said and "ok voting figures: stored" in said


def test_an_esef_package_missing_from_the_cache_is_restored_from_the_blob_store(tmp_path):  # F4-12
    from arp.db import models as m
    from arp.db.session import transaction

    key = "ab" + "0" * 62
    with _database("head") as dsn:
        settings = _settings(dsn, tmp_path).model_copy(update={"cache_dir": tmp_path / "cache"})
        (tmp_path / "blob_store_dir" / key[:2]).mkdir(parents=True)
        (tmp_path / "blob_store_dir" / key[:2] / key).write_bytes(b"zip bytes")
        with transaction(dsn) as s:
            company = m.Company(name="Engie")
            s.add(company)
            s.flush()
            s.add(m.Document(doc_id="doc_esef", company_id=company.id, doc_type="10-K", title="ESEF", content_key=key,
                             local_path=f"/nowhere/{key}.zip"))
        assert demo_pack._restore_esef_packages(settings) == 1
        with transaction(dsn) as s:
            path = Path(s.get(m.Document, "doc_esef").local_path)
        assert path == settings.cache_dir / "esef" / f"{key}.zip" and path.read_bytes() == b"zip bytes"
        assert demo_pack._restore_esef_packages(settings) == 0  # the file is there now


def test_export_leaves_out_run_snapshot_folders_and_the_stray_schema_migrations_table(tmp_path, monkeypatch):  # AC-66, AC-67
    with _database(None) as dsn:
        upgrade_head(dsn)
        settings = _settings(dsn, tmp_path)
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        demo_pack._psql(dsn, "create table schema_migrations (version text)")
        folder = settings.runs_dir / "r1"
        (folder / "snapshots").mkdir(parents=True)
        (folder / "snapshots" / "s1.json").write_text("{}")
        (folder / "results.jsonl").write_text("{}\n")
        out = tmp_path / "pack.tar.gz"
        assert demo_pack.export(settings, out) == 0
        with tarfile.open(out) as tar:
            names = tar.getnames()
            sql = tar.extractfile("demo-pack/db.sql").read().decode()
        assert any(n.endswith("folders/runs_dir/r1/results.jsonl") for n in names)
        assert not any("snapshots" in n for n in names)
        assert "schema_migrations" not in sql


def test_a_pack_made_before_still_imports_with_its_snapshot_folders_and_stray_table(tmp_path, monkeypatch, capsys):  # AC-68
    with _database("0025_run_artifacts") as source, _database(None) as target:
        demo_pack._psql(source, "create table schema_migrations (version text)")
        demo_pack._psql(source, "insert into runs (run_id, run_type, status) values ('r_old', 'extraction', 'completed')")
        demo_pack._psql(source, "insert into run_snapshots (run_id, snapshot_id, data) values ('r_old', 's1', '{}')")
        _old_pack(source, tmp_path / "old.tar.gz", {"r_old/snapshots/s1.json": "{}"})
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        assert demo_pack.import_pack(_settings(target, tmp_path), tmp_path / "old.tar.gz") == 0
        assert not any(line.startswith("FAIL") for line in capsys.readouterr().out.splitlines())
        assert demo_pack._psql(target, "select count(*) from run_snapshots") == "1"
