from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

import arp.cli.extraction as cli
import arp.extraction.pipeline as extraction_pipeline
from arp.cli.extraction import extract_app
from arp.config import Settings
from arp.extraction.steps import StepSettings
from arp.job_runtime.job_manager import JobManager
from arp.llm.batching_client import BatchingLLMClient
from arp.schemas.datapoints import DataPointSchema
from arp.storage.run_store import RunStore
from tests.job_helpers import jobs
from tests.postgres_helpers import pg_dsn

pytestmark = pytest.mark.usefixtures("pg")  # pg_dsn() helpers below


def _cli_run(tmp_path, monkeypatch, *flags, xbrl_facts_enabled: bool = False, crash: bool = False):
    """`arp extract run` with the extraction itself stubbed: the CLI queues a `run` job and runs it in this process."""
    settings = Settings(
        anthropic_api_key="unused",
        gemini_api_key="unused",
        llm_model="claude-sonnet-5-5",
        llm_verifier_model="claude-opus-5-5",
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
        xbrl_facts_enabled=xbrl_facts_enabled,
    )
    store = RunStore(pg_dsn(), settings.runs_dir)
    seen = {}

    async def fake_execute(run_id, schema, companies, *, llm, settings, run_store, **kwargs):
        seen.update(llm=llm, settings=settings)
        if crash:
            raise RuntimeError("boom")
        JobManager(run_store).finish_run(run_id)
        return run_id

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")  # keys are never stored in a job: the worker uses its own
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    monkeypatch.setenv("ARP_LLM_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("ARP_LLM_VERIFIER_MODEL", "claude-opus-5-5")
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "_run_store", lambda: store)
    monkeypatch.setattr(extraction_pipeline, "execute_extraction_run", fake_execute)
    schema_file = tmp_path / "schema.json"
    schema_file.write_text(DataPointSchema(schema_id="s1", name="Demo", description="d", fields=[]).model_dump_json())
    universe = tmp_path / "universe.csv"
    universe.write_text("company_id,name\nAAA,Alpha Inc\n")
    res = CliRunner().invoke(extract_app, ["run", "--schema", str(schema_file), "--universe", str(universe), "--trial", *flags])
    return res, settings, store, seen


def test_cli_run_records_the_step_settings_the_api_records(tmp_path, monkeypatch):
    res, settings, store, _ = _cli_run(tmp_path, monkeypatch, xbrl_facts_enabled=False)
    assert res.exit_code == 0, res.output
    run_id = res.output.split("Run complete: ")[1].split()[0]
    saved = store.run_dir(run_id) / "step_settings.json"
    assert saved.read_text() == StepSettings.effective(settings).model_dump_json()
    assert json.loads(saved.read_text())["xbrl_facts_enabled"] is False


def test_cli_run_is_one_job_that_ends_done_and_names_no_other_run(tmp_path, monkeypatch, pg):  # AC-70
    res, _, store, _ = _cli_run(tmp_path, monkeypatch)
    assert res.exit_code == 0, res.output
    run_id = res.output.split("Run complete: ")[1].split()[0]
    assert res.output.strip().endswith(f"Run complete: {run_id} (see runs/{run_id}/)")
    assert "Refresh runs started" not in res.output
    assert [(j["kind"], j["status"], j["run_id"]) for j in jobs(pg)] == [("run", "done", run_id)]
    assert store.load_manifest(run_id).status == "completed"


def test_cli_run_batch_marks_the_run_and_batches_the_clients(tmp_path, monkeypatch):
    res, _, _, seen = _cli_run(tmp_path, monkeypatch, "--batch")
    assert res.exit_code == 0, res.output
    assert isinstance(seen["llm"], BatchingLLMClient) and seen["settings"].llm_batch
    res, _, _, seen = _cli_run(tmp_path, monkeypatch)
    assert res.exit_code == 0, res.output
    assert not isinstance(seen["llm"], BatchingLLMClient)


def test_cli_batch_run_that_crashes_is_still_marked(tmp_path, monkeypatch):
    for flag in ("--batch", None):
        res, _, store, _ = _cli_run(tmp_path, monkeypatch, *([flag] if flag else []), crash=True)
        assert res.exit_code != 0
    assert sorted(str(m.params.get("batch")) for m in store.list_runs()) == ["None", "True"]
