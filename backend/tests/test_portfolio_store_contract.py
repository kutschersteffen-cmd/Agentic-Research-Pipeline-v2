"""The portfolio store's contract: as-of resolution, round trips, upserts, revisions and holders.

Two stores used to run these assertions (a file store and Postgres) so that a behavioural divergence failed a test;
the file store is gone, so this runs against Postgres only. Needs ARP_TEST_POSTGRES_DSN (the `pg` fixture).
"""

from __future__ import annotations

import pytest

from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, Portfolio, SecurityRef, SecurityResolution
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore


@pytest.fixture
def store(pg):
    return PostgresPortfolioStore(pg)


def _holding(portfolio_id: str, security_id: str, as_of_date: str, value: float) -> Holding:
    return Holding(
        portfolio_id=portfolio_id, security_id=security_id, as_of_date=as_of_date,
        quantity=1.0, price=value, market_value=value, market_value_eur=value,
    )


def _seed_staggered_pulls(store) -> None:
    """Two portfolios on independent pull schedules -- the case the file
    store's docstring names as the reason as-of resolution exists at all.
    p1 is pulled monthly; p2 was pulled once, in January.
    """
    store.save_portfolio(Portfolio(portfolio_id="p1", name="Core Equity"))
    store.save_portfolio(Portfolio(portfolio_id="p2", name="Legacy Mandate"))
    store.save_company(CompanyRef(company_id="bmw", name="BMW AG", sector="Automobiles", country="DE"))
    store.save_security(
        SecurityRef(security_id="DE0005190003", isin="DE0005190003", name="BMW", asset_class="equity",
                    currency="EUR", company_id="bmw")
    )
    store.save_snapshot("p1", "2026-01-31", [_holding("p1", "DE0005190003", "2026-01-31", 100.0)])
    store.save_snapshot("p1", "2026-02-28", [_holding("p1", "DE0005190003", "2026-02-28", 110.0)])
    store.save_snapshot("p2", "2026-01-31", [_holding("p2", "DE0005190003", "2026-01-31", 500.0)])


# --- as-of resolution: the divergence this module exists for -------------


def test_load_holdings_as_of_uses_each_portfolios_latest_pull(store):
    """The requested date is p1's latest pull but not p2's. p2 must still
    contribute its January pull -- dropping it understates the total,
    silently, which is exactly what the Postgres backend used to do."""
    _seed_staggered_pulls(store)

    holdings = store.load_holdings_as_of("2026-02-28")

    assert sorted((h.portfolio_id, h.market_value_eur) for h in holdings) == [("p1", 110.0), ("p2", 500.0)]
    assert sum(h.market_value_eur for h in holdings) == 610.0


def test_load_holdings_as_of_between_snapshots_picks_the_prior_pull(store):
    """A date no portfolio was pulled on -- an analytic's explicit `as_of`,
    or an alert rule's -- resolves backwards, never to nothing."""
    _seed_staggered_pulls(store)

    holdings = store.load_holdings_as_of("2026-02-15")

    assert sorted((h.portfolio_id, h.market_value_eur) for h in holdings) == [("p1", 100.0), ("p2", 500.0)]


def test_market_value_by_security_sums_what_load_holdings_as_of_picks(store):
    """The StewardIQ house build reads the previous snapshot's values this way instead of loading every holding."""
    _seed_staggered_pulls(store)

    assert store.market_value_by_security("2026-02-28") == {"DE0005190003": 610.0}
    assert store.market_value_by_security("2026-02-15") == {"DE0005190003": 600.0}
    assert store.market_value_by_security("2025-01-01") == {}


def test_load_holdings_as_of_before_any_snapshot_is_empty(store):
    _seed_staggered_pulls(store)

    assert store.load_holdings_as_of("2025-12-31") == []


def test_load_holdings_as_of_honours_the_portfolio_filter(store):
    _seed_staggered_pulls(store)

    only_p2 = store.load_holdings_as_of("2026-02-28", portfolio_ids=["p2"])

    assert [(h.portfolio_id, h.market_value_eur) for h in only_p2] == [("p2", 500.0)]


def test_load_snapshot_is_exact_date_not_as_of(store):
    """`load_snapshot` reads one pull; it must not silently fall back to an
    earlier one the way load_holdings_as_of does."""
    _seed_staggered_pulls(store)

    assert [h.market_value_eur for h in store.load_snapshot("p1", "2026-01-31")] == [100.0]
    assert store.load_snapshot("p1", "2026-02-15") == []
    assert store.load_snapshot("p2", "2026-02-28") == []


def test_snapshot_dates_and_latest(store):
    _seed_staggered_pulls(store)

    assert store.list_snapshot_dates("p1") == ["2026-01-31", "2026-02-28"]
    assert store.list_snapshot_dates("p2") == ["2026-01-31"]
    assert store.latest_snapshot_date("p1") == "2026-02-28"
    assert store.latest_snapshot_date("unknown") is None
    assert store.all_snapshot_dates() == ["2026-01-31", "2026-02-28"]


def test_resaving_a_snapshot_replaces_that_date_only(store):
    _seed_staggered_pulls(store)

    store.save_snapshot("p1", "2026-02-28", [_holding("p1", "DE0005190003", "2026-02-28", 999.0)])

    assert [h.market_value_eur for h in store.load_snapshot("p1", "2026-02-28")] == [999.0]
    assert [h.market_value_eur for h in store.load_snapshot("p1", "2026-01-31")] == [100.0]
    assert store.list_snapshot_dates("p1") == ["2026-01-31", "2026-02-28"]


# --- round-trips: a field dropped by one backend's mapping fails here ----


def test_portfolio_round_trip(store):
    portfolio = Portfolio(portfolio_id="p1", name="Core Equity", tags=["mandate:equity", "client:institutional"])
    store.save_portfolio(portfolio)

    assert store.get_portfolio("p1") == portfolio
    assert store.get_portfolio("nope") is None
    assert store.list_portfolios() == [portfolio]


def test_security_round_trip(store):
    security = SecurityRef(
        security_id="DE0005190003", isin="DE0005190003", name="BMW AG", asset_class="equity",
        currency="EUR", company_id="bmw",
    )
    store.save_company(CompanyRef(company_id="bmw", name="BMW AG"))
    store.save_security(security)

    assert store.get_security("DE0005190003") == security
    assert store.get_security("nope") is None
    assert store.list_securities() == [security]


def test_company_round_trip(store):
    company = CompanyRef(
        company_id="bmw", name="BMW AG", ticker="BMW", website="https://www.bmwgroup.com",
        cik="0000313616", country="DE", sector="Automobiles", isic_code="2910",
    )
    store.save_company(company)

    assert store.get_company("bmw") == company
    assert store.get_company("nope") is None
    assert store.list_companies() == [company]


def test_link_rule_round_trip_replace_and_delete(store):
    from arp.schemas.value_chain import LinkRule

    split = LinkRule(kind="split", parts=[{"sectors": ["Copper production"], "share": 0.5}, {"sectors": ["Cultivation of wheat", "Cattle farming"], "share": 0.5}],
                     set_by="ana", set_at="2026-10-27T10:00:00Z")
    nodes = LinkRule(kind="nodes", parts=[{"region": "WA", "sector": "Wind", "share": 1.0}], set_by="ana",
                     set_at="2026-10-27T11:00:00Z")
    store.save_link_rule("company:sx", split)
    assert store.get_link_rule("company:sx") == split
    store.save_link_rule("company:sx", nodes)
    assert store.get_link_rule("company:sx") == nodes
    assert store.list_link_rules() == {"company:sx": nodes}
    store.delete_link_rule("company:sx")
    store.delete_link_rule("company:sx")  # deleting what is not there is fine
    assert store.get_link_rule("company:sx") is None


def test_resolution_round_trip_and_review_filter(store):
    resolved = SecurityResolution(
        security_id="DE0005190003", company_id="bmw", confidence=0.99, method="isin_exact",
        needs_review=False, resolved_at="2026-01-31T00:00:00Z",
    )
    unresolved = SecurityResolution(
        security_id="XS9999999999", company_id=None, confidence=0.2, method="name_fuzzy",
        needs_review=True, resolved_at="2026-01-31T00:00:00Z",
    )
    store.save_resolution(resolved)
    store.save_resolution(unresolved)

    assert store.get_resolution("DE0005190003") == resolved
    assert store.get_resolution("nope") is None
    assert [r.security_id for r in store.list_resolutions_needing_review()] == ["XS9999999999"]


def test_list_resolutions_reads_every_resolution_in_one_call(store):
    """The bulk read the house universe uses instead of one get_resolution per security (worklist load time)."""
    resolved = SecurityResolution(
        security_id="DE0005190003", company_id="bmw", confidence=0.99, method="isin_exact",
        needs_review=False, resolved_at="2026-01-31T00:00:00Z",
    )
    assert store.list_resolutions() == {}
    store.save_resolution(resolved)
    assert store.list_resolutions() == {"DE0005190003": resolved}


def test_holding_round_trip_keeps_every_field(store):
    """Both backends persist the full Holding, including the optional
    weight_pct and a non-default FX rate -- the hand-written ORM mapping
    drops a field silently otherwise."""
    store.save_portfolio(Portfolio(portfolio_id="p1", name="Core Equity"))
    store.save_security(SecurityRef(security_id="US0378331005", name="Apple", asset_class="equity", currency="USD"))
    holding = Holding(
        portfolio_id="p1", security_id="US0378331005", as_of_date="2026-01-31", quantity=12.5, price=190.0,
        market_value=2375.0, fx_rate_to_eur=0.92, market_value_eur=2185.0, weight_pct=3.75,
    )
    store.save_snapshot("p1", "2026-01-31", [holding])

    assert store.load_snapshot("p1", "2026-01-31") == [holding]


def test_upsert_semantics_are_not_duplicate_inserts(store):
    store.save_portfolio(Portfolio(portfolio_id="p1", name="Original"))
    store.save_portfolio(Portfolio(portfolio_id="p1", name="Renamed", tags=["updated"]))

    assert store.list_portfolios() == [Portfolio(portfolio_id="p1", name="Renamed", tags=["updated"])]


def test_sql_aggregation_agrees_with_a_python_sum_over_the_same_as_of(store):
    """`aggregate_holdings_by` is the reason this backend exists, so
    its as-of resolution must match load_holdings_as_of's exactly -- two
    ways of asking one question that used to disagree with the file store
    in the same way."""
    pg = store

    def sums(as_of: str, group_by: str) -> dict:
        rows, _total = pg.aggregate_holdings_by(as_of, group_by)
        return {key: total for key, total, _count in rows}

    _seed_staggered_pulls(pg)

    by_portfolio = sums("2026-02-28", "portfolio_id")
    by_sector = sums("2026-02-28", "sector")
    holdings = pg.load_holdings_as_of("2026-02-28")

    assert by_portfolio == {"p1": 110.0, "p2": 500.0}
    assert by_sector == {"Automobiles": 610.0}
    assert sum(by_portfolio.values()) == sum(h.market_value_eur for h in holdings)

    # And a date between pulls resolves backwards here too.
    assert sums("2026-02-15", "portfolio_id") == {"p1": 100.0, "p2": 500.0}


# --- E77: index holdings beside portfolio holdings ---


def _index_holding(holder_id: str, security_id: str, as_of_date: str, weight: float) -> Holding:
    return Holding(
        holder_id=holder_id, kind="index", security_id=security_id, as_of_date=as_of_date, weight_pct=weight,
        fx_rate_to_eur=None,
    )


def test_index_holdings_beside_portfolio_holdings(store):
    store.save_portfolio(Portfolio(portfolio_id="X1", name="Same id as the index"))
    store.save_security(SecurityRef(security_id="S1", name="S1", asset_class="equity", currency="EUR"))
    store.save_snapshot("X1", "2026-10-31", [_holding("X1", "S1", "2026-10-31", 10.0)])
    store.save_snapshot("X1", "2026-10-31", [_index_holding("X1", "S1", "2026-10-31", 2.5)], kind="index")

    [p] = store.load_snapshot("X1", "2026-10-31")
    [i] = store.load_snapshot("X1", "2026-10-31", kind="index")
    assert (p.kind, p.market_value_eur) == ("portfolio", 10.0)
    assert (i.kind, i.weight_pct, i.market_value_eur, i.fx_rate_to_eur) == ("index", 2.5, None, None)
    assert store.list_snapshot_dates("X1", kind="index") == ["2026-10-31"]
    assert store.latest_snapshot_date("X1", kind="index") == "2026-10-31"
    assert [h.kind for h in store.load_holdings_as_of("2026-10-31")] == ["portfolio"]


def test_revision_archive_is_write_once(store):
    import pytest

    r1 = [_index_holding("IDX1", "S1", "2026-10-31", 1.0)]
    store.save_revision("index", "IDX1", "2026-10-31", 1, r1)
    with pytest.raises(FileExistsError):
        store.save_revision("index", "IDX1", "2026-10-31", 1, [_index_holding("IDX1", "S1", "2026-10-31", 9.0)])
    store.save_revision("index", "IDX1", "2026-10-31", 2, [_index_holding("IDX1", "S1", "2026-10-31", 2.0)])
    assert store.list_revisions("index", "IDX1", "2026-10-31") == [1, 2]
    assert store.load_revision("index", "IDX1", "2026-10-31", 1) == r1


def test_holders_registry_roundtrip(store):
    from arp.schemas.portfolio import HolderConfig

    store.save_holder(HolderConfig(holder_id="X1", kind="index", name="Index X1", source="api"))
    store.save_holder(HolderConfig(holder_id="X1", kind="portfolio"))
    assert store.get_holder("index", "X1").source == "api"
    assert store.get_holder("portfolio", "X1").source == "file"
    assert store.get_holder("index", "nope") is None
    assert sorted((h.kind, h.holder_id) for h in store.list_holders()) == [("index", "X1"), ("portfolio", "X1")]
