"""`MetricSource` over Postgres: fields, field definitions, provider metric codes, presets and overlays
(spec agent-semantic-layer-ontology, Phase 1.3 layers 2 and 3)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from functools import lru_cache
from typing import Any

from sqlalchemy import Row, select

from arp.db import models as m
from arp.db.session import transaction
from arp.domains.argus.public import PRESETS
from arp.platform.semantic.metrics import MetricDef, MetricOverlay, MetricRelation, default_policy


def _relations(definition: dict) -> list[MetricRelation]:
    cc = definition.get("check_config") or {}
    rels = [MetricRelation(kind="part_of", target=cc["part_of"])] if cc.get("part_of") else []
    for kind in ("sum_of", "le_of", "ratio_of"):
        rels += [MetricRelation(kind=kind, target=t) for t in cc.get(kind) or []]
    rels += [MetricRelation(kind="xbrl_equivalent", target=t) for t in definition.get("xbrl_tags") or []]
    return rels


def metric_from_definition(
    field_id: str, name: str, data_type: str, unit: str | None, definition: dict, *,
    source_kind: str, provider_codes: Iterable[str] = (), retired: bool = False,
) -> MetricDef:
    """One live field as a metric, its policy inferred from the data type and its CheckConfig."""
    ratio = (definition.get("check_config") or {}).get("ratio_of") or []
    policy = default_policy(data_type, has_ratio=len(ratio) == 2)
    is_ratio = policy == "ratio_of_sums"
    return MetricDef(
        field_id=field_id, name=name, description=definition.get("description") or "", unit=unit, canonical_unit=unit,
        aggregation_policy=policy, numerator_field_id=ratio[0] if is_ratio else None,
        denominator_field_id=ratio[1] if is_ratio else None, xbrl_tags=list(definition.get("xbrl_tags") or []),
        relations=_relations(definition), source_kind=source_kind, provider_codes=sorted(provider_codes),
        retired=retired, object_type=definition.get("object_type"),
    )


@lru_cache(maxsize=1)
def _preset_metrics() -> tuple[MetricDef, ...]:
    """Every field of the shipped presets once, the first preset's definition; they change only with the code."""
    fields: dict[str, Any] = {}
    for build in PRESETS.values():
        for fd in build().fields:
            fields.setdefault(fd.field_id, fd)
    return tuple(metric_from_definition(fd.field_id, fd.name, fd.data_type.value, fd.unit, fd.model_dump(mode="json"), source_kind="preset")
                 for fd in fields.values())


class PostgresMetricSource:
    """Reads on every call (no cache in v1). Extracted fields use their newest released definition; provider fields,
    which are never released, their newest definition. Preset fields not yet installed are listed as `preset`."""

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    def list_metrics(self, *, include_retired: bool = False) -> list[MetricDef]:
        with transaction(self.dsn) as s:
            f, d = m.Field, m.FieldDefinition
            rows = s.execute(  # table columns, not ORM objects: over 1,000 fields on every question
                select(f.field_id, f.kind, f.retired_at, d.name, d.data_type, d.unit, d.definition, d.released_at)
                .join(m.FieldDefinition, m.FieldDefinition.field_id == m.Field.field_id)
                .order_by(m.Field.field_id, m.FieldDefinition.version)
            ).all()
            codes: dict[str, list[str]] = defaultdict(list)
            for c in s.scalars(select(m.ProviderMetricCode)):
                codes[c.field_id].append(c.provider_code)
            newest: dict[str, Row] = {}
            for r in rows:  # ascending version: the last eligible one wins
                if r.released_at is not None or r.kind == m.FieldKind.PROVIDER:
                    newest[r.field_id] = r
            metrics = [
                metric_from_definition(
                    r.field_id, r.name, r.data_type, r.unit, r.definition or {}, source_kind=str(r.kind.value),
                    provider_codes=codes.get(r.field_id, ()), retired=r.retired_at is not None,
                )
                for r in newest.values()
                if include_retired or r.retired_at is None
            ]
            known = set(newest)  # emitted or retired; a saved but unreleased field is still listed as preset
        return metrics + [p for p in _preset_metrics() if p.field_id not in known]

    def overlays(self) -> list[MetricOverlay]:
        with transaction(self.dsn) as s:
            return [
                MetricOverlay(
                    field_id=o.field_id, aggregation_policy=o.aggregation_policy, numerator_field_id=o.numerator_field_id,
                    denominator_field_id=o.denominator_field_id, synonyms=list(o.synonyms or []), domain=o.domain,
                    description_override=o.description_override,
                )
                for o in s.scalars(select(m.SemanticMetricOverlay).order_by(m.SemanticMetricOverlay.field_id))
            ]
