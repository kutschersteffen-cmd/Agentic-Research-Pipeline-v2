"""CLI entrypoint for the dedicated background worker process."""

from __future__ import annotations

import asyncio
import logging

import typer

from arp.worker.main import run_worker

worker_app = typer.Typer(help="Dedicated background worker for jobs, schedulers and the plan worker.")


@worker_app.command("run")
def worker_run(
    retry_seconds: float = typer.Option(5.0, min=0.1, help="Seconds between leader-lock retries while in standby."),
    jobs_only: bool = typer.Option(False, "--jobs-only", help="Only run queued jobs: no leader lock, schedulers or plan worker."),
) -> None:
    """Run queued jobs, and (as the leader, under a Postgres advisory lock) all scheduled background jobs and the plan worker."""
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker(retry_seconds=retry_seconds, jobs_only=jobs_only))
