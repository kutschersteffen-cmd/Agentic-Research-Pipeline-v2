"""Spec postgres-only-state slice 3: the portfolio side records in Postgres (AC-44..48, AC-50b, AC-51, AC-54)."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect, pool, select

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import PortfolioObservationModel
from arp.schemas.common import now_iso
from arp.schemas.portfolio import DataPointObservation, HolderConfig, Holding, NewsItem, NewsRiskFlag, PortfolioGroup
from arp.schemas.portfolio_monitoring import AlertRule
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

pytestmark = pytest.mark.usefixtures("pg")


@pytest.fixture
def store(pg, tmp_path):
    return PostgresPortfolioStore(pg)


def _holding(holder="p1", security="s1", date="2026-10-31") -> Holding:
    return Holding(holder_id=holder, kind="portfolio", security_id=security, as_of_date=date, source="file", currency="EUR", quantity=1, market_value_eur=1.0)


def test_ac44_alert_events_come_back_in_append_order_with_a_timestamp(store):
    store.append_alert_event("c1", "alert_raised", {"alert_id": "a1"})
    store.append_alert_event("c1", "status_changed", {"alert_id": "a1"})
    events = store.list_alert_events("c1")
    assert [e["event_type"] for e in events] == ["alert_raised", "status_changed"]
    assert all(isinstance(e["at"], str) for e in events)


def test_ac45_scope_ids_are_distinct_and_sorted(store):
    for scope in ("c2", "c1", "c2"):
        store.append_alert_event(scope, "alert_raised", {})
    assert store.list_all_alert_scope_ids() == ["c1", "c2"]


def test_ac46_news_and_flags_filter_by_company_in_append_order(store):
    for cid in ("c1", "c2"):
        store.append_news(NewsItem(news_id=f"n-{cid}", company_id=cid, headline="h", excerpt="e", published_at=now_iso()))
        store.append_flag(NewsRiskFlag(news_id=f"n-{cid}", company_id=cid, category="other", severity="low", rationale="r", quote="e"))
    assert [n.company_id for n in store.list_news("c1")] == ["c1"]
    assert [n.company_id for n in store.list_news()] == ["c1", "c2"]
    assert [f.company_id for f in store.list_flags("c1")] == ["c1"]
    assert [f.company_id for f in store.list_flags()] == ["c1", "c2"]


def test_ac46c_governance_events_append_in_order(store):
    store.append_governance_event("load_recorded", {"x": 1})
    store.append_governance_event("load_recorded", {"x": 1})
    events = store.list_governance_events()
    assert len(events) == 2 and all(e["event_type"] == "load_recorded" and e["x"] == 1 and "at" in e for e in events)


def test_ac47_a_revision_is_write_once(store):
    first, second = [_holding(security="s1")], [_holding(security="s2")]
    store.save_revision("portfolio", "p1", "2026-10-31", 1, first)
    with pytest.raises(FileExistsError):
        store.save_revision("portfolio", "p1", "2026-10-31", 1, second)
    assert store.load_revision("portfolio", "p1", "2026-10-31", 1) == first


def test_ac48_revisions_list_sorted(store):
    for n in (2, 1):
        store.save_revision("portfolio", "p1", "2026-10-31", n, [_holding()])
    assert store.list_revisions("portfolio", "p1", "2026-10-31") == [1, 2]


def test_groups_keep_every_version_and_the_latest_wins(store, pg):
    store.save_group(PortfolioGroup(group_id="g1", name="G1", kind="companies", members=["c2", "c1"]))
    store.save_group(PortfolioGroup(group_id="g1", name="G2", kind="companies", members=["c1"]))
    assert store.get_group("g1").name == "G2"
    assert len(JsonDocumentRepo(pg, "portfolio_groups").get("g1")["versions"]) == 2
    assert [g.group_id for g in store.list_groups()] == ["g1"]


def test_rules_and_holders_are_documents(store, pg):
    store.save_rule(AlertRule(rule_id="r1", name="R", rule_type="concentration_threshold", comparator="gt", threshold_value=10))
    store.save_holder(HolderConfig(holder_id="h1", kind="portfolio", name="H"))
    assert [r.rule_id for r in store.list_rules()] == ["r1"]
    assert store.get_holder("portfolio", "h1").name == "H"
    assert JsonDocumentRepo(pg, "holders").exists("portfolio:h1")
    assert store.delete_rule("r1") is True and store.delete_rule("r1") is False
    assert not JsonDocumentRepo(pg, "alert_rules").exists("r1")


def _obs(company="c1", field="f1", at="2026-01-10", source="internal_api", value=1.0) -> DataPointObservation:
    return DataPointObservation(company_id=company, field_id=field, field_name=field, value=value, source=source, observed_at=at)


def test_ac55_an_observation_is_a_row_not_a_file(store, tmp_path):
    store.append_observation(obs := _obs())
    assert store.load_observations("c1", "f1") == [obs]
    with store._session() as session:
        assert len(session.scalars(select(PortfolioObservationModel)).all()) == 1
    assert not (tmp_path / "files" / "datapoints").exists()


def test_ac56_latest_takes_the_last_real_one_on_or_before_as_of(store):
    for at, source in (("2026-01-10", "internal_api"), ("2026-02-10", "simulated"), ("2026-03-10", "internal_api")):
        store.append_observation(_obs(at=at, source=source))
    picked = [store.latest_observation("c1", "f1", as_of).observed_at[:10] for as_of in ("2026-02-28", "2026-12-31", None)]
    assert picked == ["2026-01-10", "2026-03-10", "2026-03-10"]
    assert store.latest_observation("c1", "f1", "").observed_at[:10] == "2026-03-10"  # "" means no limit, as on files


def test_ac57_a_simulated_one_stands_in_when_no_real_one_exists(store):
    store.append_observation(_obs("c2", at="2026-01-10", source="simulated"))
    assert store.latest_observation("c2", "f1", "2026-12-31").source == "simulated"
    assert store.latest_observation("c2", "f1", "2025-12-31") is None


def test_ac58_bulk_latest_equals_the_per_pair_pick(store):
    import random

    rng = random.Random(58)
    for n in range(50):
        for _ in range(rng.randint(1, 4)):
            store.append_observation(_obs(f"c{n}", "f1", f"2026-{rng.randint(1, 12):02d}-10", rng.choice(["internal_api", "simulated"]), rng.random()))
    for as_of in ("2026-03-31", "2026-08-31", "2026-12-31", None):
        bulk = store.latest_observations(as_of)
        for company, field in store.list_observation_keys():
            assert bulk.get((company, field)) == store.latest_observation(company, field, as_of)
        assert set(bulk) <= set(store.list_observation_keys())
    assert set(store.latest_observations("2026-12-31", {"nope"})) == set()


_IDLE_DECODE_SECONDS = 0.22


def test_ac59_bulk_latest_of_81000_pairs_takes_two_seconds_at_most(store):
    import gc
    import json
    import statistics
    import time

    from sqlalchemy import insert

    rows = [{"company_id": f"c{n // 50}", "field_id": f"f{n % 50}", "observed_at": f"2026-0{k}-10", "source": "internal_api",
             "payload": _obs(f"c{n // 50}", f"f{n % 50}", f"2026-0{k}-10").model_dump(mode="json")} for n in range(81_000) for k in (1, 2)]
    with store._session() as session:
        session.execute(insert(PortfolioObservationModel), rows)
        session.commit()
    sample = json.dumps(rows[0]["payload"])

    def decode_81000_payloads():
        """81,000 payloads through json.loads, which runs none of our code: timed in the same run, it tells how fast this runner is."""
        gc.disable()
        try:
            start = time.perf_counter()
            for _ in range(81_000):
                json.loads(sample)
            return time.perf_counter() - start
        finally:
            gc.enable()

    times, decodes = [], []
    for _ in range(3):
        decodes.append(decode_81000_payloads())
        start = time.perf_counter()
        assert len(store.latest_observations("2026-12-31")) == 81_000
        times.append(time.perf_counter() - start)
    # 2.0 s is the limit on an idle machine, where the 81,000 json.loads take about _IDLE_DECODE_SECONDS. A busy CI runner (four
    # test workers on a few cores) slows both alike, so the limit grows with that time. json.loads runs none of our code, so
    # a slower model or query cannot raise its own limit: one read about three times slower than today (0.8 s idle) fails.
    limit = 2.0 * max(1.0, statistics.median(decodes) / _IDLE_DECODE_SECONDS)
    assert statistics.median(times) <= limit, (times, decodes, limit)


def test_ac60_observation_keys_are_distinct_and_sorted(store):
    for company, field in (("c2", "f1"), ("c1", "f2"), ("c1", "f1"), ("c1", "f1")):
        store.append_observation(_obs(company, field))
    assert store.list_observation_keys() == [("c1", "f1"), ("c1", "f2"), ("c2", "f1")]


def test_latest_observations_reads_the_pick_per_pair_as_of_a_date(store):
    store.append_observation(_obs("c1", "f1"))
    store.append_observation(_obs("c2", "f1", source="simulated"))
    assert set(store.latest_observations("2026-12-31")) == {("c1", "f1"), ("c2", "f1")}
    assert set(store.latest_observations("2025-12-31")) == set()
    assert set(store.latest_observations("2026-12-31", {"zz"})) == set()


def test_ac54_downgrade_drops_all_three_tables_and_upgrade_brings_them_back(pg):
    from alembic import command

    from arp.db.migrations import alembic_config, upgrade_head

    engine = create_engine(pg, poolclass=pool.NullPool)
    tables = {"portfolio_events", "holdings_revisions", "portfolio_observations"}
    try:
        upgrade_head(pg)
        command.downgrade(alembic_config(pg), "0016_run_trace")  # below 0017_portfolio_records
        assert not tables & set(inspect(engine).get_table_names())
        upgrade_head(pg)
        assert tables <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_load_field_observations_reads_one_field_of_many_companies_in_one_query(store, tmp_path, pg):
    for company, value in (("c1", 1.0), ("c1", 2.0), ("c2", 3.0)):
        store.append_observation(_obs(company, "f1", value=value))
    store.append_observation(_obs("c1", "f2", value=9.0))
    got = store.load_field_observations(["c1", "c2", "c3"], "f1")
    assert {c: [o.value for o in obs] for c, obs in got.items()} == {"c1": [1.0, 2.0], "c2": [3.0]}
