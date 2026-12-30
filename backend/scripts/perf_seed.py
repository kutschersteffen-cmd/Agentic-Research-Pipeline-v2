"""Synthetic data for the performance harness: N companies and everything the read routes join on them.

    python scripts/perf_seed.py --dsn <dsn> --companies N

Company i (1-based, `iii` = i zero-padded to 5 digits) always gets the same rows, so seeding 120 and later 150 equals seeding 150.
Spec: docs/superpowers/specs/2026-12-13-perf-harness.md. Used by `perf_budget.py` and `perf_nightly.sh`.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
import tempfile
import uuid
from pathlib import Path

PORTFOLIOS = {  # id -> (name, tags); two client mandates besides the house
    "perf-p1": ("Perf portfolio 1", []),
    "perf-p2": ("Perf portfolio 2", []),
    "perf-p3": ("Perf portfolio 3", ["client:perf-a"]),
    "perf-p4": ("Perf portfolio 4", ["client:perf-b"]),
}
DATES = ("2026-06-30", "2026-09-30")
BOOL_FIELDS = ("controversial_weapons", "norms_violation", "severe_controversy")
FIELDS = (
    "climate_revenue_eur_m", "climate_scope1_tco2e", "climate_scope2_tco2e", "climate_scope3_tco2e", "climate_carbon_intensity",
    "climate_evic_eur_m", "climate_green_revenue_pct", "esg_score", "esg_e_score", "esg_s_score", "esg_g_score", "esg_trend",
    "ghg_intensity", "green_revenue_pct", "lct_score", "transition_score", "transition_grade", "peer_group", "severe_controversy",
    "controversy_level", "norms_violation", "controversial_weapons", "coal_revenue_pct", "oil_revenue_pct", "gas_revenue_pct",
    "high_intensity_power_revenue_pct", "tobacco_revenue_pct", "alcohol_revenue_pct", "gambling_revenue_pct", "weapons_revenue_pct",
)
RUNS = 10
ITEMS_PER_RUN = 50
FINAL_ITEMS = 10  # items k001..k010 carry an approve decision
TABLES = (
    "companies", "company_logos", "securities", "company_identifiers", "portfolios", "holdings", "portfolio_observations",
    "vote_meetings", "vote_items", "vote_decisions", "runs",
)


class Refused(Exception):
    """The database is not one the seed may write to; main() prints the message and exits 2."""


def company_uuid(i: int) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"arp-perf/perf-{i:05d}")


def _value(field: str, i: int, rng: random.Random) -> float | str | bool:
    if field in BOOL_FIELDS:
        return rng.random() < 0.1
    if field == "transition_grade":
        return rng.choice("ABCDEF")
    if field == "peer_group":
        return f"Peer group {i % 10}"
    return round(rng.uniform(0, 1000), 2)


def _observations(i: int, cid: str) -> list[tuple]:
    rng = random.Random(f"7-{i}")
    rows = []
    for date, period in zip(DATES, ("2026-06", "2026-09"), strict=True):
        observed_at = f"{date}T00:00:00+00:00"
        for field in FIELDS:
            payload = {
                "field_id": field, "field_name": field, "company_id": cid, "value": _value(field, i, rng), "unit": None,
                "period": period, "source": "simulated", "observed_at": observed_at, "notes": "perf seed",
            }
            rows.append((cid, field, observed_at, "simulated", json.dumps(payload)))
    return rows


def _logo(i: int) -> bytes:
    """A drawn 56 x 56 picture in the company's own colour."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (56, 56), "white")
    ImageDraw.Draw(image).ellipse((6, 6, 50, 50), fill=(i * 37 % 256, i * 59 % 256, i * 83 % 256))
    out = io.BytesIO()
    image.save(out, "WEBP")
    return out.getvalue()


def _company_rows(i: int) -> dict[str, list[tuple]]:
    cid, name, sec = f"perf-{i:05d}", f"Perf Company {i:05d}", f"perf-sec-{i:05d}"
    uid, isin = str(company_uuid(i)), f"XS{i:010d}"
    out: dict[str, list[tuple]] = {
        "companies": [(uid, name)],
        "company_logos": [(uid, _logo(i), False, "drawn", DATES[0])],
        "securities": [(sec, isin, name, "equity", "EUR", uid, uid)],
        "company_identifiers": [(uid, "ISIN", isin), (uid, "LEI", f"PERF{i:016d}"), (uid, "UNIVERSE", cid.upper())],
        "holdings": [
            ("portfolio", p, sec, d, isin, "EUR", 1000.0 * i, 1.0, 1000.0 * i, uid) for p in PORTFOLIOS for d in DATES
        ],
        "portfolio_observations": _observations(i, uid),
    }
    meeting = f"perf-vm-{i:05d}"
    items = [f"perf-vi-{i:05d}-{k:02d}" for k in range(1, 11)]
    out["vote_meetings"] = [(meeting, "perf", meeting, uid)]
    out["vote_items"] = [(it, "perf", it, meeting, str(k), uid) for k, it in enumerate(items, 1)]
    out["vote_decisions"] = [(f"perf-vd-{i:05d}-{k:02d}", "perf", f"perf-vd-{i:05d}-{k:02d}", it, "for", uid) for k, it in enumerate(items, 1)]
    return out


COPY_COLUMNS = {
    "companies": "id, name",
    "company_logos": "company_id, image, wide, source_url, fetched_on",
    "securities": "security_id, isin, name, asset_class, currency, company_id, company_uuid",
    "company_identifiers": "company_id, scheme, value",
    "holdings": "kind, portfolio_id, security_id, as_of_date, isin, currency, market_value, fx_rate_to_eur, market_value_eur, company_id",
    "portfolio_observations": "company_id, field_id, observed_at, source, payload",
    "vote_meetings": "meeting_id, source, external_id, company_uuid",
    "vote_items": "item_id, source, external_id, meeting_id, item_number, company_uuid",
    "vote_decisions": "decision_id, source, external_id, item_id, vote, company_uuid",
}  # in foreign-key order


def _connect(dsn: str):
    import psycopg

    return psycopg.connect(dsn.replace("+psycopg", "", 1))


def _seed_runs(dsn: str) -> None:
    from arp.db.runs import RunStore
    from arp.schemas.common import JobStatus, RunManifest

    store = RunStore(dsn, Path(tempfile.mkdtemp(prefix="perf-runs-")))
    for r in range(1, RUNS + 1):
        run_id = f"perf-run-{r:02d}"
        store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", status=JobStatus.COMPLETED))
        for n in range(1, ITEMS_PER_RUN + 1):
            key = f"k{n:03d}"
            store.append_review_item(run_id, {"item_key": key, "company_id": f"perf-{n:05d}", "field": {"field_id": "climate_scope1_tco2e"}})
            if n <= FINAL_ITEMS:
                store.append_decision_row(run_id, {
                    "item_key": key, "decision": "approve", "step": "first", "second_required": False, "user_id": "perf",
                    "decided_at": "2026-09-30T00:00:00+00:00",
                })


def seed(dsn: str, companies: int) -> dict[str, int]:
    """Brings the synthetic set up to `companies`; returns the row count of every table it writes."""
    from arp.db.migrations import upgrade_head

    upgrade_head(dsn)
    with _connect(dsn) as conn:
        foreign = conn.execute("select count(*) from companies where name not like 'Perf Company %'").fetchone()[0]
        have = conn.execute("select count(*) from companies").fetchone()[0]
        if foreign:
            raise Refused("perf_seed: database holds non-synthetic companies")
        if have > companies:
            raise Refused(f"perf_seed: database already holds {have} synthetic companies")
        for pid, (name, tags) in PORTFOLIOS.items():
            conn.execute("insert into portfolios (portfolio_id, name, tags) values (%s, %s, %s) on conflict do nothing", (pid, name, tags))
        batch: dict[str, list[tuple]] = {t: [] for t in COPY_COLUMNS}
        for i in range(have + 1, companies + 1):
            for table, rows in _company_rows(i).items():
                batch[table] += rows
        for table, columns in COPY_COLUMNS.items():
            with conn.cursor().copy(f"copy {table} ({columns}) from stdin") as copy:
                for row in batch[table]:
                    copy.write_row(row)
        conn.execute("analyze")
        has_runs = conn.execute("select count(*) from runs where run_id like 'perf-run-%'").fetchone()[0]
    if not has_runs:
        _seed_runs(dsn)
    with _connect(dsn) as conn:
        return {t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in TABLES}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--companies", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        counts = seed(args.dsn, args.companies)
    except Refused as e:
        print(e, file=sys.stderr)
        return 2
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
