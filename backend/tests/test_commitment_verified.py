from arp.schemas.engagement import (
    Commitment,
    CommitmentStatus,
    IssueStatus,
    MilestoneStage,
    TriggerSource,
    log_commitment_verified,
)
from arp.storage.postgres_engagement_store import PostgresEngagementStore


def _open_issue(store):
    _record, issue = store.open_issue("C1", "Acme Corp", theme="climate", source=TriggerSource.MANUAL)
    return issue


def _with_commitments(store, issue, *texts):
    for text in texts:
        store.add_commitment("C1", issue.issue_id, Commitment(text=text))
    return store.set_milestone_stage("C1", issue.issue_id, MilestoneStage.COMMITMENT_MADE)


def test_log_commitment_verified_resolves_issue_when_all_verified(pg):
    store = PostgresEngagementStore(pg)
    issue = _open_issue(store)
    record = _with_commitments(store, issue, "Publish transition plan.")
    commitment_id = record.issues[0].commitments[0].commitment_id

    record = log_commitment_verified(store, "C1", issue.issue_id, commitment_id, "jane.pm")
    updated = record.issues[0]
    assert updated.commitments[0].status == CommitmentStatus.VERIFIED
    assert updated.milestone_stage == MilestoneStage.COMMITMENT_VERIFIED
    assert updated.status == IssueStatus.RESOLVED


def test_log_commitment_verified_does_not_resolve_when_other_commitments_open(pg):
    store = PostgresEngagementStore(pg)
    issue = _open_issue(store)
    record = _with_commitments(store, issue, "Publish transition plan.", "Appoint a board sponsor.")
    first_id = record.issues[0].commitments[0].commitment_id

    record = log_commitment_verified(store, "C1", issue.issue_id, first_id, "jane.pm")
    updated = record.issues[0]
    assert updated.milestone_stage == MilestoneStage.COMMITMENT_MADE
    assert updated.status == IssueStatus.OPEN
