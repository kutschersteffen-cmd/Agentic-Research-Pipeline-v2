"""run-inputs-in-postgres slice 2: policy versions and their activation log, drafts and the house universe setting
in Postgres (AC-28..AC-38, AC-86), and `arp stewardship import-files`."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from typer.testing import CliRunner

from arp.cli.stewardship import stewardship_app
from arp.db.migrations import alembic_config, current_revision, upgrade_head
from arp.stewardship import drafting
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.universe import HouseUniverseSetting
from tests.postgres_helpers import fresh_database

POLICY = "voting_guidelines"


def _content(n: int) -> dict:
    return {"positions": [{"issue_id": f"issue_{n}", "action": "for", "vote_target": "board", "parameters": {}, "rationale": f"reason {n}"}]}


def _in_threads(fn, args: list) -> list:
    with ThreadPoolExecutor(len(args)) as pool:
        return [f.result() for f in [pool.submit(fn, a) for a in args]]


def test_eight_saves_at_once_get_eight_numbers_and_keep_their_content(pg):  # AC-28, AC-29
    store = PolicyStore(pg)
    versions = _in_threads(lambda n: store.save(POLICY, _content(n), "", "a", {}), list(range(8)))
    assert sorted(versions) == list(range(1, 9))
    by_version = dict(zip(versions, range(8), strict=True))
    assert all(store.content(POLICY, v) == _content(n) for v, n in by_version.items())


def test_two_activations_at_once_are_two_ordered_rows_and_the_last_is_active(pg):  # AC-30, AC-31
    store = PolicyStore(pg)
    store.save(POLICY, _content(1), "", "a", {})
    store.save(POLICY, _content(2), "", "a", {})
    _in_threads(lambda args: store.activate(POLICY, *args), [(1, "b"), (2, "c")])
    with create_engine(pg).begin() as conn:
        ids = conn.execute(text("SELECT id, version FROM stw_policy_activations ORDER BY id")).all()
    assert len(ids) == 2 and ids[0][0] < ids[1][0]
    assert store.active_version(POLICY) == ids[-1][1] and [a["version"] for a in store.activations(POLICY)] == [r[1] for r in ids]


def test_the_four_eyes_rule_ignores_case_and_spaces_and_writes_no_row(pg):  # AC-32
    store = PolicyStore(pg)
    store.save(POLICY, _content(1), "", "Alice", {})
    with pytest.raises(ValueError, match="^Four-eyes rule:"):
        store.activate(POLICY, 1, "alice ")
    assert store.activations(POLICY) == [] and store.active_version(POLICY) == 0


def test_a_new_store_reads_the_same_versions(pg):  # AC-34
    store = PolicyStore(pg)
    v = store.save(POLICY, _content(1), "first", "a", {})
    store.activate(POLICY, v, "b")
    again = PolicyStore(pg)
    assert again.active_version(POLICY) == v and again.active(POLICY) == _content(1)
    assert [m["version"] for m in again.versions(POLICY)] == [0, 1] and again.versions(POLICY)[1]["note"] == "first"


def test_an_unknown_version_or_policy_is_a_key_error(pg):
    store = PolicyStore(pg)
    with pytest.raises(KeyError):
        store.content(POLICY, 7)
    with pytest.raises(KeyError):
        store.activate(POLICY, 7, "b")
    with pytest.raises(KeyError):
        store.versions("nope")


def test_a_negative_version_is_rejected_and_writes_no_row(pg):
    store = PolicyStore(pg)
    with pytest.raises(KeyError):
        store.activate(POLICY, -1, "b")
    assert store.activations(POLICY) == [] and store.active_version(POLICY) == 0


def test_two_drafts_at_once_are_both_listed_in_order(pg):  # AC-37
    store = drafting.DraftStore(pg)
    drafts = [{"draft_id": f"drf_{c}", "created_at": "2026-12-20T10:00:00+00:00", "status": "draft"} for c in "ba"]
    _in_threads(store.save, drafts)
    assert [d["draft_id"] for d in store.list()] == ["drf_a", "drf_b"]
    with pytest.raises(KeyError):
        store.get("../x")
    assert store.get("drf_a")["status"] == "draft"


def test_the_house_setting_lives_in_postgres_not_in_a_file(pg, tmp_path, monkeypatch):  # AC-38
    from arp.config import get_settings

    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path / "streams"))
    get_settings.cache_clear()
    HouseUniverseSetting(pg).set("sample", "A. Reviewer")
    assert HouseUniverseSetting(pg).get()["source"] == "sample"
    assert not (tmp_path / "streams").exists()
    assert HouseUniverseSetting(pg).get()["set_by"] == "A. Reviewer"


# --- import-files (AC-35, AC-36) ---

def _streams(root) -> None:
    (root / "policies" / POLICY).mkdir(parents=True)
    for n, by in ((1, "Alice"), (2, "Bob")):
        rec = {"version": n, "note": f"n{n}", "created_by": by, "created_at": f"2026-12-0{n}T09:00:00+00:00", "content": _content(n)}
        (root / "policies" / POLICY / f"v{n}.json").write_text(json.dumps(rec))
    rows = [{"version": 1, "approved_by": "Bob", "approved_at": "2026-12-03T09:00:00+00:00"}, {"version": 2, "approved_by": "Carol", "approved_at": "2026-12-04T09:00:00+00:00"}]
    (root / "policies" / POLICY / "activations.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (root / "drafts").mkdir()
    for c in "ab":
        (root / "drafts" / f"drf_{c}.json").write_text(json.dumps({"draft_id": f"drf_{c}", "created_at": "2026-12-05T09:00:00+00:00", "status": "draft"}))
    (root / "house").mkdir()
    (root / "house" / "universe.json").write_text(json.dumps({"source": "sample", "set_by": "x", "set_at": "2026-12-06T09:00:00+00:00"}))


def test_import_files_copies_once_keeps_who_and_when_and_leaves_the_files(pg, tmp_path):
    _streams(tmp_path)
    def run():
        return CliRunner().invoke(stewardship_app, ["import-files", "--streams-dir", str(tmp_path)])

    first = run()
    assert first.exit_code == 0, repr(first.exception)
    assert first.output.strip().splitlines()[-1] == "imported versions=2 activations=2 drafts=2 house=1 selection=0"  # AC-35
    second = run()
    assert second.output.strip().splitlines()[-1] == "imported versions=0 activations=0 drafts=0 house=0 selection=0"  # AC-36
    store = PolicyStore(pg)
    assert [(m["created_by"], m["created_at"]) for m in store.versions(POLICY)[1:]] == [("Alice", "2026-12-01T09:00:00+00:00"), ("Bob", "2026-12-02T09:00:00+00:00")]
    assert store.activations(POLICY) == [{"version": 1, "approved_by": "Bob", "approved_at": "2026-12-03T09:00:00+00:00"}, {"version": 2, "approved_by": "Carol", "approved_at": "2026-12-04T09:00:00+00:00"}]
    assert store.active_version(POLICY) == 2 and HouseUniverseSetting(pg).get()["set_at"] == "2026-12-06T09:00:00+00:00"
    assert (tmp_path / "policies" / POLICY / "v1.json").exists() and (tmp_path / "drafts" / "drf_a.json").exists()


def test_import_skips_a_policy_that_already_has_rows_and_reports_it(pg, tmp_path):
    _streams(tmp_path)
    store = PolicyStore(pg)
    v = store.save(POLICY, _content(9), "db", "Dana", {})
    store.activate(POLICY, v, "Erin")
    (tmp_path / "policies" / "no_such_policy").mkdir()
    done = CliRunner().invoke(stewardship_app, ["import-files", "--streams-dir", str(tmp_path)])
    assert done.exit_code == 0, repr(done.exception)
    assert f"skipped policy {POLICY}: already in Postgres, not imported" in done.output and "skipped policy no_such_policy: unknown policy" in done.output
    assert done.output.strip().splitlines()[-1] == "imported versions=0 activations=0 drafts=2 house=1 selection=0"
    assert [m["version"] for m in store.versions(POLICY)] == [0, v] and store.activations(POLICY) == [
        {"version": v, "approved_by": "Erin", "approved_at": store.activations(POLICY)[0]["approved_at"]}
    ]


def test_an_activation_line_without_a_time_is_not_imported_twice(pg, tmp_path):
    _streams(tmp_path)
    (tmp_path / "policies" / POLICY / "activations.jsonl").write_text(json.dumps({"version": 1, "approved_by": "Bob"}) + "\n")
    for _ in range(2):
        assert CliRunner().invoke(stewardship_app, ["import-files", "--streams-dir", str(tmp_path)]).exit_code == 0
    assert [a["version"] for a in PolicyStore(pg).activations(POLICY)] == [1]


def test_the_downgrade_drops_both_policy_tables(pg):  # AC-86
    with fresh_database(pg) as dsn:
        upgrade_head(dsn)
        head = current_revision(dsn)
        command.downgrade(alembic_config(dsn), "0032_evidence_reindex")  # the revision before slice 2, whatever lies on top of it
        assert current_revision(dsn) == "0032_evidence_reindex"
        with create_engine(dsn).connect() as conn:
            for table in ("stw_policy_versions", "stw_policy_activations"):
                assert conn.execute(text("SELECT to_regclass(:t)"), {"t": table}).scalar_one() is None
        command.upgrade(alembic_config(dsn), "head")
        assert current_revision(dsn) == head
