"""Governance facts read from a proxy statement (spec stewardiq-stewardos, slice 2).

The existing extraction pipeline reads a DEF 14A with the schema built here; `to_facts` turns its values into the
fact keys of `arp.stewardship.voting`, `store_facts` saves them. `arp voting facts` and the SEC lab route both call
`read_document` + `store_facts`; tests replace `read_document` with a stand-in so no model is called."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db.postgres_models import StwCompanyModel, VoteGovernanceFactModel
from arp.db.session import transaction
from arp.domains.argus.public import request_fields
from arp.domains.stewardiq import vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.ingestion.registry import DocumentSourceRegistry
from arp.llm.factory import build_llm_client, build_verifier_llm_client
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition, FieldStatus, ValueState
from arp.stewardship import voting

logger = logging.getLogger(__name__)

MAX_DIRECTORS = 20
ROLES = ("board_chair", "nomination_committee_chair", "compensation_committee_chair", "audit_committee_member")
_PERIOD = "fees_fiscal_period"
_SCHEMA_ID = "sch_proxy_governance_facts"


@dataclass(frozen=True)
class Read:
    """One value the extraction found: the value, the verbatim quote it came from and the page of the quote, if known."""

    value: str | float | bool
    quote: str | None
    page: int | None = None


# (field_id, data_type, unit, what to read). Fee amounts are plain numbers in US dollars, not currency amounts: no FX.
_COMPANY = (
    ("board_independence_pct", FieldDataType.PERCENTAGE, "%", "Share of the board's directors (all nominees, not only the independent ones) the proxy statement calls independent, as a percentage 0-100. Use the stated percentage; if only counts are given, divide independent directors by all directors."),
    ("controlled_company", FieldDataType.BOOLEAN, None, "true when the company states it is a 'controlled company' under stock-exchange rules, false when it says it is not or has no controlling holder."),
    ("audit_committee_independence_pct", FieldDataType.PERCENTAGE, "%", "Share of the audit committee's members the proxy statement calls independent, as a percentage 0-100."),
    ("women_on_board_pct", FieldDataType.PERCENTAGE, "%", "Share of the directors up for election who are women, as a percentage 0-100. Use the stated percentage; else count women among all nominees."),
    ("ceo_pay_peer_percentile", FieldDataType.NUMBER, "percentile", "The CEO's total pay (or target pay) as a percentile of the compensation peer group, 0-100, only when the proxy statement states it."),
    ("prior_say_on_pay_support_pct", FieldDataType.PERCENTAGE, "%", "Percentage of votes cast that supported the say-on-pay proposal at the previous annual meeting."),
    ("auditor_tenure_years", FieldDataType.NUMBER, "years", "How many years the independent auditor has served the company, as stated (for example 'since 1990' in the year of the statement counts as the years between)."),
    ("non_audit_to_audit_fee_ratio", FieldDataType.NUMBER, "ratio", "Fees for all non-audit services divided by audit fees of the latest fiscal year, only when the proxy statement states the ratio or both amounts; otherwise leave empty."),
    ("issuance_without_preemption_pct", FieldDataType.PERCENTAGE, "%", "Share of issued capital the board may issue without pre-emption rights under a proposal on this meeting's agenda, as a percentage 0-100; empty when no such proposal."),
    ("audit_fees", FieldDataType.NUMBER, "USD", "Audit fees billed by the independent auditor for the latest fiscal year in the proxy statement, in US dollars (multiply by 1,000 when the table is in thousands)."),
    ("non_audit_fees", FieldDataType.NUMBER, "USD", "Fees for all other services (audit-related, tax and all other fees together) billed by the independent auditor for the same fiscal year as audit_fees, in US dollars (multiply by 1,000 when the table is in thousands)."),
    (_PERIOD, FieldDataType.STRING, None, "The fiscal year of the audit and non-audit fees, written 'FY' and the four-digit year of the fiscal year's end, for example 'FY2025'."),
)  # fmt: skip
_DIRECTOR = (
    ("name", FieldDataType.STRING, None, "Full name of the director listed number {n} among the nominees for election, in the order the proxy statement lists them."),
    ("independent", FieldDataType.BOOLEAN, None, "true when the proxy statement calls this director independent, false when it says they are not."),
    ("is_executive", FieldDataType.BOOLEAN, None, "true when this director is an executive officer of the company, false otherwise."),
    ("mandates", FieldDataType.NUMBER, "boards", "Number of public-company boards this director sits on, the company's own board included, as stated."),
    ("attendance_pct", FieldDataType.PERCENTAGE, "%", "Share of board and committee meetings this director attended in the last fiscal year, as a percentage 0-100; when the statement says only that each director attended at least (or 75% or more of) their meetings, give 75."),
    ("roles", FieldDataType.STRING, None, f"Comma-separated list of the roles this director holds: {', '.join(ROLES)}. Leave out roles they do not hold; empty when none."),
)  # fmt: skip


def _field(field_id: str, data_type: FieldDataType, unit: str | None, text: str, name: str) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=name, description=text, data_type=data_type, unit=unit, required=False,
        extraction_instructions=f"{text} Read only the company's current proxy statement. Quote the sentence or table row the value comes from; "
        "never estimate or infer a value the statement does not give, leave it empty instead.",
        seed_keywords=[name.lower().replace("_", " ")], status=FieldStatus.RELEASED,
    )  # fmt: skip


def voting_schema() -> DataPointSchema:
    """The company keys, the fee fields and, per director n = 1..20 in proxy order, a name and the five director keys."""
    fields = [_field(i, t, u, text, i) for i, t, u, text in _COMPANY]
    for n in range(1, MAX_DIRECTORS + 1):
        fields += [_field(f"director_{n}_{key}", t, u, text.format(n=n), f"director_{n}_{key}") for key, t, u, text in _DIRECTOR]
    return DataPointSchema(
        schema_id=_SCHEMA_ID, name="Proxy governance facts", fields=fields, created_at="2026-12-13T00:00:00Z",
        description="Governance facts of a DEF 14A that the voting guidelines check (spec stewardiq-stewardos).",
    )  # fmt: skip


# --- Reading and mapping ----------------------------------------------------------------------------------------


async def read_document(text: str, title: str, company_name: str, settings: Settings) -> dict[str, Read]:
    """Run the extraction pipeline over one proxy statement; field_id -> value for every field it found."""
    company = CompanyRef(company_id="proxy_statement", name=company_name)
    document = SourceDocument(
        company_id=company.company_id, doc_type=DocType.PROXY_DEF14A, title=title, full_text=text,
        sha256=hashlib.sha256(text.encode()).hexdigest(), language="en", decimal="point",
    )  # fmt: skip
    schema = voting_schema()
    rows, _ = await request_fields(
        company, schema, [f.field_id for f in schema.fields], documents=[document], registry=DocumentSourceRegistry([]),
        llm=build_llm_client(settings), verifier_llm=build_verifier_llm_client(settings), settings=settings,
    )  # fmt: skip
    found: dict[str, Read] = {}
    for field_id, row in rows.items():
        if row is not None and row.value is not None and row.value_state in (ValueState.FOUND, ValueState.ZERO):
            cite = next((c for c in row.citations if c.quote), None)
            found[field_id] = Read(row.value, cite.quote if cite else None, cite.page if cite else None)
    return found


def _number(value: str | float | bool) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fact(key: str, read: Read, director: str | None, period: str | None) -> dict | None:
    """The fact of one value, None when the value does not fit the key (a bad number, no role of the list)."""
    fact = {"fact_key": key, "director_name": director, "fiscal_period": period, "quote": read.quote, "page": read.page}
    if key in voting.BOOL_FACT_KEYS:
        value = read.value if isinstance(read.value, bool) else str(read.value).strip().lower() in ("true", "yes")
        return {**fact, "value_bool": value}
    if key in voting.TEXT_FACT_KEYS:
        parts = [p.strip() for p in str(read.value).split(",")]
        roles = [r for r in parts if r in ROLES]
        if roles or parts == [""] or parts == ["none"]:  # "none" is a known fact: this director holds no role
            return {**fact, "value_text": ",".join(roles)}
        return None
    number = _number(read.value)
    return None if number is None else {**fact, "value_num": number}


def _period(read: Read | None) -> str | None:
    """`FY<yyyy>` from the year in the value of `fees_fiscal_period`, None when it names no year."""
    year = re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", str(read.value)) if read else None
    return f"FY{year.group()}" if year else None


def to_facts(read: dict[str, Read]) -> list[dict]:
    """Facts from the field values. `director_<n>_<key>` becomes `<key>` of the director named by `director_<n>_name`
    (no name: dropped); a fee needs the value of `fees_fiscal_period` (none: dropped)."""
    facts = []
    period = _period(read.get(_PERIOD))
    for key in voting.COMPANY_FACT_KEYS + voting.FEE_FACT_KEYS:
        is_fee = key in voting.FEE_FACT_KEYS
        if key in read and (not is_fee or period) and (fact := _fact(key, read[key], None, period if is_fee else None)):
            facts.append(fact)
    for n in range(1, MAX_DIRECTORS + 1):
        name = read.get(f"director_{n}_name")
        if name is None or not str(name.value).strip():
            continue
        for key in voting.DIRECTOR_FACT_KEYS:
            if (item := read.get(f"director_{n}_{key}")) and (fact := _fact(key, item, str(name.value).strip(), None)):
                facts.append(fact)
    return facts


def store_facts(s: Session, meeting_id: str, document_id: str, read: dict[str, Read], created_by: str) -> dict[str, int]:
    """Save the facts of one reading as `extraction` facts of the meeting. The id comes from the content, so reading the
    same document again leaves one row per fact; `facts_stored` counts the facts the reading leaves stored."""
    stored = grounded = 0
    for fact in to_facts(read):
        fact_id = vote_store.fact_id(meeting_id, fact)
        row = s.get(VoteGovernanceFactModel, fact_id)
        if row is None:
            vote_store.new_fact(s, meeting_id, {**fact, "document_id": document_id, "fact_id": fact_id}, "extraction", created_by)
            s.flush()
            row = s.get(VoteGovernanceFactModel, fact_id)
        stored += 1
        grounded += bool(row.grounded)
    return {"facts_stored": stored, "grounded": grounded}


async def read_and_store(dsn: str, settings: Settings, meeting_id: str, document_id: str, created_by: str) -> dict[str, int]:
    """Read the stored proxy statement `document_id` and keep its facts for the meeting (`arp voting facts`, SEC lab)."""

    def load() -> tuple[dict, str]:
        with transaction(dsn) as s:
            meeting = vote_store._meeting(s, meeting_id)
            company = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
            return vote_store.get_document(s, document_id), (company.name if company else meeting.issuer_name) or "the company"

    def save(read: dict[str, Read]) -> dict[str, int]:
        with transaction(dsn) as s:
            return store_facts(s, meeting_id, document_id, read, created_by)

    document, name = await asyncio.to_thread(load)
    try:
        read = await read_document(document["text"], document["title"], name, settings)
    except Exception as exc:  # noqa: BLE001 - a missing key, a gateway error or a bad answer all end the same way
        logger.warning("Reading %s failed: %s: %s", document_id, type(exc).__name__, exc)
        raise VoteRefused(502, "The model could not be reached") from exc
    return await asyncio.to_thread(save, read)
