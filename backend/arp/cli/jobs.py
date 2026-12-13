"""`arp jobs list`: what the job engine holds (spec postgres-job-engine)."""

from __future__ import annotations

import typer
from sqlalchemy import text

from arp.config import get_settings
from arp.db.engine import get_engine
from arp.db.session import require_dsn

jobs_app = typer.Typer(help="Background jobs: the queue `arp worker run` works through.")


@jobs_app.command("list")
def jobs_list(
    status: str = typer.Option(None, "--status", help="Only jobs with this status: queued, running, done, failed or cancelled."),
    limit: int = typer.Option(20, "--limit", min=1, help="How many jobs, highest id first."),
) -> None:
    """One line per job: id, kind, status, run, attempts, error."""
    query = text("SELECT id, kind, status, run_id, attempts, max_attempts, error FROM jobs "
                 "WHERE CAST(:status AS text) IS NULL OR status = :status ORDER BY id DESC LIMIT :limit")
    with get_engine(require_dsn(get_settings())).connect() as conn:
        rows = conn.execute(query, {"status": status, "limit": limit}).all()
    typer.echo("id\tkind\tstatus\trun_id\tattempts\terror")
    for r in rows:
        typer.echo(f"{r.id}\t{r.kind}\t{r.status}\t{r.run_id or '-'}\t{r.attempts}/{r.max_attempts}\t{r.error or '-'}")
