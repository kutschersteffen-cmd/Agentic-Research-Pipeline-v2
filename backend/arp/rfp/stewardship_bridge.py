"""Bridge live, strictly external-safe StewardIQ semantic evidence into RFP drafting (`arp.rfp.draft`).

Hard-locks `audience="external"` on the FIR VOICE ledger so unvalidated L3+ claims can never leak into a client RFP.
Formats live voting totals, VOICE-eligible engagements, and reportable outcomes as a `RefDoc` so `draft_answer()`
grounds every number character-for-character and runs the existing cross-model `fact_check()` verifier."""

from __future__ import annotations

from datetime import date

from arp.platform.semantic import registry
from arp.rfp.documents import RefDoc
from arp.schemas.common import DocType, SourceDocument

LIVE_STEWARDSHIP_DOC_ID = -9001
LIVE_STEWARDSHIP_TITLE = "StewardIQ Live External Evidence"
_STEWARDSHIP_KEYWORDS = (
    "stewardship", "proxy", "vote", "voting", "agm", "ballot", "engagement", "engaged",
    "voice", "escalation", "dual-class", "one share", "board independence", "remuneration",
    "shareholder", "srd ii", "uksc", "sfdr", "governance", "big tech",
)


def cites_live(sources: list[dict]) -> bool:
    """Whether an answer with these stored sources quotes live evidence: figures of one day, which no row of `rfp_reference_documents` holds."""
    return any(src.get("document_id") == LIVE_STEWARDSHIP_DOC_ID for src in sources)


def is_stewardship_question(question: str) -> bool:
    """Fast deterministic check whether an RFP question touches stewardship, voting, governance, or engagement."""
    low = question.casefold()
    return any(kw in low for kw in _STEWARDSHIP_KEYWORDS)


def live_stewardship_refdoc(question: str, *, today: date, limit: int = 25) -> RefDoc | None:
    """Build a live `RefDoc` of strictly `audience='external'` StewardIQ evidence for stewardship RFP questions.

    Returns `None` if the question is unrelated to stewardship or if `StewardshipSource` is not wired."""
    if not is_stewardship_question(question):
        return None
    try:
        source = registry.get("StewardshipSource")
    except RuntimeError:
        return None

    lines = [f"StewardIQ Live External Evidence (as of {today.isoformat()}, audience=external):"]
    votes = source.votes(None, summary_only=True)
    vsum = votes.get("summary") or {}
    if vsum.get("total_items", 0) > 0:
        lines.append(
            f"Proxy Voting Summary: {vsum['total_items']} ballot items across {vsum['meetings_count']} meetings "
            f"(FOR: {vsum['for_count']}, AGAINST: {vsum['against_count']}, ABSTAIN: {vsum['abstain_count']}; "
            f"against management: {vsum['against_management_count']}; policy overrides: {vsum['override_count']}; "
            f"linked to active engagement objectives: {vsum['linked_to_engagement_count']})."
        )
        if vsum.get("by_category"):
            cats = ", ".join(f"{k}: {v}" for k, v in list(vsum["by_category"].items())[:8])
            lines.append(f"Top Voting Categories: {cats}.")

    eng_rows, _unmapped = source.engagements(
        None, status=None, theme=None, include_commitments=False, include_votes=False,
        voice_eligible_only=True, limit=limit,
    )
    if eng_rows:
        themes = sorted({str(r.get("fir_theme") or r.get("theme") or "General") for r in eng_rows})
        lines.append(
            f"VOICE-Eligible Active Engagements: {len(eng_rows)} engagements across themes: {', '.join(themes)}."
        )
        for r in eng_rows[:10]:
            name = r.get("company_name") or r.get("stw_company_id")
            theme = r.get("fir_theme") or r.get("theme") or "General"
            stage = r.get("milestone_stage") or "M0"
            lines.append(f"- {name}: theme={theme}, status={r.get('status')}, milestone={stage}.")

    ledger = source.voice_ledger(None, audience="external", include_assessments=True, limit=limit)
    if ledger.get("total_matching", 0) > 0 or ledger.get("excluded_dialogues_count", 0) > 0:
        lines.append(
            f"FIR VOICE External Ledger: {ledger.get('total_matching', 0)} reportable engagement objectives "
            f"(masked/held L3+ pending independent validation: {ledger.get('masked_l3_count', 0)}; "
            f"informational dialogues excluded: {ledger.get('excluded_dialogues_count', 0)})."
        )
        for row in (ledger.get("rows") or [])[:10]:
            lvl = row.get("reportable_influence_level")
            lvl_text = "WITHHELD" if lvl is None else f"L{lvl}"
            asm = row.get("latest_assessment") or {}
            outcome = asm.get("verifiable_outcomes") or row.get("reporting_gate_status") or ""
            lines.append(
                f"- VOICE {row.get('issuer_name')}: category={row.get('derived_voice_category')}, "
                f"level={lvl_text}, gate={row.get('reporting_gate_status')}, outcome={outcome}."
            )

    if len(lines) == 1:
        return None
    full_text = "\n".join(lines)
    doc = SourceDocument(
        doc_id=f"rfpdoc-{LIVE_STEWARDSHIP_DOC_ID}",
        company_id="rfp",
        doc_type=DocType.OTHER,
        title=LIVE_STEWARDSHIP_TITLE,
        full_text=full_text,
        page_breaks=[],
    )
    return RefDoc(
        id=LIVE_STEWARDSHIP_DOC_ID,
        title=LIVE_STEWARDSHIP_TITLE,
        priority=1,
        review_by=today,
        source=doc,
    )
