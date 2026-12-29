"""Official codes on theme graph nodes: propose, review, list and seed (spec ontology-context, slice 2).

A link joins one node to one code of the classification backbone (`backbone_codes`) with a match kind. Links are a
mapping layer, not part of the graph version, so they work on a ratified taxonomy version too (Decision 5). A link
is `proposed` by an analyst or by `seed`, and needs a different person with role `approver` to approve it.
Errors are the theme graph's, so the API answers them the same way.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime
from functools import cache
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from arp.core.auth import is_author
from arp.core.nace import nace_revision_rows
from arp.db.models import BackboneCode
from arp.db.postgres_models import ThemeGraphNodeModel, ThemeNodeCodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import Conflict, Invalid, NotFound, in_graph, require_graph
from arp.domains.rd_lab.theme_graph_models import Status
from arp.domains.rd_lab.theme_graph_review import _RESULT_STATUS, _check_transition
from arp.schemas.common import new_id
from arp.schemas.taxonomy import Taxonomy

Match = Literal["exact", "broader", "narrower", "related"]
SEED = "seed"

# Decision 6: the backbone schemes that may attach to a node kind. Theme, SubTheme and Application take none.
_PRODUCT_SCHEMES = ("CPA2.1", "HS2022", "CN2026")
ALLOWED_SCHEMES = {
    "BusinessActivity": ("NACE2.1", "CPA2.1"),
    "ProductTechnology": _PRODUCT_SCHEMES,
    "InputMaterial": _PRODUCT_SCHEMES,
}
# The `industry_codes` schemes a node carries as free text, and the backbone scheme each one stands for.
_SEED_SCHEMES = {"NACE": "NACE2.1", "CPA": "CPA2.1", "HS": "HS2022"}


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    scheme: str
    code: str
    match: Match


class CodeReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code_id: str
    decision: Literal["approve", "reject"]
    reason: str = ""


class NodeCode(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code_id: str
    node_id: str
    scheme: str
    code: str
    label: str | None = None  # from `backbone_codes`; None when the code left the backbone
    match: Match
    status: Status
    source: Literal["seed", "user"]
    proposed_by: str
    proposed_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_reason: str | None


class SeedResult(NamedTuple):
    seeded: int
    already_linked: int
    unknown_code: int
    scheme: int
    node_kind: int
    unknown: list[tuple[str, str, str]]  # (node_id, scheme, code) of every unknown code


def _record(row: ThemeNodeCodeModel, label: str | None) -> NodeCode:
    return NodeCode.model_validate(row).model_copy(update={"label": label})


def _new_link(taxonomy: Taxonomy, key: tuple[str, str, str], match: str, source: str, proposer: str) -> ThemeNodeCodeModel:
    """A `proposed` link for (node_id, scheme, code)."""
    node_id, scheme, code = key
    return ThemeNodeCodeModel(
        code_id=new_id("tgc"), taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=taxonomy.version, node_id=node_id,
        scheme=scheme, code=code, match=match, status="proposed", source=source, proposed_by=proposer,
        proposed_at=datetime.now(UTC))


def _label(session: Session, scheme: str, code: str) -> str | None:
    return session.scalar(select(BackboneCode.label).where(BackboneCode.scheme == scheme, BackboneCode.code == code))


def _linked(session: Session, taxonomy: Taxonomy) -> set[tuple[str, str, str]]:
    """(node_id, scheme, code) of every proposed or approved link of the graph."""
    link = ThemeNodeCodeModel
    rows = session.execute(select(link.node_id, link.scheme, link.code).where(
        in_graph(link, taxonomy), link.status != "rejected"))
    return {tuple(r) for r in rows}


def list_codes(taxonomy: Taxonomy, node_id: str | None = None, status: str | None = None) -> list[NodeCode]:
    """Links sorted by node, scheme and code, with the backbone label of each code."""
    link = ThemeNodeCodeModel
    query = (
        select(link, BackboneCode.label)
        .outerjoin(BackboneCode, (BackboneCode.scheme == link.scheme) & (BackboneCode.code == link.code))
        .where(in_graph(link, taxonomy)).order_by(link.node_id, link.scheme, link.code, link.proposed_at, link.code_id))
    if node_id:
        query = query.where(link.node_id == node_id)
    if status:
        query = query.where(link.status == status)
    with transaction() as session:
        require_graph(session, taxonomy)
        return [_record(row, label) for row, label in session.execute(query)]


def propose_code(taxonomy: Taxonomy, body: CodeIn, proposer: str) -> NodeCode:
    """Checks, in this order: node, scheme for the node's kind, code in the backbone, no live link already."""
    with transaction() as session:
        require_graph(session, taxonomy)
        node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, body.node_id))
        if node is None or node.status == "rejected":
            raise NotFound("unknown node")
        if body.scheme not in ALLOWED_SCHEMES.get(node.kind, ()):
            raise Invalid(f"{body.scheme} codes do not attach to {node.kind} nodes")
        label = _label(session, body.scheme, body.code)
        if label is None:
            raise Invalid(f"unknown code {body.scheme} {body.code}")
        live = session.scalar(select(ThemeNodeCodeModel.code_id).where(
            in_graph(ThemeNodeCodeModel, taxonomy), ThemeNodeCodeModel.node_id == body.node_id,
            ThemeNodeCodeModel.scheme == body.scheme, ThemeNodeCodeModel.code == body.code,
            ThemeNodeCodeModel.status != "rejected"))
        if live:
            raise Conflict("code already linked")
        row = _new_link(taxonomy, (body.node_id, body.scheme, body.code), body.match, "user", proposer)
        session.add(row)
        try:
            session.flush()
        except IntegrityError as e:  # a second proposal of the same link, made after our check
            raise Conflict("code already linked") from e
        return _record(row, label)


def review_code(taxonomy: Taxonomy, body: CodeReviewIn, reviewer: str, approves_own: bool = False) -> NodeCode:
    """Approve or reject one link; `reviewer` is the authenticated approver, checked by the router."""
    with transaction() as session:
        require_graph(session, taxonomy)
        row = session.get(ThemeNodeCodeModel, body.code_id, with_for_update=True)
        if row is None or (row.taxonomy_id, row.taxonomy_version) != (taxonomy.taxonomy_id, taxonomy.version):
            raise NotFound("unknown code link")
        own = is_author(reviewer, [row.proposed_by])
        if own and not approves_own:
            raise Conflict("a proposer cannot review their own code")
        _check_transition(row.status, body.decision)
        if body.decision == "reject" and not body.reason.strip():
            raise Invalid("reject needs a reason")
        row.status, row.reviewed_by, row.reviewed_at, row.review_reason, row.self_approved = (
            _RESULT_STATUS[body.decision], reviewer, datetime.now(UTC), body.reason, own and body.decision == "approve")
        session.flush()
        return _record(row, _label(session, row.scheme, row.code))


def seed_code(scheme: str, code: str) -> str:
    """A node's free-text code as the backbone writes it: no spaces; NACE without its section letter (`C27.11` -> `27.11`);
    a 6-digit HS code with its dot (`850110` -> `8501.10`)."""
    code = code.replace(" ", "")
    if scheme == "HS2022" and re.fullmatch(r"\d{6}", code):
        return f"{code[:4]}.{code[4:]}"
    return code[1:] if scheme == "NACE2.1" and code[:1].isalpha() and code[1:2].isdigit() else code


@cache
def _nace2_to_21() -> dict[str, set[str]]:
    """Eurostat's NACE Rev. 2 -> 2.1 table: each Rev. 2 code and the 2.1 codes it maps to."""
    out: dict[str, set[str]] = defaultdict(set)
    for r in nace_revision_rows():
        out[r["NACE_Rev_2_Code"]].add(r["NACE_Rev_21_Code"])
    return out


def nace21_code(code: str) -> str | None:
    """The NACE 2.1 code for a node's NACE code, None when it has no single one. Taxonomies carry NACE Rev. 2 (mapped
    from ISIC 4) and some numbers changed meaning in 2.1 (Rev. 2 25.30 steam generators is 2.1 25.30 weapons): a Rev. 2
    code keeps its number when 2.1 still has it among its targets, takes its only target otherwise (62.01 -> 62.10),
    and has none when it split into other codes. A code not in the table is taken as written."""
    targets = _nace2_to_21().get(code)
    if not targets or code in targets:
        return code
    return next(iter(targets)) if len(targets) == 1 else None


def seed_codes(taxonomy: Taxonomy) -> SeedResult:
    """Proposes a link for every `industry_codes` entry of a node that the backbone knows and the node's kind allows.

    Each entry counts once, at its first failure, in this order: scheme, node kind, unknown code, already linked.
    """
    node = ThemeGraphNodeModel
    scheme_skips = kind_skips = 0
    wanted: list[tuple[str, str, str]] = []  # (node_id, scheme, code) that passed scheme and node kind
    split: list[tuple[str, str, str]] = []  # NACE Rev. 2 codes with no single 2.1 code: reported as unknown
    with transaction() as session:
        require_graph(session, taxonomy)
        nodes = session.execute(select(node.node_id, node.kind, node.industry_codes).where(
            in_graph(node, taxonomy), node.status != "rejected").order_by(node.node_id))
        for node_id, kind, industry_codes in nodes:
            for entry in industry_codes:
                scheme = _SEED_SCHEMES.get(entry.get("scheme"))
                if scheme is None:
                    scheme_skips += 1
                elif scheme not in ALLOWED_SCHEMES.get(kind, ()):
                    kind_skips += 1
                else:
                    code = seed_code(scheme, str(entry.get("code", "")))
                    code21 = nace21_code(code) if scheme == "NACE2.1" else code
                    if code21 is None:
                        split.append((node_id, scheme, code))
                    else:
                        wanted.append((node_id, scheme, code21))
        known = _known_codes(session, {(scheme, code) for _, scheme, code in wanted})
        linked = _linked(session, taxonomy)
        seeded = already = 0
        unknown = split
        for key in wanted:
            if key[1:] not in known:
                unknown.append(key)
            elif key in linked:
                already += 1
            else:
                linked.add(key)
                seeded += 1
                session.add(_new_link(taxonomy, key, "exact", SEED, SEED))
        try:
            session.flush()
        except IntegrityError as e:  # a proposal made after our check took one of the links
            raise Conflict("a code was linked while seeding; run seed again") from e
    return SeedResult(seeded, already, len(unknown), scheme_skips, kind_skips, unknown)


def _known_codes(session: Session, pairs: set[tuple[str, str]]) -> set[tuple[str, str]]:
    if not pairs:
        return set()
    rows = session.execute(select(BackboneCode.scheme, BackboneCode.code).where(
        tuple_(BackboneCode.scheme, BackboneCode.code).in_(pairs)))
    return {tuple(r) for r in rows}
