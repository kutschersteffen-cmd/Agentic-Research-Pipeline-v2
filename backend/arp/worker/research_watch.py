"""The worker's `research_watch` job: once a day it looks for new SEC reports of the companies whose research is watched (spec thesis-watch).
It calls no model: a person starts the reading."""

from __future__ import annotations

import asyncio
import logging

from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.ingestion.edgar import EdgarDocumentSource

logger = logging.getLogger(__name__)
ONE_DAY_SECONDS = 86_400


async def research_watch(settings: Settings, interval_seconds: float = ONE_DAY_SECONDS) -> None:
    while True:
        try:
            await rd_lab.look_for_research_reports(require_dsn(settings), EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir))
        except Exception:  # noqa: BLE001 - a failed look (database away) must not end the worker
            logger.exception("looking for new reports failed")
        await asyncio.sleep(interval_seconds)
