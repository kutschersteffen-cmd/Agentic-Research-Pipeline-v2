"""What the record says for the letters of a campaign (spec `engagement-desk`, slice 6): who gets one, and per company the exact
gaps to what we expect or the votes against with their recorded reasons. Read-only and without a model."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.domains.stewardiq.desk.expectation_results import Gap, gaps_of
from arp.domains.stewardiq.desk.expectations import StoredExpectation
from arp.domains.stewardiq.desk.list_view import registry_rows
from arp.domains.stewardiq.desk.lists import EngagementList, Entry
from arp.domains.stewardiq.desk.record import NO_RECORD, contacts_in, records_of
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import INDIVIDUAL
from arp.domains.stewardiq.vote_labels import FILING_SOURCE, GUIDELINES, label
from arp.domains.stewardiq.war_room import _rows

Kind = Literal["votes", "themes"]
NOTHING_PUBLISHED = "We found no published information on this."
MEET_IT = "Meet this expectation before the next shareholder meeting."
TALK = "Speak with us about this item."
# These voting guidelines say how we decide and ask nothing of the company, so a letter does not ask it to meet them.
HOW_WE_DECIDE = {
    "audit.discharge", "audit.financial_statements", "board", "capital.dividend_allocation", "capital.mergers_acquisitions",
    "capital.takeover_defences", "climate.say_on_climate", "climate.shareholder_proposals", "general.default_management",
    "gov.controversy_accountability", "gov.shareholder_proposals", "pay", "pay.say_on_pay", "social.shareholder_proposals"}
_NOTE = " The item alone does not tell which one applied."  # for our own readers


def as_sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else f"{text}."


def expects(text: str, passage: str) -> str:
    """The line of a letter that names an expectation; a passage and a finding say it with the same words."""
    return f"{'How we decide' if passage in HOW_WE_DECIDE else 'We expect'}: {as_sentence(text)}"


class Finding(BaseModel):
    """One gap: an expectation not met, or one vote against."""

    key: str
    passage: str  # the passage it stands under: a theme, or a guideline
    expectation: str
    found: str | None  # after a vote: our recorded reason; null when nobody looked or nothing was recorded
    source: str | None
    request: str | None


class CompanyFacts(BaseModel):
    company: str
    lead: str | None = None  # of the company on the list of the year
    reasons: list[str] = []
    findings: list[Finding] = []
    held_eur: float | None = None  # only set when the text of the letters names it


class Recipient(BaseModel):
    """A company that can get a letter, with the passages it gets."""

    company_uuid: str
    keys: list[str]
    ticked: bool = True


class PassageText(BaseModel):
    key: str
    label: str
    text: str


# --- after votes against ---


def votes_against(session: Session, year: int, companies: list[str] | None = None) -> dict[str, list[Finding]]:
    """Per registry company our own votes against management at the meetings of the year, in agenda order. None: of every company."""
    if companies == []:  # Postgres cannot tell the type of an empty list
        return {}
    only = "" if companies is None else "AND COALESCE(m.company_uuid, s.company_uuid, named.company_id) IN :companies"
    rows = _rows(session, f"""
        WITH latest AS (
            SELECT DISTINCT ON (item_id) item_id, rationale FROM vote_decisions ORDER BY item_id, decision_id DESC
        ), against AS (SELECT DISTINCT item_id FROM vote_decisions WHERE against_management)
        SELECT COALESCE(m.company_uuid, s.company_uuid, named.company_id) AS company_uuid, i.item_id, i.item_number, i.description,
               i.categories, i.proponent, l.rationale, m.source, (m.meeting_date AT TIME ZONE 'UTC')::date::text AS day
        FROM against JOIN vote_items i USING (item_id) JOIN vote_meetings m USING (meeting_id) LEFT JOIN latest l USING (item_id)
        LEFT JOIN stw_companies s ON s.company_id = m.company_id
        LEFT JOIN LATERAL (
            SELECT company_id FROM company_identifiers
            WHERE scheme = 'ISIN' AND valid_to IS NULL AND value = m.isin ORDER BY company_id LIMIT 1
        ) named ON true
        WHERE m.source != :filed AND EXTRACT(YEAR FROM m.meeting_date AT TIME ZONE 'UTC') = :year
          AND COALESCE(m.company_uuid, s.company_uuid, named.company_id) IS NOT NULL {only}
        ORDER BY m.meeting_date, m.meeting_id, length(i.item_number), i.item_number, i.item_id""",
        filed=FILING_SOURCE, year=year, **({} if companies is None else {"companies": companies}))
    found: dict[str, list[Finding]] = defaultdict(list)
    for r in rows:
        found[str(r["company_uuid"])].append(_vote(r))
    return found


def _vote(r: dict) -> Finding:
    guideline = label(r["description"], r["categories"] or [], r["proponent"], against=True, reason=r["rationale"], source=r["source"]).guidelines[0]
    item = " ".join(filter(None, (r["item_number"] and f"item {r['item_number']},", r["description"])))
    day = date.fromisoformat(r["day"])
    return Finding(key=r["item_id"], passage=guideline.id, expectation=guideline.expects.replace(_NOTE, ""), found=(r["rationale"] or "").strip() or None,
                   source=f"Shareholder meeting on {day.day} {day:%B %Y}, {item}", request=TALK if guideline.id in HOW_WE_DECIDE else MEET_IT)


# --- what a campaign starts with ---


def recipients(session: Session, kind: Kind, year: int, lst: EngagementList) -> list[Recipient]:
    """After votes every company with one against; for themes the list of the year, where a contact in it takes the tick away."""
    if kind == "votes":
        return [Recipient(company_uuid=c, keys=list(dict.fromkeys(f.passage for f in found))) for c, found in votes_against(session, year).items()]
    records = records_of(session, [e.company_uuid for e in lst.entries])
    return [Recipient(company_uuid=e.company_uuid, keys=e.themes, ticked=not contacts_in(records.get(e.company_uuid, NO_RECORD).contacts, year))
            for e in lst.entries]


def passages(session: Session, kind: Kind, keys: list[str], expectations: list[StoredExpectation]) -> list[PassageText]:
    """One per guideline or theme, filled with what we expect. `Individual` has no text of its own."""
    if kind == "votes":
        return [PassageText(key=k, label=GUIDELINES[k][0], text=expects(GUIDELINES[k][1].replace(_NOTE, ""), k)) for k in keys]
    names = current_names(session)
    texts = {k: "\n".join(expects(e.text, k) for e in expectations if e.theme_id == k) for k in keys if k != INDIVIDUAL}
    return [PassageText(key=k, label=names[k], text=texts.get(k, "")) for k in keys]


# --- the facts of each letter ---


def facts_of(session: Session, kind: Kind, year: int, keys: dict[str, list[str]], *, lst: EngagementList,
             expectations: list[StoredExpectation]) -> dict[str, CompanyFacts]:
    """Per company what its letter rests on today; `keys` are the passages of each."""
    names = {c: row["name"] for c, row in registry_rows(session, list(keys)).items()}
    if kind == "votes":
        against = votes_against(session, year, list(names))
        findings = {c: [f for f in against.get(c, []) if f.passage in keys[c]] for c in names}
        reasons = {c: list(dict.fromkeys(f.found or GUIDELINES[f.passage][0] for f in found)) for c, found in findings.items()}
    else:
        gaps = gaps_of(session, expectations, {c: keys[c] for c in names})
        findings = {c: [_gap(g, names[c]) for g in gaps[c]] for c in names}
        themes = current_names(session)
        reasons = {c: [_theme_reason(k, lst.entry(c), themes) for k in keys[c]] for c in names}
    leads = {e.company_uuid: e.lead for e in lst.entries}
    return {c: CompanyFacts(company=name, lead=leads.get(c), reasons=reasons[c], findings=findings[c]) for c, name in names.items()}


def _theme_reason(theme_id: str, entry: Entry | None, names: dict[str, str]) -> str:
    own = entry.individual_theme if entry and theme_id == INDIVIDUAL else None
    return own or names[theme_id]


def _gap(gap: Gap, company: str) -> Finding:
    e = gap.expectation
    found = gap.found or (NOTHING_PUBLISHED if gap.looked else None)
    return Finding(key=e.id, passage=e.theme_id or "", expectation=e.text, found=found, source=gap.source,
                   request=e.objective and e.objective.replace("{company}", company))
