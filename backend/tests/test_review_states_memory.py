"""The review list keeps each run's folded decisions in memory. What it shows is never older than the database, also when
another server process (here: a second `RunStore` on the same database) decides, signs or takes a decision back."""

from __future__ import annotations

import random

import pytest
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.core.auth import Principal
from arp.db.engine import get_engine
from arp.db.models import ReviewDecision
from arp.db.runs import RunStore
from arp.job_runtime.review_queue import item_states, states_of_runs
from arp.review.decide import reopen
from arp.review.items import get_item, list_open_items
from arp.schemas.common import RunManifest

pytestmark = pytest.mark.usefixtures("pg")

BOB, CARL = (Principal(user_id=f"u_{n.lower()}", name=n, role="approver") for n in ("Bob", "Carl"))


@pytest.fixture()
def stores(pg, tmp_path) -> tuple[RunStore, RunStore]:
    """This server process and another one."""
    here, other = RunStore(pg, tmp_path / "runs"), RunStore(pg, tmp_path / "runs")
    for run_id, run_type in (("r1", "extraction"), ("r2", "theme")):
        here.save_manifest(RunManifest(run_id=run_id, run_type=run_type))
        for key in ("k1", "k2"):
            here.append_review_item(run_id, {"item_key": key, "field": {}})
    return here, other


def _decide(store: RunStore, key: str, n: int = 0, run_id: str = "r1", by: Principal = BOB, **more) -> str:
    at = f"2026-01-01T00:00:{n:02}+00:00"
    store.append_decision_row(run_id, {"item_key": key, "decision": "approve", "step": "first", "second_required": False,
                                       "user_id": by.user_id, "decided_at": at, **more})
    return at


def _open(store: RunStore) -> list[str]:
    return sorted(f"{i.run_id}/{i.item_key}" for i in list_open_items(store, CARL))


def test_a_decision_and_an_undo_of_another_process_show_at_once(stores, tmp_path):
    here, other = stores
    assert _open(here) == _open(other) == ["r1/k1", "r1/k2", "r2/k1", "r2/k2"]
    at = _decide(other, "k1")
    assert _open(here) == _open(other) == ["r1/k2", "r2/k1", "r2/k2"]
    reopen(here, "r1", "k1", BOB, settings=Settings(runs_dir=tmp_path / "runs"), at=at)
    assert _open(here) == _open(other) == ["r1/k1", "r1/k2", "r2/k1", "r2/k2"]
    _decide(here, "k1", 1)
    assert _open(here) == _open(other) == ["r1/k2", "r2/k1", "r2/k2"]


def test_a_second_review_of_another_process_shows_at_once(stores):
    here, other = stores
    _decide(here, "k1", second_required=True)
    assert next(i for i in list_open_items(here, CARL) if (i.run_id, i.item_key) == ("r1", "k1")).state == "first_done"
    _decide(other, "k1", 1, by=CARL, step="second")
    assert "r1/k1" not in _open(here)
    assert get_item(here, "r1", "k1", CARL).state == "second_done"


def test_a_co_sign_counts_though_no_decision_was_added(stores):
    here, other = stores
    runs = [here.load_manifest("r1")]
    at = _decide(here, "k1", step=None, decision="edit")  # an old extraction edit without a step waits for a co-sign
    assert states_of_runs(here, runs)["r1"]["k1"].state == "first_done"
    other.append_cosign("r1", {"item_key": "k1", "user_id": "u_carl", "decision_decided_at": at, "cosigned_at": at}, apply_facts=False)
    assert states_of_runs(here, runs)["r1"]["k1"].state == "second_done"


def test_only_a_run_with_a_new_decision_is_read_again(stores, monkeypatch):
    here, other = stores
    _open(here)
    asked: list[list[str]] = []
    read = here.read_decision_rows
    monkeypatch.setattr(here, "read_decision_rows", lambda ids: asked.append(ids) or read(ids))
    _open(here)
    _decide(other, "k1", run_id="r2")
    _open(here)
    _open(here)
    assert [ids for ids in asked if ids] == [["r2"]]


def test_a_decision_with_a_lower_id_that_is_saved_later_shows(stores, pg):
    """Two people decide at the same time: the first row written is the last one committed."""
    here, _ = stores
    row = {"decision": "approve", "step": "first", "user_id": "u_bob", "decided_at": "2026-01-01T00:00:00+00:00"}
    with Session(get_engine(pg)) as slow, Session(get_engine(pg)) as quick:
        for session, key in ((slow, "k1"), (quick, "k2")):
            session.add(ReviewDecision(run_id="r1", row={"item_key": key, **row}))
            session.flush()
        quick.commit()
        assert _open(here) == ["r1/k1", "r2/k1", "r2/k2"]
        slow.commit()
    assert _open(here) == ["r2/k1", "r2/k2"]


def test_changing_a_listed_decision_does_not_change_the_next_list(stores):
    here, _ = stores
    _decide(here, "k1", decision="correct", second_required=True, corrected_value={"value": 5})

    def corrected() -> dict:
        return next(i for i in list_open_items(here, CARL) if i.decision).decision["corrected_value"]
    corrected()["value"] = 999
    assert corrected() == {"value": 5}


def test_a_decision_made_while_the_rows_are_read_is_not_lost(stores, monkeypatch):
    here, other = stores
    read = here.read_decision_rows

    def rows_then_a_decision(ids: list[str]):
        rows = read(ids)
        monkeypatch.undo()
        _decide(other, "k1")
        return rows

    monkeypatch.setattr(here, "read_decision_rows", rows_then_a_decision)
    assert "r1/k1" in _open(here)  # asked before the decision was made
    assert "r1/k1" not in _open(here)


def test_any_order_of_decisions_gives_the_states_of_a_fresh_read(stores):
    rng = random.Random(7)
    runs = [stores[0].load_manifest(r) for r in ("r1", "r2")]
    for n in range(40):
        kind = rng.choice([{}, {"second_required": True}, {"step": "second"}, {"step": "reopen", "decision": "escalate"}, {"decision": "reject"}])
        _decide(rng.choice(stores), rng.choice(["k1", "k2"]), n, run_id=rng.choice(["r1", "r2"]), **kind)
        reader = rng.choice(stores)
        assert states_of_runs(reader, runs) == {m.run_id: item_states(reader, m.run_id) for m in runs}
