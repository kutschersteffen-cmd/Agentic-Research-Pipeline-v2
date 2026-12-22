"""The worker's `vds_autoload` job: once a day it loads the ISS VDS files in `vds_data_dir` into the voting store
(`vote_*`, source `vds`) when they changed since the last pass. Nothing is ever deleted (see `load_vds`). It runs only
when `vds_auto_load` is on, which is set after `scripts/ingest_vds.py --dry-run` showed what the first load does."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.vds_load import load_vds

logger = logging.getLogger(__name__)

ONE_DAY_SECONDS = 24 * 3600
_MEETINGS_FILE = re.compile(r"meetings_(\d{4})\.json")


def load_new_vds_files(settings: Settings) -> dict[str, Any] | None:
    """Load the files if they differ from the last pass; returns what was stored in the state document, or None when
    there was nothing to do. A load that fails is remembered for the same files, so it is not repeated every day."""
    if not (settings.vds_auto_load and settings.vds_data_dir and settings.vds_customer_id is not None):
        return None
    files = {p.name: [p.stat().st_size, p.stat().st_mtime_ns] for p in settings.vds_data_dir.glob("*") if p.name == "funds.json" or p.name.startswith(("meetings_", "ballots_"))}
    years = sorted(int(m.group(1)) for name in files if (m := _MEETINGS_FILE.fullmatch(name)))
    state_repo = JsonDocumentRepo(require_dsn(settings), "vds_autoload")
    previous = state_repo.get("last")
    if not years or (previous and previous["files"] == files):
        return None
    state: dict[str, Any] = {"files": files}
    try:
        with transaction(require_dsn(settings)) as session:
            state["summary"] = load_vds(session, settings.vds_data_dir, years=years, customer_id=settings.vds_customer_id)
        logger.info("VDS files loaded: %s", state["summary"])
    except ValueError as exc:  # the files contradict each other: nothing was stored
        state["error"] = str(exc)
        logger.warning("VDS files not loaded: %s", exc)
    state_repo.put("last", state)
    return state


async def vds_autoload(settings: Settings, interval_seconds: float = ONE_DAY_SECONDS) -> None:
    while True:
        try:
            await asyncio.to_thread(load_new_vds_files, settings)
        except Exception:  # noqa: BLE001 - a failed pass (database away) must not end the worker
            logger.exception("VDS autoload failed")
        await asyncio.sleep(interval_seconds)
