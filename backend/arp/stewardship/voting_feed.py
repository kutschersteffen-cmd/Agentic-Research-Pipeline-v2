"""The Proxy Voting -> stewardship handoff (process gap #2).

Reads every proxy_voting run: the policy's recommendation, the person's
decision and whether it was cast, per ballot item. Stewardship sees these
two ways:

- `items()`: one row per ballot item, for stage 4 (voting) and stage 5
  (the checkpoint's review of votes cast against the policy).
- `issuer_fields()`: counts per issuer as company fields (`vote.*`), so the
  monitoring, coverage and escalation rules can use them. The house
  monitoring rules turn a vote against management into a `vote_outcome`
  trigger, which opens an engagement like any other trigger.
"""

from __future__ import annotations

from collections import defaultdict

from arp.storage.run_store import RunStore

AGAINST = {"against", "withhold"}


def items(_run_store: RunStore) -> list[dict]:
    """Legacy proxy_voting runs are retired; verified proxy votes are queried from Postgres vote tables."""
    return []


def issuer_fields(rows: list[dict]) -> dict[str, dict]:
    """issuer id -> `vote.*` company fields, over decided and cast items only."""
    fields: dict[str, dict] = defaultdict(
        lambda: {"vote.decided": 0, "vote.against_management": 0, "vote.against_management_non_demo": 0, "vote.overrode_policy": 0,
                 "vote.last_meeting_date": None}
    )
    for r in rows:
        if r["vote"] is None:
            continue
        f = fields[r["company_id"]]
        f["vote.decided"] += 1
        f["vote.against_management"] += r["against_management"]
        f["vote.against_management_non_demo"] += r["against_management"] and not r.get("demo")  # run rows are never demo
        f["vote.overrode_policy"] += r["overrode_policy"]
        f["vote.last_meeting_date"] = max(filter(None, [f["vote.last_meeting_date"], r["meeting_date"]]), default=None)
    return dict(fields)
