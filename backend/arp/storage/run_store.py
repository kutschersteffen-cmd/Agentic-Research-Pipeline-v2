from __future__ import annotations

from arp.db.run_files import done_keys_from_rows  # noqa: F401


def __getattr__(name: str):
    # `RunStore` is the Postgres store now; resolved lazily because arp.db.runs imports this module.
    if name == "RunStore":
        from arp.db.runs import RunStore

        return RunStore
    raise AttributeError(name)
