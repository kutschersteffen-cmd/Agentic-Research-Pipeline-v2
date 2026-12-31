"""The rules of the ontology. A rule is data: slice 3 writes the same rules as SHACL shapes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from arp.platform.semantic.ontology import EntityKind


@dataclass(frozen=True)
class Rule:
    """`needs`: at least one of these attributes of the kind or relations from it must be there.
    `not_matching`: (attribute, regular expression, case ignored); a missing value never breaks it.
    A rule with `kind` None and neither is `link_ends_exist`: both ends of every stored relation exist."""

    id: str
    level: Literal["violation", "warning"]
    kind: EntityKind | None
    message: str
    needs: tuple[str, ...] = ()
    not_matching: tuple[str, str] | None = None


RULES: tuple[Rule, ...] = (
    Rule("fact_has_source", "violation", EntityKind.FACT, "A fact names a document or a data source.",
         needs=("CITES", "source_id", "undecided")),  # a theme verdict "uncertain" decided nothing it could cite
    Rule("fact_unit_plain", "violation", EntityKind.FACT, 'A unit is written without "in".',
         not_matching=("unit", r"^in\s")),
    Rule("field_has_definition", "violation", EntityKind.FIELD, "A field has a definition.", needs=("name",)),
    Rule("link_ends_exist", "violation", None, "Both ends of a relation exist."),
    Rule("company_has_official_id", "warning", EntityKind.COMPANY, "A company has an LEI, ISIN, CIK or ticker.",
         needs=("official_id",)),
    Rule("company_has_sector", "warning", EntityKind.COMPANY, "A company has a sector.", needs=("IN_SECTOR", "sector")),
)
