"""Backward-compatible re-export shim for ``arp.stewardship.agents.reporting_agent`` (Feature F16)."""

from __future__ import annotations

from arp.stewardship.agents import reporting_agent as _impl
from arp.stewardship.agents.reporting_agent import *  # noqa: F403

__all__ = [name for name in dir(_impl) if not name.startswith("__")]
