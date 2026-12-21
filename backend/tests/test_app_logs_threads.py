"""run-inputs-in-postgres slice 3: the append-only logs as `app_log_rows`, the Ask threads as `agent_threads` and
`agent_turns` (AC-42..AC-55), and the selection import of `arp stewardship import-files`."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date

import pytest
from alembic import command
from sqlalchemy import create_engine, event, text
from typer.testing import CliRunner

from arp.agent.router import TurnStore
from arp.cli.stewardship import stewardship_app
from arp.db.engine import get_engine
from arp.db.migrations import alembic_config
from arp.schemas.issuer import IdentifierMap
from arp.stewardship.trigger_store import TriggerStore
from arp.stewardship.worklist import SelectionLog
from arp.storage.identifier_map import IdentifierMapStore
from tests.postgres_helpers import fresh_database

BEFORE, AFTER = "0033_stw_policy_versions", "0034_app_logs_agent_threads"
LOGS = {  # namespace -> (doc_key, list key, rows)
    "stewardship_triggers": ("events", "rows", [{"event": "run", "month": "2026-01", "triggers": [], "at": "t1"}, {"event": "transition", "trigger_id": "x", "status": "resolved", "at": "t2"}]),
    "stewardship_notes": ("all", "notes", [{"note_id": "n1", "text": "a"}, {"note_id": "n2", "text": "b"}, {"note_id": "n3", "text": "c"}]),
    "stewardship_programmes": ("events", "events", [{"event": "created", "programme_id": "p", "name": "P"}, {"event": "proposed", "issuer_id": "A"}]),
    "identifier_map": ("rows", "rows", [{"issuer_key": "K", "scheme": "CIK", "value": "1"}, {"issuer_key": "K", "scheme": "LEI", "value": "2"}]),
    "topic_candidates": ("all", "candidates", [{"candidate_id": "c1"}, {"candidate_id": "c2"}]),
}
THREADS = {"t1": ("alice", ["u1", "u2", "u3"]), "t2": ("bob", ["u4"])}


def _seed(conn) -> None:
    insert = text("INSERT INTO app_documents (namespace, doc_key, payload) VALUES (:ns, :k, CAST(:p AS jsonb))")
    for ns, (key, list_key, rows) in LOGS.items():
        conn.execute(insert, {"ns": ns, "k": key, "p": json.dumps({list_key: rows})})
    for n, (thread_id, (user, turn_ids)) in enumerate(THREADS.items()):
        conn.execute(insert, {"ns": "agent_thread", "k": thread_id, "p": json.dumps({"asked_by": user, "turn_ids": turn_ids})})
        for i, turn_id in enumerate(turn_ids):
            body = {"turn_id": turn_id, "thread_id": thread_id, "question": f"q {turn_id}", "asked_by": user, "context": {"workspace": "argus"},
                    "created_at": f"2026-12-0{n + 1}T10:0{i}:00+00:00"}
            conn.execute(insert, {"ns": "agent_turn", "k": turn_id, "p": json.dumps(body)})


def _state(conn) -> dict:
    log = {r[0]: r[1] for r in conn.execute(text("SELECT log, jsonb_agg(body ORDER BY id) FROM app_log_rows GROUP BY log"))}
    turns = [list(r) for r in conn.execute(text("SELECT turn_id, thread_id, seq, body FROM agent_turns ORDER BY thread_id, seq"))]
    threads = [list(r) for r in conn.execute(text("SELECT thread_id, asked_by FROM agent_threads ORDER BY thread_id"))]
    return {"log": log, "turns": turns, "threads": threads}


def test_the_upgrade_moves_the_logs_and_threads_in_order_and_empties_the_sources(pg):  # AC-42, AC-43
    with fresh_database(pg) as dsn:
        cfg = alembic_config(dsn)
        command.upgrade(cfg, BEFORE)
        with create_engine(dsn).begin() as conn:
            _seed(conn)
        command.upgrade(cfg, AFTER)
        with create_engine(dsn).begin() as conn:
            state = _state(conn)
            assert state["log"] == {ns: rows for ns, (_k, _l, rows) in LOGS.items()}
            assert state["threads"] == [["t1", "alice"], ["t2", "bob"]]
            assert [(t[0], t[1], t[2], t[3]["question"]) for t in state["turns"]] == [
                ("u1", "t1", 0, "q u1"), ("u2", "t1", 1, "q u2"), ("u3", "t1", 2, "q u3"), ("u4", "t2", 0, "q u4")]
            assert state["turns"][0][3]["created_at"] == "2026-12-01T10:00:00+00:00"
            assert conn.execute(text("SELECT updated_at FROM agent_threads WHERE thread_id = 't1'")).scalar_one().isoformat() == "2026-12-01T10:02:00+00:00"
            namespaces = [*LOGS, "agent_thread", "agent_turn"]
            assert conn.execute(text("SELECT count(*) FROM app_documents WHERE namespace = ANY(:n)"), {"n": namespaces}).scalar_one() == 0


def test_the_downgrade_writes_the_sources_back_and_a_second_upgrade_matches_the_first(pg):  # AC-44, AC-45
    with fresh_database(pg) as dsn:
        cfg = alembic_config(dsn)
        command.upgrade(cfg, BEFORE)
        with create_engine(dsn).begin() as conn:
            _seed(conn)
            before = {r[0] + "/" + r[1]: r[2] for r in conn.execute(text("SELECT namespace, doc_key, payload FROM app_documents"))}
        command.upgrade(cfg, AFTER)
        with create_engine(dsn).begin() as conn:
            first = _state(conn)
        command.downgrade(cfg, BEFORE)
        with create_engine(dsn).begin() as conn:
            after = {r[0] + "/" + r[1]: r[2] for r in conn.execute(text("SELECT namespace, doc_key, payload FROM app_documents"))}
            assert conn.execute(text("SELECT to_regclass('app_log_rows')")).scalar_one() is None
        assert after == before
        command.upgrade(cfg, AFTER)
        with create_engine(dsn).begin() as conn:
            assert _state(conn) == first


@contextmanager
def _statements(dsn: str, fail_on: str | None = None):
    """The statements the engine runs; with `fail_on`, a statement that starts with it raises."""
    seen: list[str] = []
    engine = get_engine(dsn)

    def listener(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)
        if fail_on and statement.lstrip().upper().startswith(fail_on.upper()):
            raise RuntimeError("forced failure")

    event.listen(engine, "before_cursor_execute", listener)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", listener)


def test_eight_writers_append_200_events_and_none_is_an_update(pg):  # AC-46, AC-47
    def append(n: int) -> None:
        store = TriggerStore(dsn=pg)
        for i in range(25):
            store.record_standards(f"d{n}", f"2026-12-{i + 1:02d}", [])

    with _statements(pg) as seen, ThreadPoolExecutor(8) as pool:
        list(pool.map(append, range(8)))
    with create_engine(pg).begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM app_log_rows WHERE log = 'stewardship_triggers'")).scalar_one() == 200
    assert not [s for s in seen if s.lstrip().upper().startswith("UPDATE")]
    assert not [s for s in seen if "app_documents" in s]


def test_a_failed_replace_leaves_the_old_identifier_rows_and_a_good_one_swaps_them(pg):  # AC-49, AC-50
    store = IdentifierMapStore(dsn=pg)
    rows = [IdentifierMap(issuer_key=k, scheme="CIK", value=v) for k, v in (("A", "1"), ("B", "2"), ("C", "3"))]
    store.replace(rows)
    new = [IdentifierMap(issuer_key="D", scheme="CIK", value="4")]
    with _statements(pg, fail_on="INSERT INTO app_log_rows"), pytest.raises(RuntimeError):
        store.replace(new)
    assert store.rows() == rows
    store.replace(new)
    assert store.rows() == new


def test_the_selection_log_folds_added_removed_and_confirmed_events(pg):  # AC-51
    log, today = SelectionLog(pg), date(2026, 11, 15)
    names = {c: f"Co {c}" for c in "ABCDEFGHIJ"}
    log.change("2026-Q4", today, names, list("ABCDEF"), [], "u1", 3)
    log.change("2026-Q4", today, names, [], ["B", "C"], "u1", 3)
    log.change("2026-Q4", today, names, ["G", "H"], [], "u1", 3)
    assert log.confirm("2026-Q4", today, "u2", 3) == (6, [])
    log.change("2026-Q4", today, names, ["I", "J"], [], "u3", 4)
    log.change("2026-Q4", today, names, [], ["I"], "u3", 4)
    rows = log.rows("2026-Q4")
    assert [(r["issuer_id"], r["company"], r["status"], r["proposed_by"], r["confirmed_by"], r["weights_version"]) for r in rows] == [
        ("A", "Co A", "confirmed", "u1", "u2", 3), ("D", "Co D", "confirmed", "u1", "u2", 3), ("E", "Co E", "confirmed", "u1", "u2", 3),
        ("F", "Co F", "confirmed", "u1", "u2", 3), ("G", "Co G", "confirmed", "u1", "u2", 3), ("H", "Co H", "confirmed", "u1", "u2", 3),
        ("J", "Co J", "proposed", "u3", None, 4)]
    assert log.rows("2026-Q3") == [] and list(log.all_rows("2026-Q4")) == ["house"]


def test_import_files_copies_the_selection_files_once_and_skips_damaged_lines(pg, tmp_path):  # AC-52
    folder = tmp_path / "selection" / "2026-Q4"
    folder.mkdir(parents=True)
    events = [{"event": "added", "issuer_id": f"C{n}", "company": f"Co {n}", "by": "u", "at": "2026-11-01T09:00:00+00:00", "weights_version": 1} for n in range(11)]
    events.append({"event": "confirmed", "issuer_id": "C0", "by": "v", "at": "2026-11-02T09:00:00+00:00", "weights_version": 1})
    wrong_typed = {**events[0], "issuer_id": ["x"]}  # a list there would break the fold of every later read
    damaged = ["not json", json.dumps({"event": "added"}), json.dumps(wrong_typed), json.dumps(["x"])]
    (folder / "house.jsonl").write_text(damaged[0] + "\n" + "".join(json.dumps(e) + "\n" for e in events) + "".join(line + "\n" for line in damaged[1:]))

    def run() -> str:
        done = CliRunner().invoke(stewardship_app, ["import-files", "--streams-dir", str(tmp_path)])
        assert done.exit_code == 0, repr(done.exception)
        return done.output.strip().splitlines()[-1]

    assert run().endswith(" selection=12")
    with create_engine(pg).begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM app_log_rows WHERE log = 'stewardship_selection' AND scope = '2026-Q4/house'")).scalar_one() == 12
    assert run().endswith(" selection=0")
    assert [r["status"] for r in SelectionLog(pg).rows("2026-Q4")][:2] == ["confirmed", "proposed"]
    assert (folder / "house.jsonl").exists()


def _many_threads(pg) -> None:
    with create_engine(pg).begin() as conn:
        conn.execute(text(
            "INSERT INTO agent_threads (thread_id, asked_by, created_at, updated_at) "
            "SELECT 't' || n, 'user' || (n % 20), now() - make_interval(mins => 6000 - n), now() - make_interval(mins => 6000 - n) FROM generate_series(1, 5000) n"))
        conn.execute(text(
            "INSERT INTO agent_turns (turn_id, thread_id, seq, asked_by, body) "
            "SELECT 't' || n || '_' || s, 't' || n, s, 'user' || (n % 20), "
            "jsonb_build_object('question', 'question ' || n || ' ' || s, 'context', jsonb_build_object('workspace', 'argus'), 'created_at', 'x') "
            "FROM generate_series(1, 5000) n, generate_series(0, 5) s"))


def test_listing_threads_is_one_statement_and_at_most_50_newest_first(pg):  # AC-53, AC-54
    _many_threads(pg)
    store = TurnStore(pg)
    with _statements(pg) as seen:
        found = store.threads("user7")
    assert len(seen) == 1
    assert len(found) == 50 and all(t["turns"] == 6 and t["workspace"] == "argus" for t in found)
    assert [t["updated_at"] for t in found] == sorted((t["updated_at"] for t in found), reverse=True)
    with create_engine(pg).begin() as conn:
        want = conn.execute(text("SELECT thread_id FROM agent_threads WHERE asked_by = 'user7' ORDER BY updated_at DESC LIMIT 50")).scalars().all()
    assert [t["thread_id"] for t in found] == want
    assert found[0]["title"].startswith("question ")


def test_a_turn_is_not_stored_when_its_thread_cannot_be_updated(pg):  # AC-55
    store = TurnStore(pg)
    for n in range(3):
        store.add({"turn_id": f"a{n}", "thread_id": "T", "question": f"q{n}"}, "alice", {"workspace": "argus"})
    with _statements(pg, fail_on="INSERT INTO agent_threads"), pytest.raises(RuntimeError):
        store.add({"turn_id": "a3", "thread_id": "T", "question": "q3"}, "alice", {"workspace": "argus"})
    with create_engine(pg).begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM agent_turns")).scalar_one() == 3
    assert [t["question"] for t in store.thread_turns("T", "alice") or []] == ["q0", "q1", "q2"]
    assert store.thread_turns("T", "bob") is None and store.get("a1", "bob") is None
    store.add({"turn_id": "a3", "thread_id": "T", "question": "q3"}, "alice", {"workspace": "argus"})
    assert [t["question"] for t in store.thread_turns("T", "alice") or []] == ["q0", "q1", "q2", "q3"]
