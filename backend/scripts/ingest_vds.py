"""CLI script to load ISS VDS files into the voting store (`vote_*`, source `vds`). Nothing is ever deleted."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from arp.config import get_settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import vote_cube
from arp.domains.stewardiq.vds_load import DEFAULT_YEARS, load_vds


class _DryRun(Exception):
    pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Load ISS VDS data into the voting store.")
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory with meetings_<year>.json and ballots_<year>.jsonl")
    parser.add_argument("--years", type=int, nargs="+", default=list(DEFAULT_YEARS))
    parser.add_argument(
        "--customer-id", type=int, default=None, help="ISS customer id of the export; default: setting ARP_VDS_CUSTOMER_ID"
    )
    parser.add_argument("--dry-run", action="store_true", help="Count what would be created or updated, then roll back: nothing is stored")
    args = parser.parse_args()

    settings = get_settings()
    customer_id = args.customer_id if args.customer_id is not None else settings.vds_customer_id
    if customer_id is None:
        parser.error("no ISS customer id: pass --customer-id or set ARP_VDS_CUSTOMER_ID")

    try:
        with transaction(require_dsn(settings)) as session:
            summary = load_vds(session, args.data_dir, years=args.years, customer_id=customer_id)
            if args.dry_run:
                raise _DryRun  # the transaction rolls back; `summary` holds what would have happened
    except _DryRun:
        pass
    except ValueError as exc:
        sys.exit(f"error: {exc}")
    if not args.dry_run:
        vote_cube.screen_data(require_dsn(settings))  # stored here, so nobody waits for it in the app
    print(json.dumps({**summary, "dry_run": args.dry_run}, indent=2))


if __name__ == "__main__":
    main()
