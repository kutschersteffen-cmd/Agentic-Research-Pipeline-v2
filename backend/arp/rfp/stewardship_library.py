"""Cheap, deterministic Q&A builder for the RFP library of the fictitious asset manager AM.

Zero LLM calls: turns each question and approved answer of the AM Stewardship Statement (25 pairs, one or more per
section; the same text as `rfp-am/AM_approved_answers_library.xlsx` in the demo-data repo) into a compliance-ready
`RfpLibraryEntry` row, keyed idempotently by `(source_file, source_location)`. The text is demo data, not an answer any
real firm has approved."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from arp.db.models import RfpLibraryEntry
from arp.db.session import transaction

AM_SOURCE_FILE = "AM Stewardship Statement"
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
    source_file: str = AM_SOURCE_FILE,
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


AM_STEWARDSHIP_STATEMENT_SECTIONS: tuple[SectionSpec, ...] = (
    SectionSpec(
        headline="Introduction",
        section_ref="Q1 (p. 1)",
        tags=('stewardship', 'scope'),
        question="What does stewardship mean for your firm, and what does it cover?",
        body="Our fiduciary responsibility is to act in the best interests of our investors and clients, which includes exercising stewardship on their behalf. Stewardship refers to both the exercise of voting rights by AM and its engagement with corporate issuers of liquid equity and/or debt securities.",
    ),
    SectionSpec(
        headline="Introduction",
        section_ref="Q2 (p. 1)",
        tags=('stewardship', 'scope'),
        question="What are the components of your Stewardship Program?",
        body="The AM Stewardship Program consists of two complementary components. General stewardship activities apply to all in-scope funds and portfolios and cover the identification of financially material risks and opportunities, our Focus Themes, the engagement process and escalation pathways, and the application of the AM Proxy Voting Guidelines. Product-related stewardship activities build on these for certain products by introducing targeted engagement priorities which reflect the product-specific investment strategies.",
    ),
    SectionSpec(
        headline="Introduction",
        section_ref="Q3 (p. 1)",
        tags=('stewardship', 'scope'),
        question="How does your stewardship policy address the Shareholder Rights Directive II (SRD II)?",
        body="SRD II imposes transparency obligations on EU asset managers regarding their stewardship policies, monitoring of investee companies, voting behaviour, management of conflicts of interest, and related disclosures. Our Stewardship Statement and our annual AM Stewardship Report are designed to address those requirements by explaining our approach to engagement and voting, oversight and controls, escalation measures, conflicts management, and disclosure of our activities.",
    ),
    SectionSpec(
        headline="Introduction",
        section_ref="Q4 (p. 2)",
        tags=('stewardship', 'scope'),
        question="Is your stewardship independent from your principal shareholder?",
        body="Yes. As a reflection of our fiduciary duties to clients, AM carries out stewardship independent from any views or interests of its principal shareholder and other group entities.",
    ),
    SectionSpec(
        headline="Our Stewardship Approach",
        section_ref="Q5 (p. 3)",
        tags=('stewardship', 'approach'),
        question="Please describe your overall stewardship approach.",
        body="Our stewardship approach is rooted in our fiduciary responsibility to act in the best interests of our clients with a focus on long-term investing. Through ongoing constructive engagement with boards and/or management, we gain deeper insight into investee companies' operations and strategic direction. Our proxy voting activities complement this work by enabling us to express our views and to hold boards and management accountable.",
    ),
    SectionSpec(
        headline="Our Stewardship Approach",
        section_ref="Q6 (p. 3)",
        tags=('stewardship', 'approach'),
        question="Which principles guide your engagement and voting activities?",
        body="Our engagement and voting activities are guided by five principles: (1) focus on financial materiality; (2) regional and sector context; (3) company assessment and monitoring based on publicly available data and metrics; (4) leveraging AM expertise, with stewardship experts collaborating closely with investment and research professionals; and (5) transparency, by publicly disclosing our stewardship approach, including proxy voting and engagement activities.",
    ),
    SectionSpec(
        headline="Our Stewardship Approach",
        section_ref="Q7 (p. 4)",
        tags=('stewardship', 'approach'),
        question="Do you take part in collaborative engagement or collaborative voting?",
        body="No. While we may participate in certain industry initiatives to make our views on relevant matters known to third-party stakeholders, we make our own decisions on stewardship and do not engage in collaborative voting, coordinated action or joint engagement activities with third-party stakeholders. We vote and engage exclusively in accordance with our own stated policies and procedures.",
    ),
    SectionSpec(
        headline="Identifying Material Risks and Opportunities",
        section_ref="Q8 (p. 5)",
        tags=('stewardship', 'risk'),
        question="How do you identify financially material risks and opportunities?",
        body="We conduct both a top-down and a bottom-up analysis. The top-down thematic analysis identifies issues that impact multiple sectors and regions (our Focus Themes), with our investment, research, sustainability and stewardship teams working collaboratively. In the bottom-up analysis, investee companies are prioritized based on their exposure to the Focus Themes and individually assessed against our expectations, using sustainability reports, direct engagement and publicly available data.",
    ),
    SectionSpec(
        headline="Our Stewardship Focus Themes",
        section_ref="Q9 (p. 6-10)",
        tags=('stewardship', 'focus-themes'),
        question="What are your stewardship Focus Themes?",
        body="Our Focus Themes are Corporate Governance, Climate Change, Nature, Human Rights, and Compliance with International Norms. In addition, we address cross-cutting topics including the responsible sourcing of critical minerals, protecting human rights in supply chains, strengthening resilience to physical climate risks, and ensuring the ethical development, deployment, and oversight of artificial intelligence. The themes are regularly reviewed and new themes are added when new material risks emerge.",
    ),
    SectionSpec(
        headline="Focus Theme: Corporate Governance",
        section_ref="Q10 (p. 6-7)",
        tags=('stewardship', 'governance', 'focus-themes'),
        question="What do you expect from investee companies regarding board composition and independence?",
        body="We expect adequate board composition with sufficient levels of independence, diversity of perspectives and experience. A majority of independent members on boards and committees, as well as independent chairs, are especially important; in exceptional cases a less than majority independent board (33% independent board members) is appropriate when a company has a controlling shareholder or follows regional best practice in emerging markets. We generally favor an independent board chair; where one person holds a combined CEO/chair role, a qualified and strong lead independent director should be in place.",
    ),
    SectionSpec(
        headline="Focus Theme: Corporate Governance",
        section_ref="Q11 (p. 7)",
        tags=('stewardship', 'governance', 'focus-themes'),
        question="How do you assess executive remuneration?",
        body="We rely on four overarching indicators: strategy alignment and long-term orientation; performance-based and ambition; adequateness and proportionality; and transparency and comprehensibility. There should be an appropriate balance between short- and long-term targets. We consider a remuneration policy inappropriately structured if the annual bonus award is larger than the long-term award, whereby at least a three-year performance period is regarded as appropriately long-term.",
    ),
    SectionSpec(
        headline="Focus Theme: Climate Change",
        section_ref="Q12 (p. 8-9)",
        tags=('stewardship', 'climate', 'focus-themes'),
        question="What are your climate-related expectations of investee companies?",
        body="We expect companies exposed to material climate-related risks to provide transparent disclosure following recognized standards such as ISSB, TCFD or CSRD, to establish clear board-level oversight of climate-related matters and to integrate climate-related metrics into executive remuneration. Where appropriate, companies should commit to a long-term net zero pathway, set credible medium and long-term greenhouse gas reduction targets covering Scope 1 and 2 and, where relevant, material Scope 3 emissions, and articulate a credible transition plan. For oil and gas companies, expectations include robust methane management, the elimination of routine flaring and methane-reduction targets.",
    ),
    SectionSpec(
        headline="Focus Theme: Human Rights",
        section_ref="Q13 (p. 10)",
        tags=('stewardship', 'human-rights', 'focus-themes'),
        question="What do you expect from companies on human rights?",
        body="We expect investee companies to implement processes to identify, manage, and prevent adverse human rights impacts that could expose them to material business risks, and provide robust disclosures on these processes. We further expect investee companies to disclose a human rights policy or statement.",
    ),
    SectionSpec(
        headline="Stewardship Governance and Resources",
        section_ref="Q14 (p. 11)",
        tags=('stewardship', 'governance'),
        question="Who is responsible for stewardship within your organisation?",
        body="The Sustainability & Stewardship Office is responsible for our Stewardship Program and all related activities. The Head of the Sustainability & Stewardship Office reports to the COO Investment Division & Head of Platform Sustainability, who in turn reports to the Chief Investment Officer (CIO) and is accountable for all proxy voting and engagement processes and procedures, and the AM voting guidelines. Our Active investment professionals collaborate with the office on focus themes, expectations and engagements.",
    ),
    SectionSpec(
        headline="Exercising Voting Rights",
        section_ref="Q15 (p. 12)",
        tags=('stewardship', 'voting'),
        question="Do you use proxy advisors, and who makes the final voting decision?",
        body="We use Institutional Shareholder Services Europe Limited (ISS) and IVOX Glass Lewis GmbH as proxy voting service providers for research, workflow and implementation support. All voting decisions are made by AM according to our proxy voting guidelines. AM monitors the service providers to ensure service quality and a robust operational set-up.",
    ),
    SectionSpec(
        headline="Exercising Voting Rights",
        section_ref="Q16 (p. 12)",
        tags=('stewardship', 'voting'),
        question="How often are your Proxy Voting Guidelines reviewed?",
        body="AM annually reviews its Proxy Voting Guidelines to reflect changes to regional corporate governance codes, as well as relevant laws and regulations.",
    ),
    SectionSpec(
        headline="Exercising Voting Rights",
        section_ref="Q17 (p. 12)",
        tags=('stewardship', 'voting'),
        question="Do you vote all equity positions?",
        body="No. Each year, AM establishes a proxy voting universe by screening equity positions held in funds and mandates in scope of our proxy voting guidelines. The selection is based on quantitative and qualitative factors, including market relevance, portfolio exposure, and regulatory requirements, so that voting focuses on the most significant holdings. All positions within the universe are voted based on the AM Proxy Voting Guidelines.",
    ),
    SectionSpec(
        headline="Exercising Voting Rights",
        section_ref="Q18 (p. 13)",
        tags=('stewardship', 'voting'),
        question="How do you handle securities lending ahead of shareholder meetings?",
        body="In Active strategies, securities lent as part of the lending program are recalled in time in advance of proxy voting events, enabling AM to vote its entire position for events that meet the pre-established criteria. In Passive strategies, AM does not lend the entire position but retains a small holding to vote; securities are only recalled if a voting item requires the full weight of the holding.",
    ),
    SectionSpec(
        headline="Exercising Voting Rights",
        section_ref="Q19 (p. 13)",
        tags=('stewardship', 'voting'),
        question="Under which circumstances do you not vote?",
        body="Votes will not be cast where legal or regulatory constraints are in place, for example where Power of Attorney is required. Delays in receiving documentation or limitations imposed by custodians may also prevent voting, and fractional shares generally cannot be voted. We will not vote shares of AM's principal shareholder, AM's parent company, or AM funds, except in limited business continuity cases.",
    ),
    SectionSpec(
        headline="Voting Choice",
        section_ref="Q20 (p. 14)",
        tags=('stewardship', 'voting'),
        question="Can institutional clients apply their own voting policy?",
        body="Yes. Institutional investors may apply their own bespoke guidelines, develop custom guidelines with AM support, or apply the AM Proxy Voting Guidelines, which apply by default. Client-specific guidelines are only implemented upon mutual agreement and are subject to operational, regulatory, and fiduciary constraints. Where client-specific voting guidelines are implemented, our general engagement activities continue to apply, and clients may opt out of engagement activities altogether.",
    ),
    SectionSpec(
        headline="Engagement",
        section_ref="Q21 (p. 15-16)",
        tags=('stewardship', 'engagement'),
        question="Please describe your engagement process.",
        body="Our engagement process has six steps: (1) selection of investee companies based on exposure to key material themes, significance in portfolios and potential for improvement; (2) prioritization of engagement topics; (3) engagement dialogue with clear, company-specific objectives; (4) documentation and evaluation; (5) monitoring, typically at least once a year; and (6) measuring progress through tangible changes in company policies, practices, or disclosures.",
    ),
    SectionSpec(
        headline="Engagement",
        section_ref="Q22 (p. 16)",
        tags=('stewardship', 'engagement'),
        question="What escalation measures do you use when engagement is unsuccessful?",
        body="If a company remains unresponsive or fails to address our concerns within a reasonable timeframe, we may escalate. Our escalation strategy is phased and may include exercising voting rights against management proposals; sending formal letters to company management or the supervisory board; making public statements at AGMs; and requesting additional meetings with senior leadership, including the supervisory board. Fixed income instruments offer limited escalation options, as they do not confer voting or AGM participation rights.",
    ),
    SectionSpec(
        headline="Engagement",
        section_ref="Q23 (p. 16-17)",
        tags=('stewardship', 'engagement'),
        question="What is product-related engagement?",
        body="Product-related engagement is targeted engagement aligned with the investment objectives and strategies of relevant AM products. It complements our general stewardship approach by addressing additional topics and expectations, while tailoring the selection of companies, topics, and objectives to the in-scope products. Escalation may include intensified dialogue or the use of voting rights, consistent with our general escalation process.",
    ),
    SectionSpec(
        headline="Managing Conflicts of Interest",
        section_ref="Q24 (p. 18)",
        tags=('stewardship', 'conflicts'),
        question="How do you manage conflicts of interest in stewardship?",
        body="AM and other entities in its group have adopted policies, procedures, and internal controls for the identification, documentation, escalation and management of conflicts of interest, including the Conflicts of Interest Policy and Code of Ethics of AM. Measures include managing all corporate engagements consistently, not giving clients or business partners special treatment, and excluding AM's principal shareholder, AM and any AM funds from the companies whose shares we vote.",
    ),
    SectionSpec(
        headline="Reporting on Stewardship Activities",
        section_ref="Q25 (p. 19)",
        tags=('stewardship', 'reporting'),
        question="How do you report on your stewardship activities?",
        body="We publish the AM Stewardship Report annually, describing our stewardship activities during the prior calendar year. AM also publishes information on engagements conducted during the previous year on its website, including company names, topic and sub-topic, a quarterly engagement report, the questions we asked at investee company AGMs and our most recent thematic engagement letters.",
    ),
)


def seed_am_stewardship_library(
    dsn: str | None = None,
    *,
    approved_on: date | None = None,
    review_days: int = 365,
) -> dict[str, int]:
    """Idempotently load AM Stewardship Statement Q&As into `rfp_library_entries`."""
    approved = approved_on or date.today()
    review_by = approved + timedelta(days=review_days)
    pairs = build_section_qa_pairs(AM_STEWARDSHIP_STATEMENT_SECTIONS, approved_on=approved, review_by=review_by)
    inserted, skipped = 0, 0
    with transaction(dsn) as s:
        existing = {
            (row.source_file, row.source_location)
            for row in s.scalars(select(RfpLibraryEntry).where(RfpLibraryEntry.source_file == AM_SOURCE_FILE))
        }
        for pair in pairs:
            key = (pair["source_file"], pair["source_location"])
            if key in existing:
                skipped += 1
                continue
            s.add(RfpLibraryEntry(**pair))
            inserted += 1
    return {"inserted": inserted, "skipped": skipped, "total": len(pairs)}
