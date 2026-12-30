"""ESG values fetched from the provider's API into the new state (spec `data-hub`, decisions 14 and 15)."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.core.months import month_end
from arp.db.session import transaction
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.files import Upload
from arp.domains.data_hub.states.loads import LoadOptions, load_file, note_rejected
from arp.domains.data_hub.states.store import ARP, Invalid, Person, ever_released, load_heads
from arp.portfolio.climate.esg_api_source import check_pull, fetch_esg

PROVIDER = "default"  # the scheduled pull's


class PullFailed(ClientInputError):
    status_code = 502


def pull_esg(settings: Settings, wanted: Upload, by: Person, *, replace: bool) -> list[views.HubLoad]:
    """`wanted`: provider and month, without data. A failed fetch is noted in the history."""
    month, provider = wanted.as_of or "", wanted.source_id or PROVIDER
    try:
        check_pull(month, provider)
    except ValueError as exc:
        raise Invalid(str(exc)) from None
    try:
        wanted.data = fetch_esg(settings, month, provider)
    except httpx.HTTPError as exc:  # never the URL or the exception's text: the token could be in them
        failure = f"ESG pull failed: {type(exc).__name__}"
        note_rejected(settings.postgres_dsn, wanted, by, failure)
        raise PullFailed(failure) from None
    wanted.file_name = "esg.csv"
    return load_file(settings.postgres_dsn, wanted, LoadOptions(replace=replace), by, datetime.now(UTC).date())


def scheduled_esg_pull(settings: Settings, month: str) -> bool:
    """Once per month into the new state. False as long as nothing was ever released here: then the values count at once, as they always did."""
    if not ever_released(settings.postgres_dsn):
        return False
    with transaction(settings.postgres_dsn) as session:
        there = any(load.feed == "esg" and load.source_id == PROVIDER and load.as_of == month_end(month) and load.ended != "rejected"
                    for load in load_heads(session))  # fmt: skip
    if not there:
        pull_esg(settings, Upload(b"", "", "esg", PROVIDER, month), ARP, replace=False)
    return True
