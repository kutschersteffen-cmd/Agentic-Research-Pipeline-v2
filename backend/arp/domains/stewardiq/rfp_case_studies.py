"""The released case studies an RFP answer may use (spec `rfp-live-figures`, slice 3). Only the text a person released, in the version
the rule picks: the named one when the case study may be named and that version is released, else the anonymous one."""

from __future__ import annotations

from sqlalchemy import select, text

from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import StwEngagementModel
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.case_studies.store import NAMESPACE
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import INDIVIDUAL, theme_of
from arp.domains.stewardiq.rfp_figures import wants_figures
from arp.domains.stewardiq.war_room import _rows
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


PARTS = (("reason", "Reason"), ("goal", "Goal"), ("result", "Result"), ("next_step", "Next step"))


def answer_of(title: str, content: dict) -> str:
    """`<title>, <period>`, then each filled part as `<name>: <text>`, one blank line between; no timeline."""
    paragraphs = [f"{name}: {content[part]}" for part, name in PARTS if content.get(part)]
    return "\n\n".join([f"{title}, {content['header']['period']}", *paragraphs])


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
        title = f"{who}, {content['header']['theme']}"
        out[issue_id] = CaseStudy(issue_id, companies.get(issue_id, ""), slot, frozen["content_sha256"], title, frozen["at"][:10],
                                  text_of(content), answer_of(title, content))
    return out


def of_company(company_uuid: str) -> tuple[list[CaseStudy], list[dict]] | None:
    """The released case studies of a company and all its engagements as `{company_id, issue_id, theme}`; None for an unknown company."""
    dsn = require_dsn(get_settings())
    with transaction(dsn) as s:
        if not s.execute(text("SELECT 1 FROM companies WHERE id = :u"), {"u": company_uuid}).first():
            return None
        rows = _rows(s, f"{ENGAGEMENTS} WHERE c.id = :u ORDER BY e.engagement_id", u=company_uuid)
        names = current_names(s)
    engagements = [{"company_id": r["company_id"], "issue_id": r["engagement_id"], "theme": _theme_text(r, names)} for r in rows]
    released = _released([e["issue_id"] for e in engagements]) if engagements else {}
    return sorted(released.values(), key=lambda c: c.released_at, reverse=True), engagements


def _theme_text(row: dict, names: dict[str, str]) -> str:
    """The name of the engagement's theme; one outside the catalogue (`individual`) shows the text stored with it."""
    theme = theme_of((row["more"] or {}).get("theme_id"), row["theme"], row["fir_theme"], names)
    return (row["theme"] or "").strip() or names.get(theme, theme) if theme == INDIVIDUAL else names.get(theme, theme)


def engagement_known(issue_id: str) -> bool:
    with transaction(require_dsn(get_settings())) as s:
        return s.scalar(select(StwEngagementModel.engagement_id).where(StwEngagementModel.engagement_id == issue_id)) is not None


def offer(question: str) -> list[CaseStudy]:
    return sorted(_released(None).values(), key=lambda c: c.issue_id) if wants(question) else []


def current(issue_ids: list[str]) -> dict[str, CaseStudy]:
    return _released(issue_ids)


access = RfpCaseStudies(offer, current)
