"""The review list and the waiting badge read every run's review rows in a fixed number of statements.

Before, `list_open_items` read each reviewable run's queue, decisions, co-signs, manifest and results
in separate transactions: about five statements per run, on every `GET /api/review/items` and `GET /api/waiting`.
"""

from __future__ import annotations

import pytest
from sqlalchemy import event

from arp.core.auth import Principal
from arp.db import table_versions
from arp.db.engine import get_engine
from arp.db.runs import RunStore
from arp.review.items import list_open_items
from arp.review.waiting import waiting_counts
from arp.schemas.common import RunManifest

pytestmark = pytest.mark.usefixtures("pg")

ALICE = Principal(user_id="u_alice", name="Alice", role="approver")


def _seed(rs: RunStore, runs_per_type: int, tag: str) -> None:
    for run_type in ("extraction", "theme", "identity"):
        for n in range(runs_per_type):
            run_id = f"{tag}-{run_type}{n}"
            rs.save_manifest(RunManifest(run_id=run_id, run_type=run_type))
            for key in ("k1", "k2"):
                rs.append_review_item(run_id, {"item_key": key, **({"field": {}} if run_type == "extraction" else {})})
            rs.append_decision_row(run_id, {
                "item_key": "k1", "decision": "approve", "step": "first", "second_required": False,
                "user_id": "u_bob", "decided_at": "2026-01-01T00:00:00+00:00",
            })
            if run_type == "extraction":
                rs.append_result(run_id, {"company_id": "A", "held_documents": [{"doc_id": "d1"}]})


def _statements(pg: str, call) -> tuple[int, object]:
    statements: list[str] = []
    engine = get_engine(pg)

    def count(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        statements.append(statement)

    table_versions.forget()  # both counts start with nothing kept
    event.listen(engine, "before_cursor_execute", count)
    try:
        result = call()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(statements), result


def test_review_list_and_waiting_statement_count_does_not_grow_with_runs(pg, tmp_path):
    rs3 = RunStore(pg, tmp_path / "runs3")
    _seed(rs3, 1, "a")
    list_3, items_3 = _statements(pg, lambda: list_open_items(rs3, ALICE))
    wait_3, _ = _statements(pg, lambda: waiting_counts(rs3, ALICE))

    rs6 = RunStore(pg, tmp_path / "runs6")
    _seed(rs6, 2, "b")  # 3 runs from the first seed stay: 4 + 8 items
    list_6, items_6 = _statements(pg, lambda: list_open_items(rs6, ALICE))
    wait_6, counts_6 = _statements(pg, lambda: waiting_counts(rs6, ALICE))

    assert 0 < list_3 == list_6 and 0 < wait_3 == wait_6
    assert len(items_3) == 4 and len(items_6) == 12  # k2 per run, plus the held doc per extraction run
    assert counts_6.review == len(items_6)
