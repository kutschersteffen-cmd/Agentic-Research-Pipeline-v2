"""Run inputs in Postgres (spec run-inputs-in-postgres, slice 1): the `run_inputs` table, step settings stored with every
extraction run, the resume rule, the screening stream and `arp runs import-files`."""

from __future__ import annotations

import json

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

import arp.cli.extraction as cli
import arp.orchestration.resume as resume
from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app
from arp.cli.extraction import extract_app
from arp.cli.runs import runs_app
from arp.config import Settings
from arp.db.migrations import alembic_config, current_revision, upgrade_head
from arp.extraction.pipeline import create_extraction_run, load_run_schema
from arp.extraction.steps import StepSettings
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_run
from arp.orchestration.resume import NotResumable, check_resumable
from arp.schemas.common import CompanyRef, JobStatus
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.storage.run_store import RunStore
from tests.job_helpers import jobs, run_queued
from tests.postgres_helpers import fresh_database

COMPANIES = [CompanyRef(company_id="c1", name="Co 1")]
SCHEMA = DataPointSchema(schema_id="s_inputs", name="S", fields=[FieldDefinition(
    field_id="f1", name="F1", description="d", data_type=FieldDataType.NUMBER, extraction_instructions="x")])


def _settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")


def _failed_extraction_run(store: RunStore, *, with_settings: bool) -> str:
    """An extraction run that failed, as an older version left it: companies stored, and no settings unless asked for."""
    run_id = JobManager(store).create_run("extraction", {}, 1, companies=COMPANIES).run_id
    JobManager(store).finish_run(run_id, error="killed")
    if with_settings:
        store.put_input(run_id, "step_settings", StepSettings.effective(Settings()).model_dump(mode="json"))
    return run_id


def _not_stored(run_id: str) -> str:
    return f"Run {run_id} did not store the settings it started with. Resume with use_current_settings=true, or start the run again."


@pytest.fixture
def api(tmp_path, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    app.dependency_overrides[get_run_store] = lambda: store
    app.dependency_overrides[settings_dep] = lambda: settings
    yield settings, store
    for dep in (get_run_store, settings_dep):
        app.dependency_overrides.pop(dep, None)


# --- the table (AC-1, AC-2, AC-3) ---

def test_the_table_has_a_key_a_name_check_and_goes_with_its_run(run_store, pg):
    run_id = JobManager(run_store).create_run("extraction", {}, 1).run_id
    run_store.put_input(run_id, "theme", {"name": "T"})
    run_store.put_input(run_id, "theme", {"name": "T2"})  # a name is stored once: the second replaces the first
    assert run_store.get_input(run_id, "theme") == {"name": "T2"} and run_store.get_input(run_id, "schema") is None
    run_store.append_screening(run_id, {"company_id": "c1", "matches": []})
    with pytest.raises(IntegrityError, match="ck_run_inputs_name"):
        run_store.put_input(run_id, "foo", {})
    with create_engine(pg).begin() as conn:
        assert conn.execute(text("SELECT string_agg(a.attname, ',' ORDER BY a.attnum) FROM pg_index i JOIN pg_attribute a "
                                 "ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                                 "WHERE i.indrelid = 'run_inputs'::regclass AND i.indisprimary")).scalar_one() == "run_id,name"
        conn.execute(text("DELETE FROM runs WHERE run_id = :r"), {"r": run_id})
        assert conn.execute(text("SELECT count(*) FROM run_inputs")).scalar_one() == 0
        assert conn.execute(text("SELECT count(*) FROM run_log WHERE stream = 'screening'")).scalar_one() == 0


def test_the_last_screening_row_of_a_company_wins(run_store):  # AC-18
    run_id = JobManager(run_store).create_run("theme", {}, 2).run_id
    run_store.append_screening(run_id, {"company_id": "c1", "matches": [], "cost_usd": 1.0})
    run_store.append_screening(run_id, {"company_id": "c2", "matches": [], "cost_usd": 3.0})
    run_store.append_screening(run_id, {"company_id": "c1", "matches": [], "cost_usd": 2.0})
    assert {cid: row["cost_usd"] for cid, row in run_store.screenings(run_id).items()} == {"c1": 2.0, "c2": 3.0}
    assert not list(run_store.run_dir(run_id).glob("screening.jsonl"))  # AC-17: no file


# --- an extraction run stores its schema and settings (AC-78) ---

def test_a_run_made_without_the_api_stores_its_schema_and_step_settings(run_store, tmp_path):
    settings = _settings(tmp_path).model_copy(update={"evidence_max_chunks": 3})
    run_id = create_extraction_run(SCHEMA, COMPANIES, settings, run_store, trial=True)
    assert run_store.get_input(run_id, "step_settings") == StepSettings.effective(settings).model_dump(mode="json")
    assert run_store.get_input(run_id, "step_settings")["evidence_max_chunks"] == 3
    assert load_run_schema(run_store, run_id).fields[0].field_id == "f1"
    assert not (run_store.run_dir(run_id) / "schema.json").exists() and not (run_store.run_dir(run_id) / "step_settings.json").exists()


def test_a_resume_continues_with_the_stored_settings(run_store, tmp_path):  # AC-8
    run_id = _failed_extraction_run(run_store, with_settings=False)
    run_store.put_input(run_id, "step_settings", StepSettings(evidence_max_chunks=3).model_dump(mode="json"))
    manifest = run_store.load_manifest(run_id)
    settings = _settings(tmp_path).model_copy(update={"evidence_max_chunks": 8})
    run_settings, _, _ = resume._run_clients(settings, manifest, run_store, object(), object())
    assert run_settings.evidence_max_chunks == 3


# --- the resume rule (AC-9 to AC-15, AC-13, AC-14, AC-80) ---

def test_resume_of_a_run_without_stored_settings_is_refused_and_queues_nothing(api, pg):
    _, store = api
    run_id = _failed_extraction_run(store, with_settings=False)
    res = TestClient(app).post(f"/api/runs/{run_id}/resume")
    assert (res.status_code, res.json()["detail"]) == (400, _not_stored(run_id))
    assert jobs(pg) == []


def test_use_current_settings_resumes_it_anyway(api, pg):
    _, store = api
    run_id = _failed_extraction_run(store, with_settings=False)
    res = TestClient(app).post(f"/api/runs/{run_id}/resume?use_current_settings=true")
    assert (res.status_code, res.json()) == (200, {"run_id": run_id, "status": "resumed"})
    [queued] = jobs(pg)
    assert queued["kind"] == "run" and queued["params"]["mode"] == "resume" and queued["params"]["use_current_settings"] is True


def test_a_run_with_stored_settings_resumes_without_the_flag(api, pg):
    _, store = api
    run_id = _failed_extraction_run(store, with_settings=True)
    assert TestClient(app).post(f"/api/runs/{run_id}/resume").status_code == 200
    [queued] = jobs(pg)
    assert "use_current_settings" not in queued["params"]


def test_the_rule_is_for_extraction_runs_only(run_store):  # AC-15
    run_id = JobManager(run_store).create_run("xbrl_fetch", {}, 1, companies=COMPANIES).run_id
    JobManager(run_store).finish_run(run_id, error="killed")
    assert check_resumable(run_store, run_id).run_id == run_id


def test_the_cli_refuses_and_takes_the_flag(tmp_path, monkeypatch, pg):  # AC-13, AC-14
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _failed_extraction_run(store, with_settings=False)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "_run_store", lambda: store)
    monkeypatch.setattr(resume, "build_llm_client", lambda s: object())
    monkeypatch.setattr(resume, "build_verifier_llm_client", lambda s: object())

    async def fake(run_id, manifest, companies, **_):
        return run_id

    monkeypatch.setitem(resume._RESUME, "extraction", fake)
    res = CliRunner().invoke(extract_app, ["run", "--run-id", run_id])
    assert res.exit_code == 1 and _not_stored(run_id) in res.output
    res = CliRunner().invoke(extract_app, ["run", "--run-id", run_id, "--use-current-settings"])
    assert res.exit_code == 0, res.output
    assert res.output.strip().endswith(f"Run complete: {run_id} (see runs/{run_id}/)")


def test_a_job_without_the_row_and_without_the_flag_fails_the_run(tmp_path, pg, monkeypatch):  # AC-80
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _failed_extraction_run(store, with_settings=False)
    enqueue_run(store, run_id, settings, mode="resume")  # what an older API queued
    [job] = run_queued(pg)
    assert job["status"] == "failed"
    manifest = store.load_manifest(run_id)
    assert (manifest.status, manifest.error) == (JobStatus.FAILED, _not_stored(run_id))


def test_check_resumable_names_the_rule_last(run_store):
    with pytest.raises(NotResumable, match="Unknown run_id"):
        check_resumable(run_store, "nope")
    run_id = _failed_extraction_run(run_store, with_settings=False)
    with pytest.raises(NotResumable) as err:
        check_resumable(run_store, run_id)
    assert str(err.value) == _not_stored(run_id)
    assert check_resumable(run_store, run_id, use_current_settings=True).run_id == run_id


# --- the importer (AC-24, AC-25) ---

def test_import_files_copies_the_nine_files_and_the_screening_lines_once(tmp_path, pg):
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    folder = store.run_dir(run_id)
    names = ("schema", "theme", "step_settings", "start_request", "inputs", "routing", "field_requests", "argus_review", "only_documents")
    for name in names:
        (folder / f"{name}.json").write_text(json.dumps([] if name in ("routing", "field_requests") else {"name": name}))
    (folder / "screening.jsonl").write_text("".join(json.dumps({"company_id": f"c{i}", "matches": []}) + "\n" for i in range(3)))
    first = CliRunner().invoke(runs_app, ["import-files", "--runs-dir", str(tmp_path / "runs")])
    assert first.output.strip().splitlines()[-1] == "imported 1 runs: 0 log rows, 0 snapshots, 0 traces, 9 run inputs, 3 screening rows"
    assert store.get_input(run_id, "start_request") == {"name": "start_request"} and store.get_input(run_id, "routing") == []
    assert set(store.screenings(run_id)) == {"c0", "c1", "c2"}
    again = CliRunner().invoke(runs_app, ["import-files", "--runs-dir", str(tmp_path / "runs")])
    assert again.output.strip().splitlines()[-1] == "imported 0 runs: 0 log rows, 0 snapshots, 0 traces, 0 run inputs, 0 screening rows"
    assert (folder / "screening.jsonl").exists() and (folder / "theme.json").exists()  # the files stay


# --- the revision (AC-85) ---

def test_the_downgrade_drops_the_inputs_and_the_screening_rows(pg):
    with fresh_database(pg) as dsn:
        upgrade_head(dsn)
        head = current_revision(dsn)
        engine = create_engine(dsn)
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO runs (run_id, run_type, status) VALUES ('r1', 'theme', 'failed')"))
            conn.execute(text("INSERT INTO run_log (run_id, stream, body) VALUES ('r1', 'screening', '{}'), ('r1', 'events', '{}')"))
            conn.execute(text("INSERT INTO run_inputs (run_id, name, body) VALUES ('r1', 'theme', '{}')"))
        command.downgrade(alembic_config(dsn), "0030_plan_run_unique")  # the revision before 0031, whatever lies on top of it
        assert current_revision(dsn) == "0030_plan_run_unique"
        with engine.begin() as conn:
            assert conn.execute(text("SELECT to_regclass('run_inputs')")).scalar_one() is None
            assert conn.execute(text("SELECT stream FROM run_log")).scalars().all() == ["events"]
            with pytest.raises(IntegrityError, match="ck_run_log_stream"):
                conn.execute(text("INSERT INTO run_log (run_id, stream, body) VALUES ('r1', 'screening', '{}')"))
        engine.dispose()
        command.upgrade(alembic_config(dsn), "head")
        assert current_revision(dsn) == head


def test_inputs_named_reads_every_run_in_one_query(run_store):
    for run_id in ("r1", "r2"):
        run_store.put_input(run_id, "argus_review", {"run_id": run_id})
    run_store.put_input("r3", "theme", {})
    assert run_store.inputs_named("argus_review") == {"r1": {"run_id": "r1"}, "r2": {"run_id": "r2"}}


# --- review of PR 734: old runs, old themes, a theme run without its theme ---

def test_init_postgres_copies_the_old_run_files(tmp_path, monkeypatch, pg):
    from arp.cli.db import db_app

    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    (store.run_dir(run_id) / "schema.json").write_text(SCHEMA.model_dump_json())
    (store.run_dir(run_id) / "only_documents.json").write_text(json.dumps({"c1": ["k1"]}))
    monkeypatch.setenv("ARP_RUNS_DIR", str(settings.runs_dir))
    from arp.config import get_settings

    get_settings.cache_clear()
    res = CliRunner().invoke(db_app, ["init-postgres"])
    assert res.exit_code == 0, res.output
    assert "2 run inputs" in res.output
    assert load_run_schema(store, run_id).schema_id == "s_inputs"
    assert store.get_input(run_id, "only_documents") == {"c1": ["k1"]}


def test_migrate_exiobase_converts_a_runs_theme(run_store):
    from arp.research.indirect_exposure import migrate

    run_id = JobManager(run_store).create_run("theme", {}, 1).run_id
    run_store.put_input(run_id, "theme", {"name": "T", "description": "", "activities": [
        {"name": "n", "in_scope_description": "i", "out_of_scope_description": "o", "core_isic_codes": ["C20"]}]})
    plan = migrate.plan_all(None, [], run_store=run_store)
    assert [line for line, _ in plan] == [f"run {run_id} theme"]
    for _, write in plan:
        write()
    assert "core_isic_codes" not in run_store.get_input(run_id, "theme")["activities"][0]


def test_a_theme_run_without_its_theme_says_so(tmp_path, run_store):
    import asyncio

    from arp.research.pipeline import resume_theme_run

    run_id = JobManager(run_store).create_run("theme", {"extraction_schema_id": "x", "extraction_schema_version": 1}, 1).run_id
    with pytest.raises(LookupError, match="has no stored theme"):
        asyncio.run(resume_theme_run(run_id, llm=object(), registry=object(), settings=_settings(tmp_path), run_store=run_store))


def test_the_cli_flag_needs_a_run_id():
    res = CliRunner().invoke(extract_app, ["run", "--use-current-settings"])
    assert res.exit_code == 1 and "needs --run-id" in res.output
