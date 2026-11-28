"""Postgres repository for StewardIQ programmes, case memberships, expectations, assessments, and lifecycle events."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.schemas.engagement import EngagementRecord
from arp.stewardship.stores._common import (
    BUILTIN_DISPLAY_NAMES,
    BUILTIN_FIR_THEMES,
    BUILTIN_PROGRAMME_ORDER,
    advisory_lock,
    check_actor_not_model,
    ensure_builtin_programmes,
    fmt_ts,
    parse_ts,
    resolve_company_uuid,
    resolve_dsn,
)
from arp.stewardship.tracking import OPEN
from arp.storage.stewardship_models import (
    StwCaseProgrammeModel,
    StwProgrammeAssessmentModel,
    StwProgrammeExpectationModel,
    StwProgrammeLifecycleEventModel,
    StwProgrammeModel,
    StwSectorMaterialRiskModel,
)

CANONICAL_EXIT_CODES = frozenset(
    {
        "objectives_met",
        "below_threshold_divested",
        "unresponsive_exhausted",
        "exclusion_referral",
        "consolidated",
    }
)
CANONICAL_SOURCE_KINDS = frozenset({"EXTRACTION", "XBRL", "PROVIDER", "MANUAL"})
CANONICAL_ASSESSMENT_STATUSES = frozenset({"Met", "Partial", "Gap", "Broken", "No Data"})


class UnknownProgramme(KeyError):
    """Raised when a programme_id is not registered in ``stw_programmes``."""


def programme_id_from_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def infer_exit_reason_code(reason: str | None) -> str:
    """Map free-text legacy end reasons onto one of the 5 canonical ``exit_reason_code`` values."""
    cleaned = (reason or "").strip().lower()
    if cleaned in CANONICAL_EXIT_CODES:
        return cleaned
    if any(tok in cleaned for tok in ("divest", "threshold", "sold", "below")):
        return "below_threshold_divested"
    if any(tok in cleaned for tok in ("unresponsive", "exhaust", "no reply", "stalled")):
        return "unresponsive_exhausted"
    if any(tok in cleaned for tok in ("exclus", "blacklist", "restrict")):
        return "exclusion_referral"
    if any(tok in cleaned for tok in ("consolidat", "merg", "acquir", "superced", "supersed")):
        return "consolidated"
    return "objectives_met"


def normalize_source_kind(source_kind: str) -> str:
    """Normalize API/caller ``source_kind`` aliases to canonical uppercase SQL CHECK values."""
    cleaned = (source_kind or "").strip().upper()
    aliases = {
        "EXTRACTION": "EXTRACTION",
        "ARGUS": "EXTRACTION",
        "FILING": "EXTRACTION",
        "XBRL": "XBRL",
        "PROVIDER": "PROVIDER",
        "ESG_PROVIDER": "PROVIDER",
        "FEED": "PROVIDER",
        "MANUAL": "MANUAL",
        "ANALYST": "MANUAL",
    }
    normalized = aliases.get(cleaned, cleaned)
    if normalized not in CANONICAL_SOURCE_KINDS:
        raise ValueError(f"Unsupported source_kind {source_kind!r}; expected one of {sorted(CANONICAL_SOURCE_KINDS)}")
    return normalized


class PostgresProgrammeStore:
    """Postgres-backed repository for ``stw_programmes`` and ``stw_programme_lifecycle_events``."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    def _programme_dict(self, row: StwProgrammeModel) -> dict:
        display_name = (
            (row.extension_metadata or {}).get("display_name")
            or BUILTIN_DISPLAY_NAMES.get(row.programme_id)
            or row.label
        )
        return {
            "programme_id": row.programme_id,
            "name": display_name,
            "built_in": bool(row.built_in),
            "created_by": row.created_by,
            "created_at": None if row.built_in else fmt_ts(row.created_at),
        }

    def _load_folded(self, session: Session) -> tuple[dict[str, dict], dict[str, dict[str, dict]]]:
        ensure_builtin_programmes(session)
        prog_rows = list(session.scalars(select(StwProgrammeModel).where(StwProgrammeModel.active.is_(True))).all())
        order_map = {pid: idx for idx, pid in enumerate(BUILTIN_PROGRAMME_ORDER)}
        prog_rows.sort(
            key=lambda p: (
                0 if p.built_in else 1,
                order_map.get(p.programme_id, 999),
                p.created_at or datetime.min.replace(tzinfo=UTC),
                p.programme_id,
            )
        )
        progs = {p.programme_id: self._programme_dict(p) for p in prog_rows}
        members: dict[str, dict[str, dict]] = {pid: {} for pid in progs}

        events = list(
            session.scalars(
                select(StwProgrammeLifecycleEventModel).order_by(
                    StwProgrammeLifecycleEventModel.effective_at.asc(),
                    StwProgrammeLifecycleEventModel.lifecycle_event_id.asc(),
                )
            ).all()
        )
        # Stable sort incorporating optional explicit integer seq in extension_metadata for same-timestamp imports.
        events.sort(
            key=lambda e: (
                parse_ts(e.effective_at),
                int((e.extension_metadata or {}).get("seq", 0)),
                e.lifecycle_event_id,
            )
        )
        for ev in events:
            pid = ev.programme_id
            if pid not in members:
                continue
            iid = ev.legacy_issuer_id or (str(ev.company_uuid) if ev.company_uuid else None)
            if not iid:
                continue
            m = members[pid].get(iid)
            status = m["status"] if m else None
            at_iso = fmt_ts(ev.effective_at)
            if ev.action == "PROPOSE" and status in (None, "ended"):
                members[pid][iid] = {
                    "issuer_id": iid,
                    "company": ev.company_name or iid,
                    "status": "proposed",
                    "proposed_by": ev.actor_id,
                    "proposed_at": at_iso,
                    "confirmed_by": None,
                    "confirmed_at": None,
                    "ended_by": None,
                    "ended_at": None,
                    "end_reason": None,
                }
            elif ev.action == "REMOVE" and status == "proposed":
                del members[pid][iid]
            elif ev.action in ("INCLUDE", "CONTINUE"):
                if status == "proposed" and m is not None:
                    m.update(status="confirmed", confirmed_by=ev.validator_id or ev.actor_id, confirmed_at=at_iso)
                elif status in (None, "ended"):
                    members[pid][iid] = {
                        "issuer_id": iid,
                        "company": ev.company_name or iid,
                        "status": "confirmed",
                        "proposed_by": ev.actor_id,
                        "proposed_at": at_iso,
                        "confirmed_by": ev.validator_id or ev.actor_id,
                        "confirmed_at": at_iso,
                        "ended_by": None,
                        "ended_at": None,
                        "end_reason": None,
                    }
            elif ev.action == "TERMINATE" and status == "confirmed" and m is not None:
                reason = ev.non_selection_rationale or ev.exit_reason_code
                m.update(
                    status="ended",
                    ended_by=ev.validator_id or ev.actor_id,
                    ended_at=at_iso,
                    end_reason=reason,
                    exit_reason_code=ev.exit_reason_code,
                )
        return progs, members

    @staticmethod
    def _summary(prog: dict, members: dict[str, dict]) -> dict:
        statuses = [m["status"] for m in members.values()]
        return {**prog, "confirmed": statuses.count("confirmed"), "proposed": statuses.count("proposed")}

    def fold(self) -> tuple[dict[str, dict], dict[str, dict[str, dict]]]:
        """Return ``(programmes_by_id, members_by_programme_id)`` folded from Postgres."""
        with transaction(self.dsn) as session:
            return self._load_folded(session)

    def programmes(self) -> list[dict]:
        with transaction(self.dsn) as session:
            progs, members = self._load_folded(session)
            return [self._summary(p, members[pid]) for pid, p in progs.items()]

    def list_programmes_full(self, *, include_inactive: bool = False) -> list[dict]:
        """Return full StewardIQ programme rows including label, description, fir_theme, counts."""
        with transaction(self.dsn) as session:
            ensure_builtin_programmes(session)
            q = select(StwProgrammeModel)
            if not include_inactive:
                q = q.where(StwProgrammeModel.active.is_(True))
            rows = list(session.scalars(q).all())
            progs, members = self._load_folded(session)
            order_map = {pid: idx for idx, pid in enumerate(BUILTIN_PROGRAMME_ORDER)}
            rows.sort(
                key=lambda p: (
                    0 if p.built_in else 1,
                    order_map.get(p.programme_id, 999),
                    p.created_at or datetime.min.replace(tzinfo=UTC),
                    p.programme_id,
                )
            )
            out = []
            for p in rows:
                summary = self._summary(progs.get(p.programme_id, self._programme_dict(p)), members.get(p.programme_id, {}))
                out.append(
                    {
                        **summary,
                        "label": p.label,
                        "description": p.description,
                        "fir_theme": p.fir_theme,
                        "active": bool(p.active),
                    }
                )
            return out

    def programme(self, pid: str) -> dict:
        with transaction(self.dsn) as session:
            progs, members = self._load_folded(session)
            if pid not in progs:
                raise UnknownProgramme(pid)
            clean_members = [{k: v for k, v in m.items() if k != "exit_reason_code"} for m in members[pid].values()]
            return {**self._summary(progs[pid], members[pid]), "members": clean_members}

    def memberships(self) -> dict[str, list[dict]]:
        with transaction(self.dsn) as session:
            progs, members = self._load_folded(session)
            out: dict[str, list[dict]] = {}
            for pid, ms in members.items():
                for iid, m in ms.items():
                    if m["status"] != "ended":
                        out.setdefault(iid, []).append({"programme_id": pid, "name": progs[pid]["name"], "status": m["status"]})
            return out

    def create(
        self,
        name: str,
        by: str,
        *,
        description: str | None = None,
        fir_theme: str | None = None,
        created_at: datetime | None = None,
    ) -> dict:
        name = name.strip()
        if not 1 <= len(name) <= 80:
            raise ValueError("A programme name needs 1 to 80 characters")
        pid = programme_id_from_name(name)
        if not pid:
            raise ValueError("A programme name needs a letter or a digit")
        actor = check_actor_not_model(by, error_msg="A programme change needs the signed-in user")

        with transaction(self.dsn) as session:
            advisory_lock(session, "stw_programmes:create")
            ensure_builtin_programmes(session)
            existing = list(session.scalars(select(StwProgrammeModel)).all())
            for row in existing:
                display = (row.extension_metadata or {}).get("display_name") or BUILTIN_DISPLAY_NAMES.get(row.programme_id) or row.label
                if display.lower() == name.lower():
                    raise ValueError(f"A programme named {name} exists")
            if any(row.programme_id == pid for row in existing):
                raise ValueError(f"A programme with id {pid} exists")
            ts = parse_ts(created_at)
            session.add(
                StwProgrammeModel(
                    programme_id=pid,
                    label=name,
                    description=description,
                    fir_theme=fir_theme,
                    built_in=False,
                    active=True,
                    created_by=actor,
                    created_at=ts,
                    extension_metadata={"display_name": name},
                )
            )
            session.flush()
            progs, members = self._load_folded(session)
            return {**self._summary(progs[pid], members[pid]), "members": []}

    def _next_seq(self, session: Session) -> int:
        cnt = session.scalar(select(func.count()).select_from(StwProgrammeLifecycleEventModel)) or 0
        return int(cnt) + 1

    def change(
        self,
        pid: str,
        names: dict[str, str],
        add: list[str],
        remove: list[str],
        end: list[str],
        reason: str | None,
        by: str,
        *,
        exit_reason_code: str | None = None,
    ) -> None:
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_programmes:{pid}")
            progs, members = self._load_folded(session)
            if pid not in progs:
                raise UnknownProgramme(pid)
            if unknown := [i for i in dict.fromkeys(add) if i not in names]:
                raise ValueError(f"unknown company: {', '.join(unknown)}")
            lists = [set(add), set(remove), set(end)]
            if twice := [i for i in dict.fromkeys(add + remove + end) if sum(i in ids for ids in lists) > 1]:
                raise ValueError(f"A company can only be in one of add, remove and end: {', '.join(twice)}")
            state = {i: m["status"] for i, m in members[pid].items()}
            if any(state.get(i) == "confirmed" for i in remove):
                raise ValueError("confirmed members are ended, not removed")
            if not_proposed := [i for i in dict.fromkeys(remove) if state.get(i) != "proposed"]:
                raise ValueError(f"not a proposed member: {', '.join(not_proposed)}")
            if end and not (reason or "").strip():
                raise ValueError("Ending a membership needs a reason")
            if not_confirmed := [i for i in dict.fromkeys(end) if state.get(i) != "confirmed"]:
                raise ValueError(f"not a confirmed member: {', '.join(not_confirmed)}")

            to_add = [i for i in dict.fromkeys(add) if state.get(i) in (None, "ended")]
            to_remove = list(dict.fromkeys(remove))
            to_end = list(dict.fromkeys(end))
            actor = check_actor_not_model(by, error_msg="A programme change needs the signed-in user")
            if not (to_add or to_remove or to_end):
                return

            now = datetime.now(UTC)
            seq = self._next_seq(session)
            for iid in to_add:
                session.add(
                    StwProgrammeLifecycleEventModel(
                        lifecycle_event_id=new_id("ple"),
                        source="app",
                        company_uuid=resolve_company_uuid(session, iid),
                        legacy_issuer_id=iid,
                        company_name=names[iid],
                        programme_id=pid,
                        action="PROPOSE",
                        actor_id=actor,
                        effective_at=now,
                        extension_metadata={"seq": seq},
                    )
                )
                seq += 1
            for iid in to_remove:
                session.add(
                    StwProgrammeLifecycleEventModel(
                        lifecycle_event_id=new_id("ple"),
                        source="app",
                        company_uuid=resolve_company_uuid(session, iid),
                        legacy_issuer_id=iid,
                        company_name=members[pid][iid].get("company"),
                        programme_id=pid,
                        action="REMOVE",
                        actor_id=actor,
                        effective_at=now,
                        extension_metadata={"seq": seq},
                    )
                )
                seq += 1
            for iid in to_end:
                trimmed_reason = (reason or "").strip()
                code = exit_reason_code or infer_exit_reason_code(trimmed_reason)
                session.add(
                    StwProgrammeLifecycleEventModel(
                        lifecycle_event_id=new_id("ple"),
                        source="app",
                        company_uuid=resolve_company_uuid(session, iid),
                        legacy_issuer_id=iid,
                        company_name=members[pid][iid].get("company"),
                        programme_id=pid,
                        action="TERMINATE",
                        exit_reason_code=code,
                        non_selection_rationale=trimmed_reason,
                        actor_id=actor,
                        effective_at=now,
                        extension_metadata={"seq": seq, "legacy_end_reason": trimmed_reason},
                    )
                )
                seq += 1

    def confirm(self, pid: str, by: str) -> int:
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_programmes:{pid}")
            progs, members = self._load_folded(session)
            if pid not in progs:
                raise UnknownProgramme(pid)
            proposed = [i for i, m in members[pid].items() if m["status"] == "proposed"]
            actor = check_actor_not_model(by, error_msg="A programme change needs the signed-in user")
            if not proposed:
                return 0
            now = datetime.now(UTC)
            seq = self._next_seq(session)
            for iid in proposed:
                session.add(
                    StwProgrammeLifecycleEventModel(
                        lifecycle_event_id=new_id("ple"),
                        source="app",
                        company_uuid=resolve_company_uuid(session, iid),
                        legacy_issuer_id=iid,
                        company_name=members[pid][iid].get("company"),
                        programme_id=pid,
                        action="INCLUDE",
                        actor_id=actor,
                        effective_at=now,
                        extension_metadata={"seq": seq},
                    )
                )
                seq += 1
            return len(proposed)

    def suggestions(self, pid: str, names: dict[str, str], records: list[EngagementRecord]) -> list[dict]:
        prog = self.programme(pid)
        members = {m["issuer_id"] for m in prog["members"] if m["status"] != "ended"}
        theme = BUILTIN_FIR_THEMES.get(pid)
        if theme is None:
            return []
        by_company = {r.company_id: r for r in records}
        out = []
        for iid, company in names.items():
            record = by_company.get(iid)
            issues = (
                [{"issue_id": i.issue_id, "fir_theme": theme} for i in record.issues if i.status in OPEN and i.fir_theme == theme]
                if record
                else []
            )
            if issues and iid not in members:
                out.append({"issuer_id": iid, "company": company, "issues": issues})
        return out

    # --- StewardIQ M1+ normalised helpers (expectations, assessments, M:N case links, lifecycle) ---

    def record_lifecycle_event(
        self,
        *,
        programme_id: str,
        action: str,
        actor_id: str,
        company_uuid: uuid.UUID | None = None,
        legacy_issuer_id: str | None = None,
        company_name: str | None = None,
        review_id: str | None = None,
        exit_reason_code: str | None = None,
        non_selection_rationale: str | None = None,
        promoted_expectation_ids: list[str] | None = None,
        citation_ids: list[str] | None = None,
        validator_id: str | None = None,
        effective_at: datetime | None = None,
        source: str = "app",
        external_id: str | None = None,
        extension_metadata: dict | None = None,
    ) -> dict:
        actor = check_actor_not_model(actor_id)
        validator = check_actor_not_model(validator_id) if validator_id is not None else None
        if action == "TERMINATE" and (not exit_reason_code or exit_reason_code not in CANONICAL_EXIT_CODES):
            raise ValueError(
                f"TERMINATE requires a canonical exit_reason_code in {sorted(CANONICAL_EXIT_CODES)}"
            )
        with transaction(self.dsn) as session:
            ensure_builtin_programmes(session)
            if session.get(StwProgrammeModel, programme_id) is None:
                raise UnknownProgramme(programme_id)
            resolved_uuid = company_uuid or resolve_company_uuid(session, legacy_issuer_id)
            if resolved_uuid is None and not legacy_issuer_id:
                raise ValueError("Either company_uuid or legacy_issuer_id is required")
            seq = self._next_seq(session)
            meta = dict(extension_metadata or {})
            meta.setdefault("seq", seq)
            ev = StwProgrammeLifecycleEventModel(
                lifecycle_event_id=new_id("ple"),
                source=source,
                external_id=external_id,
                review_id=review_id,
                company_uuid=resolved_uuid,
                legacy_issuer_id=legacy_issuer_id,
                company_name=company_name,
                programme_id=programme_id,
                action=action,
                exit_reason_code=exit_reason_code,
                non_selection_rationale=non_selection_rationale,
                promoted_expectation_ids=list(promoted_expectation_ids or []),
                citation_ids=list(citation_ids or []),
                actor_id=actor,
                validator_id=validator,
                effective_at=parse_ts(effective_at),
                extension_metadata=meta,
            )
            session.add(ev)
            session.flush()
            return {
                "lifecycle_event_id": ev.lifecycle_event_id,
                "programme_id": ev.programme_id,
                "company_uuid": str(ev.company_uuid) if ev.company_uuid else None,
                "legacy_issuer_id": ev.legacy_issuer_id,
                "action": ev.action,
                "exit_reason_code": ev.exit_reason_code,
                "non_selection_rationale": ev.non_selection_rationale,
                "actor_id": ev.actor_id,
                "validator_id": ev.validator_id,
                "effective_at": fmt_ts(ev.effective_at),
            }

    def assign_case_programme(self, engagement_id: str, programme_id: str, assigned_by: str) -> None:
        actor = check_actor_not_model(assigned_by)
        with transaction(self.dsn) as session:
            ensure_builtin_programmes(session)
            if session.get(StwProgrammeModel, programme_id) is None:
                raise UnknownProgramme(programme_id)
            stmt = (
                pg_insert(StwCaseProgrammeModel)
                .values(engagement_id=engagement_id, programme_id=programme_id, assigned_by=actor)
                .on_conflict_do_nothing(index_elements=["engagement_id", "programme_id"])
            )
            session.execute(stmt)

    def list_expectations(self, programme_id: str) -> list[dict]:
        with transaction(self.dsn) as session:
            ensure_builtin_programmes(session)
            if session.get(StwProgrammeModel, programme_id) is None:
                raise UnknownProgramme(programme_id)
            rows = list(
                session.scalars(
                    select(StwProgrammeExpectationModel)
                    .where(
                        StwProgrammeExpectationModel.programme_id == programme_id,
                        StwProgrammeExpectationModel.active.is_(True),
                    )
                    .order_by(StwProgrammeExpectationModel.display_order.asc(), StwProgrammeExpectationModel.expectation_id.asc())
                ).all()
            )
            return [
                {
                    "expectation_id": r.expectation_id,
                    "programme_id": r.programme_id,
                    "library_code": r.library_code,
                    "title": r.title,
                    "expectation_rule": r.expectation_rule,
                    "ambition_level": r.ambition_level,
                    "extraction_schema_id": r.extraction_schema_id,
                    "extraction_schema_version": r.extraction_schema_version,
                    "linked_field_id": r.linked_field_id,
                    "display_order": r.display_order,
                }
                for r in rows
            ]

    def record_assessment(
        self,
        *,
        company_uuid: uuid.UUID,
        expectation_id: str,
        status: str,
        source_kind: str,
        assessed_by: str,
        observed_value: str | None = None,
        assessment_summary: str | None = None,
        extraction_run_id: str | None = None,
        source_document_id: str | None = None,
        citation_ids: list[str] | None = None,
        extension_metadata: dict | None = None,
    ) -> dict:
        if status not in CANONICAL_ASSESSMENT_STATUSES:
            raise ValueError(f"Invalid status {status!r}; expected one of {sorted(CANONICAL_ASSESSMENT_STATUSES)}")
        norm_source = normalize_source_kind(source_kind)
        actor = check_actor_not_model(assessed_by)
        with transaction(self.dsn) as session:
            row = StwProgrammeAssessmentModel(
                assessment_id=new_id("pa"),
                company_uuid=company_uuid,
                expectation_id=expectation_id,
                status=status,
                source_kind=norm_source,
                observed_value=observed_value,
                assessment_summary=assessment_summary,
                extraction_run_id=extraction_run_id,
                source_document_id=source_document_id,
                citation_ids=list(citation_ids or []),
                assessed_by=actor,
                assessed_at=datetime.now(UTC),
                extension_metadata=dict(extension_metadata or {}),
            )
            session.add(row)
            session.flush()
            return {
                "assessment_id": row.assessment_id,
                "company_uuid": str(row.company_uuid),
                "expectation_id": row.expectation_id,
                "status": row.status,
                "source_kind": row.source_kind,
                "observed_value": row.observed_value,
                "assessment_summary": row.assessment_summary,
                "extraction_run_id": row.extraction_run_id,
                "source_document_id": row.source_document_id,
                "citation_ids": list(row.citation_ids),
                "assessed_by": row.assessed_by,
                "assessed_at": fmt_ts(row.assessed_at),
            }

    def list_sector_risks(self, sector_code: str | None = None) -> list[dict]:
        with transaction(self.dsn) as session:
            q = select(StwSectorMaterialRiskModel)
            if sector_code:
                q = q.where(StwSectorMaterialRiskModel.sector_code == sector_code)
            rows = list(session.scalars(q.order_by(StwSectorMaterialRiskModel.sector_risk_id.asc())).all())
            return [
                {
                    "sector_risk_id": r.sector_risk_id,
                    "sector_code": r.sector_code,
                    "risk_pillar": r.risk_pillar,
                    "risk_title": r.risk_title,
                    "materiality_level": r.materiality_level,
                    "rationale": r.rationale,
                    "linked_barrier_sector": r.linked_barrier_sector,
                    "policy_version": r.policy_version,
                }
                for r in rows
            ]
