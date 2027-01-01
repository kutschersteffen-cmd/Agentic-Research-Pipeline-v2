"""ORM models of the Argus run trace (spec argus-run-backend, slice 1): numbered attempts, per company x stage events,
every model call with the chunks it was sent, and the saved start requests of scheduled runs."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from arp.db.postgres_models import Base
from arp.platform.trace import ROLE_STAGE, STAGES

STAGE_STATUSES = ("running", "done", "failed", "skipped", "not_reached")
ROLES = tuple(ROLE_STAGE)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class RunAttempt(Base):
    __tablename__ = "run_attempts"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), primary_key=True)
    attempt_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text)  # running | interrupted | the run's JobStatus when the attempt ends
    resumed_from: Mapped[int | None] = mapped_column(Integer)
    principal: Mapped[str | None] = mapped_column(Text)


class StageEvent(Base):
    __tablename__ = "stage_events"
    __table_args__ = (
        Index("ix_stage_events_company", "run_id", "attempt_no", "company_key"),
        CheckConstraint(_in("stage", STAGES), name="ck_stage_events_stage"),
        CheckConstraint(_in("status", STAGE_STATUSES), name="ck_stage_events_status"),
    )

    event_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    company_key: Mapped[str] = mapped_column(Text)  # the run's CompanyRef.company_id
    company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id"))
    field_id: Mapped[str | None] = mapped_column(Text)  # null for a company-wide stage
    stage: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    checkpoint: Mapped[bool] = mapped_column(Boolean, server_default=false())
    result: Mapped[dict | None] = mapped_column(JSONB)  # the field's stored result on a checkpoint row


class ModelCall(Base):
    """A call of an Argus run (run, attempt, company, stage and role are set) or any other call, an own call (all five are null)."""

    __tablename__ = "model_calls"
    __table_args__ = (
        Index("ix_model_calls_field", "run_id", "company_key", "field_id"),
        Index("ix_model_calls_created", "created_at"),
        CheckConstraint(_in("role", ROLES), name="ck_model_calls_role"),
        CheckConstraint(_in("stage", STAGES), name="ck_model_calls_stage"),
        CheckConstraint("num_nulls(run_id, attempt_no, company_key, stage, role) IN (0, 5)", name="ck_model_calls_run"),
    )

    call_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.run_id"))
    attempt_no: Mapped[int | None] = mapped_column(Integer)
    company_key: Mapped[str | None] = mapped_column(Text)
    company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id"))
    field_id: Mapped[str | None] = mapped_column(Text)  # null for a group call
    field_ids: Mapped[list] = mapped_column(JSONB)  # every field the call covers
    stage: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str | None] = mapped_column(Text)  # module and name of the answer type; null on rows from before 0058
    job_id: Mapped[int | None] = mapped_column(BigInteger)  # no foreign key: the log outlives the job's row
    asked_by: Mapped[str | None] = mapped_column(Text)  # user_id; only this person reads the text of an own call
    provider: Mapped[str] = mapped_column(Text, server_default="")
    model: Mapped[str] = mapped_column(Text, server_default="")  # the model that answered
    model_revision: Mapped[str | None] = mapped_column(Text)
    configured_model: Mapped[str | None] = mapped_column(Text)  # the model the run named for the role
    prompt_version: Mapped[str] = mapped_column(Text, server_default="")
    system: Mapped[str] = mapped_column(Text)
    prompt: Mapped[str] = mapped_column(Text)
    answer: Mapped[dict | None] = mapped_column(JSONB)
    input_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    output_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, server_default="0")
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric)
    seconds: Mapped[float] = mapped_column(Float, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    fallback_from: Mapped[str | None] = mapped_column(Text)
    retry_no: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelCallChunk(Base):
    __tablename__ = "model_call_chunks"

    call_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("model_calls.call_id", ondelete="CASCADE"), primary_key=True)
    chunk_id: Mapped[str] = mapped_column(String, ForeignKey("document_chunks.chunk_id"), primary_key=True, index=True)
    rank: Mapped[int] = mapped_column(Integer)
    sent: Mapped[bool] = mapped_column(Boolean)  # false: ranked, but not in the prompt


class ScheduledRun(Base):
    """A saved start request and its schedule (slice 5 reads and writes it; the table comes with slice 1's revision)."""

    __tablename__ = "scheduled_runs"

    schedule_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    start_request: Mapped[dict] = mapped_column(JSONB)
    schedule: Mapped[str] = mapped_column(Text)  # daily HH:MM | weekly DOW HH:MM | monthly D HH:MM, Berlin time
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_id: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(Text)


RUN_LOG_STREAMS = ("events", "live_log", "restatements", "screening")


class RunLog(Base):
    """One line of a run's event log, live log or restatement candidates (spec postgres-job-engine, slice 4)."""

    __tablename__ = "run_log"
    __table_args__ = (
        Index("ix_run_log_run_stream", "run_id", "stream", "id"),
        CheckConstraint(_in("stream", RUN_LOG_STREAMS), name="ck_run_log_stream"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"))
    stream: Mapped[str] = mapped_column(Text)
    body: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# What a run was started with and its resume bookkeeping (spec run-inputs-in-postgres, slice 1); `run_inputs` takes a name, not a table.
RUN_INPUT_NAMES = (
    "schema", "theme", "step_settings", "start_request", "inputs", "routing", "field_requests", "argus_review", "only_documents",
)


class RunInput(Base):
    __tablename__ = "run_inputs"
    __table_args__ = (CheckConstraint(_in("name", RUN_INPUT_NAMES), name="ck_run_inputs_name"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    body: Mapped[dict | list] = mapped_column(JSONB)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunSnapshot(Base):
    __tablename__ = "run_snapshots"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(Text, primary_key=True)
    data: Mapped[dict] = mapped_column(JSONB)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunTrace(Base):
    __tablename__ = "run_traces"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), primary_key=True)
    company_key: Mapped[str] = mapped_column(Text, primary_key=True)
    trace: Mapped[dict] = mapped_column(JSONB)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# B4-07: a foreign key that starts no index is a sequential scan for a lookup by it, for a delete of the parent
# row and for the company merge (which updates every company key). One revision creates them: 0037_fk_indexes.
Index("ix_stage_events_company_id", StageEvent.company_id)
Index("ix_model_calls_company_id", ModelCall.company_id)
