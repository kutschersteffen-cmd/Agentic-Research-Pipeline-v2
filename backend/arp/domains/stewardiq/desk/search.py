"""The search of the desk (spec `engagement-desk`, slice 5): companies, the people we met and what was written down."""

from __future__ import annotations

from pydantic import BaseModel

from arp.db.session import transaction
from arp.domains.stewardiq.company_stewardship import _day, _kind
from arp.domains.stewardiq.desk.engagements import _ENGAGEMENTS
from arp.domains.stewardiq.war_room import _rows
from arp.reporting.standard.company_stewardship import KINDS

HITS = 20


class CompanyHit(BaseModel):
    company_uuid: str
    name: str


class PersonHit(BaseModel):
    name: str
    company_uuid: str
    company: str


class ContactHit(BaseModel):
    contact_id: str
    company_uuid: str
    company: str
    title: str
    date: str | None


class Found(BaseModel):
    companies: list[CompanyHit]
    people: list[PersonHit]
    contacts: list[ContactHit]


_CONTACTS = f"""
    SELECT a.activity_id, a.occurred_at, a.type, a.activity_type, a.participants, a.extension_metadata -> 'contact' ->> 'title' AS title,
           e.company_uuid, e.name
    FROM ({_ENGAGEMENTS}) e JOIN stw_activities a ON a.engagement_id = e.engagement_id
    WHERE e.company_uuid IS NOT NULL"""


def search(dsn: str, words: str) -> Found:
    """`words` anywhere in a name or text, whatever the case; at most `HITS` of each group."""
    pattern = "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with transaction(dsn) as session:
        companies = _rows(session, "SELECT id, name FROM companies WHERE name ILIKE :q ORDER BY lower(name), id LIMIT :n", q=pattern, n=HITS)
        people = _rows(session, f"""
            SELECT DISTINCT participants, company_uuid, name FROM ({_CONTACTS} AND a.participants ILIKE :q) met
            ORDER BY participants, name LIMIT :n""", q=pattern, n=HITS)
        contacts = _rows(session, f"""
            {_CONTACTS} AND (a.summary ILIKE :q OR a.extension_metadata -> 'contact' ->> 'title' ILIKE :q
                             OR a.extension_metadata -> 'contact' ->> 'notes' ILIKE :q)
            ORDER BY a.occurred_at DESC NULLS LAST, a.activity_id LIMIT :n""", q=pattern, n=HITS)
    return Found(
        companies=[CompanyHit(company_uuid=c["id"], name=c["name"]) for c in companies],
        people=[PersonHit(name=p["participants"], company_uuid=p["company_uuid"], company=p["name"]) for p in people],
        contacts=[
            ContactHit(contact_id=c["activity_id"], company_uuid=c["company_uuid"], company=c["name"],
                       title=c["title"] or KINDS[_kind(c["activity_type"], c["type"])], date=_day(c["occurred_at"]))
            for c in contacts])
