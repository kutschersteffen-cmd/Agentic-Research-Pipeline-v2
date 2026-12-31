"""The rules of the ontology. A rule is data: slice 3 writes the same rules as SHACL shapes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from arp.platform.semantic.ontology import EntityKind


@dataclass(frozen=True)
class Rule:
    """`needs`: at least one of these attributes of the kind or relations from it must be there.
    `not_matching`: (attribute, regular expression, case ignored); a missing value never breaks it.
    `skip`: attributes of the kind; a row that has one of them is not checked and not counted.
    A rule with `kind` None and neither is `link_ends_exist`: both ends of every stored relation exist.
    `title`, `counted` and `why` are the texts of the Data Checks page."""

    id: str
    level: Literal["violation", "warning"]
    kind: EntityKind | None
    message: str
    needs: tuple[str, ...] = ()
    not_matching: tuple[str, str] | None = None
    skip: tuple[str, ...] = ()
    title: str = ""
    counted: str = ""
    why: str = ""


RULES: tuple[Rule, ...] = (
    Rule("fact_has_source", "violation", EntityKind.FACT, "A fact names a document or a data source.",
         # a theme verdict "uncertain" decided nothing it could cite; a person's decision is a source
         needs=("CITES", "source_id", "undecided", "decided"), skip=("valid_to",),
         title="Every value names its source", counted="values",
         why="A value without a document or a data source cannot be checked by anyone. A theme verdict that is still "
             "uncertain needs none: nothing was decided. A value a person approved or corrected needs none either: "
             "ARP knows who decided."),
    Rule("fact_unit_plain", "violation", EntityKind.FACT, 'A unit is written without "in".',
         not_matching=("unit", r"^in\s"), skip=("valid_to",),
         title="Every unit is written plainly", counted="values",
         why="A unit such as “in €m” was copied from a table heading and not read. ARP then calculates "
             "with 264.5 euros instead of 264.5 million."),
    Rule("field_has_definition", "violation", EntityKind.FIELD, "A field has a definition.", needs=("name",),
         title="Every field has a definition", counted="fields",
         why="Without a definition nobody can say what a value of this field means."),
    Rule("link_ends_exist", "violation", None, "Both ends of a relation exist.",
         title="Both ends of every link exist", counted="links",
         why="A link to a company, field or document that is not there leads nowhere."),
    Rule("company_has_official_id", "warning", EntityKind.COMPANY, "A company has an LEI, ISIN, CIK or ticker.",
         needs=("official_id",), skip=("merged_into",),
         title="Every company has an official number", counted="companies",
         why="An ISIN, LEI, CIK or ticker says without doubt which company is meant. Without one, holdings and filings "
             "can only be matched by name."),
    Rule("company_has_sector", "warning", EntityKind.COMPANY, "A company has a sector.", needs=("IN_SECTOR", "sector"),
         skip=("merged_into",),
         title="Every company has a sector", counted="companies",
         why="Sector shares in Portfolios leave the company out, and it is compared with no peers."),
)

RULES_BY_ID = {rule.id: rule for rule in RULES}
