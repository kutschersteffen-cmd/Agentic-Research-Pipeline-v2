"""Declarative Topic Pack loader, registry, synonyms, and tool schema generator."""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from arp.domains.transition.engine.models import TopicPack

DEFAULT_PACKS_DIR = Path(__file__).resolve().parent.parent / "packs"

_THEME_TO_PACK: dict[str, str] = {
    "climate_transition": "climate_transition",
    "nature_tnfd": "nature_biodiversity",
    "nature_biodiversity": "nature_biodiversity",
    "critical_minerals": "critical_minerals",
    "custom": "climate_transition",
}


def load_topic_pack(path: str | Path) -> TopicPack:
    """Load and strictly validate a TopicPack YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Topic pack {path} must be a YAML mapping")
    return TopicPack.model_validate(raw)


class TopicPackRegistry:
    """Registry of loaded TopicPacks keyed by `topic_id`."""

    def __init__(self, packs: Iterable[TopicPack] = ()):
        self._packs: dict[str, TopicPack] = {}
        for pack in packs:
            self.register(pack)

    def register(self, pack: TopicPack) -> None:
        self._packs[pack.topic_id] = pack

    def get(self, topic_id: str) -> TopicPack:
        if topic_id not in self._packs:
            available = ", ".join(sorted(self._packs))
            raise KeyError(f"Unknown topic_id '{topic_id}'. Available packs: {available}")
        return self._packs[topic_id]

    def list_packs(self) -> list[TopicPack]:
        return [self._packs[k] for k in sorted(self._packs)]


@lru_cache(maxsize=4)
def load_default_registry(packs_dir: Path = DEFAULT_PACKS_DIR) -> TopicPackRegistry:
    """Discover and load all `*.yaml` topic packs in `packs_dir`."""
    packs = [load_topic_pack(p) for p in sorted(packs_dir.glob("*.yaml"))]
    return TopicPackRegistry(packs)


def pack_for_theme(theme: str) -> TopicPack:
    """Resolve a Transition Intel project theme (or topic_id) to its bundled TopicPack."""
    topic_id = _THEME_TO_PACK.get(theme, "climate_transition")
    return load_default_registry().get(topic_id)


def extract_pack_synonyms(pack: TopicPack) -> dict[str, list[str]]:
    """Build a merged synonym map from explicit `pack.synonyms` and `semantic_registry` entries."""
    out: dict[str, list[str]] = {k: list(v) for k, v in pack.synonyms.items()}
    for metric in pack.semantic_registry.values():
        if metric.common_synonyms:
            existing = out.setdefault(metric.canonical_name, [])
            for syn in metric.common_synonyms:
                if syn not in existing:
                    existing.append(syn)
    return out


def build_tool_schemas(pack: TopicPack) -> list[dict[str, Any]]:
    """Generate strict JSON tool schemas dynamically for any TopicPack."""
    metric_keys = sorted(pack.semantic_registry.keys())
    return [
        {
            "name": "get_metric_definition",
            "description": (
                f"Fetch canonical definition, exclusions, synonyms, and framework mappings "
                f"for topic '{pack.topic_id}'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "metric_key": {"type": "string", "enum": metric_keys},
                },
                "required": ["metric_key"],
            },
        },
        {
            "name": "search_document_chunks",
            "description": "Search layout-parsed document chunks (tables + prose) with exact page numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "string"},
                    "query": {"type": "string"},
                    "section_hint": {"type": "string"},
                    "top_k": {"type": "integer", "default": 5, "minimum": 1, "maximum": 15},
                },
                "required": ["document_id", "query"],
            },
        },
        {
            "name": "validate_and_submit_plan",
            "description": "Validate extracted AssessmentPlan JSON against strict Pydantic schema.",
            "parameters": {
                "type": "object",
                "properties": {"plan_payload": {"type": "object"}},
                "required": ["plan_payload"],
            },
        },
        {
            "name": "flag_for_human_review",
            "description": "Escalate ambiguous, contradictory, or low-confidence disclosures to an analyst.",
            "parameters": {
                "type": "object",
                "properties": {
                    "field_path": {"type": "string"},
                    "reason": {"type": "string"},
                    "verbatim_quote": {"type": "string"},
                    "page_number": {"type": "integer"},
                },
                "required": ["field_path", "reason", "verbatim_quote", "page_number"],
            },
        },
    ]
