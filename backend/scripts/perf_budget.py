"""SQL budgets per API route (the PR gate) and the nightly latency report.

    check  --dsn D [--budgets F] [--app module:attr] [--write-missing]   seed 100 and 300 companies, count SQL per route
    time   --dsn D --companies N --calls C --out F [--budgets F]         warm median time, SQL and bytes per route
    load   --url U --users N --seconds S --companies N --out F           N concurrent users against a running API
    report --dir D [--budgets F] [--today YYYY-MM-DD]                    Markdown report of every *.json in D
    serve  --dsn D --port P                                              the API in the environment `time` uses (perf_nightly.sh)

`check` and `time` call the app in process, as the dev user, on an isolated environment: no ARP_* variables of the caller, no
.env, empty data folders. Budget file: backend/tests/perf/budgets.json. Spec: docs/superpowers/specs/2026-12-13-perf-harness.md.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import logging
import math
import os
import random
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DEFAULT_BUDGETS = BACKEND / "tests" / "perf" / "budgets.json"
BUDGET_MS = {"interactive": 400, "page": 2000, "export": 5000}
FIELDS = {"max_sql", "flat", "until", "class", "params", "query", "body", "skip"}
ENFORCED_FROM = "2026-12-28"
ENFORCED_AT = 4000
SLOW_CALL_S = 60
DATA_DIR_SETTINGS = (
    "ARP_RUNS_DIR", "ARP_PORTFOLIOS_DIR", "ARP_DOCUMENTS_DIR", "ARP_XBRL_DIR", "ARP_PUBLISH_STATE_DIR", "ARP_DESK_UPLOADS_DIR",
    "ARP_CACHE_DIR", "ARP_DOCUMENT_STORE_DIR", "ARP_DISCOVERY_STATE_DIR", "ARP_STEWARDSHIP_STREAMS_DIR", "ARP_REPORTS_DIR",
    "ARP_REPORT_IMAGES_DIR", "ARP_REVIEW_QUALITY_DIR", "ARP_REVIEW_ANALYTICS_DIR", "ARP_REVIEW_ANALYTICS_STATE_DIR",
    "ARP_EVENT_REFRESH_STATE_DIR", "ARP_EMERGING_THEMES_STATE_DIR", "ARP_TAXONOMY_RESEARCHER_STATE_DIR",
    "ARP_CALIBRATION_AGENT_STATE_DIR", "ARP_PORTFOLIO_MONITORING_STATE_DIR", "ARP_BLOB_STORE_DIR",
)  # the other *_dir settings hold data shipped in the repo and keep their defaults


# --- the environment ---------------------------------------------------------------------------------------------------


def isolate(dsn: str) -> None:
    """Same counts on every machine: drop the caller's ARP_* settings, point the data folders at empty temp dirs, leave .env behind."""
    for name in [n for n in os.environ if n.startswith("ARP_")]:
        del os.environ[name]
    tmp = Path(tempfile.mkdtemp(prefix="perf-env-"))
    for name in DATA_DIR_SETTINGS:
        os.environ[name] = str(tmp / name.lower())
    os.environ["ARP_POSTGRES_DSN"] = dsn
    os.environ["ARP_AUTH_MODE"] = "dev"  # the app defaults to local sign-in; these runs are the dev user
    os.chdir(tmp)
    sys.path.insert(0, str(BACKEND))
    sys.path.insert(0, str(BACKEND / "scripts"))


def load_app(spec: str):
    module, attr = spec.split(":")
    return getattr(importlib.import_module(module), attr)


# --- budget file ---------------------------------------------------------------------------------------------------------


def read_budgets(path: Path) -> dict[str, dict]:
    return json.loads(path.read_text())


def invalid_field(entry) -> str | None:
    """The first field of a budget entry that is missing, unknown or of the wrong type."""
    if not isinstance(entry, dict):
        return "entry"
    if "skip" in entry:
        return None if set(entry) == {"skip"} and isinstance(entry["skip"], str) and entry["skip"] else "skip"
    unknown = sorted(set(entry) - FIELDS)
    if unknown:
        return unknown[0]
    if type(entry.get("max_sql")) is not int or entry["max_sql"] < 0:
        return "max_sql"
    if type(entry.get("flat")) is not bool:
        return "flat"
    has_until = isinstance(entry.get("until"), str) and entry["until"] != ""
    if entry["flat"] == ("until" in entry) or ("until" in entry and not has_until):
        return "until"
    if entry.get("class", "interactive") not in BUDGET_MS:
        return "class"
    return next((f for f in ("params", "query", "body") if f in entry and not isinstance(entry[f], dict)), None)


def schema_routes(app) -> tuple[dict[str, dict], set[str]]:
    """app.openapi() paths, and the keys of the no-parameter GET routes."""
    paths = app.openapi()["paths"]
    return paths, {f"GET {p}" for p, ops in paths.items() if "get" in ops and "{" not in p}


def is_route(key: str, paths: dict[str, dict]) -> bool:
    method, _, path = key.partition(" ")
    return method.lower() in paths.get(path, {})


def default_class(key: str) -> str:
    return "export" if key.endswith((".csv", ".xlsx", ".pptx", ".pdf", ".zip")) else "interactive"


# --- calling the app -----------------------------------------------------------------------------------------------------


class Meter:
    """Counts the SQL statements of every engine in the process, without those that ask whether a kept value is still current."""

    def __init__(self) -> None:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        self.statements = 0
        event.listen(Engine, "before_cursor_execute", self._count)

    def _count(self, _conn, _cursor, statement: str, *_args) -> None:
        self.statements += not any(name in statement for name in ("table_changes", "pg_trigger", "pg_class"))


class Caller:
    """One FastAPI TestClient and a statement meter; `call` returns (status, ms, statements, body bytes)."""

    def __init__(self, app) -> None:
        from fastapi.testclient import TestClient

        for name in ("httpx", "httpx2"):  # the TestClient logs one INFO line per request (httpx2 on newer Starlette)
            logging.getLogger(name).setLevel(logging.WARNING)
        self.meter = Meter()
        self.client = TestClient(app, client=("127.0.0.1", 50000))  # not entered: the lifespan does not run

    def call(self, key: str, entry: dict) -> tuple[int, float, int, int]:
        method, template = key.split(" ", 1)
        self.meter.statements = 0
        started = time.perf_counter()
        try:
            r = self.client.request(method, template.format(**entry.get("params", {})), params=entry.get("query"), json=entry.get("body"))
            status, size = r.status_code, len(r.content)
        except Exception:  # noqa: BLE001 - a route that raises is a row with status 0, not a crash of the harness
            status, size = 0, 0
        return status, (time.perf_counter() - started) * 1000, self.meter.statements, size

    def warm(self, key: str, entry: dict) -> tuple[int, float, int, int]:
        """The second call, made anew: a kept answer (`arp.api.kept_answers`) would hide what the route reads."""
        from arp.api import kept_answers
        from arp.db import table_versions

        self.call(key, entry)
        kept_answers.forget()
        table_versions.forget()
        return self.call(key, entry)


# --- check -------------------------------------------------------------------------------------------------------------


def measure_at(caller: Caller, dsn: str, companies: int, entries: dict[str, dict]) -> dict[str, tuple[int, int]]:
    import perf_seed

    perf_seed.seed(dsn, companies)
    return {key: caller.warm(key, e)[::2] for key, e in entries.items()}  # (status, statements)


def judge(key: str, entry: dict, small: tuple[int, int], large: tuple[int, int]) -> list[str]:
    """The FAIL lines of one called entry, given (status, statements) at 100 and at 300 companies."""
    status = next((s for s, _ in (small, large) if not 200 <= s < 300), None)
    if status is not None:
        return [f"FAIL {key}: status={status}"]
    (_, a), (_, b), most = small, large, entry["max_sql"]
    out = []
    if entry["flat"] and a != b:
        out.append(f"FAIL {key}: grows with companies ({a} -> {b})")
    if not entry["flat"] and a == b:
        out.append(f"FAIL {key}: no longer grows, set flat true")
    if b > most:
        out.append(f"FAIL {key}: sql={b} over max={most}")
    elif b < most:
        out.append(f"FAIL {key}: sql={b} under max={most}, lower max_sql")
    return out


def new_entry(key: str, small: tuple[int, int], large: tuple[int, int]) -> dict:
    grows = small[1] != large[1]
    entry: dict = {"max_sql": large[1], "flat": not grows}
    if grows:
        entry["until"] = "unassigned"
    if default_class(key) != "interactive":
        entry["class"] = default_class(key)
    return entry


def entry_report(key, entry, bad, known, counts) -> tuple[str, list[str]]:
    """The output line of one budget entry and its FAIL lines; `counts` is ((status, sql) at 100, (status, sql) at 300) when it was called."""
    if bad:
        return f"fail {key}", [f"FAIL invalid entry {key}: {bad}"]
    if not known:
        return f"fail {key}", [f"FAIL unknown route: {key}"]
    if "skip" in entry:
        return f"skip {key}: {entry['skip']}", []
    found = judge(key, entry, *counts)
    return f"{'fail' if found else 'ok'} {key} sql={counts[0][1]}/{counts[1][1]} max={entry['max_sql']}", found


def cmd_check(args) -> int:
    from sqlalchemy import create_engine, text

    from arp.db.migrations import upgrade_head

    upgrade_head(args.dsn)
    with create_engine(args.dsn).connect() as conn:
        if conn.execute(text("select count(*) from companies")).scalar():
            print("perf_budget: check needs an empty database", file=sys.stderr)
            return 2
    app = load_app(args.app)
    paths, expected = schema_routes(app)
    budgets = read_budgets(args.budgets)
    bad = {k: invalid_field(e) for k, e in budgets.items()}
    called = [k for k, e in budgets.items() if bad[k] is None and "skip" not in e and is_route(k, paths)]
    missing = sorted(expected - set(budgets))
    wanted = {k: budgets[k] for k in called} | ({k: {} for k in missing} if args.write_missing else {})
    caller = Caller(app)
    small, large = measure_at(caller, args.dsn, 100, wanted), measure_at(caller, args.dsn, 300, wanted)
    if args.write_missing:
        for key in missing:
            budgets[key] = new_entry(key, small[key], large[key])
        args.budgets.write_text(json.dumps(budgets, indent=2, sort_keys=True) + "\n")
        called += missing
        missing, bad = [], {k: invalid_field(e) for k, e in budgets.items()}
    lines, fails = [], []
    for key in sorted(budgets):
        line, found = entry_report(key, budgets[key], bad[key], is_route(key, paths), (small.get(key), large.get(key)))
        lines.append(line)
        fails += found
    fails += [f"FAIL missing budget: {key}" for key in missing]
    print("\n".join([*lines, *fails, f"perf budgets: {len(fails)} problems"]))
    return 1 if fails else 0


# --- time and load -------------------------------------------------------------------------------------------------------


def cmd_time(args) -> int:
    caller = Caller(load_app("arp.api.main:app"))
    rows = []
    for key, entry in sorted(read_budgets(args.budgets).items()):
        if "skip" in entry:
            continue
        times = []
        for _ in range(args.calls + 1):  # the first call is the warm-up
            status, ms, statements, size = caller.call(key, entry)
            times.append(ms)
            if ms / 1000 > SLOW_CALL_S:
                break
        measured = times[1:] or times
        klass = entry.get("class", "interactive")
        rows.append({
            "key": key, "companies": args.companies, "median_ms": round(statistics.median(measured), 1), "sql": statements,
            "bytes": size, "class": klass, "budget_ms": BUDGET_MS[klass], "status": status,
        })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, indent=1) + "\n")
    return 0


async def _load(args, entries: list[tuple[str, dict]]) -> dict:
    import httpx

    rng, latencies, errors = random.Random(1), [], 0
    deadline = time.monotonic() + args.seconds

    async def user(client: httpx.AsyncClient) -> None:
        nonlocal errors
        while time.monotonic() < deadline:
            key, entry = rng.choice(entries)
            method, template = key.split(" ", 1)
            started = time.perf_counter()
            try:
                r = await client.request(method, args.url.rstrip("/") + template.format(**entry.get("params", {})),
                                         params=entry.get("query"), json=entry.get("body"))
                errors += not 200 <= r.status_code < 300
            except httpx.HTTPError:
                errors += 1
            latencies.append((time.perf_counter() - started) * 1000)
            await asyncio.sleep(rng.uniform(0.2, 0.6))

    async with httpx.AsyncClient(timeout=30) as client:
        await asyncio.gather(*(user(client) for _ in range(args.users)))
    latencies.sort()
    pick = lambda q: latencies[math.ceil(q * len(latencies)) - 1] if latencies else 0  # noqa: E731 - nearest rank
    return {
        "users": args.users, "seconds": args.seconds, "companies": args.companies, "requests": len(latencies), "errors": errors,
        "p50_ms": round(pick(0.5), 1), "p95_ms": round(pick(0.95), 1), "max_ms": round(latencies[-1], 1) if latencies else 0,
    }


def cmd_load(args) -> int:
    entries = [(k, e) for k, e in sorted(read_budgets(args.budgets).items()) if "skip" not in e and e.get("class", "interactive") == "interactive"]
    result = asyncio.run(_load(args, entries))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    uvicorn.run(load_app("arp.api.main:app"), host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=5)
    return 0


# --- report ------------------------------------------------------------------------------------------------------------


def _table(header: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header), *("| " + " | ".join(str(c) for c in r) + " |" for r in rows)]


def _api_table(rows: list[dict]) -> list[str]:
    ordered = sorted(rows, key=lambda r: (r["median_ms"] <= r["budget_ms"], -r["median_ms"], r["key"]))
    return _table(["Route", "ms", "Budget", "Verdict", "SQL", "Bytes", "Status"], [
        [r["key"], round(r["median_ms"]), r["budget_ms"], "over" if r["median_ms"] > r["budget_ms"] else "ok", r["sql"], r["bytes"],
         r["status"] if 200 <= r["status"] < 300 else f"error {r['status']}"]
        for r in ordered
    ])


def _load_table(run: dict) -> list[str]:
    keys = ("users", "seconds", "companies", "requests", "errors", "p50_ms", "p95_ms", "max_ms")
    return _table(["Users", "Seconds", "Companies", "Requests", "Errors", "p50 ms", "p95 ms", "max ms"], [[round(run[k]) for k in keys]])


def cmd_report(args) -> int:
    today = args.today or datetime.now(UTC).strftime("%Y-%m-%d")
    enforced = today >= ENFORCED_FROM
    rows, loads = [], []
    for path in sorted(args.dir.glob("*.json")):
        data = json.loads(path.read_text())
        if path.name.startswith("load-"):
            loads.append(data)
        elif isinstance(data, list):
            rows += data
    out = ["# Nightly performance report", "", f"Enforced {'since' if enforced else 'from'} {ENFORCED_FROM} at {ENFORCED_AT:,} companies"]
    for size in sorted({r["companies"] for r in rows}):
        out += ["", f"## {size:,} companies", "", *_api_table([r for r in rows if r["companies"] == size])]
    for run in loads:
        out += ["", "## Load run", "", *_load_table(run)]
    if args.budgets.exists():
        growing = [f"- {k}: until {e['until']}" for k, e in sorted(read_budgets(args.budgets).items()) if e.get("flat") is False]
        out += ["", "## Grows with companies", "", *growing]
    print("\n".join(out))
    return int(enforced and any(r["companies"] == ENFORCED_AT and r["median_ms"] > r["budget_ms"] for r in rows))


# --- entry point -------------------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "time", "load", "report", "serve"):
        p = sub.add_parser(name)
        if name != "load" and name != "report":
            p.add_argument("--dsn", required=True)
        if name in ("check", "time", "load", "report"):
            p.add_argument("--budgets", type=Path, default=DEFAULT_BUDGETS)
        if name in ("time", "load"):
            p.add_argument("--companies", type=int, required=True)
            p.add_argument("--out", type=Path, required=True)
        if name == "check":
            p.add_argument("--app", default="arp.api.main:app")
            p.add_argument("--write-missing", action="store_true")
        if name == "time":
            p.add_argument("--calls", type=int, required=True)
        if name == "load":
            p.add_argument("--url", required=True)
            p.add_argument("--users", type=int, required=True)
            p.add_argument("--seconds", type=int, required=True)
        if name == "report":
            p.add_argument("--dir", type=Path, required=True)
            p.add_argument("--today")
        if name == "serve":
            p.add_argument("--port", type=int, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for name in ("budgets", "out", "dir"):  # relative to the caller, before the switch to a temp dir
        if getattr(args, name, None) is not None:
            setattr(args, name, getattr(args, name).resolve())
    if args.command in ("check", "time", "serve"):
        isolate(args.dsn)
    return {"check": cmd_check, "time": cmd_time, "load": cmd_load, "report": cmd_report, "serve": cmd_serve}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
