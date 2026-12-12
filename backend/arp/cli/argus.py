"""`arp argus ...`: measuring Argus settings profiles (spec `argus-bench`)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer

from arp.argus.profiles import ProfileSettings, ProfileStore
from arp.argus_bench.bench import (
    DEFAULT_CASES,
    DocumentError,
    load_cases,
    run_bench,
    schema_ids,
    summary_line,
    threshold_misses,
    unknown_label_companies,
)
from arp.config import get_settings
from arp.db.session import require_dsn
from arp.golden_set.precision import load_record_cases

argus_app = typer.Typer(help="Argus: measure a settings profile.")


def _fail(message: str, code: int = 2) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code)


def _profiles(names: list[str]) -> list[tuple[str, ProfileSettings]]:
    store = ProfileStore(require_dsn(get_settings()))
    if not names:
        default = store.default()
        return [(default.name, default.settings)]
    found = [(n, store.get(n)) for n in names]
    if missing := next((n for n, p in found if p is None), None):
        raise _fail(f"Unknown profile: {missing}")
    return [(n, p.settings) for n, p in found]


@argus_app.command("bench")
def bench(
    profile: list[str] = typer.Option([], "--profile", help="A profile to measure; repeat for several. Default: the default profile."),
    cases: Path = typer.Option(DEFAULT_CASES, "--cases", help="Cases file with gold spans as text (the retrieval golden set)."),
    documents_dir: Path = typer.Option(None, "--documents-dir", help="Where the case documents live. Default: documents/ beside the cases file."),
    labels: Path = typer.Option(None, "--labels", help="RecordGoldenCase JSON (`golden-set export-labels`): adds extraction accuracy and cost."),
    reuse_parse: bool = typer.Option(False, "--reuse-parse", help="Use a stored parse instead of parsing again (no parse timing then)."),
    out: Path = typer.Option(None, "--out", help="Write the reports as JSON here."),
    min_recall: float = typer.Option(None, "--min-recall", help="Exit 1 if recall@k is below this."),
    max_lost_spans: int = typer.Option(None, "--max-lost-spans", help="Exit 1 if the parse lost more gold spans than this."),
    min_accuracy: float = typer.Option(None, "--min-accuracy", help="Exit 1 if extraction accuracy is below this (needs --labels)."),
) -> None:
    """Parse speed, lost spans, retrieval recall and, with labels, extraction accuracy and cost, per profile.

    Needs the `embeddings` extra while hybrid retrieval is on (`pip install -e .[embeddings]`)."""
    profiles = _profiles(profile)
    if min_accuracy is not None and labels is None:
        raise _fail("--min-accuracy needs --labels.")
    try:
        case_rows = load_cases(cases)
        label_rows = load_record_cases(labels) if labels else None
    except (OSError, ValueError) as exc:
        raise _fail(f"Could not read the cases or labels file: {exc}") from exc
    if labels and len(ids := schema_ids(case_rows)) > 1:
        raise _fail(f"The cases file mixes schemas: {', '.join(ids)}")
    if label_rows and (message := unknown_label_companies(case_rows, label_rows)):
        raise _fail(message)
    try:
        reports = asyncio.run(run_bench(
            profiles, cases_file=cases, documents_dir=documents_dir or cases.parent / "documents", app_settings=get_settings(),
            reuse_parse=reuse_parse, labels=label_rows, on_report=lambda r: typer.echo(summary_line(r))))
    except DocumentError as exc:
        raise _fail(str(exc), 1) from exc
    if out:
        out.write_text(json.dumps([r.model_dump(mode="json") for r in reports], indent=2))
    misses = [m for r in reports for m in threshold_misses(r, min_recall=min_recall, max_lost_spans=max_lost_spans, min_accuracy=min_accuracy)]
    for line in misses:
        typer.echo(line, err=True)
    if misses:
        raise typer.Exit(1)
