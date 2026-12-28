from datetime import UTC, datetime, timedelta

from arp.domains.stewardiq.agents.triggers import is_stalled
from arp.schemas.engagement import (
    EngagementIssue,
    IssueStatus,
    MilestoneStage,
    MilestoneTransition,
    TriggerSource,
)


def _issue(**overrides) -> EngagementIssue:
    defaults = dict(theme="climate", source=TriggerSource.MANUAL)
    defaults.update(overrides)
    return EngagementIssue(**defaults)


def test_is_stalled_false_for_recent_activity():
    issue = _issue(opened_at=datetime.now(UTC).isoformat())
    assert is_stalled(issue, sla_days=45) is False


def test_is_stalled_true_past_sla_with_no_activity():
    old = (datetime.now(UTC) - timedelta(days=90)).isoformat()
    issue = _issue(opened_at=old)
    assert is_stalled(issue, sla_days=45) is True


def test_is_stalled_uses_latest_milestone_transition_not_opened_at():
    old = (datetime.now(UTC) - timedelta(days=90)).isoformat()
    recent = datetime.now(UTC).isoformat()
    issue = _issue(opened_at=old, milestone_history=[MilestoneTransition(stage=MilestoneStage.CONTACTED, changed_at=recent)])
    assert is_stalled(issue, sla_days=45) is False


def test_is_stalled_never_true_for_resolved_issue():
    old = (datetime.now(UTC) - timedelta(days=900)).isoformat()
    issue = _issue(opened_at=old, status=IssueStatus.RESOLVED)
    assert is_stalled(issue, sla_days=45) is False
