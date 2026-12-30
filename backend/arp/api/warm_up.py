"""What start-up makes before anybody asks for it: the kept values behind the first screens.

A value is kept until its tables change (`arp.db.table_versions`), so making it here only moves the wait of the first reader."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime

from arp.api.routers import engagement_desk_today
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.session import transaction
from arp.domains.data_hub import public as data_hub
from arp.domains.data_hub.states.picture import picture_now
from arp.domains.stewardiq import vote_cube
from arp.domains.stewardiq.desk import expectation_results
from arp.domains.stewardiq.desk.figures import figures
from arp.domains.stewardiq.portfolio_monitor.monitor import MonitorFilters, load_issuers
from arp.domains.transition import public as transition
from arp.job_runtime.history import last_decided_before
from arp.review.items import list_open_items, open_item_summary
from arp.stewardship.house import house_build
from arp.stewardship.sample import load_sample
from arp.storage.factories import get_run_store
from arp.storage.portfolio_store_factory import build_portfolio_store
from arp.transition_data.presets.plan import build_transition_plan_schema

logger = logging.getLogger(__name__)


def _desk_facts(dsn: str) -> None:
    with transaction(dsn) as session:
        expectation_results.facts(session)


def _review_queue() -> None:
    """The rows of the review queue, which are the same for every reader, and the decided values of every run that an item is compared with."""
    store, reader = get_run_store(), Principal(user_id="start-up", name="start-up", role="viewer")
    open_item_summary(store, reader)
    list_open_items(store, reader)
    last_decided_before(store, "", "")  # found in no run, so every run is read


def warm_up(settings: Settings) -> None:
    """The slowest and most used first. One that fails is made, and its error shown, when it is asked for."""
    dsn = settings.postgres_dsn
    steps: list[Callable[[], object]] = [
        house_build,
        lambda: data_hub.portfolio_summary.portfolio_summaries(dsn),
        lambda: picture_now(dsn),
        lambda: data_hub.held_companies(dsn, [datetime.now(UTC).date().isoformat()]),
        _review_queue,
        lambda: vote_cube.screen_data(dsn),
        lambda: data_hub.PortfolioHoldingsSource(dsn, build_portfolio_store(settings)).holdings([], None),
        lambda: _desk_facts(dsn),
        transition.ratings.fields,
        lambda: build_portfolio_store(settings).held_by_identifier(date.today().isoformat()),
        lambda: data_hub.security_master_to_match.read_to_match(dsn),
        lambda: data_hub.portfolio_summary.emissions_history(dsn, "all"),
        lambda: load_issuers(dsn, MonitorFilters()),
        lambda: figures(dsn, datetime.now(UTC).year, sees_holdings=True),
        build_transition_plan_schema,  # reads the large ontology file once
        load_sample,
        engagement_desk_today.model,  # imports the model's library, over 3 s
    ]
    for step in steps:
        try:
            step()
        except Exception:  # noqa: BLE001 -- a cold value is only slower, never wrong
            logger.info("Not made at start-up: %s", step, exc_info=True)
