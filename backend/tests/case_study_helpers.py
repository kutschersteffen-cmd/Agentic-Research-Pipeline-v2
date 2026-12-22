"""Issue X of the spec engagement-case-studies, built without a database, and the people who work on it."""

from __future__ import annotations

from dataclasses import replace

from arp.domains.stewardiq.case_studies import document
from arp.domains.stewardiq.case_studies.content import FactView, Inputs, build
from arp.schemas.engagement import (
    Commitment,
    CommitmentStatus,
    Contact,
    CorrespondenceEntry,
    CorrespondenceType,
    EngagementIssue,
    EngagementRecord,
    IssueStatus,
    Objective,
    ObjectiveResult,
    ObjectiveType,
)

A, B = "analyst_a", "approver_b"


def issue_x(**over) -> EngagementIssue:
    """Closed on 2026-05-04: one objective, one meeting, one verified commitment, the closing activity."""
    fields = dict(
        issue_id="iss_x", theme="climate_transition", opened_at="2025-02-03T09:00:00+00:00", status=IssueStatus.CLOSED,
        rationale="No target for scope 1 emissions.",
        objectives=[Objective(
            objective_id="obj_1", description="Set a 2030 target", objective_type=ObjectiveType.STRATEGIC,
            target_date="2026-06-30", result=ObjectiveResult.ACHIEVED, outcome="Target of 30 % published.",
        )],
        correspondence=[
            CorrespondenceEntry(date="2025-04-10T10:00:00+00:00", type=CorrespondenceType.MEETING, summary="Met Erika Muster.", logged_by="logger_one"),
            CorrespondenceEntry(date="2026-05-04T10:00:00+00:00", type=CorrespondenceType.OTHER, summary="Outcome (closed): Target set.", logged_by="logger_one"),
        ],
        commitments=[Commitment(
            text="Publish a target", made_at="2025-04-10T09:00:00+00:00", status=CommitmentStatus.VERIFIED,
            validated_at="2026-04-20T09:00:00+00:00", validated_by="checker_one", evidence="Report 2025",
        )],
    )  # fmt: skip
    return EngagementIssue(**{**fields, **over})


def inputs_x(issue: EngagementIssue | None = None, **over) -> Inputs:
    issue = issue or issue_x()
    record = EngagementRecord(
        company_id="alpha", name="Alpha Steel AG", sector="Steel", contacts=[Contact(name="Erika Muster", role="Chair")], issues=[issue]
    )
    base = Inputs(
        record, issue, closed_on="2026-05-04" if issue.status in (IssueStatus.RESOLVED, IssueStatus.CLOSED) else None,
        linked=True, names=("Alpha Steel AG",), identifiers=("DE000A0TEST1",),
    )  # fmt: skip
    return replace(base, **over)


def fact(value: float | None, unit: str | None = "t", *, status: str = "approved", **over) -> FactView:
    return FactView(value=value, unit=unit, status=status, simulated=False, internal_only=False, source="Alpha Steel Annual Report", from_provider=False) if not over else replace(fact(value, unit, status=status), **over)  # fmt: skip


def content_of(inp: Inputs, doc: dict | None = None, anonymous: bool = False):
    return build(inp, doc or document.new_doc(), anonymous)


def codes(version) -> list[tuple[str, str]]:
    return [(p["code"], p["part"]) for p in version.problems]


def doc_with(texts: dict[str, tuple[str, list[str]]] | None = None, figure: dict | None = None) -> dict:
    doc = document.new_doc()
    doc["texts"] = {part: {"value": value, "authors": authors} for part, (value, authors) in (texts or {}).items()}
    doc["figure"] = figure
    return doc


# ---- issue X in the database --------------------------------------------------------------------------------------


def make_x_in_db(dsn: str, *, company_id: str = "alpha", name: str = "Alpha Steel AG", data_source: str = "app", rationale: str | None = "No target for scope 1 emissions.") -> str:
    """Issue X of the spec's test setup, stored: closed by a status event of 2026-05-04. Returns the issue id."""
    from datetime import UTC, datetime

    from sqlalchemy import update

    from arp.db.postgres_models import StwEngagementModel, StwEventModel
    from arp.db.session import transaction
    from arp.storage.postgres_engagement_store import PostgresEngagementStore

    store = PostgresEngagementStore(dsn)
    _, issue = store.open_issue(company_id, name, theme="climate_transition", sector="Steel")
    store.add_contact(company_id, Contact(name="Erika Muster", role="Chair"))
    for objective in issue_x().objectives:
        store.add_objective(company_id, issue.issue_id, objective.model_copy(update={"objective_id": f"obj_{issue.issue_id}"}))
    for entry in issue_x().correspondence:
        store.add_correspondence(company_id, issue.issue_id, entry.model_copy(update={"entry_id": f"{entry.entry_id}_{issue.issue_id}"}))
    for commitment in issue_x().commitments:
        store.add_commitment(company_id, issue.issue_id, commitment.model_copy(update={"commitment_id": f"cmt_{issue.issue_id}"}))
    store.set_issue_status(company_id, issue.issue_id, IssueStatus.CLOSED)
    with transaction(dsn) as s:
        s.execute(
            update(StwEngagementModel).where(StwEngagementModel.engagement_id == issue.issue_id)
            .values(started_at=datetime(2025, 2, 3, 9, tzinfo=UTC), rationale=rationale, source=data_source)
        )  # fmt: skip
        s.execute(update(StwEventModel).where(StwEventModel.event_type == "issue_status_changed").values(at=datetime(2026, 5, 4, 12, tzinfo=UTC)))
    return issue.issue_id
