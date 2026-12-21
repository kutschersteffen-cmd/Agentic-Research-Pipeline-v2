"""CLI script to load ISS VDS data into Postgres. The legacy vote tables are only purged with --purge-legacy."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from arp.config import get_settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.vds_ingest import count_non_vds_vote_rows, ingest_vds_directory


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest ISS VDS data into Postgres.")
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory with funds.json, meetings_*.json, ballots_*.jsonl")
    parser.add_argument("--years", type=int, nargs="+", default=[2023, 2024, 2025, 2026])
    parser.add_argument(
        "--customer-id", type=int, default=None, help="ISS customer id of the export; default: setting ARP_VDS_CUSTOMER_ID"
    )
    parser.add_argument(
        "--purge-legacy",
        action="store_true",
        help="Also DELETE every row of the legacy vote_* tables (recommendations, approvals, audit events, N-PX rows). "
        "The row count is printed first.",
    )
    args = parser.parse_args()

    settings = get_settings()
    customer_id = args.customer_id if args.customer_id is not None else settings.vds_customer_id
    if customer_id is None:
        parser.error("no ISS customer id: pass --customer-id or set ARP_VDS_CUSTOMER_ID")

    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        if args.purge_legacy:
            counts = count_non_vds_vote_rows(session)
            print(f"--purge-legacy deletes {sum(counts.values()):,} rows: {json.dumps(counts)}")
        summary = ingest_vds_directory(
            session, args.data_dir, years=args.years, customer_id=customer_id, purge_legacy=args.purge_legacy
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
