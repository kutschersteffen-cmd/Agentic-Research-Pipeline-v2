from __future__ import annotations

from datetime import date

import pytest

from arp.schemas.engagement import (
    Commitment,
    EngagementIssue,
    EngagementRecord,
)
from arp.stewardship import worklist

pytestmark = pytest.mark.usefixtures("pg")

TODAY = date(2026, 9, 27)


@pytest.mark.parametrize("due", ["end of 2026", "31/12/2025"])
def test_a_free_text_due_date_counts_as_no_due_date(due):
    issue = EngagementIssue(theme="t", commitments=[Commitment(text="x", target_date=due)])
    records = [EngagementRecord(company_id="C", name="C", issues=[issue])]
    sample = {"issuers": [{"issuer_id": "C", "name": "C", "sector": "x", "holding": {}}]}
    [row] = worklist.indicators(sample, records, [], {"C": ("monitor", False)}, {}, {}, TODAY)
    assert row["overdue_commitments"] == 0
