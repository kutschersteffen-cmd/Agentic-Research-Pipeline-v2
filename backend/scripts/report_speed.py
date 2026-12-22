"""Speed of the standard reports (spec fast-rfp-and-reports, AC-93): every report in every format, release check included.

    python scripts/report_speed.py [--url http://localhost:8000] [--token T] [--year 2026] [--runs 5]

Run against a running API with the demo pack loaded (`backend/scripts/e2e_stack.sh up`; set ARP_CHROMIUM_PATH for the API so PDF works).
Prints the slowest of `--runs` per report and format and exits 1 when one is over its limit: PowerPoint, Word, Excel 5.0 s, PDF 10.0 s.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date

import httpx

LIMIT_S = {"pptx": 5.0, "docx": 5.0, "xlsx": 5.0, "pdf": 10.0}


def scopes(client: httpx.Client, year: int) -> dict[str, dict]:
    """One scope per report: the first company and the first project the demo pack has."""
    rows = client.get("/api/company-list", params={"limit": 1}).raise_for_status().json()["rows"]
    projects = client.get("/api/argus/projects").raise_for_status().json()["projects"]
    return {
        "stewardship": {"year": year},
        "voting-season": {"year": year},
        "company": {"company": rows[0]["id"]} if rows else {},
        "project-results": {"project": projects[0]["project_id"]} if projects else {},
    }


def slowest(client: httpx.Client, report: str, fmt: str, scope: dict, runs: int) -> tuple[float, int]:
    worst, status = 0.0, 200
    for _ in range(runs):
        start = time.perf_counter()
        response = client.post(f"/api/reports/standard/{report}", json={"format": fmt, "scope": scope})
        worst, status = max(worst, time.perf_counter() - start), response.status_code
        if status != 200:
            break
    return worst, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--token", default="")
    parser.add_argument("--year", type=int, default=date.today().year)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args(argv)
    headers = {"Authorization": f"Bearer {args.token}"} if args.token else {}
    failed = False
    with httpx.Client(base_url=args.url, headers=headers, timeout=60) as client:
        for report, scope in scopes(client, args.year).items():
            for fmt, limit in LIMIT_S.items():
                worst, status = slowest(client, report, fmt, scope, args.runs)
                bad = status != 200 or worst > limit
                failed |= bad
                print(f"{'FAIL' if bad else 'ok  '} {report:16} {fmt:5} {worst:5.2f} s (limit {limit:.1f} s) HTTP {status}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
