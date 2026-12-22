"""One voting store, slice 1 (spec one-voting-store): ISS VDS files load into `vote_*` with source `vds`."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq.vds_load import classify, load_vds

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ingest_vds.py"


def _proposal(text, rec, vote, against, rationale=None, number=None):
    return {"item_number": number, "proposal_text": text, "mgmt_rec": rec, "house_vote": vote,
            "voted_against_mgmt": against, "rationale": rationale}  # fmt: skip


def _write(directory: Path, meetings: dict[int, list[dict]], ballots: dict[int, list[dict]]) -> Path:
    """meetings: year -> rows; ballots: year -> ballot lines."""
    for year, rows in meetings.items():
        (directory / f"meetings_{year}.json").write_text(json.dumps({"data": rows}), encoding="utf-8")
    for year, lines in ballots.items():
        (directory / f"ballots_{year}.jsonl").write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")
    return directory


def _meeting(mid, name, country, security, day, fund=1):
    return {"meetingid": mid, "FundID": fund, "companyname": name, "Country": country, "SecurityID": security, "MeetingDate": day}


def _fixture(directory: Path, *, house_vote_key=True, auditor_vote="For", extra_ballot=None, beta_second=True) -> Path:
    beta = [_proposal("Ratify auditor", "For", auditor_vote, False)]
    if beta_second:
        beta.append(_proposal("=HYPERLINK(1)", "For", "For", False))
    alpha = [
        _proposal("Elect Jane Roe as director", "For", "For", False),
        _proposal("Approve remuneration report", "For", "Against", True, "3.2.8 clawback missing"),
        _proposal("Shareholder proposal: report on climate lobbying", "Against", "For", True, "climate"),
    ]
    lines = {
        2025: [{"meeting_id": 1, "proposals": alpha}, {"meeting_id": 2, "proposals": beta}] + ([extra_ballot] if extra_ballot else []),
        2024: [{"meeting_id": 3, "proposals": [_proposal("Elect John Doe as director", "For", "Against", True)]}],
    }
    if not house_vote_key:
        for ballots in lines.values():
            for line in ballots:
                for p in line["proposals"]:
                    del p["house_vote"]
    return _write(
        directory,
        {
            2025: [_meeting(1, "Alpha AG", "Germany", "DE0000000011", "2025-05-01"), _meeting(1, "Alpha AG", "Germany", "DE0000000011", "2025-05-01", fund=2),
                   _meeting(2, "Beta Inc", "USA", "US0000000021", "2025-06-01")],
            2024: [_meeting(3, "Alpha AG", "Germany", "DE0000000011", "2024-05-02")],
        },
        lines,
    )  # fmt: skip


def _load(dsn, directory):
    with transaction(dsn) as s:
        return load_vds(s, directory, years=[2024, 2025], customer_id=1)


def _counts(dsn, source="vds"):
    with transaction(dsn) as s:
        return tuple(
            s.scalar(select(func.count()).select_from(m).where(m.source == source)) for m in (VoteMeetingModel, VoteItemModel, VoteDecisionModel)
        )


def test_load_creates_rows_and_is_idempotent(pg, tmp_path):  # AC-1, AC-2
    _fixture(tmp_path)
    first = _load(pg, tmp_path)
    assert first["meetings"] == {"created": 3, "updated": 0, "unchanged": 0}
    assert first["items"]["created"] == 6 and first["decisions"]["created"] == 6 and first["stale_items"] == 0
    before = _counts(pg)
    again = _load(pg, tmp_path)
    assert again == {"meetings": {"created": 0, "updated": 0, "unchanged": 3}, "items": {"created": 0, "updated": 0, "unchanged": 6},
                     "decisions": {"created": 0, "updated": 0, "unchanged": 6}, "stale_items": 0, "stale_decisions": 0,
                     "funds": {"created": 0, "updated": 0, "unchanged": 2}, "meeting_funds": {"created": 0, "updated": 0, "unchanged": 4}}  # fmt: skip
    assert _counts(pg) == before == (3, 6, 6)


def test_meeting_item_and_decision_fields(pg, tmp_path):  # AC-3, AC-4, AC-5
    _fixture(tmp_path)
    _load(pg, tmp_path)
    with transaction(pg) as s:
        meeting = s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.external_id == "1:1")).one()
        assert (meeting.country, meeting.isin, meeting.cusip, meeting.issuer_name) == ("DE", "DE0000000011", None, "Alpha AG")
        assert meeting.meeting_date.isoformat() == "2025-05-01T00:00:00+00:00"
        pay = s.scalars(select(VoteItemModel).where(VoteItemModel.external_id == "1:1:2")).one()
        assert (pay.categories, pay.proponent, pay.management_recommendation) == (["SECTION 14A SAY-ON-PAY VOTES"], "issuer", "for")
        decision = s.scalars(select(VoteDecisionModel).where(VoteDecisionModel.external_id == "1:1:2")).one()
        assert (decision.vote, decision.against_management, decision.rationale) == ("against", True, "3.2.8 clawback missing")
        climate = s.scalars(select(VoteItemModel).where(VoteItemModel.external_id == "1:1:3")).one()
        assert (climate.categories, climate.proponent) == (["ENVIRONMENT OR CLIMATE"], "shareholder")


def test_empty_house_vote_gives_item_without_decision(pg, tmp_path):  # AC-6
    _fixture(tmp_path, auditor_vote="")
    _load(pg, tmp_path)
    assert _counts(pg) == (3, 6, 5)


def test_missing_house_vote_key_is_refused_and_nothing_is_stored(pg, tmp_path):  # AC-7
    _fixture(tmp_path, house_vote_key=False)
    with pytest.raises(ValueError, match="house_vote"):
        _load(pg, tmp_path)
    assert _counts(pg) == (0, 0, 0)
    env = {"ARP_POSTGRES_DSN": pg, "PATH": "/usr/bin:/bin"}
    run = subprocess.run([sys.executable, "-I", str(SCRIPT), "--data-dir", str(tmp_path), "--years", "2024", "2025", "--customer-id", "1"],
                         capture_output=True, text=True, env={**__import__("os").environ, **env})  # fmt: skip
    assert run.returncode != 0 and "house_vote" in run.stderr


def test_removed_proposal_is_reported_stale_and_kept(pg, tmp_path):  # AC-8
    _fixture(tmp_path)
    _load(pg, tmp_path)
    _fixture(tmp_path, beta_second=False)
    assert _load(pg, tmp_path)["stale_items"] == 1
    assert _counts(pg) == (3, 6, 6)


def test_other_sources_are_untouched(pg, tmp_path):  # AC-9
    with transaction(pg) as s:
        s.add(VoteMeetingModel(meeting_id="m1", source="npx_urth_demo", external_id="x"))
        s.flush()
        s.add(VoteItemModel(item_id="i1", source="npx_urth_demo", external_id="x", meeting_id="m1"))
        s.flush()
        s.add(VoteDecisionModel(decision_id="d1", source="npx_urth_demo", external_id="x", item_id="i1", vote="for"))
    _fixture(tmp_path)
    _load(pg, tmp_path)
    assert _counts(pg, "npx_urth_demo") == (1, 1, 1)


def test_purge_legacy_is_gone(tmp_path):  # AC-10
    run = subprocess.run([sys.executable, "-I", str(SCRIPT), "--data-dir", str(tmp_path), "--purge-legacy"], capture_output=True, text=True)
    assert run.returncode == 2


def test_ballot_line_of_unknown_meeting_is_refused(pg, tmp_path):  # AC-42
    _fixture(tmp_path, extra_ballot={"meeting_id": 9, "proposals": [_proposal("Elect X", "For", "For", False)]})
    with pytest.raises(ValueError, match="9"):
        _load(pg, tmp_path)
    assert _counts(pg) == (0, 0, 0)


def test_meeting_in_two_years_is_refused(pg, tmp_path):
    _fixture(tmp_path)
    _write(tmp_path, {2024: [_meeting(1, "Alpha AG", "Germany", "DE0000000011", "2024-05-02")]}, {})
    with pytest.raises(ValueError, match="two years"):
        _load(pg, tmp_path)


def test_unlisted_country_is_stored_as_written_and_cusip_is_read(pg, tmp_path):
    _write(tmp_path, {2025: [_meeting(5, "Gamma", "Brazil", "123456789", "")]}, {2025: [{"meeting_id": 5, "proposals": [_proposal("Elect Y", "none", "Abstain", False)]}]})
    with transaction(pg) as s:
        load_vds(s, tmp_path, years=[2025], customer_id=1)
    with transaction(pg) as s:
        meeting = s.scalars(select(VoteMeetingModel)).one()
        assert (meeting.country, meeting.isin, meeting.cusip, meeting.meeting_date) == ("Brazil", None, "123456789", None)
        assert s.scalars(select(VoteItemModel.management_recommendation)).one() is None


@pytest.mark.parametrize(
    ("text", "rec", "expected"),
    [
        ("Shareholder proposal: report on emissions", "against", ("shareholder", "ENVIRONMENT OR CLIMATE")),
        ("Report on human rights due diligence", "against", ("shareholder", "OTHER SOCIAL ISSUES")),
        ("Adopt simple majority vote", "against", ("shareholder", "SHAREHOLDER RIGHTS AND DEFENSES")),
        ("Approve climate transition plan", "for", ("issuer", "ENVIRONMENT OR CLIMATE")),
        ("Discharge of the board", "for", ("issuer", "CORPORATE GOVERNANCE")),
        ("Approve dividend", "for", ("issuer", "CAPITAL STRUCTURE")),
        ("Approve merger agreement", "for", ("issuer", "EXTRAORDINARY TRANSACTIONS")),
        ("Anything else", "for", ("issuer", "CORPORATE GOVERNANCE")),
    ],
)
def test_classify(text, rec, expected):
    assert classify(text, rec, "") == expected


def test_reload_keeps_an_analyst_set_record_date(pg, tmp_path):
    _fixture(tmp_path)
    _load(pg, tmp_path)
    with transaction(pg) as s:
        s.execute(update(VoteMeetingModel).where(VoteMeetingModel.external_id == "1:1").values(record_date=date(2025, 4, 20)))
    assert _load(pg, tmp_path)["meetings"]["updated"] == 0
    with transaction(pg) as s:
        assert s.scalars(select(VoteMeetingModel.record_date).where(VoteMeetingModel.external_id == "1:1")).one() == date(2025, 4, 20)


def test_an_emptied_house_vote_is_reported_as_a_stale_decision(pg, tmp_path):
    _fixture(tmp_path)
    _load(pg, tmp_path)
    _fixture(tmp_path, auditor_vote="")
    out = _load(pg, tmp_path)
    assert out["stale_decisions"] == 1 and out["stale_items"] == 0
    assert _counts(pg) == (3, 6, 6)


def test_item_positions_do_not_depend_on_the_order_of_years(pg, tmp_path):
    _fixture(tmp_path)
    with transaction(pg) as s:
        load_vds(s, tmp_path, years=[2025, 2024], customer_id=1)
    assert _counts(pg) == (3, 6, 6)
    assert _load(pg, tmp_path)["items"] == {"created": 0, "updated": 0, "unchanged": 6}
