"""The worker's `vds_autoload` loop: once a day it loads the ISS VDS files in `vds_data_dir` into the voting store
(`vote_*`, source `vds`), one year at a time. It runs only when `vds_auto_load` is on, which is set after
`scripts/ingest_vds.py --dry-run` showed what the first load does. Nothing is ever deleted (see `load_vds`).

Safety, because a daily job can see a file while it is still being copied or corrected:
- A year's files load only when they are the same as on the previous pass (two passes, a day apart, name/size/mtime).
- A load that would change an item that is already stored is refused and recorded: a corrected export that inserts a
  proposal shifts the position-based item ids, so the stored items (and the recommendations on them) would point at
  the wrong proposal. That reload is done by hand with `ingest_vds.py --dry-run`, then without it.
- A year that fails does not stop the other years, and is not tried again for the same files.
The state is one `app_documents` row (`vds_autoload` / `last`); `arp db vds-autoload-status` prints it."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.vds_load import DEFAULT_YEARS, load_vds

logger = logging.getLogger(__name__)

ONE_DAY_SECONDS = 24 * 3600
_MEETINGS_FILE = re.compile(r"meetings_(\d{4})\.json")


class _Refused(ValueError):
    """The files would change items that are already stored."""


def _fingerprint(directory, year: int) -> dict[str, list[int]]:
    names = (f"meetings_{year}.json", f"ballots_{year}.jsonl", "funds.json")
    return {n: [(directory / n).stat().st_size, (directory / n).stat().st_mtime_ns] for n in names if (directory / n).exists()}


def _load_year(settings: Settings, year: int) -> dict[str, Any]:
    try:
        with transaction(require_dsn(settings)) as session:
            summary = load_vds(session, settings.vds_data_dir, years=[year], customer_id=settings.vds_customer_id)
            if summary["items"]["updated"]:
                raise _Refused(
                    f"The {year} files change {summary['items']['updated']} items that are already stored (an inserted proposal shifts "
                    "the item numbers). Check with scripts/ingest_vds.py --dry-run, then load them by hand."
                )
        logger.info("VDS files of %d loaded: %s", year, summary)
        return {"summary": summary}
    except ValueError as exc:  # contradicting files or a refused reload: nothing was stored
        logger.error("VDS files of %d not loaded: %s", year, exc)
        return {"error": str(exc)}


def load_new_vds_files(settings: Settings) -> dict[str, Any] | None:
    """One pass. Returns the state that was stored, or None when the switch is off or nothing changed."""
    if not settings.vds_auto_load:
        return None
    repo = JsonDocumentRepo(require_dsn(settings), "vds_autoload")
    state = repo.get("last") or {"years": {}}
    if settings.vds_data_dir is None or settings.vds_customer_id is None or not settings.vds_data_dir.is_dir():
        problem = "ARP_VDS_AUTO_LOAD is on, but ARP_VDS_DATA_DIR is not a folder or ARP_VDS_CUSTOMER_ID is not set; nothing is loaded."
        logger.error(problem)
        repo.put("last", {**state, "problem": problem})
        return None
    changed = state.pop("problem", None) is not None
    found = {int(m.group(1)) for p in settings.vds_data_dir.iterdir() if (m := _MEETINGS_FILE.fullmatch(p.name))}
    ignored = sorted(found - set(DEFAULT_YEARS))  # the same years as `ingest_vds.py` without --years
    if ignored:
        logger.warning("VDS files of %s are not loaded by the daily job; use scripts/ingest_vds.py --years", ignored)
    for year in sorted(found & set(DEFAULT_YEARS)):
        files, entry = _fingerprint(settings.vds_data_dir, year), state["years"].get(str(year), {})
        if entry.get("done") == files:
            continue
        changed = True
        if entry.get("seen") == files:  # the same on two passes: no copy is going on
            state["years"][str(year)] = {"seen": files, "done": files, **_load_year(settings, year)}
        else:
            state["years"][str(year)] = {"seen": files}
    if changed:
        repo.put("last", state)
        return state
    return None


async def vds_autoload(settings: Settings, interval_seconds: float = ONE_DAY_SECONDS) -> None:
    while True:
        try:
            await asyncio.to_thread(load_new_vds_files, settings)
        except Exception:  # noqa: BLE001 - a failed pass (database away) must not end the worker
            logger.exception("VDS autoload failed")
        await asyncio.sleep(interval_seconds)
