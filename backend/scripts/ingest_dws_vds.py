"""CLI script to purge non-VDS vote rows from Postgres and ingest DWS Investment GmbH ISS VDS data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from arp.config import get_settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.vds_ingest import ingest_vds_directory


def main() -> None:
    parser = argparse.ArgumentParser(description="Purge legacy vote rows and ingest DWS ISS VDS data into Postgres.")
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory with funds.json, meetings_*.json, ballots_*.jsonl")
    parser.add_argument("--years", type=int, nargs="+", default=[2023, 2024, 2025, 2026])
    parser.add_argument("--no-purge", action="store_true", help="Keep existing rows in legacy vote_* tables")
    args = parser.parse_args()

    dsn = require_dsn(get_settings())
    with transaction(dsn) as session:
        summary = ingest_vds_directory(
            session,
            args.data_dir,
            years=args.years,
            purge_legacy=not args.no_purge,
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
