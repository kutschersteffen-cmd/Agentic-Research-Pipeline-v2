"""voting-rules-engine slice 3: the numbers of a backtest (`vote_backtest.summarise`), without a database."""

from __future__ import annotations

from arp.domains.stewardiq.vote_backtest import MAX_CHANGES, summarise


def row(n, new, filed=None, *, old=None, season=2025, date="2025-05-14", kind="other", company="Test Corp", conflict=(), provider=()):
    return {"item_id": f"M1-{n}", "meeting_id": "M1", "company": company, "season": season, "date": date, "kind": kind, "new": new, "old": old,
            "rule_ids": [f"r{n}"], "conflict": list(conflict), "votes": [filed] if filed else [], "provider": list(provider)}  # fmt: skip


def test_shares_and_agreement_of_one_meeting():  # AC-35
    rows = [row(1, "for", "for"), row(2, "against", "against"), row(3, "against", "for"), row(4, "refer", "for")]
    total = summarise(rows, with_baseline=False, with_provider=False)["total"]
    assert (total["items"], total["meetings"], total["refer_pct"], total["against_pct"]) == (4, 1, 25.0, 66.7)
    assert total["directions"] == {"for": 1, "against": 2, "refer": 1}
    assert total["vs_votes"] == {"checked": 3, "agreement_pct": 66.7} and total["vs_provider"] is None and total["baseline"] is None


def test_a_policy_withhold_counts_as_against_like_a_filed_one():  # AC-36
    from arp.domains.stewardiq.vote_backtest import _direction

    assert _direction("withhold") == "against"
    total = summarise([row(1, "against", "withhold")], False, False)["total"]
    assert total["vs_votes"] == {"checked": 1, "agreement_pct": 100.0}


def test_zero_denominators_give_none():
    total = summarise([row(1, "refer")], False, False)["total"]
    assert (total["refer_pct"], total["against_pct"], total["vs_votes"]) == (100.0, None, {"checked": 0, "agreement_pct": None})
    assert summarise([], False, False)["seasons"] == {} and summarise([], False, False)["total"]["items"] == 0


def test_seasons_changes_conflicts_and_kinds():
    rows = [row(1, "against", old="refer", kind="say_on_pay"), row(2, "for", old="refer", date="2026-05-14", season=2026), row(3, "for", old="for"),
            row(4, "against", old="for", date="2026-05-14", season=2026, company="Other Co", conflict=["c.a", "c.b"], provider=["for"]),
            row(5, "for", old="against", date="2026-06-01", season=2026)]  # fmt: skip
    got = summarise(rows, with_baseline=True, with_provider=True)
    assert list(got["seasons"]) == ["2025", "2026"] and got["seasons"]["2025"]["items"] == 2 and got["seasons"]["2026"]["items"] == 3
    total = got["total"]
    assert (total["changed"], total["changed_companies"], got["changes_total"]) == (4, 2, 4)
    assert total["conflicts"] == [{"item_id": "M1-4", "rule_ids": ["c.a", "c.b"]}]
    assert total["by_kind"]["say_on_pay"] == {"items": 1, "refer": 0, "against": 1, "changed": 1}
    assert total["baseline"]["directions"] == {"refer": 2, "for": 2, "against": 1} and total["vs_provider"]["checked"] == 1
    # to or from against first, then the newest meeting, then the item id
    assert [c["item_id"] for c in got["changes"]] == ["M1-5", "M1-4", "M1-1", "M1-2"]
    assert got["changes"][0] == {"item_id": "M1-5", "company": "Test Corp", "season": 2026, "kind": "other", "from": "against", "to": "for", "rule_ids": ["r5"]}


def test_the_list_of_changes_is_capped():
    rows = [row(n, "for", old="refer") for n in range(MAX_CHANGES + 5)]
    got = summarise(rows, True, False)
    assert len(got["changes"]) == MAX_CHANGES and got["changes_total"] == MAX_CHANGES + 5
