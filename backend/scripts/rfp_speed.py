"""Speed of the RFP page with a library of 5,000 entries (spec fast-rfp-and-reports, slice 2). Needs an empty RFP area of a
Postgres test database; it writes there and clears the RFP tables at the end.

    python scripts/rfp_speed.py --dsn postgresql+psycopg://arp:arp@localhost:5432/arp_test --known
    python scripts/rfp_speed.py --dsn postgresql+psycopg://arp:arp@localhost:5432/arp_test --unknown

--known    a file with 2,000 lines, 100 of them questions the library has: all 100 are in the upload response, at most 3.0 s.
--unknown  100 questions the library does not have, a model that answers every call after 3 s (each question needs a draft
           and a check): the first answer is visible at most 15 s after the upload, all at most 60 s.

Exit code 0 when the targets hold, 1 when not, 2 when the database is not empty.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import re
import sys
import threading
import time
from datetime import date

KNOWN_UPLOAD_S, FIRST_ANSWER_S, ALL_ANSWERS_S, CALL_S = 3.0, 15.0, 60.0, 3.0
LIBRARY_SIZE, QUESTIONS = 5000, 100
ANSWER = "We vote at all meetings of our funds."


def library_question(i: int) -> str:
    return f"Library question {i}: how does the fund handle topic number {i} in its reporting?"


def asked_question(i: int) -> str:
    return f"Investor query {i}: what is your approach to subject {i * 7 + 3}?"


def workbook(texts: list[str], filler: int) -> bytes:
    """`filler` note lines, then each text in column A with a placeholder next to it (two lines each)."""
    from openpyxl import Workbook

    ws = Workbook().active
    ws.title = "RFP"
    for r in range(1, filler + 1):
        ws[f"A{r}"] = f"Note {r}"
    for r, text in enumerate(texts, start=filler + 1):
        ws[f"A{r}"], ws[f"B{r}"] = text, "[Response]"
    out = io.BytesIO()
    ws.parent.save(out)
    return out.getvalue()


class Slow:
    """A model that answers every call after CALL_S seconds: the questions of the file, a draft that cites the first entry it
    was shown, and a check that finds nothing."""

    async def complete_structured(self, *, system, prompt, output_model, **_):
        from arp.platform.llm.base import LLMUsage
        from arp.rfp.detect import DetectedQuestions, ReportedQuestion
        from arp.rfp.draft import Cited, DraftOut, FactCheck

        await asyncio.sleep(CALL_S)
        if output_model is DetectedQuestions:
            block = prompt.split("Lines to check:\n", 1)[1].split("\n\n", 1)[0]
            lines = [re.match(r"\[([^\]]+)\] (.*)", line).groups() for line in block.splitlines()]
            return DetectedQuestions(questions=[
                ReportedQuestion(location=loc, question=text, answer_location=loc.replace("!A", "!B"))
                for loc, text in lines if text.startswith("Investor query")]), LLMUsage()
        if output_model is FactCheck:
            return FactCheck(), LLMUsage()
        entry = int(re.search(r"\[E(\d+)\]", prompt).group(1))
        return DraftOut(answer="We vote at all meetings.", citations=[Cited(entry_id=entry, quote="vote at all meetings")]), LLMUsage()


def fill_library() -> None:
    from arp.db import models as m
    from arp.db.session import transaction

    with transaction() as s:
        if s.query(m.RfpLibraryEntry).count() or s.query(m.RfpProject).count():
            raise SystemExit(_refuse())
        s.add_all(m.RfpLibraryEntry(question=library_question(i), answer=ANSWER, tags=[], written_by="rfp-speed",
                                    approved_on=date.today(), review_by=date(2099, 1, 1), has_figures=False, status="active")
                  for i in range(LIBRARY_SIZE))


def _refuse() -> int:
    print("rfp_speed: the database already holds RFP library entries or projects; use an empty test database", file=sys.stderr)
    return 2


def clear(library: bool = True) -> None:
    from sqlalchemy import text

    from arp.db.session import transaction

    with transaction() as s:
        s.execute(text("TRUNCATE rfp_questions, rfp_projects" + (", rfp_library_entries" if library else "") + " RESTART IDENTITY"))


def client():
    from fastapi.testclient import TestClient

    from arp.api import run_scheduling
    from arp.api.auth import Principal, authorize, current_user
    from arp.api.main import app
    from arp.runtime import job_handlers

    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="rfp-speed", name="rfp-speed", role="approver")
    model = Slow()
    for module in (run_scheduling, job_handlers):
        module.build_llm_client = lambda _settings: model
        module.build_verifier_llm_client = lambda _settings: model
    return TestClient(app, client=("127.0.0.1", 50000))


def upload(c, data: bytes) -> tuple[dict, float]:
    start = time.perf_counter()
    r = c.post("/api/rfp/projects", data={"investor": "Speed"}, files={"file": ("rfp.xlsx", data)})
    took = time.perf_counter() - start
    assert r.status_code == 200, r.text
    return r.json(), took


def known(c) -> bool:
    texts = [library_question(i * 41 + 5) for i in range(QUESTIONS)]
    data = workbook(texts, filler=1800)
    body, took = upload(c, data)
    drafted = sum(q["status"] == "drafted" and q["answer"] == ANSWER for q in body["questions"])
    ok = drafted == QUESTIONS and took <= KNOWN_UPLOAD_S
    print(f"known: {drafted} of {QUESTIONS} in the upload response, upload {took:.2f} s (at most {KNOWN_UPLOAD_S}) "
          f"-> {'ok' if ok else 'FAIL'}")
    return ok


def queued_jobs(dsn: str) -> list[int]:
    from sqlalchemy import create_engine, text

    with create_engine(dsn).connect() as conn:
        return [row[0] for row in conn.execute(text("SELECT id FROM jobs WHERE status = 'queued' ORDER BY id"))]


def unknown(c, dsn: str) -> bool:
    from arp.config import get_settings
    from arp.job_runtime.jobs import run_now

    body, _ = upload(c, workbook([asked_question(i) for i in range(QUESTIONS)], filler=0))
    start = time.perf_counter()
    queued = queued_jobs(dsn)
    worker = threading.Thread(target=lambda: asyncio.run(run_now(get_settings(), queued)))
    worker.start()
    first = last = None
    while worker.is_alive() or last is None:
        p = c.get(f"/api/rfp/projects/{body['id']}").json()
        now = time.perf_counter() - start
        if first is None and p["answered_count"] >= 1:
            first = now
        if p["run_status"] in ("done", "failed"):
            last = now
        time.sleep(0.25)
        if now > ALL_ANSWERS_S * 3:
            break
    worker.join()
    p = c.get(f"/api/rfp/projects/{body['id']}").json()
    answered = p["answered_count"]
    ok = answered == QUESTIONS and first is not None and first <= FIRST_ANSWER_S and last is not None and last <= ALL_ANSWERS_S
    print(f"unknown: {answered} of {QUESTIONS} answered; first answer {first and round(first, 1)} s (at most {FIRST_ANSWER_S}), "
          f"all {last and round(last, 1)} s (at most {ALL_ANSWERS_S}), run {p['run_status']} -> {'ok' if ok else 'FAIL'}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dsn", required=True, help="SQLAlchemy URL of an empty test database")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--known", action="store_true")
    what.add_argument("--unknown", action="store_true")
    args = parser.parse_args(argv)

    from perf_budget import isolate  # the caller's ARP_* settings and data folders stay out of the measurement

    isolate(args.dsn)
    from arp.config import get_settings
    from arp.db.migrations import upgrade_head
    from arp.job_runtime.jobs import run_now

    upgrade_head(args.dsn)
    fill_library()
    try:
        c = client()
        # the first upload and job load the modules and the library vectors; a running page has done that
        upload(c, workbook([asked_question(0)], filler=3))
        asyncio.run(run_now(get_settings(), queued_jobs(args.dsn)))
        clear(library=False)
        return 0 if (known(c) if args.known else unknown(c, args.dsn)) else 1
    finally:
        clear()


if __name__ == "__main__":
    sys.exit(main())
