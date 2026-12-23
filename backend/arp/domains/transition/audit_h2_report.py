"""Read-only check behind `arp db audit-h2-report` (spec audit-h2-numbers, slice 3): which stored values the unit bugs
may have hit, and how every ratified rating changes now that ratings read the converted value. Nothing is written to
the database."""

from __future__ import annotations

import csv
from pathlib import Path
from unittest import mock

from sqlalchemy import select

from arp.db import models as m
from arp.domains.transition import argus_values, ratings
from arp.domains.transition.scorecards import list_scorecards
from arp.domains.transition.store import tx

MEGATONNE_MISSPELLINGS = ("MT", "mt", "MTCO2e", "mtCO2e")  # read as megatonnes before the case guard (E02)
SUSPECT_HEADER = ["kind", "company", "field_id", "period_end", "value", "unit", "canonical_value", "observation_id"]
DIFF_HEADER = ["rating_id", "version", "company", "old_score", "old_letter", "new_score", "new_letter"]


def suspect_values() -> list[list]:
    """E02: a megatonne spelling in the wrong case with a million-fold scale applied. A01: every value the adjudicator
    settled with a scale applied; the model may have given it already in base units, and then the scale was applied
    twice (check a value of 10 000 or more printed next to "million")."""
    o, c = m.FieldObservation, m.Company
    q = (select(o.id, c.name, o.field_id, o.period_end, o.value, o.unit, o.canonical_value, o.method, o.scale_applied)
         .join(c, c.id == o.company_id)
         .where(((o.unit.in_(MEGATONNE_MISSPELLINGS)) & (o.scale_applied == 1_000_000.0))
                | ((o.method == "adjudicated") & (o.scale_applied > 1)))
         .order_by(o.id))
    with tx() as session:
        found = session.execute(q).all()
    return [["E02_ambiguous_unit" if r.unit in MEGATONNE_MISSPELLINGS and r.scale_applied == 1_000_000.0
             else "A01_double_scale", r.name, r.field_id, r.period_end, r.value, r.unit,
             None if r.canonical_value is None else float(r.canonical_value), r.id] for r in found]


def _ratified_results() -> dict[tuple[str, int], dict[str, tuple]]:
    """(rating id, version) -> company -> (score, letter), for the latest ratified version of every rating."""
    out = {}
    for rating in list_scorecards(ratings.RATINGS):
        ratified = [v for v in rating["versions"] if v["status"] == "ratified"]
        if ratified and "pillars" in max(ratified, key=lambda v: v["version"])["definition"]:  # the old format has no results
            version = max(v["version"] for v in ratified)
            rows = ratings.results(rating["id"], version)["companies"]
            out[(rating["id"], version)] = {r["issuer_ref"]: (r["company"], r["score"], r["letter"]) for r in rows}
    return out


def rating_diff() -> list[list]:
    """The companies whose score or letter differs between how ratings read the facts before the audit (the figure as
    printed, every fact whatever its age) and now (the converted `canonical_value`, facts two or more years behind the
    company's newest dropped)."""
    now = _ratified_results()
    with mock.patch.object(argus_values, "_number", lambda r: r.value), \
            mock.patch.object(argus_values, "_fresh", lambda picked, today: picked):
        before = _ratified_results()
    rows = []
    for (rating_id, version), companies in now.items():
        for ref, (name, score, letter) in companies.items():
            _, old_score, old_letter = before.get((rating_id, version), {}).get(ref, (name, None, None))
            if (old_score, old_letter) != (score, letter):
                rows.append([rating_id, version, name, old_score, old_letter, score, letter])
    return sorted(rows, key=lambda r: (r[0], r[1], r[2] or ""))


def write_report(out: Path) -> tuple[int, int]:
    """Writes `suspect_values.csv` and `rating_diff.csv` into `out`; returns how many rows each has."""
    out.mkdir(parents=True, exist_ok=True)
    suspects, diff = suspect_values(), rating_diff()
    for name, header, rows in (("suspect_values.csv", SUSPECT_HEADER, suspects), ("rating_diff.csv", DIFF_HEADER, diff)):
        with open(out / name, "w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)
    return len(suspects), len(diff)
