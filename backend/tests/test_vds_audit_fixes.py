"""Audit H8 (B2-G02..G12): voting analytics correctness, neutral ingest, purge only on request."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    VdsBallotItemModel as B,
)
from arp.db.postgres_models import (
    VdsFundModel as F,
)
from arp.db.postgres_models import (
    VdsMeetingFundModel as MF,
)
from arp.db.postgres_models import (
    VdsMeetingModel as M,
)
from arp.db.postgres_models import (
    VoteMeetingModel,
)
from arp.domains.stewardiq import vds_analytics as va
from arp.domains.stewardiq import vds_ingest

_TABLES = (F.__table__, M.__table__, MF.__table__, B.__table__, VoteMeetingModel.__table__)


@pytest.fixture
def s() -> Session:
    engine = create_engine("sqlite:///:memory:")
    for t in _TABLES:
        t.create(engine)
    with Session(engine) as session:
        yield session


def _meet(s: Session, mid: int, yr: int, name: str, d: date, *, country="Germany", mtype="Annual", funds=(1,)) -> None:
    s.add(M(meeting_id=mid, year=yr, company_name=name, country=country, meeting_date=d, meeting_type=mtype, fund_count=len(funds), customer_id=1))
    s.add_all(MF(meeting_id=mid, fund_id=f, year=yr) for f in funds)


def _item(s: Session, mid: int, yr: int, no: str | None, text: str, vote: str, against: bool, clause: str | None = None) -> None:
    s.add(B(meeting_id=mid, year=yr, item_number=no, proposal_text=text, mgmt_rec="For", house_vote=vote,
            voted_against_mgmt=against, policy_clause=clause, esg_pillar="G", sponsor="Management", proposal_category="Director Elections"))


@pytest.fixture
def seeded(s: Session) -> Session:
    s.add_all([F(fund_id=1, fund_name="A1", fund_family_name="Fam X", customer_id=1), F(fund_id=2, fund_name="A2", fund_family_name="Fam X", customer_id=1)])
    _meet(s, 1, 2023, "ACME AG", date(2023, 5, 1))
    _item(s, 1, 2023, "1", "Elect X", "Against", True, "1.1.11")
    _meet(s, 2, 2024, "ACME AG", date(2024, 5, 1))
    _item(s, 2, 2024, "1", "Elect X", "Against", True, "1.1.11")
    _meet(s, 3, 2025, "ACME AG", date(2025, 5, 1))
    _item(s, 3, 2025, "1", "Elect X", "For", False)
    # AGM and special meeting on one day, both with an item "1"
    _meet(s, 10, 2025, "BETA SE", date(2025, 6, 1), funds=(1, 2))
    _item(s, 10, 2025, "1", "Approve Dividend", "For", False)
    _meet(s, 11, 2025, "BETA SE", date(2025, 6, 1), mtype="Special", funds=(1, 2))
    _item(s, 11, 2025, "1", "Approve Merger", "Against", True, "7.2.4")
    # unnumbered items, plus four recorded non-votes
    _meet(s, 20, 2025, "GAMMA SA", date(2025, 4, 1), country="France")
    _item(s, 20, 2025, None, "Approve Accounts", "For", False)
    _item(s, 20, 2025, None, "Approve Remuneration", "Against", True, "2.1.2")
    for n in range(4):
        _item(s, 20, 2025, f"d{n}", "Something", "Do Not Vote", False)
    s.commit()
    return s


def test_repeat_offender_is_remediated_after_a_later_clean_meeting(seeded: Session) -> None:
    items = va.query_repeat_offenders(seeded, va.VotingFilter(companies=("ACME AG",)))["items"]
    assert [(i["policy_clause"], i["years"], i["status"]) for i in items] == [("1.1.11", [2023, 2024], "Remediated")]
    assert va.query_company_timeline(seeded, va.VotingFilter(companies=("ACME AG",)))["persistence_status"] == "Remediated"


def test_repeat_offender_stays_persistent_when_the_streak_reaches_the_latest_meeting(seeded: Session) -> None:
    _meet(seeded, 4, 2026, "ACME AG", date(2026, 5, 1))
    _item(seeded, 4, 2026, "1", "Elect X", "Against", True, "1.1.11")
    seeded.commit()
    items = va.query_repeat_offenders(seeded, va.VotingFilter(companies=("ACME AG",)))["items"]
    assert items[0]["status"] == "Persistent"


def test_against_only_filter_does_not_hide_the_clean_meeting_from_the_verdict(seeded: Session) -> None:
    items = va.query_repeat_offenders(seeded, va.VotingFilter(companies=("ACME AG",), against_only=True))["items"]
    assert items[0]["status"] == "Remediated"


def test_split_votes_need_two_real_votes_on_one_item_of_one_meeting(seeded: Session) -> None:
    out = va.query_split_votes(seeded, va.VotingFilter())
    assert out["split_count"] == 0  # same day, same item number, different meetings: no split
    _item(seeded, 10, 2025, "1", "Approve Dividend", "Against", True)  # the same item listed twice with two votes
    seeded.commit()
    out = va.query_split_votes(seeded, va.VotingFilter())
    assert out["split_count"] == 1
    assert out["items"][0]["votes_by_entity"] == {"For": "1 ballot line(s)", "Against": "1 ballot line(s)"}


def test_reused_item_number_with_different_proposals_is_not_a_split(seeded: Session) -> None:
    _item(seeded, 10, 2025, "2", "Elect Alice", "For", False)
    _item(seeded, 10, 2025, "2", "Elect Bob", "Against", True)  # a contest: two cards, one number
    seeded.commit()
    assert va.query_split_votes(seeded, va.VotingFilter())["split_count"] == 0


def test_one_votable_definition_for_overview_and_timeline(seeded: Session) -> None:
    flt = va.VotingFilter(companies=("GAMMA SA",))
    ov = va.get_overview(seeded, flt)
    tl = va.query_company_timeline(seeded, flt)["events"][0]
    assert ov["votable_proposals"] == tl["votable_proposals"] == 2
    assert ov["dissent_rate_pct"] == tl["dissent_rate_pct"] == 50.0


def test_meeting_counts_follow_ballot_level_filters(seeded: Session) -> None:
    flt = va.VotingFilter(against_only=True, policy_clauses=("7.2.4",))
    ov = va.get_overview(seeded, flt)
    assert (ov["unique_meetings"], ov["ballot_meetings"], ov["proposals"]) == (1, 1, 1)
    w = va.query_widget(seeded, flt, dimension="country", metric="unique_meetings")
    assert [(p["label"], p["value"]) for p in w["points"]] == [("Germany", 1)]


def test_share_and_total_cover_every_row_not_the_visible_top_n(seeded: Session) -> None:
    top = va.query_widget(seeded, va.VotingFilter(), dimension="country", metric="proposals", limit=1)
    assert top["total"] > top["points"][0]["value"]
    assert top["points"][0]["share_pct"] < 100.0
    full = va.query_widget(seeded, va.VotingFilter(), dimension="country", metric="proposals", limit=10)
    assert top["points"][0]["share_pct"] == full["points"][0]["share_pct"]
    assert top["total"] == full["total"]


def test_fund_family_counts_each_ballot_line_once(seeded: Session) -> None:
    w = va.query_widget(seeded, va.VotingFilter(companies=("BETA SE",)), dimension="fund_family", metric="proposals")
    assert [(p["label"], p["values"]["proposals"]) for p in w["points"]] == [("Fam X", 2)]


def _write_vds_dir(tmp_path: Path, vote_key: str = "house_vote", fund_id: int = 1) -> Path:
    (tmp_path / "funds.json").write_text(json.dumps({"data": [{"fundID": fund_id, "fundName": "A1", "FundFamilyID": 9, "FundFamilyName": "Fam"}]}))
    meetings = [{"meetingid": m, "FundID": fund_id, "companyname": f"Co {m}", "MeetingDate": "2025-05-01", "Country": "Germany"} for m in (1, 2)]
    (tmp_path / "meetings_2025.json").write_text(json.dumps({"data": meetings}))
    (tmp_path / "ballots_2025.jsonl").write_text(
        "\n".join(json.dumps({"meeting_id": m, "proposals": [{"item_number": "1", "proposal_text": "Elect X", vote_key: "For"}]}) for m in (1, 2)) + "\n"
    )
    return tmp_path


def test_ingest_never_purges_unless_asked_and_counts_first(s: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vds_ingest, "_LEGACY_VOTE_MODELS", (VoteMeetingModel,))  # sqlite holds only this legacy table
    s.add(VoteMeetingModel(meeting_id="m1", source="t", external_id="m1"))
    s.commit()
    data = _write_vds_dir(tmp_path)
    summary = vds_ingest.ingest_vds_directory(s, data, years=[2025], customer_id=7)
    assert summary["purged_legacy_tables"] == {}
    assert s.scalar(select(func.count()).select_from(VoteMeetingModel)) == 1
    assert vds_ingest.count_non_vds_vote_rows(s) == {"vote_meetings": 1}
    summary = vds_ingest.ingest_vds_directory(s, data, years=[2025], customer_id=7, purge_legacy=True)
    assert summary["purged_legacy_tables"]["vote_meetings"] == 1


def test_ingest_leaves_another_customers_year_alone_and_counts_funds_once(s: Session, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    _write_vds_dir(other)
    vds_ingest.ingest_vds_directory(s, other, years=[2025], customer_id=1)
    mine = tmp_path / "mine"
    mine.mkdir()
    _write_vds_dir(mine, fund_id=2)
    rows = json.loads((mine / "meetings_2025.json").read_text())
    for r in rows["data"]:
        r["meetingid"] += 100
    rows["data"].append(dict(rows["data"][0]))  # the same (meeting, fund) row twice
    (mine / "meetings_2025.json").write_text(json.dumps(rows))
    (mine / "ballots_2025.jsonl").write_text(json.dumps({"meeting_id": 101, "proposals": [{"proposal_text": "Elect Y", "house_vote": "For"}]}) + "\n")
    vds_ingest.ingest_vds_directory(s, mine, years=[2025], customer_id=2)
    assert s.scalar(select(func.count()).select_from(B).where(B.meeting_id.in_((1, 2)))) == 2  # customer 1 kept its ballots
    assert s.scalar(select(M.fund_count).where(M.meeting_id == 101)) == 1


def test_ingest_refuses_a_ballots_file_without_house_vote(s: Session, tmp_path: Path) -> None:
    data = _write_vds_dir(tmp_path, vote_key="vote")
    with pytest.raises(ValueError, match="house_vote"):
        vds_ingest.ingest_vds_directory(s, data, years=[2025], customer_id=1)
