"""Tests for StewardIQ Institutional Voting Analytics, VDS Ingest/Purge, and Export Suite
(spec stewardiq-voting-studio)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    VdsBallotItemModel,
    VdsFundModel,
    VdsMeetingFundModel,
    VdsMeetingModel,
    VoteMeetingModel,
)
from arp.domains.stewardiq import vds_analytics, vds_dashboards, vds_exports, vds_ingest


def _make_sqlite_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    # Create only the VDS + legacy Vote tables needed for unit verification
    tables = [
        VdsFundModel.__table__,
        VdsMeetingModel.__table__,
        VdsMeetingFundModel.__table__,
        VdsBallotItemModel.__table__,
        VoteMeetingModel.__table__,
    ]
    for tbl in tables:
        tbl.create(engine, checkfirst=True)
    return Session(engine)


def _seed_sample_vds_dir(tmp_path: Path) -> Path:
    (tmp_path / "funds.json").write_text(
        json.dumps({
            "data": [
                {"fundID": 101, "fundName": "Alpha Growth", "FundFamilyID": 454, "FundFamilyName": "Alpha Asset Management public funds"},
                {"fundID": 202, "fundName": "Beta Index Europe 600", "FundFamilyID": 456, "FundFamilyName": "Beta Funds S.A., Lux."},
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "meetings_2025.json").write_text(
        json.dumps({
            "data": [
                {
                    "meetingid": 5001,
                    "FundID": 101,
                    "companyname": "SAP SE",
                    "Ticker": "SAP",
                    "SecurityID": "DE0007164600",
                    "Country": "Germany",
                    "MeetingDate": "2025-05-15 00:00:00.0",
                    "RecordDate": "2025-04-24 00:00:00.0",
                    "MeetingType": "Annual",
                    "VotingPolicy": "House (ISS) Intl. Stocks",
                },
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "meetings_2026.json").write_text(
        json.dumps({
            "data": [
                {
                    "meetingid": 6001,
                    "FundID": 101,
                    "companyname": "Valmet Corp.",
                    "Ticker": "VALMT",
                    "SecurityID": "FI4000074984",
                    "Country": "Finland",
                    "MeetingDate": "2026-03-25 00:00:00.0",
                    "RecordDate": "2026-03-13 00:00:00.0",
                    "MeetingType": "Annual",
                    "VotingPolicy": "House (ISS) Intl. Stocks",
                },
                {
                    "meetingid": 6001,
                    "FundID": 202,
                    "companyname": "Valmet Corp.",
                    "Ticker": "VALMT",
                    "SecurityID": "FI4000074984",
                    "Country": "Finland",
                    "MeetingDate": "2026-03-25 00:00:00.0",
                    "RecordDate": "2026-03-13 00:00:00.0",
                    "MeetingType": "Annual",
                    "VotingPolicy": "House (ISS) Intl. Stocks",
                },
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "ballots_2026.jsonl").write_text(
        json.dumps({
            "meeting_id": 6001,
            "proposals": [
                {
                    "item_number": "7",
                    "proposal_text": "Accept Financial Statements",
                    "mgmt_rec": "For",
                    "house_vote": "For",
                    "voted_against_mgmt": False,
                    "rationale": "",
                },
                {
                    "item_number": "9",
                    "proposal_text": "=SUM(1,1) Approve Discharge of Board",
                    "mgmt_rec": "For",
                    "house_vote": "Against",
                    "voted_against_mgmt": True,
                    "rationale": "Against - 1.2.8. Bundled discharge is not supported.",
                },
                {
                    "item_number": "14",
                    "proposal_text": "Approve Remuneration of Auditors",
                    "mgmt_rec": "For",
                    "house_vote": "Against",
                    "voted_against_mgmt": True,
                    "rationale": "Against - 3.2.8. Audit firm tenure exceeds threshold.",
                },
            ],
        }) + "\n",
        encoding="utf-8",
    )
    return tmp_path


def test_ingest_idempotent_and_analytics_queries(tmp_path: Path) -> None:
    data_dir = _seed_sample_vds_dir(tmp_path)
    with _make_sqlite_session() as s:
        summary = vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], customer_id=1)
        assert summary["funds"] == 2
        assert summary["meetings_by_year"] == {2025: 1, 2026: 1}
        assert summary["meeting_funds_by_year"] == {2025: 1, 2026: 2}
        assert summary["ballot_items_by_year"] == {2026: 3}

        # Re-ingest must be idempotent
        summary2 = vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], customer_id=1)
        assert summary2["funds"] == 2
        assert len(list(s.scalars(select(VdsMeetingModel)))) == 2

        opts = vds_analytics.get_filter_options(s)
        assert opts["years"] == [2026, 2025]
        assert opts["countries"] == ["Finland", "Germany"]
        assert "1.2.8" in opts["policy_clauses"]

        ov = vds_analytics.get_overview(s, vds_analytics.VotingFilter())
        assert ov["unique_meetings"] == 2
        assert ov["fund_meetings"] == 3
        assert ov["proposals"] == 3
        assert ov["dissent_count"] == 2
        assert ov["dissent_rate_pct"] == pytest.approx(66.67, abs=0.1)

        # Year filter isolation
        ov_2025 = vds_analytics.get_overview(s, vds_analytics.VotingFilter(years=(2025,)))
        assert ov_2025["unique_meetings"] == 1
        assert ov_2025["proposals"] == 0

        # Widget dimensions
        by_country = vds_analytics.query_widget(s, vds_analytics.VotingFilter(), dimension="country", metric="unique_meetings")
        assert len(by_country["points"]) == 2
        by_clause = vds_analytics.query_widget(s, vds_analytics.VotingFilter(), dimension="policy_clause", metric="dissent_count")
        assert len(by_clause["points"]) == 2
        by_family = vds_analytics.query_widget(s, vds_analytics.VotingFilter(), dimension="fund_family", metric="fund_meetings")
        assert len(by_family["points"]) == 2

        props = vds_analytics.query_proposals(s, vds_analytics.VotingFilter(against_only=True))
        assert props["total"] == 2


def test_exports_excel_pptx_docx_pdf(tmp_path: Path) -> None:
    data_dir = _seed_sample_vds_dir(tmp_path)
    with _make_sqlite_session() as s:
        vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], customer_id=1)
        dash = dict(vds_dashboards.BUILTIN_DASHBOARDS[0])
        bundle = vds_exports.collect_export_bundle(s, dash, vds_analytics.VotingFilter())

    # 1. Excel (.xlsx) + formula injection escaping
    xlsx_bytes = vds_exports.build_excel(bundle)
    assert xlsx_bytes[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as zf:
        assert "xl/workbook.xml" in zf.namelist()
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert "Executive Summary" in wb.sheetnames
    assert "Proposals & Rationales" in wb.sheetnames
    p_ws = wb["Proposals & Rationales"]
    proposal_texts = [str(row[8].value or "") for row in p_ws.iter_rows(min_row=5)]
    assert any(t.startswith("'=SUM(1,1)") for t in proposal_texts)

    # 2. Word (.docx)
    docx_bytes = vds_exports.build_docx(bundle)
    assert docx_bytes[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        assert "word/document.xml" in zf.namelist()

    # 3. PowerPoint (.pptx) — skip cleanly only if optional reporting extra isn't installed
    try:
        pptx_bytes = vds_exports.build_pptx(bundle)
        assert pptx_bytes[:2] == b"PK"
        with zipfile.ZipFile(io.BytesIO(pptx_bytes)) as zf:
            assert "ppt/presentation.xml" in zf.namelist()
    except RuntimeError as exc:
        assert "reporting" in str(exc)

    # 4. PDF (.pdf) — skip cleanly only if optional reporting extra isn't installed
    try:
        pdf_bytes = vds_exports.build_pdf(bundle)
        assert pdf_bytes[:5] == b"%PDF-"
    except RuntimeError as exc:
        assert "reporting" in str(exc)


def test_sectors_baskets_and_repeat_offenders(tmp_path: Path) -> None:
    data_dir = _seed_sample_vds_dir(tmp_path)
    with _make_sqlite_session() as s:
        vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], customer_id=1)

        opts = vds_analytics.get_filter_options(s)
        assert "Technology" in opts["sectors"]
        assert "Big Tech (Mag 7)" in opts["company_baskets"]

        rep = vds_analytics.query_repeat_offenders(s, vds_analytics.VotingFilter())
        assert "remediation_rate_pct" in rep
        assert "items" in rep


def _seed_multi_year_vds_session(s: Session) -> None:
    """Seed multi-year meetings/ballots across multiple companies, regions, sectors, and entities."""
    from datetime import date

    s.add_all([
        VdsFundModel(fund_id=101, fund_name="Alpha Growth", fund_family_id=454, fund_family_name="Alpha Asset Management", customer_id=1),
        VdsFundModel(fund_id=202, fund_name="Beta Index 600", fund_family_id=456, fund_family_name="Beta Funds S.A.", customer_id=1),
    ])
    meetings = [
        VdsMeetingModel(meeting_id=7001, year=2024, company_name="UniCredit SpA", ticker="UCG", security_id="IT0005239360", country="Italy", meeting_date=date(2024, 4, 12), meeting_type="Annual", voting_policy="House Intl", fund_count=2, customer_id=1),
        VdsMeetingModel(meeting_id=7002, year=2025, company_name="UniCredit SpA", ticker="UCG", security_id="IT0005239360", country="Italy", meeting_date=date(2025, 4, 10), meeting_type="Annual", voting_policy="House Intl", fund_count=2, customer_id=1),
        VdsMeetingModel(meeting_id=7003, year=2026, company_name="UniCredit SpA", ticker="UCG", security_id="IT0005239360", country="Italy", meeting_date=date(2026, 3, 31), meeting_type="Annual", voting_policy="House Intl", fund_count=2, customer_id=1),
        VdsMeetingModel(meeting_id=7004, year=2025, company_name="Microsoft Corporation", ticker="MSFT", security_id="US5949181045", country="USA", meeting_date=date(2025, 12, 5), meeting_type="Annual", voting_policy="House US", fund_count=1, customer_id=1),
        VdsMeetingModel(meeting_id=7005, year=2026, company_name="Microsoft Corporation", ticker="MSFT", security_id="US5949181045", country="USA", meeting_date=date(2026, 12, 4), meeting_type="Annual", voting_policy="House US", fund_count=1, customer_id=1),
    ]
    s.add_all(meetings)
    s.add_all([
        VdsMeetingFundModel(meeting_id=7001, fund_id=101, year=2024),
        VdsMeetingFundModel(meeting_id=7001, fund_id=202, year=2024),
        VdsMeetingFundModel(meeting_id=7002, fund_id=101, year=2025),
        VdsMeetingFundModel(meeting_id=7003, fund_id=101, year=2026),
        VdsMeetingFundModel(meeting_id=7003, fund_id=202, year=2026),
        VdsMeetingFundModel(meeting_id=7004, fund_id=101, year=2025),
        VdsMeetingFundModel(meeting_id=7005, fund_id=101, year=2026),
    ])
    ballots = [
        # UniCredit 2024, 2025, 2026 — persistent Say on Pay (§2.1.1) + Board Independence (§1.2.8) + FOR items
        VdsBallotItemModel(meeting_id=7001, year=2024, item_number="1", proposal_text="Approve Financial Statements", mgmt_rec="For", house_vote="For", voted_against_mgmt=False, esg_pillar="G", sponsor="Management", proposal_category="Financial Statements", policy_clause=None, rationale=""),
        VdsBallotItemModel(meeting_id=7001, year=2024, item_number="2", proposal_text="Approve 2024 Remuneration Policy", mgmt_rec="For", house_vote="Against", voted_against_mgmt=True, esg_pillar="G", sponsor="Management", proposal_category="Say on Pay / Remuneration", policy_clause="2.1.1", rationale="Against - 2.1.1. Variable pay cap exceeded."),
        VdsBallotItemModel(meeting_id=7002, year=2025, item_number="1", proposal_text="Approve Financial Statements", mgmt_rec="For", house_vote="For", voted_against_mgmt=False, esg_pillar="G", sponsor="Management", proposal_category="Financial Statements", policy_clause=None, rationale=""),
        VdsBallotItemModel(meeting_id=7002, year=2025, item_number="2", proposal_text="Approve 2025 Remuneration Policy", mgmt_rec="For", house_vote="Against", voted_against_mgmt=True, esg_pillar="G", sponsor="Management", proposal_category="Say on Pay / Remuneration", policy_clause="2.1.1", rationale="Against - 2.1.1. Variable pay cap still exceeded."),
        VdsBallotItemModel(meeting_id=7003, year=2026, item_number="1", proposal_text="Approve Financial Statements", mgmt_rec="For", house_vote="For", voted_against_mgmt=False, esg_pillar="G", sponsor="Management", proposal_category="Financial Statements", policy_clause=None, rationale=""),
        VdsBallotItemModel(meeting_id=7003, year=2026, item_number="2", proposal_text="Approve 2026 Remuneration Policy", mgmt_rec="For", house_vote="Against", voted_against_mgmt=True, esg_pillar="G", sponsor="Management", proposal_category="Say on Pay / Remuneration", policy_clause="2.1.1", rationale="Against - 2.1.1. Persistent remuneration cap breach."),
        # Microsoft 2025 & 2026 — AI Governance & Climate + Board Independence (>= 5 votable items for peer ranking)
        VdsBallotItemModel(meeting_id=7004, year=2025, item_number="1", proposal_text="Elect Director A", mgmt_rec="For", house_vote="For", voted_against_mgmt=False, esg_pillar="G", sponsor="Management", proposal_category="Board & Directors", policy_clause=None, rationale=""),
        VdsBallotItemModel(meeting_id=7004, year=2025, item_number="2", proposal_text="Elect Director B", mgmt_rec="For", house_vote="Against", voted_against_mgmt=True, esg_pillar="G", sponsor="Management", proposal_category="Board & Directors", policy_clause="1.2.8", rationale="Against - 1.2.8. Board independence."),
        VdsBallotItemModel(meeting_id=7004, year=2025, item_number="3", proposal_text="Report on AI Governance & Oversight Risks", mgmt_rec="Against", house_vote="For", voted_against_mgmt=True, esg_pillar="S", sponsor="Shareholder", proposal_category="Shareholder Proposal", policy_clause="4.1.2", rationale="For - 4.1.2. AI transparency."),
        VdsBallotItemModel(meeting_id=7005, year=2026, item_number="1", proposal_text="Elect Director A", mgmt_rec="For", house_vote="For", voted_against_mgmt=False, esg_pillar="G", sponsor="Management", proposal_category="Board & Directors", policy_clause=None, rationale=""),
        VdsBallotItemModel(meeting_id=7005, year=2026, item_number="2", proposal_text="Approve Climate Transition Plan", mgmt_rec="For", house_vote="For", voted_against_mgmt=False, esg_pillar="E", sponsor="Management", proposal_category="Climate Transition Plan", policy_clause=None, rationale=""),
        VdsBallotItemModel(meeting_id=7005, year=2026, item_number="3", proposal_text="Report on Artificial Intelligence Risk Oversight", mgmt_rec="Against", house_vote="For", voted_against_mgmt=True, esg_pillar="S", sponsor="Shareholder", proposal_category="Shareholder Proposal", policy_clause="4.1.2", rationale="For - 4.1.2. AI governance."),
    ]
    s.add_all(ballots)
    s.commit()


def test_company_timeline_peers_regional_and_filters() -> None:
    with _make_sqlite_session() as s:
        _seed_multi_year_vds_session(s)

        # Full filter combination coverage
        rich_flt = vds_analytics.VotingFilter(
            years=(2024, 2025, 2026),
            countries=("Italy", "USA"),
            companies=("UniCredit SpA", "Microsoft Corporation"),
            sectors=("Financials", "Technology"),
            company_basket="Big Tech (Mag 7)",
            meeting_types=("Annual",),
            fund_families=("Alpha Asset Management",),
            fund_ids=(101,),
            esg_pillars=("E", "S", "G"),
            sponsors=("Management", "Shareholder"),
            proposal_categories=("Board & Directors", "Say on Pay / Remuneration", "Shareholder Proposal"),
            house_votes=("For", "Against"),
            policy_clauses=("1.2.8", "2.1.1", "4.1.2"),
            search="Microsoft",
        )
        ov = vds_analytics.get_overview(s, rich_flt)
        assert ov["unique_meetings"] >= 1
        props = vds_analytics.query_proposals(s, rich_flt)
        assert props["total"] >= 1

        # Multi-year company timeline + equity positions + persistence status
        tl = vds_analytics.query_company_timeline(s, vds_analytics.VotingFilter(companies=("UniCredit SpA",)))
        assert tl["company_name"] == "UniCredit SpA"
        assert len(tl["events"]) == 3
        assert tl["persistence_status"] == "Persistent"
        assert len(tl["persistent_issues"]) >= 1
        assert len(tl["legal_entity_holdings"]) >= 1
        assert len(tl["fund_holdings"]) >= 1

        # Company peer benchmark (worst & best performers)
        peers = vds_analytics.query_company_peer_benchmark(
            s, vds_analytics.VotingFilter(), company_name="UniCredit SpA", sector=None, region=None, min_votable=5, limit=10
        )
        assert peers["peer_count"] == 2
        assert len(peers["worst_performers"]) >= 1
        assert len(peers["best_performers"]) >= 1

        # Regional & sector benchmark + emerging topics
        reg = vds_analytics.query_regional_benchmark(
            s, vds_analytics.VotingFilter(), focus="Europe (ex-UK)", benchmark="all_other", sector=None
        )
        assert len(reg["yearly"]) >= 2
        assert len(reg["by_category"]) >= 1
        assert len(reg["by_sector"]) >= 1
        assert len(reg["emerging_topics"]) >= 1

        # Repeat offenders
        rep = vds_analytics.query_repeat_offenders(s, vds_analytics.VotingFilter())
        assert len(rep["items"]) >= 1

        # Company Analysis preset export bundle (XLSX + DOCX)
        comp_dash = dict(vds_dashboards.BUILTIN_DASHBOARDS[1])
        bundle = vds_exports.collect_export_bundle(s, comp_dash, vds_analytics.VotingFilter(companies=("UniCredit SpA",)))
        assert vds_exports.build_excel(bundle)[:2] == b"PK"
        assert vds_exports.build_docx(bundle)[:2] == b"PK"
        # The agenda widget has text in its first column: PPTX and PDF must render it as a table, not crash.
        assert any(w["spec"]["widget_id"] == "exp-co-agenda" for w in bundle["widgets"])
        pytest.importorskip("pptx")
        pytest.importorskip("reportlab")
        assert vds_exports.build_pptx(bundle)[:2] == b"PK"
        assert vds_exports.build_pdf(bundle)[:5] == b"%PDF-"


def test_search_and_company_timeline_scope() -> None:
    with _make_sqlite_session() as s:
        _seed_multi_year_vds_session(s)

        # A proposal word finds its meetings, so the meeting KPIs agree with the proposals next to them.
        ov = vds_analytics.get_overview(s, vds_analytics.VotingFilter(search="Remuneration"))
        assert ov["unique_meetings"] == 3
        assert ov["active_funds"] >= 1
        assert ov["ballot_meetings"] == 3

        # The search and a ballot filter must hold on the same line: "Financial Statements" is never an against vote.
        for search, meetings in (("Financial Statements", 0), ("UniCredit", 3), ("Remuneration", 3)):
            ov = vds_analytics.get_overview(s, vds_analytics.VotingFilter(search=search, against_only=True))
            assert (ov["unique_meetings"], ov["ballot_meetings"]) == (meetings, meetings), search

        # No company, or several: no timeline (not every company under the first one's name).
        assert vds_analytics.query_company_timeline(s, vds_analytics.VotingFilter())["events"] == []
        two = vds_analytics.VotingFilter(companies=("UniCredit SpA", "Microsoft Corporation"))
        assert vds_analytics.query_company_timeline(s, two)["events"] == []

        # The limit keeps the newest meetings, oldest first.
        tl = vds_analytics.query_company_timeline(s, vds_analytics.VotingFilter(companies=("UniCredit SpA",)), limit=2)
        assert [e["year"] for e in tl["events"]] == [2025, 2026]


def test_vds_dashboards_and_fund_groups_crud(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], dict] = {}

    class _FakeRepo:
        def __init__(self, _dsn: str, namespace: str) -> None:
            self.ns = namespace

        def list_items(self) -> list[tuple[str, dict]]:
            return [(k, dict(v)) for (ns, k), v in store.items() if ns == self.ns]

        def get(self, key: str) -> dict | None:
            v = store.get((self.ns, key))
            return dict(v) if v is not None else None

        def put(self, key: str, doc: dict) -> None:
            store[(self.ns, key)] = dict(doc)

        def delete(self, key: str) -> bool:
            return store.pop((self.ns, key), None) is not None

    monkeypatch.setattr(vds_dashboards, "JsonDocumentRepo", _FakeRepo)
    dsn = "postgresql://unused"

    # Dashboards CRUD
    initial = vds_dashboards.list_dashboards(dsn)
    assert len(initial) == len(vds_dashboards.BUILTIN_DASHBOARDS)
    assert vds_dashboards.get_dashboard(dsn, initial[0]["dashboard_id"]) is not None
    assert vds_dashboards.delete_dashboard(dsn, initial[0]["dashboard_id"]) is False

    saved = vds_dashboards.save_dashboard(dsn, {"name": "Custom Board", "widgets": []}, actor="tester")
    assert saved["dashboard_id"].startswith("custom-")
    assert vds_dashboards.get_dashboard(dsn, saved["dashboard_id"])["name"] == "Custom Board"
    dup = vds_dashboards.duplicate_dashboard(dsn, initial[0]["dashboard_id"], name="Copy", actor="tester")
    assert dup is not None and dup["name"] == "Copy"
    assert vds_dashboards.duplicate_dashboard(dsn, "missing-id", name=None, actor="tester") is None
    assert len(vds_dashboards.list_dashboards(dsn)) == len(initial) + 2
    assert vds_dashboards.delete_dashboard(dsn, saved["dashboard_id"]) is True

    # Fund groups CRUD
    grp = vds_dashboards.save_fund_group(dsn, {"name": "Core EU", "fund_ids": [202, 101]}, actor="tester")
    assert grp["fund_ids"] == [101, 202]
    assert vds_dashboards.get_fund_group(dsn, grp["group_id"])["name"] == "Core EU"
    assert len(vds_dashboards.list_fund_groups(dsn)) == 1
    assert vds_dashboards.delete_fund_group(dsn, grp["group_id"]) is True


def test_semantic_vds_voting_and_benchmarks(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import contextmanager

    from arp.domains.stewardiq import semantic as sem_mod

    with _make_sqlite_session() as s:
        _seed_multi_year_vds_session(s)

        @contextmanager
        def _fake_tx(_dsn: str):
            yield s

        monkeypatch.setattr(sem_mod, "transaction", _fake_tx)
        src = sem_mod.PostgresStewardshipSource("postgresql://unused")

        assert src.vds_voting(view="overview")["data"]["overview"]["unique_meetings"] == 5
        assert len(src.vds_voting(view="widget", dimension="country", metric="unique_meetings")["data"]["points"]) == 2
        assert src.vds_voting(view="proposals", filters={"against_only": True})["data"]["total"] >= 1
        assert len(src.vds_voting(view="repeat_offenders")["data"]["items"]) >= 1

        assert src.vds_benchmarks(view="company_timeline", company_name="UniCredit SpA")["data"]["company_name"] == "UniCredit SpA"
        assert src.vds_benchmarks(view="company_peers", company_name="UniCredit SpA")["data"]["peer_count"] >= 1
        assert len(src.vds_benchmarks(view="regional_benchmark", focus="Europe (ex-UK)")["data"]["yearly"]) >= 2


