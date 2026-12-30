from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select, update
from typer.testing import CliRunner

from arp.cli import app
from arp.db import models as m
from arp.db.companies import resolve_company
from arp.db.postgres_models import StwCompanyModel, VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.schemas.common import CompanyRef

FIXTURE = Path(__file__).parent / "fixtures" / "npx"
COMMITTED = Path(__file__).parents[2] / "data" / "voting" / "npx_urth"
TABLES = (VoteMeetingModel, VoteItemModel, VoteDecisionModel)


@pytest.fixture
def run(pg, monkeypatch):
    monkeypatch.setenv("ARP_SKIP_CUTOVER_CHECK", "1")
    return lambda *args: CliRunner().invoke(app, ["stewardship", "load-npx", *map(str, args)])


def _counts(dsn):
    with transaction(dsn) as s:
        return [s.scalar(select(func.count()).select_from(t).where(t.source == "npx_urth_demo")) for t in TABLES]


def _all(dsn, model):
    with transaction(dsn) as s:
        rows = s.scalars(select(model)).all()
        s.expunge_all()
        return rows


def test_ac33_fixture_counts(run, pg):
    res = run(FIXTURE)
    assert res.exit_code == 0, res.output
    assert res.output.strip() == "meetings 3, items 10, decisions 10 created"
    assert _counts(pg) == [3, 10, 10]


def test_ac34_against_and_empty_vote(run, pg):
    run(FIXTURE)
    decisions = _all(pg, VoteDecisionModel)
    assert sum(d.against_management is True for d in decisions) == 2
    empty = [i for i in _all(pg, VoteItemModel) if i.description == "Shareholder Proposal on Climate Transition Plan"]
    assert len(empty) == 1 and empty[0].proponent == "shareholder"
    assert not [d for d in decisions if d.item_id == empty[0].item_id]


def test_fixture_values(run, pg):
    run(FIXTURE)
    by_label = {d.vote_label: d for d in _all(pg, VoteDecisionModel)}
    freq = by_label["ONE YEAR"]
    assert (freq.vote, freq.against_management, freq.shares_voted, freq.rationale) == ("one_year", None, 20000, None)
    split = [d for d in _all(pg, VoteDecisionModel) if d.shares_voted in (600, 400)]
    assert len({d.item_id for d in split}) == 1 and {d.vote for d in split} == {"for"}
    assert {d.external_id for d in split} == {"fixture.csv:4", "fixture.csv:5"}  # header is line 1
    items = {i.description: i for i in _all(pg, VoteItemModel)}
    pay = items["Approve Remuneration Policy of CEO"]
    assert (pay.item_number, pay.categories, pay.proponent, pay.management_recommendation) == (
        "2",
        ["SECTION 14A SAY-ON-PAY VOTES", "COMPENSATION"],
        "issuer",
        "for",
    )
    assert items["Shareholder Proposal on Climate Transition Plan"].management_recommendation is None
    meeting = next(x for x in _all(pg, VoteMeetingModel) if x.isin == "JP3633400001")
    assert meeting.external_id == "0001021408-24-004974:J92676113:2024-06-18"
    assert meeting.meeting_date.date().isoformat() == "2024-06-18" and meeting.company_id is None


def test_cusip_leading_zero(run, pg):
    run(FIXTURE)
    apple = next(x for x in _all(pg, VoteMeetingModel) if x.isin == "US0378331005")
    assert apple.cusip == "037833100"
    assert apple.external_id == "0001021408-24-004974:037833100:2024-02-28"


def test_unicode_names_round_trip(run, pg):
    run(FIXTURE)
    names = {x.issuer_name for x in _all(pg, VoteMeetingModel)}
    assert "Société Générale".encode() in {n.encode() for n in names}
    assert "トヨタ自動車".encode() in {n.encode() for n in names}


def test_registry_match_isin_and_cusip(run, pg):
    with transaction(pg) as s:
        resolve_company(s, CompanyRef(company_id="isin_US0378331005", name="Apple", isin="US0378331005"))
        toyota = resolve_company(s, CompanyRef(company_id="toyota_jp", name="Toyota")).company_id
        s.add(m.CompanyIdentifier(company_id=toyota, scheme="CUSIP", value="J92676113"))
        resolve_company(s, CompanyRef(company_id="isin_FR0000130809", name="SocGen", isin="FR0000130809"))  # no stw row
        for key in ("isin_US0378331005", str(toyota)):
            s.add(StwCompanyModel(company_id=key, source="app", name=key))
    run(FIXTURE)
    by_isin = {x.isin: x.company_id for x in _all(pg, VoteMeetingModel)}
    assert by_isin == {"US0378331005": "isin_US0378331005", "JP3633400001": str(toyota), "FR0000130809": None}


def test_rerun_refreshes_company_only(run, pg):
    run(FIXTURE)
    with transaction(pg) as s:
        resolve_company(s, CompanyRef(company_id="isin_US0378331005", name="Apple", isin="US0378331005"))
        s.add(StwCompanyModel(company_id="isin_US0378331005", source="app", name="Apple"))
    res = run(FIXTURE)
    assert res.output.strip() == "meetings 0, items 0, decisions 0 created"
    assert _counts(pg) == [3, 10, 10]
    assert {x.company_id for x in _all(pg, VoteMeetingModel)} == {None, "isin_US0378331005"}


def test_no_csv_exits_1(run, tmp_path):
    res = run(tmp_path)
    assert res.exit_code == 1
    assert "no .csv files" in res.output


@pytest.mark.slow
def test_ac35_ac36_ac37_committed_csvs(run, pg):
    assert run(COMMITTED).exit_code == 0
    assert _counts(pg) == [4131, 61964, 59786]
    res = run(COMMITTED)  # AC-36
    assert res.output.strip() == "meetings 0, items 0, decisions 0 created"
    assert _counts(pg) == [4131, 61964, 59786]
    with transaction(pg) as s:  # AC-37
        votes = s.scalars(select(VoteDecisionModel.vote).where(VoteDecisionModel.vote_label.in_(["ONE YEAR", "1 YEAR"]))).all()
    assert len(votes) == 122 and set(votes) == {"one_year"}


def test_registry_match_isin_under_other_universe_id(run, pg):
    with transaction(pg) as s:
        toyota = resolve_company(s, CompanyRef(company_id="toyota_jp", name="Toyota", isin="JP3633400001")).company_id
        s.add(StwCompanyModel(company_id=str(toyota), source="app", name="Toyota"))
        # ISIN registered without an stw row: falls through to the CUSIP
        socgen = resolve_company(s, CompanyRef(company_id="isin_FR0000130809", name="SocGen", isin="FR0000130809")).company_id
        other = resolve_company(s, CompanyRef(company_id="socgen_fr", name="SocGen listing")).company_id
        s.add(m.CompanyIdentifier(company_id=other, scheme="CUSIP", value="F43638141"))
        s.add(StwCompanyModel(company_id=str(other), source="app", name="SocGen"))
        assert socgen != other
    run(FIXTURE)
    by_isin = {x.isin: x.company_id for x in _all(pg, VoteMeetingModel)}
    assert by_isin == {"US0378331005": None, "JP3633400001": str(toyota), "FR0000130809": str(other)}


# --- spec vote-abstain-and-seed-fixes: against_management follows the vote-intake rule ------------------------------
# The CSV's management_recommendation is the filed "voted FOR or AGAINST management's recommendation" (Form N-PX 1(l)).

ABSTAIN = [("ABSTAIN", "AGAINST", "AGAINST"), ("ABSTAIN", "FOR", "AGAINST"), ("ABSTAIN", "NONE", "")]
WITHHOLD = [("WITHHOLD", "AGAINST", "AGAINST"), ("WITHHOLD", "FOR", "AGAINST")]


def _csv(directory, name, records):
    """One meeting dated 03/10/2026, one record per (how_voted, management_recommendation, for_against_management)."""
    header = FIXTURE.joinpath("fixture.csv").read_text(encoding="utf-8").splitlines()[0]
    lines = [header] + [
        f"2026-06-30,0000000000-26-000001,Gamma SE,123456789,XS0000000001,,03/10/2026,{name} item {i},,DIRECTOR ELECTIONS,,ISSUER,"
        f"100.000000,0,{vote},100.000000,{rec},{fam},,S000000001"
        for i, (vote, rec, fam) in enumerate(records)
    ]
    directory.mkdir(exist_ok=True)
    (directory / f"{name}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _flags(dsn):
    with transaction(dsn) as s:
        rows = s.execute(select(VoteDecisionModel.external_id, VoteDecisionModel.against_management).where(VoteDecisionModel.source == "npx_urth_demo"))
        return [f for _, f in sorted(rows, key=lambda r: (r[0].split(":")[0], int(r[0].split(":")[1])))]


@pytest.mark.parametrize(("records", "flags"), [
    (ABSTAIN, [None, None, None]),
    (WITHHOLD, [True, False]),
    ([("AGAINST", "FOR", "AGAINST"), ("FOR", "AGAINST", "AGAINST"), ("FOR", "FOR", "FOR")], [False, True, False]),
])  # fmt: skip
def test_against_management_follows_intake_rule_vote_abstain_ac1_ac2_ac3(run, pg, tmp_path, records, flags):
    _csv(tmp_path / "npx", "a", records)
    assert run(tmp_path / "npx").exit_code == 0
    assert _flags(pg) == flags


def test_rerun_refreshes_stored_flag_of_npx_rows_only_vote_abstain_ac4_ac5_ac6_ac29(run, pg, tmp_path):
    _csv(tmp_path / "npx", "a", ABSTAIN)
    _csv(tmp_path / "npx", "b", WITHHOLD)
    run(tmp_path / "npx")
    with transaction(pg) as s:
        item = s.scalar(select(VoteItemModel.item_id).limit(1))
        s.add(VoteDecisionModel(decision_id="api1", source="api", external_id="api1", item_id=item, vote="abstain"))
        s.flush()
        s.execute(update(VoteDecisionModel).values(against_management=True))
    res = run(tmp_path / "npx")
    assert (res.exit_code, res.output.strip()) == (0, "meetings 0, items 0, decisions 0 created")
    assert _flags(pg) == [None, None, None, True, False]
    assert _counts(pg)[2] == 5
    with transaction(pg) as s:
        assert s.scalar(select(VoteDecisionModel.against_management).where(VoteDecisionModel.source == "api")) is True


@pytest.mark.slow
def test_committed_csvs_against_management_vote_abstain_ac7_ac8(run, pg):
    assert run(COMMITTED).exit_code == 0
    with transaction(pg) as s:
        npx = select(func.count()).select_from(VoteDecisionModel).where(VoteDecisionModel.source == "npx_urth_demo")
        assert s.scalar(npx.where(VoteDecisionModel.against_management.is_(True))) == 2011
        assert s.scalar(npx.where(VoteDecisionModel.vote == "abstain", VoteDecisionModel.against_management.is_not(None))) == 0


def test_edited_csv_rewrites_decisions_whose_line_shifted(run, pg, tmp_path):  # audit B2-G11
    src = (FIXTURE / "fixture.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    (tmp_path / "fixture.csv").write_text("".join(src), encoding="utf-8")
    assert run(tmp_path).exit_code == 0
    # drop line 3 (the Say-on-Pay AGAINST vote): every later line moves up by one
    (tmp_path / "fixture.csv").write_text("".join(src[:2] + src[3:]), encoding="utf-8")
    res = run(tmp_path)
    assert res.exit_code == 0, res.output
    with transaction(pg) as s:
        by_ext = {d.external_id: (d.vote_label, d.shares_voted) for d in s.scalars(select(VoteDecisionModel))}
    assert by_ext["fixture.csv:3"] == ("FOR", 600)  # was the AGAINST row; line 3 is now the first Bini Smaghi row


# --- the filed column says how the vote stood to management's recommendation, not what management recommended ---------


def _items(dsn):
    return {i.description: i.management_recommendation for i in _all(dsn, VoteItemModel)}


def test_filed_column_is_turned_into_managements_recommendation(run, pg, tmp_path):
    _csv(tmp_path / "npx", "a", [("AGAINST", "FOR", ""), ("AGAINST", "AGAINST", ""), ("FOR", "FOR", ""), ("FOR", "AGAINST", ""),
                                 ("WITHHOLD", "AGAINST", ""), ("ABSTAIN", "AGAINST", ""), ("ONE YEAR", "FOR", ""), ("FOR", "NONE", "")])  # fmt: skip
    assert run(tmp_path / "npx").exit_code == 0
    assert [_items(pg)[f"a item {i}"] for i in range(8)] == ["against", "for", "for", "against", "for", None, None, None]


def test_split_vote_takes_the_recommendation_from_the_part_that_tells_it(run, pg, tmp_path):
    _csv(tmp_path / "npx", "a", [("ABSTAIN", "AGAINST", ""), ("FOR", "FOR", "")])
    path = tmp_path / "npx" / "a.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("a item 1", "a item 0"), encoding="utf-8")
    assert run(tmp_path / "npx").exit_code == 0
    assert _items(pg) == {"a item 0": "for"}


def test_rerun_corrects_the_stored_recommendation_of_npx_items(run, pg, tmp_path):
    _csv(tmp_path / "npx", "a", [("AGAINST", "FOR", "")])
    run(tmp_path / "npx")
    with transaction(pg) as s:
        s.execute(update(VoteItemModel).values(management_recommendation="for"))
    assert run(tmp_path / "npx").output.strip() == "meetings 0, items 0, decisions 0 created"
    assert _items(pg) == {"a item 0": "against"}
