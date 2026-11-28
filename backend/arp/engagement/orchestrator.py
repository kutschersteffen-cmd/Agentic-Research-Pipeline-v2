"""Backward-compatible re-export shim for ``arp.stewardship.agents.orchestrator`` (Feature F16)."""

from __future__ import annotations

from arp.stewardship.agents import orchestrator as _impl
from arp.stewardship.agents.orchestrator import *  # noqa: F403

__all__ = [name for name in dir(_impl) if not name.startswith("__")]
