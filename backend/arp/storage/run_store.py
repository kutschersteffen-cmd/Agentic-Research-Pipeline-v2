from __future__ import annotations

from arp.db.run_files import done_keys_from_rows  # noqa: F401


def __getattr__(name: str):
    # `RunStore` is the Postgres store now, re-exported from here for the many modules and tests that still import
    # this path. The lazy import is not needed for a cycle (arp.db.runs no longer imports this module); it is a shim to retire.
    if name == "RunStore":
        from arp.db.runs import RunStore

        return RunStore
    raise AttributeError(name)
