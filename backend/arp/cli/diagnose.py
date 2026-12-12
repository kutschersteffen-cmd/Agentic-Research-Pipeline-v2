"""Deterministic pipeline failure-cluster diagnostics CLI (`arp diagnose-runs`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import typer

from arp.core.atomic_io import atomic_write_text
from arp.db.signal_store import PostgresSignalStore
from arp.platform.signals import diagnose_signals, format_diagnostic_markdown


def diagnose_runs_cmd(
    last: int = typer.Option(20, "--last", min=1, help="Number of most recent runs to analyze."),
    run_id: str | None = typer.Option(None, "--run-id", help="Restrict analysis to a single run ID."),
    min_companies: int = typer.Option(3, "--min-companies", min=1, help="Min unique companies for a systemic cluster."),
    min_occurrences: int = typer.Option(3, "--min-occurrences", min=1, help="Min hits for a systemic cluster."),
    min_override_rate: float = typer.Option(
        0.15, "--min-override-rate", min=0.0, max=1.0, help="Min HITL override rate for a systemic cluster.",
    ),
    include_info: bool = typer.Option(False, "--include-info", help="Include informational signals in clustering."),
    fmt: Literal["md", "json"] = typer.Option("md", "--format", help="Output format: md or json."),
    out: Path | None = typer.Option(None, "--out", help="Optional path to also write the rendered report."),
) -> None:
    """Cluster recent pipeline telemetry signals into a ranked engineering triage report."""
    store = PostgresSignalStore()
    signals = store.list_signals(run_id=run_id, last_runs=last)
    report = diagnose_signals(
        signals,
        min_companies=min_companies,
        min_occurrences=min_occurrences,
        min_override_rate=min_override_rate,
        include_info=include_info,
    )
    rendered = (
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
        if fmt == "json"
        else format_diagnostic_markdown(report)
    )
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(out, rendered)
    typer.echo(rendered, nl=False)
