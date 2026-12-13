"""JSONB-safe normalization and resume bookkeeping for `arp.db.runs` and `arp.db.observations`."""

from __future__ import annotations

import math
from collections.abc import Iterable


def _jsonb_safe(value):
    """What Postgres jsonb can store: NaN/±Infinity become None and NUL is stripped from strings
    (keys too). The file store wrote both; jsonb refuses them, which would fail a whole batch."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {_jsonb_safe(k): _jsonb_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonb_safe(v) for v in value]
    return value


def done_keys_from_rows(result_rows: Iterable[dict], error_rows: Iterable[dict] = ()) -> set[str]:
    """Keys of items not to run again: every result row's `_key`, plus every
    error row a worker stopped for review (`review` set) -- a person decides
    those, so a resume must not redo them."""
    done = {row["_key"] for row in result_rows if row.get("_key")}
    done.update(row["key"] for row in error_rows if row.get("review") and row.get("key"))
    return done
