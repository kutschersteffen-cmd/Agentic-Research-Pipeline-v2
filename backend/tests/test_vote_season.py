"""stewardiq-stewardos slice 1b: the shadow-season rules as pure functions (arp/domains/stewardiq/vote_season.py) and the
N-PX quarantine reasons (arp/stewardship/npx_load.py); no database."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from arp.domains.stewardiq import vote_season as season
from arp.domains.stewardiq import vote_workflow as wf
from arp.stewardship.npx_load import quarantine_reasons


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.mark.parametrize(
    ("cutoff", "tz", "expected"),
    [
        ("2025-05-07T10:00:00Z", None, "2025-05-05T10:00:00Z"),  # AC-146: Wednesday back to Monday
        ("2025-05-11T10:00:00Z", None, "2025-05-08T10:00:00Z"),  # Sunday back to Thursday
        ("2025-05-12T16:00:00Z", None, "2025-05-08T16:00:00Z"),  # Monday back over the weekend
        ("2025-05-12T03:00:00Z", "America/New_York", "2025-05-09T03:00:00Z"),  # AC-204: counted in the market's day
        ("2025-03-10T12:00:00Z", "America/New_York", "2025-03-06T13:00:00Z"),  # across the US clock change: same local time of day
    ],
)
def test_ready_by_counts_two_business_days_back(cutoff, tz, expected):
    assert season.ready_by(at(cutoff), tz) == at(expected)


def test_dates_lie_before_the_meeting_day_of_the_market():  # AC-144, AC-207
    meeting = at("2025-05-14T00:00:00Z")
    season.check_dates(meeting, date(2025, 5, 13), at("2025-05-13T23:59:00Z"), None)
    season.check_dates(meeting, None, at("2025-05-14T03:59:00Z"), "America/New_York")
    with pytest.raises(wf.VoteRefused, match="cutoff_at must be before the meeting date"):
        season.check_dates(meeting, None, at("2025-05-14T04:00:00Z"), "America/New_York")
    with pytest.raises(wf.VoteRefused, match="record_date must be before the meeting date"):
        season.check_dates(meeting, date(2025, 5, 14), None, None)
    with pytest.raises(wf.VoteRefused, match="Unknown time zone 'Mars/Olympus'"):
        season.zone("Mars/Olympus")


def test_fiscal_period_and_reason_checks():  # AC-138, AC-139
    season.check_fiscal_period("audit_fees", "FY2025", required=True)
    season.check_fiscal_period("mandates", None, required=False)
    for key, period, required, message in (("audit_fees", None, True, "fiscal_period is required for audit_fees"),
                                           ("mandates", "2025", False, "fiscal_period must look like FY2025"),
                                           ("mandates", "FY25", False, "fiscal_period must look like FY2025")):  # fmt: skip
        with pytest.raises(wf.VoteRefused, match=message):
            season.check_fiscal_period(key, period, required=required)
    assert season.check_reason(" " + "x" * 20 + " ") == "x" * 20
    with pytest.raises(wf.VoteRefused, match="reason needs at least 20 characters"):
        season.check_reason("too short")


def test_withhold_counts_as_against_and_a_split_item_does_not_count():  # AC-131b, AC-131c
    assert season.compared_value(["for"]) == "for"
    assert season.compared_value(["against", "withhold"]) == "against"
    assert season.compared_value(["for", "against"]) is None
    assert season.compared_value(["other", None]) is None
    assert season.compared_value(["abstain"]) == "abstain"


def test_abstain_never_agrees_and_refer_is_not_checkable():  # AC-129
    items = [
        {"item_id": "a", "policy": "for", "filed": "for", "class": None},
        {"item_id": "b", "policy": "against", "filed": "abstain", "class": None},
        {"item_id": "c", "policy": "against", "filed": "for", "class": "judgment"},
        {"item_id": "d", "policy": "refer", "filed": "for", "class": None},
        {"item_id": "e", "policy": "for", "filed": None, "class": None},
    ]
    got = season.compare(items)
    assert (got["checked"], got["agreement_pct"], got["not_checkable"]) == (3, 33.3, 1)
    assert [d["item_id"] for d in got["disagreements"]] == ["b", "c"]
    assert got["by_class"] == {"factual_error": 0, "policy_difference": 0, "timing": 0, "judgment": 1, "open": 1}
    assert season.compare([])["agreement_pct"] is None


def test_readiness_splits_automatic_and_specialist_and_flags_late_items():  # AC-147, AC-148b
    ready_by = at("2025-05-08T16:00:00Z")
    items = [
        {"created_at": at("2025-05-01T00:00:00Z"), "status": "approved", "approved_at": at("2025-05-08T16:00:00Z"), "policy_direction": "for"},
        {"created_at": at("2025-05-01T00:00:00Z"), "status": "approved", "approved_at": at("2025-05-09T00:00:00Z"), "policy_direction": "against"},
        {"created_at": at("2025-05-01T00:00:00Z"), "status": "refer", "approved_at": None, "policy_direction": "refer"},
        {"created_at": None, "status": None, "approved_at": None, "policy_direction": None},  # no recommendation: a specialist item, never ready
        {"created_at": at("2025-05-09T00:00:00Z"), "status": "evaluated", "approved_at": None, "policy_direction": "for"},  # late
    ]
    got = season.readiness([{"ready_by": ready_by, "items": items}, {"ready_by": at("2099-01-01T00:00:00Z"), "items": items}], datetime.now(UTC))
    assert got == {"meetings": 1, "items": 4, "ready": 1, "ready_pct": 25.0, "late": 1, "automatic": {"items": 2, "ready": 1},
                   "specialist": {"items": 2, "ready": 0}, "target_pct": 95}  # fmt: skip


def test_ledger_line_leaves_out_zero_counts():  # AC-133, AC-150
    assert season.ledger_line(7, 4, {"a": 1, "b": 0, "c": 2}) == "rows 7: accepted 4, quarantined 3 (a 1, c 2)"
    assert season.ledger_line(2, 2, {"a": 0}) == "rows 2: accepted 2, quarantined 0"


def row(cells, vote, item="m|d1", file="f.csv"):
    return {"file": file, "cells": cells, "item": item, "vote": vote}


def test_quarantine_reasons_in_order():  # AC-132, AC-210
    rows = [
        row(("a",), "FOR", "i1"), row(("a",), "FOR", "i1"),  # a second identical row
        row(("b",), "", "i2"), row(("c",), "SPLIT", "i3"),
        row(("d",), "FOR", "i4"), row(("e",), "AGAINST", "i4"),  # the same item with two votes
        row(("f",), "FOR", "i5"), row(("f",), "FOR", "i5", file="g.csv"),  # the same cells in another file are not a duplicate
    ]
    assert quarantine_reasons(rows) == [None, "duplicate_row", "no_vote", "unknown_vote", "conflicting_votes", "conflicting_votes", None, None]
