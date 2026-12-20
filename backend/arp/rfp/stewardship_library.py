"""Cheap, deterministic section-headline Q&A builder for the approved DWS Stewardship Statement RFP library.

Zero LLM calls: turns each official section headline and verbatim policy body into a compliance-ready
`RfpLibraryEntry` row, keyed idempotently by `(source_file, source_location)`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from arp.db.models import RfpLibraryEntry
from arp.db.session import transaction

DWS_SOURCE_FILE = "DWS Stewardship Statement"
_DIGIT_RE = re.compile(r"\d")


@dataclass(frozen=True)
class SectionSpec:
    headline: str
    section_ref: str
    body: str
    tags: tuple[str, ...] = ()
    question: str | None = None


def headline_to_question(headline: str) -> str:
    """Turn a policy section headline into a concise RFP question without calling an LLM."""
    h = headline.strip().rstrip(":.")
    low = h.casefold()
    if low.startswith("our "):
        return f"What is {h[0].lower() + h[1:]}?"
    if low.startswith(("managing ", "exercising ", "identifying ", "reporting ")):
        return f"What is our approach to {h[0].lower() + h[1:]}?"
    if ":" in h:
        prefix, rest = h.split(":", 1)
        return f"What is our stance on {rest.strip()} ({prefix.strip()})?"
    return f"What is our policy and approach on {h}?"


def build_section_qa_pairs(
    sections: tuple[SectionSpec, ...] | list[SectionSpec],
    *,
    source_file: str = DWS_SOURCE_FILE,
    approved_on: date,
    review_by: date,
    owner: str = "Sustainability & Stewardship Office",
) -> list[dict[str, Any]]:
    """Build deterministic `RfpLibraryEntry`-shaped dicts from structured policy sections."""
    out: list[dict[str, Any]] = []
    for sec in sections:
        question = sec.question or headline_to_question(sec.headline)
        answer = sec.body.strip()
        out.append({
            "question": question,
            "answer": answer,
            "tags": list(sec.tags),
            "source_file": source_file,
            "source_location": f"{sec.section_ref} — {sec.headline}",
            "written_by": owner,
            "approved_on": approved_on,
            "review_by": review_by,
            "owner": owner,
            "has_figures": bool(_DIGIT_RE.search(answer)),
            "status": "active",
        })
    return out


DWS_STEWARDSHIP_STATEMENT_SECTIONS: tuple[SectionSpec, ...] = (
    SectionSpec(
        headline="Introduction & Scope of the DWS Stewardship Program",
        section_ref="Section 1 (p. 1-2)",
        tags=("stewardship", "scope", "srd2", "governance"),
        body=(
            "Our fiduciary responsibility is to act in the best interests of our investors and clients by exercising "
            "stewardship on their behalf through both the exercise of voting rights by DWS Investment GmbH and "
            "engagement with corporate issuers of liquid equity and/or debt securities. The DWS Stewardship Program "
            "comprises general stewardship activities (applying to all in-scope funds and portfolios across DWS "
            "Investment GmbH, DWS Investment S.A., DWS International GmbH, and DWS CH AG) and product-related "
            "stewardship activities with targeted engagement priorities. DWS Investment GmbH carries out stewardship "
            "independent from any views or interests of Deutsche Bank AG and DWS Group legal entities. The Statement "
            "and annual DWS Stewardship Report address EU Shareholder Rights Directive II (SRD II) transparency obligations."
        ),
    ),
    SectionSpec(
        headline="Our Stewardship Approach & Guiding Principles",
        section_ref="Section 2 (p. 3-4)",
        tags=("stewardship", "principles", "collaborative"),
        body=(
            "Our stewardship approach is guided by five principles: (1) Focus on financial materiality; (2) Regional "
            "and sector context; (3) Company assessment and monitoring using publicly available data and metrics; "
            "(4) Leveraging DWS sector and domain expertise across investment, research, and stewardship teams; and "
            "(5) Transparency through public guidelines and annual/quarterly reports. While DWS may participate in "
            "industry initiatives, DWS makes its own independent stewardship decisions and does not engage in "
            "collaborative voting, coordinated action, or joint engagement activities with third-party stakeholders."
        ),
    ),
    SectionSpec(
        headline="Identifying Material Risks and Opportunities",
        section_ref="Section 3 (p. 5)",
        tags=("stewardship", "materiality", "focus_themes"),
        body=(
            "DWS identifies financially material ESG risks and opportunities through combined top-down and bottom-up "
            "analysis. Top-down thematic analysis identifies Focus Themes affecting multiple sectors and regions across "
            "investment, research, sustainability, and stewardship teams. Bottom-up company assessment prioritizes "
            "investee companies by Focus Theme exposure and evaluates business practices and governance structures "
            "using sustainability reports, direct engagement, and public data in their regional and sector context."
        ),
    ),
    SectionSpec(
        headline="Corporate Governance: Board Composition, Independence & Diversity",
        section_ref="Section 4 (p. 6-7)",
        tags=("governance", "board", "independence", "big_tech"),
        body=(
            "DWS expects adequate board composition with sufficient independence, diversity of perspectives, and "
            "experience. A majority of independent members on boards and key committees, and independent chairs, are "
            "expected (with a 33% minimum only in exceptional controlled-company or emerging-market cases). The audit "
            "committee chair should be clearly identified as a financial expert. DWS generally favors an independent "
            "board chair; where CEO and chair roles are combined, a strong Lead Independent Director (LID) with "
            "defined by-law powers is required. Former executives require a cooling-off period, and overboarding caps "
            "limit executives to 2 external non-executive mandates (3 total) and non-executives to 5 mandates total "
            "(CEO, board chair, and audit chair count as double seats)."
        ),
    ),
    SectionSpec(
        headline="Corporate Governance: Executive Remuneration",
        section_ref="Section 4 (p. 7)",
        tags=("governance", "remuneration", "compensation", "big_tech"),
        body=(
            "Executive remuneration is evaluated on four indicators: strategy alignment and long-term orientation; "
            "performance-based ambition; adequateness and proportionality; and transparency and comprehensibility. "
            "DWS expects ex-ante disclosure of qualitative and quantitative KPIs and target levels. Annual bonus "
            "awards should not exceed long-term awards, long-term performance periods should span at least three years, "
            "and reasonable deferral, clawback, and bonus-malus mechanisms should be in place."
        ),
    ),
    SectionSpec(
        headline="Corporate Governance: Auditor Transparency & Independence",
        section_ref="Section 4 (p. 7-8)",
        tags=("governance", "auditors"),
        body=(
            "DWS regards auditor quality, independence, and transparency as essential to reliable financial oversight. "
            "We expect clear disclosure of audit and non-audit fees and proportionality between them. In principle, "
            "the audit firm should not serve for more than ten years and the lead audit partner should rotate after a "
            "maximum of five years, unless stricter local regulations apply."
        ),
    ),
    SectionSpec(
        headline="Corporate Governance: Shareholder Rights & One Share, One Vote",
        section_ref="Section 4 (p. 8)",
        tags=("governance", "shareholder_rights", "dual_class", "big_tech"),
        body=(
            "Safeguarding shareholder rights is a cornerstone of DWS stewardship. We strongly support the 'one share, "
            "one vote' principle ensuring fair distribution of voting rights through uniform share classes and "
            "proportional alignment of risk and return. Minority shareholder interests must be protected. Related-party "
            "transactions should be avoided or kept minimal, with arm's-length treatment and board conflict mitigation."
        ),
    ),
    SectionSpec(
        headline="Cross-Cutting Topics: Ethical AI Oversight & Supply Chains",
        section_ref="Section 4 (p. 6)",
        tags=("governance", "ai", "big_tech", "supply_chain"),
        body=(
            "Alongside core Focus Themes, DWS addresses cross-cutting financially material topics including ensuring "
            "the ethical development, deployment, and oversight of artificial intelligence, responsible sourcing of "
            "critical minerals, protecting human rights in supply chains, and strengthening resilience to physical "
            "climate risks."
        ),
    ),
    SectionSpec(
        headline="Focus Theme: Climate Change Position & Expectations",
        section_ref="Section 4 (p. 8-9)",
        tags=("climate", "net_zero", "transition"),
        body=(
            "DWS expects companies exposed to material physical or transition climate risks to disclose risk "
            "management following recognized standards (ISSB, TCFD, or CSRD), establish board-level climate oversight, "
            "integrate climate metrics into executive remuneration, commit to a long-term net-zero pathway with "
            "credible medium- and long-term Scope 1, Scope 2, and material Scope 3 targets, and align CapEx and OpEx "
            "with a credible transition plan. High-emitting oil and gas issuers are additionally expected to maintain "
            "methane management, eliminate routine flaring, and set methane-reduction targets."
        ),
    ),
    SectionSpec(
        headline="Focus Themes: Nature, Human Rights & International Norms",
        section_ref="Section 4 (p. 9-10)",
        tags=("nature", "human_rights", "norms"),
        body=(
            "For Nature, DWS expects companies exposed to natural-capital risks to establish board oversight and "
            "disclose policies and targets. For Human Rights, DWS expects processes to identify, manage, and prevent "
            "salient adverse impacts aligned with the International Bill of Human Rights and ILO Declaration, plus a "
            "public human rights policy. For International Norms (UN Global Compact, ILO, OECD Guidelines), DWS "
            "expects transparent disclosure of incidents, remediation actions, and prevention measures."
        ),
    ),
    SectionSpec(
        headline="Stewardship Governance and Resources",
        section_ref="Section 5 (p. 11)",
        tags=("stewardship", "governance", "resources"),
        body=(
            "The Sustainability & Stewardship Office is responsible for the DWS Stewardship Program and all proxy "
            "voting and engagement processes, procedures, and guidelines. Its Head reports to the COO Investment "
            "Division & Head of Platform Sustainability, who reports to the Chief Investment Officer (CIO). Active "
            "portfolio managers and research analysts collaborate closely with the Office on Focus Themes, "
            "expectations, and company engagements."
        ),
    ),
    SectionSpec(
        headline="Exercising Voting Rights, Proxy Advisors & Securities Lending",
        section_ref="Section 6 (p. 12-13)",
        tags=("voting", "proxy_advisors", "securities_lending", "overrides"),
        body=(
            "DWS exercises voting rights across an annually screened proxy voting universe using the proprietary DWS "
            "Proxy Voting Guidelines (reviewed annually). DWS uses Institutional Shareholder Services Europe Limited "
            "(ISS) and IVOX Glass Lewis GmbH for research, workflow, and implementation support, while all voting "
            "decisions are made by DWS. Deviations from guidelines are discussed by the Sustainability & Stewardship "
            "Office and Active investment platform when company-specific circumstances or engagement outcomes warrant "
            "exceptional treatment. In Active strategies, lent securities are recalled ahead of eligible votes; in "
            "Passive strategies, DWS retains a small unlent holding and recalls full positions only where required. "
            "DWS does not vote shares of Deutsche Bank AG, DWS Group GmbH & Co. KGaA, or DWS funds."
        ),
    ),
    SectionSpec(
        headline="Voting Choice for Institutional Clients",
        section_ref="Section 7 (p. 14)",
        tags=("voting", "voting_choice", "institutional_clients"),
        body=(
            "Institutional clients delegating voting rights for separately managed accounts or German special funds "
            "may apply DWS Proxy Voting Guidelines (default), apply their own bespoke voting guidelines, or develop "
            "custom guidelines with DWS support, subject to operational, regulatory, and fiduciary constraints. Where "
            "client-specific voting guidelines apply, general DWS engagement continues unless clients opt out; DWS "
            "does not run engagement tailored to client-specific voting guidelines."
        ),
    ),
    SectionSpec(
        headline="Engagement Process, Phased Escalation, Conflicts of Interest & Reporting",
        section_ref="Sections 8-10 (p. 15-19)",
        tags=("engagement", "escalation", "conflicts", "reporting", "voice"),
        body=(
            "DWS follows a six-step engagement process: (1) Selection of investee companies by material theme exposure "
            "and portfolio significance; (2) Prioritization of material topics; (3) Constructive dialogue with clear "
            "company-specific objectives; (4) Documentation and evaluation of takeaways; (5) Regular monitoring (at "
            "least annually); and (6) Measuring tangible changes in policies, practices, or disclosures without "
            "claiming sole responsibility for corporate outcomes. Phased escalation measures include voting against "
            "management, formal letters to management or the supervisory board, AGM statements, and senior-leadership "
            "or board meetings. Conflicts of interest are governed under DB Group Code of Conduct and DWS Conflicts "
            "Policy (consistent engagement, no special treatment, and self-voting exclusions). DWS publishes an annual "
            "Stewardship Report, quarterly engagement summaries, AGM questions, and thematic letters."
        ),
    ),
)


def seed_dws_stewardship_library(
    dsn: str | None = None,
    *,
    approved_on: date | None = None,
    review_days: int = 365,
) -> dict[str, int]:
    """Idempotently load DWS Stewardship Statement section Q&As into `rfp_library_entries`."""
    approved = approved_on or date.today()
    review_by = approved + timedelta(days=review_days)
    pairs = build_section_qa_pairs(DWS_STEWARDSHIP_STATEMENT_SECTIONS, approved_on=approved, review_by=review_by)
    inserted, skipped = 0, 0
    with transaction(dsn) as s:
        existing = {
            (row.source_file, row.source_location)
            for row in s.scalars(select(RfpLibraryEntry).where(RfpLibraryEntry.source_file == DWS_SOURCE_FILE))
        }
        for pair in pairs:
            key = (pair["source_file"], pair["source_location"])
            if key in existing:
                skipped += 1
                continue
            s.add(RfpLibraryEntry(**pair))
            inserted += 1
    return {"inserted": inserted, "skipped": skipped, "total": len(pairs)}
