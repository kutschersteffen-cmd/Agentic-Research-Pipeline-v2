"""Broad SEC-grounded seed dataset across 16 cross-sector public issuers.

Populates:
- 8 Economic Value-Chain Ontology nodes & 9 directed edges (incl. diamond paths)
- 16 real issuers (with real SEC CIKs, sectors, equity + corporate bond holdings)
- Multi-year (2023-2025) KPI time-series (WACI, transition plan, board independence, CEO pay)
- DEF 14A & 10-K filing metadata + RLS-scoped research chunks (PUBLIC_STEWARDSHIP + PRIVATE_CREDIT)
- Multi-year (2025 historical + 2026 upcoming) proxy meetings, 48+ resolutions, GovernanceFacts,
  and policy-evaluated VoteRecommendations (recommendation-only!)
- 12 multi-year Engagements across Stages 1-4, STALLED, and ESCALATED with interactions,
  management commitments tied to KPIs, and ESCALATES_TO links to AGM director ballots
- Initial verified StagedActions ready for human review
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.auth import Principal
from stewardos.core.types import (
    ActorRole,
    AudienceScope,
    InteractionType,
    StagedActionType,
)
from stewardos.domains.governance.public import stage_action, write_audit_log
from stewardos.domains.proxy_beacon.public import evaluate_resolution_policy
from stewardos.platform.db.models import (
    CompanyFiling,
    CompanyKPIObservation,
    CompanyNewsEvent,
    CompanySegment,
    CorporateGroup,
    Engagement,
    EngagementCommitment,
    EngagementInteraction,
    GovernanceFact,
    Issuer,
    IssuerValueChainLink,
    PortfolioHolding,
    ProxyMeeting,
    ProxyResolution,
    ResearchChunk,
    Security,
    ThematicUniverse,
    ValueChainEdge,
    ValueChainNode,
    VoteRecommendation,
)

VALUE_CHAIN_NODES = [
    ("VC_CRITICAL_MINERALS", "Critical Minerals & Copper Mining", "UPSTREAM", "Copper, lithium, and rare-earth extraction feeding grid electrification and semiconductors."),
    ("VC_OIL_GAS_UPSTREAM", "Upstream Oil & Gas Production", "UPSTREAM", "Hydrocarbon exploration, LNG liquefaction, and refining infrastructure."),
    ("VC_INDUSTRIAL_GAS_CHEM", "Industrial Gases & Specialty Materials", "MIDSTREAM", "Hydrogen, industrial gases, and wafer-fab specialty chemicals."),
    ("VC_SEMICONDUCTORS", "AI Accelerators & Logic Semiconductors", "MIDSTREAM", "High-performance GPU/ASIC design, EDA, and advanced foundry supply."),
    ("VC_GRID_UTILITIES", "Power Generation & Transmission Grids", "MIDSTREAM", "Regulated electric utilities, renewable generation, and high-voltage grid buildout."),
    ("VC_AI_DATACENTERS", "Hyperscale Cloud & AI Data Centers", "DOWNSTREAM", "Cloud compute, AI model training/inference clusters, and digital platforms."),
    ("VC_INDUSTRIAL_MACHINERY", "Heavy Equipment & Electrification OEMs", "DOWNSTREAM", "Mining haul trucks, power turbines, and construction equipment."),
    ("VC_PROJECT_FINANCE", "Institutional Project & Transition Finance", "ENABLER", "Syndicated credit, tax-equity, and corporate bond underwriting across energy & tech."),
    ("VC_GLOBAL_RETAIL", "Omnichannel Retail & Cold-Chain Logistics", "DOWNSTREAM", "Consumer retail distribution, fleet logistics, and Scope 3 supplier networks."),
]

VALUE_CHAIN_EDGES = [
    ("VC_CRITICAL_MINERALS", "VC_GRID_UTILITIES", "SUPPLIES_TO", 0.80),
    ("VC_CRITICAL_MINERALS", "VC_SEMICONDUCTORS", "SUPPLIES_TO", 0.65),
    ("VC_INDUSTRIAL_GAS_CHEM", "VC_SEMICONDUCTORS", "SUPPLIES_TO", 0.75),
    ("VC_OIL_GAS_UPSTREAM", "VC_GRID_UTILITIES", "SUPPLIES_TO", 0.70),
    ("VC_GRID_UTILITIES", "VC_AI_DATACENTERS", "SUPPLIES_TO", 0.85),
    ("VC_SEMICONDUCTORS", "VC_AI_DATACENTERS", "SUPPLIES_TO", 0.90),
    ("VC_CRITICAL_MINERALS", "VC_INDUSTRIAL_MACHINERY", "SUPPLIES_TO", 0.55),
    ("VC_PROJECT_FINANCE", "VC_OIL_GAS_UPSTREAM", "DEPENDS_ON", 0.60),
    ("VC_PROJECT_FINANCE", "VC_GRID_UTILITIES", "DEPENDS_ON", 0.70),
    ("VC_GRID_UTILITIES", "VC_GLOBAL_RETAIL", "SUPPLIES_TO", 0.45),
]

# (name, ticker, cik, lei, sector, industry, mcap_m, eq_aum_m, bond_aum_m, vc_links, kpis)
ISSUERS_SPEC = [
    (
        "Exxon Mobil Corporation", "XOM", "0000034088", "54930062K3W28X428419",
        "Energy", "Integrated Oil & Gas", 510000, 145.0, 42.0,
        [("VC_OIL_GAS_UPSTREAM", "PRIMARY_PRODUCER", 0.88, 0.96, "ANALYST_VERIFIED")],
        {"waci": [410, 392, 378], "tp": [28, 32, 36], "indep": 84.6, "pay_ratio": 2.9, "prior_sop": 91.2, "boards": 2, "auditor_yrs": 90, "non_audit": 18.0},
    ),
    (
        "Chevron Corporation", "CVX", "0000093410", "5493003N1S1V5K2P3A11",
        "Energy", "Integrated Oil & Gas", 295000, 98.0, 35.0,
        [("VC_OIL_GAS_UPSTREAM", "PRIMARY_PRODUCER", 0.85, 0.95, "ANALYST_VERIFIED")],
        {"waci": [385, 368, 355], "tp": [34, 38, 41], "indep": 91.7, "pay_ratio": 2.4, "prior_sop": 93.4, "boards": 2, "auditor_yrs": 88, "non_audit": 14.0},
    ),
    (
        "NextEra Energy Inc.", "NEE", "0000753308", "5493008L2T5S9A1X7701",
        "Utilities", "Electric Utilities", 162000, 112.0, 58.0,
        [("VC_GRID_UTILITIES", "PRIMARY_PRODUCER", 0.92, 0.97, "ANALYST_VERIFIED")],
        {"waci": [340, 295, 252], "tp": [68, 74, 81], "indep": 90.0, "pay_ratio": 1.8, "prior_sop": 94.1, "boards": 2, "auditor_yrs": 42, "non_audit": 12.0},
    ),
    (
        "Duke Energy Corporation", "DUK", "0001326160", "5493004M8K2L1C9P8812",
        "Utilities", "Electric Utilities", 92000, 64.0, 48.0,
        [("VC_GRID_UTILITIES", "PRIMARY_PRODUCER", 0.90, 0.94, "ANALYST_VERIFIED")],
        {"waci": [560, 535, 512], "tp": [39, 42, 44], "indep": 85.7, "pay_ratio": 1.6, "prior_sop": 92.0, "boards": 5, "auditor_yrs": 55, "non_audit": 15.0},
    ),
    (
        "Microsoft Corporation", "MSFT", "0000789019", "INR2EJN1ERAN0W5ZP974",
        "Information Technology", "Systems Software", 3150000, 285.0, 65.0,
        [("VC_AI_DATACENTERS", "PRIMARY_PRODUCER", 0.62, 0.95, "ANALYST_VERIFIED")],
        {"waci": [18, 22, 26], "tp": [76, 78, 79], "indep": 91.7, "pay_ratio": 2.7, "prior_sop": 88.5, "boards": 2, "auditor_yrs": 41, "non_audit": 11.0},
    ),
    (
        "NVIDIA Corporation", "NVDA", "0001045810", "549300S4KLFTLO7GSQ80",
        "Information Technology", "Semiconductors", 3280000, 260.0, 18.0,
        [("VC_SEMICONDUCTORS", "PRIMARY_PRODUCER", 0.89, 0.98, "ANALYST_VERIFIED")],
        {"waci": [14, 12, 11], "tp": [52, 56, 61], "indep": 92.3, "pay_ratio": 1.9, "prior_sop": 91.8, "boards": 3, "auditor_yrs": 21, "non_audit": 9.0},
    ),
    (
        "Apple Inc.", "AAPL", "0000320193", "HWUPKR0MPOU8FGXBT394",
        "Information Technology", "Technology Hardware", 3420000, 240.0, 52.0,
        [("VC_SEMICONDUCTORS", "OFFTAKER", 0.35, 0.86, "ANALYST_VERIFIED"), ("VC_AI_DATACENTERS", "ENABLER", 0.22, 0.78, "AUTO_PROPOSED")],
        {"waci": [9, 8, 7], "tp": [80, 84, 87], "indep": 87.5, "pay_ratio": 2.1, "prior_sop": 92.6, "boards": 2, "auditor_yrs": 16, "non_audit": 10.0},
    ),
    (
        "Amazon.com Inc.", "AMZN", "0001018724", "ZXTILKJKG63JELOEG630",
        "Consumer Discretionary", "Broadline Retail & Cloud", 2180000, 195.0, 44.0,
        [("VC_AI_DATACENTERS", "PRIMARY_PRODUCER", 0.42, 0.94, "ANALYST_VERIFIED"), ("VC_GLOBAL_RETAIL", "PRIMARY_PRODUCER", 0.54, 0.95, "ANALYST_VERIFIED")],
        {"waci": [48, 45, 43], "tp": [54, 58, 60], "indep": 83.3, "pay_ratio": 2.8, "prior_sop": 67.4, "boards": 3, "auditor_yrs": 28, "non_audit": 16.0},
    ),
    (
        "Meta Platforms Inc.", "META", "0001326801", "BQ4BKCS1HXDV9TTTTTTTT"[0:20],
        "Communication Services", "Interactive Media", 1540000, 148.0, 22.0,
        [("VC_AI_DATACENTERS", "PRIMARY_PRODUCER", 0.78, 0.91, "ANALYST_VERIFIED")],
        {"waci": [22, 24, 27], "tp": [58, 61, 63], "indep": 46.2, "pay_ratio": 2.3, "prior_sop": 81.0, "boards": 2, "auditor_yrs": 18, "non_audit": 14.0},
    ),
    (
        "JPMorgan Chase & Co.", "JPM", "0000019617", "8I5DZWZKVSZI1NUHU748",
        "Financials", "Diversified Banks", 680000, 175.0, 88.0,
        [("VC_PROJECT_FINANCE", "ENABLER", 0.68, 0.92, "ANALYST_VERIFIED")],
        {"waci": [185, 174, 166], "tp": [44, 46, 48], "indep": 91.7, "pay_ratio": 2.6, "prior_sop": 90.4, "boards": 2, "auditor_yrs": 59, "non_audit": 19.0},
    ),
    (
        "Bank of America Corporation", "BAC", "0000070858", "9DJT3UXIJIZJI4WXO774",
        "Financials", "Diversified Banks", 360000, 118.0, 74.0,
        [("VC_PROJECT_FINANCE", "ENABLER", 0.61, 0.89, "ANALYST_VERIFIED")],
        {"waci": [162, 150, 141], "tp": [48, 52, 55], "indep": 92.9, "pay_ratio": 2.1, "prior_sop": 91.1, "boards": 2, "auditor_yrs": 64, "non_audit": 17.0},
    ),
    (
        "Caterpillar Inc.", "CAT", "0000018230", "5493007L4F9J3K2M1199",
        "Industrials", "Construction & Mining Machinery", 192000, 86.0, 31.0,
        [("VC_INDUSTRIAL_MACHINERY", "PRIMARY_PRODUCER", 0.84, 0.93, "ANALYST_VERIFIED")],
        {"waci": [78, 73, 69], "tp": [41, 45, 47], "indep": 90.9, "pay_ratio": 2.2, "prior_sop": 92.8, "boards": 5, "auditor_yrs": 99, "non_audit": 52.0},
    ),
    (
        "Linde plc", "LIN", "0001707925", "5493001K7X2Y8Z9W6622",
        "Materials", "Industrial Gases", 225000, 94.0, 29.0,
        [("VC_INDUSTRIAL_GAS_CHEM", "PRIMARY_PRODUCER", 0.91, 0.95, "ANALYST_VERIFIED")],
        {"waci": [520, 488, 452], "tp": [62, 67, 72], "indep": 90.0, "pay_ratio": 1.9, "prior_sop": 93.7, "boards": 2, "auditor_yrs": 31, "non_audit": 13.0},
    ),
    (
        "Freeport-McMoRan Inc.", "FCX", "0000831259", "5493002R5T6Y7U8I4409",
        "Materials", "Copper Mining", 68000, 59.0, 26.0,
        [("VC_CRITICAL_MINERALS", "PRIMARY_PRODUCER", 0.94, 0.97, "ANALYST_VERIFIED")],
        {"waci": [445, 428, 412], "tp": [43, 47, 51], "indep": 88.9, "pay_ratio": 2.3, "prior_sop": 89.2, "boards": 2, "auditor_yrs": 23, "non_audit": 11.0},
    ),
    (
        "Eli Lilly and Company", "LLY", "0000059478", "5493009P3Q4R5S6T7788",
        "Health Care", "Pharmaceuticals", 790000, 134.0, 24.0,
        [("VC_GLOBAL_RETAIL", "SUPPLIER", 0.25, 0.72, "AUTO_PROPOSED")],
        {"waci": [28, 25, 22], "tp": [64, 69, 74], "indep": 92.3, "pay_ratio": 2.0, "prior_sop": 95.1, "boards": 2, "auditor_yrs": 85, "non_audit": 16.0},
    ),
    (
        "Walmart Inc.", "WMT", "0000104169", "5493008V9W1X2Y3Z5501",
        "Consumer Staples", "Consumer Staples Merchandise Retail", 690000, 128.0, 38.0,
        [("VC_GLOBAL_RETAIL", "PRIMARY_PRODUCER", 0.93, 0.96, "ANALYST_VERIFIED")],
        {"waci": [35, 32, 29], "tp": [66, 71, 75], "indep": 72.7, "pay_ratio": 2.2, "prior_sop": 94.0, "boards": 2, "auditor_yrs": 56, "non_audit": 12.0},
    ),
]


def seed_database(session: Session) -> dict[str, int]:
    """Idempotently populate StewardOS with broad SEC-grounded stewardship records."""
    existing = session.scalar(select(Issuer.id).limit(1))
    if existing is not None:
        return {"status": 0, "issuers": len(session.scalars(select(Issuer.id)).all())}

    # 1. Value Chain Ontology
    vc_by_code: dict[str, ValueChainNode] = {}
    for code, name, stage, desc in VALUE_CHAIN_NODES:
        node = ValueChainNode(node_code=code, name=name, stage=stage, description=desc)
        session.add(node)
        vc_by_code[code] = node
    session.flush()

    for src, dst, etype, crit in VALUE_CHAIN_EDGES:
        session.add(
            ValueChainEdge(
                source_node_id=vc_by_code[src].id,
                target_node_id=vc_by_code[dst].id,
                edge_type=etype,
                criticality_score=crit,
            )
        )

    # 2. Issuers, Holdings, KPIs, Filings, Chunks
    issuers_by_ticker: dict[str, Issuer] = {}
    public_chunk_by_ticker: dict[str, ResearchChunk] = {}
    resolutions_created = 0
    engagements_created = 0

    for (
        name, ticker, cik, lei, sector, industry, mcap_m, eq_m, bond_m, vc_links, kpis
    ) in ISSUERS_SPEC:
        grp = CorporateGroup(
            name=name, ultimate_lei=lei, headquarters_country="USA",
            gics_sector=sector, gics_industry=industry,
        )
        session.add(grp)
        session.flush()

        iss = Issuer(
            corporate_group_id=grp.id, name=name, ticker=ticker, cik=cik, lei=lei,
            country="USA", sector=sector, industry=industry, market_cap_usd_m=mcap_m,
            arp_company_id=f"arp_{ticker.lower()}",
        )
        session.add(iss)
        session.flush()
        issuers_by_ticker[ticker] = iss

        # Equity + Corporate Bond holdings (consolidated equity & credit exposure)
        eq_sec = Security(
            issuer_id=iss.id, isin=f"US{cik[-8:]}10", asset_class="EQUITY",
            description=f"{name} Common Stock",
        )
        bd_sec = Security(
            issuer_id=iss.id, isin=f"US{cik[-8:]}AA", asset_class="CORPORATE_BOND",
            description=f"{name} 4.75% Senior Notes 2031",
        )
        session.add_all([eq_sec, bd_sec])
        session.flush()

        session.add_all([
            PortfolioHolding(
                portfolio_id="GLOBAL_CORE_EQ", portfolio_name="Global Core Equity Fund",
                security_id=eq_sec.id, as_of_date=date(2026, 12, 10),
                market_value_usd=eq_m * 1_000_000, weight_pct=round(eq_m / 24.0, 2),
                shares_or_par=round(eq_m * 8000, 0),
            ),
            PortfolioHolding(
                portfolio_id="IG_CREDIT_OPP", portfolio_name="Investment Grade Credit Fund",
                security_id=bd_sec.id, as_of_date=date(2026, 12, 10),
                market_value_usd=bond_m * 1_000_000, weight_pct=round(bond_m / 9.0, 2),
                shares_or_par=round(bond_m * 1_000_000, 0),
            ),
        ])

        # Value-Chain links
        for vc_code, role, rev_share, conf, status in vc_links:
            session.add(
                IssuerValueChainLink(
                    issuer_id=iss.id,
                    vc_node_id=vc_by_code[vc_code].id,
                    role=role,
                    revenue_share_est=rev_share,
                    confidence_score=conf,
                    status=status,
                    verified_by="elena.rossi@stewardos.local" if status == "ANALYST_VERIFIED" else None,
                    quote_evidence=f"FY2025 Form 10-K Item 1 segment disclosures confirm {int(rev_share*100)}% revenue exposure to {vc_by_code[vc_code].name}.",
                )
            )

        # Multi-year KPI time-series (2023, 2024, 2025)
        for idx, yr in enumerate([2023, 2024, 2025]):
            session.add_all([
                CompanyKPIObservation(
                    issuer_id=iss.id,
                    kpi_code="carbon_intensity_tco2e_per_musd",
                    kpi_label="Scope 1+2 Carbon Intensity",
                    unit="tCO2e/$M",
                    value_numeric=float(kpis["waci"][idx]),
                    peer_median=float(kpis["waci"][idx]) * 0.92,
                    period_end=date(yr, 12, 31),
                    source_filing_ref=f"SEC Form 10-K FY{yr} / Sustainability Report",
                ),
                CompanyKPIObservation(
                    issuer_id=iss.id,
                    kpi_code="transition_plan_score",
                    kpi_label="Transition Plan Walk-vs-Talk Score",
                    unit="score_0_100",
                    value_numeric=float(kpis["tp"][idx]),
                    peer_median=55.0,
                    period_end=date(yr, 12, 31),
                    source_filing_ref=f"ARPv2 Transition Assessment FY{yr}",
                ),
            ])
        session.add_all([
            CompanyKPIObservation(
                issuer_id=iss.id, kpi_code="board_independence_pct",
                kpi_label="Independent Directors Share", unit="%",
                value_numeric=float(kpis["indep"]), peer_median=85.0,
                period_end=date(2026, 4, 15), source_filing_ref="SEC DEF 14A 2026",
            ),
            CompanyKPIObservation(
                issuer_id=iss.id, kpi_code="ceo_pay_vs_peer_ratio",
                kpi_label="CEO Pay vs Peer Median", unit="x",
                value_numeric=float(kpis["pay_ratio"]), peer_median=1.0,
                period_end=date(2026, 4, 15), source_filing_ref="SEC DEF 14A 2026",
            ),
            CompanyKPIObservation(
                issuer_id=iss.id, kpi_code="revenue_usd_m",
                kpi_label="Annual Revenue", unit="$M",
                value_numeric=round(mcap_m * 0.28, 0), peer_median=round(mcap_m * 0.25, 0),
                period_end=date(2025, 12, 31), source_filing_ref="SEC Form 10-K FY2025",
            ),
            CompanyKPIObservation(
                issuer_id=iss.id, kpi_code="ebitda_margin_pct",
                kpi_label="EBITDA Margin", unit="%",
                value_numeric=round(24.0 + (kpis["tp"][-1] % 15), 1), peer_median=26.5,
                period_end=date(2025, 12, 31), source_filing_ref="SEC Form 10-K FY2025",
            ),
            CompanyKPIObservation(
                issuer_id=iss.id, kpi_code="financed_emissions_tco2e",
                kpi_label="Portfolio Financed Emissions", unit="tCO2e",
                value_numeric=round((eq_m + bond_m) * float(kpis["waci"][-1]) * 0.85, 1),
                peer_median=18500.0,
                period_end=date(2025, 12, 31), source_filing_ref="PCAF Financed Emissions Ledger FY2025",
            ),
        ])

        # Business Model Segments (10-K Item 1)
        rev_total = round(mcap_m * 0.28, 0)
        seg1_share = round(vc_links[0][2] * 100.0, 1)
        seg2_share = round(max(5.0, 100.0 - seg1_share), 1)
        session.add_all([
            CompanySegment(
                issuer_id=iss.id,
                segment_name=f"Core {vc_by_code[vc_links[0][0]].name}",
                revenue_usd_m=round(rev_total * seg1_share / 100.0, 1),
                revenue_share_pct=seg1_share,
                operating_margin_pct=round(22.0 + (kpis["tp"][-1] % 12), 1),
                fiscal_year=2025,
            ),
            CompanySegment(
                issuer_id=iss.id,
                segment_name=f"{industry} Services & Adjacent Operations",
                revenue_usd_m=round(rev_total * seg2_share / 100.0, 1),
                revenue_share_pct=seg2_share,
                operating_margin_pct=round(16.5 + (kpis["indep"] % 8), 1),
                fiscal_year=2025,
            ),
        ])

        # Recent News & Corporate/ESG Events
        session.add_all([
            CompanyNewsEvent(
                issuer_id=iss.id,
                event_date=date(2026, 11, 28),
                category="ESG",
                sentiment="POSITIVE" if kpis["tp"][-1] >= 60 else "NEGATIVE",
                headline=(
                    f"{name} updates FY2026 transition capex roadmap; carbon intensity at {kpis['waci'][-1]} tCO2e/$M."
                    if kpis["tp"][-1] >= 60
                    else f"Institutional investors flag transition capex gap at {name} ahead of 2026 AGM."
                ),
                source="SEC Form 8-K / Stewardship Wire",
            ),
            CompanyNewsEvent(
                issuer_id=iss.id,
                event_date=date(2026, 11, 12),
                category="GOVERNANCE",
                sentiment="NEGATIVE" if (kpis["pay_ratio"] > 2.5 or kpis["boards"] > 4) else "NEUTRAL",
                headline=(
                    f"Proxy review highlights executive pay ({kpis['pay_ratio']}x peer median) & board oversight at {name}."
                    if (kpis["pay_ratio"] > 2.5 or kpis["boards"] > 4)
                    else f"{name} files 2026 DEF 14A proxy notice with {kpis['indep']}% independent board slate."
                ),
                source="SEC EDGAR DEF 14A Alert",
            ),
        ])

        # SEC Filings (DEF 14A + 10-K)
        def14a = CompanyFiling(
            issuer_id=iss.id, form_type="DEF 14A",
            accession_number=f"{cik}-26-000142", filing_date=date(2026, 4, 10),
            fiscal_year=2026,
            source_url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=DEF+14A",
            title=f"{name} 2026 Definitive Proxy Statement (DEF 14A)",
        )
        tenk = CompanyFiling(
            issuer_id=iss.id, form_type="10-K",
            accession_number=f"{cik}-26-000010", filing_date=date(2026, 2, 24),
            fiscal_year=2025,
            source_url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K",
            title=f"{name} FY2025 Annual Report (Form 10-K)",
        )
        session.add_all([def14a, tenk])
        session.flush()

        # Public & Private-Credit Research Chunks (tests Chinese Walls!)
        pub_chunk = ResearchChunk(
            issuer_id=iss.id, filing_id=def14a.id,
            vc_node_ids_json=[vc_by_code[vc_links[0][0]].id],
            access_scope=AudienceScope.PUBLIC_STEWARDSHIP.value,
            doc_type="DEF_14A_GOVERNANCE", page_ref="pp. 18-24",
            content=(
                f"{name} 2026 DEF 14A discloses {kpis['indep']}% independent directors, "
                f"CEO total compensation at {kpis['pay_ratio']}x peer median (prior Say-on-Pay support "
                f"{kpis['prior_sop']}%), auditor tenure {kpis['auditor_yrs']} years with "
                f"{kpis['non_audit']}% non-audit fees. Transition plan score {kpis['tp'][-1]}/100."
            ),
        )
        tenk_chunk = ResearchChunk(
            issuer_id=iss.id, filing_id=tenk.id,
            vc_node_ids_json=[vc_by_code[vc_links[0][0]].id],
            access_scope=AudienceScope.PUBLIC_STEWARDSHIP.value,
            doc_type="FORM_10K_TRANSITION", page_ref="Item 1A & 7",
            content=(
                f"{name} FY2025 10-K reports Scope 1+2 carbon intensity of {kpis['waci'][-1]} "
                f"tCO2e/$M revenue (down from {kpis['waci'][0]} in FY2023) and outlines capital "
                f"allocation priorities across {industry}."
            ),
        )
        priv_chunk = ResearchChunk(
            issuer_id=iss.id, filing_id=None,
            vc_node_ids_json=[vc_by_code[vc_links[0][0]].id],
            access_scope=AudienceScope.PRIVATE_CREDIT.value,
            doc_type="PRIVATE_CREDIT_MEMO", page_ref="Confidential Covenant Annex",
            content=(
                f"[PRIVATE CREDIT WALL] Confidential refinancing covenant discussion for {name} "
                f"revolving credit facility; non-public debt pricing spread."
            ),
        )
        session.add_all([pub_chunk, tenk_chunk, priv_chunk])
        session.flush()
        public_chunk_by_ticker[ticker] = pub_chunk

        # 3. Engagements (for 12 priority issuers)
        eng_id_for_escalation: str | None = None
        if ticker in {"XOM", "CVX", "DUK", "MSFT", "AMZN", "META", "JPM", "BAC", "CAT", "LIN", "FCX", "WMT"}:
            stage_map = {
                "XOM": ("ESCALATED", True, date(2025, 11, 15), date(2026, 12, 18), "Pre-AGM Board Chair escalation call on audited net-zero capex."),
                "DUK": ("STALLED", True, date(2026, 2, 10), date(2026, 12, 19), "Follow-up on coal retirement timeline & nominee overboarding."),
                "JPM": ("STALLED", True, date(2026, 3, 1), date(2026, 12, 21), "Review financed-emissions intensity targets across energy book."),
                "AMZN": ("STAGE_2_ACKNOWLEDGED", False, date(2026, 10, 12), date(2026, 12, 22), "Data center clean-power PPA & executive pay alignment dialogue."),
                "META": ("STAGE_2_ACKNOWLEDGED", False, date(2026, 9, 22), None, None),
                "CVX": ("STAGE_2_ACKNOWLEDGED", False, date(2026, 10, 28), date(2026, 12, 23), "Methane intensity verification & Scope 3 disclosure review."),
                "CAT": ("STAGE_3_STRATEGY_COMMITTED", False, date(2026, 11, 4), None, None),
                "FCX": ("STAGE_3_STRATEGY_COMMITTED", False, date(2026, 11, 18), None, None),
                "BAC": ("STAGE_3_STRATEGY_COMMITTED", False, date(2026, 10, 5), None, None),
                "MSFT": ("STAGE_3_STRATEGY_COMMITTED", False, date(2026, 11, 20), date(2026, 12, 20), "Grid decarbonization & AI governance audit milestone check-in."),
                "LIN": ("CLOSED", False, date(2026, 11, 29), None, None),
                "WMT": ("CLOSED", False, date(2026, 11, 25), None, None),
            }
            st, esc, last_act, next_dt, next_agenda = stage_map[ticker]
            prog = (
                "Net-Zero Heavy Emitters Program"
                if sector in {"Energy", "Utilities", "Materials"}
                else (
                    "AI & Digital Governance Program"
                    if sector in {"Information Technology", "Communication Services"}
                    else "Financed Emissions & Board Oversight Program"
                )
            )
            eng = Engagement(
                issuer_id=iss.id,
                vc_node_id=vc_by_code[vc_links[0][0]].id,
                theme=(
                    "Net-Zero Capex & Methane Alignment" if sector in {"Energy", "Utilities", "Materials"}
                    else ("AI Governance & Grid Power Procurement" if sector in {"Information Technology", "Communication Services"}
                          else "Financed Emissions & Board Oversight")
                ),
                thematic_program=prog,
                selection_rationale=(
                    f"Selected under {prog}: consolidated AUM ${eq_m + bond_m:.0f}M, "
                    f"carbon intensity {kpis['waci'][-1]} tCO2e/$M, transition score {kpis['tp'][-1]}/100."
                ),
                objective=(
                    f"Secure verifiable medium-term targets and capex alignment at {name} "
                    f"backed by board-level KPI accountability."
                ),
                stage=st,
                lead_analyst="elena.rossi@stewardos.local",
                priority_tier="TIER_1" if eq_m + bond_m >= 120 else "TIER_2",
                opened_date=date(2024, 6, 15),
                last_activity_date=last_act,
                next_scheduled_date=next_dt,
                next_scheduled_agenda=next_agenda,
                target_resolution_category="DIRECTOR_ELECTION" if esc else "CLIMATE_TRANSITION",
                escalation_triggered=esc,
            )
            session.add(eng)
            session.flush()
            engagements_created += 1
            if esc:
                eng_id_for_escalation = eng.id

            session.add_all([
                EngagementInteraction(
                    engagement_id=eng.id,
                    interaction_type=InteractionType.OUTREACH_LETTER.value,
                    interaction_date=date(2025, 3, 12),
                    counterparties="VP Investor Relations, Corporate Secretary",
                    summary=f"Sent formal stewardship expectations letter ahead of {name} AGM outlining KPI milestones.",
                    cited_chunk_ids_json=[pub_chunk.id],
                    recorded_by="elena.rossi@stewardos.local",
                ),
                EngagementInteraction(
                    engagement_id=eng.id,
                    interaction_type=InteractionType.MANAGEMENT_CALL.value,
                    interaction_date=last_act,
                    counterparties="CFO, Head of Sustainability, Lead Independent Director",
                    summary=(
                        f"Reviewed FY2025 10-K trajectory (carbon intensity {kpis['waci'][-1]} tCO2e/$M, "
                        f"transition score {kpis['tp'][-1]}/100). "
                        + ("Management declined to commit to Scope 3/capex milestones; flagged for AGM escalation."
                           if esc else "Management confirmed roadmap milestones and quarterly disclosure cadence.")
                    ),
                    cited_chunk_ids_json=[pub_chunk.id, tenk_chunk.id],
                    recorded_by="elena.rossi@stewardos.local",
                ),
            ])
            session.add(
                EngagementCommitment(
                    engagement_id=eng.id,
                    description="Improve transition plan score to >= 60 and disclose audited FY2026 capex breakdown.",
                    company_owner="Chief Financial Officer",
                    due_date=date(2026, 12, 31),
                    status="MISSED" if esc else ("MET" if st == "STAGE_4_DEMONSTRATED_OUTCOME" else "IN_PROGRESS"),
                    linked_kpi_code="transition_plan_score",
                    target_value=60.0,
                    evidence_chunk_id=tenk_chunk.id,
                )
            )

        # 4. Proxy Meetings (2026 Upcoming AGM) + Resolutions + GovernanceFacts + Policy Eval
        meeting = ProxyMeeting(
            issuer_id=iss.id,
            meeting_type="AGM",
            meeting_date=date(2026, 12, 28),
            vote_deadline=datetime.now(timezone.utc) + timedelta(days=14),
            filing_id=def14a.id,
            fiscal_year=2026,
            status="UPCOMING",
        )
        session.add(meeting)
        session.flush()

        # Shared board/meeting facts
        session.add_all([
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=None,
                fact_code="board_independence_pct", fact_label="Board Independence (%)",
                value_numeric=float(kpis["indep"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"DEF 14A confirms {kpis['indep']}% independent directors on the board.",
            ),
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=None,
                fact_code="transition_plan_score", fact_label="Transition Plan Score",
                value_numeric=float(kpis["tp"][-1]), source_chunk_id=tenk_chunk.id,
                verbatim_quote=f"Evaluated transition plan score: {kpis['tp'][-1]}/100.",
            ),
        ])

        # Resolution 1: Election of Board Chair / Lead Director
        r1 = ProxyResolution(
            meeting_id=meeting.id, ballot_number="1a",
            title=f"Elect Board Chair / Lead Director — {name}",
            category="DIRECTOR_ELECTION", proponent="MANAGEMENT",
            management_rec="FOR", advisor_rec="AGAINST" if (kpis["boards"] > 4 or kpis["indep"] < 50) else "FOR",
            is_contentious=bool(kpis["boards"] > 4 or kpis["indep"] < 50 or eng_id_for_escalation),
            escalated_from_engagement_id=eng_id_for_escalation,
        )
        # Resolution 2: Say-on-Pay
        r2 = ProxyResolution(
            meeting_id=meeting.id, ballot_number="2",
            title=f"Advisory Vote to Approve Named Executive Officer Compensation (Say-on-Pay) — {name}",
            category="SAY_ON_PAY", proponent="MANAGEMENT",
            management_rec="FOR", advisor_rec="AGAINST" if (kpis["pay_ratio"] > 2.5 or kpis["prior_sop"] < 70) else "FOR",
            is_contentious=bool(kpis["pay_ratio"] > 2.5 or kpis["prior_sop"] < 70),
        )
        # Resolution 3: Auditor Ratification
        r3 = ProxyResolution(
            meeting_id=meeting.id, ballot_number="3",
            title=f"Ratify Appointment of Independent Registered Public Accounting Firm — {name}",
            category="AUDITOR_RATIFICATION", proponent="MANAGEMENT",
            management_rec="FOR", advisor_rec="FOR",
            is_contentious=bool(kpis["auditor_yrs"] > 20 and kpis["non_audit"] > 50),
        )
        # Resolution 4: Shareholder Proposal (Climate or AI/Lobbying Transparency)
        is_climate = sector in {"Energy", "Utilities", "Financials", "Industrials", "Materials"}
        r4 = ProxyResolution(
            meeting_id=meeting.id, ballot_number="4",
            title=(
                f"Shareholder Proposal: Report on Audited Net-Zero Capital Expenditure Alignment — {name}"
                if is_climate
                else f"Shareholder Proposal: Independent Audit of AI Governance & Political Lobbying — {name}"
            ),
            category="CLIMATE_TRANSITION" if is_climate else "HUMAN_CAPITAL_AI",
            proponent="SHAREHOLDER", management_rec="AGAINST",
            advisor_rec="FOR" if kpis["tp"][-1] < 50 else "AGAINST",
            is_contentious=True,
        )
        session.add_all([r1, r2, r3, r4])
        session.flush()
        resolutions_created += 4

        session.add_all([
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=r1.id,
                fact_code="director_public_boards", fact_label="Nominee Public Board Mandates",
                value_numeric=float(kpis["boards"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"Nominee biography in DEF 14A lists {kpis['boards']} active public company boards.",
            ),
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=r2.id,
                fact_code="ceo_pay_vs_peer_ratio", fact_label="CEO Pay vs Peer Median",
                value_numeric=float(kpis["pay_ratio"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"Summary Compensation Table total pay equals {kpis['pay_ratio']}x peer group median.",
            ),
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=r2.id,
                fact_code="prior_say_on_pay_support_pct", fact_label="Prior Year Say-on-Pay Support (%)",
                value_numeric=float(kpis["prior_sop"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"Prior AGM Form 8-K reported {kpis['prior_sop']}% support for Say-on-Pay.",
            ),
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=r3.id,
                fact_code="auditor_tenure_years", fact_label="External Auditor Tenure (Years)",
                value_numeric=float(kpis["auditor_yrs"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"Audit Committee report notes auditor tenure of {kpis['auditor_yrs']} consecutive years.",
            ),
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=r3.id,
                fact_code="non_audit_fee_pct", fact_label="Non-Audit Fees Share (%)",
                value_numeric=float(kpis["non_audit"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"Principal Accountant Fees table shows {kpis['non_audit']}% non-audit fees.",
            ),
            GovernanceFact(
                meeting_id=meeting.id, resolution_id=r4.id,
                fact_code="disclosure_gap", fact_label="Material Disclosure Gap Identified",
                value_bool=bool(ticker in {"META", "AMZN", "MSFT"}),
                source_chunk_id=pub_chunk.id,
                verbatim_quote="Proxy review identified material transparency gap relative to house stewardship standards.",
            ),
        ])
        session.flush()

        for res in (r1, r2, r3, r4):
            evaluate_resolution_policy(session, res.id)

        # Historical FY2025 AGM Meeting (for historical voting record & What-If Simulator)
        hist_meeting = ProxyMeeting(
            issuer_id=iss.id,
            meeting_type="AGM",
            meeting_date=date(2025, 5, 22),
            vote_deadline=datetime(2025, 5, 19, 17, 0, tzinfo=timezone.utc),
            filing_id=def14a.id,
            fiscal_year=2025,
            status="COMPLETED",
        )
        session.add(hist_meeting)
        session.flush()
        hr1 = ProxyResolution(
            meeting_id=hist_meeting.id, ballot_number="1a",
            title=f"Elect Board Chair (FY2025) — {name}",
            category="DIRECTOR_ELECTION", proponent="MANAGEMENT",
            management_rec="FOR", advisor_rec="FOR", is_contentious=bool(kpis["boards"] > 4),
        )
        hr2 = ProxyResolution(
            meeting_id=hist_meeting.id, ballot_number="2",
            title=f"Advisory Vote on Executive Compensation (FY2025) — {name}",
            category="SAY_ON_PAY", proponent="MANAGEMENT",
            management_rec="FOR", advisor_rec="AGAINST" if kpis["pay_ratio"] > 2.5 else "FOR",
            is_contentious=bool(kpis["pay_ratio"] > 2.5),
        )
        session.add_all([hr1, hr2])
        session.flush()
        session.add_all([
            GovernanceFact(
                meeting_id=hist_meeting.id, resolution_id=hr1.id,
                fact_code="director_public_boards", fact_label="FY2025 Nominee Boards",
                value_numeric=float(kpis["boards"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"FY2025 DEF 14A listed {kpis['boards']} active public boards.",
            ),
            GovernanceFact(
                meeting_id=hist_meeting.id, resolution_id=None,
                fact_code="board_independence_pct", fact_label="FY2025 Board Independence (%)",
                value_numeric=float(kpis["indep"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"FY2025 DEF 14A reported {kpis['indep']}% independent directors.",
            ),
            GovernanceFact(
                meeting_id=hist_meeting.id, resolution_id=hr2.id,
                fact_code="ceo_pay_vs_peer_ratio", fact_label="FY2025 CEO Pay Ratio",
                value_numeric=float(kpis["pay_ratio"]), source_chunk_id=pub_chunk.id,
                verbatim_quote=f"FY2025 DEF 14A executive pay equaled {kpis['pay_ratio']}x peer median.",
            ),
        ])
        session.flush()
        for hres in (hr1, hr2):
            evaluate_resolution_policy(session, hres.id)
            hrec = session.scalar(
                select(VoteRecommendation).where(VoteRecommendation.resolution_id == hres.id)
            )
            if hrec is not None:
                hrec.status = "APPROVED_RECOMMENDATION"
                hrec.approved_by = "sarah.lindqvist@stewardos.local"

    # Pre-seeded Saved Thematic Universes (for Universe Builder & Set Merge screen)
    climate_ids = [
        issuers_by_ticker[t].id for t in ("XOM", "CVX", "DUK", "NEE", "LIN", "FCX")
    ]
    gov_ids = [
        issuers_by_ticker[t].id for t in ("XOM", "AMZN", "META", "JPM", "CAT", "DUK")
    ]
    session.add_all([
        ThematicUniverse(
            name="Climate Heavy Emitters (WACI >= 250)",
            description="High-carbon-intensity issuers across Energy, Utilities, and Materials.",
            rules_json={"min_carbon_intensity": 250, "portfolios": ["GLOBAL_CORE_EQ", "IG_CREDIT_OPP"]},
            issuer_ids_json=climate_ids,
            created_by="elena.rossi@stewardos.local",
        ),
        ThematicUniverse(
            name="Governance & Pay Outliers",
            description="Issuers with CEO pay > 2.5x peer median, overboarding, or board independence < 50%.",
            rules_json={"min_contentious_resolutions": 2},
            issuer_ids_json=gov_ids,
            created_by="elena.rossi@stewardos.local",
        ),
    ])

    # 5. Stage 2 initial AI proposals so the Review Queue is immediately populated
    agent_principal = Principal(
        actor_id="agent:stewardos-agm-prep",
        role=ActorRole.AGENT,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
    )
    for tk, summary in [
        ("XOM", "AGM Pre-Meeting Briefing: Escalated engagement triggers HP-003 AGAINST Board Chair + HP-004 Say-on-Pay + HP-006 Climate Proposal."),
        ("DUK", "AGM Pre-Meeting Briefing: Nominee overboarding (5 boards, HP-001) + Stalled engagement escalation (HP-003)."),
    ]:
        iss = issuers_by_ticker[tk]
        stage_action(
            session,
            principal=agent_principal,
            action_type=StagedActionType.AGM_BRIEFING,
            issuer_id=iss.id,
            audience_scope=AudienceScope.PUBLIC_STEWARDSHIP,
            payload={
                "issuer_name": iss.name,
                "ticker": tk,
                "executive_summary": summary,
                "execution_mode": "RECOMMENDATION_ONLY",
            },
            cited_chunk_ids=[public_chunk_by_ticker[tk].id],
        )

    # 6. Mark 2 contested/complex 2026 shareholder proposals as REFER (HITL Needs-You queue)
    for tk in ("JPM", "META"):
        iss_ref = issuers_by_ticker[tk]
        m26 = session.scalar(
            select(ProxyMeeting).where(
                ProxyMeeting.issuer_id == iss_ref.id,
                ProxyMeeting.fiscal_year == 2026,
            )
        )
        if m26 is not None:
            r4 = session.scalar(
                select(ProxyResolution).where(
                    ProxyResolution.meeting_id == m26.id,
                    ProxyResolution.ballot_number == "4",
                )
            )
            if r4 is not None:
                rec4 = session.scalar(
                    select(VoteRecommendation).where(VoteRecommendation.resolution_id == r4.id)
                )
                if rec4 is not None:
                    rec4.policy_direction = "REFER"
                    rec4.final_direction = "REFER"
                    rec4.rationale = (
                        f"HITL Referral: Contested {tk} governance/AI disclosure resolution requires "
                        f"Stewardship Officer review before final recommendation approval."
                    )

    # 7. Seal initial tamper-evident SHA-256 hash-chained audit events
    sys_principal = Principal(
        actor_id="SYSTEM // POLICY_ENGINE",
        role=ActorRole.HEAD_OF_STEWARDSHIP,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
    )
    write_audit_log(
        session,
        action_name="POLICY_ACTIVATED",
        entity_type="HousePolicy",
        entity_id="house-2026.1",
        principal=sys_principal,
        after_state={"policy_version": "house-2026.1", "rule_count": 46, "mode": "RECOMMENDATION_ONLY"},
        policy_version="house-2026.1",
    )
    for tk in ("NVDA", "WMT", "AAPL", "XOM", "JPM", "MSFT", "AMZN", "META"):
        iss_a = issuers_by_ticker[tk]
        write_audit_log(
            session,
            action_name="FILING_INGESTED",
            entity_type="CompanyFiling",
            entity_id=f"def14a-{tk.lower()}-2026",
            principal=sys_principal,
            after_state={"ticker": tk, "issuer": iss_a.name, "form_type": "DEF 14A", "llm_cost_usd": 0.0},
            cited_chunk_ids=[public_chunk_by_ticker[tk].id],
            policy_version="house-2026.1",
        )
    write_audit_log(
        session,
        action_name="POLICY_BATCH_EVALUATED",
        entity_type="ProxyUniverse",
        entity_id="fy2026-batch",
        principal=sys_principal,
        after_state={"issuers": len(issuers_by_ticker), "resolutions": resolutions_created},
        policy_version="house-2026.1",
    )

    session.flush()
    return {
        "issuers": len(issuers_by_ticker),
        "value_chain_nodes": len(vc_by_code),
        "resolutions": resolutions_created,
        "engagements": engagements_created,
    }
