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
                {"fundID": 101, "fundName": "DWS Akkumula", "FundFamilyID": 454, "FundFamilyName": "DWS Investment GmbH public funds"},
                {"fundID": 202, "fundName": "Xtrackers Stoxx Europe 600", "FundFamilyID": 456, "FundFamilyName": "DWS Investment S.A., Lux."},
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
                    "VotingPolicy": "DWS (ISS) Intl. Stocks",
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
                    "VotingPolicy": "DWS (ISS) Intl. Stocks",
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
                    "VotingPolicy": "DWS (ISS) Intl. Stocks",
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
                    "dws_vote": "For",
                    "voted_against_mgmt": False,
                    "rationale": "",
                },
                {
                    "item_number": "9",
                    "proposal_text": "=SUM(1,1) Approve Discharge of Board",
                    "mgmt_rec": "For",
                    "dws_vote": "Against",
                    "voted_against_mgmt": True,
                    "rationale": "Against - 1.2.8. Bundled discharge is not supported.",
                },
                {
                    "item_number": "14",
                    "proposal_text": "Approve Remuneration of Auditors",
                    "mgmt_rec": "For",
                    "dws_vote": "Against",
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
        summary = vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], purge_legacy=False)
        assert summary["funds"] == 2
        assert summary["meetings_by_year"] == {2025: 1, 2026: 1}
        assert summary["meeting_funds_by_year"] == {2025: 1, 2026: 2}
        assert summary["ballot_items_by_year"] == {2026: 3}

        # Re-ingest must be idempotent
        summary2 = vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], purge_legacy=False)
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
        vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], purge_legacy=False)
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


def test_sectors_baskets_repeat_offenders_and_split_votes(tmp_path: Path) -> None:
    data_dir = _seed_sample_vds_dir(tmp_path)
    with _make_sqlite_session() as s:
        vds_ingest.ingest_vds_directory(s, data_dir, years=[2025, 2026], purge_legacy=False)

        opts = vds_analytics.get_filter_options(s)
        assert "Technology" in opts["sectors"]
        assert "Big Tech (Mag 7)" in opts["company_baskets"]

        rep = vds_analytics.query_repeat_offenders(s, vds_analytics.VotingFilter())
        assert "remediation_rate_pct" in rep
        assert "items" in rep

        splits = vds_analytics.query_split_votes(s, vds_analytics.VotingFilter())
        assert splits["total_resolutions_checked"] >= 1
        assert splits["alignment_pct"] <= 100.0

