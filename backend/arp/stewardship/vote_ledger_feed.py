"""Votes from the vote ledger (vote_meetings, vote_items, vote_decisions) for stewardship monitoring."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select

from arp.db import models as m
from arp.db.companies import normalise_identifier
from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.stewardship.npx_load import SOURCE as FILING_SOURCE

VOTE_WINDOW_DAYS = 365  # days a vote stays in the monitoring window

DEMO_SOURCES = ("mock_voice_seed", FILING_SOURCE, "cockpit_demo")
HOUSE_SOURCE = "vds"  # the votes of our own funds (loaded by arp.domains.stewardiq.vds_load)


def ledger_rows_for_settings(settings, held_isins: dict | None = None) -> list[dict]:
    """`ledger_rows` using the DSN and vote monitoring window from `settings`."""
    from arp.db.session import require_dsn

    return ledger_rows(require_dsn(settings), VOTE_WINDOW_DAYS, held_isins)


def ledger_rows(dsn: str, window_days: int, held_isins: dict | None = None) -> list[dict]:
    """One row per decision on a meeting within `window_days` before the ledger's newest meeting_date."""
    M, D = VoteMeetingModel, VoteDecisionModel
    with transaction(dsn) as s:
        newest = s.scalar(select(func.max(VoteMeetingModel.meeting_date)))
        if newest is None:
            return []
        q = (
            # columns, not ORM objects: building ~60k objects per read was a third of the worklist's ledger time
            select(
                M.isin, M.company_id, M.issuer_name, M.meeting_date, VoteItemModel.item_number,
                VoteItemModel.management_recommendation, D.run_id, D.vote, D.decided_by, D.against_management,
                M.source.label("meeting_source"), D.source.label("decision_source"),
            )  # fmt: skip
            .join(VoteItemModel, VoteItemModel.meeting_id == VoteMeetingModel.meeting_id)
            .join(VoteDecisionModel, VoteDecisionModel.item_id == VoteItemModel.item_id)
            .where(VoteMeetingModel.meeting_date >= newest - timedelta(days=window_days))
        )
        found = s.execute(q).all()
        if any(r.meeting_source == HOUSE_SOURCE for r in found):  # monitoring asks how we voted, not the public fund filing
            found = [r for r in found if r.meeting_source != FILING_SOURCE]
        if not found:
            return []
        held = {} if held_isins is None else held_isins  # ISIN -> house issuer holding it in the latest snapshot
        # monitoring keys on house issuer ids: the house issuer that holds the ISIN wins; else the stewardship company
        # (set only for a known one); else the registry company of the ISIN; else `isin_<ISIN>`
        by_isin = _registry_ids(s, {r.isin for r in found if r.isin and not held.get(r.isin) and r.company_id is None})
        rows = []
        for r in found:
            company_id = held.get(r.isin or "") or r.company_id or by_isin.get(r.isin or "")
            if company_id is None:
                continue
            rows.append(
                {
                    "run_id": r.run_id,
                    "company_id": company_id,
                    "company": r.issuer_name,
                    "meeting_date": r.meeting_date.date().isoformat(),
                    "item": r.item_number,
                    "type": None,
                    "management": r.management_recommendation,
                    "policy": None,
                    "vote": r.vote,
                    "status": "cast",
                    "decided_by": r.decided_by or "",
                    "co_signed_by": None,
                    "note": None,
                    "overrode_policy": False,
                    "against_management": bool(r.against_management),
                    "demo": r.meeting_source in DEMO_SOURCES or r.decision_source in DEMO_SOURCES,
                }
            )
        return rows


def issuer_fields(rows: list[dict]) -> dict[str, dict]:
    """issuer id -> `vote.*` company fields, over decided and cast items only."""
    fields: dict[str, dict] = defaultdict(
        lambda: {
            "vote.decided": 0,
            "vote.against_management": 0,
            "vote.against_management_non_demo": 0,
            "vote.overrode_policy": 0,
            "vote.last_meeting_date": None,
        }
    )
    for r in rows:
        if r["vote"] is None:
            continue
        f = fields[r["company_id"]]
        f["vote.decided"] += 1
        f["vote.against_management"] += r["against_management"]
        f["vote.against_management_non_demo"] += r["against_management"] and not r.get("demo")
        f["vote.overrode_policy"] += r["overrode_policy"]
        f["vote.last_meeting_date"] = max(filter(None, [f["vote.last_meeting_date"], r["meeting_date"]]), default=None)
    return dict(fields)


def _registry_ids(s, isins: set[str]) -> dict[str, str]:
    """ISIN -> the id of the registry company it names, else `isin_<ISIN>`."""
    keys = {normalise_identifier(m.IdScheme.ISIN, i): i for i in isins}
    ids = m.CompanyIdentifier
    q = select(ids.value, ids.company_id).where(ids.scheme == m.IdScheme.ISIN, ids.value.in_(keys), ids.valid_to.is_(None))
    return {i: f"isin_{i}" for i in isins} | {keys[value]: str(company) for value, company in s.execute(q)}
