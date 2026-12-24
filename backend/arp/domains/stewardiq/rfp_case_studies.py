"""The released case studies an RFP answer may use (spec `rfp-live-figures`, slice 3). Only the text a person released, in the version
the rule picks: the named one when the case study may be named and that version is released, else the anonymous one."""

from __future__ import annotations

from sqlalchemy import select

from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import StwEngagementModel
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.case_studies.store import NAMESPACE
from arp.domains.stewardiq.rfp_figures import wants_figures
from arp.platform.hooks import RfpCaseStudies
from arp.rfp.case_studies import CaseStudy


def wants(question: str) -> bool:
    """`case stud` in the question, or `example` together with a word of the figures."""
    low = question.casefold()
    return "case stud" in low or ("example" in low and wants_figures(question))


def text_of(content: dict) -> str:
    """The released content as the plain text the model reads."""
    head = content["header"]
    lines = [f"Company: {head['company']}", *([f"Sector: {head['sector']}"] if head.get("sector") else []), f"Theme: {head['theme']}",
             f"Period: {head['period']}", f"Status: {head['status']}"]
    lines += [f"{label}: {content[part]}" for part, label in (("reason", "Reason"), ("goal", "Goal"), ("result", "Result"),
                                                              ("next_step", "Next step")) if content.get(part)]
    for entry in content.get("timeline") or []:
        lines.append(f"- {entry['date']} {entry['text']}" + (f": {entry['detail']}" if entry.get("detail") else ""))
    if content.get("timeline_more"):
        lines.append(content["timeline_more"])
    if (fig := content.get("figure")):
        a, b = fig["from"], fig["to"]
        lines.append(f"Figure: {a['value']} {a['unit'] or ''} in {a['year']} ({a['source']}), {b['value']} {b['unit'] or ''} in {b['year']} "
                     f"({b['source']}), change {fig['change']}")
    return "\n".join(lines)


def _picked(doc: dict) -> tuple[str, dict] | None:
    released = doc.get("released") or {}
    for slot in (("named", "anonymous") if doc.get("naming") == "named" else ("anonymous",)):
        if released.get(slot):
            return slot, released[slot]
    return None


def _released(ids: list[str] | None) -> dict[str, CaseStudy]:
    dsn = require_dsn(get_settings())
    docs = {k: d for k, d in JsonDocumentRepo(dsn, NAMESPACE).list_items() if ids is None or k in ids}
    picked = {k: p for k, d in docs.items() if (p := _picked(d))}
    if not picked:
        return {}
    with transaction(dsn) as s:
        companies = dict(s.execute(select(StwEngagementModel.engagement_id, StwEngagementModel.company_id)
                                   .where(StwEngagementModel.engagement_id.in_(list(picked)))).all())
    out = {}
    for issue_id, (slot, frozen) in picked.items():
        content = frozen["content"]
        who = content["header"]["company"] if slot == "named" else "Anonymous"
        out[issue_id] = CaseStudy(issue_id, companies.get(issue_id, ""), slot, frozen["content_sha256"], f"{who}, {content['header']['theme']}",
                                  frozen["at"][:10], text_of(content))
    return out


def offer(question: str) -> list[CaseStudy]:
    return sorted(_released(None).values(), key=lambda c: c.issue_id) if wants(question) else []


def current(issue_ids: list[str]) -> dict[str, CaseStudy]:
    return _released(issue_ids)


access = RfpCaseStudies(offer, current)
