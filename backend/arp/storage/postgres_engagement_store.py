"""Postgres engagement store (spec "Store and callers"): the same public surface as the file-based
EngagementStore, on the stw_* tables, plus VOICE objectives. Every write that changes data adds one
stw_events row; a write that changes nothing adds none."""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import DateTime, func, inspect, select, text, true
from sqlalchemy.orm import Session

from arp.core.errors import ClientInputError
from arp.core.safe_path import safe_id
from arp.db.companies import registry_ids
from arp.db.postgres_models import (
    StwActivityModel,
    StwCommitmentModel,
    StwCompanyModel,
    StwContactModel,
    StwEngagementModel,
    StwEventModel,
    StwObjectiveModel,
    StwTransitionModel,
)
from arp.db.session import transaction
from arp.schemas.common import new_id, now_iso
from arp.schemas.engagement import (
    Commitment,
    CommitmentStatus,
    Contact,
    CorrespondenceEntry,
    EngagementIssue,
    EngagementRecord,
    EscalationStage,
    EscalationTransition,
    IssueSeverity,
    IssueStatus,
    MilestoneStage,
    MilestoneTransition,
    Objective,
    TriggerSource,
)

_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('engagement:' || :id))")  # own keyspace, apart from publish/facts.py
DESK_EVENT = "desk"
_FIELD_NAMES = {"occurred_at": "date"}  # column -> pydantic field, where they differ for client input


def _ts(value: str | None, field: str = "timestamp") -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ClientInputError(f"{field} is not an ISO 8601 timestamp: {value!r}") from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _row(model, obj: BaseModel, **extra):
    """ORM row from a pydantic object: fields matched to columns by name, `extra` wins, ISO strings parsed."""
    values = {"source": "app", **obj.model_dump(mode="json"), **extra}
    return model(
        **{
            c.key: _ts(values[c.key], _FIELD_NAMES.get(c.key, c.key)) if isinstance(c.type, DateTime) else values[c.key]
            for c in model.__table__.columns
            if c.key in values
        }
    )


def _cols(row, **renames: str) -> dict:
    """Column values of `row`, NULLs dropped (the pydantic default applies), timestamps as UTC ISO strings;
    `renames` maps field name -> column name, applied in order."""
    out = {}
    for c in row.__table__.columns:
        value = getattr(row, c.key)
        if value is not None:
            out[c.key] = value.astimezone(UTC).isoformat() if isinstance(value, datetime) else value
    for field, column in renames.items():
        if column in out:
            out[field] = out.pop(column)
    return out


def _entry(row: StwActivityModel) -> CorrespondenceEntry:
    # intake may store an activity without a summary (the column is nullable); it reads as an empty one
    return CorrespondenceEntry.model_validate({"summary": ""} | _cols(row, entry_id="activity_id", date="occurred_at"))


def _objective(row: StwObjectiveModel) -> Objective:
    # intake requires a description, but an older or directly written row may have none: it reads as an empty one
    return Objective.model_validate({"description": ""} | _cols(row))


class PostgresEngagementStore:
    """Drop-in for EngagementStore (arp/storage/engagement_store.py) on the stw_* tables. Rows it writes
    carry source = 'app' (or the object's own source) and no external_id."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self._local = threading.local()  # the transaction a lock() on this thread holds

    @contextmanager
    def _session(self) -> Iterator[Session]:
        held = getattr(self._local, "session", None)
        if held is not None:
            yield held
            return
        with transaction(self.dsn) as session:
            yield session

    @contextmanager
    def lock(self, company_id: str) -> Iterator[Session]:
        """One write transaction holding a per-company advisory lock until commit. Re-entrant on the
        same thread: a nested lock() joins the open transaction. Yields its session, for columns no method here sets."""
        safe_id(company_id, label="company_id")  # same 4xx as the file store for malformed ids
        with self._session() as session:
            session.execute(_LOCK, {"id": company_id})
            outer = getattr(self._local, "session", None) is None
            self._local.session = session
            try:
                yield session
            finally:
                if outer:
                    self._local.session = None

    @property
    def _tx(self) -> Session:
        return self._local.session

    def _add(self, row) -> None:
        """Insert `row`; an id the client chose that already exists (in any company) is a client error."""
        mapper = inspect(type(row))
        key = mapper.primary_key_from_instance(row)
        if self._tx.get(type(row), key) is not None:
            raise ClientInputError(f"{mapper.primary_key[0].key} already exists: {key[0]!r}")
        self._tx.add(row)

    def _log_event(self, company_id: str, event_type: str, detail: dict) -> None:
        self._tx.add(StwEventModel(source="app", company_id=company_id, event_type=event_type, detail=detail, at=_ts(now_iso())))

    def _touch(self, company_id: str) -> None:
        self._tx.get(StwCompanyModel, company_id).updated_at = _ts(now_iso())

    def _read(self, session: Session, company_id: str) -> EngagementRecord | None:
        return self._read_many(session, [company_id]).get(company_id)

    def _read_many(self, session: Session, company_ids: list[str] | None) -> dict[str, EngagementRecord]:
        """The records of these companies (None: every company), one query per table whatever their number."""

        def within(column):
            return true() if company_ids is None else column.in_(company_ids)

        companies = session.scalars(select(StwCompanyModel).where(within(StwCompanyModel.company_id))).all()
        if not companies:
            return {}
        E, Ev = StwEngagementModel, StwEventModel
        engagement_ids = select(E.engagement_id).where(within(E.company_id))

        def created(event_type: str, key: str, column, company):
            # contacts and objectives have no reliable timestamp: their creation event's id is the append order
            seq = select(func.min(Ev.event_id)).where(
                Ev.company_id == company,
                Ev.event_type == event_type,
                Ev.detail[key].astext == column,
            )
            return seq.scalar_subquery().asc().nulls_last()

        def children(query, order):
            grouped = defaultdict(list)
            for row in session.scalars(query.order_by(*order)):
                grouped[row.engagement_id].append(row)
            return grouped

        Ob, A, C, T = StwObjectiveModel, StwActivityModel, StwCommitmentModel, StwTransitionModel
        objectives = children(
            select(Ob).join(E, E.engagement_id == Ob.engagement_id).where(within(E.company_id)),
            [created("objective_added", "objective_id", Ob.objective_id, E.company_id), Ob.started_at, Ob.objective_id],
        )
        activities = children(select(A).where(A.engagement_id.in_(engagement_ids)), [A.occurred_at, A.activity_id])
        commitments = children(select(C).where(C.engagement_id.in_(engagement_ids)), [C.made_at, C.commitment_id])
        transitions = children(select(T).where(T.engagement_id.in_(engagement_ids)), [T.changed_at, T.transition_id])
        issues = defaultdict(list)
        for row in session.scalars(select(E).where(within(E.company_id)).order_by(E.started_at, E.engagement_id)):
            moves = transitions[row.engagement_id]
            issues[row.company_id].append(
                EngagementIssue.model_validate(
                    _cols(row, issue_id="engagement_id", opened_at="started_at", data_source="source", source="trigger_source")
                    | {
                        "objectives": [_objective(o) for o in objectives[row.engagement_id]],
                        "correspondence": [_entry(a) for a in activities[row.engagement_id]],
                        "commitments": [Commitment.model_validate(_cols(c)) for c in commitments[row.engagement_id]],
                        "milestone_history": [
                            MilestoneTransition.model_validate(_cols(t)) for t in moves if t.kind == "milestone"
                        ],
                        "escalation_history": [
                            EscalationTransition.model_validate(_cols(t)) for t in moves if t.kind == "escalation"
                        ],
                    }
                )
            )
        Ct = StwContactModel
        contacts = defaultdict(list)
        for c in session.scalars(
            select(Ct)
            .where(within(Ct.company_id))
            .order_by(created("contact_added", "contact_id", Ct.contact_id, Ct.company_id), Ct.contact_id)
        ):
            contacts[c.company_id].append(Contact.model_validate(_cols(c)))
        return {
            c.company_id: EngagementRecord.model_validate(_cols(c) | {"contacts": contacts[c.company_id], "issues": issues[c.company_id]})
            for c in companies
        }

    def own_id(self, company_id: str) -> str:
        """The id the record of `company_id` has or gets: the registry id of an older company id, else the id as given."""
        safe_id(company_id, label="company_id")
        with self._session() as session:
            if session.get(StwCompanyModel, company_id) is not None:
                return company_id
            return str(registry_ids(session, [company_id]).get(company_id, company_id))

    def get(self, company_id: str) -> EngagementRecord | None:
        company_id = self.own_id(company_id)
        with self._session() as session:
            return self._read(session, company_id)

    def get_or_create(self, company_id: str, name: str, sector: str | None = None, *, company_uuid: UUID | None = None) -> EngagementRecord:
        """`company_uuid`: the registry company this record stands for; it is stored with a new record."""
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            existing = self.get(company_id)
            if existing is not None:
                return existing
            record = EngagementRecord(company_id=company_id, name=name, sector=sector)
            company_uuid = company_uuid or registry_ids(self._tx, [company_id]).get(company_id)
            self._add(_row(StwCompanyModel, record, company_uuid=company_uuid))
            self._log_event(company_id, "record_created", {})
            return self.get(company_id)

    def list_all(self) -> list[EngagementRecord]:
        with self._session() as session:
            records = self._read_many(session, None)
            return [records[company_id] for company_id in sorted(records)]  # code-point order, as COLLATE "C" on UTF-8

    def events(self, company_id: str) -> list[dict]:
        company_id = self.own_id(company_id)
        with self._session() as session:
            rows = session.scalars(
                select(StwEventModel).where(StwEventModel.company_id == company_id).order_by(StwEventModel.event_id)
            )
            return [
                {"event_type": e.event_type, "at": e.at.astimezone(UTC).isoformat() if e.at else None, **(e.detail or {})}
                for e in rows
            ]

    def closed_at(self) -> dict[str, datetime]:
        """Issue id -> when its last `issue_status_changed` event moved it to `resolved` or `closed`. An issue closed
        without such an event (older data) has no entry."""
        with self._session() as session:
            rows = session.execute(
                select(StwEventModel.detail, StwEventModel.at)
                .where(StwEventModel.event_type == "issue_status_changed")
                .order_by(StwEventModel.event_id)
            ).all()
        done = {IssueStatus.RESOLVED.value, IssueStatus.CLOSED.value}
        return {d["issue_id"]: at for d, at in rows if d.get("status") in done and at is not None}  # later rows overwrite

    def _get_or_raise(self, company_id: str) -> EngagementRecord:
        record = self.get(company_id)
        if record is None:
            raise ValueError(f"Unknown company_id: {company_id}")
        return record

    def _find_issue(self, record: EngagementRecord, issue_id: str) -> EngagementIssue:
        for issue in record.issues:
            if issue.issue_id == issue_id:
                return issue
        raise ValueError(f"Unknown issue_id: {issue_id} for company {record.company_id}")

    def _issue_in(self, company_id: str, issue_id: str) -> EngagementIssue:
        return self._find_issue(self._get_or_raise(company_id), issue_id)

    def _write(self, company_id: str, event_type: str, detail: dict) -> EngagementRecord:
        self._touch(company_id)
        self._log_event(company_id, event_type, detail)
        return self.get(company_id)

    def add_contact(self, company_id: str, contact: Contact) -> EngagementRecord:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._get_or_raise(company_id)
            self._add(_row(StwContactModel, contact, company_id=company_id))
            return self._write(company_id, "contact_added", {"contact_id": contact.contact_id, "name": contact.name})

    def open_issue(
        self,
        company_id: str,
        name: str,
        *,
        theme: str,
        severity: IssueSeverity = IssueSeverity.MEDIUM,
        source: TriggerSource = TriggerSource.MANUAL,
        source_detail: str = "",
        sector: str | None = None,
        company_uuid: UUID | None = None,
    ) -> tuple[EngagementRecord, EngagementIssue]:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self.get_or_create(company_id, name, sector, company_uuid=company_uuid)
            issue = EngagementIssue(theme=theme, severity=severity, source=source, source_detail=source_detail, tags=[theme])
            self._add(
                _row(
                    StwEngagementModel,
                    issue,
                    engagement_id=issue.issue_id,
                    company_id=company_id,
                    started_at=issue.opened_at,
                    trigger_source=source.value,
                    source=issue.data_source,
                    company_uuid=company_uuid,
                )
            )
            record = self._write(company_id, "issue_opened", {"issue_id": issue.issue_id, "theme": theme, "source": source.value})
            return record, issue

    def open_issues_for_theme(self, company_id: str, theme: str) -> list[EngagementIssue]:
        record = self.get(company_id)
        if record is None:
            return []
        return [i for i in record.issues if i.theme == theme and i.status not in (IssueStatus.RESOLVED, IssueStatus.CLOSED)]

    def set_issue_status(self, company_id: str, issue_id: str, status: IssueStatus) -> EngagementRecord:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            if self._issue_in(company_id, issue_id).status == status:
                return self.get(company_id)
            self._tx.get(StwEngagementModel, issue_id).status = status.value
            return self._write(company_id, "issue_status_changed", {"issue_id": issue_id, "status": status.value})

    def add_correspondence(
        self, company_id: str, issue_id: str, entry: CorrespondenceEntry, *, participants: str | None = None, contact: dict | None = None
    ) -> EngagementRecord:
        """`contact`: what the Stewardship page of the company shows beyond the columns (spec company-stewardship-page)."""
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._issue_in(company_id, issue_id)
            self._add(
                _row(
                    StwActivityModel,
                    entry,
                    activity_id=entry.entry_id,
                    engagement_id=issue_id,
                    occurred_at=entry.date,
                    participants=participants,
                    extension_metadata={"contact": contact} if contact else {},
                )
            )
            return self._write(
                company_id, "correspondence_added", {"issue_id": issue_id, "entry_id": entry.entry_id, "type": entry.type.value}
            )

    def set_contact(self, company_id: str, contact_id: str, contact: dict) -> None:
        """Replaces what `add_correspondence` kept as `contact`."""
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            row = self._tx.get(StwActivityModel, contact_id)
            row.extension_metadata = {**(row.extension_metadata or {}), "contact": contact}
            self._log(company_id, "contact_changed", {"issue_id": row.engagement_id, "entry_id": contact_id})

    def set_next_step(self, company_id: str, issue_id: str, step: str, due: date | None) -> EngagementRecord:
        """What we do next on this engagement; it replaces the step set before."""
        return self._put_next_step(company_id, issue_id, "next_step_set", {"text": step, "due": due.isoformat() if due else None})

    def finish_next_step(self, company_id: str, issue_id: str) -> EngagementRecord:
        """The step set before is done, and there is no new one."""
        return self._put_next_step(company_id, issue_id, "next_step_done", None)

    def _put_next_step(self, company_id: str, issue_id: str, change: str, next_step: dict | None) -> EngagementRecord:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._issue_in(company_id, issue_id)
            row = self._tx.get(StwEngagementModel, issue_id)
            row.extension_metadata = {**(row.extension_metadata or {}), "next_step": next_step}
            return self._write(company_id, change, {"issue_id": issue_id, **(next_step or {})})

    def add_commitment(
        self, company_id: str, issue_id: str, commitment: Commitment, *, source_activity_id: str | None = None
    ) -> EngagementRecord:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._issue_in(company_id, issue_id)
            self._tx.flush()  # the contact it came from must be there first
            self._add(_row(StwCommitmentModel, commitment, engagement_id=issue_id, source_activity_id=source_activity_id))
            return self._write(company_id, "commitment_added", {"issue_id": issue_id, "commitment_id": commitment.commitment_id})

    def update_commitment_status(
        self,
        company_id: str,
        issue_id: str,
        commitment_id: str,
        status: CommitmentStatus,
        validated_by: str | None = None,
        evidence: str | None = None,
    ) -> EngagementRecord:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            issue = self._issue_in(company_id, issue_id)
            if not any(c.commitment_id == commitment_id for c in issue.commitments):
                raise ValueError(f"Unknown commitment_id: {commitment_id}")
            row = self._tx.get(StwCommitmentModel, commitment_id)
            row.status, row.validated_by, row.validated_at, row.evidence = status.value, validated_by, _ts(now_iso()), evidence
            return self._write(
                company_id,
                "commitment_status_changed",
                {"issue_id": issue_id, "commitment_id": commitment_id, "status": status.value},
            )

    def _add_transition(self, issue_id: str, kind: str, transition: BaseModel) -> None:
        self._add(_row(StwTransitionModel, transition, transition_id=new_id("trn"), engagement_id=issue_id, kind=kind))

    def set_milestone_stage(
        self, company_id: str, issue_id: str, stage: MilestoneStage, reason: str = "", forward_only: bool = False,
        changed_at: str | None = None,
    ) -> EngagementRecord:
        """`forward_only` leaves an issue that is already at or past `stage` where it is; `changed_at` is now unless given."""
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            issue = self._issue_in(company_id, issue_id)
            order = list(MilestoneStage)
            if forward_only and order.index(issue.milestone_stage) >= order.index(stage):
                return self.get(company_id)
            self._add_transition(issue_id, "milestone", MilestoneTransition(stage=stage, reason=reason, changed_at=changed_at or now_iso()))
            self._tx.get(StwEngagementModel, issue_id).milestone_stage = stage.value
            return self._write(company_id, "milestone_changed", {"issue_id": issue_id, "stage": stage.value, "reason": reason})

    def set_escalation_stage(
        self, company_id: str, issue_id: str, stage: EscalationStage, decided_by: str, reason: str = ""
    ) -> EngagementRecord:
        """Human checkpoint, as in EngagementStore.set_escalation_stage: only called with a `decided_by`."""
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._issue_in(company_id, issue_id)
            self._add_transition(issue_id, "escalation", EscalationTransition(stage=stage, decided_by=decided_by, reason=reason))
            self._tx.get(StwEngagementModel, issue_id).escalation_stage = stage.value
            return self._write(
                company_id,
                "escalation_changed",
                {"issue_id": issue_id, "stage": stage.value, "decided_by": decided_by, "reason": reason},
            )

    def add_objective(self, company_id: str, issue_id: str, objective: Objective) -> EngagementRecord:
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._issue_in(company_id, issue_id)
            self._add(_row(StwObjectiveModel, objective, engagement_id=issue_id))
            return self._write(company_id, "objective_added", {"issue_id": issue_id, "objective_id": objective.objective_id})

    def update_objective(self, company_id: str, issue_id: str, objective_id: str, **fields) -> EngagementRecord:
        unknown = set(fields) - set(Objective.model_fields) | ({"objective_id"} & set(fields))
        if unknown:
            raise ValueError(f"Cannot update objective field(s): {sorted(unknown)}")
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            current = next((o for o in self._issue_in(company_id, issue_id).objectives if o.objective_id == objective_id), None)
            if current is None:
                raise ValueError(f"Unknown objective_id: {objective_id}")
            updated = Objective.model_validate({**current.model_dump(), **fields})
            changed = sorted(k for k in fields if getattr(updated, k) != getattr(current, k))
            if not changed:
                return self.get(company_id)
            new_row = _row(StwObjectiveModel, updated, engagement_id=issue_id)
            row = self._tx.get(StwObjectiveModel, objective_id)
            for key in changed:
                setattr(row, key, getattr(new_row, key))
            return self._write(
                company_id, "objective_updated", {"issue_id": issue_id, "objective_id": objective_id, "changed": changed}
            )

    def list_objectives(self, company_id: str, issue_id: str) -> list[Objective]:
        return self._issue_in(company_id, issue_id).objectives

    def _engagement(self, company_id: str, issue_id: str) -> StwEngagementModel:
        row = self._tx.get(StwEngagementModel, issue_id)
        if row is None or row.company_id != company_id:
            raise WatchError(404, "Unknown engagement")
        return row

    def is_open(self, company_id: str, issue_id: str) -> bool:
        """By the stored status, inside `lock`: an engagement stored without one is not open (`get` would read it as open)."""
        return self._engagement(company_id, issue_id).status in _OPEN_ENGAGEMENT

    def log_desk_event(self, company_id: str, issue_id: str, **detail) -> None:
        """Something a person did on the Engagement Desk (spec engagement-desk): `kind`, `title`, `text` and `by`."""
        company_id = self.own_id(company_id)
        with self.lock(company_id):
            self._log(company_id, DESK_EVENT, {"issue_id": issue_id, **detail})

    def _log(self, company_id: str, event_type: str, detail: dict) -> None:
        self._touch(company_id)
        self._log_event(company_id, event_type, detail)


class WatchError(Exception):
    """A request the store refuses: `status` is the HTTP status the API answers with."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


_OPEN_ENGAGEMENT = ("open", "stalled")
