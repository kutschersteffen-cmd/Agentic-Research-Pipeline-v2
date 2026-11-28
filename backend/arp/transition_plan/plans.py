"""Hook for standalone worker orchestration (Feature F32).

Zero imports into ``arp.api`` or ``arp.orchestration`` so ``arp.transition_plan`` stays strictly
acyclic under ``arch_guard.py``. ``arp.worker.main`` checks ``start_plan_worker`` for test/hook
overrides and otherwise delegates to ``arp.api.routers.plans.start_plan_worker``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

start_plan_worker: Callable[..., Any] | None = None

__all__ = ["start_plan_worker"]
