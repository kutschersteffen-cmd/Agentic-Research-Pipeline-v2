"""Speed of the case study files (spec engagement-case-studies, AC-83): the file of one case study and a collection of 20, release check included.

    python scripts/case_study_speed.py [--url http://localhost:8000] [--token T] [--runs 5]

Needs a running API and the same database in `ARP_POSTGRES_DSN` (set ARP_CHROMIUM_PATH for the API so PDF works). It creates 20 closed
engagements whose texts are at their limits (companies `speed_01` to `speed_20`), releases each, measures, and removes them at the
end, also when a measurement fails. Prints the slowest of `--runs` and exits 1 when one is over its limit:
one PowerPoint or Word file 5.0 s, one PDF 10.0 s, a collection of 20 in each format 30.0 s.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import httpx
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import StwEngagementModel
from arp.db.session import transaction
from arp.schemas.engagement import (
    Commitment,
    CommitmentStatus,
    CorrespondenceEntry,
    CorrespondenceType,
    IssueStatus,
    Objective,
    ObjectiveResult,
    ObjectiveType,
)
from arp.storage.postgres_engagement_store import PostgresEngagementStore

LIMIT_S = {"pptx": 5.0, "docx": 5.0, "pdf": 10.0}
COLLECTION_LIMIT_S = 30.0
COUNT = 20
PREFIX = "speed_"
BASE = "/api/stewardship/case-studies"


def sentence(n: int, words: int) -> str:
    return " ".join(f"w{(n + i) % 89}" for i in range(words)).rstrip() + "."


def create(store: PostgresEngagementStore) -> list[tuple[str, str]]:
    """20 closed engagements with every part near its limit and eight timeline entries: (company id, issue id)."""
    made = []
    for n in range(1, COUNT + 1):
        company = f"{PREFIX}{n:02d}"
        _, issue = store.open_issue(company, f"Speed Company {n:02d}", theme="climate_transition", sector="Steel")
        with transaction(store.dsn) as s:
            s.execute(
                update(StwEngagementModel)
                .where(StwEngagementModel.engagement_id == issue.issue_id)
                .values(rationale=sentence(n, 150))
            )
        goal = Objective(
            description=sentence(n, 120),
            objective_type=ObjectiveType.STRATEGIC,
            result=ObjectiveResult.ACHIEVED,
            outcome=sentence(n + 1, 100),
        )
        store.add_objective(company, issue.issue_id, goal)
        for day in range(1, 8):
            store.add_correspondence(
                company, issue.issue_id,
                CorrespondenceEntry(date=f"2025-0{day}-10T10:00:00+00:00", type=CorrespondenceType.MEETING, summary=f"Meeting {day}"),
            )  # fmt: skip
        store.add_commitment(
            company, issue.issue_id,
            Commitment(text=sentence(n + 2, 20), made_at="2025-04-10T09:00:00+00:00", status=CommitmentStatus.VERIFIED, validated_at="2026-04-20T09:00:00+00:00", evidence="Report"),
        )  # fmt: skip
        store.set_issue_status(company, issue.issue_id, IssueStatus.CLOSED)
        made.append((company, issue.issue_id))
    return made


def remove(dsn: str, made: list[tuple[str, str]]) -> None:
    """Every row of these engagements: the stewardship tables by company and engagement id, and the case study documents."""
    companies, issues = [c for c, _ in made], [i for _, i in made]
    with transaction(dsn) as s:
        tables = s.execute(
            text("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema() "
                 "AND table_name LIKE 'stw\\_%' AND column_name IN ('engagement_id', 'company_id')")
        ).all()  # fmt: skip
        todo = [
            (table, column, ids)
            for column, ids in (("engagement_id", issues), ("company_id", companies))
            for table, name in tables
            if name == column
        ]
        for _ in range(len(todo)):  # a table that others still point to is tried again after them
            left = []
            for table, column, ids in todo:
                try:
                    with s.begin_nested():
                        s.execute(text(f"DELETE FROM {table} WHERE {column} = ANY(:ids)"), {"ids": ids})
                except IntegrityError:
                    left.append((table, column, ids))
            if not left:
                break
            todo = left
    repo = JsonDocumentRepo(dsn, "case_studies")
    for issue in issues:
        repo.delete(issue)


def slowest(call, runs: int) -> tuple[float, int]:
    worst, status = 0.0, 200
    for _ in range(runs):
        start = time.perf_counter()
        status = call().status_code
        worst = max(worst, time.perf_counter() - start)
        if status != 200:
            break
    return worst, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--token", default="")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args(argv)
    dsn = os.environ["ARP_POSTGRES_DSN"]
    headers = {"Authorization": f"Bearer {args.token}"} if args.token else {}
    made, failed = [], False
    try:
        made = create(PostgresEngagementStore(dsn))
        with httpx.Client(base_url=args.url, headers=headers, timeout=120) as client:
            for company, issue in made:
                sha = client.get(f"{BASE}/{company}/{issue}").raise_for_status().json()["named"]["content_sha256"]
                client.post(f"{BASE}/{company}/{issue}/release", json={"content_sha256": sha}).raise_for_status()
            company, issue = made[0]
            items = [{"issue_id": i, "anonymous": False} for _, i in made]
            for fmt, limit in LIMIT_S.items():
                for label, call, cap in (
                    ("one file", lambda f=fmt: client.get(f"{BASE}/{company}/{issue}/file", params={"format": f}), limit),
                    (
                        f"collection of {COUNT}",
                        lambda f=fmt: client.post(f"{BASE}/collection", json={"items": items, "format": f}),
                        COLLECTION_LIMIT_S,
                    ),
                ):
                    worst, status = slowest(call, args.runs)
                    bad = status != 200 or worst > cap
                    failed |= bad
                    print(f"{'FAIL' if bad else 'ok  '} {label:20} {fmt:5} {worst:5.2f} s (limit {cap:.1f} s) HTTP {status}")
    finally:
        remove(dsn, made)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
