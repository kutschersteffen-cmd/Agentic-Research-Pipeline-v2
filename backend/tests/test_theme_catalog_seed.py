"""theme-catalog slice 2: the bundled seed file and `import --seed` (rows AC-13 to AC-15). Real Postgres."""

from __future__ import annotations

import csv
from importlib.resources import files

from typer.testing import CliRunner

from arp.cli.theme_catalog import theme_catalog_app

SOURCES = ["UN SDGs", "EU Taxonomy", "IEA Clean Energy Technology Guide", "Thematic indices"]


def seed_file_rows() -> list[dict]:
    text = (files("arp.domains.rd_lab") / "data" / "catalog_seed.csv").read_text(encoding="utf-8")
    return list(csv.DictReader(text.splitlines()))


def run(*args: str) -> tuple[int, list[str]]:
    result = CliRunner().invoke(theme_catalog_app, list(args))
    return result.exit_code, [line for line in result.output.splitlines() if line]


def test_seed_import_makes_at_least_150_candidates_ac13(pg):
    assert run("import", "--seed")[0] == 0
    _, listing = run("list")
    assert int(listing[-1].split()[0]) >= 150


def test_seed_file_has_four_sources_with_https_urls_ac14():
    rows = seed_file_rows()
    for source in SOURCES:
        assert sum(r["source"] == source for r in rows) >= 10, source
    assert all(r["source_url"].startswith("https://") for r in rows)


def test_second_seed_import_adds_every_row_to_existing_ac15(pg):
    run("import", "--seed")
    r = len(seed_file_rows())
    assert run("import", "--seed") == (0, [f"imported {r} rows: 0 new, {r} added to existing"])
