"""Compatibility shim: canonical StewardIQ schema DDL & migrations live in ``arp.db.stewardship_schema``."""

from __future__ import annotations

from arp.db.stewardship_schema import *  # noqa: F403
from arp.db.stewardship_schema import __all__ as __all__
