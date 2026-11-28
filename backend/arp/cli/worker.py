"""CLI entrypoint for the dedicated background worker process (`arp worker run`, Feature F32)."""

from __future__ import annotations

import asyncio
import logging

import typer

from arp.worker.main import run_worker

worker_app = typer.Typer(help="Dedicated background worker for schedulers, plan worker, and stale-turn reaping.")


@worker_app.command("run")
def worker_run(
    once: bool = typer.Option(
        False,
        "--once",
        help="Execute one coordinated tick of all 7 schedulers, plan_worker, and stale-turn reaping, then exit.",
    ),
    retry_seconds: float = typer.Option(5.0, min=0.1, help="Seconds between leader-lock retries while in standby."),
) -> None:
    """Run all scheduled background jobs and the plan worker under a Postgres advisory lock."""
    logging.basicConfig(level=logging.INFO)
    run_kwargs: dict[str, object] = {"retry_seconds": retry_seconds}
    if once:
        run_kwargs["once"] = True
    result = asyncio.run(run_worker(**run_kwargs))
    if once and isinstance(result, dict):
        if result.get("lock_acquired"):
            typer.echo(
                f"StewardIQ worker completed: schedulers={','.join(result.get('schedulers', []))} "
                f"plan_worker=enabled reaped_refine={result.get('reaped_refine', 0)} reaped_desk={result.get('reaped_desk', 0)}"
            )
        else:
            typer.echo("StewardIQ worker: advisory lock held by peer worker; exiting cleanly.")
