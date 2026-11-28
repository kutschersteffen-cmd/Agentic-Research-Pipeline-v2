"""Spec workbench-review-fixes adapted for Postgres cutover (Rule R3): selection, programme, and note stores
under concurrent writers, refused changes, and damaged legacy JSONL lines during import."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("zen")

from arp.api.deps import get_stream_store  # noqa: E402
from arp.api.main import app  # noqa: E402
from arp.config import get_settings  # noqa: E402
from arp.stewardship import worklist  # noqa: E402
from arp.stewardship.config_store import StreamStore  # noqa: E402
from arp.stewardship.import_jsonl import import_stewardship_jsonl  # noqa: E402
from arp.stewardship.notes import NoteLog  # noqa: E402
from arp.stewardship.programmes import ProgrammeLog  # noqa: E402

pytestmark = pytest.mark.usefixtures("pg")

Q = worklist.cycle_of(datetime.now(UTC).date())
BACKEND = Path(__file__).resolve().parents[1]


def _parallel(*scripts: str, dsn: str) -> list[str]:
    env = {**os.environ, "ARP_POSTGRES_DSN": dsn}
    procs = [
        subprocess.Popen([sys.executable, "-c", s], cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for s in scripts
    ]
    out = []
    for p in procs:
        stdout, stderr = p.communicate(timeout=120)
        assert p.returncode == 0, stderr
        out.append(stdout)
    return out


def test_confirm_and_remove_concurrent_never_lose_a_confirmed_row(pg, tmp_path):
    names = {f"C{n}": f"C{n}" for n in range(1, 31)}
    log = worklist.SelectionLog(tmp_path)
    today = datetime.now(UTC).date()
    log.change(Q, today, names, list(names), [], "setup", 0)

    def do_confirm():
        return log.confirm(Q, today, "confirmer", 0)

    def do_remove():
        import contextlib

        for n in range(1, 31):
            with contextlib.suppress(ValueError):
                log.change(Q, today, {f"C{n}": f"C{n}"}, [], [f"C{n}"], "remover", 0)

    with ThreadPoolExecutor(2) as pool:
        f_conf = pool.submit(do_confirm)
        f_rem = pool.submit(do_remove)
        confirmed_count, _ = f_conf.result()
        f_rem.result()

    rows = log.rows(Q)
    assert all(r["status"] == "confirmed" for r in rows)
    assert len(rows) == confirmed_count


def test_a_removed_event_after_confirmation_is_refused(tmp_path):
    log = worklist.SelectionLog(tmp_path)
    today = datetime.now(UTC).date()
    log.change(Q, today, {"A": "A"}, ["A"], [], "u", 0)
    log.confirm(Q, today, "v", 0)
    with pytest.raises(ValueError, match="confirmed selections cannot be removed"):
        log.change(Q, today, {"A": "A"}, [], ["A"], "stale", 0)
    assert [(r["issuer_id"], r["status"], r["confirmed_by"]) for r in log.rows(Q)] == [("A", "confirmed", "v")]


def test_damaged_jsonl_lines_skipped_on_import(pg, tmp_path):
    good_selection = {"event": "added", "issuer_id": "A", "by": "u", "at": "2026-11-01T00:00:00+00:00", "weights_version": 0}
    good_programme = {"event": "proposed", "programme_id": "climate", "issuer_id": "A", "by": "u", "at": "2026-11-01T00:00:00+00:00"}
    sel_path = tmp_path / "selection" / Q / "house.jsonl"
    prog_path = tmp_path / "programmes" / "events.jsonl"
    for path, good, damaged in (
        (sel_path, good_selection, {k: v for k, v in good_selection.items() if k != "issuer_id"}),
        (prog_path, good_programme, {k: v for k, v in good_programme.items() if k != "issuer_id"}),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json\n" + json.dumps(good) + "\n" + json.dumps(damaged) + "\n")
    report = import_stewardship_jsonl(pg, tmp_path)
    assert len(report.skipped_malformed) == 4
    assert [r["issuer_id"] for r in worklist.SelectionLog(tmp_path).rows(Q)] == ["A"]
    assert [m["issuer_id"] for m in ProgrammeLog(tmp_path).programme("climate")["members"]] == ["A"]


def test_parallel_programme_creates_in_two_processes(pg, tmp_path):
    names = [f"Programme {n}" for n in range(25)]
    script = (
        "from pathlib import Path; from arp.stewardship.programmes import ProgrammeLog\n"
        f"log = ProgrammeLog(Path({str(tmp_path)!r}))\n"
        f"for name in {names!r}:\n"
        "    try:\n"
        "        log.create(name, 'u')\n"
        "    except ValueError as exc:\n"
        "        print(exc)\n"
    )
    refused = [line for out in _parallel(script, script, dsn=pg) for line in out.splitlines()]
    created = [p for p in ProgrammeLog(tmp_path).programmes() if not p["built_in"]]
    assert sorted(p["name"] for p in created) == sorted(names)
    ids = {n: n.lower().replace(" ", "_") for n in names}
    assert sorted(refused) == sorted(
        next(m for m in (f"A programme named {n} exists", f"A programme with id {ids[n]} exists") if m in refused) for n in names
    )


def test_parallel_notes_in_two_processes(pg, tmp_path):
    script = (
        "from pathlib import Path; from arp.stewardship.notes import NoteLog\n"
        f"log = NoteLog(Path({str(tmp_path)!r}))\n"
        "for n in range(100): log.add('SYN01', 'x' * 500 + str(n), 'u', 'house')\n"
    )
    _parallel(script, script, dsn=pg)
    assert len(NoteLog(tmp_path).notes("SYN01")) == 200


# --- through the API, on Fixture W ---


@pytest.fixture
def root(sample_house_universe, pg):
    return get_settings().stewardship_streams_dir


@pytest.fixture
def client(root, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))
    get_settings.cache_clear()
    app.dependency_overrides[get_stream_store] = lambda: StreamStore(root)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_stream_store, None)


def _members(client) -> list[tuple[str, str]]:
    return [(m["issuer_id"], m["status"]) for m in client.get("/api/stewardship/programmes/climate").json()["members"]]


def _change(client, **body):
    return client.post("/api/stewardship/programmes/climate/members", json=body)


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"end": ["SYN05"], "reason": "x"}, "not a confirmed member: SYN05"),
        ({"remove": ["SYN05"]}, "not a proposed member: SYN05"),
        ({"add": ["SYN05"], "end": ["SYN05"], "reason": "x"}, "A company can only be in one of add, remove and end: SYN05"),
        ({"end": ["SYN05"]}, "Ending a membership needs a reason"),
        ({"add": ["SYN03"], "remove": ["NOT_A_COMPANY"]}, "not a proposed member: NOT_A_COMPANY"),
        ({"add": ["NOPE", "SYN03"], "remove": ["SYN03"]}, "unknown company: NOPE"),
        ({"add": ["SYN04", "SYN03"], "remove": ["SYN03", "SYN04"], "end": ["SYN04"]},
         "A company can only be in one of add, remove and end: SYN04, SYN03"),
    ],
)  # fmt: skip
def test_programme_refusals_write_nothing(client, body, detail):
    r = _change(client, **body)
    assert (r.status_code, r.json()["detail"]) == (422, detail)
    assert _members(client) == []


def test_programme_member_states(client):
    assert _change(client, add=["SYN03"]).status_code == 200
    assert _change(client, end=["SYN03"], reason="x").json()["detail"] == "not a confirmed member: SYN03"
    assert _members(client) == [("SYN03", "proposed")]
    assert _change(client, remove=["SYN03"]).status_code == 200 and _members(client) == []
    assert _change(client, add=["SYN03"]).status_code == 200
    assert client.post("/api/stewardship/programmes/climate/confirm", json={}).status_code == 200
    assert _change(client, remove=["SYN03"]).json()["detail"] == "confirmed members are ended, not removed"
    assert _change(client, add=["SYN03"]).status_code == 200 and _members(client) == [("SYN03", "confirmed")]


def test_selection_keeps_a_confirmed_row(client):
    assert client.post("/api/stewardship/selection", json={"cycle": Q, "add": ["SYN03"]}).status_code == 200
    assert client.post("/api/stewardship/selection/confirm", json={"cycle": Q}).status_code == 200
    assert client.post("/api/stewardship/selection", json={"cycle": Q, "add": ["SYN03"]}).status_code == 200
    rows = client.get("/api/stewardship/selection", params={"cycle": Q}).json()["rows"]
    assert [(r["issuer_id"], r["status"], r["confirmed_by"]) for r in rows] == [("SYN03", "confirmed", "Test")]
    assert client.get("/api/stewardship/worklist").status_code == 200


def test_wrong_typed_keys_in_legacy_jsonl_are_skipped_on_import(pg, tmp_path):
    sel_path = tmp_path / "selection" / Q / "house.jsonl"
    prog_path = tmp_path / "programmes" / "events.jsonl"
    for path, lines in (
        (sel_path, [{"event": "added", "issuer_id": ["x"], "by": "u", "at": "2026-11-01", "weights_version": 0}]),
        (
            prog_path,
            [
                {"event": "proposed", "programme_id": {"x": 1}, "by": "u", "at": "2026-11-01", "issuer_id": "S"},
                {"event": "created", "programme_id": "p", "name": None, "by": "u", "at": "2026-11-01"},
            ],
        ),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    report = import_stewardship_jsonl(pg, tmp_path)
    assert len(report.skipped_malformed) == 3
    assert worklist.SelectionLog(tmp_path).rows(Q) == []
    assert ProgrammeLog(tmp_path).create("New", "u")["name"] == "New"
    # Second re-import is idempotent and writes zero rows
    report2 = import_stewardship_jsonl(pg, tmp_path)
    assert sum(report2.counts.values()) == 0
    assert len(report2.skipped_malformed) == 3


def test_postgres_stores_reject_blank_or_model_actors_and_write_no_files(pg, tmp_path):
    today = datetime.now(UTC).date()
    sel = worklist.SelectionLog(tmp_path)
    progs = ProgrammeLog(tmp_path)
    notes = NoteLog(tmp_path)

    for bad_actor in ("", "   ", "model", "MODEL"):
        with pytest.raises(ValueError):
            sel.change(Q, today, {"A": "A"}, ["A"], [], bad_actor, 0)
        with pytest.raises(ValueError):
            progs.create("Forbidden", bad_actor)
        with pytest.raises(ValueError):
            notes.add("SYN01", "Note body", bad_actor, "house")

    assert sel.rows(Q) == []
    assert notes.notes("SYN01") == []
    assert list(tmp_path.rglob("*")) == []


def test_duplicate_programme_creation_and_empty_note_refused(pg, tmp_path):
    progs = ProgrammeLog(tmp_path)
    notes = NoteLog(tmp_path)
    created = progs.create("Water Transition", "alice")
    assert created["name"] == "Water Transition"
    with pytest.raises(ValueError, match="exists"):
        progs.create("Water Transition", "bob")
    with pytest.raises(ValueError):
        notes.add("SYN01", "   ", "alice", "house")
    assert notes.notes("SYN01") == []
    assert list(tmp_path.rglob("*")) == []
