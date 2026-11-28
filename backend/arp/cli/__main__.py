"""Allow `python -m arp.cli ...` invocation (used by standalone worker & CLI subprocesses)."""

from __future__ import annotations

import signal
import sys

# If launched as `python -m arp.cli worker run`, install early SIGTERM/SIGINT handling
# BEFORE heavy Typer/SQLAlchemy imports so graceful shutdown always exits 0.
if len(sys.argv) >= 2 and sys.argv[1] == "worker":
    def _early_worker_sigterm(_signum: int, _frame: object) -> None:
        sys.exit(0)

    signal.signal(signal.SIGTERM, _early_worker_sigterm)
    signal.signal(signal.SIGINT, _early_worker_sigterm)

from arp.cli import app  # noqa: E402

if __name__ == "__main__":
    app()
