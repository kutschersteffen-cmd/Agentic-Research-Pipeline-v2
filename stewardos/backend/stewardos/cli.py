"""StewardOS Typer CLI (mirrors ARPv2 `arp` CLI pattern)."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from stewardos.platform.adapters.sec_edgar import fetch_recent_sec_filings
from stewardos.runtime.container import wire

app = typer.Typer(help="StewardOS CLI")


@app.command()
def seed() -> None:
    """Create tables and seed the 16-issuer SEC-grounded stewardship dataset."""
    ctr = wire(auto_create_and_seed=True)
    typer.echo(f"Seeded StewardOS database at {ctr.database_url}")


@app.command("export-openapi")
def export_openapi(out: Path = Path("../frontend/openapi.json")) -> None:
    """Export FastAPI OpenAPI schema for frontend TypeScript client generation."""
    from stewardos.api.main import create_app

    api = create_app()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(api.openapi(), indent=2), encoding="utf-8")
    typer.echo(f"Exported OpenAPI schema to {out.resolve()}")


@app.command("fetch-sec")
def fetch_sec(cik: str, limit: int = 5) -> None:
    """Fetch live DEF 14A / 10-K / 8-K metadata from SEC EDGAR for a given CIK."""
    filings = fetch_recent_sec_filings(cik=cik, limit=limit)
    for f in filings:
        typer.echo(f"{f.filing_date} | {f.form_type:8s} | {f.accession_number} | {f.source_url}")


if __name__ == "__main__":
    app()
