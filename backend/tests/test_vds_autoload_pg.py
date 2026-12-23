"""The worker's daily VDS load: it loads new or changed ISS files by itself, once they are stable, and only when it is switched on."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from typer.testing import CliRunner

from arp.cli import app as cli
from arp.config import Settings, get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.worker.vds_autoload import load_new_vds_files
from tests.test_vds_load_pg import _counts, _fixture, _proposal


def _settings(dsn: str, directory: Path | None, *, auto_load: bool = True, customer: int | None = 1) -> Settings:
    return Settings(anthropic_api_key="unused", postgres_dsn=dsn, vds_data_dir=directory, vds_customer_id=customer, vds_auto_load=auto_load)


T0 = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)


def _load_stable(cfg: Settings):
    """Two passes an hour apart: the first only sees the files, the second loads them."""
    first = load_new_vds_files(cfg, T0)
    return first, load_new_vds_files(cfg, T0 + timedelta(hours=1))


def test_nothing_is_loaded_while_the_switch_is_off(pg, tmp_path):
    _fixture(tmp_path)
    assert load_new_vds_files(_settings(pg, tmp_path, auto_load=False)) is None
    assert _counts(pg) == (0, 0, 0) and JsonDocumentRepo(pg, "vds_autoload").get("last") is None


def test_a_missing_folder_or_customer_id_is_recorded_not_silent(pg, tmp_path):
    assert load_new_vds_files(_settings(pg, None)) is None
    assert "ARP_VDS_DATA_DIR" in JsonDocumentRepo(pg, "vds_autoload").get("last")["problem"]
    _fixture(tmp_path)
    assert load_new_vds_files(_settings(pg, tmp_path, customer=None)) is None
    assert _counts(pg) == (0, 0, 0)


def test_files_load_only_when_they_are_the_same_on_two_passes_and_never_twice(pg, tmp_path):
    _fixture(tmp_path)
    cfg = _settings(pg, tmp_path)
    first, second = _load_stable(cfg)
    assert _counts(pg) == (3, 6, 6) and "done" not in first["years"]["2025"]
    assert second["years"]["2025"]["summary"]["meetings"] == {"created": 2, "updated": 0, "unchanged": 0}
    assert '"DE' in JsonDocumentRepo(pg, "vote_screen").get("latest")["cube"]  # the file of Voting Analytics is ready
    assert load_new_vds_files(cfg, T0 + timedelta(hours=2)) is None  # the same files are not read again
    assert _counts(pg) == (3, 6, 6)


def test_a_file_that_is_still_being_copied_is_not_loaded(pg, tmp_path):
    _fixture(tmp_path)
    cfg = _settings(pg, tmp_path)
    load_new_vds_files(cfg, T0)
    path = tmp_path / "ballots_2025.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text(lines[0], encoding="utf-8")  # cut after the first line
    state = load_new_vds_files(cfg, T0 + timedelta(hours=1))  # the 2025 files changed since the last pass: they are only seen again
    assert "done" not in state["years"]["2025"] and state["years"]["2024"]["done"]
    assert _counts(pg) == (1, 1, 1)  # only the 2024 meeting, whose files stayed the same


def test_files_that_contradict_each_other_store_nothing_and_are_not_retried(pg, tmp_path):
    _fixture(tmp_path)
    (tmp_path / "ballots_2025.jsonl").write_text(json.dumps({"meeting_id": 99, "proposals": []}), encoding="utf-8")  # a meeting no file holds
    cfg = _settings(pg, tmp_path)
    failed = _load_stable(cfg)[1]
    assert "summary" not in failed["years"]["2025"] and failed["years"]["2025"]["error"]
    assert failed["years"]["2024"]["summary"]["meetings"]["created"] == 1  # the other year still loaded
    assert _counts(pg)[0] == 1
    assert load_new_vds_files(cfg, T0 + timedelta(hours=2)) is None


def test_a_reload_that_shifts_stored_items_is_refused(pg, tmp_path):
    _fixture(tmp_path)
    cfg = _settings(pg, tmp_path)
    _load_stable(cfg)
    before = _counts(pg)
    path = tmp_path / "ballots_2025.jsonl"
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    lines[0]["proposals"].insert(0, _proposal("Approve a new first proposal", "For", "For", False))  # shifts the n-th item of meeting 1
    path.write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")
    os.utime(path, ns=(2, 2))
    _load_stable(cfg)
    entry = JsonDocumentRepo(pg, "vds_autoload").get("last")["years"]["2025"]
    assert "already stored" in entry["error"] and _counts(pg) == before


def test_years_the_script_does_not_load_by_default_are_left_out(pg, tmp_path):
    _fixture(tmp_path)
    (tmp_path / "meetings_2019.json").write_text(json.dumps({"data": []}), encoding="utf-8")
    state = _load_stable(_settings(pg, tmp_path))[1]
    assert set(state["years"]) == {"2024", "2025"}


def test_the_status_command_prints_the_state(pg, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    get_settings.cache_clear()
    try:
        assert "has not run yet" in CliRunner().invoke(cli, ["db", "vds-autoload-status"]).output
        _fixture(tmp_path)
        _load_stable(_settings(pg, tmp_path))
        assert '"done"' in CliRunner().invoke(cli, ["db", "vds-autoload-status"]).output
    finally:
        get_settings.cache_clear()


def test_two_quick_passes_do_not_count_as_a_file_that_held_still(pg, tmp_path):  # two worker restarts in a row
    _fixture(tmp_path)
    cfg = _settings(pg, tmp_path)
    load_new_vds_files(cfg, T0)
    state = load_new_vds_files(cfg, T0 + timedelta(minutes=5))
    assert state is None and _counts(pg) == (0, 0, 0)
    assert load_new_vds_files(cfg, T0 + timedelta(minutes=11))["years"]["2025"]["done"]


def test_a_malformed_year_is_recorded_and_the_other_years_still_load(pg, tmp_path):
    _fixture(tmp_path)
    (tmp_path / "meetings_2024.json").write_text(json.dumps({"data": [{"companyname": "No id"}]}), encoding="utf-8")  # no meetingid
    state = _load_stable(_settings(pg, tmp_path))[1]
    assert "KeyError" in state["years"]["2024"]["error"] and state["years"]["2025"]["summary"]["items"]["created"] == 5
    assert _counts(pg)[1] == 5


def test_the_files_of_a_new_year_load_without_a_code_change(pg, tmp_path, monkeypatch):
    from arp.domains.stewardiq.vds_load import default_years

    assert default_years()[0] == 2023 and default_years()[-1] == datetime.now(UTC).year
    _fixture(tmp_path)
    (tmp_path / "meetings_2027.json").write_text(json.dumps({"data": []}), encoding="utf-8")
    monkeypatch.setattr("arp.worker.vds_autoload.default_years", lambda: (2023, 2024, 2025, 2026, 2027))
    assert set(_load_stable(_settings(pg, tmp_path))[1]["years"]) == {"2024", "2025", "2027"}
