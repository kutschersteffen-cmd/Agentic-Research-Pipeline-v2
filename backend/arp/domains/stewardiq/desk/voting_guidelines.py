"""The voting guidelines as Standards shows them (spec `engagement-desk`, slice 4): read from the active house policy, which only
the Proxy Desk changes, with their theme and how many held companies one of them objected to."""

from __future__ import annotations

import re

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.domains.stewardiq.desk.themes import ThemeId
from arp.domains.stewardiq.war_room import _rows
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.voting import CHECK_IDS
from arp.stewardship.voting_rules import starter
from arp.stewardship.voting_rules_check import leaves

_POLICY = "voting_guidelines"
# Policy issue -> theme. A whole issue id goes before its first part; `audit` and `general` have no theme.
_THEME_OF_ISSUE: dict[str, ThemeId] = {
    "gov.tax_transparency": "financial_matters", "gov.controversy_accountability": "norm_violations",
    "climate": "transition", "nature": "nature", "capital": "financial_matters", "social": "supply_chain_human_rights",
    "board": "corporate_governance", "pay": "corporate_governance", "gov": "corporate_governance", "rights": "corporate_governance",
    "stewardship": "corporate_governance",
}


class VotingGuideline(BaseModel):
    id: str
    text: str
    theme_id: ThemeId | None
    checked_with: str | None  # the key of the first fact its rules read; the page has the words for it
    by_person: bool  # its rules read no fact, so a person decides
    action: str
    not_met: int | None  # held companies it objected to; null when none was checked


class HousePolicy(BaseModel):
    version: int
    released_by: str | None
    released_at: str | None


def theme_of_issue(issue_id: str) -> ThemeId | None:
    return _THEME_OF_ISSUE.get(issue_id) or _THEME_OF_ISSUE.get(issue_id.partition(".")[0])


def voting_guidelines(session: Session, dsn: str, held: list[str] | None) -> tuple[HousePolicy, list[VotingGuideline]]:
    """`held` is None for a user who may not see holdings."""
    store = PolicyStore(dsn)
    activations = store.activations(_POLICY)
    newest = activations[-1] if activations else {"version": 0, "approved_by": None, "approved_at": None}
    content = store.content(_POLICY, newest["version"])
    not_met = _not_met(session, newest["version"], held) if held else {}
    policy = HousePolicy(version=newest["version"], released_by=newest["approved_by"], released_at=newest["approved_at"])
    ids = {p["issue_id"] for p in content["positions"]}
    return policy, [_guideline(p, _rules(content), not_met, ids) for p in content["positions"]]


def _rules(content: dict) -> list[dict]:
    """The rules of the policy. One without rules runs the fixed checks, which read the same facts as the starter rules."""
    return content["rules"] if "rules" in content else [rule for rule in starter()["rules"] if rule["issue_id"] in CHECK_IDS]


def _without_ids(text: str, ids: set[str]) -> str:
    """The text without a round bracket whose whole content is the id of a position (and the space before it); the stored policy keeps it."""
    return re.sub(r"\s*\(([^()]*)\)", lambda m: "" if m.group(1) in ids else m.group(0), text)


def _guideline(position: dict, rules: list[dict], not_met: dict[str, int], ids: set[str]) -> VotingGuideline:
    issue_id = position["issue_id"]
    own = [rule for rule in rules if rule["issue_id"] == issue_id]
    fact = next((leaf["fact"] for rule in own for leaf in leaves(rule.get("fires_if"))), None)
    return VotingGuideline(
        id=issue_id, text=_without_ids(position["rationale"], ids), theme_id=theme_of_issue(issue_id), checked_with=fact, by_person=bool(own) and fact is None,
        action=position["action"], not_met=not_met.get(issue_id))


def _not_met(session: Session, policy_version: int, held: list[str]) -> dict[str, int]:
    """Issue id -> held companies it voted against at the newest meeting where this version of the policy checked it."""
    rows = _rows(session, """
        WITH checked AS (
            SELECT COALESCE(m.company_uuid, s.company_uuid) AS company_uuid, t ->> 'issue_id' AS issue_id, m.meeting_date, m.meeting_id,
                   bool_or(t ->> 'outcome' = 'fired' AND COALESCE(t ->> 'result', 'against') = 'against') AS objected
            FROM vote_recommendations r JOIN vote_meetings m USING (meeting_id) LEFT JOIN stw_companies s ON s.company_id = m.company_id,
                 jsonb_array_elements(r.trace) t
            WHERE r.policy_version = :version AND t ->> 'outcome' IN ('fired', 'passed')
              AND COALESCE(m.company_uuid, s.company_uuid) IN :held
            GROUP BY 1, 2, 3, 4
        ), newest AS (
            SELECT DISTINCT ON (company_uuid, issue_id) issue_id, objected FROM checked
            ORDER BY company_uuid, issue_id, meeting_date DESC NULLS LAST, meeting_id
        )
        SELECT issue_id, COUNT(*) FILTER (WHERE objected) AS not_met FROM newest GROUP BY 1""", version=policy_version, held=held)
    return {r["issue_id"]: r["not_met"] for r in rows}
