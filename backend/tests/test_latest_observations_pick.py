"""Spec stewardship-speed slice 5: `latest_observations` picks first, casts the payload to text after (AC-31)."""

from __future__ import annotations

import pytest

from arp.schemas.portfolio import DataPointObservation
from arp.storage.portfolio_store import PortfolioStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

pytestmark = pytest.mark.usefixtures("pg")


def _obs(company, field, source, value, at="2026-01-01") -> DataPointObservation:
    return DataPointObservation(company_id=company, field_id=field, field_name=field, value=value, source=source, observed_at=at)


def test_ac31_the_latest_real_value_per_pair_wins_limited_by_as_of_and_field_ids(pg, tmp_path):
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))
    a, b, c, d, e = (
        _obs("C1", "f1", "internal_api", 1),
        _obs("C1", "f1", "simulated", 2),
        _obs("C1", "f2", "internal_api", 3),
        _obs("C1", "f2", "internal_api", 4),
        _obs("C2", "f1", "internal_api", 5, "2026-09-01"),
    )
    for obs in (a, b, c, d, e):
        store.append_observation(obs)
    assert store.latest_observations() == {("C1", "f1"): a, ("C1", "f2"): d, ("C2", "f1"): e}
    assert store.latest_observations("2026-08-01") == {("C1", "f1"): a, ("C1", "f2"): d}
    assert store.latest_observations(None, ["f2"]) == {("C1", "f2"): d}


def test_parallel_gc_pauses_leave_the_collector_as_they_found_it():
    import gc
    import threading

    from arp.storage.postgres_portfolio_records import _gc_paused

    inside, release = threading.Barrier(3), threading.Event()

    def pause():
        with _gc_paused():
            inside.wait(5)
            release.wait(5)

    was_on = gc.isenabled()
    gc.enable()
    try:
        threads = [threading.Thread(target=pause) for _ in range(2)]
        for t in threads:
            t.start()
        inside.wait(5)  # both threads are inside their pause
        assert not gc.isenabled()
        release.set()
        for t in threads:
            t.join()
        assert gc.isenabled()
        with pytest.raises(ValueError), _gc_paused():
            raise ValueError
        assert gc.isenabled()
    finally:
        gc.enable() if was_on else gc.disable()
