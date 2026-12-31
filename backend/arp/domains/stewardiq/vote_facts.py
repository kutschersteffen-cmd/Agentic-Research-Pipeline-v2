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
from arp.schemas.template_fill import filled
from arp.stewardship import voting

logger = logging.getLogger(__name__)

MAX_DIRECTORS = 20
_SCHEMA_ID = "sch_proxy_governance_facts"


@dataclass(frozen=True)
class Read:
    """One value the extraction found: the value, the verbatim quote it came from and the page of the quote, if known."""

    value: str | float | bool
    quote: str | None
    page: int | None = None


_PERIODS = {
    "fees_fiscal_period": "The fiscal year of the audit and non-audit fees, written 'FY' and the four-digit year of the fiscal year's end, for example 'FY2025'.",
    "pay_fiscal_period": "The fiscal year of the CEO's total pay and of the pay-versus-performance table, written 'FY' and the four-digit year of the fiscal year's end, for example 'FY2025'.",
}
_DIRECTOR_NAME = "Full name of the director listed number {n} among the nominees for election, in the order the proxy statement lists them."
_DATA_TYPES = {"bool": FieldDataType.BOOLEAN, "text": FieldDataType.STRING}


def _data_type(entry: dict) -> FieldDataType:
    if entry["unit"] == "%":
        return FieldDataType.PERCENTAGE
    return _DATA_TYPES.get(entry["type"], FieldDataType.NUMBER)


def _field(field_id: str, data_type: FieldDataType, unit: str | None, text: str, name: str) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=name, description=text, data_type=data_type, unit=unit, required=False,
        extraction_instructions=f"{text} Read only the company's current proxy statement. Quote the sentence or table row the value comes from; "
        "never estimate or infer a value the statement does not give, leave it empty instead.",
        seed_keywords=[name.lower().replace("_", " ")], status=FieldStatus.RELEASED,
    )  # fmt: skip


def _entries(form: str, level: str, own: dict[str, dict]) -> list[dict]:
    return [e for e in [*voting.CATALOGUE.values(), *own.values()] if e["level"] == level and form in e["sources"] and (e["key"] in voting.FACT_KEYS or e["key"] in own)]


def voting_schema(form: str = "DEF 14A", own: dict[str, dict] | None = None) -> DataPointSchema:
    """The facts a filing form can give (the catalogue entries that name it): the company keys, their fiscal-period
    fields and, for a DEF 14A, per director n = 1..20 in proxy order a name and the director keys."""
    own = own or {}
    company = _entries(form, "company", own)
    fields = [_field(e["key"], _data_type(e), e["unit"], e["prompt"], e["key"]) for e in company]
    fields += [_field(p, FieldDataType.STRING, None, _PERIODS[p], p) for p in _PERIODS if any(e["period_field"] == p for e in company)]
    for n in range(1, MAX_DIRECTORS + 1) if form == "DEF 14A" else ():
        fields.append(_field(f"director_{n}_name", FieldDataType.STRING, None, _DIRECTOR_NAME.format(n=n), f"director_{n}_name"))
        fields += [_field(f"director_{n}_{e['key']}", _data_type(e), e["unit"], e["prompt"], f"director_{n}_{e['key']}") for e in _entries(form, "director", own)]
    return filled(DataPointSchema(
        schema_id=_SCHEMA_ID if form == "DEF 14A" else f"{_SCHEMA_ID}_{form.lower().replace(' ', '')}", name="Proxy governance facts",
        fields=fields, created_at="2026-12-13T00:00:00Z",
        description="Governance facts of a DEF 14A that the voting guidelines check (spec stewardiq-stewardos).",
    ))  # fmt: skip


# --- Reading and mapping ----------------------------------------------------------------------------------------


def field_ids(keys: list[tuple[str, str | None]], form: str, own: dict[str, dict] | None = None) -> list[str]:
    """The schema fields that read these (fact key, director) pairs from a filing of this form: the key and its fiscal-period
    field; for a director key also the names and the key of every director slot (the model says whose value it is)."""
    ids: list[str] = []
    for key, director in keys:
        entry = (own or {}).get(key) or voting.CATALOGUE[key]
        if director is None:
            ids += [key, *([entry["period_field"]] if entry["period_field"] else [])]
        else:
            ids += [f"director_{n}_{x}" for n in range(1, MAX_DIRECTORS + 1) for x in ("name", key)]
    return list(dict.fromkeys(i for i in ids if i in {f.field_id for f in voting_schema(form, own).fields}))


async def read_document(text: str, title: str, company_name: str, settings: Settings, form: str = "DEF 14A",
                        only: list[str] | None = None, own: dict[str, dict] | None = None) -> dict[str, Read]:  # fmt: skip
    """Run the extraction pipeline over one filing; field_id -> value for every field it found. `only` names the fields to
    ask for (default: all of the form's schema)."""
    company = CompanyRef(company_id="proxy_statement", name=company_name)
    document = SourceDocument(
        company_id=company.company_id, doc_type=DocType.PROXY_DEF14A if form == "DEF 14A" else DocType.ANNUAL_REPORT_10K, title=title,
        full_text=text, sha256=hashlib.sha256(text.encode()).hexdigest(), language="en", decimal="point",
    )  # fmt: skip
    schema = voting_schema(form, own)
    rows, _ = await request_fields(
        company, schema, only or [f.field_id for f in schema.fields], documents=[document], registry=DocumentSourceRegistry([]),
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


def _fact(key: str, read: Read, director: str | None, period: str | None, own: dict[str, dict]) -> dict | None:
    """The fact of one value, None when the value does not fit the key (a bad number, no role of the list)."""
    fact = {"fact_key": key, "director_name": director, "fiscal_period": period, "quote": read.quote, "page": read.page}
    if key in voting.BOOL_FACT_KEYS or own.get(key, {}).get("type") == "bool":
        value = read.value if isinstance(read.value, bool) else str(read.value).strip().lower() in ("true", "yes")
        return {**fact, "value_bool": value}
    if key in voting.TEXT_FACT_KEYS:
        parts = [p.strip() for p in str(read.value).split(",")]
        roles = [r for r in parts if r in voting.ROLES]
        if roles or parts == [""] or parts == ["none"]:  # "none" is a known fact: this director holds no role
            return {**fact, "value_text": ",".join(roles)}
        return None
    number = _number(read.value)
    return None if number is None else {**fact, "value_num": number}


def _period(read: Read | None) -> str | None:
    """`FY<yyyy>` from the year in the value of a fiscal-period field, None when it names no year."""
    year = re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", str(read.value)) if read else None
    return f"FY{year.group()}" if year else None


def to_facts(read: dict[str, Read], own: dict[str, dict] | None = None) -> list[dict]:
    """Facts from the field values. `director_<n>_<key>` becomes `<key>` of the director named by `director_<n>_name`
    (no name: dropped); a key with a fiscal-period field needs the value of that field (none: dropped)."""
    own, facts = own or {}, []
    for key in [*voting.COMPANY_FACT_KEYS, *voting.PERIOD_FACT_KEYS, *(k for k, e in own.items() if e["level"] == "company")]:
        field = own[key]["period_field"] if key in own else voting.CATALOGUE[key]["period_field"]
        period = _period(read.get(field)) if field else None
        if key in read and (period or not field) and (fact := _fact(key, read[key], None, period, own)):
            facts.append(fact)
    for n in range(1, MAX_DIRECTORS + 1):
        name = read.get(f"director_{n}_name")
        if name is None or not str(name.value).strip():
            continue
        for key in [*voting.DIRECTOR_FACT_KEYS, *(k for k, e in own.items() if e["level"] == "director")]:
            if (item := read.get(f"director_{n}_{key}")) and (fact := _fact(key, item, str(name.value).strip(), None, own)):
                facts.append(fact)
    return facts


def store_facts(s: Session, meeting_id: str, document_id: str, read: dict[str, Read], created_by: str, own: dict[str, dict] | None = None) -> dict[str, int]:
    """Save the facts of one reading as `extraction` facts of the meeting. The id comes from the content, so reading the
    same document again leaves one row per fact; `facts_stored` counts the facts the reading leaves stored."""
    stored = grounded = 0
    for fact in to_facts(read, own):
        fact_id = vote_store.fact_id(meeting_id, fact)
        row = s.get(VoteGovernanceFactModel, fact_id)
        if row is None:
            vote_store.new_fact(s, meeting_id, {**fact, "document_id": document_id, "fact_id": fact_id}, "extraction", created_by, own)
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
