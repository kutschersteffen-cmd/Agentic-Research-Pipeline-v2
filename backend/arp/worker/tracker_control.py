"""The worker's `tracker_control` job: every hour it checks the engagement meetings in Outlook against the entries in Aladdin and
sends the reminders that are due (spec outlook-tracker-control). Without both connections it does nothing."""

from __future__ import annotations

import asyncio
import logging

from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq.tracker.control import run_check, set_up
from arp.domains.stewardiq.tracker.store import TrackerStore

logger = logging.getLogger(__name__)
ONE_HOUR_SECONDS = 3600


async def tracker_control(settings: Settings, interval_seconds: float = ONE_HOUR_SECONDS) -> None:
    while set_up(settings):
        try:
            await asyncio.to_thread(run_check, settings, TrackerStore(require_dsn(settings)))
        except Exception:  # noqa: BLE001 - a failed check (database away) must not end the worker
            logger.exception("tracker control failed")
        await asyncio.sleep(interval_seconds)
