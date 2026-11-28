"""Postgres repositories backing StewardIQ stewardship domains (Rule R3)."""

from __future__ import annotations

from arp.stewardship.stores._common import (
    BUILTIN_DISPLAY_NAMES,
    BUILTIN_FIR_THEMES,
    BUILTIN_PROGRAMME_ORDER,
    advisory_lock,
    check_actor_not_model,
    ensure_builtin_programmes,
    policy_scope_for,
    resolve_company_uuid,
    resolve_dsn,
)
from arp.stewardship.stores.notes_store import PostgresNoteStore
from arp.stewardship.stores.overlay_store import PostgresOverlayStore
from arp.stewardship.stores.policies_store import PostgresPolicyStore
from arp.stewardship.stores.programmes_store import (
    PostgresProgrammeStore,
    UnknownProgramme,
    infer_exit_reason_code,
    normalize_source_kind,
    programme_id_from_name,
)
from arp.stewardship.stores.selection_store import PostgresSelectionStore
from arp.stewardship.stores.tiers_store import PostgresPickStore, PostgresTierStore, map_tier
from arp.stewardship.stores.triggers_store import PostgresTriggerStore, trigger_id_for
from arp.stewardship.stores.voice_store import PostgresVoiceStore

__all__ = [
    "BUILTIN_DISPLAY_NAMES",
    "BUILTIN_FIR_THEMES",
    "BUILTIN_PROGRAMME_ORDER",
    "PostgresNoteStore",
    "PostgresOverlayStore",
    "PostgresPickStore",
    "PostgresPolicyStore",
    "PostgresProgrammeStore",
    "PostgresSelectionStore",
    "PostgresTierStore",
    "PostgresTriggerStore",
    "PostgresVoiceStore",
    "UnknownProgramme",
    "advisory_lock",
    "check_actor_not_model",
    "ensure_builtin_programmes",
    "infer_exit_reason_code",
    "map_tier",
    "normalize_source_kind",
    "policy_scope_for",
    "programme_id_from_name",
    "resolve_company_uuid",
    "resolve_dsn",
    "trigger_id_for",
]
