"""The worker's `data_states` job: every few minutes it starts the data states whose release was set for today (spec data-hub,
decision 23)."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from arp.config import Settings
from arp.db.session import require_postgres
from arp.domains.data_hub.public import start_due_releases

logger = logging.getLogger(__name__)


async def data_states(settings: Settings, interval_seconds: float = 300) -> None:
    dsn = require_postgres(settings)
    while True:
        try:
            await asyncio.to_thread(start_due_releases, dsn, datetime.now(UTC).date())
        except Exception:  # noqa: BLE001 - a failed turn (database away) must not end the worker
            logger.exception("data states turn failed")
        await asyncio.sleep(interval_seconds)
