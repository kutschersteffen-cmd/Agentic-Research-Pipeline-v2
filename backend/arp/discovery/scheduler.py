from __future__ import annotations

from arp.config import Settings
from arp.discovery.pipeline import create_discovery_run
from arp.job_runtime.jobs import run_as_job
from arp.platform.interval_scheduler import ConfigStore, IntervalScheduler
from arp.schemas.discovery import DiscoveryScheduleConfig
from arp.storage.run_store import RunStore
from arp.universe import load_company_universe


class DiscoveryScheduler(IntervalScheduler):
    """Scheduled discovery run; config in the `schedules` store."""

    config_cls = DiscoveryScheduleConfig
    job_id = "discovery-schedule"

    def __init__(self, settings: Settings, run_store: RunStore, *, config_store: ConfigStore) -> None:
        super().__init__(settings.discovery_state_dir, config_store, settings.schedule_poll_seconds)
        self.settings = settings
        self.run_store = run_store

    def _default_config(self) -> DiscoveryScheduleConfig:
        s = self.settings
        return DiscoveryScheduleConfig(
            enabled=s.discovery_schedule_enabled,
            interval_hours=s.discovery_schedule_interval_hours,
            universe_path=str(s.discovery_schedule_universe_path) if s.discovery_schedule_universe_path else None,
        )

    def _ready(self, config: DiscoveryScheduleConfig) -> bool:
        return config.enabled and bool(config.universe_path)

    async def _run(self, config: DiscoveryScheduleConfig) -> None:
        run_id = create_discovery_run(
            load_company_universe(config.universe_path), config.doc_types or None, "schedule", self.run_store)
        config.last_run_id = run_id
        await run_as_job(self.run_store, run_id, self.settings)
