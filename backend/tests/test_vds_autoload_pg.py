"""The worker's daily VDS load: it loads new or changed ISS files by itself, once, and only when it is switched on."""

from __future__ import annotations

import json
import os
from pathlib import Path

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.worker.vds_autoload import load_new_vds_files
from tests.test_vds_load_pg import _counts, _fixture


def _settings(dsn: str, directory: Path | None, *, auto_load: bool = True) -> Settings:
    return Settings(anthropic_api_key="unused", postgres_dsn=dsn, vds_data_dir=directory, vds_customer_id=1, vds_auto_load=auto_load)


def test_nothing_is_loaded_while_the_switch_is_off(pg, tmp_path):
    _fixture(tmp_path)
    assert load_new_vds_files(_settings(pg, tmp_path, auto_load=False)) is None
    assert load_new_vds_files(_settings(pg, None)) is None  # no folder set
    assert _counts(pg) == (0, 0, 0)


def test_new_files_load_once_and_a_changed_file_loads_again(pg, tmp_path):
    _fixture(tmp_path)
    cfg = _settings(pg, tmp_path)
    first = load_new_vds_files(cfg)
    assert first["summary"]["meetings"] == {"created": 3, "updated": 0, "unchanged": 0}
    assert _counts(pg) == (3, 6, 6)
    assert load_new_vds_files(cfg) is None  # the same files are not read again
    path = tmp_path / "ballots_2024.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    os.utime(path, ns=(1, 1))  # a touched file counts as changed
    again = load_new_vds_files(cfg)
    assert again["summary"]["items"] == {"created": 0, "updated": 0, "unchanged": 6}
    assert _counts(pg) == (3, 6, 6)  # nothing added, nothing deleted


def test_files_that_contradict_each_other_store_nothing_and_are_not_retried(pg, tmp_path):
    _fixture(tmp_path)
    (tmp_path / "ballots_2025.jsonl").write_text(json.dumps({"meeting_id": 99, "proposals": []}), encoding="utf-8")  # a meeting no file holds
    cfg = _settings(pg, tmp_path)
    failed = load_new_vds_files(cfg)
    assert "summary" not in failed and failed["error"]
    assert _counts(pg) == (0, 0, 0)
    assert load_new_vds_files(cfg) is None
    assert JsonDocumentRepo(pg, "vds_autoload").get("last")["error"] == failed["error"]
