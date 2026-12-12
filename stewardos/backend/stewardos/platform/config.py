"""Platform configuration (Postgres-first, SQLite fallback for local dev/tests)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STEWARDOS_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./stewardos_dev.db"
    opa_url: str | None = None  # e.g. "http://localhost:8181/v1/data/stewardos"
    policy_version: str = "house-policy-2026.1"
    sec_user_agent: str = "StewardOS-Research/0.1 (contact@stewardos.local)"
    arp_v2_base_url: str | None = None  # Optional HTTP bridge to Agentic-Research-Pipeline-v2


settings = Settings()
