"""Theme drivers: a regulation, policy, technology step or market change, and its reviewed links to theme graph nodes
or backbone codes (spec theme-drivers, slice 1).

A driver is not reviewed; its links are, by a second person with role `approver` (four eyes). Links are a mapping layer,
not part of a graph version, so they work on a ratified taxonomy version too. Errors are the theme graph's, so the API
answers them the same way.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from arp.core.auth import is_author
from arp.db.models import BackboneCode
from arp.db.postgres_models import DriverLinkModel, DriverModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import Conflict, Invalid, NotFound, ThemeGraphError, load_taxonomy, require_graph
from arp.domains.rd_lab.theme_graph_review import _check_transition
from arp.schemas.common import new_id
from arp.storage.taxonomy_store import TaxonomyStore

KINDS = ("regulation", "policy", "technology", "market")
STAGES = ("proposed", "adopted", "in_effect", "ended")
DIRECTIONS = ("positive", "negative")
MECHANISMS = ("demand", "cost", "supply", "ban", "subsidy", "competition")
BANDS = ("weak", "medium", "strong")
LINK_SCHEMES = ("NACE2.1", "CPA2.1", "HS2022", "CN2026")
NODE_KINDS = ("BusinessActivity", "ProductTechnology", "InputMaterial", "Application")
_KEY = re.compile(r"[a-z0-9_]{1,60}")
_EVIDENCE_KEYS = ("url", "quote", "location")

# Decision 11: the 249 officially assigned ISO 3166-1 alpha-2 codes, plus `EU` and `global`.
_ISO_3166 = """
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP
KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT
MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ
UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
"""
JURISDICTIONS = frozenset(_ISO_3166.split()) | {"EU", "global"}

_GIVE_TARGET = "give taxonomy_id, version and node_id for a node, or scheme and code for a code"


class DriverIn(BaseModel):
    """`POST /api/drivers` body. Enumerated fields are plain strings so a bad value gets the spec's own message."""

    model_config = ConfigDict(extra="forbid")

    key: str
    kind: str
    title: str
    summary: str = ""
    jurisdiction: str
    stage: str
    stage_date: date | None = None
    source: dict[str, Any]
    keywords: list[str] = []


class DriverPatch(BaseModel):
    """`PATCH /api/drivers/{id}` body: only the fields sent change (`stage_date: null` clears it)."""

    model_config = ConfigDict(extra="forbid")

    kind: str | None = None
    title: str | None = None
    summary: str | None = None
    jurisdiction: str | None = None
    stage: str | None = None
    stage_date: date | None = None
    source: dict[str, Any] | None = None
    keywords: list[str] | None = None


class DriverLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: str
    taxonomy_id: str | None = None
    version: int | None = None
    node_id: str | None = None
    scheme: str | None = None
    code: str | None = None
    direction: str
    mechanism: str
    band: str
    rationale: str
    evidence: dict[str, Any]


class DriverLinkReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link_id: str
    decision: Literal["approve", "reject"]
    reason: str = ""


class TrendPoint(BaseModel):
    period: str
    mention_count: int
    share: float


class DriverTrend(BaseModel):
    flag: str
    share: float
    history: list[TrendPoint]


class Driver(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    driver_id: str
    kind: str
    title: str
    summary: str
    jurisdiction: str
    stage: str
    stage_date: date | None
    source: dict[str, Any]
    keywords: list[str]
    links_approved: int = 0
    links_proposed: int = 0
    trend: DriverTrend | None = None  # set by the API from the stored tracking weeks (slice 4)
    created_by: str
    created_at: datetime
    updated_by: str | None
    updated_at: datetime | None


class DriverLink(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    link_id: str
    target: str
    taxonomy_id: str | None
    taxonomy_version: int | None
    node_id: str | None
    node_name: str | None = None  # from the graph; None for a code link
    node_kind: str | None = None
    scheme: str | None
    code: str | None
    code_label: str | None = None  # from `backbone_codes`; None for a node link or when the code left the backbone
    direction: str
    mechanism: str
    band: str
    rationale: str
    evidence: dict[str, Any]
    status: str
    proposed_by: str
    proposed_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_reason: str | None


class DriverDetail(Driver):
    links: list[DriverLink]


class DriverImportResult(NamedTuple):
    lines: list[str]  # stdout, in order
    failure: str | None  # `<file>: <detail>` of the file that stopped the import, None when all files ran


class TrackedDriver(NamedTuple):
    driver_id: str
    keywords: list[str]


def _check_enum(field: str, value: str, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        raise Invalid(f"unknown {field} {value}")


def _clean_source(source: dict[str, Any], message: str) -> dict[str, Any]:
    """The source or evidence object cut to `url`, `quote` and `location`, so an extra key is dropped, not stored.
    Refuses it with `message` when one of the three is blank or the url is not `https://`."""
    clean = {k: source.get(k) for k in _EVIDENCE_KEYS}
    if not all(isinstance(v, str) and v.strip() for v in clean.values()) or not clean["url"].startswith("https://"):
        raise Invalid(message)
    return clean


def _check_fields(*, stage: str | None, jurisdiction: str | None, title: str | None, source: dict[str, Any] | None) -> dict[str, Any] | None:
    """The checks `POST` and `PATCH` share, in the spec's order (kind is checked by the caller); returns the cleaned source."""
    if stage is not None:
        _check_enum("stage", stage, STAGES)
    if jurisdiction is not None and jurisdiction not in JURISDICTIONS:
        raise Invalid(f"unknown jurisdiction {jurisdiction}")
    if title is not None and not 1 <= len(title.strip()) <= 200:
        raise Invalid("title must be 1 to 200 characters")
    return None if source is None else _clean_source(source, "source needs url, quote and location")


def _counts(session: Session, ids: list[str]) -> dict[str, tuple[int, int]]:
    link = DriverLinkModel
    rows = session.execute(select(
        link.driver_id, func.count().filter(link.status == "approved"), func.count().filter(link.status == "proposed")
    ).where(link.driver_id.in_(ids)).group_by(link.driver_id))
    return {d: (a, p) for d, a, p in rows}


def _record(row: DriverModel, counts: tuple[int, int]) -> Driver:
    return Driver.model_validate(row).model_copy(update={"links_approved": counts[0], "links_proposed": counts[1]})


def _link_record(session: Session, row: DriverLinkModel) -> DriverLink:
    out = DriverLink.model_validate(row)
    if row.target == "node":
        node = session.get(ThemeGraphNodeModel, (row.taxonomy_id, row.taxonomy_version, row.node_id))
        if node is not None:
            out.node_name, out.node_kind = node.name, node.kind
    else:
        out.code_label = session.scalar(select(BackboneCode.label).where(
            BackboneCode.scheme == row.scheme, BackboneCode.code == row.code))
    return out


def _driver(session: Session, driver_id: str) -> DriverModel:
    row = session.get(DriverModel, driver_id)
    if row is None:
        raise NotFound("unknown driver")
    return row


def list_drivers(kind: str | None = None, stage: str | None = None, jurisdiction: str | None = None) -> list[Driver]:
    """Drivers sorted by title (case-insensitive), then id; the filters are exact matches."""
    query = select(DriverModel).order_by(func.lower(DriverModel.title), DriverModel.driver_id)
    for column, value in ((DriverModel.kind, kind), (DriverModel.stage, stage), (DriverModel.jurisdiction, jurisdiction)):
        if value:
            query = query.where(column == value)
    with transaction() as session:
        rows = list(session.scalars(query))
        counts = _counts(session, [r.driver_id for r in rows])
        return [_record(r, counts.get(r.driver_id, (0, 0))) for r in rows]


def tracked_drivers(dsn: str | None = None) -> list[TrackedDriver]:
    """The drivers theme tracking counts: those with search words and at least one approved link, by driver id."""
    approved = select(DriverLinkModel.driver_id).where(DriverLinkModel.status == "approved")
    query = select(DriverModel.driver_id, DriverModel.keywords).where(
        DriverModel.driver_id.in_(approved), func.jsonb_array_length(DriverModel.keywords) > 0
    ).order_by(DriverModel.driver_id)
    with transaction(dsn) as session:
        return [TrackedDriver(driver_id, list(keywords)) for driver_id, keywords in session.execute(query)]


def get_driver(driver_id: str) -> DriverDetail:
    """The record plus every link, approved first, then proposed, then rejected."""
    link = DriverLinkModel
    order = case((link.status == "approved", 0), (link.status == "proposed", 1), else_=2)
    with transaction() as session:
        row = _driver(session, driver_id)
        links = [_link_record(session, r) for r in session.scalars(
            select(link).where(link.driver_id == driver_id).order_by(order, link.link_id))]
        counts = (sum(x.status == "approved" for x in links), sum(x.status == "proposed" for x in links))
        return DriverDetail(**_record(row, counts).model_dump(), links=links)


def create_driver(body: DriverIn, creator: str) -> Driver:
    """Checks, in this order: key, kind, stage, jurisdiction, title, source, an existing id."""
    if not _KEY.fullmatch(body.key):
        raise Invalid("bad key")
    _check_enum("kind", body.kind, KINDS)
    source = _check_fields(stage=body.stage, jurisdiction=body.jurisdiction, title=body.title, source=body.source)
    driver_id = f"drv_{body.key}"
    with transaction() as session:
        if session.get(DriverModel, driver_id) is not None:
            raise Conflict("driver exists")
        row = DriverModel(
            driver_id=driver_id, kind=body.kind, title=body.title.strip(), summary=body.summary,
            jurisdiction=body.jurisdiction, stage=body.stage, stage_date=body.stage_date, source=source,
            keywords=body.keywords, created_by=creator, created_at=datetime.now(UTC))
        session.add(row)
        try:
            session.flush()
        except IntegrityError as e:  # the same key created a moment after our check
            raise Conflict("driver exists") from e
        return _record(row, (0, 0))


def update_driver(driver_id: str, body: DriverPatch, editor: str) -> Driver:
    """The fields sent replace the stored ones; `kind` cannot change."""
    sent = body.model_fields_set
    with transaction() as session:
        row = _driver(session, driver_id)
        if "kind" in sent:
            raise Invalid("kind cannot change")
        source = _check_fields(stage=body.stage, jurisdiction=body.jurisdiction, title=body.title, source=body.source)
        for field in sent - {"kind"}:
            value = source if field == "source" else getattr(body, field)
            if value is None and field != "stage_date":
                raise Invalid(f"{field} cannot be null")
            setattr(row, field, value.strip() if field == "title" else value)
        row.updated_by, row.updated_at = editor, datetime.now(UTC)
        session.flush()
        return _record(row, _counts(session, [driver_id]).get(driver_id, (0, 0)))


def _check_target(body: DriverLinkIn) -> None:
    node_given = (body.taxonomy_id, body.version, body.node_id)
    code_given = (body.scheme, body.code)
    if body.target == "node" and all(x is not None for x in node_given) and all(x is None for x in code_given):
        return
    if body.target == "code" and all(x is not None for x in code_given) and all(x is None for x in node_given):
        return
    raise Invalid(_GIVE_TARGET)


def _check_node_target(session: Session, store: TaxonomyStore, body: DriverLinkIn) -> None:
    taxonomy = load_taxonomy(store, str(body.taxonomy_id), int(body.version or 0))
    require_graph(session, taxonomy)
    node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, body.node_id))
    if node is None or node.status == "rejected":
        raise NotFound("unknown node")
    if node.kind not in NODE_KINDS:
        raise Invalid(f"drivers attach to activities, products, materials and applications, not {node.kind} nodes")


def _check_code_target(session: Session, body: DriverLinkIn) -> None:
    if body.scheme not in LINK_SCHEMES:
        raise Invalid(f"{body.scheme} codes cannot be linked")
    if session.scalar(select(BackboneCode.code).where(BackboneCode.scheme == body.scheme, BackboneCode.code == body.code)) is None:
        raise Invalid(f"unknown code {body.scheme} {body.code}")


def _live_link(session: Session, driver_id: str, body: DriverLinkIn) -> str | None:
    link = DriverLinkModel
    where = ((link.taxonomy_id == body.taxonomy_id, link.taxonomy_version == body.version, link.node_id == body.node_id)
             if body.target == "node" else (link.scheme == body.scheme, link.code == body.code))
    return session.scalar(select(link.link_id).where(
        link.driver_id == driver_id, link.target == body.target, link.direction == body.direction,
        link.status != "rejected", *where))


def propose_driver_link(store: TaxonomyStore, driver_id: str, body: DriverLinkIn, proposer: str) -> DriverLink:
    """Checks, in this order: driver, target shape, the target itself, direction, mechanism, band, rationale, evidence,
    an existing live link."""
    with transaction() as session:
        _driver(session, driver_id)
        _check_target(body)
        if body.target == "node":
            _check_node_target(session, store, body)
        else:
            _check_code_target(session, body)
        _check_enum("direction", body.direction, DIRECTIONS)
        _check_enum("mechanism", body.mechanism, MECHANISMS)
        _check_enum("band", body.band, BANDS)
        if not body.rationale.strip():
            raise Invalid("a link needs a rationale")
        evidence = _clean_source(body.evidence, "evidence needs url, quote and location")
        by_node = body.target == "node"
        row = DriverLinkModel(
            link_id=new_id("drl"), driver_id=driver_id, target=body.target,
            taxonomy_id=body.taxonomy_id if by_node else None, taxonomy_version=body.version if by_node else None,
            node_id=body.node_id if by_node else None, scheme=None if by_node else body.scheme,
            code=None if by_node else body.code, direction=body.direction, mechanism=body.mechanism, band=body.band,
            rationale=body.rationale, evidence=evidence, status="proposed", proposed_by=proposer,
            proposed_at=datetime.now(UTC))
        if _live_link(session, driver_id, body):
            raise Conflict("link exists")
        session.add(row)
        try:
            session.flush()
        except IntegrityError as e:  # the same link proposed a moment after our check
            raise Conflict("link exists") from e
        return _link_record(session, row)


def review_driver_link(body: DriverLinkReviewIn, reviewer: str, approves_own: bool = False) -> DriverLink:
    """Approve or reject one link; `reviewer` is the authenticated approver, checked by the router."""
    with transaction() as session:
        row = session.get(DriverLinkModel, body.link_id, with_for_update=True)
        if row is None:
            raise NotFound("unknown link")
        own = is_author(reviewer, [row.proposed_by])
        if own and not approves_own:
            raise Conflict("a proposer cannot review their own link")
        _check_transition(row.status, body.decision)
        if body.decision == "reject" and not body.reason.strip():
            raise Invalid("reject needs a reason")
        row.status, row.reviewed_by, row.reviewed_at, row.review_reason, row.self_approved = (
            "approved" if body.decision == "approve" else "rejected", reviewer, datetime.now(UTC), body.reason, own and body.decision == "approve")
        session.flush()
        return _link_record(session, row)


def _detail(error: ThemeGraphError | ValidationError) -> str:
    """The message of a refused driver or link: the check's own, or the first field a body is missing or has wrong."""
    if isinstance(error, ThemeGraphError):
        return str(error)
    first = error.errors()[0]
    where = ".".join(str(p) for p in first["loc"]) or "link"
    return f"{where}: {first['msg']}"


def _read_driver_file(path: Path) -> tuple[DriverIn, list[dict[str, Any]]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise Invalid("not valid JSON") from e
    if not isinstance(data, dict):
        raise Invalid("a driver file holds one JSON object")
    links = data.pop("links", [])
    if not isinstance(links, list):
        raise Invalid("links must be a list")
    try:
        return DriverIn.model_validate(data), links
    except ValidationError as e:
        raise Invalid(_detail(e)) from e


def import_drivers(store: TaxonomyStore, folder: Path, by: str) -> DriverImportResult:
    """Every `*.json` file of the folder in name order: create the driver (an existing one is left as it is) and propose
    its links as `by`. A link that fails a check is skipped; a file that fails as a driver stops the import."""
    lines: list[str] = []
    skipped: list[str] = []
    created = present = proposed = skips = 0
    for path in sorted(folder.glob("*.json")):
        try:
            body, links = _read_driver_file(path)
            try:
                create_driver(body, by)
                state, created = "created", created + 1
            except Conflict:
                state, present = "already present", present + 1
        except ThemeGraphError as e:
            return DriverImportResult(lines, f"{path.name}: {e}")
        file_proposed = file_skipped = 0
        for i, link in enumerate(links, start=1):
            try:
                propose_driver_link(store, f"drv_{body.key}", DriverLinkIn.model_validate(link), by)
                file_proposed += 1
            except (ThemeGraphError, ValidationError) as e:
                file_skipped += 1
                skipped.append(f"skipped: {path.name} link {i}: {_detail(e)}")
        proposed, skips = proposed + file_proposed, skips + file_skipped
        lines.append(f"{path.name}: drv_{body.key} {state}, {file_proposed} links proposed, {file_skipped} skipped")
    lines.append(f"imported {created} drivers ({present} already present), {proposed} links proposed, {skips} skipped")
    return DriverImportResult(lines + skipped, None)
