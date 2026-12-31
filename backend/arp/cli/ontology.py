"""`arp ontology`: count the stored rows that break a rule of the ontology (spec ontology-three-layers)."""

from __future__ import annotations

from pathlib import Path

import typer

from arp.domains.data_hub import public as data_hub

ontology_app = typer.Typer(help="Check the stored data against the rules of the ontology, and export the ontology.")


@ontology_app.callback()
def _group() -> None:
    """Keeps `arp ontology check` a subcommand while `check` is the only one."""


def _line(result: data_hub.OntologyRuleResult) -> str:
    rule = result.rule
    if not result.count:
        return f"ok {rule.id}"
    line = f"{rule.level} {rule.id}: {result.count}"
    if result.examples:
        more = ", ..." if result.count > len(result.examples) else ""
        line += f" ({', '.join(result.examples)}{more})"
    return line


@ontology_app.command("check")
def check(examples: int = typer.Option(5, "--examples", min=0, help="How many example keys to print per rule.")) -> None:
    """Count the stored rows that break each rule. Changes nothing; exits 1 when a violation is found."""
    from arp.cli._shared import load_settings_or_exit, require_database

    dsn = require_database(load_settings_or_exit())
    results = data_hub.check_ontology(dsn, examples=examples)
    for result in results:
        typer.echo(_line(result))
    totals = {level: sum(r.count for r in results if r.rule.level == level) for level in ("violation", "warning")}
    typer.echo(f"\n{totals['violation']} violations, {totals['warning']} warnings")
    if totals["violation"]:
        raise typer.Exit(1)


@ontology_app.command("export")
def export(directory: Path = typer.Argument(..., metavar="DIR", help="Where to write the three files.")) -> None:
    """Write ontology.ttl (OWL), mapping.ttl (R2RML) and rules.ttl (SHACL). Needs the rdf extra, no database."""
    try:
        paths = data_hub.export_ontology(directory)
    except data_hub.MissingRdfExtra as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    for path in paths:
        typer.echo(f"wrote {path}")
