"""What a meeting page and its memo show (spec proxy-desk-rules-builder, slice 3), put together from stored values only: the profile with its
figures and summary, the one-page memo and the CSV of the recommendations. Nothing here calls a model or writes."""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import AppDocument, Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import (
    StwCompanyModel,
    VoteDocumentModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingModel,
    VoteRecommendationModel,
)
from arp.domains.stewardiq import (
    vote_builder,
    vote_context,
    vote_derived,
    vote_figures,
    vote_filings,
    vote_reviews,
    vote_store,
    vote_words,
)
from arp.stewardship import voting_rules

AGAINST = ("against", "withhold", "abstain")
OPEN = ("refer", None)
NOT_FOUND = "not found"
_PROXY_AGE_DAYS = 400  # a proxy statement is filed within about a year before its meeting


# --- Numbers in words --------------------------------------------------------------------------------------------


def _num(value: float, signed: bool = False) -> str:
    text = f"{abs(value):.1f}".rstrip("0").rstrip(".")
    return f"{'-' if value < 0 else '+' if signed else ''}{text}"


def _pct(value: float | None, signed: bool = False) -> str | None:
    return None if value is None else f"{_num(value, signed)}%"


def _money(value: float | None, scale: float, unit: str) -> str | None:
    return None if value is None else f"${_num(value / scale)}{unit}"


# --- The facts a page reads --------------------------------------------------------------------------------------


def _stored(facts: list[dict], key: str):
    """The newest grounded company value of a fact (one read from the filing's tags first), None when there is none."""
    found = [f for f in facts if f["fact_key"] == key and f["grounded"] and f["director_name"] is None]
    found = [f for f in found if f["source"] == vote_figures.SOURCE] or found
    if not found:
        return None
    last = found[-1]
    return next((last[c] for c in ("value_num", "value_bool", "value_text") if last[c] is not None), None)


def company_of(s: Session, meeting: VoteMeetingModel) -> dict:
    registry = s.get(Company, meeting.company_uuid) if meeting.company_uuid else None
    stw = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None

    def identifier(scheme: IdScheme) -> str | None:
        if not registry:
            return None
        return s.scalar(select(CompanyIdentifier.value).where(CompanyIdentifier.company_id == registry.id, CompanyIdentifier.scheme == str(scheme), CompanyIdentifier.valid_to.is_(None)).limit(1))

    return {"company": (registry.name if registry else stw.name if stw else meeting.issuer_name) or "the company", "ticker": identifier(IdScheme.TICKER), "cik": identifier(IdScheme.CIK),
            "sector": (registry.sector if registry else None) or (stw.sector if stw else None)}  # fmt: skip


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b %Y')}"


def _figures_view(stored: dict | None) -> dict | None:
    if not stored:
        return None
    rows = vote_figures.with_returns(stored.get("series") or [])
    newest = rows[-1] if rows else None
    quarter = stored.get("quarter")
    return {"fiscal_year": stored.get("fiscal_year"), "revenue": stored.get("revenue"), "revenue_change_pct": vote_figures.change_pct(stored.get("revenue"), stored.get("revenue_before")),
            "operating_income": stored.get("operating_income"), "net_income": stored.get("net_income"),
            "quarter": None if not quarter else {"label": f"Quarter ended {_day(quarter['end'])}", "revenue": quarter["revenue"], "revenue_change_pct": vote_figures.change_pct(quarter["revenue"], quarter["revenue_before"])},
            "tsr_pct": newest["tsr_pct"] if newest else None, "peer_tsr_pct": newest["peer_tsr_pct"] if newest else None,
            "series": [{"year": r["year"], "ceo_pay": r["ceo_pay"], "tsr_pct": r["tsr_pct"], "peer_tsr_pct": r["peer_tsr_pct"]} for r in rows]}  # fmt: skip


def _non_audit_pct(facts: list[dict], audit: float | None, other: float | None) -> float | None:
    """Other fees as a share of the audit fees, the number the rule checks: the stored ratio, else computed from the two fee amounts."""
    ratio = _stored(facts, "non_audit_to_audit_fee_ratio")
    if ratio is None and audit and other is not None:
        ratio = other / audit
    return None if ratio is None else round(ratio * 100, 1)


def _key_figures(s: Session, meeting: VoteMeetingModel, facts: list[dict], stored: dict | None) -> dict:
    audit, other = _stored(facts, "audit_fees"), _stored(facts, "non_audit_fees")
    rows = vote_figures.with_returns((stored or {}).get("series") or [])
    ceo_pay = _stored(facts, "ceo_total_pay")
    combined, combined_fact = vote_derived.chair_ceo(facts)
    return {"independence_pct": _stored(facts, "board_independence_pct"), "women_pct": _stored(facts, "women_on_board_pct"), "ceo_pay": ceo_pay,
            "ceo_pay_argus": None if ceo_pay is not None else vote_derived.ceo_pay_argus(s, meeting),
            "ceo_pay_change_pct": rows[-1]["pay_change_pct"] if rows else None, "ceo_pay_ratio": _stored(facts, "ceo_pay_ratio"), "chair_ceo_combined": combined, "chair_ceo_fact_id": combined_fact,
            "prior_say_on_pay_support_pct": _stored(facts, "prior_say_on_pay_support_pct"), "auditor": _stored(facts, "auditor_name"), "auditor_tenure_years": _stored(facts, "auditor_tenure_years"),
            "non_audit_fee_pct": _non_audit_pct(facts, audit, other)}  # fmt: skip


def _pay_words(key: dict) -> str:
    """The CEO's pay for the memo: the stored amount, else what Argus read (in review: no amount), else not found."""
    argus = key["ceo_pay_argus"]
    if key["ceo_pay"] is None and argus:
        return "in review" if argus["value"] is None else f"{_money(argus['value'], 1e6, 'm')} (checked in Argus)"
    return _money(key["ceo_pay"], 1e6, "m") or NOT_FOUND


def _summary(company: str, figures: dict | None, key: dict) -> str | None:
    lines = []
    if figures and figures["revenue"] is not None and figures["fiscal_year"]:
        change = f" ({_pct(figures['revenue_change_pct'], True)})" if figures["revenue_change_pct"] is not None else ""
        lines.append(f"{company} had revenue of {_money(figures['revenue'], 1e9, 'bn')} in {figures['fiscal_year']}{change}.")
    newest = figures["series"][-1] if figures and figures["series"] else None
    if newest and newest["tsr_pct"] is not None:
        against = f", against {_pct(newest['peer_tsr_pct'])} for its peer group" if newest["peer_tsr_pct"] is not None else ""
        lines.append(f"Its {newest['year']} shareholder return was {_pct(newest['tsr_pct'])}{against}.")
    if key["ceo_pay"] is not None:
        change = f" ({_pct(key['ceo_pay_change_pct'], True)})" if key["ceo_pay_change_pct"] is not None else ""
        ratio = f", {_num(key['ceo_pay_ratio'])} times the median employee" if key["ceo_pay_ratio"] is not None else ""
        lines.append(f"The CEO received {_money(key['ceo_pay'], 1e6, 'm')}{change}{ratio}.")
    roles = "" if key["chair_ceo_combined"] is None else f"the chair and CEO roles are {'combined' if key['chair_ceo_combined'] else 'separate'}"
    if key["independence_pct"] is not None:
        lines.append(f"{_pct(key['independence_pct'])} of the board is independent{', and ' + roles if roles else ''}.")
    elif roles:
        lines.append(f"{roles[0].upper()}{roles[1:]}.")
    if key["auditor_tenure_years"] is not None:
        lines.append(f"The auditor has served {_num(key['auditor_tenure_years'])} years.")
    return " ".join(lines) or None


def _with_urls(s: Session, documents: list[dict]) -> list[dict]:
    """The filings, each with the address of the stored document it stands for (None: no document or no address stored)."""
    ids = {d["document_id"] for d in documents if d.get("document_id")}
    urls = dict(s.execute(select(VoteDocumentModel.document_id, VoteDocumentModel.source_url).where(VoteDocumentModel.document_id.in_(ids))).all()) if ids else {}
    return [{**d, "url": urls.get(d.get("document_id"))} for d in documents]


def _stored_proxy_statement(s: Session, meeting: VoteMeetingModel) -> str | None:
    """The company's stored proxy statement for a meeting that no fact cites yet: the newest DEF 14A filed within a year before the meeting
    day; a statement without a filing date counts only when it is the company's only DEF 14A. A meeting without a company has none."""
    if not meeting.company_id:
        return None
    rows = list(s.scalars(select(VoteDocumentModel).where(VoteDocumentModel.company_id == meeting.company_id, VoteDocumentModel.form == "DEF 14A")))
    day = meeting.meeting_date.date() if meeting.meeting_date else None
    dated = sorted((d for d in rows if d.filed_at and (day is None or day - timedelta(days=_PROXY_AGE_DAYS) <= d.filed_at <= day)), key=lambda d: d.filed_at)
    if dated:
        return dated[-1].document_id
    return rows[0].document_id if len(rows) == 1 and rows[0].filed_at is None else None


def _stored_documents(s: Session, meeting: VoteMeetingModel, facts: list[dict], stored: dict | None, company: str) -> list[dict]:
    """The filings of a meeting whose filings were never loaded (no log): the documents its facts were read from (else the company's stored
    proxy statement), oldest first, then the 10-K and the 10-Q its stored figures were read from (no copy of those is kept, so no document id)."""
    ids = {f["document_id"] for f in facts if f["document_id"]} or {i for i in [_stored_proxy_statement(s, meeting)] if i}
    rows = s.scalars(select(VoteDocumentModel).where(VoteDocumentModel.document_id.in_(ids)).order_by(VoteDocumentModel.filed_at)) if ids else []
    out = [{"form": d.form, "document_id": d.document_id, "title": d.title, "filed_at": d.filed_at.isoformat() if d.filed_at else None} for d in rows]
    if stored and stored.get("fiscal_year"):
        out.append({"form": "10-K", "document_id": None, "title": f"{company} 10-K {stored['fiscal_year']}", "filed_at": None})
    if stored and stored.get("quarter"):
        out.append({"form": "10-Q", "document_id": None, "title": f"{company} 10-Q, quarter ended {_day(stored['quarter']['end'])}", "filed_at": None})
    return out


def profile(s: Session, meeting_id: str) -> dict:
    meeting = vote_store._meeting(s, meeting_id)
    facts, doc = vote_store._facts(s, meeting_id), s.get(AppDocument, (vote_figures.FIGURES, meeting_id))
    stored = doc.payload if doc else None
    figures, key = _figures_view(stored), _key_figures(s, meeting, facts, stored)
    log = s.get(AppDocument, (vote_filings.LOG, meeting_id))
    later = s.get(AppDocument, (vote_filings.LATER, meeting_id))
    names = company_of(s, meeting)
    quarter = (log.payload.get("quarter") if log else None) or None
    filings = [*_with_urls(s, log.payload["documents"] if log else _stored_documents(s, meeting, facts, stored, names['company'])), *([{"form": "10-Q", "document_id": None, "title": f"{names['company']} 10-Q", "filed_at": quarter["filed_at"]}] if quarter else [])]
    earlier = s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.company_uuid == meeting.company_uuid, VoteMeetingModel.meeting_date < meeting.meeting_date)) if meeting.company_uuid and meeting.meeting_date else []
    kept = [{**f, "meeting_id": other.meeting_id} for other in earlier for f in vote_context.unplaced(s, other.meeting_id) if f["kind"] == "next_election"]
    return {**names, "meeting_date": vote_store.utc(meeting.meeting_date), "record_date": meeting.record_date, "filings": filings, "later_filings": later.payload["filings"] if later else [],
            "figures": figures, "key_figures": key, "summary": _summary(names["company"], figures, key), "unplaced": vote_context.unplaced(s, meeting_id), "kept": kept}  # fmt: skip


# --- The memo ----------------------------------------------------------------------------------------------------


def _own_names(s: Session) -> dict[str, str]:
    """The names of the policies' own criteria by key; deleted ones too, a stored trace may still name them."""
    rows = s.execute(select(AppDocument.doc_key, AppDocument.payload).where(AppDocument.namespace == vote_builder.CRITERIA))
    return {key: doc["definition"]["name"] for key, doc in rows}


def _final(rec: VoteRecommendationModel | _Now | None, rating: dict | None, names: dict[str, str]) -> tuple[str | None, str]:
    """(the direction that counts, its reason): the rating's, else an override's, else what the policy gives. `names`: the policy's own criteria."""
    if rating and rating.get("direction"):
        return rating["direction"], (rating.get("reason") or "").strip()
    if rec is None:
        return None, ""
    if rec.final_direction != rec.policy_direction:
        waiting = "Requested, not approved yet: " if rec.status == "override_requested" else ""
        return rec.final_direction, waiting + (rec.override_reason or "").strip()
    return rec.final_direction, vote_words.reason_of(rec.trace, rec.policy_direction, names)


def _rows(s: Session, meeting_id: str) -> list[tuple[VoteItemModel, VoteRecommendationModel | None, dict | None]]:
    recs = {r.item_id: r for r in s.scalars(select(VoteRecommendationModel).where(VoteRecommendationModel.meeting_id == meeting_id))}
    items = sorted(s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id)), key=lambda i: (vote_store._item_sort({"item_number": i.item_number}), i.item_id))
    docs = {i.item_id: d.payload for i in items if (d := s.get(AppDocument, (vote_reviews.RATINGS, i.item_id)))}
    return [(i, recs.get(i.item_id), (docs.get(i.item_id) or {}).get("current")) for i in items]


def _item_number(item: VoteItemModel) -> str:
    return item.item_number or item.item_id.rsplit("-", 1)[-1]


def memo(s: Session, meeting_id: str, content: dict, policy: str, version: int) -> str:
    """The memo under a policy version. A recommendation stored under that version counts as it stands (overrides and approvals included);
    otherwise the version is evaluated now. Ratings count over both."""
    meeting = vote_store._meeting(s, meeting_id)
    page = profile(s, meeting_id)
    facts, context = vote_store._facts(s, meeting_id), vote_store.meeting_context(s, meeting)
    names = _own_names(s)
    against, open_items = [], []
    for item, rec, rating in _rows(s, meeting_id):
        if rec is None or rec.policy_version != version:
            result = voting_rules.evaluate_item(content, vote_store.item_text(item), facts, context)
            rec = _Now(result.evaluation.direction, result.evaluation.trace)
        direction, reason = _final(rec, rating, names)
        if direction in AGAINST:
            against.append(f"• Item {_item_number(item)}, {item.description}: {direction.upper()}. {reason}".rstrip())
        elif direction in OPEN:
            open_items.append(_item_number(item))
    fig, key = page["figures"] or {}, page["key_figures"]
    forms = list(dict.fromkeys(d["form"] for d in page["filings"])) or ["none"]
    head = f"PROXY RESEARCH MEMO: {page['company'].upper()}" + (f" ({page['ticker']})" if page["ticker"] else "")
    date = page["meeting_date"].date().isoformat() if page["meeting_date"] else NOT_FOUND
    newest = (fig.get("series") or [{}])[-1] if fig else {}
    quarter = fig.get("quarter") if fig else None
    chair = key["chair_ceo_combined"]
    lines = [head, f"Policy: {policy} | Meeting: {date} | Sources: {', '.join(forms)}", "", "1. FINANCIALS AND BOARD",
             f"• Revenue: {_money(fig.get('revenue'), 1e9, 'bn') or NOT_FOUND} in {fig.get('fiscal_year') or NOT_FOUND} ({_pct(fig.get('revenue_change_pct'), True) or NOT_FOUND})",
             f"• Operating income: {_money(fig.get('operating_income'), 1e9, 'bn') or NOT_FOUND}; net income: {_money(fig.get('net_income'), 1e9, 'bn') or NOT_FOUND}",
             f"• Latest quarter: revenue {_money(quarter['revenue'], 1e9, 'bn') if quarter else NOT_FOUND} ({_pct(quarter['revenue_change_pct'], True) if quarter and quarter['revenue_change_pct'] is not None else NOT_FOUND})",
             f"• Shareholder return {newest.get('year') or NOT_FOUND}: {_pct(newest.get('tsr_pct')) or NOT_FOUND}, peer group {_pct(newest.get('peer_tsr_pct')) or NOT_FOUND}",
             f"• Independent directors: {_pct(key['independence_pct']) or NOT_FOUND}; women on the board: {_pct(key['women_pct']) or NOT_FOUND}",
             f"• Chair and CEO roles: {NOT_FOUND if chair is None else 'combined' if chair else 'separate'}", "",
             f"2. RECOMMENDATIONS TO VOTE AGAINST ({len(against)})", *(against or ["• None."]), "",
             f"3. STILL TO DECIDE ({len(open_items)})", f"• Items {', '.join(open_items)}: required values are missing or the policy asks for a case-by-case decision." if open_items else "• Nothing open.", "",
             "4. PAY AND AUDITOR",
             f"• CEO pay: {_pay_words(key)} ({_pct(key['ceo_pay_change_pct'], True) or NOT_FOUND}); pay ratio {_num(key['ceo_pay_ratio']) + ' times' if key['ceo_pay_ratio'] is not None else NOT_FOUND}",
             f"• Say on pay support last year: {_pct(key['prior_say_on_pay_support_pct']) or NOT_FOUND}",
             f"• Auditor tenure: {_num(key['auditor_tenure_years']) + ' years' if key['auditor_tenure_years'] is not None else NOT_FOUND}; non-audit fees: {_pct(key['non_audit_fee_pct']) or NOT_FOUND} of audit fees"]  # fmt: skip
    if page["later_filings"]:
        lines += ["", "5. AFTER THE PROXY STATEMENT", *(f"• {f['form']} of {f['filed_at']}: read it before you recommend." for f in page["later_filings"])]
    return "\n".join(lines)


class _Now:
    """A recommendation that was not stored: what a policy version gives now."""

    def __init__(self, direction: str, trace: list[dict]) -> None:
        self.policy_direction = self.final_direction = direction
        self.trace = trace


# --- The CSV -----------------------------------------------------------------------------------------------------

HEADER = ["Ticker", "Company", "Meeting date", "Item", "Proposal", "Proponent", "Management", "Engine", "Final", "Changed by a person", "Reason", "Policy"]


def _safe(cell: object) -> str:
    text = "" if cell is None else str(cell)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def recommendations_csv(s: Session, meeting_id: str | None) -> str:
    """Every item of the researched meetings (or one meeting) with the engine's direction, the final one and why; UTF-8 with a byte order mark."""
    researched = select(VoteGovernanceFactModel.meeting_id).distinct()
    q = select(VoteMeetingModel).where(VoteMeetingModel.meeting_id == meeting_id) if meeting_id else select(VoteMeetingModel).where(VoteMeetingModel.meeting_id.in_(researched))
    if meeting_id:
        vote_store._meeting(s, meeting_id)
    meetings = list(s.scalars(q.order_by(VoteMeetingModel.meeting_date.desc().nulls_last(), VoteMeetingModel.meeting_id)))
    own_names = _own_names(s) if meetings else {}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(HEADER)
    for meeting in meetings:
        names = company_of(s, meeting)
        for item, rec, rating in _rows(s, meeting.meeting_id):
            engine = rec.policy_direction if rec else None
            direction, reason = _final(rec, rating, own_names)
            changed = bool(rating and rating.get("direction") and rating["direction"] != engine) or bool(rec and rec.status in ("override_requested", "approved") and rec.override_by)
            policy = f"House policy, version {rec.policy_version}" if rec else ""
            writer.writerow([_safe(c) for c in (names["ticker"], names["company"], meeting.meeting_date.date().isoformat() if meeting.meeting_date else "", _item_number(item), item.description,
                                                item.proponent, item.management_recommendation, engine, direction or engine, "yes" if changed else "no", reason, policy)])  # fmt: skip
    return "\ufeff" + out.getvalue()
